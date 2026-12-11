# Instructions for AI coding agents

This file is for any AI model or coding agent working on this repository. Read it fully before changing anything.
A human-oriented overview of the whole project is in [docs/PROJECT_GUIDE.md](docs/PROJECT_GUIDE.md); the commands for
people are in [README.md](README.md). Where this file and the code disagree, the code and tests win: tell the user.

## What this project is

Monster Tamers: final project of the UNIPI "Advanced Software Engineering (Lab)" 2026/27 course. A monster collecting
game. Five Python/FastAPI microservices (account, ownership, monsters, encounter, historian) behind an nginx HTTPS
gateway, one Postgres per service, a separate static frontend container. The project is **graded on a checklist** (see
"Grading rules"), by a professor who reads only the `main` branch, runs the README commands, uses Bruno as REST client,
and compares what the report claims with the code and the tests. **Never claim something the repository does not do.**

## Ground rules

1. **Git.** Work on the branch the user names. Do not push to `main`, do not force-push, do not rewrite history, do not
   open pull requests or comment on GitHub unless the user asks. Commit only when asked, with a normal message. Never
   commit `certs/out/` (keys, passwords) or any secret; it is in `.gitignore`. Do not put model names in commits, code
   comments or docs.
2. **Several people work in parallel** (Klevi, Laiba, Giacomo). Before large changes run `git fetch` and look at
   `origin/*` branches and open PRs (`gh api repos/Klevix9/Monster-Tamer/pulls`). Do not redo what exists on another
   branch. If a merge conflicts, understand both sides; never discard someone else's work to make it pass.
3. **Privacy.** Do not send personal data (names, emails) to external services.
4. **Ask before** anything outward-facing or hard to undo (pushing to shared branches, deleting, publishing).
5. **Be honest in reports.** If you could not run something (for example Docker), say so in your answer and in the
   docs. Do not invent screenshots, results or test outputs.

## Repository map

```
services/<name>/app/        service code (main.py, db.py, repository.py, auth.py/tokens.py, errors.py)
services/<name>/tests/      pytest unit tests with fakes (no Docker, no database)
services/<name>/requirements.txt   EXACT pinned versions (everything installed), requirements-dev.txt = pytest etc.
gateway/                    nginx config + Dockerfile       frontend/   static UI + nginx + Dockerfile
seed/                       27 monsters + PNGs              certs/      certificate/secret generator (output in certs/out)
tests/bruno/                Bruno collection (.bru files)   tests/component/  compose files per component test
tests/locust/               performance tests               tests/run-component.sh, run-integration.sh
tools/                      dev_token.py, backup/restore, export_bruno.js, build_report.js, render_architecture.js,
                            nodocker/ (run the stack without Docker)
docs/                       OpenAPI (*.yaml), game rules, decisions/, security.md, backlog.md, report/, ci/, locust/, bruno/
.github/workflows/ci.yml    CI (a copy must exist in docs/ci/ci.yml)
```

## How to verify your work (do this before saying "done")

```bash
# unit tests, static analysis, dependency audit - per service (use a venv; Python 3.12+ is fine locally)
cd services/<name> && pip install -r requirements.txt -r requirements-dev.txt
python -m pytest -q && bandit -r app -ll && pip-audit -r requirements.txt

# OpenAPI files must stay valid
pip install openapi-spec-validator && for f in docs/*.yaml; do python -m openapi_spec_validator $f; done

# compose files parse
docker compose config -q            # (works without a daemon)
```

Full stack: `bash certs/generate-certs.sh && docker compose up --build --detach --wait && bash tests/run-integration.sh`.
**If Docker is not available** (common in sandboxes) use `tools/nodocker/` (real TLS, real Postgres, services as
processes, gateway stand-in): see `tools/nodocker/README.md`. It does not test compose, nginx, Dockerfiles or CI, so
say so. The Bruno CLI runs with `npx @usebruno/cli@4.4.0 run <folder> --env <env> --cacert certs/out/ca.crt`.

## Conventions you must follow

