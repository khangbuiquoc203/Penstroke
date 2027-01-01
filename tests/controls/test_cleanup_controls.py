"""The limits of the cleanup account are removed once each. Someone must notice every time."""

from __future__ import annotations

from typing import TYPE_CHECKING

import psycopg
import pytest

from penstroke.ops import removal
from penstroke.ops.check_walls import find_differences
from tests.contract import test_database_access
from tests.integration import test_forget_and_remove
from tests.leave import change, rows
from tests.probes import stand_as, whose_rows
from tests.sample_data import fill

if TYPE_CHECKING:
    from proofs.throwaway import Database
    from tests.sample_data import People

pytestmark = pytest.mark.control

_COMPANY = "company_id = NULLIF(current_setting('penstroke.company_id', true), '')::uuid"


@pytest.fixture
def people(database: Database) -> People:
    """Return two colleagues and someone elsewhere, each with a row in every table."""
    with psycopg.connect(database.admin) as admin:
        return fill(admin)


def _find_differences(database: Database) -> list[str]:
    with psycopg.connect(database.account("operator")) as connection:
        return find_differences(connection)


def test_a_running_part_with_the_cleanup_rule_reads_colleagues(
    database: Database, people: People
) -> None:
    rule = f"CREATE POLICY more ON message FOR SELECT TO penstroke_front_door USING ({_COMPANY})"
    change(database, rule)
    with psycopg.connect(database.account("front_door")) as connection:
        stand_as(connection, people.alice.company_id, people.alice.person_no)
        assert len(whose_rows(connection, "message")) == 2, "the rule must do harm to be a control"
    assert any(line.startswith("message:") for line in _find_differences(database))


def test_a_cleanup_account_that_reads_messages_is_noticed(database: Database) -> None:
    change(database, "GRANT SELECT (body) ON message TO penstroke_cleanup")
    assert any(line.startswith("message.body:") for line in _find_differences(database))
    with pytest.raises(AssertionError):
        test_database_access.test_an_account_can_do_exactly_what_the_contract_says(
            database, "cleanup"
        )


@pytest.mark.parametrize("table", ["company_usage", "turn_pin", "audit_entry"])
def test_removal_that_leaves_a_table_out_does_not_pass(
    database: Database, people: People, monkeypatch: pytest.MonkeyPatch, table: str
) -> None:
    """What refers to a deleted row stops the removal, and then nothing at all is deleted."""
    monkeypatch.setattr(
        removal, "_OF_A_COMPANY", [each for each in removal._OF_A_COMPANY if each != table]
    )
    with pytest.raises(psycopg.errors.ForeignKeyViolation):
        test_forget_and_remove.remove(database, people.alice)
    assert len(rows(database, "SELECT FROM company")) == 2


def test_without_its_check_removal_overlooks_a_table(
    database: Database, people: People, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def look_nowhere(*_: object) -> list[str]:
        return []

    monkeypatch.setattr(removal, "_find_left", look_nowhere)
    with pytest.raises(pytest.fail.Exception):
        test_forget_and_remove.test_a_table_that_removal_does_not_know_stops_it(database, people)
