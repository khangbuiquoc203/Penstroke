"""The operator commands that delete."""

from __future__ import annotations

import io
import json
from typing import TYPE_CHECKING, Any

import pytest

from penstroke.ops.main import main
from tests.leave import add_company_with_leave, add_decision, add_proposal, change, rows

if TYPE_CHECKING:
    from uuid import UUID

    from proofs.throwaway import Database


@pytest.fixture
def clef(database: Database, monkeypatch: pytest.MonkeyPatch) -> UUID:
    """Return a company, with the address of the cleanup account in the settings."""
    monkeypatch.setenv("PENSTROKE_CLEANUP_DATABASE_URL", database.url("cleanup"))
    monkeypatch.setenv("PENSTROKE_FRONT_DOOR_COMPANIES", '["clef", "never-set-up"]')
    return add_company_with_leave(database)


def _run(capsys: pytest.CaptureFixture[str], *arguments: str) -> tuple[int, Any, str]:
    code = main([*arguments, "--json"])
    printed = capsys.readouterr()
    return code, json.loads(printed.out or "null"), printed.err


def test_retention_covers_every_company_that_is_served(
    database: Database, clef: UUID, capsys: pytest.CaptureFixture[str]
) -> None:
    add_proposal(database, clef)
    change(database, "UPDATE proposal SET created_at = now() - interval '2 years'")
    code, result, _ = _run(capsys, "retention", "run")
    assert code == 0
    assert result["clef"]["proposal"] == 1
    assert result["never-set-up"] is None
    assert rows(database, "SELECT FROM proposal") == []


def test_a_person_is_forgotten(
    database: Database, clef: UUID, capsys: pytest.CaptureFixture[str]
) -> None:
    add_decision(database, add_proposal(database, clef))
    code, _, problem = _run(capsys, "person", "forget", "clef", "1")
    assert (code, "waits to be recorded" in problem) == (1, True)
    change(database, "DELETE FROM action_queue")
    assert _run(capsys, "person", "forget", "clef", "1")[0] == 0
    assert rows(database, "SELECT person_no FROM employee") == [(2,)]


@pytest.mark.parametrize("typed", ["", "\n", "other\n", "Clef\n"])
def test_a_company_stays_unless_its_name_is_typed_again(
    database: Database,
    clef: UUID,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    typed: str,
) -> None:
    monkeypatch.setattr("sys.stdin", io.StringIO(typed))
    code, _, problem = _run(capsys, "company", "remove", "clef")
    assert (code, "Nothing was removed" in problem) == (1, True)
    assert rows(database, "SELECT company_id FROM company") == [(clef,)]


def test_a_company_is_removed(
    database: Database,
    clef: UUID,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    assert clef
    monkeypatch.setattr("sys.stdin", io.StringIO("clef\n"))
    code, result, _ = _run(capsys, "company", "remove", "clef")
    assert (code, result["employee"]) == (0, 2)
    assert rows(database, "SELECT FROM company") == []


def test_removal_does_not_start_while_the_walls_are_not_as_designed(
    database: Database,
    clef: UUID,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A private table without the cleanup rule would look empty, although it is not."""
    change(database, "DROP POLICY cleanup_read ON message")
    monkeypatch.setattr("sys.stdin", io.StringIO("clef\n"))
    code, _, problem = _run(capsys, "company", "remove", "clef")
    assert (code, "message" in problem) == (1, True)
    assert rows(database, "SELECT company_id FROM company") == [(clef,)]
