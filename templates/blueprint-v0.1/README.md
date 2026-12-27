# Blueprint v0.1 (intern)

Register der Organisation, aus dem sich neue Einheiten und Teams reproduzierbar gründen lassen (Story S-74, Einheit O).

| Art | Datei | Quelle im Gerüst |
|---|---|---|
| Rollen | `rollen.yaml` | `model/blueprints/`, `model/agents/` |
| Plattformen | `plattformen.yaml` | `model/platforms.yaml` (P1 bis P13) |
| Regeln | `regeln.yaml` | `model/policies/unumstoesslich.yaml` (X1 bis X8) |
| Prozesse | `prozesse.yaml` | `playbooks/*.md` |

Gründungsvorlage für Einheiten und Teams: `../gruendung/` (Test `bootstrap/tests/test_gruendungsvorlage.py`).
Abgleich der Register gegen das Gerüst: `bootstrap/tests/test_blueprint_register.py`. Fehlt etwas oder steht etwas Unbekanntes im Register, ist der Test rot.
Das Register ändert kein laufendes Gerüst. Neue Rollen, Plattformen, Regeln oder Prozesse im Gerüst verlangen eine Nachführung hier.
