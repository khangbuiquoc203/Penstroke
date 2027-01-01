# Reviews and trials before 0.1.0

None of these has happened yet. Each needs a person: an AI agent may prepare them, and may not fill them in. Copy the form, and save it here as `YYYY-MM-DD-what.md`. Leave out names of people who did not agree to be named.

## 1. Review of the security-critical code

**Who**: someone who did not write it, and who has reviewed code for web security before.

**Read, in this order**

1. [Section 5 of the design](../architecture.md#5-trust-assume-the-model-is-hostile), then [what remains possible](../../SECURITY.md#what-remains-possible)
2. `migrations/` and `deploy/postgres/`: accounts, walls and permissions
3. `src/penstroke/core/`: credentials, and what the other parts share
4. `src/penstroke/front_door/` and `src/penstroke/test_sign_in/`: sessions, sign-in, request tokens, content policy
5. `src/penstroke/tools_server/` and `src/penstroke/action_service/`: what the model may do, and the only code that records
6. `src/penstroke/ops/retention.py` and `removal.py`: what deletes

**Try to answer**: can a company or a colleague see something that is not theirs? Can something be recorded without a decision? Which control is missing?

```markdown
- Commit:
- Reviewer, and relation to the project:
- Date and hours:
- Read: (folders)
- Findings: (place, what can happen, how serious)
- What became of each finding:
- Not looked at:
```

## 2. Installation by an outsider

**Who**: at least three people who never saw the project, each on their own machine. **Give them** only the address of the repository. Do not help before they give up.

```markdown
- Date, system, and browser:
- Minutes from opening the README to the first answer:
- Where they stopped or asked:
- What they expected and did not find:
```

## 3. Trial with five people

**Who**: five people who do not know Penstroke. Use the sample company.

1. "Find out how many days of vacation you get, and how you know that it is true."
2. "Ask for three days off next month." Before they click: "What happens if you press Confirm? What happens if you close the page?"
3. Show a card with a warning. "What would you do, and why?"

```markdown
- Person (a number):
- Task 1: seconds, opened the source yes or no
- Task 2: seconds, their words about Confirm and about closing the page
- Task 3: what they said
- What confused them:
```

## 4. Trial with a screen reader and a phone

Do tasks 1 and 2 above, once with [NVDA](https://www.nvaccess.org/) and the screen switched off, and once on a real phone.

```markdown
- Date, device, browser, and aid with its version:
- Was each step and the finished answer announced?
- Were the days, the balance and both buttons of the card clear?
- What could not be done:
```
