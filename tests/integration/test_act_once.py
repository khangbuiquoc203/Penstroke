"""One outcome for each approved request, whatever fails on the way."""

from __future__ import annotations

import asyncio
import json
from typing import TYPE_CHECKING, Any
from unittest.mock import patch

import psycopg
import pytest
from psycopg import errors

from penstroke.action_service import act as act_module
from penstroke.action_service import jobs
from penstroke.core import logging as product_logging
from penstroke.core.database import Database as Connections
from penstroke.core.database import run
from penstroke.core.signals import DECIDED, send_signal
from tests.leave import (
    act,
    add_company_with_leave,
    add_decision,
    add_proposal,
    change,
    outcomes,
    rows,
)

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable
    from uuid import UUID

    from proofs.throwaway import Database


@pytest.fixture
def clef(database: Database) -> UUID:
    """Return a company where each person has 10 days of vacation."""
    return add_company_with_leave(database)


def _as_service[Result](
    database: Database, work: Callable[[Connections], Awaitable[Result]]
) -> Result:
    async def go() -> Result:
        async with Connections(database.url("action_service")) as connections:
            return await work(connections)

    return run(go())


def _let_leases_run_out(database: Database) -> None:
    change(database, "UPDATE action_queue SET leased_until = now() - interval '1 second'")


def test_action_audit_entry_and_finished_job_are_saved_together(
    database: Database, clef: UUID
) -> None:
    stored = add_proposal(database, clef)
    add_decision(database, stored)
    act(database)
    assert outcomes(database) == [("done", None)]
    assert rows(database, "SELECT FROM action_queue") == []
    (entry,) = rows(
        database,
        "SELECT a.person_no, a.proposal_id, a.content_hash, a.leave_type, a.starts_on, a.ends_on,"
        " a.days_by_year, a.decided_by, a.outcome, a.action_id = action.action_id,"
        " a.decided_at = decision.decided_at"
        " FROM audit_entry AS a, action, decision",
    )
    content = stored.content
    assert entry == (
        1, stored.id, stored.hash, "annual", content.starts_on, content.ends_on,
        {str(year): days for year, days in content.days_by_year.items()}, 1, "done", True, True,
    )  # fmt: skip


@pytest.mark.parametrize("table", ["action", "audit_entry"])
def test_if_one_of_them_cannot_be_saved_none_is(database: Database, clef: UUID, table: str) -> None:
    add_decision(database, add_proposal(database, clef))
    change(database, f"ALTER TABLE {table} ADD CONSTRAINT broken CHECK (false) NOT VALID")
    act(database)
    assert outcomes(database) == []
    assert rows(database, "SELECT FROM audit_entry") == []
    assert rows(database, "SELECT attempts, needs_operator FROM action_queue") == [(1, False)]
    # The next attempt succeeds once the cause is gone.
    change(database, f"ALTER TABLE {table} DROP CONSTRAINT broken")
    _let_leases_run_out(database)
    act(database)
    assert outcomes(database) == [("done", None)]


def test_after_three_failures_the_job_is_kept_for_the_operator(
    database: Database, clef: UUID, capfd: pytest.CaptureFixture[str]
) -> None:
    stored = add_proposal(database, clef)
    add_decision(database, stored)
    change(database, "ALTER TABLE action ADD CONSTRAINT broken CHECK (false) NOT VALID")
    product_logging.configure()
    for _ in range(3):
        act(database)
        _let_leases_run_out(database)
    assert rows(database, "SELECT attempts, needs_operator FROM action_queue") == [(3, True)]
    assert _as_service(database, act_module.act_on_next) is False, "nobody takes it any more"
    lines = [json.loads(line) for line in capfd.readouterr().err.splitlines()]
    (alarm,) = [line for line in lines if line["event"] == "action_needs_operator"]
    assert (alarm["level"], alarm["proposal_id"]) == ("error", str(stored.id))


def test_a_service_that_keeps_dying_does_not_try_for_ever(database: Database, clef: UUID) -> None:
    add_decision(database, add_proposal(database, clef))

    async def take_and_die(connections: Connections) -> None:
        assert await jobs.take(connections) is not None

    for _ in range(3):
        _as_service(database, take_and_die)
        _let_leases_run_out(database)
    act(database)
    assert outcomes(database) == []
    assert rows(database, "SELECT needs_operator FROM action_queue") == [(True,)]


def test_a_service_that_was_only_slow_records_nothing(database: Database, clef: UUID) -> None:
    add_decision(database, add_proposal(database, clef))

    async def slow(connections: Connections) -> None:
        old = await jobs.take(connections)
        assert old is not None
        await asyncio.to_thread(_let_leases_run_out, database)
        new = await jobs.take(connections)
        assert new is not None
        with pytest.raises(jobs.LostLeaseError):
            await act_module.act(connections, old)
        assert await asyncio.to_thread(outcomes, database) == []
        await act_module.act(connections, new)

    _as_service(database, slow)
    assert outcomes(database) == [("done", None)]


def test_a_second_job_for_something_recorded_changes_nothing(
    database: Database, clef: UUID
) -> None:
    stored = add_proposal(database, clef)
    decision_id = add_decision(database, stored)
    act(database)
    change(
        database,
        "INSERT INTO action_queue (company_id, person_no, proposal_id, decision_id)"
        " VALUES (%s, 1, %s, %s)",
        clef,
        stored.id,
        decision_id,
    )
    act(database)
    assert outcomes(database) == [("done", None)]
    assert len(rows(database, "SELECT FROM audit_entry")) == 1
    assert rows(database, "SELECT FROM action_queue") == []


@pytest.mark.parametrize("table", ["proposal", "decision", "action", "audit_entry"])
@pytest.mark.parametrize("part", ["front_door", "tools_server", "action_service", "operator"])
def test_nothing_can_be_edited_or_deleted(
    database: Database, clef: UUID, table: str, part: str
) -> None:
    add_decision(database, add_proposal(database, clef))
    act(database)
    for query in (f"UPDATE {table} SET person_no = 2", f"DELETE FROM {table}"):  # noqa: S608
        with psycopg.connect(database.account(part)) as own:
            own.execute("SELECT set_config('penstroke.company_id', %s, false)", [str(clef)])
            own.execute("SELECT set_config('penstroke.person_no', '1', false)")
            with pytest.raises(errors.InsufficientPrivilege):
                own.execute(query.encode())


def test_a_waiting_service_hears_a_decision_at_once(database: Database, clef: UUID) -> None:
    heard: list[Any] = []

    async def go(connections: Connections) -> None:
        serving = asyncio.create_task(act_module.serve(connections, database.url("action_service")))
        with patch("penstroke.core.signals._SILENCE", 30.0):  # so that only the signal can wake it
            await asyncio.sleep(0.5)
            await asyncio.to_thread(add_decision, database, add_proposal(database, clef))
            async with connections.queues() as connection:
                await send_signal(connection, DECIDED)
            for _ in range(100):
                if found := await asyncio.to_thread(outcomes, database):
                    heard.extend(found)
                    break
                await asyncio.sleep(0.05)
        serving.cancel()

    _as_service(database, go)
    assert heard == [("done", None)]
