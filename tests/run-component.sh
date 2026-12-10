#!/usr/bin/env bash
# Component test of ONE service: starts it alone with its own database (and a fake monsters
# service for ownership), runs its Bruno folders, and always cleans up afterwards.
#
#   bash tests/run-component.sh monsters|ownership|account|historian
#
# Needs: docker compose, python3 with PyJWT and cryptography (for tools/dev_token.py),
# node/npx (Bruno CLI), and certs/out (bash certs/generate-certs.sh).
set -euo pipefail
cd "$(dirname "$0")/.."

service="${1:?usage: bash tests/run-component.sh monsters|ownership|account|historian}"
case "$service" in
  monsters)  folders=("monsters" "monsters internal") ;;
  ownership) folders=("ownership" "ownership internal") ;;
  account)   folders=("account") ;;
  historian) folders=("historian") ;;
  *) echo "unknown service: $service" >&2; exit 2 ;;
esac
# Absolute: the cleanup trap runs after the cd into tests/bruno below.
compose="$PWD/tests/component/compose.$service.yaml"
BRU="npx --yes @usebruno/cli@4.4.0"

docker compose -f "$compose" up --build --detach --wait --wait-timeout 180
trap 'docker compose -f "$compose" down --volumes' EXIT

# Test players for the services that check the login token (tokens made with the same key
# as the real ones, see tools/dev_token.py). Account makes its own tokens.
player="$(python3 -c 'import uuid; print(uuid.uuid4())')"
other="$(python3 -c 'import uuid; print(uuid.uuid4())')"
vars=(--env-var "playerId=$player" --env-var "otherPlayerId=$other"
      --env-var "token=$(python3 tools/dev_token.py "$player")"
      --env-var "otherToken=$(python3 tools/dev_token.py "$other")"
      --env-var "emptyToken=$(python3 tools/dev_token.py)")

cd tests/bruno
for folder in "${folders[@]}"; do
  $BRU run "$folder" --env "$service-component" --cacert ../../certs/out/ca.crt "${vars[@]}"
done
