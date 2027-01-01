"""Read migrations/access.toml for tests. Written apart from the product's own reader."""

from __future__ import annotations

import tomllib
from pathlib import Path
from typing import Any

CONTRACT = tomllib.loads(
    (Path(__file__).parent.parent / "migrations" / "access.toml").read_text(encoding="utf-8")
)
ACCOUNTS: list[str] = list(CONTRACT["accounts"])
TABLES: dict[str, dict[str, Any]] = CONTRACT["tables"]
# Every table with data of companies. The other one belongs to `penstroke migrate`.
OF_COMPANIES = [name for name in TABLES if name != "applied_migration"]


def may(account: str, permission: str, table: str) -> bool:
    """Say whether the contract gives an account this permission."""
    return permission in TABLES[table].get(account, [])


def with_wall(wall: str) -> list[str]:
    """Return the tables that have this kind of wall."""
    return [name for name, table in TABLES.items() if table["wall"] == wall]
