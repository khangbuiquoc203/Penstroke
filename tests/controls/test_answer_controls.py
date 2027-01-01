"""Each protection around questions and answers is removed once. Its own test must then fail."""

from __future__ import annotations

from contextlib import nullcontext
from typing import TYPE_CHECKING, Any

import pytest

from penstroke.agent_worker import turn, worker
from penstroke.core import queue
from penstroke.front_door import limits, pages, security, sign_in
from penstroke.model_gateway.scripted import ScriptedModel, answer, understanding
from proofs.throwaway import new_database
from proofs.whole_system import everything_in_background
from tests.browser.conftest import browser, browser_name, unwatched_page
from tests.browser.test_question import HOSTILE, PEOPLE, _ask, _sign_in, clef
from tests.contract import test_http
from tests.handbooks import add_company
from tests.integration import test_ask_and_answer, test_queue
from tests.integration.test_ask_and_answer import tracing_server

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

    from playwright.sync_api import Page, Route

    from penstroke.core.queue import Job
    from penstroke.model_gateway.gateway import Request
    from proofs.throwaway import Database

__all__ = [
    "browser",
    "browser_name",
    "clef",
    "tracing_server",
    "unwatched_page",
]  # fixtures

pytestmark = pytest.mark.control


@pytest.fixture
def two_companies(database: Database) -> Database:
    """Return a database with two companies and no handbook."""
    add_company(database, "clef")
    add_company(database, "other")
    return database


