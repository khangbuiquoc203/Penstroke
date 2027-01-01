"""The rules are checked again when acting. Whatever changed since the card was shown counts."""

from __future__ import annotations

import asyncio
from datetime import date
from typing import TYPE_CHECKING, Any

import psycopg
import pytest

from penstroke.action_service.act import act_on_next
from penstroke.core.database import Database as Connections
from penstroke.core.database import run
from tests.leave import (
    YEAR,
    act,
    add_company_with_leave,
    add_decision,
    add_proposal,
    add_recorded,
    change,
    day,
    outcomes,
    rows,
)
from tests.sample_data import add

if TYPE_CHECKING:
    from uuid import UUID

    from proofs.throwaway import Database


@pytest.fixture
def clef(database: Database) -> UUID:
    """Return a company where each person has 10 days of vacation."""
    return add_company_with_leave(database)


def _approve_and_act(database: Database, clef: UUID, **changes: Any) -> tuple[Any, ...]:  # noqa: ANN401
    add_decision(database, add_proposal(database, clef, **changes))
    act(database)
    return outcomes(database)[-1]


def test_a_valid_request_is_recorded(database: Database, clef: UUID) -> None:
    assert _approve_and_act(database, clef) == ("done", None)


def test_the_balance_counts_when_acting(database: Database, clef: UUID) -> None:
    stored = add_proposal(database, clef)
    add_recorded(database, clef, days_by_year=psycopg.types.json.Jsonb({YEAR: 8}))
    add_decision(database, stored)
    act(database)
    assert outcomes(database)[-1] == ("refused", "over_balance")


def test_exactly_the_whole_balance_is_enough(database: Database, clef: UUID) -> None:
    add_recorded(database, clef, days_by_year=psycopg.types.json.Jsonb({YEAR: 7}))
    assert _approve_and_act(database, clef) == ("done", None)


def test_other_types_and_colleagues_do_not_use_up_the_balance(
    database: Database, clef: UUID
) -> None:
    nine = psycopg.types.json.Jsonb({YEAR: 9})
    add_recorded(database, clef, person_no=2, days_by_year=nine)
    add_recorded(database, clef, leave_type="sick", days_by_year=nine)
    add_recorded(database, clef, outcome="refused", reason="overlap", days_by_year=nine)
    assert _approve_and_act(database, clef) == ("done", None)


def test_each_year_needs_its_own_balance(database: Database, clef: UUID) -> None:
    # Ten days are left this year and none in the next one.
    over_new_year = {
        "starts_on": date(YEAR, 12, 31),
        "ends_on": date(YEAR + 1, 1, 31),
    }
    days = _count(over_new_year["starts_on"], over_new_year["ends_on"])
    assert _approve_and_act(database, clef, **over_new_year, days_by_year=days) == (
        "refused",
        "over_balance",
    )
    change(
        database,
        "INSERT INTO leave_allowance SELECT company_id, person_no, leave_type, %s, 40"
        " FROM leave_allowance",
        YEAR + 1,
    )
    assert _approve_and_act(database, clef, **over_new_year, days_by_year=days) == ("done", None)


def _count(first: date, last: date) -> dict[int, int]:
    """Count again without the product's own code."""
    days = [date.fromordinal(n) for n in range(first.toordinal(), last.toordinal() + 1)]
    weekdays = [day.year for day in days if day.weekday() < 5]
    return {year: weekdays.count(year) for year in sorted(set(weekdays))}


@pytest.mark.parametrize("until", ["yesterday", "not started", "gone"])
def test_a_person_who_does_not_work_there_today_is_refused(
    database: Database, clef: UUID, until: str
) -> None:
    query = {
        "yesterday": "UPDATE employee SET active_until = current_date - 1",
        "not started": "UPDATE employee SET active_from = current_date + 1",
        "gone": "WITH gone AS (DELETE FROM leave_allowance) DELETE FROM employee",
    }[until]
    change(database, query)
    assert _approve_and_act(database, clef) == ("refused", "not_active")


def test_the_last_day_of_work_still_counts(database: Database, clef: UUID) -> None:
    change(database, "UPDATE employee SET active_until = current_date")
    assert _approve_and_act(database, clef) == ("done", None)


@pytest.mark.parametrize(("starts", "ends"), [(2, 4), (-7, 0), (1, 1), (-1, 5)])
def test_days_that_are_already_recorded_are_refused(
    database: Database, clef: UUID, starts: int, ends: int
) -> None:
    one = psycopg.types.json.Jsonb({YEAR: 1})
    add_recorded(database, clef, starts_on=day(starts), ends_on=day(ends), leave_type="sick",
                 days_by_year=one)  # fmt: skip
    assert _approve_and_act(database, clef) == ("refused", "overlap")


def test_neighbouring_days_do_not_overlap(database: Database, clef: UUID) -> None:
    one = psycopg.types.json.Jsonb({YEAR: 1})
    add_recorded(database, clef, starts_on=day(-3), ends_on=day(-1), days_by_year=one)
    add_recorded(database, clef, starts_on=day(3), ends_on=day(3), days_by_year=one)
    add_recorded(database, clef, starts_on=day(0), ends_on=day(2), person_no=2)
    assert _approve_and_act(database, clef) == ("done", None)


@pytest.mark.parametrize("what", ["new holiday", "new work week"])
def test_a_changed_calendar_is_refused(database: Database, clef: UUID, what: str) -> None:
    stored = add_proposal(database, clef)
    if what == "new holiday":
        with psycopg.connect(database.admin) as admin:
            add(admin, "company_holiday", company_id=clef, date=f"{day(1)}")
    else:
        change(database, "UPDATE company SET work_week = '{1, 2}'")
    add_decision(database, stored)
    act(database)
    assert outcomes(database) == [("refused", "content_mismatch")]


def test_two_approvals_at_once_cannot_overdraw_the_balance(database: Database) -> None:
    people = 6
    company_id = add_company_with_leave(database, people=people, days=5)
    for person_no in range(1, people + 1):
        for start in (0, 7):  # two weeks that do not overlap: 4 and 4 of 5 days
            add_decision(
                database,
                add_proposal(database, company_id, person_no=person_no, starts_on=day(start),
                             ends_on=day(start + 3), days_by_year={YEAR: 4}),
            )  # fmt: skip

    async def go() -> None:
        async with Connections(database.url("action_service"), size=2 * people) as connections:
            await asyncio.gather(*(act_on_next(connections) for _ in range(2 * people)))

    run(go())
    recorded = rows(database, "SELECT person_no, outcome, reason FROM action ORDER BY 1, 2")
    assert recorded == [
        line
        for person_no in range(1, people + 1)
        for line in ((person_no, "done", None), (person_no, "refused", "over_balance"))
    ]
