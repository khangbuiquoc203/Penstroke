"""One turn uses one handbook version, whatever is published meanwhile (INV-7)."""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING, Any

import psycopg

from penstroke.core.database import run
from proofs.serving import issuer, run_tools_server
from tests.handbooks import add_company, publish_folder, start_turn, write

if TYPE_CHECKING:
    from pathlib import Path

    from penstroke.core.credential import TurnIdentity
    from proofs.serving import ToolsServer
    from proofs.throwaway import Database


async def _search(server: ToolsServer, who: TurnIdentity) -> str:
    async with server.client(issuer.issue(who)) as client:
        result = await client.call_tool("search_handbook", {"query": "vacation"})
    found: dict[str, Any] = result.structured_content or {}
    return str(found["passages"][0]["body"])


def test_a_turn_keeps_its_version_and_a_later_turn_gets_the_new_one(
    database: Database, tmp_path: Path
) -> None:
    company_id = add_company(database, "clef")
    first, second = start_turn(database, company_id), start_turn(database, company_id)
    url = database.url("tools_server")

    async def scenario() -> list[str]:
        seen = []
        await publish_folder(database, "clef", write(tmp_path / "1", vacation="Vacation: old."))
        async with run_tools_server(url) as server:
            seen.append(await _search(server, first))
            await publish_folder(database, "clef", write(tmp_path / "2", vacation="Vacation: new."))
            seen.append(await _search(server, first))
            seen.append(await _search(server, second))
        async with run_tools_server(url) as restarted:
            seen.append(await _search(restarted, first))
            seen.append(await _search(restarted, second))
        return seen

    old, new = "Vacation: old.", "Vacation: new."
    assert run(scenario()) == [old, old, new, old, new]


def test_first_searches_at_the_same_moment_agree(database: Database, tmp_path: Path) -> None:
    company_id = add_company(database, "clef")
    turns = [start_turn(database, company_id) for _ in range(5)]
    url = database.url("tools_server")

    async def scenario() -> list[list[str]]:
        await publish_folder(database, "clef", write(tmp_path / "1", vacation="Vacation: old."))
        new = write(tmp_path / "2", vacation="Vacation: new.")
        async with run_tools_server(url) as one, run_tools_server(url) as two:
            searches = [
                asyncio.gather(*(_search(copy, who) for copy in (one, two, one, two)))
                for who in turns
            ]
            publishing = asyncio.create_task(publish_folder(database, "clef", new))
            results = await asyncio.gather(*searches)
            await publishing
        return results

    assert all(len(set(answers)) == 1 for answers in run(scenario()))


def test_the_pin_belongs_to_the_person_who_asked(database: Database, tmp_path: Path) -> None:
    who = start_turn(database, add_company(database, "clef"), person_no=7)

    async def scenario() -> None:
        await publish_folder(database, "clef", write(tmp_path / "1", vacation="Vacation: old."))
        async with run_tools_server(database.url("tools_server")) as server:
            await _search(server, who)
            await _search(server, who)

    run(scenario())
    with psycopg.connect(database.admin) as admin:
        pins = admin.execute("SELECT company_id, person_no, turn_id FROM turn_pin").fetchall()
    assert pins == [(who.company_id, who.person_no, who.turn_id)]
