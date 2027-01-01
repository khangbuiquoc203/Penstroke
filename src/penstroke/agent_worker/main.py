"""Start the agent worker."""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path  # noqa: TC003 (settings need it while running)
from typing import TYPE_CHECKING, Literal

from pydantic import (
    AnyHttpUrl,
    PostgresDsn,
    SecretStr,
)

from penstroke.agent_worker.tools_client import Tools
from penstroke.agent_worker.worker import Worker
from penstroke.core.credential import CredentialVerifier
from penstroke.core.database import Database, run
from penstroke.core.errors import RefusedError
from penstroke.core.keys import read_public_keys
from penstroke.core.logging import configure, log
from penstroke.core.settings import MissingSettingsError, Settings, load
from penstroke.model_gateway.anthropic import AnthropicProvider
from penstroke.model_gateway.gateway import STANDARD, Gateway, NoProvider, Policy
from penstroke.model_gateway.ollama import OllamaProvider

if TYPE_CHECKING:
    from penstroke.model_gateway.gateway import Provider

_OPEN_MODEL = "qwen2.5:7b-instruct"


class ModelSettings(Settings):
    """Who writes the answers. Without a key and without a choice, nobody does."""

    model_provider: Literal["anthropic", "ollama"] = "anthropic"
    anthropic_api_key: SecretStr = SecretStr("")
    ollama_address: AnyHttpUrl = AnyHttpUrl("http://localhost:11434")
    small_model: str = ""  # empty: the usual ones of the provider
    strong_model: str = ""


def choose_models(settings: ModelSettings) -> tuple[Provider, Policy]:
    """Return who is asked, and for which models."""
    if settings.model_provider == "ollama":
        small = settings.small_model or _OPEN_MODEL
        # Changing the model means loading it again, which takes longer than people wait.
        policy = Policy(small, settings.strong_model or small)
        return OllamaProvider(str(settings.ollama_address)), policy
    usual = STANDARD["standard"]
    policy = Policy(settings.small_model or usual.small, settings.strong_model or usual.strong)
    key = settings.anthropic_api_key.get_secret_value()
    if not key:
        log("no_api_key", level="warning")
    return (AnthropicProvider(key) if key else NoProvider()), policy


class _AgentWorkerSettings(ModelSettings):
    agent_worker_database_url: PostgresDsn
    turn_public_keys: Path  # a folder
    front_door_address: str  # who issues credentials
    tools_server_address: AnyHttpUrl  # who they are for
    questions_at_once: int = 8


async def _work(settings: _AgentWorkerSettings) -> None:
    verifier = CredentialVerifier(
        public_keys=read_public_keys(settings.turn_public_keys),
        issuer=settings.front_door_address,
        audience=str(settings.tools_server_address),
    )
    provider, policy = choose_models(settings)
    gateway = Gateway(provider, {"standard": policy})
    url = str(settings.agent_worker_database_url)
    async with (
        Database(url, size=settings.questions_at_once) as database,
        asyncio.TaskGroup() as beside,
    ):
        worker = Worker(database, verifier, gateway, Tools(str(settings.tools_server_address)))
        if isinstance(provider, OllamaProvider):
            beside.create_task(provider.load(policy.small))
        log("started")
        await worker.run(url, at_once=settings.questions_at_once)


def main() -> int:
    """Run until stopped. A missing setting or key stops it at once."""
    configure()
    try:
        run(_work(load(_AgentWorkerSettings)))
    except (MissingSettingsError, RefusedError) as error:
        print(error, file=sys.stderr)  # names settings and files, never values
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
