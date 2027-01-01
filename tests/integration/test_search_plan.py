"""PostgreSQL must read the question once, not once for every passage.

After some searches on one connection, PostgreSQL keeps one plan for all questions. A value that is
then converted for every passage makes a search in a large handbook several times slower.
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

import psycopg

from penstroke.tools_server import search

if TYPE_CHECKING:
    from proofs.throwaway import Database


def _plan(database: Database, query: str) -> list[str]:
    names = list(dict.fromkeys(re.findall(r"%\((\w+)\)s", query)))
    numbered = re.sub(r"%\((\w+)\)s", lambda found: f"${names.index(found[1]) + 1}", query)
    with psycopg.connect(database.account("tools_server")) as connection:
        rows = connection.execute(f"EXPLAIN (GENERIC_PLAN, VERBOSE) {numbered}".encode())
        return [row[0].strip() for row in rows]


def test_the_question_is_read_once(database: Database) -> None:
    plan = _plan(database, search._SEARCH)  # noqa: SLF001

    by_meaning = [line for line in plan if "<=>" in line]
    assert by_meaning
    assert [line for line in by_meaning if "::halfvec" in line] == []
