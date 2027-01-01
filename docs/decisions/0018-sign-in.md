# 0018. A separate test sign-in, and sessions in a signed cookie

- **Status**: accepted for v0.1. Real sign-in providers replace the test service in v0.2
- **Date**: 2026-12-31
- **Decided by**: the building agent, within the choices that the design leaves free. Not yet reviewed by a person
- **Touches**: whose data every request sees

## Question

Who tells the front door which person is asking, before companies connect their own sign-in?

## Criteria

1. Isolation: company and person come from a signed token, and the token must be for the company in the address.
2. Control: the front door has no way around sign-in, not even for tests.
3. Moving to a real provider changes settings, not the checks.
4. A trial starts within 10 minutes.

## Options

| Option | Evidence for and against | Label |
| --- | --- | --- |
| A small separate service that follows OpenID Connect: a one-time code, exchanged for a signed token | The front door makes the same checks as for a real provider. One more small image | Documented |
| A list of people inside the front door | The simplest. It is a way around sign-in, in the part to protect most | Calculated |
| Keycloak | A real provider. Heavy for a trial that should take 10 minutes | Assumed |

| Option for the session | Evidence for and against | Label |
| --- | --- | --- |
| A signed cookie that lasts 8 hours | No table, and any copy of the front door can check it. It cannot be ended early from our side | Calculated |
| A session table | Can be ended at once. Needs a new table that is read before the company is known, which means a hole in the wall | Calculated |

## Decision

The separate service, and a signed cookie.

- **The code flow with PKCE, a state and a nonce.** The token never passes through the browser's address bar. RFC 9700 advises against flows that put it there.
- **The front door checks** the signature with a fixed algorithm, the issuer, the audience, the expiry, the nonce, and that the company matches the address.
- **The key for sessions is calculated from the private turn key** with HKDF. Only the front door has that key, so there is no second secret to install or to leave at an example value.
- **The test service lists sample people only, needs no password, and starts only for an address on `localhost`.**

## Best argument against

Someone who leaves the company, or who signs out on a stolen copy of a cookie, keeps a valid session for up to 8 hours.

## Look again when

v0.2 connects real providers. Ending sessions early must be solved then.

## Sources

All read on 2026-12-31:

- [OpenID Connect Core 1.0](https://openid.net/specs/openid-connect-core-1_0.html), section 3.1.3.7 on checking tokens
- [RFC 9700, best practice for OAuth security](https://www.rfc-editor.org/rfc/rfc9700), sections 2.1 and 4.5
- [RFC 5869, HKDF](https://www.rfc-editor.org/rfc/rfc5869)
