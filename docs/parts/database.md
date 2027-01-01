# Database

**Responsibility**: keep all state, and enforce who may see and change it.

**Interfaces**: the numbered files in `migrations/`. [access.toml](../../migrations/access.toml) states every permission and wall. `penstroke check walls` compares it with the live database.

**When something fails**: a migration is applied completely or not at all. A changed or missing migration file is refused. If a wall or permission differs from the contract, `check walls` names it and returns an error.

**Proven by**: `tests/contract/test_database_access.py` tries every account on every table, `tests/integration/test_walls.py` tries to look across walls, and `tests/integration/test_catalogue_check.py` checks the checker.

**Choices**

- **The contract is written twice on purpose**: once as SQL that grants, once as `access.toml` that states. Rejected: generating one from the other, because a mistake would then appear in both and the check would find nothing.
- **Times are set by the database**, and no account may write them.
- **No table is shared between queues and private data.** Queues have no wall, because a worker must see the jobs of all companies. They hold identifiers and the credential only.

See decisions [0005](../decisions/0005-postgresql.md), [0006](../decisions/0006-database-walls.md), [0007](../decisions/0007-queue.md) and [0010](../decisions/0010-access-additions.md).
