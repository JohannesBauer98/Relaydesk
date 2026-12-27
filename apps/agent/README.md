# Relaydesk machine worker

Run the worker on the registered Mac, Windows PC or VM, separately from the Docker control plane. It opens outbound requests to the console. It never needs a local web server, a Docker socket, an OpenAI key or an administrator account. Use one worker and unique token per isolated session. Do not copy tokens into VM templates.

For graphical setup, see the [native desktop agent test builds](native/README.md) for macOS, Windows and Linux X11.

See [local logs and troubleshooting](../../docs/operations/diagnostics.md) for log locations and sharing instructions.

## Interface parity

For a workflow with [required approval](../../docs/features/approvals.md), start the worker as usual, for example `python -m agent profile start` with a verified managed profile. The CLI, SwiftUI, WPF and GTK frontends use the same worker. Leave the desktop unlocked and focused during review. Heartbeats and the local stop guard remain active. The worker waits without taking new screenshots or sending input. It checks focus and takes a fresh screenshot before continuing. An expired lease cannot be resumed.

The CLI, macOS SwiftUI, Windows WPF and Linux GTK clients share both desktop modes. The CLI remains supported independently of any app installation. Existing automation can keep using token files or environment variables without a credential store.

| Capability | CLI | macOS | Windows | Linux X11 |
| --- | --- | --- | --- | --- |
| Workflow step limit and loop detection, including consecutive screenshots | Automatic on claim | Automatic on claim | Automatic on claim | Automatic on claim |
| Validate console origin before connecting | All modes, including standalone | Shared helper | Shared helper | Shared helper |
| Verify registration and version before saving | `profile verify` | Verify and save | Verify and save | Verify and save |
| Select or change desktop mode | `profile verify --url URL --mode managed` or `--mode desktop` | App access → Desktop mode | App access → Desktop mode | App access → Desktop mode |
| Read the saved address and mode | `profile load` | On open | On open | On open |
| Automatic local logs | JSONL | JSONL | JSONL | JSONL |
| Check desktop readiness | `profile checks` | Recheck | Recheck | Recheck |
| Resolve a desktop check | Failed check guidance on stderr | Open Settings for control and capture | How to | How to |
| Standard user required | All starts | Required | Required | Required |
| Saved registration | Read current profile on invocation | Check displayed revision | Check displayed revision | Check displayed revision |
| Start with saved credentials | `profile start` | Start agent | Start agent | Start agent |
| [Required approval](../../docs/features/approvals.md) | Report window ownership without allowing closure, pause on the active lease and verify focus on resume | Shared worker | Shared worker | Shared worker |
| [Close a temporary window](../../docs/features/approvals.md#close-a-temporary-window) on rejection or final timeout | Automatic when configured, same owned window and unchanged image, no retry | Command-W | Control-W | Control-W |
| Report version on each poll and stop on incompatibility | Exit 1 with installation guidance | Shared helper | Shared helper | Shared helper |
| Stop work | Ctrl+C or stop file | Stop agent | Stop agent | Stop agent |
| Delete saved credentials | `profile forget` | Forget | Forget | Forget |
| Background visibility | No GUI icons, use a process supervisor | Dock and menu bar | Taskbar and notification area | Taskbar and optional X11 tray |
| Application shortcuts | L, N, W, A, R, F and Z | Command | Control | Control |
| Managed window focus | Platform driver | Focused window ID, with a unique geometry match on systems without ID lookup | Foreground HWND | X11 active window and keyboard focus ancestry |
| New window verification | Two matching observations within eight seconds | Shared worker | Shared worker | Shared worker |
| Focus recovery | Up to two consecutive recoveries | Shared worker | Shared worker | Shared worker |
| Direct screen control | `--desktop` | Full desktop access | Full desktop access | Full desktop access |
| Installed app discovery | `--list-desktop-apps`, `--managed-apps` use the same OS inventory and eligibility checks | Supported bundles, up to 64 grants | Registered GUI apps, up to 64 grants | [Desktop entries](#linux-application-paths) with eligibility counts and reasons, up to 64 grants |
| Review managed apps | `profile apps` lists checked entries first | Allowed apps, then Other apps | Allowed apps, then Other apps | Search Allowed apps, Other apps and unavailable apps |
| Allow or revoke managed apps | `profile apps --allow PATH` / `--deny PATH`, or repeated `--allow-app PATH` at startup | App access switches | App access checkboxes | App access switches |
| First idle wait after start or recovery | 1–3 s, then 3 s | Shared worker | Shared worker | Shared worker |
| Managed targets, leases and retries | Shared worker | Shared worker | Shared worker | Shared worker |

Verification checks the version before replacing credentials or clearing app permissions. A mismatch leaves the existing profile intact. A legacy server can verify credentials without confirming compatibility. Check **Settings → System overview** and **Computers** after starting. The server shows the agent version, desktop readiness and compatibility. Use matching major and minor versions. An unknown version indicates a missing report or an older agent. An incompatible agent stops before taking work. Replace it with a download from the same console and start it again.

### Verifying a new window

Use the existing CLI invocation, for example `python -m agent profile start`. During optional cleanup the shared worker reports **Checking window for cleanup**. An interrupted or rejected workflow still returns a nonzero exit code with `--once`. A successful close does not approve any steps. Keep the verified window focused with a single disposable tab. Use the run’s cleanup status to check the outcome.

The worker sends Command-N on macOS or Control-N on Windows and Linux X11 once. It observes the foreground without sending input for up to eight seconds. Two consecutive samples must identify the same new window. A different process qualifies only if the driver can verify the same application path for both processes. The selected-app mode also rechecks the approved app and window. Existing windows, including windows in the same process, cannot acquire ownership through this shortcut. The closer still requires ownership and verifies that the window disappeared.

If the transition times out, the error describes the last observed condition without window titles or URLs. Before capture the selected window has half a second to regain focus. After a click inside the selected app, the worker can observe a different window of that verified app, such as a dialog. This observation alone never grants permission to close it. Cancellation, locking and permission failures still stop input. Keep the desktop dedicated to the run. Apps that reuse an existing window cannot satisfy this shortcut.

On macOS, the same focus check applies to every application, including windows with identical sizes and positions. When multiple windows compete, the driver matches the ID of the focused Accessibility window to a visible Quartz window on layer zero belonging to the foreground process. The lookup uses the optional, undocumented macOS function `_AXUIElementGetWindow`. If the function is unavailable, the driver requires a unique match by position and size. A failed lookup, conflicting ID or ambiguous match blocks selection. Pointer checks still reject obscured targets.

On Windows a non-activating popup leaves the foreground HWND unchanged. On X11 the keyboard focus must stay within the active window tree. Direct desktop control checks both process and window identity during capture and before input. Switching between windows of one process also requires a fresh observation.

### Use the app profile from the CLI

Native starts check a public revision returned by the bundled helper. After
upgrading a legacy profile, use **Verify and save** once in the app before
starting. If another client edits the registration, reopen the app to review
the current settings. CLI profile starts read the current registration directly.
Direct CLI starts still accept token files and environment authentication.
Use a standard user for every start. Elevated starts exit with code 1.

For optional profile storage install `apps/agent/requirements/profile.txt` in the worker environment. It includes the desktop dependencies and the keyring library. The following examples assume the environment is active and the console already supports `/api/agent/verify`.

```sh
python -m agent profile checks
python -m agent profile verify --url https://relaydesk.example.com --token-file .relaydesk/agent.token --mode managed
python -m agent profile load
python -m agent profile apps
python -m agent profile apps --allow "/System/Applications/Preview.app"
python -m agent profile start
```

Check the queue before starting. Stop any running app or CLI worker first. Verification never claims a job. Supply the console origin explicitly. A private token file takes precedence over `RELAYDESK_AGENT_TOKEN`. Omitting both reuses a saved token only for the same address. Once paired, `profile start` always uses the stored address and token. It ignores environment overrides and uses the saved mode. New and legacy profiles default to managed. Omitting `--mode` retains the selection for the same URL and token. Use `python -m agent profile forget` to remove that user's local profile. Disable the computer in the console to revoke access.

To switch, stop the worker and run `python -m agent profile verify --url https://relaydesk.example.com --mode desktop` with your own origin. Restart with `python -m agent profile start`. This also changes the next login startup. Full desktop access provides direct full-screen control without an app list. Saving a different mode clears local profile grants. The next poll replaces the console report. To switch back, repeat with `--mode managed`, start the agent and approve apps again. Reopen other clients after changing the profile.

`profile checks` runs without a saved profile or a server request. It returns zero if all probes pass and one if any probe fails. Each process checks its own permissions. The CLI and app may need separate OS consent or keychain authorization, particularly on macOS. Login registration and system permission prompts use native OS controls. The CLI supports external process supervision and retains its standalone targeting, inventory preview, custom stop file and one-job flags. All clients enforce managed app restrictions in managed mode. Never use an alternate interface to bypass an approval.

## Set local permissions

Register the name and operating system. Choose `--managed-apps` for [managed desktop apps](#managed-desktop-apps), `--desktop` for direct desktop control, `--desktop-app` for explicit approvals or `--app` for one foreground window on macOS or Windows. Stop the worker before changing targets.

**Desktop** is experimental on macOS, Windows and Linux X11. Only approve trusted installed applications. The worker does not boot the computer, unlock the session or handle MFA. Never authorize a terminal, system settings, file manager, password manager or another general-purpose command surface.

Only use the worker for applications you have permission to automate. Foreground checks are safeguards, not isolation boundaries. Use a disposable VM or separate low-privilege account, network controls and test data. Required approval gates dispatch of a separate task after preparation. Completion review happens after execution. Neither reverses clicks.

## Install from the repository root

Use Python 3.12 for new installations. On macOS, the system Python 3.9 cannot install the pinned PyObjC packages. The older Pillow versions for Python 3.9 and 3.10 have known advisories. Upgrade the interpreter before handling real data. The release dependency audit targets Python 3.12 on Linux.

macOS or Linux:

```sh
python3.12 -m venv .venv-agent
.venv-agent/bin/python -m pip install -r apps/agent/requirements/desktop.txt
mkdir -p .relaydesk
chmod 700 .relaydesk
```

Windows PowerShell:

```powershell
py -3.12 -m venv .venv-agent
.venv-agent\Scripts\python.exe -m pip install -r apps/agent/requirements/desktop.txt
New-Item -ItemType Directory -Force .relaydesk
```

## Pair an agent

1. In the console open **Computers**, add a machine with the actual platform, then copy its one-time token.
2. On that machine save just the token as UTF-8 plain text without a BOM into `.relaydesk/agent.token`. Keep the file private to the worker user. On macOS/Linux set `chmod 600 .relaydesk/agent.token` before starting. On Windows restrict the file's ACL to that user. An injected `RELAYDESK_AGENT_TOKEN` is an alternative to `--token-file`. Never include the raw token in a command line.
3. Set `RELAYDESK_URL` to the console origin without a path, for example `https://relaydesk.example.com`. Alternatively pass `--url`. HTTP is only accepted on loopback. A remote host must trust the console TLS certificate. The client rejects redirects and ignores proxy environment variables for console requests. For a local Mac with Docker on the same machine the default is `http://127.0.0.1:8787`.
4. Start the worker. Confirm the machine appears online and target it from a workflow. `--once` waits for one job, submits the result, then exits. Omit it for a continuous poller. Revoke a device by disabling it in the console. To rotate credentials stop the worker, rotate the token, replace its file and restart.

## Approved desktop apps

Use a dedicated, unlocked, single-display session and install `apps/agent/requirements/desktop.txt`. **Direct desktop control sends the entire display to the server and OpenAI from the first screenshot**, including other windows and notifications. Use disposable test data. These checks do not isolate apps or stop other software on the desktop from interfering. Do not approve interpreters, terminals, launchers, script editors or programs with privileged access.

### Managed desktop apps

Stop the old worker and check queued jobs. Use the commands below on macOS and Linux X11. On Windows use `.venv-agent\Scripts\python.exe`.

```sh
.venv-agent/bin/python -m agent --managed-apps --list-desktop-apps
.venv-agent/bin/python -m agent --managed-apps --token-file .relaydesk/agent.token --allow-app "/usr/bin/evince"
```

Replace the example with an exact path from the managed preview. Repeat `--allow-app` for additional apps. An unsupported path exits with code 1 before polling. Without this flag standalone managed polling reports zero apps. Token-file and environment starts never read the saved profile. Stop and restart with the revised list to change a standalone session.

With a verified managed profile, run `python -m agent profile apps` to list supported apps and their current state. Use `python -m agent profile apps --allow "/usr/bin/evince"` or `python -m agent profile apps --deny "/usr/bin/evince"`. The same choices appear in the native **App access** tab. Refresh the list after edits from another client. Changes apply locally while polling. Revoking a required app stops a job at its next lease check. Inspect any partial changes.

The private OS profile identifies a local grant set in `~/.relaydesk/access.sqlite3`. Protect the user account and home directory. The database holds paths and profile revisions, never credentials. Changing the saved origin, token or mode, or forgetting the profile, clears its grants. Restart after installing or removing software. Discovery drops missing approvals on refresh and startup.

Only allowed paths are reported on the next poll. Admins can inspect **Computers → Desktop agents → Edit → App access**. The report can be stale during work or while offline. No legacy console grants carry over. Reapprove locally after upgrading. See [migration and rollback](../../docs/contract.md#managed-workers).

### Workflow app permissions

Select **App access → Selected apps** and grant up to 64 supported applications locally, or select **Full desktop access** to allow control of the entire desktop. Full-screen screenshots go to the server and OpenAI in full mode. The console displays the last report in **Desktop permissions** for each selected computer. Standalone single-window and custom workers use their own local settings.

New workflows use the computer's current permissions at claim time. A managed worker needs at least one grant. Older workflow limits remain read-only and can further reduce access. A full desktop worker cannot take a job with those limits. Use separate workers when workflows require different permissions.

| Platform | Example path | Capture |
| --- | --- | --- |
| Linux X11 | `/usr/bin/evince` | XComposite window pixmap, 24 or 32 bit depth with four bytes per pixel |
| macOS | `/System/Applications/Preview.app` | Window ID from the foreground bundle |
| Windows | `C:\Program Files\SumatraPDF\SumatraPDF.exe` | PrintWindow client area, which some applications may render blank |

An eligible worker checks the whole list against its local approvals before offering any launcher buttons. A mismatch fails the job. Windows compares paths case-insensitively. Only local targets can be launched. The launcher shows only matching apps. After selection the worker sends the selected window with the launcher. Capture errors stop execution. Older workers, single-window workers and workers configured only with bundle IDs skip these jobs. Without an eligible worker the job remains queued.

The check limits Relaydesk's launcher, capture and input. An approved application may itself access files, the network, embedded content or other processes. A path does not verify the binary's signature. Global input can race focus changes and X11 clients share a display. For strict isolation restrict software, filesystem access and network access inside the VM and use a separate low-privilege session per trust boundary.

### Automatic discovery

Start the worker with `--desktop` for direct Computer Use. The model sees the entire desktop and uses native controls. The optional discovery preview has no effect on direct desktop access. The console shows the command under **Computers → Desktop agents → Edit → More actions → View details**. Preview the detected names and paths locally without credentials, network requests or app launches using the first command for your platform.

macOS and Linux X11

```sh
.venv-agent/bin/python -m agent --list-desktop-apps
.venv-agent/bin/python -m agent --token-file .relaydesk/agent.token --desktop
```

Windows PowerShell

```powershell
.venv-agent\Scripts\python.exe -m agent --list-desktop-apps
.venv-agent\Scripts\python.exe -m agent --token-file .relaydesk\agent.token --desktop
```

In managed mode, restart the agent after installing or removing apps. The launcher shows up to 48 apps at a time with **Next apps** and **Previous apps** for longer lists. No executable or launch argument is taken from model output.

- macOS scans top-level bundles in `/System/Applications` and `/Applications`. External apps need an Apple-trusted signature. Only matching OS Cryptex links such as Safari are resolved. Use the canonical path from the preview for workflow restrictions. Managed external bundles also require a supported application category.
- Windows reads machine-wide App Paths registrations for GUI executables in Program Files. Per-user paths and shortcut arguments are excluded.
- Linux lists [registered desktop apps](#linux-application-paths) and offers switches for supported native GUI applications, including selected utilities.

Before upgrading, review saved desktop profiles and queued work. Existing desktop profiles now grant direct control without the app launcher. Use a dedicated account. Switch to managed mode before starting if you need restrictions. Use managed mode for sensitive machines. Discovery lists all supported apps. Duplicate names receive numbered labels. Approvals follow local paths, even when the sort order or label changes. The worker reports up to 64 locally approved paths. Review existing approvals before rolling back. Older workers can discard grants outside the first 64 entries or for newly supported categories.

Direct workers skip jobs with app restrictions and never depend on installed app discovery. System launchers, command interpreters, arbitrary shortcuts and scripts cannot receive managed grants. Windows Store redirection can change the foreground executable and stop the run. Keep system installation folders protected from the worker account.

#### Linux application paths

Under **App access → Selected apps**, search by app name, desktop file ID or supported executable path. The list includes visible application registrations in subdirectories. Hidden entries, entries marked `NoDisplay`, malformed files and programs without a desktop registration are omitted. Only the main application entry is read. No commands from desktop files run during discovery.

- **Allowed apps** and **Other apps** show supported native executables. Only protected registrations in `/usr/local/share/applications` and `/usr/share/applications` can qualify. The first matching desktop file ID wins, including hidden overrides.
- **Unavailable in Selected apps** lists other apps with the reason they have no switch. This includes shared launchers, restricted tools and user installations. The local list also checks `applications` under `XDG_DATA_HOME` (default `~/.local/share`) and absolute `XDG_DATA_DIRS` entries, Flatpak exports under the user data directory and `/var/lib/flatpak`, and `/var/lib/snapd/desktop/applications`. These additional sources cannot replace a system registration or supply a permission target.

The CLI shows these additional entries as `[unavailable]` without an executable path in both `profile apps` and `--list-desktop-apps`. The preview keeps exit code 2 if there are no supported apps. Only approved paths are reported to the console. The agent never searches the worker's `PATH` for executable targets.

The Linux window counts all listed apps, eligible apps and current grants separately. The 64-app limit applies only to grants. Each grant identifies one executable. A shortcut such as Xfce's **Web Browser** can delegate to different apps. Choose the actual browser instead. Settings panels, terminals, file managers, command launchers and tools that can capture other apps cannot be treated as isolated app windows.

Supported categories include clocks, dictionaries, charts, flowcharts, contact managers and project managers. A generic `Utility` category can also describe tools that run commands. For utility-only entries the agent recognizes these specific desktop IDs and executable paths together. All other checks still apply.

| App | Desktop ID | Required executable |
| --- | --- | --- |
| About Xfce | `xfce4-about.desktop` | `/usr/bin/xfce4-about` |
| Character Map | `gucharmap.desktop` | `/usr/bin/gucharmap` |
| Galculator | `galculator.desktop` | `/usr/bin/galculator` |

Review the information an app can display before granting access. For example, About Xfce shows system details. Newly eligible apps start with access off. Refreshing the list drops grants that no longer qualify, including recognized screen capture tools and entries with restricted secondary categories. Run `python -m agent --managed-apps --list-desktop-apps` to check availability before upgrading a worker.

| Executable in the entry's `Exec` field | Supported locations |
| --- | --- |
| Bare name or absolute path | Directly in `/usr/bin`, `/usr/local/bin`, `/usr/games` or `/usr/local/games`. Bare names use this order. |
| Absolute path only | Under `/opt`, or under `lib`, `lib32`, `lib64` or `libexec` in `/usr` or `/usr/local`. Package and architecture subdirectories are supported. |

For example, Debian's Firefox ESR entry points to `/usr/lib/firefox-esr/firefox-esr`. Search for **Firefox** in **App access** or preview the path with `python -m agent --managed-apps --list-desktop-apps`. A new entry starts with access off. Permission applies to that executable alone. If a package moves, refresh the list and review the new path. Restart a running worker after installing, removing or moving apps.

For a grant, the entry, executable and their parent directories must be root-owned and must deny group and other writes. Symlinks, setuid or setgid executables, scripts and launch commands with options are excluded. Only file or URL placeholders are accepted and they are never passed to the executable. Snap and Flatpak launchers cannot identify an individual app by executable path and remain read-only. Rolling back to an older worker can drop grants for paths it cannot discover.

### Optional explicit selection

To limit the worker to specific apps or use a trusted installation outside automatic discovery, declare up to 64 allowed apps locally using `--desktop-app NAME=TARGET`. Names are unique short ASCII labels up to 18 characters. No paths or arguments come from skill text. Examples require the listed programs to be installed. Adapt them to your machine.

For macOS use absolute bundle paths with workflow permissions, for example `--desktop-app Editor=/System/Applications/TextEdit.app`. Legacy local settings also accept bundle IDs.

```sh
.venv-agent/bin/python -m agent --token-file .relaydesk/agent.token --desktop-app Editor=com.apple.TextEdit --desktop-app Calculator=com.apple.calculator
```

Windows uses full paths to native executables. Use programs whose foreground process matches the specified path. Windows may refuse requests to bring a background window forward.

```powershell
.venv-agent\Scripts\python.exe -m agent --token-file .relaydesk\agent.token --desktop-app "Editor=C:\Program Files\Notepad++\notepad++.exe" --desktop-app "Reader=C:\Program Files\SumatraPDF\SumatraPDF.exe"
```

Linux requires a local X11 display, an EWMH window manager, `/usr/bin/xdotool`, readable process identities in `/proc` and native ELF applications reporting their window PID. Wayland and XWayland are unsupported.

```sh
.venv-agent/bin/python -m agent --token-file .relaydesk/agent.token --desktop-app Editor=/usr/bin/mousepad --desktop-app Calculator=/usr/bin/galculator
```

Use labels shown by the launcher in your skill. For the explicit Editor and Calculator examples, create a Computer Use skill such as “Open Calculator, calculate 21 + 21, switch to Editor and enter the result into an empty document. Leave it unsaved.” Assign only computers with those apps. The first image shows app buttons. Clicking one launches or focuses that local program. The worker checks focus and window bounds and captures a fresh image after each action. Unexpected focus changes, dialogs or window movement can stop the run. Apps stay open after completion. Inspect and reset the session before reuse. No OS shortcuts, shell, clipboard or arbitrary launch arguments are available. Keep needed values visible between switches since the model has limited history.

The older `--app` option on macOS and Windows still confines input and capture to one pre-opened window. It waits five seconds for focus. Single-window workers never opt into full-screen capture automatically.

- macOS needs [Screen Recording](https://support.apple.com/guide/mac-help/mchld6aa7d23/mac) and [Accessibility](https://support.apple.com/guide/mac-help/mh43185/mac) permission for the process hosting the worker. The worker also checks permission to post keyboard and mouse events. On macOS 27.3 a per-app Accessibility entry set to Ask First did not permit these events. Grant these rights only on a dedicated machine or account. Restart the host after changing permissions.
- Windows needs an unlocked interactive user session at the same privilege level as the target. Do not run as a Windows service or use an elevated session.
- Keep its position, size and focus stable. No human should share this desktop during execution. Changing windows or a dialog taking focus can stop the run. The operating system handles global input; focus checks cannot eliminate races.
- Set **Max steps per run** and **Loop detection** in Workflow settings. No new CLI flags are needed. The worker stops before requesting another decision when the same sequence of actions and exact screens returns to its starting screen three times by default. Zero disables detection. Screen changes such as a blinking cursor can prevent a match. Review partial effects before retrying.
- Each step submits one desktop, window or page PNG to the control plane for OpenAI processing. Results can contain information from this image. Keep unrelated records out of view. The workflow allows 1–200 decisions (default 30) per run across both approval phases, 8 actions per decision, and 1,000 printable characters per type action. In direct and launcher modes, the agent permits Command (macOS) or Control (Windows and Linux) with L, N, W, A, R, F and Z independently of the app name. Use F for Find and Z only to undo the worker's own last edit. Shortcuts can mean different things in each app. Use N only for a new window. W requires a window the agent observed opening during this run. If focus changes before input, the worker can discard the action and ask for a new decision up to twice in a row. A successful input in the app resets the count. Managed workers return to the approved launcher. Partial text entry, unverified closure and cancellation stop the run. The server instructs the model to use HTTP or HTTPS addresses specified in the skill. Clipboard, drag, scripts and unrestricted shell execution are unsupported.

## Readiness after a wake or resume

Install the current worker inside each power-managed guest and arrange for it to start in the intended user session. Keep it polling between jobs. The Host Agent manages power separately. A VM can be running while the worker is still waiting for a usable session.

Each claim poll reports one readiness value. Managed workers must report `ready` before receiving a lease. An older worker that omits this field can still serve unmanaged computers. The readiness check does not capture screenshots, launch applications, enter credentials or send window titles and executable paths.

- **Locked** means the interactive session appears locked or inactive. Unlock the dedicated session locally. Windows requires an active session and the default input desktop. A disconnected Remote Desktop session can block readiness. Linux X11 requires `/usr/bin/loginctl show-session self` to report `Active=yes` and `LockedHint=no`. Use a desktop environment that updates the lock hint and test lock and resume locally.
- **App missing** means an approved target is unavailable. With `--app`, put the approved window in front before the poll. With `--managed-apps` or `--desktop-app`, check that all selected targets remain installed. The launcher can start an approved app after claim.
- **Unavailable** can indicate missing dependencies, denied macOS permissions, an inaccessible display or a failed session query. Check the installation and the active user.
- **Ready** is a point-in-time check. An app can still lose focus, need sign-in or fail to launch. Test an attended wake, lock and recovery before relying on automation. Existing runtime checks remain in effect.

## Interruptions and recovery

Create `~/.relaydesk-stop` (PowerShell `New-Item "$HOME\.relaydesk-stop" -ItemType File`, POSIX `touch ~/.relaydesk-stop`) to stop local work before the next action. Override with `--stop-file PATH`. Remove it manually when ready to restart. Ctrl+C terminates the worker. The console can also cancel a run. Heartbeats normally check every eight seconds. Network failures terminate further actions when detected. Pending I/O may take time to return. A hard shutdown may leave a lease until the console marks it uncertain. Always check for partial effects before retrying.

Run the offline checks from the repository root with `make test-agent`. They mock screenshots, input and model responses. They do not certify OS permissions or window control. Validate each desktop build in a controlled environment before deployment.

## Source layout and offline checks

Run from the checkout root. Keep the root launcher, `apps/agent/agent/` and
`packages/relaydesk_client/` at their checkout paths when distributing the CLI.
Inside `apps/agent/agent/`, the CLI enters through `cli/commands.py`.
The native helper enters through `bridge.py`. Both profile starts and standalone
CLI starts reach `runtime/polling.py`. Lease cancellation and action validation
live in `runtime/lease.py` and `permissions/actions.py`. Platform probes are
separate from the lazy driver imports under `platforms/<os>/`.

Run `python3 -S -m agent --help` to check the dependency-free CLI and
`make test-agent` for permissions, parity and cancellation. The two image
fixture tests require Pillow. See [native checks](native/README.md)
for OS-specific verification. These offline tests do not exercise live input.
