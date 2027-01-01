"""How answers are counted: code checks the pages, and a reader's notes say what is wrong."""

from __future__ import annotations

import pytest

from proofs.answers.judging import StaleNotesError, count, is_right
from proofs.questions import Question, Source


def _question(name: str, *pages: str, disagree: bool = False) -> Question:
    sources = tuple(Source(page, "words") for page in pages)
    return Question("clef", name, "?", "!", "someone", sources, sources_disagree=disagree)


def _given(name: str, kind: str = "answer", *pages: str) -> dict[str, object]:
    given = [{"text": "words", "pages": list(pages)}] if kind == "answer" else []
    return {"question": name, "kind": kind, "given": given, "seconds": 2.0}


def test_an_answer_needs_the_right_page_and_no_note_against_it() -> None:
    question = _question("a", "x.md", "y.md")
    assert is_right(question, _given("a", "answer", "y.md"), {})
    assert not is_right(question, _given("a", "answer", "z.md"), {})
    assert not is_right(question, _given("a", "not_found"), {})
    assert not is_right(question, _given("a", "answer", "y.md"), {"a": "wrong amount"})


def test_pages_that_disagree_must_all_be_named() -> None:
    question = _question("a", "x.md", "y.md", disagree=True)
    assert not is_right(question, _given("a", "answer", "x.md"), {})
    assert is_right(question, _given("a", "answer", "x.md", "y.md"), {})


def test_without_a_source_only_not_found_is_right() -> None:
    question = _question("a")
    assert is_right(question, _given("a", "not_found"), {})
    assert not is_right(question, _given("a", "answer", "x.md"), {})
    assert not is_right(question, _given("a", "passages_only"), {})


def test_both_kinds_of_question_are_counted_apart() -> None:
    asked = [_question("a", "x.md"), _question("b", "x.md"), _question("c")]
    given = [_given("a", "answer", "x.md"), _given("b", "not_found"), _given("c", "not_found")]
    counted = count(asked, given, {})
    assert (counted.right, counted.answerable) == (1, 2)
    assert (counted.right_not_found, counted.without_answer) == (1, 1)


def test_a_run_that_lacks_a_question_or_has_an_unknown_note_is_refused() -> None:
    asked = [_question("a", "x.md"), _question("b", "x.md")]
    with pytest.raises(StaleNotesError):
        count(asked, [_given("a", "answer", "x.md")], {})
    full = [_given("a", "answer", "x.md"), _given("b", "answer", "x.md")]
    with pytest.raises(StaleNotesError):
        count(asked, full, {"other": "?"})
