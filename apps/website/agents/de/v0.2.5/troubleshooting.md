# Fehler in Relaydesk v0.2.5 beheben

Kläre Zielrechner, installierte Version und Auftrag. Erkläre den Plan und frage vor Änderungen nach. Fehlt der Zugriff oder die Zustimmung, beschreibe den nächsten lokalen Schritt und warte. Lies und erfrage weder Geheimnisse noch Inhalte von Umgebungsdateien, Screenshots oder Rohprotokolle. Pausiere während der lokalen Eingabe von Zugangsdaten. Starte weder die Abfrage der Warteschlange noch Workflows oder kostenpflichtige Aufrufe. Trenne geprüfte Ergebnisse von offenen Schritten.

Ermittle den letzten erfolgreichen Schritt, Betriebssystem, Projekt und Version. Prüfe den tatsächlichen Port. Führe auf dem Server zunächst nur diese lesenden Prüfungen aus.

```sh
docker compose ps -a
curl -fsS http://127.0.0.1:8787/api/health
```

- Keine Antwort: Prüfe Docker und Portzuordnung. Erwartet werden db und app im Zustand healthy und migrate mit Exitcode 0. Bei fehlgeschlagener Migration anhalten und den Betreiber die [Diagnose](https://www.relaydesk.johannes-bauer.dev/docs/#help) privat prüfen lassen. Weder Volumes zurücksetzen noch Schlüssel neu erzeugen.
- API bereit, Anmeldung fehlgeschlagen: Prüfe HTTPS-Adresse und sichere Cookies. BOOTSTRAP_PASSWORD setzt kein bestehendes Konto zurück.
- Verbindung abgelehnt: Prüfe Adresse, Plattform und Registrierung. Ersetze abweichende Builds vollständig. Lass den Betreiber Tokens privat austauschen. Umgehe weder TLS noch erweitere App-Freigaben.
- Einrichtung unterbrochen: Prüfe den aktuellen Zustand und setze beim ersten offenen Schritt fort. Behalte Daten bei. Für eine bestätigte Pause einer Neuinstallation nutze `docker compose stop`. Wiederhole die fehlgeschlagene Prüfung und benenne offene Hindernisse.
