# Relaydesk machine worker

Run the worker on the registered Mac, Windows PC or VM, separately from the Docker control plane. It opens outbound requests to the console. It never needs a local web server, a Docker socket, an OpenAI key or an administrator account. Use one worker and unique token per isolated session. Do not copy tokens into VM templates.

## Set local permissions

Register just the name and operating system. The worker uses Chrome by default. Supply an approved HTTPS page with `--start-url` for Computer Use, or use `--app` for a native session on macOS or Windows. Stop the worker before changing targets and check the assigned workflows first. Skills cannot expand local permissions.

- **Browser** launches a new, temporary Google Chrome profile per job. It operates the page, without accessing the operator's signed-in Chrome tabs. This works with Chrome installed on macOS, Windows, and Linux. A desktop session is optional when using `--headless`.
- **Desktop** is an experimental interactive worker for macOS or Windows. Approve a single app by bundle ID or executable name. Pre-open and sign into a dedicated test app. The worker does not boot the computer, unlock the session, handle MFA or launch arbitrary applications. Never authorize a terminal, system settings, file manager, password manager or another general-purpose command surface.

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

For native macOS install `agent/requirements-desktop.txt` instead. For Windows in PowerShell:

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

For native desktop mode first choose an empty, nonsensitive test window. Example commands:

```sh
.venv-agent/bin/python -m agent --app com.apple.TextEdit --token-file .relaydesk/agent.token
```

```powershell
.venv-agent\Scripts\python.exe -m agent --app notepad.exe --token-file .relaydesk\agent.token
```

- macOS needs [Screen Recording](https://support.apple.com/guide/mac-help/mchld6aa7d23/mac) and [Accessibility](https://support.apple.com/guide/mac-help/mh43185/mac) permission for the process hosting the worker. Grant these only on the dedicated machine or account. Restart the host after changing permissions.
- Windows needs an unlocked interactive user session at the same privilege level as the target. Do not run as a Windows service or use an elevated session.
- The worker waits five seconds after claim for the target to be in front. Keep its position, size and focus stable. No human should share this desktop during execution. Changing windows or a dialog taking focus can stop the run. The operating system handles global input; focus checks cannot eliminate races.
- Each step submits one window or page PNG to the control plane for OpenAI processing. Results can contain information from this image. Keep unrelated records out of view. There are limits of 30 decisions, 8 actions per decision, and 1,000 printable characters per type action. Keyboard shortcuts, clipboard, drag, scripts and unrestricted shell execution are not supported.

## Interruptions and recovery

Create `~/.relaydesk-stop` (PowerShell `New-Item "$HOME\.relaydesk-stop" -ItemType File`, POSIX `touch ~/.relaydesk-stop`) to stop local work before the next action. Override with `--stop-file PATH`. Remove it manually when ready to restart. Ctrl+C terminates the worker. The console can also cancel a run. Heartbeats normally check every eight seconds. Network failures terminate further actions when detected. Pending I/O may take time to return. A hard shutdown may leave a lease until the console marks it uncertain. Always check for partial effects before retrying.

Run the offline checks from the repository root with `python3 -m unittest discover -s agent -p 'test_*.py'`. They mock screenshots, input and model responses. They do not certify OS permissions or window control. Validate each desktop build in a controlled environment before deployment.

For the opt-in headless Chrome checks, run `RELAYDESK_TEST_CHROME=1 .venv-agent/bin/python -m unittest agent.test_browser` on macOS/Linux. They intercept browser requests with local HTML fixtures and use mocked model decisions, with no live search or OpenAI call.
