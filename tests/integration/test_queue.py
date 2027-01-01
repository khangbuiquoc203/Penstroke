"""The queue of waiting questions: fair, never lost, and safe against slow workers."""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING

import psycopg
import pytest

from penstroke.core import queue
from penstroke.core.database import Database as Connections
from penstroke.core.database import run
from penstroke.core.signals import listen, send_signal
from tests.handbooks import add_company, start_turn

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable
    from uuid import UUID

    from penstroke.core.queue import Job
    from proofs.throwaway import Database


def _wait_in_line(database: Database, slug: str, count: int) -> list[UUID]:
    """Queue questions of one company, the first one first."""
    company_id = add_company(database, slug)
    turns = [start_turn(database, company_id).turn_id for _ in range(count)]
    with psycopg.connect(database.admin, autocommit=True) as admin:
        for turn_id in turns:
            admin.execute(
                "INSERT INTO turn_queue (company_id, turn_id, credential) VALUES (%s, %s, 'x')",
                [company_id, turn_id],
            )
    return turns


def _as_worker[Result](
    database: Database, work: Callable[[Connections], Awaitable[Result]], size: int = 4
) -> Result:
    async def go() -> Result:
        async with Connections(database.url("agent_worker"), size=size) as connections:
            return await work(connections)

    return run(go())


def _let_leases_run_out(database: Database) -> None:
    with psycopg.connect(database.admin) as admin:
        admin.execute("UPDATE turn_queue SET leased_until = now() - interval '1 second'")


async def _take(connections: Connections) -> Job:
    job = await queue.take(connections)
    assert job is not None
    return job


async def _finish(connections: Connections, job: Job) -> None:
    async with connections.queues() as connection:
        await queue.finish(connection, job)


def test_a_taken_job_is_not_given_to_anyone_else(database: Database) -> None:
    _wait_in_line(database, "clef", 1)

    async def work(connections: Connections) -> Job | None:
        await _take(connections)
        return await queue.take(connections)

    assert _as_worker(database, work) is None


def test_a_job_comes_back_when_its_lease_runs_out(database: Database) -> None:
    _wait_in_line(database, "clef", 1)

    async def work(connections: Connections) -> tuple[Job, Job]:
        first = await _take(connections)
        await asyncio.to_thread(_let_leases_run_out, database)
        return first, await _take(connections)

    first, second = _as_worker(database, work)
    assert second.turn_id == first.turn_id
    assert (first.attempts, second.attempts) == (1, 2)
    assert second.lease_number > first.lease_number


def test_a_slow_worker_can_neither_renew_nor_finish(database: Database) -> None:
    _wait_in_line(database, "clef", 1)

    async def work(connections: Connections) -> None:
        slow = await _take(connections)
        await asyncio.to_thread(_let_leases_run_out, database)
        quick = await _take(connections)
        assert not await queue.renew(connections, slow)
        with pytest.raises(queue.LostLeaseError):
            await _finish(connections, slow)
        assert await queue.renew(connections, quick)
        await _finish(connections, quick)
        assert await queue.take(connections) is None

    _as_worker(database, work)


def test_renewing_keeps_a_job(database: Database) -> None:
    _wait_in_line(database, "clef", 1)

    async def work(connections: Connections) -> Job | None:
        job = await _take(connections)
        await asyncio.to_thread(_let_leases_run_out, database)
        assert await queue.renew(connections, job)
        return await queue.take(connections)

    assert _as_worker(database, work) is None


def test_a_job_that_failed_is_free_before_its_lease_would_end(database: Database) -> None:
    _wait_in_line(database, "clef", 1)

    async def work(connections: Connections) -> int:
        await queue.try_later(connections, await _take(connections))
        assert await queue.take(connections) is None
        await asyncio.sleep(3.1)
        return (await _take(connections)).attempts

    assert _as_worker(database, work) == 2


def test_the_company_with_the_fewest_running_questions_goes_first(database: Database) -> None:
    busy = _wait_in_line(database, "busy", 4)
    quiet = _wait_in_line(database, "quiet", 2)  # asked later

    async def work(connections: Connections) -> list[UUID]:
        return [(await _take(connections)).turn_id for _ in range(6)]

    assert _as_worker(database, work) == [busy[0], quiet[0], busy[1], quiet[1], busy[2], busy[3]]


def test_workers_that_take_at_the_same_moment_are_fair_too(database: Database) -> None:
    busy = set(_wait_in_line(database, "busy", 12))
    quiet = set(_wait_in_line(database, "quiet", 4))

    async def work(connections: Connections) -> list[UUID]:
        jobs = await asyncio.gather(*(_take(connections) for _ in range(8)))
        return [job.turn_id for job in jobs]

    taken = _as_worker(database, work, size=8)
    assert len(set(taken)) == 8, "no job was given twice"
    assert (len(busy & set(taken)), len(quiet & set(taken))) == (4, 4)


def test_a_signal_wakes_at_once_and_silence_wakes_within_two_seconds(database: Database) -> None:
    async def work(connections: Connections) -> tuple[str | None, str | None]:
        signals = listen(database.url("agent_worker"), "test_channel")
        assert await anext(signals) is None, "the first look happens without waiting"
        async with connections.queues() as connection:
            await send_signal(connection, "test_channel", "hello")
        async with asyncio.timeout(0.9):
            woken = await anext(signals)
        async with asyncio.timeout(2):
            silence = await anext(signals)
        await signals.aclose()
        return woken, silence

    assert _as_worker(database, work) == ("hello", None)


def test_listening_goes_on_after_a_lost_connection(database: Database) -> None:
    async def work(connections: Connections) -> str | None:
        signals = listen(database.url("agent_worker"), "test_channel")
        await anext(signals)
        with psycopg.connect(database.admin, autocommit=True) as admin:
            admin.execute(
                "SELECT pg_terminate_backend(pid) FROM pg_stat_activity"
                " WHERE datname = current_database() AND query LIKE 'LISTEN%'"
            )
        async with asyncio.timeout(10):
            assert await anext(signals) is None, "look again, because a signal may be lost"
            assert await anext(signals) is None
            async with connections.queues() as connection:
                await send_signal(connection, "test_channel", "back")
            while (heard := await anext(signals)) is None:
                pass
        await signals.aclose()
        return heard

    assert _as_worker(database, work) == "back"
