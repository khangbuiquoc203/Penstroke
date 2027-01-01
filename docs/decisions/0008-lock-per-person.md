# 0008. One lock per person while acting

- **Status**: accepted
- **Date**: 2026-12-31
- **Decided by**: the building agent, within the choices that the design leaves free. Not yet reviewed by a person
- **Touches**: INV-12

## Question

Two approved requests of one person can be handled at the same moment. Each could see enough balance. How do we stop that?

## Criteria

1. Control: business rules hold at the moment of acting.
2. The action service gets no permission that it does not need.
3. Simple to test with the protection removed.

## Options

| Option | Evidence for and against | Label |
| --- | --- | --- |
| A transaction-level advisory lock on company and person | Needs no table permission. The database does not force code to take it | Documented |
| Lock the employee row | Needs permission to change employees, which the action service must not have | Documented |
| Serializable transactions with retries | The database finds every conflict, but every action needs a retry path | Assumed |
| No lock | The simplest. Two requests can overdraw the balance | Calculated |

## Decision

The advisory lock, taken before the balance is read, in the only function that acts.

The tools server takes the same lock before it counts today's proposals of a person. Otherwise two turns at the same moment could pass the daily limit together. It changes no balance.

## Best argument against

A future second function could forget the lock. A test with the lock removed must fail, and there must stay one function that acts.

## Look again when

Something other than the action service needs to change a balance.

## Sources

- [Explicit locking, advisory locks, PostgreSQL 18](https://www.postgresql.org/docs/18/explicit-locking.html#ADVISORY-LOCKS), read on 2026-12-31
- [SELECT, PostgreSQL 18](https://www.postgresql.org/docs/18/sql-select.html), row locks need the `UPDATE` permission, read on 2026-12-31
