"""A model of one leave request, from the question to the recorded action.

The model holds one turn, one proposal, two agent workers and two action workers. A worker can
be slow (its lease runs out while it still works) or crash at any moment. `check` walks through
every possible order of these events and stops at the first one that breaks a guarantee.

An operator can put an action that used up its attempts back in the queue.

What the model leaves out: business rules, which never fail here. Tests on the real system must
cover them.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, replace
from enum import Enum, auto
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Iterator
    from collections.abc import Set as AbstractSet


class Protection(Enum):
    """The rules that keep the protocol safe. A control removes one or more."""

    UNIQUE_ACTION = auto()
    """The database accepts one action per proposal."""
    ACTION_LEASE = auto()
    """An action worker whose lease number is old can change nothing."""
    ACT_AND_FINISH_TOGETHER = auto()
    """The action and the end of its job are saved together."""
    UNIQUE_RESULT = auto()
    """The database accepts one result per turn."""
    RESULT_LEASE = auto()
    """An agent worker whose lease number is old can store no result."""
    DECISION_CHECK = auto()
    """The action worker looks for an approval of exactly this content."""
    DECIDE_AND_QUEUE_TOGETHER = auto()
    """The approval and its job are saved together."""
    FIXED_PROPOSAL = auto()
    """A stored proposal cannot be edited."""
    JOB_NEEDS_DECISION = auto()
    """The database accepts a job only for a decision that is already saved."""


ALL = frozenset(Protection)


class Violation(Enum):
    """The ways in which the protocol can fail."""

    TWO_RESULTS = "two results for one turn"
    TWO_ACTIONS = "two outcomes for one proposal"
    ACTION_WITHOUT_APPROVAL = "an action without approval"
    APPROVED_BUT_NOT_DONE = "approved, but never done"
    TURN_WITHOUT_RESULT = "a turn that ends without a result"


class Decision(Enum):
    """What happened to the open proposal."""

    APPROVED = auto()
    REJECTED = auto()
    EXPIRED = auto()


@dataclass(frozen=True)
class Limits:
    """How far the search goes."""

    crashes: int = 3
    attempts: int = 4
    retries: int = 1  # by an operator


@dataclass(frozen=True)
class Worker:
    """A worker that holds a job. `halfway` means that it has done its first of two steps."""

    lease: int
    halfway: bool = False


Pair = tuple[Worker | None, Worker | None]

_EDITED = 3


@dataclass(frozen=True)
class State:
    """Everything that is stored, and what each worker is doing.

    A job is the number of times it was taken, or None when there is no job. That number is
    also its current lease number.
    """

    turn_job: int | None = 0
    agents: Pair = (None, None)
    results: int = 0
    proposal: int = 0  # 0 is none; 1 and 2 are different drafts, because models vary
    decision: Decision | None = None
    approved_content: int = 0
    queueing: bool = False  # the approval is saved, its job is not
    action_job: int | None = None
    stray_job_used: bool = False
    actors: Pair = (None, None)
    done: int = 0
    refused: int = 0
    crashes: int = 0
    retries: int = 0


@dataclass(frozen=True)
class Result:
    """What the search found. `steps` is the shortest way to the violation."""

    states: int
    violation: Violation | None = None
    steps: tuple[str, ...] = ()


def check(protections: AbstractSet[Protection] = ALL, limits: Limits | None = None) -> Result:
    """Visit every reachable state, nearest first."""
    model = _Model(frozenset(protections), limits or Limits())
    start = State()
    came_from: dict[State, tuple[State, str] | None] = {start: None}
    waiting = deque([start])
    while waiting:
        state = waiting.popleft()
        following = list(model.next_states(state))
        violation = _violation(state, at_rest=not following)
        if violation is not None:
            return Result(len(came_from), violation, _steps_to(state, came_from))
        for name, new in [*following, *model.crashes(state)]:
            if new not in came_from:
                came_from[new] = (state, name)
                waiting.append(new)
    return Result(len(came_from))


def _violation(state: State, *, at_rest: bool) -> Violation | None:
    """Return what is wrong with a state. `at_rest` means that nothing more will happen."""
    if state.results > 1:
        return Violation.TWO_RESULTS
    if state.done + state.refused > 1:
        return Violation.TWO_ACTIONS
    approved = state.decision is Decision.APPROVED
    if state.done and not approved:
        return Violation.ACTION_WITHOUT_APPROVAL
    # A job that has used all its attempts is kept for the operator, so it is not lost.
    if at_rest and approved and not state.done and state.action_job is None:
        return Violation.APPROVED_BUT_NOT_DONE
    if at_rest and not state.results:
        return Violation.TURN_WITHOUT_RESULT
    return None


def _steps_to(state: State, came_from: dict[State, tuple[State, str] | None]) -> tuple[str, ...]:
    steps = []
    while (previous := came_from[state]) is not None:
        state, name = previous
        steps.append(name)
    return tuple(reversed(steps))


Step = tuple[str, State]


def _set(pair: Pair, index: int, worker: Worker | None) -> Pair:
    return (worker, pair[1]) if index == 0 else (pair[0], worker)


@dataclass(frozen=True)
class _Model:
    protections: frozenset[Protection]
    limits: Limits

    def has(self, protection: Protection) -> bool:
        return protection in self.protections

    def next_states(self, state: State) -> Iterator[Step]:
        """Return everything that can happen next, except crashes."""
        yield from self._agents(state)
        yield from self._person(state)
        yield from self._mistakes(state)
        yield from self._actors(state)

    def crashes(self, state: State) -> Iterator[Step]:
        """Return the state after each possible crash."""
        if state.crashes >= self.limits.crashes:
            return
        crashed = replace(state, crashes=state.crashes + 1)
        for i in (0, 1):
            if state.agents[i]:
                yield f"agent {i} crashes", replace(crashed, agents=_set(state.agents, i, None))
            if state.actors[i]:
                yield f"actor {i} crashes", replace(crashed, actors=_set(state.actors, i, None))
        if state.queueing:
            yield "front door crashes", replace(crashed, queueing=False)

    def _agents(self, state: State) -> Iterator[Step]:
        job = state.turn_job
        for i, worker in enumerate(state.agents):
            if worker is None:
                if job is None:
                    continue
                # Taking a job that another worker holds means that the lease ran out.
                if job < self.limits.attempts:
                    taken = _set(state.agents, i, Worker(job + 1))
                    yield (
                        f"agent {i} takes the turn",
                        replace(state, turn_job=job + 1, agents=taken),
                    )
                else:
                    failed = replace(state, turn_job=None, results=state.results + 1)
                    yield f"agent {i} ends the turn as failed", failed
            elif not worker.halfway:
                moved = _set(state.agents, i, replace(worker, halfway=True))
                if state.proposal:  # the first proposal of a turn always wins
                    yield f"agent {i} gets the stored proposal", replace(state, agents=moved)
                else:
                    for draft in (1, 2):
                        new = replace(state, agents=moved, proposal=draft)
                        yield f"agent {i} proposes draft {draft}", new
            else:
                yield f"agent {i} stores its result", self._store_result(state, i, worker)

    def _store_result(self, state: State, i: int, worker: Worker) -> State:
        idle = replace(state, agents=_set(state.agents, i, None))
        if self.has(Protection.RESULT_LEASE) and state.turn_job != worker.lease:
            return idle
        if self.has(Protection.UNIQUE_RESULT) and state.results:
            return replace(idle, turn_job=None)
        return replace(idle, turn_job=None, results=state.results + 1)

    def _person(self, state: State) -> Iterator[Step]:
        # The person learns of the proposal from the result of the turn.
        if state.queueing:
            yield "the front door queues the job", replace(state, queueing=False, action_job=0)
        if not state.proposal or not state.results or state.decision:
            return
        yield "the person rejects", replace(state, decision=Decision.REJECTED)
        yield "the proposal expires", replace(state, decision=Decision.EXPIRED)
        approved = replace(state, decision=Decision.APPROVED, approved_content=state.proposal)
        if not self.has(Protection.DECIDE_AND_QUEUE_TOGETHER):
            yield "the person approves", replace(approved, queueing=True)
        elif state.action_job is None:
            yield "the person approves", replace(approved, action_job=0)
        else:  # a stray job is already there
            yield "the person approves", approved

    def _mistakes(self, state: State) -> Iterator[Step]:
        # A faulty front door could queue a job that nobody approved. A job for something already
        # recorded is not tried here: only the unique key on actions covers that.
        possible = state.decision is Decision.REJECTED or (
            state.decision is None and not self.has(Protection.JOB_NEEDS_DECISION)
        )
        if possible and state.proposal and not state.stray_job_used:
            new = replace(state, action_job=0, stray_job_used=True)
            yield "a job appears by mistake", new
        if not self.has(Protection.FIXED_PROPOSAL) and state.proposal in (1, 2):
            yield "someone edits the proposal", replace(state, proposal=_EDITED)

    def _actors(self, state: State) -> Iterator[Step]:
        job = state.action_job
        # The lease number goes on rising after a retry. Only the count of attempts starts again.
        most = self.limits.attempts * (1 + state.retries)
        if job is not None and job >= most and state.retries < self.limits.retries:
            yield "the operator tries again", replace(state, retries=state.retries + 1)
        for i, worker in enumerate(state.actors):
            if worker is None:
                if job is not None and job < most:
                    taken = _set(state.actors, i, Worker(job + 1))
                    new = replace(state, action_job=job + 1, actors=taken)
                    yield f"actor {i} takes the job", new
            elif not worker.halfway:
                yield self._act(state, i, worker)
            else:
                yield f"actor {i} finishes the job", self._finish(state, i, worker)

    def _act(self, state: State, i: int, worker: Worker) -> Step:
        idle = replace(state, actors=_set(state.actors, i, None))
        if self.has(Protection.ACTION_LEASE) and state.action_job != worker.lease:
            return f"actor {i} is too late", idle
        name, recorded = f"actor {i} acts", replace(state, done=state.done + 1)
        if self.has(Protection.DECISION_CHECK):
            approved = state.decision is Decision.APPROVED
            if not approved or state.approved_content != state.proposal:
                name, recorded = f"actor {i} refuses", replace(state, refused=state.refused + 1)
        if self.has(Protection.UNIQUE_ACTION) and state.done + state.refused:
            name, recorded = f"actor {i} finds it recorded", state
        if self.has(Protection.ACT_AND_FINISH_TOGETHER):
            return name, self._finish(recorded, i, worker)
        halfway = _set(state.actors, i, replace(worker, halfway=True))
        return name, replace(recorded, actors=halfway)

    def _finish(self, state: State, i: int, worker: Worker) -> State:
        idle = replace(state, actors=_set(state.actors, i, None))
        if self.has(Protection.ACTION_LEASE) and state.action_job != worker.lease:
            return idle
        return replace(idle, action_job=None)
