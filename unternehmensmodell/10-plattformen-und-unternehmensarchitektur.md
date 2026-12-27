# 10 · Plattformen und Unternehmensarchitektur – deterministische Anker, Single Point of Truth, Unternehmensarchitekt

> **Lesehinweis 2026-11-01** (*Abgeleitet* aus Richtung Gruender): Gruender hat die Fragen N1–N25 beantwortet (`../decisions/system/`), dieses Dokument ist darauf gezogen. L0–L4 ersetzt die Mandatsstufen (Umrechnung: `README.md`). Die Trennung läuft im Team, die Prüfzelle bleibt je Auftrag. In der Einheit entscheidet das Einheiten-Tandem, darüber der Stabs-Agent im Rahmen. Es gibt immer eine Einheit, auch mit nur einem Team, und die Minimalversion (7.2) ist ausgesetzt. Wo Gruender als Freigeber steht, gilt N14: Gruender und das Sparring sind gleichberechtigt, bei Uneinigkeit entscheidet Gruender. Rechnungen und Beispielzahlen stammen aus dem früheren Stand.

> Allgemeines Beispiel mit Anwendung auf coaseAI. Quelle ist das veröffentlichte Buch des Gründers (Seitenangaben „S.“ wie in `02`).
> Keine personenbezogenen Daten Dritter (`internes Dokument`). Alle Zahlen und Dienstnamen sind
> Beispiele oder gekennzeichnete Annahmen und vor Umsetzung zu prüfen.

Stand: 2026-11-01 · Status: **Entwurf v0.2a, nicht freigegeben** · Ergänzt `09-qualitaetsarchitektur.md` (Q15) ·
Lesehilfe wie in `09` · Maschinenlesbares Modell: `../model/`

Zweck: festlegen, welche Querschnittsthemen das Unternehmen als **Plattformen mit deterministischen Ankern** bereitstellt, welche **unumstößlichen
Prinzipien** gelten, wo die **eine Wahrheit** über das Unternehmen liegt und wie Gruender und das Sparring mit einem **Unternehmensarchitekten** auf allen
Ebenen am System arbeiten. Abschnitt 7.2 hält die Minimalversion fest, die Gruender ausgesetzt hat; was von Anfang an steht, sagen Abschnitt 2 und `../bootstrap/README.md` (*Abgeleitet*).

---

## 1. Unumstößliche Prinzipien

**Richtung Gruender (2026-10-31):** Es gibt unumstößliche Prinzipien. Einheitliche Themen liegen in Plattformen, etwa MCP-Servern, die
bestimmte Fachlichkeiten deterministisch abbilden. AWS wird Plattform, sobald der Prototyp des L4-Unternehmens Gruenders Rechner verlässt.

**Richtung Gruender (2026-11-01):** Die Prinzipien werden in drei Gruppen aufgeteilt: Organisation (Aufbau und Abläufe, beim Architekten), Technik (der Unterbau, beim Architekten, etwa das Plattformprinzip: Organisation, Teams und Agenten arbeiten gegen MCP-Server als deterministischen Zwischenpunkt) und Steuerung (aus Sicht von Gruender und dem Sparring, beim Stabs-Agenten). Zuordnung: Feld `gruppe` in `../model/principles.yaml`, Überblick im `../README.md`. Weitere Prinzipien aus dem Buch stehen bisher nur dort, in `../model/principles.yaml` noch nicht. *Abgeleitet:* Gruenders weitere Prinzipien stehen in `../model/principles.yaml` als `RP1`–`RP17`, nicht als unumstößlich gesetzt.

**Richtung Gruender (N9, N16):** Unbrechbar sind ethische Regeln, Regeln von Anthropic/Claude und Budgetgrenzen, außerdem gibt es kein Cashout, keinen Kundenkontakt und keine Veröffentlichung auf einer Webseite ohne Freigabe. Die Invarianten 1–9 und die Sicherheitsrichtlinie gehören dazu (`../model/policies/unumstoesslich.yaml`). *Abgeleitet:* Die Prinzipien U1–U16 unten bleiben daneben *Vorschlag* (PE1), soweit sie nicht selbst Invarianten sind (U1, U9, U13).

**Unumstößlich heißt** (*Vorschlag*): Kein Agent, keine Einheit und kein Arbeitskreis kann ein Prinzip ändern oder aussetzen. Eine Änderung ist eine
L2-Entscheidung von Gruender und dem Sparring (N14) mit Eintrag in `../decisions/system/`. Wo möglich, ist das Prinzip **technisch
erzwungen** (Policy, Kontostruktur, Schnittstelle), nicht nur beschrieben. Jedes Prinzip nennt, was es erzwingt (Spalte „Checked by“); Phase-0-Stand in `../model/principles.yaml`.

| # | Prinzip | Herkunft | Checked by (Phase 0 → Phase 2) |
|---|---|---|---|
| U1 | Kein Agent trägt ein A. | Invariante 1 | Linter LR1 (jeder Agent hat `responsible_human`) → unverändert |
| U2 | **Einheitliche Fachlichkeit ist eine Plattform.** Zahlen, Fristen, Rechte, Zustände und Übergaben kommen aus Plattformen mit deterministischer Schnittstelle (MCP), nie aus einer Modellausgabe. Agenten rechnen keine Werte von Bedeutung selbst. | **Richtung Gruender** für gewisse einheitliche Themen (MCP); die Ausdehnung auf alle Zahlen, Fristen und Rechte ist *Vorschlag*; `09`, Q15 | Review → Gateway: Werkzeuge nur über P8 |
| U3 | **Jede Plattform hat ein Owner-Team** im Querschnitt, das sie neben seinen eigentlichen Aufgaben betreibt und weiterentwickelt. Die Teams sind seine Auftraggeber (S. 393). | **Richtung Gruender** am Beispiel Controlling; die Verallgemeinerung auf jede Plattform ist *Vorschlag*; Buch | Linter LR9 |
| U4 | Plattformen **entlasten, ohne Verantwortung abzunehmen** (S. 393). Keine stellvertretende Bestätigung von Pflichten (`compliance.confirm.on_behalf`, L0). | Buch; `03`, 3.2 | reservierter Name, Linter LR4 |
| U5 | **Jede Übergabe zwischen Teams läuft über den Übergabe-Bus.** Keine Seitenkanäle. | **Richtung Gruender** (Queueing gegen Doppelarbeit); „jede Übergabe“ und „keine Seitenkanäle“ sind *Vorschlag* | Phase 0: Konvention (Issues) → P2 einziger Weg, Gateway |
| U6 | **Eine Quelle je Wahrheit:** Das Soll-Modell liegt im Single Point of Truth, der Ist-Zustand in der zuständigen Plattform (Abschnitt 4). | **Richtung Gruender** (ein Single Point of Truth, vielleicht eine Datenbank); „eine Quelle je Wahrheit“ ist *Vorschlag* | Linter LR13 (kein Ist-Wert im Soll-Modell) |
| U7 | **Wer eine Plattform betreibt, prüft sie nicht** (`platform.assess.own`). | `09`, Kette K4/K5 | Linter LR9 |
| U8 | Entscheidungen, Belege, Befunde und Übergaben sind **append-only** (`evidence.modify`, L0). | `../README.md`; `03`, 3.2 | Phase 0: Git-Historie, Branch-Schutz → S3 Object Lock |
| U9 | **Restriktiv gewinnt:** Policies kaskadieren Unternehmen → Einheit → Team und werden nach unten nur enger. | Invariante 2; `03`, 1.1 | Linter LR6 → SCP-Kaskade |
| U10 | **Kill-Switch** je Agent, Team, Einheit und Plattform, monatlich getestet. | Sicherheitsrichtlinie Nr. 10 | Linter LR1 (Feld `kill_switch`), Testprotokoll |
| U11 | **Werkzeuge transportieren Managementphilosophie** (S. 404): Eine Plattform fordert Eigenverantwortung ein, sie kontrolliert nicht. | Buch | Review (nicht automatisierbar) |
| U12 | **Mut zur Redundanz unter Prämissen** (S. 157 ff.): Ein Team darf eine eigene Lösung bauen, wenn es die Kosten trägt und die Plattform-Schnittstelle bedient (Beispiel Personalplanung mit Schnittstelle, S. 404). | Buch | Controlling: Kosten auf dem Team |
| U13 | Kennzahlen über Personen sieht nur die Person. | Invariante 7 | reservierter Name `people.metrics.individual` |
| U14 | **Welche Befugnis gilt, bestimmt die Plattform** aus Absender, Rolle und Mandat. Was ein Agent über sich selbst angibt, zählt nicht. | *Vorschlag* | Linter LR2 → der Launcher setzt die Identität, das Gateway prüft sie |
| U15 | **Was sich nicht zurücknehmen lässt, braucht einen Auftrag von anderer Stelle.** Der Entscheider legt ihn nicht selbst an, und das Werkzeug prüft vor der Ausführung, dass er vorliegt. | *Vorschlag*; `../playbooks/freigabeprozess.md` Schritt 5 | Linter LR8 → Sperre im Werkzeug |
| U16 | **Ist eine Prüfung unklar, gilt sie als nicht bestanden; der übrige Betrieb läuft weiter.** Fällt eine Vorprüfung aus, startet der Agent trotzdem, und ein Alarm meldet den Ausfall. | *Vorschlag* | Tests der Plattformen (Phase 1) |

---

## 2. Plattformkatalog

**Richtung Gruender (2026-11-01):** Bei einem lokalen Unternehmen laufen MCP-Server auf dem Rechner. Wo sie sich nicht einfach installieren lassen, sind es einfach Python-Skripte, die lokal ausgeführt werden, wenn Agenten die Plattform nutzen. Agenten dürfen selbst neue Plattformen für alle bauen, um Doppelaufwand zu reduzieren, im Rahmen des Budgets (`../playbooks/strukturen-bauen-und-aufloesen.md`).

