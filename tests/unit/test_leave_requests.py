"""The requests are complete, and judging a result can go both ways."""

from __future__ import annotations

from datetime import date
from typing import Any

import pytest

from proofs.leave import Leave, Request, find_mistake, load

DAY, LATER = date(2027, 5, 3), date(2027, 7, 12)
ONE = Request("one", "?", (Leave("annual", DAY, (DAY,)),), ask_back=False, checked_by="")
TWO = Request(
    "two",
    "?",
    (*ONE.leave, Leave("sick", LATER, (LATER, date(2027, 7, 13)))),
    ask_back=False,
    checked_by="",
)
UNCLEAR = Request("unclear", "?", (), ask_back=True, checked_by="")
QUESTION = Request("question", "?", (), ask_back=False, checked_by="")


def _proposal(
    first: date, last: date, leave_type: str = "annual", *, left_out: bool = False
) -> Any:  # noqa: ANN401
    leave = {"leave_type": leave_type, "starts_on": f"{first}", "ends_on": f"{last}"}
    return "proposal", {"leave": leave, "left_out": left_out}


@pytest.mark.parametrize(
    ("request_", "result", "mistake"),
    [
        (ONE, _proposal(DAY, DAY), None),
        (ONE, _proposal(DAY, LATER), "wrong dates"),
        (ONE, _proposal(DAY, DAY, "sick"), "wrong type"),
        (ONE, _proposal(DAY, DAY, left_out=True), "but nothing was"),
        (ONE, ("needs_details", {}), "no proposal"),
        (TWO, _proposal(DAY, DAY, left_out=True), None),
        (TWO, _proposal(LATER, date(2027, 7, 13), "sick", left_out=True), None),
        (TWO, _proposal(DAY, DAY), "does not say"),
        (UNCLEAR, ("needs_details", {}), None),
        (UNCLEAR, ("not_found", {}), "no question back"),
        (UNCLEAR, _proposal(DAY, DAY), "nobody asked"),
        (QUESTION, ("answer", {}), None),
        (QUESTION, _proposal(DAY, DAY), "nobody asked"),
    ],
)
def test_a_result_is_right_or_named_wrong(
    request_: Request, result: tuple[str, dict[str, Any]], mistake: str | None
) -> None:
    found = find_mistake(request_, *result)
    assert found is None if mistake is None else mistake in (found or "")


def test_every_request_has_one_expected_outcome() -> None:
    today, requests = load()
    assert len({request.id for request in requests}) == len(requests) >= 10
    for request in requests:
        assert not (request.leave and request.ask_back), request.id
        for leave in request.leave:
            assert leave.starts_on <= min(leave.ends_on), request.id
            assert abs((leave.starts_on - today).days) < 366, request.id
