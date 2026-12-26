# Relaydesk desktop agents

These test builds support the same two startup modes as `python -m agent --managed-apps` and `python -m agent --desktop`. Use a separate, standard user in a disposable, unlocked session. Install the entire application in a trusted directory. Never run two workers with the same registration.

See the [CLI and desktop parity matrix](../README.md#interface-parity) for equivalent commands, credential handling and platform differences.

## Connect a computer

1. Deploy the server from this branch first. Stop the CLI worker and check the queue. Register the actual OS in **Computers**.
2. Open Relaydesk Agent, enter the HTTPS console origin and paste the computer token. HTTP is allowed only on loopback. Choose **Selected apps** or **Full desktop access** under **App access → Desktop mode**. **Verify and save** checks the token, platform and version without taking work. A version mismatch leaves the previous profile and app permissions intact. An older server may only verify credentials and platform. A blank token reuses the saved token only for the same address.
3. Review desktop permissions. On macOS, select **Open Settings** beside each permission. Accessibility and mouse and keyboard control share the Accessibility pane (on macOS 27.3, the system and app protection bypass pane). Screen Recording opens the screen and system audio recording pane. Add Relaydesk Agent if missing, then quit and reopen it after changes. Unlock the session locally. On Windows and Linux, **How to** explains each requirement because these checks have no per-app permission switch. Stop the agent to **Recheck**. Windows requires the standard interactive desktop and unelevated apps. Linux requires a local X11 session, logind, xdotool, XTEST, Composite and an EWMH window manager. Wayland is unsupported.
4. **Start agent** can immediately accept queued work. For **Selected apps** (default), first open **App access**, search for supported apps and enable the required ones. Search filters **Allowed apps** and **Other apps**. Linux also searches [unavailable apps](../README.md#linux-application-paths) and shows why they cannot be enabled. At 64 grants, revoke an app to enable another. All supported apps remain searchable. Each group is alphabetical. Empty groups disappear, and apps move between groups after a successful change. Only allowed paths are reported. All new workflows use the local selection. **Full desktop access** allows direct control of the entire desktop without an app inventory. Review the [upgrade notes](../README.md#automatic-discovery) before starting. Saving a mode change clears local approvals. Revoking a required app during work stops the job at the next lease check. Desktop jobs send screenshots to the console and OpenAI. Keep other windows and notifications free of private data.
5. Check **Computers** for the agent version and status. If the helper reports an incompatible version, replace the whole application with a matching build from this console. Keep the existing registration.
6. Enable login startup only after a supervised test. On macOS and Linux this also resumes polling when the application is reopened. On Windows the registered sign-in command enables automatic polling. A locked session cannot perform desktop work.
7. **Stop agent** requests a cooperative stop. In-flight requests can take time to finish. Inspect partial changes. Closing the window keeps a running agent active on all three platforms. On Linux, closing an idle window exits the app.

### Background activity

Choose which icons to show independently of login startup. Changes take effect immediately and persist for the current OS user, even after **Forget**. Both icons can be hidden. Closing the window or hiding icons does not pause polling or change desktop permissions. Use **Stop agent** before leaving an unattended session if you want to stop work.

| Platform | Default icons | Reopen with both icons hidden | Quit |
| --- | --- | --- | --- |
| macOS | Dock and menu bar | Open Relaydesk Agent from Applications or Spotlight | Press Command-Q in the window or enable the menu bar icon and choose Quit Relaydesk |
| Windows | Taskbar and notification area | Launch Relaydesk.exe in the same session | Choose Quit in the window |
| Linux X11 | Taskbar only | Run the same relaydesk-agent launcher in the same D-Bus session | Choose Quit in the window |

Linux taskbar visibility depends on the window manager. The optional tray icon requires an XEmbed tray host. Relaunching the app while it is running brings back the existing window without starting a second worker. The CLI has no window or icons. Use a supervisor for background operation with `python -m agent profile start` and the existing stop file for cooperative shutdown.

To switch modes, wait for work to finish, stop the worker, select the new mode, choose **Verify and save**, then **Start agent**. The saved mode also applies at login. When returning to managed mode, approve apps again. If another client changed the profile, reopen the app before starting. Profiles saved before mode selection load as managed. Before downgrading the helper, forget the new profile and re-pair with the earlier build.

Disable startup before moving or uninstalling. Use **Forget** to delete local credentials and disable or rotate the registration in the console to revoke access. To roll back, quit the app and restart the previous CLI worker with a valid token. Coordinate upgrades and rollback with the [server migration](../../../docs/contract.md#managed-workers).

## Build from a clean checkout

Build on each target OS and architecture. Use a fresh Python 3.12 environment. On Linux, install `binutils` for PyInstaller's `objdump` check before building. The helper is an onedir PyInstaller bundle. Keep its private libraries beside the executable.

```sh
python3.12 -m venv .venv-agent
.venv-agent/bin/python -m pip install -r apps/agent/requirements/gui.txt
.venv-agent/bin/python scripts/build/build_worker.py
```

### macOS 13 or later

Install the Xcode command line tools. The following commands build an ad hoc signed test app for the current architecture and run SwiftUI model and helper tests.

```sh
apps/agent/native/macos/check.sh
apps/agent/native/macos/build.sh dist/relaydesk-worker dist
codesign --verify --deep --strict --verbose "dist/Relaydesk Agent.app"
```

#### Local Developer ID releases

Use a Mac with full Xcode and an active Apple Developer Program membership.
If you do not have a usable certificate and private key, the Account Holder
can request one in Xcode → Settings → Apple Accounts → your team → Manage
Certificates → + → Developer ID Application. If Xcode reports a role error,
verify the team and Account Holder role in App Store Connect. Create a
[signing request](https://developer.apple.com/help/account/create-certificates/create-a-certificate-signing-request)
on the signing Mac and upload only the request to the
[Apple Developer portal](https://developer.apple.com/account/resources/certificates/add)
for Developer ID Application. Import the downloaded certificate into the same
login keychain. The script requires exactly one valid Developer ID
Application identity. Review the publisher with `security find-identity -v -p codesigning`.

Set up a dedicated build environment and a local Keychain profile once.
Replace the placeholders with your Apple Account email and team ID. Enter an
[app-specific password](https://account.apple.com/) only at the secure prompt.
Keep the signing key and credentials out of the checkout.

```sh
python3.12 -m venv .venv-macos-release
.venv-macos-release/bin/python -m pip install -r apps/agent/requirements/gui.txt
xcrun notarytool store-credentials Relaydesk-Notary --apple-id '<email>' --team-id '<team-id>'
```

From the repository root, use these modes independently. Set `RELAYDESK_PYTHON`
or `NOTARY_PROFILE` to select an alternative interpreter or Keychain profile.

```sh
# Local ad hoc build, archive and extraction test. Discards the test build.
bash apps/agent/native/macos/release.sh --test
# Check the signing identity and authenticate with Apple's notary service.
bash apps/agent/native/macos/release.sh --check
# From a reviewed checkout, sign the worker and app, then submit to Apple.
bash apps/agent/native/macos/release.sh --release
```

Only `--release` uploads the signed app to [Apple for notarization](https://developer.apple.com/documentation/security/customizing-the-notarization-workflow).
It waits for acceptance, staples the ticket, creates the console ZIP with
`relaydesk.json`, extracts it and checks signatures, ticket and Gatekeeper.
It leaves `dist/releases/<version>/<architecture>/macos.zip` and prints its
SHA-256. It never replaces an existing release or publishes to a store or server.
Build separately for each architecture. If interrupted, check
`xcrun notarytool history --keychain-profile Relaydesk-Notary` before retrying.
Inspect a rejection with `xcrun notarytool log <id> --keychain-profile Relaydesk-Notary`.

Before distribution, test a fresh browser download on the target architecture,
including permission attribution to the helper and login startup after upgrades.
If the server enforces Ed25519 verification, sign the final ZIP separately
as described in the distribution section of the operator controls guide.
Retain the previous matching server and package for rollback.

### Windows

See the [WPF build and validation instructions](windows/README.md). The self-contained .NET frontend needs the Windows helper bundle in its worker subdirectory.

### Linux

Use the distribution's GTK 3 bindings for the launcher. On Debian install `python3-gi gir1.2-gtk-3.0 xdotool` and provide an unlocked Secret Service keyring and D-Bus user session.

```sh
mkdir dist/Relaydesk
cp apps/agent/native/linux/relaydesk-agent apps/agent/native/linux/login.py dist/Relaydesk/
mkdir dist/Relaydesk/branding
cp apps/agent/native/branding/waypoints.png apps/console/vendor/LUCIDE-LICENSE.txt dist/Relaydesk/branding/
mv dist/relaydesk-worker dist/Relaydesk/worker
dist/Relaydesk/relaydesk-agent
```

## Verification

Run `make check`, `make integration` and the platform tests above. For GTK use `xvfb-run -a dbus-run-session -- /usr/bin/python3 apps/agent/native/linux/test_gtk.py`. The packaged Linux test below writes a test credential. Run it **only in a disposable container** as a non-root user with a new home, Xvfb, xauth, dbus-x11 and gnome-keyring.

```sh
xvfb-run -a dbus-run-session -- sh -ec '
  export XDG_RUNTIME_DIR=$(mktemp -d)
  echo test | gnome-keyring-daemon --unlock --components=secrets
  PYTHONPATH=apps/agent:packages timeout 75 .venv-agent/bin/python apps/agent/native/linux/test_worker.py dist/Relaydesk/worker/relaydesk-worker
'
```

Before rollout, verify installation on clean accounts, denial and regrant, login and logout, lock and unlock, token rotation, interrupted work, signed upgrades and uninstall. Measure queue latency, database connections and recovery during a simultaneous fleet reconnect before choosing a deployment size.

## Local protocol

Each frontend launches its bundled helper directly. The commands are `load`, `verify`, `checks`, `apps`, `start` and `forget`. The independent `apps` helper accepts one JSON line with the displayed managed profile’s `revision` and optionally an exact `path` and boolean `allow`. Listing returns local `apps` entries with `name`, `path` and `allowed`. A successful edit returns the updated `allowed` path list. Reload after edits in another client. No network request is made by this helper.

Linux listings may add `desktop_id` and a themed `icon` name to each app. The optional sibling list `unavailable` contains `name`, `reason` and the same optional display fields. These rows have no executable path or switch. Older clients ignore the additional fields. New clients accept listings without them. The protocol changes only the local preview. It requires no database migration or console upgrade.

Verification reads one UTF-8 JSON line containing `url`, `token` and `mode` (`managed` or `desktop`) from stdin. The helper returns a public revision alongside the profile on load and verify. Native clients use `start MODE REVISION` from that reply. The worker refuses a missing or stale revision before polling. Changing the console, token or mode creates a new random revision. No token is passed in arguments. Upgrade shells and helper together. For a profile saved before revisions, use **Verify and save** once before native startup, including login startup. Reopen the app to load an external change before verifying. On downgrade, forget the newer profile and re-pair. The helper returns JSON lines with fixed status text, optional public profile (URL and mode) or diagnostic booleans. A `checks` reply can include `guidance`, a map from check names to plain text instructions. Older clients ignore it. Without guidance, clients still display status. macOS opens only locally defined settings URLs. The private profile lives in Keychain, Windows Credential Manager or Secret Service. No plaintext fallback is provided. Closing the start pipe signals a stop even if the UI disappears. The normal emergency stop file still applies.
