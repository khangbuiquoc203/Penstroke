"""Settings from the environment. A part that lacks one does not start."""

from __future__ import annotations

from pydantic import ValidationError
from pydantic_settings import BaseSettings, SettingsConfigDict

_PREFIX = "PENSTROKE_"


class Settings(BaseSettings):
    """Each part lists what it needs in a subclass. Secrets use `SecretStr`."""

    model_config = SettingsConfigDict(env_prefix=_PREFIX, frozen=True, hide_input_in_errors=True)


class MissingSettingsError(Exception):
    """Names the settings that are missing or not valid, but never shows a value."""


def load[Chosen: Settings](kind: type[Chosen]) -> Chosen:
    """Read the settings of a part, or say which ones are wrong."""
    try:
        return kind()
    except ValidationError as error:
        names = sorted({f"{_PREFIX}{str(item['loc'][0]).upper()}" for item in error.errors()})
        msg = f"These settings are missing or not valid: {', '.join(names)}"
        raise MissingSettingsError(msg) from None
