# Desktop agent downloads

In **Computers → Add computer**, choose Windows, macOS, Linux (X11) or CLI. **This device** identifies the browser's desktop OS when available. Choose the actual target OS separately when registering another computer. CLI works across platforms. Downloading does not register a computer or include a token.

The Docker build creates **Source · ZIP** downloads from the same checkout. Extract the whole archive and follow its README. Desktop source packages require a local build using the [native build instructions](../../apps/agent/native/README.md). The [CLI](../../apps/agent/README.md) runs from the extracted directory with Python.

After installation, follow the [first workflow guide](../features/workflows.md)
to register a computer and grant access to specific apps. The following
options are for administrators who distribute prebuilt packages.

## Automatic Apple Silicon downloads on the release Mac

After the first successful [local macOS release](../../apps/agent/native/README.md#local-developer-id-releases),
enable the optional Compose file on the same Mac. Add
`COMPOSE_FILE=compose.yaml:compose.macos.yaml` to the local `.env` (preserve any
existing overrides). With the server already on the matching schema, drain
active work and run `docker compose up -d --build --no-deps --wait app` once.
This recreates the app and mounts only `dist/releases` read-only. Keep write
access to this directory restricted to trusted release operators. Keep the
directory itself in place while the service is running.

Each successful `apps/agent/native/macos/release.sh --release` makes
`dist/releases/<server-version>/arm64/macos.zip` available when the server
runs that version. Refresh the console and open **Settings → System overview
→ Downloads** as an administrator. The macOS desktop ZIP is for Apple Silicon
only. No restart is needed for new packages. The release script checks Apple
signatures and notarization before placing the ZIP. The server checks metadata
and any configured Ed25519 signature, so add `macos.zip.sig` beside the ZIP if
that policy is enabled. Never copy unverified builds into this directory.

The mount takes precedence over a flat macOS package. A missing or rejected
package leaves the source download available. Retain older version folders for
rollback. To disable the mount, remove the override from `.env` and recreate
the app. Other platforms continue to use flat packages.

## Operator-provided packages

To offer prebuilt ZIPs, mount a trusted directory read-only on the app service, for example `./packages:/app/packages:ro` under `services.app.volumes` in a Compose override. Supply any of `windows.zip`, `macos.zip`, `linux.zip` and `cli.zip`. Each prebuilt ZIP must contain a root `relaydesk.json` with the exact version and target, for example `{"version":"0.2.6","target":"windows"}` for a Windows build of v0.2.6. The console falls back to source for missing or incompatible metadata. To verify the publisher as well, configure [package signatures](controls.md#distribution). Only distribute verified builds for your deployment's architectures and server revision. Include setup instructions and follow the platform signing requirements. Keep credentials and profiles out of the archives. Reopen the dialog after adding or removing files to refresh the labels. Removing a ZIP restores its source option.
