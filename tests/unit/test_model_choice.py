"""Which provider and models the settings lead to."""

from __future__ import annotations

from typing import Any

import pytest

from penstroke.agent_worker.main import ModelSettings, choose_models
from penstroke.core.settings import MissingSettingsError, load
from penstroke.model_gateway.anthropic import AnthropicProvider
from penstroke.model_gateway.gateway import NoProvider, Policy
from penstroke.model_gateway.ollama import OllamaProvider


def _choose(monkeypatch: pytest.MonkeyPatch, **settings: str) -> tuple[Any, Policy]:
    for name in ("MODEL_PROVIDER", "ANTHROPIC_API_KEY", "OLLAMA_ADDRESS"):
        monkeypatch.delenv(f"PENSTROKE_{name}", raising=False)
    for name, value in settings.items():
        monkeypatch.setenv(f"PENSTROKE_{name}", value)
    return choose_models(load(ModelSettings))


def test_without_any_setting_no_text_goes_anywhere(monkeypatch: pytest.MonkeyPatch) -> None:
    assert isinstance(_choose(monkeypatch)[0], NoProvider)


def test_a_key_alone_chooses_anthropic(monkeypatch: pytest.MonkeyPatch) -> None:
    provider, policy = _choose(monkeypatch, ANTHROPIC_API_KEY="key")
    assert isinstance(provider, AnthropicProvider)
    assert policy == Policy("claude-haiku-5-5", "claude-opus-5-6")


def test_an_open_model_is_used_even_if_a_key_exists(monkeypatch: pytest.MonkeyPatch) -> None:
    provider, policy = _choose(monkeypatch, MODEL_PROVIDER="ollama", ANTHROPIC_API_KEY="key")
    assert isinstance(provider, OllamaProvider)
    # One model for both: two do not fit in the memory of a usual graphics card.
    assert policy.small == policy.strong
    assert "claude" not in policy.small


def test_empty_model_names_mean_the_usual_ones(monkeypatch: pytest.MonkeyPatch) -> None:
    _, policy = _choose(monkeypatch, MODEL_PROVIDER="ollama", SMALL_MODEL="", STRONG_MODEL="")
    assert policy.small
    _, policy = _choose(monkeypatch, MODEL_PROVIDER="ollama", SMALL_MODEL="mine:3b")
    assert policy == Policy("mine:3b", "mine:3b")
    _, policy = _choose(
        monkeypatch, MODEL_PROVIDER="ollama", SMALL_MODEL="mine:3b", STRONG_MODEL="big:30b"
    )
    assert policy == Policy("mine:3b", "big:30b")


def test_an_unknown_provider_stops_the_start(monkeypatch: pytest.MonkeyPatch) -> None:
    with pytest.raises(MissingSettingsError, match="PENSTROKE_MODEL_PROVIDER"):
        _choose(monkeypatch, MODEL_PROVIDER="somewhere")
