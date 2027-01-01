"""Nobody can look or write across a wall (INV-1, INV-11)."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any
from uuid import uuid4

import psycopg
import pytest
from psycopg import errors, sql

from penstroke.core.database import Database as Connections
from penstroke.core.database import run
from tests.access import ACCOUNTS, TABLES, may, with_wall
from tests.probes import stand_as, whose_rows
from tests.sample_data import Person, add, fill

if TYPE_CHECKING:
    from uuid import UUID

    from proofs.throwaway import Database

WALLED = [*with_wall("company"), *with_wall("person")]


@pytest.mark.parametrize("table", WALLED)
def test_reading_stops_at_the_wall(database: Database, table: str) -> None:
    with psycopg.connect(database.admin) as admin:
        people = fill(admin)
        assert len(whose_rows(admin, table)) >= 2, "there must be something to leak"
    private = TABLES[table]["wall"] == "person"
    readers = [account for account in ACCOUNTS if may(account, "read", table)]
    for account in readers:
        with psycopg.connect(database.account(account)) as connection:
            for person in (people.alice, people.bob, people.cara):
                with connection.transaction():
                    stand_as(connection, person.company_id, person.person_no)
                    mine = (
                        (person.company_id, person.person_no) if private else (person.company_id,)
                    )
                    assert whose_rows(connection, table) == {mine}
            for company_id, person_no in ((None, None), (uuid4(), 1), (None, 1)):
                with connection.transaction():
                    stand_as(connection, company_id, person_no)
                    assert whose_rows(connection, table) == set()
            if private:
                with connection.transaction():
                    stand_as(connection, people.alice.company_id, None)
                    assert whose_rows(connection, table) == set()


@pytest.mark.parametrize("table", WALLED)
def test_writing_stops_at_the_wall(database: Database, table: str) -> None:
    """Try to add a copy of Alice's row while standing elsewhere."""
    rules = TABLES[table]
    with psycopg.connect(database.admin) as admin:
        people = fill(admin)
        row = _row_of(admin, table, people.alice)
    row = {
        name: value for name, value in row.items() if name not in rules.get("set_by_database", [])
    }
    strangers: list[tuple[UUID | None, int | None]] = [
        (None, None),
        (people.cara.company_id, people.cara.person_no),
    ]
    if rules["wall"] == "person":
        strangers += [
            (people.bob.company_id, people.bob.person_no),
            (people.alice.company_id, None),
        ]
    writers = [account for account in ACCOUNTS if may(account, "add", table)]
    assert writers
    for account in writers:
        with psycopg.connect(database.account(account)) as connection:
            for company_id, person_no in strangers:
                stand_as(connection, company_id, person_no)
                with pytest.raises(errors.InsufficientPrivilege, match="row-level security"):
                    add(connection, table, **row)
                connection.rollback()


def _row_of(admin: psycopg.Connection, table: str, person: Person) -> dict[str, Any]:
    query = "SELECT * FROM {} WHERE company_id = %s"
    values: list[Any] = [person.company_id]
    if TABLES[table]["wall"] == "person":
        query += " AND person_no = %s"
        values.append(person.person_no)
    cursor = admin.execute(sql.SQL(query).format(sql.Identifier(table)), values)
    names = [column.name for column in cursor.description or []]
    types = [column.type_code for column in cursor.description or []]
    row = cursor.fetchone()
    assert row is not None
    jsonb = psycopg.adapters.types["jsonb"].oid
    return {
        name: psycopg.types.json.Jsonb(value) if kind == jsonb else value
        for name, value, kind in zip(names, row, types, strict=True)
    }


def test_changing_and_deleting_stop_at_the_wall(database: Database) -> None:
    with psycopg.connect(database.admin) as admin:
        people = fill(admin)
    with psycopg.connect(database.account("operator")) as connection:
        stand_as(connection, people.bob.company_id, people.bob.person_no)
        assert connection.execute("UPDATE employee SET display_name = 'x'").rowcount == 1
        assert connection.execute("UPDATE leave_allowance SET days = 1").rowcount == 1
        assert connection.execute("DELETE FROM company_holiday").rowcount == 1


def test_a_stolen_id_does_not_reveal_that_it_exists(database: Database) -> None:
    """The browser chooses message IDs, so Bob could try one of Alice's."""
    with psycopg.connect(database.admin) as admin:
        people = fill(admin)
    bob = people.bob
    with psycopg.connect(database.account("front_door")) as connection:
        stand_as(connection, bob.company_id, bob.person_no)
        add(connection, "message", company_id=bob.company_id, person_no=bob.person_no,
            conversation_id=bob.ids["conversation"], message_id=people.alice.ids["message"],
            body="mine")  # fmt: skip


