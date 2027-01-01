"""An open model on a machine of our own: what is sent to it, and what counts as a reply."""

from __future__ import annotations

import json
from datetime import date
from functools import partial
from typing import TYPE_CHECKING, Any

import httpx2
import pytest

from penstroke.agent_worker.checks import find_problem
from penstroke.core.database import run
from penstroke.model_gateway.gateway import Gateway, Policy, Reply
from penstroke.model_gateway.ollama import OllamaProvider
from penstroke.model_gateway.prompts import Facts, Found, Untrusted
from penstroke.model_gateway.scripted import answer
from penstroke.model_gateway.shapes import Answer, Understanding

if TYPE_CHECKING:
    from collections.abc import Callable

FACTS = Facts(today=date(2027, 1, 4), leave_types={"annual": "Vacation"}, may_search_again=True)
ASKED = Untrusted(
    message="PRIVATE-QUESTION",
    earlier=[],
    passages=[Found(label="S1", title="Vacation", heading="Days", text="PRIVATE-PASSAGE")],
)
GOOD = answer(("Fifteen days.", ["S1"]))


def _reply(text: str = GOOD, ending: str = "stop") -> httpx2.Response:
    return httpx2.Response(
        200,
        json={
            "model": "any", "message": {"role": "assistant", "content": text}, "done": True,
            "done_reason": ending, "prompt_eval_count": 70, "eval_count": 7,
        },
    )  # fmt: skip


def _always(response: httpx2.Response, _: httpx2.Request) -> httpx2.Response:
    return response


def _call(
    server: Callable[[httpx2.Request], httpx2.Response],
    purpose: Any = "answer",  # noqa: ANN401
) -> tuple[Reply[Any], list[dict[str, Any]]]:
    sent: list[dict[str, Any]] = []

    def answer_request(request: httpx2.Request) -> httpx2.Response:
        assert str(request.url) == "http://models.internal:11434/api/chat"
        sent.append(json.loads(request.content))
        return server(request)

    async def call() -> Reply[Any]:
        async with httpx2.AsyncClient(transport=httpx2.MockTransport(answer_request)) as http:
            provider = OllamaProvider("http://models.internal:11434", http=http)
            gateway = Gateway(provider, {"standard": Policy("small:7b", "strong:14b")})
            shape: Any = Understanding if purpose == "understand" else Answer
            return await gateway.call(
                purpose, shape, "standard", FACTS, ASKED, seconds=5.0, tokens_used=0
            )

    return run(call()), sent


def test_a_good_reply_is_parsed_and_its_tokens_are_counted() -> None:
    reply, _ = _call(partial(_always, _reply()))
    assert reply.failure is None
    assert reply.output == Answer.model_validate_json(GOOD)
    assert (reply.usage.input_tokens, reply.usage.output_tokens) == (70, 7)


@pytest.mark.parametrize(
    "purpose", ["understand", "answer", "answer_retry", "leave", "leave_retry"]
)
def test_only_models_on_that_machine_may_answer(purpose: str) -> None:
    _, sent = _call(partial(_always, _reply()), purpose)
    # Ollama can pass a request on to its cloud. With this ending it refuses to.
    assert sent[0]["model"].endswith(":local")


def test_text_that_does_not_fit_is_an_error_and_is_never_cut() -> None:
    _, sent = _call(partial(_always, _reply()))
    assert sent[0]["truncate"] is False
    assert sent[0]["shift"] is False
    assert sent[0]["options"]["num_ctx"] >= 16_000  # its own default can be 4,096


def test_the_retry_is_not_the_same_attempt_again() -> None:
    _, first = _call(partial(_always, _reply()))
    _, second = _call(partial(_always, _reply()), "answer_retry")
    assert first[0]["options"]["temperature"] == 0
    assert second[0]["options"]["temperature"] > 0


@pytest.mark.parametrize(
    ("response", "failure"),
    [
        (_reply(GOOD[:20], "length"), "invalid_output"),
        (_reply(""), "invalid_output"),
        (_reply("no JSON"), "invalid_output"),
        (_reply(ending="load"), "invalid_output"),
        (httpx2.Response(400, json={"error": "exceeds the context size"}), "unavailable"),
        (httpx2.Response(404, json={"error": "model not found"}), "unavailable"),
        (httpx2.Response(500, text="out of memory"), "unavailable"),
        (httpx2.Response(200, text="<html>"), "unavailable"),
        (httpx2.Response(200, json={"message": "?"}), "unavailable"),
    ],
)
def test_every_failure_has_a_name(response: httpx2.Response, failure: str) -> None:
    assert _call(partial(_always, response))[0].failure == failure


def test_a_server_that_is_not_there_counts_as_unavailable() -> None:
    def refuse(request: httpx2.Request) -> httpx2.Response:
        raise httpx2.ConnectError(request.content.decode())

    assert _call(refuse)[0].failure == "unavailable"


def test_nothing_private_is_logged(caplog: pytest.LogCaptureFixture) -> None:
    for response in (_reply(), httpx2.Response(400, text="PRIVATE-QUESTION"), _reply("PRIVATE")):
        _call(partial(_always, response))
    records = "".join(str(vars(record)) for record in caplog.records)
    assert "provider_failed" in records
    assert "PRIVATE" not in records
    assert "small_7b" in records  # and the model that answered can be told


def _kinds() -> dict[str, dict[str, Any]]:
    _, sent = _call(partial(_always, _reply()))
    options = sent[0]["format"]["anyOf"]
    return {option["properties"]["kind"]["const"]: option["properties"] for option in options}


def test_each_kind_of_answer_has_its_own_shape() -> None:
    kinds = _kinds()
    assert set(kinds) == {"answer", "not_found", "needs_details", "search_again"}
    for properties in kinds.values():
        assert set(properties) == set(Answer.model_fields)
        assert next(iter(properties)) == "kind"  # decided first, because the rest follows from it
    # A small model fills in every field that it may fill in. Then our own check refuses it.
    assert kinds["answer"]["question_back"] == {"type": "null"}
    assert kinds["answer"]["statements"]["minItems"] == 1
    assert kinds["not_found"]["statements"]["maxItems"] == 0
    assert kinds["search_again"]["search_queries"]["minItems"] == 1


def test_the_stricter_shape_holds_no_company_data_and_our_check_still_decides() -> None:
    assert "PRIVATE" not in json.dumps(_kinds())
    invented = Answer.model_validate_json(answer(("Fifteen days.", ["S9"])))
    assert find_problem(invented, {"S1"}, may_search_again=False) is not None


def test_loading_the_model_ahead_tries_it_out_and_survives_a_missing_server() -> None:
    sent: list[dict[str, Any]] = []

    def server(request: httpx2.Request) -> httpx2.Response:
        sent.append(json.loads(request.content))
        return _reply("", "load") if len(sent) == 1 else httpx2.Response(500)

    async def load() -> None:
        async with httpx2.AsyncClient(transport=httpx2.MockTransport(server)) as http:
            provider = OllamaProvider("http://models.internal:11434", http=http)
            await provider.load("small:7b")
            await provider.load("small:7b")

    run(load())
    _, real = _call(partial(_always, _reply()))
    assert sent[0]["model"] == "small:7b:local"
    # Loaded is not ready: the first word after that can take most of a minute.
    assert sent[0]["messages"]
    assert sent[0]["options"]["num_predict"] == 1
    # With another size of context, Ollama would load the model again for the first question.
    assert sent[0]["options"]["num_ctx"] == real[0]["options"]["num_ctx"]
