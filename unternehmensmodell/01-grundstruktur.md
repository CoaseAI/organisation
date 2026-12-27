# 01 · Grundstruktur – wie das Modell ein großes Unternehmen aufbaut

> Allgemeines Beispiel. Alle Angaben sind Annahmen für das Modell und nicht validiert.

Stand: 2026-10-19 · Status: Entwurf v0.1 zur Freigabe

Zweck: das abstrahierte Bild eines arbeitsteiligen Großunternehmens als Grundstruktur, auf die Mandate, Fähigkeiten und Codes aufsetzen:
- Rang und Aufgabenart jeder Einheit,
- die Fachgebiete und wie sie sich in den Einheiten wiederholen,
- was davon ein neues Unternehmen wirklich braucht.

Die Ablauforganisation dazu steht in `02-ablauforganisation.md`.

---

## 1. Jede Einheit hat einen Rang und eine Aufgabenart

### 1.1 Ränge

Das Modell unterscheidet Ränge, weil mit dem Rang festliegt, wie weit eine Entscheidung reichen darf.

| Ebene | Beispiel | Wofür die Ebene da ist | Was ein Agent hier vorfindet |
|---|---|---|---|
| E0 | Unternehmensleitung | Richtung geben, Ressorts zuschneiden | Entscheidungen, die bei Menschen bleiben |
| E1 | Ressort oder Gesellschaft | für ein Ergebnis einstehen | wenige, weit reichende Fälle |
| E2 | Bereich | ein Sachgebiet ordnen | Vorgaben und deren Auslegung |
| E3 | Abteilung | Leistung entwickeln | Konzepte und Planung |
| E4 | Gruppe | eine Zielgruppe versorgen | die meisten wiederkehrenden Vorgänge |
| E5 | Team, Standort, Schicht | die Leistung erbringen | Ausführung nahe am Kunden |

Wer nur die oberen Ränge beschreibt, sieht fast nur Steuerung. Das Modell beschreibt deshalb auch die ausführende Ebene, und zwar in der Ablauforganisation (`02`).

### 1.2 Welche Art von Aufgabe eine Einheit hat

Die Aufgabenart entscheidet, welche Codes und Grenzen eine Rolle braucht.

| Typ | Kürzel | Kern | Woran man ihn erkennt |
|---|---|---|---|
| Leitung | LTG | eine Einheit als Ganzes führen | entscheidet in Grenzen und vertritt die Einheit |
| Governance / Steuerung | GOV | Regeln setzen und ihre Einhaltung prüfen | andere müssen sich danach richten |
| Partner | BP | ein Fachgebiet in einer Einheit vertreten | berät eine Leitung und setzt Vorgaben vor Ort um |
| Querschnitt / Shared Service | QS | für andere Einheiten arbeiten | hat ein Angebot, das man abrufen kann |
| Operations / Wertschöpfung | OPS | Leistung für zahlende Kunden | ohne sie entsteht kein Umsatz |
| Büro der Leitung | STAB | der Leitung zuarbeiten | liefert Vorlagen und stimmt sie ab |
| Programm / Projekt | PRG | eine befristete Veränderung | endet, wenn das Ziel erreicht ist |

STAB bezeichnet hier den **Funktionstyp** „Büro der Leitung“. Er ist nicht dasselbe wie die Kern-Rolle **Stab** aus dem Arbeitsbeziehungs-Kern (liest,
bereitet auf, spricht nie mit der Gegenseite).

Zugeordnet wird nach der Frage, wer die Leistung empfängt und was ohne sie fehlen würde, immer im Vergleich zur Einheit darüber. Einzelne Wörter wie „steuern“ reichen dafür nicht, weil fast jede Rolle irgendetwas steuert.

### 1.3 Mischung je Ressortart

*Annahme* für die Besetzung der oberen Ränge im Simulator, abgeleitet aus dem Zweck des Ressorts:

| Ressortart | Schwerpunkt | Ergänzung |
|---|---|---|
| Gesamtleitung | GOV | STAB, PRG |
| Zentrale Querschnittsressorts | QS | GOV, BP |
| Geschäftsfelder | OPS | GOV, BP, QS |

Gezählt werden Rollen, nicht Personen: Eine ausführende Rolle kann viele Instanzen haben, eine steuernde oft nur eine.

### 1.4 Nach unten ändert sich die Mischung

- In zentralen Ressorts beginnt es mit Vorgaben und endet bei Diensten, die abgerufen werden.
- In Geschäftsfeldern gibt es Ausführung auf jedem Rang. Regeln zu Sicherheit und Methode können auf mehreren Rängen stehen, deshalb braucht das Modell eine Vorrangregel (Abschnitt 5, Regeln 3 und 4).
- Veränderungsarbeit liegt in Projekten oder in der Linie. Das Modell erlaubt beides.

