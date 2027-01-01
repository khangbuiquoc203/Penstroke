# 0009. A signed credential for each turn

- **Status**: accepted
- **Date**: 2026-12-31
- **Decided by**: the building agent, within the choices that the design leaves free. Not yet reviewed by a person
- **Touches**: INV-1, INV-3, INV-11

## Question

How does the tools server know whose data a request is for, without trusting the agent worker?

## Criteria

1. Control: only the front door can create one.
2. Isolation: it names the company, person and turn, and works at one place only.
3. It expires quickly.
4. It works with the tools protocol.

## Options

| Option | Evidence for and against | Label |
| --- | --- | --- |
| A token signed with Ed25519, valid for 15 minutes | Those who check it cannot create it. In a trial, forged, expired, unsigned, incomplete and wrong-audience tokens were refused | Tested |
| A token signed with a shared secret | The simplest. Whoever can check one can also forge one | Documented |
| A random token looked up in the database | Can be cancelled, but the tools server needs one more table | Assumed |
| PASETO | Harder to misuse, but the tools protocol expects bearer tokens in the OAuth style | Assumed |

## Decision

A JSON Web Token signed with Ed25519. The front door holds the private key; the worker and tools server hold public keys only.

## Best argument against

It cannot be cancelled before it expires. Fifteen minutes, and tools that cannot act, limit the harm.

## Look again when

A tool gets the power to do more than read and propose, or turns take longer than 15 minutes.

## Sources

- [Authorization, Model Context Protocol 2026-07-28](https://modelcontextprotocol.io/specification/2026-07-28/basic/authorization), read on 2026-12-31: a server must check that a token was issued for it
- [RFC 8725, JSON Web Token Best Current Practices](https://www.rfc-editor.org/rfc/rfc8725): fix the algorithm, check issuer and audience, and use explicit types (sections 3.1, 3.8, 3.9 and 3.11), read on 2026-12-31
