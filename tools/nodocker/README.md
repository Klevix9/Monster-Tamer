# Running the backend without Docker (for sandboxes where Docker is not available)

This is a **development aid**, not the supported way to run the project (that is `docker compose up`, see the
root README). It starts the five services as plain processes with real TLS, against one local Postgres that has
TLS on, plus a tiny Python stand-in for the nginx gateway. It does NOT test compose, nginx, the Dockerfiles or CI.

Needs: Postgres server binaries (for example `/usr/lib/postgresql/16/bin`), Python 3.12+, `openssl`, and a
virtualenv with the dependencies of all services (`pip install -r services/*/requirements.txt`).

```bash
bash certs/generate-certs.sh
bash tools/nodocker/start.sh        # postgres on :55433, services on :5000-5004, gateway stand-in on :8443
bash tests/run-integration.sh       # or: npx @usebruno/cli run integration --env integration --cacert certs/out/ca.crt
bash tools/nodocker/stop.sh
```

Differences from the real stack: the gateway stand-in is single process and opens a new TLS connection per request
(performance numbers are not representative); all five databases live in one Postgres instance; hostnames are
`localhost`. Environment variables: `PG_BIN` (default `/usr/lib/postgresql/16/bin`), `VENV` (default `.venv`).
