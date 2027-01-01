<h1>
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="brand/logo/svg/penstroke-wordmark-on-dark.svg">
    <img src="brand/logo/svg/penstroke-wordmark-color.svg" alt="Penstroke" width="360">
  </picture>
</h1>

**Ask the company handbook, get an answer with its source. Ask for leave, and nothing is recorded until you confirm exactly what will be.**

[![checks](https://github.com/khangbuiquoc203/Penstroke/actions/workflows/checks.yml/badge.svg)](https://github.com/khangbuiquoc203/Penstroke/actions/workflows/checks.yml)
[![quick start](https://github.com/khangbuiquoc203/Penstroke/actions/workflows/quickstart.yml/badge.svg)](https://github.com/khangbuiquoc203/Penstroke/actions/workflows/quickstart.yml)
[![License: Apache 2.0](https://img.shields.io/badge/license-Apache_2.0-blue.svg)](LICENSE)
![Status: alpha](https://img.shields.io/badge/status-alpha-orange.svg)

Penstroke is a self-hosted assistant for employees, and one installation can serve many companies. It is built on one rule: **the model can read and propose, but it can never decide or act.** That holds even if someone takes full control of the model, and there is [a test for it](proofs/attack/README.md).

![A session of 34 seconds: a question about vacation, its answer with the page it came from, a request for three days off, a card with the days and the balance, and the click that confirms it](docs/images/demo.gif)

One real session, uncut and at its real speed: a free 7B model on one graphics card answers, and reads the request.

- **A hijacked model can do nothing.** [441 scripted tool calls](proofs/reports/attack.json) led to 0 decisions and 0 actions.
- **Nothing is lost or doubled when parts die.** [300 forced stops](proofs/reports/kill.json): 867 approvals, 867 records.
- **It is not good enough yet.** The free model gets [18 of 24 answers right](proofs/reports/answers.json), below our goal of 85%.

**New here? Read the [case study](docs/case-study.md)**: the problem, three hard decisions, what did not work, and what it would cost. Ten minutes.

> [!WARNING]
> **Penstroke is alpha. Do not use it with real company data yet.** It has only a test sign-in, where anyone can be any sample person. [What is missing](#is-it-ready-for-my-company)

## Quick start

You need Docker with Compose, Git, about 4 GB of free memory and 5 GB of disk. No account and no API key.

```bash
git clone https://github.com/khangbuiquoc203/Penstroke.git
cd Penstroke
cp .env.example .env
docker compose up -d --wait
docker compose run --rm ops penstroke samples load
```

Open **<http://clef.localhost:8080>**, choose Ada Rivers, and ask: *How many vacation days do I get?* On a clean GitHub machine, these steps and the first result [took 68 seconds](https://github.com/khangbuiquoc203/Penstroke/actions/workflows/quickstart.yml).

Without a model you get the matching handbook pages. For written answers and requests for leave, choose one:

- **Free, on your own machine.** Install [Ollama](https://ollama.com), run `ollama pull qwen2.5:7b-instruct`, set `MODEL_PROVIDER=ollama` in `.env`, and run `docker compose up -d` again. It needs a graphics card with about 8 GB. On Linux, Ollama must also listen for containers: set `OLLAMA_HOST=0.0.0.0`, and keep its port closed to your network.
- **Claude.** Set `ANTHROPIC_API_KEY` in `.env`. Each question costs money, so set a spending limit first. We have not measured its answers.

To remove everything, data included: `docker compose down -v`.

**Use Chrome, Edge or Firefox for this trial.** Safari does not keep a secure session at an address without HTTPS, so you cannot sign in there. With HTTPS, our tests pass in its engine.

## How it works

```mermaid
flowchart LR
    person([Person]) <--> door[Front door]
    door <--> db[(PostgreSQL)]
    db --> worker[Agent worker]
    worker <--> model([Model])
    worker --> tools[Tools server]
    tools -- "search, read, propose" --> db
    db -- "confirmed requests only" --> action[Action service]
    action -- "records once, with an audit entry" --> db
```

1. The **agent worker** asks the model what you want. It can use only the tools server, with a signed credential that names one company, one person and one question.
2. For a question, it searches the handbook. Code checks that every statement names a passage that was really found. If not, the answer is never shown.
3. For leave, it stores a proposal. The card shows the stored fields, never the model's words.
4. Only your click on that exact content lets the **action service** record it. It checks the balance, holidays and overlaps again first.

Each part has its own database account with only the permissions it needs. PostgreSQL itself keeps companies and colleagues apart, so a forgotten condition in our code returns nothing instead of someone else's data.

Read [the design](docs/architecture.md), or [why each choice was made](docs/decisions/), with the best argument against it.

## What people see

| A question, answered with its source | The same card on a phone |
| --- | --- |
| <picture><source media="(prefers-color-scheme: dark)" srcset="docs/images/answer-dark.png"><img src="docs/images/answer.png" alt="The answer: You get 3 weeks (15 days) of paid vacation every year, with a link to the handbook page Vacation and Sick Leave" width="640"></picture> | <picture><source media="(prefers-color-scheme: dark)" srcset="docs/images/phone-dark.png"><img src="docs/images/phone.png" alt="The card for vacation on a narrow screen, with both buttons side by side" width="215"></picture> |

- **Answers with sources.** Every statement links to the passage it came from, as it was when the answer was written.
- **Decisions without a push.** "Reject" and "Confirm" have the same size and color, warnings stand above them, and the key that sends a question never decides.
- **No dead ends.** If there is no answer, no handbook, no model or no connection, the page says so and what to do next.
- **Their own history.** Earlier conversations stand beside the page, and one tap away on a phone.
- **Light and dark**, as the device says or as the person chooses.
- **Everything with the keyboard.** An automatic check finds no fault against WCAG 2.2 level AA on any screen, in Chrome, Firefox and Safari's engine. Such a check sees only part of the rules, and nobody has tried it with a screen reader yet.

The page loads nothing from other servers and has no tracking. It is built on [Basecoat](https://basecoatui.com), and there is nothing to compile. [Why](docs/decisions/0022-design-kit.md)

## What we can show

Every claim links to a test or a saved report, and each protection has a control: a test that removes it and must then fail. These are the main results. [All claims, with their limits](docs/claims.md) · [Run the proofs yourself](docs/verify.md)

| Question | Result |
| --- | --- |
| Can one company or colleague see another's data? | 324 hostile searches, and every page, tool and table, gave nothing away |
| Can a hijacked model act on its own? | 441 scripted tool calls led to 0 decisions and 0 actions |
| Is a confirmed request ever lost or doubled? | No: 300 forced stops of parts and database, 867 approvals, 867 records |
| Can one busy company block another? | With 300 questions waiting next door, work started within 0.43 seconds |
| Does search find the right page? | 23 of 24 questions, in the first 5 passages |
| **Are the answers right?** | **18 of 24 with a free 7B model (75%), below our own goal of 85%.** All 6 questions without an answer got "not found" |
| **Can a handbook page mislead the model?** | **Yes: hidden instructions changed 3 of 20 answers.** They caused no action |

The samples are small, and everything ran on one machine.

## Is it ready for my company?

Not yet. This is what stands between this version and real use:

| Missing | Meaning today | Planned |
| --- | --- | --- |
| Sign-in through your identity provider | Only a test sign-in, which refuses to run outside your own machine | v0.2 |
| Ending a session early | A session lasts up to 8 hours | v0.2 |
| Audit trail that no one can change | Whoever has the cleanup password can delete it | v0.2 |
| Backups and a tested restore | Yours to set up. None are made | v0.2 |
| Alarms and cost limits | Errors go to the log. Questions are limited, money is not | v0.2 |
| More than one server or region | One machine | v0.3 |
| A trial with a screen reader and on real phones | Checked by machine, and by keyboard | v0.1.0 |
| A review by independent people | No person has reviewed the security-critical code yet | v0.1.0 |

It also does not connect to your HR system, does not ask a manager to approve, and does not handle handbook pages that only some employees may read. It refuses to publish pages marked as restricted. Only English has been measured.

## Documentation

| I want to | Read |
| --- | --- |
| Follow the main decisions in ten minutes | [Case study](docs/case-study.md) |
| Understand the design | [Architecture](docs/architecture.md) |
| Operate it: companies, handbooks, employees, deletion | [Operator command](docs/parts/operator.md) |
| Know what each part does | [Front door](docs/parts/front-door.md) · [Agent worker](docs/parts/agent-worker.md) · [Tools server](docs/parts/tools-server.md) · [Action service](docs/parts/action-service.md) · [Database](docs/parts/database.md) · [Ingestion](docs/parts/ingestion.md) · [Model gateway](docs/parts/model-gateway.md) |
| Check the claims | [Verify it yourself](docs/verify.md) |
| Know who can use it, and what nobody tried | [Accessibility](docs/accessibility.md) |
| See what can still go wrong | [Security](SECURITY.md) |
| See what changed | [Changelog](CHANGELOG.md) |

## Contribute

Reports of problems and ideas are welcome in [issues](https://github.com/khangbuiquoc203/Penstroke/issues). Report security problems [privately](SECURITY.md#report-a-problem). To change code, start with [CONTRIBUTING.md](CONTRIBUTING.md): one command runs every check that CI runs. Everyone follows the [code of conduct](CODE_OF_CONDUCT.md).

Much of the code and documentation was written with an AI agent, under rules that demand a failing test first and a control for every protection. [Who decided what](docs/case-study.md#8-how-this-was-built)

## License

[Apache License 2.0](LICENSE). The sample handbooks of Clef, CivicActions and PostHog are downloaded, not included, and keep their own licences: see [NOTICE](NOTICE). Penstroke is not affiliated with these companies or endorsed by them, and the employees are invented.
