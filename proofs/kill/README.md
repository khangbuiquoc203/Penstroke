# Kill tests

```bash
uv run python -m proofs.kill
```

It needs Docker and about 4 GB of free memory, takes about four minutes, and saves [the report](../reports/kill.json).

It answers one question: **if any part dies at any moment, does every request still end exactly once?**

Five installations run side by side, each with its own database server. In each one, 12 people ask questions and confirm or reject the cards they get, and 4 people work through cards that are ready. Meanwhile every part is killed again and again, and started again, as Docker does:

- **at 13 chosen points**, right after a step that matters, for example "decision saved, no reply sent" or "outcome written, not committed". [The list](part.py)
- **at random moments**, for every part and for PostgreSQL itself

The parts are the real programs, started by their own `main` as separate processes. A person whose request got no reply sends the same thing again, as the page allows. After three deaths with the same approval, the job waits for an operator, and the proof puts it back with the code behind `penstroke actions retry`.

At the end, [the comparison](ledger.py) looks at what people were told and at what the database holds. A question or approval that is missing, an approval recorded twice, a record without an approval, and a missing or extra audit entry all make it fail.

**Does it notice anything at all?** Two more installations run with a part that is [built wrongly on purpose](faults.py). One saves the decision and its job apart, and loses approvals. The other saves the outcome and the end of the job apart, without the unique key, and records approvals twice. The proof fails if it does not see both.

## Limits

- The processes die, but the computer does not. A power cut, a full or broken disk, and the loss of a whole machine are not tried. Against those, only backups help.
- The two models are stand-ins that reply at once.
- Parts die here far more often than anywhere else, so some questions fail three times and the person is asked to try again. The report counts them. In normal use this should be rare.
- A part that is only slow, and comes back after its lease, is covered by [another test](../../tests/integration/test_act_once.py) and [its control](../../tests/controls/test_failure_controls.py).
