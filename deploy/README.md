# Public deployment (Cloudflare Tunnel)

Runs the full stack on a server and makes it reachable at your own domain
through a Cloudflare Tunnel. No inbound port is opened on the server or router.

```
player --HTTPS--> Cloudflare (Access login) --tunnel--> cloudflared --> edge:8080 --HTTPS--> gateway:8443 --> services
```

- `edge` (this folder) serves the frontend and forwards `/api/*` to the gateway,
  so page and API share one origin. It adds the security headers and rate limits
  (`/api/auth/*`: 5 requests/min per IP, burst 5; rest of the API: 20 r/s).
- The gateway no longer publishes 8443. `edge` is published only on
  `127.0.0.1:8095` for local checks; nothing listens on the LAN.
- Databases stay on their internal networks, as in development.
- All containers run with `no-new-privileges`; app containers drop all capabilities.

## Setup

1. `bash certs/generate-certs.sh` (fresh DB passwords, JWT keys, internal certs).
2. In Cloudflare Zero Trust create a tunnel, copy its token into `deploy/.env`
   as `TUNNEL_TOKEN=...` and `chmod 600 deploy/.env` (ignored by git).
3. Add a public hostname route on the tunnel: service `http://edge:8080`.
4. Add an Access application (self-hosted) for the same hostname with an
   Allow policy for your own email, so strangers never reach the game.
5. Start:

```bash
docker compose -f docker-compose.yml -f deploy/docker-compose.prod.yml --profile tunnel up -d --build
```

Check locally: `curl http://127.0.0.1:8095/api/health` returns `{"status":"ok"}`.

## Update

```bash
git pull
docker compose -f docker-compose.yml -f deploy/docker-compose.prod.yml --profile tunnel up -d --build
```

The internal certificates are valid for 365 days. Before they expire, run
`bash certs/generate-certs.sh` again (it keeps the CA, the database passwords and
the JWT keys, and only renews the service certificates), then restart the stack.

## Remove

```bash
docker compose -f docker-compose.yml -f deploy/docker-compose.prod.yml --profile tunnel down -v --rmi local
```