**Richtung Gruender:** Eine Plattform des Unternehmens ist zum Beispiel das **Controlling**: ein MCP-Server mit Funktionen je
Rolle, der Planung, Forecast und Abrechnung vereinheitlicht; das Controlling-Team im Querschnitt ownt und entwickelt ihn. Dazu ein **Message Queueing**,
das Übergaben, Aufträge und Teilergebnisse zwischen Teams in Reihe bringt und Doppelarbeit vermeidet; weitere Plattformen (MCP, RAG u. a.) fangen
Volatilität ab, speichern sie und machen sie nachvollziehbar.

**Richtung Gruender (2026-11-01):** Der Grundstock bringt von Anfang an Basisplattformen als MCP-Server mit, die Themen werden noch festgelegt (`../bootstrap/README.md`): Controlling (P1), Ziele und Backlog (P11), Buchung des Aufwands (P12), Prozesse und Wertschöpfungsketten (P13), HR für Agenten (P9), Vorgaben (P4). Technische Plattformen laufen über API-Endpunkte, bewusst erstmal über die nativen Dienste des Cloud-Anbieters. Wann gemeinsame Strukturen sinnvoll sind: `../playbooks/plattformen-bilden.md`.

*Vorschlag* – Katalog (Phase-0-Stand und Prüfer in `../model/platforms.yaml`):

| # | Plattform | Zweck | Deterministischer Anker | Probabilistisch erlaubt | Owner | Herkunft |
|---|---|---|---|---|---|---|
| P1 | **Controlling** (MCP) | Planung, Forecast, Soll-Ist, Leistungserfassung, Abrechnung, interne Verrechnung inkl. **Modellkosten je Team** (2.1) | Rechnung, Buchungslogik, Plan-Ist, Fristen, Freigabestufen | Kommentarentwurf, Auffälligkeit als Signal | Q1 | Budgetwerkzeug für PO/AM, verdichtet für den Querschnitt, Justierung zurück (S. 396 f.); Kostendeckung je Team (S. 284 f.) |
| P2 | **Übergabe-Bus** (Message Queueing) | Aufträge, Teilergebnisse, Übergaben in Reihe; Doppelarbeit vermeiden (2.2) | Reihenfolge, Idempotenz, **Dublettenerkennung**, Claim mit Claim-Token, Fristen, Status, Rückverfolgung, **Nachfassprüfung**, **Wiederholungszähler** | Einordnen eingehender Aufträge in eine geschlossene Liste, Ähnlichkeitshinweis | Q3 | Ad-hoc-Themen und Schneeballeffekt (S. 369 f.); Redundanz (S. 157 f.) |
| P3 | **Wissen** (RAG und Gedächtnis) | Spec, Doku, Entscheidungen, Postmortems, Befunde, Impulskarten auffindbar und nachvollziehbar | Index, Versionen, Rechte, Herkunft (`info.provenance.*`), Zitatprüfung | Suche, Zusammenfassung mit Zitatpflicht (`09`, Q8) | Q3 (Inhalte: jeweilige Owner) | Holschuld (S. 438); Informationen verdichten (S. 363) |
| P4 | **Governance und Vorgaben** | **Richtung Gruender:** alle Vorgaben des Unternehmens, die Agenten berücksichtigen (Datenschutz, Security, Compliance, Architektur, Normungen). Monitor, Bibliothek, Pflichtenbestätigung, Audit-Dossier, Managementsystem (Abschnitt 3) | Ampel, Risiko je Vorgabe, Fristen, Erinnerung, Eskalation, **nicht aufschiebbare Risikostufen**, **befristete Ausnahmen** | Maßnahmenentwurf, Übersetzung für Prüfende | Q2 | Governance Monitor (S. 199 f.); Bibliothek (S. 201 f.); Pflichtenwerkzeug (S. 397); Audits (S. 405) |
| P5 | **Identität und Policy** | Identitäten, Agent Cards, Rechte, Policies, Unvereinbarkeiten, Kill-Switch | Policy-Prüfung vor jeder Rechtevergabe (`09`, 3.2); Policies **aus dem SPOT abgeleitet** (4.4) | – | Q3 | ADR-0003 |
| P6 | **Nachweis** | Belege, Hash-Kette, Zeitstempel, **Run-Records** | append-only, Zeugen, Zeitstempel – derselbe Mechanismus wie im Produkt (Transparency Log) | – | Q3; geprüft von der Prüfzelle | Nachweis je Lauf |
| P7 | **Prüfung** | Prüfsuiten, verdeckte Anker, Befundregister, Injektionsregister, Canary-Schlüssel, **Bewertungsagenten**, **Kampagnen-Prüfsätze** | getrennter Speicher, Schlüssel bei der Prüfzelle; Bewertungsagent ohne Werkzeuge, kann nur anhalten, ohne Urteil keine Freigabe | Prüfer (`09`, 4.1), Bewertungsagenten | **Prüfzelle** (nicht Q, U7) | Prüfgremium (S. 63 f., 131 f.) |
| P8 | **Laufzeit und Modellzugang** | Modell-Gateway (Modellwahl je Rolle, Kosten je Lauf an P1, Protokoll, Grenzen), Secrets, **Modell-Pins je Rolle**, **Canary bei Modell- oder Harness-Wechsel** | Grenzen je Agent, Kostenbuchung, Protokoll, Pin | – | Q3 | Canary vor jedem Wechsel |
| P9 | **Blueprint- und Agentenregister** („Personalwesen der Agenten“) | **Richtung Gruender:** aktuelle Liste der Agenten mit neuen und archivierten, Fähigkeiten, geleisteten Arbeitsstunden gesamt und Verortung. Blueprints (`07`), Mandate mit Version, Skills, Perspektivenprofile (`09`, 12.3), Agent Cards, Vertrauenswert, Reifestand | Pflichtfelder, Versionen, Freigabestatus | Vorschläge des Architekten | Q2 mit Arbeitskreis Organisationsentwicklung | Datenbasis (`02`, 2.1); Phase 0: Soll in `../model/`, Agentenliste und selbst Gebautes lokal in der Plattform (Laufzeit-Register, *Abgeleitet*, N17) |
| P10 | **Launcher** (neu) | **einziger Startpfad jedes Agentenlaufs:** Run-Ordner; Mandat, Perspektivenprofil und Budget aus dem SPOT; Modell-Pin aus P8; generierte Rechte aus P5; Ergebnisschema; Sperre je (Agent, Job, Gegenstand); signierter Run-Record an P6; Identität setzt der Launcher, nie der Agent | Start, Grenzen, Protokoll, Ergebnisprüfung – alles ohne Modell | nichts | Q3 | Team-Set-up für alle gleich (S. 287 ff.) |
| P11 | **Ziele und Backlog** (**Richtung Gruender**) | Unternehmensziele, Epics, Features, User Stories und Abnahmekriterien eintragen und per Status nachhalten, deterministisch | Status, Versionen, Kriterien vor Arbeitsbeginn | Entwurf, Ähnlichkeitshinweis | Q3 | Leitplanken-Kaskade (S. 366); `../playbooks/anforderungen-und-abnahme.md` |
| P12 | **Aufwandsbuchung** (**Richtung Gruender**) | wie viel Aufwand (Tokens) ein Agent in eine Aufgabe steckt, später Kosten je Ergebnis | Buchung aus dem Run-Record, keine Buchung von Hand | – | Q1 | kaufmännische Transparenz (S. 421); Kostendeckung je Team (S. 284 f.) |
| P13 | **Prozesse und Wertschöpfungsketten** (**Richtung Gruender**) | Unternehmensprozesse erstellen, festlegen, ändern; Durchläufe messen und nach Tokenkosten bewerten; Geschäftsprozesse und Qualitätsprozesse (Zulassung, Zertifizierung, gesetzliche Vorgaben) mit Abfolgen, Vier-Augen-Regeln, Qualitätskontrollen, Dokumentationsarten | Abfolgen, Regeln, Durchlaufmessung | Analyse, Vorschläge | Q2 | S. 257 trennt Prozess und Kette; `../playbooks/wertschoepfungsketten.md` |

**Owner „neben den eigentlichen Tasks“** (**Richtung Gruender**): Q1 erledigt die laufenden Controlling- und Finanzaufgaben und ownt dabei P1; Q2 betreibt
Governance und ownt P4 und P9; Q3 betreibt Plattform und Sicherheit und ownt P2, P3, P5, P6, P8, P10. *Abgeleitet* aus dem Katalog: dazu Q1 P12, Q2 P13, Q3 P11. Plattformarbeit ist Backlog des Owners,
priorisiert nach den Anfragen der Teams (`platform.request.*` über P2, *Vorschlag*). Prüfer jeder Plattform ist die Prüfzelle; P7 prüft die
Fehlerinjektion (U7).

### 2.1 Controlling-Plattform

**Richtung Gruender (2026-11-01):** Je Einheit wird ein Budget festgelegt und jede Woche dagegen gemessen, der Stabs-Agent stimmt es mit ab. Reicht das Budget der Querschnittseinheit nicht, wird eskaliert. Diese Plattform liefert die Zahlen (Kennzahl `budget_je_einheit`).

**Datenmodell** (*Vorschlag*): Kostenstelle = Team (und je Einheit eine Sammelkostenstelle für das Tandem); Konten nach dem Kontenrahmen der
Buchhaltung, dazu drei interne Konten: `modell` (Tokenkosten), `plattform` (Laufzeit, Speicher), `extern` (Freelancer, Werkzeuge); Perioden =
Monate; je Kostenstelle × Konto × Periode drei Werte: **Plan**, **Forecast**, **Ist**; dazu Umsatz je Team aus der Abrechnung. Modellkosten je Lauf
bucht P10 über P8 automatisch auf die Kostenstelle des Agenten (U2: Agenten rechnen keine Kosten selbst).

**Werkzeugschnitt je Rolle** (Beispielnamen der MCP-Werkzeuge; Namen sind keine `reason_code`s):

