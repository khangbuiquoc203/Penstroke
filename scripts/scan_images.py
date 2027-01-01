"""Look for known security problems in every image of an installation.

Run it with `python -m scripts.scan_images`, after `docker compose build`. It fails if a critical
or high problem in our own images has a fix that we did not take. The others are listed in
SECURITY.md. The database comes ready-made and pinned, so only its publisher can rebuild it; what
waits for that is listed apart.
"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from proofs.report import Report

# By digest: the scanner itself must not change unnoticed. It gets a copy of the image as a file,
# never the connection to Docker, which would let it control this machine.
SCANNER = "anchore/grype@sha256:4a04a5aa499cf7b31034a7a64adc098d642ab35b76535db878503dfacf8e9a77"
_KNOWN_PROBLEMS = "penstroke-scanner"  # a volume, so that the list is downloaded once a day
_SERIOUS = ("Critical", "High")
_AT_ONCE = 3


@dataclass(frozen=True, order=True)
class Finding:
    """One known problem in one package."""

    id: str
    package: str
    version: str
    severity: str
    kind: str
    fix: str | None

    @property
    def is_serious(self) -> bool:
        """Say whether it is critical or high."""
        return self.severity in _SERIOUS


def read(scan: dict[str, Any]) -> list[Finding]:
    """Return each problem once, although a scan can name it for several reasons."""
    found = set()
    for match in scan["matches"]:
        problem, package = match["vulnerability"], match["artifact"]
        fixed = problem["fix"]["state"] == "fixed"
        found.add(
            Finding(
                problem["id"],
                package["name"],
                package["version"],
                problem["severity"],
                package["type"],
                ", ".join(problem["fix"]["versions"]) or "yes" if fixed else None,
            )
        )
    return sorted(found)


def blocking(findings: list[Finding]) -> list[Finding]:
    """Return the serious problems that an update would remove."""
    return [finding for finding in findings if finding.is_serious and finding.fix]


def _docker(*arguments: str) -> str:
    done = subprocess.run(
        ["docker", *arguments], capture_output=True, text=True, encoding="utf-8", check=False
    )
    if done.returncode:
        raise SystemExit(done.stderr)
    return done.stdout


def _images() -> list[str]:
    """Return what compose.yaml starts, our own parts and the database."""
    return sorted(
        set(_docker("compose", "--env-file", ".env.example", "config", "--images").split())
    )


def _scan(image: str) -> list[Finding]:
    with tempfile.TemporaryDirectory() as folder:
        _docker("image", "save", image, "--output", str(Path(folder) / "image.tar"))
        arguments = ["--volume", f"{folder}:/scan:ro", "--volume", f"{_KNOWN_PROBLEMS}:/known"]
        arguments += ["--env", "GRYPE_DB_CACHE_DIR=/known", "--env", "GRYPE_DB_AUTO_UPDATE=false"]
        output = _docker("run", "--rm", *arguments, SCANNER, "/scan/image.tar", "-o", "json", "-q")
    return read(json.loads(output))


def main() -> int:
    """Scan, save the result, and return 1 if something could have been fixed."""
    update = ["--volume", f"{_KNOWN_PROBLEMS}:/known", "--env", "GRYPE_DB_CACHE_DIR=/known"]
    _docker("run", "--rm", *update, SCANNER, "db", "update")
    images = _images()
    with ThreadPoolExecutor(_AT_ONCE) as pool:
        found = dict(zip(images, pool.map(_scan, images), strict=True))
    avoidable = {image: blocking(findings) for image, findings in found.items()}
    ours = [image for image in images if image.startswith("penstroke-")]
    serious: dict[Finding, list[str]] = {}
    for image, findings in found.items():
        for finding in filter(lambda one: one.is_serious, findings):
            serious.setdefault(finding, []).append(image.partition("@")[0])
    report = Report(
        name="images",
        passed=bool(ours) and not any(avoidable[image] for image in ours),
        conditions={
            "scanner": SCANNER,
            "goal": "no critical or high problem in our images for which a fix exists",
        },
        sample_size=len(images),
        results={
            "found": {
                image: dict(Counter(finding.severity for finding in findings).most_common())
                for image, findings in found.items()
            },
            "waiting_for_the_publisher": sorted(
                {one.id for image in images if image not in ours for one in avoidable[image]}
            ),
            "critical_and_high": [
                {"id": one.id, "package": f"{one.package} {one.version}", "severity": one.severity,
                 "kind": one.kind, "fix": one.fix, "images": names}
                for one, names in sorted(serious.items())
            ],
        },
    )  # fmt: skip
    for image, findings in found.items():
        counted = sum(finding.is_serious for finding in findings)
        print(f"{image.partition('@')[0]}: {len(findings)} found, {counted} critical or high")
        for one in avoidable[image]:
            what = "TAKE THE FIX" if image in ours else "waits for its publisher"
            print(f"  {what}: {one.id} in {one.package} {one.version}, fixed in {one.fix}")
    print(f"Saved to {report.save()}")
    return 0 if report.passed else 1


if __name__ == "__main__":
    sys.exit(main())
