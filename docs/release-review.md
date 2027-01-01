# Release review

What was checked before each release, and who decided. No version has been released yet.

## Publishing the repository

- **Date**: 2027-01-01
- **Decided by**: the owner
- **Checked first**: the scan found no secrets in any file, and no private working notes are in the repository.
- **Checked after**: all checks, CodeQL and the quick start passed on GitHub. The quick start took 68 seconds to its first result.

## Version 0.1.0-alpha.1

An early version, so that people can try Penstroke and judge the design. It is not for real company data.

### Our principles against the repository

Compared on 2027-01-01, by the agent that also wrote most of the code. No second person has repeated it.

| Principle | What we found |
| --- | --- |
| Qualities have a fixed order | Each decision record names its criteria in that order |
| The database keeps companies and people apart | Kept. Every table is checked, and each wall has a control that fails without it |
| The model proposes, a person decides | Kept. The worker has no way to the service that acts, and no credential to decide |
| Every effect happens once | Kept. Tested by stopping parts and the database at any moment, and by trying every order of events |
| Finished means proven | Kept for what [the claims](claims.md) list. An agent read the model's answers, and no person has checked its notes |
| "Best" means best of what was compared | Each of the 24 records has the options, the best argument against the choice, and its sources or a sentence that there are none |
| As simple as it can be | Kept. Four kinds of process and one store |
| Open and honest | Kept, with the gaps below |
| Security-critical changes are reviewed by a person | **Not kept.** See the first gap |
| No serious known problem at a release | **Not kept.** See the second gap |

### What the design describes and this version does not have

[The design](architecture.md) covers three stages, and this is the first. Much of its sections 8 to 10 is about running in a cloud.

| In the design | In this version |
| --- | --- |
| A second model provider when the first fails | None. People get the matching passages |
| Rules per region, and a budget per company | One rule for all companies, and a limit of tokens per question |
| One trace per question, and alarms | Lines in the log, without message text. Nobody is called |
| A standby database, and a tested restore | One database on one machine. Backups are up to whoever runs it |
| A copy of the audit trail that nobody can change | No running part can change the trail, but whoever manages the database can |
| 95% of answers within 8 seconds | 95% within 0.5 seconds without the model. With a model it depends on the machine, and we make no promise |

### Gaps

An agent may not accept a gap. The last column stays empty until the owner has answered.

| What is missing | What can happen | Until when | Accepted by |
| --- | --- | --- | --- |
| No person has reviewed the sign-in, permissions, database walls, credentials, and the code that records and deletes | A mistake that our tests do not look for stays unseen, and lets someone read or do too much | 0.1.0 | |
| [Serious known problems](../SECURITY.md#known-problems-in-our-images) remain in the system packages of our images and the database image. For three in the database image, a fix exists that its publisher has not built in | Someone who already reaches a part could use one to get further. Nobody has tried | 0.1.0, or as soon as a fix can be built in | |
| The small open model is right in fewer than 85% of our questions | People get a wrong or missing answer, and must open the source to notice | 0.1.0 | |
| No person outside the project has followed the quick start | Newcomers get stuck where we did not | 0.1.0 | |

## Open before version 0.1.0

[How the reviews by people are done](reviews/README.md):

- A person reviews the security-critical code.
- At least three outsiders follow the quick start on their own machines.
- Someone who uses a screen reader tries the interface.
