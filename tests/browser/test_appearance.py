"""Light or dark: as the device says, unless the person chose."""

from __future__ import annotations

from typing import TYPE_CHECKING, Literal

import pytest
from playwright.sync_api import expect

from penstroke.model_gateway.scripted import ScriptedModel
from proofs.whole_system import everything_in_background
from tests.browser.test_question import _sign_in
from tests.screens import PEOPLE

if TYPE_CHECKING:
    from collections.abc import Iterator

    from playwright.sync_api import Page, Response

    from proofs.throwaway import Database
    from proofs.whole_system import WholeSystem

_IS_DARK = "document.documentElement.classList.contains('dark')"


@pytest.fixture
def system(database: Database, screens: dict[str, str]) -> Iterator[WholeSystem]:
    """Run everything."""
    assert screens
    with everything_in_background(database, ScriptedModel(lambda _: ""), PEOPLE) as running:
        yield running


@pytest.mark.parametrize(("scheme", "file"), [("light", "logo.svg"), ("dark", "logo-dark.svg")])
def test_the_logo_fits_the_background(
    system: WholeSystem, page: Page, scheme: Literal["light", "dark"], file: str
) -> None:
    page.emulate_media(color_scheme=scheme)
    fetched: dict[str, int] = {}

    def keep(reply: Response) -> None:
        fetched.setdefault(reply.url, reply.status)

    page.on("response", keep)
    _sign_in(page, system)
    page.wait_for_load_state("networkidle")
    # Once from the sign-in service for trying Penstroke, and once from Penstroke.
    logos = {url: status for url, status in fetched.items() if "/static/logo" in url}
    assert [url.endswith(f"/{file}") for url in logos] == [True, True], logos
    assert set(logos.values()) == {200}
    logo = page.get_by_role("link", name="Penstroke", exact=True)
    assert file in logo.evaluate("link => getComputedStyle(link).backgroundImage")
    box = logo.bounding_box()
    assert box is not None
    assert box["width"] * 1135 / 1183 >= 110, "below 110 points the name cannot be read"


def test_dark_from_the_first_moment(system: WholeSystem, page: Page) -> None:
    page.emulate_media(color_scheme="dark")
    _sign_in(page, system)
    # Our other script is missing, so only what runs before the first paint can have done it.
    page.route("**/app.js", lambda route: route.abort())
    page.reload()
    assert page.evaluate(_IS_DARK)
    page.emulate_media(color_scheme="light")
    page.reload()
    assert not page.evaluate(_IS_DARK)


def test_a_choice_wins_and_stays(system: WholeSystem, page: Page) -> None:
    page.emulate_media(color_scheme="light")
    _sign_in(page, system)
    choice = page.get_by_label("Appearance")
    choice.select_option("Dark")
    assert page.evaluate(_IS_DARK)
    page.reload()
    assert page.evaluate(_IS_DARK)
    expect(choice).to_have_value("dark")
    choice.select_option("Same as device")
    assert not page.evaluate(_IS_DARK)
    page.emulate_media(color_scheme="dark")
    expect(page.locator("html.dark")).to_have_count(1)  # follows the device without a reload


@pytest.mark.parametrize(
    "harm",
    [
        "localStorage.setItem('theme', 'purple')",
        "Object.defineProperty(window, 'localStorage', {get() { throw new Error('blocked'); }})",
    ],
)
def test_a_strange_or_blocked_store_does_no_harm(
    system: WholeSystem, page: Page, harm: str
) -> None:
    page.emulate_media(color_scheme="dark")
    page.add_init_script(harm)
    _sign_in(page, system)
    assert page.evaluate(_IS_DARK)
    page.get_by_label("Appearance").select_option("Light")
    assert not page.evaluate(_IS_DARK)
