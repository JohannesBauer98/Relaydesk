#!/bin/bash
# Combine the offline Python suites with the disposable Compose lifecycle.
set -euo pipefail
cd "$(dirname "$0")/../.."
root=$(mktemp -d)
work="$root/work"
trap 'python3 -c "import shutil, sys; shutil.rmtree(sys.argv[1])" "$root"' EXIT
mkdir -p "$work/data"
chmod 755 "$work"
# The app and migration job use UID 10001. The parent stays private.
chmod 777 "$work/data"
image=${CHECK_IMAGE:-relaydesk-check}
docker run --rm --user "$(id -u):$(id -g)" -v "$work:/cov" "$image" \
  python -m pip install --no-cache-dir --target /cov coverage==7.18.0 Pillow==13.0.0

cat > "$work/coverage.ini" <<'EOF'
[run]
branch = true
parallel = true
sigterm = true
source = /app/server,/app/relaydesk_diagnostics
[paths]
diagnostics =
    /src/packages/relaydesk_diagnostics
    /app/relaydesk_diagnostics
EOF
cat > "$work/sitecustomize.py" <<'EOF'
import os
if os.getenv("COVERAGE_PROCESS_START"):
    import coverage
    coverage.process_startup()
EOF
cat > "$work/instrument.yaml" <<'EOF'
services:
  app: &instrument
    volumes:
      - ${RELAYDESK_COVERAGE}:/cov:ro
      - ${RELAYDESK_COVERAGE}/data:/measure
    environment:
      PYTHONPATH: /cov
      COVERAGE_FILE: /measure/integration
      COVERAGE_PROCESS_START: /cov/coverage.ini
  migrate: *instrument
EOF
RELAYDESK_COVERAGE="$work" COMPOSE_FILE="$PWD/compose.yaml:$work/instrument.yaml" \
  sh scripts/checks/integration.sh

docker run --rm --network none -w /src -v "$PWD:/src:ro" -v "$work:/cov:ro" \
  -v "$work/data:/measure" -e HOME=/tmp -e COVERAGE_FILE=/measure/combined \
  -e PYTHONPATH=/cov:/src/apps/agent:/src/apps/host:/src/packages:/app "$image" sh -ec '
    python -m coverage run --branch --source=apps/agent/agent,apps/host/host,packages,/app/server,agent,host,scripts,scripts/build,scripts/checks,scripts/release,apps/agent/native/linux \
      --omit="*/linux/test_*.py" \
      -m unittest discover -s tests/unit -t .
    python -m coverage combine --rcfile=/cov/coverage.ini --append /measure/integration.*
    python -m coverage json -o /measure/coverage.json
    python -m coverage report -m --precision=2 --fail-under=100
  '
if [[ -n "${COVERAGE_JSON:-}" ]]; then
  cp "$work/data/coverage.json" "$COVERAGE_JSON"
fi
