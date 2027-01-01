"""The rules for recording leave, checked at the moment of acting. This is the check that counts.

What the person was shown may be hours old: the balance, the calendar or the employment can have
changed since. Nothing here reads the database, so every rule can be tried by itself.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal

from penstroke.core.hashing import ProposalContent, content_hash
from penstroke.core.leave import overlaps, working_days_by_year

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence
    from datetime import date, datetime

    from penstroke.core.balance import Calendar

Reason = Literal[
    "rejected_or_missing_decision",
    "content_mismatch",
    "expired",
    "not_active",
    "over_balance",
    "overlap",
]


@dataclass(frozen=True)
class Confirmed:
    """A proposal and the decision on it, as they are stored."""

    content: ProposalContent
    content_hash: bytes
    expires_at: datetime
    verdict: str
    decided_hash: bytes
    decided_by: int
    decided_at: datetime


@dataclass(frozen=True)
class Now:
    """What is true for the person and the company at this moment."""

    calendar: Calendar
    employed: tuple[date, date | None] | None  # the first and last day. None: not known at all
    remaining: Mapping[int, int]  # days of this type of leave, by year
    taken: Sequence[tuple[date, date]]  # recorded leave of any type


def find_reason(confirmed: Confirmed, now: Now) -> Reason | None:
    """Return why the leave must not be recorded, or None if it may be."""
    return _find_in_decision(confirmed) or _find_in_leave(confirmed.content, now)


def _find_in_decision(confirmed: Confirmed) -> Reason | None:
    if confirmed.verdict != "approve":
        return "rejected_or_missing_decision"
    if not confirmed.decided_hash == confirmed.content_hash == content_hash(confirmed.content):
        return "content_mismatch"
    return "expired" if confirmed.decided_at >= confirmed.expires_at else None


def _find_in_leave(content: ProposalContent, now: Now) -> Reason | None:
    if not _is_active(now):
        return "not_active"
    calendar = now.calendar
    days = working_days_by_year(
        content.starts_on, content.ends_on, calendar.work_week, calendar.holidays
    )
    if days != content.days_by_year:
        return "content_mismatch"
    if any(days[year] > now.remaining[year] for year in days):
        return "over_balance"
    if any(overlaps(content.starts_on, content.ends_on, *period) for period in now.taken):
        return "overlap"
    return None


def _is_active(now: Now) -> bool:
    if now.employed is None:
        return False
    first, last = now.employed
    return first <= now.calendar.today and (last is None or now.calendar.today <= last)
