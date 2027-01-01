# 0024. The main line: changed only through a pull request that passed

- **Status**: accepted
- **Date**: 2027-01-01
- **Decided by**: the owner
- **Touches**: how every change reaches `main`, and what a release is made from

## Question

How do we make sure that `main` always passed every check, also when somebody is in a hurry?

## Criteria

Nothing untested on `main`. No change to what was there before. Possible for a project with one owner. Free.

## Options

| Option | Evidence for and against | Label |
| --- | --- | --- |
| Agree to be careful | Costs nothing, and stops nobody | assumed |
| GitHub's older branch protection | Does the same. Rulesets "offer more flexible ways to manage and understand protections" | documented |
| A ruleset, one approval by another person | Stronger. With one owner, nobody could approve, and every change would stop | documented |
| **A ruleset, all checks, no approval** | Works alone, and stops a change that fails a check. It does not stop a change that passes them and is still wrong | tested |

## Decision

A ruleset for `main`, which applies to everybody, the owner and agents included:

- A change needs a pull request. `main` cannot be overwritten or deleted.
- These checks must pass: `checks`, `browsers (firefox)`, `browsers (webkit)`, `first-answer`, `scenarios`, and CodeQL's three.
- The scan of the images is not in the list. It runs only when the images change, and GitHub keeps a required check that did not run waiting forever.
- A branch need not hold the newest `main`. Each change is checked as it would be after merging, and `main` itself is checked again after it.

**Tried**: on 2027-01-01 we pushed an empty commit straight to `main` with the owner's account. GitHub refused it: "Changes must be made through a pull request", and "8 of 8 required status checks are expected". We did not try to overwrite or delete `main`, because that would do harm if the rule failed. GitHub lists both rules as active.

## Best argument against

Without an approval, the author decides alone. So the rule proves that the tests passed, and not that somebody else understood the change. For security-critical code that is not enough, and [the release review](../release-review.md) says so.

## Look again when

A second person can review. Then one approval becomes required.

## Sources

Read on 2027-01-01.

- GitHub: [about rulesets](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-rulesets/about-rulesets)
- GitHub: [required checks that are skipped](https://docs.github.com/en/pull-requests/collaborating-with-pull-requests/collaborating-on-repositories-with-code-quality-features/troubleshooting-required-status-checks)
