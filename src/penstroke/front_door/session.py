"""The session: a signed cookie that says which person is asking."""

from __future__ import annotations

import secrets
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING

import jwt

from penstroke.core.identity import company_id_for

if TYPE_CHECKING:
    from uuid import UUID

# The browser accepts this name only from this exact address, over a safe connection, for every
# path. So no neighbouring address can set or replace it.
COOKIE = "__Host-penstroke-session"
LIFETIME = timedelta(hours=8)

_ALGORITHM = "HS256"  # fixed here; what a cookie says about itself is never trusted
_AUDIENCE = "penstroke-session"
_FIELDS = ["aud", "company", "person_no", "name", "request_token", "iat", "exp"]


@dataclass(frozen=True)
class SignedIn:
    """What a checked sign-in says about a person."""

    company: str
    person_no: int
    name: str


@dataclass(frozen=True)
class Session:
    """Who is asking. It comes from the cookie and nowhere else."""

    company: str
    person_no: int
    name: str
    request_token: str  # must come back with every change

    @property
    def company_id(self) -> UUID:
        """The company's ID in the database."""
        return company_id_for(self.company)


class Sessions:
    """Issues and reads sessions. Any copy of the front door can read them."""

    def __init__(self, secret: bytes) -> None:
        self._secret = secret

    def issue(self, person: SignedIn) -> str:
        """Return the value of the cookie."""
        now = datetime.now(UTC)
        claims = {
            "aud": _AUDIENCE,
            "company": person.company,
            "person_no": person.person_no,
            "name": person.name,
            "request_token": secrets.token_urlsafe(32),
            "iat": now,
            "exp": now + LIFETIME,
        }
        return jwt.encode(claims, self._secret, algorithm=_ALGORITHM)

    def read(self, cookie: str, company: str) -> Session | None:
        """Return the session, if it is valid and belongs to the company of this address."""
        try:
            claims = jwt.decode(
                cookie, self._secret, algorithms=[_ALGORITHM], audience=_AUDIENCE,
                options={"require": _FIELDS},
            )  # fmt: skip
        except jwt.PyJWTError:
            return None
        if claims["company"] != company:
            return None
        return Session(company, claims["person_no"], claims["name"], claims["request_token"])
