"""Forget one person, or remove one company with everything it has."""

from __future__ import annotations

from typing import TYPE_CHECKING

from psycopg import sql

from penstroke.core.balance import lock_person
from penstroke.core.errors import RefusedError
from penstroke.ops.retention import delete, exists

if TYPE_CHECKING:
    from uuid import UUID

    from psycopg import AsyncConnection

    from penstroke.core.database import Database

# In this order, because later rows are what earlier ones refer to.
_OF_A_PERSON = [
    "turn_result", "turn_pin", "turn", "message", "conversation", "leave_allowance", "employee",
]  # fmt: skip
_OF_A_COMPANY = [
    "action_queue", "turn_queue", "decision", "proposal", "action", "audit_entry",
    *_OF_A_PERSON,
    "company_usage", "passage", "handbook_version", "leave_type", "company_holiday", "company",
]  # fmt: skip

_WITH_COMPANY = """
    SELECT relation.oid::regclass::text
    FROM pg_class AS relation JOIN pg_attribute ON attrelid = relation.oid
    WHERE relkind IN ('r', 'p') AND attname = 'company_id' AND NOT attisdropped
    ORDER BY 1
"""


async def forget_person(database: Database, company_id: UUID, person_no: int) -> None:
    """Delete who the person is and what they wrote. Recorded leave keeps only the number."""
    async with database.session(company_id) as connection:
        # Nothing may be recorded for this person between the look and the end.
        await lock_person(connection, company_id, person_no)
        who: dict[str, UUID | int] = {"company": company_id, "person": person_no}
        waiting = await connection.execute(
            "SELECT decision_id FROM action_queue"
            " WHERE company_id = %(company)s AND person_no = %(person)s LIMIT 1",
            who,
        )
        if await waiting.fetchone() is not None:
            problem = (
                "A confirmed request of this person still waits to be recorded."
                " Try again in a minute, or see `penstroke actions stuck`"
            )
            raise RefusedError(problem)
        theirs = "SELECT turn_id FROM turn WHERE person_no = %(person)s"
        await delete(
            connection, "turn_queue", f"company_id = %(company)s AND turn_id IN ({theirs})", **who
        )
        deleted = [
            await delete(connection, table, "person_no = %(person)s", **who)
            for table in _OF_A_PERSON
        ]
        if not any(deleted):
            problem = f"There is no person {person_no} in this company"
            raise RefusedError(problem)


async def remove_company(database: Database, company_id: UUID) -> dict[str, int]:
    """Delete every row of a company, or none. Return how many of each table."""
    async with database.session(company_id) as connection:
        if not await exists(connection):
            problem = "There is no such company"
            raise RefusedError(problem)
        deleted = {
            table: await delete(connection, table, "company_id = %(company)s", company=company_id)
            for table in _OF_A_COMPANY
        }
        if left := await _find_left(connection, company_id):
            raise RefusedError(*(f"{table}: still has rows. Nothing was removed" for table in left))
        return deleted


async def _find_left(connection: AsyncConnection, company_id: UUID) -> list[str]:
    """Look in every table that the database itself says has a company."""
    tables = await (await connection.execute(_WITH_COMPANY)).fetchall()
    left = []
    for (table,) in tables:
        query = sql.SQL("SELECT company_id FROM {} WHERE company_id = %s LIMIT 1")
        found = await connection.execute(query.format(sql.SQL(table)), [company_id])
        if await found.fetchone() is not None:
            left.append(table)
    return left
