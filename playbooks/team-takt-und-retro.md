# Teamtakt und Retrospektive

Status: Entwurf nach dem Buch (S. 270–273, 292; `../unternehmensmodell/02-ablauforganisation.md`, 1 und 4.3). Bei Agenten nicht erprobt.

## Ablauf im Buch

Nahezu jedes Team arbeitet in einem festen Zyklus von ein bis zwei Wochen mit Planning, Refinement, Review und Retrospektive (S. 292). Die Retrospektive ist der
Grundbaustein der kontinuierlichen Weiterentwicklung und findet in jedem Strukturelement statt. Maßnahmen gehen ins Backlog.

## Bei Agenten (*Vorschlag*)

| Ritual | Wer | Was | Ergebnis |
|---|---|---|---|
| Refinement | PO-Agent, Teamcoach-Agent, Umsetzung | Stories schneiden, Abnahmekriterien vorab festlegen | Einträge im User Story Board |
| Planning | Team | Set an Stories für den Takt vereinbaren und priorisieren (S. 292), Kapazität ist Budget und Aufmerksamkeit von Gruender | priorisiertes Set; der Claim entsteht beim Ziehen in der Arbeit |
| Arbeit | Umsetzung | nach `zusammenarbeit-agenten.md` | Protokolle, Nachweise |
| Review | Team, Einheit | Ergebnisse gegen Kriterien, Rückmeldung des Auftraggebers, wo es einen gibt | Abnahme oder Rückgabe |
| Retrospektive | Team, moderiert von außerhalb des Teams (S. 272), zum Beispiel vom Teamcoach-Agenten einer anderen Linie; der eigene Teamcoach-Agent erst nach bestandener Reifestufe | Befunde, Abweichungen, Wiederholungen | Änderung an Kriterien, Codes, Prüfungen oder Mandat als Vorschlag |

Der Takt ist bei Agenten kürzer; seit 2026-11-04 zählt er Sprints statt Tage (`internes Dokument`). Der Abstand der Retrospektive muss aber so lang sein, dass
sich die Wirkung einer Änderung messen lässt. Das Buch warnt: Bei zu kurzen Abständen werden nur noch Maßnahmen bearbeitet (S. 272).

**Richtung Gruender (2026-11-04):** Je Etappe plant ein Team höchstens vier Sprints. Der T-PO schätzt mit T-AM und T-UT die Laufzeit je Sprint, „gerade, wenn das T-UT ja Subagenten, Goals, Loops einsetzen kann“. Umgesetzt (Eintrag 038): eine Schätzrunde je Team und Planung als Sitzung; sind sich alle mit denselben Zahlen einig, trägt die Plattform die Schätzung ein. Höchstens drei Runden; endet die dritte ohne Einigung, entscheidet der T-PO mit `sprint_schaetzen` (Richtung Gruender 2026-11-04: „dafür ist er der PO“). Ein nachgeplanter Sprint wird vor dem Ziehen geschätzt. Ändert eine Story Pfade mit Pflicht-Review, prüft vor dem T-AM ein Teammitglied mit der Fähigkeit, etwa der Security-Experte (Eintrag 040: „um beim bauen schon ausgewogenere Ergebnisse zu bekommen“). Mit der Abnahme kommt die Story in den Hauptzweig des Produkts, die nächste baut darauf auf. Ein Sprint hat keine Dauer, der nächste beginnt, wenn alle Stories des laufenden abgenommen sind. Je Sprint misst die Plattform Laufzeit, Durchlaufzeit und Wartezeit; der T-AM nimmt Schätzung und Messung in die Retrospektive.

**Lehren vor der Planung (ADR 155):** Bevor der T-PO sein Team in der Planung fertig meldet (`team_fertig`), entscheidet er jede fällige Lehre des Teams mit `massnahme_nachhalten`: erledigt mit Beleg, verworfen mit Grund oder einmal mit neuer Frist und Grund.

## Was nicht übertragen wird

Die Retrospektive als geschützter Raum und das Signal „ausgefallene Retro heißt Überlast“ gelten für Menschen. Läufe fallen aus technischen Gründen aus.

Übertragbar ist die Messgröße des Buchs: der Anteil der Retromaßnahmen an der geplanten Kapazität, dort 5 bis 15 Prozent und bei jungen Teams in der Regel über 10 Prozent (S. 273). Ob die Werte für Agenten passen, ist ungetestet.
