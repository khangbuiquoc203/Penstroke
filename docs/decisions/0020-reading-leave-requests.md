# 0020. A model fills in a form, and code decides about the request

- **Status**: accepted
- **Date**: 2026-12-31
- **Decided by**: the building agent, within the choices that the design leaves free. Not yet reviewed by a person
- **Touches**: how requests for leave are understood. Not who may record them

## Question

A person writes "vacation next Tuesday and Wednesday, please". How do we get the right type and days out of that, also with a small open model, and notice when something is missing?

## Criteria

1. A wrong guess must not look like the person's wish.
2. It works with the small open model that runs without cost.
3. A plain question still gets an answer.

## Options

All were tried with `qwen2.5:7b-instruct` on the same [12 practice requests](../../proofs/leave/practice.toml), once each.

| Option | Right | What went wrong | Label |
| --- | --- | --- | --- |
| The call that writes answers can also return a request | 3 of 12 | Most requests were answered from the handbook | Measured |
| An own call that decides: propose, ask back, or no request | 6 of 12 | Guessed days for "soon", and picked wrong lines of the calendar | Measured |
| The same, and it must also copy the person's words | 4 of 12 | Asked back about clear requests | Measured |
| **An own call that only fills in a form. Code looks up named days, and decides** | 10 of 12 | See below | Measured |

These numbers chose the option, so they are too good to be quoted as quality. [The separate requests](../../proofs/leave/README.md) are for that.

## Decision

The form. In detail:

- Code tells the model the dates of weekdays and of words like "tomorrow" in the message.
- A type counts only if the person's words for it are in the conversation.
- Days count only if the person named a day: a number that is not a length, a weekday, or a word like "today". Weekdays in the message must fit the dates.
- Code asks for what is missing, in fixed sentences.
- A form that fails a check is filled in once more. Then the person is asked for everything.

## What still goes wrong

- "On 5 November and from 15 to 17 November" became one long period, from the 5th to the 17th. The card shows the wrong days, and the page says that something was left out.
- "Get me some vacation days in autumn" was answered from the handbook instead of asking back. In a separate try with 9 requests and 36 questions, 3 vague requests were taken for questions, and no question for a request. Wording that caught such requests also took 4 plain questions for requests, so it was not kept.

## Best argument against

The words for days are English. Someone who writes "morgen" is asked for a date, although a good model understands it. The questions back are English too. And the last protection against wrong days is that the person reads the card.

## Look again when

Companies need another language, or a stronger model is in use that could decide more by itself.

## Sources

None from outside. The comparison above is our own. The first three options are no longer in the code, so only the last one can be repeated.