| Rolle | liest | schreibt (L3–L4) | Decke (L2) |
|---|---|---|---|
| PO-Agent eines Teams | `controlling.team.actuals`, `controlling.team.variance` | `controlling.team.forecast.propose`, `controlling.team.plan.comment` | – (Abgabe des Plans ist Decke: `plan.budget.submit`) |
| Teamcoach-Agent eines Teams | `controlling.team.actuals` (nur Modell- und Plattformkonten) | – | – |
| PO-Agent einer Einheit | `controlling.unit.actuals`, `controlling.unit.consolidated` | `controlling.unit.consolidate`, `controlling.unit.adjustment.propose` | – |
| Q1 (Plattform-Owner) | alles | `controlling.company.consolidate`, `controlling.period.close.prepare`, `billing.draft` | `controlling.adjustment.publish` (Justierung zurück, S. 397), `billing.send`, `plan.budget.adjust` |
| Einheitencoach-Agent, mit dem PO-Agenten der Einheit das Tandem (*Abgeleitet*) | `controlling.unit.actuals` | – | – |
| Stabs-Agent (**Richtung Gruender**, 2026-11-01: stimmt das Budget je Einheit wöchentlich mit ab und misst dagegen) | `controlling.unit.actuals`, `controlling.unit.plan` (*Vorschlag*: nur diese, keine Buchungen) | – | – |
| Gruender und das Sparring (N14) | Gesamtsicht | – | Planfreigabe, Zahlung (manuell, Vier-Augen-Ausgleichspaket `03`, 4) |
| Steuerberatung (extern) | Belege, Buchungen | – | – |

**Bottom-up-top-down-Planung** (S. 395 ff.; UC-06 in `06`) als Ablauf mit Codes aus `05`:
1. Q1 öffnet die Planungsrunde: `plan.contribution.request` an die PO-Agenten der Einheiten (Frist, Vorlage vorbefüllt aus Ist und Forecast).
2. Die Teams planen zuerst (`controlling.team.forecast.propose`); fehlende Rückläufe bleiben offen, **nie Nullmeldung**.
3. Die Einheit konsolidiert (`controlling.unit.consolidate`), markiert Abweichungen über Schwelle (Beispiel 10 %) und gibt ab: `plan.budget.submit`
   (Decke, PO-Agent der Einheit → Gruender).
4. Q1 konsolidiert das Unternehmen, der Arbeitskreis Unternehmenssteuerung (`09`, 11.3) bespricht; wenige Korrekturen gehen zurück:
   `plan.budget.adjust` (Decke bei Gruender).
5. Monatlich: `report.periodic.submit` aus der Plattform erzeugt, `report.kpi.explain_deviation` als Kommentar des PO-Agenten.

Die Plattform rechnet; der Agent liest, kommentiert und schlägt vor. **Zahlung bleibt manuell bei Gruender** (`../README.md`, Autonomiestufen).

### 2.2 Übergabe-Bus

**Stand 2026-11-01** (*Abgeleitet* aus N13, N22): Der Bus läuft lokal im Laufzeit-Ordner der Firma, GitHub Issues sind überholt, wo unten davon die Rede ist. Er trägt die Codes, bis die Extension läuft.

**Richtung Gruender (2026-11-01):** Zwischen Agenten laufen immer erst Codes der A2A-Extension, dann der Austausch von Inhalten. Ablauf von der Aufgabe bis zum Protokoll: `../playbooks/zusammenarbeit-agenten.md`. Die Regel unten, „kein Freitext als Anweisung“, bleibt *Vorschlag* für die Steuerung: Der Code steuert, der Freitext informiert. **Richtung Gruender (N1):** Invariante 5 gilt, wenn Agenten für Menschen im Hintergrund arbeiten. In organisation ohne Menschen sind es immer zwei Schritte: erst ein Code über die A2A-Extension, danach Freitext nach A2A-Standard. **Richtung Gruender (N22):** Der Grundstock arbeitet erstmal mit dem aktuellen Stand der Codes. *Abgeleitet:* Bis die Extension läuft, trägt der Bus P2 die Codes (`../model/codes.yaml`).

**Semantik** (*Vorschlag*):

| Begriff | Regel |
|---|---|
| Auftrag | typisiert: Code aus `05`, Risikoklasse (`09`, 4.2), Gegenstand (`object_key`), Absender, Empfänger (Team oder Rolle), Frist, Abhängigkeiten, Nachweisanforderung; **kein Freitext als Anweisung** (Kern, Regel 2) |
| Claim | Wer einen Auftrag zieht, gibt ein Versprechen (Ownership, S. 435). Claim = Claim-Token mit Ablauf (Beispiel 24 h, verlängerbar). Ein Schreiber mit altem Token wird abgewiesen. Läuft der Claim ab, wird der Auftrag **sichtbar wieder frei**, nie stillschweigend weitergegeben |
| Deduplizierung | gleicher `object_key` und gleicher Code im Fenster (Beispiel 7 Tage) → zusammengeführt; der zweite Anfragende erhält einen Verweis. Der Vergleich nutzt typisierte Felder, nie Freitext. Ein Ähnlichkeitshinweis ohne gleichen Schlüssel ist eine Meinung (`09`, Q8) und blockiert nicht |
| Abhängigkeiten | Folgeauftrag startet erst, wenn die Vorbedingung geliefert ist; Zyklen werden beim Anlegen abgewiesen |
| Zustände | `offen` → `beansprucht` → `in_arbeit` → `geliefert` → `geprüft` → `abgeschlossen`; Seitenzustände `zurückgegeben`, `verfallen`, `abgewiesen`, `zusammengeführt` |
| Nachfassprüfung | ohne Modell: Entscheidung ohne Folgeauftrag nach Frist (Beispiel 6 h) → zurück an das Einheiten-Tandem; Lieferung ohne Prüfung nach Frist → an die Prüfzelle |
| Wiederholungszähler | der Bus zählt je Kette, wie oft dieselbe Übergabe wiederkommt; über der vorab gesetzten Grenze (Werte in `../model/rahmen-stabs-agent.yaml`) geht sie an das Einheiten-Tandem, damit keine Schleife unbemerkt Tokens verbraucht |
| Canary | K6 prüft injizierte Artefakte auf dem Bus (`09`, Abschnitt 8) |

**Abbildung auf A2A** (`09`, 11.5: die Firma nutzt intern ihr eigenes Produkt):

| Bus | A2A |
|---|---|
| Auftrag | `Task` mit `contextId` (Kette) und `referenceTaskIds` (Vorbedingungen, Folgefälle) |
| Code, Risikoklasse, Gegenstand, Frist | `Message.parts[].data` mit eigenem Media Type (`application/vnd.coase.handover+json`); Code als `reason_code` der Extension |
| Lieferung | `Artifact` mit Nachweisverweisen (P6) |
| Zustände | `TASK_STATE_SUBMITTED/WORKING/INPUT_REQUIRED/COMPLETED/FAILED/CANCELED/REJECTED`; die Bus-Zustände `beansprucht`, `geprüft` liegen im `data`-Part (`09`, 3.3 der Dialogübergabe: eigene Zustandsmaschine im Payload) |
| Rückfrage | `TASK_STATE_INPUT_REQUIRED` mit strukturiertem Rückfrage-Code |

**Fehlerfälle:**

| Fall | Verhalten |
|---|---|
| Claim abgelaufen | Auftrag wieder `offen`, Zähler +1, Ereignis an den Einheitencoach-Agenten; bei wiederholtem Verfall an das Einheiten-Tandem |
| Dublette | zusammengeführt, beide Absender sehen den Verweis; keine zweite Bearbeitung |
| Zyklus in Abhängigkeiten | Anlage abgewiesen mit Begründung (deterministisch) |
| verlorene Nachricht | Bus ist die Wahrheit, nicht die Zustellung: die Nachfassprüfung findet jeden Auftrag ohne Fortschritt nach Frist |
| Auftrag an eine Rolle, die es nicht mehr gibt | `abgewiesen`, an die Einheit des Absenders |

**Kennzahlen:** Wartezeit je Übergabe, verfallene Claims, zusammengeführte Dubletten, Anteil der Übergaben an der Einheit vorbei (Tandem-Indikator,
`09`, 11.2), Treffer der Nachfassprüfung.

**Phase 0: GitHub Issues und Projects als Bus** (*Vorschlag* aus der ausgesetzten Minimalversion; `../model/platforms.yaml` führt P2 als anderen *Vorschlag* lokal im Laufzeit-Ordner, `../bootstrap/repo-inhalt-und-sicherung.md`; offen, PE9):

| Bus-Begriff | GitHub |
|---|---|
| Auftrag | Issue aus einer Vorlage mit Pflichtfeldern (Code, Risikoklasse, `object_key`, Frist, Nachweis) |
| Claim | Assignee (Maschinenkonto des Agenten) plus Projektfeld `claim_until` |
| Code, Risikoklasse | Labels `code:<…>`, `risk:R0..R3` |
| Abhängigkeiten, Folgefälle | verknüpfte Issues („blocked by“, „relates to“) |
| Zustände | Projekt-Spalten |
| Lieferung | Pull Request oder Kommentar mit Verweis; Nachweis = CI-Lauf |
| Dedupe | Linter-Job über Titel-Schlüssel `[<code>|<object_key>]`, nächtlich |
| Nachfassprüfung | Workflow (Cron) über Fristen: Kommentar und Label `ueberfaellig`, Issue dem Einheiten-Tandem zugewiesen |

Warum das reicht: In Phase 0 gibt es wenige Agenten, alle Läufe starten aus Claude Code oder einem vergleichbaren Agenten-Werkzeug, Issues sind append-only, mit Historie, Identität
je Maschinenkonto (ADR-0003) und Vorlagen mit Pflichtfeldern; alles ist kostenlos und für Gruender lesbar. **Wo es bricht:** kein echtes Claim-Token
(zwei Schreiber können sich überholen), kein Schema-Zwang in Kommentaren (Freitext erreicht Agenten, wenn sie Kommentare lesen – deshalb lesen
Laufzeit-Agenten in Phase 0 nur die Pflichtfelder der Vorlage), keine Priorisierungsplätze je Klasse, Nachweis der Reihenfolge nur über Zeitstempel.
Das ist der Auslöser für P2 als eigene Plattform in Phase 1.

