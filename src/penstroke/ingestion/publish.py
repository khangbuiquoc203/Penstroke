"""Save a new handbook version, complete or not at all."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol
from uuid import UUID, uuid4

from penstroke.core.errors import RefusedError
from penstroke.core.identity import company_id_for
from penstroke.embedding.embed import LocalEmbedder
from penstroke.ingestion.read import Page, read_pages
from penstroke.ingestion.split import Passage, split

if TYPE_CHECKING:
    from collections.abc import Sequence
    from pathlib import Path

    from penstroke.core.database import Database


class Embedder(Protocol):
    """Turns text into numbers that are close together for texts with a similar meaning."""

    @property
    def name(self) -> str:
        """The model and its exact version."""

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        """Return one vector for each text."""


@dataclass(frozen=True)
class Published:
    """What was saved."""

    version_id: UUID
    pages: int
    passages: int


async def publish(
    database: Database,
    slug: str,
    folder: Path,
    embedder: Embedder | None = None,
    *,
    commit: str | None = None,
) -> Published:
    """Publish a folder of pages. Later turns use it; turns in progress keep their version.

    `commit` names the source. Without it, a fingerprint of the pages is used.
    """
    company_id = company_id_for(slug)
    async with database.session(company_id) as connection:
        found = await connection.execute("SELECT slug FROM company")
        if await found.fetchone() is None:
            problem = f"There is no company {slug}. Add it first"
            raise RefusedError(problem)
    pages = read_pages(folder)
    passages = [passage for page in pages for passage in split(page)]
    if not passages:
        problem = f"{folder} has pages, but no text"
        raise RefusedError(problem)
    # The slow part comes first, so the transaction is short and a crash here leaves nothing.
    embedder = embedder or LocalEmbedder()
    vectors = embedder.embed([passage.search_text for passage in passages])
    version_id = uuid4()
    async with database.session(company_id) as connection:
        # One at a time per company, so the last one to finish is the one in use.
        await connection.execute(
            "SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))", [f"publish {company_id}"]
        )
        await connection.execute(
            "INSERT INTO handbook_version (company_id, version_id, source, source_commit,"
            " embedding_model) VALUES (%s, %s, %s, %s, %s)",
            [company_id, version_id, folder.name, commit or _fingerprint(pages), embedder.name],
        )
        await connection.cursor().executemany(
            "INSERT INTO passage (company_id, version_id, passage_id, page_path, page_title,"
            " heading, position, body, embedding) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)",
            [
                (company_id, version_id, uuid4(), *_columns(passage), as_vector(vector))
                for passage, vector in zip(passages, vectors, strict=True)
            ],
        )
    return Published(version_id, len(pages), len(passages))


def _columns(passage: Passage) -> tuple[str, str, str, int, str]:
    return (
        passage.page_path,
        passage.page_title,
        passage.heading,
        passage.position,
        passage.body,
    )


def as_vector(numbers: Sequence[float]) -> str:
    """Write a vector the way pgvector reads it."""
    return f"[{','.join(f'{number:.6g}' for number in numbers)}]"


def _fingerprint(pages: list[Page]) -> str:
    whole = hashlib.sha256()
    for page in pages:
        whole.update(repr((page.path, sorted(page.header.items()), page.text)).encode())
    return f"sha256:{whole.hexdigest()}"
