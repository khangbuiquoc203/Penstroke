"""Print every question for review, and check that each quote is on its page."""

from __future__ import annotations

import hashlib
import sys
from urllib.parse import quote

from penstroke.ops import samples
from proofs import questions


def main() -> int:
    """Return 1 if a page has changed, or does not hold its quote."""
    every = questions.load()
    problems = 0
    for name, sample in samples.read_manifest().items():
        mine = [question for question in every if question.company == name]
        wanted = sorted({source.page for question in mine for source in question.sources})
        expected = samples.read_checksums(sample)
        found = samples.download(sample, wanted)
        changed = [p for p in wanted if hashlib.sha256(found[p]).hexdigest() != expected[p]]
        pages = {page: content.decode() for page, content in found.items()}
        folder = f"{sample.folder}/" if sample.folder else ""
        address = f"https://github.com/{sample.repository}/blob/{sample.commit}/{folder}"
        for question in mine:
            missing = questions.missing_quotes(question, pages)
            problems += len(missing)
            print(f"\n[{question.id}] {question.ask}\n  Answer: {question.answer}")
            for source in question.sources:
                mark = "NOT ON THE PAGE" if source.page in missing else "on the page"
                print(f'  "{source.quote}" ({mark})\n  {address}{quote(source.page)}')
            print(f"  Checked by: {question.checked_by or 'nobody yet'}")
        problems += len(changed)
        for page in changed:
            print(f"\n{name}: {page} is not the pinned page")
    waiting = sum(not question.is_checked for question in every)
    print(f"\n{len(every)} questions, {waiting} not checked by a person, {problems} problems")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
