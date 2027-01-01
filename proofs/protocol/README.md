# Exhaustive check of the approval protocol

```bash
uv run python -m proofs.protocol
```

It takes a few seconds, needs no database, and saves [the report](../reports/protocol.json).

[model.py](model.py) describes one leave request: one turn, one proposal, two copies of each worker, up to three crashes, four attempts per job, and one retry by an operator. The check walks through every order of events. Then it removes protections and must find the known failures.

## Compared with the design

[Section 13 of the design](../../docs/architecture.md#13-what-must-be-proven) reports an earlier check whose code was not published. This one was written again from the description, so the numbers differ:

| | Design | Here | Why |
| --- | --- | --- | --- |
| States | 7,050 | See the report | This model also has expiry, two different drafts, turns that end as failed, and jobs queued by mistake |
| Two actions, two results, decision and job saved apart | 8, 6 and 5 steps | 8, 6 and 5 steps | Same |
| No decision check | 5 steps | 7 steps | A job now needs a saved decision, so the mistake can only happen after a rejection |
| Proposal can be edited | 9 steps | 7 steps | Unknown, because the earlier model is not available |
| Two results for one turn | Lease number alone protects | A unique key protects too | The product has both, so both must be removed to break it |

## What it found

A job queued by mistake **before** the person decides was refused. That refusal was final, so the real approval that followed was never carried out. The database must therefore accept a job only for a saved decision (`JOB_NEEDS_DECISION`).

## What it does not cover

Business rules, more than one proposal at a time, and the product code itself. Tests on the real system cover those: `tests/integration/test_action_rules.py`, `test_act_once.py` and `test_decisions.py`.

## Compared with the product

Checked again when the action service was written. The tables, unique keys and lease numbers in the model are those of the product. The retry by an operator was missing and was added. It changes no result: no order of events breaks a rule.
