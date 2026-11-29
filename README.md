# Monster-Tamer

Final project for the UNIPI ASE 26/27 course. Its a monster collecting game: you get some starter monsters, build a team, send it into encounters and if you win you get a new monster. The backend is 5 microservices behind an HTTPS API gateway, started with docker compose.

This is the state for the second optional submission (15 Nov). Short version: the infrastructure works, most of the game logic is still to do. Details below.

## 1. Group

Group name: Unnamed

| Name | Surname | Email |
|---|---|---|
| Klevi | Xhani | k.xhani1@studenti.unipi.it |
| Laiba | Tanveer | l.tanveer@studenti.unipi.it |
| Giacomo | Fagiuoli | g.fagiuoli@studenti.unipi.it |

## 2. Architecture

![architecture](docs/architecture.png)

Some notes on it:

- the gateway is the only thing you can reach from outside, on https://localhost:8443
- everything talks HTTPS, also gateway -> service. We have our own CA and each service has its own certificate, the gateway checks them
- anything under `/internal/` is for service to service calls, the gateway answers 404 if you try from outside
- each service has its own Postgres database and only that service can reach it (done for monsters and ownership so far)
- frontend will be a separate docker container outside compose, talking only to the gateway (not there yet either)

Who does what:

| Service | Port (inside docker) | Paths on the gateway | What its for |
|---|---|---|---|
| account | 5000 | `/auth`, `/me` | register, login, profile |
| ownership | 5001 | `/collection`, `/teams` | monsters you own and your teams |
| monsters | 5002 | `/monsters` | list of all monsters in the game + stats |
| encounter | 5003 | `/encounters`, `/runs` | start and resolve encounters |
| historian | 5004 | `/history` | past encounters |

## 3. OpenAPI

All in `docs/`:

- [gateway.yaml](docs/gateway.yaml): the API the clients see on https://localhost:8443. It has the gateway's own `/health`, and every other path is a `$ref` to the service spec that implements it, so the two can't drift apart. `/internal/*` paths are not in it because the gateway blocks them
- [account.yaml](docs/account.yaml)
- [ownership.yaml](docs/ownership.yaml)
- [monsters.yaml](docs/monsters.yaml)
- [encounter.yaml](docs/encounter.yaml)
- [historian.yaml](docs/historian.yaml)

The service specs also describe the `/internal/*` endpoints used for service to service calls.

Monsters and ownership can be tested right now, the others are the design we are implementing.

## 4. Implementation status

Works:

- `docker compose up` starts gateway + 5 services, all with healthchecks
- HTTPS everywhere with self signed certs (script in `certs/`)
- gateway routing to all 5 services, `/internal/*` blocked
- containers run as non root user
- monsters: the 15 monsters from `seed/` and their images are loaded into its own database when it starts
- the databases use an encrypted connection, the password is a docker secret, and the data stays after a restart
- ownership: a new player gets the 3 starter monsters the first time they open their collection, only once
- ownership teams: make, change and delete teams, pick the active one, and check a team against the rules
- ownership rewards: when encounter says a player won, the monster is added to their collection, only once per encounter
- monsters and ownership check the login token ([how](docs/decisions/002-player-tokens.md)), no token gives 401. Until account can log in, `tools/dev_token.py` makes a test token
- CI on github actions: unit tests, bandit, pip-audit, trivy on the images, and a smoke test that starts everything and calls the gateway

Designed but not implemented (the endpoints just answer 501 for now):

- account, encounter, historian
- game rules: [docs/game-rules.md](docs/game-rules.md)
- how an encounter is resolved: [docs/EncounterRules.md](docs/EncounterRules.md)
  
Missing:

- databases for account, encounter and historian
- register / login in account (token checking is ready in ownership)
- the frontend
- Bruno tests for account, encounter and historian, and Locust

Next thing we are doing is account (register + login) and then ownership, so that the loop register -> starters -> team -> encounter -> history works.

## 5. How to run

You need Docker with compose v2, plus bash and openssl for the cert script (on windows use git bash or WSL).

```bash
git clone https://github.com/Klevix9/Monster-Tamer.git
cd Monster-Tamer
bash certs/generate-certs.sh
docker compose up --build
```

The cert script only needs to run the first time. It makes `certs/out/` (not in git) with the certificates, the database passwords and the keys for the login tokens. If you ever delete `certs/out/`, also run `docker compose down -v`. Gateway is then on https://localhost:8443. Stop with ctrl+c or `docker compose down`.

