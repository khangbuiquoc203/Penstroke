# Model gateway

**Responsibility**: the only code that talks to a model provider. It decides which model sees a company's text. In this version it is a module inside the agent worker.

**Interfaces**: one call, with a purpose (`understand`, `answer`, `leave`, and a retry for the last two), facts made by code, untrusted text, and the seconds left. It returns a parsed output or one failure.

| File | Does |
| --- | --- |
| `shapes.py` | The output shapes. They never contain company data |
| `prompts.py` | The instructions, with a version number, and how facts and untrusted text are written down |
| `gateway.py` | Picks the model from the company's policy, checks the output, counts tokens |
| `anthropic.py` | The Anthropic API |
| `ollama.py` | Open models on a machine of our own, run by Ollama |
| `scripted.py` | A stand-in for tests and proofs that can also be hostile. No setting can select it |

**When something fails**

| Failure | Means |
| --- | --- |
| `unavailable` | Any error or timeout from the provider, a policy we do not know, or no provider chosen |
| `refused` | The provider declined to answer |
| `invalid_output` | Cut off, empty, or not in the expected shape |
| `over_budget` | This question has used its tokens |

**Proven by**: `tests/contract/test_model_gateway.py`, `tests/contract/test_ollama.py`.

**Choices**

- **Untrusted text is sent as JSON.** Text inside it cannot close the field that it is in. It can still try to persuade the model, so nothing depends on the model refusing.
- **Prompts and answers are never stored or logged here.** The log holds the model's name, times and token counts.
- **[Which models, and why](../decisions/0015-models.md)**. The provider's own switch to another model is not used.
- **[Open models](../decisions/0019-open-models.md) are a choice, never a fallback.** A failing provider leads to matching passages, not to a model that nobody chose.
