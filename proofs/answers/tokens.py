"""Count the tokens that the saved answers needed: python -m proofs.answers.tokens.

It calls no model. Another model cuts text into other tokens, so this is a start for an estimate.
"""

from __future__ import annotations

import json
import statistics
import sys

from proofs.answers.judging import GIVEN
from proofs.report import Report

USUAL = "qwen2.5-7b-instruct"


def _spread(numbers: list[int]) -> dict[str, float]:
    return {
        "mean": round(statistics.mean(numbers)),
        "median": round(statistics.median(numbers)),
        "least": min(numbers),
        "most": max(numbers),
    }


def main() -> int:
    """Save the counts for a question, with all its calls together."""
    given = json.loads((GIVEN / f"{USUAL}.json").read_text(encoding="utf-8"))
    questions = [answer["usage"]["calls"] for answer in given["answers"]]
    results = {
        "input_tokens": _spread([sum(one["input_tokens"] for one in calls) for calls in questions]),
        "output_tokens": _spread(
            [sum(one["output_tokens"] for one in calls) for calls in questions]
        ),
        "calls": _spread([len(calls) for calls in questions]),
    }
    conditions = {"model": given["model"], "prompts": given["prompts"], "source": "given/"}
    report = Report("tokens", passed=True, conditions=conditions, sample_size=len(questions),
                    results=results)  # fmt: skip
    print(f"{json.dumps(results, indent=2)}\nSaved to {report.save()}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
