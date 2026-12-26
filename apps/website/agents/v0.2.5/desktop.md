# Connect a Relaydesk v0.2.5 desktop agent

Confirm the target machine, installed version and requested scope. Explain the plan and ask before changes. If access or permission is missing, give the operator the next local step and wait. Never read or request secrets, environment file contents, screenshots or raw logs. Pause while the operator enters credentials locally. Do not start polling, run workflows or make paid calls. Report verified results separately from pending steps.

Require a healthy matching server and a dedicated, unlocked standard account with one display. Use http://127.0.0.1:8787 on the same host or a trusted HTTPS origin without a path elsewhere. Ask the operator to use Computers → Add computer, choose the actual OS and store the one-time token privately. Reuse an existing registration when available.

Check the archive against the official [SHA-256 checksums](https://github.com/JohannesBauer98/Relaydesk/releases/download/v0.2.5/SHA256SUMS-agents) before extraction. Stop on mismatch.

Choose one platform. Use a verified matching build or extract the corresponding source ZIP in a fresh directory on the desktop with Python 3.12. Run only the matching block from that directory. Stop on any failure.

## macOS 13+

[macOS source](https://github.com/JohannesBauer98/Relaydesk/releases/download/v0.2.5/Relaydesk-v0.2.5-macos-source.zip). Require Xcode command line tools.

```sh
python3.12 -m venv .venv-agent
.venv-agent/bin/python -m pip install -r apps/agent/requirements/gui.txt
.venv-agent/bin/python scripts/build/build_worker.py
apps/agent/native/macos/check.sh
apps/agent/native/macos/build.sh dist/relaydesk-worker dist
codesign --verify --deep --strict --verbose "dist/Relaydesk Agent.app"
```

Open dist/Relaydesk Agent.app. Have the operator grant Accessibility and Screen Recording locally, then quit and reopen the app.

## Windows x64

[Windows source](https://github.com/JohannesBauer98/Relaydesk/releases/download/v0.2.5/Relaydesk-v0.2.5-windows-source.zip). Require .NET 8 SDK and PowerShell.

```powershell
py -3.12 -m venv .venv-agent
.venv-agent\Scripts\python.exe -m pip install -r apps/agent/requirements/gui.txt
.venv-agent\Scripts\python.exe scripts/build/build_worker.py
dotnet run --project apps/agent/native/windows/tests/ProtocolTests.csproj
dotnet publish apps/agent/native/windows/Relaydesk.csproj -c Release -r win-x64 --self-contained true -o dist/Relaydesk
Copy-Item dist/relaydesk-worker dist/Relaydesk/worker -Recurse
```

Keep dist/Relaydesk together and open Relaydesk.exe without elevation.

## Linux X11

[Linux source](https://github.com/JohannesBauer98/Relaydesk/releases/download/v0.2.5/Relaydesk-v0.2.5-linux-source.zip). Require local X11, logind, XTEST, Composite, EWMH, D-Bus and an unlocked Secret Service keyring. Wayland is unsupported. Check [distribution prerequisites](https://www.relaydesk.johannes-bauer.dev/en/docs/#agent-linux). The last command opens the interface.

```sh
python3.12 -m venv .venv-agent
.venv-agent/bin/python -m pip install -r apps/agent/requirements/gui.txt
.venv-agent/bin/python scripts/build/build_worker.py
mkdir dist/Relaydesk
cp apps/agent/native/linux/relaydesk-agent apps/agent/native/linux/login.py dist/Relaydesk/
mkdir dist/Relaydesk/branding
cp apps/agent/native/branding/waypoints.png apps/console/vendor/LUCIDE-LICENSE.txt dist/Relaydesk/branding/
mv dist/relaydesk-worker dist/Relaydesk/worker
dist/Relaydesk/relaydesk-agent
```

## Verify without taking work

For the [CLI alternative](https://www.relaydesk.johannes-bauer.dev/en/docs/#agent-cli), use a private token file and the documented local inventory. Do not start the worker as a connection test.

In the native app have the operator enter the origin and token privately. Choose App access → Selected apps, then Verify and save. Expect token, platform and version verification without taking work. Allow only agreed applications. On denial leave access restricted and follow [troubleshooting](https://www.relaydesk.johannes-bauer.dev/agents/v0.2.5/troubleshooting.md). Leave the agent stopped until the operator reviews the queue. Only one worker per registration.
