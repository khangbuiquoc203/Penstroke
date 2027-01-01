"""Print the commands of the README's quick start, so that CI runs what people read."""

from __future__ import annotations

import sys
from pathlib import Path

README = Path(__file__).parent.parent / "README.md"
ALREADY_DONE = ("git clone ", "cd ")  # CI starts inside the repository


def steps(text: str) -> list[str]:
    """Return the commands of the first block below "Quick start"."""
    section = text.partition("\n## Quick start\n")[2]
    block = section.partition("```bash\n")[2].partition("```")[0]
    return [line for line in block.splitlines() if line and not line.startswith(ALREADY_DONE)]


if __name__ == "__main__":
    found = steps(README.read_text(encoding="utf-8"))
    if not found:
        sys.exit("The README has no commands below 'Quick start'")
    sys.stdout.write("\n".join(found) + "\n")
