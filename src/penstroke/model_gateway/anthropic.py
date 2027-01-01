"""The Anthropic API. The only file that knows its library."""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING

from anthropic import AnthropicError, AsyncAnthropic

from penstroke.core.logging import log
from penstroke.model_gateway.gateway import ProviderError, RawReply, Usage
from penstroke.model_gateway.shapes import schema_of

if TYPE_CHECKING:
    import httpx2

    from penstroke.model_gateway.gateway import Request

_ADDRESS = "https://api.anthropic.com"  # fixed, so that no environment variable can redirect it
_RETRIES = 1  # a second one would use up the time of a turn


class AnthropicProvider:
    """Calls the Messages API once per request."""

    def __init__(self, api_key: str, *, http: httpx2.AsyncClient | None = None) -> None:
        self._client = AsyncAnthropic(
            api_key=api_key,
            base_url=_ADDRESS,
            max_retries=_RETRIES,
            http_client=http,
            open_telemetry=False,  # it can record prompts
        )

    async def complete(self, request: Request) -> RawReply:
        """Send one request. Its text is never logged, and neither is the provider's error text."""
        try:
            async with asyncio.timeout(request.seconds):
                message = await self._client.messages.create(
                    model=request.model,
                    max_tokens=request.most_tokens_out,
                    system=[
                        {"type": "text", "text": request.instructions},
                        {"type": "text", "text": request.facts},
                    ],
                    messages=[{"role": "user", "content": request.data}],
                    output_config={
                        "effort": request.effort,
                        "format": {"type": "json_schema", "schema": schema_of(request.shape)},
                    },
                )
        except (AnthropicError, TimeoutError) as error:
            log("provider_failed", level="warning", error=error)
            raise ProviderError(type(error).__name__) from None
        usage = Usage(message.usage.input_tokens, message.usage.output_tokens)
        # The model may think first, so the answer is the last block of text.
        texts = [block.text for block in message.content if block.type == "text"]
        if message.stop_reason == "refusal":
            return RawReply("", "refused", usage)
        if message.stop_reason != "end_turn" or not texts:
            return RawReply("", "incomplete", usage)
        return RawReply(texts[-1], "complete", usage)
