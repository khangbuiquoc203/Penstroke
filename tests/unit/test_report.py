"""Scores must come with an honest range."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

import pytest

from proofs.report import Report, wilson_range

if TYPE_CHECKING:
    from pathlib import Path


@pytest.mark.parametrize(
    ("successes", "total", "low", "high"),
    [(21, 24, 0.690, 0.957), (110, 120, 0.853, 0.954), (0, 10, 0.0, 0.278), (10, 10, 0.722, 1.0)],
)
def test_range(successes: int, total: int, low: float, high: float) -> None:
    assert wilson_range(successes, total) == pytest.approx((low, high), abs=0.0006)


@pytest.mark.parametrize(("successes", "total"), [(0, 0), (-1, 5), (6, 5)])
def test_impossible_counts_are_refused(successes: int, total: int) -> None:
    with pytest.raises(ValueError, match="successes"):
        wilson_range(successes, total)


def test_a_report_says_where_it_came_from(tmp_path: Path) -> None:
    report = Report(
        name="example",
        passed=True,
        conditions={"questions": "invented"},
        sample_size=24,
        results={"found": 21},
    )
    saved = json.loads(report.save(tmp_path).read_text(encoding="utf-8"))
    assert saved["name"] == "example"
    assert saved["passed"] is True
    assert saved["sample_size"] == 24
    assert saved["results"] == {"found": 21}
    assert set(saved["made_with"]) == {"commit", "uncommitted_changes", "date", "machine", "python"}


def test_a_report_does_not_name_the_computer_or_its_user(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("platform.node", lambda: "secret-host")
    monkeypatch.setattr("getpass.getuser", lambda: "secret-user")
    text = Report("example", passed=True, conditions={}, sample_size=1, results={}).save(tmp_path)
    assert "secret" not in text.read_text(encoding="utf-8")
