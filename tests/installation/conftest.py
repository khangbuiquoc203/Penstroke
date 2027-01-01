"""The product as it is shipped: the images that compose.yaml builds, and a browser.

Only the model is a stand-in, which speaks like Ollama, so that each run gives the same result.
It needs the ports 8080 and 8081, so no other installation may run. Its data has a name of its own
and is removed at the end.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from contextlib import suppress
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from typing import TYPE_CHECKING, Any

import pytest
from playwright.sync_api import sync_playwright

from penstroke.model_gateway.scripted import answer, leave_request, understanding
from scripts.first_answer import ADDRESS

if TYPE_CHECKING:
    from collections.abc import Iterator

    from playwright.sync_api import Browser, Page

ROOT = Path(__file__).parents[2]


def _reply(body: dict[str, Any]) -> str:
    """Answer as a good model would, from what this request asks for."""
    if "format" not in body:
        return "yes"  # the worker only wants the model in memory
    asked = body["format"].get("properties", {})
    message = json.loads(body["messages"][1]["content"].partition("\n")[2])["message"]
    if "intent" in asked:
        wants = "leave_request" if message.startswith("Vacation from") else "question"
        return understanding(message, intent=wants)
    if "asks_for_leave" in asked:
        first, last = re.findall(r"\d{4}-\d{2}-\d{2}", message)
        return leave_request(
            type_words="Vacation", leave_type="annual", starts_on=first, ends_on=last
        )
    if "parking" in message:
        return answer(kind="not_found")
    return answer(("You get 15 days of vacation a year.", ["S1"]))


class _Handler(BaseHTTPRequestHandler):
    def do_POST(self) -> None:
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        reply = {"message": {"role": "assistant", "content": _reply(body)}, "done_reason": "stop"}
        content = json.dumps(reply).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(content)))
        self.end_headers()
        self.wfile.write(content)

    def log_message(self, *_: object) -> None:
        """Say nothing."""


class StandIn:
    """The model's server, which can go away and come back at the same address."""

    def __init__(self) -> None:
        # Docker on Linux reaches this machine through a network of its own, not through localhost.
        self._at = ("0.0.0.0" if sys.platform == "linux" else "127.0.0.1", 0)  # noqa: S104
        self.start()

    def start(self) -> None:
        """Serve, at the first free port or at the earlier one."""
        self._server = ThreadingHTTPServer(self._at, _Handler)
        self._at = (self._at[0], self._server.server_port)
        Thread(target=self._server.serve_forever, daemon=True).start()

    def stop(self) -> None:
        """Be out of reach."""
        self._server.shutdown()
        self._server.server_close()

    @property
    def port(self) -> int:
        """The port, which stays the same."""
        return self._at[1]


class Installation:
    """One installation with a name of its own."""

    def __init__(self, settings: Path, model: StandIn) -> None:
        self.model = model
        self._command = ["docker", "compose", "--project-name", "penstroke-scenarios"]
        self._command += ["--env-file", str(settings)]

    def run(self, *arguments: str) -> subprocess.CompletedProcess[str]:
        """Run a command of Docker Compose."""
        return subprocess.run(
            [*self._command, *arguments],
            cwd=ROOT, capture_output=True, text=True, encoding="utf-8", check=False,
        )  # fmt: skip

    def must(self, *arguments: str) -> None:
        """Do the same, and stop with the output if it fails."""
        done = self.run(*arguments)
        if done.returncode:
            pytest.fail(f"{arguments}: {done.stdout[-2000:]}{done.stderr[-2000:]}")


@pytest.fixture(scope="module")
def installation(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Installation]:
    """Start it as the README says, and remove it with its data."""
    model = StandIn()
    settings = tmp_path_factory.mktemp("settings") / "env"
    example = (ROOT / ".env.example").read_text(encoding="utf-8")
    chosen = {
        "MODEL_PROVIDER": "ollama",
        "OLLAMA_ADDRESS": f"http://host.docker.internal:{model.port}",
    }
    for name, value in chosen.items():
        example = re.sub(rf"^{name}=.*$", f"{name}={value}", example, flags=re.MULTILINE)
    settings.write_text(example, encoding="utf-8", newline="\n")
    running = Installation(settings, model)
    try:
        running.must("up", "-d", "--wait")
        running.must("run", "--rm", "ops", "penstroke", "samples", "load")
        yield running
    finally:
        running.run("down", "--volumes")
        with suppress(OSError):
            model.stop()


@pytest.fixture(scope="module")
def chrome() -> Iterator[Browser]:
    """Start the Chrome of this machine."""
    with sync_playwright() as playwright, playwright.chromium.launch(channel="chrome") as browser:
        yield browser


def sign_in(browser: Browser, name: str) -> Page:
    """Return a page where this person is signed in."""
    page = browser.new_context(reduced_motion="reduce").new_page()
    page.set_default_timeout(20_000)
    page.goto(ADDRESS)
    page.get_by_role("link", name=name).click()
    page.get_by_label("Your question").wait_for()
    return page
