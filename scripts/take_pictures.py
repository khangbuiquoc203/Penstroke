"""Save a picture of every screen, with invented data: python -m scripts.take_pictures FOLDER."""

from __future__ import annotations

import sys
from html import escape
from pathlib import Path
from typing import TYPE_CHECKING
from uuid import uuid4

from playwright.sync_api import sync_playwright

from penstroke.model_gateway.scripted import ScriptedModel
from proofs.throwaway import new_database, remove_server, start_server
from proofs.whole_system import everything_in_background
from tests.screens import PEOPLE, add_every_screen

if TYPE_CHECKING:
    from collections.abc import Iterator

    from playwright.sync_api import Browser, Page

SIZES = {"desktop": (1200, 800), "phone": (390, 844)}


def _screens(page: Page, address: str, paths: dict[str, str]) -> Iterator[str]:
    """Open every screen, one after another, and say which it is."""
    page.goto(address)
    yield "sign-in"
    page.get_by_role("link", name=PEOPLE[0].name).click()
    page.get_by_role("heading", name="Ask about your handbook").wait_for()
    yield "start"
    for name, path in paths.items():
        page.goto(address + path)
        yield name
    page.goto(address + paths["answer"])
    page.locator("a.citation").first.click()
    page.locator(".passage").wait_for()
    yield "source"
    page.goto(f"{address}/nothing-here")
    yield "error"


def _take(browser: Browser, address: str, paths: dict[str, str], folder: Path) -> list[str]:
    names: list[str] = []
    for look in ("light", "dark"):
        for size, (width, height) in SIZES.items():
            context = browser.new_context(
                color_scheme="dark" if look == "dark" else "light",
                viewport={"width": width, "height": height},
                reduced_motion="reduce",
            )
            page = context.new_page()
            for screen in _screens(page, address, paths):
                name = f"{screen.replace(' ', '-')}.{size}.{look}.png"
                page.screenshot(path=folder / name)
                names.append(name)
            if size == "phone":
                page.goto(address)
                page.get_by_role("button", name="Conversations").click()
                names.append(f"conversations.{size}.{look}.png")
                page.screenshot(path=folder / names[-1])
            context.close()
    return names


def _overview(names: list[str]) -> str:
    """Return one page that shows all pictures."""
    pictures = "".join(
        f'<figure><img src="{escape(name)}" alt=""><figcaption>{escape(name)}</figcaption></figure>'
        for name in sorted(names)
    )
    style = (
        "body{font:14px system-ui;display:flex;flex-wrap:wrap;gap:24px;background:#999}"
        "figure{margin:0}img{height:480px;display:block}"
    )
    head = f'<!doctype html><meta charset="utf-8"><title>Screens</title><style>{style}</style>'
    return head + pictures


def main(folder: Path) -> None:
    """Start everything, take the pictures, and remove everything again."""
    folder.mkdir(parents=True, exist_ok=True)
    container = f"penstroke-pictures-{uuid4().hex}"
    try:
        with (
            new_database(start_server(container)) as database,
            sync_playwright() as playwright,
            playwright.chromium.launch(channel="chrome") as browser,
        ):
            paths = add_every_screen(database)
            with everything_in_background(database, ScriptedModel(lambda _: ""), PEOPLE) as system:
                names = _take(browser, system.addresses.of("clef"), paths, folder)
    finally:
        remove_server(container)
    (folder / "index.html").write_text(_overview(names), encoding="utf-8")
    sys.stdout.write(f"{len(names)} pictures: {(folder / 'index.html').resolve()}\n")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
