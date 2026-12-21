# Relaydesk machine worker

Run the worker on the registered Mac, Windows PC or VM, separately from the Docker control plane. It opens outbound requests to the console. It never needs a local web server, a Docker socket, an OpenAI key or an administrator account. Use one worker and unique token per isolated session. Do not copy tokens into VM templates.

For graphical setup, see the [native desktop agent test builds](../native/README.md) for macOS, Windows and Linux X11.

## Interface parity

The CLI, macOS SwiftUI, Windows WPF and Linux GTK clients share both desktop modes. The CLI remains supported independently of any app installation. Existing automation can keep using token files or environment variables without a credential store.

| Capability | CLI | macOS | Windows | Linux X11 |
| --- | --- | --- | --- | --- |
| Verify registration and save | `profile verify` | Verify and save | Verify and save | Verify and save |
| Select or change desktop mode | `profile verify --url URL --mode managed` or `--mode desktop` | Desktop mode | Desktop mode | Desktop mode |
| Read the saved address and mode | `profile load` | On open | On open | On open |
| Check desktop readiness | `profile checks` | Recheck | Recheck | Recheck |
| Resolve a desktop check | Failed check guidance on stderr | Open Settings for control and capture | How to | How to |
| Standard user required | All starts | Required | Required | Required |
| Saved registration | Read current profile on invocation | Check displayed revision | Check displayed revision | Check displayed revision |
| Start with saved credentials | `profile start` | Start agent | Start agent | Start agent |
| Stop work | Ctrl+C or stop file | Stop agent | Stop agent | Stop agent |
| Delete saved credentials | `profile forget` | Forget | Forget | Forget |
| Background visibility | No GUI icons, use a process supervisor | Dock and menu bar | Taskbar and notification area | Taskbar and optional X11 tray |
| Application shortcuts | Direct or launcher | Command | Control | Control |
| Focus recovery | Up to two fresh observations | Shared worker | Shared worker | Shared worker |
| Direct screen control | `--desktop` | Desktop apps | Desktop apps | Desktop apps |
| Installed app discovery | `--list-desktop-apps`, `--managed-apps` | Managed desktop apps | Managed desktop apps | Managed desktop apps |
| Managed targets, leases and retries | Shared worker | Shared worker | Shared worker | Shared worker |

### Use the app profile from the CLI

Native starts check a public revision returned by the bundled helper. After
upgrading a legacy profile, use **Verify and save** once in the app before
starting. If another client edits the registration, reopen the app to review
the current settings. CLI profile starts read the current registration directly.
Direct CLI starts still accept token files and environment authentication.
Use a standard user for every start. Elevated starts exit with code 1.

For optional profile storage install `src/agent/requirements-profile.txt` in the worker environment. It includes the desktop dependencies and the keyring library. The following examples assume the environment is active and the console already supports `/api/agent/verify`.

```sh
python -m agent profile checks
python -m agent profile verify --url https://relaydesk.example.com --token-file .relaydesk/agent.token --mode managed
python -m agent profile load
python -m agent profile start
```

Check the queue before starting. Stop any running app or CLI worker first. Verification never claims a job. Supply the console origin explicitly. A private token file takes precedence over `RELAYDESK_AGENT_TOKEN`. Omitting both reuses a saved token only for the same address. Once paired, `profile start` always uses the stored address and token. It ignores environment overrides and uses the saved mode. New and legacy profiles default to managed. Omitting `--mode` retains the selection for the same URL and token. Use `python -m agent profile forget` to remove that user's local profile. Disable the computer in the console to revoke access.

To switch, stop the worker and run `python -m agent profile verify --url https://relaydesk.example.com --mode desktop` with your own origin. Restart with `python -m agent profile start`. This also changes the next login startup. Desktop apps provides direct full-screen control without an app list. The first standalone poll clears managed approvals. To switch back, repeat with `--mode managed`, start the agent and approve apps again. Reopen other clients after changing the profile.

`profile checks` runs without a saved profile or a server request. It returns zero if all probes pass and one if any probe fails. Each process checks its own permissions. The CLI and app may need separate OS consent or keychain authorization, particularly on macOS. Login registration and system permission prompts use native OS controls. The CLI supports external process supervision and retains its standalone targeting, inventory preview, custom stop file and one-job flags. All clients enforce managed app restrictions in managed mode. Never use an alternate interface to bypass an approval.

## Set local permissions