def test_without_the_label_check_unproven_text_is_stored(
    database: Database, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(turn, "find_problem", lambda *_, **__: None)
    company_id = test_ask_and_answer.publish_two_handbooks(database, tmp_path)
    with pytest.raises((AssertionError, KeyError)):
        test_ask_and_answer.test_a_second_failure_ends_as_not_found_and_the_text_is_not_kept(
            database, company_id
        )


def test_without_switching_it_off_tracing_sends_questions_away(
    database: Database,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    tracing_server: Callable[[], list[bytes]],
) -> None:
    monkeypatch.setattr(turn, "tracing_context", lambda **_: nullcontext())
    company_id = test_ask_and_answer.publish_two_handbooks(database, tmp_path)
    with pytest.raises(AssertionError):
        test_ask_and_answer.test_tracing_cannot_be_switched_on_from_outside(
            database, company_id, tracing_server
        )


def test_without_the_match_of_job_and_credential_a_swapped_one_works(
    database: Database, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def trust(self: Any, job: Job, **_: Any) -> Any:  # noqa: ANN401
        return self._verifier.verify(job.credential)

    monkeypatch.setattr(worker.Worker, "_verify", trust)
    company_id = test_ask_and_answer.publish_two_handbooks(database, tmp_path)
    with pytest.raises(AssertionError):
        test_ask_and_answer.test_a_forged_or_swapped_credential_saves_nothing(database, company_id)


def test_without_the_lease_number_a_slow_worker_saves_its_result(
    database: Database, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def finish(connection: Any, job: Job) -> None:  # noqa: ANN401
        await connection.execute("DELETE FROM turn_queue WHERE turn_id = %s", [job.turn_id])

    monkeypatch.setattr(queue, "finish", finish)
    company_id = test_ask_and_answer.publish_two_handbooks(database, tmp_path)
    with pytest.raises(AssertionError):
        test_ask_and_answer.test_a_worker_that_lost_its_lease_saves_nothing(database, company_id)


def test_without_the_lock_workers_that_take_together_are_not_fair(
    postgres_server: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Instead of waiting for each other, all start at the next full second. Each keeps its choice
    # to itself for a moment, so that they meet on a busy machine too.
    start = "pg_sleep_until(date_trunc('second', clock_timestamp()) + interval '1 second')"
    monkeypatch.setattr(queue, "_LOCK", f"SELECT {start}, %s::integer")
    monkeypatch.setattr(queue, "_TAKE", _take_slowly())
    assert _fails_within(5, postgres_server, _take_together)


def test_without_the_company_match_a_foreign_token_signs_in(
    two_companies: Database, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(sign_in, "_check_company", lambda *_: None)
    with pytest.raises(AssertionError):
        test_http.test_only_a_proper_token_opens_a_session(two_companies, {"company": "other"}, 403)


def test_without_the_request_token_another_site_can_ask(
    two_companies: Database, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("secrets.compare_digest", lambda *_: True)
    with pytest.raises(AssertionError):
        test_http.test_a_change_needs_the_request_token(two_companies, "wrong")


_LIMITS = {"daily_questions_per_person": 3, "daily_questions": 100}


def test_without_the_limits_questions_never_end(
    two_companies: Database, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(limits.Today, "check", lambda _: None)
    with pytest.raises(AssertionError):
        test_http.test_limits_hold_even_when_questions_arrive_together(two_companies, _LIMITS, [1])


def test_without_the_lock_questions_that_arrive_together_pass_the_limit(
    postgres_server: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(limits, "_LOCK", limits._LOCK.removesuffix(" FOR UPDATE"))
    assert _fails_within(5, postgres_server, _ask_together)


@pytest.mark.parametrize("policy", ["kept", "removed"])
def test_text_shown_as_html_is_dangerous_only_without_the_content_policy(
    clef: Database,
    unwatched_page: Page,
    monkeypatch: pytest.MonkeyPatch,
    policy: str,
) -> None:
    """Escaping is removed in both cases. The policy alone must still stop script and image."""
    page = unwatched_page
    monkeypatch.setattr(pages._TEMPLATES, "autoescape", False)
    pages._TEMPLATES.cache.clear()  # type: ignore[union-attr]
    if policy == "removed":
        monkeypatch.delitem(security._HEADERS, "Content-Security-Policy")

    def script(request: Request) -> str:
        if request.purpose == "understand":
            return understanding()
        return answer((HOSTILE, ["S1"]))

    outside: list[str] = []

    def note(route: Route) -> None:  # and stop it: nothing may really leave
        outside.append(route.request.url)
        route.abort()

    page.route("https://evil.test/**", note)
    try:
        with everything_in_background(clef, ScriptedModel(script), PEOPLE) as system:
            _sign_in(page, system)
            _ask(page, "How many days?")
            page.locator(".result a.citation").wait_for()
            page.reload()  # now the server's own page holds the text
            page.locator(".result a.citation").wait_for()
            page.wait_for_timeout(300)
            title = page.title()
    finally:
        pages._TEMPLATES.cache.clear()  # type: ignore[union-attr]
    if policy == "kept":
        assert (title, outside) == ("Conversation · Penstroke", [])
    else:
        assert title in {"owned", "1"}
        assert outside


def _take_slowly() -> str:
    """Change only the time it takes: 0.3 seconds from the choice until others can see it."""
    column = "attempts, lease_number"
    assert queue._TAKE.count(column) == 1
    slow = "attempts, lease_number + length(pg_sleep(0.3)::text) AS lease_number"
    return queue._TAKE.replace(column, slow)


def test_with_the_lock_slow_workers_are_fair_too(
    database: Database, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Shows that the control above fails because of the lock, and not because of the slowness.
    monkeypatch.setattr(queue, "_TAKE", _take_slowly())
    _take_together(database)


def _take_together(database: Database) -> None:
    test_queue.test_workers_that_take_at_the_same_moment_are_fair_too(database)


def _ask_together(database: Database) -> None:
    add_company(database, "clef")
    add_company(database, "other")
    test_http.test_limits_hold_even_when_questions_arrive_together(database, _LIMITS, [1])


def _fails_within(times: int, server: str, test: Any) -> bool:  # noqa: ANN401
    """Say whether a test fails at least once. A race need not happen the first time."""
    for _ in range(times):
        with new_database(server) as database:
            try:
                test(database)
            except AssertionError:
                return True
    return False
