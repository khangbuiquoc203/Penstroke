"""The `penstroke` command. Exit code 0 is success, 1 refused or failed, 2 wrong usage."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import TYPE_CHECKING, Any
from uuid import UUID

import psycopg
from psycopg_pool import PoolTimeout
from pydantic import PostgresDsn  # noqa: TC002 (settings need it while running)

from penstroke.core.database import Database, run
from penstroke.core.errors import RefusedError
from penstroke.core.identity import company_id_for
from penstroke.core.keys import create_key
from penstroke.core.settings import MissingSettingsError, Settings, load
from penstroke.ingestion.publish import publish
from penstroke.ops import samples
from penstroke.ops.actions import find_stuck, retry
from penstroke.ops.check_walls import find_differences
from penstroke.ops.company import add_company
from penstroke.ops.employees import import_employees
from penstroke.ops.migrate import migrate
from penstroke.ops.removal import forget_person, remove_company
from penstroke.ops.retention import delete_old

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable, Sequence


class _MigrationSettings(Settings):
    migration_database_url: PostgresDsn


class _OperatorSettings(Settings):
    operator_database_url: PostgresDsn


class _IngestionSettings(Settings):
    ingestion_database_url: PostgresDsn


class _CleanupSettings(Settings):
    cleanup_database_url: PostgresDsn


class _ServedSettings(Settings):
    front_door_companies: list[str]


def main(arguments: Sequence[str] | None = None) -> int:
    """Run one command and return its exit code."""
    try:
        chosen = _parser().parse_args(arguments)
    except SystemExit as stopped:  # argparse has already printed the usage
        return int(stopped.code or 0)
    try:
        result, summary = chosen.command(chosen)
    except (RefusedError, MissingSettingsError) as error:
        return _fail(str(error))
    except FileNotFoundError as error:
        return _fail(f"There is no file {error.filename}")
    except PoolTimeout:
        return _fail("The database does not answer")
    except psycopg.Error as error:
        # Only the main message: the details can hold a person's data.
        return _fail(f"The database refused: {error.diag.message_primary or error}")
    print(json.dumps(result) if chosen.json else summary)
    return 0


def _fail(problem: str) -> int:
    print(problem, file=sys.stderr)
    return 1


type _Outcome = tuple[dict[str, Any], str]  # for --json, and for a person


def _migrate(_: argparse.Namespace) -> _Outcome:
    with psycopg.connect(str(load(_MigrationSettings).migration_database_url)) as connection:
        applied = migrate(connection)
    return {"applied": applied}, "\n".join(f"Applied {name}" for name in applied) or "Up to date"


def _company_add(chosen: argparse.Namespace) -> _Outcome:
    result = _as_operator(lambda database: add_company(database, chosen.file))
    return result, f"Saved company {result['company']}"


def _employees_import(chosen: argparse.Namespace) -> _Outcome:
    result = _as_operator(lambda database: import_employees(database, chosen.company, chosen.file))
    return result, f"Saved {result['employees']} employees, {result['allowances']} allowances"


def _check_walls(_: argparse.Namespace) -> _Outcome:
    with psycopg.connect(str(load(_OperatorSettings).operator_database_url)) as connection:
        differences = find_differences(connection)
    if differences:
        raise RefusedError(*differences)
    return {"differences": []}, "Walls and permissions are as designed"


def _handbook_publish(chosen: argparse.Namespace) -> _Outcome:
    async def work() -> _Outcome:
        async with _as_ingestion() as database:
            done = await publish(database, chosen.company, chosen.folder)
        result = {
            "version_id": str(done.version_id),
            "pages": done.pages,
            "passages": done.passages,
        }
        return result, f"Published {done.pages} pages as {done.passages} passages"

    return run(work())


def _samples_load(chosen: argparse.Namespace) -> _Outcome:
    known = samples.read_manifest()
    wanted = list(known) if chosen.all else ["clef"]
    url = str(load(_OperatorSettings).operator_database_url)

    async def work() -> dict[str, Any]:
        async with Database(url, size=1) as operator, _as_ingestion() as ingestion:
            return {name: await samples.load(operator, ingestion, known[name]) for name in wanted}

    results = run(work())
    lines = (f"Loaded {name}: {numbers['pages']} pages" for name, numbers in results.items())
    return results, "\n".join(lines)


def _actions_stuck(_: argparse.Namespace) -> _Outcome:
    stuck = _as_operator(find_stuck)
    lines = (f"{each['proposal']}  {each['company']}  since {each['since']}" for each in stuck)
    return {"stuck": stuck}, "\n".join(lines) or "Nothing is stuck"


def _actions_retry(chosen: argparse.Namespace) -> _Outcome:
    _as_operator(lambda database: retry(database, chosen.proposal))
    return {"proposal": str(chosen.proposal)}, "It is in the queue again"


def _keys_create(chosen: argparse.Namespace) -> _Outcome:
    key_id = create_key(chosen.private, chosen.public)
    return {"key_id": key_id}, f"Created key {key_id}" if key_id else "There is a key already"


def _retention_run(_: argparse.Namespace) -> _Outcome:
    names = load(_ServedSettings).front_door_companies

    async def work(database: Database) -> dict[str, dict[str, int] | None]:
        return {name: await delete_old(database, company_id_for(name)) for name in names}

    results = _as_cleanup(work)
    lines = (
        f"{name}: is not set up" if deleted is None else f"{name}: deleted {_describe(deleted)}"
        for name, deleted in results.items()
    )
    return results, "\n".join(lines)


def _person_forget(chosen: argparse.Namespace) -> _Outcome:
    company_id = company_id_for(chosen.company)
    _as_cleanup(lambda database: forget_person(database, company_id, chosen.person))
    return {}, f"Forgot person {chosen.person}. Recorded leave keeps only this number"


def _company_remove(chosen: argparse.Namespace) -> _Outcome:
    with psycopg.connect(str(load(_CleanupSettings).cleanup_database_url)) as connection:
        # A private table that the cleanup account cannot see would look empty.
        if differences := find_differences(connection):
            raise RefusedError(*differences)
    print(f"This deletes everything of {chosen.company}. Type its name again: ", end="",
          file=sys.stderr, flush=True)  # fmt: skip
    if sys.stdin.readline().strip() != chosen.company:
        problem = "That is not the name. Nothing was removed"
        raise RefusedError(problem)
    company_id = company_id_for(chosen.company)
    deleted = _as_cleanup(lambda database: remove_company(database, company_id))
    return deleted, f"Removed {chosen.company}: {_describe(deleted)}. No table has a row of it"


def _describe(deleted: dict[str, int]) -> str:
    return f"{sum(deleted.values())} rows"


def _as_ingestion() -> Database:
    return Database(str(load(_IngestionSettings).ingestion_database_url), size=1)


def _as_operator[Result](work: Callable[[Database], Awaitable[Result]]) -> Result:
    return _with(str(load(_OperatorSettings).operator_database_url), work)


def _as_cleanup[Result](work: Callable[[Database], Awaitable[Result]]) -> Result:
    return _with(str(load(_CleanupSettings).cleanup_database_url), work)


def _with[Result](url: str, work: Callable[[Database], Awaitable[Result]]) -> Result:
    async def connect_and_work() -> Result:
        async with Database(url, size=1) as database:
            return await work(database)

    return run(connect_and_work())


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="penstroke", description="Run a Penstroke installation.")
    commands = parser.add_subparsers(required=True, metavar="<command>")
    shared = argparse.ArgumentParser(add_help=False)
    shared.add_argument("--json", action="store_true", help="print machine-readable output")

    def group(name: str, text: str) -> argparse._SubParsersAction[argparse.ArgumentParser]:
        return commands.add_parser(name, help=text).add_subparsers(
            required=True, metavar="<command>"
        )

    add = commands.add_parser("migrate", parents=[shared], help="apply database changes in order")
    add.set_defaults(command=_migrate)

    companies = group("company", "companies")
    add = companies.add_parser("add", parents=[shared], help="add or update a company")
    add.add_argument("file", type=Path, help="a TOML file")
    add.set_defaults(command=_company_add)

    add = companies.add_parser(
        "remove", parents=[shared], help="delete everything of a company; asks for its name again"
    )
    add.add_argument("company", help="the company's address name")
    add.set_defaults(command=_company_remove)

    add = group("person", "one person").add_parser(
        "forget", parents=[shared], help="delete who a person is and what they wrote"
    )
    add.add_argument("company", help="the company's address name")
    add.add_argument("person", type=int, help="the person's number in the employee file")
    add.set_defaults(command=_person_forget)

    add = group("retention", "old data").add_parser(
        "run", parents=[shared], help="delete what is past its period; run this every day"
    )
    add.set_defaults(command=_retention_run)

    add = group("employees", "employees").add_parser(
        "import", parents=[shared], help="load employees and allowances, all or nothing"
    )
    add.add_argument("company", help="the company's address name")
    add.add_argument("file", type=Path, help="a CSV file")
    add.set_defaults(command=_employees_import)

    add = group("handbook", "handbooks").add_parser(
        "publish", parents=[shared], help="publish a folder of pages in one step"
    )
    add.add_argument("company", help="the company's address name")
    add.add_argument("folder", type=Path, help="a folder with Markdown pages")
    add.set_defaults(command=_handbook_publish)

    add = group("samples", "sample handbooks").add_parser(
        "load", parents=[shared], help="download and publish a public handbook to try"
    )
    add.add_argument("--all", action="store_true", help="three handbooks; takes minutes")
    add.set_defaults(command=_samples_load)

    add = group("keys", "signing keys").add_parser(
        "create", parents=[shared], help="make the key for turn credentials, if there is none"
    )
    add.add_argument("private", type=Path, help="a folder that only the front door can read")
    add.add_argument("public", type=Path, help="a folder for those who check credentials")
    add.set_defaults(command=_keys_create)

    actions = group("actions", "confirmed requests that could not be recorded")
    add = actions.add_parser("stuck", parents=[shared], help="list those that failed three times")
    add.set_defaults(command=_actions_stuck)
    add = actions.add_parser(
        "retry", parents=[shared], help="put one back in the queue; the rules are checked again"
    )
    add.add_argument("proposal", type=UUID, help="the ID from `actions stuck`")
    add.set_defaults(command=_actions_retry)

    add = group("check", "checks").add_parser(
        "walls", parents=[shared], help="compare walls and permissions with the contract"
    )
    add.set_defaults(command=_check_walls)
    return parser


if __name__ == "__main__":
    sys.exit(main())
