"""Every account tries every operation on every column of every table (INV-3)."""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

import psycopg
import pytest
from psycopg import errors

from tests.access import ACCOUNTS, OF_COMPANIES, TABLES
from tests.probes import find_wrong_permissions

if TYPE_CHECKING:
    from proofs.throwaway import Database

# The migration account owns the tables, and no running part has it.
LIMITED = [account for account in ACCOUNTS if account != "migration"]


@pytest.mark.parametrize("account", LIMITED)
def test_an_account_can_do_exactly_what_the_contract_says(database: Database, account: str) -> None:
    assert find_wrong_permissions(database, account) == []


@pytest.mark.parametrize("account", LIMITED)
def test_no_account_can_make_tables(database: Database, account: str) -> None:
    with (
        psycopg.connect(database.account(account)) as connection,
        pytest.raises(errors.InsufficientPrivilege),
    ):
        connection.execute("CREATE TABLE public.extra ()")


@pytest.mark.parametrize("account", ACCOUNTS)
def test_no_account_can_read_passwords(database: Database, account: str) -> None:
    with (
        psycopg.connect(database.account(account)) as connection,
        pytest.raises(errors.InsufficientPrivilege),
    ):
        connection.execute("SELECT rolpassword FROM pg_authid")


def test_the_contract_itself_keeps_the_worker_from_deciding_or_acting() -> None:
    """The point of the design, stated here too, in case someone edits the contract."""
    for table in ("decision", "action", "action_queue", "audit_entry", "proposal"):
        assert "agent_worker" not in TABLES[table]
    for table in ("decision", "action_queue"):
        assert "tools_server" not in TABLES[table]


def test_the_cleanup_account_only_deletes_and_reads_nothing_that_a_person_wrote() -> None:
    """It is the exception to the wall between people, so it must see as little as possible."""
    harmless = re.compile(
        r"(company|version|conversation|message|turn|proposal|decision)_id|person_no|day|\w+_at"
    )
    for table in OF_COMPANIES:
        rules = TABLES[table]
        assert rules["cleanup"] == ["delete"], table
        assert all(harmless.fullmatch(column) for column in rules["cleanup_reads"]), table