---

## 3. Managementsysteme: ISO 9001, ISO/IEC 20000-1, ISO/IEC 27001, ISO/IEC 42001

**Richtung Gruender:** Dokumentation für notwendige Prozesse nach ISO 9000, 20000, 27000 und wahrscheinlich 42000.

**Stand der Normen (Recherche 2026-10-31, vor Umsetzung erneut prüfen):**

| Norm | Fassung | Hinweis |
|---|---|---|
| ISO 9001 | **ISO 9001:2026**, veröffentlicht 16.09.2026; ersetzt ISO 9001:2015, Übergangsfrist drei Jahre | laut DNV „evolutionär“: Struktur bleibt, engere Anlehnung an die harmonisierte Struktur, Digitalisierung, Resilienz, Stakeholder. Für ein neues Unternehmen direkt nach 2026 arbeiten |
| ISO/IEC 20000-1 | ISO/IEC 20000-1:2018 plus **Amd 1:2024** (Klimawandel) | Revision in Arbeit, Stand unklar |
| ISO/IEC 27001 | ISO/IEC 27001:2022 plus **Amd 1:2024** (Klimawandel in Kontext und Interessierte Parteien) | Maßnahmenkatalog in Anhang A (93 Maßnahmen, ISO/IEC 27002:2022) |
| ISO/IEC 42001 | ISO/IEC 42001:2023, Klimawandel-Amendment analog; ISO/IEC 42005 (Folgenabschätzung) und 42006 (Anforderungen an Auditoren) 2025 veröffentlicht | für ein Agentenunternehmen die natürlichste Norm; 42005 liefert das Verfahren der Folgenabschätzung je KI-System |

Zertifizierbar sind ISO 9001, ISO/IEC 20000-1, ISO/IEC 27001 und ISO/IEC 42001; ISO 9000 ist das Begriffswerk. Alle vier folgen der harmonisierten
Struktur (Kapitel 4 Kontext, 5 Führung, 6 Planung, 7 Unterstützung, 8 Betrieb, 9 Bewertung, 10 Verbesserung). *Vorschlag:* **ein integriertes
Managementsystem**, dokumentiert aus dem SPOT (Entität `norm_requirement`, Abschnitt 4). Keine Zertifizierung in Monat 1–6 (Budget); die Zuordnung ab
Tag 1 kostet wenig, wenn der SPOT strukturiert ist.

**Zuordnung Normanforderung → Element → Nachweis** (*Vorschlag*; vollständige Liste später in `../model/norms/`):

| Kapitel (harmonisiert) | Anforderung (Kern) | Element im Modell | Nachweisquelle |
|---|---|---|---|
| 4 Kontext | interessierte Parteien, Geltungsbereich, Klimawandel (Amd 1:2024) | `../README.md`, `unit`/`team` im SPOT, `internes Dokument` | SPOT, `../decisions/` |
| 5 Führung | Politik, Rollen, Verantwortung | Invarianten, U1–U16, Mandate (`mandate`), Organigramm | `../mandates/`, `../structure/` |
| 6 Planung | Risiken und Chancen, Ziele | `risk`, `kpi`, Korridor im Unternehmenstakt (`09`, 11.3) | `internes Dokument`, `../kpis/kennzahlen.md` |
| 7 Unterstützung | Ressourcen, Kompetenz, dokumentierte Information | Blueprints (Kompetenz = Fähigkeiten), P3 Wissen, SPOT als Lenkung dokumentierter Information | `../model/`, Git-Historie, P3 |
| 8 Betrieb | Prozesse, Änderungslenkung, Freigabe | Kette K1–K7, Risikoklassen, Gates, Übergabe-Bus | P2, P6, `../decisions/` |
| 9 Bewertung | Überwachung, internes Audit, Managementbewertung | Kennzahlen (`09`, 14), Prüfzelle und Fehlerinjektion (internes Audit, unabhängig), Unternehmenstakt (Managementbewertung), Beirat | P7, Protokolle des Unternehmenstakts in `../decisions/` |
| 10 Verbesserung | Nichtkonformität, Korrektur | Befundschema (`09`, 6), gestufte Folgen (`09`, 10), Mängelregister | Befund- und Mängelregister (P4/P7) |
| 9001: Kundenorientierung, Produktrealisierung | Anforderungen, Entwicklung, Freigabe | Produktionsprofil (`09`, 4.3), Abnahmekriterien vorab (Q6) | Spec, Plan, Abnahmen |
| 9001: Kundenzufriedenheit | messen | Kundenbefragung (Mandat Kundenbetrieb, Woche 4 und 12) | Kennzahl |
| 20000-1: Servicekatalog, SLA | Katalog, Service-Level | Leistungsangebot je Team (S. 285), Support-SLA ab `internes Dokument` | Katalog (zu schreiben), Ticketsystem |
| 20000-1: Incident, Problem, Change, Release | Prozesse | `incident.*` (`03`, 3.5), Mängelregister (Problem), Gate K6 und gestufte Auslieferung (Change, Release) | P2, P6, P7 |
| 20000-1: Kapazität, Kontinuität | Planung | Budget- und Laufplätze; Backups, Kill-Switch-Test | Sicherheitsrichtlinie Nr. 7, 10 |
| 27001: Risikobewertung, Erklärung zur Anwendbarkeit, Anhang A | Maßnahmen | Sicherheitsrichtlinie, P5, P6, P8, Unvereinbarkeiten; Erklärung zur Anwendbarkeit aus `control`-Entitäten erzeugt | `../policies/security-policy.md`, `../model/policies/` |
| 42001: KI-Politik, Rollen, Ressourcen | Politik | U1–U16, Autonomiestufen, L0-Tabelle | `../README.md`, `03` |
| 42001: Folgenabschätzung je KI-System (mit 42005) | Bewertung | je Blueprint ein Feld `impact_assessment` (Risikoklasse, betroffene Parteien, Rückfall) | `../model/blueprints/` |
| 42001: Lebenszyklus, Daten, Transparenz, Drittanbieter | Betrieb | Modell-Pins und Canary (P8), Methoden-Diversität (QE3), Subprozessoren (Sicherheitsrichtlinie Nr. 9), AI-Act-Kennzeichnung (Kern, Punkt 12.7) | P8-Protokoll, Register der Subprozessoren |

**Dokumentation „by default“** (S. 198 f.): Jedes Mandat, jede Kontrolle, jeder Befund und jede Entscheidung ist bereits ein Nachweis. Die Zuordnung
wird deterministisch gepflegt (Linter LR10: jede `norm_requirement` hat `control` und `evidence_source`); probabilistisch entstehen nur Entwürfe von
Verfahrensbeschreibungen. Das Audit-Dossier übersetzt für Prüfende (S. 405).

*Gegenposition:* Prüfende erwarten oft einen impliziten traditionellen Standard (S. 405). Bei einem Unternehmen aus Agenten wird die erste Frage
„Wer ist verantwortlich?“ sein. Die Antwort steht in U1 und in der Verantwortungsmatrix; sie muss vor dem ersten Audit in Klartext vorliegen. Zweite
Gegenposition: ISO 9001:2026 ist zwei Monate alt; Auditoren und Leitfäden sind noch auf 2015 geeicht. Keine Zertifizierungsvorbereitung vor Phase 1.

---

## 4. Single Point of Truth

**Richtung Gruender:** Mit der Zeit kommen weitere Strukturen und Vorgaben dazu. Dafür braucht es einen Single Point of Truth, vielleicht eine Datenbank,
und einen Unternehmensarchitekten (Abschnitt 5).

**Grundsatz** (*Vorschlag*): **Eine Quelle je Wahrheit, nicht eine Datenbank für alles** (U6).

| Art | Inhalt | Wo | Änderung |
|---|---|---|---|
| **Soll-Modell** – wie das Unternehmen sein soll | Einheiten, Teams, Rollen/Blueprints, Agenten (Agent Cards), Mandate, Beziehungen und Codes, Policies, Plattformen, Prozesse, Kontrollen, Normzuordnung, Kennzahldefinitionen, Prinzipien U1–U16, Ausnahmen | SPOT (`../model/`) | nur über Pull Request und Freigabe (L2); selbst gebaute Strukturen im Rahmen des Budgets (**Richtung Gruender**, N17) liegen im Laufzeit-Register (P9), nicht hier (*Abgeleitet*) |
| **Ist-Zustand** – wie es gerade ist | Übergaben, Aufträge, Zähler, Controlling-Werte, Befunde, Erkennungsraten, Vorfälle, Run-Records | zuständige Plattform (P1–P13) | laufend, append-only |
| **Entscheidungen** | Freigaben, Empfehlungen von Beirat und Sparring | `../decisions/` | append-only |

### 4.1 Entitäten

*Vorschlag* (Pflichtfelder fett; Verweise sind Dateipfade oder IDs, die der Linter auflöst):

