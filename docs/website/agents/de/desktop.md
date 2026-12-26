# Desktop-Agent für Relaydesk v{version} verbinden

{instructions}

Voraussetzungen sind ein erreichbarer Server derselben Version und ein separates, entsperrtes Standardkonto mit einem Bildschirm. Verwende lokal http://127.0.0.1:8787 oder auf anderen Rechnern eine vertrauenswürdige HTTPS-Adresse ohne Unterpfad. Bitte den Betreiber, unter Computers → Add computer das tatsächliche Betriebssystem auszuwählen und das einmal angezeigte Token privat aufzubewahren. Nutze eine vorhandene Registrierung weiter.

Prüfe das Archiv vor dem Entpacken anhand der offiziellen [SHA-256-Prüfsummen]({release}SHA256SUMS-agents). Bei Abweichung anhalten.

Wähle eine Plattform. Verwende ein geprüftes Paket derselben Version oder entpacke das passende Quellarchiv auf dem Desktop in ein neues Verzeichnis mit Python 3.12. Führe dort nur den passenden Block aus. Halte bei Fehlern an.

## macOS ab 13

[macOS-Quellcode]({package}-macos-source.zip). Die Xcode-Kommandozeilenwerkzeuge sind erforderlich.

```sh
{worker}
{macos}
```

Öffne dist/Relaydesk Agent.app. Bitte den Betreiber, Bedienungshilfen und Bildschirmaufnahme lokal zu erlauben. Beende und öffne die App erneut.

## Windows x64

[Windows-Quellcode]({package}-windows-source.zip). Erforderlich sind das .NET 8 SDK und PowerShell.

```powershell
{windows}
```

Lasse dist/Relaydesk zusammen und öffne Relaydesk.exe ohne erhöhte Rechte.

## Linux X11

[Linux-Quellcode]({package}-linux-source.zip). Erforderlich sind lokales X11, logind, XTEST, Composite, EWMH, D-Bus und ein entsperrter Secret-Service-Schlüsselbund. Wayland wird nicht unterstützt. Prüfe die [Distributionspakete]({docs}#agent-linux). Der letzte Befehl öffnet die Oberfläche.

```sh
{worker}
{linux}
```

## Verbindung ohne Auftragsannahme prüfen

Für die [CLI-Alternative]({docs}#agent-cli) nutze eine private Token-Datei und das dokumentierte lokale Inventar. Starte den Worker nicht zum Verbindungstest.

Lass den Betreiber Adresse und Token privat in der App eingeben. Wähle App access → Selected apps und dann Verify and save. Die Prüfung bestätigt Token, Plattform und Version ohne Auftragsannahme. Gib nur vereinbarte Apps frei. Bei Ablehnung die Einschränkungen beibehalten und die [Fehlersuche]({base}troubleshooting.md) nutzen. Bis zur Prüfung der Warteschlange bleibt der Agent gestoppt. Pro Registrierung nur ein Worker.
