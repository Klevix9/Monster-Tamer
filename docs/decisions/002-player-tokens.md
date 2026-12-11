# 002 - Player tokens and starter grant

User stories: US-06, US-09.

## Player tokens

The login token is a JWT. Account makes it, the other services check it.

| What | Value |
|---|---|
| Algorithm | RS256 only (other algorithms are refused) |
| Signing key | `certs/out/jwt_private.pem`, only for account |
| Checking key | `certs/out/jwt_public.pem`, for the other services (docker secret `jwt_public_key`) |
| `sub` | player id (UUID) |
| `iss` | `monster-tamer-account` |
| `aud` | `monster-tamer` |
| `exp`, `iat` | required, token lasts 1 hour |
| `jti` | token id, used by account for logout |

Both keys are made by `certs/generate-certs.sh`, only the first time.

We use a key pair (RS256) and not a shared secret, so only account can make
tokens. The other services can only check them.

Monsters and ownership both check the token the same way. If it is missing or
not valid, the answer is 401. This is always checked first, so for someone else's
team you get 401 without a token and 403 with a valid one.

Until account can log in, `tools/dev_token.py` makes test tokens with the same
key and claims (only for local tests and CI).

Note: after logout, a token still works in the other services until it expires
(max 1 hour), because they don't ask account every time.

## Starter grant

- A new player starts with no monsters and chooses one starter (mon-001, mon-002 or
  mon-003), once, with `POST /collection/starter`. (Until December 2026 every player got all
  3 starters; players from then keep them.)
- The player is registered on the first `GET /collection`. Account can also call the
  internal endpoint after registration, but it is not needed.
- Only once, also with two requests at the same time: the player row in the
  `players` table is added in the same transaction, and a second request
  finds it and adds nothing.
- If monsters is down when the player chooses, the answer is 503 and nothing is
  saved, so the player can try again.
- The chosen starter has IVs 7/7/7 so everyone starts equal. Gender is random.
- The list of starters comes from the monsters service.

## Database

`ownership-db` is set up like `monsters-db`: its own Postgres, private network,
encrypted connection, password as a docker secret, named volume.
