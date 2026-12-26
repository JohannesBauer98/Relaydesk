# Desktop-Agent für Relaydesk v0.2.4 verbinden

Kläre Zielrechner, installierte Version und Auftrag. Erkläre den Plan und frage vor Änderungen nach. Fehlt der Zugriff oder die Zustimmung, beschreibe den nächsten lokalen Schritt und warte. Lies und erfrage weder Geheimnisse noch Inhalte von Umgebungsdateien, Screenshots oder Rohprotokolle. Pausiere während der lokalen Eingabe von Zugangsdaten. Starte weder die Abfrage der Warteschlange noch Workflows oder kostenpflichtige Aufrufe. Trenne geprüfte Ergebnisse von offenen Schritten.

Voraussetzungen sind ein erreichbarer Server derselben Version und ein separates, entsperrtes Standardkonto mit einem Bildschirm. Verwende lokal http://127.0.0.1:8787 oder auf anderen Rechnern eine vertrauenswürdige HTTPS-Adresse ohne Unterpfad. Bitte den Betreiber, unter Computers → Add computer das tatsächliche Betriebssystem auszuwählen und das einmal angezeigte Token privat aufzubewahren. Nutze eine vorhandene Registrierung weiter.

Prüfe das Archiv vor dem Entpacken anhand der offiziellen [SHA-256-Prüfsummen](https://github.com/JohannesBauer98/Relaydesk/releases/download/v0.2.4/SHA256SUMS-agents). Bei Abweichung anhalten.

Wähle eine Plattform. Verwende ein geprüftes Paket derselben Version oder entpacke das passende Quellarchiv auf dem Desktop in ein neues Verzeichnis mit Python 3.12. Führe dort nur den passenden Block aus. Halte bei Fehlern an.

## macOS ab 13

[macOS-Quellcode](https://github.com/JohannesBauer98/Relaydesk/releases/download/v0.2.4/Relaydesk-v0.2.4-macos-source.zip). Die Xcode-Kommandozeilenwerkzeuge sind erforderlich.

```sh
python3.12 -m venv .venv-agent
.venv-agent/bin/python -m pip install -r apps/agent/requirements/gui.txt
.venv-agent/bin/python scripts/build/build_worker.py
apps/agent/native/macos/check.sh
apps/agent/native/macos/build.sh dist/relaydesk-worker dist
codesign --verify --deep --strict --verbose "dist/Relaydesk Agent.app"
```

Öffne dist/Relaydesk Agent.app. Bitte den Betreiber, Bedienungshilfen und Bildschirmaufnahme lokal zu erlauben. Beende und öffne die App erneut.

## Windows x64

[Windows-Quellcode](https://github.com/JohannesBauer98/Relaydesk/releases/download/v0.2.4/Relaydesk-v0.2.4-windows-source.zip). Erforderlich sind das .NET 8 SDK und PowerShell.

```powershell
py -3.12 -m venv .venv-agent
.venv-agent\Scripts\python.exe -m pip install -r apps/agent/requirements/gui.txt
.venv-agent\Scripts\python.exe scripts/build/build_worker.py
dotnet run --project apps/agent/native/windows/tests/ProtocolTests.csproj
dotnet publish apps/agent/native/windows/Relaydesk.csproj -c Release -r win-x64 --self-contained true -o dist/Relaydesk
Copy-Item dist/relaydesk-worker dist/Relaydesk/worker -Recurse
```

Lasse dist/Relaydesk zusammen und öffne Relaydesk.exe ohne erhöhte Rechte.

## Linux X11

[Linux-Quellcode](https://github.com/JohannesBauer98/Relaydesk/releases/download/v0.2.4/Relaydesk-v0.2.4-linux-source.zip). Erforderlich sind lokales X11, logind, XTEST, Composite, EWMH, D-Bus und ein entsperrter Secret-Service-Schlüsselbund. Wayland wird nicht unterstützt. Prüfe die [Distributionspakete](https://www.relaydesk.johannes-bauer.dev/docs/#agent-linux). Der letzte Befehl öffnet die Oberfläche.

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

## Verbindung ohne Auftragsannahme prüfen

Für die [CLI-Alternative](https://www.relaydesk.johannes-bauer.dev/docs/#agent-cli) nutze eine private Token-Datei und das dokumentierte lokale Inventar. Starte den Worker nicht zum Verbindungstest.

Lass den Betreiber Adresse und Token privat in der App eingeben. Wähle App access → Selected apps und dann Verify and save. Die Prüfung bestätigt Token, Plattform und Version ohne Auftragsannahme. Gib nur vereinbarte Apps frei. Bei Ablehnung die Einschränkungen beibehalten und die [Fehlersuche](https://www.relaydesk.johannes-bauer.dev/agents/de/v0.2.4/troubleshooting.md) nutzen. Bis zur Prüfung der Warteschlange bleibt der Agent gestoppt. Pro Registrierung nur ein Worker.
