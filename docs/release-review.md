# Release review

What was checked before each release, and who decided. No version has been released yet.

## Publishing the repository

- **Date**: 2027-01-01
- **Decided by**: the owner
- **Checked first**: the scan found no secrets in any file, and no private working notes are in the repository.
- **Checked after**: all checks, CodeQL and the quick start passed on GitHub. The quick start took 68 seconds to its first result.

## Open before version 0.1.0

- A person reviews the front door, permissions, database walls, credentials, and the code that records and deletes.
- At least three outsiders follow the quick start on their own machines.
- The images are scanned for known problems.
- Every proof runs again on the release build.
