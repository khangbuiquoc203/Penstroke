"""What stands around each page: the company, and the person's own conversations."""

from __future__ import annotations

from dataclasses import dataclass
from itertools import groupby
from typing import TYPE_CHECKING
from uuid import UUID  # noqa: TC003 (the row maker needs it while running)

from psycopg.rows import class_row

if TYPE_CHECKING:
    from penstroke.core.database import Database
    from penstroke.front_door.session import Session

_MOST = 50
_A_WEEK = 7

_LIST = """
    SELECT conversation_id, first.body AS title,
        (now() AT TIME ZONE time_zone)::date - last.asked_at::date AS days_ago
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
    days_ago: int  # since the latest question, by the calendar of the company

    @property
    def group(self) -> str:
        """Say roughly when this was."""
        if self.days_ago <= 0:
            return "Today"
        return "Last 7 days" if self.days_ago <= _A_WEEK else "Earlier"


@dataclass(frozen=True)
class Group:
    """Conversations of about the same age."""

    name: str
    conversations: list[Conversation]


@dataclass(frozen=True)
class Frame:
    """What stands around each page."""

    company_name: str
    groups: list[Group]  # newest first
    open: UUID | None  # the conversation that the page belongs to


async def read_frame(database: Database, who: Session, now_open: UUID | None = None) -> Frame:
    """Return the company's name and the person's latest conversations."""
    async with database.session(who.company_id, who.person_no) as connection:
        found = await connection.execute(
            "SELECT name FROM company WHERE company_id = %s", [who.company_id]
        )
        company = await found.fetchone()
        cursor = connection.cursor(row_factory=class_row(Conversation))
        await cursor.execute(_LIST, [_MOST])
        conversations = await cursor.fetchall()
    return Frame(
        company_name=company[0] if company else who.company,
        groups=[Group(name, list(some)) for name, some in groupby(conversations, _group_of)],
        open=now_open,
    )


def _group_of(conversation: Conversation) -> str:
    return conversation.group
