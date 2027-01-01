"""What compose.yaml promises about every part that we build."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).parents[2]


@pytest.fixture(scope="module")
def services() -> dict[str, Any]:
    """Return the services as Docker understands them."""
    command = ["docker", "compose", "--env-file", ".env.example", "--profile", "*"]
    shown = subprocess.run(
        [*command, "config", "--format", "json"], cwd=ROOT, capture_output=True, check=True
    )
    found: dict[str, Any] = json.loads(shown.stdout)["services"]
    return found


def test_our_parts_can_change_nothing_around_them(services: dict[str, Any]) -> None:
    ours = {name: one for name, one in services.items() if one["image"].startswith("penstroke-")}
    assert len(ours) == 8
    for name, one in ours.items():
        assert one.get("read_only") is True, f"{name} can write into its own image"
        assert one.get("cap_drop") == ["ALL"], f"{name} keeps rights of an administrator"
        assert one.get("security_opt") == ["no-new-privileges:true"], f"{name} can gain rights"


def test_only_this_machine_reaches_the_pages_and_nobody_the_database(
    services: dict[str, Any],
) -> None:
    published = {
        name: {port["host_ip"] for port in one["ports"]}
        for name, one in services.items()
        if one.get("ports")
    }
    assert published == {"front-door": {"127.0.0.1"}, "test-sign-in": {"127.0.0.1"}}
