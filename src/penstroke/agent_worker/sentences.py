"""What a person, and later the model, is told about a request for leave. Code writes all of it.

A model could claim that leave was booked. These sentences say only what the tools server answered.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from collections.abc import Mapping
    from datetime import date

    from penstroke.agent_worker.tools_client import WantedLeave

ASK_FOR_ALL = (
    "Which type of leave do you want, and what are the first and the last day?"
    " For example: vacation from 5 April to 9 April."
)
_WHICH_DAYS = "What are the first and the last day that you want?"


def ask_for_missing(*, has_type: bool, has_days: bool, leave_types: Mapping[str, str]) -> str:
    """Ask for what the person did not say clearly."""
    missing = [] if has_type else [_which_type(leave_types)]
    return " ".join(missing if has_days else [*missing, _WHICH_DAYS])


def explain(reason: str, wanted: WantedLeave, leave_types: Mapping[str, str]) -> str:
    """Say why there cannot be a proposal, and ask for what is needed."""
    period = f"{_write(wanted.starts_on)} to {_write(wanted.ends_on)}"
    match reason:
        case "unknown_leave_type":
            return _which_type(leave_types)
        case "end_before_start":
            return f"The last day would be before the first day ({period}). {_WHICH_DAYS}"
        case "too_long":
            return f"One request can cover at most 366 days. {_WHICH_DAYS}"
        case "no_working_days":
            return f"There is no working day from {period}. {_WHICH_DAYS}"
        case _:
            return _WHICH_DAYS


def as_told(kind: str, content: dict[str, Any]) -> str:
    """Write an earlier result the way the person saw it, for the model."""
    match kind:
        case "answer":
            return " ".join(statement["text"] for statement in content["statements"])
        case "needs_details":
            return str(content["question_back"])
        case "proposal":
            leave = content["leave"]
            return (
                f"(A request was prepared: {leave['leave_type']}, {leave['starts_on']} to"
                f" {leave['ends_on']}. Whether the person confirmed it is not known here.)"
            )
        case "limit_reached":
            return "(No request was prepared, because of today's limit.)"
        case _:
            return "(no written answer)"


def _which_type(leave_types: Mapping[str, str]) -> str:
    *others, last = leave_types.values()
    types = f"{', '.join(others)} or {last}" if others else last
    return f"Which type of leave do you mean: {types}?"


def _write(day: date) -> str:
    return f"{day.day} {day:%B %Y}"
