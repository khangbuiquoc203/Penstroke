# 0015. A small model first, a stronger one for the single retry

- **Status**: accepted for v0.1. **Quality and speed are not known yet**: no model has been called
- **Date**: 2026-12-31
- **Decided by**: the building agent, within the choices that the design leaves free. Not yet reviewed by a person
- **Touches**: the model gateway, cost, and what the provider keeps

## Question

Which models write answers, and what happens when one fails?

## Criteria

1. Isolation and residency: a company's text goes only to the models that its policy names.
2. Control: a refusal, a cut-off or an unusable answer is never shown.
3. Availability: if the provider fails, people still get matching passages.
4. Speed, then cost: at most 0.02 USD per answer on average.

## Options

Prices are per million tokens in and out. A normal answer is taken as 8,000 tokens in and 800 out over both calls, and a retry as 6,500 in and 800 out.

| Option | Evidence for and against | Label |
| --- | --- | --- |
| `claude-haiku-5-5` (0.10 and 0.50 USD), then `claude-opus-5-6` (4 and 20 USD) for one retry | 0.0012 USD for a normal answer, and 0.042 USD more with a retry. The average stays under the limit while fewer than 44% of questions need the retry | Calculated |
| `claude-haiku-5-5`, then `claude-sonnet-5-6` (2 and 10 USD) | The retry costs half. It joins the comparison once models can be called | Calculated |
| One strong model for everything | 0.048 USD per answer, over the limit | Calculated |

## Decision

The first option, with the names in configuration. Each company's row names a policy. The gateway knows which models belong to it, and an unknown policy gets no model at all.

- **Effort is always set in the request**, because the default differs between models: low to understand, medium to answer.
- **No automatic switch to another model.** The provider can answer a refused request with another model of its choice. We do not use that, because only the gateway may decide which model sees a company's text.
- **Any error from the provider counts as "unavailable"**, and the turn ends with matching passages. That includes a spending limit, which the provider reports in more than one way.
- **`claude-opus-5-6` makes the provider keep data for 30 days.** That is fine for v0.1, which has only public handbooks and invented people. A company that needs zero retention needs a policy without this model.

Where no provider may be used or paid, [open models](0019-open-models.md) are a choice beside this one.

## Best argument against

A small model may give wrong answers that pass every check in code. Then no retry happens, and only the evaluation notices.

## Look again when

The evaluation has results, any company needs zero retention, or prices change.

## Sources

All read on 2026-12-31:

- [Pricing](https://platform.claude.com/docs/en/about-claude/pricing)
- [Data retention](https://platform.claude.com/docs/en/manage-claude/api-and-data-retention)
- [Errors](https://platform.claude.com/docs/en/api/errors), including spending limits reported as 400, 402 and 429
