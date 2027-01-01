# 0023. Images: stay on Debian's slim Python, without the packages that nothing uses

- **Status**: accepted
- **Date**: 2027-01-01
- **Decided by**: the building agent. Not yet reviewed by a person
- **Touches**: every image, and what can be done with a part that is taken over

## Question

A scan of our images found 70 critical and high entries in each, 25 different problems, and no fix for any. All were in Debian's packages and none in our Python libraries. Should we change the base?

## Criteria

1. What an attacker finds in a part that is taken over.
2. Every library works, above all the one that runs the search model.
3. Python stays at the version that we choose, and the image is pinned.
4. Little to maintain.

## Options

Grype counts the same problem once for each package that it is in. The numbers are from 2027-01-01.

| Option | Evidence for and against | Label |
| --- | --- | --- |
| `python:3.14-slim` as it is | 249 entries, 70 critical or high, 25 different ones | measured |
| The same without programs that nothing calls | 207 entries, 49 high, 20 different ones, none critical. One step overrides the package manager | measured |
| The same, and without libraries that only those programs and unused parts of Python load | 119 entries, 22 high, 9 different ones, none critical: [the saved scan](../../proofs/reports/images.json). The search model, the database driver and all scenarios work | measured |
| `python:3.14-alpine` | 44 entries, 17 critical or high, 12 of them with a fix. Another C library, for which the search model's runtime would have to be checked or built | measured, the last part assumed |
| `chainguard/python:latest` | 5 entries, 2 critical or high. Without paying there is only the newest version, so we could not stay on Python 3.14 | measured, documented |
| `distroless/python3-debian13` | 303 entries, 74 critical or high, and Debian's own version of Python | measured |

## Decision

Stay on `slim`, and remove the programs and the libraries: from 25 serious problems to 9. Criteria 2 and 3 settled it against the images with lower numbers.

Two more layers, because a shorter list is not a wall:

- In [`compose.yaml`](../../compose.yaml), no part that we build can write into its own image, keeps a right of an administrator, or can gain one. [A test](../../tests/contract/test_installation.py) reads this from Docker.
- [A scan](../../scripts/scan_images.py) runs every week. It fails as soon as there is a fix for a critical or high problem in our images. [A control](../../tests/controls/test_release_controls.py) proves that it can fail.

The scanner is pinned by digest and gets each image as a file, never the connection to Docker. A scanner is a target too: in March 2026, versions of Trivy were replaced with malware.

**The database image is not ours.** It comes ready-made from pgvector, pinned. Fixes that its publisher has not built in yet are listed in [SECURITY.md](../../SECURITY.md), and the scan names them without failing.

## Best argument against

Removing essential packages leaves a system that Debian does not support. A later update of the base could need one of them. The scenarios against the built images run on every change for that reason. And our own database image would close the known gaps today instead of waiting for the publisher.

## Look again when

- A minimal image offers fixed versions of Python for free.
- The database image waits longer than a month for its fixes.
- The search model's runtime supports Alpine.

## Sources

- [Grype: filter results](https://oss.anchore.com/docs/guides/vulnerability/filter-results/), read 2027-01-01
- [Trivy: advisory GHSA-69fq-xp46-6x23](https://github.com/aquasecurity/trivy/security/advisories/GHSA-69fq-xp46-6x23), read 2027-01-01
