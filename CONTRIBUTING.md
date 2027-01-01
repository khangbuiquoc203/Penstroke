# Contributing to Penstroke

Thank you for helping. Penstroke is alpha, so please open an issue before a large change.

## Set up

You need [uv](https://docs.astral.sh/uv/), Docker, Git and Google Chrome. uv installs Python 3.14.

```bash
uv sync
uv run python scripts/check.py
```

The second command runs every check that a change must pass. It needs Docker, because the tests use a real PostgreSQL database, and Chrome, because some tests open the pages in it.

## Rules for a change

1. **Write the test first, and see it fail.** Then write the code.
2. **A protection needs a control.** Add a test marked `control` that removes the protection and shows that the check notices. Product code never has a switch that turns a protection off.
3. **Do not weaken, skip or delete a test to get a pass.** Report what failed.
4. **Record major decisions** in [docs/decisions](docs/decisions/), starting from the [template](docs/decisions/0000-template.md). A decision is major if it affects a guarantee, adds a dependency that runs in production, sets an interface between parts, or would take more than a week to undo.
5. **Label claims** as tested, measured, calculated or assumed, and list them in [docs/claims.md](docs/claims.md).
6. **Update the changelog** when users or contributors would notice the change.
7. Never put secrets, real employee data or message text in code, tests, logs or issues.

The boundaries in [the design](docs/architecture.md) are fixed: the parts, who may touch which data, and the guarantees in section 13. Only the project owner changes them.

## Who reviews what

| Change | Reviewed by |
| --- | --- |
| Front door, permissions, database walls, credentials, approval protocol | A person |
| Anything else | A person or an agent that did not write it |
| Evaluation questions and their expected answers | A person, for every question |

Say in the pull request if an agent wrote the change.

## Licence

Contributions are accepted under the [Apache License 2.0](LICENSE).
