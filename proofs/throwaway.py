"""A real PostgreSQL server that is thrown away afterwards, for tests and proofs."""

from __future__ import annotations

import subprocess
import time
import tomllib
import uuid
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

import psycopg
from psycopg import sql

from penstroke.ops.migrate import migrate

if TYPE_CHECKING:
    from collections.abc import Iterator

_ROOT = Path(__file__).parent.parent
# The same image as in production (compose.yaml).
IMAGE = (
    "pgvector/pgvector:1.0.0-pg18"
    "@sha256:63e9cea029fb69c2afb405eadc3e39e40d0619028d7745d203c04fd3352d3f2d"
)
PASSWORD = "only-for-throwaway-tests"  # noqa: S105
START_LIMIT_SECONDS = 60
INIT_ACCOUNTS = _ROOT / "deploy" / "postgres" / "init-accounts.sh"
ACCOUNTS_ONLY = "template_accounts"  # accounts and extension, no tables
MIGRATED = "template_migrated"  # everything, but no data


class ServerError(Exception):
    """The database server could not be prepared."""


def start_server(name: str, *, lasting_port: int | None = None) -> str:
    """Return the address of the server with this name, and start it if nobody has yet.

    Docker refuses a second container with the same name, so only one process starts it.
    With `lasting_port`, the data is on disk as in production, and survives `restart_server`.
    """
    if lasting_port is None:
        storage, port = ["--rm", "--tmpfs", "/var/lib/postgresql"], ""
        settings = ["-c", "fsync=off"]
    else:
        storage, port, settings = [], str(lasting_port), []
    started = _docker(
        "run", "--detach", *storage, "--name", name,
        "--env", f"POSTGRES_PASSWORD={PASSWORD}",
        "--publish", f"127.0.0.1:{port}:5432",
        IMAGE,
        *settings, "-c", "max_connections=300",
    )  # fmt: skip
    if started.returncode != 0 and b"already in use" not in started.stderr:
        msg = f"PostgreSQL did not start. Is Docker running?\n{started.stderr.decode()}"
        raise ServerError(msg)
    address = _wait_until_ready(name)
    if started.returncode == 0:
        _build_templates(name, address)
    _wait_for_templates(address)
    return address


def remove_server(name: str) -> None:
    """Remove the server and everything in it."""
    _docker("rm", "--force", "--volumes", name)


def restart_server(name: str) -> None:
    """Kill a server that was started with `lasting_port`, and start it again."""
    for command in ("kill", "start"):
        done = _docker(command, name)
        if done.returncode != 0:
            msg = f"docker {command} failed: {done.stderr.decode()}"
            raise ServerError(msg)


@contextmanager
def new_database(server: str, template: str = MIGRATED) -> Iterator[Database]:
    """Copy a prepared database, and remove the copy afterwards."""
    name = f"test_{uuid.uuid4().hex}"
    # No connection stays open meanwhile: a proof may kill the server.
    with psycopg.connect(f"{server} dbname=postgres", autocommit=True) as admin:
        _copy(admin, template, name)
    yield Database(server, name)
    with psycopg.connect(f"{server} dbname=postgres", autocommit=True) as admin:
        admin.execute(sql.SQL("DROP DATABASE {} WITH (FORCE)").format(sql.Identifier(name)))


@dataclass(frozen=True)
class Database:
    """A database that only one test or proof uses."""

    server: str
    name: str

    @property
    def admin(self) -> str:
        """The address for the superuser, who can look behind every wall."""
        return f"{self.server} dbname={self.name}"

    def account(self, account: str) -> str:
        """Return the address for one of our accounts, such as `front_door`."""
        return _as(self.server, self.name, account)

    def url(self, account: str) -> str:
        """Return the same address in the form that settings use."""
        parts = dict(item.split("=", 1) for item in self.account(account).split())
        return (
            f"postgresql://{parts['user']}:{parts['password']}"
            f"@{parts['host']}:{parts['port']}/{parts['dbname']}"
        )


def _docker(*args: str, stdin: bytes | None = None) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run(["docker", *args], capture_output=True, check=False, input=stdin)


def _build_templates(container: str, address: str) -> None:
    """Prepare two databases that tests copy, using the real script and migrations."""
    building = "building"
    with psycopg.connect(f"{address} dbname=postgres", autocommit=True) as admin:
        admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(building)))
        contract = tomllib.loads((_ROOT / "migrations/access.toml").read_text(encoding="utf-8"))
        accounts = contract["accounts"]
        passwords = [f"--env=PENSTROKE_{name.upper()}_PASSWORD={PASSWORD}" for name in accounts]
        made = _docker(
            "exec", "--interactive", "--env=POSTGRES_USER=postgres",
            f"--env=POSTGRES_DB={building}", *passwords, container, "bash", "-s",
            stdin=INIT_ACCOUNTS.read_bytes(),
        )  # fmt: skip
        if made.returncode != 0:
            msg = f"init-accounts.sh failed:\n{made.stderr.decode()}"
            raise ServerError(msg)
        _copy(admin, building, ACCOUNTS_ONLY)
        with psycopg.connect(_as(address, building, "migration")) as connection:
            migrate(connection)
        admin.execute(
            sql.SQL("ALTER DATABASE {} RENAME TO {}").format(
                sql.Identifier(building), sql.Identifier(MIGRATED)
            )
        )


def _wait_for_templates(address: str) -> None:
    deadline = time.monotonic() + START_LIMIT_SECONDS
    query = "SELECT 1 FROM pg_database WHERE datname = %s"
    with psycopg.connect(f"{address} dbname=postgres", autocommit=True) as admin:
        while time.monotonic() < deadline:
            if admin.execute(query, [MIGRATED]).fetchone():
                return
            time.sleep(0.05)
    msg = "The test databases were not prepared. See the first error of the other worker."
    raise ServerError(msg)


def _copy(admin: psycopg.Connection, template: str, name: str) -> None:
    admin.execute(
        sql.SQL("CREATE DATABASE {} TEMPLATE {}").format(
            sql.Identifier(name), sql.Identifier(template)
        )
    )


def _as(address: str, database: str, account: str) -> str:
    return f"{address} dbname={database} user=penstroke_{account}"


def _wait_until_ready(name: str) -> str:
    deadline = time.monotonic() + START_LIMIT_SECONDS
    while time.monotonic() < deadline:
        port = _docker("port", name, "5432/tcp").stdout.decode().strip().rpartition(":")[2]
        if port:
            address = f"host=127.0.0.1 port={port} user=postgres password={PASSWORD}"
            try:
                # The image restarts the server once while it sets itself up, and listens on
                # the network only after that. So one good connection is enough.
                psycopg.connect(f"{address} dbname=postgres", connect_timeout=2).close()
            except psycopg.OperationalError:
                pass
            else:
                return address
        time.sleep(0.1)
    msg = f"PostgreSQL was not ready within {START_LIMIT_SECONDS} seconds"
    raise ServerError(msg)
