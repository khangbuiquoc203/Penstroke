"""The check of the walls must notice every kind of mistake (INV-13)."""

from __future__ import annotations

from typing import TYPE_CHECKING

import psycopg
import pytest

from penstroke.ops.check_walls import find_differences

if TYPE_CHECKING:
    from proofs.throwaway import Database


def test_the_real_database_matches_the_contract(database: Database) -> None:
    with psycopg.connect(database.account("operator")) as connection:
        assert find_differences(connection) == []


MISTAKES = {
    "wall switched off": ("ALTER TABLE message DISABLE ROW LEVEL SECURITY", "message"),
    "wall not forced": ("ALTER TABLE message NO FORCE ROW LEVEL SECURITY", "message"),
    "wall removed": ("DROP POLICY wall ON message", "message"),
    "second, open rule": ("CREATE POLICY open ON message USING (true)", "message"),
    "wall that lets all in": ("ALTER POLICY wall ON message USING (true)", "message"),
    "wall without the person": (
        "ALTER POLICY wall ON message USING (company_id ="
        " NULLIF(current_setting('penstroke.company_id', true), '')::uuid)",
        "message",
    ),
    "wall for some accounts only": (
        "ALTER POLICY wall ON message TO penstroke_operator",
        "message",
    ),
    "company table without a wall": ("CREATE TABLE note (company_id uuid)", "note"),
    "any table nobody listed": ("CREATE TABLE note (body text)", "note"),
    "view": ("CREATE VIEW peek AS SELECT * FROM message", "peek"),
    "materialized view": ("CREATE MATERIALIZED VIEW peek AS SELECT * FROM message", "peek"),
    "missing table": ("DROP TABLE company_usage", "company_usage"),
    "part owns a table": ("ALTER TABLE message OWNER TO penstroke_front_door", "message"),
    "the cleanup exception for another account": (
        "CREATE POLICY cleanup ON message FOR DELETE TO penstroke_operator USING (company_id ="
        " NULLIF(current_setting('penstroke.company_id', true), '')::uuid)",
        "message",
    ),
    "a cleanup exception that lets all in": (
        "ALTER POLICY cleanup_read ON message USING (true)",
        "message",
    ),
    "a cleanup exception for everyone": (
        "ALTER POLICY cleanup_read ON message TO PUBLIC",
        "message",
    ),
    "a cleanup exception for changes": (
        "CREATE POLICY more ON message FOR UPDATE TO penstroke_cleanup USING (company_id ="
        " NULLIF(current_setting('penstroke.company_id', true), '')::uuid)",
        "message",
    ),
    "cleanup rule missing": ("DROP POLICY cleanup_delete ON message", "message"),
    "cleanup reads text": ("GRANT SELECT (body) ON message TO penstroke_cleanup", "body"),
    "extra permission": ("GRANT INSERT ON decision TO penstroke_agent_worker", "decision"),
    "extra permission on a column": (
        "GRANT INSERT (decided_at) ON decision TO penstroke_front_door",
        "decided_at",
    ),
    "permission for everyone": ("GRANT SELECT ON message TO PUBLIC", "message"),
    "permission for a stranger": ("GRANT SELECT ON message TO pg_monitor", "message"),
    "right to pass a permission on": (
        "GRANT SELECT ON message TO penstroke_front_door WITH GRANT OPTION",
        "message",
    ),
    "missing permission": ("REVOKE SELECT ON message FROM penstroke_front_door", "message"),
    "right to empty a table": ("GRANT TRUNCATE ON message TO penstroke_front_door", "message"),
    "text in a queue": ("ALTER TABLE turn_queue ADD COLUMN note text", "note"),
    "account can skip walls": ("ALTER ROLE penstroke_front_door BYPASSRLS", "penstroke_front_door"),
    "account is a superuser": ("ALTER ROLE penstroke_front_door SUPERUSER", "penstroke_front_door"),
    "account can make accounts": (
        "ALTER ROLE penstroke_front_door CREATEROLE",
        "penstroke_front_door",
    ),
    "account inside another": (
        "GRANT penstroke_operator TO penstroke_front_door",
        "penstroke_front_door",
    ),
    "account can make tables": (
        "GRANT CREATE ON SCHEMA public TO penstroke_front_door",
        "penstroke_front_door",
    ),
    "function with its owner's rights": (
        "CREATE FUNCTION peek() RETURNS bigint LANGUAGE sql SECURITY DEFINER"
        " AS 'SELECT count(*) FROM message'",
        "peek",
    ),
    "hidden schema": ("CREATE SCHEMA other CREATE TABLE note (company_id uuid)", "note"),
}


@pytest.mark.control
@pytest.mark.parametrize(("mistake", "name"), MISTAKES.values(), ids=MISTAKES.keys())
def test_a_mistake_is_found_and_named(database: Database, mistake: str, name: str) -> None:
    # Accounts belong to the whole server, so the mistake is made and undone in one transaction.
    with psycopg.connect(database.admin) as admin:
        admin.execute(mistake)
        differences = find_differences(admin)
        admin.rollback()
    assert differences, "the mistake went unnoticed"
    assert any(name in line for line in differences), differences
