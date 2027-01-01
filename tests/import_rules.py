"""Which part may import what. Kept as data, so that a reviewer can read it at a glance."""

from __future__ import annotations

import ast
from pathlib import Path

SOURCE = Path(__file__).parent.parent / "src" / "penstroke"

# Each folder may import itself and these. Shared code may import no part, so a part cannot
# reach another one through it.
ALLOWED_PARTS: dict[str, set[str]] = {
    "core": set(),
    "embedding": {"core"},
    "model_gateway": {"core"},
    "front_door": {"core"},
    "agent_worker": {"core", "model_gateway"},
    "tools_server": {"core", "embedding"},
    "action_service": {"core"},
    "ingestion": {"core", "embedding"},
    "ops": {"core", "ingestion"},
    "test_sign_in": {"core"},
}

# Libraries that only these folders may import.
ONLY_IN: dict[str, set[str]] = {
    "anthropic": {"model_gateway"},
    "langgraph": {"agent_worker"},
    "langchain_core": {"agent_worker"},
    "langsmith": {"agent_worker"},
    "mcp": {"agent_worker", "tools_server"},
    "fastembed": {"embedding"},
    "onnxruntime": {"embedding"},
}


def find_violations(source: Path) -> list[str]:
    """Return one line for each import that breaks the rules."""
    violations = []
    for file in sorted(source.rglob("*.py")):
        folder, *rest = file.relative_to(source).parts
        if not rest:
            folder = ""  # penstroke/__init__.py, which may import nothing of ours
        for line, name in _imports(file, source):
            if not _is_allowed(folder, name):
                violations.append(f"{folder}/{'/'.join(rest)}:{line} imports {name}")
    return violations


def _is_allowed(folder: str, name: str) -> bool:
    top, _, inside = name.partition(".")
    if top == "penstroke":
        target = inside.partition(".")[0]
        return target == folder or target in ALLOWED_PARTS.get(folder, set())
    return folder in ONLY_IN.get(top, {folder})


def _imports(file: Path, source: Path) -> list[tuple[int, str]]:
    """Return the line and full name of every import, wherever it is in the file."""
    package = ["penstroke", *file.relative_to(source).parts[:-1]]
    found = []
    for node in ast.walk(ast.parse(file.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            found += [(node.lineno, alias.name) for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            base = package[: len(package) - node.level + 1] if node.level else []
            module = ".".join([*base, *([node.module] if node.module else [])])
            if module == "penstroke":
                found += [(node.lineno, f"penstroke.{alias.name}") for alias in node.names]
            else:
                found.append((node.lineno, module))
    return found
