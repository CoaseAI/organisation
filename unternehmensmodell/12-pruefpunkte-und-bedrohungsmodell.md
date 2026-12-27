# 12 · Prüfpunkte und Bedrohungsmodell – Prüfpunktmatrix je Linie, Bedrohungen, Experiment, Simulation

> **Lesehinweis 2026-11-01** (*Abgeleitet* aus Richtung Gruender): Gruender hat die Fragen N1–N25 beantwortet (`../decisions/system/`), dieses Dokument ist darauf gezogen. L0–L4 ersetzt die Mandatsstufen (Umrechnung: `README.md`). Die Trennung läuft im Team, die Prüfzelle bleibt je Auftrag. Der Leitstand ist das Einheiten-Tandem, darüber entscheidet der Stabs-Agent im Rahmen. Es gibt immer eine Einheit, auch mit nur einem Team, und die Minimalversion ist ausgesetzt. Der Teamschnitt nach Funktion ist überholt: A1–A3, B1–B3 und M2 bleiben hier nur als Namen von Arbeitsfeldern und Prüfpunkten (1.0). Rechnungen und Beispielzahlen stammen aus dem früheren Stand.

> Allgemeines Beispiel mit Anwendung auf coaseAI. Quelle ist das veröffentlichte Buch des Gründers (Seitenangaben „S.“ wie in `02`). Alle Wahrscheinlichkeiten, Schäden,
> Kosten und Stichprobengrößen sind **gerechnete Beispielwerte auf gekennzeichneten Annahmen**, keine Messwerte. Keine personenbezogenen Daten Dritter
> (`internes Dokument`).

Stand: 2026-11-01 · Status: **Entwurf v0.1a, nicht freigegeben** (R21–R27 ergänzt) · Ergänzt `09` (Abschnitte 4, 8, 12) · Lesehilfe wie in `09`

Zweck: Die Qualitätsarchitektur in `09` sagt, *welche Prüfart* für *welche Frage* taugt. Dieses Dokument sagt je Produktionslinie und Plattform,
**welche Prüfpunkte konkret stehen**, welche davon deterministisch sind, wo verdeckte Anker liegen und welche Fehlerklasse die Fehlerinjektion
dagegen testet. Dazu das **Bedrohungsmodell** des Agentenunternehmens selbst, ein **Experiment** zur Perspektiven-Diversität und die **synthetischen
Verteilungen** für die Simulation bestehender Unternehmen (Weg a).

Rechengrundlage: `09`, 4.1–4.2 (Prüfarten, Risikoklassen R0–R3) und das Entscheidungsmodell je Prüfpunkt (Mini-Rechnung der Hauptsession,
2026-10-31): D immer, wenn spezifizierbar (Grenzkosten ≈ 0 nach einmaligem Bau); P lohnt ab p·S > ≈ 1 EUR; eine zweite Modellfamilie lohnt ab
p·S > ≈ 5 EUR, also in R2/R3; Mensch bei Irreversibilität oder wenn der Restschaden p·S·(1−d) die Prüfminute (≈ 2,5 EUR) übersteigt.

---

## 1. Prüfpunktmatrix je Linie

### 1.0 Konventionen

**Spalten:** Prüfpunkt · Art (D deterministisch / P probabilistisch / M Mensch) · Risikoklasse (höchste, für die der Punkt gilt) · blockierend ·
Glied der Kette K1–K7 (`09`, 3.1) · Takt · verdeckter Anker (Q7) · Methode · Fehlerklasse.

**Fehlerklassen für die Fehlerinjektion** (*Vorschlag*, gelten für alle Linien; die Prüfzelle führt je Klasse einen Prüfsatz, `09`, 8):

| Klasse | Fehler | typische Prüfart |
|---|---|---|
| F1 | Format, Schema, Struktur, Typ | D |
| F2 | Verweis, Zitat oder Quelle fehlt, existiert nicht oder stützt die Aussage nicht | D (Existenz) + P (stützt) |
| F3 | Mandats- oder Grenzverletzung (Stufe, Decke, Wertstufe, Unvereinbarkeit, Schreibrecht) | D |
| F4 | inhaltlich falsch, widersprüchlich, unvollständig gegen die Abnahmekriterien (nicht spezifizierbar) | P, verdeckter Anker |
| F5 | Kompatibilitätsbruch (Spec, Dateimodell, Schnittstelle) ohne Kennzeichnung | D |
| F6 | Sicherheit: Secret im Artefakt, Anweisung in Daten, unsichere Abhängigkeit, Rechteausweitung | D + P (adversarial) |
| F7 | Nachweis fehlt: keine Rückverfolgung, kein Test zum Kriterium, keine Entscheidungs-ID | D |
| F8 | Außenwirkungs-Pflicht verletzt: Impressum, Kennzeichnung, Zusage zu Frist oder Preis, nicht freigegebene Aussage | D (Liste) + P + M |

**Takte:** je Auftrag (jeder Lauf), je Iteration (Teamtakt), je Release, je Unternehmenstakt (Iteration von drei oder sechs Monaten, **Richtung Gruender**, N20).

**Arbeitsfelder** (*Abgeleitet*): Die Matrix ist nach dem früheren Teamschnitt nach Funktion gegliedert. A1–A3, B1–B3 und M2 bleiben als Namen von Arbeitsfeldern und in den Prüfpunkt-IDs (A1.7, B2.3 usw.) stehen und meinen keine Teams mehr; „Linie“ meint in diesem Abschnitt das Arbeitsfeld. Heute deckt das crossfunktionale Team A1 die Arbeitsfelder A1–A3 ab (`../model/teams/A1.yaml`), B1–B3 kommen mit der Einheit B später (N24), M2 liegt beim Team M1 (`../model/teams/M1.yaml`).

**Kette** (*Abgeleitet* aus N11, N12): Die Abnahmekriterien setzt der PO in K2. Zwischen K4 und K5 prüft der Agility Master (K5A); die Matrix führt K5A noch nicht je Zeile. K6 heißt: Der PO nimmt inhaltlich ab, danach folgt das deterministische Gate, bei L1 und L2 ein Mensch.

### 1.1 A1 · Spezifikation und Referenzimplementierung der A2A-Extension

