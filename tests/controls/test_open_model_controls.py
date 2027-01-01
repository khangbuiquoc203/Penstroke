"""Without the protection, a wrong setting would send questions to Ollama's cloud."""

from __future__ import annotations

import json
from unittest.mock import patch

import httpx2
import pytest

from penstroke.core.database import run
from penstroke.model_gateway import ollama
from penstroke.model_gateway.gateway import Gateway, Policy
from penstroke.model_gateway.scripted import answer
from penstroke.model_gateway.shapes import Answer
from tests.contract.test_ollama import ASKED, FACTS

pytestmark = pytest.mark.control


def _ask_for_a_cloud_model() -> str | None:
    """Return the failure. The stand-in tells names apart as Ollama 0.40.26 does."""

    def server(request: httpx2.Request) -> httpx2.Response:
        name = json.loads(request.content)["model"]
        if name.endswith(":local"):
            return httpx2.Response(400, json={"error": "use either :local or :cloud, not both"})
        reply = {"message": {"content": answer(kind="not_found")}, "done_reason": "stop"}
        return httpx2.Response(200, json=reply)

    async def ask() -> str | None:
        async with httpx2.AsyncClient(transport=httpx2.MockTransport(server)) as http:
            provider = ollama.OllamaProvider("http://models.internal:11434", http=http)
            cloud = Policy("gpt-oss:20b-cloud", "gpt-oss:20b-cloud")
            reply = await Gateway(provider, {"standard": cloud}).call(
                "answer", Answer, "standard", FACTS, ASKED, seconds=5.0, tokens_used=0
            )
            return reply.failure

    return run(ask())


def test_without_the_ending_a_cloud_model_reads_the_question() -> None:
    assert _ask_for_a_cloud_model() == "unavailable"
    with patch.object(ollama, "_ONLY_LOCAL", ""):
        assert _ask_for_a_cloud_model() is None
