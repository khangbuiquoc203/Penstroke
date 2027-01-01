"""The shapes a model may answer in.

They never contain company data: the provider keeps shapes apart from messages, with less care.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict


class _Shape(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Understanding(_Shape):
    """What the person wants, and what to look up."""

    intent: Literal["question", "leave_request", "other"]
    search_queries: list[str]
    needs_balance: bool


class Statement(_Shape):
    """One claim, with the labels of the passages that support it."""

    text: str
    sources: list[str]


class Answer(_Shape):
    """An answer, or what is missing for one. `checks.py` says which fields go with which kind."""

    kind: Literal["answer", "not_found", "needs_details", "search_again"]
    statements: list[Statement]
    question_back: str | None
    search_queries: list[str]
    left_out: bool


class LeaveRequest(_Shape):
    """A form about a request for leave. The model leaves empty what the person did not say.

    It holds the person's own words for the type. Code looks them up in what the person wrote, so a
    type that nobody named is noticed. Dates are text until code has checked them.
    """

    asks_for_leave: bool
    type_words: str | None
    leave_type: str | None
    several_periods: bool
    starts_on: str | None
    ends_on: str | None


def schema_of(shape: type[BaseModel]) -> dict[str, Any]:
    """Return the shape as the provider wants it. Lengths are checked by us, afterwards."""
    return shape.model_json_schema()
