"""Each protection between a request and recorded leave is removed once. Its test must then fail."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import pytest

from penstroke.action_service import act as act_module
from penstroke.action_service import jobs, rules
from penstroke.core.database import run
from penstroke.front_door import decisions
from penstroke.tools_server import leave
from proofs.serving import issuer, run_tools_server
from proofs.throwaway import new_database
from tests.contract import test_http_proposals, test_leave_tools
from tests.integration import test_act_once, test_action_rules, test_decisions
from tests.leave import add_company_with_leave, change, new_turn, rows

if TYPE_CHECKING:
    from collections.abc import Callable
    from uuid import UUID

    from proofs.throwaway import Database

pytestmark = pytest.mark.control

# Instead of waiting for each other, all start at the next full second, so they always meet.
_MEET = (
    "SELECT pg_sleep_until(date_trunc('second', clock_timestamp()) + interval '1 second'), %s::text"
)


@pytest.fixture
def clef(database: Database) -> UUID:
    """Return the same two companies as in the tests that must fail."""
    add_company_with_leave(database, "other", days=99)
    return add_company_with_leave(database)


async def _meet(connection: Any, company_id: UUID, _: int) -> None:  # noqa: ANN401
    await connection.execute(_MEET, [str(company_id)])


async def _nothing(*_: object) -> None:
    pass


def test_without_the_decision_check_a_rejection_is_recorded(
    database: Database, clef: UUID, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(rules, "_find_in_decision", lambda *_: None)
    with pytest.raises(AssertionError):
        test_decisions.test_a_rejection_that_is_queued_by_mistake_records_no_leave(database, clef)


def test_without_the_second_check_a_used_up_balance_is_overdrawn(
    database: Database, clef: UUID, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(rules, "_find_in_leave", lambda *_: None)
    with pytest.raises(AssertionError):
        test_action_rules.test_the_balance_counts_when_acting(database, clef)


def test_without_the_lock_two_approvals_overdraw_the_balance(
    postgres_server: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(act_module, "lock_person", _meet)
    assert _fails_within(
        5, postgres_server, test_action_rules.test_two_approvals_at_once_cannot_overdraw_the_balance
    )


def test_without_the_lease_number_a_slow_service_records(
    database: Database, clef: UUID, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(jobs, "_FINISH", jobs._FINISH.replace("lease_number = %s", "%s > 0"))
    with pytest.raises((AssertionError, pytest.fail.Exception)):
        test_act_once.test_a_service_that_was_only_slow_records_nothing(database, clef)


@pytest.mark.parametrize(("key", "stored"), [("kept", 1), ("removed", 8)])
def test_one_proposal_per_turn_has_two_protections(
    database: Database, clef: UUID, monkeypatch: pytest.MonkeyPatch, key: str, stored: int
) -> None:
    """Without the check in code, the unique key still holds. Without both, proposals pile up."""
    monkeypatch.setattr(leave, "_find", _nothing)
    change(database, "UPDATE company SET daily_proposals_per_person = 100")
    if key == "removed":
        change(database, "ALTER TABLE proposal DROP CONSTRAINT proposal_company_id_turn_id_key")
    who = new_turn(clef)

    async def flood() -> None:
        async with (
            run_tools_server(database.url("tools_server")) as server,
            server.client(issuer.issue(who)) as client,
        ):
            for _ in range(8):
                await client.call_tool("propose_leave", test_leave_tools.THREE_DAYS)

    run(flood())
    assert len(rows(database, "SELECT FROM proposal")) == stored


def test_without_the_daily_limit_proposals_never_end(
    database: Database, clef: UUID, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(leave, "_limit_reached_until", _nothing)
    with pytest.raises(AssertionError):
        test_leave_tools.test_the_daily_limit_holds_for_each_person(database, clef)


def test_without_the_lock_proposals_that_arrive_together_pass_the_limit(
    postgres_server: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(leave, "lock_person", _meet)

    def together(database: Database) -> None:
        company_id = add_company_with_leave(database)
        test_leave_tools.test_the_daily_limit_holds_when_proposals_arrive_together(
            database, company_id
        )

    assert _fails_within(5, postgres_server, together)


@pytest.mark.parametrize(
    ("protection", "instead"),
    [("content_hash = %s", "%s::bytea IS NOT NULL"), ("expires_at > now()", "true")],
    ids=["content", "expiry"],
)
def test_without_its_condition_a_wrong_decision_is_saved(
    database: Database,
    clef: UUID,
    monkeypatch: pytest.MonkeyPatch,
    protection: str,
    instead: str,
) -> None:
    assert protection in decisions._DECIDE
    monkeypatch.setattr(decisions, "_DECIDE", decisions._DECIDE.replace(protection, instead))
    with pytest.raises(AssertionError):
        test_http_proposals.test_a_decision_is_refused_when_decided_expired_or_different(
            database, clef
        )


def _fails_within(times: int, server: str, test: Callable[[Database], None]) -> bool:
    """Say whether a test fails at least once. A race need not happen the first time."""
    for _ in range(times):
        with new_database(server) as database:
            try:
                test(database)
            except AssertionError:
                return True
    return False
