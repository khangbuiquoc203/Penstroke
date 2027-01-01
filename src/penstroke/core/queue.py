"""Waiting questions. Each is given to one worker at a time, for a short while.

The number of a lease goes up each time a job is taken. Only the newest number may renew or finish
it, so a worker that was slow or thought dead changes nothing.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING
from uuid import UUID  # noqa: TC003 (the row maker needs it while running)

from psycopg.rows import class_row

from penstroke.core.signals import send_signal

if TYPE_CHECKING:
    from psycopg import AsyncConnection

    from penstroke.core.database import Database

WAITING = "penstroke_waiting"  # the signal that a question arrived
LEASE_SECONDS = 15
MOST_ATTEMPTS = 3

_TAKING = 7_305_001  # any fixed number: the lock that lets workers take jobs one at a time

_LOCK = "SELECT pg_advisory_xact_lock(%s)"
_TAKE = """
    UPDATE turn_queue SET
        attempts = attempts + 1,
        lease_number = lease_number + 1,
        leased_until = now() + make_interval(secs => %s)
    WHERE (company_id, turn_id) = (
        SELECT company_id, turn_id FROM turn_queue
        LEFT JOIN (
            SELECT company_id, count(*) AS running FROM turn_queue
            WHERE leased_until > now() GROUP BY company_id
        ) AS busy USING (company_id)
        WHERE leased_until IS NULL OR leased_until <= now()
        ORDER BY coalesce(running, 0), queued_at, turn_id
        FOR UPDATE OF turn_queue SKIP LOCKED LIMIT 1
    )
    RETURNING company_id, turn_id, credential, attempts, lease_number
"""


class LostLeaseError(Exception):
    """Another worker has this job now. Whatever this one did must not be saved."""


@dataclass(frozen=True)
class Job:
    """One question, for as long as the lease lasts."""

    company_id: UUID
    turn_id: UUID
    credential: str = field(repr=False)
    attempts: int  # this one included
    lease_number: int


async def add(
    connection: AsyncConnection, company_id: UUID, turn_id: UUID, credential: str
) -> None:
    """Queue a question, in the transaction that saves it."""
    await connection.execute(
        "INSERT INTO turn_queue (company_id, turn_id, credential) VALUES (%s, %s, %s)",
        [company_id, turn_id, credential],
    )
    await send_signal(connection, WAITING)


async def take(database: Database) -> Job | None:
    """Take the next job. The company with the fewest running questions goes first."""
    async with database.queues() as connection:
        # Without this lock, workers that look at the same moment would all count the same
        # running questions, and give one company several places in a row.
        await connection.execute(_LOCK, [_TAKING])
        async with connection.cursor(row_factory=class_row(Job)) as cursor:
            await cursor.execute(_TAKE, [LEASE_SECONDS])
            return await cursor.fetchone()


async def renew(database: Database, job: Job) -> bool:
    """Start the lease again. False means that the job belongs to another worker now."""
    return await _set_lease(database, job, LEASE_SECONDS)


async def try_later(database: Database, job: Job) -> None:
    """Give a job back after a failed attempt, for 3 seconds from now, and then for 9.

    What failed is often a part that is just starting again. Without a pause, it would use up
    every attempt before it is back.
    """
    await _set_lease(database, job, 3**job.attempts)


async def finish(connection: AsyncConnection, job: Job) -> None:
    """Remove a job, in the transaction that saves its result, or raise LostLeaseError."""
    done = await connection.execute(
        "DELETE FROM turn_queue WHERE company_id = %s AND turn_id = %s AND lease_number = %s",
        [job.company_id, job.turn_id, job.lease_number],
    )
    if done.rowcount != 1:
        raise LostLeaseError


async def _set_lease(database: Database, job: Job, seconds: int) -> bool:
    async with database.queues() as connection:
        changed = await connection.execute(
            "UPDATE turn_queue SET leased_until = now() + make_interval(secs => %s)"
            " WHERE company_id = %s AND turn_id = %s AND lease_number = %s",
            [seconds, job.company_id, job.turn_id, job.lease_number],
        )
        return changed.rowcount == 1
