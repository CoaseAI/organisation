# Entscheidungen (append-only)

Was hier steht, ist entschieden. Änderungen sind neue Einträge, keine Bearbeitungen. Gibt Gruender eine System-Entscheidung frei, steht sie nur in `system/`; alle anderen L2-Freigaben stehen hier. Empfehlungen von Sparring, Beirat und Architektur-Sitzung liegen in `empfehlungen/` und sind keine Entscheidungen.

**Richtung Gruender (2026-11-01):** Es gibt zwei Logs.

## 1. Entscheidungslog der Organisation

Hält alle getroffenen Entscheidungen in der Hierarchie nach, egal ob von einzelnen Agenten, Agententeams, Teams, Einheiten oder Querschnittsfunktionen.

| Ebene | Ablage (*Vorschlag*) |
|---|---|
| Gruender (L2) | hier im Ordner: `JJJJ-MM-TT-NNN-kurztitel.md` nach `../templates/entscheidung.md` |
| Einheit, Querschnitt, Cluster | Eintrag mit denselben Feldern; Phase 0 als GitHub Issue mit Label `entscheidung`, ab Phase 1 in der Nachweis-Plattform (`../unternehmensmodell/10-plattformen-und-unternehmensarchitektur.md`, P6) |
| Team, Agent | aus den Laufprotokollen und den Codes der Extension erzeugt, nicht von Hand geschrieben |

## 2. System-Entscheidungen

Entscheidungen, die auf das System schauen und die Gruender und das Sparring mit dem Architekten treffen: Aufbau, Abläufe, Prinzipien, Plattformen, Autonomiestufen, Gates.

Ablage: im Unterordner `system/`, Dateiname wie oben, nach `../templates/entscheidung.md`. Die Freigabe bleibt bei Gruender (L2).

Bestehende Einträge bis 2026-10-26 bleiben unverändert in diesem Ordner.

**Richtung Gruender (2026-11-01, N13):** Protokolle und Status gehören nicht ins Repo, nur das Gerüst. *Vorschlag:* Das Entscheidungslog der Organisation wandert mit dem ersten Laufzeit-Agenten in die Laufzeit, System-Entscheidungen bleiben hier (`../bootstrap/repo-inhalt-und-sicherung.md`).
