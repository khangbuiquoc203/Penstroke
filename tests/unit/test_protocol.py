"""The approval protocol holds in every order of events, and each check can fail.

The removals and their results come from section 13 of docs/architecture.md.
"""

from __future__ import annotations

import pytest

from proofs.protocol.model import ALL, Limits, Protection, Violation, check

UNIQUE_ACTION = Protection.UNIQUE_ACTION
ACTION_LEASE = Protection.ACTION_LEASE
ACT_AND_FINISH = Protection.ACT_AND_FINISH_TOGETHER


def test_no_order_of_events_breaks_the_protocol() -> None:
    result = check(ALL, Limits(crashes=3, attempts=4))
    assert result.violation is None
    assert result.states > 1_000


def test_an_operator_who_tries_again_is_part_of_the_check() -> None:
    without = check(ALL, Limits(crashes=3, attempts=4, retries=0))
    assert check(ALL, Limits(crashes=3, attempts=4)).states > without.states


@pytest.mark.parametrize(
    "removed",
    [
        {UNIQUE_ACTION},
        {ACTION_LEASE},
        {ACT_AND_FINISH},
        {ACTION_LEASE, ACT_AND_FINISH},
    ],
)
def test_the_action_has_backup_protections(removed: set[Protection]) -> None:
    assert check(ALL - removed).violation is None


@pytest.mark.control
@pytest.mark.parametrize(
    ("removed", "expected"),
    [
        ({UNIQUE_ACTION, ACTION_LEASE}, Violation.TWO_ACTIONS),
        ({UNIQUE_ACTION, ACT_AND_FINISH}, Violation.TWO_ACTIONS),
        ({Protection.RESULT_LEASE, Protection.UNIQUE_RESULT}, Violation.TWO_RESULTS),
        ({Protection.DECISION_CHECK}, Violation.ACTION_WITHOUT_APPROVAL),
        ({Protection.DECIDE_AND_QUEUE_TOGETHER}, Violation.APPROVED_BUT_NOT_DONE),
        ({Protection.FIXED_PROPOSAL}, Violation.APPROVED_BUT_NOT_DONE),
        # Not in the design. This check found it: a job queued by mistake before the person
        # decides is refused, and that refusal then blocks the real approval.
        ({Protection.JOB_NEEDS_DECISION}, Violation.APPROVED_BUT_NOT_DONE),
    ],
)
def test_removing_a_protection_is_noticed(removed: set[Protection], expected: Violation) -> None:
    result = check(ALL - removed)
    assert result.violation is expected
    assert result.steps, "the shortest way to break it must be shown"


@pytest.mark.parametrize("removed", [Protection.RESULT_LEASE, Protection.UNIQUE_RESULT])
def test_a_turn_result_has_a_backup_protection(removed: Protection) -> None:
    """The design's model had no unique key on turn results. The product has one."""
    assert check(ALL - {removed}).violation is None
