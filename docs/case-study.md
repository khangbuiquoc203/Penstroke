# Case study: an assistant that may not act

Ten minutes. Every number links to its evidence, or stands in the table of estimates.

## 1. The problem

Employees ask the same questions: how many days off do I have, who pays for this, what do I do when I am ill. The answers are in a handbook that nobody reads. A chatbot can find them, and the next wish follows at once: "then book the days for me".

There the risk changes. A wrong sentence can be read and doubted. A wrong booking is a fact. And the model reads text that other people wrote, which can contain instructions of its own.

Penstroke is for a company that wants both, or for a provider that runs it for many companies.

## 2. Needs and limits

In this order. When two conflict, the upper one wins.

1. **Isolation.** No company and no colleague sees what belongs to someone else.
2. **Control.** Nothing is recorded without that person's decision on that exact content.
3. **Nothing lost, nothing twice**, also when a machine stops in the middle.
4. Availability, then speed, then cost.

Limits: one person and an AI agent, no budget for paid models, and everything must run on one machine.

## 3. The idea

Most designs try to make the model behave. This one assumes that an attacker controls it, and asks what it could then do.

The model gets three abilities: search, read, and store a proposal. Code turns the proposal into a card. A person decides. Another program, which never talks to a model, checks the rules again and records it. Each program has its own database account, so this is not a convention in the code: the part with the model has no permission to record leave.

<picture><source media="(prefers-color-scheme: dark)" srcset="images/leave-card-dark.png"><img src="images/leave-card.png" alt="A card for vacation from 9 to 11 August 2027: 3 working days, 15 left before, 12 after. Nothing is recorded until you confirm. The buttons Reject and Confirm look the same." width="720"></picture>

