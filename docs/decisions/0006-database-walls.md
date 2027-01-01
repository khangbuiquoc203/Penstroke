# 0006. Walls by row-level security, forced, set for one transaction

- **Status**: accepted
- **Date**: 2026-12-31
- **Decided by**: the building agent, within the choices that the design leaves free. Not yet reviewed by a person
- **Touches**: INV-1, INV-11, INV-13

## Question

How does the database itself keep companies apart, and people within a company?

## Criteria

1. Isolation: a forgotten filter returns nothing.
2. Isolation: a reused connection carries nothing over.
3. An automatic check can compare every wall with a written contract.
4. Cost for many small companies.

## Options

| Option | Evidence for and against | Label |
| --- | --- | --- |
| Row-level security, forced on every table, with company and person set for one transaction | One rule per table, readable from the catalogue. Owners and superusers skip it unless it is forced | Tested |
| A schema or database per company | Stronger, but costly for many small companies. The design offers it later as a higher level | Assumed |
| Filters in the code | The simplest. One forgotten filter is a leak, so the design rules it out | Documented |

## Decision

Row-level security. One procedure, `build_wall`, creates every wall, so that all are the same. If no company is set, a table looks empty and accepts nothing.

Three details matter:

- After a transaction, PostgreSQL returns an **empty text** for a setting that existed only inside it, not a missing value. The rule treats both as "nothing".
- Unique keys ignore walls and can reveal that a row exists. So every key starts with the company, and with the person where a browser chooses the ID.
- The database sets all times. No part has permission to write them, so a decision cannot be backdated.

## Best argument against

Code that has taken over a part can set any company it likes. The design accepts this in section 5.4 and limits the damage to one installation.

## Look again when

A company needs its own keys, or fills most of an installation.

## Sources

- [Row security policies, PostgreSQL 18](https://www.postgresql.org/docs/18/ddl-rowsecurity.html), read on 2026-12-31
