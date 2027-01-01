"""The model is exactly the one we chose, and texts with a similar meaning come out close."""

from __future__ import annotations

import math
from typing import TYPE_CHECKING
from unittest.mock import patch

import pytest

from penstroke.embedding import download
from penstroke.embedding.embed import FOLDER, MODEL, SIZE, LocalEmbedder, model_folder

if TYPE_CHECKING:
    from pathlib import Path


def test_a_changed_file_is_refused_and_not_saved(tmp_path: Path) -> None:
    with (
        patch.object(download, "_get", return_value=b"something else"),
        pytest.raises(ValueError, match=r"config\.json"),
    ):
        download.download(MODEL, tmp_path)
    assert list(tmp_path.rglob("*.*")) == []


def test_a_missing_model_stops_the_start(tmp_path: Path) -> None:
    with (
        patch("huggingface_hub.snapshot_download", side_effect=AssertionError("downloaded")),
        pytest.raises(FileNotFoundError, match=r"penstroke\.embedding\.download"),
    ):
        LocalEmbedder(folder=tmp_path)


@pytest.mark.skipif(
    not (model_folder(MODEL, FOLDER) / "config.json").is_file(),
    reason="the model is not here; run python -m penstroke.embedding.download",
)
def test_similar_meanings_are_close() -> None:
    embedder = LocalEmbedder()
    question, answer, other = embedder.embed(
        ["How much vacation do I get?", "Annual leave is 15 days.", "The printer is on floor two."]
    )
    assert len(question) == SIZE
    assert _closeness(question, answer) > _closeness(question, other) + 0.1
    assert embedder.name == MODEL.version


def _closeness(one: list[float], two: list[float]) -> float:
    product = sum(a * b for a, b in zip(one, two, strict=True))
    return product / math.hypot(*one) / math.hypot(*two)
