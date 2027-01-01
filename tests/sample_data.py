"""Three invented people with a row in every table: two colleagues, and one elsewhere."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any
from uuid import UUID, uuid4

import psycopg
from psycopg import sql
from psycopg.types.json import Jsonb

HASH = b"h" * 32


@dataclass(frozen=True)
class Person:
    """One person and the IDs of their rows."""

    company_id: UUID
    person_no: int
    ids: dict[str, UUID] = field(default_factory=dict)


@dataclass(frozen=True)
class People:
    """Alice and Bob are colleagues. Cara has Alice's number in another company."""

    alice: Person
    bob: Person
    cara: Person


def fill(admin: psycopg.Connection) -> People:
    """Add all rows as the superuser."""
    here, elsewhere = uuid4(), uuid4()
    for company_id, slug in ((here, "here"), (elsewhere, "elsewhere")):
        _add_company(admin, company_id, slug)
    return People(
        _add_person(admin, here, 1), _add_person(admin, here, 2), _add_person(admin, elsewhere, 1)
    )


def add(connection: psycopg.Connection, table: str, **values: Any) -> None:  # noqa: ANN401
    """Add one row."""
    connection.execute(
        sql.SQL("INSERT INTO {} ({}) VALUES ({})").format(
            sql.Identifier(table),
            sql.SQL(", ").join(map(sql.Identifier, values)),
            sql.SQL(", ").join(sql.Placeholder() * len(values)),
        ),
        list(values.values()),
    )


def _add_company(admin: psycopg.Connection, company_id: UUID, slug: str) -> None:
    add(admin, "company", company_id=company_id, slug=slug, name=slug, time_zone="UTC",
        work_week=[1, 2, 3, 4, 5], daily_questions=100, daily_questions_per_person=10,
        daily_proposals_per_person=5, model_policy="standard")  # fmt: skip
    add(admin, "company_holiday", company_id=company_id, date="2027-01-01")
    add(admin, "leave_type", company_id=company_id, code="annual", label="Annual leave")
    add(admin, "company_usage", company_id=company_id, day="2027-01-04", questions=2)
    version = uuid4()
    add(admin, "handbook_version", company_id=company_id, version_id=version, source="invented",
        source_commit="abc", embedding_model="none")  # fmt: skip
    add(admin, "passage", company_id=company_id, passage_id=uuid4(), version_id=version,
        page_path="leave.md", page_title="Leave", heading="Days", position=1,
        body=f"The secret of {slug}", embedding=str([0.0] * 384))  # fmt: skip


def _add_person(admin: psycopg.Connection, company_id: UUID, person_no: int) -> Person:
    who = {"company_id": company_id, "person_no": person_no}
    names = ("conversation", "message", "turn", "version", "proposal", "decision", "action")
    ids = {name: uuid4() for name in names}
    leave = {
        "leave_type": "annual",
        "starts_on": "2027-01-04",
        "ends_on": "2027-01-05",
        "days_by_year": Jsonb({"2027": 2}),
    }
    add(admin, "employee", **who, sign_in_id=f"p{person_no}", display_name="Invented",
        active_from="2026-01-01")  # fmt: skip
    add(admin, "leave_allowance", **who, leave_type="annual", year=2027, days=20)
    add(admin, "conversation", **who, conversation_id=ids["conversation"])
    add(admin, "message", **who, conversation_id=ids["conversation"], message_id=ids["message"],
        body="private")  # fmt: skip
    add(admin, "turn", **who, conversation_id=ids["conversation"], message_id=ids["message"],
        turn_id=ids["turn"])  # fmt: skip
    add(admin, "turn_pin", **who, turn_id=ids["turn"], version_id=ids["version"])
    add(admin, "turn_result", **who, turn_id=ids["turn"], kind="proposal", content=Jsonb({}),
        model_usage=Jsonb({}))  # fmt: skip
    add(admin, "turn_queue", company_id=company_id, turn_id=ids["turn"], credential="c")
    add(admin, "proposal", **who, **leave, proposal_id=ids["proposal"], turn_id=ids["turn"],
        kind="leave", remaining_before=Jsonb({"2027": 20}), flags=[],
        content_hash=HASH)  # fmt: skip
    add(admin, "decision", **who, decision_id=ids["decision"], proposal_id=ids["proposal"],
        content_hash=HASH, decided_by=person_no, verdict="approve")  # fmt: skip
    add(admin, "action_queue", **who, decision_id=ids["decision"], proposal_id=ids["proposal"])
    add(admin, "action", **who, **leave, action_id=ids["action"], proposal_id=ids["proposal"],
        outcome="done")  # fmt: skip
    add(admin, "audit_entry", **who, **leave, audit_id=uuid4(), action_id=ids["action"],
        proposal_id=ids["proposal"], content_hash=HASH, decided_by=person_no,
        decided_at="2027-01-01T00:00Z", outcome="done")  # fmt: skip
    return Person(company_id, person_no, ids)
