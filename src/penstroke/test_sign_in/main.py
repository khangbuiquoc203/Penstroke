"""Start the test sign-in, and only for a trial on this machine."""

from __future__ import annotations

import sys
from pathlib import Path  # noqa: TC003 (settings need it while running)

import uvicorn
from pydantic import AnyHttpUrl

from penstroke.core.addresses import Addresses
from penstroke.core.errors import RefusedError
from penstroke.core.logging import configure, log
from penstroke.core.settings import MissingSettingsError, Settings, load
from penstroke.test_sign_in.app import create_app, read_people


class SignInSettings(Settings):
    """What the service needs."""

    front_door_address: str
    front_door_companies: list[str]
    test_sign_in_address: AnyHttpUrl  # as the browser sees it
    test_sign_in_people: Path  # a folder


def refuse_real_use(front_door_address: str) -> None:
    """Stop unless Penstroke runs on this machine. Anyone could sign in as anyone."""
    if AnyHttpUrl(front_door_address).host != "localhost":
        problem = "The test sign-in has no passwords. It runs only for an address on localhost."
        raise RefusedError(problem)


def main() -> int:
    """Run until stopped."""
    configure()
    try:
        settings = load(SignInSettings)
        refuse_real_use(settings.front_door_address)
    except (MissingSettingsError, RefusedError) as error:
        print(error, file=sys.stderr)
        return 1
    addresses = Addresses(settings.front_door_address, settings.front_door_companies)
    callbacks = {f"{address}/sign-in/callback": slug for address, slug in addresses.all().items()}
    address = str(settings.test_sign_in_address).rstrip("/")
    app = create_app(address, callbacks, read_people(settings.test_sign_in_people))
    log("started")
    port = settings.test_sign_in_address.port or 80
    uvicorn.run(app, host="0.0.0.0", port=port, log_config=None, access_log=False)  # noqa: S104
    return 0


if __name__ == "__main__":
    sys.exit(main())
