# Monster Tamer

Final project for the UNIPI ASE 26/27 course. It is a monster collecting game: you register, choose a starter monster, build a team of up to four, send it into encounters, and if you win you get the wild monster. Progress and history are saved. The backend is 5 microservices behind an HTTPS API gateway, started with `docker compose up`. The frontend is a separate container.

Everything in this README was run from the commands shown. Where something could not be run on the author's machine, it says so (section 9).

## 1. Group

Group name: Unnamed

| Name | Surname | Email |
|---|---|---|
| Klevi | Xhani | k.xhani1@studenti.unipi.it |
| Laiba | Tanveer | l.tanveer@studenti.unipi.it |
| Giacomo | Fagiuoli | g.fagiuoli@studenti.unipi.it |

## 2. Architecture

![architecture](docs/architecture.png)

- The gateway (nginx) is the only backend container reachable from outside, on https://localhost:8443.
- Everything talks HTTPS, also gateway -> service, service -> service and service -> database. We have our own CA, each service has its own certificate, and clients check it.
- Paths under `/internal/` are for service to service calls. The gateway answers 404 to them.
- Each service has its own Postgres database on its own private network (`internal: true`), so only its owner can reach it.
- Login: **Account** signs an RS256 JWT with a private key only it has. Every other service checks the token with the public key ([decision 002](docs/decisions/002-player-tokens.md)).
- The frontend is a separate Docker container, **not** in the compose network. It only calls the gateway.

| Service | Port (in docker) | Paths on the gateway | What it does | Owns (Postgres) |
|---|---|---|---|---|
| account | 5000 | `/auth/*`, `/me` | register, login (OAuth2 password grant, JWT), logout, profile | players, password hashes, logged-out tokens |
| ownership | 5001 | `/collection`, `/teams` | owned monsters, starters, teams, rewards | owned monsters, teams |
| monsters | 5002 | `/monsters` | catalogue, stats and images of all 27 monsters | monsters and images |
| encounter | 5003 | `/encounters`, `/runs` | start a run, play the battle on the server, reward | runs (team snapshot, outcome, seed) |
| historian | 5004 | `/history` | list and details of finished runs | history entries |

Why Historian is separate: [decision 002-historian](docs/decisions/002-historian.md). Security: [docs/security.md](docs/security.md).

**Game flow (all decided by the backend):** register -> login -> `POST /collection/starter` (choose one starter, once) -> `POST /teams` -> `POST /encounters/{id}/runs` -> `POST /runs/{id}/turns` (the player picks a move each turn) or `POST /runs/{id}/resolve` (auto-battle) -> the server plays the battle from a stored seed ([EncounterRules](docs/EncounterRules.md)), saves the result, then asks Ownership to add the reward and Historian to record the run. Both calls are retried until they work, so a crash or an outage does not lose a finished run.

## 3. What is implemented

All mandatory (red and yellow) user stories are implemented. The compact table with endpoints, services and tests is in [docs/backlog.md](docs/backlog.md) (the full backlog with acceptance criteria and dependencies is the sheet `docs/Project_Backlog_with_criteria.xlsx`).

Not implemented, on purpose:

- (every red, yellow and green story is done, see `docs/backlog.md`; only the points below are left out)
- US-29 criterion 3 (do not rebuild a screen if nothing changed): the frontend always reloads
- service to service calls are not authenticated (see section 9)

## 4. Prerequisites and versions

| Tool | Version used | Needed for |
|---|---|---|
| Docker Engine + Compose v2 | 29.x / 5.x (any recent v2 works) | running the backend and frontend |
| bash, openssl | bash 5, OpenSSL 3 | `certs/generate-certs.sh` (on Windows use Git Bash or WSL) |
| Python | 3.15.2 for the services (inside the images). 3.12+ on your machine for `tools/` and Locust | unit tests, dev tokens, Locust |
| Node.js | 22 | Bruno CLI through `npx` |
| Bruno | CLI 4.4.0 (the desktop app works too) | API tests |
| Locust | 2.43.0 (pinned in `tests/locust/requirements.txt`) | performance tests |

