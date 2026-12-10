#!/usr/bin/env bash
# Integration tests: the whole backend, through the HTTPS gateway.
#
#   docker compose up --build -d --wait        (start the backend first)
#   bash tests/run-integration.sh
#
# The `integration` folder plays the whole game with real logins. The `monsters` and `ownership`
# folders are run too, with test tokens. Needs node/npx and python3 with PyJWT + cryptography.
set -euo pipefail
cd "$(dirname "$0")/.."

BRU="npx --yes @usebruno/cli@4.4.0"
player="$(python3 -c 'import uuid; print(uuid.uuid4())')"
vars=(--env-var "playerId=$player"
      --env-var "token=$(python3 tools/dev_token.py "$player")"
      --env-var "otherToken=$(python3 tools/dev_token.py)")

cd tests/bruno
$BRU run integration --env integration --cacert ../../certs/out/ca.crt
for folder in monsters ownership; do
  $BRU run "$folder" --env integration --cacert ../../certs/out/ca.crt "${vars[@]}"
done
