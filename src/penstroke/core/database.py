"""The only way to company data. Every transaction names its company, and a person if needed."""

from __future__ import annotations

import asyncio
import sys
from contextlib import asynccontextmanager
from typing import TYPE_CHECKING, Any, Self

from psycopg_pool import AsyncConnectionPool

if TYPE_CHECKING:
    from collections.abc import AsyncIterator, Coroutine
    from types import TracebackType
    from uuid import UUID

    from psycopg import AsyncConnection

_CONNECT_SECONDS = 10


class Database:
    """Connections for one account, reused between transactions."""

    def __init__(self, url: str, *, size: int = 4) -> None:
        self._pool = AsyncConnectionPool(
            url,
            min_size=1,
            max_size=size,
            open=False,
            timeout=_CONNECT_SECONDS,
            kwargs={"autocommit": True},  # a transaction starts only where we say so
        )

    async def __aenter__(self) -> Self:
        """Connect, or fail now rather than at the first question."""
        await self._pool.open(wait=True, timeout=_CONNECT_SECONDS)
        return self

    async def __aexit__(
        self,
        kind: type[BaseException] | None,
        error: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        """Close every connection."""
        await self._pool.close()

    @asynccontextmanager
    async def session(
        self, company_id: UUID, person_no: int | None = None
    ) -> AsyncIterator[AsyncConnection]:
        """Open a transaction that sees one company, and one person's private rows if given.

        It is saved at the end, or undone completely if an error leaves the block.
        """
        async with self._pool.connection() as connection, connection.transaction():
            await stand_as(connection, company_id, person_no)
            yield connection

    @asynccontextmanager
    async def queues(self) -> AsyncIterator[AsyncConnection]:
        """Open a transaction that sees the queues only. Tables with a wall look empty."""
        async with self._pool.connection() as connection, connection.transaction():
            await stand_as(connection, None, None)
            yield connection


async def stand_as(
    connection: AsyncConnection, company_id: UUID | None, person_no: int | None
) -> None:
    """Set whose rows the current transaction sees. PostgreSQL forgets it when that ends."""
    await connection.execute(
        "SELECT set_config('penstroke.company_id', %s, true),"
        " set_config('penstroke.person_no', %s, true)",
        [str(company_id or ""), str(person_no or "")],
    )


def run[Result](main: Coroutine[Any, Any, Result]) -> Result:
    """Run a program that uses the database. Psycopg cannot use the default loop on Windows."""
    if sys.platform == "win32":
        return asyncio.run(main, loop_factory=asyncio.SelectorEventLoop)
    return asyncio.run(main)
