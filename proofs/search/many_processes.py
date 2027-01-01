"""Calculate embeddings in several processes at once.

This is not part of `__main__`, because Python does not load that file again in a new process.
"""

from __future__ import annotations

import hashlib
from concurrent.futures import ProcessPoolExecutor
from typing import TYPE_CHECKING

import numpy as np

from penstroke.embedding.embed import LocalEmbedder
from penstroke.ops import samples

if TYPE_CHECKING:
    from collections.abc import Sequence

    from penstroke.embedding.embed import Model

CACHE = samples.FOLDER / "cache" / "vectors"
WORKERS = 4
CHUNK = 128  # a multiple of the model's batch, so the numbers are the same as in one process


class ManyProcesses:
    """The product's embedder, spread over processes. It keeps its numbers for the next run."""

    def __init__(self, model: Model) -> None:
        self.name = model.version
        self._model = model

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        """Return one vector for each text."""
        whole = hashlib.sha256(repr((self.name, list(texts))).encode()).hexdigest()
        file = CACHE / f"{whole}.npy"
        if not file.is_file():
            chunks = [list(texts[n : n + CHUNK]) for n in range(0, len(texts), CHUNK)]
            with ProcessPoolExecutor(WORKERS, initializer=_load, initargs=(self._model,)) as pool:
                vectors = [vector for part in pool.map(_embed, chunks) for vector in part]
            CACHE.mkdir(parents=True, exist_ok=True)
            np.save(file, np.array(vectors))
        found: list[list[float]] = np.load(file).tolist()
        return found


_loaded: dict[str, LocalEmbedder] = {}


def _load(model: Model) -> None:
    _loaded["model"] = LocalEmbedder(model)


def _embed(texts: list[str]) -> list[list[float]]:
    return _loaded["model"].embed(texts)
