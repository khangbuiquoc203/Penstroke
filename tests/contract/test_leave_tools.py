"""The two leave tools: what they return, what they store, and what they refuse."""

from __future__ import annotations

import asyncio
from datetime import UTC, date, datetime, timedelta
from typing import TYPE_CHECKING, Any
from uuid import UUID

import psycopg
import pytest

from penstroke.core.database import run
from penstroke.core.hashing import ProposalContent, content_hash
from penstroke.tools_server.leave import find_flags
from proofs.serving import issuer, run_tools_server
from tests.leave import (
    YEAR,
    add_company_with_leave,
    add_recorded,
    change,
    day,
    new_turn,
    rows,
)
from tests.sample_data import add

if TYPE_CHECKING:
    from mcp.types import CallToolResult

    from penstroke.core.credential import TurnIdentity
    from proofs.throwaway import Database

THREE_DAYS = {"leave_type": "annual", "starts_on": f"{day(0)}", "ends_on": f"{day(2)}"}


@pytest.fixture
def clef(database: Database) -> UUID:
    """Return a company. Its neighbour has the same people and types of leave."""
    add_company_with_leave(database, "other", days=99)
    return add_company_with_leave(database)


def _call(
    database: Database, who: TurnIdentity, tool: str, *inputs: dict[str, Any]
) -> list[CallToolResult]:
    """Call a tool, with all inputs at the same time."""

    async def go() -> list[CallToolResult]:
        async with (
            run_tools_server(database.url("tools_server")) as server,
            server.client(issuer.issue(who)) as client,
        ):
            return list(await asyncio.gather(*(client.call_tool(tool, each) for each in inputs)))

    return run(go())


def _balance(database: Database, who: TurnIdentity, **wanted: Any) -> dict[str, Any]:  # noqa: ANN401
    (result,) = _call(database, who, "get_leave_balance", wanted)
    assert not result.is_error
    found: dict[str, Any] = result.structured_content or {}
    return found


def _propose(database: Database, who: TurnIdentity, **changes: Any) -> dict[str, Any]:  # noqa: ANN401
    (result,) = _call(database, who, "propose_leave", THREE_DAYS | changes)
    assert not result.is_error
    found: dict[str, Any] = result.structured_content or {}
    return found


def test_exactly_the_three_tools_exist_and_no_input_names_a_person(
    database: Database, clef: UUID
) -> None:
    async def look() -> dict[str, dict[str, Any]]:
        async with (
            run_tools_server(database.url("tools_server")) as server,
            server.client(issuer.issue(new_turn(clef))) as client,
        ):
            return {tool.name: tool.input_schema for tool in (await client.list_tools()).tools}

    schemas = run(look())
    assert {name: set(schema["properties"]) for name, schema in schemas.items()} == {
        "search_handbook": {"query", "limit"},
        "get_leave_balance": {"year"},
        "propose_leave": {"leave_type", "starts_on", "ends_on"},
    }
    assert all(schema["additionalProperties"] is False for schema in schemas.values())


# The balance


def test_the_balance_is_the_allowance_minus_recorded_leave(database: Database, clef: UUID) -> None:
    add_recorded(database, clef)
    add_recorded(database, clef, outcome="refused", reason="overlap")
    add_recorded(database, clef, person_no=2)
    _propose(database, new_turn(clef))  # only asked for, so not used
    assert _balance(database, new_turn(clef), year=YEAR) == {
        "year": YEAR,
        "balances": [
            {"code": "annual", "label": "Vacation", "allowance": 10, "used": 2, "remaining": 8},
            {"code": "sick", "label": "Sick leave", "allowance": 0, "used": 0, "remaining": 0},
        ],
    }


def test_the_balance_is_for_the_current_year_unless_asked(database: Database, clef: UUID) -> None:
    assert _balance(database, new_turn(clef))["year"] == YEAR - 1


# Proposing


def test_a_proposal_is_stored_and_nothing_is_recorded(database: Database, clef: UUID) -> None:
    who = new_turn(clef)
    result = _propose(database, who)
    assert result["status"] == "created"
    proposal = result["proposal"]
    assert proposal["days_by_year"] == {str(YEAR): 3}
    assert proposal["remaining_before"] == {str(YEAR): 10}
    assert proposal["flags"] == []
    (row,) = rows(database, "SELECT company_id, person_no, turn_id, content_hash FROM proposal")
    assert row[:3] == (who.company_id, who.person_no, who.turn_id)
    assert row[3] == content_hash(
        ProposalContent(
            company_id=clef, person_no=1, proposal_id=UUID(proposal["proposal_id"]), kind="leave",
            leave_type="annual", starts_on=day(0), ends_on=day(2), days_by_year={YEAR: 3},
            remaining_before={YEAR: 10}, flags=[],
        )
    )  # fmt: skip
    for table in ("decision", "action", "audit_entry", "action_queue"):
        assert rows(database, f"SELECT FROM {table}") == []


def test_a_turn_has_one_proposal_even_if_the_second_differs(database: Database, clef: UUID) -> None:
    who = new_turn(clef)
    first = _propose(database, who)
    second = _propose(database, who, leave_type="sick", ends_on=f"{day(3)}")
    assert second["status"] == "already_exists"
    assert second["proposal"] == first["proposal"]


def test_eight_proposals_of_one_turn_at_once_store_one(database: Database, clef: UUID) -> None:
    inputs = [THREE_DAYS | {"ends_on": f"{day(n % 5)}"} for n in range(8)]
    results = _call(database, new_turn(clef), "propose_leave", *inputs)
    contents = [result.structured_content or {} for result in results]
    assert sorted(content["status"] for content in contents) == ["already_exists"] * 7 + ["created"]
    assert len({content["proposal"]["proposal_id"] for content in contents}) == 1
    assert len(rows(database, "SELECT FROM proposal")) == 1


