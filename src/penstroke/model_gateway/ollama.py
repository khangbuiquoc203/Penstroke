"""Open models on a machine of our own, run by Ollama. No text goes to anyone else."""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING, Any

import httpx2
from pydantic import BaseModel, ValidationError

from penstroke.core.logging import log
from penstroke.model_gateway.gateway import RETRIES, ProviderError, RawReply, Usage
from penstroke.model_gateway.shapes import Answer, schema_of

if TYPE_CHECKING:
    from penstroke.model_gateway.gateway import Request

_ONLY_LOCAL = ":local"  # Ollama then refuses every model that would run in its cloud
_CONTEXT = 16_384  # tokens, in and out together. More needs more graphics memory
_MOST_TOKENS_OUT = 2_000  # a small model can repeat itself without end
_KEEP_LOADED = "1h"  # loading can take longer than a person waits
_SECONDS_TO_LOAD = 180.0


class _Message(BaseModel):
    content: str


class _Reply(BaseModel):
    message: _Message
    done_reason: str = ""
    prompt_eval_count: int = 0
    eval_count: int = 0


class OllamaProvider:
    """Calls one Ollama server. Without https, that server must be in a network of our own."""

    def __init__(self, address: str, *, http: httpx2.AsyncClient | None = None) -> None:
        self._chat = f"{address.rstrip('/')}/api/chat"
        # Settings of the machine, such as a proxy, must not lead the text elsewhere.
        self._http = http or httpx2.AsyncClient(trust_env=False)

    async def complete(self, request: Request) -> RawReply:
        """Send one request. Neither its text nor the server's error text is logged."""
        body = {
            "format": _shape_for(request.shape),
            "messages": [
                {"role": "system", "content": f"{request.instructions}\n\n{request.facts}"},
                {"role": "user", "content": request.data},
            ],
            "options": {
                "num_ctx": _CONTEXT,
                "num_predict": min(request.most_tokens_out, _MOST_TOKENS_OUT),
                # Without chance, the retry would give the same words again.
                "temperature": 0.6 if request.purpose in RETRIES else 0,
            },
        }
        reply = await self._post(request.model, body, request.seconds)
        text, usage = reply.message.content, Usage(reply.prompt_eval_count, reply.eval_count)
        complete = reply.done_reason == "stop" and bool(text)
        return RawReply(text, "complete" if complete else "incomplete", usage)

    async def load(self, model: str) -> None:
        """Bring the model into memory, so that the first person does not wait for it."""
        # One word is asked for, because the first one takes long even when the model is loaded.
        body = {
            "messages": [{"role": "user", "content": "Say yes."}],
            "options": {"num_ctx": _CONTEXT, "num_predict": 1},
        }
        try:
            await self._post(model, body, _SECONDS_TO_LOAD)
        except ProviderError:
            return  # already logged. Questions try again
        log("model_loaded")

    async def _post(self, model: str, body: dict[str, Any], seconds: float) -> _Reply:
        fixed = {
            "model": f"{model}{_ONLY_LOCAL}",
            "stream": False,
            "think": False,
            "truncate": False,  # text that does not fit is an error, and is never cut in silence
            "shift": False,
            "keep_alive": _KEEP_LOADED,
        }
        try:
            async with asyncio.timeout(seconds):
                response = await self._http.post(self._chat, json=fixed | body, timeout=None)
            if response.status_code != httpx2.codes.OK:
                log("provider_failed", level="warning", outcome=f"http_{response.status_code}")
                raise ProviderError(str(response.status_code))
            return _Reply.model_validate_json(response.content)
        except (httpx2.HTTPError, TimeoutError, ValidationError) as error:
            log("provider_failed", level="warning", error=error)
            raise ProviderError(type(error).__name__) from None


def _shape_for(shape: type[BaseModel]) -> dict[str, Any]:
    return _ANSWER if shape is Answer else schema_of(shape)


def _object(**properties: dict[str, Any]) -> dict[str, Any]:
    return {
        "type": "object",
        "properties": properties,
        "required": list(properties),
        "additionalProperties": False,
    }


def _list_of(item: dict[str, Any], least: int, most: int) -> dict[str, Any]:
    return {"type": "array", "items": item, "minItems": least, "maxItems": most}


_TEXT = {"type": "string", "minLength": 1}
_LABEL = {"type": "string", "pattern": "^S[0-9]{1,2}$"}
_STATEMENT = _object(text=_TEXT, sources=_list_of(_LABEL, 1, 5))
_NONE = {"type": "null"}


def _answer(name: str, **own: dict[str, Any]) -> dict[str, Any]:
    fields: dict[str, dict[str, Any]] = {
        "kind": {"const": name},
        "statements": _list_of(_STATEMENT, 0, 0),
        "question_back": _NONE,
        "search_queries": _list_of(_TEXT, 0, 0),
        "left_out": {"type": "boolean"},
    }
    return _object(**(fields | own))


# The same shape as `Answer`, but each kind can fill in only the fields that belong to it.
# Small models fill in every field that they are offered. `checks.py` still decides afterwards.
_ANSWER = {
    "anyOf": [
        _answer("answer", statements=_list_of(_STATEMENT, 1, 10)),
        _answer("not_found"),
        _answer("needs_details", question_back=_TEXT),
        _answer("search_again", search_queries=_list_of(_TEXT, 1, 3)),
    ]
}
