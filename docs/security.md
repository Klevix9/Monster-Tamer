# Security notes

What is implemented, how it is verified and what is left. The report (`docs/Monster_Tamers_Report.pdf`,
sections 8 to 11) has the same content with diagrams and the STRIDE table.

## Passwords (Account) - done

- Stored only as **salted scrypt** hashes (`hashlib.scrypt`, N=2^14, r=8, p=1, 16 random bytes of salt per
  password, parameters inside the stored string). Compared with `hmac.compare_digest`.
- Rules from `docs/game-rules.md`: 8-128 characters, at least one digit and one special character.
- Wrong password and unknown user give the same answer, and the same amount of hashing work.
- 5 failed logins lock the username for 15 minutes (counted atomically in the database).
- Passwords and hashes are never logged or returned.

## Tokens - done

- OAuth2 password grant (`POST /auth/token`), access token = **RS256 JWT**, 1 hour, claims
  `sub`, `iss`, `aud`, `iat`, `exp`, `jti` ([decision 002](decisions/002-player-tokens.md)).
- Distributed validation: only Account has the private key; the other services verify with the public key.
- Logout deny-list (`jti`) lives in Account's database and is only checked by Account (limitation: other
  services accept a logged-out token until it expires).

## Other sensitive data and secrets - done

| Data | Protection |
|---|---|
| Passwords | salted scrypt hash |
| JWT private key | Docker secret, mounted only in Account |
| Database passwords | random, one Docker secret per database, never in environment variables or images |
| TLS keys | `certs/out` (not in git), each container only gets its own key, CA key is never mounted |
| In transit | TLS 1.2+ everywhere: browser-gateway, gateway-service, service-service, service-database (`hostssl` + SCRAM) |
| Personal data | none stored besides the pseudonymous username |
| Data at rest | one database per service on a private network; volumes are not encrypted (host's job) |

## Input handling - done

Allow-lists and strict schemas (unknown fields refused), parameterised SQL only, errors never echo the input,
size limits (1 MB at the gateway, 4 KB for OAuth2 forms), frontend uses `textContent` and a Content-Security-Policy.

## Friends, challenges and turn-by-turn battles

- A challenge is only possible between accepted friends: Encounter asks Account (`/internal/players/{id}/friends/{other_id}`) before it starts one.
- Challenges and turns are computed on the server from stored team snapshots and a secret seed; a turn only sends a `move_id` the active monster knows (422 otherwise), and the seed is shown only after the run ends.
- A player can only play turns of their own run (403), and the same turn sent twice counts once (409 `turn_conflict`).
- Accepted limitations: friend requests reveal whether a username exists; a challenge shows the friend's active team; there is no limit on how many challenges two friends play.

## Verification

Unit tests (forged tokens, lockout, authorisation), Bruno component and integration tests (two players, 403/401),
Bandit, pip-audit and Trivy in CI on every pull request.

## Not done (accepted limitations)

- Service-to-service calls are not authenticated: `/internal/*` is protected by the gateway (404) and by
  Docker networks only. A service token or mutual TLS would be the next step.
- No rate limiting at the gateway.
- Volumes are not encrypted at rest.
