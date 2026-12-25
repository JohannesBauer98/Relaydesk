#!/bin/bash
# Export the index only. Never mount a developer's .env, Git credentials or profiles.
set -euo pipefail
snapshot=$(mktemp -d)
trap 'python3 -c "import shutil, sys; shutil.rmtree(sys.argv[1])" "$snapshot"' EXIT
git checkout-index --all --prefix="$snapshot/"
docker run --rm --network none -v "$snapshot:/source:ro" \
  ghcr.io/gitleaks/gitleaks@sha256:c00b6bd0aeb3071cbcb79009cb16a60dd9e0a7c60e2be9ab65d25e6bc8abbb7f \
  dir /source --redact --no-banner

# The current Pillow advisory affects ImageMath only. Reassess before using it.
if grep -rE --include='*.py' 'ImageMath|_imagingmath' "$snapshot/apps" "$snapshot/packages"; then
  echo 'Remove the Pillow advisory exception and review ImageMath use.' >&2
  exit 1
fi
docker run --rm -v "$snapshot:/source:ro" -w /source python:3.12-slim sh -ec '
  python -m pip install -q pip-audit==2.10.1
  pip-audit --progress-spinner off --ignore-vuln CVE-2026-137940 \
    -r apps/server/requirements.txt -r requirements-dev.txt -r apps/agent/requirements/gui.txt
'
