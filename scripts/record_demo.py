"""Record one real session in the running installation: python -m scripts.record_demo FOLDER.

It asks a question, opens the source, asks for leave and confirms the card. Nothing is cut and
nothing is faster than it was. If a step does not appear, it stops and saves no recording. It needs
ffmpeg, and writes `demo.mp4` and the smaller `demo.gif`.
"""

from __future__ import annotations

import base64
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import TYPE_CHECKING, Any

from playwright.sync_api import expect, sync_playwright

from scripts.first_answer import ADDRESS

if TYPE_CHECKING:
    from playwright.sync_api import CDPSession, Locator, Page, ViewportSize

SIZE: ViewportSize = {"width": 1120, "height": 640}
LONGEST = 90.0  # seconds
_PATIENCE = 90_000  # milliseconds, for a model on a slow card
_LAST_PICTURE = 3.0  # seconds
# A browser films no mouse pointer, so a dot shows where the next click goes.
_POINTER = """addEventListener('DOMContentLoaded', () => {
  const dot = document.createElement('div');
  Object.assign(dot.style, {position: 'fixed', width: '20px', height: '20px', zIndex: 99999,
    borderRadius: '50%', background: 'rgb(37 99 235 / 45%)', border: '2px solid rgb(37 99 235)',
    pointerEvents: 'none', transform: 'translate(-50%, -50%)', left: '-40px'});
  dot.popover = 'manual'; dot.style.margin = 0; dot.style.padding = 0;
  document.documentElement.append(dot);
  addEventListener('mousemove', at => { dot.hidePopover(); dot.showPopover();
    dot.style.left = at.clientX + 'px'; dot.style.top = at.clientY + 'px'; });
});"""


class Film:
    """The pictures that the browser sends, each with its moment."""

    def __init__(self, browser: CDPSession, folder: Path) -> None:
        self._browser, self._folder = browser, folder
        self._moments: list[float] = []
        browser.on("Page.screencastFrame", self._keep)
        browser.send("Page.startScreencast", {"format": "png", "everyNthFrame": 1})

    def _keep(self, frame: dict[str, Any]) -> None:
        picture = self._folder / f"{len(self._moments):05}.png"
        picture.write_bytes(base64.b64decode(frame["data"]))
        self._moments.append(frame["metadata"]["timestamp"])
        self._browser.send("Page.screencastFrameAck", {"sessionId": frame["sessionId"]})

    def finish(self) -> tuple[Path, float]:
        """Return the list of pictures with their times, and the length of the film."""
        self._browser.send("Page.stopScreencast")
        following = [*self._moments[1:], self._moments[-1] + _LAST_PICTURE]
        lines = ["ffconcat version 1.0"]
        for number, (now, then) in enumerate(zip(self._moments, following, strict=True)):
            lines += [f"file {number:05}.png", f"duration {max(then - now, 0.001):.4f}"]
        # Without its name once more, ffmpeg shows the last picture for an instant only.
        lines.append(f"file {len(self._moments) - 1:05}.png")
        pictures = self._folder / "pictures.txt"
        pictures.write_text("\n".join(lines) + "\n", encoding="utf-8")
        return pictures, following[-1] - self._moments[0]


def _click(page: Page, target: Locator) -> None:
    target.scroll_into_view_if_needed()
    box = target.bounding_box()
    if box is None:
        sys.exit("There is nothing to click")
    page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2, steps=12)
    page.wait_for_timeout(500)
    target.click()


def _ask(page: Page, words: str) -> None:
    field = page.get_by_label("Your question")
    _click(page, field)
    field.press_sequentially(words, delay=35)
    page.wait_for_timeout(600)
    _click(page, page.get_by_role("button", name="Send"))


def _session(page: Page) -> None:
    _click(page, page.get_by_role("link", name="Ada Rivers"))
    _ask(page, "How many vacation days do I get?")
    source = page.locator("a.citation").first
    source.wait_for()
    page.wait_for_timeout(3000)
    _click(page, source)
    expect(page.locator(".passage")).to_contain_text("vacation", ignore_case=True)
    page.wait_for_timeout(4000)
    page.goto(ADDRESS)
    page.wait_for_timeout(700)
    _ask(page, "I'd like vacation from Monday 9 August to Wednesday 11 August 2027.")
    confirm = page.get_by_role("button", name="Confirm")
    confirm.wait_for()
    page.wait_for_timeout(5000)
    _click(page, confirm)
    expect(page.locator(".card")).to_contain_text("Recorded")
    page.wait_for_timeout(2000)


def _ffmpeg(*arguments: str) -> None:
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", *arguments], check=True)


def main(folder: Path) -> None:
    """Record, and write both files."""
    folder.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as pictures, sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="chrome")
        context = browser.new_context(viewport=SIZE, color_scheme="light")
        context.set_default_timeout(_PATIENCE)
        expect.set_options(timeout=_PATIENCE)
        page = context.new_page()
        page.add_init_script(_POINTER)
        page.goto(ADDRESS)
        film = Film(context.new_cdp_session(page), Path(pictures))
        page.wait_for_timeout(1000)
        _session(page)
        listed, seconds = film.finish()
        browser.close()
        if seconds > LONGEST:
            sys.exit(f"The session took {seconds:.0f} seconds, more than {LONGEST:.0f}")
        source = ["-f", "concat", "-i", str(listed)]
        _ffmpeg(*source, "-vf", "fps=30,format=yuv420p", "-c:v", "libx264", "-crf", "18",
                "-movflags", "+faststart", "-t", f"{seconds:.2f}",
                str(folder / "demo.mp4"))  # fmt: skip
        small = "fps=10,scale=960:-1:flags=lanczos,split[a][b]"
        palette = "[a]palettegen=max_colors=128:stats_mode=diff[p]"
        drawn = "[b][p]paletteuse=dither=none:diff_mode=rectangle"
        _ffmpeg("-i", str(folder / "demo.mp4"), "-filter_complex",
                f"{small};{palette};{drawn}", "-loop", "0",
                str(folder / "demo.gif"))  # fmt: skip
    for name in ("demo.mp4", "demo.gif"):
        size = (folder / name).stat().st_size / 1e6
        sys.stdout.write(f"{name}: {seconds:.0f} seconds, {size:.1f} MB\n")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
