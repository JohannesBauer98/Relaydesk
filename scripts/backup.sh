#!/bin/bash
# Schedule from the deployment root. Supply protected, encrypted off-host storage.
set -euo pipefail
umask 077
root=${BACKUP_DIR:?Set BACKUP_DIR to a protected external directory}
[[ "$root" = /* && -d "$root" ]] || exit 2
stamp=$(date -u +%Y%m%dT%H%M%SZ)
partial=$(mktemp -d "$root/.partial-XXXXXXXX")
trap 'rm -f "$partial/database.dump" "$partial/audit.jsonl" "$partial/VERSION"; rmdir "$partial"' EXIT
docker compose exec -T db pg_dump -U relaydesk -Fc relaydesk > "$partial/database.dump"
docker compose exec -T db pg_restore -l < "$partial/database.dump" > /dev/null
docker compose exec -T app python -m server.operations export > "$partial/audit.jsonl"
test -s "$partial/audit.jsonl"
cp VERSION "$partial/"
mv "$partial" "$root/$stamp-${partial##*-}"
trap - EXIT
