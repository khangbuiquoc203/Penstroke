"""When the model provider is out of reach, people still get help, and approvals still count."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from penstroke.core.database import run
from penstroke.model_gateway.gateway import NoProvider, ProviderError
from penstroke.model_gateway.scripted import ScriptedModel
from tests.asking import ask, work
from tests.browsing import Visitor, run_front_door
from tests.handbooks import publish_folder, write
from tests.leave import act, add_company_with_leave, add_proposal, outcomes, rows

if TYPE_CHECKING:
    from pathlib import Path
    from uuid import UUID

    from penstroke.model_gateway.gateway import Provider, Request
    from proofs.throwaway import Database
    from tests.leave import Stored


@pytest.fixture
def clef(database: Database, tmp_path: Path) -> UUID:
    """Return a company with a handbook and leave."""
    company_id = add_company_with_leave(database)
    run(publish_folder(database, "clef", write(tmp_path, vacation="Everyone gets 10 days.")))
    return company_id


def _blocked(_: Request) -> str:
    raise ProviderError


@pytest.mark.parametrize("provider", [ScriptedModel(_blocked), NoProvider()])
def test_a_question_gives_matching_passages_and_says_why(
    database: Database, clef: UUID, provider: Provider
) -> None:
    turn = ask(database, clef, "How many days of vacation do I get?")
    work(database, provider)
    page = open_page(database, f"/turns/{turn.who.turn_id}")
    assert "Written answers are not available right now" in page
    assert "Everyone gets 10 days." in page


def test_an_open_card_can_still_be_confirmed_and_is_recorded(
    database: Database, clef: UUID
) -> None:
    """Only the front door and the action service run. No other part, and no model."""
    card = add_proposal(database, clef)
    assert run(confirm(database, card)) == 202
    act(database)
    assert outcomes(database) == [("done", None)]
    assert rows(database, "SELECT outcome FROM audit_entry") == [("done",)]
    assert "Recorded. Your leave is booked." in open_page(database, f"/proposals/{card.id}")


async def confirm(database: Database, card: Stored) -> int:
    """Press the button on a card, and return the status of the reply."""
    async with run_front_door(database) as app:
        visitor = Visitor(app)
        visitor.sign_in_as()
        decision = {"verdict": "approve", "content_hash": card.hash.hex()}
        return (await visitor.post(f"/proposals/{card.id}/decision", decision)).status_code


def open_page(database: Database, path: str) -> str:
    """Return what the person sees."""

    async def go() -> str:
        async with run_front_door(database) as app:
            visitor = Visitor(app)
            visitor.sign_in_as()
            return (await visitor.get(path)).raise_for_status().text

    return run(go())
