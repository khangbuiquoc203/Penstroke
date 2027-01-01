"""Takes waiting questions and makes sure that each ends with exactly one result."""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from functools import partial
from time import monotonic
from typing import TYPE_CHECKING

from penstroke.agent_worker import store
from penstroke.agent_worker.store import Ending
from penstroke.agent_worker.turn import run_turn
from penstroke.core import queue
from penstroke.core.credential import BadCredentialError
from penstroke.core.logging import log
from penstroke.core.queue import MOST_ATTEMPTS, WAITING, LostLeaseError
from penstroke.core.signals import listen

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

    from penstroke.agent_worker.tools_client import Tools
    from penstroke.core.credential import CredentialVerifier, TurnIdentity
    from penstroke.core.database import Database
    from penstroke.core.queue import Job
    from penstroke.core.signals import Step
    from penstroke.model_gateway.gateway import Gateway

RENEW_SECONDS = 5.0  # three times within a lease
_MOST_SECONDS = 60.0  # for one attempt, whatever happens


class Worker:
    """Answers questions of every company, a few at a time."""

    def __init__(
        self, database: Database, verifier: CredentialVerifier, gateway: Gateway, tools: Tools
    ) -> None:
        self._database = database
        self._verifier = verifier
        self._gateway = gateway
        self._tools = tools

    async def run(self, listen_url: str, *, at_once: int) -> None:
        """Take jobs until stopped. `listen_url` is the same account, for a line of its own."""
        free = asyncio.Semaphore(at_once)
        async with asyncio.TaskGroup() as running:
            async for _ in listen(listen_url, WAITING):
                while await self._start_next(free, running):
                    pass

    async def run_next(self) -> bool:
        """Take one job and end it. Return False if none was waiting."""
        job = await queue.take(self._database)
        if job is None:
            return False
        await self._work_on(job)
        return True

    async def _start_next(self, free: asyncio.Semaphore, running: asyncio.TaskGroup) -> bool:
        await free.acquire()
        job = None
        try:
            job = await queue.take(self._database)
        except Exception as error:  # noqa: BLE001 (the database may be back in a second)
            log("taking_failed", level="error", error=error)
        if job is None:
            free.release()
            return False
        running.create_task(self._work_on(job)).add_done_callback(lambda _: free.release())
        return True

    async def _work_on(self, job: Job) -> None:
        """Never raises: one question must not stop the others."""
        started = monotonic()
        outcome = "failed"
        try:
            outcome = await self._attempt(job)
        except LostLeaseError:
            outcome = "lease_lost"  # another worker has it. Nothing was saved
        except Exception as error:  # noqa: BLE001 (whatever it was, the next attempt starts fresh)
            log("attempt_failed", level="error", error=error, turn_id=job.turn_id)
            await self._give_back(job)
        log(
            "turn_ended",
            turn_id=job.turn_id,
            company_id=job.company_id,
            outcome=outcome,
            attempt=job.attempts,
            seconds=round(monotonic() - started, 3),
        )

    async def _attempt(self, job: Job) -> str:
        # Before any wall is set. A job is only a row that says whose it is; this proves it.
        try:
            who = self._verify(job)
        except BadCredentialError:
            return await self._end_without_valid_credential(job)
        if job.attempts > MOST_ATTEMPTS:  # the workers of all earlier attempts died
            return await self._fail(who, job)
        try:
            async with self._keep_lease(job), asyncio.timeout(_MOST_SECONDS):
                question = await store.read_question(self._database, who)
                async with self._tools.connect(job.credential) as tools:
                    ending = await run_turn(
                        question, tools, self._gateway, partial(self._show_step, who)
                    )
        except LostLeaseError:
            raise
        except Exception as error:
            if job.attempts < MOST_ATTEMPTS:
                raise
            log("attempt_failed", level="error", error=error, turn_id=job.turn_id)
            return await self._fail(who, job)
        await store.save(self._database, who, job, ending)
        return ending.kind

    def _verify(self, job: Job, *, even_if_expired: bool = False) -> TurnIdentity:
        check = self._verifier.verify_even_if_expired if even_if_expired else self._verifier.verify
        who = check(job.credential)
        if (who.company_id, who.turn_id) != (job.company_id, job.turn_id):
            raise BadCredentialError
        return who

    async def _end_without_valid_credential(self, job: Job) -> str:
        """Tell the person if the credential only expired. Otherwise nobody can be told."""
        try:
            who = self._verify(job, even_if_expired=True)
        except BadCredentialError:
            log("credential_refused", level="error", turn_id=job.turn_id)
            await store.discard(self._database, job)
            return "credential_refused"
        return await self._fail(who, job)

    async def _fail(self, who: TurnIdentity, job: Job) -> str:
        await store.save(self._database, who, job, Ending("failed"))
        return "failed"

    async def _give_back(self, job: Job) -> None:
        try:
            await queue.try_later(self._database, job)
        except Exception as error:  # noqa: BLE001 (then the lease runs out by itself)
            log("release_failed", level="warning", error=error, turn_id=job.turn_id)

    async def _show_step(self, who: TurnIdentity, step: Step) -> None:
        await store.show_step(self._database, who, step)

    @asynccontextmanager
    async def _keep_lease(self, job: Job) -> AsyncIterator[None]:
        """Renew the lease while the block runs. Stop the block if another worker has the job."""
        block = asyncio.current_task()
        lost = False

        async def renew() -> None:
            nonlocal lost
            while True:
                await asyncio.sleep(RENEW_SECONDS)
                try:
                    lost = not await queue.renew(self._database, job)
                except Exception as error:  # noqa: BLE001 (two more tries before it runs out)
                    log("renewal_failed", level="warning", error=error, turn_id=job.turn_id)
                if lost and block is not None:
                    block.cancel()
                    return

        renewing = asyncio.create_task(renew())
        try:
            yield
        except asyncio.CancelledError:
            if lost and block is not None:
                block.uncancel()
                raise LostLeaseError from None
            raise
        finally:
            renewing.cancel()
