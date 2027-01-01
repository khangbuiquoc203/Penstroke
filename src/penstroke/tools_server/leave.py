"""A person's leave: how much is left, and proposals for more. Nothing here records leave."""

from __future__ import annotations

from datetime import date, datetime
from typing import TYPE_CHECKING, Annotated, Literal
from uuid import UUID, uuid4

from psycopg.rows import class_row
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field

from penstroke.core.balance import lock_person, read_balances, read_calendar, read_remaining
from penstroke.core.hashing import ProposalContent, content_hash
from penstroke.core.leave import EARLIEST, LATEST, MOST_DAYS, working_days_by_year

if TYPE_CHECKING:
    from collections.abc import Mapping

    from psycopg import AsyncConnection

    from penstroke.core.balance import Calendar
    from penstroke.core.credential import TurnIdentity
    from penstroke.core.database import Database

Flag = Literal["over_balance", "uses_most_of_balance", "starts_in_past", "long_absence"]
Reason = Literal["unknown_leave_type", "end_before_start", "too_long", "no_working_days"]

_LONG_ABSENCE = 10  # working days

_STORED = """
    SELECT proposal_id, leave_type, starts_on, ends_on, days_by_year, remaining_before, flags,
        expires_at
    FROM proposal WHERE turn_id = %s
"""

# Tomorrow where the company is, if the person has used up today.
_LIMIT = """
    SELECT day + 1 FROM company,
        LATERAL (SELECT (now() AT TIME ZONE time_zone)::date AS day) AS today
    WHERE daily_proposals_per_person <= (
        SELECT count(*) FROM proposal WHERE created_at >= day::timestamp AT TIME ZONE time_zone
    )
"""

_STORE = """
    INSERT INTO proposal (
        company_id, person_no, proposal_id, turn_id, kind, leave_type, starts_on, ends_on,
        days_by_year, remaining_before, flags, content_hash
    ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
"""


