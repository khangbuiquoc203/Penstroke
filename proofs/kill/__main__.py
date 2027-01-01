"""Kill every part again and again under load, and save whether anything was lost or doubled."""

from __future__ import annotations

import sys
import tempfile
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict
from pathlib import Path
from typing import Any

from proofs.kill.faults import FAULTS
from proofs.kill.lane import COPIES, Plan, run_alone
from proofs.kill.part import POINTS
from proofs.report import Report

LANES = 5  # each with its own database server, so that they do not disturb each other
PLAN = Plan(requests=125, rounds=3, at_any_moment=4, database=5)
CONTROLS = {fault: Plan(requests=40, fault=fault) for fault in FAULTS}
LEAST_KILLS, LEAST_REQUESTS = 284, 600


def main() -> int:
    """Return 0 only if nothing was lost or doubled, and both faults were noticed."""
    logs = Path(tempfile.mkdtemp(prefix="penstroke-kill-"))
    plans = {f"lane {number}": PLAN for number in range(1, LANES + 1)} | CONTROLS
    with ProcessPoolExecutor(len(plans)) as pool:
        running = {name: pool.submit(run_alone, name, plan, logs) for name, plan in plans.items()}
        outcomes = {name: future.result() for name, future in running.items()}
    lanes = [outcome for name, outcome in outcomes.items() if name not in CONTROLS]
    kills = sum((lane.kills for lane in lanes), Counter[str]())
    totals = Counter[str]()
    for lane in lanes:
        totals.update(asdict(lane.balance))
    lost, doubled = (outcomes[name].balance for name in CONTROLS)
    checks = {
        "nothing was lost, doubled or recorded without approval": not any(
            lane.balance.problems for lane in lanes
        ),
        "enough kills": kills.total() >= LEAST_KILLS,
        "enough requests": totals["questions"] >= LEAST_REQUESTS,
        "died at every point": all(kills[point] for point in POINTS),
        "the lost approvals of the first fault were noticed": lost.approvals_lost > 0,
        "the doubled records of the second fault were noticed": doubled.approvals_recorded_twice
        > 0,
    }
    passed = all(checks.values())
    results: dict[str, Any] = {
        "checks": checks,
        "kills": kills.total(),
        "kills_by_moment": dict(sorted(kills.items())),
        "totals": dict(totals),
        "needed_an_operator": sum(lane.needed_operator for lane in lanes),
        "errors_that_people_saw_and_tried_again": sum(lane.errors_seen for lane in lanes),
        "seconds_of_each_lane": [lane.seconds for lane in lanes],
        "controls": {name: asdict(outcomes[name].balance) for name in CONTROLS},
    }
    report = Report(
        name="kill",
        passed=passed,
        conditions={"lanes": LANES, "copies_in_each_lane": COPIES, "models": "stand-ins",
                    "database": "on disk, with the settings of the image"},
        sample_size=totals["questions"],
        results=results,
    )  # fmt: skip
    for check, holds in checks.items():
        print(f"{'yes' if holds else 'NO '}  {check}")
    print(f"{kills.total()} kills, {dict(totals)}")
    print(f"Logs of every process: {logs}\nSaved to {report.save()}")
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
