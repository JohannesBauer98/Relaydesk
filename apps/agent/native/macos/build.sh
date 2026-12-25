#!/bin/bash
set -euo pipefail
worker=${1:?Supply the PyInstaller worker directory}
app="${2:?Supply the output directory}/Relaydesk Agent.app"
[[ -x "$worker/relaydesk-worker" ]] || { echo "Worker executable missing" >&2; exit 1; }
[[ ! -e "$app" ]] || { echo "Use a clean output directory" >&2; exit 1; }
here="$(cd "$(dirname "$0")" && pwd)"
mkdir -p "$app/Contents/MacOS" "$app/Contents/Resources"
cp "$here"/../branding/{Agent.icns,waypoints.png} "$here/../../../console/vendor/LUCIDE-LICENSE.txt" "$app/Contents/Resources/"
ditto "$worker" "$app/Contents/Resources/worker"
cp "$here/Info.plist" "$app/Contents/"
plutil -insert CFBundleShortVersionString -string "$(cat "$here/../../../../VERSION")" "$app/Contents/Info.plist"
xcrun swiftc -O -target "$(uname -m)-apple-macosx13.0" "$here"/*.swift -o "$app/Contents/MacOS/Relaydesk"
# Local testing only. Distribution requires Developer ID signatures and notarization.
if [[ -n "${CODESIGN_IDENTITY:-}" ]]; then
    codesign --force --options runtime --timestamp --sign "$CODESIGN_IDENTITY" "$app"
else
    codesign --force --sign - "$app"
fi
codesign --verify --strict --verbose "$app"
