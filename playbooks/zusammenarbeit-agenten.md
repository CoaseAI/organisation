# Zusammenarbeit der Agenten über die A2A-Extension

**Richtung Gruender (2026-11-01):** coaseAI ist der Kern der Kommunikation zwischen den Agenten in den Teams und zwischen den Mandaten. Das gibt einen formalen,
strukturierten Rahmen, nach dessen Codes dann der eigentliche Austausch von Informationen, Rückfragen und anderen Themen läuft. *Abgeleitet:* Die Firma ist damit ihr eigener erster Nutzer der Extension.

Status: Entwurf. Die Extension ist noch nicht gebaut. **Richtung Gruender (N22):** Der Grundstock arbeitet erstmal mit dem aktuellen Stand der Codes.

## Ablauf

| Schritt | Richtung Gruender | Codes (`../unternehmensmodell/05-code-katalog.md`, *Vorschlag*) | Festes Gerüst (*Vorschlag*) |
|---|---|---|---|
| 1 Aufgabe ziehen | vom PO eingeplant, vom User Story Board, das das Team mit PO und Scrum Master (Agility Master) erstellt hat | `delegate.task.claim` (*Vorschlag*, im Katalog ergänzt: Das Team beauftragt sich selbst, **Richtung Gruender**, N12) | Wer zieht, gibt ein Versprechen (S. 435): Claim mit Ablauf (`10`, 2.2). Die Abnahmekriterien stehen vor der Arbeit fest. |
| 2 Termin aushandeln | Agent A stellt eine Terminanfrage bei B | `meeting.schedule.internal`, `meeting.reschedule` | höchstens drei Verschiebungen je Termin (`05`). Ein Termin weckt die Beteiligten, er kostet nichts, solange er nicht läuft. |
| 3 Gemeinsam arbeiten | die Agenten treffen sich und arbeiten aus unterschiedlichen Gesichtspunkten | Inhalte im Wechsel mit Codes wie `info.request`, `review.*`, `decision.request` | Blickwinkel kommen aus den Profilen (`../templates/agentenprofil.md`). Rundenlimit je Sitzung, danach Eskalation statt Endlosschleife. |
| 4 Protokoll | wenn alle zufrieden sind: Protokoll, über die Extension als Info angeboten oder mit Bitte um Feedback | `info.share`, `meeting.minutes.review`, `delegate.task.done` | „Erledigt“ meldet das Werkzeug: Das Protokoll verweist auf die Nachweise. |

## Code und Freitext

**Richtung Gruender (N1):** Dass der Agent keine Inhalte sieht (Invariante 5), ist richtig und wichtig. Es gilt jedoch nur, wenn Agenten für Menschen im Hintergrund arbeiten, sozusagen als Backoffice. Die Informationen liegen dann gegebenenfalls in persönlichen Ablagen, die separat freigegeben werden müssen, oder der Mensch muss bei der Durchsicht eines Protokolls Rückmeldung geben. Er sieht über das Dashboard, wie sein Backoffice arbeitet (`dashboards.md`). Für die Zusammenarbeit zwischen dem Stabs-Agenten und Gruender und dem Sparring können wir das genauso machen, mit dem Dashboard als gemeinsamem Gegenstand.

**Richtung Gruender (N1):** In organisation ohne Menschen sind es immer zwei Schritte: erst ein Code über die A2A-Extension, wenn nötig mehrere, danach Freitext nach A2A-Standard, um im Team oder gemeinsam an einer Sache zu arbeiten.

**Richtung Gruender (erste Runde):** Die Codes können sich weiterentwickeln, wenn weitere sinnvoll sind.

*Vorschlag*, was das im Einzelnen heißt:
1. **Der Code steuert, der Freitext informiert.** Was ein Agent tun soll, kommt aus Code und Mandat. Freitext ist Inhalt, den er liest und bearbeitet.
2. **Kein Freitext ohne Code davor.** Jeder Inhalt hängt an einem Code, einem Vorgang und einem Absender.
3. **Text von außen bleibt Daten** und findet keinen Weg in Anweisungen; das gilt schon an der Grenze der Firma.

*Gegenposition:* Das Buch kennt diese Unterscheidung nicht. Ein Agent, der Freitext eines anderen Agenten liest, kann durch einen Text, den jener von außen übernommen hat, indirekt gesteuert werden. Punkt 3 muss deshalb auch für weitergereichte Inhalte gelten.

**Richtung Gruender (N22):** Die Agenten mit unterschiedlichen Modellen handeln über die Codes und arbeiten anschließend inhaltlich aus verschiedenen Gesichtspunkten zusammen. *Vorschlag:* Bis die Extension läuft, trägt der lokale Bus (P2) Codes und Inhalte, die Codes stehen in `../model/codes.yaml`. Die erste Linie baut die Extension (N24) und stellt dann um. Das ist zugleich die erste Probe, ob die Codes reichen.

## Was man daraus sieht

**Richtung Gruender:** Über die Auswertung der Codes und der zugehörigen Ergebnisse, Protokolle, Aussagen und Entscheidungen lassen sich die Interaktionen eines
Agenten sehen. Kennzahl `interaktionen_je_agent` in `../model/kpis.yaml`. Die Codes bilden so nebenbei die informelle Vernetzung ab.

## Offen

- Ein Termin für jede Abstimmung wäre zu viel: Wann reicht ein Austausch ohne Termin? Im Buch gilt die Holschuld (S. 438): Jeder beschafft sich nötige Informationen selbst.
- Wie viele Runden und welches Budget hat eine Sitzung?
