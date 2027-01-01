# 0002. Check the approval protocol with a small program of our own

- **Status**: accepted
- **Date**: 2026-12-31
- **Decided by**: the building agent, within the choices that the design leaves free. Not yet reviewed by a person
- **Touches**: the guarantees that an approved action is never lost, doubled or invented

## Question

Crashes, retries and slow workers can interleave in thousands of ways. How do we check all of them?

## Criteria

1. Durability and control: it covers every order within its limits, not a sample.
2. It shows the shortest sequence of steps that breaks a guarantee.
3. Contributors can read and extend it.

## Options

| Option | Evidence for and against | Label |
| --- | --- | --- |
| A small breadth-first search in Python | Covers every order within its limits and gives the shortest failure. We must write and trust it ourselves | Tested |
| TLA+ with its model checker | An established tool that can state stronger properties. A second language that few contributors read | Assumed |
| Random or property-based tests only | The simplest. They sample orders and can miss the one that matters | Assumed |

## Decision

A small checker in [proofs/protocol](../../proofs/protocol/), run on every change. Its controls remove one protection at a time and must find the known failure.

## Best argument against

It checks a model, not the product. The model can be wrong in the same way as the code. Tests that kill real processes must cover the code itself.

## Look again when

The protocol grows beyond what the search covers in a minute, or a failure appears in the product that the model did not show.

## Sources

No standard requires a particular tool. The design's [section 13](../architecture.md#13-what-must-be-proven) requires the check.
