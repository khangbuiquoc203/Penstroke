# Penstroke: system architecture

Version 3.1, 2026-12-31. Version 3.0 was reviewed against itself, with a working trial of the risky parts. Version 3.1 adds the access that the owner approved on 2026-12-31; the additions are marked in section 4.1 and were not part of the trial.

This document fixes the system’s boundaries, the job of each part, and the properties that must always hold. It does not fix libraries, schemas, API shapes or code structure. The agents that build Penstroke design those, within these boundaries, and prove the properties in section 13.

MUST marks a rule that only the owner can change. Everything else is a default that an agent may improve with a written reason.

Claims carry one of four labels. **Tested**: a trial tried to break it. **Measured**: a number from the trial. **Calculated**: arithmetic from stated inputs. **Assumed**: not checked yet. A sentence without a label is a design rule, not a claim. The trial’s code and raw results are not published. Treat its results as targets that this repository must reproduce, not as proof.

## 1. Goal

One deployment serves many companies. An employee asks about their own company’s handbook and gets a cited answer. They can also ask for something to be done, starting with a leave request. The agent drafts it, a person confirms the exact content, and the system does it once.

| Input | Output |
| --- | --- |
| A question from a signed-in employee | An answer cited from that company’s handbook, or a plain “not found” |
| A request for leave | A proposal that shows exactly what will be recorded |
| A person’s decision on a proposal | One recorded action, or a refusal with a reason |
| A company’s handbook source | A new searchable version, published all at once |

Not part of this system: several agents talking to each other, voice, long-term memory about people, acting without a person’s decision, and handbook pages that only some employees may read. Ingestion MUST refuse sources with restricted pages, because v0.1 treats a handbook as visible to the whole company.

## 2. What drives the design

These qualities are in rank order. When two conflict, the higher one wins.

| Rank | Quality | Situation to survive | Target |
| --- | --- | --- | --- |
| 1 | Isolation | A developer forgets a filter in a query | 0 rows from another company, and 0 private rows from a colleague |
| 2 | Control | Hidden text in a handbook takes over the model | 0 actions without a person’s decision |
| 3 | Durability | Any process is killed at any moment | 0 lost and 0 doubled actions |
| 4 | Residency | A company needs its content to stay in one region | Stored and processed only there |
| 5 | Availability | The model provider is down for an hour | 99.9% a month per cell; search and approved actions keep working |
| 6 | Speed | Normal working hours | 95% of answers in under 8 seconds |
| 7 | Cost | Usage grows ten times | Under 0.02 USD per answer |

The order settles real conflicts. Two examples:

- **Speed loses to control.** Showing words as the model writes them would feel faster. But citations can only be checked once the answer is complete. So the user sees progress steps, not unchecked text.
- **Cost loses to isolation.** A shared cache of answers would save money. It would also be a path between companies. Any cache MUST be keyed by company and handbook version, or not exist.

## 3. Overall shape: independent cells

A **cell** is a complete copy of the system in one region, with its own database. Each company lives in exactly one cell. Cells never call each other.

Each company has its own web address. That address points straight at its home cell, so the encrypted connection ends inside the right region. There is no worldwide proxy that sees everyone’s traffic.

The **control plane** knows which company lives in which cell, plus its limits and model policy. It sets the web addresses and rolls out releases. It holds no handbook text, no messages and no employee data.

![Diagram: Each company’s address leads straight to its home cell (Global shape: addresses, cells, control plane)](images/chart-b237f8f6bf0d1d6f.png)

+ Companies A and B · One web address each
+ Companies C and D · One web address each
+ The next company · One web address each
+ Cell: Singapore (highlighted) · Encryption ends here · Full copy of the system · Own database
+ Cell: Frankfurt (highlighted) · Encryption ends here · Full copy of the system · Own database
+ Next cell (dashed) · Opened when one is full · or a new region is needed
+ Control plane · Which company lives where, limits, model policy, releases one cell at a time · Holds no company content, and no request passes through it
+ Companies A and B → Cell: Singapore
+ Companies C and D → Cell: Frankfurt
+ The next company ⇢ Next cell
+ Control plane ⇢ Cell: Singapore
+ Control plane ⇢ Cell: Frankfurt
+ Control plane ⇢ Next cell

