"""What a company's calendar says, and how much leave a person has left.

The card and the action read both here, so that they cannot differ in how they read.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Iterable
    from datetime import date
    from uuid import UUID

    from psycopg import AsyncConnection

_LOCK = "SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))"

_CALENDAR = """
    SELECT (now() AT TIME ZONE time_zone)::date, work_week,
        ARRAY(SELECT date FROM company_holiday)
    FROM company
"""

_BALANCES = """
    SELECT code, label, coalesce(allowed.days, 0), coalesce((
        SELECT sum((days_by_year ->> %(year)s::text)::integer) FROM action
        WHERE outcome = 'done' AND action.leave_type = code
    ), 0)::integer
    FROM leave_type LEFT JOIN leave_allowance AS allowed
        ON allowed.leave_type = code AND allowed.year = %(year)s
    ORDER BY code
"""


@dataclass(frozen=True)
class Calendar:
    """A company's days."""

    today: date  # where the company is
    work_week: frozenset[int]  # 1 is Monday
    holidays: frozenset[date]


@dataclass(frozen=True)
class Balance:
    """One type of leave in one year, for one person."""

    code: str
    label: str
    allowance: int
    used: int  # recorded, not only asked for

    @property
    def remaining(self) -> int:
        """Below zero if the allowance was cut after leave was recorded."""
        return self.allowance - self.used


async def lock_person(connection: AsyncConnection, company_id: UUID, person_no: int) -> None:
    """Wait until no other transaction works on this person's leave. It ends with this one."""
    await connection.execute(_LOCK, [f"{company_id}/{person_no}"])


async def read_calendar(connection: AsyncConnection) -> Calendar:
    """Read the calendar of the session's company."""
    row = await (await connection.execute(_CALENDAR)).fetchone()
    if row is None:
        msg = "The company does not exist"
        raise LookupError(msg)
    today, work_week, holidays = row
    return Calendar(today, frozenset(work_week), frozenset(holidays))


async def read_balances(connection: AsyncConnection, year: int) -> list[Balance]:
    """Read every type of leave for the session's person."""
    found = await connection.execute(_BALANCES, {"year": year})
    return [Balance(*row) for row in await found.fetchall()]


async def read_remaining(
    connection: AsyncConnection, leave_type: str, years: Iterable[int]
) -> dict[int, int]:
    """Return the days left of one type, for each year."""
    return {
        year: next(
            balance.remaining
            for balance in await read_balances(connection, year)
            if balance.code == leave_type
        )
        for year in years
    }
