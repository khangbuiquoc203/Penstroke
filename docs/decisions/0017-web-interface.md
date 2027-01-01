# 0017. Pages made on the server, with one small script

- **Status**: accepted. The look was decided later, in [0022](0022-design-kit.md)
- **Date**: 2026-12-31
- **Decided by**: the building agent, within the choices that the design leaves free. Not yet reviewed by a person
- **Touches**: the front door, the part to protect most

## Question

How do people see questions, progress and answers in a browser?

## Criteria

1. Isolation and control: hostile text from a model, a handbook or a colleague's typing cannot run, load or link to anything.
2. Few dependencies in the part to protect most.
3. Progress is visible within a second.

## Options

| Option | Evidence for and against | Label |
| --- | --- | --- |
| Starlette, Jinja2 templates and one script file | Starlette is already here through MCP. Jinja2 escapes text when told to. No build step | Documented |
| React with a JSON interface | Richer. Adds a second tree of packages and a build to the most sensitive part | Assumed |
| FastAPI | Its main gain is described JSON interfaces, and we have few | Assumed |

| Option for progress | Evidence for and against | Label |
| --- | --- | --- |
| Server-sent events | Part of the HTML standard. Browsers reconnect by themselves. One direction is all we need | Documented |
| WebSocket | Two directions that we do not need, and its own rules for security | Assumed |
| Ask again every second | The simplest. More requests, and still our fallback when a signal is lost | Assumed |

## Decision

Starlette, Jinja2 and server-sent events.

- **Text stays text.** Every template escapes. The content policy allows only our own scripts, styles and images, and no inline script. Either one alone would stop a script; we keep both.
- **Changes need a request token**, sent in a header of a JSON request, and a cookie with `SameSite=Lax`. A form on another site can send neither.
- **Closed by default.** One layer around the whole application checks the address, the session and the token. A new page is closed unless someone opens it there.
- **The worker reports progress through `NOTIFY`**: a turn's ID and the name of a step. A lost signal makes the display less detailed, and nothing else.

## Best argument against

Pages need a script to send a question, so the interface does not work without JavaScript.

## Look again when

The interface needs more than a page and a form, or accessibility testing finds what this cannot fix.

## Sources

All read on 2026-12-31:

- [Server-sent events, HTML standard](https://html.spec.whatwg.org/multipage/server-sent-events.html)
- [OWASP: preventing cross-site request forgery](https://cheatsheetseries.owasp.org/cheatsheets/Cross-Site_Request_Forgery_Prevention_Cheat_Sheet.html)
- [OWASP: content security policy](https://cheatsheetseries.owasp.org/cheatsheets/Content_Security_Policy_Cheat_Sheet.html)
