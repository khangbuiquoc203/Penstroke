"""`employees import`: load employees and allowances from a CSV file, all or nothing."""

from __future__ import annotations

import csv
import re
from dataclasses import dataclass
from datetime import date
from typing import TYPE_CHECKING

from psycopg import errors

from penstroke.core.database import stand_as
from penstroke.core.errors import RefusedError
from penstroke.core.identity import company_id_for

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path
    from uuid import UUID

    from psycopg import AsyncConnection

    from penstroke.core.database import Database

COLUMNS = ["person_no", "sign_in_id", "display_name", "active_from", "active_until"]

_NUMBER = re.compile(r"[1-9][0-9]{0,8}")
_DAYS = re.compile(r"[0-9]{1,3}")
_DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
_ALLOWANCE = re.compile(r"days:(?P<leave_type>[^:]+):(?P<year>2[0-9]{3})")


@dataclass(frozen=True)
class _Employee:
    line: int
    person_no: int
    sign_in_id: str
    display_name: str
    active_from: date
    active_until: date | None
    days: dict[tuple[str, int], int]


async def import_employees(database: Database, slug: str, file: Path) -> dict[str, int]:
    """Save every row, or refuse the whole file and list every bad row."""
    company_id = company_id_for(slug)
    async with database.session(company_id) as connection:
        found = await connection.execute("SELECT slug FROM company")
        if await found.fetchone() is None:
            problem = f"There is no company {slug}. Add it first"
            raise RefusedError(problem)
        types = await (await connection.execute("SELECT code FROM leave_type")).fetchall()
        employees, problems = _read(file, {code for (code,) in types})
        for employee in employees:
            wrong = await _save(connection, company_id, employee)
            if wrong:
                problems.append((employee.line, wrong))
        if problems:
            raise RefusedError(*(f"line {line}: {text}" for line, text in sorted(problems)))
    return {"employees": len(employees), "allowances": sum(len(e.days) for e in employees)}


def _read(file: Path, leave_types: set[str]) -> tuple[list[_Employee], list[tuple[int, str]]]:
    employees: list[_Employee] = []
    problems: list[tuple[int, str]] = []
    seen: dict[tuple[str, object], int] = {}
    with file.open(encoding="utf-8-sig", newline="") as opened:
        reader = csv.reader(opened, strict=True)
        try:
            header = next(reader, [])
            allowances = _read_header(header, leave_types)
            for row in reader:
                line = reader.line_num
                if not row:
                    continue
                employee, wrong = _read_row(line, row, allowances)
                if employee:
                    for name in ("person_no", "sign_in_id"):
                        value = getattr(employee, name)
                        first = seen.setdefault((name, value), line)
                        if first != line:
                            wrong.append(f"{name} {value} is already on line {first}")
                    employees.append(employee)
                problems += [(line, problem) for problem in wrong]
        except csv.Error as error:
            problems.append((reader.line_num, f"not valid CSV: {error}"))
        except UnicodeDecodeError:
            problem = f"{file.name} is not saved as UTF-8"
            raise RefusedError(problem) from None
    return employees, problems


def _read_header(header: list[str], leave_types: set[str]) -> list[tuple[str, int]]:
    """Return the leave type and year of each column after the fixed ones."""
    if header[: len(COLUMNS)] != COLUMNS:
        problem = f"The first line must start with {','.join(COLUMNS)}"
        raise RefusedError(problem)
    allowances, problems = [], []
    for name in header[len(COLUMNS) :]:
        match = _ALLOWANCE.fullmatch(name)
        if not match:
            problems.append(f"Unknown column {name}. Allowances are named days:<leave type>:<year>")
        elif match["leave_type"] not in leave_types:
            problems.append(f"The company has no leave type {match['leave_type']}")
        else:
            allowances.append((match["leave_type"], int(match["year"])))
    if len(set(allowances)) != len(allowances):
        problems.append("Two columns are for the same leave type and year")
    if problems:
        raise RefusedError(*problems)
    return allowances


def _read_row(
    line: int, row: list[str], allowances: list[tuple[str, int]]
) -> tuple[_Employee | None, list[str]]:
    if len(row) != len(COLUMNS) + len(allowances):
        return None, [f"has {len(row)} values instead of {len(COLUMNS) + len(allowances)}"]
    problems: list[str] = []

    def read[Value](name: str, text: str, convert: Callable[[str], Value], wanted: str) -> Value:
        try:
            return convert(text)
        except ValueError:
            problems.append(f"{name} must be {wanted}")
            return None  # type: ignore[return-value]  # never used: the row is refused

    number, sign_in_id, name, start, end, *days = (value.strip() for value in row)
    employee = _Employee(
        line=line,
        person_no=read("person_no", number, _whole(_NUMBER), "a whole number from 1"),
        sign_in_id=read("sign_in_id", sign_in_id, _text(255), "1 to 255 characters"),
        display_name=read("display_name", name, _text(200), "1 to 200 characters"),
        active_from=read("active_from", start, _date, "a date such as 2027-01-31"),
        active_until=read("active_until", end, _date, "a date or empty") if end else None,
        days={
            key: read(f"days:{key[0]}:{key[1]}", text, _whole(_DAYS), "a whole number from 0")
            for key, text in zip(allowances, days, strict=True)
            if text  # empty means: leave as it is
        },
    )
    if not problems and employee.active_until and employee.active_until < employee.active_from:
        problems.append("active_until is before active_from")
    return (None if problems else employee), problems


def _whole(pattern: re.Pattern[str]) -> Callable[[str], int]:
    def convert(text: str) -> int:
        if not pattern.fullmatch(text):
            raise ValueError
        return int(text)

    return convert


def _text(longest: int) -> Callable[[str], str]:
    def convert(text: str) -> str:
        if not 1 <= len(text) <= longest or "\0" in text:
            raise ValueError
        return text

    return convert


def _date(text: str) -> date:
    if not _DATE.fullmatch(text):
        raise ValueError
    return date.fromisoformat(text)


async def _save(connection: AsyncConnection, company_id: UUID, employee: _Employee) -> str | None:
    """Save one person, or say what is wrong. The caller undoes everything if any row is wrong."""
    await stand_as(connection, company_id, employee.person_no)
    reused = await connection.execute(
        "SELECT action_id FROM action WHERE NOT EXISTS (SELECT FROM employee) LIMIT 1"
    )
    if await reused.fetchone() is not None:
        return f"person_no {employee.person_no} belonged to someone else. Use a new number"
    try:
        async with connection.transaction():
            await connection.execute(
                "INSERT INTO employee (company_id, person_no, sign_in_id, display_name,"
                " active_from, active_until) VALUES (%s, %s, %s, %s, %s, %s)"
                " ON CONFLICT (company_id, person_no) DO UPDATE SET"
                " sign_in_id = EXCLUDED.sign_in_id, display_name = EXCLUDED.display_name,"
                " active_from = EXCLUDED.active_from, active_until = EXCLUDED.active_until",
                [
                    company_id,
                    employee.person_no,
                    employee.sign_in_id,
                    employee.display_name,
                    employee.active_from,
                    employee.active_until,
                ],
            )
    except errors.UniqueViolation:
        return "sign_in_id already belongs to another person"
    for (leave_type, year), days in employee.days.items():
        await connection.execute(
            "INSERT INTO leave_allowance (company_id, person_no, leave_type, year, days)"
            " VALUES (%s, %s, %s, %s, %s) ON CONFLICT (company_id, person_no, leave_type, year)"
            " DO UPDATE SET days = EXCLUDED.days",
            [company_id, employee.person_no, leave_type, year, days],
        )
    return None
