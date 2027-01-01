"""Run one real part of the product as its own process, and let it die at a chosen point.

The part is started by its own `main`. Only three things differ from an installation: the two
models are stand-ins, and it listens on this machine only.
"""

from __future__ import annotations

import importlib
import json
import os
import re
import sys
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

import uvicorn

from penstroke.model_gateway.gateway import STANDARD, RawReply
from penstroke.model_gateway.scripted import answer, leave_request, understanding
from proofs.fake_embedding import FakeEmbedder

if TYPE_CHECKING:
    from collections.abc import Callable

    from penstroke.model_gateway.gateway import Request

DIED = 77  # the exit code that says: it died where it was told to


@dataclass(frozen=True)
class Point:
    """Right after this function has returned. The process ends at once, and cleans up nothing."""

    part: str
    module: str
    function: str
    when: Callable[[tuple[Any, ...], Any], bool] = lambda _, __: True


def _got_one(_: tuple[Any, ...], result: object) -> bool:
    return result is not None


POINTS = {
    "question written, not committed": Point(
        "front_door", "penstroke.front_door.messages", "count_one"
    ),
    "question saved, no reply sent": Point("front_door", "penstroke.front_door.messages", "send"),
    "decision written, not committed": Point(
        "front_door", "penstroke.front_door.decisions", "send_signal"
    ),
    "decision saved, no reply sent": Point(
        "front_door", "penstroke.front_door.decisions", "decide"
    ),
    "question taken": Point("agent_worker", "penstroke.core.queue", "take", _got_one),
    "model has replied": Point("agent_worker", "proofs.kill.part", "reply"),
    "result written, not committed": Point(
        "agent_worker",
        "penstroke.agent_worker.store",
        "_send_progress",
        lambda given, _: given[-1] == "finished",
    ),
    "result saved": Point("agent_worker", "penstroke.agent_worker.store", "save"),
    "proposal written, not committed": Point(
        "tools_server", "penstroke.tools_server.leave", "_store"
    ),
    "proposal saved, no reply sent": Point(
        "tools_server", "penstroke.tools_server.leave", "propose_leave"
    ),
    "approval taken": Point("action_service", "penstroke.action_service.jobs", "take", _got_one),
    "outcome written, not committed": Point(
        "action_service", "penstroke.action_service.act", "_save"
    ),
    "outcome saved": Point("action_service", "penstroke.action_service.act", "act"),
}


async def reply(request: Request) -> str:
    """Stand in for the model. A message with a day in it asks for leave on that day."""
    message = json.loads(request.data.split("\n", 1)[1])["message"]
    day = re.search(r"\d{4}-\d\d-\d\d", message)
    if request.purpose == "understand":
        return understanding(message, intent="leave_request" if day else "question")
    if day:
        return leave_request(
            type_words="vacation", leave_type="annual", starts_on=day[0], ends_on=day[0]
        )
    return answer(("Everyone gets days of vacation.", ["S1"]))


class _Model:
    async def complete(self, request: Request) -> RawReply:
        return RawReply(await reply(request), "complete")


def die_at(point: Point, skip: int) -> None:
    """Make this process end at a point, after passing it `skip` times."""
    module = importlib.import_module(point.module)
    original, passed = getattr(module, point.function), 0

    async def wrapped(*given: Any, **named: Any) -> Any:  # noqa: ANN401
        nonlocal passed
        result = await original(*given, **named)
        if point.when(given, result):
            passed += 1
            if passed > skip:
                os._exit(DIED)
        return result

    setattr(module, point.function, wrapped)


class _ListenHere(uvicorn.Config):
    def __init__(self, *given: Any, **named: Any) -> None:  # noqa: ANN401
        named["host"] = "127.0.0.1"
        super().__init__(*given, **named)


def main(part: str, point: str, skip: str, fault: str) -> int:
    """Prepare the stand-ins, the end and perhaps a fault. Then start the part as always."""
    # All of this comes before the part is imported, so that it finds the changed functions.
    if fault:
        importlib.import_module("proofs.kill.faults").FAULTS[fault].apply()
    if point:
        die_at(POINTS[point], int(skip))
    changed: Any = uvicorn
    changed.Config = _ListenHere
    program: Any = importlib.import_module(f"penstroke.{part}.main")
    if part == "agent_worker":
        program.choose_models = lambda _: (_Model(), STANDARD["standard"])
    if part == "tools_server":
        program.LocalEmbedder = FakeEmbedder
    return int(program.main())


if __name__ == "__main__":
    sys.exit(importlib.import_module("proofs.kill.part").main(*sys.argv[1:]))
