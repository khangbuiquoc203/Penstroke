"""One person can be forgotten without changing history. A company can be removed completely."""

from __future__ import annotations

from typing import TYPE_CHECKING

import psycopg
import pytest

from penstroke.core.database import Database as Connections
from penstroke.core.database import run
from penstroke.core.errors import RefusedError
from penstroke.ops.removal import remove_company
from tests.access import OF_COMPANIES
from tests.integration.test_retention import count, forget
from tests.leave import change, rows
from tests.sample_data import fill

if TYPE_CHECKING:
    from proofs.throwaway import Database
    from tests.sample_data import People, Person

FORGOTTEN = {
    "employee", "leave_allowance", "conversation", "message", "turn", "turn_pin", "turn_result",
}  # fmt: skip
KEPT = {"proposal", "decision", "action", "audit_entry"}


@pytest.fixture
def people(database: Database) -> People:
    """Return two colleagues and someone elsewhere, each with a row in every table."""
    with psycopg.connect(database.admin) as admin:
        return fill(admin)


def remove(database: Database, person: Person) -> dict[str, int]:
    """Do what `company remove` does, with this person's company."""

    async def go() -> dict[str, int]:
        async with Connections(database.url("cleanup"), size=1) as connections:
            return await remove_company(connections, person.company_id)

    return run(go())


def _rows_of(database: Database, table: str, person: Person) -> list[tuple[object, ...]]:
    return rows(
        database,
        f"SELECT * FROM {table} WHERE company_id = %s AND person_no = %s",  # noqa: S608
        person.company_id,
        person.person_no,
    )


def test_a_forgotten_person_leaves_only_a_number(database: Database, people: People) -> None:
    change(database, "DELETE FROM action_queue")
    history = {table: _rows_of(database, table, people.alice) for table in KEPT}
    forget(database, people.alice)
    for table in FORGOTTEN:
        assert _rows_of(database, table, people.alice) == [], table
        assert _rows_of(database, table, people.bob), f"{table}: a colleague's row is gone"
        assert _rows_of(database, table, people.cara), f"{table}: another company's row is gone"
    assert {table: _rows_of(database, table, people.alice) for table in KEPT} == history
    waiting = rows(database, "SELECT turn_id FROM turn_queue")
    assert (people.alice.ids["turn"],) not in waiting
    assert len(waiting) == 2


def test_nobody_is_forgotten_while_an_action_is_waiting(database: Database, people: People) -> None:
    with pytest.raises(RefusedError, match="waits to be recorded"):
        forget(database, people.alice)
    assert all(_rows_of(database, table, people.alice) for table in FORGOTTEN)
    change(database, "DELETE FROM action_queue WHERE person_no = 1")
    forget(database, people.alice)  # what waits for a colleague does not matter


def test_a_wrong_number_is_refused(database: Database, people: People) -> None:
    change(database, "DELETE FROM action_queue")
    forget(database, people.alice)
    with pytest.raises(RefusedError, match="no person 1"):
        forget(database, people.alice)


def test_nothing_of_a_removed_company_is_left(database: Database, people: People) -> None:
    here, elsewhere = people.alice.company_id, people.cara.company_id
    others = {table: count(database, table, elsewhere) for table in OF_COMPANIES}
    assert all(count(database, table, here) for table in OF_COMPANIES), (
        "nothing is proven otherwise"
    )
    deleted = remove(database, people.alice)
    assert set(deleted) == set(OF_COMPANIES)
    assert all(deleted.values())
    assert {table: count(database, table, here) for table in OF_COMPANIES} == dict.fromkeys(
        OF_COMPANIES, 0
    )
    assert {table: count(database, table, elsewhere) for table in OF_COMPANIES} == others


def test_a_table_that_removal_does_not_know_stops_it(database: Database, people: People) -> None:
    """The check reads the database's own list of tables, not ours."""
    here = people.alice.company_id
    change(database, "CREATE TABLE note (company_id uuid)")
    change(database, "GRANT SELECT ON note TO penstroke_cleanup")
    change(database, "INSERT INTO note VALUES (%s)", here)
    with pytest.raises(RefusedError, match="note"):
        remove(database, people.alice)
    assert all(count(database, table, here) for table in OF_COMPANIES), "nothing or everything"


def test_an_unknown_company_is_refused(database: Database, people: People) -> None:
    remove(database, people.alice)
    with pytest.raises(RefusedError, match="no such company"):
        remove(database, people.alice)