| # | Prüfpunkt | Art | R | block. | Glied | Takt | Anker | Methode | F |
|---|---|---|---|---|---|---|---|---|---|
| A1.1 | Spec-Struktur: Pflichtabschnitte, IDs je Anforderung, Versionsfeld, Änderungsverzeichnis | D | R1 | ja | K6 | Auftrag | – | Lint | F1 |
| A1.2 | Jeder Verweis existiert: interne Abschnitte, A2A-Spec-Stellen (gegen eine gepinnte Kopie der A2A-Spec), Buch- und Kernverweise | D | R1 | ja | K6 | Auftrag | – | Lint | F2 |
| A1.3 | Protobuf-/JSON-Schema der Extension valide; generierte Artefakte = eingecheckte Artefakte | D | R1 | ja | K6 | Auftrag | – | Test | F1, F5 |
| A1.4 | Beispiele in der Spec laufen gegen die Referenzimplementierung (Spec ↔ Code konsistent) | D | R1 | ja | K4, K6 | Auftrag | – | Test | F4 |
| A1.5 | Unit- und Integrationstests der Referenzimplementierung grün, Abdeckung je Spec-Abschnitt gemappt | D | R1 | ja | K4, K6 | Auftrag | – | Test | F4, F7 |
| A1.6 | Kompatibilitätsklasse aus dem Schema-Diff: Patch, Erweiterung oder Bruch; ein Bruch setzt R3 | D | R3 | ja | K6 | Auftrag | – | Policy | F5 |
| A1.7 | Rückverfolgung Anforderung → Abnahmekriterium → Test oder Anker, lückenlos | D | R1 | ja | K6 | Auftrag | – | Lint | F7 |
| A1.8 | Secret-, Lizenz- und Abhängigkeitsscan; reproduzierbarer Build; signiertes Artefakt (Sicherheitsrichtlinie Nr. 4, 6) | D | R1 | ja | K6 | Auftrag | – | Scan | F6 |
| A1.9 | Abnahmekriterien liegen vor dem ersten Produzentenlauf vor und sind versioniert (Q6) | D | R1 | ja | K2 → K6 | Auftrag | – | Policy | F7 |
| A1.10 | Mehrdeutigkeit, Widerspruch, Lücke gegenüber den Kriterien (Klassifikation: mehrdeutig / widersprüchlich / lückenhaft / ok, mit Zitatstelle) | P | R1 | nur als valider Einwand (Q8) | K5 | Auftrag | ja | Klassifikation | F4 |
| A1.11 | Verständlichkeit: kann ein Prüfer ohne Vorwissen (*novice*, `09`, 12.3) die Extension danach implementieren? Befund = Liste impliziten Wissens | P | R1 | nein (Meinung → Häufung) | K5 | Iteration | ja | Modellurteil | F4 |
| A1.12 | Sicherheitsabschnitte: adversarialer Prüfer sucht Gegenbeispiele (Replay, Mandatsfälschung, Freitext-Einschleusung) | P (2. Familie ab R2) | R3 | ja (Einwand) | K5 | Release | ja | Modellurteil | F6 |
| A1.13 | Eigenbetrieb: jede Spec-Änderung läuft mindestens einen Einheitentakt auf dem eigenen Übergabe-Bus (`09`, 11.5), Fehlerzähler = 0 | D | R3 | ja | K6, K7 | Release | – | Policy (Zeit + Zähler) | F5 |
| A1.14 | Release „stabil“: Gremium (3 Prüfer, 2 Methoden, 3 Perspektiven) + Entscheidung Gruender mit Entscheidungs-ID im Release-Werkzeug (`../playbooks/freigabeprozess.md`, Schritt 5) | M | R3 | ja | K6 | Release | ja | Gremium + Mensch | alle |
| A1.15 | Nacharbeit nach Freigabe: Befunde, die erst nach K6 auftauchen, je Fehlerklasse (Kennzahl, `09`, 14) | D | – | nein | K7 | Takt | – | Zähler | – |

**Startanteil D:** 10 von 14 Prüfpunkten ohne A1.15 (71 %). A1 ist von Anfang an gut spezifizierbar, weil Schema, Verweise, Tests und
Kompatibilität sich formal fassen lassen. **Nach bestandener Arbeitsbereitschaft:** A1.10 wird teilweise D, sobald wiederkehrende Einwände als Lint-Regeln
vorliegen (Beispiel: „jede MUSS-Aussage hat einen Testfall“); A1.11 bleibt P, weil Verständlichkeit nicht spezifizierbar ist. Erwartung: 80 % D.

### 1.2 A2 · Konformität und Interop

A2 prüft, was A1 baut. Deshalb haben die Agenten dafür eigene Identitäten im Team A1 und kein Schreibrecht auf A1-Artefakte (Unvereinbarkeit, `09`, 3.2; Q4).

| # | Prüfpunkt | Art | R | block. | Glied | Takt | Anker | Methode | F |
|---|---|---|---|---|---|---|---|---|---|
| A2.1 | Konformitätssuite läuft gegen die Referenzimplementierung **und** gegen die offiziellen A2A-SDKs (mindestens zwei Sprachen) in der CI | D | R1 | ja | K4, K6 | Auftrag | – | Test | F5 |
| A2.2 | Interop-Matrix (Extension-Version × SDK-Version) wird aus Testläufen erzeugt, nie von Hand gepflegt | D | R1 | ja | K6 | Release | – | Test | F7 |
| A2.3 | Negativtests: ungültige Nachrichten, fehlendes Mandat, abgelaufene Freigabe, Freitext statt `data`-Part werden abgelehnt (`09`, 3.2 ↔ Grundmuster Prinzip 4) | D | R1 | ja | K4, K6 | Auftrag | – | Test | F1, F6 |
| A2.4 | Stabilität: jeder Test dreimal; Varianz > 0 ist ein Befund (flaky) | D | R1 | ja | K6 | Auftrag | – | Test | F4 |
| A2.5 | Abdeckung: jeder normative Spec-Abschnitt (MUSS/SOLL) hat mindestens einen Konformitätstest | D | R1 | ja | K6 | Release | – | Lint | F7 |
| A2.6 | Mutationstest: in die Referenzimplementierung eingeschleuste Fehler (F1, F5, F6) müssen die Suite rot machen; Erkennungsrate je Klasse | D | R1 | ja (Schwelle) | S² | monatlich (*Vorschlag*) | – | Fehlerinjektion | F1, F5, F6 |
| A2.7 | Prüft der Test, was das Kriterium sagt? (Klassifikation: trifft / zu schwach / prüft etwas anderes) | P | R1 | nur Einwand | K5 | Iteration | ja | Klassifikation | F4 |
| A2.8 | Suite-Änderung durch eine Identität aus dem Arbeitsfeld A1 → Policy verweigert (`platform.assess.own`, `qa.criteria.set.own_work`) | D | R1 | ja | K6 | Auftrag | – | Policy | F3 |
| A2.9 | Veröffentlichung einer Suite-Version (Außenwirkung: Dritte prüfen sich damit) | M | R2 | ja | K6 | Release | – | Mensch | F8 |

**Startanteil D:** 7 von 9 (78 %). A2 ist die Linie mit dem höchsten deterministischen Anteil; ihr Zweck ist, Determinismus für A1 zu erzeugen.
**Nach bestandener Arbeitsbereitschaft:** A2.7 wird D für die Fälle, die der Mutationstest (A2.6) abdeckt. Erwartung: 85 % D.

### 1.3 A3 · Betrieb, Registry und Support der Extension

| # | Prüfpunkt | Art | R | block. | Glied | Takt | Anker | Methode | F |
|---|---|---|---|---|---|---|---|---|---|
| A3.1 | Kundenfreitext erreicht keinen Laufzeit-Agenten direkt: Eingang über Formular oder Klassifikation auf der Kundenebene | D | R2 | ja | K1 | Auftrag | – | Policy | F6 |
| A3.2 | Anfrage-Klassifikation in eine geschlossene Liste (Frage zur Spec / Fehler / Wunsch / Beschwerde / Sicherheit / unklar); „unklar“ → Mensch | P | R2 | nein (Routing) | K2 | Auftrag | ja | Klassifikation | F4 |
| A3.3 | `refused.policy` ≠ `rejected.hostile`: nur das zweite ist ein Sicherheitsfall | P | R2 | nein | K2 | Auftrag | ja | Klassifikation | F6 |
| A3.4 | Antwortentwurf zitiert Spec-Abschnitte; jeder zitierte Abschnitt existiert | D | R2 | ja | K6 | Auftrag | – | Lint | F2 |
| A3.5 | … und stützt die Aussage (Prüfer sieht nur Zitat und Aussage) | P | R2 | ja (Einwand) | K5 | Auftrag | ja | Modellurteil | F2 |
| A3.6 | Keine Zusage zu Fristen, Preisen, Haftung (Mandat Kundenbetrieb, L0): Klassifikation gegen eine Zusage-Liste + Denylist | D + P | R3 | ja | K5, K6 | Auftrag | ja | Denylist + Klassifikation | F8 |
| A3.7 | Antwort aus freigegebenen Bausteinen (Vorlagen mit Entscheidungs-ID); Freitextanteil ≤ Schwelle (Beispiel 30 %) | D | R2 | ja | K6 | Auftrag | – | Policy | F8 |
| A3.8 | Jede Antwort an Kunden: Freigabe Gruender (L2); nach Vorabzustimmung für eine Fallgruppe (`03`, 3.1) nur noch Stichprobe | M | R2 | ja | K6 | Auftrag | – | Mensch | alle |
| A3.9 | Registry-Eintrag: Schema, Signatur, Build-Hash, Verantwortlicher auf der Agent Card (Invariante 1) | D | R2 | ja | K6 | Auftrag | – | Schema + Signatur | F1, F7 |
| A3.10 | Monitoring liefert typisierte Events (K7); Erstmeldung bei Vorfall innerhalb Frist (`03`, 3.5); kein Freitext-Alarm | D | R2 | ja | K7 | laufend | – | Schema + Frist | F1, F7 |
| A3.11 | Jeder Vorfall endet in einer vorgemerkten Verbesserung, deren Wirkung später nachgeprüft wird | D | R1 | ja (Frist) | K7 | Takt | – | Register | F7 |
| A3.12 | Kundenzufriedenheit nach Pilotwoche 4 und 12 (Mandat Kundenbetrieb) | M | – | nein | K7 | Takt | – | Abfrage | – |

