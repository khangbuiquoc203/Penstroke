"""Decides which model sees a company's text, and whether its output can be used at all."""

from __future__ import annotations

import re
from dataclasses import dataclass
from time import monotonic
from typing import TYPE_CHECKING, Literal, Protocol

from pydantic import BaseModel, ValidationError

from penstroke.core.logging import log
from penstroke.model_gateway.prompts import INSTRUCTIONS

if TYPE_CHECKING:
    from penstroke.model_gateway.prompts import Facts, LeaveFacts, Purpose, Untrusted

Failure = Literal["unavailable", "refused", "invalid_output", "over_budget"]
Effort = Literal["low", "medium", "high"]

MOST_TOKENS_PER_TURN = 150_000
_MOST_TOKENS_OUT = 8_000  # includes what the model thinks and we never see


@dataclass(frozen=True)
class Policy:
    """The models that a company's text may go to."""

    small: str
    strong: str


STANDARD = {"standard": Policy(small="claude-haiku-5-5", strong="claude-opus-5-6")}

# Always sent: the providers' own defaults differ between models.
_EFFORT: dict[Purpose, Effort] = {
    "understand": "low",
    "answer": "medium",
    "answer_retry": "medium",
    "leave": "medium",
    "leave_retry": "medium",
}
RETRIES: frozenset[Purpose] = frozenset({"answer_retry", "leave_retry"})  # by the strong model


@dataclass(frozen=True)
class Request:
    """What a provider needs for one call."""

    purpose: Purpose
    model: str
    effort: Effort
    instructions: str
    facts: str
    data: str
    shape: type[BaseModel]
    most_tokens_out: int
    seconds: float


@dataclass(frozen=True)
class Usage:
    """Tokens that a call was billed for."""

    input_tokens: int = 0
    output_tokens: int = 0

    @property
    def total(self) -> int:
        """Both together."""
        return self.input_tokens + self.output_tokens


@dataclass(frozen=True)
class RawReply:
    """What a provider sent back, not checked yet."""

    text: str
    ending: Literal["complete", "refused", "incomplete"]
    usage: Usage = Usage()


class ProviderError(Exception):
    """The provider gave no reply, for whatever reason."""


class Provider(Protocol):
    """One company that runs models, or a stand-in."""

    async def complete(self, request: Request) -> RawReply:
        """Return the reply, or raise ProviderError. Never take longer than `seconds`."""


class NoProvider:
    """Used without an API key. People then get matching passages only."""

    async def complete(self, request: Request) -> RawReply:
        """Fail at once."""
        raise ProviderError(request.purpose)


@dataclass(frozen=True)
class Reply[Shape]:
    """Either an output or the reason why there is none."""

    output: Shape | None
    failure: Failure | None
    usage: Usage = Usage()
    model: str = ""


class Gateway:
    """The only way to a model."""

    def __init__(self, provider: Provider, policies: dict[str, Policy] | None = None) -> None:
        self._provider = provider
        self._policies = STANDARD if policies is None else policies

    async def call[Shape: BaseModel](  # noqa: PLR0913 (each one is a different kind of text or limit)
        self,
        purpose: Purpose,
        shape: type[Shape],
        policy: str,
        facts: Facts | LeaveFacts,
        untrusted: Untrusted,
        *,
        seconds: float,
        tokens_used: int,
    ) -> Reply[Shape]:
        """Ask the model that the policy allows for this purpose."""
        if (allowed := self._policies.get(policy)) is None:
            log("policy_unknown", level="error")
            return Reply(None, "unavailable")
        if tokens_used >= MOST_TOKENS_PER_TURN:
            return Reply(None, "over_budget")
        request = Request(
            purpose=purpose,
            model=allowed.strong if purpose in RETRIES else allowed.small,
            effort=_EFFORT[purpose],
            instructions=INSTRUCTIONS[purpose],
            facts=facts.as_text(),
            data=untrusted.as_text(),
            shape=shape,
            most_tokens_out=_MOST_TOKENS_OUT,
            seconds=seconds,
        )
        started = monotonic()
        reply = await self._ask(request, shape)
        log(
            "model_called",
            level="info" if reply.failure is None else "warning",
            kind=purpose,
            model=re.sub(r"[^a-z0-9]+", "_", request.model.lower()),
            outcome=reply.failure or "complete",
            seconds=round(monotonic() - started, 3),
            input_tokens=reply.usage.input_tokens,
            output_tokens=reply.usage.output_tokens,
        )
        return reply

    async def _ask[Shape: BaseModel](self, request: Request, shape: type[Shape]) -> Reply[Shape]:
        if request.seconds <= 0:
            return Reply(None, "unavailable", model=request.model)
        try:
            raw = await self._provider.complete(request)
        except ProviderError:
            return Reply(None, "unavailable", model=request.model)
        if raw.ending == "refused":
            return Reply(None, "refused", raw.usage, request.model)
        if raw.ending == "incomplete":
            return Reply(None, "invalid_output", raw.usage, request.model)
        try:
            return Reply(shape.model_validate_json(raw.text), None, raw.usage, request.model)
        except ValidationError:  # it repeats the text, so it goes no further
            return Reply(None, "invalid_output", raw.usage, request.model)
