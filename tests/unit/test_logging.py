"""Logs must not be able to hold private text, and settings must fail early and quietly."""

from __future__ import annotations

import json
import logging
from uuid import UUID

import pytest
from pydantic import PostgresDsn, SecretStr  # noqa: TC002 (the model needs them while running)

from penstroke.core.logging import configure, log
from penstroke.core.settings import MissingSettingsError, Settings, load


@pytest.fixture(autouse=True)
def _logs() -> None:
    configure()


def _lines(capsys: pytest.CaptureFixture[str]) -> list[dict[str, object]]:
    return [json.loads(line) for line in capsys.readouterr().err.splitlines()]


def test_listed_fields_are_logged(capsys: pytest.CaptureFixture[str]) -> None:
    log("turn_finished", turn_id=UUID(int=1), seconds=1.5, outcome="answer")
    (line,) = _lines(capsys)
    assert line["event"] == "turn_finished"
    assert line["turn_id"] == str(UUID(int=1))
    assert line["seconds"] == 1.5
    assert line["outcome"] == "answer"
    assert line["level"] == "info"
    assert "time" in line


@pytest.mark.parametrize(
    "value",
    [
        "How much leave do I have left?",
        "eyJhbGciOiJFZERTQSJ9.eyJzdWIiOiI3In0.c2ln",
        "sk-ant-api03-Abc",
        "x" * 65,
        ["a"],
    ],
)
def test_text_and_secrets_cannot_be_logged(
    value: object, capsys: pytest.CaptureFixture[str]
) -> None:
    log("turn_finished", outcome=value)
    text = capsys.readouterr().err
    assert str(value) not in text
    assert json.loads(text)["outcome"] == "withheld"


def test_fields_that_are_not_listed_are_named_only(capsys: pytest.CaptureFixture[str]) -> None:
    log("turn_finished", question="short")
    (line,) = _lines(capsys)
    assert "question" not in line
    assert line["dropped_fields"] == ["question"]


def test_libraries_cannot_leak_through_their_own_logs(capsys: pytest.CaptureFixture[str]) -> None:
    logging.getLogger("some.library").warning("body was %s", "my private question")
    text = capsys.readouterr().err
    assert "private" not in text
    assert json.loads(text)["logger"] == "some.library"


def test_an_error_shows_where_but_not_what(capsys: pytest.CaptureFixture[str]) -> None:
    try:
        raise ValueError("my private question")  # noqa: EM101, TRY003, TRY301
    except ValueError as error:
        log("turn_failed", level="error", error=error)
    text = capsys.readouterr().err
    assert "private" not in text
    line = json.loads(text)
    assert line["error_type"] == "ValueError"
    assert line["error_at"].startswith("test_logging.py:")


def test_an_error_among_several_tasks_shows_the_first_cause(
    capsys: pytest.CaptureFixture[str],
) -> None:
    inner = ExceptionGroup("tasks", [ConnectionRefusedError(), TimeoutError()])
    log("attempt_failed", level="error", error=ExceptionGroup("tasks", [inner]))
    assert json.loads(capsys.readouterr().err)["error_type"] == "ConnectionRefusedError"


class _Example(Settings):
    database_url: PostgresDsn
    api_key: SecretStr


def test_missing_settings_are_named_without_values(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PENSTROKE_DATABASE_URL", "not-an-address-but-secret")
    monkeypatch.delenv("PENSTROKE_API_KEY", raising=False)
    with pytest.raises(MissingSettingsError) as error:
        load(_Example)
    message = str(error.value)
    assert "PENSTROKE_API_KEY" in message
    assert "PENSTROKE_DATABASE_URL" in message
    assert "secret" not in message


def test_good_settings_are_read(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PENSTROKE_DATABASE_URL", "postgresql://u:p@localhost/d")
    monkeypatch.setenv("PENSTROKE_API_KEY", "k")
    settings = load(_Example)
    assert settings.api_key.get_secret_value() == "k"
    assert "k" not in repr(settings.api_key)
