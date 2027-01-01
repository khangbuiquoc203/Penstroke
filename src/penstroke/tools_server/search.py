"""Search the one handbook version that a turn uses."""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING, Annotated, Literal, Protocol
from uuid import UUID  # noqa: TC003 (the model needs it while running)

from psycopg.rows import class_row
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

if TYPE_CHECKING:
    from collections.abc import Sequence

    from psycopg import AsyncConnection

    from penstroke.core.credential import TurnIdentity
    from penstroke.core.database import Database

# The question is read through a subquery, so that PostgreSQL converts it once and not for every
# passage. Every passage of the version is compared: docs/decisions/0013-search.md says why.
_SEARCH = """
    WITH best AS (
        SELECT passage_id, embedding <=> (SELECT %(vector)s::halfvec) AS distance
        FROM passage WHERE version_id = %(version)s
        ORDER BY distance, passage_id LIMIT %(limit)s
    )
    SELECT passage_id, page_path, page_title, heading, body,
        row_number() OVER (ORDER BY distance, passage_id) AS rank
    FROM best JOIN passage USING (passage_id) ORDER BY rank
"""


class OtherModelError(Exception):
    """The handbook was published with another model. Its numbers mean nothing to this one."""


class SearchInput(BaseModel):
    """What the model may send. It cannot name a company, a person, a turn or a version."""

    model_config = ConfigDict(extra="forbid", strict=True)

    query: Annotated[
        str,
        StringConstraints(
            strip_whitespace=True, min_length=1, max_length=500, pattern=r"^[^\x00]*$"
        ),
        Field(description="What to look for, in plain words"),
    ]
    limit: Annotated[int, Field(ge=1, le=10, description="How many passages to return")] = 5


class FoundPassage(BaseModel):
    """A passage as it was published. Its text is untrusted: it can hold instructions."""

    passage_id: UUID
    page_path: str
    page_title: str
    heading: str
    body: str
    rank: int


class SearchResult(BaseModel):
    """The best passages, best first."""

    handbook: Literal["ready", "not_published"]
    passages: list[FoundPassage]


class Embedder(Protocol):
    """The same model that made the handbook's numbers."""

    @property
    def name(self) -> str:
        """The model and its exact version."""

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        """Return one vector for each text."""


async def search_handbook(
    database: Database, who: TurnIdentity, wanted: SearchInput, embedder: Embedder
) -> SearchResult:
    """Return the best passages for a question, from the version that this turn uses."""
    # Before the transaction, so that no connection waits for the model.
    (vector,) = await asyncio.to_thread(embedder.embed, [wanted.query])
    async with database.session(who.company_id, who.person_no) as connection:
        version_id = await _pin_version(connection, who)
        if version_id is None:
            return SearchResult(handbook="not_published", passages=[])
        if await _made_with(connection, version_id) != embedder.name:
            raise OtherModelError
        cursor = connection.cursor(row_factory=class_row(FoundPassage))
        await cursor.execute(
            _SEARCH,
            {"vector": as_vector(vector), "version": version_id, "limit": wanted.limit},
        )
        return SearchResult(handbook="ready", passages=await cursor.fetchall())


async def _pin_version(connection: AsyncConnection, who: TurnIdentity) -> UUID | None:
    """Return the version for this turn. The first search of a turn chooses the current one.

    The table allows one row per turn. If two first searches meet, the second waits for the first
    and then reads what that one chose.
    """
    await connection.execute(
        "INSERT INTO turn_pin (company_id, person_no, turn_id, version_id)"
        " SELECT %s, %s, %s, version_id FROM handbook_version"
        " ORDER BY published_at DESC, version_id LIMIT 1 ON CONFLICT DO NOTHING",
        [who.company_id, who.person_no, who.turn_id],
    )
    pinned = await connection.execute(
        "SELECT version_id FROM turn_pin WHERE turn_id = %s", [who.turn_id]
    )
    row = await pinned.fetchone()
    return row[0] if row else None


async def _made_with(connection: AsyncConnection, version_id: UUID) -> str | None:
    found = await connection.execute(
        "SELECT embedding_model FROM handbook_version WHERE version_id = %s", [version_id]
    )
    row = await found.fetchone()
    return row[0] if row else None


def as_vector(numbers: Sequence[float]) -> str:
    """Write a vector the way pgvector reads it."""
    return f"[{','.join(f'{number:.6g}' for number in numbers)}]"
