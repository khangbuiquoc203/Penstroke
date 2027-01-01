"""On a phone, with a keyboard, with large text, with a screen reader: everybody can do it all."""

from __future__ import annotations

from typing import TYPE_CHECKING, Literal

import pytest
from playwright.sync_api import expect

from penstroke.model_gateway.scripted import ScriptedModel
from proofs.whole_system import everything_in_background
from tests.browser.checking import faults, is_too_wide, watch
from tests.browser.test_question import _sign_in
from tests.screens import PEOPLE

if TYPE_CHECKING:
    from collections.abc import Iterator

    from playwright.sync_api import Browser, Page

    from proofs.throwaway import Database
    from proofs.whole_system import WholeSystem


@pytest.fixture
def system(database: Database, screens: dict[str, str]) -> Iterator[WholeSystem]:
    """Run everything, with something on every screen."""
    assert screens
    with everything_in_background(database, ScriptedModel(lambda _: ""), PEOPLE) as running:
        yield running


def _pages(system: WholeSystem, screens: dict[str, str], page: Page) -> Iterator[str]:
    """Open every screen, one after another, and say which it is."""
    address = system.addresses.of("clef")
    page.goto(address)
    yield "sign-in"
    _sign_in(page, system)
    yield "start"
    for name, path in screens.items():
        page.goto(address + path)
        yield name
    page.goto(address + screens["answer"])
    page.locator("a.citation").first.click()
    expect(page.locator(".passage")).to_be_visible()
    yield "source"
    page.goto(f"{address}/nothing-here")
    yield "error"


@pytest.mark.parametrize("appearance", ["light", "dark"])
def test_no_screen_has_a_known_fault(
    system: WholeSystem,
    screens: dict[str, str],
    browser: Browser,
    appearance: Literal["light", "dark"],
) -> None:
    context = browser.new_context(
        color_scheme=appearance, reduced_motion="reduce", ignore_https_errors=True
    )
    broken = watch(context)
    page = context.new_page()
    found = {name: faults(page) for name in _pages(system, screens, page)}
    assert len(found) == len(screens) + 4
    assert {name: what for name, what in found.items() if what} == {}
    assert broken == []


@pytest.mark.parametrize(("width", "zoom"), [(320, 1), (640, 2), (1200, 1)])
def test_nothing_is_cut_off(
    system: WholeSystem, screens: dict[str, str], page: Page, width: int, zoom: int
) -> None:
    # Text at 200% on a small window leaves half of its width.
    page.set_viewport_size({"width": width // zoom, "height": 700 // zoom})
    wide = [name for name in _pages(system, screens, page) if is_too_wide(page)]
    assert wide == []


def test_targets_are_large_enough(system: WholeSystem, screens: dict[str, str], page: Page) -> None:
    page.set_viewport_size({"width": 320, "height": 700})
    small = []
    for name in _pages(system, screens, page):
        for target in page.locator("button:visible, a.btn:visible, a.citation:visible").all():
            box = target.bounding_box()
            if box is None or min(box["width"], box["height"]) < 24:
                small.append((name, target.inner_text()))
    assert small == []


def _reach(page: Page, name: str) -> None:
    """Press Tab until the element with this name has the focus, and see that this is visible."""
    # Safari leaves links out, unless the person presses Option too or changes a setting. Its
    # engine here knows neither, so links get the focus directly. docs/accessibility.md says so.
    engine = page.context.browser.browser_type.name if page.context.browser else ""
    link = page.get_by_role("link", name=name)
    for _ in range(40):
        page.keyboard.press("Tab")
        if engine == "webkit" and link.count():
            link.first.focus()
        here = page.evaluate(
            "() => { const at = document.activeElement, look = getComputedStyle(at);"
            " if (at === document.body) return null;"
            " return [at.getAttribute('aria-label') ?? at.labels?.[0]?.textContent"
            " ?? at.textContent, look.outlineStyle !== 'none' || look.boxShadow !== 'none']; }"
        )
        if here and name in here[0]:
            assert here[1], f"nobody sees that {name} has the focus"
            return
    pytest.fail(f"Tab never reached {name}")


def test_a_keyboard_is_enough(system: WholeSystem, screens: dict[str, str], page: Page) -> None:
    address = system.addresses.of("clef")
    page.goto(address)
    _reach(page, "Ada Rivers")
    page.keyboard.press("Enter")
    expect(page.get_by_role("heading", name="Ask about your handbook")).to_be_visible()
    _reach(page, "Skip to content")
    _reach(page, "Your question")
    page.goto(address + screens["answer"])
    _reach(page, "S1")
    page.keyboard.press("Enter")
    expect(page.locator(".passage")).to_be_visible()
    page.goto(address + screens["card proposed"])
    _reach(page, "Reject")
    _reach(page, "Confirm")
    page.keyboard.press("Space")
    expect(page.locator(".card")).to_contain_text("Recorded")


def test_the_way_past_the_menu_is_outlined_whenever_it_shows(
    system: WholeSystem, page: Page
) -> None:
    # After a click, browsers draw no outline of their own around what gets the focus next.
    _sign_in(page, system)
    page.get_by_role("heading", name="Ask about your handbook").click()
    skip = page.get_by_role("link", name="Skip to content")
    skip.evaluate("link => link.focus()")
    expect(skip).to_be_in_viewport()
    assert skip.evaluate("link => getComputedStyle(link).outlineStyle") != "none"


def test_words_for_screen_readers_are_not_drawn(
    system: WholeSystem, screens: dict[str, str], page: Page
) -> None:
    _sign_in(page, system)
    page.goto(system.addresses.of("clef") + screens["answer"])
    for words in ("You asked:", "Penstroke answered:"):
        box = page.get_by_text(words).bounding_box()
        assert box is not None
        assert box["width"] <= 1


def test_news_is_announced(system: WholeSystem, screens: dict[str, str], page: Page) -> None:
    _sign_in(page, system)
    page.goto(system.addresses.of("clef") + screens["working"])
    result = page.locator(".result")
    assert result.get_attribute("aria-live") == "polite"
    assert result.locator("[aria-live], [role=status], [role=alert]").count() == 0, "said once"
