"""A front door with its test sign-in, and visitors who keep cookies as a browser does."""

from __future__ import annotations

from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from http.cookies import SimpleCookie
from typing import TYPE_CHECKING, Any
from urllib.parse import urljoin, urlsplit
from uuid import uuid4

import httpx2
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from penstroke.core.addresses import Addresses
from penstroke.core.database import Database as Connections
from penstroke.core.keys import derive_secret
from penstroke.front_door.app import FrontDoor, create_app
from penstroke.front_door.events import Progress
from penstroke.front_door.session import COOKIE, Sessions, SignedIn
from penstroke.front_door.sign_in import Provider, SignIn
from penstroke.test_sign_in.app import Person
from penstroke.test_sign_in.app import create_app as create_sign_in
from proofs.serving import issuer

if TYPE_CHECKING:
    from collections.abc import AsyncIterator, Collection

    from starlette.types import ASGIApp

    from proofs.throwaway import Database

BASE = "https://penstroke.test"
SIGN_IN = "https://sign-in.test"
COMPANIES = ["clef", "other"]
PEOPLE = [Person("clef", 1, "Ada"), Person("clef", 2, "Ben"), Person("other", 1, "Olga")]
_KEY = Ed25519PrivateKey.generate()
SESSIONS = Sessions(derive_secret(_KEY, "session"))


def callbacks(addresses: Addresses) -> dict[str, str]:
    """Return where the sign-in may send people back to."""
    return {f"{address}/sign-in/callback": slug for address, slug in addresses.all().items()}


@dataclass
class Visitor:
    """A browser: one cookie jar for each address, and no automatic redirects."""

    app: ASGIApp
    company: str = "clef"
    cookies: dict[str, str] = field(default_factory=dict)
    request_token: str = ""

    @property
    def address(self) -> str:
        """The company's address."""
        return f"https://{self.company}.penstroke.test"

    async def get(self, path: str, **options: Any) -> httpx2.Response:  # noqa: ANN401
        """Open a page of this company."""
        return await self._send("GET", path, **options)

    async def post(self, path: str, json: Any = None, **options: Any) -> httpx2.Response:  # noqa: ANN401
        """Change something, with the request token from the page."""
        headers = {"X-Request-Token": self.request_token} | options.pop("headers", {})
        return await self._send("POST", path, json=json, headers=headers, **options)

    async def ask(self, body: str, **fields: Any) -> httpx2.Response:  # noqa: ANN401
        """Send a question."""
        message = {"message_id": str(uuid4()), "conversation_id": None, "body": body} | fields
        return await self.post("/messages", message)

    def sign_in_as(self, person_no: int = 1, company: str = "clef", name: str = "Ada") -> None:
        """Take a valid session without the steps before it."""
        self.cookies[COOKIE] = SESSIONS.issue(SignedIn(company, person_no, name))
        session = SESSIONS.read(self.cookies[COOKIE], company)
        assert session is not None
        self.request_token = session.request_token

    async def _send(self, method: str, path: str, **options: Any) -> httpx2.Response:  # noqa: ANN401
        cookie = "; ".join(f"{name}={value}" for name, value in self.cookies.items())
        headers = {"Cookie": cookie} | options.pop("headers", {})
        transport = httpx2.ASGITransport(app=self.app, raise_app_exceptions=False)
        async with httpx2.AsyncClient(transport=transport, base_url=self.address) as http:
            reply = await http.request(method, path, headers=headers, **options)
        for line in reply.headers.get_list("set-cookie"):
            for name, cookie_set in SimpleCookie(line).items():
                if cookie_set["max-age"] == "0":
                    self.cookies.pop(name, None)
                else:
                    self.cookies[name] = cookie_set.value
        return reply


@asynccontextmanager
async def run_front_door(
    database: Database,
    sign_in_app: ASGIApp | None = None,
    companies: Collection[str] = COMPANIES,
) -> AsyncIterator[ASGIApp]:
    """Start a front door for these companies."""
    addresses = Addresses(BASE, companies)
    service = sign_in_app or create_sign_in(SIGN_IN, callbacks(addresses), PEOPLE)
    url = database.url("front_door")
    async with (
        Connections(url) as connections,
        Progress(url) as progress,
        httpx2.AsyncClient(transport=httpx2.ASGITransport(app=service)) as http,
    ):
        yield create_app(
            FrontDoor(
                database=connections,
                addresses=addresses,
                sessions=SESSIONS,
                sign_in=SignIn(Provider(SIGN_IN, SIGN_IN), http, derive_secret(_KEY, "attempt")),
                issuer=issuer,
                progress=progress,
            )
        )


async def walk_through_sign_in(
    visitor: Visitor, service: ASGIApp, person_no: int
) -> httpx2.Response:
    """Do what a person does: start, choose a name, and come back."""
    start = await visitor.get("/sign-in")
    asked = urlsplit(start.headers["location"])
    async with httpx2.AsyncClient(
        transport=httpx2.ASGITransport(app=service), base_url=SIGN_IN
    ) as http:
        people = await http.get(f"{asked.path}?{asked.query}")
        assert people.status_code == 200
        chosen = await http.get(f"/authorize/{person_no}?{asked.query}")
    back = chosen.headers["location"]
    assert urljoin(back, "/") == f"{visitor.address}/"
    return await visitor.get(back.removeprefix(visitor.address))
