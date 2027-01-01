"""A sign-in service for trying Penstroke. It asks for no password, so it must never be real.

It follows the code flow of OpenID Connect, so the front door makes the same checks as for a real
provider. Codes and the signing key live in memory: one copy only, and a restart forgets them.
"""

from __future__ import annotations

import base64
import csv
import hashlib
import secrets
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from html import escape
from pathlib import Path
from typing import TYPE_CHECKING
from urllib.parse import parse_qs, urlencode

import jwt
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from starlette.applications import Starlette
from starlette.middleware.gzip import GZipMiddleware
from starlette.responses import HTMLResponse, JSONResponse, PlainTextResponse, RedirectResponse
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles

if TYPE_CHECKING:
    from collections.abc import Mapping

    from starlette.requests import Request
    from starlette.responses import Response
    from starlette.types import Scope

CLIENT_ID = "penstroke"
_CODE_LIFETIME = timedelta(minutes=1)
_TOKEN_LIFETIME = timedelta(minutes=5)
_KEY_ID = "test"
_LARGEST_REQUEST = 10_000  # bytes

_LOOK = Path(__file__).parents[1] / "look"
# The same rules as at the front door, and nothing of this page is kept either.
_HEADERS = {
    "Cache-Control": "no-store",
    "Content-Security-Policy": (
        "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; "
        "connect-src 'self'; form-action 'none'; base-uri 'none'; frame-ancestors 'none'"
    ),
}

_PAGE = """<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width">
  <title>Test sign-in</title>
  <link rel="icon" href="/static/favicon.ico" sizes="48x48">
  <link rel="icon" href="/static/favicon.svg" type="image/svg+xml">
  <link rel="apple-touch-icon" href="/static/apple-touch-icon.png">
  <script src="/static/theme.js"></script>
  <link rel="stylesheet" href="/static/kit.css">
  <link rel="stylesheet" href="/static/site.css">
</head>
<body class="alone">
  <main>
    <p class="brand">Penstroke</p>
    <h1>Test sign-in</h1>
    <p class="warning"><span><strong>For trying Penstroke only.</strong>
      There is no password, and these people are invented.</span></p>
    <p>Continue at <strong>{company}</strong> as:</p>
    <ul class="people" role="list">{people}</ul>
  </main>
</body>
</html>"""


@dataclass(frozen=True)
class Person:
    """An invented employee."""

    company: str
    person_no: int
    name: str


@dataclass(frozen=True)
class _Waiting:
    person: Person
    callback: str
    challenge: str
    nonce: str
    until: datetime


def read_people(folder: Path) -> list[Person]:
    """Read the sample employees: one file per company, named after it."""
    people = []
    for file in sorted(folder.glob("*.csv")):
        with file.open(encoding="utf-8", newline="") as rows:
            people += [
                Person(file.stem, int(row["person_no"]), row["display_name"])
                for row in csv.DictReader(rows)
            ]
    return people


def create_app(address: str, callbacks: Mapping[str, str], people: list[Person]) -> Starlette:
    """Return the service. `callbacks` are the only places it sends people to, with the company."""
    service = _Service(address, dict(callbacks), people)
    return Starlette(
        routes=[
            Route("/authorize", service.show_people),
            Route("/authorize/{person_no:int}", service.choose),
            Route("/token", service.exchange, methods=["POST"]),
            Route("/jwks", service.show_key),
            Route("/health", lambda _: PlainTextResponse("ok")),
            Mount("/static", GZipMiddleware(_Files(directory=_LOOK))),
        ]
    )


class _Files(StaticFiles):
    async def get_response(self, path: str, scope: Scope) -> Response:
        reply = await super().get_response(path, scope)
        reply.headers["Cache-Control"] = "no-cache"  # kept, but asked each time if it changed
        return reply


