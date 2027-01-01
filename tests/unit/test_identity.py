"""Company IDs must never change: every stored row depends on them."""

from __future__ import annotations

from uuid import UUID

from penstroke.core.identity import company_id_for


def test_the_id_of_a_company_is_fixed() -> None:
    assert company_id_for("clef") == UUID("103a229f-a91a-54e8-872e-85dd90f2040c")


def test_companies_have_different_ids() -> None:
    assert company_id_for("clef") != company_id_for("clef2")
