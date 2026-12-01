#!/usr/bin/env bash
WORK="${WORK:-/tmp/mt-nodocker}"; PG_BIN="${PG_BIN:-/usr/lib/postgresql/16/bin}"
[ -f "$WORK/pids" ] && xargs -r kill < "$WORK/pids" 2>/dev/null
RUN=""; [ "$(id -u)" = 0 ] && RUN="runuser -u nobody --"
$RUN "$PG_BIN/pg_ctl" -D "$WORK/data" stop -m fast >/dev/null 2>&1 || true
echo stopped
