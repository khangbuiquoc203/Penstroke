"""The secret scan must notice a secret."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from scripts.scan_secrets import scan

if TYPE_CHECKING:
    from pathlib import Path

# Built from pieces, so that the scan of this repository does not report this file.
KIND = "PRIVATE KEY-----"
FAKE_KEY = f"-----BEGIN {KIND}\n{'MIIEvQIBADANBgkq' * 8}\n-----END {KIND}"


@pytest.mark.control
@pytest.mark.parametrize(("content", "code"), [("nothing to see", 0), (FAKE_KEY, 1)])
def test_a_secret_is_found(tmp_path: Path, content: str, code: int) -> None:
    file = tmp_path / "settings.txt"
    file.write_text(content, encoding="utf-8")
    result = scan([file], tmp_path)
    assert result.returncode == code, result.stderr
