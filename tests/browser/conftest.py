"""A real browser: Chrome, which every GitHub runner has, unless another one is chosen."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.serialization import Encoding, NoEncryption, PrivateFormat
from cryptography.x509.oid import NameOID
from playwright.sync_api import sync_playwright

from penstroke.core.database import run
from proofs import whole_system
from tests.browser.checking import watch
from tests.handbooks import publish_folder, write
from tests.screens import add_every_screen

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path

    from playwright.sync_api import Browser, Page

    from proofs.throwaway import Database


BROWSERS = ("chrome", "firefox", "webkit")


def pytest_addoption(parser: pytest.Parser) -> None:
    """Let people choose the browser: pytest tests/browser --browser-name firefox."""
    parser.addoption("--browser-name", choices=BROWSERS, default="chrome")


@pytest.fixture
def browser_name(request: pytest.FixtureRequest) -> str:
    """Return the chosen browser. The option is unknown if pytest starts in another folder."""
    return str(request.config.getoption("--browser-name", "chrome"))


@pytest.fixture(scope="session")
def certificate(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """Make a key and a certificate that only this test run knows."""
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "localhost")])
    now = datetime.now(UTC)
    made = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(days=1))
        .not_valid_after(now + timedelta(days=1))
        .sign(key, hashes.SHA256())
    )
    secret = key.private_bytes(Encoding.PEM, PrivateFormat.PKCS8, NoEncryption())
    path = tmp_path_factory.mktemp("certificate") / "localhost.pem"
    path.write_bytes(secret + made.public_bytes(Encoding.PEM))
    return path


@pytest.fixture(autouse=True)
def _https_for_safari(
    browser_name: str, certificate: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Set the certificate before anything starts, because the address depends on it."""
    if browser_name == "webkit":
        monkeypatch.setattr(whole_system, "CERTIFICATE", certificate)


@pytest.fixture
def browser(browser_name: str) -> Iterator[Browser]:
    """Start the Chrome of this machine, or an engine that Playwright has downloaded.

    For each test, because Playwright keeps a loop running in the thread, and other tests need it.
    """
    with sync_playwright() as playwright:
        if browser_name == "chrome":
            started = playwright.chromium.launch(channel="chrome")
        else:
            started = getattr(playwright, browser_name).launch()
        yield started
        started.close()


@pytest.fixture
def page(browser: Browser) -> Iterator[Page]:
    """Return a page of a fresh profile, which gives up after 10 seconds.

    The test also fails if the browser reports a broken rule of the content policy, an error in
    our script, or a request to another address.
    """
    context = browser.new_context(reduced_motion="reduce", ignore_https_errors=True)
    context.set_default_timeout(10_000)
    found = watch(context)
    yield context.new_page()
    context.close()
    assert found == []


@pytest.fixture
def unwatched_page(browser: Browser) -> Iterator[Page]:
    """Return a page for a control that breaks the rules on purpose."""
    context = browser.new_context(ignore_https_errors=True)
    context.set_default_timeout(10_000)
    yield context.new_page()
    context.close()


@pytest.fixture
def screens(database: Database) -> dict[str, str]:
    """Return the address of every screen, by its name."""
    return add_every_screen(database)


@pytest.fixture
def handbook(database: Database, screens: dict[str, str], tmp_path: Path) -> None:
    """Publish a handbook for the company of the screens."""
    assert screens
    pages = write(tmp_path, vacation="Everyone gets 15 days of vacation.")
    with ThreadPoolExecutor() as pool:  # Playwright already runs a loop in this thread
        pool.submit(lambda: run(publish_folder(database, "clef", pages))).result()