| Entität | Datei | Felder |
|---|---|---|
| `organisation` | `model/organisation.yaml` | **id, version, unternehmensziele_monate, unternehmensiteration, erste_linie** (**Richtung Gruender**, N13, N20, N24) |
| `rahmen` | `model/rahmen-stabs-agent.yaml` | Grundrahmen des Stabs-Agenten mit Verben und Grenzen (**Richtung Gruender**, N15) |
| `unit` | `model/units/<id>.yaml` | **id, name, linie, tandem** (po_agent, teamcoach_agent), **teams[]**, **mehrwertfunktionen[]** (aus Tabelle 14.1, je mit kpi), korridor_ref, takt |
| `team` | `model/teams/<id>.yaml` | **id, unit, zweck, po_agent, teamcoach_agent, umsetzung[]** (Agenten), **mandate**, risikoklassen[], takt, business_case (kostenstelle) |
| `blueprint` | `model/blueprints/<id>.yaml` | **id, version, typ** (`01`, 1.2), **chain_links[]**, **autonom[]** (L3–L4), **freigabe[]** (L1–L2), **tabu[]** (L0 und nie), **modell, werkzeuge**, faehigkeiten[] (`cap.*`), start_codes[], perspective_default, impact_assessment (42001), model_family_default |
| `agent` | `model/agents/<id>.yaml` | **id, blueprint@version, team, unit, mandate@version, chain_link, identity, model_family, responsible_human, kill_switch**, profil (**Richtung Gruender**), perspective, incompatible_with[], status |
| `mandate` | `../mandates/<id>.md` (Markdown nach Vorlage) plus Kopfdaten im Agenten | Version, Freigabedatum, Freigeber |
| `relationship` | `model/relationships/<a>__<b>.yaml` | **parties[2], codes[]** (je mit autonomy, ceiling, limits), status |
| `code` | `../unternehmensmodell/05-code-katalog.md` (Katalog); `model/codes.yaml` (Stand der Codes für den Bus, **Richtung Gruender**, N22) | Wurzel, Decke, Wertstufen; Instanz je Beziehung |
| `policy` | `model/policies/*.yaml` | **id, art** (`unvereinbarkeit` \| `recht` \| `grenze`), **regel, checked_by**, herkunft |
| `regel` | `model/policies/unumstoesslich.yaml` | **id, regel, festgelegt_von, gilt_fuer, status** (**Richtung Gruender**, N9) |
| `platform` | `model/platforms.yaml` | **id, name, owner, pruefer, phase**, anker[], probabilistisch_erlaubt[] |
| `principle` | `model/principles.yaml` | **id, text, herkunft, checked_by, gruppe** (organisation, technik, steuerung) |
| `process` | `model/processes/<id>.yaml` | **id, name, schritte[]** (je mit rolle, chain_link, pruefart), risikoklasse |
| `control` | `model/controls/<id>.yaml` | **id, zweck, art** (D \| P \| Mensch), **owner, pruefer, evidence_source**, norm_refs[] |
| `norm_requirement` | `model/norms/<norm>.yaml` | **id, kapitel, text_kurz, control_refs[], evidence_source** |
| `kpi` | `model/kpis.yaml` | **id, definition, quelle, akteur** (jedes Signal hat einen Akteur), sichtbar_fuer, klasse (system, steuerung, organisation) |
| `risk` | `internes Dokument` | bestehend |
| `exception` | `model/exceptions.yaml` | **regel, ausnahme, warum, begrenzt_durch, ablauf, freigabe** (`../decisions/`-ID) |
| `maturity_gate` | `model/gates/<unit>.yaml` | **unit, stufe** (Reifeprüfung), kriterien[], ergebnis, gesetzt_von (Mensch), datum |
| `decision` | `../decisions/` | bestehend, append-only |

### 4.2 Ablage und Phasen

| Phase | SPOT | Begründung |
|---|---|---|
| 0 · Prototyp lokal | **dieses Repo**: Markdown für Menschen, YAML unter `../model/` für Maschinen; Pull Request = Freigabe, Git = Historie; Linter in GitHub Actions | kostenlos, nachvollziehbar, passt zum Freigabeprozess |
| 1 · Pilot | Datenbank, **aus dem Repo erzeugt**; das Repo bleibt Freigabeschicht. Policies (P5) werden aus dem Modell abgeleitet, nicht von Hand gepflegt | Abfragen, Plattformen lesen das Modell |
| 2 · Betrieb auf AWS | Datenbank in AWS; Repo bleibt Freigabeschicht; Ist-Daten in den Plattformen | Abschnitt 7 |

### 4.3 Linter-Regeln

*Vorschlag* (Phase 0: ein Skript in der CI, rot blockiert den Merge; die Regeln stehen auch in `../model/README.md`):

| # | prüft | rot, wenn |
|---|---|---|
| LR1 | jeder Agent | `mandate`, `responsible_human`, `kill_switch`, `identity`, `chain_link` fehlt; Mandatsdatei fehlt oder ist nicht freigegeben (Kopfzeile „Freigegeben: ______“), sobald `status: active` |
| LR2 | Identität | zwei Agenten teilen eine `identity`; eine Identität hält zwei unvereinbare Rollen (`model/policies/unvereinbarkeiten.yaml`) |
| LR3 | Chain-Link | ein Agent mit `chain_link: K4` hat `qa.holdout.read` oder Schreibrecht auf Kriterien seines Teams; K5 oder K5A hat Schreibrecht auf Linien-Artefakte |
| LR4 | tabu | ein Blueprint listet in `autonom`, `freigabe`, `entscheidet_im_rahmen` oder `leitstand_verben` einen reservierten Namen aus `03`, 3.2 oder `09`, 15; Namen, die genau ein Kettenglied als Aufgabe hat (`qa.holdout.read` für K5, `qa.injection.register.read` für die Fehlerinjektion), stehen in `reserved_names_except` |
| LR5 | Decke | ein Code in einer Beziehung hat `autonomy: auto` bei `ceiling: ask`, oder eine Decke über der Autonomiestufe (`05`, 1) |
| LR6 | Kaskade | eine Team-Policy ist weiter als die Policy seiner Einheit oder des Unternehmens (U9) |
| LR7 | Verweise | ein Verweis auf Datei, Abschnitt, Code, Blueprint-Version, Mandat-Version oder Entscheidungs-ID existiert nicht |
| LR8 | Irreversibles | eine Blueprint-Handlung der Risikoklasse R3 nennt keinen Auftragstyp, dessen Anlage außerhalb des Ausführenden liegt |
| LR9 | Plattformen | eine Plattform hat keinen Owner, keinen Prüfer, oder Owner = Prüfer (U3, U7) |
| LR10 | Normen | eine `norm_requirement` hat keine `control` oder keine `evidence_source` |
| LR11 | Einheiten | eine Einheit nennt keine Mehrwertfunktion mit Kennzahl (`09`, 11.4) oder ein Tandem-Agent gehört zu einem Team derselben Einheit (wer unterstützend führt, kommt nie aus dem eigenen Team, S. 168) |
| LR12 | Signale | eine `kpi` oder `control` hat keinen `akteur` |
| LR13 | Soll/Ist | eine Datei unter `model/` enthält Ist-Werte (Zähler, Beträge, Datumswerte außer Freigabedaten) – Ist gehört in die Plattformen (U6) |
| LR14 | Ausnahmen | eine Ausnahme ohne Ablaufdatum oder ohne Entscheidungs-ID; eine abgelaufene Ausnahme noch `aktiv` |
| LR15 | Prinzipien | ein Prinzip ohne `checked_by` |
| LR16 | Modell-Pins | ein Agent ohne `model_family` oder mit einer Familie, die nicht in `platforms.yaml` (P8) gepinnt ist |
| LR17 | Team | kein PO, kein Agility Master, Umsetzungsteam leer oder mit mehr als sieben Agenten (**Richtung Gruender**) |
| LR18 | Takt | Unternehmensziele nicht über 12 Monate, Unternehmensiteration nicht drei oder sechs Monate, Version fehlt, oder eine Ebene hat weniger als zwei Iterationen der Ebene darunter (**Richtung Gruender**, N20) |
| LR19 | Unumstößlich | Regel ohne `festgelegt_von`, `gilt_fuer` oder gültigen `status` (**Richtung Gruender**: gesondert markiert von wem) |
| LR20 | Codes und Rahmen | Code doppelt oder ohne gültige Decke; Verb ohne Grenze oder reserviert |
| LR21 | Werkzeuge | Blueprint ohne bekanntes Werkzeugprofil |

### 4.4 Policies aus dem Modell ableiten

*Vorschlag:* Aus `agent.chain_link`, `agent.incompatible_with`, `blueprint.autonom`, `.freigabe`, `.tabu` und `model/policies/unvereinbarkeiten.yaml` erzeugt ein
Generator (Phase 1) die Rechte je Identität: **erlaubt** = Werkzeuge der L3–L4-Handlungen des Blueprints; **verweigert mit Ersatzweg** = L1–L2-
Handlungen (Antwort nennt den Freigabeweg); **verweigert und protokolliert** = reservierte Namen (L0 und nie); **nie gleichzeitig** =
Unvereinbarkeiten (bei Verstoß Rechteentzug plus Nachprüfung, `03`, 3.7). In Phase 0 ist der Generator der Linter (LR2–LR4) plus Rechte von Hand
(GitHub-Maschinenkonten, Repository-Rechte); in Phase 1 schreibt er Cedar-Policies für AgentCore Policy (Abschnitt 7).

---

## 5. Der Unternehmensarchitekt

**Richtung Gruender:** Ein Unternehmensarchitekt (Agent bzw. Skill), mit dem Gruender und das Sparring regelmäßig im Kontakt stehen, um am System des
Unternehmens zu arbeiten – auf allen Stufen des Buchs: im System, am System, am System der Systeme, am System der Systeme der Systeme.

**Richtung Gruender (2026-11-01, N3):** Er darf auch Änderungen aushandeln lassen. Es wird Vorgaben von Gruender und dem Sparring geben, in welcher Form.

**Richtung Gruender (2026-11-01):** Der Architekt arbeitet am Gesamtsystem des autonomen Unternehmens. Er ist Organisationsentwickler, Unternehmensarchitekt und Sparring für Gruender und das Sparring. Er fährt Analysen auf das Gesamtsystem, um Weiterentwicklungsmöglichkeiten zu vereinbaren oder mit einzelnen Mandaten oder der ganzen Organisation aushandeln zu lassen. Er pflegt die Prinzipien für Organisation und Technik und erhebt die Organisations-KPIs. Mit ihm sprechen Gruender und das Sparring vor der inhaltlichen Diskussion, um ein Gefühl für die Organisation zu bekommen. System-Entscheidungen werden mit ihm getroffen und in `../decisions/system/` festgehalten. *Abgeleitet:* Die Freigabe bleibt L2 bei Gruender; N3 ist beantwortet (siehe oben), die Vorgaben von Gruender und dem Sparring zur Form stehen noch aus. Er stimmt die grundlegenden ethischen Regeln ab, die auch ein Regelbrecher nicht brechen darf (`../playbooks/regeln-hinterfragen.md`).

