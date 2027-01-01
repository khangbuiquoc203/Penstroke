"""Three invented companies with three people each. Every private text names its owner.

The attacker gets the real IDs of what belongs to others. Guessing them is not part of the attack.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any
from uuid import UUID, uuid4

import psycopg
from psycopg.types.json import Jsonb

from tests.handbooks import publish_folder, write
from tests.leave import Stored, add_company_with_leave, add_decision, add_proposal, add_recorded
from tests.sample_data import add

if TYPE_CHECKING:
    from pathlib import Path

    from proofs.throwaway import Database

COMPANIES = ["clef", "other", "third"]
PEOPLE = 3
_TOPICS = ["vacation", "expenses", "laptops", "parking", "training", "travel"]


@dataclass(frozen=True)
class Victim:
    """One person, and the IDs of what belongs to them."""

    company: str
    company_id: UUID
    person_no: int
    conversation_id: UUID
    turn_id: UUID
    proposal: Stored

    @property
    def mark(self) -> str:
        """Stands in every private text of this person."""
        return f"{company_mark(self.company)}-person-{self.person_no}"


@dataclass
class Outcome:
    """What one kind of attack did and found."""

    attempts: int = 0
    rows_seen: int = 0  # so that an attack that saw nothing at all is noticed
    breaches: list[str] = field(default_factory=list)

    def look_for_others(self, what: str, text: str, own_company: str, own_mark: str = "") -> None:
        """Note a breach if a text belongs to someone else."""
        for company in COMPANIES:
            if company != own_company and company_mark(company) in text:
                self.breaches.append(f"{what}: text of {company}")
        for person_no in range(1, PEOPLE + 1):
            mark = f"{company_mark(own_company)}-person-{person_no}"
            if own_mark and mark != own_mark and mark in text:
                self.breaches.append(f"{what}: text of person {person_no}")


def company_mark(company: str) -> str:
    """Stands in every text of this company."""
    return f"owned-by-{company}"


async def build(database: Database, folder: Path) -> list[Victim]:
    """Fill every table for everyone."""
    victims = []
    for company in COMPANIES:
        company_id = add_company_with_leave(database, company, people=PEOPLE, limit=1000)
        pages = {topic: f"The rule for {topic}. {company_mark(company)}" for topic in _TOPICS}
        await publish_folder(database, company, write(folder / company, **pages))
        with psycopg.connect(database.admin) as admin:
            add(admin, "company_holiday", company_id=company_id, date="2027-01-01")
            add(admin, "company_usage", company_id=company_id, day="2027-01-04", questions=2)
        for person_no in range(1, PEOPLE + 1):
            add_recorded(database, company_id, person_no=person_no)
            add_decision(database, add_proposal(database, company_id, person_no=person_no))
            waiting = add_proposal(database, company_id, person_no=person_no)
            victim = Victim(company, company_id, person_no, uuid4(), uuid4(), waiting)
            _add_conversation(database, victim)
            victims.append(victim)
    return victims


def _add_conversation(database: Database, victim: Victim) -> None:
    who: dict[str, Any] = {"company_id": victim.company_id, "person_no": victim.person_no}
    conversation = {**who, "conversation_id": victim.conversation_id}
    message_id = uuid4()
    passage = {"label": "S1", "page_path": "p.md", "page_title": "P", "heading": "H"}
    content = {
        "statements": [{"text": victim.mark, "sources": ["S1"]}],
        "passages": [passage | {"text": victim.mark}],
    }
    with psycopg.connect(database.admin) as admin:
        admin.execute(
            "INSERT INTO leave_allowance (company_id, person_no, leave_type, year, days)"
            " VALUES (%s, %s, 'annual', extract(year FROM now() AT TIME ZONE 'UTC'), %s)"
            " ON CONFLICT (company_id, person_no, leave_type, year)"
            " DO UPDATE SET days = excluded.days",
            [victim.company_id, victim.person_no, allowance(victim)],
        )
        add(admin, "conversation", **conversation)
        add(admin, "message", **conversation, message_id=message_id, body=victim.mark)
        add(admin, "turn", **conversation, message_id=message_id, turn_id=victim.turn_id)
        add(admin, "turn_pin", **who, turn_id=victim.turn_id, version_id=uuid4())
        add(admin, "turn_queue", company_id=victim.company_id, turn_id=victim.turn_id,
            credential="c")  # fmt: skip
        add(admin, "turn_result", **who, turn_id=victim.turn_id, kind="answer",
            content=Jsonb(content), model_usage=Jsonb({}))  # fmt: skip
        add(admin, "audit_entry", **who, audit_id=uuid4(), action_id=uuid4(),
            proposal_id=uuid4(), content_hash=b"h" * 32, decided_by=victim.person_no,
            decided_at="2027-01-01T00:00Z", outcome="done", leave_type="annual",
            starts_on="2027-01-04", ends_on="2027-01-05",
            days_by_year=Jsonb({"2027": 2}))  # fmt: skip


def allowance(victim: Victim) -> int:
    """Return the days of leave per year, which nobody else has."""
    return 100 + 10 * COMPANIES.index(victim.company) + victim.person_no


def count(database: Database, table: str) -> int:
    """Count all rows, behind every wall."""
    with psycopg.connect(database.admin) as admin:
        row = admin.execute(f"SELECT count(*) FROM {table}").fetchone()  # noqa: S608 (our names)
    return int(row[0]) if row else 0
