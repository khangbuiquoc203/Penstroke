"""The list of a person's own conversations."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING
from uuid import UUID  # noqa: TC003 (the row maker needs it while running)

from psycopg.rows import class_row

if TYPE_CHECKING:
    from datetime import datetime

    from penstroke.core.database import Database
    from penstroke.front_door.session import Session

_MOST = 50

_LIST = """
    SELECT conversation_id, first.body AS title, last.asked_at
    FROM conversation JOIN company USING (company_id),
    LATERAL (
        SELECT left(body, 120) AS body FROM message
        WHERE message.conversation_id = conversation.conversation_id
        ORDER BY message.created_at, message_id LIMIT 1
    ) AS first,
    LATERAL (
        SELECT max(message.created_at) AT TIME ZONE time_zone AS asked_at FROM message
        WHERE message.conversation_id = conversation.conversation_id
    ) AS last
    ORDER BY last.asked_at DESC, conversation_id LIMIT %s
"""


@dataclass(frozen=True)
class Conversation:
    """One line of the list."""

    conversation_id: UUID
    title: str  # the start of the first question
    asked_at: datetime  # the latest question, where the company is


async def list_conversations(database: Database, who: Session) -> list[Conversation]:
    """Return the latest conversations, newest first."""
    async with database.session(who.company_id, who.person_no) as connection:
        cursor = connection.cursor(row_factory=class_row(Conversation))
        await cursor.execute(_LIST, [_MOST])
        return await cursor.fetchall()
