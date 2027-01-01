"""Data is deleted when its time is over, not earlier, and never while something still needs it."""

from __future__ import annotations

from typing import TYPE_CHECKING

import psycopg
import pytest

from penstroke.core.database import Database as Connections
from penstroke.core.database import run
from penstroke.ops.removal import forget_person
from penstroke.ops.retention import delete_old
from tests.access import ACCOUNTS, OF_COMPANIES, may
from tests.handbooks import publish_folder, write
from tests.leave import add_company_with_leave, change, rows
from tests.sample_data import fill

if TYPE_CHECKING:
    from pathlib import Path
    from uuid import UUID

    from proofs.throwaway import Database
    from tests.sample_data import People, Person

QUESTIONS = ["conversation", "message", "turn", "turn_pin", "turn_result"]
_DATES = {
    "conversation": "created_at", "message": "created_at", "turn": "created_at",
    "proposal": "created_at", "decision": "decided_at", "action": "acted_at",
    "audit_entry": "acted_at", "company_usage": "day",
}  # fmt: skip


@pytest.fixture
def people(database: Database) -> People:
    """Return two colleagues and someone elsewhere, each with a row in every table."""
    with psycopg.connect(database.admin) as admin:
        filled = fill(admin)
    change(database, "DELETE FROM action_queue")
    age(database, "1 day", *_DATES)
    return filled


def age(database: Database, age: str, *tables: str) -> None:
    """Make everything in these tables this old."""
    for table in tables:
        change(database, f"UPDATE {table} SET {_DATES[table]} = now() - interval '{age}'")  # noqa: S608


def clean(database: Database, company_id: UUID) -> dict[str, int]:
    """Do what the daily command does for one company."""

    async def go() -> dict[str, int]:
        async with Connections(database.url("cleanup"), size=1) as connections:
            return await delete_old(connections, company_id) or {}

    return run(go())


def forget(database: Database, person: Person) -> None:
    """Do what `person forget` does."""

    async def go() -> None:
        async with Connections(database.url("cleanup"), size=1) as connections:
            await forget_person(connections, person.company_id, person.person_no)

    run(go())


def count(database: Database, table: str, company_id: UUID) -> int:
    """Count behind every wall."""
    query = f"SELECT count(*) FROM {table} WHERE company_id = %s"  # noqa: S608
    ((number,),) = rows(database, query, company_id)
    return int(number)


@pytest.mark.parametrize(
    ("dated", "young", "old", "gone"),
    [
        (["conversation", "message", "turn"], "89 days", "91 days", [*QUESTIONS, "turn_queue"]),
        (["company_usage"], "89 days", "91 days", ["company_usage"]),
        (["proposal", "decision"], "364 days", "367 days", ["proposal", "decision"]),
        (["action"], "2550 days", "2560 days", ["action"]),
        (["audit_entry"], "2550 days", "2560 days", ["audit_entry"]),
    ],
    ids=lambda value: value[0] if isinstance(value, list) else value,
)
def test_each_kind_is_deleted_when_its_time_is_over(  # noqa: PLR0913, PLR0917
    database: Database, people: People, dated: list[str], young: str, old: str, gone: list[str]
) -> None:
    here, elsewhere = people.alice.company_id, people.cara.company_id
    age(database, young, *dated)
    assert not any(clean(database, here).values())
    age(database, old, *dated)
    before = {table: count(database, table, here) for table in OF_COMPANIES}
    deleted = clean(database, here)
    assert {table for table, number in deleted.items() if number} == set(gone)
    for table in OF_COMPANIES:
        left = 0 if table in gone else before[table]
        assert count(database, table, here) == left, table
    assert all(count(database, table, elsewhere) for table in gone), "one company at a time"


def test_a_conversation_loses_only_its_old_messages(database: Database, people: People) -> None:
    alice = people.alice
    change(
        database,
        "INSERT INTO message (company_id, person_no, message_id, conversation_id, body)"
        " SELECT company_id, person_no, gen_random_uuid(), conversation_id, 'new' FROM message"
        " WHERE company_id = %s AND person_no = 1",
        alice.company_id,
    )
    for table in ("conversation", "turn"):
        age(database, "91 days", table)
    change(
        database,
        "UPDATE message SET created_at = now() - interval '91 days' WHERE body <> 'new'",
    )
    clean(database, alice.company_id)
    left = rows(database, "SELECT body FROM message WHERE company_id = %s", alice.company_id)
    assert left == [("new",)]
    assert count(database, "conversation", alice.company_id) == 1


def test_nothing_is_deleted_while_its_action_is_waiting(database: Database) -> None:
    with psycopg.connect(database.admin) as admin:
        here = fill(admin).alice.company_id
    age(database, "3 years", "proposal", "decision")
    clean(database, here)
    assert [count(database, name, here) for name in ("proposal", "decision")] == [2, 2]
    change(database, "DELETE FROM action_queue")
    clean(database, here)
    assert [count(database, name, here) for name in ("proposal", "decision")] == [0, 0]


def test_a_proposal_that_nobody_decided_is_deleted_too(database: Database, people: People) -> None:
    here = people.alice.company_id
    change(database, "DELETE FROM decision")
    age(database, "367 days", "proposal")
    clean(database, here)
    assert count(database, "proposal", here) == 0


def test_what_a_forgotten_person_left_is_deleted_in_time(
    database: Database, people: People
) -> None:
    """Nobody can name this person any more, which is why cleanup needs only the company."""
    alice = people.alice
    forget(database, alice)
    age(database, "367 days", "proposal", "decision")
    age(database, "2560 days", "action", "audit_entry")
    clean(database, alice.company_id)
    for table in ("proposal", "decision", "action", "audit_entry"):
        assert count(database, table, alice.company_id) == 0


def test_a_replaced_handbook_stays_for_an_hour(database: Database, tmp_path: Path) -> None:
    company_id = add_company_with_leave(database)
    for number in range(3):
        pages = write(tmp_path / str(number), vacation=f"Everyone gets {number} days.")
        run(publish_folder(database, "clef", pages))
    versions = [each for (each,) in rows(
        database, "SELECT version_id FROM handbook_version ORDER BY published_at"
    )]  # fmt: skip

    def publish_at(*ages: str) -> None:
        for version, ago in zip(versions, ages, strict=True):
            change(
                database,
                "UPDATE handbook_version SET published_at = now() - %s::interval"
                " WHERE version_id = %s",
                ago,
                version,
            )

    def left() -> set[UUID]:
        return {each for (each,) in rows(database, "SELECT DISTINCT version_id FROM passage")}

    publish_at("3 days", "2 days", "59 minutes")  # the second was in use until 59 minutes ago
    clean(database, company_id)
    assert left() == {versions[1], versions[2]}
    change(database, "UPDATE handbook_version SET published_at = published_at - interval '1 day'")
    clean(database, company_id)
    assert left() == {versions[2]}, "the current one stays, however old it is"


def test_no_running_part_can_delete_what_people_did() -> None:
    """Workers may remove their finished jobs. Only the cleanup account deletes more."""
    for table in OF_COMPANIES:
        able = {account for account in ACCOUNTS if may(account, "delete", table)}
        allowed = {"cleanup"}
        allowed |= {"turn_queue": {"agent_worker"}, "action_queue": {"action_service"}}.get(
            table, set()
        )
        if table in {"company_holiday", "leave_type"}:
            allowed |= {"operator"}
        assert able == allowed, table
