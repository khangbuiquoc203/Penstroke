# Operator command

**Responsibility**: what a person does to run an installation: change the database structure, load companies and employees, and check the walls. It is not a running part.

**Interfaces**: `penstroke <command>`. Exit code 0 means success, 1 refused or failed, 2 wrong usage. Errors go to stderr. `--json` prints machine-readable output.

| Command | Account |
| --- | --- |
| `migrate` | migration |
| `handbook publish <company> <folder>` | ingestion |
| `samples load [--all]` | operator and ingestion |
| `actions stuck`, `actions retry <proposal>` | operator |
| `retention run` | cleanup |
| `person forget <company> <number>`, `company remove <company>` | cleanup |
| `keys create <private> <public>` | none: it only writes files |
| `company add <file>`, `employees import <company> <file>`, `check walls` | operator |

**When something fails**: a file is loaded completely or not at all, and every bad row is listed at once.

A confirmed request that failed three times is listed by `actions stuck`, without a name or dates. After the cause is fixed, `actions retry` puts it back. Every rule is then checked again, and it can still be recorded only once.

## Deleting

**`retention run` must run every day.** Nothing does this by itself yet, so add it to the scheduler of your machine: `docker compose run --rm ops penstroke retention run`. It covers the companies in `PENSTROKE_FRONT_DOOR_COMPANIES`, and shows how many rows it deleted for each. The periods are fixed:

| Data | Kept |
| --- | --- |
| Conversations, answers and daily counts | 90 days |
| A handbook that was replaced | 1 hour |
| Proposals and decisions | 1 year, and never while the request still waits to be recorded |
| Recorded leave and the audit trail | 7 years |
| Employees and their allowances | until you remove them |

**`person forget`** deletes who the person is, what they asked and what they were told. Proposals, recorded leave and the audit trail keep only the number until their time is over. First remove the person from your sign-in and wait 8 hours, because a session lasts that long and could write new questions. It is refused while a confirmed request still waits.

**`company remove`** asks for the name again, and deletes every row or none. Then it asks the database for all its tables and looks for the company in each. First take the company out of `PENSTROKE_FRONT_DOOR_COMPANIES` and restart the parts.

**Backups are yours.** Penstroke makes none, so deleted data lives on in your backups until they expire. The design allows 35 days.

**Proven by**: `tests/integration/test_retention.py`, `tests/integration/test_forget_and_remove.py`, `tests/contract/test_cli_cleanup.py`, controls in `tests/controls/test_cleanup_controls.py`, `tests/contract/test_cli.py`, `tests/contract/test_cli_handbook.py` and `tests/contract/test_cli_actions.py`.

**Choices**

- **Deleting has an account of its own.** [Why, and what it exposes](../decisions/0021-cleanup-account.md).
- **The employee file gives each person a number.** The operator account is behind both walls, so it cannot list people to find a free number. The number should mean nothing outside Penstroke.
- **A number that still has recorded leave cannot be given to a new person.** Otherwise the new person would see the old one's leave. Limit: the operator account cannot see old proposals, so it cannot check those. Never reuse a number.
- **An empty allowance cell changes nothing.** To take days away, write 0.
- **People missing from a new file stay unchanged.** To end someone's access, set `active_until`. Rejected: removing missing people, because a cut-off file would then lock everyone out.
