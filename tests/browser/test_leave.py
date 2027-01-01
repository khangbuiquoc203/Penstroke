"""Asking for leave in a real browser, from the message to the recorded result."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from typing import TYPE_CHECKING

import pytest
from playwright.sync_api import expect

from penstroke.core.database import run
from penstroke.model_gateway.scripted import ScriptedModel, leave_request, understanding
from proofs.whole_system import everything_in_background
from tests.browser.test_question import PEOPLE, _ask, _sign_in
from tests.handbooks import publish_folder, write
from tests.leave import YEAR, add_company_with_leave, day, outcomes, rows

if TYPE_CHECKING:
    from pathlib import Path

    from playwright.sync_api import Page

    from penstroke.model_gateway.gateway import Request
    from proofs.throwaway import Database

LEAVE = {
    "type_words": "vacation",
    "leave_type": "annual",
    "starts_on": f"{day(0)}",
    "ends_on": f"{day(2)}",
}


@pytest.fixture
def leave_company(database: Database, tmp_path: Path) -> Database:
    """Return a database with one company, a handbook and leave."""
    add_company_with_leave(database)
    pages = write(tmp_path, vacation="Everyone gets 10 days.")
    with ThreadPoolExecutor() as pool:  # Playwright already runs a loop in this thread
        pool.submit(lambda: run(publish_folder(database, "clef", pages))).result()
    return database


def _model(reply: str) -> ScriptedModel:
    def script(request: Request) -> str:
        if request.purpose == "understand":
            return understanding(intent="leave_request")
        return reply

    return ScriptedModel(script)


def test_from_the_request_to_recorded_leave(leave_company: Database, page: Page) -> None:
    reply = leave_request(**LEAVE)
    with everything_in_background(leave_company, _model(reply), PEOPLE) as system:
        _sign_in(page, system)
        _ask(page, "Vacation from Monday to Wednesday, please.")
        card = page.locator(".card")
        expect(card).to_contain_text("Vacation")
        expect(card).to_contain_text("Nothing is recorded until you confirm")
        expect(card.get_by_role("row", name=f"{YEAR} 3 10 7")).to_be_visible()
        assert outcomes(leave_company) == []
        sizes = [button.bounding_box() for button in card.get_by_role("button").all()]
        assert len(sizes) == 2
        assert all(size is not None and size["height"] >= 24 for size in sizes)

        card.get_by_role("button", name="Confirm").click()
        expect(card).to_contain_text("Recorded. Your leave is booked.")
        expect(card.get_by_role("button")).to_have_count(0)
        page.reload()
        expect(card).to_contain_text("Recorded. Your leave is booked.")
        assert outcomes(leave_company) == [("done", None)]
        assert len(rows(leave_company, "SELECT FROM audit_entry")) == 1


def test_a_rejected_request_records_nothing(leave_company: Database, page: Page) -> None:
    reply = leave_request(**LEAVE, several_periods=True)
    with everything_in_background(leave_company, _model(reply), PEOPLE) as system:
        _sign_in(page, system)
        _ask(page, "Vacation from Monday to Wednesday, and again in May.")
        card = page.locator(".card")
        expect(page.locator(".result")).to_contain_text("more than one request")
        card.get_by_role("button", name="Reject").click()
        expect(card).to_contain_text("You rejected this. Nothing was recorded.")
        page.reload()
        expect(card).to_contain_text("You rejected this. Nothing was recorded.")
        assert outcomes(leave_company) == []


def test_two_tabs_cannot_decide_twice(leave_company: Database, page: Page) -> None:
    reply = leave_request(**LEAVE)
    with everything_in_background(leave_company, _model(reply), PEOPLE) as system:
        _sign_in(page, system)
        _ask(page, "Vacation from Monday to Wednesday, please.")
        expect(page.locator(".card")).to_be_visible()
        other = page.context.new_page()
        other.goto(page.url)
        other.locator(".card").get_by_role("button", name="Reject").click()
        expect(other.locator(".card")).to_contain_text("You rejected this")
        page.locator(".card").get_by_role("button", name="Confirm").click()
        expect(page.locator(".card")).to_contain_text("You rejected this")
        assert outcomes(leave_company) == []


def test_unclear_dates_get_a_question_back(leave_company: Database, page: Page) -> None:
    reply = leave_request(type_words="off", leave_type="annual")
    with everything_in_background(leave_company, _model(reply), PEOPLE) as system:
        _sign_in(page, system)
        _ask(page, "Some days off in spring, please.")
        expect(page.locator(".result")).to_contain_text("What are the first and the last day")
        expect(page.locator(".card")).to_have_count(0)
        assert rows(leave_company, "SELECT FROM proposal") == []
