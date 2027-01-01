"""Ways to look at the database that both the tests and the controls use."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import psycopg
from psycopg import errors, sql

from tests.access import TABLES, may

if TYPE_CHECKING:
    from uuid import UUID

    from proofs.throwaway import Database

# Permissions are checked before any row is touched, so none of these changes anything.
_ATTEMPTS = {
    "read": "SELECT {column} FROM {table} WHERE false",
    "add": "INSERT INTO {table} ({column}) SELECT (NULL::{table}).{column} WHERE false",
    "change": "UPDATE {table} SET {column} = NULL WHERE false",
    "delete": "DELETE FROM {table} WHERE false",
}


def find_wrong_permissions(database: Database, account: str) -> list[str]:
    """Try every operation on every column, and list what differs from the contract."""
    wrong = []
    with psycopg.connect(database.account(account)) as connection:
        for table, rules in TABLES.items():
            columns = _columns(database, table)
            fixed = rules.get("set_by_database", [])
            changeable = rules.get("change_only", columns)
            for column in columns:
                expected = {
                    "read": may(account, "read", table)
                    or (account == "cleanup" and column in rules.get("cleanup_reads", [])),
                    "add": may(account, "add", table) and column not in fixed,
                    "change": may(account, "change", table) and column in changeable,
                    "delete": may(account, "delete", table),
                }
                for permission, allowed in expected.items():
                    if _is_allowed(connection, permission, table, column) != allowed:
                        problem = "refused" if allowed else "allowed"
                        wrong.append(f"{permission} {table}.{column}: {problem}")
    return wrong


def _columns(database: Database, table: str) -> list[str]:
    with psycopg.connect(database.admin) as admin:
        rows = admin.execute(
            "SELECT attname FROM pg_attribute"
            " WHERE attrelid = %s::regclass AND attnum > 0 AND NOT attisdropped",
            [table],
        ).fetchall()
    return [name for (name,) in rows]


def _is_allowed(connection: psycopg.Connection, permission: str, table: str, column: str) -> bool:
    statement = sql.SQL(_ATTEMPTS[permission]).format(
        table=sql.Identifier(table), column=sql.Identifier(column)
    )
    try:
        with connection.transaction():
            connection.execute(statement)
    except errors.InsufficientPrivilege, errors.GeneratedAlways:
        return False
    return True


def stand_as(
    connection: psycopg.Connection, company_id: UUID | None, person_no: int | None
) -> None:
    """Set the wall settings the way `core.database` does, for the current transaction."""
    connection.execute(
        "SELECT set_config('penstroke.company_id', %s, true),"
        " set_config('penstroke.person_no', %s, true)",
        [str(company_id or ""), str(person_no or "")],
    )


def whose_rows(connection: psycopg.Connection, table: str) -> set[Any]:
    """Return the companies, and people if the table is private, whose rows are visible."""
    private = TABLES[table]["wall"] == "person"
    columns = "company_id, person_no" if private else "company_id"
    query = sql.SQL("SELECT DISTINCT {} FROM {}").format(sql.SQL(columns), sql.Identifier(table))
    return set(connection.execute(query).fetchall())
