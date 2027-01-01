"""Write `samples/checksums/` for the commits in `samples/manifest.toml`. Read the changes first."""

from __future__ import annotations

import hashlib

from penstroke.ops import samples


def main() -> None:
    """Download every page once and write down its SHA-256."""
    for sample in samples.read_manifest().values():
        pages = samples.download(sample, samples.list_pages(sample))
        lines = [f"{hashlib.sha256(page).hexdigest()}  {path}\n" for path, page in pages.items()]
        file = samples.FOLDER / "checksums" / f"{sample.name}.sha256"
        file.write_text("".join(lines), encoding="utf-8", newline="\n")
        print(f"{sample.name}: {len(lines)} pages")


if __name__ == "__main__":
    main()
