# Relaydesk machine worker

Run the worker on the registered Mac, Windows PC or VM, separately from the Docker control plane. It opens outbound requests to the console. It never needs a local web server, a Docker socket, an OpenAI key or an administrator account. Use one worker and unique token per isolated session. Do not copy tokens into VM templates.

## Set local permissions

Register just the name and operating system. The worker uses Chrome by default. Supply an approved HTTPS page with `--start-url` for Computer Use, or use [automatic app discovery](#approved-desktop-apps) with `--desktop` for native tasks. Stop the worker before changing targets and check the assigned workflows first. Skills cannot expand local permissions.

- **Browser** launches a new, temporary Google Chrome profile per job. It operates the page, without accessing the operator's signed-in Chrome tabs. This works with Chrome installed on macOS, Windows, and Linux. A desktop session is optional when using `--headless`.
- **Desktop** runs on macOS, Windows and Linux X11. Only approve trusted installed applications. The worker does not boot the computer, unlock the session or handle MFA. Never authorize a terminal, system settings, file manager, password manager or another general-purpose command surface.

Only use the worker for applications you have permission to automate. Browser routing and foreground checks are safeguards, not isolation boundaries. Use a disposable VM or separate low-privilege account, network controls and test data. Approvals in Relaydesk occur **after** execution. They cannot prevent or reverse clicks.

## Install from the repository root

Use Python 3.12 for new installations. Python 3.9 compatibility pins are provided for older macOS environments. Install one dependency file per mode.

macOS or Linux, browser mode:

```sh
python3 -m venv .venv-agent
.venv-agent/bin/python -m pip install -r agent/requirements.txt
mkdir -p .relaydesk
chmod 700 .relaydesk
```

For native macOS or Linux install `agent/requirements-desktop.txt` instead. For Windows in PowerShell:

```powershell
py -3.12 -m venv .venv-agent
.venv-agent\Scripts\python.exe -m pip install -r agent/requirements.txt
New-Item -ItemType Directory -Force .relaydesk
```

For native Windows use `agent/requirements-desktop.txt` in the same command. Install the stable Google Chrome application for browser mode. No bundled Chromium download is needed.

## Pair an agent

1. In the console open **Computers**, add a machine with the actual platform, then copy its one-time token.
2. On that machine save just the token as UTF-8 plain text without a BOM into `.relaydesk/agent.token`. Keep the file private to the worker user. On macOS/Linux set `chmod 600 .relaydesk/agent.token` before starting. On Windows restrict the file's ACL to that user. An injected `RELAYDESK_AGENT_TOKEN` is an alternative to `--token-file`. Never include the raw token in a command line.
3. Set `RELAYDESK_URL` to the console origin without a path, for example `https://relaydesk.example.com`. Alternatively pass `--url`. HTTP is only accepted on loopback. A remote host must trust the console TLS certificate. The client rejects redirects and ignores proxy environment variables for console requests. For a local Mac with Docker on the same machine the default is `http://127.0.0.1:8787`.
4. Start the worker. Confirm the machine appears online and target it from a workflow. `--once` waits for one job, submits the result, then exits. Omit it for a continuous poller. Revoke a device by disabling it in the console. To rotate credentials stop the worker, rotate the token, replace its file and restart.

## Run a Google search

```sh
.venv-agent/bin/python -m agent --token-file .relaydesk/agent.token --once
```

Windows PowerShell:

```powershell
.venv-agent\Scripts\python.exe -m agent --token-file .relaydesk\agent.token --once
```

Use a Google skill and a manual input such as `site:python.org Python documentation`. Pick a 150-second timeout for an attended test. The browser requests Google Search with the supplied query. The worker reads up to five visible result headings and links. Review the output in **Runs**. The query goes to Google, and the links go to the console. There is no model request in this skill. No results are synthesized. By default, a consent or verification page needs manual attention. The visible browser waits up to 90 seconds within the workflow timeout. To explicitly opt out of optional Google cookies add `--reject-optional-cookies`. This flag may select a visible **Reject all** or **Alle ablehnen** button on Google's consent prompt only. It never accepts cookies or handles verification. Headless mode fails if human interaction is required. A fresh profile means a consent prompt may recur.

## Run a Computer Use skill

Configure the OpenAI key on the server. In browser mode specify the initial HTTPS page on the worker. A missing start URL disables Computer Use for that browser worker. For a read-only smoke test create a Computer Use skill with instructions `Read and return the first visible sentence on this page. Do not click or type.` Trigger with input `First sentence`.

```sh
.venv-agent/bin/python -m agent --headless --start-url https://example.com --token-file .relaydesk/agent.token
```

All computer skills on this worker start at the same local URL. Additional HTTPS resource hosts must be specified individually with `--allow-host static.example.com`. Only exact hostnames on port 443 are matched. The browser blocks service workers, WebSockets, downloads and file selection. Routing is best effort, especially across redirects and browser features. Enforce egress independently. Google skills use a separate fixed list of Google hosts.

## Approved desktop apps

Use a dedicated, unlocked, single-display session and install `agent/requirements-desktop.txt`. **With worker settings and the desktop launcher, the entire display goes to the server and OpenAI after app selection**, including other windows and notifications. Use disposable test data. These checks do not isolate apps or stop other software on the desktop from interfering. Do not approve interpreters, terminals, launchers, script editors or programs with privileged access.

### Browser and desktop on one computer

Keep one registration and one worker. Stop the old worker, check queued jobs and install Chrome and both dependency sets in the same environment. For macOS and Linux X11, replace the example site and token path below. On Windows, use `.venv-agent\Scripts\python.exe`.

```sh
.venv-agent/bin/python -m pip install -r agent/requirements.txt -r agent/requirements-desktop.txt
.venv-agent/bin/python -m agent --managed-apps --list-desktop-apps
.venv-agent/bin/python -m agent --managed-apps --start-url https://example.com/ --token-file .relaydesk/agent.token
```

The preview stays local. Starting with `--managed-apps` shares supported installation paths with the console. Restart after installing or removing software. Automatic discovery uses the built-in catalog and, on macOS, Google Chrome in /Applications. It excludes general-purpose launchers, terminals, system settings and password managers. Use a dedicated account. Native Chrome can interact with existing signed-in tabs and has none of the disposable browser profile’s site restrictions.

1. In **Computers → Workers → Edit → Manage apps**, paste a local file URL or installation path into **Local app URL** and choose **Add app**. Save to approve the selection. Windows and Linux paths must match supported installations reported by the worker. Initially none are approved. A missing app, changed registration or switch to another mode clears affected approvals.
2. In **App access**, choose **Only listed desktop apps** for a window-only desktop job. Select one to six approved apps per platform. A worker needs every listed app for its platform. With **Use worker settings**, the combined worker runs the browser on the configured site. Google search also runs in Chrome.
3. Check desktop readiness in **Details**. Grant the OS permissions described below to the worker host, then restart it. While the desktop is locked or unavailable, eligible browser jobs can still run. The worker takes one job at a time.

### Add a Mac app by path

In Finder select the application and press **Option + Command + C**. Paste the path in **Computers → Workers → Edit → Manage apps → Local app URL**. For example, use `/Applications/Microsoft Excel.app` or `file:///Applications/Microsoft%20Excel.app`. Choose **Add app** and **Save app access**. Open **Manage apps** again to check the status. Remove an entry with its trash button and save to revoke access.

Only the apps you add appear in Manage apps. Previously approved apps stay listed until you remove them or the worker revokes access. You can request up to 32 additional top-level bundles under `/Applications` and `/System/Applications`. The Mac checks for a locally installed GUI bundle with a supported category and an Apple-trusted signature. Links to other hosts, shortcuts, symlinks, unsigned apps, developer tools and utilities are excluded. Review each app before approving it. A signature and category cannot guarantee safe behavior. The worker reports results for requested paths without uploading a list of unrelated apps.

Only **Approved** entries are eligible for workflows. For **Missing or unsupported**, check the exact path and the supported categories in `agent/catalog.py`. After correcting the installation, remove the entry, save and add it again. Browser jobs retain their existing settings.

### Workflow app permissions

1. On each VM, run the local preview below and copy the installation paths. Start the updated worker with `--desktop` or explicit `--desktop-app` paths. Use protected installation directories. Only approve trusted apps.
2. In **New workflow** or **Edit workflow**, choose a Computer Use skill and a computer pool. Under **App access**, select **Only listed desktop apps**. This is the default for new Computer Use workflows in the console. Choose **Add app** for the relevant platform and enter the full installation path. Add up to six apps per platform. Use the pencil to edit a path or the trash icon to remove permission. Save the workflow to apply changes. Use the same installations on every computer of that platform in the pool. Use separate workflows if installations differ.
3. Save and review **Computer pool → Allowed desktop apps**. Paths are visible to console members and recorded in the audit log. Avoid sensitive directory names. Recheck permissions after changing a computer's platform.

| Platform | Example path | Capture |
| --- | --- | --- |
| Linux X11 | `/usr/bin/evince` | XComposite window pixmap, 24 or 32 bit depth with four bytes per pixel |
| macOS | `/System/Applications/Preview.app` | Window ID from the foreground bundle |
| Windows | `C:\Program Files\SumatraPDF\SumatraPDF.exe` | PrintWindow client area, which some applications may render blank |

An eligible worker checks the whole list against its local approvals before offering any launcher buttons. A mismatch fails the job. Windows compares paths case-insensitively. Only local targets can be launched. The launcher shows only matching apps. After selection the worker sends the selected window with the launcher. Capture errors stop execution. Older workers, browser workers, single-window workers and workers configured only with bundle IDs skip these jobs. Without an eligible worker the job remains queued.

The check limits Relaydesk's launcher, capture and input. An approved application may itself access files, the network, embedded content or other processes. A path does not verify the binary's signature. Global input can race focus changes and X11 clients share a display. For strict isolation restrict software, filesystem access and network access inside the VM and use a separate low-privilege session per trust boundary.

**Use worker settings** retains the original behavior for existing workflows and browser tasks. Google search always uses a browser.

### Automatic discovery

Start the worker with `--desktop` to make every installed app in the [built-in catalog](catalog.py) available to Computer Use. This requires no per-app setup. The console shows the command under **Computers → Workers → View**. Preview the detected names and paths locally without credentials, network requests or app launches using the first command for your platform.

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

Discovery checks standard system installation paths on startup. Restart after adding software. The launcher can show multiple rows. Without workflow restrictions, each skill can select any detected application. App names appear in screenshots sent to OpenAI. If no supported apps are detected the worker exits before claiming jobs. System launchers, command interpreters, arbitrary shortcuts and scripts are outside this catalog. Windows Store redirection can change the foreground executable and stop the run. Keep system installation folders protected from the worker account.

### Optional explicit selection

To limit the worker to specific apps or use a trusted installation outside the catalog, declare one to six allowed apps locally using `--desktop-app NAME=TARGET`. Names are unique short ASCII labels up to 18 characters. No paths or arguments come from skill text. Examples require the listed programs to be installed. Adapt them to your machine.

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

The older `--app` option on macOS and Windows still confines input and capture to one pre-opened window. It waits five seconds for focus. Browser workers and single-window workers never opt into full-screen capture automatically.

- macOS needs [Screen Recording](https://support.apple.com/guide/mac-help/mchld6aa7d23/mac) and [Accessibility](https://support.apple.com/guide/mac-help/mh43185/mac) permission for the process hosting the worker. The worker also checks permission to post keyboard and mouse events. On macOS 27.3 a per-app Accessibility entry set to Ask First did not permit these events. Grant these rights only on a dedicated machine or account. Restart the host after changing permissions.
- Windows needs an unlocked interactive user session at the same privilege level as the target. Do not run as a Windows service or use an elevated session.
- Keep its position, size and focus stable. No human should share this desktop during execution. Changing windows or a dialog taking focus can stop the run. The operating system handles global input; focus checks cannot eliminate races.
- Each step submits one desktop, window or page PNG to the control plane for OpenAI processing. Results can contain information from this image. Keep unrelated records out of view. There are limits of 30 decisions, 8 actions per decision, and 1,000 printable characters per type action. Keyboard shortcuts, clipboard, drag, scripts and unrestricted shell execution are not supported.

## Readiness after a wake or resume

Install the current worker inside each power-managed guest and arrange for it to start in the intended user session. Keep it polling between jobs. The Host Agent manages power separately. A VM can be running while the worker is still waiting for a usable session.

Each claim poll reports one readiness value. Managed workers must report `ready` before receiving a lease. An older worker that omits this field can still serve unmanaged computers. The readiness check does not capture screenshots, launch applications, enter credentials or send window titles and executable paths.

- **Locked** means the interactive session appears locked or inactive. Unlock the dedicated session locally. Windows requires an active session and the default input desktop. A disconnected Remote Desktop session can block readiness. Linux X11 requires `/usr/bin/loginctl show-session self` to report `Active=yes` and `LockedHint=no`. Use a desktop environment that updates the lock hint and test lock and resume locally.
- **App missing** means an approved target is unavailable. With `--app`, put the approved window in front before the poll. With `--desktop` or `--desktop-app`, check that all selected targets remain installed. The launcher can start an approved app after claim.
- **Unavailable** can indicate missing dependencies, denied macOS permissions, an inaccessible display or a failed session query. Check the installation and the active user. Browser mode checks that Playwright imports and, for headed Linux, that a display variable is set. Chrome starts only after claim. Verify Chrome and skill-specific URLs separately.
- **Ready** is a point-in-time check. An app can still lose focus, need sign-in or fail to launch. Test an attended wake, lock and recovery before relying on automation. Existing runtime checks remain in effect.

## Interruptions and recovery

Create `~/.relaydesk-stop` (PowerShell `New-Item "$HOME\.relaydesk-stop" -ItemType File`, POSIX `touch ~/.relaydesk-stop`) to stop local work before the next action. Override with `--stop-file PATH`. Remove it manually when ready to restart. Ctrl+C terminates the worker. The console can also cancel a run. Heartbeats normally check every eight seconds. Network failures terminate further actions when detected. Pending I/O may take time to return. A hard shutdown may leave a lease until the console marks it uncertain. Always check for partial effects before retrying.

Run the offline checks from the repository root with `python3 -m unittest discover -s agent -p 'test_*.py'`. They mock screenshots, input and model responses. They do not certify OS permissions or window control. Validate each desktop build in a controlled environment before deployment.

For the opt-in headless Chrome checks, run `RELAYDESK_TEST_CHROME=1 .venv-agent/bin/python -m unittest agent.test_browser` on macOS/Linux. They intercept browser requests with local HTML fixtures and use mocked model decisions, with no live search or OpenAI call.
