"""Score ways of searching on the checked questions, and pick one by the rule set beforehand.

The rule is in docs/decisions/0013-search.md. It was written before the first result.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

    from proofs.questions import Question

FIRST = 5  # the right page must be among this many results
SMALLEST_GAIN = 3  # more questions than a simpler option, or the simpler one wins
SLOWEST_MS = 200


@dataclass(frozen=True)
class Score:
    """What one option did: for each question, the place of its right page, if it was found."""

    name: str
    places: Mapping[str, int | None]
    slow_ms: float

    @property
    def right(self) -> set[str]:
        """The questions whose right page is among the first five."""
        return {name for name, place in self.places.items() if place and place <= FIRST}


def place_of_right_page(question: Question, found: Sequence[str]) -> int | None:
    """Return where the right page is, counted from 1. If pages disagree, the last one counts."""
    places = [
        found.index(source.page) + 1 if source.page in found else None
        for source in question.sources
    ]
    known = [place for place in places if place is not None]
    if question.sources_disagree:
        return max(known) if len(known) == len(places) else None
    return min(known, default=None)


def choose(simplest_first: Sequence[Score]) -> Score:
    """Return the winner. A more complex option must find at least three more right pages."""
    if any(score.places.keys() != simplest_first[0].places.keys() for score in simplest_first):
        msg = "Options can only be compared on the same questions"
        raise ValueError(msg)
    fast = [score for score in simplest_first if score.slow_ms <= SLOWEST_MS]
    if not fast:
        msg = "Every option is too slow"
        raise ValueError(msg)
    winner = fast[0]
    for score in fast[1:]:
        if len(score.right) - len(winner.right) >= SMALLEST_GAIN:
            winner = score
    return winner