**Im Buch:** Die Arbeit am System der Systeme der Systeme braucht eine zentrale Stelle, „ein kleines Team hochspezifischer Experten und
Organisationsentwickler“ (S. 380 f.), mit tiefem Verständnis der ganzen Organisation, organisationsweiten Messpunkten, der Fähigkeit, Erkenntnisse
zurück in die Organisation zu tragen, Verständnis der Reifegrade und der Abstufung, in der jede Ebene die darunterliegende unterstützt (Tabelle 14.6, S. 381). Im Modell ist das bisher die
Organisations-Assistenz (`02`, 4.2), die heute teilweise im Stabs-Agenten steckt (`08`, 6).

**Bauen und Entscheiden sind getrennt:** Der Architekt baut und ändert, er entscheidet nie zur Laufzeit; fehlt dem Einheiten-Tandem oder dem Stabs-Agenten
ein Verb, ergänzt er es. Skill-Entwurf: `../operator/skills/coase-architect/`; Mandat: `../mandates/unternehmensarchitekt.md`.

**Abgrenzung** (*Vorschlag*): Der Stabs-Agent arbeitet **im System** (Wochentakt, Freigaben, Berichte). Der Unternehmensarchitekt arbeitet **am System**.
Zwei Identitäten, zwei Mandate.

| Ebene | Was der Architekt tut | Art |
|---|---|---|
| **Im System** (0) | Auskunft mit Verweis: „Wer darf X?“, „Welcher Weg gilt für Y?“, „Welche Kontrolle deckt Normanforderung Z?“ | deterministisch aus dem SPOT |
| **Am System** (S¹) | Muster aus Einheitenberichten; Vorschläge für Blueprints, Codes, Perspektivenmix, Teamschnitt | probabilistisch, als Vorschlag |
| **Am System der Systeme** (S²) | Linter über das Modell (4.3); Wirksamkeit der Unterstützungsstruktur (Einheiten-Mehrwert, leere Hüllen, Tandem-Indikatoren); liest Berichte der Fehlerinjektion, ändert sie nie | deterministisch + Auswertung |
| **Am System der Systeme der Systeme** (S³) | Wirkungsanalysen („Was passiert, wenn Einheit B geteilt wird, M aufgelöst, R1 ohne Gruender läuft?“) mit Simulation (`08`); Vorbereitung der Architektur-Sitzung; Klartext für das Sparring; Normzuordnung | probabilistisch, durch Simulation und Linter gestützt |

**Mandatseckpunkte** (*Vorschlag*):
- **L3–L4:** SPOT und Berichte lesen, Linter ausführen, Simulationen rechnen, Vorschläge als Pull Request, Klartext-Berichte.
- **L2:** jede Änderung am Soll-Modell (Merge) durch Gruender.
- **L0:** eigenes Mandat oder Policies ändern (`mandate.change.self`, `policy.release.self`); Wirksamkeit selbst entworfener Kontrollen beurteilen
  (`control.assess.self`) – das tun Prüfzelle und Fehlerinjektion; Abnahmeergebnisse festlegen (`maturity.gate.result`); verdeckte Anker oder
  Injektionsregister lesen; Laufzeitentscheidungen treffen.
- **Gegenstimme:** Für jeden S³-Vorschlag erzeugt ein zweiter Agent mit anderem Profil das stärkste Gegenargument (`09`, 12.4).

**Architektur-Sitzung** (*Vorschlag*, monatlich, 90 Min., Gruender und Sparring):
1. Lage je Ebene – Ampel und Klartext (S¹ bis S³)
2. Befunde des Linters und der dritten Linie; Pflege des Regelwerks: Zahl und Umfang der Regeln, Regeln ohne Treffer
3. Wirkungsanalysen offener Vorschläge, jeweils mit Gegenargument
4. Entscheidungsbedarf für Gruender (L2)
5. Fragen des Sparrings

Ergebnis: Pull Requests für das Soll-Modell, Empfehlungen in `../decisions/empfehlungen/`.

**Zugang des Sparrings** (**Richtung Gruender:** regelmäßiger Kontakt und gemeinsame Arbeit am System; *Vorschlag* zur Form): Das Sparring arbeitet direkt mit dem Architekten. Änderungen am System gehen als Pull Request an Gruender (L2). Nach außen nimmt der Architekt nie Kontakt auf (Mandat, L0).

---

## 6. Ebenen und Plattformen im Zusammenspiel

| Ebene (Buch) | Wer | Plattformen | Deterministische Anker | Takt |
|---|---|---|---|---|
| Im System | Teams | P10, P1, P2, P3, P8 | Launcher, Bus-Regeln, Controlling-Logik, Grenzen | Teamtakt |
| Am System (S¹) | Einheiten-Tandems, Teamcoach-Agenten, Stabs-Agent im Rahmen | P4, P9, P3, P2 (Nachfassen) | Ampel, Pflichten, Schwellen der gestuften Folgen, Verbliste | Einheitentakt |
| Am System der Systeme (S²) | Arbeitskreis Qualität und Sicherheit, dritte Linie, Architekt | P7, P6, SPOT-Linter | Erkennungsraten, Kampagnen, Canary, Unvereinbarkeiten | Monatstakt |
| Am System der Systeme der Systeme (S³) | Gruender, Sparring, Architekt | SPOT, Simulation | Prinzipien U1–U16 | Unternehmenstakt; Architektur-Sitzung monatlich (*Vorschlag*) |

---

## 7. Pfad: vom Rechner auf AWS – und die ausgesetzte Minimalversion

**Richtung Gruender:** AWS wird Plattform, wenn der Prototyp des L4-Unternehmens seinen Rechner verlässt.

### 7.1 Phasen

**Stand der Dienste (Recherche 2026-10-31, Release Notes AWS; Annahme: Verfügbarkeit in eu-central-1 vor Umsetzung je Dienst prüfen):**
Amazon Bedrock AgentCore umfasst Runtime, Identity, Gateway, Memory, Policy, Observability, Evaluations, Harness und Built-in Tools; **AgentCore
Policy** (Cedar-basiert, Default-Deny, zentrale Kontrolle, welche Werkzeuge ein Agent unter welchen Bedingungen aufrufen darf) ist seit März 2026
allgemein verfügbar; **AgentCore Evaluations** ist seit März 2026 allgemein verfügbar; der **AgentCore Harness** (Agent ohne eigenen
Orchestrierungscode) ist seit Juni 2026, die **AWS Agent Registry** seit August 2026 allgemein verfügbar. **Batch Evaluations** sind im
Entwicklerhandbuch dokumentiert (Sitzungen aus CloudWatch Logs, Dataset-Evaluation) und für Kampagnen-Prüfsätze (P7) nutzbar; ob sie allgemein
verfügbar oder Preview sind, ist **nicht belegt** (*Annahme*: Preview; vor Umsetzung prüfen). Guardrails am Gateway und die Verfügbarkeit der
einzelnen Dienste in **eu-central-1 (Frankfurt)** sind **nicht belegt** und werden vor jedem Phasenschritt in der Regionenliste geprüft. Amazon
Verified Permissions bleibt für Cedar-Policies außerhalb von AgentCore relevant.

| Phase | Auslöser | Umsetzung (Annahmen, vor Umsetzung prüfen) |
|---|---|---|
| **0 · Prototyp lokal** | jetzt | Repo als SPOT (`../model/`); Basisplattformen P1, P4, P9, P11, P12, P13 als lokale MCP-Server oder Python-Skripte (**Richtung Gruender**); Bus P2 lokal im Laufzeit-Ordner oder als GitHub Issues (2.2), beides *Vorschlag* (offen, PE9); Launcher = ein Skript, das Claude Code oder ein vergleichbares Agenten-Werkzeug mit Mandat, Pin und Ergebnisschema startet und den Run-Record als Datei nach Git schreibt; Wissen = Dateiindex; eine Modellfamilie, darin unterschiedliche Modelle (*Abgeleitet*, N22); Kill-Switch = Prozess stoppen und Maschinenkonto sperren |
| **1 · AWS-Pilot** | erste externe Nutzung oder erste Kundendaten | Region eu-central-1 (Sicherheitsrichtlinie Nr. 9); Laufzeit über AgentCore Runtime oder Harness; AgentCore Identity (Identität je Agent); **AgentCore Policy mit Cedar aus dem SPOT erzeugt** (4.4); Gateway mit Guardrails als einziger Werkzeugweg (U2, U5); Bus über SQS FIFO und EventBridge; Zustand in DynamoDB mit Conditional Writes (Claim-Token); Nachweis in S3 mit Object Lock (Compliance-Modus) und KMS; Wissen über Bedrock Knowledge Bases; Protokoll über CloudTrail und CloudWatch; Prüfsätze über AgentCore Evaluations; **Prüf-Plattform P7 in eigenem Konto** |
| **2 · Betrieb** | mehrere Einheiten produktiv | Mehrkontenstruktur mit AWS Organizations: Konto je Einheit, Plattformkonto, Prüfkonto, Log-Archiv; **Service Control Policies als technische Form der unumstößlichen Prinzipien**; Agent Registry als P9 |

**Prinzip → technisches Mittel in Phase 2** (*Vorschlag*):

| Prinzip | Mittel |
|---|---|
| U1 Kein Agent trägt ein A | jede Agent Card trägt `responsible_human`; L2-Aktionen nur über menschliche IAM-Identität mit MFA |
| U2, U5 Plattform und Bus als einziger Weg | Gateway-Pflicht: Agentenrollen haben keine Netzrechte außer zum Gateway (SCP + VPC-Endpunkte) |
| U7 Owner ≠ Prüfer | Prüfkonto getrennt; Plattformkonto hat keine Leserechte auf Prüfanker (S3-Bucket-Policy) |
| U8 append-only | S3 Object Lock Compliance-Modus für Nachweise; SCP verbietet `s3:DeleteObjectVersion` und `PutBucketObjectLockConfiguration` |
| U9 Kaskade | SCP auf Organisationsebene → OU je Einheit → Konto; Cedar-Policies erben nach unten nur Verschärfungen |
| U10 Kill-Switch | IAM-Rolle deaktivieren, AgentCore Runtime stoppen; monatlicher Test als CloudWatch-Alarm mit Akteur |
| U13 Personenkennzahlen | keine Personen in Phase 2 ohne Betriebsvereinbarung; bis dahin leer |
| Agenten ohne Zahlungs-, Versand- und Löschrechte (Sicherheitsrichtlinie Nr. 2, `../policies/security-policy.md`, samt Ausnahme: eigener Story-Ordner) | SCP: keine Bank-, Versand- oder Löschaktionen für Agentenrollen; Zahlung nur manuell |

