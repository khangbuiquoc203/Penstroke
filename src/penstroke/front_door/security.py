"""One layer around the whole application. What is not opened here is closed."""

from __future__ import annotations

import secrets
from http.cookies import CookieError, SimpleCookie
from typing import TYPE_CHECKING
from uuid import uuid4

from starlette.datastructures import Headers, MutableHeaders
from starlette.responses import RedirectResponse

from penstroke.core.logging import log
from penstroke.front_door.pages import refuse
from penstroke.front_door.session import COOKIE, Session

if TYPE_CHECKING:
    from starlette.requests import Request
    from starlette.types import ASGIApp, Message, Receive, Scope, Send

    from penstroke.core.addresses import Addresses
    from penstroke.front_door.session import Sessions

HEALTH = "/health"  # answers at any address, and says only that the process runs
SIGN_IN = "/sign-in"
CALLBACK = "/sign-in/callback"
STATIC = "/static/"  # our own script and style, the same for everyone

_COMPANY = "penstroke.company"
_SESSION = "penstroke.session"
_READING = {"GET", "HEAD"}
_HEADERS = {
    "Content-Security-Policy": (
        "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self';"
        " connect-src 'self'; form-action 'none'; base-uri 'none'; frame-ancestors 'none'"
    ),
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "Cross-Origin-Opener-Policy": "same-origin",
    "Cross-Origin-Resource-Policy": "same-origin",
}


class Guard:
    """Checks address, session and request token, adds headers, and hides errors."""

    def __init__(self, app: ASGIApp, addresses: Addresses, sessions: Sessions) -> None:
        self._app = app
        self._addresses = addresses
        self._sessions = sessions

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        """Pass a request on, or answer it here."""
        if scope["type"] == "lifespan":
            await self._app(scope, receive, send)
            return
        if scope["type"] != "http":
            msg = "Only HTTP is served"
            raise ValueError(msg)
        started = False

        async def send_safely(message: Message) -> None:
            nonlocal started
            if message["type"] == "http.response.start":
                started = True
                headers = MutableHeaders(scope=message)
                headers.update(_HEADERS)
                # Files hold nothing personal. The browser keeps them, and asks if they changed.
                kept = str(scope["path"]).startswith(STATIC)
                headers.setdefault("Cache-Control", "no-cache" if kept else "no-store")
            await send(message)

        try:
            await self._handle(scope, receive, send_safely)
        except Exception as error:
            reference = uuid4()
            log("request_failed", level="error", error=error, reference=reference)
            if started:
                raise
            await refuse(scope, 500, reference=str(reference))(scope, receive, send_safely)

    async def _handle(self, scope: Scope, receive: Receive, send: Send) -> None:
        path, reading = scope["path"], scope["method"] in _READING
        if path == HEALTH:
            await self._app(scope, receive, send)
            return
        headers = Headers(scope=scope)
        company = self._addresses.company_at(headers.get("host", ""))
        if company is None:
            await refuse(scope, 404)(scope, receive, send)
            return
        scope = {**scope, _COMPANY: company}
        if reading and (path in {SIGN_IN, CALLBACK} or path.startswith(STATIC)):
            await self._app(scope, receive, send)
            return
        session = self._sessions.read(read_cookie(headers, COOKIE), company)
        if session is None:
            reply = RedirectResponse(SIGN_IN, 303) if reading else refuse(scope, 401)
            await reply(scope, receive, send)
            return
        if not reading:
            token = headers.get("x-request-token", "")
            if not secrets.compare_digest(token.encode(), session.request_token.encode()):
                await refuse(scope, 403)(scope, receive, send)
                return
        await self._app({**scope, _SESSION: session}, receive, send)


def company_of(request: Request) -> str:
    """Return the company of the address that was asked."""
    return str(request.scope[_COMPANY])


def session_of(request: Request) -> Session:
    """Return who is asking. It comes from the checked cookie and nowhere else."""
    session = request.scope[_SESSION]
    if not isinstance(session, Session):
        raise TypeError
    return session


def read_cookie(headers: Headers, name: str) -> str:
    """Return a cookie, or empty text."""
    try:
        cookies = SimpleCookie(headers.get("cookie", ""))
    except CookieError:
        return ""
    return cookies[name].value if name in cookies else ""
