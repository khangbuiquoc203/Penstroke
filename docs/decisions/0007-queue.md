# 0007. Two plain tables as queues

- **Status**: accepted
- **Date**: 2026-12-31
- **Decided by**: the building agent, within the choices that the design leaves free. Not yet reviewed by a person
- **Touches**: INV-4, INV-9, INV-14

## Question

How do turns and approved actions reach their workers?

## Criteria

1. Durability: a decision and its job are saved together.
2. Control: each queue has its own permissions.
3. Fair turns between companies.
4. A slow worker cannot overwrite a newer one.

## Options

| Option | Evidence for and against | Label |
| --- | --- | --- |
| Two tables of our own, read with `SKIP LOCKED`, with a lease and a lease number | PostgreSQL documents `SKIP LOCKED` for tables that work like queues. Meets all four, but we must prove it ourselves | Documented |
| Procrastinate 3.12 or PgQueuer 2.5 | Maintained libraries on PostgreSQL. They own their tables, so fairness, lease numbers and permissions would need changes around them. Judged from their documentation, not a trial | Assumed |
| A separate message broker | Common, but a decision and its job could no longer share one transaction | Calculated |

## Decision

Our own tables. A job on the action queue must refer to a saved decision. Our [protocol check](../../proofs/protocol/README.md) showed that an approval can otherwise be lost.

**A pause before the next attempt**, added on 2027-01-01. A question that failed waits 3 seconds, and then 9.

| Option | Evidence for and against | Label |
| --- | --- | --- |
| Try again at once, as we did first | In the [kill tests](../../proofs/kill/README.md), a tools server that was just starting again used up all three attempts within seconds | Tested |
| Wait until the lease ends, 15 seconds each time | Survives longer restarts, but every short fault costs the person half a minute | Calculated |
| **3 and then 9 seconds** | Survives a restart of about 12 seconds. A question that can never succeed ends about 12 seconds later than before | Calculated |

During its pause, a question still counts as running for its company. So a company whose questions fail gets fewer turns meanwhile, and the others are not held up.

## Best argument against

Hand-written queues are a classic source of bugs. The exhaustive check and tests that kill real processes exist for that reason.

## Look again when

Those tests find a bug that a maintained library would have prevented.

## Sources

- [SELECT, PostgreSQL 18](https://www.postgresql.org/docs/18/sql-select.html), the section on `SKIP LOCKED`, read on 2026-12-31
