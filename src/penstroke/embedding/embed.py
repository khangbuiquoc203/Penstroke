"""Turn text into numbers, inside the installation. Handbook text goes to no other company."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from fastembed import TextEmbedding

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

SIZE = 384  # numbers per text; the database column has the same size
FOLDER = Path(__file__).parents[3] / "models"

_THREADS = 2
_BATCH = 32


@dataclass(frozen=True)
class Model:
    """An embedding model at one exact version.

    `files` maps each file's SHA-256 to its name, in the order of `sha256sum`. The other way round,
    secret scanners take the checksum of `tokenizer.json` for a token.
    """

    name: str
    repository: str
    revision: str
    files: Mapping[str, str]

    @property
    def version(self) -> str:
        """The name to store with a handbook. Numbers of different versions cannot be compared."""
        return f"{self.name}@{self.revision[:12]}"


# Chosen on our own questions: docs/decisions/0013-search.md
MODEL = Model(
    name="BAAI/bge-small-en-v1.5",
    repository="Qdrant/bge-small-en-v1.5-onnx-Q",
    revision="aa8f8b060edb00e03bfdd08813a2949946c8ba55",
    files={
        "13582bcf2effc85b7bf3d3f5532e686bc1c9ce86bb009d10f0ec33cbe92299dd": "config.json",
        "d241a60d5e8f04cc1b2b3e9ef7a4921b27bf526d9f6050ab90f9267a1f9e5c66": "tokenizer.json",
        "0b29c7bfc889e53b36d9dd3e686dd4300f6525110eaa98c76a5dafceb2029f53": "tokenizer_config.json",
        "5d5b662e421ea9fac075174bb0688ee0d9431699900b90662acd44b2a350503a": (
            "special_tokens_map.json"
        ),
        "51f1bd0addd6e859e42c2c8021a5e5461385bb676a649f4b269aa445449f2431": "model_optimized.onnx",
    },
)


def model_folder(model: Model, folder: Path = FOLDER) -> Path:
    """Return where a model's files are."""
    return folder / model.name.replace("/", "--")


class LocalEmbedder:
    """Runs a model from files on this machine. It never downloads anything."""

    def __init__(self, model: Model = MODEL, folder: Path = FOLDER) -> None:
        path = model_folder(model, folder)
        missing = [name for name in model.files.values() if not (path / name).is_file()]
        if missing:
            msg = f"{path} lacks {', '.join(missing)}. Run python -m penstroke.embedding.download"
            raise FileNotFoundError(msg)
        self.name = model.version
        self._model = TextEmbedding(
            model.name,
            threads=_THREADS,
            providers=["CPUExecutionProvider"],
            specific_model_path=str(path),
        )

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        """Return one vector for each text."""
        return [
            [float(number) for number in vector]
            for vector in self._model.embed(list(texts), batch_size=_BATCH)
        ]
