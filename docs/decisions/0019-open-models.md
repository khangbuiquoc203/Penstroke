# 0019. Open models on our own machine, through Ollama

- **Status**: accepted for v0.1, as a choice beside [Claude](0015-models.md)
- **Date**: 2026-12-31
- **Decided by**: the project owner asked for an open source choice that costs nothing. The building agent chose the program and the model. Not yet reviewed by a person
- **Touches**: the model gateway, the agent worker's settings, and where questions are read

## Question

How can people get written answers without paying a provider, and without text leaving their own machine?

## Criteria

1. Isolation: no question or handbook text goes to anyone else, also not by a wrong setting.
2. Control: the output has our fixed shape, and our own checks still decide.
3. Durability: a missing or slow model never loses a question.
4. Residency: it runs wherever the company wants it.
5. Availability: if it fails, people get matching passages.
6. Speed: the models' part of a question must end within 40 seconds, the worker's limit.
7. Cost: free, with a licence that allows commercial use.

## Options for the program

| Option | Evidence for and against | Label |
| --- | --- | --- |
| Ollama 0.40.26 | Runs on Windows, macOS and Linux, under the MIT licence. Follows a JSON schema | Documented |
| | It can also pass requests on to its own cloud. With `:local` after the model's name it refused a cloud name, and its source shows that it refuses a local name that stands for a remote model | Tested, documented |
| | It cuts text that is too long, by a comment in its source. With `truncate: false` it answered with an error instead | Documented, tested |
| llama.cpp's own server | The engine inside Ollama, without a cloud. People would have to find, download and name model files themselves | Assumed |
| vLLM | Made for many people at once. Its documentation could not be opened on that day, so it was not compared | Assumed |
| A free offer of a hosted provider | No installation. The text leaves the company, which fails the first criterion | Assumed |

## Options for the model

The first three were already on the machine that measured. The last one is newer, and was downloaded after them to see whether that helps. The rule was written before the first result: the licence must be open source, then the most right answers win, and a larger model must have at least 3 more of 30 than a smaller one.

| Option | Right, with a right source | Rightly "not found" | Usual and slowest time | Licence | Label |
| --- | --- | --- | --- | --- | --- |
| `qwen2.5:7b-instruct` (4.7 GB) | 19 of 24 | 6 of 6 | 2.7 and 6.6 s | Apache 2.0 | Measured |
| `qwen2.5:14b-instruct` (9.0 GB) | 21 of 24 | 5 of 6 | 5.9 and 9.1 s | Apache 2.0 | Measured |
| `gemma3:12b` (8.2 GB) | 21 of 24 | 4 of 6 | 7.6 and 11.3 s | Google's own terms, with limits on use | Measured |
| `qwen3.5:9b` (6.6 GB) | 19 of 24 | 5 of 6 | 6.6 and 15.0 s | Apache 2.0 | Measured |

[The report](../../proofs/reports/answers.json) holds every mistake, and [the answers](../../proofs/answers/README.md) can be read. They were asked once, without letting the model think first, on an NVIDIA RTX 4060 Ti with 16 GB, one at a time. An agent read them, and no person has checked its notes yet.

The usual model was asked again after requests for leave were added, with changed instructions. Now 18 of 24 were right and 6 of 6 rightly "not found", usually in 3.1 seconds. The same five questions went wrong as before, and a sixth cited the wrong page. The report holds this newer result. The other models were not asked again.

**No model meets both goals**, which are 85% right answers and 90% rightly "not found". With so few questions, the difference between the models may be chance.

## Decision

Ollama, with `qwen2.5:7b-instruct` as the usual model. By the rule, the 14B one had only 1 more of 30, and the newer 9B one had 1 fewer. The usual model is also the fastest, fits a card with 8 GB, and never invented an answer that the handbook does not have. On a card with 16 GB, `SMALL_MODEL=qwen2.5:14b-instruct` is a fair choice: more right answers, but it once offered a benefit to someone who does not have it.

By the newer result, the 14B model has 2 more of 30, which is still less than 3.

**The stated gap.** The project's owner decided on 2026-12-31 to go on although the first goal is missed, because there is no budget for a paid model. So with an open model, expect about 1 in 4 answers to be wrong, incomplete or without the right page. This is for trying Penstroke out. It is not good enough for a company's employees without telling them so. Recording leave does not depend on it: a person confirms every request, and code checks every rule.

- **`:local` is added in code to every model name**, so no setting can send text to Ollama's cloud.
- **Each kind of answer has its own shape.** In a trial, a small model that was asked about vacation days also filled in a leave request, because the shape had a field for it. Our check refuses such an answer. Now the field does not exist for that kind. The check stays.
- **One model does both calls and the retry.** On a card with 16 GB, changing between two models took 17 seconds or more, and once ran out of memory. The retry uses some chance, because without it the same words would come back.
- **The model is loaded and asked for one word when the worker starts**, and stays for an hour after the last question. Ollama calls a model loaded before it is ready: right after a restart of the machine, the first question then waited 40 seconds and got no answer. With the one word asked for in advance, the first question after loading was answered in 15 seconds.

## Best argument against

In the first run, four of the five mistakes of the usual model are plain, confident and carry a source, such as "you will work" on a holiday. The checks in code cannot notice them, because the source was really found. Someone who does not open the source is misled. A paid model, or an open one that may think first, could do better. Neither was tried.

## Look again when

A newer open model fits the same graphics card, more than a few people ask at once, or a company wants the model on another machine. The connection to Ollama has no encryption or password of its own, so that machine must be in a network of the company's own.

## Sources

All read on 2026-12-31:

- [Ollama: structured outputs](https://docs.ollama.com/capabilities/structured-outputs), [questions and answers](https://docs.ollama.com/faq) on context size and cloud features, [thinking](https://docs.ollama.com/capabilities/thinking)
- [Ollama 0.40.26 source, `server/routes.go`](https://github.com/ollama/ollama/blob/v0.40.26/server/routes.go) on local names and remote models, [`api/types.go`](https://github.com/ollama/ollama/blob/v0.40.26/api/types.go) on cutting, and its [licence](https://github.com/ollama/ollama/blob/v0.40.26/LICENSE)
- [Model card of Qwen2.5-7B-Instruct](https://huggingface.co/Qwen/Qwen2.5-7B-Instruct), licence Apache 2.0
- [Model card of Qwen3.5-9B](https://huggingface.co/Qwen/Qwen3.5-9B), licence Apache 2.0
- [Gemma terms of use](https://ai.google.dev/gemma/terms), section 3.2 on restrictions
