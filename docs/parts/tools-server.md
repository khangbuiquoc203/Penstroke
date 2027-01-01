# Tools server

**Responsibility**: the only way for the agent worker to look things up and to prepare a request for leave. It decides whose data a request may see from the credential, never from the input.

**Interfaces**: MCP over HTTP at `/mcp`, protocol version 2026-07-28, without sessions. `/health` needs no credential and says only that the server runs. Tools: `search_handbook`, `get_leave_balance` and `propose_leave`.

| File | Does |
| --- | --- |
| `auth.py` | Checks the credential on every request, before anything else |
| `app.py` | Lists the tools, checks their input, and answers |
| `leave.py` | Reads the balance, and stores proposals |
| `search.py` | Fixes the version for the turn, and searches it |

**When something fails**: a bad credential gets 401 and no reason. Bad input names the field, never its value. Any other error gives `unavailable`, and the log holds the place in the code but no text.

**One version per turn**: the first search writes the current version next to the turn. The database allows one such row, so two first searches at the same moment agree, and so do two copies of the server.

**Search**: every passage of one version is compared by meaning. [Why, and what else was tried](../decisions/0013-search.md). If a version was made with another embedding model than the server has, the search fails with `unavailable`, and the log says `OtherModelError`. Publish the handbook again.

**Proposals**: a proposal is only a stored suggestion. Nothing is recorded as leave. One turn can store one proposal, and one person a limited number per day. A request over the balance is stored with a flag, so that the person sees the problem. The working days are counted here, never by the model.

**Proven by**: `tests/contract/test_search_tool.py`, `tests/contract/test_leave_tools.py`, `tests/integration/test_version_pin.py`, `tests/integration/test_search_plan.py`, `proofs/versions/` and `proofs/search/`.

**Choices**

- **The identity is read from the request itself.** Rejected: keeping it per connection or session, because a reused one could then carry the wrong person.
- **No tool that approves, records or deletes exists**, and the server's database account could not do it either.
