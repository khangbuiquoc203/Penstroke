"""Key files: made once, private and public apart, and only the right kind accepted."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.serialization import (
    Encoding,
    PublicFormat,
    load_pem_private_key,
)

from penstroke.core.errors import RefusedError
from penstroke.core.keys import create_key, read_public_keys

if TYPE_CHECKING:
    from pathlib import Path


@pytest.fixture
def folders(tmp_path: Path) -> tuple[Path, Path]:
    private, public = tmp_path / "private", tmp_path / "public"
    private.mkdir()
    public.mkdir()
    return private, public


def test_a_key_is_made_once(folders: tuple[Path, Path]) -> None:
    key_id = create_key(*folders)
    assert key_id
    assert create_key(*folders) is None
    private, public = folders
    key = load_pem_private_key((private / f"{key_id}.pem").read_bytes(), None)
    assert read_public_keys(public) == {key_id: key.public_key()}


def test_the_public_folder_holds_nothing_private(folders: tuple[Path, Path]) -> None:
    create_key(*folders)
    assert all(b"PRIVATE" not in file.read_bytes() for file in folders[1].iterdir())


def test_no_key_or_another_kind_of_key_is_refused(folders: tuple[Path, Path]) -> None:
    public = folders[1]
    with pytest.raises(RefusedError, match="no public key"):
        read_public_keys(public)
    other = ec.generate_private_key(ec.SECP256R1()).public_key()
    pem = other.public_bytes(Encoding.PEM, PublicFormat.SubjectPublicKeyInfo)
    (public / "k9.pem").write_bytes(pem)
    with pytest.raises(RefusedError, match="k9"):
        read_public_keys(public)
