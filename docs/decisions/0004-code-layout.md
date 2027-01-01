# 0004. One package, one container image per part

- **Status**: accepted
- **Date**: 2026-12-31
- **Decided by**: the building agent, within the choices that the design leaves free. Not yet reviewed by a person
- **Touches**: the separation between the parts

## Question

How do we keep the parts separate in one repository, so that model code never reaches the front door?

## Criteria

1. Isolation and control: each running part holds only its own code and libraries.
2. A forbidden import fails a check, without relying on a reviewer.
3. One version and one release.

## Options

| Option | Evidence for and against | Label |
| --- | --- | --- |
| One package with a folder and a dependency group per part, and one image each | One version. Separation comes from the image build and an import check | Tested |
| A separate package for each part | Stricter, but about ten sets of metadata and versions for one release | Assumed |
| One image with everything | The simplest, but puts model libraries inside the front door | Assumed |

## Decision

One package. [The import check](../../tests/unit/test_import_boundaries.py) also stops shared code from importing any part. The [Dockerfile](../../Dockerfile) copies one part, `core`, and what that part is allowed to use.

## Best argument against

Nothing stops a mistake while a developer works, because every part is importable on their machine. The check catches it only when it runs.

## Look again when

Two parts need different versions of the same library, or need to be released separately.

## Sources

No standard exists for this choice. It follows [section 4 of the design](../architecture.md#4-inside-one-cell).