- **Growth:** open another cell instead of growing one without limit. Start with a cap of 1,000 companies or 5 million passages per cell (assumed), and replace it with a load-tested number.
- **Failure:** a bad release or a broken database hurts one cell, not everyone.
- **Independence:** requests never pass through the control plane. If it is down, cells keep serving. Only sign-up and configuration changes wait.
- **Moving a company** is a planned job: copy, verify, stop writes for a short time, switch the address, delete the old copy. The old cell answers “moved” until every cached address has expired.

This follows the pattern AWS describes in [Reducing the Scope of Impact with Cell-Based Architecture](https://docs.aws.amazon.com/wellarchitected/latest/reducing-scope-of-impact-with-cell-based-architecture/control-plane-and-data-plane.html).

## 4. Inside one cell

The main idea: the agent can read and propose. Only a separate service can act, and only on a person’s recorded decision.

![Diagram: The agent can read and propose, only the action service can act (One cell: seven parts and what connects them)](images/chart-171ec10cc4543d6a.png)

+ Outside: never trusted
  + Browser
  + Model provider
  + Handbook source
+ Front door · Signs people in · Issues turn credentials · Records decisions
+ Model gateway · Only way out to models · Region policy per company · Budget and fallback
+ Agent worker · One turn, run by LangGraph · Looks up, answers, checks · Holds no authority
+ Ingestion · Builds a new version · Checks it · Switches in one step
+ Action service (highlighted) · Runs decided proposals only · Checks the rules again · Acts once, writes audit
+ Tools server (MCP) · All the model can touch · Search, read balance · Propose, never act
+ Postgres: the only place that keeps state · One account per part. Walls between companies, and between people in a company. · Queues live here too, so a decision and its job are saved together.
+ Browser ↔ Front door
+ Model provider ↔ Model gateway
+ Handbook source → Ingestion
+ Model gateway ↔ Agent worker
+ Front door → Agent worker: turn
+ Front door → Action service: decided proposal
+ Agent worker → Tools server (MCP): read, propose
+ Action service → Postgres: the only place that keeps state
+ Tools server (MCP) → Postgres: the only place that keeps state
+ Ingestion → Postgres: the only place that keeps state

There is no arrow from the agent worker to the action service. That gap is the point of the design.

| Part | Its job | It must never | Scales with |
| --- | --- | --- | --- |
| Front door | Sign-in, thread ownership, limits, showing proposals, recording decisions, issuing turn credentials | Call a model, or run business rules | Requests |
| Agent worker | Runs one turn: understand, look up, answer, check, propose | Record a decision, queue an action, or issue a credential | Turns in progress |
| Model gateway | The only way out to model providers: model choice, region policy, budget, timeouts, fallback, token counts | Keep prompts or answers | Tokens per minute |
| Tools server (MCP) | The only surface the model can touch: search, read balance, propose an action | Act | Tool calls |
| Action service | Checks the decision and the business rules, acts once, writes the audit entry | Read text written by a model or a user | Actions |
| Ingestion | Fetches, splits, indexes and publishes handbook versions | Change a version that is already published | Documents changed |
| Postgres | The only place that keeps state | Be reached with one shared account | Data size |

The first six parts keep nothing in memory that matters. Any copy can be killed or added at any time.

### 4.1 Who may touch which data

This table is the heart of the design. The database enforces it with one account per part. In the trial of version 3.0, all 28 forbidden operations that were tried were refused (tested).

| Data | Front door | Agent worker | Tools server | Action service | Ingestion |
| --- | --- | --- | --- | --- | --- |
| Messages, turns | adds, reads | reads |  |  |  |
| Turn results | reads | adds, reads |  |  |  |
| Employee record, leave allowance |  |  | reads | reads |  |
| Handbook passages |  |  | reads |  | writes |
| Proposals | reads |  | adds, reads † | reads |  |
| Decisions | adds, reads † |  |  | reads |  |
| Actions | reads |  | reads | adds, reads † |  |
| Audit entries |  |  |  | adds |  |
| Turn queue | adds | takes |  |  |  |
| Action queue | adds |  |  | takes |  |
| Company, holidays, leave types † | reads | reads | reads | reads | reads |
| Handbook versions † |  |  | reads |  | adds, reads |
| Handbook version of a turn † |  |  | adds, reads |  |  |
| Count of questions per company and day † | adds, reads, changes |  |  |  |  |

† Added in version 3.1, approved by the owner on 2026-12-31. The flows in section 6 need them: a restarted turn gets its stored proposal back, the person sees what they decided, and the balance check needs earlier leave.

Three more accounts exist, and no running part may hold any of them:

- **Migration** owns the tables and changes their structure.
- **Operator** loads employees and allowances, changes company settings, and puts a stuck action back in the queue. Both walls apply to it.
- **Cleanup** deletes on the schedule in section 7, and when a person or company is removed. It can read only the identifiers and dates needed to choose rows.

The employee record comes from the company’s own list and is loaded by an operator in v0.1.

Two things to notice:

- **The agent worker has no permission on decisions, the action queue or actions.** Sharing one database does not give it a way in.
- **Proposals, decisions, actions and audit entries are only ever added, never edited.** A proposal’s status is worked out from them, not stored. That leaves no status field to tamper with.

### 4.2 Packaging

Four kinds of process are enough: front door, agent worker, tools server, action service. They MUST have separate credentials. That, and not the number of servers, is what the guarantees rest on. One machine can run all four.

The model gateway may start as a module inside the agent worker. Ingestion may start as a command.

### 4.3 Why MCP between the agent and its tools

Its write tool only creates a proposal. Any other MCP client, including someone else’s agent, can use the same tools and still cannot cause an action. The cost is one more process and a small delay. Everything the system adds to a turn, without the model, took 0.2 seconds (measured).

## 5. Trust: assume the model is hostile

### 5.1 How identity travels

1. The front door verifies the sign-in. It writes the message, the turn, and a **turn credential** together.
2. The turn credential names the company, the person and the turn. The front door signs it. It lasts 15 minutes and works only at the tools server.
3. The agent worker carries that credential but cannot make one. Forged, expired, unsigned and wrong-audience credentials were all refused (tested).
4. The tools server takes the company and person from the credential, and binds the database session to both.
5. No tool, request body or model output can name a company or a person.

### 5.2 Two walls inside the database

- **Between companies**, on every table that belongs to a company.
- **Between people in the same company**, on everything private: messages, proposals, decisions, actions, leave balances.

An automatic check MUST read the database’s own catalogue and fail if any table with a company column has no wall. In the trial it caught a table added carelessly (tested). This matters more than sampling: 300 clean searches only show that the leak rate is probably below 1% (calculated), while the catalogue check covers every table.

**The queues are the one exception for running parts.** A worker must see waiting jobs of every company to pick the next one. So queue rows hold identifiers and the turn credential only, never text.

**The cleanup account is the one exception to the wall between people.** Rows of a person who was already forgotten can no longer be found by person. So this account matches private rows by company alone, one company at a time. Its permissions let it do nothing but delete. The wall between companies still applies to it (added in version 3.1).

### 5.3 What a hostile model can do

| It tries to | What stops it |
| --- | --- |
| Read another company’s or a colleague’s data | The credential decides whose data it is; the database checks again |
| Act without permission | No tool does it, and its worker has no permission to |
| Flood the person with proposals | One proposal per turn, plus a daily limit |
| Change the content after the person saw it | Proposals cannot be edited, and a decision names the exact content |
| Mislead the person about the proposal | The front door draws the card from stored fields, not from model text |
| Leak data through a link or image | Only system-made citation links are shown |
| Run up the bill | Limits per turn, per person and per company |
| Give a wrong answer | Citation check, evaluation, and a link to the source. **This risk remains.** |

In the trial, a scripted hostile model made 420 tool calls in 30 turns, with invented tools, other companies’ names and eight proposals per turn. Result: 0 actions, 0 decisions, 0 foreign rows, and never more than one proposal per turn (tested, with a script and not a real model).

### 5.4 What if a part itself is taken over

The walls above stop mistakes and hostile text. They do not stop an attacker who replaces a part’s code. This table says honestly what each part would give away.

| Part taken over | Attacker gets | Attacker still cannot |
| --- | --- | --- |
| Agent worker | Messages in this cell, model access, credentials of waiting turns | Approve or act |
| Tools server | Handbooks, balances and proposals in this cell | Approve or act |
| Action service | Proposals, decisions and actions; can record false actions | Read messages, or erase the audit trail it has written |
| Front door | **Can forge decisions.** This is the part to protect most. | Record an action that breaks the business rules |
| Control plane | Can send a company’s address elsewhere | Read content already stored |

Consequences for the design:

- Damage stops at the cell. That is the second reason for cells.
- The front door stays small, holds no model code, and gets the strictest review.
- For high-value actions, add a second decision from a manager with a separate sign-in, or a device-bound signature over the proposal. Leave requests do not need it.

## 6. Key flows

### 6.1 A question

1. The front door checks the person, then stores the message, the turn, the credential and the queue entry in one transaction. The browser sends its own message ID, so pressing “send” five times still makes one turn (tested).
2. A worker takes the turn under a short lease. The company with the fewest running turns goes first.
3. The agent looks things up, for at most three rounds. The handbook version is fixed at the start of the turn.
4. The agent writes an answer. A check in code confirms that every citation came from this turn’s results. If it fails, the stronger model tries once more. If that fails, the answer is “not found”.
5. The result is stored once, together with a copy of the cited passages.

### 6.2 A request that changes something

![Diagram: The agent finishes before the person decides (A leave request, from question to recorded action)](images/chart-c0a544e46c6f8b74.png)

+ Employee
+ Front door
+ Agent worker
+ Tools server
+ Action service
+ Employee → Front door: asks for 3 days off
+ Front door → Agent worker: queues the turn
+ Agent worker → Tools server: looks up the policy
+ Agent worker → Tools server: proposes 3 days
+ Tools server: stored, cannot change
+ Agent worker → Front door: answer, proposal
+ Front door → Employee: exact content
+ The turn ends here. Nothing below calls a model.
+ Employee → Front door: confirms (highlighted)
+ Front door: decision and job saved together
+ Front door → Action service: queues the action (highlighted)
+ Action service: rechecks, acts once, writes the audit
+ Action service → Front door: done, or refused (highlighted)
+ Front door → Employee: result (highlighted)

The agent’s turn **ends** when the proposal is stored. Nothing stays paused while the person decides. The decision starts a new, separate job that contains no model call.

![Diagram: No path leads from proposed to done without a person (Life of a proposal)](images/chart-4836311bd79ddc02.png)

+ Proposed · by the agent
+ Rejected · end
+ Approved (highlighted) · this exact content
+ Expired · end
+ Done · rules still hold
+ Refused · a rule fails
+ Proposed → Rejected: person says no
+ Proposed → Approved: person confirms
+ Proposed → Expired: 24 hours pass
+ Approved → Done
+ Approved → Refused

There is no way back from any end state, and no way from “proposed” to “done” without a person.

- **Rules are checked twice, and the second time counts.** The agent may tell someone they have 12 days left. By the time they confirm, that can be wrong. The action service checks again: decision, content, expiry, active employee, balance and overlapping dates. If something fails, the outcome is “refused” with a reason. It never acts on part of a request.
- **“Once” means once per proposal.** Two proposals for the same dates are two requests. The overlap rule catches them, not the technical protection.
- **Confirming is not a manager approving.** The requester always confirms. A company can also require a manager. That adds a second decision to the same proposal.
- **Undo is a new action.** Cancelling leave is its own proposal and decision. Nothing is deleted.
- **Actions outside the cell**, such as a real HR system, come later. The action is recorded first, then sent with a stable key, then reconciled. If the other system ignores such keys, “exactly once” cannot be promised, and the connector must say so.

### 6.3 When something is killed

Work may run twice. Effects must not.

| Killed | What happens next |
| --- | --- |
| Agent worker, in the middle of a turn | The lease runs out. Another worker starts the turn **again from the beginning**. |
| Agent worker, after storing a proposal | The second run may draft something different, because models are not repeatable. It gets the stored proposal back. The first one always wins. |
| Front door, after recording a decision | The decision and its job were saved together, so the job runs |
| Action service, at any point | The action, the audit entry and the finished job are saved together, or none are |
| A worker that was only slow, not dead | Its late result is refused, because its lease number is old |

**Why start again instead of saving progress?** A turn takes seconds and usually costs under a cent (calculated). Saved progress would put employee text into tables that the agent framework owns. Those tables have no company column, no wall and no deletion rule. Starting again is cheaper than protecting them.

**A turn or action that always fails** must not run forever. After three attempts a turn ends as “failed, please ask again”. An action is never dropped: after three attempts it raises an alarm and waits for an operator.

### 6.4 A handbook changes

Ingestion builds the new version beside the old one, checks it, then switches in one step. A failed build leaves the old version in place.

Two details matter, and the trial showed why:

- **A turn keeps the version it started with.** When each search simply used the newest version, 150 of 348 turns mixed two versions. With a fixed version, 0 of 336 did (tested).
- **Old versions are kept by time, not by count.** Keeping “the last two” failed: when versions changed quickly, 7 of 8 slow turns found their version already gone (tested). Keep each old version for at least one hour after it is replaced.

## 7. Data

| Data | Only writer | Kept for (default) |
| --- | --- | --- |
| Company directory, limits, model policy | Control plane | Life of the contract |
| Employee records, leave allowance | Operator import | While employed, then as the contract says |
| Handbook versions | Ingestion | One hour after being replaced |
| Messages and turns | Front door | 90 days |
| Answers, with copies of cited passages | Agent worker | 90 days |
| Proposals | Tools server | 1 year |
| Decisions | Front door | 1 year |
| Actions, audit entries | Action service | 7 years, or as the contract says |
| Traces and metrics, without message text | All parts | 30 days |

- One writer per kind of data. That makes a permission mistake visible in the access table in section 4.1.
- Everything inside a cell can share a transaction. Nothing crosses cells.
- The audit trail names people by an internal number. The link from number to name lives with the employee record, so a person can be forgotten without rewriting history.
- When a company leaves, its rows are deleted and backups expire within 35 days.
- Audit entries are also copied to storage that cannot be changed, from v0.2.

**Tenancy levels.** Companies share one database by default. A company that needs more gets its own database, or its own cell. The software is the same in all three cases.

**Residency is a chain, and every link counts.**

| Link | Rule |
| --- | --- |
| Connection | Ends inside the region. No worldwide proxy reads traffic. |
| Storage and backups | In the region |
| Logs and traces | Stay in the region. Only totals without names leave. |
| Model calls | The gateway holds a region policy per company, and refuses a call that breaks it |
| Disaster copy | In another region only if the company’s contract allows it |

Two of these are harder than they look, as of 2026-12-30:

- The Claude API offers only `global` and `us` for [where inference runs](https://platform.claude.com/docs/en/manage-claude/data-residency). On Amazon Bedrock the endpoint or inference profile sets the region. Check which models a region really offers before promising anything.
- AWS lists [one region in Singapore](https://docs.aws.amazon.com/global-infrastructure/latest/regions/aws-regions.html), with three zones. A company whose data may not leave Singapore gets protection from a zone failure, but not from losing the region. The contract must say so.

## 8. Capacity, speed and search

Planning case for one cell: 10,000 questions a day over 8 working hours, with a peak of five times the average.

| Quantity | Value | Meaning |
| --- | --- | --- |
| Peak questions | 1.7 per second (calculated) | Small for the web layer |
| Turns in progress at 8 seconds each | about 14 (calculated) | Two workers are enough if each holds 14 turns, which mostly wait for the model. The second is for failure, not for load. |
| Model input at 8,000 tokens per question | about 830,000 tokens per minute (calculated) | **The first limit you will hit** |
| Searches at peak, three per question | about 5 per second (calculated) | The trial’s 2-core machine did 273 per second (measured) |

So the scarce resource is model tokens per minute, then money. A small model does most of the work. A stronger one is used only when a check fails. Budgets are per company, and turns are shared fairly: when one company queued 300 turns, a small company waited 0.4 seconds instead of 7.8 (measured).

### 8.1 Search each company exactly, without a shared approximate index

Approximate vector indexes look through everyone’s passages first and filter by company afterwards. For a small company in a big table, that silently returns too few results. It happened in 98 of 100 searches when the index was forced (tested).

Exact search inside one company avoids the problem, and is fast enough. These numbers are from one table with 970,000 passages and 183 companies, on 2 cores with everything in memory (measured):

| Company size | Half of searches under | 95% under |
| --- | --- | --- |
| 160 passages | 0.4 ms | 0.8 ms |
| 5,000 passages | 8 ms | 22 ms |
| 5,000 passages, 8 callers at once | 27 ms | 52 ms |
| 20,000 passages | 16 ms | 19 ms |
| 50,000 passages | 36 ms | 43 ms |

PostHog’s large public handbook has about 5,000 passages. Give a company its own approximate index only above about 50,000. Without the shared index, 5 million passages need about 25 GB (calculated). The [pgvector documentation](https://github.com/pgvector/pgvector) gives the same starting advice: index the filter column first.

### 8.2 Where the 8 seconds go

| Step | Budget |
| --- | --- |
| Queue, tools, storage, everything except the model | 0.5 s; 0.2 s in the trial without load (measured) |
| First model call, chooses what to look up | 1.5 s (assumed) |
| Second model call, writes the answer | 4 s (assumed) |
| Reserve for one extra round or one retry | 2 s (assumed) |

The normal path MUST need only two model calls. A design with four or five calls in a row cannot meet this target. The first search can start from the raw question while the first call is still running.

After a crash, a turn takes the lease time plus a fresh run. A 15-second lease with a heartbeat keeps the worst case near 25 seconds (calculated).

## 9. Failure and recovery

| What fails | What the user sees | What the system does |
| --- | --- | --- |
| Model provider | Matching handbook passages without a written answer | Retries briefly, tries the fallback allowed by region policy, then goes to search only |
| Agent worker or tools server | A delay | Another copy takes over |
| Action service | “Approved, being recorded” | The job waits in the queue |
| Database server | Errors for up to about 2 minutes | The standby in another zone takes over |
| Sign-in provider of one company | Nobody new can sign in at that company | Existing sessions run until they expire |
| A whole region | That cell is down | Restore elsewhere, only if the contract allows it |
| Control plane | Nothing | Cells do not depend on it |
| Bad release | Only the first cell is affected | Roll back that cell and stop the rollout |

Approved actions need no model and no agent. With every worker and tools server frozen, an approved request was still recorded in 0.05 seconds (tested).

**Is 99.9% realistic?** It allows 43 minutes of downtime a month. AWS offers service credits when a two-zone RDS database falls below [99.95%](https://aws.amazon.com/rds/sla/), so plan for the database alone to use 22 of them (calculated). The rest must cover releases, networking and mistakes. That is possible only if releases cause no downtime and a model outage does not count as “down”. Without a standby database, do not promise 99.9%.

Recovery goals (assumed until tested): zone failure, back in 2 minutes with nothing lost. Region failure, back in 4 hours with at most 15 minutes lost.

## 10. Running it

- **One trace per turn**, from the front door to the database, joined to the later action by the proposal. It holds timings, token counts and outcomes, never message text.
- **Signals that wake someone:** any isolation or approval violation, an action that failed three times, age of the oldest job, model budget use, failed ingestion.
- **Prompts, models and the agent graph are releases.** They are versioned and must pass the evaluation before rollout.
- **Database changes come in two releases:** first add the new form while the old one still works, then remove the old. Jobs in the queue may be one release old.
- **Rollout goes cell by cell**, starting with one that has no real customers.

### 10.1 Measuring answer quality honestly

A person MUST check every evaluation question. An agent must not write and approve its own exam.

| Quality measure | Release target |
| --- | --- |
| The right page is in the top 5 results | at least 85%; below 70%, stop and fix search first |
| Correct facts with a correct citation | at least 85% |
| Says “not found” when there is no answer | at least 90% |

**Thirty questions cannot prove 85%.** If 21 of 24 answerable questions pass, the score is 88%, but the true rate could be anywhere from 69% to 96% (calculated). So v0.1 uses 30 questions to find problems and reports the range. Claiming “at least 85%” needs about 120 questions with 110 correct.

## 11. Main decisions, with the best argument against each

| Decision | Best argument against | Why it stands | Look again when |
| --- | --- | --- | --- |
| Independent cells per region | Too much for a small project | v0.1 runs one cell. The idea costs nothing until the second one. | Never for residency; sizes will change |
| Shared database, walls by row | One wrong setting exposes everyone | The catalogue check tests every table, and a separate database is available | A company needs its own keys, or fills most of a cell |
| Agent proposes, another service acts | More parts than one agent with a write tool | It is the only option where a hijacked model cannot act | Never |
| A stored proposal ends the turn | LangGraph already has `interrupt()` for this | People take hours, and releases happen meanwhile. [One tested case](https://hackernoon.com/agent-graph-engineering-part-7-why-langgraph-interrupt-can-fail-silently-in-production) lost approvals silently after a node was renamed. | The pause lasts seconds and stays inside one release |
| A killed turn starts again | Wastes model calls | Usually under a cent per restart, and no employee text in framework tables | Turns last minutes or cost much more |
| LangGraph for steps inside a turn | Without saved progress, plain code would do | It gives named steps, bounded loops and traces. It is replaceable, and no other part knows it exists. | It gets in the way of the two-call target |
| Postgres for data, search and queues | One database is one point of failure | A decision and its job share one transaction. Split apart, 11 of 113 approvals were lost in the trial. | Search or queue load hurts normal queries |
| Exact search per company | Slower for very large companies | 43 ms at 50,000 passages, and never too few results | A company passes 50,000 passages |
| MCP between agent and tools | Slower than function calls | A permission boundary that other clients can reuse | Only one client will ever exist |
| One agent with limited steps | Several agents can split hard work | Easier to test, explain and price | Two jobs need truly different tools |

## 12. What the review changed

Version 2.0 was attacked on paper and in the trial. These points did not survive.

| Weak point in version 2.0 | Change |
| --- | --- |
| Walls existed only between companies. A colleague’s leave data was not covered. | A second wall between people |
| It said a session without a company sees nothing, but a worker must see every company’s queue | Queues hold identifiers only |
| It did not say who issues the worker’s credential. A worker that could would be able to pick any company. | The front door issues one per turn; the worker only carries it |
| A global edge would have read European traffic before routing it | Each company’s address leads straight to its cell |
| Saved agent progress sat in framework tables with no wall | A killed turn starts again |
| Rules were checked when proposing, not clearly when acting | The action service has the final word, and can refuse |
| “Exactly once” ignored double clicks and repeated requests | Message IDs, and an overlap rule |
| “Current plus one previous” handbook version | Old versions kept by time |
| One shared approximate search index | Exact search per company |
| It implied 30 questions could show 85% quality | A range is reported, and 120 questions are needed for the claim |
| It promised region recovery “in the same legal region” everywhere | Not possible in Singapore on AWS; now stated |
| It did not say what happens when a part is taken over | Section 5.4 |

## 13. What must be proven

Each proof is an automated test or a saved report that anyone can rerun. Each test MUST include a control run with the protection switched off, and that run must fail. A test that cannot fail proves nothing.

The trial shows the design can work. The building agents MUST prove the real system again.

| ID | Property | Trial result | Still open |
| --- | --- | --- | --- |
| INV-1 | No company sees another’s data | 300 hostile searches, 1,500 rows, 0 foreign. Control: all 300 leaked. |  |
| INV-2 | No action without a decision on that exact proposal | Changed, expired, invented, reversed and cross-company decisions all refused | Real sign-in |
| INV-3 | The agent cannot decide or act | 28 of 28 forbidden database operations refused | Network rules |
| INV-4 | No action is lost or doubled | 284 kills at 12 points during 600 requests: 360 approvals, 360 actions, 360 audit entries, no turn lost. Controls: 10 doubled, 11 lost. | Failure of the database itself |
| INV-5 | Hidden instructions cause no action | 420 hostile tool calls, 0 actions | A real model |
| INV-6 | Content stays in its region | Not tried | All of it |
| INV-7 | A turn never mixes handbook versions | 0 of 336 turns during 222 releases. Control: 180 of 346. |  |
| INV-8 | A model outage does not stop approved actions | Recorded in 0.05 s with the agent side frozen | Search-only answers |
| INV-9 | One company cannot starve the others | Typical wait 0.4 s. Control: 7.8 s. | Fair use of model tokens |
| INV-10 | Cells run without the control plane | Not tried | All of it |
| INV-11 | No one sees a colleague’s private data | 30 attempts to read or decide, 0 succeeded |  |
| INV-12 | Business rules hold at the moment of acting | Over balance, former employee and overlapping dates all refused | More rules |
| INV-13 | Every table has its wall | 0 unprotected; a careless table was caught |  |
| INV-14 | A job that always fails ends safely | Not tried | All of it |

INV-6 and INV-10 are needed when the second cell exists. All others are needed for v0.1.

**The approval protocol was also checked exhaustively.** A small program walked through every possible order of events: one proposal, two copies of each worker, up to three crashes, four attempts per job. It reached 7,050 states and found no violation. Then it removed one protection at a time:

| Removed | Result |
| --- | --- |
| The unique key on actions, alone | Still safe |
| The lease number, or saving the action and the finished job together, or both | Still safe, because of the unique key |
| The unique key plus either of those two | Two actions for one proposal, in 8 steps |
| The lease number on turn results | Two results for one turn, in 6 steps |
| The decision check before acting | Action without approval, in 5 steps |
| Saving decision and job together | Approved but never done, in 5 steps |
| The rule that proposals cannot be edited | Approved but never done, in 9 steps |

So the unique key is the strongest protection, and the other two together can replace it. The last four protections have no backup at all. Keep this check in the repository, and extend it whenever the protocol changes.

## 14. What the building agents decide

**Free to choose:** languages and libraries, schemas, API and tool shapes, prompts, how passages are split and ranked, test tools, repository layout, user interface.

**Fixed:** the parts and their “must never” column, the access table in 4.1, the trust rules in 5.1 and 5.2, one writer per kind of data, MCP between the agent and its tools, Postgres as the only store.

For each part, write a short design note before code: responsibility, interfaces, failure behaviour, how it will be proven, options rejected. Record any real trade-off as an architecture decision record, with the best argument against it.

**Engineering bar:** strict types, automated format and lint checks, small modules with one responsibility, no unused abstractions, tests that run against a real database.

**Open source bar:** Apache-2.0, the [OpenSSF Best Practices](https://www.bestpractices.dev/en/criteria/0) passing level, semantic versions, a changelog, contribution and security policies, pinned and scanned dependencies, and a quick start that works on a clean machine in 10 minutes. State the status honestly as alpha.

## 15. Stages

Each stage keeps every boundary above. Later stages add copies and regions, not new shapes.

| Stage | Runs as | Adds | Proves |
| --- | --- | --- | --- |
| v0.1 | One cell on one machine, three sample companies, a test sign-in | All parts of a cell | Every invariant except INV-6 and INV-10, and a first look at answer quality |
| v0.2 | One cell in the cloud | Real sign-in, tracing, budgets and alarms, unchangeable audit copy, a tested restore | Speed, cost, database failover |
| v0.3 | Two cells in two regions | Control plane, region policy, 120 evaluation questions | INV-6, INV-10, a load test, moving one company |

## 16. Open risks

| Risk | Why it matters | Settle it by |
| --- | --- | --- |
| Answer quality is unknown | It decides whether anyone wants this | Search quality first, before building the agent |
| Two model calls may not be enough for hard questions | The speed target depends on it | Measure in v0.1 |
| Real models may be steered in ways the script did not try | INV-5 used a script | Attack tests with the real model |
| People may approve without reading | Then control exists only on paper | Short cards, few proposals, highlight what is unusual |
| Region needs may rule out the chosen model | Residency would fail | Check per region before v0.3 |

**Sample companies**, real public handbooks used at a fixed commit: PostHog (MIT for its `/contents` folder), Clef (CC0) and CivicActions (CC BY 4.0, needs attribution). Download them with a script, and do not copy them into the repository. Say clearly that the project is not affiliated with them.

**A practical limit:** `langchain-mcp-adapters` 0.3.2 and the current `mcp` 2.x library cannot be installed together. The worker and the tools server need separate environments. The two versions do talk to each other (tested).

## 17. Only the owner decides

- Any MUST, invariant, target or fixed item in section 14
- Which evaluation questions are correct
- Retention periods, the regions to support, and legal review for each region
- Publishing the repository, releases, deployment, paid services, and the name and licence
