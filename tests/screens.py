"""Every screen that an employee can see, as stored rows: each outcome, each status of a card."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from typing import TYPE_CHECKING, Any
from uuid import UUID, uuid4

import psycopg
from psycopg.types.json import Jsonb

from penstroke.test_sign_in.app import Person
from tests.leave import (
    YEAR,
    Stored,
    add_company_with_leave,
    add_decision,
    add_proposal,
    change,
    day,
)
from tests.sample_data import add

if TYPE_CHECKING:
    from proofs.throwaway import Database

PEOPLE = [Person("clef", 1, "Ada Rivers"), Person("clef", 2, "Ben Okoro")]
PASSAGES = [
    {
        "label": "S1",
        "page_path": "benefits/vacation.md",
        "page_title": "Vacation and sick leave",
        "heading": "Vacation",
        "text": "Everyone gets 15 days of paid vacation a year.\n\nIt grows by 1.25 days a month.",
    },
    {
        "label": "S2",
        "page_path": "benefits/holidays.md",
        "page_title": "Public holidays",
        "heading": "",
        "text": "The office is closed on public holidays. They do not count as vacation.",
    },
]
STATEMENTS = [
    {"text": "You get 15 days of paid vacation each year.", "sources": ["S1"]},
    {"text": "Public holidays do not count as vacation.", "sources": ["S1", "S2"]},
]
QUESTIONS = [
    "Could I have three days in March?",
    "I want three weeks off.",
    "Vacation over New Year, please.",
    "Monday to Wednesday off, please.",
    "I am going to the mountains.",
    "My sister gets married.",
    "A few days at the end of the month.",
    "Three days to paint the kitchen.",
]
BALANCE = {
    "year": YEAR,
    "balances": [
        {"label": "Vacation", "allowance": 15, "remaining": 12},
        {"label": "Sick leave", "allowance": 5, "remaining": 5},
    ],
}
OUTCOMES: dict[str, tuple[str, str | None, dict[str, Any]]] = {
    "answer": ("How many vacation days do I get?", "answer",
               {"statements": STATEMENTS, "passages": PASSAGES}),
    "answer with balance": ("How many days do I have left?", "answer",
                            {"statements": STATEMENTS[:1], "passages": PASSAGES[:1],
                             "balance": BALANCE, "left_out": True}),
    "passages_only": ("Do holidays count as vacation?", "passages_only", {"passages": PASSAGES}),
    "needs_details": ("I need some time off.", "needs_details",
                      {"question_back": "What are the first and the last day?"}),
    "limit_reached": ("Another week in May, please.", "limit_reached",
                      {"next_possible_on": f"{date(YEAR, 1, 2)}"}),
    "not_found": ("Is there a company choir?", "not_found", {"reason": "no_answer"}),
    "no_handbook": ("Where is the office?", "no_handbook", {}),
    "failed": ("What is the dress code?", "failed", {}),
    "working": ("Who pays for my train ticket?", None, {}),
}  # fmt: skip


def add_turn(  # noqa: PLR0913 (most are optional)
    database: Database,
    company_id: UUID,
    question: str,
    kind: str | None,
    content: dict[str, Any],
    *,
    person_no: int = 1,
    asked_at: datetime | None = None,
    conversation_id: UUID | None = None,
    turn_id: UUID | None = None,
) -> str:
    """Store a question with its result, and return the address of its conversation."""
    asked_at = asked_at or datetime.now(UTC)
    who = {"company_id": company_id, "person_no": person_no}
    talk = {**who, "conversation_id": conversation_id or uuid4()}
    message_id, turn_id = uuid4(), turn_id or uuid4()
    with psycopg.connect(database.admin) as admin:
        if conversation_id is None:
            add(admin, "conversation", **talk, created_at=asked_at)
        add(admin, "message", **talk, message_id=message_id, body=question, created_at=asked_at)
        add(admin, "turn", **talk, turn_id=turn_id, message_id=message_id, created_at=asked_at)
        if kind is None:  # taken by a worker that never answers
            add(admin, "turn_queue", company_id=company_id, turn_id=turn_id, credential="x",
                leased_until=asked_at + timedelta(days=1))  # fmt: skip
        else:
            add(admin, "turn_result", **who, turn_id=turn_id, kind=kind, content=Jsonb(content),
                model_usage=Jsonb([]))  # fmt: skip
    return f"/conversations/{talk['conversation_id']}"


def add_card(database: Database, company_id: UUID, status: str, **changes: Any) -> Stored:  # noqa: ANN401
    """Store a proposal in this status: proposed, expired, approved, rejected, done or a reason."""
    stored = add_proposal(database, company_id, **changes)
    if status == "expired":
        change(database, "UPDATE proposal SET expires_at = now() - interval '1 minute' "
               "WHERE proposal_id = %s", stored.id)  # fmt: skip
    elif status != "proposed":
        add_decision(database, stored, "reject" if status == "rejected" else "approve")
        # Taken from the queue, so that no action service changes what the screen shows.
        change(database, "DELETE FROM action_queue WHERE proposal_id = %s", stored.id)
    if status not in {"proposed", "expired", "approved", "rejected"}:
        content = stored.content
        with psycopg.connect(database.admin) as admin:
            add(admin, "action", company_id=company_id, person_no=content.person_no,
                action_id=uuid4(), proposal_id=stored.id,
                outcome="done" if status == "done" else "refused",
                reason=None if status == "done" else status, leave_type=content.leave_type,
                starts_on=content.starts_on, ends_on=content.ends_on,
                days_by_year=Jsonb(content.days_by_year))  # fmt: skip
    return stored


def add_every_screen(database: Database, name: str = "Clef Coffee") -> dict[str, str]:
    """Fill a database, and return the address of each screen by its name."""
    company_id = add_company_with_leave(database)
    change(database, "UPDATE company SET name = %s", name)
    found = {
        label: add_turn(database, company_id, question, kind, content)
        for label, (question, kind, content) in OUTCOMES.items()
    }
    across = {
        "starts_on": date(YEAR, 12, 30),
        "ends_on": date(YEAR + 1, 1, 5),
        "days_by_year": {YEAR: 2, YEAR + 1: 3},
        "remaining_before": {YEAR: 3, YEAR + 1: 15},
        "flags": ["uses_most_of_balance"],
    }
    long = {
        "ends_on": day(18),
        "days_by_year": {YEAR: 15},
        "flags": ["over_balance", "long_absence"],
    }
    cards: dict[str, tuple[str, dict[str, Any]]] = {
        "card proposed": ("proposed", {}),
        "card with warnings": ("proposed", long),
        "card across years": ("proposed", across),
        "card expired": ("expired", {}),
        "card approved": ("approved", {}),
        "card rejected": ("rejected", {}),
        "card done": ("done", {"starts_on": day(28), "ends_on": day(30)}),
        "card refused": ("overlap", {}),
    }
    for number, (label, (status, changes)) in enumerate(cards.items()):
        stored = add_card(database, company_id, status, **changes)
        content = {"proposal_id": str(stored.id)}
        question = QUESTIONS[number]
        found[label] = add_turn(
            database, company_id, question, "proposal", content, turn_id=stored.turn_id
        )
    return found
