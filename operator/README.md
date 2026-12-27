# operator/ – Werkzeuge der Entwicklungs-Session (Entwurf)

Stand: 2026-10-31 (v0.2, Auftrag 4.10a) · Status: **Entwurf, nicht freigegeben** · Konzept: `../unternehmensmodell/10-plattformen-und-unternehmensarchitektur.md`, 5

Dieser Ordner enthält, womit Gruender und der **Unternehmensarchitekt** (eine interaktive Claude-Code-Session, Mandat `../mandates/unternehmensarchitekt.md`)
das Unternehmen bauen und ändern. Er ist **build-time**: Laufzeit-Agenten laden nichts von hier (Regel A7 in `internes Dokument`).

| Datei | Inhalt |
|---|---|
| `internes Dokument` | Vorschlag für eine zweigeteilte `CLAUDE.md`: Teil A bindet alle Agenten, Teil B nur interaktive Sessions (Rolle 1 Stabs-Agent, Rolle 2 Architekt) |
| `skills/coase-architect/SKILL.md` | Skill des Unternehmensarchitekten: wer er ist, harte Regeln, Ablauf mit Checkliste, Report-Beispiel |
| `skills/coase-architect/references/delivery.md` | Wie eine Änderung geliefert wird: Umfang einschätzen, Schritte, Aufträge an Subagenten, Text zum Pull Request, Prüfungen, wer was tut |
| `skills/coase-architect/references/spec-vorlage.md`, `plan-vorlage.md`, `coverage-vorlage.md` | Vorlagen für Spec, Plan und Verbleibsliste |
| `skills/coase-architect/scripts/check-links.py` | deterministische Verweisprüfung (`python3 operator/skills/coase-architect/scripts/check-links.py`) |
| `werkzeuge/suiten_pruefen.py` | Suitenwerkzeug (Patch 0.16.7, W1): die drei Suiten auf einem Stand in leerer Umgebung, Abgleich mit `werkzeuge/bekannt_rot.txt` oder `--basis`, Urteil gruen/rot |
| `werkzeuge/version_heben.py` | Versionsstempel (Patch 0.16.7, W3): `version_heben.py <alt> <neu>` in `model/organisation.yaml` und `templates/blueprint-v0.1`, bricht bei falscher Trefferzahl ab |
| `internes Dokument` | Übergabe an Claude Code (Stand 2026-10-31): Ausgangslage, Lesereihenfolge, Startprompt, Queue, Prüfnachweis; dazu Material (Auftrag, Dialog, Berichte, Analysen, Rechnung, Linter-Entwurf) |

## Aktivierung – Vorschlag für eine Stufe-2-Entscheidung (Eintrag in `../decisions/` nach `../templates/entscheidung.md`)

**Anlass:** Die Konzeptarbeit (09 und 10) soll mit Claude Code in der Rolle Unternehmensarchitekt fortgesetzt werden; heute kennt `internes Dokument` nur die
Rolle Stabs-Agent, und `internes Dokument` erlaubt ihr nur Lesen, Markdown unter `decisions/`, `kpis/`, `risks/`, `playbooks/`, `plans/`,
`templates/` und Git lesend.

**Optionen:** (a) eine `CLAUDE.md` mit zwei Rollen und einer gemeinsamen `internes Dokument`, deren `ask`-Liste die Architekten-Pfade abdeckt; (b) zwei
Projektordner bzw. zwei Checkouts mit je eigener `internes Dokument`. *Empfehlung:* (a) jetzt, (b) sobald der Stabs-Agent als Laufzeit-Agent über den
Launcher läuft (dann gilt sein Mandat als Allowlist, nicht die Session-Settings).

**Schritte (a):**
1. `internes Dokument` prüfen und als `internes Dokument` übernehmen (Teil A/B; Rolle 1 = heutiger Stabs-Agent unverändert).
2. Skill bereitstellen: `.claude/skills/coase-architect` als Symlink oder Kopie von `operator/skills/coase-architect/` (Gruender hat den Skill bereits als
   Account-Skill `coase-architect` synchronisiert; die Repo-Fassung ist die Quelle, die Account-Fassung wird bei jeder Änderung nachgezogen).
3. `internes Dokument` erweitern – Vorschlag (die Stabs-Agent-Rechte bleiben, die Architekten-Rechte kommen unter `ask`, nie unter `allow`):
   ```json
   "allow": [ …bestehend…, "Bash(python3 operator/skills/coase-architect/scripts/check-links.py *)", "Bash(git fetch *)", "Bash(git branch *)" ],
   "ask":   [ …bestehend…, "Edit(/unternehmensmodell/**)", "Edit(/structure/**)", "Edit(/operator/**)", "Edit(/model/**)", "Edit(/specs/**)", "Edit(/plans/**)",
              "Bash(git checkout -b *)", "Bash(git switch -c *)", "Bash(git add *)", "Bash(git commit *)", "Bash(git push -u origin konzept/*)", "Bash(git push -u origin mandat/*)", "Bash(git push -u origin modell/*)" ],
   "deny":  [ …bestehend…, "Bash(git push * main*)", "Bash(git merge *)", "Bash(gh pr merge *)" ]
   ```
   `git push` auf Arbeitsbranches wird damit möglich, aber nur mit Rückfrage; `main` bleibt gesperrt (Merge durch Gruender im Browser oder lokal).
4. Eigenes GitHub-Konto `coase-architect` (PR, kein Merge) in `internes Dokument` eintragen (Autor ≠ Reviewer, ADR-0003).
5. Ordner `specs/` und `plans/` anlegen; CHANGELOG-Pflicht je Pull Request in `../README.md` ergänzen.
6. Ersten Lauf vorführen: Ein kleiner Pull Request geht alle Schritte durch (Checkliste, check-links, Report); gezählt wird, was die Werkzeuge anzeigen.

**Risiko und Rollback:** gering; Rollback = `CLAUDE.md` und `internes Dokument` aus `main` zurück, Skill entfernen, Konto entziehen.
