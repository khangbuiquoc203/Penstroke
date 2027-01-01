"""Remove one protection at a time. If nothing notices, the test for it proves nothing."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Any
from uuid import uuid4

import jwt
import psycopg
import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from penstroke.core.credential import BadCredentialError, CredentialVerifier
from penstroke.ops.check_walls import find_differences
from tests.probes import find_wrong_permissions, stand_as, whose_rows
from tests.sample_data import fill

if TYPE_CHECKING:
    from proofs.throwaway import Database

pytestmark = pytest.mark.control

COMPANY_ONLY = "company_id = NULLIF(current_setting('penstroke.company_id', true), '')::uuid"


@pytest.mark.parametrize(
    ("removal", "who_leaks"),
    [
        ("ALTER TABLE message DISABLE ROW LEVEL SECURITY", {"alice", "bob", "cara"}),
        ("ALTER POLICY wall ON message USING (true)", {"alice", "bob", "cara"}),
        (f"ALTER POLICY wall ON message USING ({COMPANY_ONLY})", {"alice", "bob"}),
    ],
    ids=["wall switched off", "company wall removed", "person wall removed"],
)
def test_without_its_wall_a_table_leaks(
    database: Database, removal: str, who_leaks: set[str]
) -> None:
    with psycopg.connect(database.admin) as admin:
        people = fill(admin)
        admin.execute(removal)
    with psycopg.connect(database.account("front_door")) as connection:
        stand_as(connection, people.alice.company_id, people.alice.person_no)
        visible = whose_rows(connection, "message")
    everyone = {"alice": people.alice, "bob": people.bob, "cara": people.cara}
    assert visible == {(everyone[n].company_id, everyone[n].person_no) for n in who_leaks}
    with psycopg.connect(database.account("operator")) as connection:
        assert any(line.startswith("message:") for line in find_differences(connection))


def test_one_extra_permission_for_the_worker_is_noticed(database: Database) -> None:
    with psycopg.connect(database.admin) as admin:
        admin.execute("GRANT INSERT (verdict) ON decision TO penstroke_agent_worker")
    assert find_wrong_permissions(database, "agent_worker") == ["add decision.verdict: allowed"]
    with psycopg.connect(database.account("operator")) as connection:
        (difference,) = find_differences(connection)
    assert "penstroke_agent_worker" in difference


def test_a_careless_new_table_is_noticed(database: Database) -> None:
    with psycopg.connect(database.account("migration")) as connection:
        connection.execute("CREATE TABLE careless (company_id uuid, body text)")
    with psycopg.connect(database.account("operator")) as connection:
        (difference,) = find_differences(connection)
    assert "careless" in difference


def test_without_the_signature_check_a_forged_credential_works(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    now = datetime.now(UTC)
    claims = {
        "iss": "front",
        "aud": "tools",
        "sub": "7",
        "company": str(uuid4()),
        "turn": str(uuid4()),
        "iat": now,
        "exp": now + timedelta(minutes=5),
    }
    headers = {"typ": "penstroke-turn+jwt", "kid": "k1"}
    forged = jwt.encode(claims, Ed25519PrivateKey.generate(), algorithm="EdDSA", headers=headers)
    verifier = CredentialVerifier(
        public_keys={"k1": Ed25519PrivateKey.generate().public_key()},
        issuer="front",
        audience="tools",
    )
    with pytest.raises(BadCredentialError):
        verifier.verify(forged)

    def decode_without_checking(token: str, *_: object, **__: object) -> Any:  # noqa: ANN401
        return original(token, options={"verify_signature": False})

    original = jwt.decode
    monkeypatch.setattr(jwt, "decode", decode_without_checking)
    assert verifier.verify(forged).person_no == 7
