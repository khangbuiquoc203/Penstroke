"""Small invented handbooks, and companies to publish them for."""

from __future__ import annotations

from typing import TYPE_CHECKING
from uuid import UUID, uuid4

import psycopg

from penstroke.core.credential import TurnIdentity
from penstroke.core.database import Database as Connections
from penstroke.core.identity import company_id_for
from penstroke.ingestion.publish import Published, publish
from proofs.fake_embedding import FakeEmbedder
from tests.sample_data import add

if TYPE_CHECKING:
    from pathlib import Path

    from proofs.throwaway import Database


def write(folder: Path, **pages: str) -> Path:
    """Write pages. Each name becomes a file, and its first heading."""
    folder.mkdir(parents=True, exist_ok=True)
    for name, text in pages.items():
        (folder / f"{name}.md").write_text(f"# {name.title()}\n\n{text}\n", encoding="utf-8")
    return folder


def add_company(database: Database, slug: str) -> UUID:
    """Add a company without going through the operator command."""
    company_id = company_id_for(slug)
    with psycopg.connect(database.admin) as admin:
        add(admin, "company", company_id=company_id, slug=slug, name=slug, time_zone="UTC",
            work_week=[1], daily_questions=9, daily_questions_per_person=9,
            daily_proposals_per_person=9, model_policy="standard")  # fmt: skip
    return company_id


async def publish_folder(database: Database, slug: str, folder: Path) -> Published:
    """Publish with the ingestion account and the stand-in model."""
    async with Connections(database.url("ingestion"), size=1) as connections:
        return await publish(connections, slug, folder, FakeEmbedder())


def start_turn(database: Database, company_id: UUID, person_no: int = 1) -> TurnIdentity:
    """Add a conversation with one question, as the front door will."""
    who = TurnIdentity(company_id, person_no, uuid4())
    rows = {"company_id": company_id, "person_no": person_no, "conversation_id": uuid4()}
    with psycopg.connect(database.admin) as admin:
        add(admin, "conversation", **rows)
        rows["message_id"] = uuid4()
        add(admin, "message", **rows, body="?")
        add(admin, "turn", **rows, turn_id=who.turn_id)
    return who