Python dependencies of every service are pinned to exact versions in `services/*/requirements.txt`.

## 5. Get Started: run the system (from a clean clone)

Install = the tools in section 4; build and run = the commands below; main tests = `bash tests/run-integration.sh` (full loop through the gateway), plus unit, component and Locust tests in section 8.

```bash
git clone https://github.com/Klevix9/Monster-Tamer.git
cd Monster-Tamer
bash certs/generate-certs.sh
docker compose up --build --detach --wait
```

`certs/generate-certs.sh` runs once. It creates `certs/out/` (not in git): our CA, one certificate per container, random database passwords and the JWT key pair. No other initial data is needed: the 27 monsters are loaded into monsters-db from `seed/` when the service starts, and the other databases create their tables at startup.

Check that it is healthy:

```bash
docker compose ps
curl --cacert certs/out/ca.crt https://localhost:8443/health      # {"status":"ok"}
```

Stop: `docker compose down` (data stays in named volumes). Stop and delete the data: `docker compose down -v`.

### Frontend (separate container)

```bash
docker build -t monster-tamer-frontend frontend
docker run --rm -p 5173:5173 monster-tamer-frontend
```

Open http://localhost:5173. The browser must trust the gateway certificate: either import `certs/out/ca.crt` as a trusted authority, or open https://localhost:8443/health once and accept the warning. (The gateway only accepts browser calls from the origin `http://localhost:5173`.)

## 6. Try it by hand

```bash
CA="--cacert certs/out/ca.crt"
curl $CA -H "Content-Type: application/json" -d '{"username":"ash","password":"Pikachu@12"}' https://localhost:8443/auth/register
TOKEN=$(curl $CA -s -d "grant_type=password&username=ash&password=Pikachu%4012" https://localhost:8443/auth/token | python3 -c 'import sys,json;print(json.load(sys.stdin)["access_token"])')
curl $CA -H "Authorization: Bearer $TOKEN" https://localhost:8443/collection      # [] until a starter is chosen
curl $CA -H "Authorization: Bearer $TOKEN" https://localhost:8443/encounters
curl $CA https://localhost:8443/internal/starters                                  # 404, blocked
```

The same requests are in the Bruno collection; the full API is in the OpenAPI files (section 7).

## 7. OpenAPI

All in `docs/`:

- [gateway.yaml](docs/gateway.yaml): the API clients see on https://localhost:8443. Every path is a `$ref` to the service spec that implements it, so they cannot drift apart. `/internal/*` is not in it because the gateway blocks it.
- [account.yaml](docs/account.yaml), [ownership.yaml](docs/ownership.yaml), [monsters.yaml](docs/monsters.yaml), [encounter.yaml](docs/encounter.yaml), [historian.yaml](docs/historian.yaml). They also describe the `/internal/*` endpoints.

All six validate with `openapi-spec-validator`. Error format everywhere: `{"error": "<code>", "message": "<sentence>"}`. Malformed input is always `400 invalid_request` (the bad value is never echoed back); a well formed id that does not exist is `404`.

## 8. Tests

### Unit tests (per service, no Docker)

```bash
cd services/account            # or ownership, monsters, encounter, historian
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt -r requirements-dev.txt
python -m pytest
```

### Lint (Ruff)

Settings are in [ruff.toml](ruff.toml) (pycodestyle, pyflakes, import order, bugbear, pyupgrade; lines up to 120). From the repo root:

```bash
pip install ruff==0.17.7
ruff check .          # list problems
ruff check . --fix    # fix the ones Ruff can fix by itself
```

### Bruno API tests ([tests/bruno](tests/bruno))

Open `tests/bruno` in the Bruno app, or use the CLI as below. Add `certs/out/ca.crt` as a custom CA in Bruno's settings (the CLI scripts pass `--cacert`). Every endpoint has valid (2xx) and invalid-input tests, and assertions check bodies, not only status codes.

