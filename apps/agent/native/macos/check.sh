#!/bin/bash
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
temp="$(mktemp -d)"
mkdir "$temp/worker"
cp "$here/../branding/waypoints.png" "$temp/"
trap 'rm -f "$temp/tests.profraw" "$temp/tests.profdata"; rm -f "$temp/worker/relaydesk-worker.mode" "$temp/worker/blocked" "$temp/.relaydesk-helper-failure"; rm "$temp/waypoints.png" "$temp/tests" "$temp/worker/relaydesk-worker"; rmdir "$temp/worker" "$temp"' EXIT
cat > "$temp/worker/relaydesk-worker" <<'FIXTURE'
#!/bin/bash
set -eu
[[ $# == 1 || ( "$1" == start && "$3" == fixture && ( "$2" == managed || "$2" == desktop ) ) ]]
if [[ -f "$0.mode" ]]; then
  case "$(cat "$0.mode")" in
    no-apps) echo '{"status":"Ready","apps":[]}'; exit 0 ;;
    pending)
      if [[ "$1" == apps ]]; then
        rm "$0.mode"
        for ((i=0; i<200; i++)); do
          if [[ -f "$0.mode" && "$(cat "$0.mode")" == release ]]; then
            echo '{"status":"Ready","apps":[{"name":"Stale","path":"/stale","allowed":true}]}'
            exit 0
          fi
          sleep .05
        done
        exit 1
      fi
      ;;
    invalid) echo 'invalid'; exit 0 ;;
    overflow) head -c 100000 /dev/zero; exit 0 ;;
    empty) exit 0 ;;
    cleanup)
      [[ "$1" == start ]]
      echo '{"status":"Checking window for cleanup"}'
      if read -r line; then exit 1; fi
      echo '{"status":"Stopped"}'
      exit 0 ;;
    saved)
      if [[ "$1" == load ]]; then
        echo '{"status":"Ready","revision":"fixture","profile":{"url":"https://example.test","mode":"managed"}}'
        exit 0
      fi
      ;;
    minimal) echo '{"status":"Ready","profile":{"url":"https://example.test","mode":"managed"}}'; exit 0 ;;
    denied) echo '{"status":"Access denied"}'; exit 1 ;;
    forget) echo '{"status":"Removed"}'; exit 0 ;;
  esac
fi
case "$1" in
  load)
    echo '{"status":"Connect this computer","profile":null}'
    ;;
  apps)
    read -r line
    [[ "$line" == *'"revision":"fixture"'* ]]
    if [[ "$line" == *'"allow":false'* ]]; then
      echo '{"status":"App access saved","allowed":[]}'
      exit 0
    fi
    echo '{"status":"Local app access","apps":[{"name":"Preview","path":"/System/Applications/Preview.app","allowed":true}]}'
    ;;
  checks)
    echo '{"status":"Check desktop permissions","checks":{"Screen Recording":false}}'
    ;;
  verify)
    read -r line
    if [[ "$line" == *'"token":"mismatch"'* ]]; then
      echo '{"status":"Incompatible agent version. Install the agent from this console."}'
      exit 1
    fi
    [[ "$line" == *'"token":"sample"'* ]]
    echo '{"status":"Verified","revision":"fixture","profile":{"url":"https://relaydesk.example.com","mode":"managed"}}'
    ;;
  start)
    [[ $# == 3 ]]
    echo '{"status":"Connected"}'
    echo '{"status":"Paused · Waiting for approval"}'
    if read -r line; then exit 1; fi
    echo '{"status":"Stopped"}'
    ;;
  forget)
    echo '{"status":"Permission refused"}'
    exit 1
    ;;
  *) exit 2 ;;
esac
FIXTURE
chmod +x "$temp/worker/relaydesk-worker"
if [[ "${RELAYDESK_COVERAGE:-}" == 1 ]]; then
  export LLVM_PROFILE_FILE="$temp/tests.profraw"
  flags="-profile-generate -profile-coverage-mapping"
else
  flags=""
fi
xcrun swiftc $flags -D RELAYDESK_CHECKS -target "$(uname -m)-apple-macosx13.0" "$here"/{App,Desktop,Model,Worker,Settings,tests/Checks}.swift -o "$temp/tests"
"$temp/tests" "$@"

if [[ -n "$flags" ]]; then
  xcrun llvm-profdata merge -sparse "$LLVM_PROFILE_FILE" -o "$temp/tests.profdata"
  xcrun llvm-cov report "$temp/tests" -instr-profile="$temp/tests.profdata" -ignore-filename-regex=Checks.swift
  xcrun llvm-cov show "$temp/tests" -instr-profile="$temp/tests.profdata" -ignore-filename-regex=Checks.swift |
    awk '/[.]swift:$/ {file=$0} /[|] *0[|]/ {print "Uncovered Swift line", file, $0}'
fi
