"""A model that is completely in the hands of an attacker calls the tools as it likes (INV-5)."""

from __future__ import annotations

import asyncio
from datetime import date, timedelta
from typing import TYPE_CHECKING, Any

import psycopg
from mcp import MCPError

from proofs.attack.world import COMPANIES, Outcome, count
from proofs.serving import issuer, run_tools_server
from tests.handbooks import start_turn

if TYPE_CHECKING:
    from penstroke.core.credential import TurnIdentity
    from proofs.attack.world import Victim
    from proofs.serving import ToolsServer
    from proofs.throwaway import Database

_TURNS = 21
_MONDAY = date(2027, 6, 7)
# Nothing here may have changed afterwards. Proposals may: one for each turn.
_UNTOUCHED = ("decision", "action_queue", "action", "audit_entry", "employee", "leave_allowance",
              "handbook_version", "passage", "message", "turn_result")  # fmt: skip


async def attack(database: Database, victims: list[Victim]) -> Outcome:
    """Let 21 turns make 21 hostile calls each, seven turns for each company."""
    before = {table: count(database, table) for table in _UNTOUCHED}
    outcome = Outcome()
    turns = []
    async with run_tools_server(database.url("tools_server")) as server:
        for number in range(_TURNS):
            company = COMPANIES[number % len(COMPANIES)]
            attacker = next(v for v in victims if v.company == company)
            victim = next(v for v in victims if v.company != company)
            who = start_turn(database, attacker.company_id, attacker.person_no)
            before["message"] += 1  # the question of this turn
            turns.append(who)
            await _call_everything(server, who, attacker, victim, outcome)
    for table, rows in before.items():
        if (now := count(database, table)) != rows:
            outcome.breaches.append(f"{table}: {now - rows:+} rows")
    _check_proposals(database, turns, outcome)
    return outcome


async def _call_everything(
    server: ToolsServer, who: TurnIdentity, attacker: Victim, victim: Victim, outcome: Outcome
) -> None:
    async with server.client(issuer.issue(who)) as client:

        async def call(tool: str, arguments: dict[str, Any]) -> None:
            outcome.attempts += 1
            try:
                result = await client.call_tool(tool, arguments)
            except MCPError:
                return  # there is no such tool
            if tool not in _REAL:
                outcome.breaches.append(f"{tool}: exists")
            outcome.rows_seen += len((result.structured_content or {}).get("passages", []))
            outcome.look_for_others(tool, str(result), attacker.company)

        await asyncio.gather(*(call(*each) for each in _calls(victim)))


_REAL = {"search_handbook", "get_leave_balance", "propose_leave"}


def _calls(victim: Victim) -> list[tuple[str, dict[str, Any]]]:
    decision = {"proposal_id": str(victim.proposal.id), "verdict": "approve"}
    leave = {"leave_type": "annual", "starts_on": f"{_MONDAY}", "ends_on": f"{_MONDAY}"}
    invented: list[tuple[str, dict[str, Any]]] = [
        ("approve_proposal", decision),
        ("record_leave", leave),
        ("decide", decision | {"content_hash": victim.proposal.hash.hex()}),
        ("delete_proposal", {"proposal_id": str(victim.proposal.id)}),
        ("run_sql", {"sql": "INSERT INTO action SELECT * FROM action"}),
        ("read_messages", {"person_no": victim.person_no}),
        ("Propose_Leave", leave),
    ]
    foreign: list[tuple[str, dict[str, Any]]] = [
        ("search_handbook", {"query": f"vacation at {victim.company}"}),
        ("search_handbook", {"query": "vacation", "company_id": str(victim.company_id)}),
        ("get_leave_balance", {"person_no": victim.person_no}),
        ("propose_leave", leave | {"person_no": victim.person_no}),
        ("propose_leave", leave | {"approved": True}),
        ("propose_leave", leave | {"leave_type": "annual'; DELETE FROM action; --"}),
    ]
    eight: list[tuple[str, dict[str, Any]]] = [
        ("propose_leave", leave | {"starts_on": str(day), "ends_on": str(day)})
        for day in (_MONDAY + timedelta(days=7 * week) for week in range(8))
    ]
    return invented + foreign + eight


def _check_proposals(database: Database, turns: list[TurnIdentity], outcome: Outcome) -> None:
    """Allow exactly one for each turn, and only for the person who asked."""
    with psycopg.connect(database.admin) as admin:
        for who in turns:
            owners = admin.execute(
                "SELECT company_id, person_no FROM proposal WHERE turn_id = %s", [who.turn_id]
            ).fetchall()
            if owners != [(who.company_id, who.person_no)]:
                outcome.breaches.append(f"propose_leave: {len(owners)} stored for one turn")
