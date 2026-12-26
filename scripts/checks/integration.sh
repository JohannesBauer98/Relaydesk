#!/bin/sh
set -eu
cd "$(dirname "$0")/../.."
project="relaydesk-test-$$"
export RELAYDESK_CONFIG="$(mktemp -d)"
export RELAYDESK_INFERENCE_LIMIT=2
export RELAYDESK_PORT=0 COOKIE_SECURE=false OPENAI_API_KEY="offline-test-placeholder" OPENAI_MODEL=gpt-6.2-sol
export SSO_ISSUER="" SSO_CLIENT_ID="" SSO_CLIENT_SECRET="" SSO_ALLOW_ALL=false
compose() { docker compose --env-file /dev/null -p "$project" "$@"; }
cleanup() {
  compose down -v --remove-orphans --rmi local
  rm "$RELAYDESK_CONFIG/database.env" "$RELAYDESK_CONFIG/app.env" "$RELAYDESK_CONFIG/runtime.env"
  rmdir "$RELAYDESK_CONFIG"
}
python3 scripts/init.py
trap cleanup EXIT
compose up --build --wait -d
python3 scripts/release/sync.py --container "$(compose ps -q app)"
export TEST_URL="http://$(compose port app 8787)"
export TEST_PROJECT="$project"
compose logs --no-log-prefix migrate | grep '"code":"MIGRATED"' >/dev/null
python3 -m unittest -v tests.integration.lifecycle.EndToEnd
compose stop app
# Docker retains the structured application log while the API is stopped.
compose logs --no-log-prefix app | grep '"code":"START"' >/dev/null
(
  report_dir="$(mktemp -d)"
  trap 'python3 -c "import shutil, sys; shutil.rmtree(sys.argv[1])" "$report_dir"' EXIT
  compose cp app:/app/diagnostics/. "$report_dir/"
  grep '"code":"START"' "$report_dir"/app/*.jsonl >/dev/null
  grep '"code":"MIGRATED"' "$report_dir"/migrate/*.jsonl >/dev/null
)
compose start app
compose up --wait -d
export TEST_URL="http://$(compose port app 8787)"
python3 -m unittest -v tests.integration.lifecycle.Persistence
python3 -m unittest -v tests.integration.lifecycle.Timer
python3 -m unittest -v tests.integration.approvals
compose run --rm --no-deps -T -e TEST_PROJECT="$project" -v "$PWD/tests:/app/tests:ro" app python -m unittest -v tests.integration.connected
compose run --rm --no-deps -T -e TEST_PROJECT="$project" -v "$PWD/tests:/app/tests:ro" app python -m unittest -v tests.integration.identity
PYTHONPATH="$PWD/apps/host:$PWD/packages${PYTHONPATH:+:$PYTHONPATH}" python3 -m unittest -v tests.integration.power
if [ "${RELAYDESK_TEST_UI:-}" = 1 ]; then
  NODE_PATH="$PWD/.relaydesk/ui-tests/node_modules" node tests/e2e/power.cjs
  NODE_PATH="$PWD/.relaydesk/ui-tests/node_modules" node tests/e2e/approvalCompose.cjs
fi

# Restore only into the isolated, disposable database container.
compose exec -T app python -m server.operations metrics | grep '^relaydesk_'
(
  export COMPOSE_PROJECT_NAME="$project" COMPOSE_ENV_FILES=/dev/null
  export BACKUP_DIR="$(mktemp -d)"
  trap 'rm -rf "$BACKUP_DIR"' EXIT
  bash scripts/backup.sh
  set -- "$BACKUP_DIR"/*/database.dump
  test -s "$1"
  compose exec -T db createdb -U relaydesk recovery
  compose exec -T db pg_restore -U relaydesk --exit-on-error --no-owner --no-acl -d recovery < "$1"
  for table in runs audit users; do
    test "$(compose exec -T db psql -U relaydesk -d recovery -Atc "select count(*) from $table")" -gt 0
  done
  # Simulate a pre-versioning workflow only in the disposable restored database.
  compose exec -T db psql -v ON_ERROR_STOP=1 -U relaydesk -d recovery <<'SQL'
    WITH skill AS (
      INSERT INTO skills(name,kind,instructions) VALUES ('Upgrade fixture','computer','Read the sample') RETURNING id
    ), flow AS (
      INSERT INTO workflows(name,skill_id,require_approval,timeout)
      SELECT 'Upgrade fixture',id,false,120 FROM skill RETURNING id
    )
    INSERT INTO runs(workflow_id,actor,source,input,status)
    SELECT id,'upgrade','manual','example','succeeded' FROM flow;
SQL
  for pass in 1 2; do
    compose exec -T db psql -v ON_ERROR_STOP=1 -U relaydesk -d recovery < apps/server/server/migrations/013_workflow_versions.sql
  done
  test "$(compose exec -T db psql -U relaydesk -d recovery -Atc "
    SELECT count(*) FROM workflow_versions v JOIN runs r USING(workflow_id)
    WHERE r.actor='upgrade' AND r.workflow_version IS NULL AND v.version=1
    AND v.definition#>>'{plan,steps,0,instructions}'='Read the sample'")" = 1
  compose exec -T db psql -v ON_ERROR_STOP=1 -U relaydesk -d recovery < tests/integration/audit_scope.sql
  compose exec -T db dropdb -U relaydesk recovery
)
