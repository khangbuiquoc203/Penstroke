# 0010. Additions to the access table

- **Status**: accepted
- **Date**: 2026-12-31
- **Decided by**: the project owner, on 2026-12-31
- **Touches**: INV-3, INV-11; section 4.1 of the design

## Question

The design's flows need access that its version 3.0 table did not grant. Which additions are safe?

## Criteria

1. Control: no part gains a way to decide or act.
2. Isolation: nothing new is exposed if a part is taken over, or it is stated.
3. Each flow in section 6 works.

## Options

| Option | Evidence for and against | Label |
| --- | --- | --- |
| Grant three reads: tools server reads proposals, front door reads decisions, action service reads actions | Each part reads only what it writes itself, or what section 5.4 already lists as exposed | Calculated |
| Keep the table and change the flows | A restarted turn could not return its first proposal, and a person could not see their own decision | Calculated |
| Copy the data into other tables | No new permissions, but two copies that can disagree | Assumed |

## Decision

The three reads, plus the supporting tables and three accounts that no running part holds: migration, operator and cleanup. They are marked † in [section 4.1](../architecture.md#41-who-may-touch-which-data).

## Best argument against

Each addition makes the table longer and harder to check by eye. The live permissions are therefore compared with [access.toml](../../migrations/access.toml) automatically.

## Look again when

A new flow needs a further permission.

## Sources

- No external standard applies. The basis is the design itself.
