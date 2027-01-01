"""The card and the decision, as a browser sees them."""

from __future__ import annotations

import asyncio
import re
from typing import TYPE_CHECKING, Any
from uuid import UUID, uuid4

import pytest

from penstroke.core.database import run
from tests.browsing import Visitor, run_front_door
from tests.leave import (
    YEAR,
    act,
    add_company_with_leave,
    add_decision,
    add_proposal,
    add_recorded,
    change,
    day,
    rows,
)

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable

    from starlette.types import ASGIApp

    from proofs.throwaway import Database
    from tests.leave import Stored


@pytest.fixture
def clef(database: Database) -> UUID:
    """Return a company. Its neighbour has the same people."""
    add_company_with_leave(database, "other")
    return add_company_with_leave(database)


def _visit[Result](
    database: Database,
    steps: Callable[[Visitor], Awaitable[Result]],
    person_no: int = 1,
    company: str = "clef",
) -> Result:
    async def go() -> Result:
        async with run_front_door(database) as app:
            return await steps(_signed_in(app, person_no, company))

    return run(go())


def _signed_in(app: ASGIApp, person_no: int = 1, company: str = "clef") -> Visitor:
    visitor = Visitor(app, company)
    visitor.sign_in_as(person_no, company)
    return visitor


def _card(database: Database, stored: Stored) -> str:
    async def steps(visitor: Visitor) -> str:
        page = await visitor.get(f"/proposals/{stored.id}")
        assert page.status_code == 200
        return page.text

    return _visit(database, steps)


def _decide(database: Database, stored: Stored, **changes: Any) -> int:  # noqa: ANN401
    async def steps(visitor: Visitor) -> int:
        body = {"verdict": "approve", "content_hash": stored.hash.hex()} | changes
        return (await visitor.post(f"/proposals/{stored.id}/decision", body)).status_code

    return _visit(database, steps)


def _status(card: str) -> str:
    (status,) = re.findall(r'data-status="([a-z]+)"', card)
    return str(status)


def test_the_card_shows_exactly_what_would_be_recorded(database: Database, clef: UUID) -> None:
    stored = add_proposal(
        database,
        clef,
        starts_on=day(280),
        ends_on=day(310),
        days_by_year={YEAR: 7, YEAR + 1: 4},
        remaining_before={YEAR: 9, YEAR + 1: 20},
    )
    card = _card(database, stored)
    text = " ".join(re.sub(r"<[^>]+>", " ", card).split())
    assert "Vacation" in text
    for date in (day(280), day(310)):
        assert f"{date:%A}, {date.day} {date:%B %Y}" in text
    assert f"{YEAR} 7 9 2" in text, "days, and the balance before and after"
    assert f"{YEAR + 1} 4 20 16" in text
    assert "Nothing is recorded until you confirm" in text
    assert re.search(r"23 hours|24 hours", text)
    assert _status(card) == "proposed"
    assert f'data-hash="{stored.hash.hex()}"' in card
    buttons = re.findall(r"<button([^>]*)>\s*(\w+)", card)
    assert [name for _, name in buttons] == ["Reject", "Confirm"]
    same = {re.sub(r'data-verdict="\w+"', "", attributes) for attributes, _ in buttons}
    assert len(same) == 1, "neither button is pushed forward"


def test_what_the_model_stored_does_not_reach_the_card(database: Database, clef: UUID) -> None:
    stored = add_proposal(database, clef)

    async def steps(visitor: Visitor) -> str:
        sent = (await visitor.ask("Three days off")).json()
        change(
            database,
            "INSERT INTO turn_result SELECT company_id, person_no, turn_id, 'proposal',"
            " jsonb_build_object('proposal_id', %s::text, 'leave', %s::text), '{}' FROM turn",
            str(stored.id),
            "ONE HOUR ONLY",
        )
        page = await visitor.get(f"/conversations/{sent['conversation_id']}")
        turn = await visitor.get(f"/turns/{sent['turn_id']}")
        assert "Vacation" in turn.text
        return page.text

    page = _visit(database, steps)
    assert "ONE HOUR ONLY" not in page
    assert _status(page) == "proposed"
    assert "Vacation" in page


@pytest.mark.parametrize(
    ("flag", "warning"),
    [
        ("over_balance", "more days than you have left"),
        ("uses_most_of_balance", "more than half"),
        ("starts_in_past", "already past"),
        ("long_absence", "long absence"),
    ],
)
def test_each_flag_has_a_warning(database: Database, clef: UUID, flag: str, warning: str) -> None:
    plain = _card(database, add_proposal(database, clef))
    assert 'class="warning"' not in plain
    flagged = _card(database, add_proposal(database, clef, flags=[flag]))
    assert flagged.count('class="warning"') == 1
    assert warning in flagged


def test_confirming_saves_the_decision_and_its_job(database: Database, clef: UUID) -> None:
    stored = add_proposal(database, clef)
    assert _decide(database, stored) == 202
    assert rows(database, "SELECT verdict, decided_by, content_hash FROM decision") == [
        ("approve", 1, stored.hash)
    ]
    assert rows(
        database,
        "SELECT company_id, person_no, proposal_id, decision_id = (SELECT decision_id"
        " FROM decision) FROM action_queue",
    ) == [(clef, 1, stored.id, True)]
    assert _status(_card(database, stored)) == "approved"
    act(database)
    card = _card(database, stored)
    assert _status(card) == "done"
    assert "<button" not in card


