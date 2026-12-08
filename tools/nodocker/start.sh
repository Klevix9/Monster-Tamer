#!/usr/bin/env bash
# Starts postgres (TLS), the five services and the gateway stand-in. See tools/nodocker/README.md.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
C="$ROOT/certs/out"; PG_BIN="${PG_BIN:-/usr/lib/postgresql/16/bin}"; VENV="${VENV:-$ROOT/.venv}"
WORK="${WORK:-/tmp/mt-nodocker}"; PGPORT=55433
[ -f "$C/ca.crt" ] || { echo "run: bash certs/generate-certs.sh" >&2; exit 1; }
mkdir -p "$WORK/logs"; chmod 777 "$WORK"
RUN=""; [ "$(id -u)" = 0 ] && RUN="runuser -u nobody --"   # postgres refuses to run as root

if [ ! -d "$WORK/data" ]; then
  cp "$C/account-db.crt" "$WORK/server.crt"; cp "$C/account-db.key" "$WORK/server.key"
  [ -n "$RUN" ] && chown nobody "$WORK/server.crt" "$WORK/server.key"; chmod 600 "$WORK/server.key"
  $RUN "$PG_BIN/initdb" -D "$WORK/data" -A trust -U postgres >/dev/null
  printf 'local all all trust\nhostssl all all all scram-sha-256\n' > "$WORK/data/pg_hba.conf"
fi
$RUN "$PG_BIN/pg_ctl" -D "$WORK/data" -l "$WORK/pg.log" -o "-p $PGPORT -k $WORK -c ssl=on -c ssl_cert_file=$WORK/server.crt -c ssl_key_file=$WORK/server.key -c listen_addresses=127.0.0.1 -c password_encryption=scram-sha-256" start >/dev/null
sleep 2
for n in monsters ownership account encounter historian; do
  pw=$(cat "$C/${n}_db_password")
  "$PG_BIN/psql" -h "$WORK" -p $PGPORT -U postgres -qtc "SELECT 1 FROM pg_roles WHERE rolname='$n'" | grep -q 1 \
    || { "$PG_BIN/psql" -h "$WORK" -p $PGPORT -U postgres -qc "CREATE ROLE $n LOGIN PASSWORD '$pw'" -c "CREATE DATABASE $n OWNER $n"; }
done

declare -A PORT=( [account]=5000 [ownership]=5001 [monsters]=5002 [encounter]=5003 [historian]=5004 )
: > "$WORK/pids"
for n in monsters ownership account encounter historian; do
  ( cd "$ROOT/services/$n" && env DB_HOST=localhost DB_PORT=$PGPORT DB_NAME=$n DB_USER=$n DB_PASSWORD_FILE="$C/${n}_db_password" \
      CA_FILE="$C/ca.crt" JWT_PUBLIC_KEY_FILE="$C/jwt_public.pem" JWT_PRIVATE_KEY_FILE="$C/jwt_private.pem" SEED_DIR="$ROOT/seed" \
      MONSTERS_URL=https://localhost:5002 OWNERSHIP_URL=https://localhost:5001 HISTORIAN_URL=https://localhost:5004 ACCOUNT_URL=https://localhost:5000 \
      nohup "$VENV/bin/uvicorn" app.main:app --host 127.0.0.1 --port "${PORT[$n]}" --ssl-keyfile "$C/$n.key" --ssl-certfile "$C/$n.crt" \
      > "$WORK/logs/$n.log" 2>&1 & echo $! >> "$WORK/pids" )
done
( nohup "$VENV/bin/python" "$ROOT/tools/nodocker/gateway_standin.py" > "$WORK/logs/gateway.log" 2>&1 & echo $! >> "$WORK/pids" )
for i in $(seq 1 30); do
  ok=1; for p in 5000 5001 5002 5003 5004 8443; do
    curl -sf --cacert "$C/ca.crt" "https://localhost:$p/health" >/dev/null || ok=0; done
  [ $ok = 1 ] && { echo "stack is up: https://localhost:8443"; exit 0; }; sleep 1
done
echo "not healthy, see $WORK/logs" >&2; exit 1
