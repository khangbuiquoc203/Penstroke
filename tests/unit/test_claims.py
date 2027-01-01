"""What the documents say about themselves: labels, proofs, links and complete decisions."""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[2]
LABELS = {"Tested", "Measured", "Calculated", "Assumed"}
NEEDS_PROOF = {"Tested", "Measured"}
# These two need several regions, which the design plans for a later stage.
NOT_YET = {"INV-6", "INV-10"}
PRIVATE = re.compile(r"(?<![\w/-])(specs/|\.specify\b|\.claude\b)|\b(FR|SC)-\d{3}\b|\bT[01]\d{2}\b")
LINK = re.compile(r"""(?:\]\(|\bsrc(?:set)?=")([^)\s"]+)[)"]""")


def _public_files() -> list[Path]:
    listed = subprocess.run(
        ["git", "ls-files", "-co", "--exclude-standard", "-z"],
        cwd=ROOT,
        capture_output=True,
        check=True,
    )
    names = listed.stdout.decode().split("\0")
    return [ROOT / name for name in names if name and (ROOT / name).is_file()]


def _headings(text: str) -> set[str]:
    """Return the anchors that GitHub makes for the headings of a page."""
    found = re.findall(r"^#+ (.+)$", text, re.MULTILINE)
    return {re.sub(r"[^\w\- ]", "", title.lower()).replace(" ", "-") for title in found}


def broken_links(page: Path, text: str) -> list[str]:
    """Return the links of a page to files or headings that do not exist."""
    broken = []
    # What stands in a block of code is an example to copy, and not a link of this page.
    for link in LINK.findall(re.sub(r"(?ms)^```.*?^```$", "", text)):
        if re.match(r"[a-z]+:", link):
            continue
        name, _, anchor = link.partition("#")
        target = page.parent / name if name else page
        if not target.exists():
            broken.append(link)
        elif anchor and target.suffix == ".md":
            words = text if not name else target.read_text(encoding="utf-8")
            if anchor not in _headings(words):
                broken.append(link)
    return broken


def problems_of_claim(row: str) -> list[str]:
    """Return what is wrong with one row of the table of claims."""
    cells = [cell.strip() for cell in row.strip().strip("|").split(" | ")]
    label, proof = cells[1], cells[2]
    if label not in LABELS:
        return [f"has the label {label!r}"]
    if label in NEEDS_PROOF and not LINK.findall(proof):
        return ["has no link to its proof"]
    return []


def missing_in_decision(text: str) -> list[str]:
    """Return the parts that a decision record lacks."""
    wanted = ["- **Status**:", "- **Date**:", "- **Decided by**:", "- **Touches**:"]
    wanted += [f"## {name}" for name in ("Question", "Criteria", "Options", "Decision")]
    wanted += [f"## {name}" for name in ("Best argument against", "Look again when", "Sources")]
    lines = text.splitlines()
    missing = [part for part in wanted if not any(line.startswith(part) for line in lines)]
    options = text.partition("## Options")[2].partition("## Decision")[0]
    if len([line for line in options.splitlines() if line.startswith("|")]) < 4:
        missing.append("two options")
    return missing


def _claims() -> list[str]:
    text = (ROOT / "docs/claims.md").read_text(encoding="utf-8")
    table = text.partition("| Claim | Label |")[2].splitlines()
    return [line for line in table[2:] if line.startswith("|")]


DECISIONS = sorted((ROOT / "docs/decisions").glob("0*.md"))[1:]  # the first is the form
PAGES = [path for path in _public_files() if path.suffix == ".md"]


def test_every_claim_has_a_label_and_a_proof() -> None:
    claims = _claims()
    assert len(claims) > 20
    assert {row[:80]: found for row in claims if (found := problems_of_claim(row))} == {}


def test_every_guarantee_of_the_design_is_claimed() -> None:
    claimed = set(re.findall(r"INV-\d+", "\n".join(_claims())))
    assert {f"INV-{number}" for number in range(1, 15)} - claimed == NOT_YET


@pytest.mark.parametrize("record", DECISIONS, ids=lambda path: path.stem)
def test_every_decision_is_complete(record: Path) -> None:
    assert missing_in_decision(record.read_text(encoding="utf-8")) == []


@pytest.mark.parametrize("page", PAGES, ids=lambda path: path.relative_to(ROOT).as_posix())
def test_no_link_leads_nowhere(page: Path) -> None:
    assert broken_links(page, page.read_text(encoding="utf-8")) == []


def test_no_public_file_points_to_private_notes() -> None:
    found = []
    for path in _public_files():
        if path == Path(__file__) or path.name == "uv.lock":
            continue
        content = path.read_bytes()
        if b"\0" not in content and (match := PRIVATE.search(content.decode("utf-8"))):
            found.append(f"{path.relative_to(ROOT).as_posix()}: {match.group()}")
    assert found == []


@pytest.mark.control
def test_these_checks_notice_mistakes() -> None:
    assert problems_of_claim("| It is fast | Certain | [Report](x.json) | |")
    assert problems_of_claim("| It is fast | Measured | We saw it | |")
    assert not problems_of_claim("| It is fast | Assumed | | |")
    page = ROOT / "docs/claims.md"
    assert broken_links(page, "[a](nowhere.md) [b](architecture.md#no-such-heading)") == [
        "nowhere.md",
        "architecture.md#no-such-heading",
    ]
    assert broken_links(page, '<img src="a.png"><source srcset="b.png">') == ["a.png", "b.png"]
    assert "two options" in missing_in_decision("## Options\n\n| One |\n| --- |\n| A |\n")
    assert PRIVATE.search("see specs/001") and PRIVATE.search("(FR-012)")  # noqa: PT018


CASE_STUDY = (ROOT / "docs/case-study.md").read_text(encoding="utf-8")
KINDS = {"measured", "price", "assumed"}


def problems_of_estimate(text: str) -> list[str]:
    """Return the inputs of the estimate that do not say where they come from."""
    table = text.partition("| Kind | Source |\n")[2].partition("\n\n")[0].splitlines()[1:]
    found = [] if table else ["no table"]
    for row in table:
        name, *_, kind, source = [cell.strip() for cell in row.strip("|").split(" | ")]
        if kind not in KINDS or not source:
            found.append(name)
        elif kind == "measured" and not LINK.findall(source):
            found.append(f"{name}: no report")
        elif kind == "price" and not (
            LINK.findall(source) and re.search(r"\d{4}-\d{2}-\d{2}", source)
        ):
            found.append(f"{name}: no link and date")
    return found


def test_the_case_study_takes_ten_minutes_and_is_complete() -> None:
    assert len(CASE_STUDY.split()) <= 2000
    chapters = re.findall(r"^## (\d)\. ", CASE_STUDY, re.MULTILINE)
    assert chapters == [str(number) for number in range(1, 9)]
    for decision in CASE_STUDY.partition("## 4.")[2].partition("## 5.")[0].split("\n### ")[1:]:
        assert "| --- |" in decision
        assert "**Best argument against.**" in decision


def test_every_input_of_the_estimate_says_where_it_comes_from() -> None:
    assert problems_of_estimate(CASE_STUDY) == []


@pytest.mark.control
def test_an_input_without_a_source_is_noticed() -> None:
    head = "| Input | Low | Kind | Source |\n| --- | --- | --- | --- |\n"
    rows = "| a | 1 | price | [x](https://x.test) |\n| b | 1 | measured | no link |\n"
    rows += "| c | 1 | guess | x |"
    assert problems_of_estimate(head + rows) == ["a: no link and date", "b: no report", "c"]
