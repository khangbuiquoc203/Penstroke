"""What the front door lets a browser do, and every rule that keeps others out."""

from __future__ import annotations

import asyncio
import re
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Any
from uuid import uuid4

import jwt
import psycopg
import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from psycopg.types.json import Jsonb
from starlette.applications import Starlette
from starlette.responses import JSONResponse
from starlette.routing import Route

from penstroke.core.addresses import Addresses
from penstroke.core.credential import TurnIdentity
from penstroke.core.database import run
from penstroke.core.signals import PROGRESS
from penstroke.front_door.session import COOKIE
from penstroke.test_sign_in.app import create_app as create_sign_in
from proofs.serving import issuer, verifier
from tests.browsing import (
    BASE,
    COMPANIES,
    PEOPLE,
    SIGN_IN,
    Visitor,
    callbacks,
    run_front_door,
    walk_through_sign_in,
)
from tests.handbooks import add_company

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable
    from uuid import UUID

    from starlette.requests import Request
    from starlette.types import ASGIApp

    from proofs.throwaway import Database

pytestmark = pytest.mark.usefixtures("clef")

HOSTILE = '<script>alert(1)</script><img src="https://evil.test/x"> https://evil.test'


@pytest.fixture
def clef(database: Database) -> UUID:
    """Return a company. Its neighbour exists too."""
    add_company(database, "other")
    return add_company(database, "clef")


def _visit[Result](
    database: Database,
    steps: Callable[[ASGIApp], Awaitable[Result]],
    service: ASGIApp | None = None,
) -> Result:
    async def go() -> Result:
        async with run_front_door(database, service) as app:
            return await steps(app)

    return run(go())


def _signed_in(app: ASGIApp, person_no: int = 1, company: str = "clef") -> Visitor:
    visitor = Visitor(app, company)
    visitor.sign_in_as(person_no, company)
    return visitor


def _store_result(database: Database, turn_id: str, kind: str, **content: Any) -> None:  # noqa: ANN401
    with psycopg.connect(database.admin) as admin:
        admin.execute(
            "INSERT INTO turn_result SELECT company_id, person_no, turn_id, %s, %s, '{}'"
            " FROM turn WHERE turn_id = %s",
            [kind, Jsonb(content), turn_id],
        )


def _count(database: Database, table: str) -> int:
    with psycopg.connect(database.admin) as admin:
        row = admin.execute(f"SELECT count(*) FROM {table}").fetchone()  # noqa: S608
    assert row is not None
    return int(row[0])


PASSAGE = {
    "label": "S1", "page_path": "vacation.md", "page_title": "Vacation", "heading": "Days",
    "text": f"Fifteen days. {HOSTILE}",
}  # fmt: skip
ANSWER = {
    "statements": [{"text": f"You get 15 days. {HOSTILE}", "sources": ["S1"]}],
    "passages": [PASSAGE],
    "left_out": False,
}


# Signing in


def test_a_person_signs_in_and_out(database: Database) -> None:
    service = create_sign_in(SIGN_IN, callbacks(Addresses(BASE, COMPANIES)), PEOPLE)

    async def steps(app: ASGIApp) -> None:
        visitor = Visitor(app)
        reply = await visitor.get("/")
        assert (reply.status_code, reply.headers["location"]) == (303, "/sign-in")
        done = await walk_through_sign_in(visitor, service, person_no=2)
        assert (done.status_code, done.headers["location"]) == (303, "/")
        home = await visitor.get("/")
        assert home.status_code == 200
        assert "Ben" in home.text
        found = re.search(r'name="request-token" content="([^"]+)"', home.text)
        assert found is not None
        visitor.request_token = found[1]
        assert (await visitor.post("/sign-out")).status_code == 204
        assert (await visitor.get("/")).status_code == 303

    _visit(database, steps, service)


