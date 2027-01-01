"""Turns templates into replies. Every value is escaped, so text stays text."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Any

from jinja2 import Environment, FileSystemLoader, StrictUndefined
from starlette.responses import HTMLResponse, JSONResponse

if TYPE_CHECKING:
    from datetime import date

    from starlette.responses import Response
    from starlette.types import Scope


def _long_date(day: date) -> str:
    """Write a date so that nobody can mix up day and month."""
    return f"{day:%A}, {day.day} {day:%B %Y}"


_TEMPLATES = Environment(
    loader=FileSystemLoader(Path(__file__).parent / "templates"),
    autoescape=True,
    undefined=StrictUndefined,
    trim_blocks=True,
    lstrip_blocks=True,
)
_TEMPLATES.filters["long_date"] = _long_date

# "Not found" and "not yours" are one sentence, so that nobody learns what exists.
_REASONS = {
    400: ("not_valid", "This request is not valid."),
    401: ("signed_out", "Please sign in again."),
    403: ("not_allowed", "This is not allowed."),
    404: ("not_found", "There is nothing here."),
    405: ("not_valid", "This request is not valid."),
    409: ("not_open", "This can no longer be decided. Here is where it stands now."),
    413: ("too_large", "This is too large."),
    429: ("limit_reached", "You have reached today's limit for questions."),
    500: ("failed", "Something went wrong on our side."),
    503: ("not_set_up", "Your company is not set up here yet. Please tell whoever runs Penstroke."),
}


def show(template: str, *, status: int = 200, **values: Any) -> Response:  # noqa: ANN401
    """Return a page."""
    return HTMLResponse(_TEMPLATES.get_template(template).render(values), status)


def refuse(
    scope: Scope, status: int, *, reference: str | None = None, retry_after: int | None = None
) -> Response:
    """Return an error without details: a page for reading, and JSON for the script."""
    code, message = _REASONS[status]
    if scope["method"] in {"GET", "HEAD"}:
        return show("error.html", status=status, message=message, reference=reference)
    body = {"error": code, "message": message}
    if reference:
        body["reference"] = reference
    headers = {} if retry_after is None else {"Retry-After": str(retry_after)}
    return JSONResponse(body, status, headers)
