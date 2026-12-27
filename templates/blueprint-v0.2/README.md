# Blueprint v0.2 (Stand org-v0.18.0)

Register der Organisation, aus dem sich eine Firma reproduzierbar gründen lässt (Story S-272, Einheit O). Er beschreibt den Stand org-v0.18.0 und
ändert 0 Dateien des Modells: Alle Register stehen unter `templates/`, `model/` bleibt unberührt.

| Art | Datei | Quelle im Modell | Neu in v0.2 |
|---|---|---|---|
| Rollen | `../blueprint-v0.1/rollen.yaml` | `model/blueprints/`, `model/agents/` | nein, unverändert übernommen (Version 0.18.0) |
| Plattformen | `../blueprint-v0.1/plattformen.yaml` | `model/platforms.yaml` | nein, unverändert übernommen |
| Regeln | `../blueprint-v0.1/regeln.yaml` | `model/policies/` | nein, unverändert übernommen |
| Prozesse | `../blueprint-v0.1/prozesse.yaml` | `playbooks/*.md` | nein, unverändert übernommen |
| Einheiten | `einheiten.yaml` | `model/units/*.yaml` | ja |
| Teams | `teams.yaml` | `model/teams/*.yaml` | ja |

Die vier übernommenen Register gelten für v0.2 unverändert, weil sich ihr Stand seit dem Abgleich mit org-v0.18.0 nicht geändert hat; ihr Test
(`bootstrap/tests/test_blueprint_register.py`) bleibt Teil der Prüfung. Einheiten und Teams prüft `bootstrap/tests/test_blueprint_v02.py`: Fehlt etwas
oder steht etwas Unbekanntes im Register, ist der Test rot.

Gründungsvorlage für Einheiten und Teams: `../gruendung/`. Anleitung zum Gründen einer Firma aus dem Paket: `paket/firma-gruenden.md`.
