"""People who ask, confirm and reject, and who press the button again after an error."""

from __future__ import annotations

import asyncio
import random
import re
import uuid
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from datetime import timedelta
from typing import TYPE_CHECKING, Any

import httpx2

from penstroke.front_door.session import COOKIE, Sessions, SignedIn
from tests.leave import MONDAY

if TYPE_CHECKING:
    from collections.abc import AsyncIterator, Callable, Iterable
    from datetime import date
    from uuid import UUID

    from tests.leave import Stored

COMPANY = "clef"
_AGAIN_AFTER = 0.3  # seconds
_ACCEPTED, _TOO_LATE = 202, 409
_IS_APPROVED = {"approved", "done", "refused"}


@dataclass
class Promises:
    """What the product told people. Nothing of this may be lost."""

    asked: int = 0
    questions: set[UUID] = field(default_factory=set)
    approved: set[UUID] = field(default_factory=set)
    rejected: set[UUID] = field(default_factory=set)
    errors: int = 0  # replies that never came, or said that something is broken


@dataclass(frozen=True)
class Person:
    """One person with a browser."""

    number: int
    http: httpx2.AsyncClient
    promises: Promises

    async def keep_asking(self, is_over: Callable[[], bool]) -> None:
        """Ask one thing after another. Of ten, seven are requests for leave."""
        turn = 0
        while not is_over():
            day = working_day(turn)
            wants_leave = turn % 10 not in {2, 5, 8}
            turn += 1
            body = f"I want vacation on {day}." if wants_leave else "How much vacation do we get?"
            await self._ask(body, reject=turn % 10 == 0)

    async def keep_deciding(self, cards: Iterable[Stored], is_over: Callable[[], bool]) -> None:
        """Confirm one waiting card after another. One of ten is rejected."""
        for count, card in enumerate(cards):
            if is_over():
                return
            await self._decide(card.id, card.hash.hex(), reject=count % 10 == 0)
            await asyncio.sleep(random.uniform(0.5, 2.5))  # noqa: S311 (not a secret)

    async def _ask(self, body: str, *, reject: bool) -> None:
        message = {"message_id": str(uuid.uuid4()), "conversation_id": None, "body": body}
        self.promises.asked += 1
        sent = await self._insist("POST", "/messages", {_ACCEPTED}, message)
        turn_id = sent.json()["turn_id"]
        self.promises.questions.add(uuid.UUID(turn_id))
        page = (await self._insist("GET", f"/turns/{turn_id}", {200})).text
        if (card := re.search(r'data-proposal="([^"]+)" data-hash="([^"]+)"', page)) is not None:
            await self._decide(uuid.UUID(card[1]), card[2], reject=reject)

    async def _decide(self, proposal_id: UUID, content_hash: str, *, reject: bool) -> None:
        verdict = "reject" if reject else "approve"
        decision = {"verdict": verdict, "content_hash": content_hash}
        path = f"/proposals/{proposal_id}"
        reply = await self._insist("POST", f"{path}/decision", {_ACCEPTED, _TOO_LATE}, decision)
        if reply.status_code == _TOO_LATE:  # an earlier try was saved, but its reply got lost
            page = (await self._insist("GET", path, {200})).text
            status = re.search(r'data-status="([^"]+)"', page)
            decided = "rejected" if reject else "approved"
            if status is None or (status[1] not in _IS_APPROVED if not reject
                                  else status[1] != "rejected"):  # fmt: skip
                msg = f"The card is not {decided}: {status and status[1]}"
                raise AssertionError(msg)
        (self.promises.rejected if reject else self.promises.approved).add(proposal_id)

    async def _insist(
        self, method: str, path: str, wanted: set[int], json: dict[str, Any] | None = None
    ) -> httpx2.Response:
        """Send the same thing until there is a proper reply."""
        while True:
            try:
                reply = await self.http.request(method, path, json=json)
            except httpx2.TransportError:
                self.promises.errors += 1
            else:
                if reply.status_code in wanted:
                    return reply
                if reply.status_code >= 500:  # noqa: PLR2004
                    self.promises.errors += 1
                elif reply.status_code != _ACCEPTED:  # 202 while a question is being worked on
                    msg = f"{method} {path} gave {reply.status_code}"
                    raise AssertionError(msg)
            await asyncio.sleep(_AGAIN_AFTER)


def working_day(number: int) -> date:
    """Return another day each time, so that no request overlaps an earlier one."""
    return MONDAY + timedelta(days=number // 5 * 7 + number % 5)


@asynccontextmanager
async def person(
    number: int, port: int, sessions: Sessions, promises: Promises
) -> AsyncIterator[Person]:
    """Sign someone in."""
    cookie = sessions.issue(SignedIn(COMPANY, number, "Ada"))
    session = sessions.read(cookie, COMPANY)
    if session is None:
        raise RuntimeError
    headers = {
        "Host": f"{COMPANY}.localhost:{port}",
        "Cookie": f"{COOKIE}={cookie}",
        "X-Request-Token": session.request_token,
    }
    async with httpx2.AsyncClient(
        base_url=f"http://127.0.0.1:{port}", headers=headers, timeout=10
    ) as http:
        yield Person(number, http, promises)
