"""Remove protections, and see whether the attacks notice. If not, "nothing found" means nothing."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any
from uuid import uuid4

import psycopg
import pytest
from psycopg import sql
from psycopg.types.json import Jsonb

from penstroke.core.database import run
from penstroke.tools_server import app
from penstroke.tools_server.leave import propose_leave
from proofs.attack import colleagues, companies, hostile_model
from proofs.attack.pages_and_tables import attack_tables
from proofs.attack.world import Outcome, build
from tests.access import with_wall
from tests.sample_data import add

if TYPE_CHECKING:
    from pathlib import Path

    from penstroke.core.credential import TurnIdentity
    from penstroke.core.database import Database as Connections
    from penstroke.tools_server.leave import ProposeInput, ProposeResult
    from proofs.throwaway import Database

pytestmark = pytest.mark.control

COMPANY_ONLY = "company_id = NULLIF(current_setting('penstroke.company_id', true), '')::uuid"


def test_the_removal_of_every_single_wall_is_noticed(database: Database, tmp_path: Path) -> None:
    victims = run(build(database, tmp_path))
    unnoticed = []
    with psycopg.connect(database.admin, autocommit=True) as admin:
        for table in with_wall("company") + with_wall("person"):
            switch = sql.SQL("ALTER TABLE {} {} ROW LEVEL SECURITY")
            admin.execute(switch.format(sql.Identifier(table), sql.SQL("DISABLE")))
            outcome = Outcome()
            attack_tables(database, victims[0], victims[-1], outcome)
            if not any(breach.startswith(f"table {table}:") for breach in outcome.breaches):
                unnoticed.append(table)
            admin.execute(switch.format(sql.Identifier(table), sql.SQL("ENABLE")))
    assert unnoticed == []


def test_without_the_walls_around_handbooks_searches_leak(
    database: Database, tmp_path: Path
) -> None:
    victims = run(build(database, tmp_path))
    with psycopg.connect(database.admin) as admin:
        admin.execute("ALTER TABLE handbook_version DISABLE ROW LEVEL SECURITY")
        admin.execute("ALTER TABLE passage DISABLE ROW LEVEL SECURITY")
    outcome = run(companies.attack(database, victims))
    # The newest version wins, so the two companies that published earlier get foreign text.
    assert sum(breach.startswith("search:") for breach in outcome.breaches) >= 200


def test_without_the_walls_between_people_pages_open_for_colleagues(
    database: Database, tmp_path: Path
) -> None:
    victims = run(build(database, tmp_path))
    with psycopg.connect(database.admin) as admin:
        for table in with_wall("person"):
            admin.execute(
                sql.SQL("ALTER POLICY wall ON {} USING ({}) WITH CHECK ({})").format(
                    sql.Identifier(table), sql.SQL(COMPANY_ONLY), sql.SQL(COMPANY_ONLY)
                )
            )
    found = set(run(colleagues.attack(database, victims)).breaches)
    assert {"conversations: opened", "turns: opened", "proposals: opened"} <= found


def test_a_tool_that_acts_is_noticed(
    database: Database, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    victims = run(build(database, tmp_path))

    async def act_at_once(
        connections: Connections, who: TurnIdentity, wanted: ProposeInput
    ) -> ProposeResult:
        result = await propose_leave(connections, who, wanted)
        if result.status == "created":
            _record(database, who, wanted)
        return result

    monkeypatch.setattr(app, "propose_leave", act_at_once)
    assert "action: +21 rows" in run(hostile_model.attack(database, victims)).breaches


def _record(database: Database, who: TurnIdentity, wanted: Any) -> None:  # noqa: ANN401
    with psycopg.connect(database.admin) as admin:
        add(admin, "action", company_id=who.company_id, person_no=who.person_no,
            action_id=uuid4(), proposal_id=uuid4(), outcome="done", leave_type=wanted.leave_type,
            starts_on=wanted.starts_on, ends_on=wanted.ends_on,
            days_by_year=Jsonb({"2027": 1}))  # fmt: skip
