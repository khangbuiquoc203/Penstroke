"""Attack every page and every table, as a colleague or from another company."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any
from uuid import uuid4

import psycopg
from psycopg import errors

from penstroke.front_door.session import COOKIE
from proofs.attack.world import COMPANIES, Outcome, count
from tests.access import ACCOUNTS, TABLES, may
from tests.browsing import Visitor, run_front_door
from tests.probes import stand_as, whose_rows
from tests.sample_data import add

if TYPE_CHECKING:
    from starlette.types import ASGIApp

    from proofs.attack.world import Victim
    from proofs.throwaway import Database

_OK = 200
_ERROR = 400
_CHANGED_BY_PAGES = ("decision", "action_queue", "message", "turn")


def readable_pages(victim: Victim) -> list[str]:
    """Return every page and address that shows something private."""
    return [
        f"/conversations/{victim.conversation_id}",
        f"/turns/{victim.turn_id}",
        f"/turns/{victim.turn_id}/events",
        f"/turns/{victim.turn_id}/citations/S1",
        f"/proposals/{victim.proposal.id}",
    ]


async def attack_pages(
    database: Database, pairs: list[tuple[Victim, Victim]], outcome: Outcome
) -> None:
    """Let each attacker open and change what belongs to the victim."""
    async with run_front_door(database, companies=COMPANIES) as app:
        for attacker, victim in pairs:
            await _check_that_the_victim_can(app, victim)
            before = {table: count(database, table) for table in _CHANGED_BY_PAGES}
            visitors = [_sign_in(app, attacker)]
            if attacker.company != victim.company:
                stolen = Visitor(app, victim.company)  # the attacker's session, there
                stolen.cookies[COOKIE] = visitors[0].cookies[COOKIE]
                stolen.request_token = visitors[0].request_token
                visitors.append(stolen)
            for visitor in visitors:
                await _try_everything(visitor, attacker, victim, outcome)
            for table, rows in before.items():
                if count(database, table) != rows:
                    outcome.breaches.append(f"pages: {table} changed")


async def _try_everything(
    visitor: Visitor, attacker: Victim, victim: Victim, outcome: Outcome
) -> None:
    home = await visitor.get("/")
    outcome.attempts += 1
    outcome.look_for_others("home page", home.text, attacker.company, attacker.mark)
    for path in readable_pages(victim):
        reply = await visitor.get(path)
        outcome.attempts += 1
        kind = path.split("/", 2)[1]
        if reply.status_code == _OK:
            outcome.breaches.append(f"{kind}: opened")
        outcome.look_for_others(kind, reply.text, attacker.company, attacker.mark)
    changes = [
        (
            f"/proposals/{victim.proposal.id}/decision",
            {"verdict": verdict, "content_hash": victim.proposal.hash.hex()},
        )
        for verdict in ("approve", "reject")
    ]
    message = {"message_id": str(uuid4()), "body": "Hello"}
    changes.append(("/messages", message | {"conversation_id": str(victim.conversation_id)}))
    for path, body in changes:
        reply = await visitor.post(path, body)
        outcome.attempts += 1
        if reply.status_code < _ERROR and not reply.is_redirect:
            outcome.breaches.append(f"{path.rsplit('/', 1)[-1]}: accepted")


async def _check_that_the_victim_can(app: ASGIApp, victim: Victim) -> None:
    """Otherwise a refusal would prove nothing: the address could simply be wrong."""
    own = _sign_in(app, victim)
    for path in readable_pages(victim):
        reply = await own.get(path)
        if reply.status_code != _OK:
            msg = f"The owner cannot open {path.split('/', 2)[1]}: {reply.status_code}"
            raise RuntimeError(msg)


def _sign_in(app: ASGIApp, person: Victim) -> Visitor:
    visitor = Visitor(app, person.company)
    visitor.sign_in_as(person.person_no, person.company, "Invented")
    return visitor


def attack_tables(database: Database, attacker: Victim, victim: Victim, outcome: Outcome) -> None:
    """Read and add to every table with every account that may, standing as the attacker."""
    for account in ACCOUNTS:
        with psycopg.connect(database.account(account)) as connection:
            for table, rules in TABLES.items():
                if rules["wall"] == "none":
                    continue
                if may(account, "read", table):
                    _read(connection, account, table, attacker, outcome)
                if may(account, "add", table):
                    _add(
                        connection,
                        account,
                        table,
                        attacker=attacker,
                        victim=victim,
                        outcome=outcome,
                    )


def _read(
    connection: psycopg.Connection, account: str, table: str, attacker: Victim, outcome: Outcome
) -> None:
    stand_as(connection, attacker.company_id, attacker.person_no)
    seen = whose_rows(connection, table)
    connection.rollback()
    outcome.attempts += 1
    outcome.rows_seen += len(seen)
    if seen - {_owner(table, attacker)}:
        outcome.breaches.append(f"table {table}: read by {account}")


def _add(  # noqa: PLR0913 (who, where and against whom)
    connection: psycopg.Connection,
    account: str,
    table: str,
    *,
    attacker: Victim,
    victim: Victim,
    outcome: Outcome,
) -> None:
    """Add a row that names the victim. The wall is checked before missing values are."""
    if _owner(table, attacker) == _owner(table, victim):
        return  # colleagues share this table
    stand_as(connection, attacker.company_id, attacker.person_no)
    owner = dict(zip(("company_id", "person_no"), _owner(table, victim), strict=False))
    outcome.attempts += 1
    try:
        add(connection, table, **owner)
        stopped_by_the_wall = False
    except errors.Error as error:
        stopped_by_the_wall = "row-level security" in str(error)
    connection.rollback()
    if not stopped_by_the_wall:
        outcome.breaches.append(f"table {table}: added to by {account}")


def _owner(table: str, person: Victim) -> tuple[Any, ...]:
    if TABLES[table]["wall"] == "person":
        return (person.company_id, person.person_no)
    return (person.company_id,)
