"""The fingerprint of a proposal: the same for the same content, and only then."""

from __future__ import annotations

import hashlib
from dataclasses import fields, replace
from datetime import date
from uuid import UUID

import pytest

from penstroke.core.hashing import ProposalContent, content_hash

CONTENT = ProposalContent(
    company_id=UUID(int=1),
    person_no=7,
    proposal_id=UUID(int=2),
    kind="leave",
    leave_type="annual",
    starts_on=date(2026, 12, 30),
    ends_on=date(2027, 1, 5),
    days_by_year={2026: 2, 2027: 3},
    remaining_before={2026: 4, 2027: 20},
    flags=("starts_in_past", "uses_most_of_balance"),
)


def test_it_never_changes_between_versions() -> None:
    """Stored proposals must stay valid. If this fails, old approvals would be refused."""
    canonical = (
        '{"company_id":"00000000-0000-0000-0000-000000000001"'
        ',"days_by_year":{"2026":2,"2027":3},"ends_on":"2027-01-05"'
        ',"flags":["starts_in_past","uses_most_of_balance"],"kind":"leave"'
        ',"leave_type":"annual","person_no":7'
        ',"proposal_id":"00000000-0000-0000-0000-000000000002"'
        ',"remaining_before":{"2026":4,"2027":20},"starts_on":"2026-12-30"}'
    )
    assert content_hash(CONTENT) == hashlib.sha256(canonical.encode()).digest()


def test_order_does_not_matter() -> None:
    same = replace(
        CONTENT,
        days_by_year={2027: 3, 2026: 2},
        remaining_before={2027: 20, 2026: 4},
        flags=("uses_most_of_balance", "starts_in_past"),
    )
    assert content_hash(same) == content_hash(CONTENT)


CHANGES = {
    "company_id": UUID(int=9),
    "person_no": 8,
    "proposal_id": UUID(int=9),
    "kind": "other",
    "leave_type": "sick",
    "starts_on": date(2026, 12, 29),
    "ends_on": date(2027, 1, 6),
    "days_by_year": {2026: 3, 2027: 2},
    "remaining_before": {2026: 4, 2027: 21},
    "flags": ("starts_in_past",),
}


def test_every_field_is_tried() -> None:
    assert set(CHANGES) == {field.name for field in fields(ProposalContent)}


@pytest.mark.parametrize("name", CHANGES)
def test_any_change_is_noticed(name: str) -> None:
    changed = replace(CONTENT, **{name: CHANGES[name]})  # type: ignore[arg-type]
    assert content_hash(changed) != content_hash(CONTENT)