Register the name and operating system. Choose `--managed-apps` for [managed desktop apps](#managed-desktop-apps), `--desktop` for direct desktop control, `--desktop-app` for explicit approvals or `--app` for one foreground window on macOS or Windows. Stop the worker before changing targets.

**Desktop** is experimental on macOS, Windows and Linux X11. Only approve trusted installed applications. The worker does not boot the computer, unlock the session or handle MFA. Never authorize a terminal, system settings, file manager, password manager or another general-purpose command surface.

Only use the worker for applications you have permission to automate. Foreground checks are safeguards, not isolation boundaries. Use a disposable VM or separate low-privilege account, network controls and test data. Approvals in Relaydesk occur **after** execution. They cannot prevent or reverse clicks.

## Install from the repository root

Use Python 3.12 for new installations. Python 3.9 compatibility pins are provided for older macOS environments.

macOS or Linux:

```sh
python3 -m venv .venv-agent
.venv-agent/bin/python -m pip install -r src/agent/requirements-desktop.txt
mkdir -p .relaydesk
chmod 700 .relaydesk
```

Windows PowerShell:

```powershell
py -3.12 -m venv .venv-agent
.venv-agent\Scripts\python.exe -m pip install -r src/agent/requirements-desktop.txt
New-Item -ItemType Directory -Force .relaydesk
```

## Pair an agent

1. In the console open **Computers**, add a machine with the actual platform, then copy its one-time token.
2. On that machine save just the token as UTF-8 plain text without a BOM into `.relaydesk/agent.token`. Keep the file private to the worker user. On macOS/Linux set `chmod 600 .relaydesk/agent.token` before starting. On Windows restrict the file's ACL to that user. An injected `RELAYDESK_AGENT_TOKEN` is an alternative to `--token-file`. Never include the raw token in a command line.
3. Set `RELAYDESK_URL` to the console origin without a path, for example `https://relaydesk.example.com`. Alternatively pass `--url`. HTTP is only accepted on loopback. A remote host must trust the console TLS certificate. The client rejects redirects and ignores proxy environment variables for console requests. For a local Mac with Docker on the same machine the default is `http://127.0.0.1:8787`.
4. Start the worker. Confirm the machine appears online and target it from a workflow. `--once` waits for one job, submits the result, then exits. Omit it for a continuous poller. Revoke a device by disabling it in the console. To rotate credentials stop the worker, rotate the token, replace its file and restart.

## Approved desktop apps

Use a dedicated, unlocked, single-display session and install `src/agent/requirements-desktop.txt`. **Direct desktop control sends the entire display to the server and OpenAI from the first screenshot**, including other windows and notifications. Use disposable test data. These checks do not isolate apps or stop other software on the desktop from interfering. Do not approve interpreters, terminals, launchers, script editors or programs with privileged access.

### Managed desktop apps

Stop the old worker and check queued jobs. Use the commands below on macOS and Linux X11. On Windows use `.venv-agent\Scripts\python.exe`.

```sh
.venv-agent/bin/python -m agent --managed-apps --list-desktop-apps
.venv-agent/bin/python -m agent --managed-apps --token-file .relaydesk/agent.token
```

The preview stays local. Starting with `--managed-apps` shares supported installation paths with the console. Restart after installing or removing software. The worker reads local installation metadata at startup. It excludes general-purpose launchers, terminals, system settings and password managers. Use a dedicated account.

1. In **Computers → Workers → Edit → Manage apps**, paste a local file URL or installation path into **Local app URL** and choose **Add app**. Save to approve the selection. Windows and Linux paths must match supported installations reported by the worker. Initially none are approved. A missing app, changed registration or switch to another mode clears affected approvals.
2. In **App access**, choose **Only listed desktop apps** for a window-only desktop job. Select one to six approved apps per platform. A worker needs every listed app for its platform. Managed workers skip workflows with **Use worker settings**.
3. Check desktop readiness in **View**. Grant the OS permissions described below to the worker host, then restart it. The worker takes one job at a time.

### Add a Mac app by path

In Finder select the application and press **Option + Command + C**. Paste the path in **Computers → Workers → Edit → Manage apps → Local app URL**. For example, use `/Applications/Microsoft Excel.app` or `file:///Applications/Microsoft%20Excel.app`. Choose **Add app** and **Save app access**. Open **Manage apps** again to check the status. Remove an entry with its trash button and save to revoke access.

Only the apps you add appear in Manage apps. Previously approved apps stay listed until you remove them or the worker revokes access. You can request up to 32 additional top-level bundles under `/Applications` and `/System/Applications`. The Mac checks for a locally installed GUI bundle with a supported category and an Apple-trusted signature. Links to other hosts, shortcuts, symlinks, unsigned apps, developer tools and utilities are excluded. Review each app before approving it. A signature and category cannot guarantee safe behavior. The worker reports results for requested paths without uploading a list of unrelated apps.

Only **Approved** entries are eligible for workflows. For **Missing or unsupported**, check the exact path and the supported categories in `src/agent/discovery.py`. After correcting the installation, remove the entry, save and add it again.

### Workflow app permissions

1. On each VM, run the local preview below and copy the installation paths. Start the updated worker with `--desktop` or explicit `--desktop-app` paths. Use protected installation directories. Only approve trusted apps.
2. In **New workflow** or **Edit workflow**, choose a Computer Use skill and a computer pool. Under **App access**, select **Only listed desktop apps**. This is the default for new Computer Use workflows in the console. Choose **Add app** for the relevant platform and enter the full installation path. Add up to six apps per platform. Use the pencil to edit a path or the trash icon to remove permission. Save the workflow to apply changes. Use the same installations on every computer of that platform in the pool. Use separate workflows if installations differ.
3. Save and review **Computer pool → Allowed desktop apps**. Paths are visible to console members and recorded in the audit log. Avoid sensitive directory names. Recheck permissions after changing a computer's platform.

| Platform | Example path | Capture |
| --- | --- | --- |
| Linux X11 | `/usr/bin/evince` | XComposite window pixmap, 24 or 32 bit depth with four bytes per pixel |
| macOS | `/System/Applications/Preview.app` | Window ID from the foreground bundle |
| Windows | `C:\Program Files\SumatraPDF\SumatraPDF.exe` | PrintWindow client area, which some applications may render blank |

An eligible worker checks the whole list against its local approvals before offering any launcher buttons. A mismatch fails the job. Windows compares paths case-insensitively. Only local targets can be launched. The launcher shows only matching apps. After selection the worker sends the selected window with the launcher. Capture errors stop execution. Older workers, single-window workers and workers configured only with bundle IDs skip these jobs. Without an eligible worker the job remains queued.

The check limits Relaydesk's launcher, capture and input. An approved application may itself access files, the network, embedded content or other processes. A path does not verify the binary's signature. Global input can race focus changes and X11 clients share a display. For strict isolation restrict software, filesystem access and network access inside the VM and use a separate low-privilege session per trust boundary.

**Use worker settings** uses the full desktop on direct workers. Explicitly configured workers retain their local limits.

### Automatic discovery

Start the worker with `--desktop` for direct Computer Use. The model sees the entire desktop and uses native controls. The optional discovery preview has no effect on direct desktop access. The console shows the command under **Computers → Workers → Edit → More actions → View details**. Preview the detected names and paths locally without credentials, network requests or app launches using the first command for your platform.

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

- macOS scans top-level bundles in `/System/Applications` and `/Applications`. External apps need an Apple-trusted signature. Only matching OS Cryptex links such as Safari are resolved. Use the canonical path from the preview for workflow restrictions. Managed discovery automatically reports system apps only. Request third-party bundles through Manage apps.
- Windows reads machine-wide App Paths registrations for GUI executables in Program Files. Per-user paths and shortcut arguments are excluded.
- Linux reads system application entries under `/usr/share/applications`. Only plain native GUI binaries under `/usr/bin` in supported categories are launched. Entry arguments and shell commands never run.

Before upgrading, review saved desktop profiles and queued work. Existing desktop profiles now grant direct control without the app launcher. Use a dedicated account. Switch to managed mode before starting if you need restrictions. Use managed mode for sensitive machines. Managed inventories are limited to the first 64 entries sorted by name. Some formerly listed apps may need an explicit path or a new approval after upgrading. On rollback restart the previous worker and review its reported paths and approvals again.

Managed workers only accept restricted workflows. Direct workers skip jobs with app restrictions and never depend on installed app discovery. System launchers, command interpreters, arbitrary shortcuts and scripts are excluded from automatic discovery. Windows Store redirection can change the foreground executable and stop the run. Keep system installation folders protected from the worker account.

### Optional explicit selection

To limit the worker to specific apps or use a trusted installation outside automatic discovery, declare one to six allowed apps locally using `--desktop-app NAME=TARGET`. Names are unique short ASCII labels up to 18 characters. No paths or arguments come from skill text. Examples require the listed programs to be installed. Adapt them to your machine.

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
- Each step submits one desktop, window or page PNG to the control plane for OpenAI processing. Results can contain information from this image. Keep unrelated records out of view. There are limits of 30 decisions, 8 actions per decision, and 1,000 printable characters per type action. In direct and launcher modes, the agent permits Command (macOS) or Control (Windows and Linux) with L, N, W, A and R independently of the app name. Shortcuts can mean different things in each app. Use N only for a new window. W requires a window the agent observed opening during this run. If focus changes before input, the worker can discard the action and ask for a new decision twice per run. Managed workers return to the approved launcher. Partial text entry, unverified closure and cancellation stop the run. The server instructs the model to use HTTP or HTTPS addresses specified in the skill. Clipboard, drag, scripts and unrestricted shell execution are unsupported.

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

Run from the checkout root. Include both root launchers and keep `src/relaydesk_client/` beside `src/agent/` and
`src/host/` when distributing sources. The CLI enters through `cli/commands.py`.
The native helper enters through `bridge.py`. Both profile starts and standalone
CLI starts reach `runtime/polling.py`. Lease cancellation and action validation
live in `runtime/lease.py` and `permissions/actions.py`. Platform probes are
separate from the lazy driver imports under `platforms/<os>/`.

Run `python3 -S -m agent --help` to check the dependency-free CLI and
`make test-agent` for permissions, parity and cancellation. The two image
fixture tests require Pillow. See [native checks](../native/README.md)
for OS-specific verification. These offline tests do not exercise live input.
