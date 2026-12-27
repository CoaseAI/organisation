# Sicherheitsrichtlinie der Firma (v0.1, zwei Seiten)

Geltung: alle Personen, Agenten und Geräte, die für coaseAI arbeiten.
1. **Identität:** Jede Person und jeder Agent hat ein eigenes Konto. Keine geteilten Zugänge. MFA überall, Hardware-Schlüssel für Gruender und Admin-Rollen.
2. **Mindestrechte:** Rechte werden je Mandat vergeben und quartalsweise geprüft. Agenten bekommen nie Zahlungs-, Versand- oder Löschrechte. Einzige Ausnahme: Umsetzer mit Code (Profil `umsetzung_code`) löschen Dateien im Arbeitsordner ihrer eigenen Story, `werkstatt/<Story>/`; die Grenze setzt der Guard durch (Eintrag 125).
3. **Geräte:** Verschlüsselte Datenträger, automatische Updates, Bildschirmsperre, keine Kundendaten auf privaten Geräten.
4. **Schlüssel und Geheimnisse:** Nur in KMS/HSM/Vault/Secrets Manager. Nie im Code, nie im Chat, nie per E-Mail. Rotation 90 Tage (Zertifikate), jährlich (Signierschlüssel) oder bei Verdacht.
5. **Kundendaten:** Nur der Konnektor verarbeitet Nutzdaten. Agenten sehen Logs und Kennzahlen. Zugriff auf Pilot-Accounts wird protokolliert und wöchentlich gesichtet.
6. **Entwicklung:** Branch-Schutz, Review durch einen Menschen, Secret-Scan, Abhängigkeits-Scan, reproduzierbare Builds, signierte Images.
7. **Backups:** Repos gespiegelt; Object-Lock-Speicher für Logs und Belege; Wiederherstellung quartalsweise getestet.
8. **Vorfälle:** Erkennung → Eindämmung (Kill-Switch) → Bericht binnen 24 h an betroffene Kunden → Nachbereitung mit Maßnahmen. Vorlage `templates/incident.md`.
9. **Subprozessoren:** AWS (eu-central-1), Anthropic über Bedrock, GitHub, Werkzeuganbieter laut Liste; Änderungen werden Kunden mitgeteilt.
10. **Prüfung:** Externer Review quartalsweise; Richtlinie jährlich; Kill-Switch-Test monatlich.
