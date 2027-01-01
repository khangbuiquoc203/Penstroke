"""Start the tools server."""

from __future__ import annotations

import sys
from pathlib import Path  # noqa: TC003 (settings need it while running)

import uvicorn
from pydantic import AnyHttpUrl, PostgresDsn  # noqa: TC002 (settings need them while running)

from penstroke.core.credential import CredentialVerifier
from penstroke.core.database import Database, run
from penstroke.core.errors import RefusedError
from penstroke.core.keys import read_public_keys
from penstroke.core.logging import configure, log
from penstroke.core.settings import MissingSettingsError, Settings, load
from penstroke.embedding.embed import LocalEmbedder
from penstroke.tools_server.app import create_app


class _ToolsServerSettings(Settings):
    tools_server_database_url: PostgresDsn
    turn_public_keys: Path  # a folder
    front_door_address: str  # who issues credentials
    tools_server_address: AnyHttpUrl  # who they are for: this server, as the worker calls it


async def _serve(settings: _ToolsServerSettings) -> None:
    address = settings.tools_server_address
    verifier = CredentialVerifier(
        public_keys=read_public_keys(settings.turn_public_keys),
        issuer=settings.front_door_address,
        audience=str(address),
    )
    async with Database(str(settings.tools_server_database_url)) as database:
        app = create_app(
            database, verifier, LocalEmbedder(), hosts=[f"{address.host}:{address.port}"]
        )
        config = uvicorn.Config(
            app,
            host="0.0.0.0",  # noqa: S104 (a container's own network)
            port=address.port or 80,
            log_config=None,
            access_log=False,
        )
        log("started")
        await uvicorn.Server(config).serve()


def main() -> int:
    """Run until stopped. A missing setting or key stops it at once."""
    configure()
    try:
        run(_serve(load(_ToolsServerSettings)))
    except (MissingSettingsError, RefusedError) as error:
        print(error, file=sys.stderr)  # names settings and files, never values
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