class _Input(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class BalanceInput(_Input):
    """What the model may send. It cannot name a person."""

    year: Annotated[
        int | None,
        Field(ge=EARLIEST.year, le=LATEST.year, description="The current year if left out"),
    ] = None


class LeaveLeft(BaseModel):
    """One type of leave."""

    code: str
    label: str
    allowance: int
    used: int
    remaining: int


class BalanceResult(BaseModel):
    """Every type of leave in one year."""

    year: int
    balances: list[LeaveLeft]


_Day = Annotated[date, Field(ge=EARLIEST, le=LATEST)]


class ProposeInput(_Input):
    """What the model may send. It cannot name a person, a turn, or a number of days."""

    leave_type: Annotated[str, Field(max_length=100, description="The code of the leave type")]
    starts_on: Annotated[_Day, Field(description="The first day of leave")]
    ends_on: Annotated[_Day, Field(description="The last day of leave")]


class Proposal(BaseModel):
    """A stored proposal. Nobody can change it."""

    proposal_id: UUID
    leave_type: str
    starts_on: date
    ends_on: date
    days_by_year: dict[int, int]
    remaining_before: dict[int, int]
    flags: list[Flag]
    expires_at: datetime


class ProposeResult(BaseModel):
    """What happened. No status means that leave was recorded."""

    status: Literal["created", "already_exists", "daily_limit", "invalid"]
    proposal: Proposal | None = None
    reason: Reason | None = None  # only for `invalid`
    next_possible_on: date | None = None  # only for `daily_limit`


async def get_leave_balance(
    database: Database, who: TurnIdentity, wanted: BalanceInput
) -> BalanceResult:
    """Return what the person has left in one year."""
    async with database.session(who.company_id, who.person_no) as connection:
        year = wanted.year or (await read_calendar(connection)).today.year
        found = await read_balances(connection, year)
    return BalanceResult(
        year=year,
        balances=[
            LeaveLeft(
                code=balance.code,
                label=balance.label,
                allowance=balance.allowance,
                used=balance.used,
                remaining=balance.remaining,
            )
            for balance in found
        ],
    )


async def propose_leave(
    database: Database, who: TurnIdentity, wanted: ProposeInput
) -> ProposeResult:
    """Store a proposal, or return the one that this turn already has."""
    async with database.session(who.company_id, who.person_no) as connection:
        # Two proposals of one person at the same moment would both be under the daily limit.
        await lock_person(connection, who.company_id, who.person_no)
        if (stored := await _find(connection, who.turn_id)) is not None:
            return ProposeResult(status="already_exists", proposal=stored)
        calendar = await read_calendar(connection)
        days = await _count_days(connection, wanted, calendar)
        if isinstance(days, str):
            return ProposeResult(status="invalid", reason=days)
        if (tomorrow := await _limit_reached_until(connection)) is not None:
            return ProposeResult(status="daily_limit", next_possible_on=tomorrow)
        remaining = await read_remaining(connection, wanted.leave_type, days)
        flags = find_flags(days, remaining, wanted.starts_on, calendar.today)
        await _store(connection, who, wanted, days, remaining, flags)
        return ProposeResult(status="created", proposal=await _find(connection, who.turn_id))


def find_flags(
    days: Mapping[int, int], remaining: Mapping[int, int], starts_on: date, today: date
) -> list[Flag]:
    """Return what the person should notice before confirming."""
    flags: list[Flag] = []
    if any(days[year] > remaining[year] for year in days):
        flags.append("over_balance")
    if any(remaining[year] / 2 < days[year] <= remaining[year] for year in days):
        flags.append("uses_most_of_balance")
    if starts_on < today:
        flags.append("starts_in_past")
    if sum(days.values()) >= _LONG_ABSENCE:
        flags.append("long_absence")
    return flags


async def _find(connection: AsyncConnection, turn_id: UUID) -> Proposal | None:
    cursor = connection.cursor(row_factory=class_row(Proposal))
    await cursor.execute(_STORED, [turn_id])
    return await cursor.fetchone()


async def _count_days(
    connection: AsyncConnection, wanted: ProposeInput, calendar: Calendar
) -> dict[int, int] | Reason:
    """Return the working days for each year, or why there cannot be a proposal."""
    known = await connection.execute("SELECT FROM leave_type WHERE code = %s", [wanted.leave_type])
    if await known.fetchone() is None:
        return "unknown_leave_type"
    if wanted.ends_on < wanted.starts_on:
        return "end_before_start"
    if (wanted.ends_on - wanted.starts_on).days >= MOST_DAYS:
        return "too_long"
    days = working_days_by_year(
        wanted.starts_on, wanted.ends_on, calendar.work_week, calendar.holidays
    )
    return days or "no_working_days"


async def _limit_reached_until(connection: AsyncConnection) -> date | None:
    row = await (await connection.execute(_LIMIT)).fetchone()
    return row[0] if row else None


async def _store(  # noqa: PLR0913, PLR0917 (each one is part of what is stored)
    connection: AsyncConnection,
    who: TurnIdentity,
    wanted: ProposeInput,
    days: dict[int, int],
    remaining: dict[int, int],
    flags: list[Flag],
) -> None:
    content = ProposalContent(
        company_id=who.company_id,
        person_no=who.person_no,
        proposal_id=uuid4(),
        kind="leave",
        leave_type=wanted.leave_type,
        starts_on=wanted.starts_on,
        ends_on=wanted.ends_on,
        days_by_year=days,
        remaining_before=remaining,
        flags=flags,
    )
    await connection.execute(
        _STORE,
        [
            content.company_id, content.person_no, content.proposal_id, who.turn_id, content.kind,
            content.leave_type, content.starts_on, content.ends_on, Jsonb(content.days_by_year),
            Jsonb(content.remaining_before), list(content.flags), content_hash(content),
        ],
    )  # fmt: skip
