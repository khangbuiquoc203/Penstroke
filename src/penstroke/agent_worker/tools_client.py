"""Calls the tools server. The turn credential goes into a request header here, and nowhere else."""

from __future__ import annotations

from contextlib import asynccontextmanager
from datetime import date  # noqa: TC003 (the models need it while running)
from typing import TYPE_CHECKING, Any, Literal

import httpx2
from mcp import Client
from mcp.client.streamable_http import streamable_http_client
from pydantic import BaseModel

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

_PROTOCOL = "2026-07-28"  # named, so that no request is spent on finding out
_LONGEST_WAIT = 10.0  # seconds
_LONGEST_QUERY = 500  # characters, as the tool allows
_PASSAGES_PER_SEARCH = 5


class Passage(BaseModel):
    """A passage as the tools server returns it."""

    passage_id: str
    page_path: str
    page_title: str
    heading: str
    body: str
    rank: int


class SearchResult(BaseModel):
    """What one search found."""

    handbook: Literal["ready", "not_published"]
    passages: list[Passage]


class LeaveLeft(BaseModel):
    """What the person has left of one type of leave."""

    code: str
    label: str
    allowance: int
    used: int
    remaining: int


class LeaveBalance(BaseModel):
    """What the person has left in one year."""

    year: int
    balances: list[LeaveLeft]


class WantedLeave(BaseModel):
    """What to propose. The tools server counts the days."""

    leave_type: str
    starts_on: date
    ends_on: date


class StoredProposal(WantedLeave):
    """The part of a stored proposal that the worker passes on."""

    proposal_id: str


class Proposed(BaseModel):
    """What happened to a proposal."""

    status: Literal["created", "already_exists", "daily_limit", "invalid"]
    proposal: StoredProposal | None
    reason: str | None
    next_possible_on: date | None


class ToolsError(Exception):
    """A tool refused or failed. The next attempt starts the turn again."""


class Tools:
    """The tools server, at one address."""

    def __init__(self, address: str) -> None:
        self._address = address

    @asynccontextmanager
    async def connect(self, credential: str) -> AsyncIterator[ToolsForTurn]:
        """Open a connection for one turn. No other turn may share it."""
        headers = {"Authorization": f"Bearer {credential}"}
        async with (
            httpx2.AsyncClient(headers=headers, timeout=_LONGEST_WAIT) as http,
            Client(
                streamable_http_client(self._address, http_client=http),
                mode=_PROTOCOL,
                read_timeout_seconds=_LONGEST_WAIT,
            ) as client,
        ):
            yield ToolsForTurn(client)


class ToolsForTurn:
    """The tools, seen with one turn's credential."""

    def __init__(self, client: Client) -> None:
        self._client = client

    async def search(self, query: str) -> SearchResult:
        """Search the handbook version of this turn."""
        wanted = {"query": query.strip()[:_LONGEST_QUERY], "limit": _PASSAGES_PER_SEARCH}
        return await self._call("search_handbook", wanted, SearchResult)

    async def leave_balance(self) -> LeaveBalance:
        """Return what the turn's person has left this year."""
        return await self._call("get_leave_balance", {}, LeaveBalance)

    async def propose_leave(self, wanted: WantedLeave) -> Proposed:
        """Store a proposal, or get back the one that this turn already has."""
        return await self._call("propose_leave", wanted.model_dump(mode="json"), Proposed)

    async def _call[Result: BaseModel](
        self, tool: str, wanted: dict[str, Any], result_type: type[Result]
    ) -> Result:
        result = await self._client.call_tool(tool, wanted)
        if result.is_error:
            raise ToolsError(tool)
        return result_type.model_validate(result.structured_content)
