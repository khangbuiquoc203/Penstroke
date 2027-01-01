"""Ask the checked questions through the whole system, with real models.

Run it with `python -m proofs.answers MODEL ...`, where each model is one that Ollama has.
"""

from __future__ import annotations

import json
import statistics
import sys
import tempfile
import uuid
from pathlib import Path
from typing import TYPE_CHECKING, Any

import psycopg
from psycopg.rows import dict_row

from penstroke.core.database import Database as Connections
from penstroke.core.database import run
from penstroke.embedding.download import download
from penstroke.embedding.embed import MODEL, LocalEmbedder
from penstroke.ingestion.publish import publish
from penstroke.model_gateway.gateway import Policy
from penstroke.model_gateway.ollama import OllamaProvider
from penstroke.model_gateway.prompts import VERSION
from penstroke.ops import samples
from penstroke.test_sign_in.app import Person
from proofs import questions
from proofs.answers.asking import ask, browser_of
from proofs.search.many_processes import ManyProcesses
from proofs.throwaway import new_database, remove_server, start_server
from proofs.whole_system import run_everything
from tests.handbooks import add_company

if TYPE_CHECKING:
    from proofs.questions import Question
    from proofs.throwaway import Database

ANSWERS = Path(__file__).parent / "given"
_OLLAMA = "http://localhost:11434"


async def _publish(database: Database, folder: Path) -> None:
    for name in samples.read_manifest():
        add_company(database, name)
        async with Connections(database.url("ingestion"), size=1) as connections:
            await publish(connections, name, folder / name, ManyProcesses(MODEL))
    with psycopg.connect(database.admin, autocommit=True) as admin:
        admin.execute(
            "UPDATE company SET daily_questions = 1000, daily_questions_per_person = 1000"
        )
        admin.execute("ANALYZE")  # a running installation does this by itself


def _read(database: Database, turn_id: str) -> dict[str, Any]:
    """Return what was stored. The walls do not apply to this account."""
    with psycopg.connect(database.admin, row_factory=dict_row) as admin:
        found = admin.execute(
            "SELECT kind, content, model_usage FROM turn_result WHERE turn_id = %s", [turn_id]
        )
        (row,) = found.fetchall()
    return row


def _describe(question: Question, stored: dict[str, Any], seconds: float) -> dict[str, Any]:
    content = stored["content"]
    pages = {passage["label"]: passage["page_path"] for passage in content.get("passages", [])}
    return {
        "question": question.id,
        "asked": question.ask,
        "expected": question.answer,
        "kind": stored["kind"],
        "given": [
            {"text": statement["text"], "pages": [pages[label] for label in statement["sources"]]}
            for statement in content.get("statements", [])
        ],
        "question_back": content.get("question_back"),
        "seconds": round(seconds, 1),
        "usage": stored["model_usage"],
    }


async def _ask_all(database: Database, model: str, asked: list[Question]) -> list[dict[str, Any]]:
    provider = OllamaProvider(_OLLAMA)
    await provider.load(model)
    people = [Person(name, 1, "Ada") for name in samples.read_manifest()]
    given = []
    async with run_everything(
        database, provider, people, LocalEmbedder(), Policy(model, model)
    ) as system:
        for question in asked:
            async with browser_of(system, question.company) as http:
                turn_id, times, _ = await ask(http, question.ask)
            given.append(_describe(question, _read(database, turn_id), times["shown"]))
            _save(model, given)
            print(f"  {question.id}: {given[-1]['kind']}, {times['shown']:.1f} s", flush=True)
    return given


def _save(model: str, given: list[dict[str, Any]]) -> None:
    """Write after each question, so that a stopped run is not lost."""
    ANSWERS.mkdir(exist_ok=True)
    content = {"model": model, "prompts": VERSION, "answers": given}
    text = json.dumps(content, indent=2, ensure_ascii=False) + "\n"
    file = ANSWERS / f"{model.replace(':', '-')}.json"
    file.write_text(text, encoding="utf-8", newline="\n")


def main() -> int:
    """Save every answer. How good they are is judged afterwards."""
    asked = [question for question in questions.load() if question.is_checked]
    download(MODEL)
    server = start_server(name := f"penstroke-answers-{uuid.uuid4().hex[:8]}")
    try:
        with tempfile.TemporaryDirectory() as folder, new_database(server) as database:
            for sample in samples.read_manifest().values():
                samples.save_verified(sample, Path(folder) / sample.name)
            run(_publish(database, Path(folder)))
            for model in sys.argv[1:]:
                print(model, flush=True)
                given = run(_ask_all(database, model, asked))
                times = [entry["seconds"] for entry in given]
                print(f"  usual {statistics.median(times):.1f} s, slowest {max(times):.1f} s")
    finally:
        remove_server(name)
    return 0


if __name__ == "__main__":
    sys.exit(main())
