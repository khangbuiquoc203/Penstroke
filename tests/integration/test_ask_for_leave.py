"""From a message that asks for leave to a stored proposal. Code writes every sentence about it."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, Any

import pytest
from psycopg.types.json import Jsonb

from penstroke.agent_worker import store
from penstroke.core.database import run
from penstroke.model_gateway.scripted import answer, leave_request, understanding
from tests.asking import ask, count_waiting, end_waiting, model, read_result, work
from tests.handbooks import publish_folder, write
from tests.leave import (
    YEAR,
    add_company_with_leave,
    add_proposal,
    add_recorded,
    change,
    day,
    outcomes,
    rows,
)

if TYPE_CHECKING:
    from pathlib import Path
    from uuid import UUID

    from penstroke.model_gateway.gateway import Request
    from proofs.throwaway import Database

REQUEST = "Please request vacation for me from Monday to Wednesday."
REQUESTS = "leave_request"
WANTED: dict[str, object] = {
    "type_words": "vacation",
    "leave_type": "annual",
    "starts_on": f"{day(0)}",
    "ends_on": f"{day(2)}",
}


@pytest.fixture
def clef(database: Database, tmp_path: Path) -> UUID:
    """Return a company with a handbook and leave."""
    company_id = add_company_with_leave(database)
    run(publish_folder(database, "clef", write(tmp_path, vacation="Everyone gets 10 days.")))
    return company_id


def _leave(*, left_out: bool = False, wanted: dict[str, object] = WANTED) -> str:
    return leave_request(**wanted, several_periods=left_out)


def test_a_request_becomes_a_proposal_and_nothing_is_recorded(
    database: Database, clef: UUID
) -> None:
    turn = ask(database, clef, REQUEST)
    work(database, model(_leave(), intent=REQUESTS))
    result = read_result(database, turn)
    ((proposal_id, turn_id),) = rows(database, "SELECT proposal_id, turn_id FROM proposal")
    assert turn_id == turn.who.turn_id
    assert result is not None
    assert (result.kind, result.content["proposal_id"]) == ("proposal", str(proposal_id))
    assert result.content["left_out"] is False
    assert outcomes(database) == []
    assert rows(database, "SELECT FROM decision") == []


def test_what_was_left_out_is_kept(database: Database, clef: UUID) -> None:
    turn = ask(database, clef, f"{REQUEST} And the same in May.")
    work(database, model(_leave(left_out=True), intent=REQUESTS))
    result = read_result(database, turn)
    assert result is not None
    assert result.content["left_out"] is True
    assert len(rows(database, "SELECT FROM proposal")) == 1


@pytest.mark.parametrize(
    ("message", "form", "asked_for"),
    [
        ("Vacation in spring", {"leave_type": "annual"}, ["first and the last day"]),
        ("Vacation in spring", WANTED, ["first and the last day"]),  # the model guessed the days
        ("Off from the 4th", WANTED | {"leave_type": None}, ["Which type"]),
        ("I need some time off", {}, ["Which type", "first and the last day"]),
    ],
)
def test_what_is_missing_is_asked_for(
    database: Database, clef: UUID, message: str, form: dict[str, object], asked_for: list[str]
) -> None:
    turn = ask(database, clef, message)
    work(database, model(leave_request(**({"type_words": "vacation"} | form)), intent=REQUESTS))
    result = read_result(database, turn)
    assert result is not None
    assert result.kind == "needs_details"
    parts = ["Which type", "first and the last day"]
    assert [part for part in parts if part in result.content["question_back"]] == asked_for
    assert rows(database, "SELECT FROM proposal") == []


@pytest.mark.parametrize(
    ("changes", "expected"),
    [
        ({"leave_type": "parental"}, "Which type of leave do you mean: Vacation or Sick leave?"),
        ({"ends_on": f"{day(-7)}"}, "The last day would be before the first day"),
        ({"ends_on": f"{day(400)}"}, "at most 366 days"),
        ({"starts_on": f"{day(5)}", "ends_on": f"{day(6)}"}, "no working day"),
    ],
)
def test_an_impossible_request_is_explained_by_code(
    database: Database, clef: UUID, changes: dict[str, str], expected: str
) -> None:
    turn = ask(database, clef, "Vacation from the 4th on, please.")
    work(database, model(_leave(wanted=WANTED | changes), intent=REQUESTS))
    result = read_result(database, turn)
    assert result is not None
    assert result.kind == "needs_details"
    assert expected in result.content["question_back"]
    assert rows(database, "SELECT FROM proposal") == []


@pytest.mark.parametrize("bad", ["next Monday", "2027-02-30", "0027-01-04", ""])
def test_a_date_that_is_none_uses_the_one_retry(database: Database, clef: UUID, bad: str) -> None:
    turn = ask(database, clef, REQUEST)
    work(database, model(_leave(wanted=WANTED | {"starts_on": bad}), _leave(), intent=REQUESTS))
    result = read_result(database, turn)
    assert result is not None
    assert result.kind == "proposal"
    assert [call["purpose"] for call in result.usage["calls"]][-1] == "leave_retry"


def test_a_second_failure_asks_for_everything(database: Database, clef: UUID) -> None:
    turn = ask(database, clef, REQUEST)
    work(database, model(leave_request(starts_on="2027-01-04"), "no JSON", intent=REQUESTS))
    result = read_result(database, turn)
    assert result is not None
    assert result.kind == "needs_details"
    assert "Which type of leave do you want" in result.content["question_back"]
    assert rows(database, "SELECT FROM proposal") == []


def test_a_type_that_nobody_named_is_never_proposed(database: Database, clef: UUID) -> None:
    turn = ask(database, clef, "Book Monday to Wednesday for me.")
    guess = leave_request(**WANTED)
    work(database, model(guess, guess, intent=REQUESTS))
    result = read_result(database, turn)
    assert result is not None
    assert result.kind == "needs_details"
    assert rows(database, "SELECT FROM proposal") == []


def test_a_question_that_was_taken_for_a_request_is_answered(
    database: Database, clef: UUID
) -> None:
    turn = ask(database, clef, "How many days does everyone get?")
    replies = (leave_request(asks_for_leave=False), answer(("Everyone gets 10 days.", ["S1"])))
    work(database, model(*replies, intent=REQUESTS))
    result = read_result(database, turn)
    assert result is not None
    assert result.kind == "answer"


def test_a_request_is_read_with_a_calendar_and_without_the_handbook(
    database: Database, clef: UUID
) -> None:
    ask(database, clef, "Please request vacation for me from tomorrow.")
    asked = model(_leave(), intent=REQUESTS)
    work(database, asked)
    reading = asked.requests[-1]
    ((today, tomorrow),) = rows(database, "SELECT current_date, current_date + 1")
    assert f"{today:%A} {today.day} {today:%B} = {today}" in reading.facts
    assert f'"tomorrow" in the message is {tomorrow:%A}, {tomorrow}.' in reading.facts
    assert "annual (Vacation), sick (Sick leave)" in reading.facts
    assert "Everyone gets 10 days" not in reading.data


def test_the_daily_limit_is_told_with_the_next_day(database: Database, clef: UUID) -> None:
    for _ in range(5):
        add_proposal(database, clef)
    turn = ask(database, clef, REQUEST)
    work(database, model(_leave(), intent=REQUESTS))
    result = read_result(database, turn)
    ((tomorrow,),) = rows(database, "SELECT (now() AT TIME ZONE 'UTC')::date + 1")
    assert result is not None
    assert (result.kind, result.content["next_possible_on"]) == ("limit_reached", f"{tomorrow}")


def test_a_turn_that_starts_again_gets_its_stored_proposal_back(
    database: Database, clef: UUID, monkeypatch: pytest.MonkeyPatch
) -> None:
    turn = ask(database, clef, REQUEST)

    async def crash(*_: Any) -> None:  # noqa: ANN401
        raise OSError

    with monkeypatch.context() as patched:
        patched.setattr(store, "save", crash)
        work(database, model(_leave(), intent=REQUESTS))
    assert read_result(database, turn) is None
    ((first,),) = rows(database, "SELECT proposal_id FROM proposal")
    end_waiting(database)
    work(database, model(_leave(wanted=WANTED | {"leave_type": "sick"}), intent=REQUESTS))
    result = read_result(database, turn)
    assert result is not None
    assert result.content["proposal_id"] == str(first)
    assert rows(database, "SELECT leave_type FROM proposal") == [("annual",)]
    assert count_waiting(database) == 0


def test_the_next_message_can_refer_to_the_proposal(database: Database, clef: UUID) -> None:
    turn = ask(database, clef, REQUEST)
    work(database, model(_leave(), intent=REQUESTS))
    ask(database, clef, "Until Friday instead.", conversation_id=turn.conversation_id)
    later = model(answer(kind="not_found"))
    work(database, later)
    data = json.loads(later.requests[-1].data.split("\n", 1)[1])
    told = data["conversation"][0]["reply"]
    assert f"annual, {day(0)} to {day(2)}" in told


# The person's own balance


def _needs_balance(request: Request) -> str:
    assert f"annual: 8 of 10 days left in {YEAR - 1}" in request.facts
    return answer(("Everyone gets 10 days.", ["S1"]))


def test_the_balance_is_shown_by_code_when_it_matters(database: Database, clef: UUID) -> None:
    change(database, "UPDATE leave_allowance SET year = year - 1")
    add_recorded(database, clef, days_by_year=Jsonb({YEAR - 1: 2}))
    turn = ask(database, clef, "How many days do I have left?")
    work(database, model(_needs_balance, understood=understanding(needs_balance=True)))
    result = read_result(database, turn)
    assert result is not None
    assert result.kind == "answer"
    assert result.content["balance"] == {
        "year": YEAR - 1,
        "balances": [
            {"code": "annual", "label": "Vacation", "allowance": 10, "used": 2, "remaining": 8},
            {"code": "sick", "label": "Sick leave", "allowance": 0, "used": 0, "remaining": 0},
        ],
    }


def test_a_balance_from_earlier_is_never_repeated_from_memory(
    database: Database, clef: UUID
) -> None:
    change(database, "UPDATE leave_allowance SET year = year - 1")
    reply = answer(("Everyone gets 10 days.", ["S1"]))
    first = ask(database, clef, "How many days do I have left?")
    work(database, model(reply, understood=understanding(needs_balance=True)))
    add_recorded(database, clef, days_by_year=Jsonb({YEAR - 1: 2}))
    second = ask(database, clef, "And now?", conversation_id=first.conversation_id)
    work(database, model(reply))  # this time the model does not ask for it
    before, after = read_result(database, first), read_result(database, second)
    assert before is not None
    assert after is not None
    left = [result.content["balance"]["balances"][0]["remaining"] for result in (before, after)]
    assert left == [10, 8]


def test_the_balance_is_not_looked_up_without_need(database: Database, clef: UUID) -> None:
    turn = ask(database, clef, "How many days does everyone get?")

    def look(request: Request) -> str:
        assert "days left" not in request.facts
        return answer(("Everyone gets 10 days.", ["S1"]))

    work(database, model(look))
    result = read_result(database, turn)
    assert result is not None
    assert "balance" not in result.content
