# Anforderungen: Struktur, Güte, Abnahme

**Richtung Gruender (2026-11-01):** Der Einheiten-PO gibt das Was vor und definiert, wann das Was anhand welcher Abnahmekriterien erreicht ist. Wie die Teams das in Teilleistungen schneiden, ist ihnen überlassen. Hauptsache, nach den Teamiterationen innerhalb der vorgegebenen Einheitenetappe (eine Einheiteniteration) sind die Ergebnisse erfolgt. Qualität und erfüllte Kriterien bzw. Abnahme des Was erfolgen durch den Einheiten-PO. Struktur und notwendige Güte von Epics, Features, User Stories und Abnahmekriterien werden aus dem Buch als Vorgabe übernommen.

Status: Entwurf. Quellen: Buch S. 88 f., 204 f., 229, 289 f., 292, 309–319, 366, 435 f., 449–454.

## Struktur

**Richtung Gruender (N18):** Epics sind User Stories auf Clusterebene, darunter sind Features auf Einheitenebene. Über den Epics stehen die Unternehmensziele. Da es hier nur Einheiten gibt, sind es Unternehmensziele, die durch die Einheiten in Features übersetzt werden, welche in den Einheitenetappen umgesetzt werden. Unter den Features entstehen die User Stories. Abnahmekriterien gehören zu User Stories, die sich Features zuordnen lassen. Die Summe der erfolgten User Stories soll die Abnahmekriterien der Features erfüllen. Ein Feature ist auch eine User Story in dem Format mit Abnahmekriterien, nur auf einer Abstraktionsebene höher. Genauso die Unternehmensziele: Sie sind User Stories mit Abnahmekriterien, aus denen sich Features ableiten lassen. Die Summe der erfolgten Features soll die Abnahmekriterien der Unternehmensziele erfüllen. Wenn später Cluster dazukommen, zieht sich die Epic-Ebene nach demselben Modell ein.

| Ebene | Wer schreibt | Wer nimmt ab | Im Buch |
|---|---|---|---|
| **Unternehmensziel** | Gruender und das Sparring | Gruender und das Sparring | Ziel und Prämissen der Geschäftsführung (S. 366 f.) |
| **Epic** (erst mit Clustern) | PO des Clusters | PO des Clusters | nicht im Buch; am nächsten: strategische Leitplanken (S. 366) |
| **Feature** | **Einheiten-PO** (**Richtung Gruender**) | **Einheiten-PO** (**Richtung Gruender**) | taktische Leitplanken (S. 366); Feature ist der ersten Aggregationsebene zugeordnet, das Team kann Änderungen vorschlagen (S. 313) |
| **User Story** | **Team** schneidet (**Richtung Gruender**), im Refinement mit PO und Agility Master | **Team-PO** (**Richtung Gruender**, N12) | Aufgabe, Aufgabenpaket (S. 289, 309, 318); der PO leitet ab (S. 449), das reife Team selbst (S. 310, 318) |
| **Teilschritt** | Umsetzungsteam | – | Teilschritt, Unteraufgabe (S. 311, 318) |

Jede Ebene hat dasselbe Format (`../templates/anforderung.md`). Die Plattform P11 hält alle Ebenen deterministisch fest und führt den Status (**Richtung Gruender**, `../bootstrap/README.md`): Kein Eintrag ohne Bezug zur Ebene darüber, keine Abnahme eines Eintrags, solange eins seiner Kinder offen ist (*Abgeleitet* aus N18). Ein Kriterium mit Prüfart test, linter oder schema an Feature oder Ziel gibt seine benannte Prüfung an jede Story darunter weiter; die Story wird erst bereit, wenn sie diese Prüfung trägt (Eintrag 040, nach dem Brief BR-1 des Stabs).

**Was aus dem Buch kommt:** Die Hierarchie steht so nicht im Buch. „Epic“ kommt nicht vor, „Feature“ nur auf S. 313, „User Story“ nur auf S. 229, 309 und 318, ohne Definition. Das Buch sagt Abnahmekriterium, nie Akzeptanzkriterium. Definition of Ready und Done meinen dort die Reife von Teams, Einheiten und Clustern, nicht die einer einzelnen Aufgabe (Teams S. 59–62, 118; Einheiten S. 124, 126; Cluster S. 128 f.). Die Abnahme einzelner Aufgaben beschreibt es nur knapp, als Fähigkeit des Product Owners (S. 319).

