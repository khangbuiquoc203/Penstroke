"""The attacks from `proofs/attack/`, so that every change runs them."""

from __future__ import annotations

from typing import TYPE_CHECKING

from penstroke.core.database import run
from proofs.attack.__main__ import attack_all

if TYPE_CHECKING:
    from pathlib import Path

    from proofs.throwaway import Database


def test_no_attack_finds_anything(database: Database, tmp_path: Path) -> None:
    outcomes = run(attack_all(database, tmp_path))
    assert {name: outcome.breaches for name, outcome in outcomes.items()} == {
        name: [] for name in outcomes
    }
    # An attack that sees nothing at all would prove nothing.
    assert outcomes["from another company"].attempts >= 600
    assert outcomes["from another company"].rows_seen >= 1500
    assert outcomes["by a colleague"].attempts >= 30
    assert outcomes["by the model"].attempts >= 420