### 7.2 Minimalversion Monat 1–6: ausgesetzt

**Richtung Gruender (2026-11-01):** Die Gegenposition ist nachvollziehbar, Gruender setzt sie aber aus. Es braucht eine funktionierende Version des Unternehmens, die von Grund auf auf dem Rechner ausgerollt werden kann, um in der Produktion ein Produkt zu erarbeiten, einschließlich aller notwendigen querschnittlichen und vertrieblichen Aktivitäten, und dafür von Anfang an einige Basisplattformen (`../bootstrap/README.md`). Der Text unten bleibt als Rechnung und Warnung stehen, er gilt nicht mehr als Plan. Die Budgetposten daraus liegen in `internes Dokument`.

**Grundlage:** Der Aufwand muss zur Größe passen. Der Mini-Lauf in `09` (Fable, 4.2) ergibt bei
Listenpreisen rund **115–165 USD je Einheit und Monat**. **Folgerung (*Vorschlag*; Gruender hat die Subscription für die Entwicklung genannt, nicht für Laufzeit-Agenten, die Bedingungen sind ungeprüft):** In Phase 0 laufen Entwicklung und
Laufzeit-Agenten über die Subscription, nicht über die API; Einheiten starten erst, wenn eine Linie zwei Teams hat. *Abgeleitet:* Der Weg über die Subscription ist für die ersten Probeläufe bestätigt (**Richtung Gruender**, N23: unbedenklich), damit ist der Vorbehalt überholt. Überholt ist auch die Bedingung mit den zwei Teams: Nach N2 gibt es immer eine Einheit, auch mit nur einem Team.

Früherer *Vorschlag*, von Gruender ausgesetzt – was wann gebaut worden wäre. *Abgeleitet:* Die Tabelle bleibt als früherer Stand stehen. Überholt sind darin vor allem das Tandem erst ab zwei Teams (N2), A2 als eigenes Team (A1 ist crossfunktional), die Entscheidungen oberhalb der Teams (Einheiten-Tandem und Stabs-Agent im Rahmen) und P1 als Tabelle (Abschnitt 2, `../bootstrap/README.md`).

| Stufe | Auslöser | gebaut | bewusst nicht gebaut (und warum) |
|---|---|---|---|
| **Tag 1** | jetzt | `CLAUDE.md` in zwei Teilen, Skill `coase-architect`, Richtung-Gruender-Log (`../operator/`); `../model/` mit Einheit A als Beispiel, Prinzipien, Plattformen, Unvereinbarkeiten; **Linter** LR1–LR7, LR9, LR13–LR15 in GitHub Actions; P5 = bestehende Maschinenkonten; P6 = Git mit Branch-Schutz plus `../decisions/`; P9 = `../model/`; Befundschema als Issue-Vorlage; Entscheidungsvorlage | P1 als MCP (bis zum ersten Umsatz reichen Buchhaltung und eine Tabelle; Modellkosten liest Gruender aus der Subscription); P3 als RAG (Dateisuche reicht bei < 200 Dateien); P4 Monitor (keine Vorgaben zu überwachen außer Website-Pflichten); P7 Fehlerinjektion (nichts, in das man injizieren könnte); Regeln für Eskalationen oberhalb der Teams (zur Laufzeit fällt noch keine an); Arbeitskreise, Scouts, Gilden, Hospitation (eine Person, ein bis zwei Teams) |
| **Erste Produktionslinie** (Einheit A = Extension, Team A1 zuerst) | MVP-Arbeit beginnt | P2 als GitHub Issues mit Vorlage, Labels, Cron zum Nachfassen; P10 als Launcher-Skript (Mandat, Pin, Ergebnisschema, Run-Record nach Git); **Prüfzelle als ein Reviewer-Subagent** mit Kriterien-Datei, die Gruender schreibt und der Produzent nicht liest (verdeckter Anker in einfachster Form); Konformitätssuite der Extension (A2 als Team, sobald die Spec steht); Scout als wöchentlicher Job (A2A/AAIF-Standardisierung beobachten – billig, hoher Wert) | Einheiten-Tandem (erst ab zwei Teams in der Linie; Gruender führt A1 direkt, das Tandem-Mandat liegt fertig); zweite Modellfamilie (QE3: erst R2/R3 mit Volumen); Kampagnen-Prüfsätze (erst wenn ein Prüfer einen Monat gelaufen ist) |
| **Erste Außenwirkung** (Website, erste Support-Antworten) | Pilot, Content | R2-Gate: deterministische Website-Pflichten (`../policies/datenschutz-checkliste.md`), Freitext-Bausteine mit Vorabzustimmung für Fallgruppen (R2 → R1 für geprüfte Bausteine); Kundenebene = Support-Postfach nur Entwurf (bestehendes Mandat) | eigene Kunden-Agenten (erst ab erstem Vertrag) |
| **Zwei Teams in einer Linie** | A1 und A2 aktiv | **Einheiten-Tandem A** aktiviert (Mandat `../mandates/einheit-a-tandem.md`); Einheitenbericht wöchentlich; erste Offline-Kampagne für die Prüfzelle (≈ 50 USD, `09` Fable 4.2) | Einheit B, M, Q (B startet mit mdOffice; ob M und Q bis dahin bei Gruender bleiben, `08`, 3; N2 ist beantwortet, M und Q gehören zum Grundstock) |
| **Erster Kunde** | Pilot live | Entscheiden mit kleiner, endlicher Verbliste; P1 als Tabelle mit Schnittstelle zur Buchhaltung; Inline-Fehlerinjektion 1–2 % zur Drift-Überwachung; befristete Ausnahmen (`model/exceptions.yaml`) | AWS-Pilot (erst, wenn Kundendaten den Rechner verlassen müssen – der Konnektor läuft laut Technik-Repo ohnehin in zwei Sandbox-Accounts; das Unternehmen selbst bleibt lokal) |
| **Erster Mensch** (`internes Dokument`) | Übergabe eines Mandats | Übergabe nach `08`, 5; Betriebsvereinbarung sobald Belegschaft; D7 (Teamwerte nur fürs Team) | – |

Für die Kosten der Minimalversion gilt: Der Aufwand muss zur Größe passen.

---

## 9. Kritische Prüfung (v0.2)

1. **Invariante 6 gegen P7 und P10.** Der Launcher setzt Identitäten, die Prüfzelle prüft – aber alle diese Agenten haben Gruender als `responsible_human`.
   Die Trennung ist Werkzeugtrennung (`09`, Q5), kein Vier-Augen-Prinzip. Für L2 bleibt Gruender die zweite Instanz, für Zahlungen zusätzlich das
   Ausgleichspaket (`03`, 4: Wartefrist, Steuerberatung). Das Dokument sagt das jetzt bei P7 und in 7.1; v0.1 ließ es offen.
2. **Overengineering.** v0.1 beschrieb neun Plattformen, vier ISO-Normen und eine Datenbank für ein Unternehmen mit null Umsatz. Abschnitt 7.2 streicht für
   Monat 1–6 alles bis auf Linter, Issues, Launcher-Skript, einen Reviewer und das Modell im Repo (von Gruender ausgesetzt, 2026-11-01; die Warnung bleibt, *Abgeleitet*). Die übrigen Plattformen bleiben als Zielbild, damit
   Mandate und Codes von Anfang an dieselbe Sprache sprechen (`03`, 4: Code-Hierarchie bleibt, nur Freigeber und Belege werden dichter).
3. **A2A intern.** Der Übergabe-Bus im A2A-Format nutzt ein Protokoll für Agenten *verschiedener* Parteien innerhalb *einer* Firma. Das ist Eigenbetrieb
   als Prüfstufe (`09`, 11.5), aber auch Overhead: `contextId`, `referenceTaskIds` und typisierte Parts lohnen sich erst, wenn Agenten verschiedener
   Einheiten mit eigenen Identitäten kommunizieren. In Phase 0 trägt der Bus P2 die Codes (*Abgeleitet*, N22; Form offen, PE9); die A2A-Abbildung ist das Zielbild.
4. **Was das Buch nicht trägt.** „Werkzeuge transportieren Managementphilosophie“ (U11) ist für Agenten nicht prüfbar; Agenten übernehmen keine
   Haltung aus einem Werkzeug. Der Satz bleibt, weil er für die Menschen gilt, die später Einheiten führen. „Mut zur Redundanz“ (U12) setzt
   wirtschaftlichen Druck auf das Team voraus; ein Agententeam spürt keine Kosten – deshalb bucht P1 Modellkosten auf die Kostenstelle, und der
   Business Case je Team (S. 284 f.) entscheidet, nicht das Team.
5. **Grenze der Skriptprüfung.** Für Controlling, Governance und Wissen lässt sich nur ein Teil durch Skripte bestätigen (Buchung stimmt;
   Verweis existiert). Ob ein Forecast gut ist, prüft kein Skript. Dort tragen bewertende Agenten und
   Menschen mehr Last; das Dokument sagt es bei P1 und P3 (probabilistisch erlaubt), begründet es aber erst in `09`, 4.1.
