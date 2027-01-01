"""Search in many turns while versions are published, with the pin and then without it."""

from __future__ import annotations

import asyncio
import random
import sys
import tempfile
import uuid
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any
from unittest.mock import patch

from penstroke.core.database import run
from penstroke.tools_server import search
from proofs.report import Report, wilson_range
from proofs.serving import issuer, run_tools_server
from proofs.throwaway import new_database, remove_server, start_server
from tests.handbooks import add_company, publish_folder, start_turn, write

if TYPE_CHECKING:
    from collections.abc import Iterator
    from uuid import UUID

    from psycopg import AsyncConnection

    from penstroke.core.credential import TurnIdentity
    from proofs.serving import ToolsServer
    from proofs.throwaway import Database

TURNS = 300
PUBLICATIONS = 200
CONTROL_TURNS = 60
CONTROL_PUBLICATIONS = 40
SEARCHES = 4
AT_ONCE = 12
LONGEST_PAUSE = 0.15  # seconds between two searches of a turn


@dataclass(frozen=True)
class Outcome:
    """What the turns saw."""

    turns: int
    mixed: int  # saw more than one version
    overlapped: int  # a version was published between its first and last search
    publications: int


async def _run(database: Database, folder: Path, count: int, publications: int) -> Outcome:
    company_id = add_company(database, "clef")
    turns = [start_turn(database, company_id) for _ in range(count)]
    published = 0

    async def publish_all() -> None:
        nonlocal published
        for number in range(1, publications + 1):
            pages = {f"page{n}": f"Vacation rule {n} of version{number}x." for n in range(3)}
            await publish_folder(database, "clef", write(folder, **pages))
            published = number

    async def take_turn(who: TurnIdentity, copies: list[ToolsServer]) -> tuple[set[str], bool]:
        seen: set[str] = set()
        credential = issuer.issue(who)
        async with (
            limit,
            copies[0].client(credential) as first,
            copies[1].client(credential) as second,
        ):
            before = published
            for number in range(SEARCHES):
                client = second if number % 2 else first
                answer = await client.call_tool("search_handbook", {"query": "vacation rule"})
                found: dict[str, Any] = answer.structured_content or {}
                seen |= {passage["body"].split()[-1] for passage in found["passages"]}
                await asyncio.sleep(random.uniform(0, LONGEST_PAUSE))  # noqa: S311 (not a secret)
            return seen, published > before

    await publish_folder(database, "clef", write(folder, page0="Vacation rule 0 of version0x."))
    limit = asyncio.Semaphore(AT_ONCE)
    url = database.url("tools_server")
    async with run_tools_server(url) as one, run_tools_server(url) as two:
        publishing = asyncio.create_task(publish_all())
        results = await asyncio.gather(*(take_turn(who, [one, two]) for who in turns))
        await publishing
    if not all(seen for seen, _ in results):
        msg = "A turn found nothing, so it proves nothing"
        raise RuntimeError(msg)
    return Outcome(
        turns=len(results),
        mixed=sum(len(seen) > 1 for seen, _ in results),
        overlapped=sum(overlapped for _, overlapped in results),
        publications=published,
    )


async def _use_the_latest(connection: AsyncConnection, _: TurnIdentity) -> UUID | None:
    found = await connection.execute(
        "SELECT version_id FROM handbook_version ORDER BY published_at DESC LIMIT 1"
    )
    row = await found.fetchone()
    return row[0] if row else None


@contextmanager
def _server() -> Iterator[str]:
    name = f"penstroke-proof-{uuid.uuid4().hex}"
    try:
        yield start_server(name)
    finally:
        remove_server(name)


def main() -> int:
    """Return 0 if no turn is mixed with the pin, and some are without it."""
    with _server() as server, tempfile.TemporaryDirectory() as folder:
        with new_database(server) as database:
            real = run(_run(database, Path(folder) / "real", TURNS, PUBLICATIONS))
        print(f"With the pin: {real}")
        with (
            new_database(server) as database,
            patch.object(search, "_pin_version", _use_the_latest),
        ):
            control = run(
                _run(database, Path(folder) / "control", CONTROL_TURNS, CONTROL_PUBLICATIONS)
            )
        print(f"Without the pin: {control}")
    enough = real.overlapped >= TURNS // 2
    passed = real.mixed == 0 and control.mixed > 0 and enough
    report = Report(
        name="versions",
        passed=passed,
        conditions={
            "copies_of_the_tools_server": 2,
            "searches_per_turn": SEARCHES,
            "turns_at_once": AT_ONCE,
            "publications": real.publications,
            "embedding": "a stand-in, not a model",
        },
        sample_size=real.turns,
        results={
            "mixed_turns": real.mixed,
            "mixed_rate_95_range": [round(end, 4) for end in wilson_range(real.mixed, real.turns)],
            "turns_with_a_publication_inside": real.overlapped,
            "control_without_the_pin": {
                "mixed_turns": control.mixed,
                "turns": control.turns,
                "turns_with_a_publication_inside": control.overlapped,
                "publications": control.publications,
            },
        },
    )
    print("PASSED" if passed else "FAILED")
    if "--no-save" not in sys.argv[1:]:
        print(f"Saved to {report.save()}")
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
