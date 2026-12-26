# Changelog

## 0.2.6

- Wähle bei einem Lauf, der auf [Freigabe](docs/features/approvals.md#review-and-recover) wartet, **Show screenshot**. So kannst du das letzte verfügbare Bild vor der Pause mit dem Ergebnis der Vorbereitung und den vorgeschlagenen Schritten vergleichen. Auf schmalen Bildschirmen stehen die Schritte unter dem Bild.
- Mit **Enlarge** und **Actual size** kannst du kleine Schrift lesen. **Hide** blendet das Bild aus. Jeder erfolgreiche Abruf wird im Audit-Protokoll erfasst. Beim Vergrößern wird dasselbe Bild verwendet. Der Desktop bleibt während der Prüfung reserviert.

[Upgrade und Rollback](docs/operations/operations.md#upgrade-to-v026) · Kläre beim Wechsel von v0.2.5 offene Freigaben vor dem Serverneustart und lade anschließend die Konsole neu. Es ist keine neue Datenbankmigration nötig. Aktualisiere Agenten mit v0.2.5, wenn die Versionen exakt übereinstimmen müssen.

## 0.2.5

- Ein Workflow kann für eine [verbindliche Freigabe](docs/features/approvals.md) pausieren und anschließend im selben Fenster auf demselben Rechner weiterlaufen. Der aktualisierte Agent reserviert den Desktop während der Prüfung. Lass die Sitzung entsperrt und das Fenster im Vordergrund.
- Unter **Approvals** findest du getrennte Listen für zugewiesene Entscheidungen, eigene Anfragen und fertige Ergebnisse. Prüfe die vorgeschlagenen Schritte und, falls verfügbar, den letzten Screenshot. Wer zur Prüfung eingeteilt ist, darf auch eigene Anfragen freigeben. Weise für eine unabhängige Prüfung andere Personen zu.
- Bei fehlgeschlagenen Läufen siehst du die Ursache, die letzten Schritte und Hinweise für einen neuen Versuch. Nutze den [Fehlercode](docs/integrations/openai.md#failure-codes) und die Anfrage-ID, sofern vorhanden. Prüfe vor dem Neustart, welche Änderungen die Zielanwendung bereits übernommen hat.
- Über deinen Benutzernamen änderst du dein Passwort, verwaltest die Zwei-Faktor-Authentifizierung und prüfst deine Sitzungen. Bei der lokalen Anmeldung wird der Authenticator- oder Wiederherstellungscode erst nach erfolgreicher Passwortprüfung und nur bei erforderlichem zweiten Faktor abgefragt.
- Organisationsadmins können die [Zwei-Faktor-Authentifizierung pausieren und wieder aktivieren](docs/features/identity.md#organization-wide-two-factor-authentication). Während der Pause reicht für alle lokalen Konten einschließlich der Admins das Passwort. Beim erneuten Aktivieren enden Sitzungen, die einen eingerichteten Faktor übersprungen haben. SSO bleibt unverändert.
- Auf der Website kannst du das Helpdesk-Beispiel ausprobieren und Downloads nach Plattform auswählen. Neue deutsche und englische Anleitungen erklären Docker, Konsole und Desktop-Agenten. Für KI-Assistenten gibt es versionsgebundene Einrichtungsanleitungen.

[Upgrade und Rollback](docs/operations/operations.md#upgrade-to-v025) · Kläre offene Freigaben und sichere PostgreSQL, Skill-Exporte und Konfiguration vor den Migrationen 016 und 017. Aktualisiere die Agenten. Überarbeite **alte Freigaberegeln** unter Required approval → Set up continuation. Neue Läufe mit diesen Regeln bleiben gesperrt, bis du den überarbeiteten Workflow speicherst.

## 0.2.4

- Richte für jeden Arbeitsbereich einen eigenen OpenAI-Schlüssel und ein Modell ein. Nur der erste Arbeitsbereich behält die bisherigen Einstellungen. In allen anderen ist die Einrichtung vor dem ersten Lauf erforderlich.
- **Verbinde bisher nur über Umgebungsvariablen eingerichtete Postfächer erneut** unter Triggers im jeweiligen Workflow des ersten Arbeitsbereichs. Microsoft-365- und IMAP-Verbindungen haben jetzt je Workflow eigene Zugangsdaten und Abrufstände. Bestehende gemeinsame Verbindungen bleiben aktiv. Prüfe, ob bei der Umstellung Nachrichten übersehen wurden.
- Prüfe nach einem Fehler, ob bereits Änderungen erfolgt sind, bevor du den Lauf wiederholst. Der neue Lauf beginnt von vorn, erfordert erneute Genehmigungen und kann zusätzliche API-Kosten verursachen. Linux X11 zeigt weitere Desktop-Apps an und erklärt, warum sich manche nicht freigeben lassen.
- Vergleiche [Workflow-Versionen](docs/features/workflow-versions.md) und stelle eine frühere Definition als neue, pausierte Version wieder her. Rechnerzuweisungen und Auslöser bleiben erhalten. Pro Lauf sind 1–200 Modellentscheidungen einstellbar. Aktualisierte Agenten stoppen standardmäßig nach drei identischen Zyklen.
- Durchsuche auf macOS, Windows und Linux X11 alle unterstützten Apps und erlaube bis zu 64 pro verwaltetem Profil. Der Agent prüft Fensterwechsel nach Klicks und Tastenkürzeln. Kontrolliere lokale Freigaben vor der Rückkehr zu einem älteren Agenten.
- Richte Single Sign-on in der Konsole ein, schütze lokale Konten mit einer Authenticator-App und widerrufe Sitzungen. Sitzungen enden standardmäßig nach 30 Minuten Inaktivität. Die [Kontoverwaltung](docs/features/identity.md) unterstützt Zugriffsprüfungen, das Zurücksetzen von Passwörtern und die Deaktivierung über den Verzeichnisdienst.
- Benenne Arbeitsbereiche um, ohne ihre Links zu ändern. Die Konsole führt Administratoren durch die Ersteinrichtung und die Host-Registrierung. Mitglieder ohne Adminrechte sehen anstelle eines unvollständigen Workflow-Diagramms die Lauflimits und die Verfügbarkeit der Rechner.
- Lege über die [Servereinstellungen](docs/operations/controls.md) die Warteschlangenlänge, parallele Läufe und Reservierungen je Modellentscheidung fest. Verfolge Anfragen und Läufe über [lokale Diagnoseprotokolle](docs/operations/diagnostics.md) unabhängig vom Audit-Protokoll.
- Passe eigene Build-Pfade an die neue Verzeichnisstruktur an. Betreiber können für fertige Agentenpakete Signaturen verlangen. Als Ersatz bleiben Quellcode-ZIPs verfügbar. Über das optionale macOS-Release-Verzeichnis werden nur Pakete für Apple Silicon bereitgestellt.

[Upgrade und Rollback](docs/operations/operations.md#upgrade-to-v024) · Sichere PostgreSQL, die Skill-Exporte und den ursprünglichen Speicherschlüssel vor den Migrationen 008–015. Aktualisiere Server und Agenten gemeinsam.

## 0.2.3

- Bei überlappenden macOS-Fenstern erkennt der Agent das aktive Fenster anhand des Tastaturfokus und der Fensterposition. Verdecken Vorschläge das Ziel, prüft er weiterhin die Zeigerposition.
- Nach einem Tastenkürzel wartet der Agent, bis das neue Fenster stabil ist. Bestehende und fremde Fenster bleiben geschützt. Bei einer Zeitüberschreitung nennt er den letzten erkannten Zustand.
- Bei einem kurzen Fokuswechsel wartet der Agent vor der nächsten Aufnahme desselben Fensters. Zusätzliche Eingaben oder Berechtigungen sind nicht nötig.

[Upgrade und Rollback](docs/operations/operations.md#upgrade-to-v023)

## 0.2.2

- FastAPI wurde auf 0.162.5, Uvicorn auf 0.54.0, HTTPX auf 0.29.0 und Psycopg auf 3.3.10 aktualisiert.
- Bei fehlgeschlagenen Anfragen enthält das Audit-Protokoll die vollständige Routenvorlage einschließlich des Arbeitsbereichs. Tests prüfen die Anfrageschemas der Agenten über die Routenkontexte von FastAPI.
- Datenbankschema und Agentenprotokoll bleiben gegenüber 0.2.1 unverändert.

[Upgrade und Rollback](docs/operations/operations.md#upgrade-to-v022)

## 0.2.1

- Relaydesk prüft die Kompatibilität, bevor es eine Registrierung speichert. Die Einstellungen zeigen Server- und Agentenversionen. Workflow-Ansichten unterscheiden erreichbare und einsatzbereite Rechner.
- Downloads lassen sich direkt aus der Systemübersicht öffnen. Belegte Rechner, blockierte Desktops und Rechner mit unpassenden App-Freigaben zählen nicht als einsatzbereit. Aufträge können trotzdem in die Warteschlange.
- Die Rechnerübersicht zeigt Desktop-Status und Kompatibilität. Bei blockierten Desktops wartet Relaydesk auch ohne Energieverwaltung, bis der Zugriff wieder möglich ist.
- Die Anleitung führt gemeinsam durch die Einrichtung von App und CLI. Erstelle die Agenten neu, damit sie ihre Version melden, und ergänze die Versionsdaten vorgefertigter Downloads.
- Die deutsche und englische Website übernehmen die Version aus VERSION. Die Release-Prüfung umfasst alle fünf Quellarchive und beide Prüfsummendateien.

[Upgrade und Rollback](docs/operations/operations.md#upgrade-to-v021)

## 0.2.0

- Richte Arbeitsbereiche, Rollen und Gruppenzuordnungen ein. Im Audit-Protokoll siehst du Zugriffe und Entscheidungen.
- Starte Computer-Use-Workflows per CLI oder mit nativen Testversionen. Gib lokal einzelne Apps oder ausdrücklich den gesamten Desktop frei.
- Bearbeite und sortiere Schritte, ohne die Auslöser des Workflows zu verlieren. Du kannst Rechnerregistrierungen ändern oder stilllegen, Aktionen und OpenAI-Anfragen im Verlauf verfolgen und Audit-Ereignisse exportieren.
- Verlange vor einer separaten Desktop-Aufgabe oder Simulation eine [Entscheidung](docs/features/approvals.md). Die Prüfung nach Abschluss bleibt verfügbar.
- Bei freigegebenen Aufträgen bleibt der Vorbereitungsvorschlag getrennt vom Ergebnis. Nach einem Modellfehler erscheint er nicht mehr als Endergebnis. Für beide Phasen zusammen gelten maximal 30 Entscheidungen.
- Verwalte Modell und Schlüssel in den Einstellungen, prüfe geschätzte Kosten und richte mehrere Postfächer sowie die optionale Energieverwaltung ein.
- FastAPI, Starlette und Pillow wurden aktualisiert. Verwende Python 3.12 für Agenten und prüfe die [Abhängigkeiten](SECURITY.md).

**Upgrade von 0.1.0** — Browser-Worker und die integrierte Google-Suche entfallen. Die Migration pausiert betroffene Suchworkflows und storniert ihre wartenden Aufträge. Prüfe bestehende Zuweisungen, bevor du einen Desktop-Worker verbindest. Sichere PostgreSQL, lass laufende Aufträge abschließen und lies die Hinweise zu [Migration und Rollback](docs/operations/operations.md#upgrade-from-v010-to-v020) und zur [Wiederherstellung von Freigaben](docs/features/approvals.md#upgrade-and-rollback). Erstelle die Agenten neu und gib Apps lokal erneut frei.

## 0.1.0

- Erste Version mit Git-Tag.
