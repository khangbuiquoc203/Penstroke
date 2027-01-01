"""The card that shows a proposal: exactly what would be recorded, and where it stands.

It is made only from the stored proposal and the company's settings. Nothing that a model wrote
about the proposal is read here.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Literal

if TYPE_CHECKING:
    from collections.abc import Iterable
    from datetime import date, datetime
    from uuid import UUID

    from penstroke.core.database import Database
    from penstroke.front_door.session import Session

Status = Literal["proposed", "expired", "approved", "rejected", "done", "refused"]

_CARDS = """
    SELECT proposal.proposal_id, proposal.content_hash, label, proposal.starts_on,
        proposal.ends_on, proposal.days_by_year, remaining_before, flags,
        expires_at AT TIME ZONE time_zone,
        ceil(extract(epoch FROM expires_at - now()) / 60)::integer, verdict, outcome, reason
    FROM proposal JOIN company USING (company_id)
    LEFT JOIN decision USING (company_id, person_no, proposal_id)
    LEFT JOIN action USING (company_id, person_no, proposal_id)
    JOIN leave_type ON (leave_type.company_id, code) = (proposal.company_id, proposal.leave_type)
    WHERE proposal.proposal_id = ANY(%s)
"""


@dataclass(frozen=True)
class Year:
    """What the request takes from one year."""

    year: int
    days: int
    before: int

    @property
    def after(self) -> int:
        """What would be left."""
        return self.before - self.days


@dataclass(frozen=True)
class Card:
    """Everything that the person sees before deciding."""

    proposal_id: UUID
    content_hash: str
    label: str
    starts_on: date
    ends_on: date
    years: list[Year]
    flags: list[str]
    decide_until: datetime  # where the company is
    minutes_left: int
    status: Status
    reason: str | None  # why it was refused


def status_of(verdict: str | None, outcome: str | None, minutes_left: int) -> Status:
    """Work out where a proposal stands. This is never stored, so it cannot be wrong."""
    if outcome is not None:
        return "done" if outcome == "done" else "refused"
    if verdict is not None:
        return "approved" if verdict == "approve" else "rejected"
    return "proposed" if minutes_left > 0 else "expired"


async def read_cards(
    database: Database, who: Session, proposal_ids: Iterable[UUID]
) -> dict[UUID, Card]:
    """Return the person's own proposals. Any other ID is left out."""
    async with database.session(who.company_id, who.person_no) as connection:
        found = await connection.execute(_CARDS, [list(proposal_ids)])
        cards = [_as_card(row) for row in await found.fetchall()]
    return {card.proposal_id: card for card in cards}


def _as_card(row: Any) -> Card:  # noqa: ANN401 (the columns above)
    proposal_id, content_hash, label, starts_on, ends_on, days, before, flags, until, *rest = row
    minutes_left, verdict, outcome, reason = rest
    return Card(
        proposal_id=proposal_id,
        content_hash=content_hash.hex(),
        label=label,
        starts_on=starts_on,
        ends_on=ends_on,
        years=[Year(int(year), days[year], before[year]) for year in sorted(days)],
        flags=flags,
        decide_until=until,
        minutes_left=minutes_left,
        status=status_of(verdict, outcome, minutes_left),
        reason=reason,
    )
