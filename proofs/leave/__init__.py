"""Requests for leave with a known right outcome. A person checks each one."""

from __future__ import annotations

import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from datetime import date

REQUESTS = Path(__file__).parent / "requests.toml"


@dataclass(frozen=True)
class Leave:
    """What the proposal should hold. Any of the last days is right: a weekend adds nothing."""

    leave_type: str
    starts_on: date
    ends_on: tuple[date, ...]


@dataclass(frozen=True)
class Request:
    """One message and what should come of it.

    With several kinds of leave, a proposal for any one of them is right, but the person must be
    told that something was left out. Without any, `ask_back` says whether a question is expected.
    """

    id: str
    ask: str
    leave: tuple[Leave, ...]
    ask_back: bool
    checked_by: str

    @property
    def is_checked(self) -> bool:
        """Whether a person has confirmed the request and its outcome."""
        return bool(self.checked_by.strip())


def load(file: Path = REQUESTS) -> tuple[date, list[Request]]:
    """Return the day on which all requests are made, and the requests."""
    content = tomllib.loads(file.read_text(encoding="utf-8"))
    return content["today"], [_read(entry) for entry in content["request"]]


def find_mistake(request: Request, kind: str, content: dict[str, Any]) -> str | None:
    """Return what is wrong with a stored result, or None if it is right."""
    if kind == "proposal" and request.leave:
        return _find_in_proposal(request.leave, content)
    if kind == "proposal":
        return "a proposal that nobody asked for clearly"
    if request.leave:
        return f"no proposal, but {kind}"
    if request.ask_back and kind != "needs_details":
        return f"no question back, but {kind}"
    return None


def _find_in_proposal(wanted: tuple[Leave, ...], content: dict[str, Any]) -> str | None:
    got, more_than_one = content["leave"], len(wanted) > 1
    fits = [
        leave.leave_type
        for leave in wanted
        if got["starts_on"] == str(leave.starts_on)
        and got["ends_on"] in {str(day) for day in leave.ends_on}
    ]
    if not fits:
        return f"wrong dates: {got['starts_on']} to {got['ends_on']}"
    if got["leave_type"] not in fits:
        return f"wrong type: {got['leave_type']}"
    if more_than_one and not content["left_out"]:
        return "does not say that something was left out"
    if content["left_out"] and not more_than_one:
        return "says that something was left out, but nothing was"
    return None


def _read(entry: dict[str, Any]) -> Request:
    return Request(
        id=entry["id"],
        ask=entry["ask"],
        leave=tuple(
            Leave(each["type"], each["first"], tuple(each["last"]))
            for each in entry.get("leave", ())
        ),
        ask_back=entry.get("ask_back", False),
        checked_by=entry["checked_by"],
    )
