# OpenSSF Best Practices

Our own answers to the 67 criteria of the [passing level](https://www.bestpractices.dev/en/criteria/0), read on 2027-01-01. This is not a badge: we have not applied for one.

**Open today**: three groups, marked below. No release exists yet, the owner must confirm one point about people, and there is no history of reports to judge.

| Criteria | Answer | Where |
| --- | --- | --- |
| `description_good`, `interact`, `documentation_basics` | Met | [README](../README.md) |
| `contribution`, `contribution_requirements` | Met | [CONTRIBUTING](../CONTRIBUTING.md) |
| `floss_license`, `floss_license_osi`, `license_location` | Met | [Apache 2.0](../LICENSE) |
| `documentation_interface` | Met | [Operator command](parts/operator.md), [front door](parts/front-door.md), [tools server](parts/tools-server.md) |
| `sites_https`, `discussion`, `english`, `repo_public`, `repo_track`, `repo_interim`, `repo_distributed` | Met | GitHub, with issues open to all |
| `maintained` | Met | In active development |
| `version_unique`, `version_semver` | Met | [pyproject.toml](../pyproject.toml), [changelog](../CHANGELOG.md) |
| `version_tags`, `release_notes`, `release_notes_vulns` | **Open** | No release yet |
| `report_process`, `report_tracker`, `report_archive` | Met | [Issues](https://github.com/khangbuiquoc203/Penstroke/issues) |
| `report_responses`, `enhancement_responses`, `vulnerability_report_response` | **Open** | No reports yet |
| `vulnerability_report_process`, `vulnerability_report_private` | Met | [SECURITY](../SECURITY.md#report-a-problem) |
| `build`, `build_common_tools`, `build_floss_tools` | Met | [Dockerfile](../Dockerfile), uv and Docker |
| `test`, `test_invocation`, `test_continuous_integration` | Met | [One command](../scripts/check.py), which [CI](../.github/workflows/checks.yml) runs too |
| `test_most` | Not measured | Guarantees are [tested one by one](claims.md). We do not measure how many lines the tests reach |
| `test_policy`, `tests_are_added`, `tests_documented_added` | Met | [Rules for a change](../CONTRIBUTING.md#rules-for-a-change) |
| `warnings`, `warnings_fixed`, `warnings_strict` | Met | ruff with every rule on and mypy in strict mode, in [pyproject.toml](../pyproject.toml). A warning fails CI |
| `know_secure_design`, `know_common_errors` | **Open** | Only the main developer can confirm this |
| `crypto_published`, `crypto_call`, `crypto_floss`, `crypto_keylength`, `crypto_working`, `crypto_weaknesses`, `crypto_random` | Met | Ed25519, SHA-256 and HKDF from the `cryptography` library, and random values from Python's `secrets`. [Credentials](decisions/0009-turn-credential.md), [sessions](decisions/0018-sign-in.md) |
| `crypto_pfs`, `crypto_password_storage` | Not applicable | The proxy in front encrypts connections. Penstroke stores no passwords of people |
| `delivery_mitm`, `delivery_unsigned` | Met | HTTPS only. Libraries, images and sample pages are pinned by hash |
| `vulnerabilities_fixed_60_days`, `vulnerabilities_critical_fixed` | Met | CI fails on a known problem. [One is accepted](../SECURITY.md#known-problems-in-our-dependencies) until a fix exists |
| `no_leaked_credentials` | Met | CI scans every file. Example passwords are marked as such |
| `static_analysis`, `static_analysis_common_vulnerabilities`, `static_analysis_fixed`, `static_analysis_often` | Met | ruff's security rules and [CodeQL](../.github/workflows/codeql.yml), on every change |
| `dynamic_analysis`, `dynamic_analysis_enable_assertions`, `dynamic_analysis_fixed` | Met | [Attacks](../proofs/attack/README.md) and [forced stops](../proofs/kill/README.md) against the running system |
| `dynamic_analysis_unsafe` | Not applicable | Written in Python, a memory-safe language |
