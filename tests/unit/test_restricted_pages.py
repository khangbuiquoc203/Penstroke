"""A page that only some people may read must stop the whole handbook."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from penstroke.core.errors import RefusedError
from penstroke.ingestion.read import read_pages
from penstroke.ingestion.restricted import is_restricted

if TYPE_CHECKING:
    from pathlib import Path

OPEN = ["public", "Public", " company ", "company-wide", "everyone"]
CLOSED: list[object] = [
    "managers",
    "hr-only",
    "internal",
    "public, managers",
    "",
    None,
    True,
    1,
    ["public"],
    {},
]


@pytest.mark.parametrize("name", ["visibility", "access", "audience", "Visibility", "ACCESS"])
def test_only_known_open_values_are_open(name: str) -> None:
    assert not any(is_restricted({name: value}) for value in OPEN)
    assert all(is_restricted({name: value}) for value in CLOSED)


@pytest.mark.parametrize(
    ("value", "restricted"),
    [(False, False), (True, True), ("false", True), ("no", True), (None, True), (0, True)],
)
def test_private_must_be_plainly_false(value: object, *, restricted: bool) -> None:
    assert is_restricted({"private": value}) is restricted


def test_other_headers_do_not_matter() -> None:
    assert not is_restricted({"title": "Private offices", "tags": ["access"]})
    assert not is_restricted({})


def test_one_closed_header_is_enough() -> None:
    assert is_restricted({"visibility": "public", "audience": "managers"})


def _write(folder: Path, name: str, text: str) -> None:
    file = folder / name
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_bytes(text.encode())


@pytest.mark.parametrize(
    "header",
    [
        "---\nvisibility: managers\n---\n",
        "\ufeff---\r\nvisibility: managers\r\n---\r\n",
        "---\nvisibility: managers\n...\n",
        '+++\nvisibility = "managers"\n+++\n',
        "\n\n---\nvisibility: managers\n---\n",
        "--- \nvisibility: managers\n---\n",
    ],
    ids=["yaml", "windows", "dots", "toml", "blank lines first", "space after the dashes"],
)
def test_every_restricted_page_is_named(tmp_path: Path, header: str) -> None:
    _write(tmp_path, "open.md", "# Open\n\nText.")
    _write(tmp_path, "pay/levels.md", f"{header}\n# Pay\n\nText.")
    _write(tmp_path, "pay/bonus.mdx", f"{header}\n# Bonus\n\nText.")
    with pytest.raises(RefusedError) as error:
        read_pages(tmp_path)
    assert str(error.value).splitlines() == [
        "pay/bonus.mdx: only some people may read this page",
        "pay/levels.md: only some people may read this page",
    ]


@pytest.mark.parametrize(
    ("content", "problem"),
    [
        (b"\xff\xfe# Page", "not UTF-8"),
        (b"---\ntitle: [\n---\nText", "header"),
        (b"---\njust words\n---\nText", "header"),
        (b"---\ntitle: a\ntitle: b\n---\nText", "header"),
        (b"---\nvisibility: managers\nText without an end", "header"),
        (b"+++\ntitle = \n+++\nText", "header"),
        (b"# Page\x00", "characters"),
    ],
    ids=["encoding", "broken", "not a list of fields", "twice", "no end", "toml", "zero byte"],
)
def test_a_page_that_cannot_be_read_is_named(tmp_path: Path, content: bytes, problem: str) -> None:
    _write(tmp_path, "good.md", "# Good\n\nText.")
    (tmp_path / "bad.md").write_bytes(content)
    with pytest.raises(RefusedError) as error:
        read_pages(tmp_path)
    (line,) = str(error.value).splitlines()
    assert line.startswith("bad.md: ")
    assert problem in line


def test_a_line_across_the_page_is_not_a_header(tmp_path: Path) -> None:
    _write(tmp_path, "page.md", "---\n\n# Page\n\nText.")
    (page,) = read_pages(tmp_path)
    assert page.header == {}


def test_a_folder_without_pages_is_refused(tmp_path: Path) -> None:
    _write(tmp_path, "notes.txt", "x")
    _write(tmp_path, ".github/hidden.md", "# Hidden")
    with pytest.raises(RefusedError, match="no pages"):
        read_pages(tmp_path)


def test_a_missing_folder_is_refused(tmp_path: Path) -> None:
    with pytest.raises(RefusedError, match="not a folder"):
        read_pages(tmp_path / "nothing")
