"""A model that follows a script, for tests and proofs. It can be as hostile as the script is.

No setting can select it.
"""

from __future__ import annotations

import asyncio
import json
from typing import TYPE_CHECKING

from penstroke.model_gateway.gateway import RawReply, Usage

if TYPE_CHECKING:
    from collections.abc import Callable

    from penstroke.model_gateway.gateway import Request

    type Script = Callable[[Request], RawReply | str]


class ScriptedModel:
    """Answers with what the script returns, and remembers what it was sent."""

    def __init__(self, script: Script) -> None:
        self._script = script
        self.requests: list[Request] = []

    async def complete(self, request: Request) -> RawReply:
        """Run the script. Text stands for a complete reply."""
        self.requests.append(request)
        reply = await asyncio.to_thread(self._script, request)  # so that a script may wait
        if isinstance(reply, str):
            return RawReply(reply, "complete", Usage(100, 10))
        return reply


def understanding(*queries: str, intent: str = "question", needs_balance: bool = False) -> str:
    """Return a reply to the first call."""
    return json.dumps(
        {"intent": intent, "search_queries": list(queries), "needs_balance": needs_balance}
    )


def answer(*statements: tuple[str, list[str]], kind: str = "answer", **fields: object) -> str:
    """Return a reply to the second call. Fields that are not given are empty."""
    reply: dict[str, object] = {
        "kind": kind,
        "statements": [{"text": text, "sources": sources} for text, sources in statements],
        "question_back": None,
        "search_queries": [],
        "left_out": False,
    }
    return json.dumps(reply | fields)


def leave_request(**fields: object) -> str:
    """Return a form for a request for leave. Without fields, the person said nothing useful."""
    reply = {
        "asks_for_leave": True,
        "type_words": None,
        "leave_type": None,
        "several_periods": False,
        "starts_on": None,
        "ends_on": None,
    }
    return json.dumps(reply | fields)
