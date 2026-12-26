#!/bin/bash
# Build locally. Only --release sends the signed application to Apple.
set -euo pipefail
cd "$(dirname "$0")/../../../.."
mode=${1:-}
case "$mode" in
    --check|--test|--release) ;;
    *) echo "Usage: $0 --check | --test | --release" >&2; exit 2 ;;
esac
[[ $# == 1 && "$(uname -s)" == Darwin ]] || exit 2
python=${RELAYDESK_PYTHON:-.venv-macos-release/bin/python}
profile=${NOTARY_PROFILE:-Relaydesk-Notary}
unset CODESIGN_IDENTITY
"$python" -c 'import sys; sys.exit("Use Python 3.12") if sys.version_info[:2] != (3, 12) else None'
"$python" -m pip check
"$python" -c 'import PyInstaller, Quartz, ApplicationServices, keyring, PIL'
xcrun --find swiftc >/dev/null
if [[ "$mode" != --test ]]; then
    xcrun --find notarytool >/dev/null
    xcrun --find stapler >/dev/null
    identities=$(security find-identity -v -p codesigning |
        awk '/"Developer ID Application: / {print $2}')
    if [[ -z "$identities" || "$identities" == *$'\n'* ]]; then
        echo "Expected one valid Developer ID Application identity in Keychain." >&2
        exit 1
    fi
    export CODESIGN_IDENTITY="$identities"
    xcrun notarytool history --keychain-profile "$profile" --output-format json >/dev/null
    echo "Developer ID identity and notary profile available."
    [[ "$mode" != --check ]] || exit 0
fi

version=$(cat VERSION)
[[ "$version" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] || exit 1
out="dist/releases/$version/$(uname -m)"
if [[ "$mode" == --release && -e "$out/macos.zip" ]]; then
    echo "Release already exists at $out/macos.zip" >&2
    exit 1
fi
mkdir -p dist
work=$(mktemp -d "$PWD/dist/macos.XXXXXXXX")
trap 'rm -rf "$work"' EXIT
trap 'exit 130' INT TERM HUP
stage="$work/package"
app="$stage/Relaydesk Agent.app"
export RELAYDESK_BUILD_DIR="$work"
"$python" scripts/build/build_worker.py
bash apps/agent/native/macos/build.sh "$work/relaydesk-worker" "$stage"
verify() {
    codesign --verify --deep --strict --verbose "$1"
    codesign --verify --strict --verbose "$1/Contents/Resources/worker/relaydesk-worker"
}
verify "$app"

if [[ "$mode" == --release ]]; then
    ditto -c -k --keepParent "$app" "$work/submit.zip"
    xcrun notarytool submit "$work/submit.zip" --keychain-profile "$profile" \
        --wait --output-format json | tee "$work/status.json"
    [[ "$(plutil -extract status raw "$work/status.json")" == Accepted ]] || {
        echo "Not accepted. Use notarytool log with the submission ID above." >&2
        exit 1
    }
    xcrun stapler staple "$app"
fi
printf '{"version":"%s","target":"macos"}\n' "$version" > "$stage/relaydesk.json"
ditto -c -k --sequesterRsrc "$stage" "$work/macos.zip"
ditto -x -k "$work/macos.zip" "$work/check"
cmp "$stage/relaydesk.json" "$work/check/relaydesk.json"
app="$work/check/Relaydesk Agent.app"
verify "$app"
if [[ "$mode" == --test ]]; then
    echo "Ad hoc archive verified. No release created."
    exit 0
fi
xcrun stapler validate "$app"
spctl --assess --type execute --verbose "$app"
mkdir -p "$out"
ln "$work/macos.zip" "$out/macos.zip"
shasum -a 256 "$out/macos.zip"
