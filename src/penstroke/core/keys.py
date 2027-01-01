"""Key files for turn credentials: `<key ID>.pem`, private and public in separate folders."""

from __future__ import annotations

from typing import TYPE_CHECKING
from uuid import uuid4

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from cryptography.hazmat.primitives.hashes import SHA256
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from cryptography.hazmat.primitives.serialization import (
    Encoding,
    NoEncryption,
    PrivateFormat,
    PublicFormat,
    load_pem_private_key,
    load_pem_public_key,
)

from penstroke.core.errors import RefusedError

if TYPE_CHECKING:
    from pathlib import Path


def create_key(private_folder: Path, public_folder: Path) -> str | None:
    """Make a key pair and return its ID. Do nothing if there is a private key already."""
    if any(private_folder.glob("*.pem")):
        return None
    key = Ed25519PrivateKey.generate()
    key_id = uuid4().hex[:12]
    # The public half first: a front door must never sign with a key that nobody can check.
    (public_folder / f"{key_id}.pem").write_bytes(
        key.public_key().public_bytes(Encoding.PEM, PublicFormat.SubjectPublicKeyInfo)
    )
    private_file = private_folder / f"{key_id}.pem"
    private_file.touch(mode=0o600)
    private_file.write_bytes(key.private_bytes(Encoding.PEM, PrivateFormat.PKCS8, NoEncryption()))
    return key_id


def read_private_key(folder: Path) -> tuple[str, Ed25519PrivateKey]:
    """Return the one private key in a folder, with its ID."""
    files = list(folder.glob("*.pem"))
    if len(files) != 1:
        problem = f"There must be exactly one private key in {folder}, and there are {len(files)}"
        raise RefusedError(problem)
    key = load_pem_private_key(files[0].read_bytes(), password=None)
    if not isinstance(key, Ed25519PrivateKey):
        problem = f"{files[0].name} is not an Ed25519 private key"
        raise RefusedError(problem)
    return files[0].stem, key


def derive_secret(key: Ed25519PrivateKey, purpose: str) -> bytes:
    """Calculate a secret for another purpose, so that there is only one to install and to guard.

    HKDF gives unrelated secrets for different purposes, and none of them leads back to the key.
    """
    raw = key.private_bytes(Encoding.Raw, PrivateFormat.Raw, NoEncryption())
    return HKDF(algorithm=SHA256(), length=32, salt=None, info=purpose.encode()).derive(raw)


def read_public_keys(folder: Path) -> dict[str, Ed25519PublicKey]:
    """Return every public key in a folder by its ID. Several may be valid during a change."""
    keys = {}
    for file in sorted(folder.glob("*.pem")):
        key = load_pem_public_key(file.read_bytes())
        if not isinstance(key, Ed25519PublicKey):
            problem = f"{file.name} is not an Ed25519 public key"
            raise RefusedError(problem)
        keys[file.stem] = key
    if not keys:
        problem = f"There is no public key in {folder}"
        raise RefusedError(problem)
    return keys
