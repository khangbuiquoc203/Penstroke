"""What people do with Penstroke, from a first question to a day without the model."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from typing import TYPE_CHECKING

import pytest
from playwright.sync_api import expect

from scripts.first_answer import ADDRESS
from tests.installation.conftest import sign_in

if TYPE_CHECKING:
    from pathlib import Path

    from playwright.sync_api import Browser, Page

    from tests.installation.conftest import Installation

pytestmark = pytest.mark.installation
_TUESDAY = 1


@pytest.fixture(scope="module")
def ada(installation: Installation, chrome: Browser) -> Page:
    """Return the page of the person who does most here."""
    assert installation
    return sign_in(chrome, "Ada Rivers")


def _ask(page: Page, words: str) -> str:
    """Ask in a new conversation, wait for the end, and return its address."""
    page.goto(ADDRESS)
    page.get_by_label("Your question").fill(words)
    page.get_by_role("button", name="Send").click()
    page.wait_for_url("**/conversations/*")
    page.locator('.result:not([data-kind="working"])').wait_for()
    return page.url


def _expect_kind(page: Page, kind: str) -> None:
    expect(page.locator(".result").last).to_have_attribute("data-kind", kind)


def _three_days(weeks: int) -> str:
    """Return a request from Tuesday to Thursday, next month, away from the sample holidays."""
    today = datetime.now(UTC).date()
    following = (today.replace(day=1) + timedelta(days=32)).replace(day=12)
    first = following + timedelta(days=(_TUESDAY - following.weekday()) % 7 - 7 * weeks)
    return f"Vacation from {first} to {date.fromordinal(first.toordinal() + 2)}, please."


def test_an_answer_opens_its_source(ada: Page) -> None:
    _ask(ada, "How many vacation days do I get?")
    _expect_kind(ada, "answer")
    ada.locator("a.citation").first.click()
    expect(ada.locator(".passage")).to_contain_text("vacation", ignore_case=True)


def test_what_the_handbook_does_not_say_is_not_found(ada: Page) -> None:
    _ask(ada, "Is there a parking space for me?")
    _expect_kind(ada, "not_found")


def test_leave_is_recorded_once_and_only_after_the_decision(ada: Page, chrome: Browser) -> None:
    first, same_days = _ask(ada, _three_days(0)), _ask(ada, _three_days(0))
    ada.goto(first)
    card = ada.locator(".card")
    expect(card.locator("tbody td")).to_have_text(["3", "15", "12"])
    expect(card).to_contain_text("Nothing is recorded until you confirm")

    ada.get_by_role("button", name="Confirm").click()
    expect(card).to_contain_text("Recorded. Your leave is booked.")
    ada.reload()
    expect(card).to_contain_text("Recorded. Your leave is booked.")

    ada.goto(same_days)
    ada.get_by_role("button", name="Confirm").click()
    expect(card).to_contain_text("You already have leave on at least one of these days.")

    _ask(ada, _three_days(1))
    expect(card.locator("tbody td")).to_have_text(["3", "12", "9"])

    reply = sign_in(chrome, "Ben Okoro").goto(first)
    assert reply is not None
    assert reply.status == 404


def test_without_the_model_people_get_passages_and_can_still_decide(
    ada: Page, installation: Installation
) -> None:
    waiting = _ask(ada, _three_days(1))
    installation.model.stop()
    try:
        _ask(ada, "How many vacation days do I get?")
        _expect_kind(ada, "passages_only")
        ada.goto(waiting)
        ada.get_by_role("button", name="Confirm").click()
        expect(ada.locator(".card")).to_contain_text("Recorded. Your leave is booked.")
    finally:
        installation.model.start()


def test_a_restricted_page_stops_the_handbook_and_the_old_one_stays(
    ada: Page, installation: Installation, tmp_path: Path
) -> None:
    page = "---\nvisibility: managers\n---\n# Salaries\n\nA secret.\n"
    (tmp_path / "salaries.md").write_text(page, encoding="utf-8")
    tmp_path.chmod(0o755)  # the part runs as another user
    done = installation.run(
        *("run", "--rm", "--volume", f"{tmp_path}:/handbook:ro", "ops"),
        *("penstroke", "handbook", "publish", "clef", "/handbook"),
    )
    assert done.returncode != 0
    assert "salaries.md" in done.stdout + done.stderr
    _ask(ada, "How many vacation days do I get?")
    _expect_kind(ada, "answer")
