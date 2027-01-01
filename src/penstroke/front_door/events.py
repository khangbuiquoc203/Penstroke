"""Tells browsers how far a turn is. It never carries any text of an answer."""

from __future__ import annotations

import asyncio
from collections import defaultdict
from contextlib import contextmanager, suppress
from typing import TYPE_CHECKING, Self, get_args

from penstroke.core.signals import PROGRESS, Step, listen

if TYPE_CHECKING:
    from collections.abc import AsyncIterator, Awaitable, Callable, Iterator
    from types import TracebackType
    from uuid import UUID

_STEPS = frozenset(get_args(Step))
_SILENCE = 1.0  # seconds. Then look whether the result is there
_LONGEST = 300  # looks. Then the browser connects again by itself
_MOST_REMEMBERED = 10_000  # turns


class Progress:
    """One line to the database for all browsers of this process."""

    def __init__(self, url: str) -> None:
        self._url = url
        self._followers: defaultdict[str, set[asyncio.Queue[str]]] = defaultdict(set)
        self._latest: dict[str, str] = {}  # for browsers that connect after the signal
        self._listening: asyncio.Task[None] | None = None

    async def __aenter__(self) -> Self:
        """Start listening."""
        self._listening = asyncio.create_task(self._listen())
        return self

    async def __aexit__(
        self,
        kind: type[BaseException] | None,
        error: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        """Stop listening."""
        if self._listening is not None:
            self._listening.cancel()
            with suppress(asyncio.CancelledError):
                await self._listening

    async def _listen(self) -> None:
        async for signal in listen(self._url, PROGRESS):
            turn_id, _, step = (signal or "").partition(" ")
            if step in _STEPS:  # nothing else ever reaches a browser
                self._remember(turn_id, step)
                for follower in self._followers.get(turn_id, ()):
                    follower.put_nowait(step)

    def _remember(self, turn_id: str, step: str) -> None:
        self._latest.pop(turn_id, None)
        if step != "finished":
            self._latest[turn_id] = step
        if len(self._latest) > _MOST_REMEMBERED:
            del self._latest[next(iter(self._latest))]  # the oldest

    @contextmanager
    def _follow(self, turn_id: UUID) -> Iterator[asyncio.Queue[str]]:
        steps: asyncio.Queue[str] = asyncio.Queue()
        followers = self._followers[str(turn_id)]
        followers.add(steps)
        try:
            yield steps
        finally:
            followers.discard(steps)
            if not followers:
                self._followers.pop(str(turn_id), None)

    async def events(
        self, turn_id: UUID, is_finished: Callable[[], Awaitable[bool]]
    ) -> AsyncIterator[str]:
        """Yield events until the turn has a result. Signals may be lost, so it also looks."""
        with self._follow(turn_id) as steps:
            finished = await is_finished()
            if not finished:
                yield f"event: step\ndata: {self._latest.get(str(turn_id), 'queued')}\n\n"
            for _ in range(_LONGEST):
                if finished:
                    yield "event: finished\ndata: done\n\n"
                    return
                try:
                    async with asyncio.timeout(_SILENCE):
                        step = await steps.get()
                except TimeoutError:
                    finished = await is_finished()
                    yield ": still here\n\n"  # keeps the connection open
                    continue
                finished = step == "finished"
                if not finished:
                    yield f"event: step\ndata: {step}\n\n"
