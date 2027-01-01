"""Questions with known answers, for measuring search and answers. A person checks each one."""

from __future__ import annotations

import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from collections.abc import Mapping

FOLDER = Path(__file__).parent
_REQUIRED = {"id", "ask", "answer", "checked_by"}
_OPTIONAL = {"source", "sources_disagree"}


@dataclass(frozen=True)
class Source:
    """A page that holds the answer, and the words on it that say so."""

    page: str
    quote: str


@dataclass(frozen=True)
class Question:
    """One question to one company's handbook.

    No sources means that the handbook has no answer, and "not found" is the right one. With several
    sources, each is enough alone, unless they disagree: then the answer must name them all.
    """

    company: str
    id: str
    ask: str
    answer: str
    checked_by: str
    sources: tuple[Source, ...]
    sources_disagree: bool

    @property
    def is_checked(self) -> bool:
        """Whether a person has confirmed the question and its answer."""
        return bool(self.checked_by.strip())


def load(folder: Path = FOLDER) -> list[Question]:
    """Read every question, or say which one is incomplete."""
    return [
        _read(file.stem, entry)
        for file in sorted(folder.glob("*.toml"))
        for entry in tomllib.loads(file.read_text(encoding="utf-8"))["question"]
    ]


def missing_quotes(question: Question, pages: Mapping[str, str]) -> list[str]:
    """Return the sources whose quote is not on the page. Line breaks do not matter."""
    return [
        source.page
        for source in question.sources
        if _one_line(source.quote) not in _one_line(pages[source.page])
    ]


def _read(company: str, entry: dict[str, Any]) -> Question:
    sources = tuple(Source(**source) for source in entry.get("source", ()))
    question = Question(
        company=company,
        id=entry.get("id", "?"),
        ask=entry.get("ask", ""),
        answer=entry.get("answer", ""),
        checked_by=entry.get("checked_by", ""),
        sources=sources,
        sources_disagree=entry.get("sources_disagree", False),
    )
    texts = [question.ask, question.answer, *(source.quote for source in sources)]
    if (
        not entry.keys() >= _REQUIRED
        or not entry.keys() <= _REQUIRED | _OPTIONAL
        or not all(text.strip() for text in texts)
        or (question.sources_disagree and len(sources) < 2)  # noqa: PLR2004
    ):
        msg = f"{company}.toml: question {question.id} is incomplete or has an unknown field"
        raise ValueError(msg)
    return question


def _one_line(text: str) -> str:
    return " ".join(text.split())
