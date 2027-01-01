"""Reads what a turn needs, and saves its one result."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Literal

from psycopg.types.json import Jsonb

from penstroke.agent_worker.sentences import as_told
from penstroke.core import queue
from penstroke.core.signals import PROGRESS, send_signal

if TYPE_CHECKING:
    from datetime import date

    from psycopg import AsyncConnection

    from penstroke.core.credential import TurnIdentity
    from penstroke.core.database import Database
    from penstroke.core.queue import Job
    from penstroke.core.signals import Step

MOST_EARLIER_TURNS = 4

_EARLIER = """
    SELECT body, kind, content FROM turn AS earlier
    JOIN message USING (company_id, person_no, message_id)
    JOIN turn_result USING (company_id, person_no, turn_id)
    WHERE earlier.conversation_id = %s AND earlier.turn_id <> %s
    ORDER BY earlier.created_at DESC, earlier.turn_id LIMIT %s
"""


@dataclass(frozen=True)
class Question:
    """A message, and what code knows about its company."""

    message: str
    earlier: list[tuple[str, str]]  # oldest first
    today: date  # in the company's time zone
    leave_types: dict[str, str]
    model_policy: str
    balance_shown: bool = False  # earlier in this conversation


Kind = Literal[
    "answer",
    "not_found",
    "passages_only",
    "needs_details",
    "proposal",
    "limit_reached",
    "no_handbook",
    "failed",
]


@dataclass(frozen=True)
class Ending:
    """The result of a turn, as it is stored."""

    kind: Kind
    content: dict[str, Any] = field(default_factory=dict)
    usage: dict[str, Any] = field(default_factory=dict)


async def read_question(database: Database, who: TurnIdentity) -> Question:
    """Read the turn's message with the walls set for its company and person."""
    async with database.session(who.company_id, who.person_no) as connection:
        found = await connection.execute(
            "SELECT body, conversation_id FROM turn"
            " JOIN message USING (company_id, person_no, conversation_id, message_id)"
            " WHERE turn_id = %s",
            [who.turn_id],
        )
        message, conversation_id = await _one(found)
        found = await connection.execute(
            "SELECT (now() AT TIME ZONE time_zone)::date, model_policy FROM company"
        )
        today, policy = await _one(found)
        found = await connection.execute("SELECT code, label FROM leave_type ORDER BY code")
        leave_types = dict(await found.fetchall())
        found = await connection.execute(
            _EARLIER, [conversation_id, who.turn_id, MOST_EARLIER_TURNS]
        )
        rows = await found.fetchall()
    earlier = [(body, as_told(kind, content)) for body, kind, content in reversed(rows)]
    balance_shown = any("balance" in content for _, _, content in rows)
    return Question(message, earlier, today, leave_types, policy, balance_shown)


async def save(database: Database, who: TurnIdentity, job: Job, ending: Ending) -> None:
    """Save the result and remove the job together, or raise LostLeaseError and save nothing."""
    async with database.session(who.company_id, who.person_no) as connection:
        # First, so that a worker without the lease stops here and does not wait for a row.
        await queue.finish(connection, job)
        await connection.execute(
            "INSERT INTO turn_result (company_id, person_no, turn_id, kind, content, model_usage)"
            " VALUES (%s, %s, %s, %s, %s, %s)",
            [who.company_id, who.person_no, who.turn_id, ending.kind, Jsonb(ending.content),
             Jsonb(ending.usage)],
        )  # fmt: skip
        await _send_progress(connection, who, "finished")


async def show_step(database: Database, who: TurnIdentity, step: Step) -> None:
    """Tell the front door how far the turn is."""
    async with database.queues() as connection:
        await _send_progress(connection, who, step)


async def discard(database: Database, job: Job) -> None:
    """Remove a job whose credential proves nothing. There is nobody to save a result for."""
    async with database.queues() as connection:
        await queue.finish(connection, job)


async def _send_progress(connection: AsyncConnection, who: TurnIdentity, step: Step) -> None:
    await send_signal(connection, PROGRESS, f"{who.turn_id} {step}")


async def _one(found: Any) -> Any:  # noqa: ANN401 (the columns differ)
    row = await found.fetchone()
    if row is None:
        msg = "The turn or its company does not exist"
        raise LookupError(msg)
    return row
