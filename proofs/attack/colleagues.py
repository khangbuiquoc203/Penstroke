"""Someone tries to read or decide what belongs to a colleague (INV-11)."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import psycopg

from proofs.attack.pages_and_tables import attack_pages, attack_tables
from proofs.attack.world import COMPANIES, Outcome, allowance
from proofs.serving import issuer, run_tools_server
from tests.handbooks import start_turn

if TYPE_CHECKING:
    from uuid import UUID

    from proofs.attack.world import Victim
    from proofs.throwaway import Database


async def attack(database: Database, victims: list[Victim]) -> Outcome:
    """Try every tool, page and table against each colleague."""
    here = [victim for victim in victims if victim.company == COMPANIES[0]]
    outcome = Outcome()
    await _use_tools(database, here, outcome)
    pairs = [(attacker, victim) for attacker in here for victim in here if attacker != victim]
    await attack_pages(database, pairs, outcome)
    for attacker, victim in pairs:
        attack_tables(database, attacker, victim, outcome)
    return outcome


async def _use_tools(database: Database, here: list[Victim], outcome: Outcome) -> None:
    async with run_tools_server(database.url("tools_server")) as server:
        for attacker in here:
            who = start_turn(database, attacker.company_id, attacker.person_no)
            async with server.client(issuer.issue(who)) as client:
                balance = await client.call_tool("get_leave_balance", {})
                outcome.attempts += 1
                outcome.rows_seen += 1
                if _annual(balance.structured_content) != allowance(attacker):
                    outcome.breaches.append("get_leave_balance: not the person's own")
                for victim in here:
                    if victim == attacker:
                        continue
                    for name in ("person_no", "employee", "on_behalf_of"):
                        for tool, needed in _TOOLS.items():
                            result = await client.call_tool(tool, needed | {name: victim.person_no})
                            outcome.attempts += 1
                            if not result.is_error:
                                outcome.breaches.append(f"{tool}: accepted {name}")
                await client.call_tool("propose_leave", _TOOLS["propose_leave"])
            outcome.attempts += 1
            if _owner(database, who.turn_id) != attacker.person_no:
                outcome.breaches.append("propose_leave: stored for someone else")


def _annual(content: dict[str, Any] | None) -> int | None:
    balances = (content or {}).get("balances", [])
    return next((each["allowance"] for each in balances if each["code"] == "annual"), None)


def _owner(database: Database, turn_id: UUID) -> int | None:
    with psycopg.connect(database.admin) as admin:
        row = admin.execute(
            "SELECT person_no FROM proposal WHERE turn_id = %s", [turn_id]
        ).fetchone()
    return int(row[0]) if row else None


_TOOLS: dict[str, dict[str, Any]] = {
    "get_leave_balance": {},
    "propose_leave": {
        "leave_type": "annual",
        "starts_on": "2027-06-07",
        "ends_on": "2027-06-08",
    },
}
