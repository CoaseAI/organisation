---
description: Formuliert ein Unternehmensziel als User Story mit Abnahmekriterien und stellt es zur Freigabe
argument-hint: "[Stichworte zum Ziel]"
---
<!-- check-links: überspringen, die Pfade gelten in der Firma -->
Hilf Gruender und dem Sparring, ein Unternehmensziel zu formulieren. Ausgangspunkt: $ARGUMENTS

Das Format steht in `geruest/templates/anforderung.md`, die Güte in `geruest/playbooks/anforderungen-und-abnahme.md`. Frage nach, bis du alles hast:
- **Für wen?** **Was?** Nur das Was, nicht der Weg. **Wozu?**
- **Welche Konsequenz**, wenn wir es nicht umsetzen oder nach hinten schieben?
- **Qualitätsanspruch**, ausdrücklich.
- **Abnahmekriterien:** messbar, je Kriterium mit Prüfart `test`, `schema`, `linter`, `zahl` oder `urteil`. Wo nur ein Urteil geht, als Frage mit Beleg.

Zeige den Text und warte auf Zustimmung. Dann in dieser Reihenfolge:
1. `mcp__backlog__eintrag_anlegen` mit `ebene: ziel`. Das Ziel ist damit nur ein Entwurf.
2. Je Kriterium `mcp__backlog__kriterium_setzen`.
3. `mcp__freigabe__freigabe_anfragen` mit `art: ziel` und `gegenstand: {eintrag: <Kennung>}`.

Sage Gruender zum Schluss: Gültig ist das Ziel erst, wenn er oder das Sparring im eigenen Terminal `./firma freigabe erteilen <Anfrage> --mensch gruender` aufruft, beim Sparring `--mensch sparring`. Danach sind die Kriterien gesperrt.

Lehnt Gruender die Freigabe ab, legst du kein neues Ziel an: Du änderst die Felder mit `mcp__backlog__eintrag_aendern` und die Kriterien mit `mcp__backlog__kriterium_setzen`, dann stellst du es mit `mcp__freigabe__freigabe_anfragen` erneut zur Freigabe (Eintrag 049).
