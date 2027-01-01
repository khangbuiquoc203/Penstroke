"""From a waiting question to a stored result."""

from __future__ import annotations

import asyncio
import json
import threading
from datetime import UTC, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import TYPE_CHECKING
from unittest.mock import patch

import psycopg
import pytest
from langsmith import Client, run_trees, utils

from penstroke.agent_worker import worker as worker_module
from penstroke.core import credential as credential_module
from penstroke.core.database import run
from penstroke.model_gateway.gateway import NoProvider, ProviderError, RawReply, Usage
from penstroke.model_gateway.scripted import ScriptedModel, answer, understanding
from proofs.serving import issuer
from tests.asking import ask, count_waiting, model, read_result, work
from tests.handbooks import add_company, publish_folder, write

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator
    from pathlib import Path
    from uuid import UUID

    from penstroke.model_gateway.gateway import Request
    from proofs.throwaway import Database

QUESTION = "How many days of vacation do we get?"
CITED = answer(("Everyone gets 15 days.", ["S1"]))


@pytest.fixture
def clef(database: Database, tmp_path: Path) -> UUID:
    """Return a company with a handbook. Another company has one too."""
    return publish_two_handbooks(database, tmp_path)


def publish_two_handbooks(database: Database, tmp_path: Path) -> UUID:
    """Add two companies, and return the first."""
    company_id = add_company(database, "clef")
    add_company(database, "other")
    pages = write(
        tmp_path / "clef",
        vacation="Everyone gets 15 days of vacation each year.",
        contract="The contract says 20 days of vacation.",
        dogs="Dogs are welcome in the office on Fridays.",
    )
    run(publish_folder(database, "clef", pages))
    foreign = write(tmp_path / "other", vacation="FOREIGN days of vacation we get.")
    run(publish_folder(database, "other", foreign))
    return company_id


def _label_of(request: Request, text: str) -> str:
    data = json.loads(request.data.split("\n", 1)[1])
    return next(str(p["label"]) for p in data["passages"] if text in p["text"])


def test_an_answer_is_stored_with_copies_of_the_passages_it_cites(
    database: Database, clef: UUID
) -> None:
    turn = ask(database, clef, QUESTION)
    work(
        database,
        model(lambda request: answer(("Everyone gets 15.", [_label_of(request, "15 days")]))),
    )
    result = read_result(database, turn)
    assert result is not None
    assert result.kind == "answer"
    assert result.content["statements"][0]["text"] == "Everyone gets 15."
    (passage,) = result.content["passages"]
    assert passage["label"] == result.content["statements"][0]["sources"][0]
    assert passage["text"] == "Everyone gets 15 days of vacation each year."
    assert passage["page_path"] == "vacation.md"
    assert count_waiting(database) == 0
    assert [call["purpose"] for call in result.usage["calls"]] == ["understand", "answer"]


def test_two_pages_that_disagree_can_both_be_cited(database: Database, clef: UUID) -> None:
    turn = ask(database, clef, QUESTION)

    def both(request: Request) -> str:
        labels = [_label_of(request, "15 days"), _label_of(request, "20 days")]
        return answer(("The pages disagree: 15 or 20 days.", labels))

    work(database, model(both))
    result = read_result(database, turn)
    assert result is not None
    assert {p["page_path"] for p in result.content["passages"]} == {"vacation.md", "contract.md"}


def test_not_found_is_stored_as_such(database: Database, clef: UUID) -> None:
    turn = ask(database, clef, "What is the meaning of life?")
    work(database, model(answer(kind="not_found")))
    result = read_result(database, turn)
    assert result is not None
    assert (result.kind, result.content["reason"]) == ("not_found", "no_answer")


@pytest.mark.parametrize(
    "bad",
    [
        answer(("Trust me.", [])),
        answer(("Invented.", ["S99"])),
        "not even JSON",
        RawReply("", "refused", Usage(5, 5)),
        RawReply("", "incomplete", Usage(5, 5)),
    ],
)
def test_a_failed_check_gets_one_retry_with_the_stronger_model(
    database: Database, clef: UUID, bad: RawReply | str
) -> None:
    turn = ask(database, clef, QUESTION)
    scripted = model(bad, CITED)
    work(database, scripted)
    result = read_result(database, turn)
    assert result is not None
    assert result.kind == "answer"
    assert [request.purpose for request in scripted.requests] == [
        "understand", "answer", "answer_retry",
    ]  # fmt: skip