---

## 2. Fachgebiete und ihre drei Pole

### 2.1 Fachgebiete

Jedes Fachgebiet wird danach beschrieben, wer die Regel setzt, wer sie in der Einheit vertritt und wer die Arbeit abnimmt.

| Familie | Regel (GOV) | Vertretung in der Einheit (BP) | Abrufbare Leistung (QS) |
|---|---|---|---|
| Finanzen | Planung, Bilanzierung, Kontrollen | Controlling für eine Einheit | Buchen, Rechnen, Zahlen vorbereiten |
| Personal | Bedingungen für Beschäftigte | Ansprechperson für Leitungen | Abrechnen, Verwalten, Einstellen |
| IT, Daten, Informationssicherheit | Architektur und Schutzvorgaben | IT-Ansprechperson der Einheit | Arbeitsplätze, Anwendungen, Betrieb |
| Einkauf | Beschaffungsregeln | dezentraler Einkauf | Anfragen, Bestellen, Disponieren |
| Recht, Compliance, Datenschutz | Pflichten und Meldewege | Verantwortliche je Einheit | Beratung im Einzelfall |
| Sicherheit, Qualität, Resilienz | Managementsystem, Vorsorge | Beauftragte je Einheit | Meldestelle, Auswertung |
| Kommunikation, Marketing | Auftritt und Planung | Ansprechperson je Geschäft | Presse, Kampagnen |
| Strategie, Organisation | Zielbild und Aufbau | Entwicklung je Gesellschaft | Analysen, Beratung im Haus |
| Immobilien | Grundsätze für Flächen | – | Bewirtschaftung |
| Markt und Leistungserstellung | – | – | Arbeit der Geschäftsfelder (OPS) |

### 2.2 Was man je Fachgebiet klären muss

Damit nichts doppelt oder gar nicht geschieht, beantwortet jedes Querschnittsgebiet vier Fragen:
- Wer legt die Regel fest (GOV)?
- Wer erledigt die wiederkehrende Arbeit (QS)?
- Wer ist in der Einheit ansprechbar (BP)?
- Wo liegen Daten und Werkzeuge (System)?

Ein abrufbarer Dienst braucht außerdem eine Annahmestelle, Menschen oder Agenten, die abarbeiten, eine Verteilung der Arbeit und jemanden, der die Güte prüft.

### 2.3 Wiederholung in den Einheiten

- **Gleiches Muster:** Große Einheiten bilden oft die Fachgebiete der Zentrale bei sich nach. Jede Kopie ist eine weitere Schnittstelle, die Abstimmung kostet.
- **Zwei Bindungen:** Eine solche Rolle folgt fachlich der Regelstelle und disziplinarisch der eigenen Leitung. Das Modell führt beide Beziehungen getrennt, damit sichtbar ist, wer was verlangen darf.
- **Unklare Eltern:** Dieselbe Aufgabe kann in verschiedenen Einheiten an verschiedenen Stellen hängen. Das Modell ordnet nach der Aufgabe, nicht nach der gewachsenen Stelle.
- **Auftraggeber:** Die Vertretung in der Einheit sammelt den Bedarf, begründet ihn und gibt den Auftrag an den Dienst.
- **Leitung einer Gesellschaft:** Sie deckt mindestens Gesamtführung, Finanzen und Personal ab und handelt in festgelegten Wertgrenzen. In kleinen Gesellschaften hält eine Person mehrere dieser Rollen (**Gründermuster**).
- **Drei Sicherungen:** Ausführung prüft sich selbst, Governance prüft die Ausführung, eine unabhängige Stelle prüft beides.

### 2.4 Welche Rollen bestellt werden (hier steht die gültige Liste)

Zu den bestellten Rollen gehören:
- Datenschutz
- Informationssicherheit
- Compliance
- Notfallmanagement
- branchenrechtlich bestellte Sicherheitsverantwortliche (z. B. Produkt- oder Anlagensicherheit)

Sie haben eine eigene Verantwortung. Je nach Recht sind manche von ihnen in ihrem Fach an keine Weisung gebunden und dürfen einen Vorgang anhalten.
Darum sind es im Modell **eigene Rollen mit Sonderrechten**, nie Teil eines Partner-Mandats. **Wo die Rolle besteht, ist sie immer mit einem Menschen
besetzt.** Ab wann sie besteht, regelt `03-governance-bausteine.md`, Abschnitt 4.

---

## 3. Aus Aufgabenbeschreibungen Mandate machen

