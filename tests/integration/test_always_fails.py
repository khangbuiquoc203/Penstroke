"""Work that can never succeed must end, and must not disappear."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

import pytest

from penstroke.core import logging as product_logging
from penstroke.core.database import run
from tests.asking import ask, count_waiting, end_waiting, model, read_result, work_without_tools
from tests.handbooks import publish_folder, write
from tests.integration.test_outage import confirm, open_page
from tests.leave import act, add_company_with_leave, add_proposal, change, outcomes, rows

if TYPE_CHECKING:
    from pathlib import Path
    from uuid import UUID

    from proofs.throwaway import Database


@pytest.fixture
def clef(database: Database, tmp_path: Path) -> UUID:
    """Return a company with a handbook and leave."""
    company_id = add_company_with_leave(database)
    run(publish_folder(database, "clef", write(tmp_path, vacation="Everyone gets 10 days.")))
    return company_id


def test_a_question_ends_as_failed_after_three_attempts(database: Database, clef: UUID) -> None:
    turn = ask(database, clef, "How many days of vacation do I get?")
    for _ in range(2):
        work_without_tools(database, model())
        end_waiting(database)
    assert rows(database, "SELECT attempts FROM turn_queue") == [(2,)]
    assert read_result(database, turn) is None, "it is not given up too early"
    work_without_tools(database, model())
    result = read_result(database, turn)
    assert result is not None
    assert result.kind == "failed"
    assert count_waiting(database) == 0, "nobody tries again"
    page = open_page(database, f"/turns/{turn.who.turn_id}")
    assert "This question failed. Please ask again." in page


def test_the_next_attempt_waits_so_that_a_restart_can_end(database: Database, clef: UUID) -> None:
    """Without a pause, a tools server that is away for a second would use up all attempts."""
    ask(database, clef, "How many days of vacation do I get?")
    pauses = []
    for _ in range(2):
        work_without_tools(database, model())
        pauses += rows(database, "SELECT extract(epoch FROM leased_until - now()) FROM turn_queue")
        with pytest.raises(AssertionError):  # there is nothing to take
            work_without_tools(database, model())
        end_waiting(database)
    assert [round(float(seconds)) for (seconds,) in pauses] == [3, 9]


def test_a_confirmed_request_is_kept_and_an_operator_is_called(
    database: Database, clef: UUID, capfd: pytest.CaptureFixture[str]
) -> None:
    card = add_proposal(database, clef)
    assert run(confirm(database, card)) == 202
    change(database, "ALTER TABLE action ADD CONSTRAINT broken CHECK (false) NOT VALID")
    product_logging.configure()
    for _ in range(3):
        change(database, "UPDATE action_queue SET leased_until = NULL")
        act(database)
    assert rows(database, "SELECT attempts, needs_operator FROM action_queue") == [(3, True)]
    assert outcomes(database) == []
    events = [json.loads(line)["event"] for line in capfd.readouterr().err.splitlines()]
    assert events.count("action_needs_operator") == 1
    assert "It is being recorded." in open_page(database, f"/proposals/{card.id}")


def test_a_decision_without_its_job_is_not_saved(database: Database, clef: UUID) -> None:
    """Otherwise someone would read "being recorded" for ever, and nobody would record it."""
    card = add_proposal(database, clef)
    change(database, "ALTER TABLE action_queue ADD CONSTRAINT broken CHECK (false) NOT VALID")
    assert run(confirm(database, card)) == 500
    assert rows(database, "SELECT FROM decision") == []
    change(database, "ALTER TABLE action_queue DROP CONSTRAINT broken")
    assert run(confirm(database, card)) == 202, "the person can press the button again"
