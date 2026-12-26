# Fehler in Relaydesk v{version} beheben

{instructions}

Ermittle den letzten erfolgreichen Schritt, Betriebssystem, Projekt und Version. Prüfe den tatsächlichen Port. Führe auf dem Server zunächst nur diese lesenden Prüfungen aus.

```sh
{check}
```

- Keine Antwort: Prüfe Docker und Portzuordnung. Erwartet werden db und app im Zustand healthy und migrate mit Exitcode 0. Bei fehlgeschlagener Migration anhalten und den Betreiber die [Diagnose]({docs}#help) privat prüfen lassen. Weder Volumes zurücksetzen noch Schlüssel neu erzeugen.
- API bereit, Anmeldung fehlgeschlagen: Prüfe HTTPS-Adresse und sichere Cookies. BOOTSTRAP_PASSWORD setzt kein bestehendes Konto zurück.
- Verbindung abgelehnt: Prüfe Adresse, Plattform und Registrierung. Ersetze abweichende Builds vollständig. Lass den Betreiber Tokens privat austauschen. Umgehe weder TLS noch erweitere App-Freigaben.
- Einrichtung unterbrochen: Prüfe den aktuellen Zustand und setze beim ersten offenen Schritt fort. Behalte Daten bei. Für eine bestätigte Pause einer Neuinstallation nutze `docker compose stop`. Wiederhole die fehlgeschlagene Prüfung und benenne offene Hindernisse.