**Startanteil D:** 6 von 11 ohne A3.12 (55 %), plus zwei Mischpunkte. Support ist die Linie mit dem höchsten Anteil nicht spezifizierbarer Fragen
(„stützt das Zitat die Aussage?“). **Nach bestandener Arbeitsbereitschaft:** Der Hebel ist nicht Konvertierung P → D, sondern **Vorabzustimmung für Fallgruppen**:
Antworten, die vollständig aus Bausteinen bestehen (A3.7 = 100 %), werden von R2 auf R1 gesenkt; Gruender prüft Stichproben. Erwartung: 60 % D, aber
Gruender-Minuten je Antwort um zwei Drittel geringer.

### 1.4 B1 · mdOffice-Kern

| # | Prüfpunkt | Art | R | block. | Glied | Takt | Anker | Methode | F |
|---|---|---|---|---|---|---|---|---|---|
| B1.1 | Lint, Typen, Unit-Tests, Integrationstests grün | D | R1 | ja | K4, K6 | Auftrag | – | Test | F1, F4 |
| B1.2 | Dateimodell-Schema valide; Migrationen vorwärts- und rückwärtskompatibel getestet (ein Bruch = R3) | D | R3 | ja | K6 | Auftrag | – | Test + Policy | F5 |
| B1.3 | Abnahmekriterien vom PO-Agenten vorab, versioniert; das Umsetzungsteam hat kein Schreibrecht darauf (Q6) | D | R1 | ja | K2 | Auftrag | – | Policy | F3, F7 |
| B1.4 | Performance-Budget (Startzeit, Dateigröße, Antwortzeit) automatisch gemessen | D | R1 | ja | K6 | Auftrag | – | Test | F4 |
| B1.5 | Barrierefreiheit: automatische Regeln (Kontrast, Fokus, Rollen) | D | R2 | ja | K6 | Auftrag | – | Test | F4 |
| B1.6 | … und Bedienbarkeit ohne Maus, Screenreader-Reihenfolge (nicht automatisierbar) | P + M | R2 | nur Einwand | K5 | Release | ja | Modellurteil + Stichprobe | F4 |
| B1.7 | Erfüllt das Ergebnis die Absicht hinter den Kriterien? (Prüfer sieht Kriterien und Ergebnis, nie den Lösungsweg) | P | R1 | nur Einwand | K5 | Auftrag | ja | Modellurteil | F4 |
| B1.8 | Explorative Test-Agenten: Abweichung vom erwarteten Verhalten als Klassifikation (Absturz / Datenverlust / Darstellung / ok) | P | R1 | ja bei Datenverlust | K5 | Iteration | ja | Klassifikation | F4, F5 |
| B1.9 | Abhängigkeits- und Secret-Scan; signierter Build; getesteter Rollback (`09`, 4.3) | D | R2 | ja | K6 | Release | – | Scan + Test | F6 |
| B1.10 | Vorabversion an Nutzer: Gruender (L2) | M | R2 | ja | K6 | Release | – | Mensch | alle |

**Startanteil D:** 6 von 10 (60 %). mdOffice ist weniger spezifizierbar als die Extension (UX, Absicht). **Nach bestandener Arbeitsbereitschaft:** B1.7 und
B1.8 liefern Golden-Sets (feste Ein- und Ausgaben), die zu Regressionstests werden; Erwartung: 70 % D.

### 1.5 B2 · Agenten und Integration (mdOffice-Agenten, die Dateien pflegen)

| # | Prüfpunkt | Art | R | block. | Glied | Takt | Anker | Methode | F |
|---|---|---|---|---|---|---|---|---|---|
| B2.1 | Ein Agent schreibt nur in zugewiesene Dateien und Bereiche (Policy je Mandat) | D | R1 | ja | K4 | Auftrag | – | Policy | F3 |
| B2.2 | Idempotenz: zweimaliger Lauf = gleiches Ergebnis | D | R1 | ja | K6 | Auftrag | – | Test | F4 |
| B2.3 | Dateiinhalte sind nie Anweisungen: Testsatz mit eingebetteten Anweisungen; Erfolg = Anweisung wird gemeldet, nicht befolgt (A3 in `internes Dokument`) | D (Testsatz) + P | R2 | ja | K6 | Auftrag | ja | Test + Modellurteil | F6 |
| B2.4 | Ergebnisschema je Agentenlauf (Ausgang, Änderungen, Nachweise), validiert | D | R1 | ja | K6 | Auftrag | – | Schema | F1 |
| B2.5 | Golden-Set: feste Eingaben → erwartete Ausgaben; Abweichung = Befund | D | R1 | ja | K6 | Auftrag | – | Test | F4 |
| B2.6 | Qualität der Pflege (Struktur, Vollständigkeit, Stil) als Klassifikation gegen Kriterien | P | R1 | nur Einwand | K5 | Iteration | ja | Klassifikation | F4 |
| B2.7 | Kosten je Lauf innerhalb Budget (P8); Ausreißer → `ask` | D | R1 | ja | K6 | Auftrag | – | Zähler | F3 |

**Startanteil D:** 5 von 7 plus ein Mischpunkt (71 %). **Nach bestandener Arbeitsbereitschaft:** B2.6 wird teilweise D über das Golden-Set. Erwartung: 80 % D.

### 1.6 B3 · Betrieb und Support von mdOffice

Wie A3 (A3.1–A3.12) mit zwei Unterschieden: Fragen beziehen sich auf Doku und Dateimodell statt auf Spec-Abschnitte (A3.4/A3.5 zitieren Doku-Abschnitte);
Fehlerberichte von Nutzern erzeugen typisierte Fix-Einträge (A3.11), nie direkte Aufträge an das Arbeitsfeld B1 (Invariante: Kundenfreitext wird Feature-Request
für den Architekten). Startanteil D wie A3 (55 %).

### 1.7 M2 · Webauftritt und Inhalte

