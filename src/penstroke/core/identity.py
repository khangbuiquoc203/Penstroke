"""A company's ID, calculated from its address name."""

from __future__ import annotations

from uuid import UUID, uuid5

# Must never change: every stored company ID depends on it.
_NAMESPACE = UUID("6f1c9a52-3f0e-4b8e-9d57-2c1f7f0b8a41")


def company_id_for(slug: str) -> UUID:
    """Return the ID of the company with this address name, such as `clef`.

    No part can look a company up before its wall is set, so the ID must not need a lookup.
    It is not a secret and gives no access.
    """
    return uuid5(_NAMESPACE, slug)
