"""Files that others wrote are exactly what their project published, and are credited."""

from __future__ import annotations

import hashlib
import re
import tomllib
from pathlib import Path

ROOT = Path(__file__).parents[2]
LOOK = ROOT / "src/penstroke/look"
# What we ship of our own logo, and the file in brand/ that it is a copy of.
BRAND = {
    "apple-touch-icon.png": "web/apple-touch-icon.png",
    "favicon.ico": "web/favicon.ico",
    "favicon.svg": "web/favicon.svg",
    "logo.svg": "logo/svg/penstroke-wordmark-color.svg",
    "logo-dark.svg": "logo/svg/penstroke-wordmark-on-dark.svg",
}
FIELDS = {"file", "project", "version", "licence", "address", "sha256"}


def problems_of(entry: dict[str, str], root: Path, notice: str) -> list[str]:
    """Return what is wrong with one outside file."""
    if missing := FIELDS - entry.keys():
        return [f"does not say its {', '.join(sorted(missing))}"]
    problems = []
    if hashlib.sha256((root / entry["file"]).read_bytes()).hexdigest() != entry["sha256"]:
        problems.append("is not the published file")
    if entry["project"] not in notice:
        problems.append("is not credited in NOTICE")
    return problems


def outside_files() -> list[dict[str, str]]:
    """Return the list of files that others wrote."""
    listed = tomllib.loads((LOOK / "sources.toml").read_text(encoding="utf-8"))
    return list(listed["files"])


def test_outside_files_are_unchanged_and_credited() -> None:
    entries, notice = outside_files(), (ROOT / "NOTICE").read_text(encoding="utf-8")
    assert {entry["file"] for entry in entries} == {
        "src/penstroke/look/kit.css",
        "tests/browser/axe.min.js",
    }
    assert {entry["file"]: problems_of(entry, ROOT, notice) for entry in entries} == {
        entry["file"]: [] for entry in entries
    }


def test_the_logo_is_the_one_in_brand() -> None:
    for name, source in BRAND.items():
        assert (LOOK / name).read_bytes() == (ROOT / "brand" / source).read_bytes(), name


def test_our_colors_are_those_of_the_brand() -> None:
    ours = (LOOK / "site.css").read_text(encoding="utf-8").upper()
    named = re.findall(r"#[0-9A-F]{6}", (ROOT / "brand/tokens.css").read_text("utf-8").upper())
    assert len(named) == 3
    assert [color for color in named if color not in ours] == []


def test_our_own_files_can_be_read() -> None:
    outside = {ROOT / entry["file"] for entry in outside_files()} | {LOOK / name for name in BRAND}
    for path in LOOK.iterdir():
        if path not in outside:
            longest = max(len(line) for line in path.read_text(encoding="utf-8").splitlines())
            assert longest <= 300, f"{path.name} looks minified, so nobody can review it"
