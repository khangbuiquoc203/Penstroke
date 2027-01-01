"""The tools server: three tools over MCP, and nothing else."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from time import monotonic
from typing import TYPE_CHECKING, Any

from mcp import MCPError
from mcp.server.lowlevel import Server
from mcp.server.transport_security import TransportSecuritySettings
from mcp.types import (
    INVALID_PARAMS,
    CallToolRequestParams,
    CallToolResult,
    ListToolsResult,
    PaginatedRequestParams,
    TextContent,
    Tool,
    ToolAnnotations,
)
from pydantic import BaseModel, ValidationError
from starlette.responses import PlainTextResponse
from starlette.routing import Route

from penstroke.core.logging import log
from penstroke.tools_server.auth import OPEN_PATH, RequireCredential, identity_of
from penstroke.tools_server.leave import (
    BalanceInput,
    BalanceResult,
    ProposeInput,
    ProposeResult,
    get_leave_balance,
    propose_leave,
)
from penstroke.tools_server.search import SearchInput, SearchResult, search_handbook

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable

    from mcp.server.context import ServerRequestContext
    from starlette.requests import Request
    from starlette.types import ASGIApp

    from penstroke.core.credential import CredentialVerifier, TurnIdentity
    from penstroke.core.database import Database
    from penstroke.tools_server.search import Embedder


@dataclass(frozen=True)
class _Tool:
    description: str
    input: type[BaseModel]
    output: type[BaseModel]
    run: Callable[[Database, TurnIdentity, Any], Awaitable[BaseModel]]
    only_reads: bool = True

    def as_listed(self, name: str) -> Tool:
        return Tool(
            name=name,
            description=self.description,
            input_schema=self.input.model_json_schema(),
            output_schema=self.output.model_json_schema(),
            annotations=ToolAnnotations(
                read_only_hint=self.only_reads,
                destructive_hint=False,
                idempotent_hint=True,
                open_world_hint=False,
            ),
        )


_LARGEST_REQUEST = 64_000  # bytes. The longest question is far shorter


def create_app(
    database: Database, verifier: CredentialVerifier, embedder: Embedder, *, hosts: list[str]
) -> ASGIApp:
    """Return the web application. `hosts` are the only names it answers to."""

    async def search(database: Database, who: TurnIdentity, wanted: SearchInput) -> BaseModel:
        return await search_handbook(database, who, wanted, embedder)

    # Everything that a model can do. None of it records leave or decides anything.
    tools = {
        "search_handbook": _Tool(
            "Find passages in the company's handbook that may answer a question.",
            SearchInput,
            SearchResult,
            search,
        ),
        "get_leave_balance": _Tool(
            "Show how many days of leave the person has left, for each type of leave.",
            BalanceInput,
            BalanceResult,
            get_leave_balance,
        ),
        "propose_leave": _Tool(
            "Prepare a request for leave. The person decides on it afterwards. Nothing is recorded"
            " here. A turn can prepare one request.",
            ProposeInput,
            ProposeResult,
            propose_leave,
            only_reads=False,
        ),
    }

    async def list_tools(
        _: ServerRequestContext[object], __: PaginatedRequestParams | None
    ) -> ListToolsResult:
        return ListToolsResult(tools=[tool.as_listed(name) for name, tool in tools.items()])

    async def call_tool(
        context: ServerRequestContext[object], call: CallToolRequestParams
    ) -> CallToolResult:
        if (tool := tools.get(call.name)) is None:
            raise MCPError(INVALID_PARAMS, "There is no such tool")
        if context.request is None:
            raise TypeError
        who = identity_of(context.request)
        started = monotonic()
        try:
            # From JSON, because only then a date must be written as a date.
            wanted = tool.input.model_validate_json(json.dumps(call.arguments or {}))
        except ValidationError as error:
            return _refuse(f"Invalid input: {_name_field(error)}")
        try:
            result = await tool.run(database, who, wanted)
        except Exception as error:  # noqa: BLE001 (the caller must learn nothing about it)
            log("tool_failed", level="error", error=error, kind=call.name, turn_id=who.turn_id)
            return _refuse("unavailable")
        log(
            "tool_finished",
            kind=call.name,
            turn_id=who.turn_id,
            status=getattr(result, "status", None),
            seconds=round(monotonic() - started, 3),
        )
        return CallToolResult(
            content=[TextContent(type="text", text=result.model_dump_json())],
            structured_content=result.model_dump(mode="json"),
        )

    server: Server[object] = Server(
        "penstroke-tools", on_list_tools=list_tools, on_call_tool=call_tool
    )
    app = server.streamable_http_app(
        stateless_http=True,
        json_response=True,
        max_request_body_size=_LARGEST_REQUEST,
        transport_security=TransportSecuritySettings(allowed_hosts=hosts),
        custom_starlette_routes=[Route(OPEN_PATH, _health)],
    )
    return RequireCredential(app, verifier)


async def _health(_: Request) -> PlainTextResponse:
    return PlainTextResponse("ok")


def _refuse(reason: str) -> CallToolResult:
    return CallToolResult(content=[TextContent(type="text", text=reason)], is_error=True)


def _name_field(error: ValidationError) -> str:
    """Name the first bad field, but never repeat a value, or a name that could be text."""
    name = str(error.errors()[0]["loc"][0])
    return name if re.fullmatch(r"[a-z_]{1,40}", name) else "an unknown field"
