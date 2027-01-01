"""Reads stored results. They come from another part, so their form is checked again here."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date  # noqa: TC003 (the model needs it while running)
from typing import TYPE_CHECKING, Annotated, Any, Literal
from uuid import UUID  # noqa: TC003 (the model needs it while running)

from psycopg.rows import dict_row
from pydantic import BaseModel, StringConstraints

if TYPE_CHECKING:
    from datetime import datetime

    from penstroke.core.database import Database
    from penstroke.front_door.session import Session

# After this time no worker can still answer: the credential of the turn is long expired.
_GIVEN_UP = "created_at < now() - interval '30 minutes'"

_TURN = f"""
    SELECT turn_id, turn.conversation_id, body AS message,
        turn.created_at AT TIME ZONE time_zone AS asked_at,
        coalesce(kind, CASE WHEN turn.{_GIVEN_UP} THEN 'failed' END) AS kind,
        coalesce(content, '{{}}') AS content
    FROM turn JOIN message USING (company_id, person_no, message_id)
    JOIN company USING (company_id)
    LEFT JOIN turn_result USING (company_id, person_no, turn_id)
"""  # noqa: S608 (only the fixed text above)


type Label = Annotated[str, StringConstraints(pattern=r"^S[1-9][0-9]{0,2}$")]


class Passage(BaseModel):
    """The saved copy of a passage."""

    label: Label
    page_path: str
    page_title: str
    heading: str
    text: str


class Statement(BaseModel):
    """One claim of an answer. All of it is plain text."""

    text: str
    sources: list[Label]


class LeaveLeft(BaseModel):
    """What the person has left of one type of leave."""

    label: str
    allowance: int
    remaining: int


class LeaveBalance(BaseModel):
    """The person's balance, as the tools server gave it."""

    year: int
    balances: list[LeaveLeft]


class Content(BaseModel):
    """What a result can hold. Each kind uses some of it.

    A proposal's content is not read from here: only its ID is. See `card.py`.
    """

    statements: list[Statement] = []
    passages: list[Passage] = []
    left_out: bool = False
    question_back: str = ""
    reason: Literal["no_answer", ""] = ""
    balance: LeaveBalance | None = None
    proposal_id: UUID | None = None
    next_possible_on: date | None = None


@dataclass(frozen=True)
class Turn:
    """A question and its result, if there is one."""

    turn_id: UUID
    conversation_id: UUID
    message: str
    asked_at: datetime  # where the company is
    kind: str | None  # None while a worker is busy with it
    content: Content


async def read_turn(database: Database, who: Session, turn_id: UUID) -> Turn | None:
    """Return one of the person's own turns."""
    turns = await _read(database, who, "turn_id = %s", turn_id)
    return turns[0] if turns else None


async def read_conversation(database: Database, who: Session, conversation_id: UUID) -> list[Turn]:
    """Return the turns of one of the person's own conversations, oldest first."""
    return await _read(database, who, "turn.conversation_id = %s", conversation_id)


async def is_finished(database: Database, who: Session, turn_id: UUID) -> bool:
    """Say whether a result is stored."""
    async with database.session(who.company_id, who.person_no) as connection:
        found = await connection.execute("SELECT FROM turn_result WHERE turn_id = %s", [turn_id])
        return await found.fetchone() is not None


async def _read(database: Database, who: Session, where: str, value: UUID) -> list[Turn]:
    async with database.session(who.company_id, who.person_no) as connection:
        cursor = connection.cursor(row_factory=dict_row)
        await cursor.execute(
            f"{_TURN} WHERE {where} ORDER BY turn.created_at, turn_id".encode(), [value]
        )
        return [_as_turn(row) for row in await cursor.fetchall()]


def _as_turn(row: dict[str, Any]) -> Turn:
    row["content"] = Content.model_validate(row["content"])
    return Turn(**row)