def _service_with(**changes: Any) -> tuple[ASGIApp, dict[str, str]]:  # noqa: ANN401
    """Return a sign-in service that gives a token with something wrong in it."""
    key, asked = Ed25519PrivateKey.generate(), dict[str, str]()
    signer = changes.pop("signer", key)
    headers = {"kid": "k"} | changes.pop("headers", {})

    async def token(_: Request) -> JSONResponse:
        now = datetime.now(UTC)
        claims = {
            "iss": SIGN_IN, "aud": "penstroke", "sub": "x", "company": "clef", "person_no": 1,
            "name": "Ada", "nonce": asked["nonce"], "iat": now, "exp": now + timedelta(minutes=5),
        } | changes  # fmt: skip
        claims = {name: value for name, value in claims.items() if value is not None}
        algorithm = "HS256" if isinstance(signer, bytes) else "EdDSA"
        return JSONResponse(
            {"id_token": jwt.encode(claims, signer, algorithm=algorithm, headers=headers)}
        )

    async def jwks(_: Request) -> JSONResponse:
        public = jwt.algorithms.OKPAlgorithm.to_jwk(key.public_key(), as_dict=True)
        return JSONResponse({"keys": [public | {"kid": "k", "alg": "EdDSA", "use": "sig"}]})

    return Starlette(routes=[Route("/token", token, methods=["POST"]), Route("/jwks", jwks)]), asked


async def _come_back(app: ASGIApp, asked: dict[str, str], **changes: str) -> tuple[int, Visitor]:
    visitor = Visitor(app)
    start = await visitor.get("/sign-in")
    query = dict(re.findall(r"[?&]([^=]+)=([^&]+)", start.headers["location"]))
    asked["nonce"] = query["nonce"]
    back = {"code": "c", "state": query["state"]} | changes
    reply = await visitor.get("/sign-in/callback", params=back)
    return reply.status_code, visitor


@pytest.mark.parametrize(
    ("changes", "status"),
    [
        ({}, 303),
        ({"company": "other"}, 403),
        ({"iss": "https://evil.test"}, 400),
        ({"aud": "another-app"}, 400),
        ({"aud": ["penstroke", "another-app"]}, 400),
        ({"nonce": "old"}, 400),
        ({"nonce": None}, 400),
        ({"exp": datetime(2020, 1, 1, tzinfo=UTC)}, 400),
        ({"exp": None}, 400),
        ({"company": None}, 400),
        ({"person_no": None}, 400),
        ({"person_no": "1"}, 400),
        ({"person_no": 0}, 400),
        ({"signer": Ed25519PrivateKey.generate()}, 400),
        ({"signer": b"x" * 32}, 400),
        ({"headers": {"kid": "unknown"}}, 400),
    ],
)
def test_only_a_proper_token_opens_a_session(
    database: Database, changes: dict[str, Any], status: int
) -> None:
    service, asked = _service_with(**changes)

    async def steps(app: ASGIApp) -> None:
        got, visitor = await _come_back(app, asked)
        assert got == status
        assert (COOKIE in visitor.cookies) == (status == 303)

    _visit(database, steps, service)


def test_a_return_that_this_browser_did_not_start_is_refused(database: Database) -> None:
    service, asked = _service_with()

    async def steps(app: ASGIApp) -> None:
        assert (await _come_back(app, asked, state="other"))[0] == 400
        stranger = Visitor(app)
        reply = await stranger.get("/sign-in/callback", params={"code": "c", "state": "s"})
        assert reply.status_code == 400

    _visit(database, steps, service)


# Who is asking


def test_every_path_but_sign_in_and_health_needs_a_session(database: Database) -> None:
    async def steps(app: ASGIApp) -> None:
        visitor = Visitor(app)
        for path in ("/", f"/conversations/{uuid4()}", f"/turns/{uuid4()}", "/nothing-here"):
            assert (await visitor.get(path)).status_code == 303
        assert (await visitor.ask("?")).status_code == 401
        assert (await visitor.get("/health")).status_code == 200

    _visit(database, steps)


