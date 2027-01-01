"""One web address per company: `clef.example.com` belongs to `clef`."""

from __future__ import annotations

from typing import TYPE_CHECKING
from urllib.parse import urlsplit

if TYPE_CHECKING:
    from collections.abc import Collection


class Addresses:
    """The companies that this installation serves. Any other address is unknown."""

    def __init__(self, base: str, companies: Collection[str]) -> None:
        parts = urlsplit(base)
        self._scheme = parts.scheme
        self._companies = {f"{slug}.{parts.netloc}".lower(): slug for slug in companies}

    def company_at(self, host: str) -> str | None:
        """Return the company for the host of a request, or None."""
        return self._companies.get(host.lower())

    def all(self) -> dict[str, str]:
        """Return every address with its company."""
        return {f"{self._scheme}://{host}": slug for host, slug in self._companies.items()}

    def of(self, company: str) -> str:
        """Return the address of one company, without a slash at the end."""
        return next(address for address, slug in self.all().items() if slug == company)
