# Plattformen bilden: wann, wie, wann nicht

**Richtung Gruender (2026-11-01):** Aus dem Buch wird übernommen, wann und wie Plattformen gebildet werden, um Doppelaufwände innerhalb der Teams nicht aufzulösen, sondern zumindest zu reduzieren. Die übergreifende Motivation ist, Tokenkosten zu optimieren. Das ist nicht zwingend und wird gesund abgewogen, siehe Buch.

Status: Entwurf. Ergänzt `strukturen-bauen-und-aufloesen.md` und den Katalog in `../unternehmensmodell/10-plattformen-und-unternehmensarchitektur.md`, 2.

## Was das Buch hergibt

**Es ist knapper, als Gruender es in Erinnerung hat.** Das Wort „Plattform“ steht nur auf wenigen Seiten, meist für den Transformationsmonitor (S. 117, 150, 206) oder im Bild (S. 161). Werkzeugteams gibt es nur auf S. 162. Eine zentrale Plattform verlangt es für die Transformation, als Pflicht (S. 115, 117, 150). Das Buch nennt keinen Oberbegriff, kein Gründungsverfahren, kein Preismodell und nichts zur Auflösung einer Plattform oder eines Werkzeugteams, und außer der Grenze von drei Ketten (S. 139) und dem Durchschnitt von mindestens 200 Teams (S. 162) keine Schwellenwerte. Zur Auflösung von Strukturen allgemein: S. 135 (temporäre Teams, Kostenwarnung), 190, 203, 243, 321, 467. Die „sehr klar definierten Prämissen“ (S. 161) zählt es nicht auf. Der Rest verteilt sich auf Werkzeuge und Standards (S. 157–162, 403 f.), Querschnittsteams (S. 393–400), Typ C (S. 423 f.) und Governance-Teams (S. 197–202).

## Wann

| Signal | Buch |
|---|---|
| Mehrere Lösungen für dasselbe Problem, als Folge dezentraler Verantwortung | S. 157 |
| Streuung: Kosten steigen, Kompetenzen driften, Interoperabilität sinkt. Das Buch nennt das eines der größeren Unternehmensrisiken | S. 158 |
| Der Bedarf kommt aus den Teams, wegen Auslastung und eigener Wirtschaftlichkeit | S. 158 |
| Ein Aggregationsteam erkennt Synergien und schafft eine einheitliche Lösung. Dieselbe Synergiesuche löste auf S. 160 aber auch das Auslagern von Verantwortung aus | S. 376, 160 |
| Ein Team stößt trotz Maximalgröße an seine Grenze, jeder weitere Auftrag bringt neuen Abstimmungsaufwand | S. 422 |
| Mehr als drei Wertschöpfungsketten je Team | S. 139 |
| Bestimmte, nicht benannte Governance-Gründe können eine Ausnahme vom dezentralen Weg verlangen | S. 403 |

## Wann nicht

- **Mut zur Redundanz,** unter Prämissen. Die einzige genannte ist die Wirtschaftlichkeit (S. 158).
- **In der frühen Phase** scheitert gerade der zentrale Ansatz, weil Teams und Aggregationsstrukturen zu verschiedene Ideen verfolgen (S. 403).
- **Vor die Klammer ziehen** ist ein traditionelles Managementprinzip. Mit wachsendem Umfang wirkt es kontraproduktiv (S. 159, 399). Abstimmungsaufwand frisst bei steigender fachlicher Komplexität die Optimierung auf (S. 159).
- **Unbeliebte Aufgaben abgeben** ist keine Plattform. Teams geben sie samt Verantwortung ab, und daraus entstehen Abhängigkeiten (S. 399, 160).
- **Mehr Helfer** sind die Fehlentwicklung. Richtig wäre gewesen, Prozesse und Werkzeuge so zu vereinfachen, dass die Teams die Aufgaben selbst erledigen (S. 399).
- Die Antwort wird für jeden Prozess und jedes Werkzeug gesondert betrachtet (S. 403). Das Spannungsfeld zwischen Standard und Maßlösung ist nicht auflösbar (S. 507).

## Wie