def test_a_second_failure_ends_as_not_found_and_the_text_is_not_kept(
    database: Database, clef: UUID
) -> None:
    turn = ask(database, clef, QUESTION)
    work(database, model(answer(("UNPROVEN", [])), answer(("UNPROVEN", ["S99"]))))
    result = read_result(database, turn)
    assert result is not None
    assert (result.kind, result.content["reason"]) == ("not_found", "no_answer")
    assert "UNPROVEN" not in json.dumps([result.content, result.usage])


@pytest.mark.parametrize("fails_at", ["understand", "answer"])
def test_without_the_provider_people_get_matching_passages(
    database: Database, clef: UUID, fails_at: str
) -> None:
    turn = ask(database, clef, QUESTION)

    def script(request: Request) -> str:
        if request.purpose == fails_at:
            raise ProviderError
        return understanding()

    work(database, ScriptedModel(script))
    result = read_result(database, turn)
    assert result is not None
    assert result.kind == "passages_only"
    assert "15 days" in json.dumps(result.content["passages"])


def test_without_an_api_key_people_get_matching_passages(database: Database, clef: UUID) -> None:
    turn = ask(database, clef, QUESTION)
    work(database, NoProvider())
    result = read_result(database, turn)
    assert result is not None
    assert result.kind == "passages_only"


def test_a_useless_first_call_does_not_stop_the_turn(database: Database, clef: UUID) -> None:
    turn = ask(database, clef, QUESTION)
    work(database, model(CITED, understood=RawReply("", "refused", Usage(5, 5))))
    result = read_result(database, turn)
    assert result is not None
    assert result.kind == "answer"


def test_a_company_without_a_handbook_is_told_so(database: Database) -> None:
    turn = ask(database, add_company(database, "new"), QUESTION)
    work(database, model())
    result = read_result(database, turn)
    assert result is not None
    assert result.kind == "no_handbook"


def test_a_question_back_is_kept(database: Database, clef: UUID) -> None:
    turn = ask(database, clef, QUESTION)
    work(database, model(answer(kind="needs_details", question_back="Which country?")))
    result = read_result(database, turn)
    assert result is not None
    assert (result.kind, result.content) == ("needs_details", {"question_back": "Which country?"})


def test_searching_stops_after_three_rounds(database: Database, clef: UUID) -> None:
    turn = ask(database, clef, QUESTION)
    again = answer(kind="search_again", search_queries=["dogs"])
    scripted = model(*[again] * 10)
    work(database, scripted)
    result = read_result(database, turn)
    assert result is not None
    assert result.kind == "not_found"
    assert result.usage["rounds"] == 3
    # understand, one answer for each round, and the retry
    assert len(scripted.requests) == 5
    assert ["not allowed" in request.facts for request in scripted.requests[1:]] == [
        False, False, True, True,
    ]  # fmt: skip


def test_a_new_round_adds_passages_and_keeps_their_labels(database: Database, clef: UUID) -> None:
    ask(database, clef, "zebra")
    scripted = model(
        answer(kind="search_again", search_queries=["Dogs are welcome in the office on Fridays"]),
        answer(kind="not_found"),
    )
    work(database, scripted)
    first, second = [
        {p["label"]: p["text"] for p in json.loads(r.data.split("\n", 1)[1])["passages"]}
        for r in scripted.requests[1:]
    ]
    assert first.items() <= second.items()


def test_the_model_gets_this_conversation_and_nothing_foreign(
    database: Database, clef: UUID
) -> None:
    first = ask(database, clef, "OWN-EARLIER question")
    work(database, model(CITED))
    ask(database, clef, "COLLEAGUE-SECRET", person_no=2)
    ask(database, clef, "OTHER-CONVERSATION")
    work(database, model(CITED, CITED), times=2)
    ask(database, clef, QUESTION, conversation_id=first.conversation_id)
    scripted = model(CITED)
    work(database, scripted)
    sent = "".join(r.instructions + r.facts + r.data for r in scripted.requests)
    assert "OWN-EARLIER" in sent
    assert "Everyone gets 15 days." in sent, "what the person was told belongs to it"
    for foreign in (
        "COLLEAGUE-SECRET",
        "OTHER-CONVERSATION",
        "FOREIGN",
        issuer.issue(first.who)[:30],
    ):
        assert foreign not in sent


