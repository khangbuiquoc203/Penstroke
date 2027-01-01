"""The steps of one turn, from a question to a checked result. LangGraph orders them.

Nothing is saved on the way: after a crash the turn starts again. LangGraph is used in this file
only, so that plain code could replace it.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field, replace
from datetime import date
from time import monotonic
from typing import TYPE_CHECKING, Any, TypedDict

from langgraph.graph import END, START, StateGraph
from langsmith.run_helpers import tracing_context

from penstroke.agent_worker.checks import as_code, find_problem, find_problem_in_request
from penstroke.agent_worker.sentences import ASK_FOR_ALL, ask_for_missing, explain
from penstroke.agent_worker.store import Ending
from penstroke.agent_worker.tools_client import WantedLeave
from penstroke.core.logging import log
from penstroke.model_gateway.gateway import Reply  # noqa: TC001 (LangGraph reads the state's types)
from penstroke.model_gateway.prompts import (
    VERSION,
    Facts,
    Found,
    LeaveFacts,
    Untrusted,
    names_a_day,
)
from penstroke.model_gateway.shapes import Answer, LeaveRequest, Understanding

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable, Iterable

    from pydantic import BaseModel

    from penstroke.agent_worker.store import Question
    from penstroke.agent_worker.tools_client import (
        LeaveBalance,
        Passage,
        SearchResult,
        ToolsForTurn,
    )
    from penstroke.core.signals import Step
    from penstroke.model_gateway.gateway import Gateway
    from penstroke.model_gateway.prompts import Purpose

    type ShowStep = Callable[[Step], Awaitable[None]]

MOST_ROUNDS = 3
SECONDS_FOR_MODELS = 40.0
_MOST_QUERIES = 3
_SHOWN_WITHOUT_ANSWER = 5  # passages


class _State(TypedDict, total=False):
    """What the steps pass on. It lives in memory only."""

    wants_leave: bool
    queries: list[str]
    reply: Reply[Answer]
    retry: bool
    ending: Ending


async def run_turn(
    question: Question, tools: ToolsForTurn, gateway: Gateway, show_step: ShowStep
) -> Ending:
    """Return the result to store. Raises if a tool fails, and then the attempt has failed."""
    turn = _Turn(question, tools, gateway, show_step)
    # LangGraph's tracing library obeys environment variables. This switches it off for good.
    with tracing_context(enabled=False):
        state = await _build(turn).ainvoke(_State())
    ending: Ending = state["ending"]
    return replace(ending, usage=turn.usage())


def _build(turn: _Turn) -> Any:  # noqa: ANN401 (LangGraph's own type)
    graph = StateGraph(_State)
    graph.add_node("understand", turn.understand)
    graph.add_node("request", turn.request)
    graph.add_node("search", turn.search)
    graph.add_node("write", turn.write)
    graph.add_node("check", turn.check)
    graph.add_edge(START, "understand")
    graph.add_conditional_edges("understand", _after)
    graph.add_conditional_edges("request", _after)
    graph.add_edge("search", "write")
    graph.add_conditional_edges("write", _after)
    graph.add_conditional_edges("check", _after)
    return graph.compile()


def _after(state: _State) -> str:
    if "ending" in state:
        return END
    if state.get("wants_leave"):
        return "request"
    if state.get("queries"):
        return "search"
    if "reply" in state and not state.get("retry"):
        return "check"
    return "write"


@dataclass
class _Turn:
    question: Question
    tools: ToolsForTurn
    gateway: Gateway
    show_step: ShowStep
    passages: dict[str, Passage] = field(default_factory=dict)  # by label
    balance: LeaveBalance | None = None  # only if it matters
    rounds: int = 0
    calls: list[dict[str, Any]] = field(default_factory=list)
    started: float = field(default_factory=monotonic)

    async def understand(self, state: _State) -> _State:  # noqa: ARG002 (LangGraph passes it)
        """Ask what is meant. The search with the raw question runs beside it."""
        await self.show_step("understanding")
        found, reply = await _both(
            self.tools.search(self.question.message), self._call("understand", Understanding)
        )
        self.rounds = 1
        if found.handbook == "not_published":
            return {"ending": Ending("no_handbook")}
        self._keep([found])
        if reply.failure in {"unavailable", "over_budget"}:
            return {"ending": self._passages_only()}
        if reply.output is None:
            return {"queries": []}  # the raw question may be enough
        if reply.output.intent == "leave_request":
            return {"wants_leave": True, "queries": []}
        # A model repeats an old balance from the conversation, so then it is always looked up.
        if reply.output.needs_balance or self.question.balance_shown:
            self.balance = await self.tools.leave_balance()
        queries = _clean(reply.output.search_queries)
        if queries:  # they belong to the first round
            await self.show_step("searching")
            self._keep(await _all(self.tools.search(query) for query in queries))
        return {"queries": []}

    async def request(self, state: _State) -> _State:  # noqa: ARG002 (LangGraph passes it)
        """Read the type and days of a request for leave, and propose exactly that."""
        await self.show_step("writing")
        purposes: tuple[Purpose, ...] = ("leave", "leave_retry")
        for purpose in purposes:
            reply = await self._call(purpose, LeaveRequest)
            if reply.failure in {"unavailable", "over_budget"}:
                return {"ending": self._passages_only()}
            read = reply.output
            problem = reply.failure if read is None else find_problem_in_request(read, self._said())
            if read is not None and problem is None:
                if not read.asks_for_leave and read.starts_on is None:
                    return {"wants_leave": False}  # the first call was wrong. Answer it instead
                await self.show_step("checking")
                return {"ending": await self._ending_of_request(read)}
            log("answer_rejected", reason=problem, attempt=len(self.calls))
        return {"ending": Ending("needs_details", {"question_back": ASK_FOR_ALL})}

    async def search(self, state: _State) -> _State:
        """Search again, with what the model asked for."""
        await self.show_step("searching")
        self.rounds += 1
        self._keep(await _all(self.tools.search(query) for query in state["queries"]))
        return {"queries": []}

    async def write(self, state: _State) -> _State:
        """Ask for an answer. Nobody sees it before it is checked."""
        await self.show_step("writing")
        purpose: Purpose = "answer_retry" if state.get("retry") else "answer"
        reply = await self._call(purpose, Answer)
        if reply.failure in {"unavailable", "over_budget"}:
            return {"ending": self._passages_only()}
        return {"reply": reply, "retry": False}

    async def check(self, state: _State) -> _State:
        """Let code decide what happens with the answer."""
        await self.show_step("checking")
        reply = state["reply"]
        answer = reply.output
        problem: str | None = reply.failure
        if answer is not None:
            problem = find_problem(answer, self.passages.keys(), may_search_again=self._may_search)
        if answer is None or problem is not None:
            log("answer_rejected", reason=problem, attempt=len(self.calls))
            if any(call["purpose"] == "answer_retry" for call in self.calls):
                return {"ending": Ending("not_found", {"reason": "no_answer"})}
            return {"retry": True}
        if answer.kind == "search_again":
            return {"queries": _clean(answer.search_queries)}
        return {"ending": self._ending_of(answer)}

    def usage(self) -> dict[str, Any]:
        """Return what the turn cost, without any text."""
        return {"calls": self.calls, "rounds": self.rounds, "prompts": VERSION}

    @property
    def _may_search(self) -> bool:
        return self.rounds < MOST_ROUNDS

    async def _call[Shape: BaseModel](self, purpose: Purpose, shape: type[Shape]) -> Reply[Shape]:
        question = self.question
        about_leave = shape is LeaveRequest
        reply = await self.gateway.call(
            purpose,
            shape,
            question.model_policy,
            LeaveFacts(question.today, question.leave_types, question.message)
            if about_leave
            else Facts(
                question.today, question.leave_types, self._may_search, self._balance_as_fact()
            ),
            Untrusted(
                question.message,
                question.earlier,
                [
                    Found(label, passage.page_title, passage.heading, passage.body)
                    for label, passage in self.passages.items()
                    if purpose != "understand" and not about_leave
                ],
            ),
            seconds=self.started + SECONDS_FOR_MODELS - monotonic(),
            tokens_used=sum(call["input_tokens"] + call["output_tokens"] for call in self.calls),
        )
        self.calls.append(
            {
                "purpose": purpose,
                "model": reply.model,
                "failure": reply.failure,
                "input_tokens": reply.usage.input_tokens,
                "output_tokens": reply.usage.output_tokens,
            }
        )
        return reply

    def _keep(self, results: Iterable[SearchResult]) -> None:
        """Give new passages the next labels, the best of every search first."""
        known = {passage.passage_id for passage in self.passages.values()}
        found = [passage for result in results for passage in result.passages]
        for passage in sorted(found, key=lambda passage: passage.rank):
            if passage.passage_id not in known:
                known.add(passage.passage_id)
                self.passages[f"S{len(self.passages) + 1}"] = passage

    def _passages_only(self) -> Ending:
        labels = list(self.passages)[:_SHOWN_WITHOUT_ANSWER]
        return Ending("passages_only", {"passages": self._copies(labels)})

    def _ending_of(self, answer: Answer) -> Ending:
        if answer.kind == "needs_details":
            return Ending("needs_details", {"question_back": answer.question_back})
        if answer.kind == "not_found":
            return Ending("not_found", {"reason": "no_answer"} | self._shown_balance())
        cited = {label for statement in answer.statements for label in statement.sources}
        return Ending(
            "answer",
            {
                "statements": [statement.model_dump() for statement in answer.statements],
                "passages": self._copies(label for label in self.passages if label in cited),
                "left_out": answer.left_out,
            }
            | self._shown_balance(),
        )

    async def _ending_of_request(self, request: LeaveRequest) -> Ending:
        """Let the tools server decide what becomes of the request, and code say it."""
        types = self.question.leave_types
        # A model fills in days for "soon" too. Only a day that the person named counts.
        has_days = request.starts_on is not None and names_a_day(" ".join(self._said()))
        if not (request.leave_type and request.starts_on and request.ends_on and has_days):
            question = ask_for_missing(
                has_type=request.leave_type is not None,
                has_days=has_days,
                leave_types=types,
            )
            return Ending("needs_details", {"question_back": question})
        wanted = WantedLeave(
            leave_type=as_code(request.leave_type, types),
            starts_on=date.fromisoformat(request.starts_on),  # `checks.py` has tried this
            ends_on=date.fromisoformat(request.ends_on),
        )
        result = await self.tools.propose_leave(wanted)
        log("leave_proposed", status=result.status, reason=result.reason)
        if result.proposal is not None:
            stored = result.proposal.model_dump(mode="json")
            content = {"proposal_id": stored.pop("proposal_id"), "leave": stored}
            return Ending("proposal", content | {"left_out": request.several_periods})
        if result.next_possible_on is not None:
            return Ending("limit_reached", {"next_possible_on": str(result.next_possible_on)})
        question = explain(result.reason or "", wanted, types)
        return Ending("needs_details", {"question_back": question})

    def _said(self) -> list[str]:
        return [*(asked for asked, _ in self.question.earlier), self.question.message]

    def _balance_as_fact(self) -> str:
        if self.balance is None:
            return ""
        left = (
            f"{each.code}: {each.remaining} of {each.allowance} days left in {self.balance.year}"
            for each in self.balance.balances
        )
        return "; ".join(left)

    def _shown_balance(self) -> dict[str, Any]:
        """Return the balance for the page, because no passage could support it as a source."""
        return {"balance": self.balance.model_dump()} if self.balance else {}

    def _copies(self, labels: Iterable[str]) -> list[dict[str, str]]:
        """Copy passages into the result, because a handbook version is deleted one day."""
        return [
            {
                "label": label,
                "page_path": self.passages[label].page_path,
                "page_title": self.passages[label].page_title,
                "heading": self.passages[label].heading,
                "text": self.passages[label].body,
            }
            for label in labels
        ]


def _clean(queries: list[str]) -> list[str]:
    return [query for query in queries if query.strip()][:_MOST_QUERIES]


async def _both[First, Second](
    first: Awaitable[First], second: Awaitable[Second]
) -> tuple[First, Second]:
    return await asyncio.gather(first, second)


async def _all[Result](waiting: Iterable[Awaitable[Result]]) -> list[Result]:
    return list(await asyncio.gather(*waiting))
