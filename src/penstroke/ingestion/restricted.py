"""Find pages that only some people may read. Penstroke has no rights per page."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Mapping

_LIMITING = {"visibility", "access", "audience"}
_OPEN = {"public", "company", "company-wide", "everyone"}


def is_restricted(header: Mapping[str, object]) -> bool:
    """Say whether a header limits who may read. A value that we do not know counts as a limit."""
    for name, value in header.items():
        field = name.strip().lower()
        if field in _LIMITING and not (isinstance(value, str) and value.strip().lower() in _OPEN):
            return True
        if field == "private" and value is not False:
            return True
    return False