### 3.1 Gliederung einer Aufgabenbeschreibung

```
Zweck            – warum es die Rolle gibt
Verantwortung (A) – wofür jemand einsteht
Durchführung (R)  – was die Rolle tut
Mitwirkung (C)    – wessen Arbeit sie mitberät
Besonderes        – Gremien, bestellte Rollen, Doppelfunktion, fachliche Führung, Wertgrenzen
```

### 3.2 Was nach Rang zu erwarten ist

*Annahme:* Oben besteht eine Beschreibung vor allem aus Verantwortung in allgemeinen Zielen, unten vor allem aus konkreten Tätigkeiten. Daraus folgt für das Modell:

- Fähigkeiten eines Agenten leitet man aus den unteren Rängen ab, dort ist die Arbeit beschrieben.
- Mitwirkung sagt selten, was genau ausgetauscht wird. **Genau hier setzen Beziehungen mit Codes an.**
- Informationspflichten stehen oft versteckt unter der Verantwortung. Das Modell macht sie zu eigenen Codes.
- Wertgrenzen ohne Zahl lassen sich nicht prüfen. Fehlt die Zahl, wird sie im Interview geklärt.
- Vetorechte und letzte Entscheidungen sind die Stellen, an denen der restriktivere Wert gewinnt.
- Gibt es einen Prozesskatalog, ergeben sich Beziehungen aus den Schritten, an denen eine Rolle verantwortet und eine andere mitwirkt (`08`, Abschnitt 1, Schritt 3).

### 3.3 Abbildungsregel Aufgabenbeschreibung → coaseAI

| Teil der Beschreibung | coaseAI-Baustein |
|---|---|
| Zweck | Zweck des Mandats |
| Verantwortung (A) | **immer ein Mensch, nie ein Agent** (Prinzipal: Person oder Rechtsträger mit benanntem Verantwortlichen, Kern, Punkt 12.10) |
| Durchführung (R) | Fähigkeiten (`cap.*`, `07`, Abschnitt 3) – Kandidaten für L3–L4 |
| Mitwirkung (C) | Beziehung zwischen Funktionstypen mit `reason_code`s |
| Informationspflichten | `info.share`-Codes |
| Wertgrenzen | Kind-Codes `*.tier1–3` und kumulative `limits` |
| Veto, Letztentscheid, bestellte Rolle | L0 für Agenten; restriktiv gewinnt |
| fachliche Führung | zweite Beziehung `functional` neben `line` |
| Gremium | Beziehung zum Gremium (`board.*`); die Stimmabgabe bleibt beim Menschen |

---

## 4. Was Arbeitsteilung mit Agenten kostet

*Annahme:* Klassische Großunternehmen teilen Arbeit fein auf. Für ein Modell mit Agenten folgt daraus:

| Merkmal der klassischen Teilung | Folge im Modell |
|---|---|
| viele enge Zuständigkeiten | Spezialisierung ist mit Agenten günstig |
| Ebenen ohne eigene Entscheidung (Durchreicher-Ebenen) | entfallen |
| mehrere gleiche Einheiten nebeneinander | **eine Rolle mit n Instanzen** statt n Rollen |
| dieselbe Regel an mehreren Stellen | jede Familie hat eine Regelstelle; Einheiten dürfen nur verschärfen |
| viel Abstimmung | Abstimmung wird zu Codes mit Grenzen |

Der Gedanke dahinter geht auf die Frage von Coase zurück, warum man etwas im Unternehmen hält: Ein zusätzlicher Agent ist billig, eine zusätzliche Schnittstelle nicht,
denn sie braucht Codes, Grenzen und einen Menschen, der für sie einsteht.

### 4.1 Was wann gebraucht wird

Drei Klassen:
- **Tag 1:** gesetzlich zwingend oder für das Risiko unverzichtbar
- **ab Auslöser:** mit Verweis auf die Größenstufen in `03`, Abschnitt 4
- **entfällt:** im Modell nicht nachgebaut

