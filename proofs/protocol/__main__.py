"""Run the exhaustive check, then each removal, and save the report.

With --no-save, only print the result.
"""

from __future__ import annotations

import sys
from typing import Any

from proofs.protocol.model import ALL, Limits, Protection, Violation, check
from proofs.report import Report

P = Protection
LIMITS = Limits(crashes=3, attempts=4)

# What is removed, and what must then go wrong (None: a backup protection still holds).
REMOVALS: list[tuple[set[Protection], Violation | None]] = [
    ({P.UNIQUE_ACTION}, None),
    ({P.ACTION_LEASE}, None),
    ({P.ACT_AND_FINISH_TOGETHER}, None),
    ({P.ACTION_LEASE, P.ACT_AND_FINISH_TOGETHER}, None),
    ({P.UNIQUE_RESULT}, None),
    ({P.RESULT_LEASE}, None),
    ({P.UNIQUE_ACTION, P.ACTION_LEASE}, Violation.TWO_ACTIONS),
    ({P.UNIQUE_ACTION, P.ACT_AND_FINISH_TOGETHER}, Violation.TWO_ACTIONS),
    ({P.UNIQUE_RESULT, P.RESULT_LEASE}, Violation.TWO_RESULTS),
    ({P.DECISION_CHECK}, Violation.ACTION_WITHOUT_APPROVAL),
    ({P.DECIDE_AND_QUEUE_TOGETHER}, Violation.APPROVED_BUT_NOT_DONE),
    ({P.FIXED_PROPOSAL}, Violation.APPROVED_BUT_NOT_DONE),
    ({P.JOB_NEEDS_DECISION}, Violation.APPROVED_BUT_NOT_DONE),
]


def main() -> int:
    """Return 0 if the protocol holds and every removal gives the expected result."""
    whole = check(ALL, LIMITS)
    passed = whole.violation is None
    print(f"All protections: {whole.states} states, {_describe(whole.violation)}")
    removals: list[dict[str, Any]] = []
    for removed, expected in REMOVALS:
        result = check(ALL - removed, LIMITS)
        as_expected = result.violation is expected
        passed = passed and as_expected
        names = sorted(protection.name for protection in removed)
        print(
            f"Without {' + '.join(names)}: {_describe(result.violation)}, {len(result.steps)} steps"
        )
        removals.append(
            {
                "removed": names,
                "result": _describe(result.violation),
                "as_expected": as_expected,
                "states_visited": result.states,
                "steps": list(result.steps),
            }
        )
    report = Report(
        name="protocol",
        passed=passed,
        conditions={
            "kind": "a model of the protocol, not the product",
            "proposals": 1,
            "copies_of_each_worker": 2,
            "crashes": LIMITS.crashes,
            "attempts_per_job": LIMITS.attempts,
            "retries_by_an_operator": LIMITS.retries,
        },
        sample_size=whole.states,
        results={"violations": _describe(whole.violation), "removals": removals},
    )
    print("PASSED" if passed else "FAILED")
    if "--no-save" not in sys.argv[1:]:
        print(f"Saved to {report.save()}")
    return 0 if passed else 1


def _describe(violation: Violation | None) -> str:
    return violation.value if violation else "no violation"


if __name__ == "__main__":
    sys.exit(main())
