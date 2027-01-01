# 0001. Python 3.14 for every part

- **Status**: accepted
- **Date**: 2026-12-31
- **Decided by**: the building agent, within the choices that the design leaves free. Not yet reviewed by a person
- **Touches**: all parts

## Question

Which language or languages should the parts use?

## Criteria

1. Control: the front door and the action service must stay small and easy to review.
2. One set of shared rules for dates, hashing and credentials, so that two parts cannot disagree.
3. Libraries for the agent, the tools protocol and local embeddings.
4. Effort for contributors.

## Options

| Option | Evidence for and against | Label |
| --- | --- | --- |
| Python everywhere | The design's default agent library, LangGraph, is a Python library. All 13 direct dependencies planned at that time resolved together for Linux on 3.13 and 3.14 | Tested |
| Go or Rust for the front door and action service | Smaller programs and stricter types, but the shared rules would exist twice, with two toolchains | Assumed |
| TypeScript everywhere | LangGraph has a TypeScript version. Local embedding support looked weaker | Assumed |

Python 3.15 was ruled out: `onnxruntime` 1.32.0, which the embeddings need, had no packages for it (tested).

## Decision

Python 3.14 everywhere, with exact versions locked by uv. Criterion 2 settled it.

## Best argument against

The front door needs the most protection, and Python does not enforce types while running. We answer with strict type checks, validation at every entry, and a very small front door. That reduces the risk but does not remove it.

## Look again when

The front door grows beyond sign-in, limits, cards and decisions.

## Sources

No standard exists for this choice. The evidence is our own dependency trial on 2026-12-31. Anyone can repeat it with `uv lock`.