| Familie | GOV | BP | QS |
|---|---|---|---|
| Finanzen | Tag 1: Buchführung, Steuern, Zahlungsregel mit Ausgleichspaket (`03`, Stufe 0) | ab Stufe 2 (mehrere Kostenstellen) | Tag 1: Agenten-Pool plus externe Steuerberatung |
| Personal | ab dem ersten Menschen: Arbeitsrecht, Arbeitsschutz-Grundpflichten | ab mehreren Teams | ab dem ersten Menschen: Abrechnung (extern möglich) |
| IT, Daten, Informationssicherheit | Tag 1: Identitäten, Zugänge, Sicherheitsrichtlinie | ab mehreren Geschäftsfeldern | Tag 1: Agenten-Pool |
| Recht, Compliance, Datenschutz | Tag 1: Verzeichnis der Verarbeitungen, Meldeweg; bestellte Rollen ab gesetzlicher Schwelle | ab Stufe 3 | extern (Anwalt) |
| Einkauf | ab Stufe 2 | ab Stufe 3 | Tag 1: Katalogabruf durch Agenten |
| Sicherheit, Qualität, Resilienz | ab dem ersten Kundenvertrag mit Anforderungen; bestellte Rollen ab Pflicht | ab Stufe 3 | ab Stufe 3 |
| Kommunikation | Tag 1: eine Stelle für Außenkommunikation (Gründer) | – | Agent für Entwürfe |
| Strategie, Organisation | Tag 1: Organisationsdesign und Mandatsregister (Organisations-Agent) | – | – |
| **entfällt** | Regelwerke je Kopie eines Fachgebiets, Planung auf vielen Ebenen | eigene Regeln der Partnerrollen | Durchreicher-Ebenen, IT an der IT vorbei, doppelte Einheiten |

Daraus folgt die Tag-1-Struktur des Startpfads (`08`, Abschnitt 3):
- **Wertschöpfungsteams** nach der Ablauforganisation (`02`)
- **Familien** nur als GOV-Leitplanken und bestellte Rollen
- **QS** als Katalog-Pools ohne eigenes Team

---

## 5. Modellregeln: wonach das simulierte Unternehmen gebaut wird

1. **Rolle statt Kästchen.** Eine Rolle ist ein Blueprint (`internes Dokument`); eine Einheit ist eine Instanz plus Zuordnung. Umhängen ist kein Verwaltungsakt.
2. **Gleiches einmal beschreiben.** Gleiche Aufgaben werden eine Rolle mit n Instanzen; nur Datenzugriff und Gegenüber wechseln.
3. **Doppelte Bindung sind zwei Beziehungen.** Eine Rolle, die ein Fachgebiet in einer Einheit vertritt, hat `line` (disziplinarisch) und `functional` (fachlich). Wirksam ist der restriktivere Wert.
4. **Eine Regelstelle je Familie.** Vorgaben entstehen zentral; Einheiten verengen sie, erweitern sie nie.
5. **A ist immer ein Mensch.** R wird zu Fähigkeiten, C zu Beziehungen mit Codes, Informationspflichten zu `info.share`. Wie das mit der kollektiven Teamverantwortung der Ablauforganisation zusammengeht, ist Designentscheidung D1 (`02`, Abschnitt 6).
6. **Typ und Rang bestimmen den Rahmen.** Der Funktionstyp ist das erste Merkmal eines Blueprints; die Ebene setzt die Decke der Autonomie und die Wertstufe.
7. **Bestellte Rollen bleiben menschlich.** Sonderrechte (Veto, Stilllegung, Weisungsfreiheit) wirken als L0 für jeden Agenten.
8. **Klein anfangen, bei Last teilen.** Start im Gründermuster mit mehreren Rollen in einer Hand. Geteilt wird, wenn eine Beziehung zu viele `ask`-Fälle erzeugt oder ein Risiko eine eigene Verantwortung verlangt (`internes Dokument`).

---

## 6. Weg a: die klassische Referenzstruktur als Vorlage zum Nachbauen

```
Unternehmensleitung (Mensch) ─ Gremien
 ├─ STAB: Büro der Leitung, Strategie, Organisationsentwicklung
 ├─ GOV: je Familie ein Regel-Blueprint (Finanzen, Personal, IT/Daten, Einkauf, Recht/Compliance/Datenschutz, Sicherheit/Qualität, Kommunikation)
 ├─ QS: Dienst-Pools je Familie, je Pool ein Mensch, der dafür einsteht
 ├─ Geschäftsfelder (OPS) – je Geschäftsfeld:
 │    ├─ LTG (Führung, Finanzen, Personal, Fachliches – anfangs in einer Hand)
 │    ├─ BP: Instanzen eines gemeinsamen Partner-Blueprints (line + functional)
 │    └─ operative Teams (E5)
 ├─ PRG: befristete Vorhaben mit Lenkungskreis; der Agent endet mit dem Vorhaben
 └─ bestellte Rollen (Mensch): Liste in 2.4
```

Die Referenzstruktur ist bewusst die Aufbauorganisation eines klassischen Großunternehmens. Ob die Ablauforganisation (`02`) sie überlagert oder
ersetzt, ist Designentscheidung D11 (`02`, Abschnitt 6). Für den Startpfad (Weg b) gilt nicht diese Struktur, sondern der Bedarf aus 4.1.
