"""The turn credential: what it says, and everything that must be refused."""

from __future__ import annotations

import base64
import json
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from penstroke.core.credential import (
    BadCredentialError,
    CredentialIssuer,
    CredentialVerifier,
    TurnIdentity,
)

KEY = Ed25519PrivateKey.generate()
OTHER_KEY = Ed25519PrivateKey.generate()
ISSUER = "https://front-door.example"
AUDIENCE = "https://tools.example/mcp"
WHO = TurnIdentity(company_id=uuid4(), person_no=7, turn_id=uuid4())

issuer = CredentialIssuer(private_key=KEY, key_id="k1", issuer=ISSUER, audience=AUDIENCE)
verifier = CredentialVerifier(
    public_keys={"k1": KEY.public_key()}, issuer=ISSUER, audience=AUDIENCE
)


def _token(
    signer: Ed25519PrivateKey | str = KEY,
    algorithm: str = "EdDSA",
    header: dict[str, Any] | None = None,
    without: str = "",
    **changes: object,
) -> str:
    """Make a credential by hand, with some things changed or one field left out."""
    now = datetime.now(UTC)
    claims: dict[str, Any] = {
        "iss": ISSUER,
        "aud": AUDIENCE,
        "sub": "7",
        "company": str(WHO.company_id),
        "turn": str(WHO.turn_id),
        "iat": now,
        "exp": now + timedelta(minutes=15),
    } | changes
    claims = {name: value for name, value in claims.items() if name != without}
    headers = {"typ": "penstroke-turn+jwt", "kid": "k1"} | (header or {})
    headers = {name: value for name, value in headers.items() if value is not None}
    return jwt.encode(claims, signer, algorithm=algorithm, headers=headers)


def test_a_valid_credential_says_who_it_is_for() -> None:
    assert verifier.verify(issuer.issue(WHO)) == WHO


def test_the_hand_made_one_is_valid_without_changes() -> None:
    assert verifier.verify(_token()) == WHO


def test_it_lasts_15_minutes() -> None:
    claims = jwt.decode(issuer.issue(WHO), options={"verify_signature": False})
    assert claims["exp"] - claims["iat"] == 15 * 60


def test_a_replaced_key_still_works_until_it_is_removed() -> None:
    both = CredentialVerifier(
        public_keys={"k2": OTHER_KEY.public_key(), "k1": KEY.public_key()},
        issuer=ISSUER,
        audience=AUDIENCE,
    )
    assert both.verify(issuer.issue(WHO)) == WHO


PAST = datetime.now(UTC) - timedelta(minutes=5)
LONG_AGO = datetime.now(UTC) - timedelta(minutes=20)
FUTURE = datetime.now(UTC) + timedelta(minutes=10)


def _unsigned() -> str:
    parts = _token().split(".")
    header = {"alg": "none", "typ": "penstroke-turn+jwt", "kid": "k1"}
    first = base64.urlsafe_b64encode(json.dumps(header).encode()).rstrip(b"=").decode()
    return f"{first}.{parts[1]}."


BAD = {
    "missing": "",
    "not a token": "hello",
    "unsigned": _unsigned(),
    "signature removed": _token().rpartition(".")[0] + ".",
    "signed with another key": _token(signer=OTHER_KEY),
    "shared-secret algorithm": _token(signer="x" * 32, algorithm="HS256"),
    "unknown key": _token(header={"kid": "k9"}),
    "no key named": _token(header={"kid": None}),
    "expired": _token(iat=LONG_AGO, exp=PAST),
    "issued in the future": _token(iat=FUTURE, exp=FUTURE + timedelta(minutes=5)),
    "valid for too long": _token(exp=datetime.now(UTC) + timedelta(hours=2)),
    "wrong issuer": _token(iss="https://elsewhere.example"),
    "wrong audience": _token(aud="https://elsewhere.example"),
    "one of several audiences": _token(aud=[AUDIENCE, "https://elsewhere.example"]),
    "sign-in token": _token(header={"typ": "JWT"}),
    "person is not a number": _token(sub="7 OR 1=1"),
    "person is zero": _token(sub="0"),
    "company is not an ID": _token(company="clef"),
    "turn is not an ID": _token(turn="1"),
    "company in another spelling": _token(company=f"{{{WHO.company_id}}}"),
    "company is a number": _token(company=1),
    **{
        f"no {field}": _token(without=field)
        for field in ("iss", "aud", "sub", "company", "turn", "iat", "exp")
    },
}


@pytest.mark.parametrize("token", BAD.values(), ids=BAD.keys())
def test_everything_else_is_refused_in_the_same_way(token: str) -> None:
    with pytest.raises(BadCredentialError) as error:
        verifier.verify(token)
    assert str(error.value) == "The credential is not valid."


def test_an_expired_one_can_still_say_whose_turn_failed() -> None:
    expired = _token(iat=LONG_AGO, exp=PAST)
    assert verifier.verify_even_if_expired(expired) == WHO


@pytest.mark.parametrize("name", [name for name in BAD if name != "expired"])
def test_only_expiry_is_forgiven(name: str) -> None:
    with pytest.raises(BadCredentialError):
        verifier.verify_even_if_expired(BAD[name])


def test_the_identity_holds_real_ids() -> None:
    who = verifier.verify(issuer.issue(WHO))
    assert isinstance(who.company_id, UUID)
    assert isinstance(who.person_no, int)
