"""The one error whose text is meant for the person who ran a command."""

from __future__ import annotations


class RefusedError(Exception):
    """Nothing was changed. The message says why, one problem per line."""

    def __init__(self, *problems: str) -> None:
        super().__init__("\n".join(problems))
