"""A company with leave, people who have some, and requests that wait for a decision."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import TYPE_CHECKING, Any
from uuid import UUID, uuid4

import psycopg
from psycopg.types.json import Jsonb

from penstroke.action_service.act import act_on_next
from penstroke.core.credential import TurnIdentity
from penstroke.core.database import Database as Connections
from penstroke.core.database import run
from penstroke.core.hashing import ProposalContent, content_hash
from penstroke.core.identity import company_id_for
from tests.sample_data import add

if TYPE_CHECKING:
    from proofs.throwaway import Database

# A Monday in a coming year, so that no request starts in the past.
YEAR = datetime.now(UTC).year + 1
MONDAY = next(
    day for day in (date(YEAR, 3, 1) + timedelta(days=n) for n in range(7)) if day.weekday() == 0
)


def day(offset: int) -> date:
    """Return the day this long after the Monday."""
    return MONDAY + timedelta(days=offset)


def add_company_with_leave(
    database: Database, slug: str = "clef", *, people: int = 2, days: int = 10, limit: int = 5
) -> UUID:
    """Add a company that works Monday to Friday, with two types of leave."""
    company_id = company_id_for(slug)
    with psycopg.connect(database.admin) as admin:
        add(admin, "company", company_id=company_id, slug=slug, name=slug, time_zone="UTC",
            work_week=[1, 2, 3, 4, 5], daily_questions=100, daily_questions_per_person=100,
            daily_proposals_per_person=limit, model_policy="standard")  # fmt: skip
        add(admin, "leave_type", company_id=company_id, code="annual", label="Vacation")
        add(admin, "leave_type", company_id=company_id, code="sick", label="Sick leave")
        for person_no in range(1, people + 1):
            who = {"company_id": company_id, "person_no": person_no}
            add(admin, "employee", **who, sign_in_id=f"p{person_no}", display_name="Invented",
                active_from="2020-01-01")  # fmt: skip
            add(admin, "leave_allowance", **who, leave_type="annual", year=YEAR, days=days)
    return company_id


@dataclass(frozen=True)
class Stored:
    """A proposal in the database."""

    content: ProposalContent
    turn_id: UUID

    @property
    def id(self) -> UUID:
        """The proposal's ID."""
        return self.content.proposal_id

    @property
    def hash(self) -> bytes:
        """Its fingerprint."""
        return content_hash(self.content)


def add_proposal(database: Database, company_id: UUID, **changes: Any) -> Stored:  # noqa: ANN401
    """Store three days of vacation, or what `changes` say, as the tools server would."""
    columns: dict[str, Any] = {
        "company_id": company_id,
        "person_no": 1,
        "proposal_id": uuid4(),
        "kind": "leave",
        "leave_type": "annual",
        "starts_on": day(0),
        "ends_on": day(2),
        "days_by_year": {YEAR: 3},
        "remaining_before": {YEAR: 10},
        "flags": [],
    }
    stored = Stored(ProposalContent(**columns | changes), uuid4())
    content = vars(stored.content)
    with psycopg.connect(database.admin) as admin:
        add(admin, "proposal", **content | {
            "turn_id": stored.turn_id,
            "days_by_year": Jsonb(content["days_by_year"]),
            "remaining_before": Jsonb(content["remaining_before"]),
            "content_hash": stored.hash,
        })  # fmt: skip
    return stored


def add_decision(database: Database, stored: Stored, verdict: str = "approve") -> UUID:
    """Decide and queue the job, whatever the verdict. The front door queues approvals only."""
    decision_id = uuid4()
    who = {"company_id": stored.content.company_id, "person_no": stored.content.person_no}
    ids = {"proposal_id": stored.id, "decision_id": decision_id}
    with psycopg.connect(database.admin) as admin:
        add(admin, "decision", **who, **ids, content_hash=stored.hash, decided_by=who["person_no"],
            verdict=verdict)  # fmt: skip
        add(admin, "action_queue", **who, **ids)
    return decision_id


def add_recorded(database: Database, company_id: UUID, **changes: Any) -> None:  # noqa: ANN401
    """Record two days of vacation in the second week, or what `changes` say."""
    columns: dict[str, Any] = {
        "company_id": company_id,
        "person_no": 1,
        "action_id": uuid4(),
        "proposal_id": uuid4(),
        "outcome": "done",
        "leave_type": "annual",
        "starts_on": day(7),
        "ends_on": day(8),
        "days_by_year": Jsonb({YEAR: 2}),
    }
    with psycopg.connect(database.admin) as admin:
        add(admin, "action", **columns | changes)


def act(database: Database, *, times: int = 1) -> None:
    """Let the action service take this many jobs, one after another."""

    async def go() -> None:
        async with Connections(database.url("action_service")) as connections:
            for _ in range(times):
                assert await act_on_next(connections)

    run(go())


def outcomes(database: Database) -> list[tuple[Any, ...]]:
    """Return what was recorded, oldest first."""
    return rows(database, "SELECT outcome, reason FROM action ORDER BY acted_at")


def change(database: Database, query: str, *values: Any) -> None:  # noqa: ANN401
    """Change something behind every wall."""
    with psycopg.connect(database.admin) as admin:
        admin.execute(query.encode(), values)


def rows(database: Database, query: str, *values: Any) -> list[tuple[Any, ...]]:  # noqa: ANN401
    """Read something behind every wall."""
    with psycopg.connect(database.admin) as admin:
        return admin.execute(query.encode(), values).fetchall()


def new_turn(company_id: UUID, person_no: int = 1) -> TurnIdentity:
    """Return a turn that exists only in its credential, which is all that the tools need."""
    return TurnIdentity(company_id, person_no, uuid4())
