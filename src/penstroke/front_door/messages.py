"""Saves a question: message, turn, credential and job together, or nothing."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Annotated
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, StringConstraints

from penstroke.core import queue
from penstroke.core.credential import TurnIdentity
from penstroke.front_door.limits import count_one, lock_today

if TYPE_CHECKING:
    from psycopg import AsyncConnection

    from penstroke.core.credential import CredentialIssuer
    from penstroke.core.database import Database
    from penstroke.front_door.session import Session


class NewMessage(BaseModel):
    """What the browser sends. It cannot name a company or a person."""

    model_config = ConfigDict(extra="forbid")

    message_id: UUID  # made by the browser, so that sending twice is harmless
    conversation_id: UUID | None = None
    body: Annotated[
        str,
        StringConstraints(
            strip_whitespace=True, min_length=1, max_length=4000, pattern=r"^[^\x00]*$"
        ),
    ]


@dataclass(frozen=True)
class Sent:
    """The turn for a message."""

    turn_id: UUID
    conversation_id: UUID


class NotYoursError(Exception):
    """The conversation does not exist, or belongs to someone else."""


async def send(
    database: Database, who: Session, message: NewMessage, issuer: CredentialIssuer
) -> Sent:
    """Save a question, or return the turn that this message already has."""
    async with database.session(who.company_id, who.person_no) as connection:
        # The lock comes first: the same message sent twice at once waits here, and is then found.
        today = await lock_today(connection, who)
        if (sent := await _find(connection, message.message_id)) is not None:
            return sent
        today.check()
        sent = Sent(uuid4(), await _conversation_for(connection, who, message))
        own = [who.company_id, who.person_no]
        await connection.execute(
            "INSERT INTO message (company_id, person_no, message_id, conversation_id, body)"
            " VALUES (%s, %s, %s, %s, %s)",
            [*own, message.message_id, sent.conversation_id, message.body],
        )
        await connection.execute(
            "INSERT INTO turn (company_id, person_no, turn_id, conversation_id, message_id)"
            " VALUES (%s, %s, %s, %s, %s)",
            [*own, sent.turn_id, sent.conversation_id, message.message_id],
        )
        credential = issuer.issue(TurnIdentity(who.company_id, who.person_no, sent.turn_id))
        await queue.add(connection, who.company_id, sent.turn_id, credential)
        await count_one(connection, today)
        return sent


async def _find(connection: AsyncConnection, message_id: UUID) -> Sent | None:
    found = await connection.execute(
        "SELECT turn_id, conversation_id FROM turn WHERE message_id = %s", [message_id]
    )
    row = await found.fetchone()
    return Sent(*row) if row else None


async def _conversation_for(connection: AsyncConnection, who: Session, message: NewMessage) -> UUID:
    if message.conversation_id is None:
        conversation_id = uuid4()
        await connection.execute(
            "INSERT INTO conversation (company_id, person_no, conversation_id) VALUES (%s, %s, %s)",
            [who.company_id, who.person_no, conversation_id],
        )
        return conversation_id
    found = await connection.execute(
        "SELECT FROM conversation WHERE conversation_id = %s", [message.conversation_id]
    )
    if await found.fetchone() is None:
        raise NotYoursError
    return message.conversation_id