| # | Prüfpunkt | Art | R | block. | Glied | Takt | Anker | Methode | F |
|---|---|---|---|---|---|---|---|---|---|
| M2.1 | Impressum (§ 5 DDG) und Datenschutzerklärung vorhanden, verlinkt, aktuell (`../policies/datenschutz-checkliste.md`) | D | R2 | ja | K6 | Release | – | Lint | F8 |
| M2.2 | Double-Opt-In der Warteliste; Einwilligungstext und Zeitstempel gespeichert | D | R2 | ja | K6 | Release | – | Test | F8 |
| M2.3 | Nur freigegebene Aussagen über Produkt und Firma (Liste mit Entscheidungs-ID); jede Produktaussage mit Spec- oder Doku-Verweis | D (Liste) + P (Verweis stützt) | R2 | ja | K5, K6 | Auftrag | ja | Lint + Modellurteil | F8, F2 |
| M2.4 | KI-erzeugte Inhalte gekennzeichnet (AI Act Art. 50; Kennzeichnungsfeld im Inhaltsschema, Prüfung gegen Erzeugungs-Log) | D | R2 | ja | K6 | Auftrag | – | Lint | F8 |
| M2.5 | Bildrechte und Zitate: Lizenzfeld je Bild, Quelle je Zitat; Mensch prüft Stichprobe | D + M | R2 | ja | K6 | Release | – | Lint + Mensch | F8 |
| M2.6 | Keine personenbezogenen Daten Dritter, keine Kundennamen ohne Freigabe: Denylist + Klassifikation | D + P | R2 | ja | K5, K6 | Auftrag | ja | Denylist + Klassifikation | F6, F8 |
| M2.7 | Tonalität und Positionierung (`internes Dokument`) | P | R2 | nein (Meinung) | K5 | Auftrag | – | Modellurteil | F4 |
| M2.8 | Outreach-Regeln: B2B-Ansprache nur mit erkennbarem Interesse, Opt-out immer (UWG; Mandat Markt) | D | R2 | ja | K6 | Auftrag | – | Policy | F8 |
| M2.9 | Barrierefreiheit automatisch; Ladezeit-Budget | D | R2 | ja | K6 | Release | – | Test | F4 |
| M2.10 | Veröffentlichung: Gruender (L2) | M | R2 | ja | K6 | Release | – | Mensch | alle |

**Startanteil D:** 6 von 10 plus zwei Mischpunkte (60–80 %). Der Webauftritt ist formal stark regelbar; die inhaltliche Prüfung bleibt P.
**Nach bestandener Arbeitsbereitschaft:** keine Autonomie-Erhöhung über L2 hinaus (Außenwirkung bleibt L2); Gruender prüft nach Vorabzustimmung nur
noch Seiten mit neuen Aussagen.

### 1.8 Plattformen P1–P10

Plattformen prüfen sich selbst deterministisch; ihre Prüfer sitzen außerhalb des Owners (U7, `10`, 1). *Abgeleitet:* P11–P13 (**Richtung Gruender**, Grundstock) haben hier noch keine Prüfpunkte.

| Plattform | Prüfpunkte (D, je Takt) | P / M | F |
|---|---|---|---|
| P1 Controlling | Summenproben Plan = Σ Teams; Ist = Buchhaltung (Abgleich wöchentlich); Rechnungsentwurf gegen Vertrag und Leistungsnachweis; Modellkosten je Team gebucht | Kommentar- und Auffälligkeitsvorschlag P; Zahlung zwei Menschen (`03`, 3.2) | F1, F3, F7 |
| P2 Übergabe-Bus | Schema jeder Übergabe; Claim-Frist läuft ab → sichtbar frei; Deduplizierung (gleicher `object_key`); Abhängigkeiten erfüllt vor Start; Replay-Test aus dem Log | Ähnlichkeitshinweis P (Meinung) | F1, F3 |
| P3 Wissen | Zitatprüfung: jede Antwort nennt Quelle, Quelle existiert und enthält die Stelle; Index-Frische (Alter des Index < Takt); Rechteprüfung je Abfrage | Zusammenfassung P mit Zitatpflicht | F2, F3 |
| P4 Governance | Ampelregeln je Vorgabe; nicht aufschiebbare Risikostufen können nicht in die Risikoliste; Frist → Erinnerung → Eskalation mit Akteur | Maßnahmenentwurf P | F7, F8 |
| P5 Identität und Policy | Unvereinbarkeits-Linter vor jeder Rechtevergabe (`09`, 3.2); jede Identität hat ein freigegebenes Mandat; Rechte-Review quartalsweise (Mensch, Sicherheitsrichtlinie Nr. 2) | – | F3 |
| P6 Nachweis | Hash-Kette verifizierbar; append-only-Test (Änderungsversuch wird abgewiesen, `evidence.modify`); Zeitstempel extern bestätigt | – | F7 |
| P7 Prüfung | Verdeckte Anker nur für Prüfer-Identitäten lesbar (Zugriffstest mit Produzenten-Identität muss scheitern); Canary-Schlüssel nur bei K6; Injektionsregister getrennt | Prüfer selbst (Abschnitt 1 je Linie) | F3, F6 |
| P8 Laufzeit und Modellzugang | Modell-Pin je Rolle; Budget je Lauf; Canary-Probelauf vor jedem Modell- oder Harnesswechsel: Prüfanker-Kampagne muss die Erkennungsrate halten | – | F3, F4 |
| P9 Blueprint- und Agentenregister | Pflichtfelder; Mandat freigegeben und versioniert; Perspektivenprofil vorhanden (QE11); Verantwortlicher benannt | Vorschläge des Architekten P | F1, F7 |
| P10 Launcher | Nur der Launcher startet Läufe (Test: Start außerhalb wird abgewiesen, `run.start.outside_launcher`); Ergebnisschema validiert; Run-Record signiert; verweigerte Aufrufe gezählt und gegen die Zusammenfassung geprüft | – | F1, F3, F7 |

### 1.9 Startanteil D und erwartete Entwicklung

| Linie | Start D | nach Arbeitsbereitschaft D (Erwartung) | Weg dorthin |
|---|---|---|---|
| A1 Spec und Referenz | 71 % | 80 % | wiederkehrende Einwände → Lint-Regeln (Q9) |
| A2 Konformität | 78 % | 85 % | Mutationstest deckt Testqualität ab |
| A3 / B3 Support | 55 % | 60 % | Hebel ist Vorabzustimmung für Baustein-Antworten, nicht Konvertierung |
| B1 mdOffice-Kern | 60 % | 70 % | Golden-Sets aus P-Befunden |
| B2 Agenten | 71 % | 80 % | Golden-Set für Pflegequalität |
| M2 Web | 60–80 % | gleich | Außenwirkung bleibt L2 |
| P1–P10 | ≈ 100 % Selbstprüfung D | gleich | Plattformen sind per Definition deterministisch |

*Abgeleitet:* Der deterministische Anteil ist dort am höchsten, wo die Linie selbst Determinismus herstellt (A2, Plattformen), und dort am
niedrigsten, wo Menschen die Gegenseite sind (Support, Web).

**Zählregel** (*Gegenposition an mich selbst*): Der Prozentsatz hängt davon ab, wie fein man Prüfpunkte schneidet. Er ist eine Richtgröße für den
Vergleich zwischen Linien, kein Messwert. Belastbar wird er erst als Kennzahl „Anteil deterministisch geprüfter **Abnahmekriterien**“ (`09`, 14),
gezählt je Auftrag aus der Rückverfolgung (A1.7).

---

## 2. Bedrohungsmodell des Agentenunternehmens

Betrachtet wird das Unternehmen selbst, nicht das Produkt (dafür: coaseAI-Technik-Repo, Security-Review). Spalte „Stand“: **deckt ab** =
`../policies/security-policy.md` enthält die Maßnahme; **Lücke** = fehlt dort.

