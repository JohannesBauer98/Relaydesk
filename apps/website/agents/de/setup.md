# Relaydesk v0.2.4 vollständig einrichten

Kläre Zielrechner, installierte Version und Auftrag. Erkläre den Plan und frage vor Änderungen nach. Fehlt der Zugriff oder die Zustimmung, beschreibe den nächsten lokalen Schritt und warte. Lies und erfrage weder Geheimnisse noch Inhalte von Umgebungsdateien, Screenshots oder Rohprotokolle. Pausiere während der lokalen Eingabe von Zugangsdaten. Starte weder die Abfrage der Warteschlange noch Workflows oder kostenpflichtige Aufrufe. Trenne geprüfte Ergebnisse von offenen Schritten.

1. Kläre, ob Server und Desktop auf demselben Rechner laufen. Prüfe beide Betriebssysteme. Bei vorhandener Installation vor Upgrade oder Neuinitialisierung anhalten. Prüfe Version und [Datensicherung](https://www.relaydesk.johannes-bauer.dev/docs/#updates).
2. Folge der [Serverinstallation](https://www.relaydesk.johannes-bauer.dev/agents/de/v0.2.4/server.md) auf dem Docker-Host. Fahre erst fort, wenn die API bereit ist und der Betreiber den Passwortwechsel bestätigt hat.
3. Prüfe die [Konfiguration](https://www.relaydesk.johannes-bauer.dev/agents/de/v0.2.4/configuration.md). Für einen separaten Desktop muss vor der Registrierung eine vertrauenswürdige HTTPS-Adresse von dort erreichbar sein.
4. Folge der [Desktop-Einrichtung](https://www.relaydesk.johannes-bauer.dev/agents/de/v0.2.4/desktop.md) auf dem Zielrechner. Prüfe die Registrierung und die vereinbarten App-Freigaben bei gestopptem Agenten.
5. Fasse Serverstatus, Anmeldung, Verbindungsprüfung, freigegebene Apps und offene Berechtigungen zusammen. Die Verbindungsprüfung testet keinen echten Workflow. Bei Fehlern am betroffenen Schritt anhalten und die [Fehlersuche](https://www.relaydesk.johannes-bauer.dev/agents/de/v0.2.4/troubleshooting.md) nutzen.
