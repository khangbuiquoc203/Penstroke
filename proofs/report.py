"""Save the result of a proof, so that others can compare it with their own run."""

from __future__ import annotations

import json
import math
import os
import platform
import subprocess
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

FOLDER = Path(__file__).parent / "reports"
WRITTEN_BY_PROOFS = ("proofs/reports/", "proofs/answers/given/", "proofs/answers/notes/")
_Z_95 = 1.959964  # standard normal value for a two-sided 95% range


def wilson_range(successes: int, total: int) -> tuple[float, float]:
    """Return the 95% range of the true rate (Wilson score interval)."""
    if not 0 <= successes <= total or total == 0:
        message = f"successes must be between 0 and a total above 0, got {successes} of {total}"
        raise ValueError(message)
    rate = successes / total
    z2 = _Z_95**2
    centre = (rate + z2 / (2 * total)) / (1 + z2 / total)
    half = _Z_95 * math.sqrt(rate * (1 - rate) / total + z2 / (4 * total**2)) / (1 + z2 / total)
    return max(0.0, centre - half), min(1.0, centre + half)


@dataclass(frozen=True)
class Report:
    """The result of one proof and the conditions under which it was made."""

    name: str
    passed: bool
    conditions: dict[str, Any]
    sample_size: int
    results: dict[str, Any]

    def save(self, folder: Path = FOLDER) -> Path:
        """Write the report, replacing the previous one, and return its path."""
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / f"{self.name}.json"
        content = asdict(self) | {"made_with": _origin()}
        path.write_text(json.dumps(content, indent=2) + "\n", encoding="utf-8", newline="\n")
        return path


def open_changes() -> str:
    """Return what is not committed, apart from what the proofs themselves write."""
    return _git(
        "status",
        "--porcelain",
        "--",
        ":/",
        *(f":(top,exclude){path}" for path in WRITTEN_BY_PROOFS),
    )


def _origin() -> dict[str, Any]:
    """Describe the code and machine, without naming the computer or its user."""
    return {
        "commit": _git("rev-parse", "HEAD") or "none yet",
        "uncommitted_changes": bool(open_changes()),
        "date": datetime.now(UTC).date().isoformat(),
        "machine": f"{platform.system()} {platform.machine()}, {os.cpu_count()} threads",
        "python": platform.python_version(),
    }


def _git(*args: str) -> str:
    result = subprocess.run(
        ["git", *args], capture_output=True, text=True, check=False, cwd=Path(__file__).parent
    )
    return result.stdout.strip() if result.returncode == 0 else ""
