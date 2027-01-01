"""Ask a question as a browser does, from sending it to reading the result."""

from __future__ import annotations

import uuid
from contextlib import asynccontextmanager
from time import perf_counter
from typing import TYPE_CHECKING

import httpx2

from penstroke.front_door.session import COOKIE, SignedIn

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

    from proofs.whole_system import WholeSystem

STEPS = ["saved", "understanding", "searching", "writing", "checking", "finished", "shown"]
_PATIENCE = 120.0  # seconds without any news

type Times = dict[str, float]


@asynccontextmanager
async def browser_of(system: WholeSystem, company: str) -> AsyncIterator[httpx2.AsyncClient]:
    """Return a client that is signed in as the company's first person."""
    cookie = system.sessions.issue(SignedIn(company, 1, "Ada"))
    session = system.sessions.read(cookie, company)
    if session is None:
        raise RuntimeError
    headers = {
        "Host": f"{company}.localhost:{system.port}",
        "Cookie": f"{COOKIE}={cookie}",
        "X-Request-Token": session.request_token,
    }
    async with httpx2.AsyncClient(
        base_url=f"http://127.0.0.1:{system.port}", headers=headers, timeout=_PATIENCE
    ) as http:
        yield http


async def ask(http: httpx2.AsyncClient, question: str) -> tuple[str, Times, str]:
    """Return the turn's ID, the second at which each step was visible, and the page."""
    started = perf_counter()
    times: Times = {}
    message = {"message_id": str(uuid.uuid4()), "conversation_id": None, "body": question}
    sent = (await http.post("/messages", json=message)).raise_for_status().json()
    times["saved"] = perf_counter() - started
    async with http.stream("GET", f"/turns/{sent['turn_id']}/events") as events:
        async for line in events.aiter_lines():
            name = {"data: done": "finished"}.get(line, line.removeprefix("data: "))
            if line.startswith("data: ") and name in STEPS:
                times[name] = perf_counter() - started
    page = await http.get(f"/turns/{sent['turn_id']}")
    times["shown"] = perf_counter() - started
    return sent["turn_id"], times, page.text
