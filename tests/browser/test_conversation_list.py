"""The person's own conversations, beside every page or one step away."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING

import pytest
from playwright.sync_api import expect

from penstroke.model_gateway.scripted import ScriptedModel
from proofs.whole_system import everything_in_background
from tests.browser.checking import is_too_wide
from tests.browser.test_question import _sign_in
from tests.leave import add_company_with_leave
from tests.screens import PEOPLE, add_turn

if TYPE_CHECKING:
    from collections.abc import Iterator

    from playwright.sync_api import Page

    from proofs.throwaway import Database
    from proofs.whole_system import WholeSystem


@pytest.fixture
def system(database: Database) -> Iterator[WholeSystem]:
    """Run everything. Ada asked one question on each of 30 days, and Ben nothing."""
    company_id = add_company_with_leave(database)
    for days in range(30):
        add_turn(database, company_id, f"Question {days} " + "long" * 30, "not_found", {},
                 asked_at=datetime.now(UTC) - timedelta(days=days))  # fmt: skip
    with everything_in_background(database, ScriptedModel(lambda _: ""), PEOPLE) as running:
        yield running


def test_the_list_is_beside_the_page(system: WholeSystem, page: Page) -> None:
    page.set_viewport_size({"width": 768, "height": 700})
    _sign_in(page, system)
    own = page.get_by_role("navigation", name="Your conversations")
    expect(own).to_be_visible()
    expect(page.get_by_role("button", name="Conversations")).to_be_hidden()
    own.get_by_role("link", name="Question 7 ").click()
    expect(page.locator(".question")).to_contain_text("Question 7 ")
    expect(own.locator('[aria-current="page"]')).to_contain_text("Question 7 ")
    own.get_by_role("link", name="New question").click()
    expect(page.get_by_role("heading", name="Ask about your handbook")).to_be_visible()


def test_on_a_phone_one_button_opens_it(system: WholeSystem, page: Page) -> None:
    page.set_viewport_size({"width": 320, "height": 600})
    _sign_in(page, system)
    own = page.get_by_role("navigation", name="Your conversations")
    opener = page.get_by_role("button", name="Conversations")
    expect(own).to_be_hidden()
    opener.press("Enter")  # a click gives no focus to a button in Safari
    expect(own).to_be_visible()
    assert not is_too_wide(page)
    page.keyboard.press("Escape")
    expect(own).to_be_hidden()
    expect(opener).to_be_focused()
    opener.click()
    own.get_by_role("link", name="Question 3 ").click()
    expect(page.locator(".question")).to_contain_text("Question 3 ")


def test_an_empty_list_says_so(system: WholeSystem, page: Page) -> None:
    _sign_in(page, system, "Ben Okoro")
    expect(page.get_by_text("You have not asked anything yet.")).to_be_visible()