class _Service:
    def __init__(self, address: str, callbacks: dict[str, str], people: list[Person]) -> None:
        self._address = address
        self._callbacks = callbacks
        self._people = people
        self._key = Ed25519PrivateKey.generate()
        self._codes: dict[str, _Waiting] = {}

    async def show_people(self, request: Request) -> Response:
        """Show the people of the company that the front door asks for."""
        if (company := self._company_of(request)) is None:
            return PlainTextResponse("This request is not valid.", 400)
        asked = escape(str(request.query_params))
        people = "".join(
            '<li><a class="btn" data-variant="outline" '
            f'href="/authorize/{person.person_no}?{asked}">'
            f"{escape(person.name)}</a></li>"
            for person in self._people
            if person.company == company
        )
        return HTMLResponse(_PAGE.format(company=escape(company), people=people), headers=_HEADERS)

    async def choose(self, request: Request) -> Response:
        """Send the browser back with a code that works once."""
        company = self._company_of(request)
        number = request.path_params["person_no"]
        person = next(
            (p for p in self._people if (p.company, p.person_no) == (company, number)), None
        )
        if person is None:
            return PlainTextResponse("This request is not valid.", 400)
        now = datetime.now(UTC)
        self._codes = {code: w for code, w in self._codes.items() if w.until > now}
        code = secrets.token_urlsafe(32)
        asked = request.query_params
        self._codes[code] = _Waiting(
            person, asked["redirect_uri"], asked["code_challenge"], asked["nonce"],
            now + _CODE_LIFETIME,
        )  # fmt: skip
        answer = urlencode({"code": code, "state": asked["state"]})
        return RedirectResponse(f"{asked['redirect_uri']}?{answer}", 303)

    async def exchange(self, request: Request) -> Response:
        """Give a signed token for a code, to whoever started this sign-in."""
        body = b""
        async for part in request.stream():
            body += part
            if len(body) > _LARGEST_REQUEST:
                return JSONResponse({"error": "invalid_request"}, 413)
        form = {name: values[0] for name, values in parse_qs(body.decode("latin-1")).items()}
        waiting = self._codes.pop(form.get("code", ""), None)
        digest = hashlib.sha256(form.get("code_verifier", "").encode()).digest()
        challenge = base64.urlsafe_b64encode(digest).rstrip(b"=").decode()
        now = datetime.now(UTC)
        if (
            waiting is None
            or waiting.until <= now
            or form.get("client_id") != CLIENT_ID
            or form.get("redirect_uri") != waiting.callback
            or not secrets.compare_digest(challenge.encode(), waiting.challenge.encode())
        ):
            return JSONResponse({"error": "invalid_grant"}, 400)
        person = waiting.person
        claims = {
            "iss": self._address, "aud": CLIENT_ID, "sub": f"{person.company}:{person.person_no}",
            "company": person.company, "person_no": person.person_no, "name": person.name,
            "nonce": waiting.nonce, "iat": now, "exp": now + _TOKEN_LIFETIME,
        }  # fmt: skip
        token = jwt.encode(claims, self._key, algorithm="EdDSA", headers={"kid": _KEY_ID})
        return JSONResponse({"id_token": token, "token_type": "Bearer"})

    async def show_key(self, _: Request) -> Response:
        """Give the public key, in the standard form."""
        key = jwt.algorithms.OKPAlgorithm.to_jwk(self._key.public_key(), as_dict=True)
        return JSONResponse({"keys": [key | {"kid": _KEY_ID, "alg": "EdDSA", "use": "sig"}]})

    def _company_of(self, request: Request) -> str | None:
        """Return the company if the request is complete, and None if anything is wrong."""
        asked = request.query_params
        needed = ("state", "nonce", "code_challenge")
        if (
            asked.get("client_id") != CLIENT_ID
            or asked.get("response_type") != "code"
            or asked.get("code_challenge_method") != "S256"
            or not all(asked.get(name) for name in needed)
        ):
            return None
        return self._callbacks.get(asked.get("redirect_uri", ""))
