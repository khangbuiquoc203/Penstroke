"""The test sign-in has no passwords, so it must stay on this machine and in its own image."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

import httpx2
import pytest

from penstroke.core.database import run
from penstroke.core.errors import RefusedError
from penstroke.test_sign_in.app import Person, create_app, read_people
from penstroke.test_sign_in.main import refuse_real_use
from tests.contract.test_http import POLICY

ROOT = Path(__file__).parent.parent.parent
CALLBACK = "http://clef.localhost:8080/sign-in/callback"
QUESTION = {
    "client_id": "penstroke", "response_type": "code", "redirect_uri": CALLBACK, "state": "s",
    "nonce": "n", "code_challenge_method": "S256",
    # The challenge for the verifier "v".
    "code_challenge": "TJRIXgwhrmxBzh3-e2v6zupato5AokdvUCCOUm9QYIA",
}  # fmt: skip
EXCHANGE = {"client_id": "penstroke", "redirect_uri": CALLBACK, "code_verifier": "v"}


def _with_service[Result](steps: Any) -> Any:  # noqa: ANN401
    async def go() -> Any:  # noqa: ANN401
        people = [Person("clef", 1, "Ada <b>"), Person("other", 1, "Olga")]
        app = create_app("http://localhost:8081", {CALLBACK: "clef"}, people)
        async with httpx2.AsyncClient(
            transport=httpx2.ASGITransport(app=app), base_url="http://localhost:8081"
        ) as http:
            return await steps(http)

    return run(go())


async def _get_code(http: httpx2.AsyncClient) -> str:
    chosen = await http.get("/authorize/1", params=QUESTION)
    return parse_qs(urlsplit(chosen.headers["location"]).query)["code"][0]


def test_its_page_has_the_same_look_and_rules() -> None:
    async def steps(http: httpx2.AsyncClient) -> None:
        page = await http.get("/authorize", params=QUESTION)
        assert page.headers["content-security-policy"] == POLICY
        assert page.headers["cache-control"] == "no-store"
        for name in re.findall(r'(?:href|src)="(/static/[^"]+)"', page.text):
            reply = await http.get(name)
            assert reply.status_code == 200
            assert reply.headers["cache-control"] == "no-cache"
        assert "/static/kit.css" in page.text
        assert "There is no password" in page.text

    _with_service(steps)


@pytest.mark.parametrize(
    "address",
    ["https://penstroke.example.com", "http://localhost.evil.test", "http://10.0.0.5:8080"],
)
def test_it_refuses_to_start_for_a_real_address(address: str) -> None:
    with pytest.raises(RefusedError):
        refuse_real_use(address)


def test_it_starts_for_this_machine() -> None:
    refuse_real_use("http://localhost:8080")


def test_no_other_image_contains_it() -> None:
    dockerfile = (ROOT / "Dockerfile").read_text(encoding="utf-8")
    stages = dockerfile.split("\nFROM ")
    assert [s for s in stages if "COPY src/penstroke/test_sign_in" in s] == [
        s for s in stages if s.startswith("part AS test-sign-in")
    ]


def test_it_lists_only_the_people_of_the_company_that_was_asked_for() -> None:
    async def steps(http: httpx2.AsyncClient) -> str:
        return (await http.get("/authorize", params=QUESTION)).text

    page = _with_service(steps)
    assert "Ada &lt;b&gt;" in page
    assert "Olga" not in page


@pytest.mark.parametrize(
    "change",
    [
        {"redirect_uri": "https://evil.test/sign-in/callback"},
        {"redirect_uri": CALLBACK + "/more"},
        {"client_id": "another"},
        {"response_type": "token"},
        {"code_challenge_method": "plain"},
        {"code_challenge": ""},
        {"nonce": ""},
    ],
)
def test_a_wrong_request_goes_nowhere(change: dict[str, str]) -> None:
    async def steps(http: httpx2.AsyncClient) -> list[int]:
        return [
            (await http.get(path, params=QUESTION | change)).status_code
            for path in ("/authorize", "/authorize/1")
        ]

    assert _with_service(steps) == [400, 400]


def test_a_code_works_once_and_only_for_who_started() -> None:
    async def steps(http: httpx2.AsyncClient) -> list[int]:
        code = await _get_code(http)
        first = await http.post("/token", data=EXCHANGE | {"code": code})
        again = await http.post("/token", data=EXCHANGE | {"code": code})
        stolen = await http.post(
            "/token", data=EXCHANGE | {"code": await _get_code(http), "code_verifier": "guess"}
        )
        unknown = await http.post("/token", data=EXCHANGE | {"code": "x"})
        return [reply.status_code for reply in (first, again, stolen, unknown)]

    assert _with_service(steps) == [200, 400, 400, 400]


def test_the_sample_employees_can_be_read() -> None:
    people = read_people(ROOT / "samples" / "employees")
    assert {person.company for person in people} == {"clef", "civicactions", "posthog"}
    assert Person("clef", 1, "Ada Rivers") in people
