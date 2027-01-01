"""Shared fixtures. Tests that need a database get a real one."""

from __future__ import annotations

import uuid
from typing import TYPE_CHECKING, Any

import psycopg
import pytest
from psycopg import sql

from proofs.throwaway import ACCOUNTS_ONLY, new_database, remove_server, start_server

if TYPE_CHECKING:
    from collections.abc import Iterator

    from proofs.throwaway import Database


def _container_name(run_id: str) -> str:
    return f"penstroke-test-{run_id}"


_RUN_ID = pytest.StashKey[str]()


def pytest_configure(config: pytest.Config) -> None:
    """Give the run an ID. Parallel workers receive theirs from the main process."""
    worker_input = getattr(config, "workerinput", {})
    config.stash[_RUN_ID] = worker_input.get("penstroke_run", uuid.uuid4().hex)


@pytest.hookimpl(optionalhook=True)
def pytest_configure_node(node: Any) -> None:  # noqa: ANN401 (a pytest-xdist type)
    """Pass the ID on, so that all workers share one database server."""
    node.workerinput["penstroke_run"] = node.config.stash[_RUN_ID]


def pytest_sessionfinish(session: pytest.Session) -> None:
    """Remove the server when the main process ends, which is after every worker."""
    if not hasattr(session.config, "workerinput") and _RUN_ID in session.config.stash:
        remove_server(_container_name(session.config.stash[_RUN_ID]))


@pytest.fixture(scope="session")
def postgres_server(request: pytest.FixtureRequest) -> str:
    """Return the address of a throwaway PostgreSQL server, shared by all workers."""
    return start_server(_container_name(request.config.stash[_RUN_ID]))


@pytest.fixture
def empty_database(postgres_server: str) -> Iterator[str]:
    """Return the address of a new, empty database that only this test uses."""
    name = f"test_{uuid.uuid4().hex}"
    with psycopg.connect(f"{postgres_server} dbname=postgres", autocommit=True) as admin:
        admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
        yield f"{postgres_server} dbname={name}"
        admin.execute(sql.SQL("DROP DATABASE {} WITH (FORCE)").format(sql.Identifier(name)))


@pytest.fixture
def database(postgres_server: str) -> Iterator[Database]:
    """Return a database with accounts, tables and walls, but no data."""
    with new_database(postgres_server) as database:
        yield database


@pytest.fixture
def unmigrated_database(postgres_server: str) -> Iterator[Database]:
    """Return a database with accounts, but no tables."""
    with new_database(postgres_server, ACCOUNTS_ONLY) as database:
        yield database