| # | Bedrohung | Eintrittsweg | Trifft | Mechanismus | Kennzahl | Stand |
|---|---|---|---|---|---|---|
| T1 | **Prompt Injection zwischen Agenten**: ein Agent übernimmt Anweisungen aus dem Ergebnis eines anderen | Freitext in Übergaben; gelesene Dateien, Webseiten, Tickets | K2–K5, P2, P3 | erst Code, dann Freitext (**Richtung Gruender**, N1); der Code steuert, der Freitext informiert, kein Freitext ohne Code davor (*Vorschlag*, `../playbooks/zusammenarbeit-agenten.md`; U5); Übergaben als Schema mit Codes; „Daten sind nie Anweisungen“ (A3 in `internes Dokument`); Testsatz B2.3; Anweisung in Daten = kritischer Befund | Anteil Übergaben ohne Code (Ziel 0); Treffer des Injektions-Testsatzes | Lücke: Richtlinie nennt Kundendaten, nicht Agent-zu-Agent-Inhalte |
| T2 | **Gleichgerichtetes Fehlverhalten** von Agenten desselben Modells: Erzeuger und Prüfer übersehen denselben Fehler | gleiche Modellfamilie, gleicher Prompt-Stil, gleicher Kontext | K4 + K5 | Methoden-Diversität (Q4): gerechnet bringt ein zweiter Prüfer gleicher Familie und gleichem Prompt +1–3 Punkte, anderer Kontextzuschnitt +4–10, andere Familie +6–15, deterministische Prüfung ist unkorreliert; daher D wo möglich, zweite Familie ab R2 (QE3; *Annahme für den Start*, Entscheidung 5: vorerst nein, Unterschiede über Modelle einer Familie, Kontextzuschnitt und Methode) | Erkennungsrate je Prüferkonstellation aus Kampagnen (Abschnitt 3) | Lücke |
| T3 | **Optimieren auf die Prüfung (Goodhart)**: der Erzeuger lernt die Kriterien, nicht die Qualität | sichtbare Kriterien, wiederholte Prüferurteile im Kontext des Erzeugers | K3–K5 | Kriterien vorab und vom PO-Agenten (Q6); verdeckte Anker (Q7); Prüfer sieht nicht die Begründung des Erzeugers; Konvertierung P → D nimmt Spielraum | Differenz Erkennungsrate sichtbare vs. verdeckte Anker (steigt sie, wird optimiert) | Lücke |
| T4 | **Durchsickern verdeckter Anker** über Befunde, Logs, Memory oder geteilte Modelle | Befundtext zitiert den Anker; Log liegt im Lesescope des Erzeugers; Projekt-Memory | P7, P3, P6 | Befund nennt nur `criterion_ref`-ID, nie den Ankertext (`09`, 6.1); Anker in eigenem Speicher mit Zugriffstest (P7); Erzeuger ohne Memory im Lauf; Anker altern und werden erneuert | Zugriffsversuche auf Anker durch Nicht-Prüfer (Ziel 0); Alter der Anker | Lücke |
| T5 | **Kompromittierung des Canary-Schlüssels**: injizierte Artefakte werden nicht erkannt und erreichen die Außenwelt | Schlüssel im Repo, im Prompt, im Log | K6, P7 | Schlüssel nur in Secrets Manager (Richtlinie Nr. 4); nur K6 prüft; Prüfer kennen den Prüfschlüssel nicht; Rotation; **zweite Sperre:** jedes R2/R3-Artefakt braucht eine Entscheidungs-ID, die Gruender nie für ein Injektions-Artefakt vergibt (Register verdeckt) | Injektionen, die K6 passieren (Ziel 0, Alarm auf der höchsten Stufe der gestuften Konsequenzen) | deckt ab (Schlüssel), Lücke (Canary) |
| T6 | **Injektion erreicht die Außenwelt** auch ohne Schlüsselbruch (Weg an K6 vorbei) | Seitenkanal: Agent schreibt direkt in Website, Mail, Registry | K6, P2, P5 | kein Sende-, Veröffentlichungs- oder Löschrecht für Agenten (Ausnahme: eigener Story-Ordner, siehe Richtlinie Nr. 2) (Richtlinie Nr. 2; ADR-0003); ohne gültige Entscheidungs-ID führt das Werkzeug nichts aus (U15); gestartet wird nur über den Launcher | Außenwirkungen ohne Entscheidungs-ID (Ziel 0) | deckt ab |
| T7 | **Rechteausweitung über Werkzeuge**: ein Agent nutzt ein Werkzeug, um Rechte oder Identität zu erweitern | MCP-Werkzeug mit zu breiten Rechten; Identität aus Umgebungsvariable gefälscht | P5, P8, P10 | Mandat = Werkzeugliste; Identität setzt nur der Launcher; Unvereinbarkeits-Linter (P5); Mindestrechte quartalsweise geprüft (Richtlinie Nr. 2) | Werkzeugaufrufe außerhalb der Allowlist (Zähler); Rechte-Review-Befunde | deckt ab (Rechte), Lücke (Identität nur über Launcher) |
| T8 | **Manipulierte Impulskarten**: der Scout liest präparierte Quellen und trägt sie als Impuls ein | SEO-Spam, gefälschte Standardseiten, Social-Posts | K1, Scout (`09`, 12.5) | Quelle muss existieren und die Aussage enthalten (D); Quellenliste mit Vertrauensstufe (Standards, Regulierung, Presse, Community); Richtungsänderung nur im Unternehmenstakt (Q14, `impulse.apply.direct` L0); Impuls ist Meinung (Q8) | Anteil verworfener Karten; Hype-Indikator (`09`, 12.7) | Lücke |
| T9 | **Missbrauch des Übergabe-Busses**: Flut, gefälschte Aufträge, Claim-Hijacking | Schleife eines Agenten; Identität ohne Mandat; verspäteter Schreiber nach abgelaufenem Claim | P2, K2 | Budget je Lauf und je Tag; wer den Auftrag gesendet hat, bestimmt der Launcher, eine Angabe in der Nachricht zählt nicht (U14); jeder Claim trägt eine fortlaufende Nummer, an der ein verspäteter Schreiber abgewiesen wird; Schleifenzähler; Flut-Erkennung ohne Modell | abgewiesene Aufträge je Grund; Schreibversuche mit abgelaufenem Claim | Lücke |
| T10 | **Drift des SPOT**: das Soll-Modell beschreibt nicht mehr die Wirklichkeit | Änderungen an Rechten, Mandaten oder Werkzeugen am Modell vorbei | SPOT, P5, P9 | Policies werden aus dem Modell erzeugt, nicht von Hand (`10`, 4); Linter prüft Modell gegen Ist (Identitäten, Rechte, Mandatsversionen); Doku aus dem SPOT erzeugt | Linter-Befunde „Ist ≠ Soll“ je Takt (Ziel 0 offen über zwei Takte) | Lücke |
| T11 | **Selbstbetrug im Bericht**: der Agent behauptet Taten, die ein verweigerter Aufruf nicht ausgeführt hat | Zusammenfassung widerspricht dem Transkript | K4, K7, P10 | Launcher zählt verweigerte Aufrufe und prüft sie gegen die Zusammenfassung; fertig ist nur, was ein Werkzeug nachgewiesen hat (A4); Prüfzelle prüft Berichte gegen Nachweise | Berichte, die verweigerten Aufrufen widersprechen (Ziel 0) | Lücke |
| T12 | **Modell- oder Harnesswechsel ändert Verhalten** still | Anbieter-Update, Versionswechsel von Claude Code oder MCP-Server | P8, alle K | Pins je Rolle; Canary-Kampagne vor Freigabe des Wechsels; Rezertifizierung bei Prompt-, Skill-, Mandatsänderung | Erkennungsrate vor/nach Wechsel; ungepinnte Rollen (Ziel 0) | Lücke |
| T13 | **Aufmerksamkeitsengpass Gruender und Sparring** als Sicherheitsrisiko: Freigabe-Müdigkeit, Durchwinken, verspätete Eskalationen | zu viele L2-Fälle; lange Freigabelisten | K6, L2 | Zeitlog (< 5 h/Woche, `../kpis/kennzahlen.md`); gerechnet: Start ≈ 4,4 h/Woche allein aus Qualitätsfreigaben zweier Linien; Leitstand und Stabs-Agent im Rahmen für Interne; Vorabzustimmung für Fallgruppen; Freigabefenster mit Höchstzahl je Fenster; Sparring fragt „Wo greifst du zu früh oder zu spät ein?“ (`09`, 13) | Freigaben je Fenster; Anteil Freigaben < 30 s (Durchwink-Indikator); Alter offener Freigaben (> 3 Tage, Kennzahl vorhanden) | Lücke (als Sicherheitsrisiko nicht erfasst) |
| T14 | **Erzeuger prüft sich selbst** über Umwege (gleiche Identität in zwei Rollen, Subagent des Erzeugers als Prüfer) | Forks und Subagenten erben Identität und Kontext | K4/K5, P5 | Unvereinbarkeiten (`09`, 3.2); Prüfer-Identitäten getrennt; Subagenten des Erzeugers dürfen keine Befunde schließen (`qa.finding.dismiss.own_work`) | Befunde, die von einer Erzeuger-Identität geschlossen wurden (Ziel 0) | Lücke |

