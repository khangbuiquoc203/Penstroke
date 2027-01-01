"""One installation under load, with a database server of its own, while its parts are killed."""

from __future__ import annotations

import asyncio
import tempfile
import uuid
from collections import Counter
from contextlib import AsyncExitStack
from dataclasses import dataclass
from pathlib import Path
from time import monotonic
from typing import TYPE_CHECKING
from uuid import UUID

from penstroke.core.database import Database as Connections
from penstroke.core.database import run
from penstroke.core.keys import create_key, derive_secret, read_private_key
from penstroke.front_door.session import Sessions
from penstroke.ops.actions import find_stuck, retry
from proofs.kill.faults import FAULTS
from proofs.kill.keeper import AT_ANY_MOMENT, Copy, DatabaseServer
from proofs.kill.ledger import compare, count_waiting
from proofs.kill.part import POINTS
from proofs.kill.people import COMPANY, Promises, person, working_day
from proofs.serving import open_socket
from proofs.throwaway import new_database, remove_server, start_server
from tests.handbooks import publish_folder, write
from tests.leave import YEAR, add_company_with_leave, add_proposal, change

if TYPE_CHECKING:
    from proofs.kill.ledger import Balance
    from proofs.throwaway import Database

COPIES = {"front_door": 1, "agent_worker": 2, "tools_server": 1, "action_service": 2}
_ASKING, _DECIDING = 12, 4  # people. The second group finds its cards ready
_CARDS = 80  # for each of the second group
_LONGEST_TAIL = 120.0  # seconds without progress, much more than all leases of one job


@dataclass(frozen=True)
class Plan:
    """How much one lane has to do."""

    requests: int
    rounds: int = 0  # how often a part dies at each of its points
    at_any_moment: int = 0  # how often each part dies at a random moment
    database: int = 0  # how often the database server dies
    fault: str = ""


@dataclass(frozen=True)
class Outcome:
    """What one lane did, and what was left at the end."""

    kills: Counter[str]
    ended_by_themselves: int
    needed_operator: int
    errors_seen: int
    seconds: float
    balance: Balance


def run_alone(name: str, plan: Plan, logs: Path) -> Outcome:
    """Run one lane in a process of its own. Its parts write their logs into a new folder."""
    (folder := logs / name.replace(" ", "-").replace(",", "")).mkdir()
    return run(run_lane(plan, folder))


async def run_lane(plan: Plan, logs: Path) -> Outcome:
    """Run one lane from the first question until nothing waits any more."""
    name = f"penstroke-kill-{uuid.uuid4().hex[:8]}"
    at, database_port = open_socket()
    at.close()
    server = await asyncio.to_thread(start_server, name, lasting_port=database_port)
    try:
        with tempfile.TemporaryDirectory() as folder, new_database(server) as database:
            return await _run(plan, logs, database, DatabaseServer(name, plan.database), folder)
    finally:
        await asyncio.to_thread(remove_server, name)


