"""Decides in code whether an answer may be shown. A model has no say in this."""

from __future__ import annotations

import re
from datetime import date
from typing import TYPE_CHECKING

from penstroke.core.leave import EARLIEST, LATEST
from penstroke.model_gateway.prompts import find_weekdays

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence
    from collections.abc import Set as AbstractSet

    from penstroke.model_gateway.shapes import Answer, LeaveRequest, Statement

MOST_STATEMENTS = 20
LONGEST_STATEMENT = 1_500  # characters
LONGEST_QUESTION_BACK = 300

# The one field that each kind must have. All other fields must be empty.
_FIELD_OF = {
    "answer": "statements",
    "not_found": None,
    "needs_details": "question_back",
    "search_again": "search_queries",
}


def find_problem(answer: Answer, labels: AbstractSet[str], *, may_search_again: bool) -> str | None:
    """Return a short code for the first problem, or None if the answer may be used."""
    own = _FIELD_OF[answer.kind]
    filled = {
        "statements": bool(answer.statements),
        "question_back": bool((answer.question_back or "").strip()),
        "search_queries": any(query.strip() for query in answer.search_queries),
    }
    if any(filled[name] for name in filled if name != own):
        return "extra_field"
    if own is not None and not filled[own]:
        return "no_statement" if own == "statements" else "missing_field"
    if answer.kind == "search_again" and not may_search_again:
        return "no_round_left"
    if len(answer.question_back or "") > LONGEST_QUESTION_BACK:
        return "too_long"
    return _find_in_statements(answer.statements, labels)


def as_code(leave_type: str, leave_types: Mapping[str, str]) -> str:
    """Return the code if a model wrote a type's name. The tools server knows if it exists."""
    named = leave_type.strip().casefold()
    codes = [code for code, label in leave_types.items() if label.casefold() == named]
    return codes[0] if len(codes) == 1 and leave_type not in leave_types else leave_type


def find_problem_in_request(request: LeaveRequest, said: Sequence[str]) -> str | None:
    """Do the same for a request for leave. `said` is all that the person wrote, the latest last.

    A form with empty fields is fine: then the person is asked.
    """
    quote, text = _words(request.type_words or ""), set(_words(" ".join(said)))
    if request.leave_type is not None and not (quote and text.issuperset(quote)):
        return "type_not_said"  # the model guessed it
    days = [day for day in (request.starts_on, request.ends_on) if day is not None]
    if not days:
        return None
    if len(days) == 1:
        return "missing_field"
    if not all(_is_date(day) for day in days):
        return "bad_date"
    named, used = find_weekdays(said[-1]), {f"{date.fromisoformat(day):%A}" for day in days}
    if named and not (named[0] in used and (request.several_periods or named[-1] in used)):
        return "wrong_weekday"
    return None


def _words(text: str) -> list[str]:
    return re.findall(r"\w+", text.casefold())


def _is_date(text: str) -> bool:
    try:
        return EARLIEST <= date.fromisoformat(text) <= LATEST
    except ValueError:
        return False


def _find_in_statements(statements: list[Statement], labels: AbstractSet[str]) -> str | None:
    if len(statements) > MOST_STATEMENTS:
        return "too_long"
    for statement in statements:
        if not statement.text.strip():
            return "empty_text"
        if len(statement.text) > LONGEST_STATEMENT:
            return "too_long"
        if not statement.sources:
            return "no_source"
        if not labels >= set(statement.sources):
            return "unknown_source"
    return None
