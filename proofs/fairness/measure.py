"""Measure how long the questions of one company wait while another floods the queue."""

from __future__ import annotations

import asyncio
import tempfile
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING

import psycopg

from penstroke.agent_worker.tools_client import Tools
from penstroke.agent_worker.worker import Worker
from penstroke.core import queue
from penstroke.core.database import Database as Connections
from penstroke.core.database import run
from penstroke.model_gateway.gateway import Gateway, RawReply
from penstroke.model_gateway.scripted import answer, understanding
from proofs.serving import run_tools_server, verifier
from proofs.throwaway import new_database
from tests.asking import ask
from tests.handbooks import add_company, publish_folder, write

if TYPE_CHECKING:
    from uuid import UUID

    from penstroke.model_gateway.gateway import Request
    from proofs.throwaway import Database

FLOOD, ASKED = 300, 20
AT_ONCE = 8  # questions, as in production
MODEL_SECONDS = 0.4  # for each of the two calls of a question
_BETWEEN = 0.5  # seconds between two questions of the other company
_QUESTION = "How much vacation do we get?"
RULE = "ORDER BY coalesce(running, 0), queued_at, turn_id"
OLDEST_FIRST = "ORDER BY queued_at, turn_id"


class _SlowModel:
    """Takes its time, as a real one does."""

    async def complete(self, request: Request) -> RawReply:
        await asyncio.sleep(MODEL_SECONDS)
        if request.purpose == "understand":
            return RawReply(understanding("vacation"), "complete")
        return RawReply(answer(("Everyone gets 15 days.", ["S1"])), "complete")


class _Watched(Worker):
    """Remembers when it started to work on each question."""

    def __init__(self, *parts: object) -> None:
        super().__init__(*parts)  # type: ignore[arg-type]
        self.started: dict[UUID, datetime] = {}

    async def _work_on(self, job: queue.Job) -> None:
        self.started.setdefault(job.turn_id, datetime.now().astimezone())
        await super()._work_on(job)


async def measure(database: Database, folder: Path) -> list[float]:
    """Return how many seconds each question of the other company waited for a worker."""
    busy, other = add_company(database, "busy"), add_company(database, "other")
    for company in ("busy", "other"):
        pages = write(folder / company, vacation="Everyone gets 15 days of vacation.")
        await publish_folder(database, company, pages)
    for _ in range(FLOOD):
        ask(database, busy, _QUESTION)
    url = database.url("agent_worker")
    async with (
        run_tools_server(database.url("tools_server")) as tools,
        Connections(url, size=AT_ONCE) as connections,
    ):
        worker = _Watched(
            connections, verifier, Gateway(_SlowModel()), Tools(f"{tools.address}/mcp")
        )
        working = asyncio.create_task(worker.run(url, at_once=AT_ONCE))
        asked: dict[UUID, datetime] = {}
        await asyncio.sleep(2)  # until every place is taken
        for _ in range(ASKED):
            now = datetime.now().astimezone()
            turn = await asyncio.to_thread(ask, database, other, _QUESTION)
            asked[turn.who.turn_id] = now
            await asyncio.sleep(_BETWEEN)
        while not asked.keys() <= worker.started.keys():  # noqa: ASYNC110
            await asyncio.sleep(0.1)
        still_waiting = _count(database, busy)
        working.cancel()
        await asyncio.wait([working])
    if still_waiting == 0 and OLDEST_FIRST not in queue._TAKE:  # noqa: SLF001
        msg = "The flood was over before the other company had asked. This measured nothing."
        raise RuntimeError(msg)
    return [(worker.started[turn] - since).total_seconds() for turn, since in asked.items()]


def _count(database: Database, company_id: UUID) -> int:
    with psycopg.connect(database.admin) as admin:
        query = "SELECT count(*) FROM turn_queue WHERE company_id = %s"
        row = admin.execute(query, [company_id]).fetchone()
    return int(row[0]) if row else 0


def run_alone(server: str, *, fair: bool) -> list[float]:
    """Measure in a process and a database of its own."""
    if not fair:
        if RULE not in queue._TAKE:  # noqa: SLF001
            msg = "The queue has changed. The control would measure the same thing twice."
            raise RuntimeError(msg)
        queue._TAKE = queue._TAKE.replace(RULE, OLDEST_FIRST)  # noqa: SLF001
    with tempfile.TemporaryDirectory() as folder, new_database(server) as database:
        return run(measure(database, Path(folder)))
