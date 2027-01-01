# 0011. The official MCP library on both sides, without an adapter

- **Status**: accepted
- **Date**: 2026-12-31
- **Decided by**: the building agent, within the choices that the design leaves free. Not yet reviewed by a person
- **Touches**: the agent worker and the tools server

## Question

How does the agent worker call the tools server, and what does the tools server offer?

## Criteria

1. Control: the server offers the listed tools and nothing else.
2. Isolation: every request proves whose data it is for. Nothing is remembered from an earlier request.
3. Availability: any copy of the server can answer any request.
4. Few dependencies.

## Options

| Option | Evidence for and against | Label |
| --- | --- | --- |
| `mcp` 2.4.1 on both sides, and its low-level server | Protocol version 2026-07-28 has no sessions. The low-level server announces only what we write. All parts resolve into one lock file | Tested |
| `langchain-mcp-adapters` 0.3.2 | Turns tools into LangChain tools, which we do not need for three tools. Needs `mcp` below 2.0, so the worker and the server need separate environments | Tested |
| Plain HTTP with JSON | The simplest. Loses a standard that companies can check and reuse | Assumed |

## Decision

`mcp` 2.4.1 on both sides. The tools server uses the low-level server class and checks input itself, with unknown fields refused. LangGraph only orders the steps.

Our own few lines check the credential on every request, before the library sees it. The library's OAuth support is meant for clients that must discover where to sign in. Here the only client is our worker, and the credential comes with the job.

## Best argument against

We write a thin client call and a credential check that a library could give us.

## Look again when

The adapter supports `mcp` 2.x and would save real code, or anyone else's client must connect.

## Sources

- [MCP Python SDK, deployment](https://py.sdk.modelcontextprotocol.io/run/deploy/), read on 2026-12-31
- [MCP specification 2026-07-28, authorization](https://modelcontextprotocol.io/specification/2026-07-28/basic/authorization), read on 2026-12-31
- [RFC 6750](https://www.rfc-editor.org/rfc/rfc6750), section 3, for the 401 answer
