# One turn, one handbook version

```text
uv run python -m proofs.versions
```

It needs Docker and takes about a minute. It starts PostgreSQL and two copies of the real tools server. While one task publishes 200 versions, 300 turns search 4 times each, through both copies in turn. Every passage names its version, so a turn that saw two versions is easy to see.

Then a smaller run removes the pin. That control must find mixed turns. If it finds none, the load was too gentle and the proof counts as failed.

Limits: a stand-in for the embedding model, short pages, one machine. The proof is about versions, not about finding the right page.
