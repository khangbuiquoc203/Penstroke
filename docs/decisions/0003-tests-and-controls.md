# 0003. Test on a real database, and remove protections only from tests

- **Status**: accepted
- **Date**: 2026-12-31
- **Decided by**: the building agent, within the choices that the design leaves free. Not yet reviewed by a person
- **Touches**: every guarantee

## Question

How do we show that a protection works, and that its test would notice if it did not?

## Criteria

1. Isolation: the test exercises the database's own walls, permissions and locks.
2. Control: no switch in the product can turn a protection off.
3. Speed: contributors run the tests often.

## Options

| Option | Evidence for and against | Label |
| --- | --- | --- |
| A real PostgreSQL in a container, one throwaway database per test process. Controls change that database or wrap a process | Uses the real walls and locks. Needs Docker | Tested |
| An in-memory database or fakes | The simplest and fastest, but has no row-level security, roles or advisory locks to test | Assumed |
| A setting in the product that disables a protection for tests | Easy to write, but the setting is itself a weakness | Assumed |

## Decision

A real database, the same image as in production, pinned by digest. Controls live in `tests/controls` and carry the marker `control`.

## Best argument against

Contributors need Docker, and tests are slower than with fakes. Unit tests therefore run without it.

## Look again when

Starting the database takes more than about 10 seconds, or contributors cannot run Docker.

## Sources

[Row security policies, PostgreSQL 18 documentation](https://www.postgresql.org/docs/18/ddl-rowsecurity.html), read on 2026-12-31: table owners, superusers and roles with `BYPASSRLS` skip the walls unless they are forced. That cannot be tested with a stand-in.
