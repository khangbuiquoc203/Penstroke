"""Counts today's questions, in the time zone where the company is."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from datetime import date

    from psycopg import AsyncConnection

    from penstroke.front_door.session import Session

_TODAY = """
    SELECT daily_questions, daily_questions_per_person, day,
        day::timestamp AT TIME ZONE time_zone AS midnight,
        ceil(extract(epoch FROM (day + 1)::timestamp AT TIME ZONE time_zone - now()))::integer
    FROM company, LATERAL (SELECT (now() AT TIME ZONE time_zone)::date AS day) AS today
"""


_LOCK = "SELECT questions FROM company_usage WHERE day = %s FOR UPDATE"


class LimitReachedError(Exception):
    """No more questions today, for this person or this company."""

    def __init__(self, seconds: int) -> None:
        super().__init__()
        self.seconds = seconds  # until midnight


class NoCompanyError(Exception):
    """The address is served, but the company was never set up in the database."""


@dataclass(frozen=True)
class Today:
    """One company's day, with its counter locked until the transaction ends."""

    day: date
    asked: int  # by the whole company
    asked_by_person: int
    most: int
    most_per_person: int
    seconds_left: int

    def check(self) -> None:
        """Raise LimitReachedError if one more question would be too many."""
        if self.asked >= self.most or self.asked_by_person >= self.most_per_person:
            raise LimitReachedError(self.seconds_left)


async def lock_today(connection: AsyncConnection, who: Session) -> Today:
    """Lock the company's counter, then count. Questions that arrive together wait here."""
    found = await connection.execute(_TODAY)
    row = await found.fetchone()
    if row is None:
        raise NoCompanyError
    most, most_per_person, day, midnight, seconds_left = row
    await connection.execute(
        "INSERT INTO company_usage (company_id, day, questions) VALUES (%s, %s, 0)"
        " ON CONFLICT DO NOTHING",
        [who.company_id, day],
    )
    found = await connection.execute(_LOCK, [day])
    ((asked,),) = await found.fetchall()
    found = await connection.execute("SELECT count(*) FROM turn WHERE created_at >= %s", [midnight])
    ((asked_by_person,),) = await found.fetchall()
    return Today(day, asked, asked_by_person, most, most_per_person, seconds_left)


async def count_one(connection: AsyncConnection, today: Today) -> None:
    """Add one question to the locked counter."""
    await connection.execute(
        "UPDATE company_usage SET questions = questions + 1 WHERE day = %s", [today.day]
    )
