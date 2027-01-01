# Front door

**Responsibility**: the only part that a browser reaches. It checks who is asking, saves questions, and shows results. It also shows requests for leave as cards and saves what the person decides. It holds no model code and records no leave.

**Interfaces**: pages and a few JSON requests, one address per company (`clef.localhost:8080`). `/health` says only that the process runs.

| File | Does |
| --- | --- |
| `security.py` | One layer around everything: company from the address, session, request token, headers, and errors without details |
| `session.py` | Issues and reads the signed session cookie |
| `sign_in.py` | Starts and completes sign-in, and checks the token |
| `limits.py`, `messages.py` | Counts today's questions. Saves message, turn, credential and job together |
| `conversations.py`, `results.py` | Reads the person's own conversations and results |
| `card.py` | Reads proposals for the page, and works out their status |
| `decisions.py` | Saves a decision and the job for it together |
| `events.py` | Passes progress on to the browser |
| `app.py`, `main.py` | The list of paths, and the start |

**A card** shows only what the database holds for the proposal, with a warning for each flag. No text from the model is on it. Its status (open, expired, rejected, being recorded, recorded, refused) is worked out from stored rows each time and never stored itself.

**A decision** carries the fingerprint of the content that the person saw. It is refused with 409 if the request was decided before, has expired, or has another fingerprint. A decision cannot be changed.

**When something fails**: the person sees a reference number, and the log holds the same number with the place in the code. "Not found" and "not yours" give the same reply. A company that is listed but not in the database yet gets a sentence that says so. If a progress signal is lost, the page still notices the result within about a second.

**Proven by**: `tests/contract/test_http.py`, `tests/browser/`, `tests/contract/test_http_proposals.py`, `tests/integration/test_ask_and_answer.py`, `tests/integration/test_decisions.py`, and controls in `tests/controls/test_answer_controls.py` and `tests/controls/test_action_controls.py`.

**Choices**

- **Company and person come from the session only**, and the session's company must match the address. [How sign-in works](../decisions/0018-sign-in.md).
- **Questions are counted while the company's counter row is locked**, so questions sent at the same moment cannot pass the limit together. The price: one company's questions are saved one after another, which takes milliseconds.
- **Pages are made on the server.** [Why](../decisions/0017-web-interface.md).
