"""What a first visit costs: how much is sent, and how soon the page can be used."""

from __future__ import annotations

import json
import os
from pathlib import Path
from time import perf_counter
from typing import TYPE_CHECKING, Any

import pytest

from penstroke.model_gateway.scripted import ScriptedModel
from proofs.report import Report
from proofs.whole_system import everything_in_background
from tests.screens import PEOPLE

if TYPE_CHECKING:
    from playwright.sync_api import Browser

    from proofs.throwaway import Database

_BYTES_A_SECOND = 10_000_000 / 8
_DELAY = 40  # milliseconds for each request, as on a usual connection
_MOST_BYTES = 150_000
_MOST_SECONDS = 1.0


def test_a_first_visit_is_small_and_quick(
    browser: Browser, browser_name: str, database: Database, screens: dict[str, str]
) -> None:
    if browser_name != "chrome":
        pytest.skip("only Chrome can be slowed down and asked for the bytes")
    assert screens
    sent: list[float] = []
    with everything_in_background(database, ScriptedModel(lambda _: ""), PEOPLE) as system:
        context = browser.new_context()
        page = context.new_page()
        network = context.new_cdp_session(page)
        network.on("Network.loadingFinished", lambda one: sent.append(one["encodedDataLength"]))
        network.send("Network.enable")
        slow = {"offline": False, "latency": _DELAY}
        speed = {"downloadThroughput": _BYTES_A_SECOND, "uploadThroughput": _BYTES_A_SECOND}
        network.send("Network.emulateNetworkConditions", slow | speed)

        seconds = []
        started = perf_counter()
        page.goto(system.addresses.of("clef"))
        page.get_by_role("link", name=PEOPLE[0].name).focus()
        seconds.append(perf_counter() - started)
        started = perf_counter()
        page.get_by_role("link", name=PEOPLE[0].name).click()
        page.get_by_label("Your question").focus()
        seconds.append(perf_counter() - started)
        context.close()

    results: dict[str, Any] = {
        "bytes": round(sum(sent)),
        "seconds_until_sign_in_works": round(seconds[0], 2),
        "seconds_until_a_question_can_be_typed": round(seconds[1], 2),
    }
    passed = sum(sent) <= _MOST_BYTES and max(seconds) <= _MOST_SECONDS
    if folder := os.environ.get("PENSTROKE_SAVE_REPORTS"):
        conditions = {
            "connection": "10 Mbit/s, 40 ms for each request, simulated by Chrome",
            "goal": f"at most {_MOST_BYTES} bytes, and {_MOST_SECONDS} second for each page",
            "visit": "nothing stored before. The sign-in page, then the start page",
        }
        Report("first_visit", passed, conditions, 1, results).save(Path(folder))
    assert passed, json.dumps(results)