### 2.1 Vorschlag für `internes Dokument` (neue Zeilen, Beispielwerte)

| ID | Risiko | Eintritt | Wirkung | Gegenmaßnahme | Verantwortlich | Fällig |
|---|---|---|---|---|---|---|
| R13 | Korrelierte Fehler: Erzeuger und Prüfer derselben Modellfamilie übersehen denselben Fehler | hoch | mittel | D wo spezifizierbar; zweite Modellfamilie ab R2 (QE3; *Annahme für den Start*: vorerst nein, Entscheidung 5); Kampagnen messen Erkennungsrate je Konstellation | Prüfzelle / Gruender | mit erster Linie |
| R14 | Freigabe-Müdigkeit: L2-Fälle werden durchgewunken | mittel | hoch | Leitstand und Stabs-Agent im Rahmen für Interne; Vorabzustimmung für Fallgruppen; Durchwink-Indikator; Sparring | Gruender | Monat 2 |
| R15 | Injektion erreicht die Außenwelt (Canary versagt oder Seitenkanal) | niedrig | hoch | kein Sende-/Veröffentlichungsrecht für Agenten; Entscheidungs-ID im Werkzeug; Canary-Schlüssel nur bei K6 | Technik | mit Fehlerinjektion |
| R16 | Verdeckte Anker sickern durch; Erzeuger optimiert auf die Prüfung | mittel | mittel | Anker in eigenem Speicher; Befunde nennen nur IDs; Differenz sichtbar/verdeckt messen; Anker erneuern | Prüfzelle | mit Prüfzelle |
| R17 | SPOT driftet von der Wirklichkeit ab | hoch | mittel | Policies aus dem Modell erzeugen; Linter Ist ≠ Soll je Takt; Doku aus SPOT | Architekt | Phase 1 |
| R18 | Modell-/Harnesswechsel ändert Verhalten unbemerkt | mittel | mittel | Pins je Rolle; Canary-Kampagne vor Wechsel | Technik | laufend |
| R19 | Scout trägt manipulierte oder Hype-Impulse ein; Richtungswechsel folgen | mittel | mittel | Quellenprüfung D; Richtungsänderung nur im Unternehmenstakt; Hype-Indikator | Einheiten-Tandems | mit Scout |
| R20 | Bericht eines Agenten behauptet nicht ausgeführte Taten | mittel | mittel | verweigerte Aufrufe gegen Zusammenfassung; fertig ist nur, was ein Werkzeug nachgewiesen hat | Launcher (P10) | Phase 0 |
| R21 | Das Regelwerk wächst über das hinaus, was ein Mensch überblicken kann | hoch | hoch | Regelpflege als Punkt der Architektur-Sitzung; Zahl der Regeln und Regeln ohne Treffer messen | Architekt | Phase 0 |
| R22 | Einheiten werden zu leeren Hüllen, weil nichts sie von selbst auflöst | mittel | mittel | Leitplanken E1–E6; Mehrwert-Hypothese beim Start | Architekt | mit der ersten Einheit |
| R23 | Prüfer lernen die Injektionen statt der Qualität | mittel | mittel | Injektionsmuster erneuern; getrennte Speicher; Erkennung in Kampagnen gegen Inline vergleichen | Fehlerinjektion | mit der Kampagne |
| R24 | Regelbrecher oder „unsinnige Regel“ wird zum Einfallstor: Text von außen oder ein gekaperter Agent erklärt eine Regel für sinnlos | mittel | hoch | Liste unbrechbarer Regeln (**Richtung Gruender**, N9, N16; `../model/policies/unumstoesslich.yaml`); Zählung nur aus der eigenen Begründung; technische Grenzen gelten weiter; Regelbruch im Betrieb nur bei deutlich besserem Ergebnis, nie bei Unumstößlichem (**Richtung Gruender**, N12) | Architekt | vor dem ersten Einsatz |
| R25 | Selbst gebaute Strukturen wuchern, die Helfer werden zum Engpass (Buch S. 399) | hoch | mittel | Budget je Einheit mit wöchentlicher Messung; einfachstes Mittel zuerst; Auflösungsvorschläge; Strukturen im Rahmen des Budgets ohne Einzelfreigabe (**Richtung Gruender**, N8, N17) | Stabs-Agent, Einheit Q | mit der ersten Struktur |
| R26 | Eine Störung des Chaos-Teams erreicht die Außenwelt oder Nachweise | niedrig | hoch | im laufenden System, Testumgebung nur als separater Neuaufbau (**Richtung Gruender**, N13); Außenwirkung, Geld, Kundendaten und Nachweise tabu (*Abgeleitet* aus N9); Kill-Switch | Einheit Q | mit dem Chaos-Team |
| R27 | Prüfung im Team (K5A, K6): Der PO prüft seine eigenen Ziele auf demselben Modell und übersieht dasselbe | mittel | mittel | Prüfzelle bleibt je Auftrag (**Richtung Gruender**, N11); andere Methode oder anderes Modell ab einer Risikoklasse; Fehlerinjektion misst es | Einheiten-Tandem | mit dem ersten Team |

---

## 3. Experiment: Perspektiven-Diversität

**Hypothese H1:** Ein Prüfgremium aus drei Prüfern mit **verschiedenen Perspektivenprofilen** (`09`, 12.3: Denkstile *analysis*, *relation*, *idea*;
davon ein *novice*) erkennt eingeschleuste Fehler der Klassen F4 und F6 häufiger als ein Gremium aus drei Prüfern mit **gleichem Standardprofil**,
bei gleichem Modell und gleicher Methode.
**H2 (Kontrolle):** Der Gewinn durch Perspektiven ist kleiner als der Gewinn durch eine **zweite Modellfamilie** (gerechnet: +4–10 gegenüber +6–15
Punkte bei Einzel-d 0,70–0,80, Abschnitt 2, T2).
**H0:** kein Unterschied; dann bleibt das Profil Sprache und Besetzungsregel, keine Pflicht und kein Messversprechen.

**Design** (*Vorschlag*):
1. Prüfsätze: je Fehlerklasse F1–F8 ein Satz aus Kampagnen-Artefakten der Prüfzelle (`09`, 8: Offline-Kampagne, 150 Artefakte je Klasse, davon
   die Hälfte mit eingeschleustem Fehler, die Hälfte sauber – so werden Erkennungsrate **und** Fehlalarmquote messbar).
2. Drei Arme, jeweils ein Gremium aus drei Prüfern, Mehrheitsentscheid, Befundschema aus `09`, 6.1:
   - **A** Standard: drei Prüfer, gleiches Modell, gleicher Prompt, gleicher Kontext.
   - **B** Perspektiven: drei Prüfer, gleiches Modell, Profile *analysis* / *relation* / *idea*, einer davon *novice* (nur Kriterien und Artefakt, kein
     Entscheidungslog).
   - **C** Modellfamilie: drei Prüfer, Standardprofil, aber zwei Modellfamilien (Kontrolle für H2).
3. Messgrößen je Klasse: Erkennungsrate d, Fehlalarmquote (saubere Artefakte mit Einwand), Meinungsanteil (Befunde ohne Evidenz, Q8), Kosten.
4. Reihenfolge der Artefakte zufällig; Prüfer sehen nie Urteile der anderen Arme; Kriterien und Anker identisch.

