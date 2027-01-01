"""Apply the numbered files in `migrations/`, each one completely or not at all."""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import TYPE_CHECKING

import psycopg

from penstroke.core.errors import RefusedError

if TYPE_CHECKING:
    from psycopg import Connection

FOLDER = Path(__file__).parents[3] / "migrations"

_LOCK = 4_737_001  # any fixed number; two runs at once would apply a file twice


def migrate(connection: Connection) -> list[str]:
    """Bring the database up to date and return the names of the files applied now."""
    connection.autocommit = True  # each file gets its own transaction below
    connection.execute("SELECT pg_advisory_lock(%s)", [_LOCK])
    try:
        connection.execute(
            "CREATE TABLE IF NOT EXISTS applied_migration (name text PRIMARY KEY,"
            " sha256 bytea NOT NULL, applied_at timestamptz NOT NULL DEFAULT now())"
        )
        waiting = _find_waiting(connection)
        for file in waiting:
            _apply(connection, file)
    finally:
        connection.execute("SELECT pg_advisory_unlock(%s)", [_LOCK])
    return [file.name for file in waiting]


def _find_waiting(connection: Connection) -> list[Path]:
    """Return the files to apply, after checking that history has not been changed."""
    files = {file.name: file for file in sorted(FOLDER.glob("*.sql"))}
    rows = connection.execute("SELECT name, sha256 FROM applied_migration ORDER BY name").fetchall()
    applied: dict[str, bytes] = dict(rows)
    problems = [f"{name} was applied, but the file is gone" for name in applied.keys() - files]
    problems += [
        f"{name} was edited after it was applied. Add a new file instead"
        for name, digest in applied.items()
        if name in files and _digest(files[name]) != digest
    ]
    waiting = [name for name in files if name not in applied]
    problems += [
        f"{name} comes before a file that was already applied. Give it a higher number"
        for name in waiting
        if applied and name < max(applied)
    ]
    if problems:
        raise RefusedError(*sorted(problems))
    return [files[name] for name in waiting]


def _apply(connection: Connection, file: Path) -> None:
    try:
        with connection.transaction():
            connection.execute(file.read_bytes())
            connection.execute(
                "INSERT INTO applied_migration (name, sha256) VALUES (%s, %s)",
                [file.name, _digest(file)],
            )
    except psycopg.Error as error:
        problem = f"{file.name} failed and was undone: {error.diag.message_primary or error}"
        raise RefusedError(problem) from error


def _digest(file: Path) -> bytes:
    """Hash the text. Git may change line endings, and that is not an edit."""
    return hashlib.sha256(file.read_bytes().replace(b"\r\n", b"\n")).digest()
