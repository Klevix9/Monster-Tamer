# Project guide: what we built and why

For people (and AI models, see also [AGENTS.md](../AGENTS.md)) who need to understand the whole project quickly.
Written on 2026-12-01, two weeks before the 15 December hand-in. Facts here were checked against the code and by
running it; where something could not be run, it says so.

## 1. Context

- Course: UNIPI Advanced Software Engineering (Lab) 2026/27. Group: Klevi Xhani, Laiba Tanveer, Giacomo Fagiuoli.
- Hand-in: 15 December 2026 (aim: a few days earlier). Oral exam in January/February; everyone must be able to explain
  the whole project and their own parts. The professor evaluates the `main` branch only, with Bruno, from the README.
- Feedback received on the first upload, and what we did about it:

| Feedback | Resolution |
|---|---|
| Historian: justify the separate service or merge | kept separate, decision record `docs/decisions/002-historian.md` (idempotent retried delivery pays for the distributed write) |
| README told Linux users to run a non-executable script | script is executable, README uses `bash certs/generate-certs.sh` |
| Same-species-in-a-team rule inconsistent | one rule everywhere: same *owned* monster once, two monsters of one species allowed (rules, OpenAPI, code, tests) |
| Mark which catalogue endpoints exist | README status; now everything is real |
| Catalogue tests: known monster, non-empty list, one malformed-id answer | done in monsters tests (teammate branch) and documented in `monsters.yaml` |
| CI: assert a catalogue value through the gateway; same Python as images | done: exact values of `mon-001`, Python version read from the Dockerfile |
| Security: salted hashes, other sensitive data, follow the access-security lab | scrypt + salt, `docs/security.md`, RS256/OAuth2 |
| Focus first on register -> starters -> returning player, then durable encounter completion | both implemented and tested (sections 4-5) |

## 2. State of the repository

