"""One fixed fingerprint for the content of a proposal.

The person approves this fingerprint, and the action service calculates it again before it acts.
So nothing that the person saw can change in between.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Collection, Mapping
    from datetime import date
    from uuid import UUID


@dataclass(frozen=True)
class ProposalContent:
    """Everything the approval card shows, and whose it is."""

    company_id: UUID
    person_no: int
    proposal_id: UUID
    kind: str
    leave_type: str
    starts_on: date
    ends_on: date
    days_by_year: Mapping[int, int]
    remaining_before: Mapping[int, int]
    flags: Collection[str]


def content_hash(content: ProposalContent) -> bytes:
    """Return the SHA-256 of the content, written as JSON in one fixed form.

    Changing this form would make every stored proposal look altered.
    """
    canonical = json.dumps(
        {
            "company_id": str(content.company_id),
            "person_no": content.person_no,
            "proposal_id": str(content.proposal_id),
            "kind": content.kind,
            "leave_type": content.leave_type,
            "starts_on": content.starts_on.isoformat(),
            "ends_on": content.ends_on.isoformat(),
            "days_by_year": {str(year): days for year, days in content.days_by_year.items()},
            "remaining_before": {str(y): days for y, days in content.remaining_before.items()},
            "flags": sorted(content.flags),
        },
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(canonical.encode("ascii")).digest()