Frontend: nothing to run yet.

## 6. How to test

With the backend running, from the repo folder. Most calls need a login token. Until account can log in, make a test one (turn on the ownership venv first, see unit tests below):

```bash
TOKEN=$(python tools/dev_token.py)
```

```bash
# gateway is alive -> {"status":"ok"}
curl --cacert certs/out/ca.crt https://localhost:8443/health

# no token -> 401
curl --cacert certs/out/ca.crt https://localhost:8443/monsters

# list of monsters
curl --cacert certs/out/ca.crt -H "Authorization: Bearer $TOKEN" https://localhost:8443/monsters

# only dark monsters
curl --cacert certs/out/ca.crt -H "Authorization: Bearer $TOKEN" "https://localhost:8443/monsters?element=dark"

# one monster with stats
curl --cacert certs/out/ca.crt -H "Authorization: Bearer $TOKEN" https://localhost:8443/monsters/mon-001

# its image
curl --cacert certs/out/ca.crt -H "Authorization: Bearer $TOKEN" https://localhost:8443/monsters/mon-001/image -o mon-001.png

# monster that doesnt exist -> 404
curl --cacert certs/out/ca.crt -H "Authorization: Bearer $TOKEN" https://localhost:8443/monsters/nope

# internal paths are blocked -> 404
curl --cacert certs/out/ca.crt https://localhost:8443/internal/monsters

# my collection without a token -> 401
curl --cacert certs/out/ca.crt https://localhost:8443/collection

# my collection -> a new player gets the 3 starters
curl --cacert certs/out/ca.crt -H "Authorization: Bearer $TOKEN" https://localhost:8443/collection

# make a team (put an owned_id from your collection)
curl --cacert certs/out/ca.crt -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{"name": "My team", "members": ["<owned_id>"]}' https://localhost:8443/teams

# the other services answer but are not implemented -> 501
curl --cacert certs/out/ca.crt -X POST https://localhost:8443/auth/register
curl --cacert certs/out/ca.crt https://localhost:8443/encounters
curl --cacert certs/out/ca.crt https://localhost:8443/history
```

The `--cacert` part is needed because the certificate is self signed.

On Windows (git bash):

- run the cert script with `MSYS_NO_PATHCONV=1 bash certs/generate-certs.sh`, otherwise git bash breaks the certificate names
- if curl says `the revocation status is unknown`, add `--ssl-no-revoke` to the curl command
- turn on the venv with `source .venv/Scripts/activate`

Unit tests, per service (example with monsters):

```bash
cd services/monsters
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt -r requirements-dev.txt
python -m pytest
```

The same checks run in CI on every pull request, see `.github/workflows/ci.yml`.

Bruno tests are in `tests/bruno` (open the folder in the Bruno app). Every endpoint has a valid and an invalid test. The exported collection is in `docs/bruno/`.

Before running them:

- in Bruno settings, add `certs/out/ca.crt` as a custom CA certificate
- in the environment, set `playerId` (any uuid), `token` (`python tools/dev_token.py <playerId>`) and `otherToken` (`python tools/dev_token.py`)

Component tests, one service alone (ownership talks to a fake monsters service):

```bash
docker compose -f tests/component/compose.monsters.yaml up --build -d --wait
docker compose -f tests/component/compose.ownership.yaml up --build -d --wait
```

- run the `monsters` and `monsters internal` folders with the `monsters-component` environment
- run the `ownership` and `ownership internal` folders with the `ownership-component` environment
- stop with `docker compose -f tests/component/compose.monsters.yaml down` (same for ownership)

Integration tests: start everything with `docker compose up`, then run the `monsters` and `ownership` folders with the `integration` environment. The internal folders can't go through the gateway, it blocks `/internal`.

## 7. Other stuff

Things we know are not great yet:

- some numbers in the game rules are still "tbd"
- service to service calls are not authenticated yet, they are only protected by the gateway blocking `/internal`

Questions we have, feedback on these would help a lot:

1. For OAuth2 is the password grant on `/auth/token` ok or do you expect a different flow?
2. "Sensitive data encrypted in the db": is that only the password hashes?
3. The gateway spec references the service specs with `$ref` instead of copying them. Is that ok, or do you want one self contained file?
