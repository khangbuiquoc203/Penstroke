"""Saves a person's decision on a proposal, and with an approval also its job."""

from __future__ import annotations

from typing import TYPE_CHECKING, Annotated, Literal
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, StringConstraints

from penstroke.core.signals import DECIDED, send_signal

if TYPE_CHECKING:
    from penstroke.core.database import Database
    from penstroke.front_door.session import Session

# The time of a decision is the start of its transaction, which is what now() returns here too.
_DECIDE = """
    INSERT INTO decision
        (company_id, person_no, decision_id, proposal_id, content_hash, decided_by, verdict)
    SELECT company_id, person_no, %s, proposal_id, content_hash, person_no, %s FROM proposal
    WHERE proposal_id = %s AND content_hash = %s AND expires_at > now()
    ON CONFLICT (company_id, proposal_id) DO NOTHING
"""


class NewDecision(BaseModel):
    """What the browser sends. The hash says which content the person saw."""

    model_config = ConfigDict(extra="forbid")

    verdict: Literal["approve", "reject"]
    content_hash: Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]


class NoProposalError(Exception):
    """The proposal does not exist, or belongs to someone else."""


class NotOpenError(Exception):
    """The proposal was decided, has expired, or is not what the person saw."""


async def decide(
    database: Database, who: Session, proposal_id: UUID, decision: NewDecision
) -> None:
    """Save the decision, or raise and save nothing."""
    decision_id = uuid4()
    async with database.session(who.company_id, who.person_no) as connection:
        found = await connection.execute(
            "SELECT FROM proposal WHERE proposal_id = %s", [proposal_id]
        )
        if await found.fetchone() is None:
            raise NoProposalError
        seen = bytes.fromhex(decision.content_hash)
        saved = await connection.execute(
            _DECIDE, [decision_id, decision.verdict, proposal_id, seen]
        )
        if saved.rowcount != 1:
            raise NotOpenError
        if decision.verdict == "approve":
            await connection.execute(
                "INSERT INTO action_queue (company_id, person_no, proposal_id, decision_id)"
                " VALUES (%s, %s, %s, %s)",
                [who.company_id, who.person_no, proposal_id, decision_id],
            )
            await send_signal(connection, DECIDED)
