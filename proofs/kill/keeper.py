"""Starts a part again whenever it has died, as Docker does, and kills it as often as planned."""

from __future__ import annotations

import asyncio
import os
import random
import subprocess
import sys
from collections import Counter
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from pathlib import Path
from time import monotonic
from typing import TYPE_CHECKING

from proofs.kill.part import DIED, POINTS
from proofs.throwaway import restart_server

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

AT_ANY_MOMENT = "at any moment"
_ROOT = Path(__file__).parents[2]
# On Windows, the Python of a virtual environment only starts another one. Killing the first
# might leave the second alive, so this starts the second itself, as multiprocessing does.
_PYTHON = getattr(sys, "_base_executable", sys.executable) if os.name == "nt" else sys.executable
_IN_VENV = {"__PYVENV_LAUNCHER__": sys.executable} if os.name == "nt" else {}
_LONGEST_LIFE = 25.0  # seconds, if nothing brings the part to the point where it should die
_START_LIMIT = 60.0


@dataclass
class Copy:
    """One process of a part. `deaths` are the points where it dies, one after another."""

    part: str
    number: int
    settings: dict[str, str]
    folder: Path
    deaths: list[str]
    fault: str = ""
    killed: Counter[str] = field(default_factory=Counter)
    ended_by_itself: int = 0
    starts: int = 0

    @asynccontextmanager
    async def running(self) -> AsyncIterator[None]:
        """Keep it running for as long as the block does."""
        keeping = asyncio.create_task(self._keep())
        try:
            yield
        finally:
            keeping.cancel()
            await asyncio.wait([keeping])
        keeping.cancelled() or keeping.result()

    @property
    def is_done(self) -> bool:
        """True once it has died as often as planned."""
        return not self.deaths

    async def _keep(self) -> None:
        while True:
            point = self.deaths[-1] if self.deaths else ""
            died_of = await self._live(point)
            if died_of:
                self.killed[died_of] += 1
                if self.deaths:
                    self.deaths.pop()
            else:
                self.ended_by_itself += 1
                await asyncio.sleep(0.5)

    async def _live(self, point: str) -> str:
        """Run one process until it ends. Return what killed it, or nothing if it gave up."""
        self.starts += 1
        log = self.folder / f"{self.part}-{self.number}-{self.starts:03}.log"
        inside = point if point in POINTS else ""
        skip = str(random.randrange(2))  # noqa: S311 (not a secret)
        with log.open("wb") as errors:
            process = subprocess.Popen(  # noqa: ASYNC220 (returns at once)
                [_PYTHON, "-m", "proofs.kill.part", self.part, inside, skip, self.fault],
                cwd=_ROOT, env=os.environ | _IN_VENV | self.settings,
                stdout=errors, stderr=errors,
            )  # fmt: skip
        try:
            if not await _has_started(process, log):
                return ""
            life = _LONGEST_LIFE if inside else random.uniform(0, 2)  # noqa: S311
            until = monotonic() + life if point else float("inf")
            while process.poll() is None and monotonic() < until:  # noqa: ASYNC110
                await asyncio.sleep(0.01)
            if process.poll() is None:
                return f"{self.part}, {AT_ANY_MOMENT}"
            return (inside or self.fault) if process.returncode == DIED else ""
        finally:
            process.kill()  # on every system this ends it without a chance to clean up
            process.wait()


async def _has_started(process: subprocess.Popen[bytes], log: Path) -> bool:
    until = monotonic() + _START_LIMIT
    while monotonic() < until:
        if b'"started"' in log.read_bytes():  # noqa: ASYNC240 (a few lines)
            return True
        if process.poll() is not None:
            return process.returncode == DIED
        await asyncio.sleep(0.05)
    return False


@dataclass
class DatabaseServer:
    """The container with PostgreSQL. It is killed too."""

    name: str
    deaths: int
    killed: int = 0

    async def keep_killing(self) -> None:
        """Kill it now and then, and let it recover from what is on disk."""
        while self.killed < self.deaths:
            await asyncio.sleep(random.uniform(3, 9))  # noqa: S311
            await asyncio.to_thread(restart_server, self.name)
            self.killed += 1
