"""Logs that cannot hold private text.

Only the fields listed here are written, and only as numbers, IDs or short codes. Messages from
libraries are replaced by the library's name, because they can repeat what a person wrote.
"""

from __future__ import annotations

import json
import logging
import re
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal
from uuid import UUID

if TYPE_CHECKING:
    from types import TracebackType

FIELDS = frozenset(
    {
        *("company_id", "person_no", "turn_id", "proposal_id", "version_id"),
        *("outcome", "reason", "kind", "status", "model"),
        *("seconds", "attempt", "count", "input_tokens", "output_tokens"),
        "reference",  # also shown to the person, who can then name it to an operator
    }
)
_CODE = re.compile(r"[a-z][a-z0-9_.]{0,39}")
_logger = logging.getLogger("penstroke")


def configure() -> None:
    """Send all logs to stderr as one JSON object per line. Every part calls this first."""
    handler = _Stderr()
    handler.setFormatter(_SafeFormatter())
    logging.basicConfig(level=logging.WARNING, handlers=[handler], force=True)
    _logger.setLevel(logging.INFO)
    sys.excepthook = _log_crash


def log(
    event: str,
    *,
    level: Literal["info", "warning", "error"] = "info",
    error: BaseException | None = None,
    **fields: object,
) -> None:
    """Write one event. A value that could be text is withheld, and an unknown field is dropped."""
    entry: dict[str, object] = {"event": _safe(event)}
    entry |= {name: _safe(value) for name, value in fields.items() if name in FIELDS}
    if dropped := sorted(fields.keys() - FIELDS):
        entry["dropped_fields"] = dropped
    if error is not None:
        while isinstance(error, BaseExceptionGroup):  # its own name says nothing about the cause
            error = error.exceptions[0]
        entry |= {"error_type": type(error).__name__, "error_at": _place(error.__traceback__)}
    _logger.log(logging.getLevelNamesMapping()[level.upper()], "", extra={"entry": entry})


def _safe(value: object) -> object:
    if value is None or isinstance(value, bool | int | float):
        return value
    if isinstance(value, UUID):
        return str(value)
    if isinstance(value, str) and _CODE.fullmatch(value):
        return value
    return "withheld"


def _place(traceback: TracebackType | None) -> str | None:
    """Return the file and line where an error started."""
    if traceback is None:
        return None
    while traceback.tb_next:
        traceback = traceback.tb_next
    return f"{Path(traceback.tb_frame.f_code.co_filename).name}:{traceback.tb_lineno}"


def _log_crash(_: type[BaseException], error: BaseException, __: TracebackType | None) -> None:
    log("crashed", level="error", error=error)


class _SafeFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        entry: dict[str, Any] = getattr(record, "entry", {"logger": record.name})
        time = datetime.fromtimestamp(record.created, UTC).isoformat(timespec="milliseconds")
        return json.dumps({"time": time, "level": record.levelname.lower(), **entry})


class _Stderr(logging.Handler):
    def emit(self, record: logging.LogRecord) -> None:
        sys.stderr.write(self.format(record) + "\n")