async def _run(
    plan: Plan, logs: Path, database: Database, server: DatabaseServer, folder: str
) -> Outcome:
    started = monotonic()
    company_id = add_company_with_leave(
        database, COMPANY, people=_ASKING + _DECIDING, days=250, limit=1000
    )
    limits = "daily_questions = 100000, daily_questions_per_person = 100000"
    change(database, f"UPDATE company SET {limits} WHERE company_id = %s", company_id)  # noqa: S608
    pages = write(Path(folder) / "pages", vacation="How much vacation do we get? 250 days.")
    await publish_folder(database, COMPANY, pages)
    if plan.fault:
        change(database, FAULTS[plan.fault].in_database or "SELECT 1")
    (keys := Path(folder) / "keys").mkdir()
    (public := Path(folder) / "public").mkdir()
    create_key(keys, public)
    port, settings = _settings(database, keys, public)
    sessions = Sessions(derive_secret(read_private_key(keys)[1], "session"))
    copies = _copies(plan, settings, logs)
    promises = Promises()
    deciding = range(_ASKING + 1, _ASKING + _DECIDING + 1) if not plan.fault else range(0)
    cards = {
        number: [
            add_proposal(database, company_id, person_no=number, starts_on=day, ends_on=day,
                         days_by_year={YEAR: 1}, remaining_before={YEAR: 250})
            for day in map(working_day, range(_CARDS))
        ]
        for number in deciding
    }  # fmt: skip

    def is_over() -> bool:
        enough = promises.asked >= plan.requests
        return enough and server.killed >= server.deaths and all(copy.is_done for copy in copies)

    async with AsyncExitStack() as stack:
        for copy in copies:
            await stack.enter_async_context(copy.running())
        people = {
            number: await stack.enter_async_context(person(number, port, sessions, promises))
            for number in [*range(1, _ASKING + 1), *deciding]
        }
        async with asyncio.TaskGroup() as group:
            group.create_task(server.keep_killing())
            for number, each in people.items():
                if number in cards:
                    group.create_task(each.keep_deciding(cards[number], is_over))
                else:
                    group.create_task(each.keep_asking(is_over))
        await _wait_until_nothing_waits(database)
        helped = 0 if plan.fault else await _help_as_operator(database)
        await _wait_until_nothing_waits(database)
    kills = sum((copy.killed for copy in copies), Counter[str]())
    kills[f"database, {AT_ANY_MOMENT}"] = server.killed
    return Outcome(
        kills,
        sum(copy.ended_by_itself for copy in copies),
        helped,
        promises.errors,
        round(monotonic() - started, 1),
        compare(database, promises),
    )


def _copies(plan: Plan, settings: dict[str, str], logs: Path) -> list[Copy]:
    copies = []
    for part, number in COPIES.items():
        fault = plan.fault if plan.fault and FAULTS[plan.fault].part == part else ""
        points = [name for name, point in POINTS.items() if point.part == part]
        deaths = points * plan.rounds
        # Spread the deaths at random moments between the others.
        for position in range(plan.at_any_moment):
            deaths.insert(position * 2, AT_ANY_MOMENT)
        copies += [
            Copy(part, each, settings, logs, deaths[each::number], fault) for each in range(number)
        ]
    return copies


def _settings(database: Database, keys: Path, public: Path) -> tuple[int, dict[str, str]]:
    ports = []
    for _ in range(2):
        at, port = open_socket()
        at.close()
        ports.append(port)
    door, tools = ports
    settings = {
        f"{part}_DATABASE_URL": database.url(part.lower())
        for part in ("FRONT_DOOR", "AGENT_WORKER", "TOOLS_SERVER", "ACTION_SERVICE")
    } | {
        "FRONT_DOOR_ADDRESS": f"http://localhost:{door}",
        "FRONT_DOOR_COMPANIES": f'["{COMPANY}"]',
        "TOOLS_SERVER_ADDRESS": f"http://127.0.0.1:{tools}/mcp",
        "TURN_PRIVATE_KEY": str(keys),
        "TURN_PUBLIC_KEYS": str(public),
        "SIGN_IN_ADDRESS": "http://sign-in.test",
        "SIGN_IN_INTERNAL_ADDRESS": "http://sign-in.test",
    }
    return door, {f"PENSTROKE_{name}": value for name, value in settings.items()}


async def _help_as_operator(database: Database) -> int:
    """Put back what failed three times, as `penstroke actions retry` does. Return how many."""
    async with Connections(database.url("operator"), size=1) as connections:
        stuck = await find_stuck(connections)
        for each in stuck:
            await retry(connections, UUID(each["proposal"]))
    return len(stuck)


async def _wait_until_nothing_waits(database: Database) -> None:
    fewest, since = float("inf"), monotonic()
    while (waiting := await asyncio.to_thread(count_waiting, database)) > 0:
        if waiting < fewest:
            fewest, since = waiting, monotonic()
        if monotonic() - since > _LONGEST_TAIL:
            return  # the comparison shows what never ended
        await asyncio.sleep(0.5)
