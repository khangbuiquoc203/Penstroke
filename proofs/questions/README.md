# Questions with known answers

Thirty questions, ten for each [sample handbook](../../samples/manifest.toml). Six have no answer in the handbook, and in one, two pages disagree. They measure whether search finds the right page and whether answers are right.

An agent drafted them, and a person has checked each one. **A question that nobody has checked stops the measurement.** To see them all with their pages:

```text
uv run python -m proofs.questions
```

It also checks that each quote is on its page. It cannot judge whether the answer is right. For a new question, ask:

1. Would an employee really ask this, in these words?
2. Does the page say what the answer says?
3. Does any other page answer it too, or say something else? Then add it as a source.
4. If it says "Not found", is there really no answer?

Then put your name in `checked_by`, or change or replace the question.

## Limits

- Thirty questions give a wide range. For example, 21 of 24 is 88%, with a 95% range of about 69% to 96%.
- The drafter had read the pages first, so the questions may fit them too well. Real questions are messier.
- They are all in English.
