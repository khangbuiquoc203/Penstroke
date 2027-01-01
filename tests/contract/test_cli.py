"""The operator command: migrate, company add, employees import, check walls."""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import TYPE_CHECKING, Any

import psycopg
import pytest

from penstroke.core.identity import company_id_for
from penstroke.ops import migrate as migrate_module
from penstroke.ops.main import main
from tests.sample_data import add

if TYPE_CHECKING:
    from proofs.throwaway import Database

MIGRATIONS = Path(__file__).parent.parent.parent / "migrations"

COMPANY = """
slug = "clef"
name = "Clef (invented people)"
time_zone = "America/Los_Angeles"
work_week = [1, 2, 3, 4, 5]
daily_questions = 500
daily_questions_per_person = 50
daily_proposals_per_person = 5
model_policy = "standard"
holidays = [2027-01-01, 2027-12-25]

[leave_types]
annual = "Annual leave"
sick = "Sick leave"
"""

EMPLOYEES = """\
person_no,sign_in_id,display_name,active_from,active_until,days:annual:2027,days:sick:2027
1,ada,Ada Invented,2026-01-01,,20,5
2,ben,Ben Invented,2026-06-01,2027-06-30,10,
"""


@pytest.fixture
def operator(database: Database, monkeypatch: pytest.MonkeyPatch) -> Database:
    monkeypatch.setenv("PENSTROKE_OPERATOR_DATABASE_URL", database.url("operator"))
    return database


@pytest.fixture
def clef(operator: Database, tmp_path: Path) -> Database:
    assert main(["company", "add", _file(tmp_path, COMPANY)]) == 0
    return operator


def _file(folder: Path, text: str) -> str:
    path = folder / "input"
    path.write_text(text, encoding="utf-8")
    return str(path)


def _all(database: Database, query: str) -> list[tuple[Any, ...]]:
    with psycopg.connect(database.admin) as admin:
        return admin.execute(query).fetchall()


# --- migrate ---


