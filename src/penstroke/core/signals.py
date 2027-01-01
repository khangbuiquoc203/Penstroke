"""Short signals between parts, through PostgreSQL. They only save waiting: any may be lost."""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING, Literal

import psycopg
from psycopg import sql

from penstroke.core.logging import log

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator

    from psycopg import AsyncConnection

# The signal that a turn reached a step. Its text is the turn's ID and one of these words.
PROGRESS = "penstroke_progress"
# The signal that a person confirmed a proposal.
DECIDED = "penstroke_decided"
Step = Literal["understanding", "searching", "writing", "checking", "finished"]

_SILENCE = 1.0  # seconds. Then look anyway


async def send_signal(connection: AsyncConnection, channel: str, text: str = "") -> None:
    """Send a signal when the transaction is saved.

    Every account can hear it, so it may hold IDs and codes only.
    """
    await connection.execute("SELECT pg_notify(%s, %s)", [channel, text])


async def listen(url: str, channel: str) -> AsyncGenerator[str | None]:
    """Yield each signal. Yield None at the start, after a second of silence, and after a loss.

    None means: look for yourself, something may have happened.
    """
    while True:
        try:
            async with await psycopg.AsyncConnection.connect(url, autocommit=True) as connection:
                await connection.execute(sql.SQL("LISTEN {}").format(sql.Identifier(channel)))
                yield None  # only now, so that nothing falls between looking and listening
                while True:
                    heard = False
                    async for signal in connection.notifies(timeout=_SILENCE, stop_after=1):
                        heard = True
                        yield signal.payload
                    if not heard:
                        yield None
        except psycopg.OperationalError as error:
            log("listening_failed", level="warning", error=error)
        yield None
        await asyncio.sleep(_SILENCE)
