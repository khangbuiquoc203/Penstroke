"""Every part at once, in this process and over real connections. Only the model is a stand-in."""

from __future__ import annotations

import asyncio
import threading
from contextlib import asynccontextmanager, contextmanager
from dataclasses import dataclass
from typing import TYPE_CHECKING

import httpx2

from penstroke.action_service.act import serve as act_until_stopped
from penstroke.agent_worker.tools_client import Tools
from penstroke.agent_worker.worker import Worker
from penstroke.core.addresses import Addresses
from penstroke.core.database import Database as Connections
from penstroke.core.database import run
from penstroke.core.keys import derive_secret
from penstroke.front_door.app import FrontDoor, create_app
from penstroke.front_door.events import Progress
from penstroke.front_door.session import Sessions
from penstroke.front_door.sign_in import Provider, SignIn
from penstroke.model_gateway.gateway import STANDARD, Gateway, Policy
from penstroke.test_sign_in.app import create_app as create_sign_in
from proofs.serving import SIGNING_KEY, issuer, open_socket, run_tools_server, serve, verifier

if TYPE_CHECKING:
    from collections.abc import AsyncIterator, Iterator
    from pathlib import Path

    from penstroke.model_gateway.gateway import Provider as ModelProvider
    from penstroke.test_sign_in.app import Person
    from penstroke.tools_server.search import Embedder
    from proofs.throwaway import Database

_AT_ONCE = 8  # questions, as in production

# With one, the front door speaks HTTPS. Safari's engine keeps our cookies only then: unlike the
# others, it does not accept a "Secure" cookie from http://localhost.
CERTIFICATE: Path | None = None


@dataclass(frozen=True)
class WholeSystem:
    """A running installation."""

    addresses: Addresses
    sessions: Sessions
    port: int


@asynccontextmanager
async def run_everything(
    database: Database,
    model: ModelProvider,
    people: list[Person],
    embedder: Embedder | None = None,
    policy: Policy = STANDARD["standard"],
) -> AsyncIterator[WholeSystem]:
    """Start front door, test sign-in, tools server, one agent worker and one action service."""
    door, door_port = open_socket()
    sign_in, sign_in_port = open_socket()
    scheme = "https" if CERTIFICATE else "http"
    addresses = Addresses(f"{scheme}://localhost:{door_port}", {one.company for one in people})
    callbacks = {f"{address}/sign-in/callback": slug for address, slug in addresses.all().items()}
    issuer_address = f"http://localhost:{sign_in_port}"
    sessions = Sessions(derive_secret(SIGNING_KEY, "session"))
    url, worker_url = database.url("front_door"), database.url("agent_worker")
    actor_url = database.url("action_service")
    async with (
        serve(create_sign_in(issuer_address, callbacks, people), sign_in) as sign_in_internal,
        run_tools_server(database.url("tools_server"), embedder) as tools,
        Connections(url, size=10) as connections,
        Connections(worker_url, size=_AT_ONCE) as worker_connections,
        Connections(actor_url) as actor_connections,
        Progress(url) as progress,
        httpx2.AsyncClient() as http,
    ):
        app = create_app(
            FrontDoor(
                database=connections,
                addresses=addresses,
                sessions=sessions,
                sign_in=SignIn(Provider(issuer_address, sign_in_internal), http, b"a" * 32),
                issuer=issuer,
                progress=progress,
            )
        )
        gateway = Gateway(model, {"standard": policy})
        worker = Worker(worker_connections, verifier, gateway, Tools(f"{tools.address}/mcp"))
        working = [
            asyncio.create_task(worker.run(worker_url, at_once=_AT_ONCE)),
            asyncio.create_task(act_until_stopped(actor_connections, actor_url)),
        ]
        try:
            async with serve(app, door, CERTIFICATE):
                yield WholeSystem(addresses, sessions, door_port)
        finally:
            for task in working:
                task.cancel()
            await asyncio.wait(working)


@contextmanager
def everything_in_background(
    database: Database, model: ModelProvider, people: list[Person]
) -> Iterator[WholeSystem]:
    """Do the same in a thread, for tests that drive a browser and may not wait themselves."""
    started = threading.Event()
    systems: list[WholeSystem] = []
    stop: list[tuple[asyncio.AbstractEventLoop, asyncio.Event]] = []

    async def go() -> None:
        async with run_everything(database, model, people) as system:
            stopping = asyncio.Event()
            stop.append((asyncio.get_running_loop(), stopping))
            systems.append(system)
            started.set()
            await stopping.wait()

    def work() -> None:
        try:
            run(go())
        finally:
            started.set()

    thread = threading.Thread(target=work)
    thread.start()
    started.wait()
    if not systems:
        thread.join()
        msg = "The system did not start"
        raise RuntimeError(msg)
    try:
        yield systems[0]
    finally:
        loop, stopping = stop[0]
        loop.call_soon_threadsafe(stopping.set)
        thread.join()