**Component tests**: one service alone, with its own database (ownership also gets a fake monsters service, see `tests/component/monsters-stub`).

```bash
pip install PyJWT==2.15.0 cryptography==50.0.1     # only for tools/dev_token.py
bash tests/run-component.sh monsters
bash tests/run-component.sh ownership
bash tests/run-component.sh account
bash tests/run-component.sh historian
```

Each command starts `tests/component/compose.<service>.yaml`, runs its Bruno folders with the `<service>-component` environment, and always removes the containers afterwards. Ports: account 6000, ownership 6001, monsters 6002, historian 6004. Using the Bruno app instead: start the compose file yourself, pick the environment, and fill `playerId`, `otherPlayerId`, `token`, `otherToken`, `emptyToken` with `python tools/dev_token.py <uuid>` (account needs none).

**Integration tests**: the whole backend through the gateway, including persistence (collection, teams, history survive a new login) and cross-player access.

```bash
docker compose up --build --detach --wait
bash tests/run-integration.sh
```

The integration runner executes the `integration` and public `monsters` folders. Ownership component fixtures call internal reward routes and must stay component-only. The `integration` folder registers real players and plays the full loop: starter choice, team, encounter, resolve, reward in the collection, history, another player getting 403, internal paths blocked, logout. No tokens need to be prepared.

