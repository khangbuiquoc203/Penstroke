"""A handbook version is complete or absent, and never disturbs the one in use."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any
from unittest.mock import patch

import psycopg
import pytest

from penstroke.core.database import run
from penstroke.core.errors import RefusedError
from tests.handbooks import add_company, publish_folder, write

if TYPE_CHECKING:
    from pathlib import Path

    from proofs.throwaway import Database


def _all(database: Database, query: str) -> list[tuple[Any, ...]]:
    with psycopg.connect(database.admin) as admin:
        return admin.execute(query).fetchall()


CURRENT = (
    "SELECT body FROM passage JOIN (SELECT version_id FROM handbook_version"
    " ORDER BY published_at DESC LIMIT 1) v USING (version_id) ORDER BY page_path"
)


@pytest.fixture
def first(database: Database, tmp_path: Path) -> Database:
    add_company(database, "clef")
    folder = write(tmp_path / "one", leave="Old: 10 days.", pay="Old: monthly.")
    result = run(publish_folder(database, "clef", folder))
    assert (result.pages, result.passages) == (2, 2)
    return database


def test_a_new_version_replaces_all_pages_at_once(first: Database, tmp_path: Path) -> None:
    run(publish_folder(first, "clef", write(tmp_path / "two", leave="New: 20 days.")))
    assert _all(first, CURRENT) == [("New: 20 days.",)]


def test_the_replaced_version_stays_for_turns_in_progress(first: Database, tmp_path: Path) -> None:
    run(publish_folder(first, "clef", write(tmp_path / "two", leave="New: 20 days.")))
    assert len(_all(first, "SELECT 1 FROM handbook_version")) == 2
    assert len(_all(first, "SELECT 1 FROM passage WHERE body LIKE 'Old%'")) == 2


@pytest.mark.parametrize(
    "bad",
    ["---\naudience: managers\n---\nText", "---\ntitle: [\n---\nText"],
    ids=["closed", "broken"],
)
def test_one_bad_page_keeps_the_old_version(first: Database, tmp_path: Path, bad: str) -> None:
    folder = write(tmp_path / "two", leave="New: 20 days.")
    (folder / "bad.md").write_text(bad, encoding="utf-8")
    with pytest.raises(RefusedError, match=r"bad\.md"):
        run(publish_folder(first, "clef", folder))
    assert _all(first, CURRENT) == [("Old: 10 days.",), ("Old: monthly.",)]
    assert len(_all(first, "SELECT 1 FROM handbook_version")) == 1


def test_a_crash_while_saving_leaves_nothing(first: Database, tmp_path: Path) -> None:
    folder = write(tmp_path / "two", **{f"page{n}": f"New {n}." for n in range(5)})

    def fail_late(numbers: list[float]) -> str:
        fail_late.calls += 1  # type: ignore[attr-defined]
        if fail_late.calls == 4:  # type: ignore[attr-defined]
            raise RuntimeError
        return str(numbers)

    fail_late.calls = 0  # type: ignore[attr-defined]
    with (
        patch("penstroke.ingestion.publish.as_vector", fail_late),
        pytest.raises(RuntimeError),
    ):
        run(publish_folder(first, "clef", folder))
    assert len(_all(first, "SELECT 1 FROM handbook_version")) == 1
    assert len(_all(first, "SELECT 1 FROM passage")) == 2


def test_an_unknown_company_is_refused(first: Database, tmp_path: Path) -> None:
    with pytest.raises(RefusedError, match="nobody"):
        run(publish_folder(first, "nobody", write(tmp_path / "two", leave="x")))


def test_pages_without_any_text_are_refused(first: Database, tmp_path: Path) -> None:
    with pytest.raises(RefusedError, match="no text"):
        run(publish_folder(first, "clef", write(tmp_path / "two", empty="")))


def test_the_same_pages_get_the_same_name_for_their_source(first: Database, tmp_path: Path) -> None:
    folder = write(tmp_path / "again", leave="Old: 10 days.", pay="Old: monthly.")
    run(publish_folder(first, "clef", folder))
    assert len(_all(first, "SELECT DISTINCT source_commit FROM handbook_version")) == 1
