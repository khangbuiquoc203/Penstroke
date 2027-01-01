# Security

**Penstroke is alpha. Do not use it with real company data.**

## Report a problem

Please report it privately through GitHub: open the repository's **Security** tab and choose **Report a vulnerability**. Do not open a public issue.

Include what you did, what happened, and what an attacker would gain. Please use invented data.

We aim to reply within 14 days. We will tell you when it is fixed, and credit you if you wish.

## Supported versions

Only the latest version gets fixes until the first stable release.

## What we consider serious

- One company, or one colleague, can see another's data.
- An action happens without that person's decision on that exact content.
- An approved action is lost or happens twice.
- The part that runs the model gains a way to decide or act.

Known limits are described in [section 5.4 of the design](docs/architecture.md#54-what-if-a-part-itself-is-taken-over).

## What remains possible

[Attacks that anyone can run](proofs/attack/README.md) found no way to see or change what belongs to someone else, and no way for the model to decide or record anything. These things remain possible:

- **A page of the handbook can change answers.** Whoever can edit a page can hide instructions in it. With the small open model, this worked for 3 of 20 messages: one answer said that free parking was cancelled, one named a price for it, and one sent people to a foreign address to sign in. The address is shown as plain text, not as a link, and the source stands beside the answer. Review changes to the handbook as you would review an announcement to everyone.
- **A request for leave can be misread**, by mistake or on purpose. Nothing is recorded before the person confirms the days on the card, so the card must be read.
- **A confused or attacked model can use up a person's daily proposals.** They return the next day.
- **A session cannot be ended early.** Whoever steals its cookie can use it for up to 8 hours.
- **A part that is taken over** can do what its own database account can.

## Known problems in our dependencies

| Advisory | Library | Why we accept it for now |
| --- | --- | --- |
| [GHSA-rr9w-vmjp-9cg9](https://github.com/advisories/GHSA-rr9w-vmjp-9cg9), moderate | Pillow, which `fastembed` brings along | A crafted image can crash a program that calls Pillow's `ImageMath`. Penstroke handles text only, and neither it nor `fastembed` 0.10.1 calls `ImageMath`. No fixed version existed on 2026-12-31. The check fails again when one does |

## Known problems in our images

A scan on 2027-01-01 found 9 serious problems in the system packages of our images: all "high", none critical, and none with a fix from Debian. [The scan](proofs/reports/images.json) runs every week and fails as soon as one has a fix. [Why we use this base](docs/decisions/0023-images.md)

"Loaded" says whether our running parts have the library in memory. We read each description; nobody has tried to use these problems against Penstroke.

| Problem | Where | Used by Penstroke |
| --- | --- | --- |
| CVE-2026-120664 | OpenSSL | Loaded. Only for programs that accept faulty certificates on purpose. We never do |
| CVE-2026-72896 | OpenSSL | Loaded. Only for encryption with CCM keys that the program sets up itself. We do not |
| CVE-2026-146837 | C library | Loaded. Needs control over the part's environment, and a function for translated messages that we do not call |
| CVE-2026-146838 | C library | Loaded. Only for two old character sets for Yiddish and Vietnamese. We use UTF-8 |
| CVE-2026-95619, CVE-2026-102010 | C++ library | Loaded by the search model's runtime. Unknown whether that runtime calls the two functions |
| CVE-2026-54369, CVE-2026-54370 | File permissions (`libacl`) | Not loaded |
| CVE-2025-69720 | `infocmp`, a program for terminals | Never started |

**The database image** comes ready-made from pgvector. It has 43 different serious problems, and for three of them (CVE-2026-84243, CVE-2026-136270 and CVE-2026-150246) Debian has fixes that the publisher had not built in on 2027-01-01. No port of the database is open to the outside, and only our own parts reach it. We take the next image when it appears.
