"""Without the check for restricted pages, they would be published. The tests must notice."""

from __future__ import annotations

from typing import TYPE_CHECKING

import psycopg
import pytest

from penstroke.core.database import run
from penstroke.core.errors import RefusedError
from tests.handbooks import add_company, publish_folder, write

if TYPE_CHECKING:
    from pathlib import Path

    from proofs.throwaway import Database

pytestmark = pytest.mark.control


def test_without_the_check_a_restricted_page_is_published(
    database: Database, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    add_company(database, "clef")
    folder = write(tmp_path / "handbook", leave="Ten days.")
    (folder / "levels.md").write_text("---\naudience: managers\n---\nPay levels", encoding="utf-8")
    with pytest.raises(RefusedError, match=r"levels\.md"):
        run(publish_folder(database, "clef", folder))

    monkeypatch.setattr("penstroke.ingestion.read.is_restricted", lambda _: False)
    run(publish_folder(database, "clef", folder))
    with psycopg.connect(database.admin) as admin:
        found = admin.execute("SELECT body FROM passage WHERE page_path = 'levels.md'").fetchall()
    assert found == [("Pay levels",)]
