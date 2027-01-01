"""Asking a question in a real browser, from sign-in to the source."""

from __future__ import annotations

import threading
from concurrent.futures import ThreadPoolExecutor
from typing import TYPE_CHECKING

import psycopg
import pytest
from playwright.sync_api import expect

from penstroke.core.database import run
from penstroke.model_gateway.scripted import ScriptedModel, answer, understanding
from penstroke.test_sign_in.app import Person
from proofs.whole_system import everything_in_background
from tests.handbooks import add_company, publish_folder, write

if TYPE_CHECKING:
    from pathlib import Path

    from playwright.sync_api import Page, Request

    from penstroke.model_gateway.gateway import Request as ModelRequest
    from proofs.throwaway import Database
    from proofs.whole_system import WholeSystem

PEOPLE = [Person("clef", 1, "Ada Rivers"), Person("clef", 2, "Ben Okoro")]
HOSTILE = (
    '<script>document.title="owned"</script>'
    '<img src="https://evil.test/x" onerror="document.title=1">'
    ' <a href="https://evil.test">click</a> [link](https://evil.test) javascript:alert(1)'
)


@pytest.fixture
def clef(database: Database, tmp_path: Path) -> Database:
    """Return a database with one company and a hostile handbook."""
    add_company(database, "clef")
    pages = write(tmp_path, vacation=f"Everyone gets 15 days of vacation. {HOSTILE}")
    # In a thread, because Playwright already runs a loop in this one.
    with ThreadPoolExecutor() as pool:
        pool.submit(lambda: run(publish_folder(database, "clef", pages))).result()
    return database


def _sign_in(page: Page, system: WholeSystem, name: str = "Ada Rivers") -> None:
    page.goto(system.addresses.of("clef"))
    page.get_by_role("link", name=name).click()
    expect(page.get_by_role("heading", name="Ask about your handbook")).to_be_visible()


def _ask(page: Page, text: str) -> None:
    page.get_by_label("Your question").fill(text)
    page.get_by_role("button", name="Send").click()


def test_from_sign_in_to_the_source_and_nothing_hostile_works(clef: Database, page: Page) -> None:
    writing, may_write = threading.Event(), threading.Event()

    def script(request: ModelRequest) -> str:
        if request.purpose == "understand":
            return understanding()
        writing.set()
        assert may_write.wait(10)
        return answer((f"You get 15 days. {HOSTILE}", ["S1"]))

    outside: list[str] = []

    def note(request: Request) -> None:
        if "localhost" not in request.url:
            outside.append(request.url)

    page.on("request", note)
    page.on("dialog", lambda dialog: outside.append(dialog.message))
    with everything_in_background(clef, ScriptedModel(script), PEOPLE) as system:
        _sign_in(page, system)
        _ask(page, f"How many days? {HOSTILE}")
        result = page.locator(".result")
        expect(result.locator(".step")).to_have_text("Writing an answer")
        assert "15 days" not in result.inner_text(), "no text before it is checked"
        may_write.set()
        expect(result).to_contain_text("You get 15 days.")
        expect(result).to_contain_text("<script>")

        # The only links are ours.
        links = page.locator("a").evaluate_all("links => links.map(link => link.href)")
        assert all(link.startswith(system.addresses.of("clef")) for link in links)
        assert page.locator("img, iframe, main script").count() == 0

        # After a reload the same answer is there.
        page.reload()
        expect(result).to_contain_text("You get 15 days.")

        # The source is a copy: it stays when the handbook is gone.
        with psycopg.connect(clef.admin) as admin:
            admin.execute("DELETE FROM passage")
        page.locator("a.citation").first.click()
        expect(page.get_by_role("heading", name="Vacation")).to_be_visible()
        expect(page.locator(".passage")).to_contain_text("Everyone gets 15 days of vacation.")
        assert page.title() == "S1 · Penstroke"
        assert outside == []


def test_a_second_question_stays_in_the_conversation(clef: Database, page: Page) -> None:
    replies = iter(["First reply.", "Second reply."])

    def script(request: ModelRequest) -> str:
        if request.purpose == "understand":
            return understanding()
        return answer((next(replies), ["S1"]))

    with everything_in_background(clef, ScriptedModel(script), PEOPLE) as system:
        _sign_in(page, system)
        _ask(page, "First question")
        expect(page.locator(".result")).to_contain_text("First reply.")
        _ask(page, "Second question")
        expect(page.locator(".result").nth(1)).to_contain_text("Second reply.")
        expect(page.locator(".question")).to_have_text(["First question", "Second question"])
        page.get_by_role("link", name="Penstroke").click()
        expect(page.locator(".conversations a")).to_have_text(["First question"])
        page.get_by_role("button", name="Sign out").click()
        expect(page.get_by_role("heading", name="Test sign-in")).to_be_visible()


def test_a_limit_is_explained_and_the_question_is_not_lost(clef: Database, page: Page) -> None:
    with psycopg.connect(clef.admin) as admin:
        admin.execute("UPDATE company SET daily_questions = 1")

    def script(request: ModelRequest) -> str:
        return understanding() if request.purpose == "understand" else answer(kind="not_found")

    model = ScriptedModel(script)
    with everything_in_background(clef, model, PEOPLE) as system:
        _sign_in(page, system)
        _ask(page, "What is the meaning of life?")
        expect(page.locator(".result")).to_contain_text("could not find an answer")
        _ask(page, "Another one")
        expect(page.get_by_role("alert")).to_contain_text("limit for questions")
        expect(page.get_by_role("alert")).to_contain_text("try again in about")
        expect(page.get_by_label("Your question")).to_have_value("Another one")
