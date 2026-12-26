# Relaydesk v{version} vollständig einrichten

{instructions}

1. Kläre, ob Server und Desktop auf demselben Rechner laufen. Prüfe beide Betriebssysteme. Bei vorhandener Installation vor Upgrade oder Neuinitialisierung anhalten. Prüfe Version und [Datensicherung]({docs}#updates).
2. Folge der [Serverinstallation]({base}server.md) auf dem Docker-Host. Fahre erst fort, wenn die API bereit ist und der Betreiber den Passwortwechsel bestätigt hat.
3. Prüfe die [Konfiguration]({base}configuration.md). Für einen separaten Desktop muss vor der Registrierung eine vertrauenswürdige HTTPS-Adresse von dort erreichbar sein.
4. Folge der [Desktop-Einrichtung]({base}desktop.md) auf dem Zielrechner. Prüfe die Registrierung und die vereinbarten App-Freigaben bei gestopptem Agenten.
5. Fasse Serverstatus, Anmeldung, Verbindungsprüfung, freigegebene Apps und offene Berechtigungen zusammen. Die Verbindungsprüfung testet keinen echten Workflow. Bei Fehlern am betroffenen Schritt anhalten und die [Fehlersuche]({base}troubleshooting.md) nutzen.
