"""The turn credential: a signed note that says which company, person and turn a call is for."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Any
from uuid import UUID

import jwt

if TYPE_CHECKING:
    from collections.abc import Mapping

    from cryptography.hazmat.primitives.asymmetric.ed25519 import (
        Ed25519PrivateKey,
        Ed25519PublicKey,
    )

LIFETIME = timedelta(minutes=15)

_ALGORITHM = "EdDSA"  # fixed here; what a credential says about itself is never trusted
_TYPE = "penstroke-turn+jwt"  # tells it apart from a sign-in token
_FIELDS = ["iss", "aud", "sub", "company", "turn", "iat", "exp"]
_PERSON_NO = re.compile(r"[1-9][0-9]{0,8}")


@dataclass(frozen=True)
class TurnIdentity:
    """Whose turn it is."""

    company_id: UUID
    person_no: int
    turn_id: UUID


class BadCredentialError(Exception):
    """The credential is refused. It never says why, because that would help a forger."""

    def __init__(self) -> None:
        super().__init__("The credential is not valid.")


class CredentialIssuer:
    """Makes credentials. Only the front door has the private key."""

    def __init__(
        self, *, private_key: Ed25519PrivateKey, key_id: str, issuer: str, audience: str
    ) -> None:
        self._private_key = private_key
        self._key_id = key_id
        self._issuer = issuer
        self._audience = audience

    def issue(self, who: TurnIdentity) -> str:
        """Return a credential that is valid for 15 minutes from now."""
        now = datetime.now(UTC).replace(microsecond=0)
        claims = {
            "iss": self._issuer,
            "aud": self._audience,
            "sub": str(who.person_no),
            "company": str(who.company_id),
            "turn": str(who.turn_id),
            "iat": now,
            "exp": now + LIFETIME,
        }
        headers = {"typ": _TYPE, "kid": self._key_id}
        return jwt.encode(claims, self._private_key, algorithm=_ALGORITHM, headers=headers)


class CredentialVerifier:
    """Checks credentials. Several public keys may be valid while one replaces another."""

    def __init__(
        self, *, public_keys: Mapping[str, Ed25519PublicKey], issuer: str, audience: str
    ) -> None:
        self._public_keys = dict(public_keys)
        self._issuer = issuer
        self._audience = audience

    def verify(self, credential: str) -> TurnIdentity:
        """Return whose turn it is, or raise BadCredentialError."""
        return self._verify(credential, allow_expired=False)

    def verify_even_if_expired(self, credential: str) -> TurnIdentity:
        """Do the same, but forgive expiry.

        Only for saving that a turn failed because its credential expired while it waited.
        """
        return self._verify(credential, allow_expired=True)

    def _verify(self, credential: str, *, allow_expired: bool) -> TurnIdentity:
        try:
            header = jwt.get_unverified_header(credential)
            claims = jwt.decode(
                credential,
                self._public_keys[header["kid"]],
                algorithms=[_ALGORITHM],
                issuer=self._issuer,
                audience=self._audience,
                options={"require": _FIELDS, "verify_exp": not allow_expired},
            )
            return self._read(header, claims)
        except jwt.PyJWTError, KeyError, TypeError, ValueError:
            raise BadCredentialError from None

    def _read(self, header: dict[str, Any], claims: dict[str, Any]) -> TurnIdentity:
        lifetime = claims["exp"] - claims["iat"]
        if (
            header["typ"] != _TYPE
            or claims["aud"] != self._audience  # the library also accepts a list with others
            or not 0 < lifetime <= LIFETIME.total_seconds()
            or not _PERSON_NO.fullmatch(claims["sub"])
        ):
            raise ValueError
        return TurnIdentity(
            company_id=_id(claims["company"]),
            person_no=int(claims["sub"]),
            turn_id=_id(claims["turn"]),
        )


def _id(text: object) -> UUID:
    value = UUID(str(text))
    if str(value) != text:  # UUID() also accepts braces and other spellings
        raise ValueError
    return value