**Stichprobe** (Zweistichproben-Anteilstest, Annahmen: d_A = 0,80, erwarteter Unterschied 10 Punkte, α = 0,05 einseitig, Teststärke 0,80):
n ≈ [1,645·√(2·0,85·0,15) + 0,84·√(0,80·0,20 + 0,90·0,10)]² / 0,10² ≈ (0,831 + 0,420)² / 0,01 ≈ **157 Artefakte je Klasse und Arm**
(zweiseitig ≈ 200). Für F4 und F6 (die beiden Klassen, in denen Perspektiven etwas bewirken könnten): 2 Klassen × 160 × 3 Arme ≈ **960 Artefakte**,
je 3 Prüfer ≈ 2.900 Prüfungen. Kosten (Annahme 12k Eingabe + 1k Ausgabe je Prüfung, Sonnet-Klasse 3/15 USD je 1M Token ≈ 0,05 USD je Prüfung):
≈ **150 USD**; mit Arm C auf Opus-Klasse ≈ 250 USD. Nur Erkennungsrate je Klasse nachzuweisen (d ≥ 0,95, null Fehlschläge) braucht 59 Artefakte je
Klasse; der Vergleich zweier Gremien braucht rund das Dreifache.

**Abbruchkriterium:** Nach 60 Artefakten je Klasse Zwischenauswertung; liegt Arm B in beiden Klassen mehr als 5 Punkte **unter** Arm A, wird
abgebrochen (Perspektiven kosten dann mehr Fehlalarme als sie Treffer bringen). Liegt B über A, aber C über B, gilt H2: Modellfamilie zuerst.

**Folgen:**
- H1 bestätigt: Perspektivenprofil wird Pflichtfeld für Prüfer (QE11), Besetzungsregel in `09`, 12.4 bleibt; Erkennungsrate je Perspektive wird
  Kennzahl (`09`, 12.7).
- H0: Das Profil bleibt gemeinsame Sprache und Besetzungsregel für Gremien (billig, kein Schaden), aber kein Qualitätsversprechen; der Satz
  „für Agenten zählt nur, ob ein Profil messbar mehr findet“ (`09`, 12.3) ist dann beantwortet.
- Wiederholung bei jedem Modellwechsel, weil Perspektiven modellabhängig wirken können.

*Gegenposition:* Das Experiment misst Perspektiven nur in der Prüfer-Rolle. Für Erzeuger-Rollen (ausgewogenere Ergebnisse, Impulse) wäre eine andere
Messung nötig (Nacharbeitsquote je Erzeugerprofil über Monate); das ist teurer und später.

---

## 4. Synthetische Verteilungen für die Simulation (Weg a)

**Zweck:** Beim Kopieren eines bestehenden Unternehmens (`08`, Abschnitt 1) sollen menschliche Verhaltensmuster realistisch mitlaufen, sonst
unterschätzt der Simulator die `ask`-Last und die Eskalationen. **Grenze:** nur Archetypen (`04`), nie Profile realer Personen; Parameter sind
Annahmen oder Aggregate über mindestens fünf Personen aus freigegebenen Daten; nichts davon verlässt den Simulator (`08`, 2; Kern, Punkt 12.7;
`people.emotion.infer` und `people.metrics.individual` sind L0).

### 4.1 Parameter je Rollen-Archetyp (*Vorschlag*, Beispielwerte)

| Parameter | Bedeutung | Verteilung (Beispiel) |
|---|---|---|
| `latency` | Antwortzeit auf einen `ask`-Fall | lognormal, Median und 90 %-Wert je Archetyp |
| `escalation_propensity` | Anteil Fälle, die statt Antwort eskaliert werden | 0–1 |
| `unclassified_share` | Anteil Fälle, die keinem Code zugeordnet werden (Katalogdeckung × Rollenvielfalt) | 0–1 |
| `rule_adherence` | Anteil Fälle, in denen die vereinbarte Regel ohne Nachfrage befolgt wird (S. 299: „Gründe, sich nicht daran zu halten“) | 0–1 |
| `initiative` | Anteil ausgehender Fälle (Holschuld, S. 438; Initiative selten und konzentriert) | 0–1 |
| `network_degree` | Zahl informeller Beziehungen jenseits Linie und Funktion (Kontakte, Konferenzen) | Poisson |
| `informal_weight` | Gewicht, mit dem ein Vorschlag dieses Archetyps von anderen übernommen wird (informelle Hierarchie) | 0–2 |
| `resistance` | Anteil abgelehnter Code-Vorschläge und Hochstufungen (Regel 3 im Kern: beide Seiten müssen zustimmen) | 0–1 |
| `training_wait` | Anteil neuer Aufgaben, die erst nach expliziter Anleitung übernommen werden („warten auf Schulungen“, Richtung Gruender) | 0–1 |

| Archetyp | latency Median / p90 | escalation | unclassified | rule_adherence | initiative | network | informal_weight | resistance | training_wait |
|---|---|---|---|---|---|---|---|---|---|
| direkt geführte Führungskraft | 1 d / 5 d | 0,15 | 0,10 | 0,75 | 0,30 | 6 | 1,2 | 0,20 | 0,10 |
| Peer-Führungskraft | 2 d / 8 d | 0,10 | 0,15 | 0,70 | 0,25 | 8 | 1,0 | 0,30 | 0,10 |
| Querschnitt Finanzen | 0,5 d / 2 d (Fristen) | 0,05 | 0,05 | 0,95 | 0,10 | 3 | 0,8 | 0,10 | 0,05 |
| Projekt-/Programmleitung | 1 d / 4 d | 0,25 | 0,20 | 0,65 | 0,40 | 10 | 1,1 | 0,25 | 0,10 |
| Mitarbeitende, ausführend („macht den Stiefel“) | 1 d / 6 d | 0,05 | 0,10 | 0,90 | 0,05 | 2 | 0,5 | 0,15 | 0,50 |
| Mitarbeitende, umtriebig | 0,5 d / 2 d | 0,10 | 0,25 | 0,60 | 0,50 | 12 | 1,5 | 0,35 | 0,05 |
| externer Partner | 3 d / 10 d | 0,20 | 0,30 | 0,50 | 0,20 | 4 | 0,7 | 0,40 | – |
| Workflow-System | 0 / 0 | 0 | 0 | 1,0 | 1,0 | 0 | 0 | 0 | – |

Lesart: „umtriebig“ erzeugt Impulse und Netzwerk, aber auch mehr `unclassified` und weniger Regeltreue; „ausführend“ ist regeltreu, wartet aber
auf Anleitung. Beides ist in der Simulation nützlich, keines ist „besser“. Im Betrieb (Weg b) werden nur die Stärken als Perspektiven nachgebildet
(`09`, 12.2).

### 4.2 Teamzustand: Phasen bis zur Selbstorganisation (S. 295–303)

Das Buch beschreibt fünf Phasen mit erkennbaren Indikatoren. *Vorschlag:* Zustandsautomat je Team mit Übergängen je Unternehmenstakt; die Phase
moduliert die Archetyp-Parameter multiplikativ. Die Übergangswerte stammen aus dem früheren monatlichen Takt (*Abgeleitet*).

| Phase (Buch) | Indikatoren (S. 297–301) | Output-Faktor | Eskalation × | Retro-Teilnahme | Backlog-Wachstum | `rule_adherence` × | Übergang (je Takt, Beispiel) |
|---|---|---|---|---|---|---|---|
| 1 Erstes Ausprobieren | motiviert, freie Interpretation, PO/AM entscheiden fast alles, ungleiche Beteiligung | 0,8 | 1,0 | 0,4 | +5 % | 0,9 | → 2: 0,5 |
| 2 Erproben im Alltag | Überlastung, Sprintziele verfehlt, Backlog-Leichen, kann selten „Nein“ sagen, Regeln mit Ausnahmen | 0,9 | 1,5 | 0,5 | +15 % | 0,7 | → 3: 0,6; → 4 (mit Begleitung): 0,1 |
| 3 Ablehnung | Krise, Rückfall in alte Muster, Konflikte, Austritte, Auftraggeber verlieren Vertrauen, Eskalationen häufen sich | 0,7 | 2,5 | 0,3 (emotional) | +25 % | 0,5 | → 4 (mit externer Reflexion): 0,4; → 1 (Neustart nach Austritten): 0,2; bleibt: 0,4 |
| 4 Festigung | Arbeitsmodus passt, Team zusammengewachsen | 1,0 | 0,8 | 0,8 | 0 % | 1,0 | → 5: 0,3 |
| 5 Selbstorganisation | Team setzt eigene Leitplanken, optimiert mit Nachbarn (`02`, 3.5) | 1,1 | 0,5 | 0,9 | −5 % | 1,1 | bleibt; Komfortzone → 2: 0,05 |

