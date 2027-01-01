# 0016. Citations are our own labels, checked in code

- **Status**: accepted
- **Date**: 2026-12-31
- **Decided by**: the building agent, within the choices that the design leaves free. Not yet reviewed by a person
- **Touches**: every answer

## Question

How do we make sure that an answer rests on passages that were looked up for this question?

## Criteria

1. Control: code can reject an answer without asking a model.
2. Isolation: nothing about a company ends up in a place where the provider treats it with less care.
3. Every statement has a source that the reader can open, as it was at that moment.

## Options

| Option | Evidence for and against | Label |
| --- | --- | --- |
| Our own labels (S1, S2) in a fixed output shape | Code compares labels with this turn's passages. Works with any provider. The model may still cite the wrong passage | Calculated |
| The provider's citation feature | Points to exact places in the text. The API refuses it together with a fixed output shape | Documented |
| Ask for quotes, and look them up in the passages | Stronger: a quote must exist. Small changes in spacing or wording reject good answers, and answers grow longer | Assumed |

## Decision

Our own labels. Code numbers the passages of a turn, and accepts a statement only if it has at least one label and all its labels exist. Code builds the links and stores a copy of each cited passage with the answer.

The output shapes are fixed and contain no company data, not even the list of valid labels. The provider keeps shapes apart from messages and protects them less.

## Best argument against

This proves that a source was looked up, not that it supports the statement. The evaluation measures that, and the reader can open the source.

## Look again when

The evaluation finds answers whose source does not support them. Then quotes are the next step.

## Sources

- [Structured outputs](https://platform.claude.com/docs/en/build-with-claude/structured-outputs), on citations and on how shapes are stored, read on 2026-12-31
