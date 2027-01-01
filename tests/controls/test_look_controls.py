"""The checks of the pages notice what they are for."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from playwright.sync_api import sync_playwright

from tests.browser.checking import faults, is_too_wide, watch
from tests.contract.test_http import POLICY
from tests.unit.test_look import ROOT, outside_files, problems_of

if TYPE_CHECKING:
    from pathlib import Path

    from playwright.sync_api import Route

pytestmark = pytest.mark.control

_GOOD = (
    '<!doctype html><html lang="en"><title>x</title><main><h1>x</h1>'
    "<label for=a>Name</label><input id=a>{}</main></html>"
)


def test_one_changed_byte_is_noticed(tmp_path: Path) -> None:
    for entry in outside_files():
        copy = tmp_path / entry["file"]
        copy.parent.mkdir(parents=True)
        copy.write_bytes((ROOT / entry["file"]).read_bytes() + b" ")
        assert problems_of(entry, tmp_path, "") == [
            "is not the published file",
            "is not credited in NOTICE",
        ]


def _look_at(html: str) -> tuple[list[str], list[str], bool]:
    """Show this page under our policy, and return what was noticed."""

    def reply(route: Route) -> None:
        if route.request.url == "http://clef.localhost/":
            headers = {"Content-Security-Policy": POLICY}
            route.fulfill(body=html, content_type="text/html", headers=headers)
        else:
            route.abort()

    with sync_playwright() as playwright, playwright.chromium.launch(channel="chrome") as browser:
        context = browser.new_context(viewport={"width": 320, "height": 600})
        broken = watch(context)
        context.route("**/*", reply)
        page = context.new_page()
        page.goto("http://clef.localhost/")
        page.wait_for_timeout(200)
        return broken, faults(page), is_too_wide(page)


def test_a_good_page_passes() -> None:
    assert _look_at(_GOOD.format("")) == ([], [], False)


@pytest.mark.parametrize(
    ("bad", "said"),
    [
        ('<p style="color:red">x</p>', "Content Security Policy"),
        ("<script>1</script>", "Content Security Policy"),
        ('<a href="/" onclick="1">x</a>', "Content Security Policy"),
        ('<img alt="" src="https://evil.test/x">', "Content Security Policy"),
    ],
)
def test_a_broken_rule_is_noticed(bad: str, said: str) -> None:
    broken, _, _ = _look_at(_GOOD.format(bad))
    assert any(said in what for what in broken)


@pytest.mark.parametrize(
    ("bad", "rule"),
    [
        ("<input>", "label"),
        ('<font color="#cccccc">Hard to read</font>', "color-contrast"),
        ("<button></button>", "button-name"),
    ],
)
def test_a_fault_for_some_people_is_noticed(bad: str, rule: str) -> None:
    _, found, _ = _look_at(_GOOD.format(bad))
    assert [what.partition(":")[0] for what in found] == [rule]


def test_a_page_that_is_too_wide_is_noticed() -> None:
    assert _look_at(_GOOD.format('<table width="900"><tr><td>x</table>'))[2]
