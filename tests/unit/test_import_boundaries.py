"""Parts must not reach each other, and model code must not reach the front door."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from tests.import_rules import SOURCE, find_violations

if TYPE_CHECKING:
    from pathlib import Path


def test_the_product_keeps_its_boundaries() -> None:
    assert find_violations(SOURCE) == []


@pytest.mark.control
@pytest.mark.parametrize(
    ("file", "code", "expected"),
    [
        ("front_door/bad.py", "from penstroke.agent_worker import turn", "penstroke.agent_worker"),
        ("front_door/bad.py", "import anthropic", "anthropic"),
        ("action_service/bad.py", "import fastembed", "fastembed"),
        ("action_service/bad.py", "from penstroke import embedding", "penstroke.embedding"),
        ("agent_worker/bad.py", "from anthropic import Anthropic", "anthropic"),
        ("agent_worker/bad.py", "from ..front_door import app", "penstroke.front_door"),
        ("tools_server/bad.py", "import penstroke.action_service.act", "penstroke.action_service"),
        ("core/bad.py", "import langgraph.graph", "langgraph"),
        ("front_door/bad.py", "def f():\n    import onnxruntime", "onnxruntime"),
    ],
)
def test_a_bad_import_is_found(tmp_path: Path, file: str, code: str, expected: str) -> None:
    bad = tmp_path / "penstroke" / file
    bad.parent.mkdir(parents=True)
    bad.write_text(code, encoding="utf-8")
    violations = find_violations(tmp_path / "penstroke")
    assert len(violations) == 1
    assert expected in violations[0]
    assert file.partition("/")[0] in violations[0]


def test_allowed_imports_pass(tmp_path: Path) -> None:
    for file, code in {
        "agent_worker/ok.py": "from penstroke.model_gateway import gateway\nimport mcp",
        "ingestion/ok.py": "from penstroke.embedding import embed\nfrom penstroke.core import x",
        "ops/ok.py": "from penstroke.ingestion import publish",
        "model_gateway/ok.py": "import anthropic",
    }.items():
        path = tmp_path / "penstroke" / file
        path.parent.mkdir(parents=True)
        path.write_text(code, encoding="utf-8")
    assert find_violations(tmp_path / "penstroke") == []
