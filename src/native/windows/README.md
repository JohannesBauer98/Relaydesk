# Relaydesk for Windows

Build the WPF app on Windows x64 with .NET 8 SDK and Python 3.12. Run these PowerShell commands from the repository root in a clean checkout.

```powershell
py -3.12 -m venv .venv-agent
.venv-agent\Scripts\python.exe -m pip install -r src/agent/requirements-gui.txt
.venv-agent\Scripts\python.exe scripts/build_worker.py
dotnet run --project src/native/windows/tests/ProtocolTests.csproj
dotnet publish src/native/windows/Relaydesk.csproj -c Release -r win-x64 --self-contained true -o dist/Relaydesk
Copy-Item dist/relaydesk-worker dist/Relaydesk/worker -Recurse
```

Keep the entire `dist/Relaydesk` folder together in a protected installation directory. Launch `Relaydesk.exe` without elevation. Verify and save the profile, then explicitly start the agent. Select Managed desktop apps for console approval or Desktop apps for direct control and full-screen capture. Stop the worker and verify and save again to change mode. Starting Desktop apps clears managed approvals. During jobs screenshots go to the server and OpenAI. Use a dedicated test account without sensitive content. A blank token reuses the saved credential only for the same console. Closing the window hides it. Use Background activity to show or hide the taskbar and notification icons independently. Double-click the notification icon or run Relaydesk.exe again in the same session to reopen the window. Stop or quit from the window or tray menu.

Sign-in startup registers the executable with `--login` under the current user's Run key. Windows startup policy may prevent launch. Disable it before moving or deleting the folder. Forget removes the saved profile from Windows Credential Manager. Revoke the registration separately in the console.

For a sample screenshot on Windows, run the command below. This mode skips startup registration, credentials and worker execution.

```powershell
Start-Process -Wait -PassThru dist/Relaydesk/Relaydesk.exe -ArgumentList '--screenshot', 'sample.png'
```

Before distribution, verify the packaged worker in a dedicated Windows test account. Check that a second launch restores the same window with both icons hidden, the sign-in option survives logout, the saved profile loads without revealing a token, locked sessions block desktop work, stopping releases the worker and forgetting removes the credential. The offline protocol tests and cross-build do not validate WPF rendering or live Windows APIs.