1. **Dezentral zuerst, im Hintergrund der Standard.** Die Organisation schafft sich Werkzeuge, und parallel entsteht eine standardisierte zentrale Lösung (S. 403). Mit steigendem Kostendruck griffen die Teams von selbst zum Standard, auch wenn er nicht ganz passte (S. 403, 507).
2. **Vorbereiten:** Vor der Nutzung fremder Werkzeuge standen viele Iterationen eigener Optimierung (S. 162). Neue Prozesse wurden nicht vollständig ausgearbeitet, den Rest ergab ein Durchlauf mit freiwilligen Teams (S. 401). Ein Team muss Voraussetzungen erfüllen, bevor es einen neuen Prozess bedient (S. 402).
3. **Gemeinsamer Werkzeugbestand:** Einheitliche Werkzeuge stehen bereit, jedes Team erwirbt, was es braucht, und setzt es selbst ein. Für sein Ergebnis steht weiter das Team ein; versagt ein Werkzeug, meldet es das dem Support.
4. **Ohne Abstimmung nutzbar:** Angebot und Nutzung müssen ohne menschliche Interaktion funktionieren, Kontakt erst, wenn die Dokumentation nicht hilft (S. 162). Typ C: Bestellkatalog und Informationsplattform statt Direktkontakt, Anforderungen werden standardisiert gesammelt und priorisiert (S. 424).
5. **Wahlfreiheit:** Wer eine eigene Lösung nutzen will, zahlt die Schnittstelle selbst (Beispiel S. 404). Anpassungsoptionen wurden weniger genutzt als erwartet (S. 159).
6. **Entlasten, ohne Verantwortung abzunehmen** (S. 393, 304). Die Teams sind neben der Geschäftsführung auch Auftraggeber der Querschnittsteams (S. 393). Vorgaben wirken möglichst „by default“ (S. 199, 305).
7. **Erfolg messen:** Angebotsqualität, wenige Unterstützungsanfragen, Tempo bei neuen Anforderungen (S. 162).

## Bei Agenten (*Vorschlag*)

Die Zahl aus dem Buch taugt nicht als Regel. Ein Werkzeugteam versorgte im Schnitt mindestens 200 Teams (S. 162), das ist ein berichteter Durchschnitt aus einem großen Unternehmen. Das Buch nennt keine Messwerte. Bei Agenten lässt sich der Aufwand je Aufgabe direkt messen:

| Schritt | Vorschlag |
|---|---|
| Sammeln | **Richtung Gruender:** Vorschläge zu möglichen Plattformfunktionen werden über die Einheiten beim Architekten gesammelt, wenn es wiederkehrende Aufgaben sind, die man standardisieren oder deterministisch abbilden kann. |
| Erkennen | Der Agility Master einer Einheit sieht denselben Aufwand in mehreren Teams, aus den Buchungen der Plattform P12 (**Richtung Gruender**: AM erkennt Doppelaufwand, `strukturen-bauen-und-aufloesen.md`). |
| Abwägen | Einsparung an Tokens über zwei Unternehmensiterationen gegen Bau, Betrieb und Abstimmung, mit Hypothese und Stichtag. Lohnt es nicht, bleibt die Redundanz, und das steht im Log. |
| Bauen | am einfachsten Mittel zuerst: Skript vor Skill, Skill vor Agent, lokaler MCP-Server oder Python-Skript vor Dienst. |
| Nutzen | ohne Abstimmung, über eine Funktionsschnittstelle mit Dokumentation. Die Nutzung ist frei, außer bei Geld, Nachweis, Identität und Vorgaben. |
| Messen | Tokens je Aufgabe vorher und nachher, Supportanfragen, Zeit bis zur Umsetzung neuer Anforderungen. Sinkt der Aufwand nicht, wird aufgelöst. |
| Auflösen | Zu Plattformen sagt das Buch nichts; es warnt aber vor virtuellen Teams, die nicht aufgelöst wurden und Kosten trieben (S. 135). Eintrag im Log, Verbleibsliste (zu jeder bisherigen Aufgabe ihr neuer Ort oder die Streichung), Team bekommt die Aufgabe zurück. |

## Gegenposition

**Der Grundstock (Richtung Gruender, `../bootstrap/README.md`) geht bei den werkzeugartigen Teilen gegen das Buch.** Für Werkzeuge lässt das Buch zuerst dezentral bauen, und der zentrale Ansatz scheitert früh (S. 403). Für Transparenz und Prozessführung hatte es dagegen eine zentrale Pflichtlösung (S. 115, 117, 150). Für den Grundstock spricht: Agenten haben keine verschiedenen Ideen aus eigener Motivation, der Determinismus ist hier der Zweck, nicht die Einsparung, und Geld, Nachweis und Vorgaben ließen sich als Governance-Gründe lesen (eigene Lesart, S. 403 nennt sie nicht). Für Ziele und Backlog und für Buchung fehlt die Erfahrung, also lässt sich noch nicht wissen, was sie brauchen. *Vorschlag:* den Grundstock so dünn wie möglich anlegen.
