"""Ask a question and let a real worker answer it, with a real tools server and a scripted model."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any
from uuid import UUID, uuid4

import psycopg

from penstroke.agent_worker.tools_client import Tools
from penstroke.agent_worker.worker import Worker
from penstroke.core.credential import TurnIdentity
from penstroke.core.database import Database as Connections
from penstroke.core.database import run
from penstroke.model_gateway.gateway import Gateway
from penstroke.model_gateway.scripted import ScriptedModel, understanding
from proofs.serving import issuer, run_tools_server, verifier
from tests.sample_data import add

if TYPE_CHECKING:
    from collections.abc import Callable

    from penstroke.model_gateway.gateway import Provider, RawReply, Request
    from proofs.throwaway import Database


@dataclass
class Turn:
    """A question that waits in the queue."""

    who: TurnIdentity
    conversation_id: UUID


@dataclass(frozen=True)
class Result:
    """What was stored for a turn."""

    kind: str
    content: dict[str, Any]
    usage: dict[str, Any] = field(default_factory=dict)


def ask(  # noqa: PLR0913 (each one is a column)
    database: Database,
    company_id: UUID,
    message: str,
    *,
    person_no: int = 1,
    conversation_id: UUID | None = None,
    credential: str | None = None,
) -> Turn:
    """Save a question and queue it, as the front door does."""
    who = TurnIdentity(company_id, person_no, uuid4())
    conversation = conversation_id or uuid4()
    rows: dict[str, Any] = {
        "company_id": company_id, "person_no": person_no, "conversation_id": conversation,
    }  # fmt: skip
    with psycopg.connect(database.admin) as admin:
        if conversation_id is None:
            add(admin, "conversation", **rows)
        rows["message_id"] = uuid4()
        add(admin, "message", **rows, body=message)
        add(admin, "turn", **rows, turn_id=who.turn_id)
        add(admin, "turn_queue", company_id=company_id, turn_id=who.turn_id,
            credential=credential or issuer.issue(who))  # fmt: skip
    return Turn(who, conversation)


def work(database: Database, provider: Provider, *, times: int = 1) -> None:
    """Let a worker take this many jobs, one after another."""

    async def go() -> None:
        async with (
            run_tools_server(database.url("tools_server")) as server,
            Connections(database.url("agent_worker")) as connections,
        ):
            tools = Tools(f"{server.address}/mcp")
            worker = Worker(connections, verifier, Gateway(provider), tools)
            for _ in range(times):
                assert await worker.run_next()

    run(go())


def work_without_tools(database: Database, provider: Provider, *, times: int = 1) -> None:
    """Do the same while the tools server is down."""

    async def go() -> None:
        async with Connections(database.url("agent_worker")) as connections:
            tools = Tools("http://127.0.0.1:9/mcp")
            worker = Worker(connections, verifier, Gateway(provider), tools)
            for _ in range(times):
                assert await worker.run_next()

    run(go())


def end_waiting(database: Database) -> None:
    """Let the time pass until every job can be taken again."""
    with psycopg.connect(database.admin) as admin:
        admin.execute("UPDATE turn_queue SET leased_until = now()")


def read_result(database: Database, turn: Turn) -> Result | None:
    """Return what was stored, looking behind the walls."""
    with psycopg.connect(database.admin) as admin:
        row = admin.execute(
            "SELECT kind, content, model_usage FROM turn_result WHERE turn_id = %s",
            [turn.who.turn_id],
        ).fetchone()
    return Result(*row) if row else None


def count_waiting(database: Database) -> int:
    """Return how many jobs are in the queue."""
    with psycopg.connect(database.admin) as admin:
        row = admin.execute("SELECT count(*) FROM turn_queue").fetchone()
    assert row is not None
    return int(row[0])


def model(
    *answers: RawReply | str | Callable[[Request], RawReply | str],
    understood: RawReply | str | None = None,
    intent: str = "question",
) -> ScriptedModel:
    """Return a model that understands, and then gives these answers in turn."""
    waiting = list(answers)

    def script(request: Request) -> RawReply | str:
        if request.purpose == "understand":
            return understood or understanding(intent=intent)
        reply = waiting.pop(0)
        return reply(request) if callable(reply) else reply

    return ScriptedModel(script)
