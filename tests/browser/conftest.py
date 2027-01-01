"""A real browser. Chrome is on every GitHub runner, and nothing is downloaded."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from typing import TYPE_CHECKING

import pytest
from playwright.sync_api import sync_playwright

from penstroke.core.database import run
from tests.browser.checking import watch
from tests.handbooks import publish_folder, write
from tests.screens import add_every_screen

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path

    from playwright.sync_api import Browser, Page

    from proofs.throwaway import Database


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
    """Return a page of a fresh profile, which gives up after 10 seconds.

    The test also fails if the browser reports a broken rule of the content policy, an error in
    our script, or a request to another address.
    """
    context = chrome.new_context(reduced_motion="reduce")
    context.set_default_timeout(10_000)
    found = watch(context)
    yield context.new_page()
    context.close()
    assert found == []


@pytest.fixture
def unwatched_page(chrome: Browser) -> Iterator[Page]:
    """Return a page for a control that breaks the rules on purpose."""
    context = chrome.new_context()
    context.set_default_timeout(10_000)
    yield context.new_page()
    context.close()


@pytest.fixture
def screens(database: Database) -> dict[str, str]:
    """Return the address of every screen, by its name."""
    return add_every_screen(database)


@pytest.fixture
def handbook(database: Database, screens: dict[str, str], tmp_path: Path) -> None:
    """Publish a handbook for the company of the screens."""
    assert screens
    pages = write(tmp_path, vacation="Everyone gets 15 days of vacation.")
    with ThreadPoolExecutor() as pool:  # Playwright already runs a loop in this thread
        pool.submit(lambda: run(publish_folder(database, "clef", pages))).result()
