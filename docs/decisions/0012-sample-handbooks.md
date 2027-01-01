# 0012. Three public handbooks, downloaded and checked page by page

- **Status**: accepted
- **Date**: 2026-12-31
- **Decided by**: the handbooks come from the design, which the owner approved. The building agent chose how to check them. Not yet reviewed by a person
- **Touches**: the quick start and every measurement of quality

## Question

Which handbooks do people try Penstroke with, and how do we know that everyone gets the same text?

## Criteria

1. The licence allows it, and is respected.
2. Everyone who repeats a measurement gets the same bytes.
3. The quick start takes under 10 minutes.

## Options

| Option | Evidence for and against | Label |
| --- | --- | --- |
| Real public handbooks, downloaded at a fixed commit, with a SHA-256 for each page | Real language and real mess. 606 pages checked. A changed page is named | Tested |
| The same, with one checksum for GitHub's archive | One line instead of 606. GitHub says the archive's bytes may change while its contents do not, and PostHog's holds its whole website | Documented |
| Handbooks that we write | No licence questions. Too tidy, and written by those who test on them | Assumed |

## Decision

Clef (CC0), CivicActions (CC BY 4.0) and PostHog's handbook folder (MIT). The quick start loads only Clef, because the others take minutes. No handbook text is copied into the repository.

PostHog's licence file gives MIT to `/contents/` and forbids reuse of the rest. So the script takes only `contents/handbook`.

## Best argument against

Clef's handbook is from 2016 and small. Good results on it say little about a large company's handbook. The two others are there for that.

## Look again when

A licence changes, a repository disappears, or a more typical public handbook is found.

## Sources

- [PostHog's licence file at the pinned commit](https://github.com/PostHog/posthog.com/blob/ffe776f1066f33d16dabe9622e6faab4f492235d/LICENSE), read on 2026-12-31
- [GitHub on the stability of source archives](https://docs.github.com/en/repositories/working-with-files/using-files/downloading-source-code-archives#stability-of-source-code-archives), read on 2026-12-31
