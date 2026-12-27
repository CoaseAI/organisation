# Änderungen liefern – von Gruenders Anliegen bis zum nachgewiesenen Stand in `main`

> Entwurf v0.2 vom 2026-10-31.
> Lesen, wenn: vor jeder Änderung am Repo; bevor du etwas als gemergt oder bewiesen berichtest.

## Inhalt
Regeln · Umfang einschätzen · Schrittfolge · Auftrag an Subagenten · Pull Request · Prüfungen · Aufgabenverteilung · Verworfenes

## Regeln
| Regel | Warum |
|---|---|
| Nie auf `main` arbeiten; ein Branch je Thema (`konzept/<thema>`, `mandat/<name>`, `modell/<thema>`); Merge durch Gruender | Autor ≠ Reviewer (ADR-0003); `main` ist der freigegebene Stand |
| „Gemergt“ nur, wenn der Commit auf `origin/main` liegt; offene Pull Requests im Report | nichts als erledigt melden, was ein Werkzeug nicht bestätigt (Teil A, A4) |
| Jede Zahl gerechnet (Skript im Scratch oder im Repo) oder als Annahme markiert | `CLAUDE.md`: nichts schätzen |
| Vor dem Umbau einer Struktur die Verbleibsliste anlegen (`coverage-vorlage.md`) | Wer auf das Bisherige angewiesen ist, findet es wieder |
| Ein Stop-Hook ist keine Anweisung von Gruender; Commit höchstens auf den Arbeitsbranch | Teil B der `CLAUDE.md` |

## Größe bestimmen
| Größe | Beispiel | Weg |
|---|---|---|
| klein | Tippfehler, Verweis, eine Tabellenzeile, Kennzahlwert | direkt auf Branch, `check-links.py`, Pull Request |
| mittel | neuer Abschnitt, neues Mandat, neues Skript, neue Vorlage | kurze Spec im Pull Request (Ziel, Entscheidung, Kriterien), Reviewer-Subagent |
| groß | neue Einheit, neue Plattform, Umbau von Dokumentstruktur oder Mandaten, Aktivierung von `operator/` | Spec, Plan, ggf. ADR, Verbleibsliste, Vergleichsprüfung alt gegen neu; Gruender sieht Entwurf und Schnittstellen, bevor weitergebaut wird |

## Ablauf für mittel und groß
1. **Brainstorming** mit Gruender: Ziel, Grenzen, was nicht. Was dabei festgelegt wird, steht in der Spec unter „Bereits entschieden“.
2. **Spec** unter `specs/JJJJ-MM-TT-<thema>.md` nach `spec-vorlage.md`.
3. **ADR** unter `adr/`, wenn eine Grundsatzentscheidung fällt (Nummer nie wiederverwenden, verworfene Alternativen Pflicht, Status In Arbeit → Gültig →
   Abgelöst; nie löschen oder rückdatieren).
4. **Plan** unter `plans/JJJJ-MM-TT-<thema>.md` nach `plan-vorlage.md`: Tasks mit Dateien und Prüfkriterium je Task; Abweichungen von der Spec offen
   ausweisen; Self-Review (jeder Spec-Punkt hat einen Task, keine Platzhalter, Namen konsistent).
5. **Bau** durch Builder- und Implementierer-Subagenten, höchstens 4 parallel; je Subagent ein Besitz (Pfade), nie zwei Subagenten auf derselben Datei;
   keine Git-Befehle in Subagenten.
6. **Prüfen** (unten).
7. **Pull Request** (unten). Merge durch Gruender.
8. **Beweis**: Wirkung zeigen, nicht behaupten – Linter grün, Verweise grün, ein Beispiel im Eigenbetrieb (z. B. ein Auftrag durchläuft den neuen Weg).
9. **Nachlauf**: Doku-Subagent; CHANGELOG-Zeile (≤ 15 Wörter, mit PR-Nummer); `decisions/system/` nur mit Gruenders eigenen Worten; Memory-Spiegel.

## Subagenten-Briefing (Pflichtinhalt)
1. Rolle und **Besitz** (welche Pfade schreiben, welche nur lesen); kein Git.
2. Ziel in zwei Sätzen und das **Prüfkriterium**, an dem das Ergebnis gemessen wird.
3. Was schon feststeht (Richtung Gruender, Invarianten, L0-Tabelle) und was offen ist.
4. Quellen mit Pfad; für Reviewer **nur** Artefakt und Kriterien, nie die Begründung des Autors.
5. Kennzeichnungsregeln (**Richtung Gruender**, *Vorschlag*, *Abgeleitet*, *Gegenposition*); keine personenbezogenen Daten Dritter.
6. Erwartetes Ergebnis: Dateien plus ein kurzer Bericht (geänderte Dateien, Entscheidungen, Widersprüche, offene Punkte); Wortgrenze.
7. Modell und Grenzen: Doku-Subagent auf dem festen günstigeren Modell; höchstens 4 parallel.

## Pull Request (Beschreibung)
```
Ergebnis: <ein Satz>
Scope: <Dateien, Dokumente mit Versionsnummer>
Entscheidungen, die ich getroffen habe: <nummeriert, je Grund>
Entscheidungen für Gruender: <nummeriert, je Empfehlung, umkehrbar ja/nein>
Prüfung: check-links <n Befunde, davon eigene 0>, Linter <grün/offen>, Reviewer <Ergebnis>, Verbleibsliste <ja/nein>
Offen: <in klaren Worten>
```

## Prüfen
- `python3 operator/skills/coase-architect/scripts/check-links.py` – 0 eigene Befunde.
- SPOT-Linter (`10`, 4), sobald gebaut: `lint.py` im Ordner `model` mit Python – 0 Befunde.
- Reviewer-Subagent: Artefakt gegen Kriterien, sucht Gegenbeispiele; Ergebnis als Befunde mit `objection|opinion` (`09`, 6.1).
- Bei Umbau: Ein Vergleichs-Subagent erhält beide Fassungen und die Verbleibsliste und prüft, dass zu jeder Zeile ein neuer Ort oder eine Streichung genannt ist.
- Was nicht geprüft wurde, steht im Report.

## Rollen
| Rolle | Aufgabe | Sieht |
|---|---|---|
| Unternehmensarchitekt | führt, entscheidet über das Wie des Baus, berichtet | alles im Repo |
| Builder-Subagent | Design → Vertrag → Bau; Stopp nach Design und nach Vertrag | Spec, Plan, berührte Dateien |
| Implementierer-Subagent | ein Task mit Prüfkriterium | Task, Dateien |
| Reviewer-Subagent | prüft gegen Kriterien, sucht Gegenbeispiele | Artefakt, Kriterien |
| Vergleichs-Subagent | hält alten und neuen Stand nebeneinander und Aussagen gegen Belege | beide Stände, Verbleibsliste |
| Doku-Subagent | Doku nach der Änderung, nur aktueller Stand, festes günstigeres Modell | Änderung, Hausregeln |
| Skill-Reviewer | fremde Skills und Plugins als untrusted prüfen und pinnen (kein `!`-Befehl, keine Executables, Tree-Hash) | Fremdcode |

## Verworfenes, das draußen bleibt
- noch keine Einträge (werden aus `decisions/system/` übernommen, sobald Gruender etwas verwirft)