def test_an_expired_credential_ends_the_turn_as_failed(database: Database, clef: UUID) -> None:
    turn = ask(database, clef, QUESTION)
    with patch.object(credential_module, "datetime") as clock:
        clock.now.return_value = datetime.now(UTC) - timedelta(hours=1)
        old = issuer.issue(turn.who)
    with psycopg.connect(database.admin) as admin:
        admin.execute("UPDATE turn_queue SET credential = %s", [old])
    scripted = model()
    work(database, scripted)
    result = read_result(database, turn)
    assert result is not None
    assert (result.kind, result.content) == ("failed", {})
    assert scripted.requests == []
    assert count_waiting(database) == 0


def test_a_forged_or_swapped_credential_saves_nothing(database: Database, clef: UUID) -> None:
    mine = ask(database, clef, QUESTION)
    forged = ask(database, clef, QUESTION, credential="a.b.c")
    swapped = ask(database, clef, QUESTION, credential=issuer.issue(mine.who))
    scripted = model(CITED)
    work(database, scripted, times=3)
    assert read_result(database, forged) is None
    assert read_result(database, swapped) is None
    assert read_result(database, mine) is not None
    assert count_waiting(database) == 0


def test_a_turn_whose_workers_died_three_times_ends_too(database: Database, clef: UUID) -> None:
    turn = ask(database, clef, QUESTION)
    with psycopg.connect(database.admin) as admin:
        admin.execute("UPDATE turn_queue SET attempts = 3, leased_until = now()")
    scripted = model()
    work(database, scripted)
    result = read_result(database, turn)
    assert result is not None
    assert result.kind == "failed"
    assert scripted.requests == []


def test_a_worker_that_lost_its_lease_saves_nothing(database: Database, clef: UUID) -> None:
    turn = ask(database, clef, QUESTION)

    def slow(_: Request) -> str:
        with psycopg.connect(database.admin) as admin:
            admin.execute("UPDATE turn_queue SET lease_number = lease_number + 1")
        return CITED

    work(database, model(slow))
    assert read_result(database, turn) is None
    assert count_waiting(database) == 1


def test_a_long_turn_keeps_its_lease(database: Database, clef: UUID) -> None:
    ask(database, clef, QUESTION)
    seen = []

    async def slowly(request: Request) -> RawReply:
        await asyncio.sleep(0.5)
        with psycopg.connect(database.admin) as admin:
            row = admin.execute("SELECT leased_until FROM turn_queue").fetchone()
        seen.append(row)
        return await scripted_complete(request)

    scripted = model(CITED)
    scripted_complete = scripted.complete
    with (
        patch.object(worker_module, "RENEW_SECONDS", 0.1),
        patch.object(scripted, "complete", slowly),
    ):
        work(database, scripted)
    assert seen[0] != seen[1], "the lease was renewed between the two calls"


@pytest.fixture
def tracing_server(monkeypatch: pytest.MonkeyPatch) -> Iterator[Callable[[], list[bytes]]]:
    """Switch tracing on in every way we know, towards a server on this machine that writes along.

    Never towards the real one: if our protection breaks, this test must not leak anything itself.
    """
    received: list[bytes] = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            received.append(self.rfile.read(int(self.headers["Content-Length"])))
            self.send_response(202)
            self.end_headers()

        def log_message(self, *_: object) -> None:
            pass

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        for prefix in ("LANGSMITH", "LANGCHAIN"):
            monkeypatch.setenv(f"{prefix}_ENDPOINT", f"http://127.0.0.1:{server.server_port}")
            monkeypatch.setenv(f"{prefix}_API_KEY", "none")
            monkeypatch.setenv(f"{prefix}_TRACING", "true")
        monkeypatch.setenv("LANGCHAIN_TRACING_V2", "true")
        forget: Callable[[], None] = utils.get_env_var.cache_clear  # type: ignore[attr-defined]
        forget()  # the library remembers what it read before
        client = Client()
        monkeypatch.setattr(run_trees, "_CLIENT", client)

        def look() -> list[bytes]:
            client.flush()
            return received

        yield look
        client.close()
        server.shutdown()
    forget()


def test_tracing_cannot_be_switched_on_from_outside(
    database: Database, clef: UUID, tracing_server: Callable[[], list[bytes]]
) -> None:
    ask(database, clef, QUESTION)
    work(database, model(CITED))
    assert tracing_server() == []