def test_nobody_can_decide_on_a_colleagues_proposal(database: Database) -> None:
    with psycopg.connect(database.admin) as admin:
        people = fill(admin)
        admin.execute("DELETE FROM action_queue")
        admin.execute("DELETE FROM decision")
    alice, bob = people.alice, people.bob
    forged = {
        "company_id": bob.company_id,
        "person_no": bob.person_no,
        "decision_id": uuid4(),
        "proposal_id": alice.ids["proposal"],
        "content_hash": b"h" * 32,
        "decided_by": bob.person_no,
        "verdict": "approve",
    }
    with psycopg.connect(database.account("front_door")) as connection:
        stand_as(connection, bob.company_id, bob.person_no)
        with pytest.raises(errors.ForeignKeyViolation):
            add(connection, "decision", **forged)
        connection.rollback()
        stand_as(connection, alice.company_id, alice.person_no)
        with pytest.raises(errors.CheckViolation):
            add(connection, "decision", **forged | {"person_no": alice.person_no})


def test_a_decision_must_be_on_the_exact_content(database: Database) -> None:
    with psycopg.connect(database.admin) as admin:
        alice = fill(admin).alice
        admin.execute("DELETE FROM action_queue")
        admin.execute("DELETE FROM decision")
    with psycopg.connect(database.account("front_door")) as connection:
        stand_as(connection, alice.company_id, alice.person_no)
        with pytest.raises(errors.ForeignKeyViolation):
            add(connection, "decision", company_id=alice.company_id, person_no=alice.person_no,
                decision_id=uuid4(), proposal_id=alice.ids["proposal"], content_hash=b"x" * 32,
                decided_by=alice.person_no, verdict="approve")  # fmt: skip


def test_a_job_needs_a_saved_decision(database: Database) -> None:
    """Found by the protocol check: otherwise a real approval can be lost."""
    with psycopg.connect(database.admin) as admin:
        alice = fill(admin).alice
        admin.execute("DELETE FROM action_queue")
        admin.execute("DELETE FROM decision")
    with (
        psycopg.connect(database.account("front_door")) as connection,
        pytest.raises(errors.ForeignKeyViolation),
    ):
        add(connection, "action_queue", company_id=alice.company_id, person_no=alice.person_no,
            proposal_id=alice.ids["proposal"], decision_id=uuid4())  # fmt: skip


async def _count(connection: psycopg.AsyncConnection, table: str) -> int:
    query = sql.SQL("SELECT FROM {}").format(sql.Identifier(table))
    return len(await (await connection.execute(query)).fetchall())


def test_a_reused_connection_carries_nothing_over(database: Database) -> None:
    with psycopg.connect(database.admin) as admin:
        alice = fill(admin).alice

    async def look() -> dict[str, int]:
        seen = {}
        async with Connections(database.url("front_door"), size=1) as connections:
            async with connections.session(alice.company_id, alice.person_no) as connection:
                seen["in her session"] = await _count(connection, "message")
            # Look at the connection itself: the next session would hide what was left behind.
            async with connections._pool.connection() as connection:  # noqa: SLF001
                seen["message, afterwards"] = await _count(connection, "message")
                seen["company, afterwards"] = await _count(connection, "company")
                left = await connection.execute(
                    "SELECT current_setting('penstroke.company_id', true)"
                    " || current_setting('penstroke.person_no', true)"
                )
                assert await left.fetchone() == ("",)
            async with connections.session(alice.company_id) as connection:
                seen["without a person"] = await _count(connection, "message")
            async with connections.queues() as connection:
                seen["company, from the queues"] = await _count(connection, "company")
        return seen

    assert run(look()) == {
        "in her session": 1,
        "message, afterwards": 0,
        "company, afterwards": 0,
        "without a person": 0,
        "company, from the queues": 0,
    }


def test_a_failed_session_changes_nothing(database: Database) -> None:
    with psycopg.connect(database.admin) as admin:
        alice = fill(admin).alice

    async def fail() -> None:
        async with (
            Connections(database.url("front_door"), size=1) as connections,
            connections.session(alice.company_id) as connection,
        ):
            await connection.execute("UPDATE company_usage SET questions = 99")
            raise RuntimeError

    with pytest.raises(RuntimeError):
        run(fail())
    with psycopg.connect(database.admin) as admin:
        assert admin.execute("SELECT max(questions) FROM company_usage").fetchone() == (2,)


@pytest.mark.parametrize("table", WALLED)
def test_the_cleanup_account_sees_one_company_at_a_time(database: Database, table: str) -> None:
    with psycopg.connect(database.admin) as admin:
        people = fill(admin)
    here, elsewhere = people.alice.company_id, people.cara.company_id
    query = f"SELECT count(*), count(DISTINCT company_id) FROM {table}"  # noqa: S608
    remove = f"DELETE FROM {table} WHERE company_id = %s"  # noqa: S608
    with psycopg.connect(database.account("cleanup")) as connection:
        stand_as(connection, None, None)
        assert connection.execute(query.encode()).fetchone() == (0, 0)
        stand_as(connection, here, None)
        seen = connection.execute(query.encode()).fetchone()
        assert seen is not None
        assert seen[1] == 1
        assert seen[0] >= (2 if TABLES[table]["wall"] == "person" else 1)
        assert connection.execute(remove.encode(), [elsewhere]).rowcount == 0
