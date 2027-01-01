"""A stand-in for the embedding model: fast, always the same, and good enough to rank words."""

from __future__ import annotations

import hashlib
import re
from collections.abc import Sequence  # noqa: TC003

SIZE = 384


class FakeEmbedder:
    """Counts words into 384 places. Texts that share words come out close to each other."""

    name = "fake"

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        """Return one vector for each text."""
        return [self._embed_one(text) for text in texts]

    def _embed_one(self, text: str) -> list[float]:
        vector = [0.001] * SIZE  # never all zeros: such a vector has no direction
        for word in re.findall(r"[a-z0-9]+", text.lower()):
            vector[int.from_bytes(hashlib.sha256(word.encode()).digest()[:4]) % SIZE] += 1.0
        return vector
