"""Let a real model read requests for leave, on one fixed day.

Run it with `python -m proofs.leave MODEL ...`, where each model is one that Ollama has. The tools
server, the database, the handbook and every check are the real ones. Only the date is set by hand,
because "tomorrow" must mean the same in every run.
"""

from __future__ import annotations

import sys
import tempfile
import uuid
from pathlib import Path
from statistics import median
from time import monotonic
from typing import TYPE_CHECKING, Any

from penstroke.agent_worker.store import Question
from penstroke.agent_worker.tools_client import Tools
from penstroke.agent_worker.turn import run_turn
from penstroke.core.database import Database as Connections
from penstroke.core.database import run
from penstroke.core.identity import company_id_for
from penstroke.embedding.download import download
from penstroke.embedding.embed import MODEL, LocalEmbedder
from penstroke.ingestion.publish import publish
from penstroke.model_gateway.gateway import Gateway, Policy
from penstroke.model_gateway.ollama import OllamaProvider
from penstroke.model_gateway.prompts import VERSION
from penstroke.ops import samples
from penstroke.ops.company import add_company
from proofs.leave import REQUESTS, find_mistake, load
from proofs.report import Report, wilson_range
from proofs.search.many_processes import ManyProcesses
from proofs.serving import issuer, run_tools_server
from proofs.throwaway import new_database, remove_server, start_server
from tests.handbooks import start_turn

if TYPE_CHECKING:
    from datetime import date

    from proofs.leave import Request
    from proofs.throwaway import Database

_COMPANY = "clef"
_COMPANY_FILE = Path(__file__).parents[2] / "samples" / "companies" / f"{_COMPANY}.toml"
_LEAVE_TYPES = {"annual": "Vacation", "sick": "Sick leave"}  # as in that file
_OLLAMA = "http://localhost:11434"


async def _prepare(database: Database, folder: Path) -> None:
    async with Connections(database.url("operator"), size=1) as operator:
        await add_company(operator, _COMPANY_FILE)
    async with Connections(database.url("ingestion"), size=1) as ingestion:
        await publish(ingestion, _COMPANY, folder, ManyProcesses(MODEL))


async def _ask_all(
    database: Database, model: str, today: date, requests: list[Request]
) -> list[dict[str, Any]]:
    provider = OllamaProvider(_OLLAMA)
    await provider.load(model)
    gateway = Gateway(provider, {"standard": Policy(model, model)})
    results = []
    async with run_tools_server(database.url("tools_server"), LocalEmbedder()) as server:
        # Each request comes from someone else, so that no daily limit is reached.
        for person_no, request in enumerate(requests, 1):
            who = start_turn(database, company_id_for(_COMPANY), person_no)
            question = Question(request.ask, [], today, _LEAVE_TYPES, "standard")
            started = monotonic()
            async with Tools(f"{server.address}/mcp").connect(issuer.issue(who)) as tools:
                ending = await run_turn(question, tools, gateway, _show_nothing)
            content = {name: ending.content.get(name) for name in ("leave", "question_back")}
            mistake = find_mistake(request, ending.kind, ending.content)
            results.append(
                {
                    "request": request.id,
                    "asked": request.ask,
                    "kind": ending.kind,
                    **{name: value for name, value in content.items() if value},
                    "mistake": mistake,
                    "retried": any(c["purpose"].endswith("_retry") for c in ending.usage["calls"]),
                    "seconds": round(monotonic() - started, 1),
                }
            )
            calls = " > ".join(call["purpose"] for call in ending.usage["calls"])
            print(
                f"  {request.id}: {mistake or 'right'} ({ending.kind}, {calls}, {content})",
                flush=True,
            )
    return results


async def _show_nothing(_: str) -> None:
    pass


def _summary(results: list[dict[str, Any]]) -> dict[str, Any]:
    right = sum(result["mistake"] is None for result in results)
    low, high = wilson_range(right, len(results))
    return {
        "right": f"{right} of {len(results)}",
        "range_95": [round(low, 3), round(high, 3)],
        "usual_seconds": median(result["seconds"] for result in results),
        "slowest_seconds": max(result["seconds"] for result in results),
        "requests": results,
    }


def main() -> int:
    """Save what each model did. Nothing is saved while a person has not checked every request."""
    files = [Path(argument) for argument in sys.argv[1:] if argument.endswith(".toml")]
    models = [argument for argument in sys.argv[1:] if not argument.endswith(".toml")]
    today, requests = load(files[0] if files else REQUESTS)
    final = not files and all(request.is_checked for request in requests)
    download(MODEL)
    server = start_server(name := f"penstroke-leave-{uuid.uuid4().hex[:8]}")
    found = {}
    try:
        with tempfile.TemporaryDirectory() as folder, new_database(server) as database:
            sample = samples.read_manifest()[_COMPANY]
            samples.save_verified(sample, Path(folder))
            run(_prepare(database, Path(folder)))
            for model in models:
                print(model, flush=True)
                found[model] = _summary(run(_ask_all(database, model, today, requests)))
                print(f"  {found[model]['right']} right")
    finally:
        remove_server(name)
    if not final:
        print("Not saved: these requests are for trying, or nobody has checked them yet")
        return 0
    report = Report(
        name="leave",
        passed=True,  # a measurement without a goal of its own
        conditions={"today": str(today), "prompts": VERSION, "asked": "once"},
        sample_size=len(requests),
        results=found,
    )
    print(f"Saved to {report.save()}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
