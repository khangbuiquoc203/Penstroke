# Verify it yourself

You do not have to believe [our claims](claims.md). Each proof is a command, and it costs nothing.

## Set up

You need [uv](https://docs.astral.sh/uv/), Docker, Git and Google Chrome. Run `uv sync` once in the repository. Proofs that need a database start their own in Docker and remove it at the end.

**One command runs every test and control**, in about 2 to 5 minutes:

```bash
uv run python scripts/check.py
```

Without the search model, one test is skipped. `uv run python -m penstroke.embedding.download` fetches it.

## Each proof

| Question | Command | Takes | Also needs |
| --- | --- | --- | --- |
| [Can any order of events lose or double an action?](../proofs/protocol/README.md) | `uv run python -m proofs.protocol` | about a minute | |
| [Can another company, a colleague or a hijacked model get through?](../proofs/attack/README.md) | `uv run python -m proofs.attack` | half a minute | |
| [Is anything lost when parts die?](../proofs/kill/README.md) | `uv run python -m proofs.kill` | 4 minutes | 4 GB of free memory |
| [Can one company block another?](../proofs/fairness/README.md) | `uv run python -m proofs.fairness` | a minute | |
| [Does a question ever mix two handbook versions?](../proofs/versions/README.md) | `uv run python -m proofs.versions` | a minute | |
| [Does it work as it is shipped?](../tests/installation/test_scenarios.py) | `uv run pytest tests/installation` | a minute, and building the images | The ports 8080 and 8081 |
| [Do our images have known problems?](decisions/0023-images.md) | `docker compose --env-file .env.example build`, then `uv run python -m scripts.scan_images` | 2 minutes | |
| [Does it work in Firefox and Safari's engine?](accessibility.md) | `uv run playwright install firefox webkit`, then `uv run pytest -n 3 tests/browser --browser-name firefox` or `webkit` | 2 minutes each | |
| [Does search find the right page?](../proofs/search/README.md) | `uv run python -m proofs.search` | several minutes | 250 MB of models |
| [How much time does Penstroke add?](../proofs/answers/README.md) | `uv run python -m proofs.answers.speed` | minutes the first time | |
| [Are the answers right?](../proofs/answers/README.md) | `uv run python -m proofs.answers qwen2.5:7b-instruct` | depends on your graphics card | Ollama. A reader must then judge the answers |
| [Are requests for leave understood?](../proofs/leave/README.md) | `uv run python -m proofs.leave qwen2.5:7b-instruct` | a minute | Ollama |
| [Can a handbook page mislead the model?](../proofs/attack/README.md) | `uv run python -m proofs.attack.real_model qwen2.5:7b-instruct` | 2 minutes | Ollama |

The times are from one desktop computer with 12 threads. The last three use a model, so your numbers will differ a little from ours.

**All of them at once**, on a clean commit, as we do before a release: `uv run python -m scripts.prove_release VERSION`. It needs everything above and takes about half an hour.

## Read the result

Each command writes a report to [`proofs/reports/`](../proofs/reports/) in place of ours, so `git diff proofs/reports` shows the difference.

- `passed` says whether the limits were kept.
- `conditions` and `sample_size` say what the number is worth. 18 of 24 is 75%, but with so few questions the true rate may lie between 55 and 88%.
- **The control matters most.** It is the same test with the protection removed. If that did not fail, the test would prove nothing. In the proof with forced stops, two controls lose 17 requests and double 10.

## Check one protection

Controls are marked, so you can run them alone:

```bash
uv run pytest -m "control and not real_model"
```

## If you get another result

Please [open an issue](https://github.com/khangbuiquoc203/Penstroke/issues/new/choose) with the report and your machine. If it shows access to someone else's data, [report it privately](../SECURITY.md#report-a-problem) instead.
