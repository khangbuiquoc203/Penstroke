"""The gates before a release must close when they should."""

from __future__ import annotations

from typing import Any

import pytest
from scripts.prove_release import Result, changed_product, problems, refuse_open_changes

from scripts.scan_images import blocking, read

pytestmark = pytest.mark.control


def _match(severity: str, state: str) -> dict[str, Any]:
    return {
        "vulnerability": {
            "id": "CVE-0000-1",
            "severity": severity,
            "fix": {"state": state, "versions": ["2.0"] if state == "fixed" else []},
        },
        "artifact": {"name": "sample", "version": "1.0", "type": "deb"},
    }


def _found(*matches: dict[str, Any]) -> list[str]:
    return [finding.id for finding in blocking(read({"matches": list(matches)}))]


@pytest.mark.parametrize("severity", ["Critical", "High"])
def test_the_scan_refuses_a_serious_problem_that_has_a_fix(severity: str) -> None:
    assert _found(_match("Low", "fixed"), _match(severity, "fixed")) == ["CVE-0000-1"]


@pytest.mark.parametrize(
    ("severity", "state"),
    [("Critical", "wont-fix"), ("High", "not-fixed"), ("Medium", "fixed")],
)
def test_the_scan_lets_through_what_nobody_can_fix_or_is_not_serious(
    severity: str, state: str
) -> None:
    assert _found(_match(severity, state)) == []


def test_a_proof_that_did_not_pass_needs_a_reason() -> None:
    passed = Result("kill", "a command", "passed", None, None, 1.0)
    silent = Result("answers", "a command", "not_run", None, None, 0.0)
    explained = Result("answers", "a command", "not_run", "it costs money", None, 0.0)
    assert problems([passed, explained]) == []
    assert problems([passed, silent]) == ["answers: not_run without a reason"]


def test_a_proof_refuses_open_changes() -> None:
    refuse_open_changes("")
    with pytest.raises(SystemExit, match="commit"):
        refuse_open_changes(" M src/penstroke/core/queue.py\n")


def test_a_release_may_differ_from_what_was_proven_only_in_results_and_documents() -> None:
    allowed = ["docs/release-review.md", "README.md", "CHANGELOG.md", "proofs/reports/kill.json"]
    assert changed_product(allowed) == []
    others = ["src/penstroke/core/queue.py", "Dockerfile", "proofs/kill/__main__.py", "uv.lock"]
    assert changed_product([*allowed, *others]) == others