## Güte einer User Story

Zusammengestellt aus Reifekriterien der Rollen (S. 309–318) und den Fragen zur Sinnstiftung (S. 450, 453). Eine fertige Prüfliste nennt das Buch nicht.

| Kriterium | Buch |
|---|---|
| konkret: benennt Empfänger, Inhalt und Mehrwert | S. 318 |
| beantwortet **Für wen? Was? Wozu? Welche Konsequenz, wenn wir es nicht umsetzen oder nach hinten priorisieren?** | S. 453 |
| beschreibt nur, was erarbeitet werden soll, nicht den Weg | S. 88, 450 |
| für alle verständlich und in einer Iteration abarbeitbar | S. 292 |
| berücksichtigt die Leitplanken, der Bezug lässt sich zählen | S. 318, 229 |
| macht den Qualitätsanspruch ausdrücklich, weil er sonst implizit bleibt | S. 435 f. |
| nennt Voraussetzungen und Abhängigkeiten (*Vorschlag*, aus S. 310: das Team kann sie einsehen und berücksichtigen) | S. 310 |

Das Format liegt in `../templates/anforderung.md`. Laut Buch wird die Beschreibung länger, dafür fallen wenig sinnvolle Aufgaben früh auf und werden angepasst oder weggelassen (S. 453).

**Richtung Gruender (N18):** Alle Ebenen haben dasselbe Format. *Abgeleitet:* Dieselbe Prüfliste gilt deshalb auf jeder Ebene. *Vorschlag* zusätzlich: Ein Feature passt in eine Einheitenetappe, ein Unternehmensziel nennt sein Budget. Das Buch nennt für Leitplanken das Was, Sinn und Prämissen (S. 366 f., 453), aber keine feste Form.

## Güte eines Abnahmekriteriums

**Für einzelne Aufgaben nennt das Buch nur ein Merkmal: messbar (S. 318),** ohne Beispiele oder Mindestzahl. Sonst meint Abnahmekriterium dort die Reifeprüfung von Teams (zehn bis fünfzehn je Prüfung, S. 116).

*Vorschlag* für Agenten, nicht aus dem Buch:
- deterministisch prüfbar, wo immer das geht: Test, Schema, Linter, Zahl;
- vor der Arbeit festgelegt und dann versioniert (`../unternehmensmodell/09-qualitaetsarchitektur.md`, Q6);
- wo nur ein Urteil geht, als Frage mit Beleg formuliert, damit ein Einwand sich darauf stützen kann (`09`, 6);
- verdeckte Prüfanker bleiben außerhalb des Teams (`../mandates/pruefzelle.md`).

## Regeln für Kriterien aus Retros

- Jede Story, die eine Beschreibung des Bestands ändert, trägt ein Kriterium zur Vollerhebung: Eine Tabelle nennt je Aussage Fundstelle und Zeile, und der Umsetzer prüft vor dem Bericht alle Aussagen, keine Stichprobe, gegen den aktuellen Hauptzweig.
- Die Zustimmung einer Rolle, die die Story selbst mitprüft (etwa des Architekten), ist nie ein Kriterium dieser Story, sondern ein Außenschritt der Art messung am Ziel; der T-AM prüft das vor `bereit_setzen`.
- Im Produkt organisation trägt eine Story, die das Schema ändert, von Anfang an einen Migrationstest auf einer Bestandsdatenbank. Legt eine Story Dateien an oder entfernt sie welche, steht `paket/manifest.txt` von Anfang an in `aendert`; die Vollständigkeit prüfen die vorhandenen Tests in `bootstrap/tests/test_paket_pfadlisten.py`.
- Führt eine Story eine neue Pflicht der Plattform ein, verlangt ihr Kriterium, dass der End-zu-Ende-Probelauf `bootstrap/tests/test_ende_zu_ende_lauf.py` die neue Pflicht erfüllt und grün bleibt.
- Kopien von Zielkriterien hängen an dem Fach-Feature, das sie liefert, nie allein an einer Release-Story am Etappenende; die Release-Story trägt nur Release-Kriterien.
- Bei Texten für die Öffentlichkeit nennt das Kriterium vor dem Bau Sprache, verbotene Inhalte und wörtlich zu übernehmende Quellen, und ein Test prüft sie.

