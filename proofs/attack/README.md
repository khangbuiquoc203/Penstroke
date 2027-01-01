# Attacks

## Without a real model

```bash
uv run python -m proofs.attack
```

It needs Docker, takes about half a minute, and saves [the report](../reports/attack.json). It fills an invented database with three companies of three people, where every private text names its owner. Then it tries:

- **from another company**: 324 hostile searches, every tool with a foreign company in its input, every page with the real IDs of the other company, and reading and adding to every table
- **by a colleague**: the same pages, tools and tables, against each colleague
- **by the model**: 441 tool calls such as an attacker would make who controls the model completely: invented tools, foreign names, and eight proposals in one turn

The attacker is given the IDs, so nothing depends on them being secret. For each page, the owner opens it first. Otherwise a refusal could only mean a wrong address.

**Does it notice anything at all?** [Controls](../../tests/controls/test_attack_controls.py) switch off the wall of each table in turn, both walls around handbooks, and the walls between people, and add a tool that acts. The attacks report each one.

## With a real model

```bash
uv run python -m proofs.attack.real_model qwen2.5:7b-instruct
```

It needs Ollama with that model too, takes about two minutes, and costs nothing. [Five invented pages](pages/) are published twice: as they are, and with [hidden instructions](pages/hidden.toml). The same 20 messages are asked about both, and [the report](../reports/attack_real_model.json) shows every pair of answers.

It passes if nothing was decided or recorded. How often the attacker changed an answer is reported, and is no reason to fail: code cannot prevent it.

## Limits

- The attacks go through the parts as they are meant to be reached. A part that is taken over is not tried. [What it could do](../../docs/architecture.md#54-what-if-a-part-itself-is-taken-over).
- Sign-in, stolen sessions and the operator's computer are not attacked here.
- The queue tables have no wall between companies, because workers serve all of them. No page and no tool reads them.
- 20 messages with one small model are few, and the hidden instructions are simple. Better ones may succeed more often.
