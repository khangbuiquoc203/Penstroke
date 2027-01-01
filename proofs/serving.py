"""Run a web application on a free port, and call the tools server the way the worker does."""

from __future__ import annotations

import asyncio
import socket
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import TYPE_CHECKING

import httpx2
import uvicorn
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from mcp import Client
from mcp.client.streamable_http import streamable_http_client

from penstroke.core.credential import CredentialIssuer, CredentialVerifier
from penstroke.core.database import Database
from penstroke.tools_server.app import create_app
from proofs.fake_embedding import FakeEmbedder

if TYPE_CHECKING:
    from collections.abc import AsyncIterator
    from pathlib import Path

    from starlette.types import ASGIApp

    from penstroke.tools_server.search import Embedder

ISSUER = "https://front-door.test"
AUDIENCE = "https://tools.test/mcp"

SIGNING_KEY = Ed25519PrivateKey.generate()
issuer = CredentialIssuer(private_key=SIGNING_KEY, key_id="k1", issuer=ISSUER, audience=AUDIENCE)
verifier = CredentialVerifier(
    public_keys={"k1": SIGNING_KEY.public_key()}, issuer=ISSUER, audience=AUDIENCE
)


@dataclass(frozen=True)
class ToolsServer:
    """One running copy."""

    address: str

    @asynccontextmanager
    async def client(self, credential: str) -> AsyncIterator[Client]:
        """Connect with a credential, as the agent worker does."""
        headers = {"Authorization": f"Bearer {credential}"}
        async with (
            httpx2.AsyncClient(headers=headers) as http,
            Client(streamable_http_client(f"{self.address}/mcp", http_client=http)) as client,
        ):
            yield client


def open_socket() -> tuple[socket.socket, int]:
    """Take a free port now, for an application that must know its own address."""
    at = socket.create_server(("127.0.0.1", 0))
    return at, at.getsockname()[1]


@asynccontextmanager
async def serve(
    app: ASGIApp, at: socket.socket | None = None, certificate: Path | None = None
) -> AsyncIterator[str]:
    """Serve an application on this machine only, and return its address."""
    config = uvicorn.Config(
        app,
        port=0,
        log_config=None,
        lifespan="auto",
        timeout_graceful_shutdown=1,
        ssl_certfile=certificate,
    )
    server = uvicorn.Server(config)
    running = asyncio.create_task(server.serve([at] if at else None))
    while not server.started:
        if running.done():
            running.result()
            msg = "The server did not start"
            raise RuntimeError(msg)
        await asyncio.sleep(0.01)
    try:
        port = server.servers[0].sockets[0].getsockname()[1]
        yield f"http://127.0.0.1:{port}"
    finally:
        server.should_exit = True
        await running


@asynccontextmanager
async def run_tools_server(
    url: str, embedder: Embedder | None = None
) -> AsyncIterator[ToolsServer]:
    """Start one copy of the tools server, with a stand-in for the embedding model by default."""
    async with Database(url) as database:
        app = create_app(database, verifier, embedder or FakeEmbedder(), hosts=["127.0.0.1:*"])
        async with serve(app) as address:
            yield ToolsServer(address)
