"""Start the action service."""

from __future__ import annotations

import sys

from pydantic import PostgresDsn  # noqa: TC002 (settings need it while running)

from penstroke.action_service.act import serve
from penstroke.core.database import Database, run
from penstroke.core.logging import configure, log
from penstroke.core.settings import MissingSettingsError, Settings, load


class _ActionServiceSettings(Settings):
    action_service_database_url: PostgresDsn


async def _serve(settings: _ActionServiceSettings) -> None:
    url = str(settings.action_service_database_url)
    async with Database(url) as database:
        log("started")
        await serve(database, url)


def main() -> int:
    """Run until stopped. A missing setting stops it at once."""
    configure()
    try:
        run(_serve(load(_ActionServiceSettings)))
    except MissingSettingsError as error:
        print(error, file=sys.stderr)  # names settings, never values
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