Exports: [docs/bruno/monster-tamer.bruno.json](docs/bruno/monster-tamer.bruno.json) (whole collection in Bruno's JSON format, made with `tools/export_bruno.js`). The folder `tests/bruno` is the source of truth.

### Performance tests (Locust, [tests/locust](tests/locust))

Two kinds of simulated players hit the gateway: `Browser` (reads the catalogue, encounters, profile) and `Tamer` (registers, builds a team, then repeats start -> resolve -> history, the write path through Encounter, Ownership and Historian).

```bash
python3 -m venv .venv-locust && source .venv-locust/bin/activate
pip install -r tests/locust/requirements.txt
locust -f tests/locust/locustfile.py --headless -u 20 -r 5 -t 60s --host https://localhost:8443 --csv tests/locust/results/run
```

(`locust -f tests/locust/locustfile.py --host https://localhost:8443` without `--headless` opens the web UI on http://localhost:8089.) Results are described in the report.

On Windows with Docker Desktop use `--host https://127.0.0.1:8443`: Python tries `localhost` as IPv6 (`::1`) first, which hangs about 21 s per new connection there before falling back to IPv4. The gateway certificate is valid for `127.0.0.1` too.

### Backend recovery verification

Current backend-only validation and scope are recorded in [docs/backend-validation.md](docs/backend-validation.md).
The recovery test creates a synthetic player, stops Ownership/Historian and restarts Encounter, then verifies one durable result, one reward and one history entry. Run it against a disposable project; stop any other stack using port 8443 first. Generate development certificates as in section 5 before starting new volumes. Do not regenerate credentials for existing database volumes.

```bash
docker compose -p mt-recovery-check up --build --detach --wait
python tests/verify_recovery.py --compose docker-compose.yml --project mt-recovery-check --ca certs/out/ca.crt
```

### Security analysis

```bash
cd services/account            # for each service
bandit -r app -ll              # static analysis of our code
pip-audit -r requirements.txt  # known vulnerabilities in the dependencies
cd ../..
docker build -t monster-tamers/account:local services/account
trivy image --severity CRITICAL,HIGH --ignore-unfixed monster-tamers/account:local   # image scan
docker scout quickview monster-tamers/account:local                                   # Docker Scout overview
```

(`monsters` needs `--build-context seed=seed` in its `docker build`.) Before release image scans, use `docker compose build --pull --no-cache` to refresh cached OS security layers. The gateway uses `nginx/nginx-unprivileged:1.31.9-trixie`; its shared upstream zones refresh Docker DNS every five seconds so dependency address changes recover automatically. The frontend image remains unchanged and is outside this backend validation scope.

### CI (GitHub Actions)

[.github/workflows/ci.yml](.github/workflows/ci.yml) (a copy is in [docs/ci/ci.yml](docs/ci/ci.yml); a CI job checks they are identical). On every pull request and push to main:

| Job | What it does | Fails the build when |
|---|---|---|
| lint | `ruff check .` | a Ruff rule fails |
| service (x5) | unit tests with the same Python as the image, Bandit, pip-audit, image build, Trivy | a test fails, a medium+ Bandit issue, a known vulnerability, a fixable CRITICAL/HIGH in the image |
| gateway, frontend | image build + Trivy | a fixable CRITICAL/HIGH |
| component (x4) | `tests/run-component.sh <service>` | a Bruno assertion fails |
| integration | starts the stack, curl checks through the gateway (exact values of a known monster, 400/404, blocked `/internal`), Bruno integration run, a short Locust run | any of them fails |
| docs-copy | `docs/ci/ci.yml` equals the workflow | they differ |

Results: the Actions tab of the repository.

## 9. Known limitations (honest list)

- **Service to service calls are not authenticated.** `/internal/*` is protected by the gateway (404 from outside) and by Docker networks, not by a token. A compromised container on the backend network could call them. Listed in the threat model.
- Encrypted data at rest: passwords are stored as salted scrypt hashes. We store no other personal data (no email). The Postgres volumes themselves are not encrypted (host disk encryption is out of scope).
- Logout deny-list is only checked by Account. After logout, the token still works at the other services until it expires (max 1 hour).
- One database connection per request, no pooling. Fine at our scale, visible in the Locust numbers.
- The collection limit (50) is checked, not locked: two wins at exactly the same time near the limit could exceed it by one.
- Verified from a clean checkout with `docker compose` on Windows (Docker Desktop 29, Git Bash): all containers healthy, integration and component Bruno suites pass, Locust (20 users, 60 s) 0 failures, and collection, teams and history survive `docker compose down` + `up`. CI runs the same on every push. The browser UI was not clicked through in that run.

## 10. Recover and reset

| Problem | Fix |
|---|---|
| `certs/out` missing or deleted | `bash certs/generate-certs.sh`, then `docker compose down -v` (the databases must be recreated with the new passwords) |
| `permission denied` on `generate-certs.sh` | run it with `bash certs/generate-certs.sh` |
| A service is `unhealthy` | `docker compose logs <service>`; most often the certs were regenerated without `down -v` |
| Browser says "Can't reach the server" | the gateway certificate is not trusted yet (section 5, frontend) |
| `429 too_many_attempts` on login | 5 wrong passwords lock a username for 15 minutes; use another username or `docker compose down -v` |
| Port 8443, 5173 or 600x already in use | stop the other program, or `docker compose down` |
| Start from empty data | `docker compose down -v` (deletes all databases) |
| Clean everything | `docker compose down -v --rmi local && docker image rm monster-tamer-frontend` |

Backup and restore of all databases (US-25): `bash tools/backup.sh` writes `backups/<time>/*.sql`; `bash tools/restore.sh backups/<time>` restores them.

## 11. Repository map

```
services/<name>/        one microservice: app/, tests/, Dockerfile, pinned requirements
gateway/                nginx config and image
frontend/               static UI, nginx, Dockerfile (own container)
seed/                   the 27 monsters and their images
certs/                  CA and certificate script (output in certs/out, not in git)
tests/bruno/            Bruno collection (component + integration)   tests/component/ compose files for component tests
tests/locust/           performance tests
tools/                  dev tokens, Bruno export, backup/restore, report build, nodocker/ (run without Docker)
AGENTS.md               rules for AI coding agents; docs/PROJECT_GUIDE.md = overview of everything built
docs/                   OpenAPI, game rules, decisions, security, backlog, report, copies of CI and Locust files
```
