# Action service

**Responsibility**: the only part that records leave. It acts on a request that the person confirmed, checks every rule again at that moment, and writes the outcome once. It holds no model code and never sees a conversation.

**Interfaces**: takes jobs from `action_queue`. It listens on no port and calls no other part.

| File | Does |
| --- | --- |
| `main.py` | Settings and the start |
| `act.py` | `act`, the only function that records anything |
| `rules.py` | Which rule stands against a request, as plain code without a database |
| `jobs.py` | Takes a job for a limited time, and finishes it, puts it back, or leaves it to an operator |

**One action**: lock the person. Check that the job is still ours. Read the proposal, the decision, the person, the balance, other leave and the holidays as they are now. Then save the action, its audit entry and the finished job in one transaction.

**It refuses, and records why**, if the decision is missing, a rejection, too late or for other content, if the person has left, if the days overlap recorded leave, or if the balance is too small in any year.

**When something fails**

| What | Result |
| --- | --- |
| An error while acting | Nothing is saved. It is tried again after 5 and then 10 seconds |
| A third failure | The job stays and waits for an operator: `penstroke actions stuck`, then `actions retry`. The person still sees that it is being recorded |
| This process | The lease runs out, and another copy starts again |
| This process was only slow | Its lease number is old, so nothing is saved |
| Two copies act on one request | The database allows one action per proposal |

**Proven by**: `tests/integration/test_act_once.py`, `tests/integration/test_action_rules.py`, `tests/integration/test_decisions.py`, controls in `tests/controls/test_action_controls.py`, the check of every order of events in `proofs/protocol/`, and `proofs/kill/`.

**Choices**

- **[One lock per person](../decisions/0008-lock-per-person.md)**, taken before anything is read, so two confirmed requests cannot both use the last days.
- **The numbers on the card are not trusted.** Holidays, the working week or the balance can change between proposal and action. The price: a confirmed request can still be refused, and the page then says why.
- **Being told "refused" is a recorded outcome too.** It is final. The person asks again, so that they see and confirm the new numbers.
