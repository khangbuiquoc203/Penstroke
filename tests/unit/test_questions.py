"""The questions that measure quality: complete, about real pages, and open about who checked."""

from collections import Counter
from typing import TYPE_CHECKING

import pytest

from penstroke.ops import samples
from proofs import questions

if TYPE_CHECKING:
    from pathlib import Path

GOOD = """
[[question]]
id = "one"
ask = "How long?"
answer = "Two days"
checked_by = ""
[[question.source]]
page = "Leave.md"
quote = "two days"
"""


def test_there_are_enough_questions_of_each_kind() -> None:
    every = questions.load()

    assert Counter(question.company for question in every) == dict.fromkeys(
        samples.read_manifest(), 10
    )
    assert sum(not question.sources for question in every) == 6
    assert any(question.sources_disagree for question in every)
    assert len({question.id for question in every}) == len(every)


def test_every_source_is_a_page_of_the_pinned_handbook() -> None:
    manifest = samples.read_manifest()
    pages = {name: samples.read_checksums(sample) for name, sample in manifest.items()}

    unknown = [
        (question.id, source.page)
        for question in questions.load()
        for source in question.sources
        if source.page not in pages[question.company]
    ]

    assert unknown == []


def test_a_question_nobody_checked_says_so(tmp_path: Path) -> None:
    (tmp_path / "clef.toml").write_text(GOOD, encoding="utf-8")

    (question,) = questions.load(tmp_path)

    assert not question.is_checked


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ('answer = "Two days"', 'answer = ""'),
        ('checked_by = ""', ""),
        ('checked_by = ""', 'checked_by = ""\nnote = "x"'),
        ('checked_by = ""', 'checked_by = ""\nsources_disagree = true'),
        ('quote = "two days"', 'quote = ""'),
    ],
    ids=["no answer", "no checked_by", "unknown field", "one source disagrees", "no quote"],
)
def test_an_incomplete_question_is_refused(tmp_path: Path, old: str, new: str) -> None:
    (tmp_path / "clef.toml").write_text(GOOD.replace(old, new), encoding="utf-8")

    with pytest.raises(ValueError, match="one"):
        questions.load(tmp_path)


def test_a_quote_must_be_on_its_page(tmp_path: Path) -> None:
    (tmp_path / "clef.toml").write_text(GOOD, encoding="utf-8")
    (question,) = questions.load(tmp_path)

    assert questions.missing_quotes(question, {"Leave.md": "You get\ntwo  days."}) == []
    assert questions.missing_quotes(question, {"Leave.md": "You get three days."}) == ["Leave.md"]
