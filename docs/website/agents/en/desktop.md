# Connect a Relaydesk v{version} desktop agent

{instructions}

Require a healthy matching server and a dedicated, unlocked standard account with one display. Use http://127.0.0.1:8787 on the same host or a trusted HTTPS origin without a path elsewhere. Ask the operator to use Computers → Add computer, choose the actual OS and store the one-time token privately. Reuse an existing registration when available.

Check the archive against the official [SHA-256 checksums]({release}SHA256SUMS-agents) before extraction. Stop on mismatch.

Choose one platform. Use a verified matching build or extract the corresponding source ZIP in a fresh directory on the desktop with Python 3.12. Run only the matching block from that directory. Stop on any failure.

## macOS 13+

[macOS source]({package}-macos-source.zip). Require Xcode command line tools.

```sh
{worker}
{macos}
```

Open dist/Relaydesk Agent.app. Have the operator grant Accessibility and Screen Recording locally, then quit and reopen the app.

## Windows x64

[Windows source]({package}-windows-source.zip). Require .NET 8 SDK and PowerShell.

```powershell
{windows}
```

Keep dist/Relaydesk together and open Relaydesk.exe without elevation.

## Linux X11

[Linux source]({package}-linux-source.zip). Require local X11, logind, XTEST, Composite, EWMH, D-Bus and an unlocked Secret Service keyring. Wayland is unsupported. Check [distribution prerequisites]({docs}#agent-linux). The last command opens the interface.

```sh
{worker}
{linux}
```

## Verify without taking work

For the [CLI alternative]({docs}#agent-cli), use a private token file and the documented local inventory. Do not start the worker as a connection test.

In the native app have the operator enter the origin and token privately. Choose App access → Selected apps, then Verify and save. Expect token, platform and version verification without taking work. Allow only agreed applications. On denial leave access restricted and follow [troubleshooting]({base}troubleshooting.md). Leave the agent stopped until the operator reviews the queue. Only one worker per registration.