def test_a_session_works_only_at_its_own_company(database: Database) -> None:
    async def steps(app: ASGIApp) -> None:
        visitor = _signed_in(app)
        visitor.company = "other"
        assert (await visitor.get("/")).status_code == 303
        assert (await visitor.ask("?")).status_code == 401

    _visit(database, steps)


def test_an_unknown_address_shows_nothing(database: Database) -> None:
    async def steps(app: ASGIApp) -> None:
        assert (await _signed_in(app, company="nobody").get("/")).status_code == 404
        assert (
            await _signed_in(app).get("/", headers={"Host": "penstroke.test"})
        ).status_code == 404

    _visit(database, steps)


def test_a_company_that_was_never_set_up_is_told_so(database: Database) -> None:
    with psycopg.connect(database.admin) as admin:
        admin.execute("DELETE FROM company WHERE slug = 'other'")

    async def steps(app: ASGIApp) -> None:
        reply = await _signed_in(app, company="other").ask("?")
        assert reply.status_code == 503
        assert reply.json()["error"] == "not_set_up"
        assert "not set up" in reply.json()["message"]

    _visit(database, steps)


def test_every_file_a_page_names_exists(database: Database) -> None:
    async def steps(app: ASGIApp) -> None:
        visitor = _signed_in(app)
        files = re.findall(r'(?:href|src)="(/static/[^"]+)"', (await visitor.get("/")).text)
        assert {file.rpartition(".")[2] for file in files} == {"css", "js", "svg"}
        for file in files:
            assert (await visitor.get(file)).status_code == 200

    _visit(database, steps)


@pytest.mark.parametrize("token", ["", "wrong", None])
def test_a_change_needs_the_request_token(database: Database, token: str | None) -> None:
    async def steps(app: ASGIApp) -> None:
        visitor, neighbour = _signed_in(app), _signed_in(app, 2)
        visitor.request_token = neighbour.request_token if token is None else token
        assert (await visitor.ask("?")).status_code == 403
        assert (await visitor.post("/sign-out")).status_code == 403

    _visit(database, steps)
    assert _count(database, "message") == 0


def test_a_turn_credential_is_not_a_session(database: Database, clef: UUID) -> None:
    async def steps(app: ASGIApp) -> None:
        visitor = Visitor(app)
        visitor.cookies[COOKIE] = issuer.issue(TurnIdentity(clef, 1, uuid4()))
        assert (await visitor.get("/")).status_code == 303

    _visit(database, steps)


# Asking


def test_a_question_is_saved_with_its_turn_credential_and_job(
    database: Database, clef: UUID
) -> None:
    async def steps(app: ASGIApp) -> Any:  # noqa: ANN401
        return await _signed_in(app).ask("  How many days?  ")

    reply = _visit(database, steps)
    assert reply.status_code == 202
    with psycopg.connect(database.admin) as admin:
        row = admin.execute(
            "SELECT turn_id::text, conversation_id::text, body, person_no, credential"
            " FROM turn JOIN message USING (company_id, person_no, conversation_id, message_id)"
            " JOIN turn_queue USING (company_id, turn_id)"
        ).fetchone()
    assert row is not None
    assert reply.json() == {"turn_id": row[0], "conversation_id": row[1]}
    assert row[2:4] == ("How many days?", 1)
    who = verifier.verify(row[4])
    assert (who.company_id, who.person_no, str(who.turn_id)) == (clef, 1, row[0])


def test_five_sends_make_one_turn(database: Database) -> None:
    message_id = str(uuid4())

    async def steps(app: ASGIApp) -> list[Any]:
        visitor = _signed_in(app)
        sends = [visitor.ask("How many days?", message_id=message_id) for _ in range(5)]
        return [reply.json() for reply in await asyncio.gather(*sends)]

    replies = _visit(database, steps)
    assert all(reply == replies[0] for reply in replies)
    assert [_count(database, t) for t in ("message", "turn", "turn_queue")] == [1, 1, 1]
    with psycopg.connect(database.admin) as admin:
        assert admin.execute("SELECT questions FROM company_usage").fetchall() == [(1,)]


