"""Check the turn credential on every request, before anything else sees it."""

from __future__ import annotations

from typing import TYPE_CHECKING

from starlette.responses import Response

from penstroke.core.credential import BadCredentialError, TurnIdentity
from penstroke.core.logging import log

if TYPE_CHECKING:
    from starlette.requests import Request
    from starlette.types import ASGIApp, Receive, Scope, Send

    from penstroke.core.credential import CredentialVerifier

OPEN_PATH = "/health"  # says only that the server runs

_WHO = "penstroke.who"


class RequireCredential:
    """Wraps the whole application, so that a new path is closed unless someone opens it here."""

    def __init__(self, app: ASGIApp, verifier: CredentialVerifier) -> None:
        self._app = app
        self._verifier = verifier

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        """Pass a request on with the identity from its credential, or answer 401."""
        if scope["type"] == "lifespan" or (scope["type"] == "http" and scope["path"] == OPEN_PATH):
            await self._app(scope, receive, send)
            return
        try:
            who = self._verifier.verify(_read_credential(scope))
        except BadCredentialError:
            log("credential_refused", level="warning")
            # The same answer for every reason. A reason would help a forger.
            await Response(status_code=401, headers={"WWW-Authenticate": "Bearer"})(
                scope, receive, send
            )
            return
        await self._app({**scope, _WHO: who}, receive, send)


def identity_of(request: Request) -> TurnIdentity:
    """Return whose turn this request is for. It comes from this request and nowhere else."""
    who = request.scope[_WHO]
    if not isinstance(who, TurnIdentity):
        raise TypeError
    return who


def _read_credential(scope: Scope) -> str:
    if scope["type"] != "http":
        raise BadCredentialError
    values = [value for name, value in scope["headers"] if name.lower() == b"authorization"]
    if len(values) != 1:  # with two, another program might have checked the other one
        raise BadCredentialError
    scheme, _, credential = values[0].decode("latin-1").partition(" ")
    if scheme.lower() != "bearer":
        raise BadCredentialError
    return str(credential)
