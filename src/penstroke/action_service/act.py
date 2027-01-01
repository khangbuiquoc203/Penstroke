"""Records a confirmed proposal, once. `act` is the only function that ever records leave."""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING
from uuid import uuid4

from psycopg.types.json import Jsonb

from penstroke.action_service import jobs
from penstroke.action_service.jobs import MOST_ATTEMPTS, LostLeaseError
from penstroke.action_service.rules import Confirmed, Now, find_reason
from penstroke.core.balance import lock_person, read_calendar, read_remaining
from penstroke.core.hashing import ProposalContent
from penstroke.core.logging import log
from penstroke.core.signals import DECIDED, listen

if TYPE_CHECKING:
    from psycopg import AsyncConnection

    from penstroke.action_service.jobs import Job
    from penstroke.action_service.rules import Reason
    from penstroke.core.database import Database

_MOST_SECONDS = 10.0  # for one attempt. Less than the lease

_CONFIRMED = """
    SELECT kind, leave_type, starts_on, ends_on, days_by_year, remaining_before, flags,
        proposal.content_hash, expires_at, verdict, decision.content_hash, decided_by, decided_at
    FROM proposal JOIN decision USING (company_id, person_no, proposal_id)
    WHERE proposal_id = %s AND decision_id = %s
"""
_ACTION = """
    INSERT INTO action (company_id, person_no, action_id, proposal_id, outcome, reason,
        leave_type, starts_on, ends_on, days_by_year)
    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
    ON CONFLICT (company_id, proposal_id) DO NOTHING
"""
_AUDIT = """
    INSERT INTO audit_entry (company_id, person_no, audit_id, action_id, proposal_id, content_hash,
        leave_type, starts_on, ends_on, days_by_year, decided_by, decided_at, outcome, reason)
    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
"""


async def serve(database: Database, listen_url: str) -> None:
    """Take jobs until stopped. `listen_url` is the same account, for a line of its own."""
    async for _ in listen(listen_url, DECIDED):
        try:
            while await act_on_next(database):
                pass
        except Exception as error:  # noqa: BLE001 (the database may be back in a second)
            log("taking_failed", level="error", error=error)


async def act_on_next(database: Database) -> bool:
    """Take one job and deal with it. Return False if none was waiting."""
    job = await jobs.take(database)
    if job is None:
        return False
    if job.attempts > MOST_ATTEMPTS:  # the workers of all earlier attempts died
        await _call_operator(database, job)
        return True
    try:
        async with asyncio.timeout(_MOST_SECONDS):
            await act(database, job)
    except LostLeaseError:
        log("lease_lost", level="warning", proposal_id=job.proposal_id)
    except Exception as error:  # noqa: BLE001 (nothing was saved, so it can be tried again)
        log(
            "attempt_failed",
            level="error",
            error=error,
            proposal_id=job.proposal_id,
            attempt=job.attempts,
        )
        if job.attempts == MOST_ATTEMPTS:
            await _call_operator(database, job)
        else:
            await jobs.try_later(database, job)
    return True


async def act(database: Database, job: Job) -> None:
    """Check everything again, then save action, audit entry and finished job, or none of them."""
    async with database.session(job.company_id, job.person_no) as connection:
        # Two requests of one person at the same moment could both see enough balance.
        await lock_person(connection, job.company_id, job.person_no)
        await jobs.finish(connection, job)
        confirmed = await _read_confirmed(connection, job)
        reason = find_reason(confirmed, await _read_now(connection, confirmed.content))
        saved = await _save(connection, confirmed, reason)
    outcome = "refused" if reason else "done"
    log(
        "action_finished",
        proposal_id=job.proposal_id,
        company_id=job.company_id,
        outcome=outcome if saved else "already_recorded",
        reason=reason,
        attempt=job.attempts,
    )


async def _call_operator(database: Database, job: Job) -> None:
    if await jobs.leave_to_operator(database, job):
        log(
            "action_needs_operator",
            level="error",
            proposal_id=job.proposal_id,
            company_id=job.company_id,
        )


async def _read_confirmed(connection: AsyncConnection, job: Job) -> Confirmed:
    found = await connection.execute(_CONFIRMED, [job.proposal_id, job.decision_id])
    row = await found.fetchone()
    if row is None:  # the database refuses such a job, so this is for a person to look at
        msg = "The proposal or its decision does not exist"
        raise LookupError(msg)
    kind, leave_type, starts_on, ends_on, days, remaining, flags, *decided = row
    content = ProposalContent(
        company_id=job.company_id,
        person_no=job.person_no,
        proposal_id=job.proposal_id,
        kind=kind,
        leave_type=leave_type,
        starts_on=starts_on,
        ends_on=ends_on,
        days_by_year=_by_year(days),
        remaining_before=_by_year(remaining),
        flags=flags,
    )
    return Confirmed(content, *decided)


async def _read_now(connection: AsyncConnection, content: ProposalContent) -> Now:
    found = await connection.execute("SELECT active_from, active_until FROM employee")
    employed = await found.fetchone()
    found = await connection.execute("SELECT starts_on, ends_on FROM action WHERE outcome = 'done'")
    taken = [(first, last) for first, last in await found.fetchall()]
    years = range(content.starts_on.year, content.ends_on.year + 1)
    return Now(
        calendar=await read_calendar(connection),
        employed=(employed[0], employed[1]) if employed else None,
        remaining=await read_remaining(connection, content.leave_type, years),
        taken=taken,
    )


async def _save(connection: AsyncConnection, confirmed: Confirmed, reason: Reason | None) -> bool:
    """Add the action and its audit entry. Return False if this proposal already has an outcome."""
    content, action_id = confirmed.content, uuid4()
    owner = [content.company_id, content.person_no]
    outcome = "refused" if reason else "done"
    leave = [
        content.leave_type, content.starts_on, content.ends_on, Jsonb(dict(content.days_by_year)),
    ]  # fmt: skip
    added = await connection.execute(
        _ACTION, [*owner, action_id, content.proposal_id, outcome, reason, *leave]
    )
    if added.rowcount == 0:
        return False
    await connection.execute(
        _AUDIT,
        [
            *owner, uuid4(), action_id, content.proposal_id, confirmed.content_hash, *leave,
            confirmed.decided_by, confirmed.decided_at, outcome, reason,
        ],
    )  # fmt: skip
    return True


def _by_year(stored: dict[str, int]) -> dict[int, int]:
    return {int(year): days for year, days in stored.items()}