@pytest.mark.parametrize(
    "message",
    [
        {"body": ""}, {"body": "   "}, {"body": "x" * 4001}, {"body": "a\x00b"},
        {"message_id": "no"}, {"conversation_id": "no"}, {"company": "other"}, {"person_no": 2},
    ],
)  # fmt: skip
def test_a_wrong_message_is_refused(database: Database, message: dict[str, Any]) -> None:
    async def steps(app: ASGIApp) -> int:
        return (await _signed_in(app).ask(**({"body": "?"} | message))).status_code

    assert _visit(database, steps) == 400
    assert _count(database, "message") == 0


def test_a_huge_or_broken_request_is_refused(database: Database) -> None:
    async def steps(app: ASGIApp) -> tuple[int, int]:
        visitor = _signed_in(app)
        huge = await visitor.post("/messages", content=b"x" * 1_000_000)
        broken = await visitor.post("/messages", content=b"{")
        return huge.status_code, broken.status_code

    assert _visit(database, steps) == (413, 400)


@pytest.mark.parametrize(
    ("limits", "people"),
    [
        ({"daily_questions_per_person": 3, "daily_questions": 100}, [1]),
        ({"daily_questions_per_person": 100, "daily_questions": 3}, [1, 2]),
    ],
)
def test_limits_hold_even_when_questions_arrive_together(
    database: Database, limits: dict[str, int], people: list[int]
) -> None:
    with psycopg.connect(database.admin) as admin:
        admin.execute(
            "UPDATE company SET daily_questions = %(daily_questions)s,"
            " daily_questions_per_person = %(daily_questions_per_person)s",
            limits,
        )

    async def steps(app: ASGIApp) -> list[Any]:
        visitors = [_signed_in(app, person) for person in people]
        sends = [visitors[i % len(visitors)].ask("?") for i in range(8)]
        return await asyncio.gather(*sends)

    replies = _visit(database, steps)
    assert sorted(reply.status_code for reply in replies) == [202] * 3 + [429] * 5
    refused = next(reply for reply in replies if reply.status_code == 429)
    assert 0 < int(refused.headers["retry-after"]) <= 86_400
    assert _count(database, "turn") == 3


def test_a_limit_counts_from_midnight_where_the_company_is(database: Database) -> None:
    with psycopg.connect(database.admin) as admin:
        admin.execute("UPDATE company SET daily_questions_per_person = 1")

    async def steps(app: ASGIApp) -> list[int]:
        visitor = _signed_in(app)
        first = (await visitor.ask("?")).status_code
        with psycopg.connect(database.admin) as admin:
            admin.execute("UPDATE turn SET created_at = created_at - interval '1 day'")
        return [first, (await visitor.ask("?")).status_code, (await visitor.ask("?")).status_code]

    assert _visit(database, steps) == [202, 202, 429]


# Reading


def test_a_colleague_and_a_neighbour_see_the_same_as_for_nothing(database: Database) -> None:
    async def steps(app: ASGIApp) -> None:
        own = (await _signed_in(app).ask("PRIVATE")).json()
        _store_result(database, own["turn_id"], "answer", **ANSWER)
        paths = [
            f"/conversations/{own['conversation_id']}",
            f"/turns/{own['turn_id']}",
            f"/turns/{own['turn_id']}/events",
            f"/turns/{own['turn_id']}/citations/S1",
        ]
        for path in paths:
            assert (await _signed_in(app).get(path)).status_code == 200
        for stranger in (_signed_in(app, 2), _signed_in(app, 1, "other")):
            assert "PRIVATE" not in (await stranger.get("/")).text
            for path in paths:
                nothing = path.replace(own["turn_id"], str(uuid4()))
                nothing = nothing.replace(own["conversation_id"], str(uuid4()))
                theirs, missing = await stranger.get(path), await stranger.get(nothing)
                assert (theirs.status_code, missing.status_code) == (404, 404)
                hide = re.compile(r'content="[^"]+"')
                assert hide.sub("", theirs.text) == hide.sub("", missing.text)
            reply = await stranger.ask("?", conversation_id=own["conversation_id"])
            assert reply.status_code == 404

    _visit(database, steps)


