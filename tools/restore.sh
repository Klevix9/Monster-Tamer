#!/usr/bin/env bash
# Restores the databases from a folder made by tools/backup.sh.
#   bash tools/restore.sh backups/20261210-120000
# Stops the services that use the databases while restoring, then starts them again.
set -euo pipefail
cd "$(dirname "$0")/.."
dir="${1:?usage: bash tools/restore.sh <backup folder>}"
docker compose stop gateway account ownership monsters encounter historian
for db in account ownership monsters encounter historian; do
  docker compose exec -T "$db-db" psql -U "$db" -d "$db" -v ON_ERROR_STOP=1 -q < "$dir/$db.sql"
  echo "restored $db"
done
docker compose up -d --wait
