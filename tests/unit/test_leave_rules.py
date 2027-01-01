"""Counting working days: known examples, and rules that hold for any dates."""

from __future__ import annotations

from collections import Counter
from datetime import UTC, date, datetime, timedelta

import pytest
from hypothesis import given
from hypothesis import strategies as st

from penstroke.core.leave import overlaps, today_in, working_days_by_year

WEEKDAYS = frozenset({1, 2, 3, 4, 5})
DAYS = st.dates(date(2020, 1, 1), date(2035, 12, 31))


def test_a_weekend_is_not_counted() -> None:
    friday, monday = date(2027, 1, 1), date(2027, 1, 4)
    assert working_days_by_year(friday, monday, WEEKDAYS, frozenset()) == {2027: 2}


def test_a_holiday_is_not_counted() -> None:
    friday, monday = date(2027, 1, 1), date(2027, 1, 4)
    assert working_days_by_year(friday, monday, WEEKDAYS, frozenset({friday})) == {2027: 1}


def test_a_year_end_is_split() -> None:
    days = working_days_by_year(date(2026, 12, 30), date(2027, 1, 5), WEEKDAYS, frozenset())
    assert days == {2026: 2, 2027: 3}


def test_a_year_without_working_days_is_left_out() -> None:
    days = working_days_by_year(date(2027, 12, 31), date(2028, 1, 2), WEEKDAYS, frozenset())
    assert days == {2027: 1}


def test_a_company_can_work_from_sunday_to_thursday() -> None:
    sunday, saturday = date(2027, 1, 3), date(2027, 1, 9)
    assert working_days_by_year(sunday, saturday, frozenset({7, 1, 2, 3, 4}), frozenset()) == {
        2027: 5
    }


def test_the_end_cannot_come_first() -> None:
    with pytest.raises(ValueError, match="before"):
        working_days_by_year(date(2027, 1, 2), date(2027, 1, 1), WEEKDAYS, frozenset())


PERIODS = st.tuples(DAYS, st.integers(1, 400)).map(lambda p: (p[0], p[0] + timedelta(days=p[1])))
WEEKS = st.frozensets(st.integers(1, 7))
HOLIDAYS = st.frozensets(DAYS, max_size=20)


@given(period=PERIODS, week=WEEKS, holidays=HOLIDAYS, cut=st.integers(0, 399))
def test_two_parts_add_up_to_the_whole(
    period: tuple[date, date], week: frozenset[int], holidays: frozenset[date], cut: int
) -> None:
    start, end = period
    middle = min(start + timedelta(days=cut), end - timedelta(days=1))
    first = working_days_by_year(start, middle, week, holidays)
    second = working_days_by_year(middle + timedelta(days=1), end, week, holidays)
    whole = working_days_by_year(start, end, week, holidays)
    assert whole == dict(Counter(first) + Counter(second))


@given(start=DAYS, weeks=st.integers(1, 50), week=WEEKS)
def test_every_full_week_has_the_same_number(start: date, weeks: int, week: frozenset[int]) -> None:
    end = start + timedelta(days=7 * weeks - 1)
    assert sum(working_days_by_year(start, end, week, frozenset()).values()) == weeks * len(week)


@given(period=PERIODS, week=WEEKS, holiday=DAYS)
def test_a_holiday_removes_one_day_only_if_it_was_a_working_day(
    period: tuple[date, date], week: frozenset[int], holiday: date
) -> None:
    before = working_days_by_year(*period, week, frozenset())
    after = working_days_by_year(*period, week, frozenset({holiday}))
    counts = period[0] <= holiday <= period[1] and holiday.isoweekday() in week
    assert sum(before.values()) - sum(after.values()) == int(counts)


@given(a=DAYS, b=DAYS, a_length=st.integers(0, 30), b_length=st.integers(0, 30))
def test_overlap_means_sharing_a_day(a: date, b: date, a_length: int, b_length: int) -> None:
    a_days = {a + timedelta(days=n) for n in range(a_length + 1)}
    b_days = {b + timedelta(days=n) for n in range(b_length + 1)}
    assert overlaps(a, max(a_days), b, max(b_days)) == bool(a_days & b_days)


def test_a_time_without_a_zone_is_refused() -> None:
    with pytest.raises(ValueError, match="time zone"):
        today_in("UTC", datetime(2026, 12, 31, 18, 0))  # noqa: DTZ001 (the point of the test)


@pytest.mark.parametrize(
    ("zone", "expected"),
    [
        ("Asia/Ho_Chi_Minh", date(2027, 1, 1)),
        ("Europe/London", date(2026, 12, 31)),
        ("America/Los_Angeles", date(2026, 12, 31)),
    ],
)
def test_today_depends_on_the_company(zone: str, expected: date) -> None:
    assert today_in(zone, datetime(2026, 12, 31, 18, 0, tzinfo=UTC)) == expected
