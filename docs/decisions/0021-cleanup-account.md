# 0021. An account that can only delete

- **Status**: accepted
- **Date**: 2026-12-31
- **Decided by**: the owner of the project, who approved the exception to the wall between people. The code still waits for a review by a person
- **Touches**: INV-11 (nothing of a colleague is visible), INV-3 (what each account may do)

## Question

Private rows can be reached only if both the company and the person match. When someone is forgotten, their employee row goes, and recorded leave keeps only a number for up to 7 years. Later, nobody can list these numbers. So who deletes those rows when their time is over?

## Criteria

1. Everything is deleted on time, also what belongs to people who were forgotten.
2. No running part gains a way to read or delete what belongs to someone else.
3. As little as possible can go wrong if the account's password leaks.
4. The database enforces the limits, not our code.

## Options

| Option | Evidence for and against | Label |
| --- | --- | --- |
| The operator account also deletes | One account less. But it can already add and change employees, and would then also reach the private rows of everyone | Calculated |
| An account that skips row rules (`BYPASSRLS`) | Simple, but it would see all companies at once. PostgreSQL applies no row rule to it | Documented |
| Functions that run with their owner's rights | The caller needs no rights on tables. But the limits are then in our code, and our wall check refuses such functions | Calculated |
| Keep a list of forgotten numbers, and clean up person by person | No exception is needed. But a list of who asked to be forgotten is itself data about them, and a number missing from it is never cleaned up, without anyone noticing | Calculated |
| **An account of its own. Private rows match on company only, and it can delete, but not add, change or read texts** | Meets all four criteria. The price is below | Tested |

## Decision

The last option. [The migration](../../migrations/0007_cleanup.sql) gives the account two rules for each private table, one to read and one to delete. It can read only identifiers and dates, column by column. PostgreSQL combines the rules for one table with OR, so these two are named for this account alone, and [the wall check](../parts/operator.md) reports any other.

Only three commands use it: `retention run`, `person forget` and `company remove`. Its password belongs to the operator command, never to a running part.

## What this exposes

Whoever has the password can delete everything of any company, the audit trail included, after naming its ID. They can see which numbers asked something and when, but no name, text or kind of leave. Copies of the audit trail that cannot be changed are planned, and are the real answer to this. Until then, backups are.

## Best argument against

One password can now destroy the audit trail. No account could do that before, except the one that owns the tables.

## Look again when

The audit trail is also copied to a place where it cannot be changed. Then this account need not be trusted with it.

## Sources

- [Row security policies, PostgreSQL 18](https://www.postgresql.org/docs/18/ddl-rowsecurity.html): how rules combine, who skips them, and that foreign keys always see all rows. Read on 2027-01-01
- [CREATE POLICY, PostgreSQL 18](https://www.postgresql.org/docs/18/sql-createpolicy.html): deleting with a condition also needs a rule to read. Read on 2027-01-01