def test_the_daily_limit_holds_for_each_person(database: Database, clef: UUID) -> None:
    for _ in range(5):
        assert _propose(database, new_turn(clef))["status"] == "created"
    refused = _propose(database, new_turn(clef))
    assert refused["status"] == "daily_limit"
    assert refused["proposal"] is None
    assert refused["next_possible_on"] == f"{datetime.now(UTC).date() + timedelta(days=1)}"
    assert len(rows(database, "SELECT FROM proposal")) == 5
    assert _propose(database, new_turn(clef, 2))["status"] == "created"
    # A new day.
    change(database, "UPDATE proposal SET created_at = created_at - interval '1 day'")
    assert _propose(database, new_turn(clef))["status"] == "created"


def test_the_daily_limit_holds_when_proposals_arrive_together(
    database: Database, clef: UUID
) -> None:
    change(database, "UPDATE company SET daily_proposals_per_person = 2")

    async def go() -> list[str]:
        async with run_tools_server(database.url("tools_server")) as server:

            async def propose() -> str:
                async with server.client(issuer.issue(new_turn(clef))) as client:
                    result = await client.call_tool("propose_leave", THREE_DAYS)
                    return str((result.structured_content or {})["status"])

            return await asyncio.gather(*(propose() for _ in range(8)))

    assert sorted(run(go())) == ["created"] * 2 + ["daily_limit"] * 6


@pytest.mark.parametrize(
    ("changes", "reason"),
    [
        ({"leave_type": "Vacation"}, "unknown_leave_type"),
        ({"ends_on": f"{day(-1)}"}, "end_before_start"),
        ({"ends_on": f"{day(366)}"}, "too_long"),
        ({"starts_on": f"{day(5)}", "ends_on": f"{day(6)}"}, "no_working_days"),
    ],
)
def test_an_impossible_request_stores_nothing_and_says_why(
    database: Database, clef: UUID, changes: dict[str, str], reason: str
) -> None:
    result = _propose(database, new_turn(clef), **changes)
    assert (result["status"], result["reason"], result["proposal"]) == ("invalid", reason, None)
    assert rows(database, "SELECT FROM proposal") == []


def test_the_longest_request_is_366_days(database: Database, clef: UUID) -> None:
    assert _propose(database, new_turn(clef), ends_on=f"{day(365)}")["status"] == "created"


@pytest.mark.parametrize(
    "bad",
    [
        {"person_no": 2},
        {"company_id": "other"},
        {"flags": []},
        {"days_by_year": {str(YEAR): 1}},
        {"starts_on": "next Monday"},
        {"starts_on": 1_800_000_000},
        {"starts_on": "0001-01-01"},
        {"ends_on": None},
    ],
    ids=str,
)
def test_a_wrong_input_is_refused(database: Database, clef: UUID, bad: dict[str, Any]) -> None:
    (result,) = _call(database, new_turn(clef), "propose_leave", THREE_DAYS | bad)
    assert result.is_error
    assert rows(database, "SELECT FROM proposal") == []


def test_holidays_and_the_year_end_are_counted_apart(database: Database, clef: UUID) -> None:
    with psycopg.connect(database.admin) as admin:
        add(admin, "company_holiday", company_id=clef, date=f"{day(1)}")
    assert _propose(database, new_turn(clef))["proposal"]["days_by_year"] == {str(YEAR): 2}
    over_new_year = _propose(
        database, new_turn(clef), starts_on=f"{YEAR}-12-20", ends_on=f"{YEAR + 1}-01-10"
    )["proposal"]
    assert set(over_new_year["days_by_year"]) == {str(YEAR), str(YEAR + 1)}
    assert over_new_year["remaining_before"] == {str(YEAR): 10, str(YEAR + 1): 0}


def test_more_than_the_balance_is_stored_with_its_flag(database: Database, clef: UUID) -> None:
    result = _propose(database, new_turn(clef), ends_on=f"{day(14)}")  # 11 of 10 days
    assert result["status"] == "created"
    assert result["proposal"]["flags"] == ["over_balance", "long_absence"]


TODAY = date(2027, 1, 4)


@pytest.mark.parametrize(
    ("days", "remaining", "starts_in", "expected"),
    [
        ({2027: 5}, {2027: 10}, 0, []),
        ({2027: 6}, {2027: 10}, 0, ["uses_most_of_balance"]),
        ({2027: 5}, {2027: 9}, 0, ["uses_most_of_balance"]),
        ({2027: 9}, {2027: 9}, 0, ["uses_most_of_balance"]),
        ({2027: 9}, {2027: 8}, 0, ["over_balance"]),
        ({2027: 1}, {2027: 0}, 0, ["over_balance"]),
        ({2027: 1}, {2027: -3}, 0, ["over_balance"]),
        ({2027: 1, 2028: 2}, {2027: 9, 2028: 1}, 0, ["over_balance"]),
        ({2027: 2, 2028: 2}, {2027: 3, 2028: 1}, 0, ["over_balance", "uses_most_of_balance"]),
        ({2027: 1}, {2027: 9}, -1, ["starts_in_past"]),
        ({2027: 9}, {2027: 99}, 0, []),
        ({2027: 10}, {2027: 99}, 0, ["long_absence"]),
        ({2027: 5, 2028: 5}, {2027: 99, 2028: 99}, 0, ["long_absence"]),
    ],
)
def test_each_flag_starts_exactly_at_its_limit(
    days: dict[int, int], remaining: dict[int, int], starts_in: int, expected: list[str]
) -> None:
    assert find_flags(days, remaining, TODAY + timedelta(days=starts_in), TODAY) == expected
