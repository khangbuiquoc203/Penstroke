"""Nothing is recorded without a person's decision on exactly the stored content."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any
from uuid import uuid4

import psycopg
import pytest
from psycopg import errors

from tests.leave import (
    act,
    add_company_with_leave,
    add_decision,
    add_proposal,
    change,
    outcomes,
    rows,
)

if TYPE_CHECKING:
    from uuid import UUID

    from proofs.throwaway import Database

_QUEUE = (
    "INSERT INTO action_queue (company_id, person_no, proposal_id, decision_id)"
    " VALUES (%s, %s, %s, %s)"
)
_DECIDE = (
    "INSERT INTO decision (company_id, person_no, decision_id, proposal_id, content_hash,"
    " decided_by, verdict) VALUES (%s, %s, %s, %s, %s, %s, 'approve')"
)


@pytest.fixture
def clef(database: Database) -> UUID:
    """Return a company. Its neighbour has the same people."""
    add_company_with_leave(database, "other")
    return add_company_with_leave(database)


def _as_front_door(database: Database, company_id: UUID, person_no: int, *steps: Any) -> None:  # noqa: ANN401
    """Do what a faulty or hostile front door could do with its own account."""
    with psycopg.connect(database.account("front_door")) as door:
        door.execute("SELECT set_config('penstroke.company_id', %s, true)", [str(company_id)])
        door.execute("SELECT set_config('penstroke.person_no', %s, true)", [str(person_no)])
        for query, values in steps:
            door.execute(query, values)


@pytest.mark.parametrize("decision", ["missing", "invented"])
def test_a_job_needs_a_saved_decision(database: Database, clef: UUID, decision: str) -> None:
    stored = add_proposal(database, clef)
    decision_id = uuid4()
    if decision == "missing":
        change(database, "DELETE FROM decision")
    with pytest.raises(errors.ForeignKeyViolation):
        _as_front_door(database, clef, 1, (_QUEUE, [clef, 1, stored.id, decision_id]))
    assert rows(database, "SELECT FROM action_queue") == []


def test_a_decision_on_other_content_is_impossible(database: Database, clef: UUID) -> None:
    stored = add_proposal(database, clef)
    values = [clef, 1, uuid4(), stored.id, b"x" * 32, 1]
    with pytest.raises(errors.ForeignKeyViolation):
        _as_front_door(database, clef, 1, (_DECIDE, values))


def test_nobody_can_decide_for_a_colleague_or_a_neighbour(database: Database, clef: UUID) -> None:
    stored = add_proposal(database, clef)
    colleague = [clef, 2, uuid4(), stored.id, stored.hash, 2]
    with pytest.raises(errors.ForeignKeyViolation):
        _as_front_door(database, clef, 2, (_DECIDE, colleague))
    as_owner = [clef, 1, uuid4(), stored.id, stored.hash, 1]
    with pytest.raises(errors.InsufficientPrivilege):  # the wall
        _as_front_door(database, clef, 2, (_DECIDE, as_owner))
    (other,) = rows(database, "SELECT company_id FROM company WHERE slug = 'other'")
    neighbour = [other[0], 1, uuid4(), stored.id, stored.hash, 1]
    with pytest.raises(errors.ForeignKeyViolation):
        _as_front_door(database, other[0], 1, (_DECIDE, neighbour))
    assert rows(database, "SELECT FROM decision") == []


def test_a_rejection_that_is_queued_by_mistake_records_no_leave(
    database: Database, clef: UUID
) -> None:
    add_decision(database, add_proposal(database, clef), verdict="reject")
    act(database)
    assert outcomes(database) == [("refused", "rejected_or_missing_decision")]


def test_a_decision_after_the_end_is_refused(database: Database, clef: UUID) -> None:
    stored = add_proposal(database, clef)
    add_decision(database, stored)
    change(database, "UPDATE proposal SET expires_at = (SELECT decided_at FROM decision)")
    act(database)
    assert outcomes(database) == [("refused", "expired")]


def test_a_decision_in_time_counts_even_if_the_service_is_late(
    database: Database, clef: UUID
) -> None:
    add_decision(database, add_proposal(database, clef))
    change(database, "UPDATE proposal SET created_at = now() - interval '3 days',"
           " expires_at = now() - interval '2 days'")  # fmt: skip
    change(database, "UPDATE decision SET decided_at = now() - interval '2 days 1 minute'")
    act(database)
    assert outcomes(database) == [("done", None)]


@pytest.mark.parametrize(
    "edit",
    [
        "ends_on = ends_on + 1",
        "days_by_year = '{\"2027\": 1}'",
        "leave_type = 'sick'",
        "flags = '{long_absence}'",
    ],
)
def test_content_that_was_edited_behind_every_wall_is_noticed(
    database: Database, clef: UUID, edit: str
) -> None:
    add_decision(database, add_proposal(database, clef))
    change(database, f"UPDATE proposal SET {edit}")  # noqa: S608
    act(database)
    assert outcomes(database) == [("refused", "content_mismatch")]