@pytest.fixture
def migration(
    unmigrated_database: Database, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> tuple[Database, Path]:
    """Return an empty database and a copy of the migrations that a test may damage."""
    url = unmigrated_database.url("migration")
    monkeypatch.setenv("PENSTROKE_MIGRATION_DATABASE_URL", url)
    folder = tmp_path / "migrations"
    shutil.copytree(MIGRATIONS, folder)
    monkeypatch.setattr(migrate_module, "FOLDER", folder)
    return unmigrated_database, folder


@pytest.mark.usefixtures("migration")
def test_migrate_applies_everything_once(capsys: pytest.CaptureFixture[str]) -> None:
    files = sorted(path.name for path in MIGRATIONS.glob("*.sql"))
    assert main(["migrate", "--json"]) == 0
    assert json.loads(capsys.readouterr().out) == {"applied": files}
    assert main(["migrate", "--json"]) == 0
    assert json.loads(capsys.readouterr().out) == {"applied": []}


def test_migrate_refuses_an_edited_file(
    migration: tuple[Database, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["migrate"]) == 0
    first = min(migration[1].glob("*.sql"))
    first.write_text(first.read_text(encoding="utf-8") + "-- edited\n", encoding="utf-8")
    assert main(["migrate"]) == 1
    assert first.name in capsys.readouterr().err


def test_line_endings_are_not_an_edit(migration: tuple[Database, Path]) -> None:
    assert main(["migrate"]) == 0
    for file in migration[1].glob("*.sql"):
        file.write_bytes(file.read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n"))
    assert main(["migrate"]) == 0


def test_migrate_refuses_a_file_that_disappeared(
    migration: tuple[Database, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["migrate"]) == 0
    first = min(migration[1].glob("*.sql"))
    first.unlink()
    assert main(["migrate"]) == 1
    assert first.name in capsys.readouterr().err


def test_migrate_refuses_a_file_that_comes_too_late(
    migration: tuple[Database, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["migrate"]) == 0
    (migration[1] / "0000_late.sql").write_text("SELECT 1;", encoding="utf-8")
    assert main(["migrate"]) == 1
    assert "0000_late.sql" in capsys.readouterr().err


def test_a_broken_migration_leaves_nothing_behind(
    migration: tuple[Database, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    database, folder = migration
    (folder / "9999_broken.sql").write_text(
        "CREATE TABLE half (); SELECT no_such_column;", encoding="utf-8"
    )
    assert main(["migrate"]) == 1
    assert "9999_broken.sql" in capsys.readouterr().err
    assert _all(database, "SELECT 1 FROM pg_tables WHERE tablename = 'half'") == []


# --- company add ---


def test_a_company_is_added(clef: Database) -> None:
    assert _all(clef, "SELECT company_id, slug, daily_questions FROM company") == [
        (company_id_for("clef"), "clef", 500)
    ]
    assert len(_all(clef, "SELECT 1 FROM company_holiday")) == 2
    assert _all(clef, "SELECT code FROM leave_type ORDER BY code") == [("annual",), ("sick",)]


def test_a_company_is_updated(clef: Database, tmp_path: Path) -> None:
    changed = COMPANY.replace("500", "600").replace("2027-01-01, ", "").replace("Sick leave", "Ill")
    assert main(["company", "add", _file(tmp_path, changed)]) == 0
    assert _all(clef, "SELECT daily_questions FROM company") == [(600,)]
    assert len(_all(clef, "SELECT 1 FROM company_holiday")) == 1
    assert _all(clef, "SELECT label FROM leave_type WHERE code = 'sick'") == [("Ill",)]


@pytest.mark.parametrize(
    "mistake",
    [
        ('"America/Los_Angeles"', '"Mars/Base"', "time_zone"),
        ("[1, 2, 3, 4, 5]", "[1, 8]", "work_week"),
        ("[1, 2, 3, 4, 5]", "[]", "work_week"),
        ("= 500", "= 0", "daily_questions"),
        ('slug = "clef"', 'slug = "Not A Name"', "slug"),
        ("model_policy", "model_polizy", "model_policy"),
        ("[leave_types]", "[leave_types", "TOML"),
    ],
)
def test_a_bad_company_file_saves_nothing(
    operator: Database, tmp_path: Path, capsys: pytest.CaptureFixture[str], mistake: tuple[str, ...]
) -> None:
    old, new, named = mistake
    assert main(["company", "add", _file(tmp_path, COMPANY.replace(old, new))]) == 1
    assert named in capsys.readouterr().err
    assert _all(operator, "SELECT 1 FROM company") == []


def test_a_leave_type_in_use_cannot_be_dropped(
    clef: Database, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["employees", "import", "clef", _file(tmp_path, EMPLOYEES)]) == 0
    smaller = COMPANY.replace('sick = "Sick leave"', "").replace("= 500", "= 700")
    assert main(["company", "add", _file(tmp_path, smaller)]) == 1
    assert "leave type" in capsys.readouterr().err
    assert _all(clef, "SELECT daily_questions FROM company") == [(500,)]


# --- employees import ---


def test_employees_are_loaded(
    clef: Database, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    capsys.readouterr()
    assert main(["employees", "import", "clef", _file(tmp_path, EMPLOYEES), "--json"]) == 0
    assert json.loads(capsys.readouterr().out) == {"employees": 2, "allowances": 3}
    assert _all(clef, "SELECT person_no, sign_in_id FROM employee ORDER BY 1") == [
        (1, "ada"),
        (2, "ben"),
    ]
    assert len(_all(clef, "SELECT 1 FROM leave_allowance")) == 3


def test_employees_are_updated_and_others_stay(clef: Database, tmp_path: Path) -> None:
    assert main(["employees", "import", "clef", _file(tmp_path, EMPLOYEES)]) == 0
    only_ada = "\n".join(EMPLOYEES.splitlines()[:2]).replace(",20,", ",25,")
    assert main(["employees", "import", "clef", _file(tmp_path, only_ada)]) == 0
    assert len(_all(clef, "SELECT 1 FROM employee")) == 2
    days = "SELECT days FROM leave_allowance WHERE person_no = 1 AND leave_type = 'annual'"
    assert _all(clef, days) == [(25,)]


def test_every_bad_row_is_listed_and_nothing_is_saved(
    clef: Database, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    rows = EMPLOYEES + (
        "x,cy,Cy,2026-01-01,,1,1\n"  # line 4: not a number
        "4,dee,Dee,2026-13-01,,1,1\n"  # line 5: not a date
        "5,eve,Eve,2026-02-01,2026-01-01,1,1\n"  # line 6: ends before it starts
        "6,flo,Flo,2026-01-01,,-1,1\n"  # line 7: fewer than zero days
        "1,gus,Gus,2026-01-01,,1,1\n"  # line 8: number used twice
        "7,ada,Ada,2026-01-01,,1,1\n"  # line 9: sign-in used twice
    )
    assert main(["employees", "import", "clef", _file(tmp_path, rows)]) == 1
    message = capsys.readouterr().err
    for line in range(4, 10):
        assert f"line {line}:" in message
    assert "line 2:" not in message
    assert _all(clef, "SELECT 1 FROM employee") == []


@pytest.mark.parametrize(
    ("header", "named"),
    [("days:study:2027", "study"), ("days:annual:soon", "days:annual:soon"), ("salary", "salary")],
)
def test_unknown_columns_are_refused(
    clef: Database, tmp_path: Path, capsys: pytest.CaptureFixture[str], header: str, named: str
) -> None:
    rows = EMPLOYEES.replace("days:sick:2027", header)
    assert main(["employees", "import", "clef", _file(tmp_path, rows)]) == 1
    assert named in capsys.readouterr().err
    assert _all(clef, "SELECT 1 FROM employee") == []


def test_a_sign_in_that_someone_else_has_is_refused(
    clef: Database, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["employees", "import", "clef", _file(tmp_path, EMPLOYEES)]) == 0
    rows = EMPLOYEES.splitlines()[0] + "\n3,ada,Another Ada,2026-01-01,,1,1\n"
    assert main(["employees", "import", "clef", _file(tmp_path, rows)]) == 1
    assert "sign_in_id" in capsys.readouterr().err
    assert len(_all(clef, "SELECT 1 FROM employee")) == 2


def test_the_number_of_a_forgotten_person_cannot_be_reused(
    clef: Database, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    with psycopg.connect(clef.admin) as admin:
        add(admin, "action", company_id=company_id_for("clef"), person_no=1,
            action_id="00000000-0000-0000-0000-000000000001",
            proposal_id="00000000-0000-0000-0000-000000000002", outcome="done",
            leave_type="annual", starts_on="2026-05-04", ends_on="2026-05-04",
            days_by_year='{"2026": 1}')  # fmt: skip
    assert main(["employees", "import", "clef", _file(tmp_path, EMPLOYEES)]) == 1
    assert "line 2:" in capsys.readouterr().err
    assert _all(clef, "SELECT 1 FROM employee") == []


@pytest.mark.usefixtures("operator")
def test_an_unknown_company_is_refused(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["employees", "import", "nobody", _file(tmp_path, EMPLOYEES)]) == 1
    assert "nobody" in capsys.readouterr().err


# --- check walls, and the command itself ---


def test_check_walls_passes_and_fails(
    operator: Database, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["check", "walls"]) == 0
    with psycopg.connect(operator.admin) as admin:
        admin.execute("CREATE TABLE careless (company_id uuid)")
    assert main(["check", "walls"]) == 1
    assert "careless" in capsys.readouterr().err


@pytest.mark.parametrize("arguments", [[], ["fly"], ["company"], ["company", "add"]])
def test_wrong_usage_gives_2(arguments: list[str], capsys: pytest.CaptureFixture[str]) -> None:
    assert main(arguments) == 2
    assert "usage" in capsys.readouterr().err


def test_a_missing_setting_is_named(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.delenv("PENSTROKE_OPERATOR_DATABASE_URL", raising=False)
    assert main(["check", "walls"]) == 1
    assert "PENSTROKE_OPERATOR_DATABASE_URL" in capsys.readouterr().err


@pytest.mark.usefixtures("operator")
def test_a_missing_file_is_named(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["company", "add", "no-such-file.toml"]) == 1
    assert "no-such-file.toml" in capsys.readouterr().err


def test_a_database_that_is_down_shows_no_password(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    url = "postgresql://penstroke_operator:hidden-word@127.0.0.1:1/penstroke"
    monkeypatch.setenv("PENSTROKE_OPERATOR_DATABASE_URL", url)
    assert main(["check", "walls"]) == 1
    assert "hidden-word" not in capsys.readouterr().err
