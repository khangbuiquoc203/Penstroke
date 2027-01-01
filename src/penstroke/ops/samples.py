"""Download the sample handbooks at a fixed commit, and refuse any page that differs."""

from __future__ import annotations

import hashlib
import json
import ssl
import tomllib
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import TYPE_CHECKING, Any
from urllib.parse import quote

import truststore

from penstroke.core.errors import RefusedError
from penstroke.ingestion.publish import publish
from penstroke.ops.company import add_company
from penstroke.ops.employees import import_employees

if TYPE_CHECKING:
    from collections.abc import Iterable

    from penstroke.core.database import Database

FOLDER = Path(__file__).parents[3] / "samples"

_PAGES = "https://raw.githubusercontent.com"
_LISTS = "https://api.github.com/repos"
_AT_ONCE = 8
_SECONDS = 30


@dataclass(frozen=True)
class Sample:
    """One public handbook at one commit."""

    name: str
    repository: str
    commit: str
    folder: str


def read_manifest() -> dict[str, Sample]:
    """Return the samples that this version knows, in order."""
    text = (FOLDER / "manifest.toml").read_text(encoding="utf-8")
    return {name: Sample(name, **entry) for name, entry in tomllib.loads(text).items()}


def read_checksums(sample: Sample) -> dict[str, str]:
    """Return the expected SHA-256 of every page."""
    lines = (FOLDER / "checksums" / f"{sample.name}.sha256").read_text(encoding="utf-8")
    pairs = (line.split("  ", 1) for line in lines.splitlines())
    return {path: digest for digest, path in pairs}


def download(sample: Sample, paths: Iterable[str]) -> dict[str, bytes]:
    """Fetch pages from GitHub. Nothing is checked yet."""

    def fetch(path: str) -> tuple[str, bytes]:
        place = "/".join(filter(None, [sample.repository, sample.commit, sample.folder, path]))
        return path, _get(f"{_PAGES}/{quote(place)}")

    with ThreadPoolExecutor(_AT_ONCE) as pool:
        return dict(pool.map(fetch, paths))


def list_pages(sample: Sample) -> list[str]:
    """Ask GitHub which pages a commit has. Only for writing new checksums."""
    tree = f"{sample.commit}:{sample.folder}" if sample.folder else sample.commit
    listing: dict[str, Any] = json.loads(
        _get(f"{_LISTS}/{sample.repository}/git/trees/{tree}?recursive=1")
    )
    if listing["truncated"]:
        problem = f"GitHub did not list every file of {sample.name}"
        raise RefusedError(problem)
    files = [entry["path"] for entry in listing["tree"] if entry["type"] == "blob"]
    return sorted(path for path in files if path.endswith((".md", ".mdx")))


def _get(address: str) -> bytes:
    # The system checks the certificate. Python's own check can pick an expired copy on Windows.
    context = truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    with urllib.request.urlopen(address, timeout=_SECONDS, context=context) as answer:  # noqa: S310 (only the two https addresses above)
        page: bytes = answer.read()
        return page


async def load(operator: Database, ingestion: Database, sample: Sample) -> dict[str, int]:
    """Publish a sample for its own company, with invented people. Repeating it is safe."""
    with TemporaryDirectory() as temporary:
        folder = Path(temporary) / sample.name
        save_verified(sample, folder)
        await add_company(operator, FOLDER / "companies" / f"{sample.name}.toml")
        people = await import_employees(
            operator, sample.name, FOLDER / "employees" / f"{sample.name}.csv"
        )
        result = await publish(ingestion, sample.name, folder, commit=sample.commit)
    return {"pages": result.pages, "passages": result.passages, "employees": people["employees"]}


def save_verified(sample: Sample, folder: Path) -> None:
    """Download a sample into a folder, or save nothing if one page is not as expected."""
    expected = read_checksums(sample)
    try:
        pages = download(sample, expected)
    except (urllib.error.URLError, TimeoutError) as error:
        problem = f"{sample.name} could not be downloaded: {error}"
        raise RefusedError(problem) from None
    different = [
        f"{sample.name}: {path} is not the page we expected"
        for path, page in pages.items()
        if hashlib.sha256(page).hexdigest() != expected[path]
    ]
    if different:
        raise RefusedError(*different)
    for path, page in pages.items():
        file = folder / path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(page)
