# 0013. How the handbook is searched

- **Status**: accepted
- **Date**: 2026-12-31. The questions, criteria and rule below were written before any comparison
- **Decided by**: the rule below, on questions that the owner had checked. The record itself is not yet reviewed by a person
- **Touches**: the tools server, ingestion, and every answer

## Question

Which way of searching finds the right page, and is it worth its weight?

## Criteria

These must hold, or an option is out:

1. **Isolation**: a search reads one version of one company, as the database walls require.
2. **Residency**: no handbook text and no question goes to another provider for search.
3. **Availability**: search works while the model provider is down.

Then, among those left:

4. **The right page is in the first 5 results**, over the 24 questions that have an answer. Where two pages disagree, both must be there.
5. **Simplicity**, in the order of the table below. Speed and cost are reported, but do not decide unless a search takes over 200 ms.

## Options

From simplest to most complex. All of them compare every passage of the version, without an approximate index.

| | Option | What it adds | What we know now | Label |
| --- | --- | --- | --- | --- |
| 1 | Words only (PostgreSQL full-text) | Nothing | Misses questions that use other words than the page | Assumed |
| 2 | Meaning only, `bge-small-en-v1.5` | A 67 MB model, and minutes of work for a large handbook | 7.1 ms per question on 2 threads | Measured |
| 3 | Option 2 merged with words | A second list and a merge by position | pgvector's documentation describes this pairing | Documented |
| 4 | Meaning only, `granite-embedding-small-english-r2` | A 180 MB model | 9.0 ms per question on 2 threads | Measured |
| 5 | Option 4 merged with words | As option 3 | | Documented |

A hosted embedding service fails criteria 2 and 3, so it is not compared.

## The rule

Start with option 1. Go down the table. An option replaces the current winner only if it finds the right page for **at least 3 more questions**, counting those it gains minus those it loses.

Why 3: if two options were equally good and differed on three questions, one of them would win all three by luck 1 time in 8. With two questions it would be 1 in 4. Three is still weak evidence, but 24 questions cannot give much more. When in doubt, this rule keeps the simpler option.

The comparison is made question by question, on the same passages, with each handbook in its own version. The report shows for every option the share with its 95% range, the result for each handbook, and the questions on which options differ. It takes at most one day. If it is not clear by then, the simpler option wins.

The rule and the questions are not changed after the first result. If a question turns out to be wrong, it is corrected, everything is run again, and this record says so.

**The score of the winner may be too good**, because the same questions chose it. An independent score needs new questions.

Whatever wins, the project's own limits apply to it: below 70%, search is fixed before anything is built on it. The goal is 85%.

## Result

Right page among the first 5, for the 24 questions with an answer:

| Option | Right | 95% range | Clef | CivicActions | PostHog | Slow search |
| --- | --- | --- | --- | --- | --- | --- |
| 1. Words only | 8 (33%) | 18 to 53% | 4 of 8 | 3 of 8 | 1 of 8 | 70 ms |
| **2. `bge-small`** | **23 (96%)** | **80 to 99%** | 8 of 8 | 8 of 8 | 7 of 8 | 26 ms |
| 3. `bge-small` and words | 18 (75%) | 55 to 88% | 6 of 8 | 5 of 8 | 7 of 8 | 83 ms |
| 4. `granite-small` | 23 (96%) | 80 to 99% | 8 of 8 | 8 of 8 | 7 of 8 | 28 ms |
| 5. `granite-small` and words | 17 (71%) | 51 to 85% | 5 of 8 | 5 of 8 | 7 of 8 | 80 ms |

"Slow search" is the 95th percentile on one 12-thread machine, one search at a time. [The report](../../proofs/reports/search.json) has every question. Repeat it with `uv run python -m proofs.search`.

- Option 2 finds 15 more than option 1. No later option finds a question that option 2 misses.
- Adding words made both models worse. A question shares common words with many pages, and those push the right page down.
- All options miss the same question: the one where two pages disagree and both must be found.

**The first run gave another winner, because of a fault in our query.** Options 2 to 5 took 262 to 352 ms, over the limit of 200 ms, so the rule chose words only. PostgreSQL converted the question's numbers again for each of 5,472 passages. We fixed the query, added [a test](../../tests/integration/test_search_plan.py), and ran everything again. The number of right pages was the same for every option in both runs. The questions, the criteria and the rule were not changed.

## Decision

Option 2: by meaning only, with `bge-small-en-v1.5`. The right page settled it, and then simplicity against option 4.

The other model and the queries with words are now only in `proofs/search/`. The column for word search stays in the database, because the comparison needs it.

A handbook published with another model is no longer searched by words. The search fails until the handbook is published again. Right a third of the time is worse than an honest failure.

## Best argument against

Thirty questions, drafted by an agent that had read the pages, may favour the wrong option. Few of them contain a rare name, code or number, where search by words is strong and search by meaning is weak. Our word search is also a simple one: it does not count rare words for more. A better one, or one used only for rare words, was not compared.

## Look again when

- There are 100 checked questions, or real ones from a pilot.
- People search for exact names or codes and do not find them.
- A handbook is not in English. Both models and the word search are for English only.
- A company passes 50,000 passages, where exact search becomes slow.

## Sources

- [pgvector 1.0.0](https://github.com/pgvector/pgvector/blob/v1.0.0/README.md), on exact search and on pairing with full-text search, read on 2026-12-31
- We found no independent, current comparison of these two models on questions about handbooks. That is why our own questions decide.
