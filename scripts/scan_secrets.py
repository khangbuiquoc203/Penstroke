"""Look for secrets in every file that Git tracks or would add."""

from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).parent.parent
IMAGE = (
    "ghcr.io/gitleaks/gitleaks:v8.30.1"
    "@sha256:c00b6bd0aeb3071cbcb79009cb16a60dd9e0a7c60e2be9ab65d25e6bc8abbb7f"
)


def scan(files: list[Path], root: Path) -> subprocess.CompletedProcess[str]:
    """Scan copies of these files. The return code is 0 only if nothing was found."""
    with tempfile.TemporaryDirectory() as folder:
        for file in files:
            copy = Path(folder) / file.relative_to(root)
            copy.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(file, copy)
        return subprocess.run(
            ["docker", "run", "--rm", "--network", "none", "--volume", f"{folder}:/files:ro",
             IMAGE, "dir", "/files", "--no-banner", "--redact", "--verbose"],
            capture_output=True, text=True, encoding="utf-8", check=False,
        )  # fmt: skip


def main() -> int:
    """Scan the repository. Ignored files, such as .env, are left out: they never leave."""
    listed = subprocess.run(
        ["git", "ls-files", "--cached", "--others", "--exclude-standard", "-z"],
        capture_output=True, text=True, encoding="utf-8", check=True, cwd=ROOT,
    )  # fmt: skip
    files = [ROOT / name for name in listed.stdout.split("\0") if name]
    files = [file for file in files if file.is_file()]
    result = scan(files, ROOT)
    print(result.stdout + result.stderr)
    print(f"{len(files)} files scanned")
    return result.returncode


if __name__ == "__main__":
    sys.exit(main())