def test_rejecting_queues_nothing(database: Database, clef: UUID) -> None:
    stored = add_proposal(database, clef)
    assert _decide(database, stored, verdict="reject") == 202
    assert rows(database, "SELECT FROM action_queue") == []
    card = _card(database, stored)
    assert _status(card) == "rejected"
    assert "<button" not in card
    assert _decide(database, stored) == 409
    assert rows(database, "SELECT FROM action_queue") == []


def test_a_decision_is_refused_when_decided_expired_or_different(
    database: Database, clef: UUID
) -> None:
    decided = add_proposal(database, clef)
    assert [_decide(database, decided) for _ in range(2)] == [202, 409]
    different = add_proposal(database, clef)
    assert _decide(database, different, content_hash="0" * 64) == 409
    expired = add_proposal(database, clef)
    change(database, "UPDATE proposal SET expires_at = now() WHERE proposal_id = %s", expired.id)
    assert _decide(database, expired) == 409
    assert _status(_card(database, expired)) == "expired"
    assert len(rows(database, "SELECT FROM decision")) == 1


def test_confirming_and_rejecting_at_once_gives_one_decision(
    database: Database, clef: UUID
) -> None:
    stored = add_proposal(database, clef)

    async def steps(visitor: Visitor) -> list[int]:
        replies = await asyncio.gather(
            *(
                visitor.post(
                    f"/proposals/{stored.id}/decision",
                    {"verdict": verdict, "content_hash": stored.hash.hex()},
                )
                for verdict in ["approve", "reject"] * 4
            )
        )
        return [reply.status_code for reply in replies]

    assert sorted(_visit(database, steps)) == [202] + [409] * 7
    ((verdict,),) = rows(database, "SELECT verdict FROM decision")
    assert len(rows(database, "SELECT FROM action_queue")) == (verdict == "approve")


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"verdict": "approve"},
        {"verdict": "maybe", "content_hash": "0" * 64},
        {"verdict": "approve", "content_hash": "short"},
        {"verdict": "approve", "content_hash": "0" * 64, "person_no": 2},
    ],
    ids=str,
)
def test_a_wrong_decision_is_refused(database: Database, clef: UUID, body: dict[str, Any]) -> None:
    stored = add_proposal(database, clef)

    async def steps(visitor: Visitor) -> int:
        return (await visitor.post(f"/proposals/{stored.id}/decision", body)).status_code

    assert _visit(database, steps) == 400
    assert rows(database, "SELECT FROM decision") == []


@pytest.mark.parametrize(("person_no", "company"), [(2, "clef"), (1, "other")])
def test_others_see_and_decide_nothing(
    database: Database, clef: UUID, person_no: int, company: str
) -> None:
    stored = add_proposal(database, clef)

    async def steps(visitor: Visitor) -> None:
        body = {"verdict": "approve", "content_hash": stored.hash.hex()}
        for proposal_id in (stored.id, uuid4()):
            assert (await visitor.get(f"/proposals/{proposal_id}")).status_code == 404
            reply = await visitor.post(f"/proposals/{proposal_id}/decision", body)
            assert reply.status_code == 404

    _visit(database, steps, person_no, company)
    assert rows(database, "SELECT FROM decision") == []


def test_a_decision_needs_the_request_token(database: Database, clef: UUID) -> None:
    stored = add_proposal(database, clef)

    async def steps(visitor: Visitor) -> int:
        visitor.request_token = "guessed"  # noqa: S105
        body = {"verdict": "approve", "content_hash": stored.hash.hex()}
        return (await visitor.post(f"/proposals/{stored.id}/decision", body)).status_code

    assert _visit(database, steps) == 403
    assert rows(database, "SELECT FROM decision") == []


@pytest.mark.parametrize(
    ("cause", "text"),
    [
        ("DELETE FROM leave_allowance", "did not have enough days left"),
        ("UPDATE employee SET active_until = current_date - 1", "not listed as working"),
        ("UPDATE company SET work_week = '{1}'", "days in this request are no longer right"),
        ("UPDATE proposal SET expires_at = created_at", "time to decide was over"),
        ("UPDATE decision SET verdict = 'reject'", "no valid confirmation"),
        (None, "already have leave"),
    ],
)
def test_a_refusal_gives_its_reason(
    database: Database, clef: UUID, cause: str | None, text: str
) -> None:
    stored = add_proposal(database, clef)
    add_decision(database, stored)
    if cause:
        change(database, cause)
    else:
        add_recorded(database, clef, starts_on=day(0), ends_on=day(0))
    act(database)
    card = _card(database, stored)
    assert _status(card) == "refused"
    assert text in card
    assert "Nothing was recorded" in card


def test_a_limit_and_a_balance_are_shown_from_stored_values(database: Database, clef: UUID) -> None:
    assert clef

    async def steps(visitor: Visitor) -> list[str]:
        pages = []
        for kind, content in (
            ("limit_reached", '{"next_possible_on": "2027-01-05"}'),
            (
                "not_found",
                '{"reason": "no_answer", "balance": {"year": 2027, "balances": [{"label":'
                ' "Vacation", "allowance": 15, "remaining": 12}]}}',
            ),
        ):
            sent = (await visitor.ask("?")).json()
            change(
                database,
                "INSERT INTO turn_result SELECT company_id, person_no, turn_id, %s, %s, '{}'"
                " FROM turn WHERE turn_id = %s",
                kind,
                content,
                sent["turn_id"],
            )
            pages.append((await visitor.get(f"/turns/{sent['turn_id']}")).text)
        return pages

    limit, balance = _visit(database, steps)
    assert "5 January 2027" in limit
    assert "Vacation: 12 of 15 days left" in " ".join(balance.split())
