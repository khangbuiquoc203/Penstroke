# Which way of searching finds the right page

```text
uv run python -m proofs.search
```

It needs Docker. The first run downloads two models (250 MB) and three handbooks, and calculates numbers for 6,717 passages with each model. That takes several minutes. Later runs keep the numbers and take about a minute.

Each handbook is published for its own company. Then every checked question that has an answer is asked through the product's own search, once for each option. [The decision](../../docs/decisions/0013-search.md) holds the rule that picks the winner, written before the first result, and what came out.

`candidates.py` holds the model and the queries that lost, so that the comparison can be repeated with more questions.

Limits: the question is searched as a person asks it. In the product, a model will first turn it into search words.
