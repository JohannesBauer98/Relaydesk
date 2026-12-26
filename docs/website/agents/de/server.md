# Nur den Server von Relaydesk v{version} installieren

{instructions}

Für eine Neuinstallation auf macOS oder Linux prüfe `python3 --version` (ab 3.9, bevorzugt 3.12), `docker info --format '{{{{.ServerVersion}}}}'` und die Option `--wait` in `docker compose up --help`. Prüfe, ob der lokale Port (Standard 8787), das Compose-Projekt und das Verzeichnis frei sind. Bei Überschneidungen anhalten. Ein OpenAI-Schlüssel ist nicht erforderlich.

Prüfe das Archiv vor dem Entpacken anhand der offiziellen [SHA-256-Prüfsummen]({release}SHA256SUMS). Bei Abweichung anhalten.

Entpacke das [Server-ZIP]({package}-source.zip) einschließlich versteckter Dateien. Prüfe im Verzeichnis mit compose.yaml, ob VERSION den Wert {version} enthält. Führe die Befehle einzeln aus und halte bei Fehlern an.

```sh
{setup}
```

Prüfe die Dienste und passe bei Bedarf den Host-Port an.

```sh
{check}
```

Erwartet werden db und app im Zustand healthy, migrate mit Exitcode 0 und die API-Antwort `{{"ok":true}}`. Andernfalls nutze die [Fehlersuche]({base}troubleshooting.md).

Bitte den Betreiber, lokal http://127.0.0.1:8787 zu öffnen, BOOTSTRAP_PASSWORD privat in .relaydesk/app.env nachzusehen, sich als admin anzumelden und unter Settings → Change password das Passwort zu ändern. Warte auf Bestätigung. Für Fernzugriff siehe [Konfiguration]({base}configuration.md). Um das neue Projekt nach Zustimmung zu pausieren, nutze `docker compose stop`. Behalte Volumes und .relaydesk/ bei.
