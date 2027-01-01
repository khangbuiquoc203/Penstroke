"""Counting leave. The proposal and the action must count in exactly the same way."""

from __future__ import annotations

from collections import Counter
from datetime import date, timedelta
from typing import TYPE_CHECKING
from zoneinfo import ZoneInfo

if TYPE_CHECKING:
    from collections.abc import Set as AbstractSet
    from datetime import datetime

# Dates outside are typing mistakes, or a model's.
EARLIEST = date(2000, 1, 1)
LATEST = date(2099, 12, 31)
MOST_DAYS = 366  # in one request, with weekends


def working_days_by_year(
    starts_on: date, ends_on: date, work_week: AbstractSet[int], holidays: AbstractSet[date]
) -> dict[int, int]:
    """Count the working days from the first day to the last, for each year that has any.

    `work_week` holds the days that the company works: 1 is Monday, 7 is Sunday.
    """
    if ends_on < starts_on:
        msg = "The last day is before the first."
        raise ValueError(msg)
    days = (starts_on + timedelta(days=n) for n in range((ends_on - starts_on).days + 1))
    return dict(
        Counter(day.year for day in days if day.isoweekday() in work_week and day not in holidays)
    )


def overlaps(first_start: date, first_end: date, second_start: date, second_end: date) -> bool:
    """Say whether two periods share a day. Both include their last day."""
    return first_start <= second_end and second_start <= first_end


def today_in(time_zone: str, now: datetime) -> date:
    """Return the date at a company. `now` must have a time zone."""
    if now.tzinfo is None:
        msg = "The time has no time zone."
        raise ValueError(msg)
    return now.astimezone(ZoneInfo(time_zone)).date()
