# Agent worker

**Responsibility**: takes waiting questions, looks things up, asks the model, checks the answer, and stores one result. It cannot approve or record anything.

**Interfaces**: takes jobs from `turn_queue`. Calls the tools server over MCP with the turn's credential, and the model through the gateway. It listens on no port.

| File | Does |
| --- | --- |
| `main.py` | Settings and the start |
| `worker.py` | Takes jobs, checks their credential, renews their lease, and gives up after three attempts |
| `store.py` | Reads the question. Saves the result and removes the job in one transaction |
| `turn.py` | The order of steps in one turn |
| `checks.py` | Decides in code whether an answer may be shown |
| `sentences.py` | Every sentence about a request for leave, written by code |
| `tools_client.py` | The only place that sends the credential |

**One turn**: search with the raw question and ask the model what is meant, side by side. Search again if needed. Ask for an answer. Check it. If the check fails, the stronger model tries once. If that fails too, the result is "not found". [Why two calls](../decisions/0014-turn.md).

**A request for leave** takes another way: the model only fills in a form with the type and the days. Code then decides. It proposes exactly that, or asks for what is missing. A type counts only if the person's own words for it are in the conversation, and days count only if the person named a day. [Why](../decisions/0020-reading-leave-requests.md).

**The balance** is looked up if the question needs it, or if it was shown earlier in the conversation, because a model would repeat the old number. The page shows it as numbers from the database, beside the answer, because no page of the handbook could support it.

**When something fails**

| What | Result |
| --- | --- |
| The model provider | Matching passages, without a written answer |
| The tools server or the database | The attempt ends. The next one starts from the beginning, after a pause of 3 and then 9 seconds, so that a part that is just starting again does not use up every attempt |
| Three attempts, or a credential that expired while waiting | "Failed, please ask again" |
| This process | The lease runs out after 15 seconds, and another worker starts again |
| This process was only slow | Its lease number is old, so nothing is saved |

**Proven by**: `tests/unit/test_answer_checks.py`, `tests/unit/test_leave_facts.py`, `tests/integration/test_ask_for_leave.py`, `tests/integration/test_ask_and_answer.py`, `tests/integration/test_queue.py`, `tests/integration/test_always_fails.py`, `tests/integration/test_outage.py`, `proofs/answers/`, `proofs/leave/`, `proofs/kill/` and `proofs/fairness/`.

**Choices**

- **The credential is checked before any database wall is set**, and must be for the same turn as the job.
- **Workers take jobs one at a time**, under a short lock. Two workers then never judge by the same old count of running turns, so the company with the fewest really goes first.
- **Tracing is switched off in code**, because LangGraph's tracing library would otherwise obey an environment variable and send questions away.