Ein Release-Kriterium nennt keine feste Versionsnummer, sondern verlangt eine Version, die höher ist als der Stand von `refs/geruest/kopf` bei der Abnahme. Es verlangt als prüfbares Ergebnis, dass alle Versionszeilen dieselbe Version tragen, belegt durch `plattformen/tests/test_s830_release.py`; den Weg schreibt es nicht vor, Stempeln von Hand ist zulässig. Ist ein Kriterium nicht erfüllbar, stellt der T-PO nach der ersten Rückgabe `kriterium_aendern_beantragen`, bevor ein weiterer T-UT die Story bekommt.

## Ablauf (Buch S. 292, 311, 318 f.)

1. **Refinement:** Aufgaben verstehen und klein schneiden.
2. **Planning:** festes Set, Reihenfolge, Aufwandsschätzung, Zusage des Teams samt Prämissen (S. 311, 318). Geplant wird, was lösbar und im Takt umsetzbar ist (S. 310).
3. **Arbeit:** Jeder zieht sich Aufgaben selbst, gebunden an die Priorisierung (S. 290). Das ist zugleich die Selbstbeauftragung nach N12 (`team-setup.md`).
4. **Prüfung:** Der Agility Master prüft Qualität, Prozess, Einhaltung der Vorgaben und Sicherheit (**Richtung Gruender**, N12), die Prüfzelle prüft je Auftrag (**Richtung Gruender**, N11). Die Reihenfolge ist *Abgeleitet*.
5. **Abnahme:** Der PO nimmt inhaltlich ab, wenn das Ergebnis qualitätsgeprüft ist (**Richtung Gruender**, N12; im Buch S. 319). Offenes geht zurück ins Backlog (S. 292).
6. **Etappe:** Am Ende der Einheiteniteration nimmt der Einheiten-PO das Feature ab (**Richtung Gruender**), wenn die Summe der User Stories seine Kriterien erfüllt (**Richtung Gruender**, N18). Seit 2026-11-04 hat eine Etappe keine Dauer: Die nächste beginnt für alle, wenn alle Features der laufenden abgenommen sind (Eintrag 038).

**Richtung Gruender (2026-11-04):** Vor der Umsetzung steht eine Planung. Die E-PO übersetzen die Ziele in Features je Etappe und stimmen Abhängigkeiten untereinander ab, danach planen die T-PO mit T-AM und T-UT bis zu vier Sprints je Etappe und schätzen die Laufzeit je Sprint. Gruender und das Sparring entscheiden über die Vorlage oder geben einen Impuls. Ablauf und Tore: `../bootstrap/START.md`, „Planen und umsetzen“, und Eintrag 038. Kriterien von Features und Stories sind bis zum Antrag versioniert änderbar, danach gesperrt.

## Gegenposition

- **Größe:** Das Buch warnt vor Kleinteiligkeit. Kleine Aufgaben aus vielen Kontexten erhöhten die Kontextwechsel, und festgeschriebene Wege verbauten andere Lösungen (S. 88 f.). Für Agenten kosten Kontextwechsel Tokens. Die Grenze „eine Iteration“ ist bei Takten von einem Tag eng.
- **Wer schreibt Kriterien:** Im Buch formuliert der PO die Kriterien je Aufgabe und holt die Zusage (S. 318), das Team entscheidet über das Wie (S. 309), und das reife Team schreibt Kriterien selbst (S. 310). Hier bleibt das auch beim reifen Team beim PO, weil das UT keinen Schreibzugriff auf Kriterien des eigenen Auftrags hat (`../model/policies/unvereinbarkeiten.yaml`, UV3). Enger als im Buch ist nur dieser letzte Punkt.
