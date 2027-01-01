# Ingestion

**Responsibility**: turn a folder of Markdown pages into a new handbook version, all at once or not at all. It runs as part of the operator command.

| Step | File | Does |
| --- | --- | --- |
| 1 | `read.py` | Reads every page. One unreadable page stops everything |
| 2 | `restricted.py` | Finds pages that only some people may read. One such page stops everything |
| 3 | `split.py` | Cuts pages into passages that keep their title and heading |
| 4 | `publish.py` | Calculates the embeddings, then saves the version and its passages in one transaction |

**Interfaces**: `penstroke handbook publish <company> <folder>`. It uses the ingestion account, which can add versions but not change or delete them.

**When something fails**: every problem is listed with its page, and the old version stays in use. Embeddings are calculated before the transaction starts, so a crash leaves nothing behind.

**Proven by**: `tests/integration/test_publish.py`, `tests/unit/test_restricted_pages.py`, `tests/unit/test_split.py`, `proofs/versions/` and the control in `tests/controls/test_ingestion_controls.py`.

**Choices**

- **Refuse the whole handbook if one page is restricted.** Rejected: leaving that page out, because the operator might believe that restricted pages are supported. Penstroke has no rights per page.
- **A header value that we do not know counts as restricted.** The price is a refusal that a person must look at.
- **Pages become plain text.** Comments, scripts and styles are dropped, because a reader never sees them and they are a good place to hide instructions.
- **No overlap between passages.** Rejected for now: it adds near copies to the top results. The search comparison did not need it.