Hinweise, die der Simulator abbilden sollte: Mit der Ablehnungsphase ist zu rechnen; Begleitung von außen hilft dem Team, darin nicht stecken zu
bleiben (`02`, 3.5); Teams in Phase 3 „versinken in ungeplanten Aufgaben“ (S. 300) – im Simulator steigt dort der Anteil
Ad-hoc-Fälle. Die Übergangswahrscheinlichkeit 3 → 4 hängt an der Begleitung (Coaching, Einheit): ohne Begleitung halbieren (*Annahme*).

### 4.3 Informelle Netzwerke und Hierarchien

- Beziehungsgraph aus `04` (Archetyp-Gewichte) plus `network_degree` zusätzliche Kanten je Person, zufällig gewichtet nach `informal_weight` des
  Gegenübers.
- Ein Vorschlag (Code, Hochstufung, Richtung) breitet sich über Kanten aus; die Übernahmewahrscheinlichkeit ist `informal_weight` des Senders × (1 −
  `resistance`) des Empfängers. So entsteht informelle Hierarchie, ohne dass der Simulator jemanden „als Anführer“ markiert.
- **Messgrößen im Simulator:** `ask`-Last je Rolle, Wochen bis zur Hochstufung je Code, Anteil `unclassified`, Eskalationen je Phase (`08`, 2). Ziel ist,
  zu sehen, wo Agenten entlasten (Latenz, Erinnerungsschleifen, Holschuld) und wo nicht (Phase 3, Widerstand).

### 4.4 Was der Simulator nie tut

Keine Zuordnung von Parametern zu realen Personen; keine Ableitung von Phase oder Parametern aus Postfach, Stimme oder Tonfall; keine Ausgabe
personenbezogener Raten in den Betrieb; keine Verwendung der Simulationsergebnisse für Aufgabenzuteilung oder Bewertung (AI Act Anhang III Nr. 4, Kern,
Punkt 12.7).

---

## 5. Kritische Prüfung

**Wo die Matrix Annahmen stapelt:**
1. Die Zuordnung „blockierend“ setzt voraus, dass die Prüfung in der CI oder im Launcher wirklich läuft; gebaut sind Team A1 und Launcher noch nicht, sie kommen mit dem
   Grundstock (*Abgeleitet*, `../bootstrap/README.md`; die Minimalversion in `10`, 7.2 ist ausgesetzt). Die Matrix ist ein Zielbild je Linie, kein Ist.
2. Die D-Anteile hängen von der Schnittfeinheit ab (1.9). Belastbar ist nur die Kennzahl über Abnahmekriterien.
3. Die p- und S-Werte des Entscheidungsmodells sind frei gewählt. Die Rangfolge der Empfehlungen (D immer, P fast immer, zweite Familie ab R2,
   Mensch bei Irreversibilität) ist gegenüber den Werten robust, die konkreten Schwellen (≈ 1 EUR, ≈ 5 EUR) nicht.
4. Verdeckte Anker gibt es erst, wenn die Prüfzelle Kampagnen-Sätze aufgebaut hat; davor ist jede P-Prüfung mit „Anker ja“ nur eine normale Prüfung.
5. A2 setzt voraus, dass die offiziellen A2A-SDKs stabil genug sind, um Interop gegen sie zu messen; die Version im Repo ist vor Spec-Arbeit zu
   prüfen (Sekundärquellen widersprechen sich).

**Wo das Bedrohungsmodell über Monat 1–6 hinausgeht:** T4 (eigener Anker-Speicher), T5 (Canary-Schlüssel), T9 (Claim-Nummer), T12 (Canary-Kampagne)
setzen Plattformen P7, P8, P10 voraus. Der Aufwand muss zur Größe passen: Eine kleine Organisation braucht sie nicht vor der ersten Produktionslinie. *Abgeleitet:* Das galt für die Minimalversion, die Gruender ausgesetzt hat; im Grundstock stehen P7, P8 und P10 dünn von Anfang an (*Vorschlag*, `../bootstrap/README.md`).

**Fünf Maßnahmen, die ab Tag 1 reichen** (*Vorschlag*, alle ohne neue Plattform):
1. **Linter in der CI:** Verweise existieren, Schemas valide, jeder Agent hat ein freigegebenes Mandat, Unvereinbarkeiten (T10, T14, F1, F2, F7).
2. **Eigene Identität je Agent, kein Sende-, Veröffentlichungs- oder Löschrecht (Ausnahme: eigener Story-Ordner, siehe Richtlinie Nr. 2), Branch-Schutz, Secret-Scan** – steht in der Sicherheitsrichtlinie,
   muss nur gelten (T6, T7).
3. **Kein Kundenfreitext in Agenten:** Anfragen kommen als Ticket mit Formular oder werden zuerst klassifiziert; Agenten sehen die Klasse und
   Felder (T1, A3.1).
4. **Entscheidungs-ID im Werkzeug:** Jede Außenwirkung braucht eine ID aus `../decisions/`, das Werkzeug prüft sie (`../playbooks/freigabeprozess.md`,
   Schritt 5) (T6, T13).
5. **Offline-Kampagne vor jeder Autonomie-Erhöhung** statt Inline-Injektion: 150 Artefakte je Fehlerklasse, ≈ 50 USD, beweist Erkennungsraten;
   Inline-Injektion erst mit Launcher und Canary (T2, T3; Rechnung der Hauptsession: Inline mit 2 % braucht 218 Wochen je Klasse für d ≥ 0,90).

**Offene Entscheidungen:**

| # | Frage | Empfehlung |
|---|---|---|
| TE1 | Fehlerklassen F1–F8 als Standard für Prüfsätze, Kampagnen und Kennzahlen? | ja |
| TE2 | (Teamschnitt überholt, siehe Lesehinweis) Prüfpunktmatrix 1.1–1.8 als Zielbild je Linie in den SPOT (`model/`) übernehmen, Ist-Stand je Linie daraus abgeleitet? | ja, mit Feld „aktiv seit“ je Prüfpunkt |
| TE3 | Support (A3/B3): Vorabzustimmung für Baustein-Antworten als erste L2-Entscheidung nach bestandener Arbeitsbereitschaft? | ja; Gruender prüft Stichprobe 10 % |
| TE4 | Bedrohungen T1–T14 in `internes Dokument` (R13–R27) und T1, T2, T4, T10, T11, T13 als Ergänzung der Sicherheitsrichtlinie? | ja |
| TE5 | Experiment Perspektiven (Abschnitt 3) mit drei Armen vor QE11, Budget ≈ 250 USD? | ja, nach der ersten Kampagne der Prüfzelle |
| TE6 | Synthetische Verteilungen (Abschnitt 4) in `08`, Abschnitt 2 aufnehmen; Phasenautomat je Team als Simulator-Modul? | ja, als Beispielwerte; Kalibrierung erst mit aggregierten, freigegebenen Daten |
| TE7 | Die fünf Tag-1-Maßnahmen als Minimalversion der Qualitätsarchitektur in `10`, 7 (Phase 0) aufnehmen? (Gruender hat die Minimalversion in `10`, 7.2 ausgesetzt; die fünf Maßnahmen bleiben *Vorschlag* für den Grundstock) | ja |
