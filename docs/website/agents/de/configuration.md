# Relaydesk v{version} konfigurieren

{instructions}

1. Kläre die gewünschte Einstellung und das Compose-Projekt. Vereinbare vor dem Neuerstellen der Container ein Wartungsfenster. Lass den Betreiber die Datenbank und getrennt davon alle drei privaten Dateien in .relaydesk/ sichern. Bewahre OPENAI_STORAGE_KEY auf. Siehe [Datensicherung]({docs}#updates).
2. Behalte die lokale Bindung bei. Bei einem Portkonflikt setze RELAYDESK_PORT in der optionalen .env neben compose.yaml auf einen freien Port, etwa 8888. Behalte andere Einstellungen bei. Shell-Werte haben Vorrang. Exportiere bei eigenem RELAYDESK_CONFIG dasselbe Verzeichnis für Initialisierung und Compose. Gib die aufgelöste Compose-Konfiguration nie aus.
3. Für entfernte Desktops sind ein vertrauenswürdiger [HTTPS-Reverse-Proxy]({docs}#access) und dauerhaft COOKIE_SECURE=true erforderlich. PostgreSQL bleibt intern. Lass den Betreiber einen optionalen Modellschlüssel nur unter Settings → OpenAI eintragen. Erkläre vor der Modellnutzung die Übertragung von Screenshots und die API-Kosten.
4. Wende bestätigte Compose-Änderungen mit `docker compose up -d --wait` an. Prüfe `docker compose ps -a` und `curl -fsS http://127.0.0.1:8888/api/health` mit dem gewählten Port. Erwartet wird `{{"ok":true}}`. Prüfe die Anmeldung an der vorgesehenen Adresse und aktualisiere betroffene Desktop-Adressen. Bei Fehlern nach Zustimmung die bisherigen Einstellungen wiederherstellen und erneut prüfen. Siehe [Fehlersuche]({base}troubleshooting.md).
