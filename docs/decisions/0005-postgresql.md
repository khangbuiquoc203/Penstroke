# 0005. PostgreSQL 18 with pgvector 1.0

- **Status**: accepted
- **Date**: 2026-12-31
- **Decided by**: the building agent, within the choices that the design leaves free. Not yet reviewed by a person
- **Touches**: all stored data

## Question

Which version of PostgreSQL? The design already fixes PostgreSQL as the only store.

## Criteria

1. Durability: a version with its early bugs fixed.
2. Long support.
3. Vector search in the same database.

## Options

| Option | Evidence for and against | Label |
| --- | --- | --- |
| PostgreSQL 18, now 18.7 | Supported until November 2030. Has had seven minor releases | Documented |
| PostgreSQL 19 | Supported a year longer, but released on 2026-11-19 with no minor release yet | Documented |
| PostgreSQL 17 | Older, with no benefit for a new project | Documented |

## Decision

PostgreSQL 18 with pgvector 1.0.0, in an image pinned by digest. Criterion 1 settled it. Nothing here needs version 19.

## Best argument against

We will have to upgrade a year earlier than with version 19.

## Look again when

PostgreSQL 19 has had two minor releases, and before a real company uses Penstroke.

## Sources

- [PostgreSQL versioning policy](https://www.postgresql.org/support/versioning/), read on 2026-12-31
- [pgvector 1.0.0](https://github.com/pgvector/pgvector), read on 2026-12-31
