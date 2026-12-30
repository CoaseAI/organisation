# Story bearbeiten und abnehmen (echter Ablauf der Firma)

**Besitzer:** o1-po (Agentenkennung; PO des Teams O1, setzt Kriterien und nimmt ab). Dieser Ablauf gilt für jede Story eines Teams; Übersicht und Werkzeuge: `../structure/weg-einer-story.md`.

## Schritte

| Nr. | Schritt | Wer | Werkzeug (Plattform backlog) | Ergebnis |
|---|---|---|---|---|
| 1 | Story mit Pflichtfeldern (`aendert`, `braucht`, `erzeugt`; nichts zu nennen: „keine“) und Kriterien anlegen und auf bereit setzen | Team-PO | `eintrag_anlegen`, `kriterium_setzen`, `bereit_setzen` | Story bereit |
| 2 | Story in einen Sprint einplanen | Team-PO | `story_einplanen` | Story im Sprint |
| 3 | Story ziehen, Arbeitsbaum anlegen | Umsetzer (T-UT) | `ziehen`, `arbeitsbaum_anlegen` | Claim mit Nummer (`fence`), die spätere Schritte nennen; Arbeitsbaum |
| 4 | Arbeiten und committen; den Hauptzweig arbeitet die Plattform ein (Merge-Queue), der Umsetzer nur nach einer Rückgabe, deren Text es verlangt, nie bei geändertem Stand oder `objekte_unecht`. Ausnahme: Ist ein voller Lauf am eigenen Commit aus einem Grund der Umgebung rot (zum Beispiel sandbox_fehlt) und der Hauptzweig inzwischen weiter, arbeitet der Umsetzer ihn ohne Rückgabe ein und misst den neuen Commit voll. | Umsetzer | `commit_erstellen`, nach solcher Rückgabe `einarbeiten_anfordern` | Commit auf `story/<story>` |
| 5 | Bericht mit Belegen abgeben | Umsetzer | `bericht_abgeben` | Bericht, Plattform führt Prüfläufe aus |
| 6 | Prüfung im Team (nie der Ersteller) | Agility Master | `team_pruefung` (bei Pflicht-Review vorher `fachreview_abgeben`) | Teamprüfung bestanden |
| 7 | Prüfung außen (Prüfzelle) | Prüfzelle | `aussen_pruefung` | Außenprüfung bestanden |
| 8 | Abnahme (nie, wer berichtet hat) | Team-PO | `abnehmen` | Story abgenommen |
| – | Scheitert ein Schritt | Beteiligter | `zurueckgeben` mit Grund und `ursache` (Pflicht: `infrastruktur`, `kriterium`, `bau` oder `umfang`) | neue Runde bei Schritt 3 |

## Regeln
- Kriterien ändert der Umsetzer nie; Änderungen laufen über einen Antrag (`kriterium_aendern_beantragen`).
- Wer berichtet hat, prüft und nimmt dieselbe Story nie ab.
- Release: Ein Release kennzeichnet der Team-PO (Story) oder der Einheiten-PO (Story oder Feature) mit `release_kennzeichnen`, nie der Umsetzer; ein Text zählt nicht. Release-Stories stehen in der Merge-Queue vorn und reservieren die Hauptzweige schon ab dem ersten Pflicht-Messlauf am eingearbeiteten Kopf, sonst ab dem fertigen Bericht.
- Solange eine Vorgängerin weder abgenommen noch verworfen ist, wird eine Story nicht abgenommen und nicht vorgespult (`vorgaenger_offen`).
- Ein REFUSED der Plattform wird gemeldet, nicht umgangen.
- Hängt eine Story von einer Story einer anderen Planung ab und lässt sich die Kante nicht mit `story_vorgaenger_setzen` setzen, legt der T-PO beim Schnitt ein Wartepunkt-Kriterium an (misst T-PO, ort abnahmenotiz): „Vorgängerin S-n ist vor dem Ziehen abgenommen.“
- Der T-PO setzt den Messplan beim Anlegen: Stufe `je_commit` misst nur die betroffenen Testdateien mit `auswahl`, die vollen Pflicht-Suiten laufen einmal je Bericht-Commit in der Stufe `vor_bericht`.
- Vor dem Ziehen prüft der T-PO am aktuellen Hauptzweig, ob das Verhalten schon gebaut oder die Story überholt ist; dann beantragt er das Verwerfen oder die Änderung des Kriteriums, statt bauen zu lassen.
- Nach der zweiten Rückgabe am selben Kriterium entscheidet der T-PO vor der nächsten Runde schriftlich mit Grund (`entscheidung_buchen`, mit Story-Kennung), ob die Story neu geschnitten wird oder unverändert weiterläuft.
- Zu Sprintbeginn hält der T-AM fest, welche Außenschritte (Messung, Review, go) eine Story braucht, wer sie anlegt und ab wann; angelegt wird jeder, sobald sein Gegenstand feststeht, nicht erst bei der Abnahme, und vor dem Prüfauftrag prüft der T-AM, dass das Prüfdokument für die prüfende Rolle lesbar im Paket liegt.
- Bei jeder neuen Story setzt der T-PO `kriterium_traegt` im selben Zug wie `kriterium_setzen`, wenn das Feature ein Kriterium hat, das die Story trägt.
- Ein Kriterium der Prüfart urteil nennt, wer misst (`misst`), wo das Ergebnis steht (`ort`) und ab welcher Schwelle es erfüllt ist; das k1 einer Story hat höchstens `story_max_teilkriterien` Teilkriterien, das prüft die Plattform beim Anlegen.
- Eine Story trägt höchstens fünf Kriterien, sonst wird sie vor `bereit_setzen` geteilt.
- Braucht eine Prüfstory eine Zulieferung, setzt der T-PO vor der ersten Vergabe eine Vorgängerkante auf eine lebende, nicht verworfene Story und prüft die Kanten aller offenen Prüfstories, sobald eine Zulieferstory verworfen wird.
