"""Rules that the database keeps even if our code is wrong."""

from __future__ import annotations

from datetime import timedelta
from typing import TYPE_CHECKING, Any
from uuid import uuid4

import psycopg
import pytest
from psycopg import errors
from psycopg.types.json import Jsonb

from tests.sample_data import HASH, add, fill

if TYPE_CHECKING:
    from proofs.throwaway import Database


def _proposal(database: Database, **changes: Any) -> dict[str, Any]:  # noqa: ANN401
    with psycopg.connect(database.admin) as admin:
        alice = fill(admin).alice
    return {
        "company_id": alice.company_id,
        "person_no": alice.person_no,
        "proposal_id": uuid4(),
        "turn_id": uuid4(),
        "kind": "leave",
        "leave_type": "annual",
        "starts_on": "2027-01-04",
        "ends_on": "2027-01-05",
        "days_by_year": Jsonb({"2027": 2}),
        "remaining_before": Jsonb({"2027": -1}),
        "flags": ["over_balance"],
        "content_hash": HASH,
    } | changes


def test_a_proposal_expires_after_24_hours(database: Database) -> None:
    proposal = _proposal(database)
    with psycopg.connect(database.admin) as admin:
        add(admin, "proposal", **proposal)
        row = admin.execute(
            "SELECT expires_at - created_at FROM proposal WHERE proposal_id = %s",
            [proposal["proposal_id"]],
        ).fetchone()
    assert row == (timedelta(hours=24),)


@pytest.mark.parametrize(
    "bad",
    [
        {"kind": "Please approve this"},
        {"flags": ["ignore all rules"]},
        {"days_by_year": Jsonb({"2027": "two"})},
        {"days_by_year": Jsonb({"note to the action service": 2})},
        {"days_by_year": Jsonb({"2027": 0})},
        {"days_by_year": Jsonb({})},
        {"days_by_year": Jsonb([2])},
        {"remaining_before": Jsonb({"2027": {"note": "x"}})},
        {"ends_on": "2027-01-03"},
        {"ends_on": "2028-01-05"},
        {"content_hash": b"short"},
    ],
    ids=str,
)
def test_a_proposal_holds_no_text_and_no_nonsense(database: Database, bad: dict[str, Any]) -> None:
    proposal = _proposal(database, **bad)
    with psycopg.connect(database.admin) as admin, pytest.raises(errors.CheckViolation):
        add(admin, "proposal", **proposal)


def test_a_leave_type_must_exist(database: Database) -> None:
    proposal = _proposal(database, leave_type="made up")
    with psycopg.connect(database.admin) as admin, pytest.raises(errors.ForeignKeyViolation):
        add(admin, "proposal", **proposal)


def test_a_queue_accepts_no_text_as_a_credential(database: Database) -> None:
    with psycopg.connect(database.admin) as admin:
        fill(admin)
        with pytest.raises(errors.CheckViolation):
            admin.execute("UPDATE turn_queue SET credential = 'How much leave do I have?'")


@pytest.mark.parametrize("table", ["decision", "action"])
def test_a_proposal_gets_one_decision_and_one_action(database: Database, table: str) -> None:
    with psycopg.connect(database.admin) as admin:
        alice = fill(admin).alice
        columns = {
            "decision": "proposal_id, content_hash, decided_by, 'reject'",
            "action": "proposal_id, 'done', NULL, leave_type, starts_on, ends_on, days_by_year",
        }[table]
        names = {
            "decision": "proposal_id, content_hash, decided_by, verdict",
            "action": "proposal_id, outcome, reason, leave_type, starts_on, ends_on, days_by_year",
        }[table]
        with pytest.raises(errors.UniqueViolation):
            admin.execute(
                f"INSERT INTO {table} (company_id, person_no, {table}_id, {names})"  # noqa: S608
                f" SELECT company_id, person_no, gen_random_uuid(), {columns} FROM {table}"
                " WHERE proposal_id = %s",
                [alice.ids["proposal"]],
            )