def test_an_answer_shows_text_as_text_and_links_only_to_our_pages(database: Database) -> None:
    async def steps(app: ASGIApp) -> None:
        visitor = _signed_in(app)
        sent = (await visitor.ask(f"Days? {HOSTILE}")).json()
        waiting = await visitor.get(f"/turns/{sent['turn_id']}")
        assert waiting.status_code == 202
        _store_result(database, sent["turn_id"], "answer", **ANSWER)
        pages = [
            await visitor.get("/"),
            await visitor.get(f"/conversations/{sent['conversation_id']}"),
            await visitor.get(f"/turns/{sent['turn_id']}"),
            await visitor.get(f"/turns/{sent['turn_id']}/citations/S1"),
        ]
        for page in pages:
            assert page.status_code == 200
            assert "<script>alert" not in page.text
            assert "evil.test" in page.text, "the text itself is shown"
            targets = re.findall(r'(?:href|src|action)="([^"]*)"', page.text)
            assert all(target.startswith("/") or target == "#content" for target in targets)
            assert not any("evil" in target for target in targets)
        assert f"/turns/{sent['turn_id']}/citations/S1" in pages[1].text
        assert "Fifteen days." in pages[3].text
        missing = await visitor.get(f"/turns/{sent['turn_id']}/citations/S2")
        assert missing.status_code == 404

    _visit(database, steps)


@pytest.mark.parametrize(
    ("kind", "content", "expected"),
    [
        ("not_found", {"reason": "no_answer"}, "not find"),
        ("passages_only", {"passages": [PASSAGE]}, "Fifteen days."),
        ("needs_details", {"question_back": "Which country?"}, "Which country?"),
        ("no_handbook", {}, "handbook"),
        ("failed", {}, "ask again"),
    ],
)
def test_every_kind_of_result_has_a_page(
    database: Database, kind: str, content: dict[str, Any], expected: str
) -> None:
    async def steps(app: ASGIApp) -> str:
        visitor = _signed_in(app)
        sent = (await visitor.ask("?")).json()
        _store_result(database, sent["turn_id"], kind, **content)
        page = await visitor.get(f"/turns/{sent['turn_id']}")
        assert page.status_code == 200
        return page.text

    assert expected in _visit(database, steps)


def test_a_question_that_nobody_will_answer_any_more_is_shown_as_failed(database: Database) -> None:
    async def steps(app: ASGIApp) -> str:
        visitor = _signed_in(app)
        sent = (await visitor.ask("?")).json()
        with psycopg.connect(database.admin) as admin:
            admin.execute("UPDATE turn SET created_at = now() - interval '1 hour'")
        return (await visitor.get(f"/turns/{sent['turn_id']}")).text

    assert "ask again" in _visit(database, steps)


def test_events_show_steps_and_never_the_answer(database: Database) -> None:
    async def steps(app: ASGIApp) -> str:
        visitor = _signed_in(app)
        sent = (await visitor.ask("?")).json()

        async def work() -> None:
            await asyncio.sleep(0.5)
            async with await psycopg.AsyncConnection.connect(database.admin, autocommit=True) as db:
                signals = [
                    (sent["turn_id"], "writing"), (uuid4(), "checking"),
                    (sent["turn_id"], "You get 15 days"),
                ]  # fmt: skip
                for turn_id, step in signals:
                    await db.execute("SELECT pg_notify(%s, %s)", [PROGRESS, f"{turn_id} {step}"])
                await asyncio.sleep(0.2)
            # No signal for the end: it may get lost, and the page must notice anyway.
            await asyncio.to_thread(_store_result, database, sent["turn_id"], "answer", **ANSWER)

        events, _ = await asyncio.gather(visitor.get(f"/turns/{sent['turn_id']}/events"), work())
        assert events.headers["content-type"].startswith("text/event-stream")
        return events.text

    text = _visit(database, steps)
    assert re.findall(r"event: (\w+)\ndata: (\w*)", text) == [
        ("step", "queued"), ("step", "writing"), ("finished", "done"),
    ]  # fmt: skip
    assert "15" not in text


