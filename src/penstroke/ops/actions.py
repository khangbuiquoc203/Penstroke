"""Confirmed requests that could not be recorded: list them, and try one again."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from penstroke.core.errors import RefusedError
from penstroke.core.signals import DECIDED, send_signal

if TYPE_CHECKING:
    from uuid import UUID

    from penstroke.core.database import Database


async def find_stuck(database: Database) -> list[dict[str, Any]]:
    """Return what failed three times, the oldest first. The leave itself is not shown."""
    async with database.queues() as connection:
        found = await connection.execute(
            "SELECT company_id, proposal_id, person_no, queued_at FROM action_queue"
            " WHERE needs_operator ORDER BY queued_at, decision_id"
        )
        stuck = await found.fetchall()
    return [
        {
            "proposal": str(proposal_id),
            "company": await _name_of(database, company_id),
            "person_no": person_no,
            "since": queued_at.isoformat(timespec="seconds"),
        }
        for company_id, proposal_id, person_no, queued_at in stuck
    ]


async def retry(database: Database, proposal_id: UUID) -> None:
    """Put a stuck request back in the queue. The action service checks every rule again."""
    async with database.queues() as connection:
        found = await connection.execute(
            "SELECT company_id, person_no, needs_operator FROM action_queue WHERE proposal_id = %s",
            [proposal_id],
        )
        job = await found.fetchone()
    if job is None:
        msg = "This request does not wait to be recorded"
        raise RefusedError(msg)
    company_id, person_no, needs_operator = job
    if not needs_operator:
        msg = "This request is still being tried"
        raise RefusedError(msg)
    async with database.session(company_id, person_no) as connection:
        found = await connection.execute("SELECT FROM action WHERE proposal_id = %s", [proposal_id])
        if await found.fetchone() is not None:
            msg = "This request already has an outcome"
            raise RefusedError(msg)
        # The lease number stays, so that a worker from before can still not finish the job.
        await connection.execute(
            "UPDATE action_queue SET attempts = 0, needs_operator = false, leased_until = NULL"
            " WHERE company_id = %s AND proposal_id = %s AND needs_operator",
            [company_id, proposal_id],
        )
        await send_signal(connection, DECIDED)


async def _name_of(database: Database, company_id: UUID) -> str:
    async with database.session(company_id) as connection:
        ((slug,),) = await (await connection.execute("SELECT slug FROM company")).fetchall()
        return str(slug)
