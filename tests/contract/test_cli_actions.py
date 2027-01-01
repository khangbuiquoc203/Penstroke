"""The operator command for confirmed requests that could not be recorded."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, Any
from uuid import uuid4

import pytest

from penstroke.ops.main import main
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
    from proofs.throwaway import Database
    from tests.leave import Stored


@pytest.fixture
def stuck(database: Database, monkeypatch: pytest.MonkeyPatch) -> Stored:
    """Return a confirmed request that failed three times."""
    monkeypatch.setenv("PENSTROKE_OPERATOR_DATABASE_URL", database.url("operator"))
    stored = add_proposal(database, add_company_with_leave(database))
    add_decision(database, stored)
    change(
        database,
        "UPDATE action_queue SET attempts = 3, lease_number = 3, needs_operator = true",
    )
    return stored


def _run(capsys: pytest.CaptureFixture[str], *arguments: str) -> tuple[int, Any, str]:
    code = main([*arguments, "--json"])
    printed = capsys.readouterr()
    return code, json.loads(printed.out or "null"), printed.err


def test_stuck_requests_are_listed_without_private_content(
    database: Database, stuck: Stored, capsys: pytest.CaptureFixture[str]
) -> None:
    code, found, _ = _run(capsys, "actions", "stuck")
    ((since,),) = rows(database, "SELECT queued_at FROM action_queue")
    assert code == 0
    assert found == {
        "stuck": [{"proposal": str(stuck.id), "company": "clef", "person_no": 1,
                   "since": since.isoformat(timespec="seconds")}]
    }  # fmt: skip


def test_a_request_that_only_waits_is_not_listed(
    database: Database, stuck: Stored, capsys: pytest.CaptureFixture[str]
) -> None:
    change(database, "UPDATE action_queue SET needs_operator = false")
    assert _run(capsys, "actions", "stuck")[1] == {"stuck": []}
    code, _, problem = _run(capsys, "actions", "retry", str(stuck.id))
    assert code == 1
    assert "still being tried" in problem


def test_a_retry_is_recorded_after_all_rules_are_checked_again(
    database: Database, stuck: Stored, capsys: pytest.CaptureFixture[str]
) -> None:
    change(database, "UPDATE employee SET active_until = current_date - 1")
    assert _run(capsys, "actions", "retry", str(stuck.id))[0] == 0
    assert rows(database, "SELECT attempts, lease_number, needs_operator FROM action_queue") == [
        (0, 3, False)
    ]
    act(database)
    assert outcomes(database) == [("refused", "not_active")]


def test_a_retry_of_something_that_does_not_wait_is_refused(
    database: Database, stuck: Stored, capsys: pytest.CaptureFixture[str]
) -> None:
    _run(capsys, "actions", "retry", str(stuck.id))
    act(database)
    for proposal_id in (stuck.id, uuid4()):
        code, _, problem = _run(capsys, "actions", "retry", str(proposal_id))
        assert code == 1
        assert "does not wait" in problem
    assert outcomes(database) == [("done", None)]


def test_a_retry_after_an_outcome_is_refused(
    database: Database, stuck: Stored, capsys: pytest.CaptureFixture[str]
) -> None:
    ((decision_id,),) = rows(database, "SELECT decision_id FROM decision")
    company_id = stuck.content.company_id
    _run(capsys, "actions", "retry", str(stuck.id))
    act(database)
    change(
        database,
        "INSERT INTO action_queue (company_id, person_no, proposal_id, decision_id,"
        " needs_operator) VALUES (%s, 1, %s, %s, true)",
        company_id, stuck.id, decision_id,
    )  # fmt: skip
    code, _, problem = _run(capsys, "actions", "retry", str(stuck.id))
    assert code == 1
    assert "already has an outcome" in problem


def test_something_that_is_no_id_is_wrong_usage(stuck: Stored) -> None:
    assert stuck
    assert main(["actions", "retry", "yesterday's"]) == 2
