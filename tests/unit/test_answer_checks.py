"""The checks that stand between a model's text and a person."""

from __future__ import annotations

from typing import Any

import pytest

from penstroke.agent_worker.checks import as_code, find_problem, find_problem_in_request
from penstroke.model_gateway.shapes import Answer, LeaveRequest

LABELS = {"S1", "S2"}
CITED = [{"text": "Fifteen days.", "sources": ["S1"]}]
SAID = ["Vacation, please.", "On  Monday and Tuesday; it\u2019s urgent."]
LEAVE = {"leave_type": "annual", "starts_on": "2027-01-04", "ends_on": "2027-01-05"}


def _answer(kind: str = "answer", **fields: Any) -> Answer:  # noqa: ANN401
    empty: dict[str, Any] = {
        "statements": [], "question_back": None, "search_queries": [],
        "left_out": False,
    }  # fmt: skip
    return Answer.model_validate(empty | {"kind": kind} | fields)


@pytest.mark.parametrize(
    "answer",
    [
        _answer(statements=CITED),
        _answer(statements=[{"text": "Both pages.", "sources": ["S1", "S2"]}]),
        _answer("not_found"),
        _answer("not_found", left_out=True),
        _answer("needs_details", question_back="Which country are you in?"),
        _answer("search_again", search_queries=["part-time staff"]),
    ],
)
def test_a_proper_answer_passes(answer: Answer) -> None:
    assert find_problem(answer, LABELS, may_search_again=True) is None


@pytest.mark.parametrize(
    ("answer", "problem"),
    [
        (_answer(statements=[]), "no_statement"),
        (_answer(statements=[{"text": "Trust me.", "sources": []}]), "no_source"),
        (_answer(statements=[*CITED, {"text": "And this.", "sources": []}]), "no_source"),
        (_answer(statements=[{"text": "Invented.", "sources": ["S3"]}]), "unknown_source"),
        (_answer(statements=[{"text": "Mixed.", "sources": ["S1", "S9"]}]), "unknown_source"),
        (_answer(statements=[{"text": "Web.", "sources": ["https://x"]}]), "unknown_source"),
        (_answer(statements=[{"text": " ", "sources": ["S1"]}]), "empty_text"),
        (_answer(statements=[{"text": "x" * 5000, "sources": ["S1"]}]), "too_long"),
        (_answer(statements=CITED * 50), "too_long"),
        (_answer(statements=CITED, question_back="And you?"), "extra_field"),
        (_answer(statements=CITED, search_queries=["more"]), "extra_field"),
        (_answer("not_found", statements=CITED), "extra_field"),
        (_answer("needs_details", question_back="?", statements=CITED), "extra_field"),
        (_answer("needs_details"), "missing_field"),
        (_answer("needs_details", question_back="  "), "missing_field"),
        (_answer("needs_details", question_back="x" * 5000), "too_long"),
        (_answer("search_again"), "missing_field"),
        (_answer("search_again", search_queries=[" "]), "missing_field"),
    ],
)
def test_a_wrong_answer_is_named(answer: Answer, problem: str) -> None:
    assert find_problem(answer, LABELS, may_search_again=True) == problem


def test_without_passages_no_label_is_valid() -> None:
    assert find_problem(_answer(statements=CITED), set(), may_search_again=True) == "unknown_source"


def test_searching_again_is_refused_after_the_last_round() -> None:
    again = _answer("search_again", search_queries=["more"])
    assert find_problem(again, LABELS, may_search_again=False) == "no_round_left"


@pytest.mark.parametrize(
    ("changes", "problem"),
    [
        ({}, None),
        ({"leave_type": None, "type_words": None}, None),
        ({"starts_on": None, "ends_on": None}, None),
        ({"ends_on": None}, "missing_field"),
        ({"starts_on": None}, "missing_field"),
        ({"ends_on": "Friday"}, "bad_date"),
        ({"starts_on": "1999-12-31"}, "bad_date"),
        ({"ends_on": "2100-01-01"}, "bad_date"),
        ({"type_words": None}, "type_not_said"),
        ({"type_words": " "}, "type_not_said"),
        ({"type_words": "sick"}, "type_not_said"),
        ({"type_words": "please, vacation"}, None),
        ({"starts_on": "2027-01-03"}, "wrong_weekday"),
        ({"ends_on": "2027-01-06"}, "wrong_weekday"),
        ({"ends_on": "2027-01-04", "several_periods": True}, None),
        ({"starts_on": "2027-01-05", "several_periods": True}, "wrong_weekday"),
    ],
)
def test_a_form_with_guesses_or_mistakes_is_refused(
    changes: dict[str, Any], problem: str | None
) -> None:
    form = {
        "asks_for_leave": True, "type_words": "vacation",
        "several_periods": False,
    }  # fmt: skip
    request = LeaveRequest.model_validate(form | LEAVE | changes)
    assert find_problem_in_request(request, SAID) == problem


@pytest.mark.parametrize(
    ("written", "code"),
    [("annual", "annual"), ("Vacation", "annual"), (" vacation ", "annual"), ("holiday", "holiday"),
     ("Twice", "Twice"), ("sick", "sick")],
)  # fmt: skip
def test_the_name_of_a_leave_type_is_as_good_as_its_code(written: str, code: str) -> None:
    types = {"annual": "Vacation", "sick": "Illness", "odd": "sick", "a": "Twice", "b": "Twice"}
    assert as_code(written, types) == code
