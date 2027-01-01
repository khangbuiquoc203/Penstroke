# How good answers are, and how long they take

## How good

```text
uv run python -m proofs.answers qwen2.5:7b-instruct
uv run python -m proofs.answers.judging
```

The first command needs Docker, and [Ollama](https://ollama.com) with the models that you name. It asks 30 [checked questions](../questions/README.md) through the whole system and saves each answer in `given/`. That takes 2 to 5 minutes for each model on a graphics card.

Someone then reads the answers and writes down the wrong ones in `notes/`, with a reason. The notes name the exact answers that they are about, so new answers need new notes. The second command counts. An answer is right if

- a right page is cited, or all pages if they disagree. Code checks this.
- the main fact is given, and nothing in the answer is wrong. The reader decides this.
- the handbook has no answer and the result is "not found". Code checks this.

The result is in [the report](../reports/answers.json), and [the decision](../../docs/decisions/0019-open-models.md) says what follows from it.

Limits: 24 questions with an answer and 6 without are few, so the ranges are wide. Each was asked once. So far an agent read the answers, and no person has checked its notes.

## How long, without the model

```text
uv run python -m proofs.answers.speed
```

It needs Docker. The first run downloads the model for searching and the largest sample handbook, and calculates numbers for 5,472 passages, which takes minutes. Later runs keep the numbers and take about a minute.

A small program asks 60 questions one after another, then 60 more with four at a time, as a browser does. Only the model that writes answers is a stand-in that replies at once, so the times are what Penstroke itself adds. It passes if 95% of questions asked one after another take at most 0.5 seconds. The result is in [the report](../reports/speed.json).

Limits: all parts run in one process on one machine, and the database does not wait for its disk. A real installation adds network time between parts and disk time.