- **Errors** are always `{"error": "<code>", "message": "<sentence>"}` (see each service's `errors.py`); never echo
  user input back. Malformed input is `400 invalid_request`; a well-formed id that does not exist is `404`; a rule
  violation is `422`; no/invalid token `401`; someone else's resource `403`. The token is checked **first**.
- **Identity** always comes from the verified JWT `sub`, never from a body or path.
- **SQL**: parameters only (`%s`). Bandit `B608` also fires on f-strings/concatenation that build SQL; write full
  literal statements (CI runs `bandit -r app -ll` and fails on medium+). Do not use `assert` in app code.
- **Database access** is `pg8000` with a TLS context (see `db.py`); one connection per request; `commit()` after each
  statement and `rollback()` on error. JSONB columns: pass `json.dumps(...)` with `%s::jsonb`.
- **Atomicity/idempotency**: state changes that must happen once use one `UPDATE ... WHERE status = '...' RETURNING`,
  a unique index, or `ON CONFLICT DO NOTHING`. Cross-service writes (reward, history) are idempotent on `run_id` and
  retried; keep that property.
- **Secrets**: Docker secrets (`/run/secrets/...`), never environment variables, never in images or git.
- **Pins**: dependency versions are exact. Changing a direct dependency means reinstalling in a clean venv and
  re-freezing (see the header of each `requirements.txt`).
- **The client decides nothing**: the frontend has no game logic; results, rewards, team rules live in the backend.
- **Tests with code**: every endpoint needs a valid and an invalid test (unit) and Bruno coverage; assertions must
  check bodies/codes, not only 2xx.

## Keep these in sync (the professor checks consistency)

| If you change... | also update |
|---|---|
| an endpoint, status code, field or error code | `docs/<service>.yaml`, unit tests, Bruno `.bru` files (`tests/bruno/...`), then re-export (`node tools/export_bruno.js`, see header) |
| game rules or constants | `docs/game-rules.md`, `docs/EncounterRules.md`, the OpenAPI descriptions, `docs/backlog.md` interpretations, the report |
| `.github/workflows/ci.yml` | copy to `docs/ci/ci.yml` (a CI job compares them) |
| `tests/locust/*` | copy `locustfile.py` and `requirements.txt` to `docs/locust/` |
| architecture | `docs/architecture.svg`, render the PNG with `tools/render_architecture.js`, README table, report |
| anything the report states | `docs/report/report.html`, rebuild with `tools/build_report.js` (needs Playwright), commit the PDF |
| compose, ports, commands | README sections 5, 8, 10 |
| a service's Python base image | all `Dockerfile`s use the same `python:X.Y.Z-slim-bookworm`; CI reads the version from the Dockerfile |

## Pitfalls already hit (do not repeat)

- `certs/generate-certs.sh` is shared state: when adding a service or database, add it to `SERVICES` and `DATABASES`
  there, to `docker-compose.yml` (service, db, private network, volume, secret) and to the gateway config if public.
  Once an edit replaced the script with an older copy and silently dropped the JWT key generation; diff before commit.
- Bruno scripts run in a sandbox: `Buffer.from(x, "base64url")` does not exist (decode base64url by hand);
  `bru.setVar` values are strings (use `JSON.stringify` for arrays).
- Locust and all clients must trust `certs/out/ca.crt` (self-signed CA); never disable TLS verification.
- `docker compose up` needs `certs/out` first. After regenerating certificates delete the database volumes
  (`docker compose down -v`), because Postgres only reads its password on first creation.
- The gateway `docs/gateway.conf` is **not** the active config (`gateway/gateway.conf` is). Do not "fix" the wrong file.
- The earlier README/report must not describe stubs (501) any more; all five services are real.

## Grading rules (from the professor's "Towards the deadline" slides) - keep them satisfied

- Only `main` is graded; README alone must be enough to run the backend, the frontend, Bruno tests (component and
  integration), Locust, security analyses, CI, and to reset/clean up.
- Backend: microservices, `docker compose up`, REST, HTTPS, persisted data; full loop team -> encounter -> result and
  reward -> persistent progress and history; frontend in a **separate container outside the compose network**, calling
  only the gateway; pinned dependencies; avoids architectural smells (endpoint-based interaction is allowed).
- `docs/`: final report PDF, completed backlog, OpenAPI for gateway and services, Bruno JSON exports, Locust copies, CI
  YAML copies. Bruno component tests for at least 3 services (valid + invalid for every endpoint) and integration tests
  through the gateway; Locust against the gateway; HTTPS everywhere, sanitised input, protected sensitive data;
  OAuth2 + JWT; automated security analysis; images without fixable CRITICAL/HIGH vulnerabilities.
- Report: English, PDF, short and accurate; distinguishes implemented / designed / optional; includes STRIDE threat
  model, token claims, Gen-AI use. Every group member must understand the whole project (oral exam Jan/Feb).

## Open items when this file was written (check the repo before assuming)

1. Merge everything to `main` (the work lives on `claude/gracious-thompson-d4xs4j`, which contains the teammates'
   branches issue-36..40 as well; open PRs #54-#58 overlap with it). Needs a human decision.
2. `docs/Project_Backlog_with_criteria.xlsx` must be exported by the user from their Google Sheet.
3. Docker Scout screenshot for the report (`docs/report/img/scout.png`), then rebuild the PDF.
4. Someone with Docker must run the full stack, the component tests and CI once (they could not be run in the sandbox
   where this was written); fix what they reveal.
5. Not done: service-to-service authentication, gateway rate limiting, green stories US-07, 08, 13, 22, 26, 27,
   31-33 and US-29 criterion 3.
6. Group contribution table and Gen-AI section of the report must be confirmed by all three members.
