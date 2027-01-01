"""The front door's pages and requests."""

from __future__ import annotations

from dataclasses import dataclass
from functools import partial
from pathlib import Path
from typing import TYPE_CHECKING

from pydantic import BaseModel, ValidationError
from starlette.exceptions import HTTPException
from starlette.middleware.gzip import GZipMiddleware
from starlette.responses import (
    JSONResponse,
    PlainTextResponse,
    RedirectResponse,
    Response,
    StreamingResponse,
)
from starlette.routing import Mount, Route, Router
from starlette.staticfiles import StaticFiles

from penstroke.front_door.card import read_cards
from penstroke.front_door.conversations import read_frame
from penstroke.front_door.decisions import NewDecision, NoProposalError, NotOpenError, decide
from penstroke.front_door.limits import LimitReachedError, NoCompanyError
from penstroke.front_door.messages import NewMessage, NotYoursError, send
from penstroke.front_door.pages import refuse, show
from penstroke.front_door.results import is_finished, read_conversation, read_turn
from penstroke.front_door.security import (
    CALLBACK,
    HEALTH,
    SIGN_IN,
    Guard,
    company_of,
    read_cookie,
    session_of,
)
from penstroke.front_door.session import COOKIE, LIFETIME
from penstroke.front_door.sign_in import (
    ATTEMPT_COOKIE,
    ATTEMPT_LIFETIME,
    SignInError,
    WrongCompanyError,
)

if TYPE_CHECKING:
    from datetime import timedelta
    from uuid import UUID

    from starlette.requests import Request
    from starlette.types import ASGIApp, Receive, Scope, Send

    from penstroke.core.addresses import Addresses
    from penstroke.core.credential import CredentialIssuer
    from penstroke.core.database import Database
    from penstroke.front_door.card import Card
    from penstroke.front_door.events import Progress
    from penstroke.front_door.results import Turn
    from penstroke.front_door.session import Session, Sessions
    from penstroke.front_door.sign_in import SignIn

_LOOK = Path(__file__).parents[1] / "look"
_LARGEST_REQUEST = 32_000  # bytes. The longest question is 4,000 characters


@dataclass(frozen=True)
class FrontDoor:
    """What the pages need."""

    database: Database
    addresses: Addresses
    sessions: Sessions
    sign_in: SignIn
    issuer: CredentialIssuer
    progress: Progress


def create_app(parts: FrontDoor) -> ASGIApp:
    """Return the web application, with the guard around all of it."""
    pages = _Pages(parts)
    routes = Router(
        [
            Route(HEALTH, _health),
            Route(SIGN_IN, pages.begin_sign_in),
            Route(CALLBACK, pages.complete_sign_in),
            Route("/sign-out", pages.sign_out, methods=["POST"]),
            Route("/", pages.home),
            Route("/conversations/{conversation_id:uuid}", pages.conversation),
            Route("/messages", pages.send_message, methods=["POST"]),
            Route("/turns/{turn_id:uuid}", pages.turn),
            Route("/turns/{turn_id:uuid}/events", pages.events),
            Route("/turns/{turn_id:uuid}/citations/{label}", pages.citation),
            Route("/proposals/{proposal_id:uuid}", pages.proposal),
            Route("/proposals/{proposal_id:uuid}/decision", pages.decide, methods=["POST"]),
            # Only these files are compressed. A page also holds secrets, and its compressed size
            # would say something about them (the BREACH attack).
            Mount("/static", GZipMiddleware(_Files(directory=_LOOK))),
        ],
        default=_nothing_here,
        redirect_slashes=False,
    )
    return Guard(routes, parts.addresses, parts.sessions)


async def _health(_: Request) -> Response:
    return PlainTextResponse("ok")


async def _read[Body: BaseModel](request: Request, form: type[Body]) -> Body | Response:
    """Return what the browser sent, or the refusal to answer with."""
    body = b""
    async for part in request.stream():
        body += part
        if len(body) > _LARGEST_REQUEST:
            return refuse(request.scope, 413)
    try:
        return form.model_validate_json(body)
    except ValidationError:
        return refuse(request.scope, 400)


async def _nothing_here(scope: Scope, receive: Receive, send: Send) -> None:
    await refuse(scope, 404)(scope, receive, send)


class _Files(StaticFiles):
    async def get_response(self, path: str, scope: Scope) -> Response:
        try:
            return await super().get_response(path, scope)
        except HTTPException:  # a folder, or nothing of this name
            return refuse(scope, 404)


