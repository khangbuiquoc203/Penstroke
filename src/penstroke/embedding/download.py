"""Fetch the embedding model once, when an image is built. Every file must have its checksum."""

from __future__ import annotations

import hashlib
import ssl
import sys
import urllib.request
from pathlib import Path

import truststore

from penstroke.embedding.embed import FOLDER, MODEL, Model, model_folder

_SECONDS = 60


def download(model: Model, folder: Path = FOLDER) -> None:
    """Save a model's files, or fail if one is not as expected. Files already there are kept."""
    for expected, name in model.files.items():
        file = model_folder(model, folder) / name
        if file.is_file() and hashlib.sha256(file.read_bytes()).hexdigest() == expected:
            continue
        content = _get(f"https://huggingface.co/{model.repository}/resolve/{model.revision}/{name}")
        if hashlib.sha256(content).hexdigest() != expected:
            msg = f"{model.name}: {name} is not the file we expected"
            raise ValueError(msg)
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(content)


def _get(address: str) -> bytes:
    context = truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    with urllib.request.urlopen(address, timeout=_SECONDS, context=context) as answer:  # noqa: S310 (one fixed https host)
        content: bytes = answer.read()
        return content


def main() -> None:
    """Download the model, into the usual folder or the one named."""
    download(MODEL, Path(sys.argv[1]) if len(sys.argv) > 1 else FOLDER)


if __name__ == "__main__":
    main()
