"""Cut pages into passages that keep their title and heading.

Passages are plain text: what a reader of the page would see, and nothing that is hidden.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from html.parser import HTMLParser
from pathlib import PurePosixPath
from typing import TYPE_CHECKING

from markdown_it import MarkdownIt

if TYPE_CHECKING:
    from collections.abc import Iterator

    from markdown_it.token import Token

    from penstroke.ingestion.read import Page

MAX_WORDS = 220  # about 300 tokens. The smaller embedding model reads 512 at most

_MARKDOWN = MarkdownIt("commonmark").enable("table")
_IMPORT = re.compile(r"^(import|export)\s.*$", re.MULTILINE)  # code in .mdx pages
_NOT_SEEN = {"script", "style", "template", "head"}
_ENDS_LINE = {"tr", "p", "div", "li", "br", "table", "ul", "ol", "h1", "h2", "h3", "h4", "h5", "h6"}
_CELL = " | "


@dataclass(frozen=True)
class Passage:
    """A piece of one page, small enough to search and to cite."""

    page_path: str
    page_title: str
    heading: str  # the headings above it, such as "Sick leave > Doctors"
    position: int
    body: str

    @property
    def search_text(self) -> str:
        """The text to embed. The title and heading often hold the words that people ask with."""
        return f"{self.page_title}\n{self.heading}\n{self.body}"


def split(page: Page) -> list[Passage]:
    """Return the passages of a page in reading order."""
    text = _IMPORT.sub("", page.text) if page.path.endswith(".mdx") else page.text
    title = _clean(str(page.header.get("title") or "")).strip()
    headings: list[tuple[int, str]] = []
    sections: list[tuple[str, list[str]]] = []
    for level, line in _read_lines(text):
        if not level:
            heading = " > ".join(name for _, name in headings)
            if not sections or sections[-1][0] != heading:
                sections.append((heading, []))
            sections[-1][1].append(line)
        elif level == 1 and not title:
            title = line
        elif not (level == 1 and line == title):
            headings = [(above, name) for above, name in headings if above < level]
            headings.append((level, line))
            sections.append((" > ".join(name for _, name in headings), []))
    title = title or PurePosixPath(page.path).stem
    bodies = [(heading, body) for heading, lines in sections for body in _pack(lines)]
    return [
        Passage(page.path, title, heading, position, body)
        for position, (heading, body) in enumerate(bodies)
    ]


def _pack(lines: list[str]) -> Iterator[str]:
    """Join lines into bodies of at most MAX_WORDS words. Only a longer line is cut inside."""
    body: list[str] = []
    size = 0
    for line in lines:
        words = line.split()
        pieces = [line]
        if len(words) > MAX_WORDS:
            starts = range(0, len(words), MAX_WORDS)
            pieces = [" ".join(words[start : start + MAX_WORDS]) for start in starts]
        for piece in pieces:
            count = len(piece.split())
            if size + count > MAX_WORDS:
                yield "\n".join(body)
                body, size = [], 0
            body.append(piece)
            size += count
    if body:
        yield "\n".join(body)


def _read_lines(text: str) -> Iterator[tuple[int, str]]:
    """Return each line of visible text, with its level if it is a heading and 0 otherwise."""
    level = 0
    in_item = False
    cells: list[str] | None = None
    for token in _MARKDOWN.parse(text):
        if token.type == "heading_open":
            level = int(token.tag[1])
        elif token.type == "heading_close":
            level = 0
        elif token.type == "list_item_open":
            in_item = True
        elif token.type == "tr_open":
            cells = []
        elif token.type == "tr_close" and cells is not None:
            yield 0, _CELL.join(cells)
            cells = None
        elif token.type == "inline" and cells is not None:
            cells.append(" ".join(_read_inline(token).split()))
        elif token.type in {"inline", "html_block", "fence", "code_block"}:
            for line in _read_block(token):
                yield level, f"- {line}" if in_item and not level else line
                in_item = False


def _read_block(token: Token) -> list[str]:
    if token.type == "html_block":
        text = _read_html(token.content)
    elif token.type == "inline":
        text = _read_inline(token)
    else:
        text = token.content
    return [line.strip() for line in _clean(text).splitlines() if line.strip()]


def _read_inline(token: Token) -> str:
    parts = []
    for child in token.children or []:
        if child.type in {"text", "code_inline"}:
            parts.append(child.content)
        elif child.type == "image":
            parts.append(child.content)  # the description, for people who cannot see it
        elif child.type in {"softbreak", "hardbreak"}:
            parts.append("\n" if child.type == "hardbreak" else " ")
        elif child.type == "html_inline" and re.match(r"</?(br|td|tr|p|li)\b", child.content):
            parts.append("\n")
    return _clean("".join(parts))


def _clean(text: str) -> str:
    """Remove characters that nobody can see. Line ends and tabs stay."""
    return "".join(char for char in text if char in "\n\t" or unicodedata.category(char)[0] != "C")


def _read_html(source: str) -> str:
    reader = _HtmlText()
    reader.feed(source)
    reader.close()
    lines = (" ".join(line.split()) for line in "".join(reader.parts).splitlines())
    return "\n".join(line.strip(" |") for line in lines)


class _HtmlText(HTMLParser):
    """Keeps the text of HTML, with one line per table row. Comments are ignored by default."""

    def __init__(self) -> None:
        super().__init__()
        self.parts: list[str] = []
        self._hidden = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        del attrs
        if tag in _NOT_SEEN:
            self._hidden += 1
        elif tag in _ENDS_LINE:
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in _NOT_SEEN:
            self._hidden = max(0, self._hidden - 1)
        elif tag in {"td", "th"}:
            self.parts.append(_CELL)
        elif tag in _ENDS_LINE:
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        if not self._hidden:
            self.parts.append(data.replace("\n", " "))
