# Gründungsvorlage: Einheit mit einem Team

Vorlage für `model/` (E3, Story S-84). Sie liegt unter `templates/`, nicht unter `bootstrap/vorlagen/` (das sind die Dateien der Firma-Wurzel).
`gruendung.json` ordnet jede Datei hier einem Ziel unter `model/` zu. Beim Gründen werden vier Platzhalter ersetzt:

| Platzhalter | Beispiel | Bedeutung |
|---|---|---|
| `@@EINHEIT@@` | `X` | Kennung der Einheit, ein Großbuchstabe |
| `@@TEAM@@` | `X1` | Kennung des Teams, Einheit plus Ziffer |
| `@@EINHEIT_KLEIN@@` | `x` | Kleinschreibung der Einheit, für Agenten-IDs |
| `@@TEAM_KLEIN@@` | `x1` | Kleinschreibung des Teams, für Agenten-IDs |

Mandate: die Muster `mandates/team-muster.md@0.1` und `mandates/einheit-a-tandem.md@0.5`; ein eigenes Mandat je Einheit ist ein eigener Schritt mit Freigabe.
Alle Dateien haben Status `draft`. Die Vorlage ändert kein laufendes Gerüst; sie erzeugt Dateien im Arbeitsbaum, die der übliche Weg (Linter, Zustimmung) prüft.
Test: `bootstrap/tests/test_gruendungsvorlage.py`.
