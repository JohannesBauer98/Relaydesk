#!/bin/bash
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
temp="$(mktemp -d)"
mkdir "$temp/worker"
cp "$here/../branding/waypoints.png" "$temp/"
trap 'rm "$temp/waypoints.png" "$temp/tests" "$temp/worker/relaydesk-worker"; rmdir "$temp/worker" "$temp"' EXIT
cat > "$temp/worker/relaydesk-worker" <<'FIXTURE'
#!/bin/bash
set -eu
[[ $# == 1 || ( "$1" == start && "$3" == fixture && ( "$2" == managed || "$2" == desktop ) ) ]]
case "$1" in
  load)
    echo '{"status":"Connect this computer","profile":null}'
    ;;
  checks)
    echo '{"status":"Check desktop permissions","checks":{"Screen Recording":false}}'
    ;;
  verify)
    read -r line
    [[ "$line" == *'"token":"sample"'* ]]
    echo '{"status":"Verified","revision":"fixture","profile":{"url":"https://relaydesk.example.com","mode":"managed"}}'
    ;;
  start)
    [[ $# == 3 ]]
    echo '{"status":"Connected"}'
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
xcrun swiftc -target "$(uname -m)-apple-macosx13.0" "$here"/{Desktop,Model,Worker,Settings,tests/Checks}.swift -o "$temp/tests"
"$temp/tests" "$@"
