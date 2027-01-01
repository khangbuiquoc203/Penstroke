"""Without the check of the credential, anyone could read a handbook. The tests must notice."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import pytest
from mcp import MCPError

from penstroke.core.credential import CredentialVerifier
from penstroke.core.database import run
from proofs.serving import run_tools_server
from tests.handbooks import add_company, publish_folder, start_turn, write

if TYPE_CHECKING:
    from pathlib import Path

    from proofs.throwaway import Database

pytestmark = pytest.mark.control


def test_without_the_check_nonsense_opens_a_handbook(
    database: Database, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    company_id = add_company(database, "clef")
    run(publish_folder(database, "clef", write(tmp_path / "clef", vacation="Fifteen days.")))
    who = start_turn(database, company_id)

    async def search() -> Any:  # noqa: ANN401
        async with (
            run_tools_server(database.url("tools_server")) as server,
            server.client("nonsense") as client,
        ):
            return await client.call_tool("search_handbook", {"query": "vacation"})

    with pytest.RaisesGroup(MCPError, flatten_subgroups=True, allow_unwrapped=True):
        run(search())

    monkeypatch.setattr(CredentialVerifier, "verify", lambda _self, _credential: who)
    found = run(search())
    assert "Fifteen days." in str(found.structured_content)
