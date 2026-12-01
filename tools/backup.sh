#!/usr/bin/env bash
# Backs up the five databases (US-25: restore the collection, history and progress after a loss).
#   bash tools/backup.sh [folder]        default folder: backups/<date and time>
# Needs the backend running (docker compose up). Restore with tools/restore.sh.
set -euo pipefail
cd "$(dirname "$0")/.."
out="${1:-backups/$(date +%Y%m%d-%H%M%S)}"
mkdir -p "$out"
for db in account ownership monsters encounter historian; do
  # pg_dump runs inside the database container, over its local socket
  docker compose exec -T "$db-db" pg_dump -U "$db" -d "$db" --clean --if-exists > "$out/$db.sql"
  echo "saved $out/$db.sql"
done
