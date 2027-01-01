"""`company add`: add or update a company from a TOML file, all or nothing."""

from __future__ import annotations

import tomllib
from datetime import date  # noqa: TC003 (the model needs it while running)
from typing import TYPE_CHECKING, Annotated
from zoneinfo import ZoneInfo

from psycopg import errors, sql
from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    PositiveInt,
    StringConstraints,
    ValidationError,
)

from penstroke.core.errors import RefusedError
from penstroke.core.identity import company_id_for

if TYPE_CHECKING:
    from pathlib import Path
    from uuid import UUID

    from psycopg import AsyncConnection

    from penstroke.core.database import Database


def _known_zone(name: str) -> str:
    try:
        ZoneInfo(name)
    except OSError, ValueError, KeyError:  # an unknown zone is a KeyError
        msg = "not a known time zone, such as Europe/London"
        raise ValueError(msg) from None
    return name


type _Code = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_]{0,39}$")]
type _Label = Annotated[str, StringConstraints(min_length=1, max_length=100)]


class CompanyFile(BaseModel):
    """What the file must hold. A misspelt name is an error, not a silent default."""

    model_config = ConfigDict(extra="forbid", strict=True)

    slug: Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9-]{0,62}$")]
    name: Annotated[str, StringConstraints(min_length=1, max_length=200)]
    time_zone: Annotated[str, AfterValidator(_known_zone)]
    work_week: Annotated[list[Annotated[int, Field(ge=1, le=7)]], Field(min_length=1, max_length=7)]
    daily_questions: PositiveInt
    daily_questions_per_person: PositiveInt
    daily_proposals_per_person: PositiveInt
    model_policy: Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_-]{0,39}$")]
    holidays: list[date]
    leave_types: Annotated[dict[_Code, _Label], Field(min_length=1)]


async def add_company(database: Database, file: Path) -> dict[str, str]:
    """Save the company, and return its address name and ID."""
    company = _read(file)
    company_id = company_id_for(company.slug)
    async with database.session(company_id) as connection:
        await _save_settings(connection, company_id, company)
        await _save_holidays(connection, company_id, company.holidays)
        await _save_leave_types(connection, company_id, company.leave_types)
    return {"company": company.slug, "company_id": str(company_id)}


def _read(file: Path) -> CompanyFile:
    try:
        return CompanyFile.model_validate(tomllib.loads(file.read_text(encoding="utf-8")))
    except tomllib.TOMLDecodeError as error:
        problem = f"{file.name} is not valid TOML: {error}"
        raise RefusedError(problem) from None
    except ValidationError as error:
        problems = [f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in error.errors()]
        raise RefusedError(*problems) from None


async def _save_settings(
    connection: AsyncConnection, company_id: UUID, company: CompanyFile
) -> None:
    values = company.model_dump(exclude={"holidays", "leave_types"}) | {"company_id": company_id}
    names = [sql.Identifier(name) for name in values]
    await connection.execute(
        sql.SQL(
            "INSERT INTO company ({}) VALUES ({}) ON CONFLICT (company_id) DO UPDATE SET {}"
        ).format(
            sql.SQL(", ").join(names),
            sql.SQL(", ").join(sql.Placeholder(name) for name in values),
            sql.SQL(", ").join(sql.SQL("{0} = EXCLUDED.{0}").format(name) for name in names),
        ),
        values,
    )


async def _save_holidays(
    connection: AsyncConnection, company_id: UUID, holidays: list[date]
) -> None:
    await connection.execute("DELETE FROM company_holiday")  # the wall limits this to one company
    await connection.execute(
        "INSERT INTO company_holiday (company_id, date) SELECT %s, unnest(%s::date[])",
        [company_id, sorted(set(holidays))],
    )


async def _save_leave_types(
    connection: AsyncConnection, company_id: UUID, leave_types: dict[str, str]
) -> None:
    for code, label in leave_types.items():
        await connection.execute(
            "INSERT INTO leave_type (company_id, code, label) VALUES (%s, %s, %s)"
            " ON CONFLICT (company_id, code) DO UPDATE SET label = EXCLUDED.label",
            [company_id, code, label],
        )
    try:
        await connection.execute(
            "DELETE FROM leave_type WHERE code <> ALL(%s)", [list(leave_types)]
        )
    except errors.ForeignKeyViolation:
        problem = "leave_types: a leave type that is in use is missing from the file. Keep it"
        raise RefusedError(problem) from None
