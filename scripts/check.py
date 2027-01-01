"""Run every check that a change must pass, side by side. CI runs the same command."""

from __future__ import annotations

import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from itertools import chain
from pathlib import Path

ROOT = Path(__file__).parent.parent
PYTHON = sys.executable

# Accepted only while no fixed version exists; the check fails again as soon as there is one.
# The reasons are in SECURITY.md.
ACCEPTED_UNTIL_FIXED = ["GHSA-rr9w-vmjp-9cg9"]

CHECKS: dict[str, list[str]] = {
    "format": ["ruff", "format", "--check", "."],
    # Its cache does not notice that an imported file is new, and then hides a wrong order.
    "lint": ["ruff", "check", "--no-cache", "."],
    "types": ["mypy"],
    "tests": [
        *(PYTHON, "-m", "pytest", "-n", "4", "-m", "not control and not real_model"),
        "--ignore=tests/browser",
        "--ignore=tests/installation",
    ],
    "browser": [
        *(PYTHON, "-m", "pytest", "-n", "3", "tests/browser"),
        "--ignore=tests/browser/test_first_visit.py",
    ],
    "controls": [PYTHON, "-m", "pytest", "-n", "2", "-m", "control and not real_model"],
    "protocol": [PYTHON, "-m", "proofs.protocol", "--no-save"],
    "locked versions": ["uv", "lock", "--check"],
    "known vulnerabilities": [
        *("uv", "audit", "--locked"),
        *(f"--ignore-until-fixed={advisory}" for advisory in ACCEPTED_UNTIL_FIXED),
    ],
    "secrets": [PYTHON, "-m", "scripts.scan_secrets"],
}

# This measures time, so nothing else may run beside it.
ALONE: dict[str, list[str]] = {
    "first visit": [PYTHON, "-m", "pytest", "tests/browser/test_first_visit.py"],
}


def _run(name: str) -> tuple[str, bool, float, str]:
    started = time.monotonic()
    result = subprocess.run(
        (CHECKS | ALONE)[name], capture_output=True, text=True, encoding="utf-8", errors="replace",
        check=False, cwd=ROOT,
    )  # fmt: skip
    output = result.stdout + result.stderr
    return name, result.returncode == 0, time.monotonic() - started, output


def main() -> int:
    """Return 0 only if every check passed."""
    failed = []
    with ThreadPoolExecutor(max_workers=len(CHECKS)) as pool:
        for name, passed, seconds, output in chain(pool.map(_run, CHECKS), map(_run, ALONE)):
            print(f"{'pass' if passed else 'FAIL'}  {name} ({seconds:.0f} s)")
            if not passed:
                failed.append(name)
                print(output)
    print(f"Failed: {', '.join(failed)}" if failed else "Everything passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