Branch `claude/gracious-thompson-d4xs4j` holds all of the work below. It was built on top of the teammates' stacked
branches (`issue-36-starters-collection` ... `issue-40-bruno`, PRs #54-#58), so it contains them. `main` still has
the older state (only monsters real). Merging is pending (see AGENTS.md, open items).

Who did what (from the git history): Klevi - architecture, OpenAPI, game rules, account (first registration),
CI/Docker base; Laiba - monsters DB, ownership (starters, teams, rewards), JWT checking, Bruno for monsters/ownership,
encounter rules; Giacomo - frontend skeleton, screens mapping. The final stretch (account on Postgres, encounter,
historian, frontend wiring, Bruno account/historian/integration, Locust, CI, docs, report) was done with an AI coding
agent in one session and is described in the report's Gen-AI section.

## 3. Architecture in one page

```
browser --HTTPS--> [gateway nginx :8443] --HTTPS--> account:5000 | ownership:5001 | monsters:5002 | encounter:5003 | historian:5004
                        /internal/* -> 404                 each service -> its own Postgres (TLS, private docker network)
frontend container (nginx :5173, not in the compose network) --> only the gateway
```

Internal calls: encounter -> ownership (team + IVs, reward), encounter -> monsters (stats), encounter -> historian
(entry), ownership -> monsters (starters, existence). Account calls nobody. No cycles.

Key decisions and reasons:

| Decision | Why |
|---|---|
| One Postgres per service on a private network | no shared persistence (smell), blast radius |
| Python 3.15 + FastAPI + pg8000 (pure Python driver) | no system libraries in images, fewer CVEs; TLS via `ssl.SSLContext` |
| TLS everywhere with our own CA, services verify names | requirement; `certs/generate-certs.sh` |
| OAuth2 password grant + RS256 JWT, distributed validation | only Account can sign; others verify with a public key, no per-request call; cost: logout visible only to Account |
| Player registered lazily on first `GET /collection` (empty collection), one starter chosen once | exactly once (one transaction), registration independent of Ownership |
| Server plays the battle from a stored 16-char seed | client cannot cheat; results are recomputable and testable |
| Result saved atomically first; reward and history delivered after, idempotent on `run_id`, retried every 5 s | no lost or duplicated rewards even with outages (US-25) |
| One active run per player via partial unique index | correct under concurrent requests |
| Historian separate | different load/trust; append-only; see decision 002 |
| Token code copied into services (no shared library) | avoids shared-library coupling; identical files, same tests |
| `/internal/*` protected by gateway + networks only | known gap: no service token (documented in threat model) |

## 4. What each service does (details that are easy to forget)

**account** (`services/account`): tables `players` (id, username lowercase unique, display_name, avatar,
password_hash, failed_attempts, locked_until) and `revoked_tokens(jti, expires_at)`. `POST /auth/register` (201;
username `[A-Za-z0-9_]{3,20}`, password 8-128 with digit + special; 409 taken, case-insensitive), `POST /auth/token`
(form, RFC 6749 errors `invalid_grant`, `unsupported_grant_type`, 429 + `Retry-After`), `POST /auth/login` (JSON, 401),
`POST /auth/logout` (204, deny-list), `GET/PATCH /me`. scrypt N=2^14,r=8,p=1 with a dummy hash for unknown users.

**monsters**: seeds 27 monsters + PNGs (BYTEA) at startup (validated allow-lists), serves `/monsters`, `/monsters/{id}`,
`/image`; internal `/internal/monsters?ids=` (max 20, order kept, duplicates allowed) and `/internal/starters`.

**ownership**: tables players, owned_monsters (IVs 0-10, gender, source, run_id unique), teams, team_members.
`GET /collection` registers a new player with no monsters; `POST /collection/starter` gives one chosen starter once (IV 7/7/7); `/teams` CRUD + `validate` + `activate`
(1-4 members, owned, no owned monster twice, max 3 teams, first team active, deleting the active one promotes the
oldest); internal team check (now returns IVs and gender), internal starters, internal reward (idempotent on
`run_id`, 409 `collection_full` at 50 monsters, 409 `run_already_rewarded`).

**encounter**: static catalogue of 19 encounters (`catalogue.py`; difficulty easy 0.8, medium 1.2, hard 1.5, boss 1.8, mega 2.0;
reward = wild monster). `battle.py` is pure and implements `docs/EncounterRules.md` exactly (tests reproduce its worked
example: seed `a1b2c3d4e5f60718` wins in round 9, reward IVs 0/10/1 female; seed `0123456789abcdef` loses with 17 HP
left). Table `runs` (team and wild snapshots as JSONB, status, outcome, reward, `reward_state`, `history_state`).
Endpoints: `GET /encounters[/{id}]`, `POST /encounters/{id}/runs` (checks team with Ownership, stats with Monsters; 404
/403/422/409/503), `GET /runs/{id}` (lazy expiry, retries pending delivery), `POST /runs/{id}/resolve` (no body, else
400 `body_not_allowed`; 409 `run_already_ended`/`run_expired`), `POST /runs/{id}/abandon`. Background loop
(`process_pending`) expires overdue runs and delivers reward + history. 10 minute limit, enforced in SQL.

**historian**: table `history(run_id PK, player_id, ended_at, entry JSONB)`. `GET /history` (limit 1-100, offset,
newest first), `GET /history/{run_id}` (403/404), internal `POST /internal/history` (201 new, 200 identical, 409
different data; strict schema; times normalised to UTC before comparing).

**frontend**: ES modules (`js/api.js` all calls, `js/app.js` screens). Token in `sessionStorage`; images fetched with
the token and shown from blob URLs; `textContent` only; CSP allows only the gateway; one request at a time; a screen
that fails to load is not shown (shows the error on the previous one). Served by nginx-unprivileged on :5173 (the
gateway allows that origin via CORS).

## 5. Game flow (what the integration test plays)

register -> login -> `POST /collection/starter` (1 starter) -> `POST /teams` -> `POST /encounters/{id}/runs` ->
`POST /runs/{id}/resolve` -> `GET /collection` (+1 monster on a win) -> `GET /history` -> `GET /history/{id}`;
second player gets 403 on all of it; returning player after a new login sees collection, team, history.

## 6. Tests and what they proved

| Layer | Where | Numbers / notes |
|---|---|---|
| Unit | `services/*/tests` | account 48, ownership 94, monsters 28, encounter 51, historian 28 = 249; fakes for DB/services |
| Real Postgres check of the SQL | ad hoc scripts during development (not committed) | atomic finish, unique active run, lockout counting, backup/restore |
| Bruno component | `tests/bruno/{monsters,monsters internal,ownership,ownership internal,account,historian}` + `tests/component/compose.*.yaml` | `bash tests/run-component.sh <service>` |
| Bruno integration | `tests/bruno/integration` (49 requests) | `bash tests/run-integration.sh` |
| Locust | `tests/locust/locustfile.py` | `Browser` (reads) and `Tamer` (write path); 20 users/40 s: 664 requests, 0 failures, ~17 req/s on a laptop without Docker |
| Browser | scripted Chromium run (not committed) | register, team, fight, history, logout, returning player, wrong password; no JS errors |
| Static/dependency | Bandit `-ll` (0 issues, all levels clean), pip-audit (clean) | Trivy/Docker Scout only in CI / by hand |

What has **never** been executed: `docker compose up` of the final compose file, the nginx gateway config with the
new services, the Dockerfiles of the new services, the CI workflow, `tests/run-component.sh`. Everything else ran.

## 7. Security summary

See `docs/security.md` and report sections 8-11. Passwords: salted scrypt. Tokens: RS256, `sub/iss/aud/iat/exp/jti`, 1 h.
Lockout 5/15 min. Authorization by owner comparison (403). Allow-list validation, parameterised SQL, no input echo.
Docker secrets for DB passwords and JWT keys; TLS 1.2+ on every hop including to Postgres; non-root containers.
Gaps: no service-to-service auth, no gateway rate limiting, logout not seen by other services, volumes not encrypted.

## 8. How to do common tasks

| Task | Command |
|---|---|
| Run the stack | `bash certs/generate-certs.sh && docker compose up --build -d --wait` |
| Run without Docker (sandbox) | `bash tools/nodocker/start.sh` (see its README), `bash tools/nodocker/stop.sh` |
| Run the frontend | `docker build -t monster-tamer-frontend frontend && docker run --rm -p 5173:5173 monster-tamer-frontend` |
| Component test | `bash tests/run-component.sh account` |
| Integration test | `bash tests/run-integration.sh` |
| Locust | see README section 8 |
| Backup / restore | `bash tools/backup.sh`, `bash tools/restore.sh backups/<time>` |
| Dev token for a player | `python tools/dev_token.py [uuid]` (needs `certs/out`, PyJWT, cryptography) |
| Re-export Bruno | `tools/export_bruno.js` (header explains `npm i @usebruno/filestore` + `NODE_PATH`) |
| Rebuild the report PDF | `NODE_PATH=$(npm root -g) node tools/build_report.js` (edit `docs/report/report.html` first) |
| Re-render the diagram | `NODE_PATH=$(npm root -g) node tools/render_architecture.js` |
| Reset everything | `docker compose down -v` |

## 9. Remaining work, in priority order

1. Merge to `main` (decide: this branch, or PRs #54-#58 first); watch CI go green and fix what it finds.
2. Run the whole thing on a Docker machine from a clean clone (issue #48), including `bash tests/run-component.sh <svc>`.
3. User tasks: export the backlog sheet to `docs/`, add the Docker Scout screenshot, rebuild the PDF, confirm the
   report's contribution table and Gen-AI section, rehearse the oral exam (everyone: architecture, flow, security).
4. Optional hardening if time remains: service token or mutual TLS for `/internal/*`, gateway rate limiting,
   connection pooling, a Locust run on the real Docker stack for the report's numbers.
