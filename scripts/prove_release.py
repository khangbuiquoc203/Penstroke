"""Run every free proof on one commit, and save what came out.

`python -m scripts.prove_release 0.1.0-alpha.1` needs Docker, Chrome, Playwright's Firefox and
WebKit, the built images and Ollama with the usual open model. It takes about half an hour. Proofs
that measure time or start many processes run alone; the others run side by side.

`python -m scripts.prove_release 0.1.0-alpha.1 --check-tag` says whether the current commit still
is what was proven.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass
from pathlib import Path
from time import monotonic
from typing import Literal

from proofs.report import FOLDER, WRITTEN_BY_PROOFS, open_changes

ROOT = Path(__file__).parent.parent
USUAL_MODEL = "qwen2.5:7b-instruct"  # as in penstroke.agent_worker.main
_MAY_CHANGE = (*WRITTEN_BY_PROOFS, "docs/", "README.md", "CHANGELOG.md", "SECURITY.md")
_LAST_WORDS = 300  # letters of the output that explain a failure

type Outcome = Literal["passed", "failed", "not_run"]


@dataclass(frozen=True)
class Proof:
    """A command, and the report that it writes."""

    name: str
    command: tuple[str, ...]
    report: str | None = None


@dataclass(frozen=True)
class Result:
    """What came out of one proof."""

    name: str
    command: str
    outcome: Outcome
    reason: str | None
    report: str | None
    seconds: float


def _python(name: str, *command: str, report: str | None = None) -> Proof:
    return Proof(name, ("-m", *command), report)


def _browser(name: str) -> Proof:
    return _python(f"interface in {name}", "pytest", "-n", "3", "tests/browser",
                   "--browser-name", name)  # fmt: skip


# One group after another. What stands in one group runs side by side.
GROUPS: list[list[Proof]] = [
    [
        _python("protocol", "proofs.protocol", report="protocol.json"),
        _python("attack", "proofs.attack", report="attack.json"),
        _python("images", "scripts.scan_images", report="images.json"),
    ],
    [Proof("every test and control", ("scripts/check.py",))],
    [_browser("firefox")],
    [_browser("webkit")],
    [_python("installation", "pytest", "tests/installation")],
    [_python("versions", "proofs.versions", report="versions.json")],
    [_python("fairness", "proofs.fairness", report="fairness.json")],
    [_python("first visit", "pytest", "tests/browser/test_first_visit.py",
             report="first_visit.json")],
    [_python("speed", "proofs.answers.speed", report="speed.json")],
    [_python("kill", "proofs.kill", report="kill.json")],
    [_python("search", "proofs.search", report="search.json")],
    [_python("leave", "proofs.leave", USUAL_MODEL, report="leave.json")],
    [_python("attack with a model", "proofs.attack.real_model", USUAL_MODEL,
             report="attack_real_model.json")],
    [_python("giving answers", "proofs.answers", USUAL_MODEL)],
    [_python("answers", "proofs.answers.judging", report="answers.json")],
]  # fmt: skip
NOT_RUN = [
    Result("answers of Claude", "python -m proofs.answers, with an API key", "not_run",
           "It costs money, and the owner has no budget for it. These answers are unmeasured",
           None, 0.0),
]  # fmt: skip


def problems(results: list[Result]) -> list[str]:
    """Return the results that hide why they did not pass."""
    return [
        f"{result.name}: {result.outcome} without a reason"
        for result in results
        if result.outcome != "passed" and not result.reason
    ]


def refuse_open_changes(status: str) -> None:
    """Stop if the results would belong to no commit."""
    if status.strip():
        sys.exit(f"Please commit first, so that the results belong to a commit:\n{status}")


def changed_product(names: list[str]) -> list[str]:
    """Return the changed files that are more than results and documents."""
    return [name for name in names if not name.startswith(_MAY_CHANGE)]


def _git(*arguments: str) -> str:
    done = subprocess.run(["git", *arguments], cwd=ROOT, capture_output=True, text=True, check=True)
    return done.stdout.strip()


def _run(proof: Proof) -> Result:
    started = monotonic()
    done = subprocess.run(
        [sys.executable, *proof.command],
        cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace", check=False,
        env=os.environ | {"PYTHONUTF8": "1", "PENSTROKE_SAVE_REPORTS": str(FOLDER)},
    )  # fmt: skip
    words = " ".join((done.stdout + done.stderr).split())[-_LAST_WORDS:]
    passed = done.returncode == 0
    result = Result(
        proof.name, f"python {' '.join(proof.command)}", "passed" if passed else "failed",
        None if passed else f"Ended with {done.returncode}: {words}", proof.report,
        round(monotonic() - started, 1),
    )  # fmt: skip
    print(f"{result.outcome}  {result.name} ({result.seconds:.0f} s) {result.reason or ''}")
    return result


def _prove(folder: Path) -> int:
    refuse_open_changes(open_changes())
    commit = _git("rev-parse", "HEAD")
    results: list[Result] = []
    for group in GROUPS:
        with ThreadPoolExecutor(len(group)) as pool:
            results += pool.map(_run, group)
    results += NOT_RUN
    if hidden := problems(results):
        sys.exit("\n".join(hidden))
    folder.mkdir(parents=True, exist_ok=True)
    for result in results:
        if result.report:
            shutil.copyfile(FOLDER / result.report, folder / result.report)
    content = {"commit": commit, "results": [asdict(result) for result in results]}
    text = json.dumps(content, indent=2, ensure_ascii=False) + "\n"
    (folder / "summary.json").write_text(text, encoding="utf-8", newline="\n")
    return 1 if any(result.outcome == "failed" for result in results) else 0


def _check_tag(folder: Path) -> int:
    proven = json.loads((folder / "summary.json").read_text(encoding="utf-8"))["commit"]
    refuse_open_changes(open_changes())
    changed = changed_product(_git("diff", "--name-only", proven, "HEAD").splitlines())
    print("\n".join([f"Proven: {proven}", *(f"changed since: {name}" for name in changed)]))
    return 1 if changed else 0


def main() -> int:
    """Prove, or compare with what was proven."""
    folder = FOLDER / f"v{sys.argv[1]}"
    return _check_tag(folder) if "--check-tag" in sys.argv else _prove(folder)


if __name__ == "__main__":
    sys.exit(main())
