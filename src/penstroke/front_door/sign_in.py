"""Sign-in with OpenID Connect: the code flow with PKCE, a state and a nonce."""

from __future__ import annotations

import base64
import hashlib
import secrets
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Any
from urllib.parse import urlencode

import httpx2
import jwt

from penstroke.core.logging import log
from penstroke.front_door.session import SignedIn

if TYPE_CHECKING:
    from collections.abc import Mapping

ATTEMPT_COOKIE = "__Host-penstroke-sign-in"
ATTEMPT_LIFETIME = timedelta(minutes=10)

_CLIENT_ID = "penstroke"
_PROVIDER_ALGORITHMS = ["EdDSA"]  # fixed here; what a token says about itself is never trusted
_TOKEN_FIELDS = ["iss", "aud", "sub", "nonce", "company", "person_no", "name", "iat", "exp"]
_LARGEST_PERSON_NO = 999_999_999


class SignInError(Exception):
    """Sign-in did not work. It never says why, because that would help an attacker."""


class WrongCompanyError(Exception):
    """The token is valid, but for another company than this address."""


@dataclass(frozen=True)
class Provider:
    """The service that knows who people are."""

    issuer: str  # its address as the browser sees it, and as its tokens name it
    internal: str  # its address from here


class SignIn:
    """Starts and completes sign-in. What must be remembered goes into a signed cookie."""

    def __init__(self, provider: Provider, http: httpx2.AsyncClient, secret: bytes) -> None:
        self._provider = provider
        self._http = http
        self._secret = secret

    def begin(self, callback: str) -> tuple[str, str]:
        """Return where to send the browser, and the cookie that ties the answer to it."""
        state, nonce, verifier = (secrets.token_urlsafe(32) for _ in range(3))
        until = datetime.now(UTC) + ATTEMPT_LIFETIME
        attempt = {"state": state, "nonce": nonce, "verifier": verifier, "exp": until}
        digest = hashlib.sha256(verifier.encode()).digest()
        question = {
            "client_id": _CLIENT_ID,
            "response_type": "code",
            "scope": "openid",
            "redirect_uri": callback,
            "state": state,
            "nonce": nonce,
            "code_challenge": base64.urlsafe_b64encode(digest).rstrip(b"=").decode(),
            "code_challenge_method": "S256",
        }
        return (
            f"{self._provider.issuer}/authorize?{urlencode(question)}",
            jwt.encode(attempt, self._secret, algorithm="HS256"),
        )

    async def complete(
        self, company: str, callback: str, answer: Mapping[str, str], cookie: str
    ) -> SignedIn:
        """Return who signed in, or raise SignInError or WrongCompanyError."""
        try:
            attempt = jwt.decode(
                cookie, self._secret, algorithms=["HS256"], options={"require": ["exp"]}
            )
            if not secrets.compare_digest(attempt["state"].encode(), answer["state"].encode()):
                raise SignInError
            token, keys = await self._fetch(callback, answer["code"], attempt["verifier"])
            claims = self._read(token, keys)
            if not secrets.compare_digest(claims["nonce"].encode(), attempt["nonce"].encode()):
                raise SignInError
            person = _person_in(claims)
        except (
            httpx2.HTTPError,
            jwt.PyJWTError,
            KeyError,
            TypeError,
            ValueError,
            AttributeError,
        ) as error:
            log("sign_in_refused", level="warning", error=error)
            raise SignInError from None
        _check_company(person, company)
        return person

    async def _fetch(self, callback: str, code: str, verifier: str) -> tuple[str, jwt.PyJWKSet]:
        """Exchange the code for a token, without passing the browser."""
        form = {
            "grant_type": "authorization_code",
            "client_id": _CLIENT_ID,
            "code": code,
            "redirect_uri": callback,
            "code_verifier": verifier,
        }
        reply = await self._http.post(f"{self._provider.internal}/token", data=form)
        reply.raise_for_status()
        keys = await self._http.get(f"{self._provider.internal}/jwks")
        keys.raise_for_status()
        return reply.json()["id_token"], jwt.PyJWKSet.from_dict(keys.json())

    def _read(self, token: str, keys: jwt.PyJWKSet) -> dict[str, Any]:
        key = keys[jwt.get_unverified_header(token)["kid"]]
        claims: dict[str, Any] = jwt.decode(
            token,
            key,
            algorithms=_PROVIDER_ALGORITHMS,
            issuer=self._provider.issuer,
            audience=_CLIENT_ID,
            options={"require": _TOKEN_FIELDS},
        )
        if claims["aud"] != _CLIENT_ID:  # the library also accepts a list with others
            raise SignInError
        return claims


def _check_company(person: SignedIn, company: str) -> None:
    if person.company != company:
        log("sign_in_refused", level="warning", reason="other_company")
        raise WrongCompanyError


def _person_in(claims: dict[str, Any]) -> SignedIn:
    company, person_no, name = claims["company"], claims["person_no"], claims["name"]
    if not isinstance(company, str) or not isinstance(name, str) or type(person_no) is not int:
        raise TypeError
    if not 0 < person_no <= _LARGEST_PERSON_NO:
        raise ValueError
    return SignedIn(company, person_no, name[:200])
