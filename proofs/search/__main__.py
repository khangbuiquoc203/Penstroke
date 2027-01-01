"""Compare five ways of searching on the checked questions, with the product's own query."""

from __future__ import annotations

import statistics
import sys
import tempfile
import time
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING
from unittest.mock import patch

from penstroke.core.database import Database as Connections
from penstroke.core.database import run
from penstroke.embedding.download import download
from penstroke.embedding.embed import MODEL, LocalEmbedder
from penstroke.ingestion.publish import publish
from penstroke.ops import samples
from penstroke.tools_server import search
from proofs import questions
from proofs.report import Report, wilson_range
from proofs.search import FIRST, SLOWEST_MS, SMALLEST_GAIN, Score, choose, place_of_right_page
from proofs.search.candidates import GRANITE_SMALL, merged, words_only
from proofs.search.many_processes import ManyProcesses
from proofs.throwaway import new_database, remove_server, start_server
from tests.handbooks import add_company, start_turn

if TYPE_CHECKING:
    from collections.abc import Callable
    from uuid import UUID

    from penstroke.embedding.embed import Model
    from proofs.questions import Question
    from proofs.throwaway import Database

GOOD_ENOUGH = 0.7  # below this, search is fixed before anything is built on it
RESULTS = 10  # five count; the rest show how close a miss was


async def _publish(database: Database, folder: Path, model: Model) -> dict[str, UUID]:
    """Give each handbook to its own company."""
    companies = {}
    for name in samples.read_manifest():
        companies[name] = add_company(database, name)
        async with Connections(database.url("ingestion"), size=1) as connections:
            done = await publish(connections, name, folder / name, ManyProcesses(model))
        print(f"  {model.name}: {name}, {done.passages} passages", flush=True)
    return companies


@dataclass(frozen=True)
class Option:
    """One way of searching. Without `query_for`, the product's own query is used."""

    name: str
    embedder: LocalEmbedder
    query_for: Callable[[str], str] | None = None


async def _ask(
    database: Database, companies: dict[str, UUID], asked: list[Question], option: Option
) -> Score:
    """Ask every question through the product's own function."""
    places, times = {}, []
    async with Connections(database.url("tools_server")) as connections:
        for question in [asked[0], *asked]:  # the first one only warms up
            who = start_turn(database, companies[question.company])
            wanted = search.SearchInput(query=question.ask, limit=RESULTS)
            query = search._SEARCH  # noqa: SLF001
            if option.query_for:
                query = option.query_for(question.ask)
            with patch.object(search, "_SEARCH", query):
                started = time.perf_counter()
                found = await search.search_handbook(connections, who, wanted, option.embedder)
            times.append((time.perf_counter() - started) * 1000)
            pages = [passage.page_path for passage in found.passages]
            places[question.id] = place_of_right_page(question, pages)
    slow = statistics.quantiles(times[1:], n=20)[-1]
    score = Score(option.name, places, round(slow, 1))
    print(
        f"  {option.name}: {len(score.right)} of {len(places)}, slow search {slow:.0f} ms",
        flush=True,
    )
    return score


def _compare(server: str, folder: Path, asked: list[Question]) -> list[Score]:
    """Return the options from simplest to most complex, as the decision record orders them."""
    scores: list[Score] = []
    for model, short in ((MODEL, "bge-small"), (GRANITE_SMALL, "granite-small")):
        with new_database(server) as database:
            companies = run(_publish(database, folder, model))
            embedder = LocalEmbedder(model)
            options = [Option(short, embedder), Option(f"{short} and words", embedder, merged)]
            if model is MODEL:
                options.insert(0, Option("words only", embedder, words_only))
            scores += [run(_ask(database, companies, asked, option)) for option in options]
    return scores


def _describe(score: Score, asked: list[Question]) -> dict[str, object]:
    right, total = len(score.right), len(asked)
    return {
        "right_page_in_first_5": right,
        "share": round(right / total, 3),
        "range_95": [round(end, 3) for end in wilson_range(right, total)],
        "by_handbook": {
            name: f"{len(score.right & ids)} of {len(ids)}"
            for name in samples.read_manifest()
            if (ids := {question.id for question in asked if question.company == name})
        },
        "slow_search_ms": score.slow_ms,
    }


def main() -> int:
    """Return 0 if the winner finds the right page often enough to build on."""
    every = questions.load()
    if unchecked := [question.id for question in every if not question.is_checked]:
        print(f"A person must check these first: {', '.join(unchecked)}")
        return 1
    asked = [question for question in every if question.sources]
    for model in (MODEL, GRANITE_SMALL):
        download(model)
    server = start_server(name := f"penstroke-search-{uuid.uuid4().hex[:8]}")
    try:
        with tempfile.TemporaryDirectory() as folder:
            for sample in samples.read_manifest().values():
                samples.save_verified(sample, Path(folder) / sample.name)
            scores = _compare(server, Path(folder), asked)
    finally:
        remove_server(name)
    winner = choose(scores)
    share = len(winner.right) / len(asked)
    print(f"By the rule: {winner.name}, {share:.0%}")
    report = Report(
        name="search",
        passed=share >= GOOD_ENOUGH,
        conditions={
            "rule": f"at least {SMALLEST_GAIN} more questions than a simpler option",
            "right": f"the right page is among the first {FIRST} passages",
            "slowest_allowed_ms": SLOWEST_MS,
            "slow_search": "95th percentile, one search at a time, with the question's embedding",
            "query": "the question as asked, not rewritten by a model",
        },
        sample_size=len(asked),
        results={
            "winner": winner.name,
            "note": "The same questions chose the winner, so its score may be too good",
            "options": {score.name: _describe(score, asked) for score in scores},
            "place_of_right_page": {
                question.id: {score.name: score.places[question.id] for score in scores}
                for question in asked
            },
        },
    )
    if "--no-save" not in sys.argv[1:]:
        print(f"Saved to {report.save()}")
    return 0 if report.passed else 1


if __name__ == "__main__":
    sys.exit(main())
