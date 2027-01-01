"""The operator command: handbook publish, samples load and keys create."""

from __future__ import annotations

import csv
import hashlib
import json
import shutil
from typing import TYPE_CHECKING, Any
from unittest.mock import patch

import psycopg
import pytest

from penstroke.ops import samples
from penstroke.ops.main import main
from proofs.fake_embedding import FakeEmbedder
from tests.handbooks import add_company, write

if TYPE_CHECKING:
    from pathlib import Path

    from proofs.throwaway import Database


@pytest.fixture
def installation(database: Database, monkeypatch: pytest.MonkeyPatch) -> Database:
    monkeypatch.setenv("PENSTROKE_OPERATOR_DATABASE_URL", database.url("operator"))
    monkeypatch.setenv("PENSTROKE_INGESTION_DATABASE_URL", database.url("ingestion"))
    monkeypatch.setattr("penstroke.ingestion.publish.LocalEmbedder", FakeEmbedder)
    return database


def _all(database: Database, query: str) -> list[tuple[Any, ...]]:
    with psycopg.connect(database.admin) as admin:
        return admin.execute(query).fetchall()


def test_a_handbook_is_published(
    installation: Database, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    add_company(installation, "clef")
    folder = write(tmp_path / "handbook", leave="Ten days.", pay="Monthly.")
    assert main(["handbook", "publish", "clef", str(folder), "--json"]) == 0
    result = json.loads(capsys.readouterr().out)
    assert (result["pages"], result["passages"]) == (2, 2)
    assert [
        str(row[0]) for row in _all(installation, "SELECT version_id FROM handbook_version")
    ] == [result["version_id"]]


def test_restricted_pages_are_named_and_the_old_version_stays(
    installation: Database, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    add_company(installation, "clef")
    folder = write(tmp_path / "handbook", leave="Ten days.")
    assert main(["handbook", "publish", "clef", str(folder)]) == 0
    (folder / "levels.md").write_text("---\naudience: managers\n---\nPay levels", encoding="utf-8")
    assert main(["handbook", "publish", "clef", str(folder)]) == 1
    assert "levels.md" in capsys.readouterr().err
    assert len(_all(installation, "SELECT 1 FROM handbook_version")) == 1


def test_a_missing_folder_or_company_is_named(
    installation: Database, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["handbook", "publish", "nobody", str(tmp_path)]) == 1
    assert "nobody" in capsys.readouterr().err
    add_company(installation, "clef")
    assert main(["handbook", "publish", "clef", str(tmp_path / "nothing")]) == 1
    assert "nothing" in capsys.readouterr().err


PAGE = b"# Vacation\n\nFifteen days.\n"


@pytest.fixture
def offline(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> list[str]:
    """Answer for GitHub with one invented page per sample, and note every address."""
    addresses: list[str] = []

    def answer(address: str) -> bytes:
        addresses.append(address)
        return PAGE

    copy = tmp_path / "samples"
    shutil.copytree(samples.FOLDER, copy, ignore=shutil.ignore_patterns("cache"))
    digest = hashlib.sha256(PAGE).hexdigest()
    for file in (copy / "checksums").iterdir():
        file.write_text(f"{digest}  Time Off/vacation.md\n", encoding="utf-8")
    monkeypatch.setattr(samples, "FOLDER", copy)
    monkeypatch.setattr(samples, "_get", answer)
    return addresses


def test_only_clef_is_loaded_by_default(
    installation: Database, offline: list[str], capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["samples", "load", "--json"]) == 0
    assert list(json.loads(capsys.readouterr().out)) == ["clef"]
    assert offline == [
        "https://raw.githubusercontent.com/clef/handbook/"
        "a9a576eb7362d76a5435de69b83bdb650bd86e90/Time%20Off/vacation.md"
    ]
    assert _all(installation, "SELECT slug FROM company") == [("clef",)]
    assert len(_all(installation, "SELECT 1 FROM employee")) >= 3
    assert _all(installation, "SELECT page_path, body FROM passage") == [
        ("Time Off/vacation.md", "Fifteen days.")
    ]
    assert _all(installation, "SELECT source_commit FROM handbook_version") == [
        ("a9a576eb7362d76a5435de69b83bdb650bd86e90",)
    ]


@pytest.mark.usefixtures("offline")
def test_all_loads_three_and_can_be_repeated(installation: Database) -> None:
    assert main(["samples", "load", "--all"]) == 0
    assert main(["samples", "load", "--all"]) == 0
    slugs = _all(installation, "SELECT slug FROM company ORDER BY slug")
    assert slugs == [("civicactions",), ("clef",), ("posthog",)]


@pytest.mark.usefixtures("offline")
def test_a_changed_page_is_refused_and_named(
    installation: Database, capsys: pytest.CaptureFixture[str]
) -> None:
    with patch.object(samples, "_get", return_value=PAGE + b"One more day."):
        assert main(["samples", "load"]) == 1
    assert "Time Off/vacation.md" in capsys.readouterr().err
    assert _all(installation, "SELECT 1 FROM company") == []


@pytest.mark.parametrize("name", list(samples.read_manifest()))
def test_every_sample_has_checksums_a_company_and_invented_people(name: str) -> None:
    sample = samples.read_manifest()[name]
    checksums = samples.read_checksums(sample)
    assert checksums
    assert all(len(digest) == 64 and ".." not in path for path, digest in checksums.items())
    assert (samples.FOLDER / "companies" / f"{name}.toml").is_file()
    with (samples.FOLDER / "employees" / f"{name}.csv").open(encoding="utf-8") as opened:
        people = list(csv.DictReader(opened))
    assert len(people) >= 3
    assert all(person["sign_in_id"].endswith(".example") for person in people)


def test_keys_are_created_once(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    folders = [str(tmp_path / "private"), str(tmp_path / "public")]
    for folder in ("private", "public"):
        (tmp_path / folder).mkdir()
    assert main(["keys", "create", *folders, "--json"]) == 0
    created = json.loads(capsys.readouterr().out)["key_id"]
    assert (tmp_path / "private" / f"{created}.pem").is_file()
    assert main(["keys", "create", *folders, "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["key_id"] is None
