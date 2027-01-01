"""The card: read in seconds, and nobody is pushed towards "Confirm"."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from playwright.sync_api import expect

from penstroke.model_gateway.scripted import ScriptedModel, leave_request, understanding
from proofs.whole_system import everything_in_background
from tests.browser.test_question import _ask, _sign_in
from tests.leave import YEAR, day, rows
from tests.screens import PEOPLE

if TYPE_CHECKING:
    from collections.abc import Iterator

    from playwright.sync_api import Page, Route

    from penstroke.model_gateway.gateway import Request
    from proofs.throwaway import Database
    from proofs.whole_system import WholeSystem

SENTENCES = {
    "card expired": "The time to decide is over",
    "card approved": "It is being recorded",
    "card rejected": "You rejected this",
    "card done": "Your leave is booked",
    "card refused": "You already have leave",
}
_LOOK = """button => {
    const look = getComputedStyle(button);
    return ["backgroundColor", "color", "borderColor", "borderWidth", "fontWeight", "fontSize",
        "opacity", "boxShadow"].map(name => look[name]);
}"""


def _model(request: Request) -> str:
    if request.purpose == "understand":
        return understanding(intent="leave_request")
    return leave_request(
        type_words="vacation", leave_type="annual", starts_on=f"{day(0)}", ends_on=f"{day(2)}"
    )


@pytest.fixture
def system(database: Database, screens: dict[str, str], handbook: None) -> Iterator[WholeSystem]:
    """Run everything, with a card in every status."""
    assert screens
    assert handbook is None
    with everything_in_background(database, ScriptedModel(_model), PEOPLE) as running:
        yield running


def _open(page: Page, system: WholeSystem, address: str) -> None:
    _sign_in(page, system)
    page.goto(system.addresses.of("clef") + address)


def test_everything_is_visible_at_once(
    system: WholeSystem, page: Page, screens: dict[str, str]
) -> None:
    page.set_viewport_size({"width": 1000, "height": 760})
    _open(page, system, screens["card proposed"])
    card = page.locator(".card")
    for words in ("Vacation", "First day", "Last day", "Working days", "Nothing is recorded until"):
        expect(card.get_by_text(words).first).to_be_in_viewport()
    expect(card.get_by_role("row", name=f"{YEAR} 3 10 7")).to_be_in_viewport()
    expect(card.get_by_text("24 hours")).to_be_in_viewport()


def test_neither_choice_is_pushed(
    system: WholeSystem, page: Page, screens: dict[str, str], database: Database
) -> None:
    _open(page, system, screens["card proposed"])
    reject, confirm = (page.get_by_role("button", name=name) for name in ("Reject", "Confirm"))
    assert reject.evaluate(_LOOK) == confirm.evaluate(_LOOK)
    sizes = [button.bounding_box() for button in (reject, confirm)]
    assert sizes[0] is not None
    assert sizes[1] is not None
    assert sizes[0]["height"] == sizes[1]["height"]
    assert abs(sizes[0]["width"] - sizes[1]["width"]) < 2
    assert page.evaluate("document.activeElement.tagName") == "BODY"
    before = rows(database, "SELECT FROM decision")
    page.keyboard.press("Enter")
    page.wait_for_timeout(300)
    expect(confirm).to_be_visible()
    assert rows(database, "SELECT FROM decision") == before


def test_the_key_that_sends_decides_nothing(
    system: WholeSystem, page: Page, database: Database
) -> None:
    before = len(rows(database, "SELECT FROM decision"))
    _sign_in(page, system, "Ben Okoro")  # Ada has asked for enough leave today
    _ask(page, "Vacation from Monday to Wednesday, please.")
    expect(page.locator(".card")).to_be_visible()
    page.keyboard.press("Enter")
    page.keyboard.press("Enter")
    page.wait_for_timeout(300)
    expect(page.locator(".card")).to_have_attribute("data-status", "proposed")
    assert len(rows(database, "SELECT FROM decision")) == before


def test_warnings_stand_above_the_choices(
    system: WholeSystem, page: Page, screens: dict[str, str]
) -> None:
    _open(page, system, screens["card with warnings"])
    warnings = page.locator(".card .warning")
    expect(warnings).to_have_count(2)
    expect(warnings.first).to_contain_text("more days than you have left")
    choices = page.get_by_role("button", name="Reject").bounding_box()
    assert choices is not None
    for warning in warnings.all():
        box = warning.bounding_box()
        assert box is not None
        assert box["y"] + box["height"] <= choices["y"]
        assert warning.locator("svg.icon").count() == 1


def test_two_years_stay_readable(system: WholeSystem, page: Page, screens: dict[str, str]) -> None:
    page.set_viewport_size({"width": 320, "height": 700})
    _open(page, system, screens["card across years"])
    for row in (f"{YEAR} 2 3 1", f"{YEAR + 1} 3 15 12"):
        expect(page.get_by_role("row", name=row)).to_be_visible()


def test_buttons_rest_while_a_decision_is_saved(
    system: WholeSystem, page: Page, screens: dict[str, str]
) -> None:
    _open(page, system, screens["card proposed"])
    waiting: list[Route] = []
    page.route("**/decision", waiting.append)
    page.get_by_role("button", name="Reject").click()
    for name in ("Reject", "Confirm"):
        expect(page.get_by_role("button", name=name)).to_be_disabled()
    expect(page.locator(".card")).to_have_attribute("aria-busy", "true")
    waiting[0].continue_()
    expect(page.locator(".card")).to_contain_text("You rejected this")


def test_a_card_goes_on_looking_after_a_reply_breaks_off(
    system: WholeSystem, page: Page, screens: dict[str, str]
) -> None:
    # The first reply is lost halfway, and the next one says that the leave is recorded.
    page.add_init_script("""
        const read = Response.prototype.text;
        let replies = 0;
        Response.prototype.text = async function () {
            if (++replies === 1) throw new TypeError("Load failed");
            const page = await read.call(this);
            return page.replace('data-status="approved"', 'data-status="done"');
        };""")
    _open(page, system, screens["card approved"])
    expect(page.locator('.card[data-status="done"]')).to_be_visible()


@pytest.mark.parametrize("screen", SENTENCES)
def test_a_decided_card_has_a_sign_and_no_button(
    system: WholeSystem, page: Page, screens: dict[str, str], screen: str
) -> None:
    _open(page, system, screens[screen])
    status = page.locator(".card .status")
    expect(status).to_contain_text(SENTENCES[screen])
    assert status.locator("svg.icon").count() == 1
    expect(page.locator(".card").get_by_role("button")).to_have_count(0)
