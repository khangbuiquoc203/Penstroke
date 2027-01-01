"""Two ways to build this wrongly. The proof must notice both, or it proves nothing."""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any
from uuid import uuid4

from penstroke.action_service import act, jobs
from penstroke.front_door import decisions
from proofs.kill.part import DIED

if TYPE_CHECKING:
    from collections.abc import Callable
    from uuid import UUID

    from psycopg import AsyncConnection

    from penstroke.action_service.jobs import Job
    from penstroke.core.database import Database
    from penstroke.front_door.decisions import NewDecision
    from penstroke.front_door.session import Session


@dataclass(frozen=True)
class Fault:
    """A wrong version of one part, which dies at the moment that the right version survives."""

    part: str
    apply: Callable[[], None]
    in_database: str = ""


class _Uneven:
    """Each process survives this point twice, so that some work gets done between the ends."""

    count = 0

    @classmethod
    def die(cls) -> None:
        cls.count += 1
        if cls.count == 3:  # noqa: PLR2004 (any small number)
            os._exit(DIED)


async def decide_apart(
    database: Database, who: Session, proposal_id: UUID, decision: NewDecision
) -> None:
    """Save the decision first, and queue its job afterwards."""
    decision_id = uuid4()
    async with database.session(who.company_id, who.person_no) as connection:
        seen = bytes.fromhex(decision.content_hash)
        saved = await connection.execute(
            decisions._DECIDE,  # noqa: SLF001
            [decision_id, decision.verdict, proposal_id, seen],
        )
        if saved.rowcount != 1:
            raise decisions.NotOpenError
    if decision.verdict == "approve":
        _Uneven.die()
        async with database.session(who.company_id, who.person_no) as connection:
            await connection.execute(
                "INSERT INTO action_queue (company_id, person_no, proposal_id, decision_id)"
                " VALUES (%s, %s, %s, %s)",
                [who.company_id, who.person_no, proposal_id, decision_id],
            )


def _save_decision_and_job_apart() -> None:
    decisions.decide = decide_apart


def _save_outcome_and_end_of_job_apart() -> None:
    original, finish = act.act, jobs.finish

    async def keep(_: AsyncConnection, __: Job) -> None:
        pass

    async def act_and_then_finish(database: Database, job: Job) -> None:
        await original(database, job)
        _Uneven.die()
        async with database.queues() as connection:
            await finish(connection, job)

    changed: Any = act
    queue: Any = jobs
    changed._ACTION = act._ACTION.replace(  # noqa: SLF001
        "ON CONFLICT (company_id, proposal_id) DO NOTHING", ""
    )
    queue.finish = keep
    changed.act = act_and_then_finish


FAULTS = {
    "decision and job saved apart": Fault("front_door", _save_decision_and_job_apart),
    "outcome and end of job saved apart, no unique key": Fault(
        "action_service",
        _save_outcome_and_end_of_job_apart,
        "ALTER TABLE action DROP CONSTRAINT action_company_id_proposal_id_key",
    ),
}