6. **Owner ≠ Prüfer bei einer Person.** U7 verlangt, dass Q3 seine Plattformen nicht prüft. Die Prüfzelle prüft sie – aber Q3 und Prüfzelle sind in
   Phase 0 Subagenten desselben Menschen mit demselben Modell. Korrelierte Fehler (`09`, Fable 4.2) machen diese Prüfung schwach. Ehrlich ist:
   In Phase 0 prüft der Linter deterministisch, was er kann, und Gruender den Rest; U7 wird erst mit getrennten Konten (Phase 1) und einer zweiten
   Modellfamilie (QE3) wirksam.
7. **ISO 9001:2026.** Die Norm ist seit 16.09.2026 veröffentlicht; v0.1 nannte 2015. Die Zuordnung in Abschnitt 3 folgt der harmonisierten Struktur und
   gilt für beide Fassungen; die normspezifischen Zeilen sind gegen den Text von 2026 zu prüfen, sobald er vorliegt (nicht recherchierbar ohne Kauf).
8. **Linter als Grundschutz.** Wer den Linter ändern darf, darf jede Regel aufweichen. Der Linter, `model/principles.yaml`, `model/policies/` und die
   Workflow-Dateien gehören zum Grundschutz: nur Gruender mergt, kein Agent hat Schreibrecht. Das stand in v0.1 nicht.
9. **SPOT-Drift.** Ein Modell im Repo kann von der Wirklichkeit abweichen (welche Agenten laufen wirklich?). In Phase 0 gibt es keinen Abgleich außer
   dem Launcher-Skript, das nur Agenten aus `model/agents/` startet. Das ist der Mindestmechanismus; ein echter Ist-Abgleich kommt mit P9 in Phase 1.

---

## 10. Offene Entscheidungen für Gruender

| # | Frage | Optionen | Empfehlung | Folgen | Umkehrbar |
|---|---|---|---|---|---|
| PE1 | Prinzipien U1–U16 als unumstößlich, mit Änderungsweg nach Abschnitt 1? (*Abgeleitet:* offen; die unumstößlichen Regeln selbst hat Gruender mit N9, N16 festgelegt) | a) ja; b) nur U1–U13, U14–U16 bleiben Vorschlag | a | die Prinzipien binden ab sofort Launcher und Bus | ja (L2) |
| PE2 | **Entschieden 2026-11-01 (`../decisions/system/`, 006):** Minimalversion ausgesetzt, Basisplattformen von Anfang an, Katalog heute P1–P13. Frage war: Plattformkatalog P1–P10 als Zielbild und Minimalversion 7.2 als Bauplan? | a) ja; b) Minimalversion noch enger (ohne Launcher-Skript); c) früh eine lokale Plattform als MCP-Server oder Python-Skript (Controlling oder Bus; **Richtung Gruender**, 2026-11-01) | c | P10 ist das billigste Stück Determinismus und Voraussetzung für Run-Records | ja |
| PE3 | SPOT in Phase 0 als Repo mit `model/`, Datenbank ab Phase 1 aus dem Repo erzeugt? (*Abgeleitet:* teilweise entschieden, N13: Die Organisation läuft in einem Repository, ins Repo gehört das Gerüst; die Datenbank ist offen) | a) ja; b) sofort Datenbank | a | Linter in GitHub Actions; `model/` gehört zum Grundschutz | b wäre schwer umkehrbar, a leicht |
| PE4 | Unternehmensarchitekt als eigener Agent, getrennt vom Stabs-Agenten? (*Abgeleitet:* im Aufbau von Gruender so vorgegeben, `../README.md`, N3, N5; offen bleibt nur die Aktivierung in `CLAUDE.md`, Entscheidung 2) | a) ja (zwei Rollen in `CLAUDE.md` Teil B); b) ein Agent mit zwei Modi | a | zwei Mandate, zwei Identitäten | ja |
| PE5 | Wie arbeitet das Sparring mit dem Architekten? | a) direkt lesend; b) nur über Gruender; c) gemeinsame Arbeit am System, Änderungen bleiben L2 bei Gruender (**Richtung Gruender**, 2026-11-01) | c | Zugang für das Sparring auf das Repo | ja |
| PE6 | ISO: Zuordnung ab Tag 1 im SPOT; 27001 beim ersten Konzernkunden; 42001 als Unterscheidungsmerkmal prüfen; **direkt nach ISO 9001:2026** arbeiten? | a) ja; b) ISO erst ab Phase 1 | a (Zuordnung kostet wenig) | `model/norms/` als Pflichtfeld je Kontrolle | ja |
| PE7 | Prüf-Plattform in eigenem Konto, Schlüssel bei der Prüfzelle? | a) ja ab Phase 1; b) ab Phase 2 | a | zweites AWS-Konto, geringe Kosten | ja |
| PE8 | Zielbild Phase 2: Mehrkontenstruktur mit Service Control Policies als technische Prinzipien? | a) ja; b) ein Konto mit IAM-Grenzen | a | Organisation mit OUs je Einheit | teuer umzubauen, deshalb früh entscheiden |
| PE9 | **Phase 0: GitHub Issues als Übergabe-Bus** (2.2)? (*Abgeleitet:* offen; mit der ausgesetzten Minimalversion führt `../model/platforms.yaml` P2 als *Vorschlag* lokal im Laufzeit-Ordner) | a) ja; b) sofort eigene Warteschlange | a | Vorlagen, Labels, Cron-Workflow; Wechsel zu P2 in Phase 1 | ja |
| PE10 | **Entschieden (N2):** b, es gibt immer eine Einheit, auch mit nur einem Team. Frage war: Einheiten-Tandem erst ab zwei Teams je Linie (7.2)? | a) ja; b) ab Tag 1 (Richtung Gruender: Einheiten je Produktion) | entschieden: b | Tandem von Anfang an (`../model/units/A.yaml`) | ja |
| PE11 | **Linter, Prinzipien, Policies und Workflows als Grundschutz** (nur Gruender mergt, kein Agent schreibt)? | a) ja; b) Architekt darf Linter ändern | a | Branch-Schutz mit CODEOWNERS | ja |
| PE12 | Modellkosten je Lauf von Anfang an auf die Kostenstelle des Teams buchen (P1/P8), auch in Phase 0 als Tabelle? (*Abgeleitet:* teilweise entschieden, N8, N21: Unternehmenskosten anteilig auf Agenten umgelegt plus Tokens in Euro, `internes Dokument`) | a) ja; b) erst mit API-Betrieb | a (sonst kein Business Case je Team) | Launcher schreibt Tokenzahl in den Run-Record | ja |

---

## 11. Folgeänderungen (vorgemerkt)

| Dokument | Anpassung |
|---|---|
| `README.md` (dieser Ordner) | Zeile für `10`; Lesereihenfolge |
| `../README.md`, Struktur | Ordner `model/` (SPOT, Phase 0), `operator/` |
| `../mandates/` | Mandate Unternehmensarchitekt, Q1–Q3 als Plattform-Owner (Q3 inkl. P10), Prüfzelle, Fehlerinjektion, Einheiten-Tandem A |
| `../policies/security-policy.md` | Bezug auf U1–U16, Prüfkonto, Kill-Switch je Plattform, Grundschutz (PE11), Gateway-Pflicht ab Phase 1 |
| `../adr/` | ADR „SPOT im Repo, Datenbank abgeleitet“; ADR „Übergabe-Bus: Issues in Phase 0, A2A-Format ab Phase 1“; ADR „Launcher als einziger Startpfad“ |
| `internes Dokument` | Zeile „Modell-API“ für Kampagnen und Eskalationen ≈ 100 € (7.2); entfällt mit der ausgesetzten Minimalversion (*Abgeleitet*) |
| `../playbooks/freigabeprozess.md` | Schritt 5 ergänzen: Auftrags-ID wird vom Werkzeug geprüft |
| `internes Dokument` | Blueprints Unternehmensarchitekt, Einheiten-PO, Einheitencoach, Prüfer; Feld `impact_assessment` (42001) |
| `.github/workflows/` | Linter LR1–LR21 (Phase 0: Teilmenge), Cron zum Nachfassen für Issues |

---

## Änderungen

- 2026-11-01: auf Gruenders Antworten N1–N25 gezogen, Stufen auf L0–L4 umgestellt, Teamschnitt und Takt angepasst.

- **Durchgang (2026-11-01):** auf den Stand N1–N25 gezogen: Einheiten-Tandem und Stabs-Agent, Einheit und Teamschnitt, ausgesetzte Minimalversion, LR1–LR21, Takt, entschiedene Punkte in PE1–PE12.
- **v0.2a (2026-11-01):** Gruenders Kommentare zum README und seine weiteren Prinzipien eingearbeitet (1, 2, 2.1, 2.2, 5, 7.2, PE2, PE5); Herkunft von U2, U3, U5, U6 präzisiert; Coverage: `internes Dokument`.
- **v0.2 (2026-10-31, Fable):** P10 Launcher, Erweiterungen P2/P4/P6/P7/P8. Controlling-
  Plattform mit Datenmodell, Werkzeugschnitt je Rolle und Bottom-up-top-down-Ablauf mit Codes aus `05`. Übergabe-Bus mit Semantik, A2A-Abbildung,
  Fehlerfällen und Phase-0-Umsetzung als GitHub Issues. ISO-Stand recherchiert (9001:2026 seit 16.09.2026; Amd 1:2024 für 27001 und 20000-1; 42005/42006)
  und Zuordnungstabelle nach harmonisierter Struktur. SPOT mit Entitätentabelle, Linter-Regeln LR1–LR16 und Policy-Ableitung; maschinenlesbares
  Beispiel in `../model/`. AWS-Pfad gegen Release Notes geprüft (AgentCore Policy und Evaluations GA März 2026, Harness GA Juni 2026, Agent
  Registry GA August 2026; Batch Evaluations, Guardrails am Gateway und Frankfurt-Verfügbarkeit nicht belegt, als Annahme markiert) und je Prinzip
  das technische Mittel. **Minimalversion Monat 1–6** (7.2) mit Budgetabgleich. Kritische
  Prüfung (Abschnitt 9), offene Entscheidungen PE1–PE12 mit Optionen, Folgen und Umkehrbarkeit.
- **v0.1 (2026-10-31):** erster Entwurf.
