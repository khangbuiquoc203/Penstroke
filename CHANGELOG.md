# Changelog

This file follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions follow [Semantic Versioning](https://semver.org/spec/v2.0.0.html). Penstroke is **alpha**: anything may change between versions.

## [Unreleased]

### Added

- Project layout, locked dependencies and local checks.
- The design, and the first decision records.
- An exhaustive check of the approval protocol, on a model of it.
- The database: tables, walls between companies and between people, and one limited account per part.
- Turn credentials, and the shared rules for leave, proposal content, settings and logs.
- The operator command: `migrate`, `company add`, `employees import` and `check walls`.
- Handbooks: `handbook publish` reads a folder of Markdown pages, refuses restricted ones, and publishes a new version all at once. `samples load` does it with public handbooks.
- The tools server, with one tool that searches the handbook by meaning. A turn keeps the version it started with.
- `keys create`, and a trial installation with Docker Compose.
- Thirty questions with known answers, checked by a person, and a comparison of five ways to search.
- Asking questions in the browser: sign-in, progress, answers with a source for every statement, and daily limits. Without a model provider, people get matching passages.
- Written answers without paying anyone: `MODEL_PROVIDER=ollama` uses an open model on your own machine.
- A sign-in for trying it out, which refuses to run anywhere but on your own machine.
- Measurements of the time that Penstroke adds to each answer, and of how often an open model is right: 18 of 24, below our goal of 85%.
- Requests for leave: ask in your own words, see a card with the stored type, days and balance, and confirm or reject it. The new action service checks every rule again and records it once.
- `actions stuck` and `actions retry`, for a confirmed request that failed three times.
- Your own leave balance beside an answer that needs it.
- Attacks that anyone can run, from another company, by a colleague, by the model, and through hidden instructions in a page. `SECURITY.md` lists what remains possible.
- Proof that nothing is lost when parts die: every part and the database are killed 300 times under load. A second proof shows that a company with 300 waiting questions does not hold up another one.
- A question that failed is tried again after a short pause, so that restarting a part, for example for an update, does not make waiting questions fail.
- A README with a quick start that CI follows on a clean machine, a guide to check every claim, and our answers to the OpenSSF criteria.
- `retention run` deletes old data and must run every day. `person forget` and `company remove` delete on request, with an account that can do nothing else.
- Logs name the first cause of an error, also when several tasks failed together.
- A new look, built on Basecoat: conversations beside the page, examples to start from, a card that is read in seconds, light and dark, and the same on a phone. A lost connection is shown, and typed text survives the end of a session.

- The tests of the interface also run in Firefox and in Safari's engine, and the main scenarios run against the built images.
- A weekly scan of every image, and `prove_release`, which runs every free proof on one commit and saves the results.
- An accessibility page, and steps and forms for the reviews and trials before 0.1.0.

### Changed

- Penstroke has a logo and its own colors, in the interface, the README and the browser tab. `brand/` holds them in every form, and how to use them.
- Our images no longer hold system packages that nothing uses: 22 entries for serious known problems instead of 70, and none is critical.
- No part that we build can write into its own image, keep a right of an administrator, or gain one.

### Fixed

- Safari showed the wrong place of a conversation with several questions, far above the new one.
- A confirmed card stopped looking for its result when one reply broke off, until the page was loaded again.
- A weekday beside a date, as in "Monday 9 August", no longer leads a small model to the wrong day. Code now looks the date up. Before, such a request often ended in a question back instead of a card.
- A file that does not exist under `/static` is now "not found" instead of an internal error.

### Known limits

- No open model that we tried reaches our goal for right answers. With the usual one, expect about 1 in 4 answers to be wrong, incomplete or without the right page.
- A vague wish such as "some vacation in summer" can be answered from the handbook instead of leading to a question back. Two periods in one message can become one long one on the card, so read it before you confirm.
- Whoever can edit a handbook page can hide instructions in it that change answers. With a small open model, 3 of 20 such answers did what the attacker wanted. None led to a decision or a recorded action.
- Late in a year, a date without a year, such as "5 April", can be read as the year that ends. The card shows the year.
- Safari cannot sign in to the trial installation, because it keeps our cookies only over HTTPS.
- The database image waits for its publisher to build in three fixes: see `SECURITY.md`.
- Words for days, such as "tomorrow", are understood in English only. In other languages, write the date.
