# Shared code (`core`)

**Responsibility**: the few things that every part must do in exactly the same way.

| File | Does |
| --- | --- |
| `identity.py` | Turns a company's address into its ID, always the same way |
| `credential.py` | Issues and checks turn credentials |
| `keys.py` | Makes and reads the key files for credentials, and derives the key for sessions |
| `database.py` | The only way to the database. Every transaction names its company, and a person where needed |
| `queue.py` | Hands out waiting questions: fairly, one worker each, and again if a worker stops |
| `signals.py` | Wakes other parts through the database. A lost signal costs at most a short wait |
| `addresses.py` | The fixed list of companies and their web addresses |
| `balance.py` | Reads a person's balance and the holidays, and holds the lock per person |
| `leave.py` | Counts working days and finds overlaps |
| `hashing.py` | Gives the content of a proposal one fixed fingerprint |
| `settings.py`, `logging.py` | Settings that must exist at start, and logs that cannot hold private text |

**Interfaces**: plain functions and small classes. `core` may import no part.

**When something fails**: a missing setting stops the process at start and names the setting, never its value. A bad credential gives one error that does not say which check failed. A failed transaction changes nothing.

**Proven by**: `tests/contract/test_turn_credential.py`, `tests/integration/test_walls.py`, `tests/integration/test_queue.py`, `tests/unit/`, and controls in `tests/controls/test_wall_controls.py` and `tests/controls/test_answer_controls.py`.

**Choices**

- **Company IDs are calculated from the address name** (`clef` always gives the same ID). No part can look a company up before a company is set, so a lookup would need a hole in the wall. The price: a company's address name cannot change. The ID is not a secret and gives no access.
- **Logs accept only listed fields and short codes.** Rejected: free text with a filter for secrets, because a filter misses what it does not know. The price is less helpful logs from libraries, which show only their name and level.
- **One asynchronous database class for all.** Rejected: a second, blocking one for commands, because the walls would then be set in two places. `migrate` and `check walls` use a plain connection: they read the catalogue, never company data.