[The picture of the parts](../README.md#how-it-works) · [The whole design](architecture.md)

## 4. Three decisions

### A person decides, instead of a better filter

| Option | For | Against |
| --- | --- | --- |
| The model acts, and a filter or second model checks it | Fast, no click | The check can be deceived by the same text. One miss is a fact in the records |
| The model acts, and people can undo | Pleasant for small things | Someone must notice first |
| **The model proposes, and a person confirms the stored fields** | A hijacked model can at most propose | One more click, and people may confirm without reading |

**Measured.** With a model that an attacker controls completely, [441 tool calls led to 0 decisions and 0 actions](../proofs/reports/attack.json). With a real model and instructions hidden in handbook pages, [3 of 20 answers said what the attacker wanted](../proofs/reports/attack_real_model.json), and none led to an action.

That second number is the honest picture of the design: **it protects what is done, not what is said.**

**Best argument against.** People click "Confirm" without reading. The card shows stored fields and never the model's words, and [neither button is pushed](../tests/browser/test_look_card.py). Whether people then read it is not measured. It needs a trial with real people.

### Walls in the database, instead of in our code

| Option | For | Against |
| --- | --- | --- |
| A filter in every query | The simplest | One forgotten filter is a leak |
| A database for each company | The strongest wall | Upgrades, backups and connections multiply with each customer |
| **Rules in PostgreSQL for each row** | One forgotten filter returns nothing. One system to run | A part that is taken over can name another company itself |

**Measured.** [324 hostile searches and every page, tool and table](../proofs/reports/attack.json) gave nothing away. A control removes the rule, and [the same kind of test then finds the leak](../tests/controls/test_wall_controls.py).

**Best argument against.** These walls stop mistakes, not a part that an attacker runs. Signed credentials limit that, and a customer who needs more gets an installation of their own. [The record](decisions/0006-database-walls.md)

### A free model on your own machine, with the loss that comes with it

There was no money for a paid model. Instead of a guess, [four open models answered the same 30 questions](../proofs/reports/answers.json), which a person had checked:

| Model | Right, with the right source | Rightly "not found" | Usual time |
| --- | --- | --- | --- |
| **`qwen2.5:7b-instruct`** | 18 of 24 | **6 of 6** | 3.1 s |
| `qwen2.5:14b-instruct` | 21 of 24 | 5 of 6 | 5.9 s |
| `qwen3.5:9b` | 19 of 24 | 5 of 6 | 6.6 s |
| `gemma3:12b` | 21 of 24 | 4 of 6 | 7.6 s |

There were two goals: 85% right, and 90% rightly "not found". No model reached both. Two passed the first with 21 of 24, and both answered where the handbook has no answer. For a handbook, a confident invention is worse than "I did not find it", so the smallest and fastest one became the usual choice. It reaches 75%, and **that misses the first goal**.

**Best argument against.** With 24 questions, the true rate of the chosen model lies anywhere between 55 and 88%. A difference of three answers is hardly proof. An agent judged the answers, and no person has checked its notes. [The record](decisions/0019-open-models.md)

## 5. What did not work

- **The obvious search was the worse one.** Combining search by meaning with search by words is common advice. Here it found the right page for 18 of 24 questions, and meaning alone for [23 of 24](../proofs/reports/search.json). Our word search is simple, and the questions hold few rare names or numbers, so this says something about this case and not about search in general.
- **The first rule for retries was wrong.** Questions failed when parts restarted, because all attempts were used up within seconds. Killing the parts on purpose showed it. [Now there is a pause](decisions/0007-queue.md).
- **Good test results hid a bad sentence.** The checked requests for leave named days as "5 April" or "this Friday". Nobody had tried "Monday 9 August", and a helpful hint from our own code led the model to the next Monday instead. It came out while recording the demo. [Code now looks such dates up](../tests/unit/test_leave_facts.py). The set of questions was too small, and it still is.
- **The first scan missed an image.** It covered what we build, and not the database that we only download. [Three fixes are waiting there](../SECURITY.md#known-problems-in-our-images).

## 6. What a real installation would need

First, in this order: sign-in through the company's own provider, backups with a tested restore, an audit copy that nobody can change, alarms, and a limit on money. None of these exists yet. Then the answers must be measured again on the company's own handbook.

**This is an estimate, not a measurement**: one company with 200 employees, 22 working days a month, in US dollars for one month, without people's time.

| Input | Low | Middle | High | Kind | Source |
| --- | --- | --- | --- | --- | --- |
| Questions per employee and day | 1 | 3 | 10 | assumed | No data from real use |
| Tokens per question, in and out | 3,481 and 101 | 4,525 and 505 | 6,962 and 1,515 | assumed | [Counted with the free model](../proofs/reports/tokens.json) for "low". Claude counts differently and thinks first, so the others are 1.3 and 2 times the input, and 5 and 15 times the output |
| Second try with the strong model | 0% | 5% | 15% | assumed | 1 of 30 questions with the free model. A second try repeats the answer step, about 2,500 tokens in and 55 out before the same factors |
| Claude Haiku 5.5, for a million tokens in and out | $0.10 and $0.50 | same | same | price | [Anthropic](https://platform.claude.com/docs/en/about-claude/pricing), 2027-01-01 |
| Claude Opus 5.6, for a million tokens in and out | $4 and $20 | same | same | price | [Anthropic](https://platform.claude.com/docs/en/about-claude/pricing), 2027-01-01 |
| One server with 4 processors and 16 GB (AWS m7i.xlarge) | $147 | $147 | $147 | price | [Vantage](https://instances.vantage.sh/aws/ec2/m7i.xlarge), 2027-01-01, for 730 hours |
| Disk and backups | $15 | $15 | $15 | assumed | About 100 GB |

| For one month | Low | Middle | High |
| --- | --- | --- | --- |
| Model | $2 | $22 | $305 |
| Server, disk and backups | $162 | $162 | $162 |
| **Together** | **$164** | **$184** | **$467** |

What this shows:

- At usual use, the model is the small part, and the server the large one. Only heavy use with many second tries turns that around, so the share of second tries is the number to watch.
- A rented server with a graphics card (AWS g6.xlarge, [$0.80 an hour](https://instances.vantage.sh/aws/ec2/g6.xlarge) on 2027-01-01) costs about $588 a month. The free model is then **dearer** than Claude in all three cases. It pays off where a card already exists, or where text may not leave the house.
- The person who looks after the system will cost more than all of this.

## 7. What I would do differently, and next

- **Measure answers first.** Protection against crashes was nearly finished before we knew that one answer in four is wrong.
- **Show the card to people early.** The whole design rests on a person who reads it.
- **Start without the agent framework.** LangGraph orders a few steps here, and [a few dozen lines would do](decisions/0014-turn.md).

Next: the trial with people, a review of the security-critical code by someone independent, a larger set of questions, and then the list in section 6.

**The decision that I would open again first** is the usual model. One paid run with Claude on the same questions would show whether the weak part is the model or our instructions.

## 8. How this was built

Much of the code and the documents was written by an AI agent. The owner set the goal, brought the design, approved the rules for the work, checked the questions for the evaluation, chose free models, approved the exception for the account that deletes, and chose the look.

Most technical choices were made by the agent. Each has [a record](decisions/) with the options, the best argument against it, and who decided. Many say "not yet reviewed by a person", because that is true.

Two rules kept the agent honest. Every protection has a control: a test that removes the protection and must then fail. And every public claim stands in [one list](claims.md) with its proof and its limits. Neither replaces the review by a person, which is still missing.
