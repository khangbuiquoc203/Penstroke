"""Read a folder of Markdown pages. One page that cannot be read stops everything."""

from __future__ import annotations

import re
import tomllib
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

import yaml

from penstroke.core.errors import RefusedError
from penstroke.ingestion.restricted import is_restricted

if TYPE_CHECKING:
    from pathlib import Path

ENDINGS = {".md", ".mdx", ".markdown"}
LARGEST_PAGE = 1_000_000  # bytes

# A header is YAML between lines of three dashes, or TOML between lines of three pluses.
_HEADER_START = re.compile(r"\s*(?P<mark>---|\+\+\+)[ \t]*\n")
_HEADER_END = {
    "---": re.compile(r"^(---|\.\.\.)[ \t]*$", re.MULTILINE),
    "+++": re.compile(r"^\+\+\+[ \t]*$", re.MULTILINE),
}
_FIELD = re.compile(r"[\w-]+[ \t]*[:=]")


@dataclass(frozen=True)
class Page:
    """One page: where it is, what its header says, and its text without the header."""

    path: str
    header: dict[str, Any]
    text: str


class _UnreadableError(Exception):
    """The page has a problem that a person must fix."""


def read_pages(folder: Path) -> list[Page]:
    """Return every page, or refuse the folder and name every page with a problem."""
    if not folder.is_dir():
        problem = f"{folder} is not a folder"
        raise RefusedError(problem)
    pages, problems = [], []
    for path, file in _find_files(folder):
        try:
            page = _read_page(path, file)
        except _UnreadableError as error:
            problems.append(f"{path}: {error}")
            continue
        if is_restricted(page.header):
            problems.append(f"{path}: only some people may read this page")
        pages.append(page)
    if problems:
        raise RefusedError(*problems)
    if not pages:
        problem = f"{folder} has no pages. Pages end in {', '.join(sorted(ENDINGS))}"
        raise RefusedError(problem)
    return pages


def _find_files(folder: Path) -> list[tuple[str, Path]]:
    """Return the pages in a fixed order, without hidden files and folders."""
    found = []
    for file in folder.rglob("*"):
        path = file.relative_to(folder)
        if file.suffix.lower() in ENDINGS and not any(part.startswith(".") for part in path.parts):
            found.append((path.as_posix(), file))
    return sorted(found)


def _read_page(path: str, file: Path) -> Page:
    if file.is_symlink() or not file.is_file():
        raise _UnreadableError("is a link or not a file, so it could show something else")  # noqa: EM101, TRY003
    if file.stat().st_size > LARGEST_PAGE:
        raise _UnreadableError("is larger than 1 MB")  # noqa: EM101, TRY003
    try:
        text = file.read_text(encoding="utf-8-sig")  # also turns Windows line ends into \\n
    except UnicodeDecodeError:
        raise _UnreadableError("is not UTF-8 text") from None  # noqa: EM101, TRY003
    if "\0" in text:
        raise _UnreadableError("holds characters that are not text")  # noqa: EM101, TRY003
    header, text = _split_header(text)
    return Page(path, header, text)


def _split_header(text: str) -> tuple[dict[str, Any], str]:
    start = _HEADER_START.match(text)
    if not start:
        return {}, text
    rest = text[start.end() :]
    if not _FIELD.match(rest) and not _looks_like_header(start["mark"], rest):
        return {}, text  # three dashes can also be a line across the page
    end = _HEADER_END[start["mark"]].search(rest)
    if not end:
        raise _UnreadableError("the header has no end")  # noqa: EM101, TRY003
    return _parse_header(start["mark"], rest[: end.start()]), rest[end.end() :]


def _looks_like_header(mark: str, rest: str) -> bool:
    """Say whether text that does not start with a field still sits between two marks."""
    first_line = rest.partition("\n")[0].strip()
    return bool(first_line) and bool(_HEADER_END[mark].search(rest))


def _parse_header(mark: str, header: str) -> dict[str, Any]:
    try:
        fields = tomllib.loads(header) if mark == "+++" else yaml.load(header, _StrictLoader)  # noqa: S506 (it is a SafeLoader)
    except tomllib.TOMLDecodeError, yaml.YAMLError, ValueError:
        raise _UnreadableError("the header cannot be read") from None  # noqa: EM101, TRY003
    if fields is None:
        return {}
    if not isinstance(fields, dict):
        raise _UnreadableError("the header is not a list of fields")  # noqa: EM101, TRY003
    return {str(name): value for name, value in fields.items()}


class _StrictLoader(yaml.SafeLoader):
    """Refuses a field that appears twice: which one counts would be a guess."""

    def construct_mapping(self, node: yaml.MappingNode, deep: bool = False) -> dict[Any, Any]:  # noqa: FBT001, FBT002 (the library's signature)
        names = [key.value for key, _ in node.value]
        if len(set(map(str, names))) != len(names):
            raise yaml.YAMLError
        fields: dict[Any, Any] = super().construct_mapping(node, deep=deep)
        return fields
