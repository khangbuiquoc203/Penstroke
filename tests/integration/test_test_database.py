"""The test database must be the real thing, or later proofs mean nothing."""

from __future__ import annotations

import psycopg


def test_it_is_the_planned_version_with_vectors(empty_database: str) -> None:
    with psycopg.connect(empty_database) as connection:
        connection.execute("CREATE EXTENSION vector")
        version = connection.info.server_version // 10_000
        row = connection.execute(
            "SELECT extversion FROM pg_extension WHERE extname = 'vector'"
        ).fetchone()
    assert version == 18
    assert row == ("1.0.0",)


def test_each_test_gets_its_own_database_first(empty_database: str) -> None:
    _claim_the_database(empty_database)


def test_each_test_gets_its_own_database_second(empty_database: str) -> None:
    _claim_the_database(empty_database)


def _claim_the_database(address: str) -> None:
    """Fail if another test has left a table behind."""
    with psycopg.connect(address) as connection:
        connection.execute("CREATE TABLE claimed ()")
