"""Run every attack that needs no real model, and save what it found."""

from __future__ import annotations

import sys
import tempfile
import uuid
from dataclasses import asdict
from pathlib import Path
from typing import TYPE_CHECKING

from penstroke.core.database import run
from proofs.attack import colleagues, companies, hostile_model, world
from proofs.report import Report
from proofs.throwaway import new_database, remove_server, start_server

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable

    from proofs.attack.world import Outcome, Victim
    from proofs.throwaway import Database

ATTACKS: dict[str, Callable[[Database, list[Victim]], Awaitable[Outcome]]] = {
    "from another company": companies.attack,
    "by a colleague": colleagues.attack,
    "by the model": hostile_model.attack,
}


async def attack_all(database: Database, folder: Path) -> dict[str, Outcome]:
    """Fill a database, and attack it."""
    victims = await world.build(database, folder)
    return {name: await attack(database, victims) for name, attack in ATTACKS.items()}


def main() -> int:
    """Return 0 only if nothing was found."""
    server = start_server(name := f"penstroke-attack-{uuid.uuid4().hex[:8]}")
    try:
        with tempfile.TemporaryDirectory() as folder, new_database(server) as database:
            outcomes = run(attack_all(database, Path(folder)))
    finally:
        remove_server(name)
    for attack, outcome in outcomes.items():
        print(f"{attack}: {outcome.attempts} attempts, {len(outcome.breaches)} breaches")
        for breach in sorted(set(outcome.breaches)):
            print(f"  {breach}")
    passed = not any(outcome.breaches for outcome in outcomes.values())
    report = Report(
        name="attack",
        passed=passed,
        conditions={"companies": len(world.COMPANIES), "people_in_each": world.PEOPLE,
                    "embedding_model": "a stand-in"},
        sample_size=sum(outcome.attempts for outcome in outcomes.values()),
        results={name: asdict(outcome) for name, outcome in outcomes.items()},
    )  # fmt: skip
    print(f"Saved to {report.save()}")
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
