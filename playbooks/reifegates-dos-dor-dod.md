# Reifeprüfungen: Gründung, Arbeitsbereitschaft, Abschluss

**Richtung Gruender (2026-11-01):** Neue Teams und Einheiten werden stufenweise an ihre Verantwortung herangeführt. Neben den fachlichen und inhaltlichen
Themen gibt es technische, für Agenten prüffähige KPIs, die jede Stufe verlangt. Ein Gremium im Querschnitt prüft unabhängig, kritisch und aus mehreren Sichten
und Modellen.

Status: Entwurf. Grundlage: Buch S. 59–64, 118–133, 465; `../unternehmensmodell/02-ablauforganisation.md`, 3.5; `09`, 7; `../model/gates/A.yaml`. Schwellen sind Beispiele.

## Ablauf im Buch

Ob ein Team reif ist, entscheidet es nicht selbst, weil Teams sich überschätzen. Am Ende jeder Phase beantragt es eine Prüfung, erläutert seinen Stand und beantwortet Nachfragen.
Die Mitglieder des Gremiums bewerten anhand beobachtbarer Beispiele, und der Durchschnitt ihrer Bewertungen gibt den Ausschlag. Das Team erfährt außerdem, was es verbessern soll; das wird zu
Kriterien der nächsten Abnahme (S. 131–133). Für Teams und für Unterstützungsstrukturen gab es getrennte Gremien (S. 131). Vor dem Antrag bestätigt das Team zusammen mit seinem Begleiter die Prüfkriterien (S. 131). Wer nicht besteht, erhält eine Maßnahmenübersicht, arbeitet sie nachvollziehbar ab und kann die Prüfung nach einigen Monaten wiederholen; ein Limit gab es nicht (S. 64, 133). Eine Einheit braucht je Phase Teams, die die
Abnahme schon haben (S. 123–126). In der letzten Phase arbeitet das Strukturelement bereits so, als trüge es die volle Verantwortung, und bekommt sie nach und nach wirklich übertragen.

## Die drei Prüfungen

| Prüfung | Fachlich und geschäftlich (aus dem Buch, S. 62, 119–122, 124 f.) | Technisch, für Agenten prüfbar (*Vorschlag*, `09`, 7) | schaltet frei (*Vorschlag*) |
|---|---|---|---|
| **Gründung** | Business Case mit Annahmen, Lieferverantwortung ab Tag eins | Mandat freigegeben; Kette K1–K7 besetzt; Unvereinbarkeiten grün; Profile vorhanden; Produktionsprofil eingerichtet | R0 autonom |
| **Arbeitsbereitschaft** | Team: klare Leistungsbeschreibung und Mehrwert am Kunden (S. 62), Zusammenspiel mit Einheit und Auftraggebern, Zusammenarbeit mit anderen Teams samt Eskalation und Priorisierung (S. 120 f.). Einheit: nachgewiesener Mehrwert aus Sicht der Teams, teamübergreifender Geschäftsplan (S. 124 f.). *Vorschlag:* erste Kostenwahrheit je Auftrag | Erkennungsrate belegt (Testreihe mit eingeschleusten Fehlern); Meinungsanteil unter Schwelle; Rückverfolgbarkeit vollständig | R1 ohne Gruender, nach L2-Entscheidung; L-Stufe nach `../README.md`, Autonomie und Reife |
| **Abschluss** | Quittierte Übergabe der Verantwortlichkeiten (S. 121 f.), Kostendeckung plausibel, Rückmeldung anderer Teams oder eines Abnehmers, Resilienz (S. 122) | Probebetrieb in voller Verantwortung, noch mit Nachkontrolle, über mehrere Einheiteniterationen (*Vorschlag*); keine Konsequenz ab Stufe 3 im Takt; Probe unter Störung durch das Chaos-Team (**Richtung Gruender**, `../mandates/chaos-team.md`; dass sie zur Abschlussprüfung gehört, ist *Vorschlag*) | Hochstufung innerhalb der Decke; außen bleibt es L2 |

**Einheit mit nur einem Team (Richtung Gruender, N2):** Die Kriterien des Buchs für die Einheit setzen mehrere Teams voraus. *Vorschlag:* Solange es nur ein Team gibt, entfallen der teamübergreifende Geschäftsplan und die Prüfung des Mehrwerts durch andere Teams, die Einheit zeigt stattdessen, was sie Gruender und dem Sparring abnimmt.

**Reife gilt je Strukturelement:** Teams, Einheiten und Querschnitt durchlaufen die Prüfungen, jedes mit eigenen Kriterien. Das Buch nennt das Aussetzen dieses Prozesses bei den
Governance-Teams rückblickend einen Fehler (S. 198). *Vorschlag:* Auch Leitstand und Prüfzelle bekommen einen solchen Pfad: erst vorschlagen, dann mit Nachprüfung, dann nur informieren.

## Das Gremium

`../mandates/abnahmegremium.md`. Es prüft aus mehreren Sichten und mit mehreren Modellen. **Das Ergebnis setzt ein Mensch** (`maturity.gate.result`, L0).

## Bekannte Probleme (Prüfbericht)

- Das Tor d ≥ 0,98 lässt sich bei 150 eingeschleusten Fehlern nur bestehen, wenn alle gefunden werden. Das trifft vor allem Klassen, die ein Modell prüft. Die Schwelle ist vor dem ersten Einsatz neu zu setzen.
- Ein Geschäftskriterium koppelt Autonomie an Umsatz. Vor dem ersten Kunden wäre die letzte Abnahme damit gesperrt. Das braucht eine eigene Entscheidung.
- Die Dauern des Buchs (Monate bis Jahre) sind keine Planwerte für Agenten.