def test_a_browser_that_connects_late_sees_the_current_step(database: Database) -> None:
    async def steps(app: ASGIApp) -> str:
        visitor = _signed_in(app)
        sent = (await visitor.ask("?")).json()
        await asyncio.sleep(0.3)  # the front door is listening by now
        async with await psycopg.AsyncConnection.connect(database.admin, autocommit=True) as db:
            await db.execute("SELECT pg_notify(%s, %s)", [PROGRESS, f"{sent['turn_id']} writing"])
        await asyncio.sleep(0.2)
        events, _ = await asyncio.gather(
            visitor.get(f"/turns/{sent['turn_id']}/events"),
            asyncio.to_thread(_store_result, database, sent["turn_id"], "failed"),
        )
        return events.text

    assert "queued" not in _visit(database, steps)


# Every reply


def test_every_reply_has_the_safety_headers(database: Database) -> None:
    async def steps(app: ASGIApp) -> None:
        visitor = _signed_in(app)
        stranger = Visitor(app)
        replies = [
            await visitor.get("/"), await visitor.get("/nothing-here"), await visitor.ask(""),
            await stranger.get("/"), await stranger.get("/sign-in/callback"),
            await visitor.get("/static/app.js"), await stranger.get("/health"),
        ]  # fmt: skip
        for reply in replies:
            policy = reply.headers["content-security-policy"]
            assert "default-src 'none'" in policy
            assert "script-src 'self'" in policy
            assert "frame-ancestors 'none'" in policy
            assert "unsafe" not in policy
            assert "http" not in policy
            assert reply.headers["x-content-type-options"] == "nosniff"
            assert reply.headers["referrer-policy"] == "no-referrer"
        assert replies[0].headers["cache-control"] == "no-store"
        page = replies[0].text
        assert "<style" not in page
        assert not re.search(r"\son\w+=|<script(?! src=)", page), "no inline script"

    _visit(database, steps)


def test_cookies_stay_in_this_browser_and_at_this_address(database: Database) -> None:
    service, asked = _service_with()

    async def steps(app: ASGIApp) -> None:
        visitor = Visitor(app)
        start = await visitor.get("/sign-in")
        query = dict(re.findall(r"[?&]([^=]+)=([^&]+)", start.headers["location"]))
        asked["nonce"] = query["nonce"]
        done = await visitor.get("/sign-in/callback", params={"code": "c", "state": query["state"]})
        for line in [*start.headers.get_list("set-cookie"), *done.headers.get_list("set-cookie")]:
            assert line.startswith("__Host-")
            for part in ("HttpOnly", "Secure", "SameSite=lax", "Path=/"):
                assert part in line
            assert "Domain" not in line

    _visit(database, steps, service)


def test_an_error_shows_a_number_that_is_also_in_the_log(
    database: Database, caplog: pytest.LogCaptureFixture
) -> None:
    with psycopg.connect(database.admin) as admin:
        admin.execute("REVOKE SELECT ON conversation FROM penstroke_front_door")

    async def steps(app: ASGIApp) -> tuple[int, str]:
        reply = await _signed_in(app).get("/")
        return reply.status_code, reply.text

    status, page = _visit(database, steps)
    assert status == 500
    assert "conversation" not in page.lower().replace("conversations", "")
    assert "permission" not in page
    found = re.search(r"[0-9a-f-]{36}", page)
    assert found is not None
    assert found[0] in "".join(str(vars(record)) for record in caplog.records)
