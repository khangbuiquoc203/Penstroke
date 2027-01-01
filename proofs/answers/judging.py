"""Count right answers, from what was given and from the notes of whoever read it.

Run it with `python -m proofs.answers.judging`. It calls no model.
"""

from __future__ import annotations

import hashlib
import json
import statistics
import sys
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

from proofs import questions
from proofs.report import Report, wilson_range

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

    from proofs.questions import Question

GIVEN = Path(__file__).parent / "given"
NOTES = Path(__file__).parent / "notes"
ENOUGH_RIGHT = 0.85
ENOUGH_NOT_FOUND = 0.9


class StaleNotesError(Exception):
    """The notes are not about these answers."""


@dataclass(frozen=True)
class Count:
    """How many answers of one model were right."""

    right: int
    answerable: int
    right_not_found: int
    without_answer: int

    @property
    def is_enough(self) -> bool:
        """Whether both goals are met."""
        return (
            self.right >= ENOUGH_RIGHT * self.answerable
            and self.right_not_found >= ENOUGH_NOT_FOUND * self.without_answer
        )


def is_right(question: Question, given: Mapping[str, Any], wrong: Mapping[str, str]) -> bool:
    """Say whether an answer cites a right page and nobody noted a mistake in it."""
    if question.id in wrong:
        return False
    if not question.sources:
        return bool(given["kind"] == "not_found")
    cited = {page for statement in given["given"] for page in statement["pages"]}
    named = [source.page in cited for source in question.sources]
    return given["kind"] == "answer" and (all if question.sources_disagree else any)(named)


def count(
    asked: Sequence[Question], given: Sequence[Mapping[str, Any]], wrong: Mapping[str, str]
) -> Count:
    """Count each kind of question apart."""
    by_question = {entry["question"]: entry for entry in given}
    names = {question.id for question in asked}
    if by_question.keys() != names or not wrong.keys() <= names:
        raise StaleNotesError
    right = {q.id for q in asked if is_right(q, by_question[q.id], wrong)}
    answerable = {q.id for q in asked if q.sources}
    without = names - answerable
    return Count(len(right & answerable), len(answerable), len(right & without), len(without))


def _describe(file: Path, asked: Sequence[Question]) -> tuple[str, dict[str, Any], bool]:
    run = json.loads(file.read_text(encoding="utf-8"))
    notes = tomllib.loads((NOTES / f"{file.stem}.toml").read_text(encoding="utf-8"))
    if notes["about"] != fingerprint(file):
        raise StaleNotesError(file.stem)
    counted = count(asked, run["answers"], notes["wrong"])
    seconds = [entry["seconds"] for entry in run["answers"]]
    described = {
        "right_with_right_source": f"{counted.right} of {counted.answerable}",
        "range_95": [round(end, 3) for end in wilson_range(counted.right, counted.answerable)],
        "right_not_found": f"{counted.right_not_found} of {counted.without_answer}",
        "usual_seconds": round(statistics.median(seconds), 1),
        "slowest_seconds": max(seconds),
        "wrong": notes["wrong"],
        "read_by": notes["read_by"],
        "checked_by_a_person": notes["checked_by"] or "not yet",
    }
    return run["model"], described, counted.is_enough


def fingerprint(file: Path) -> str:
    """Tie notes to the exact answers that were read."""
    text = file.read_text(encoding="utf-8")
    return hashlib.sha256(text.encode()).hexdigest()[:16]


def main() -> int:
    """Return 0 if at least one model meets both goals."""
    asked = [question for question in questions.load() if question.is_checked]
    models, passed = {}, False
    for file in sorted(GIVEN.glob("*.json")):
        model, described, enough = _describe(file, asked)
        models[model] = described
        passed = passed or enough
        print(f"{model}: {described['right_with_right_source']} right,", end=" ")
        print(f"{described['right_not_found']} rightly not found", end=", ")
        print(f"usually {described['usual_seconds']} s{'' if enough else ' (below the goal)'}")
    report = Report(
        name="answers",
        passed=passed,
        conditions={
            "right": "the main fact is given, nothing is wrong, and a right page is cited",
            "goal": f"{ENOUGH_RIGHT:.0%} right, and {ENOUGH_NOT_FOUND:.0%} rightly not found",
            "models": "open models at 4 bits, run by Ollama on one graphics card",
            "asked": "one question at a time, once",
        },
        sample_size=len(asked),
        results=models,
    )
    if "--no-save" not in sys.argv[1:]:
        print(f"Saved to {report.save()}")
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
