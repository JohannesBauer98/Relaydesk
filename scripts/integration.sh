#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
project="relaydesk-test-$$"
export RELAYDESK_CONFIG="$(mktemp -d)"
export RELAYDESK_PORT=0 COOKIE_SECURE=false OPENAI_API_KEY="" OPENAI_MODEL=gpt-6.2-sol
compose() { docker compose --env-file /dev/null -p "$project" "$@"; }
cleanup() {
  compose down -v --remove-orphans --rmi local
  rm "$RELAYDESK_CONFIG/database.env" "$RELAYDESK_CONFIG/app.env" "$RELAYDESK_CONFIG/runtime.env"
  rmdir "$RELAYDESK_CONFIG"
}
python3 scripts/init.py
trap cleanup EXIT
compose up --build --wait -d
export TEST_URL="http://$(compose port app 8787)"
export TEST_PROJECT="$project"
python3 -m unittest -v tests.integration.EndToEnd
compose restart app
compose up --wait -d
export TEST_URL="http://$(compose port app 8787)"
python3 -m unittest -v tests.integration.Persistence
