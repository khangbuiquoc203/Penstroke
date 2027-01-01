"""A real browser. Chrome is on every GitHub runner, and nothing is downloaded."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from playwright.sync_api import sync_playwright

if TYPE_CHECKING:
    from collections.abc import Iterator

    from playwright.sync_api import Browser, Page


@pytest.fixture
def chrome() -> Iterator[Browser]:
    """Start the Chrome that is installed on this machine.

    For each test, because Playwright keeps a loop running in the thread, and other tests need it.
    """
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="chrome")
        yield browser
        browser.close()


@pytest.fixture
def page(chrome: Browser) -> Iterator[Page]:
    """Return a page of a fresh profile, which gives up after 10 seconds."""
    context = chrome.new_context()
    context.set_default_timeout(10_000)
    yield context.new_page()
    context.close()
