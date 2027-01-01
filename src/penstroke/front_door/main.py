"""Start the front door."""

from __future__ import annotations

import sys
from pathlib import Path  # noqa: TC003 (settings need it while running)

import httpx2
import uvicorn
from pydantic import AnyHttpUrl, PostgresDsn

from penstroke.core.addresses import Addresses
from penstroke.core.credential import CredentialIssuer
from penstroke.core.database import Database, run
from penstroke.core.errors import RefusedError
from penstroke.core.keys import derive_secret, read_private_key
from penstroke.core.logging import configure, log
from penstroke.core.settings import MissingSettingsError, Settings, load
from penstroke.front_door.app import FrontDoor, create_app
from penstroke.front_door.events import Progress
from penstroke.front_door.session import Sessions
from penstroke.front_door.sign_in import Provider, SignIn


class _FrontDoorSettings(Settings):
    front_door_database_url: PostgresDsn
    front_door_address: str  # companies are one level below: clef.localhost
    front_door_companies: list[str]
    turn_private_key: Path  # a folder
    tools_server_address: AnyHttpUrl  # who turn credentials are for
    sign_in_address: str  # as the browser sees it
    sign_in_internal_address: str  # from here


async def _serve(settings: _FrontDoorSettings) -> None:
    key_id, key = read_private_key(settings.turn_private_key)
    url = str(settings.front_door_database_url)
    provider = Provider(settings.sign_in_address, settings.sign_in_internal_address)
    async with (
        Database(url, size=10) as database,
        Progress(url) as progress,
        httpx2.AsyncClient(timeout=10) as http,
    ):
        parts = FrontDoor(
            database=database,
            addresses=Addresses(settings.front_door_address, settings.front_door_companies),
            sessions=Sessions(derive_secret(key, "session")),
            sign_in=SignIn(provider, http, derive_secret(key, "sign-in attempt")),
            issuer=CredentialIssuer(
                private_key=key,
                key_id=key_id,
                issuer=settings.front_door_address,
                audience=str(settings.tools_server_address),
            ),
            progress=progress,
        )
        config = uvicorn.Config(
            create_app(parts),
            host="0.0.0.0",  # noqa: S104 (a container's own network)
            port=AnyHttpUrl(settings.front_door_address).port or 80,
            log_config=None,
            access_log=False,
            server_header=False,
            timeout_graceful_shutdown=5,  # open progress lines would keep it waiting
        )
        log("started")
        await uvicorn.Server(config).serve()


def main() -> int:
    """Run until stopped. A missing setting or key stops it at once."""
    configure()
    try:
        run(_serve(load(_FrontDoorSettings)))
    except (MissingSettingsError, RefusedError) as error:
        print(error, file=sys.stderr)  # names settings and files, never values
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
