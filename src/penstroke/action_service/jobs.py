"""Confirmed proposals that wait to be recorded. Each is given to one worker at a time.

As with questions, only the newest lease number may finish a job. Unlike a question, a job is never
given up: after three failures it stays, and an operator has to look at it.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING
from uuid import UUID  # noqa: TC003 (the row maker needs it while running)

from psycopg.rows import class_row

if TYPE_CHECKING:
    from psycopg import AsyncConnection

    from penstroke.core.database import Database

LEASE_SECONDS = 15
MOST_ATTEMPTS = 3

_TAKE = """
    UPDATE action_queue SET
        attempts = attempts + 1,
        lease_number = lease_number + 1,
        leased_until = now() + make_interval(secs => %s)
    WHERE (company_id, decision_id) = (
        SELECT company_id, decision_id FROM action_queue
        WHERE NOT needs_operator AND (leased_until IS NULL OR leased_until <= now())
        ORDER BY queued_at, decision_id
        FOR UPDATE SKIP LOCKED LIMIT 1
    )
    RETURNING company_id, person_no, proposal_id, decision_id, attempts, lease_number
"""
# Each of these touches the job only while its lease number is still the newest.
_FINISH = """
    DELETE FROM action_queue
    WHERE company_id = %s AND decision_id = %s AND lease_number = %s
"""
_WAIT = """
    UPDATE action_queue SET leased_until = now() + make_interval(secs => %s)
    WHERE company_id = %s AND decision_id = %s AND lease_number = %s
"""
_LEAVE = """
    UPDATE action_queue SET needs_operator = true, leased_until = NULL
    WHERE company_id = %s AND decision_id = %s AND lease_number = %s
"""


class LostLeaseError(Exception):
    """Another worker has this job now. Whatever this one did must not be saved."""


@dataclass(frozen=True)
class Job:
    """One confirmed proposal, for as long as the lease lasts."""

    company_id: UUID
    person_no: int
    proposal_id: UUID
    decision_id: UUID
    attempts: int  # this one included
    lease_number: int


async def take(database: Database) -> Job | None:
    """Take the job that waits longest."""
    async with (
        database.queues() as connection,
        connection.cursor(row_factory=class_row(Job)) as cursor,
    ):
        await cursor.execute(_TAKE, [LEASE_SECONDS])
        return await cursor.fetchone()


async def finish(connection: AsyncConnection, job: Job) -> None:
    """Remove a job, in the transaction that saves its outcome, or raise LostLeaseError."""
    done = await connection.execute(_FINISH, _key(job))
    if done.rowcount != 1:
        raise LostLeaseError


async def try_later(database: Database, job: Job) -> None:
    """Let the job wait a little, longer each time, because the cause may pass."""
    async with database.queues() as connection:
        await connection.execute(_WAIT, [5 * job.attempts, *_key(job)])


async def leave_to_operator(database: Database, job: Job) -> bool:
    """Keep the job, but take it no more. False means that another worker has it."""
    async with database.queues() as connection:
        return (await connection.execute(_LEAVE, _key(job))).rowcount == 1


def _key(job: Job) -> list[object]:
    return [job.company_id, job.decision_id, job.lease_number]
