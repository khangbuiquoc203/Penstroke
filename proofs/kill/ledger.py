"""Compare what people were told with what is in the database at the end."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

import psycopg

if TYPE_CHECKING:
    from proofs.kill.people import Promises
    from proofs.throwaway import Database

_WAITING = """
    SELECT (SELECT count(*) FROM turn_queue)
        + (SELECT count(*) FROM action_queue WHERE NOT needs_operator)
"""


@dataclass(frozen=True)
class Balance:
    """The result of one lane. The first group must be zero."""

    questions_lost: int
    questions_doubled: int
    questions_without_result: int
    approvals_lost: int
    approvals_recorded_twice: int
    recorded_without_approval: int
    audit_entries_missing_or_extra: int
    kept_for_operator: int

    questions: int
    approvals: int
    recorded: int
    audit_entries: int
    refused: int
    failed_questions: int

    @property
    def problems(self) -> int:
        """Everything that must never happen, counted together."""
        return (
            self.questions_lost
            + self.questions_doubled
            + self.questions_without_result
            + self.approvals_lost
            + self.approvals_recorded_twice
            + self.recorded_without_approval
            + self.audit_entries_missing_or_extra
            + self.kept_for_operator  # one has already put everything back
        )


def count_waiting(database: Database) -> int:
    """Return how many jobs are not finished, without those that wait for an operator."""
    with psycopg.connect(database.admin) as admin:
        row = admin.execute(_WAITING).fetchone()
    return int(row[0]) if row else 0


def compare(database: Database, promises: Promises) -> Balance:
    """Look behind every wall."""
    with psycopg.connect(database.admin) as admin:

        def read(query: str) -> list[Any]:
            return [row[0] for row in admin.execute(query.encode()).fetchall()]

        turns = set(read("SELECT turn_id FROM turn"))
        results = set(read("SELECT turn_id FROM turn_result"))
        approved = set(read("SELECT proposal_id FROM decision WHERE verdict = 'approve'"))
        actions = Counter(read("SELECT proposal_id FROM action"))
        audited = Counter(read("SELECT proposal_id FROM audit_entry"))
        kept = set(read("SELECT proposal_id FROM action_queue"))
        refused = len(read("SELECT 1 FROM action WHERE outcome = 'refused'"))
        failed = len(read("SELECT 1 FROM turn_result WHERE kind = 'failed'"))
    # What someone was told, and what was decided although the reply got lost: both count.
    confirmed = promises.approved | approved
    return Balance(
        questions_lost=len(promises.questions - turns),
        questions_doubled=max(0, len(turns) - promises.asked),
        questions_without_result=len(turns - results),
        approvals_lost=len(confirmed - set(actions) - kept),
        approvals_recorded_twice=sum(count > 1 for count in actions.values()),
        recorded_without_approval=len(set(actions) - approved)
        + len(set(actions) & promises.rejected),
        audit_entries_missing_or_extra=sum((actions - audited).values())
        + sum((audited - actions).values()),
        kept_for_operator=len(kept),
        questions=len(turns),
        approvals=len(confirmed),
        recorded=actions.total(),
        audit_entries=audited.total(),
        refused=refused,
        failed_questions=failed,
    )
