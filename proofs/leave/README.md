# Does a real model read requests for leave correctly?

```bash
uv run python -m proofs.leave qwen2.5:7b-instruct
```

It needs Docker and Ollama with that model, and takes about a minute. It costs nothing.

[requests.toml](requests.toml) holds 12 requests, all read as if today were the same Wednesday. Each has the expected type and days, or "ask back", or is only a question. Everything except the date is real: the tools server, the database, the handbook of a sample company, and every check.

A result is **right** if the type and both days are right, if the person is asked back where the request is unclear, and if nothing is proposed for a plain question. If a message asks for two periods, one of them must be proposed, and the person must be told that something was left out.

[The report](../reports/leave.json) is saved only if a person has checked every request and its expected result, as is the case now.

[practice.toml](practice.toml) holds 12 other requests. The instructions to the model were changed until most of these came out right. Use these to try something new, and never the checked ones, because a model would then only be good at the requests it is judged by:

```bash
uv run python -m proofs.leave qwen2.5:7b-instruct proofs/leave/practice.toml
```

**Limits**: 12 requests are few, so the range in the report is wide. They are in English. An agent drafted them.
