# Vorlage für den Umsetzungsplan – `plans/JJJJ-MM-TT-<thema>.md`

> Entwurf 2026-10-31. Tasks mit Dateien, Prüfkriterium je Task, offen ausgewiesene
> Abweichung von der Spec, Self-Review. Lesen, wenn: eine Spec freigegeben ist und gebaut wird.

```markdown
# Plan: <Thema>
Spec: `specs/JJJJ-MM-TT-<thema>.md` · Datum: JJJJ-MM-TT · Status: Entwurf | in Arbeit | abgeschlossen

## Scope-Entscheidungen
Was aus der Spec gebaut wird, was nicht; **jede Abweichung von der Spec** offen mit Grund.

## Dateien
| Datei | neu | ändern | löschen (nur mit Zeile in der Verbleibsliste) |
|---|---|---|---|

## Tasks
Jeder Task: eine Datei oder ein klar abgegrenzter Abschnitt, ein Prüfkriterium, ein Besitzer (Session oder Subagent). Test-first, wo es einen Test gibt:
erst das Kriterium (Linter-Regel, Testfall, Beispiel), das rot ist, dann der Bau, dann grün.
- [ ] T1 <Was> – Datei … – Kriterium AK-… – Besitzer … – Nachweis …
- [ ] T2 …

## Stopps für Gruenders Blick (groß)
- nach Design (Struktur steht, nichts gefüllt)
- nach Vertrag (Schnittstellen, Felder, Verben festgelegt)

## Verbleib (bei Umbau)
Verweis auf die Verbleibsliste nach `coverage-vorlage.md`.

## Self-Review (vor dem Pull Request)
- [ ] Jeder Spec-Punkt hat einen Task.
- [ ] Keine Platzhalter, keine „TBD“ ohne offene Frage an Gruender.
- [ ] Namen und IDs konsistent mit SPOT, Mandaten, `09` und `10`.
- [ ] Zu jeder neuen Meldung steht die zuständige Rolle da; jede Ausnahme hat ihre Zeile.
- [ ] check-links und Linter grün; Reviewer-Befunde geschlossen oder als Meinung protokolliert.

## Beweis
Wie die Wirkung gezeigt wird (ein Auftrag durchläuft den neuen Weg; ein Beispiel im SPOT besteht den Linter; …).
```
