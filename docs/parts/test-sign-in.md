# Test sign-in

**Responsibility**: lets you try Penstroke as a sample person, without connecting a real sign-in provider. **It asks for no password. It is not for real use.**

**Interfaces**: `/authorize` shows the sample people of one company. `/token` exchanges a one-time code for a signed token. `/jwks` gives the public key.

**What keeps it away from real installations**

- It is a separate image that no other part contains. It shares only the files in `src/penstroke/look/`, which hold no code of the front door.
- It refuses to start unless Penstroke's address is on `localhost`.
- It knows only the people in `samples/employees`.
- The front door treats it like any other provider and has no way around it.

**When something fails**: codes and the signing key live in memory. After a restart, sign in again.

**Proven by**: `tests/contract/test_http.py` and `tests/contract/test_test_sign_in.py`.

**Choices**: [a separate service instead of a list inside the front door](../decisions/0018-sign-in.md).
