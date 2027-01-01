"""Ask a question in the running installation, with the browser that is named: chrome or msedge."""

from __future__ import annotations

import sys

from playwright.sync_api import expect, sync_playwright

ADDRESS = "http://clef.localhost:8080"


def main(channel: str) -> None:
    """Sign in as a sample person, ask, and open the first source."""
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel=channel)
        page = browser.new_page()
        page.set_default_timeout(60_000)
        page.goto(ADDRESS)
        page.get_by_role("link", name="Ada Rivers").click()
        page.get_by_label("Your question").fill("How many vacation days do I get?")
        page.get_by_role("button", name="Send").click()
        source = page.locator('a[href*="/citations/"]').first
        source.wait_for()
        source.click()
        expect(page.locator(".passage")).to_contain_text("vacation", ignore_case=True)
        browser.close()
    sys.stdout.write(f"{channel}: got passages from the handbook and opened a source\n")


if __name__ == "__main__":
    main(sys.argv[1])
