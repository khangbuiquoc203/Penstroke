"""Each protection against failures is removed once. Then requests are lost, doubled or stuck."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import pytest

from penstroke.action_service import act as act_module
from penstroke.action_service import jobs
from penstroke.agent_worker import worker
from penstroke.core import queue
from penstroke.core.database import Database as Connections
from penstroke.core.database import run
from penstroke.front_door import app
from penstroke.model_gateway.gateway import NoProvider, ProviderError
from proofs.fairness.measure import OLDEST_FIRST, RULE
from proofs.fake_embedding import FakeEmbedder
from proofs.kill import faults
from tests.handbooks import publish_folder, write
from tests.integration import test_always_fails, test_outage, test_queue
from tests.leave import add_company_with_leave, add_decision, add_proposal, change, outcomes

if TYPE_CHECKING:
    from pathlib import Path
    from uuid import UUID

    from proofs.throwaway import Database

pytestmark = pytest.mark.control


@pytest.fixture
def clef(database: Database, tmp_path: Path) -> UUID:
    """Return the same company as in the tests that must fail."""
    company_id = add_company_with_leave(database)
    run(publish_folder(database, "clef", write(tmp_path, vacation="Everyone gets 10 days.")))
    return company_id


@pytest.mark.parametrize(("key", "recorded"), [("kept", 1), ("removed", 2)])
def test_a_slow_service_records_twice_only_without_both_protections(
    database: Database, clef: UUID, monkeypatch: pytest.MonkeyPatch, key: str, recorded: int
) -> None:
    """Without the lease number, the unique key still holds. Without both, it is doubled."""

    async def finish_anyway(connection: Any, job: jobs.Job) -> None:  # noqa: ANN401
        await connection.execute(
            "DELETE FROM action_queue WHERE decision_id = %s", [job.decision_id]
        )

    monkeypatch.setattr(jobs, "finish", finish_anyway)
    if key == "removed":
        change(database, "ALTER TABLE action DROP CONSTRAINT action_company_id_proposal_id_key")
        without = act_module._ACTION.replace("ON CONFLICT (company_id, proposal_id) DO NOTHING", "")
        monkeypatch.setattr(act_module, "_ACTION", without)
    add_decision(database, add_proposal(database, clef))

    async def two_services() -> None:
        async with Connections(database.url("action_service")) as connections:
            slow = await jobs.take(connections)
            change(database, "UPDATE action_queue SET leased_until = now()")
            fast = await jobs.take(connections)
            assert slow is not None
            assert fast is not None
            await act_module.act(connections, fast)
            await act_module.act(connections, slow)

    run(two_services())
    assert len(outcomes(database)) == recorded


def test_a_decision_saved_apart_from_its_job_is_lost(
    database: Database, clef: UUID, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(app, "decide", faults.decide_apart)
    with pytest.raises(AssertionError):
        test_always_fails.test_a_decision_without_its_job_is_not_saved(database, clef)


def test_taking_the_oldest_first_lets_one_company_starve_the_others(
    database: Database, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert RULE in queue._TAKE
    monkeypatch.setattr(queue, "_TAKE", queue._TAKE.replace(RULE, OLDEST_FIRST))
    with pytest.raises(AssertionError):
        test_queue.test_the_company_with_the_fewest_running_questions_goes_first(database)


def test_without_the_limit_a_question_never_ends(
    database: Database, clef: UUID, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(worker, "MOST_ATTEMPTS", 1000)
    with pytest.raises(AssertionError):
        test_always_fails.test_a_question_ends_as_failed_after_three_attempts(database, clef)


def test_without_the_limit_no_operator_is_called(
    database: Database,
    clef: UUID,
    monkeypatch: pytest.MonkeyPatch,
    capfd: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(act_module, "MOST_ATTEMPTS", 1000)
    with pytest.raises(AssertionError):
        test_always_fails.test_a_confirmed_request_is_kept_and_an_operator_is_called(
            database, clef, capfd
        )


def test_without_the_pause_a_restart_uses_up_every_attempt(
    database: Database, clef: UUID, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def at_once(connections: Connections, job: queue.Job) -> None:
        await queue._set_lease(connections, job, 0)

    monkeypatch.setattr(queue, "try_later", at_once)
    with pytest.raises(pytest.fail.Exception):
        test_always_fails.test_the_next_attempt_waits_so_that_a_restart_can_end(database, clef)


def test_a_search_that_needs_the_provider_helps_nobody_in_an_outage(
    database: Database, clef: UUID, monkeypatch: pytest.MonkeyPatch
) -> None:
    def ask_the_provider(*_: object) -> list[list[float]]:
        raise ProviderError

    monkeypatch.setattr(FakeEmbedder, "embed", ask_the_provider)
    with pytest.raises(AssertionError):
        test_outage.test_a_question_gives_matching_passages_and_says_why(
            database, clef, NoProvider()
        )