class _Pages:
    def __init__(self, parts: FrontDoor) -> None:
        self._parts = parts

    async def begin_sign_in(self, request: Request) -> Response:
        location, attempt = self._parts.sign_in.begin(self._callback(request))
        reply = RedirectResponse(location, 303)
        _set_cookie(reply, ATTEMPT_COOKIE, attempt, ATTEMPT_LIFETIME)
        return reply

    async def complete_sign_in(self, request: Request) -> Response:
        try:
            person = await self._parts.sign_in.complete(
                company_of(request),
                self._callback(request),
                request.query_params,
                read_cookie(request.headers, ATTEMPT_COOKIE),
            )
        except WrongCompanyError:
            return refuse(request.scope, 403)
        except SignInError:
            return refuse(request.scope, 400)
        reply = RedirectResponse("/", 303)
        _set_cookie(reply, COOKIE, self._parts.sessions.issue(person), LIFETIME)
        _delete_cookie(reply, ATTEMPT_COOKIE)
        return reply

    async def sign_out(self, _: Request) -> Response:
        reply = Response(status_code=204)
        _delete_cookie(reply, COOKIE)
        return reply

    async def home(self, request: Request) -> Response:
        who = session_of(request)
        return show("home.html", who=who, frame=await read_frame(self._parts.database, who))

    async def conversation(self, request: Request) -> Response:
        who, conversation_id = session_of(request), request.path_params["conversation_id"]
        turns = await read_conversation(self._parts.database, who, conversation_id)
        if not turns:
            return refuse(request.scope, 404)
        return show(
            "conversation.html",
            who=who,
            frame=await read_frame(self._parts.database, who, conversation_id),
            conversation_id=conversation_id,
            turns=turns,
            cards=await self._cards_of(who, *turns),
        )

    async def send_message(self, request: Request) -> Response:
        message = await _read(request, NewMessage)
        if isinstance(message, Response):
            return message
        try:
            sent = await send(
                self._parts.database, session_of(request), message, self._parts.issuer
            )
        except LimitReachedError as limit:
            return refuse(request.scope, 429, retry_after=limit.seconds)
        except NotYoursError:
            return refuse(request.scope, 404)
        except NoCompanyError:
            return refuse(request.scope, 503)
        return JSONResponse(
            {"turn_id": str(sent.turn_id), "conversation_id": str(sent.conversation_id)}, 202
        )

    async def turn(self, request: Request) -> Response:
        who = session_of(request)
        turn = await read_turn(self._parts.database, who, request.path_params["turn_id"])
        if turn is None:
            return refuse(request.scope, 404)
        status = 202 if turn.kind is None else 200
        return show("result.html", status=status, turn=turn, cards=await self._cards_of(who, turn))

    async def proposal(self, request: Request) -> Response:
        proposal_id = request.path_params["proposal_id"]
        cards = await read_cards(self._parts.database, session_of(request), [proposal_id])
        if proposal_id not in cards:
            return refuse(request.scope, 404)
        return show("card.html", card=cards[proposal_id])

    async def decide(self, request: Request) -> Response:
        decision = await _read(request, NewDecision)
        if isinstance(decision, Response):
            return decision
        try:
            await decide(
                self._parts.database,
                session_of(request),
                request.path_params["proposal_id"],
                decision,
            )
        except NoProposalError:
            return refuse(request.scope, 404)
        except NotOpenError:
            return refuse(request.scope, 409)
        return Response(status_code=202)

    async def _cards_of(self, who: Session, *turns: Turn) -> dict[UUID, Card]:
        wanted = [turn.content.proposal_id for turn in turns if turn.content.proposal_id]
        return await read_cards(self._parts.database, who, wanted) if wanted else {}

    async def events(self, request: Request) -> Response:
        who, turn_id = session_of(request), request.path_params["turn_id"]
        if await read_turn(self._parts.database, who, turn_id) is None:
            return refuse(request.scope, 404)
        look = partial(is_finished, self._parts.database, who, turn_id)
        return StreamingResponse(
            self._parts.progress.events(turn_id, look), media_type="text/event-stream"
        )

    async def citation(self, request: Request) -> Response:
        who = session_of(request)
        turn = await read_turn(self._parts.database, who, request.path_params["turn_id"])
        if turn is None:
            return refuse(request.scope, 404)
        label = request.path_params["label"]
        passage = next((each for each in turn.content.passages if each.label == label), None)
        if passage is None:
            return refuse(request.scope, 404)
        frame = await read_frame(self._parts.database, who, turn.conversation_id)
        return show("citation.html", who=who, frame=frame, turn=turn, passage=passage)

    def _callback(self, request: Request) -> str:
        return f"{self._parts.addresses.of(company_of(request))}{CALLBACK}"


def _set_cookie(reply: Response, name: str, value: str, lifetime: timedelta) -> None:
    reply.set_cookie(
        name, value, max_age=int(lifetime.total_seconds()), secure=True, httponly=True,
        samesite="lax",
    )  # fmt: skip


def _delete_cookie(reply: Response, name: str) -> None:
    reply.delete_cookie(name, secure=True, httponly=True, samesite="lax")
