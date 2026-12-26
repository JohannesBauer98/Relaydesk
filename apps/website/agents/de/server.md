# Nur den Server von Relaydesk v0.2.4 installieren

Kläre Zielrechner, installierte Version und Auftrag. Erkläre den Plan und frage vor Änderungen nach. Fehlt der Zugriff oder die Zustimmung, beschreibe den nächsten lokalen Schritt und warte. Lies und erfrage weder Geheimnisse noch Inhalte von Umgebungsdateien, Screenshots oder Rohprotokolle. Pausiere während der lokalen Eingabe von Zugangsdaten. Starte weder die Abfrage der Warteschlange noch Workflows oder kostenpflichtige Aufrufe. Trenne geprüfte Ergebnisse von offenen Schritten.

Für eine Neuinstallation auf macOS oder Linux prüfe `python3 --version` (ab 3.9, bevorzugt 3.12), `docker info --format '{{.ServerVersion}}'` und die Option `--wait` in `docker compose up --help`. Prüfe, ob der lokale Port (Standard 8787), das Compose-Projekt und das Verzeichnis frei sind. Bei Überschneidungen anhalten. Ein OpenAI-Schlüssel ist nicht erforderlich.

Prüfe das Archiv vor dem Entpacken anhand der offiziellen [SHA-256-Prüfsummen](https://github.com/JohannesBauer98/Relaydesk/releases/download/v0.2.4/SHA256SUMS). Bei Abweichung anhalten.

Entpacke das [Server-ZIP](https://github.com/JohannesBauer98/Relaydesk/releases/download/v0.2.4/Relaydesk-v0.2.4-source.zip) einschließlich versteckter Dateien. Prüfe im Verzeichnis mit compose.yaml, ob VERSION den Wert 0.2.4 enthält. Führe die Befehle einzeln aus und halte bei Fehlern an.

```sh
docker compose version
python3 scripts/init.py
docker compose up --build -d --wait
```

Prüfe die Dienste und passe bei Bedarf den Host-Port an.

```sh
docker compose ps -a
curl -fsS http://127.0.0.1:8787/api/health
```

Erwartet werden db und app im Zustand healthy, migrate mit Exitcode 0 und die API-Antwort `{"ok":true}`. Andernfalls nutze die [Fehlersuche](https://www.relaydesk.johannes-bauer.dev/agents/de/v0.2.4/troubleshooting.md).

Bitte den Betreiber, lokal http://127.0.0.1:8787 zu öffnen, BOOTSTRAP_PASSWORD privat in .relaydesk/app.env nachzusehen, sich als admin anzumelden und unter Settings → Change password das Passwort zu ändern. Warte auf Bestätigung. Für Fernzugriff siehe [Konfiguration](https://www.relaydesk.johannes-bauer.dev/agents/de/v0.2.4/configuration.md). Um das neue Projekt nach Zustimmung zu pausieren, nutze `docker compose stop`. Behalte Volumes und .relaydesk/ bei.
