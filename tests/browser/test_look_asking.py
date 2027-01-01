"""Asking and reading: what a person sees at each moment, and what is never lost."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from playwright.sync_api import expect

from penstroke.model_gateway.scripted import ScriptedModel, answer, understanding
from proofs.whole_system import everything_in_background
from tests.browser.test_question import _ask, _sign_in
from tests.screens import PEOPLE

if TYPE_CHECKING:
    from collections.abc import Iterator

    from playwright.sync_api import Locator, Page

    from penstroke.model_gateway.gateway import Request
    from proofs.throwaway import Database
    from proofs.whole_system import WholeSystem

# What the person can do next, for each outcome.
NEXT_STEP = {
    "answer": "Vacation and sick leave",
    "passages_only": "These parts of the handbook may help",
    "needs_details": "What are the first and the last day?",
    "limit_reached": "You can ask again on",
    "not_found": "Try other words",
    "no_handbook": "whoever runs Penstroke",
    "failed": "Please ask again",
    "working": "Waiting",
}


def _model(request: Request) -> str:
    if request.purpose == "understand":
        return understanding()
    return answer(*[("You get 15 days. " * 12, ["S1"])] * 6)


@pytest.fixture
def system(database: Database, screens: dict[str, str], handbook: None) -> Iterator[WholeSystem]:
    """Run everything, with one company that has a handbook and something on every screen."""
    assert screens
    assert handbook is None
    with everything_in_background(database, ScriptedModel(_model), PEOPLE) as running:
        yield running


def _top(place: Locator) -> float:
    box = place.bounding_box()
    assert box is not None
    return box["y"]


def test_the_start_page_invites_to_ask(system: WholeSystem, page: Page) -> None:
    page.set_viewport_size({"width": 1200, "height": 700})
    _sign_in(page, system)
    field = page.get_by_label("Your question")
    expect(field).to_be_in_viewport(ratio=1)
    expect(page.get_by_role("button", name="Send")).to_be_in_viewport(ratio=1)
    examples = page.get_by_role("list", name="Examples").get_by_role("button")
    assert examples.count() >= 3
    words = examples.first.inner_text()
    examples.first.click()
    expect(field).to_have_value(words)
    expect(field).to_be_focused()
    page.wait_for_timeout(300)
    assert page.url == f"{system.addresses.of('clef')}/", "an example is not sent"
    expect(page.get_by_text("Enter sends")).to_be_visible()
    expect(page.get_by_text("Answers can be wrong")).to_be_visible()


def test_the_field_grows_and_keys_send(system: WholeSystem, page: Page) -> None:
    _sign_in(page, system)
    field = page.get_by_label("Your question")
    field.press_sequentially("One")
    before = field.bounding_box()
    for _ in range(6):
        field.press("Shift+Enter")
    field.press_sequentially("more")
    after = field.bounding_box()
    assert before is not None
    assert after is not None
    assert after["height"] > before["height"]
    assert field.input_value() == "One\n\n\n\n\n\nmore"
    field.press("Enter")
    expect(page.locator(".result")).to_contain_text("You get 15 days.")


def test_the_page_does_not_jump_when_the_answer_comes(system: WholeSystem, page: Page) -> None:
    page.set_viewport_size({"width": 1000, "height": 600})
    _sign_in(page, system)
    _ask(page, "First")
    expect(page.locator(".result")).to_contain_text("15 days")
    for words in ("Second", "Third", "Fourth"):  # a mistake in the place grows with each one
        expect(page.locator(".result").last).to_contain_text("15 days")
        with page.expect_navigation():
            _ask(page, words)
    question = page.locator(".question").last
    expect(question).to_have_text("Fourth")
    before = _top(question)
    assert 0 <= before < 150, "the new question is at the top"
    expect(page.locator(".result").last).to_contain_text("15 days")
    assert abs(_top(question) - before) < 2


def test_back_from_a_source_returns_to_the_same_message(system: WholeSystem, page: Page) -> None:
    page.set_viewport_size({"width": 1000, "height": 600})
    _sign_in(page, system)
    for words in ("First", "Second", "Third"):
        _ask(page, words)
        expect(page.locator(".question").last).to_have_text(words)
        expect(page.locator(".result").last).to_contain_text("15 days")
    page.locator("article").nth(1).locator("a.citation").first.click()
    expect(page.locator(".passage")).to_be_visible()
    page.get_by_role("link", name="Back to the conversation").click()
    expect(page.locator(".question").nth(1)).to_be_in_viewport()


@pytest.mark.parametrize("outcome", NEXT_STEP)
def test_every_outcome_says_what_to_do_next(
    system: WholeSystem, page: Page, screens: dict[str, str], outcome: str
) -> None:
    _sign_in(page, system)
    page.goto(system.addresses.of("clef") + screens[outcome])
    result = page.locator(".result")
    assert result.get_attribute("data-kind") == outcome
    expect(result).to_contain_text(NEXT_STEP[outcome])
    if outcome != "answer":
        assert result.locator("svg.icon").count() >= 1, "each has its sign, not only its words"


def test_a_lost_connection_is_shown_and_recovers(
    system: WholeSystem, page: Page, screens: dict[str, str]
) -> None:
    _sign_in(page, system)
    page.route("**/events", lambda route: route.abort())
    page.goto(system.addresses.of("clef") + screens["working"])
    lost = page.get_by_text("Connection lost. Trying again.")
    expect(lost).to_be_visible()
    page.unroute("**/events")
    expect(lost).to_be_hidden()


def test_typed_text_survives_the_end_of_the_session(system: WholeSystem, page: Page) -> None:
    _sign_in(page, system)
    page.context.clear_cookies()
    _ask(page, "A long thought")
    field = page.get_by_label("Your question")
    expect(page.get_by_role("alert")).to_contain_text("Please sign in again")
    expect(field).to_have_value("A long thought")
    with page.context.expect_page() as opened:
        page.get_by_role("alert").get_by_role("link").click()
    opened.value.get_by_role("link", name="Ada Rivers").click()
    expect(opened.value.get_by_role("heading", name="Ask about your handbook")).to_be_visible()
    page.get_by_role("button", name="Send").click()
    expect(page.locator(".question")).to_have_text("A long thought")
