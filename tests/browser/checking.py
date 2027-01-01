"""What every page must respect, and what a browser says when it does not."""

from __future__ import annotations

import re
from pathlib import Path
from typing import TYPE_CHECKING
from urllib.parse import urlsplit

if TYPE_CHECKING:
    from playwright.sync_api import BrowserContext, ConsoleMessage, Page, Request

_AXE = (Path(__file__).parent / "axe.min.js").read_text(encoding="utf-8")
# How Chrome and Safari, and then Firefox, report a request that was refused or got lost.
_LOST = re.compile(r"Failed to load resource|Firefox can.t establish a connection to the server")
_RULES = ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa", "best-practice"]


def watch(context: BrowserContext) -> list[str]:
    """Return a list that fills with every broken rule, script error and foreign address."""
    found: list[str] = []

    def hear(message: ConsoleMessage) -> None:
        # A refused or lost request is also an "error", and pages explain those themselves.
        if message.type == "error" and not _LOST.search(message.text):
            found.append(message.text)

    def see(request: Request) -> None:
        parts = urlsplit(request.url)
        if parts.scheme in {"http", "https"} and not f"{parts.hostname}".endswith("localhost"):
            found.append(f"asked {parts.hostname}")

    context.on("console", hear)
    context.on("weberror", lambda error: found.append(str(error.error)))
    context.on("request", see)
    return found


def faults(page: Page) -> list[str]:
    """Return what axe-core finds against WCAG 2.2 level AA, with the place."""
    page.evaluate(_AXE)
    result = page.evaluate("rules => axe.run({runOnly: rules})", _RULES)
    return [f"{rule['id']}: {node['html'][:120]}" for rule in result["violations"]
            for node in rule["nodes"]]  # fmt: skip


def is_too_wide(page: Page) -> bool:
    """Say whether the page needs sideways scrolling."""
    return bool(page.evaluate("document.documentElement.scrollWidth > innerWidth"))
