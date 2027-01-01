"""Measure everything in a turn except the model: how long the system itself keeps people waiting.

Real connections, a real database, the real embedding model and the largest sample handbook. Only
the model is a stand-in that answers at once. Run it with `python -m proofs.answers.speed`.
"""

from __future__ import annotations

import asyncio
import statistics
import sys
import tempfile
import uuid
from pathlib import Path
from typing import TYPE_CHECKING

import psycopg

from penstroke.core.database import Database as Connections
from penstroke.core.database import run
from penstroke.embedding.download import download
from penstroke.embedding.embed import MODEL, LocalEmbedder
from penstroke.ingestion.publish import publish
from penstroke.model_gateway.scripted import ScriptedModel, answer, understanding
from penstroke.ops import samples
from penstroke.test_sign_in.app import Person
from proofs import questions
from proofs.answers.asking import STEPS, Times, ask, browser_of
from proofs.report import Report
from proofs.search.many_processes import ManyProcesses
from proofs.throwaway import new_database, remove_server, start_server
from proofs.whole_system import run_everything
from tests.handbooks import add_company

if TYPE_CHECKING:
    import httpx2

    from proofs.throwaway import Database
    from proofs.whole_system import WholeSystem

COMPANY = "posthog"  # the largest of the three
SLOWEST_SECONDS = 0.5  # 95% of turns must stay below, without the model
TURNS = 60
AT_ONCE = 4


def _script() -> ScriptedModel:
    """Follow the normal path: two calls, and three searches besides the raw question."""
    queries = [question.ask for question in questions.load() if question.company == COMPANY][:3]
    return ScriptedModel(
        lambda request: (
            understanding(*queries)
            if request.purpose == "understand"
            else answer(("A statement.", ["S1"]))
        )
    )


async def _ask(http: httpx2.AsyncClient, question: str) -> Times:
    _, times, page = await ask(http, question)
    if 'data-kind="answer"' not in page:
        msg = "The turn did not end with an answer"
        raise RuntimeError(msg)
    return times


async def _measure(system: WholeSystem, asked: list[str]) -> tuple[list[Times], list[Times]]:
    """Return the times of turns one after another, and of several at once."""
    async with browser_of(system, COMPANY) as http:
        for question in asked[:3]:  # these only warm up
            await _ask(http, question)
        alone = [await _ask(http, asked[n % len(asked)]) for n in range(TURNS)]
        together = []
        for start in range(0, TURNS, AT_ONCE):
            group = [_ask(http, asked[n % len(asked)]) for n in range(start, start + AT_ONCE)]
            together += await asyncio.gather(*group)
    return alone, together


async def _run(database: Database, folder: Path) -> tuple[list[Times], list[Times]]:
    add_company(database, COMPANY)
    with psycopg.connect(database.admin) as admin:
        admin.execute(
            "UPDATE company SET daily_questions = 1000, daily_questions_per_person = 1000"
        )
    async with Connections(database.url("ingestion"), size=1) as connections:
        done = await publish(connections, COMPANY, folder, ManyProcesses(MODEL))
    print(f"  {done.passages} passages", flush=True)
    with psycopg.connect(database.admin, autocommit=True) as admin:
        admin.execute("ANALYZE")  # a running installation does this by itself
    people = [Person(COMPANY, 1, "Ada")]
    asked = [question.ask for question in questions.load() if question.company == COMPANY]
    async with run_everything(database, _script(), people, LocalEmbedder()) as system:
        return await _measure(system, asked)


def _describe(turns: list[Times]) -> dict[str, dict[str, int]]:
    """Return the usual and the slow time at which each step was visible, in milliseconds."""
    described = {}
    for step in STEPS:
        times = [turn[step] * 1000 for turn in turns if step in turn]
        if len(times) > 1:
            slow = statistics.quantiles(times, n=20, method="inclusive")[-1]
            described[step] = {
                "median_ms": round(statistics.median(times)), "slow_ms": round(slow),
                "seen": len(times),
            }  # fmt: skip
    return described


def main() -> int:
    """Return 0 if the system without the model is fast enough."""
    download(MODEL)
    server = start_server(name := f"penstroke-speed-{uuid.uuid4().hex[:8]}")
    try:
        with tempfile.TemporaryDirectory() as folder, new_database(server) as database:
            samples.save_verified(samples.read_manifest()[COMPANY], Path(folder))
            alone, together = run(_run(database, Path(folder)))
    finally:
        remove_server(name)
    results = {"one_at_a_time": _describe(alone), f"{AT_ONCE}_at_once": _describe(together)}
    for way, steps in results.items():
        print(way)
        for step, times in steps.items():
            print(f"  {step:14} {times['median_ms']:5.0f} ms, slow {times['slow_ms']:5.0f} ms")
    slow = results["one_at_a_time"]["shown"]["slow_ms"]
    report = Report(
        name="speed",
        passed=slow <= SLOWEST_SECONDS * 1000,
        conditions={
            "model": "a stand-in that answers at once",
            "handbook": COMPANY,
            "path": "two model calls and four searches",
            "times": "since the question was sent, as a browser sees them",
            "slow": "95th percentile",
            "slowest_allowed_ms": SLOWEST_SECONDS * 1000,
            "place": "all parts in one process, the database in a container without fsync",
        },
        sample_size=TURNS,
        results=results,
    )
    if "--no-save" not in sys.argv[1:]:
        print(f"Saved to {report.save()}")
    return 0 if report.passed else 1


if __name__ == "__main__":
    sys.exit(main())
