# Unternehmensmodell – Grundstruktur für ein simulierbares, skalierbares Unternehmen

> Allgemeines Beispiel mit frei gewählten Werten. Größenordnungen sind Hypothesen, Zahlen frei gewählte Beispiele oder
> Annahmen. Einzige benannte Quellenart ist das veröffentlichte Buch des Gründers (`02`).

Stand: 2026-10-26, Dokumentliste und Lesehinweise ergänzt 2026-11-01 · Status: Entwurf v0.1 zur Freigabe; `09`, `10` und `12` sind Entwürfe auf dem Konzept-Branch und nicht freigegeben (QE1)

**Richtung Gruender (2026-11-01):** Das Buch des Gründers ist die Grundlage für den gesamten Ablauf und Aufbau der Organisation.

## Vision

Ein Unternehmen lässt sich mit seinen Prozessen, Aufgabenbeschreibungen, seiner Aufbau- und seiner Ablauforganisation **virtuell kopieren und
simulieren**. Ein Startup kann außerdem **von Tag 1 an mit einem skalierbaren Unternehmensmodell** starten. Der Gründer hat dann tausende virtuelle
Mitarbeitende, und Menschen übernehmen schrittweise die Verantwortung für Teilbereiche. Jeder Mensch führt dabei ein Agenten-Team, statt selbst
Sachbearbeitung zu leisten.

Das Modell nutzt dieselben Bausteine wie das Produkt (`grundmuster.md` im Technik-Repo `coaseAI`, Konzepte):
- Prinzipal und Mandat
- Fähigkeiten
- Beziehungen mit `reason_code`s
- Eskalation, Nachweis und Lernschleife

Unter welchen Bedingungen die Vision trägt, rechnet `08`, Abschnitt 4 vor.

## Invarianten (gelten in allen Dokumenten)

**Richtung Gruender (2026-11-01):** Mit N1, N6, N14 und N16 hat Gruender die Invarianten 1, 5, 8 und 9 geschärft (`../decisions/system/`). Sie gehören zu den unumstößlichen Regeln.

1. **Kein Agent trägt ein A.** Das A liegt immer bei einem Menschen. **Richtung Gruender (N4, N14):** Gruender und das Sparring tragen je ein eigenes A und sind erstmal gleichberechtigt, bei Uneinigkeit entscheidet Gruender in letzter Instanz. Prinzipal ist beim persönlichen Agenten die Person; bei Rollen- und
   Unternehmensagenten der Rechtsträger mit einem benannten Menschen als Verantwortlichem auf der Agent Card (Kern, Punkt 12.10, Richtung Gruender). Wo dieses Modell vom **verantwortlichen Menschen** spricht, ist beim persönlichen
   Agenten der Prinzipal gemeint, sonst der Verantwortliche auf der Agent Card (*abgeleitet*).
2. **Restriktiv gewinnt.** Jede Seite darf jederzeit einseitig restriktiver werden, großzügiger nur gemeinsam.
3. **Schweigen ist keine Zustimmung.** Fristablauf erzeugt nie eine Freigabe.
4. **Unbekanntes geht an den Menschen** (`unclassified`).
5. **Zwei Fälle (Richtung Gruender, N1).** Arbeiten Agenten für Menschen im Hintergrund, gilt: **Agent verhandelt, Stab liest.** Der Agent sieht keine Inhalte, nur Code, Verweis, Zähler und Status (Kern, Regel 2); Anfrage-Metadaten nur, wenn E2 angenommen wird (`05`, Abschnitt 2). Der Stab liest und spricht nie mit der Gegenseite. In organisation ohne Menschen sind es immer zwei Schritte: Code über die A2A-Extension, dann Freitext nach A2A-Standard. *Abgeleitet:* Text von außen bleibt Daten.
6. **Agent und verantwortlicher Mensch sind ein Augenpaar.** Zwei Agenten desselben Menschen ergeben kein zweites Augenpaar. Agenten ersetzen
   kein Vier-Augen-Prinzip.
7. **Kennzahlen über Personen sieht nur die Person.**
8. **Jeder neue Code ohne Eltern startet mit `ask`** (Vererbung: Kern, Abschnitt 6, Richtung Gruender), Ausnahme nur über Addon A1 im Kern (Vorab-Freigabe). Die **Autonomiestufe ist die Decke** des Codes: L3–L4 darf `auto` werden, L1–L2 bleibt `ask`, L0 und „nie“ sind reserviert (`05`, Abschnitt 1).
9. **Für coaseAI gelten die Autonomiestufen L0–L4 aus `../README.md` (Richtung Gruender, N6).** Alles, was Geld bewegt oder nach außen geht, ist L1 oder L2: kein Cashout, kein Kundenkontakt und keine Veröffentlichung auf einer Webseite ohne Freigabe (N9).

## Lesehinweis: Stufen in diesen Dokumenten (2026-11-01)

**Richtung Gruender (N6):** L0–L4 ersetzt die Mandatsstufen 1–3. Die Dokumente sind umgestellt. Wo in Zitaten, Herkunftsangaben oder alten Einträgen noch Stufe 1, 2 oder 3 steht, gilt:

| Steht dort | Bedeutet |
|---|---|
| Stufe 1, Mandatsstufe 1 | L3–L4, je nach Risikoklasse und Reife |
| Stufe 2, Stufe-2-Fall | L2, wo der Agent nach Freigabe ausführt; L1, wo der Mensch selbst handelt, etwa bei Zahlungen |
| Stufe 3, Stufe-3-Tabelle, reservierte Namen | L0, wo ein Mensch handelt; „nie“, wo niemand handelt |

Nicht gemeint sind Interventionsstufen, Konsequenzstufen, Reifestufen, Governance-Stufen und Wertstufen, die bleiben.

**Richtung Gruender (2026-11-04, ändert N20):** Ziele haben keinen Zeitraum mehr; eine unternehmensweite Planung schneidet sie in zwei bis vier Etappen, je Team und Etappe höchstens vier Sprints, mit Zeitschätzung je Sprint (`internes Dokument`). Früher: **Richtung Gruender (N20):** Die Unternehmensziele gelten zwölf Monate und werden in zwei oder vier Etappen unterteilt, eine Iteration im Unternehmenstakt läuft drei oder sechs Monate (`internes Dokument`). Das entspricht dem Unternehmenstakt des Buchs.

## Übersetzungskette: vom Use Case zum Mandat

| Schritt | Frage | Wo | Beispiel UC-01 (Mittelfreigabe) |
|---|---|---|---|
| Use Case | Welche wiederkehrende Zusammenarbeit? | `06`, `04` | Einheitenleitung beantragt Mittel bei der Bereichsleitung |
| Code | Worüber verhandeln die Agenten? | `05` | `decision.request.budget.tier1` / `.tier2` / `.tier3` |
| Stufe und Decke | Darf das je autonom laufen? | `03`, 3.1; `05`, Abschnitt 1 | tier1 L3–L4 (nach der Geld-Regel), tier2 Decke, tier3 Folgefall |
| Fähigkeit | Was muss der Stab dafür können? | `07`, Abschnitt 3 | `cap.tier.detect_splitting`, `cap.finance.budget.status`, `cap.brief.prepare` |
| Blueprint | Welche Rolle führt es aus? | `07`, Abschnitt 4 | B1 Bereichsleitung, B4 Assistenz (Quittung) |
| Mandat | Wie lautet das Mandat nach Vorlage? | `07`, Abschnitt 6; `../mandates/README.md` | „Mandat: Freigabe-Agent Bereichsleitung (B1)“ |
| Struktur und Ablauf | Wo sitzt die Rolle, in welchem Takt? | `01`, `02` | Linienführung E2–E3; Zahlenrunde monatlich |
| Simulation | Was kostet das an menschlicher Zeit? | `08`, Abschnitt 2 | Mini-Lauf 0 |

## Dokumente

| Datei | Inhalt |
|---|---|
| `01-grundstruktur.md` | Aufbau: Ränge, Aufgabenarten (LTG, GOV, BP, QS, OPS, STAB, PRG), Fachgebiete, Mandate aus Aufgabenbeschreibungen, was Arbeitsteilung mit Agenten kostet, **was wann gebraucht wird**, Modellregeln, Referenzstruktur |
| `02-ablauforganisation.md` | Organisationssystem aus dem Buch des Gründers und seine Übersetzung; Assistenzen der Unterstützungsstruktur; Designentscheidungen D1–D11 mit Stand und Empfehlung |
| `03-governance-bausteine.md` | Regelwerkspyramide, Lebenszyklus, Freigabeformen → Autonomiestufen, **maßgebliche Tabelle der reservierten Namen (L0 und „nie“)**, Funktionstrennung, Mindest-Governance nach Größe |
| `05-code-katalog.md` | Startkatalog der `reason_code`s, Konventionen (Decke, Wertstufen, Geld-Regel), Schema-Erweiterungsvorschläge, Namensraum, Hoch- und Rückstufung |
| `09-qualitaetsarchitektur.md` | Entwurf: Mix aus deterministischen und probabilistischen Prüfpunkten, Kette K1–K7, Abnahmen, Fehlerinjektion, Einheiten, Perspektiven, Sparring |
| `10-plattformen-und-unternehmensarchitektur.md` | Entwurf: Prinzipien, Plattformen, Single Point of Truth, Architekt, Pfad nach AWS, Minimalversion |
| `12-pruefpunkte-und-bedrohungsmodell.md` | Entwurf: Prüfpunktmatrix, Fehlerklassen, Bedrohungen, Experiment |
| `internes Dokument` | das Ganze ohne Technikbegriffe |
| `internes Dokument` | offene Entscheidungen für Gruender, ergänzt am 2026-11-01 |
| `internes Dokument` | Coverage: Gruenders Kommentare und Dialog, wo sie eingeflossen sind, was noch offen ist |

## Lesereihenfolge (≈ 60 Minuten)

1. Diese Seite: Invarianten und Übersetzungskette (5 Min.)
2. `internes Dokument`: Übersicht, dann UC-01, UC-04, UC-11 und UC-13 (15 Min.)
3. `internes Dokument`: Abschnitt 6, Beispielmandat (5 Min.)
4. `internes Dokument`: Abschnitte 2.1, 4 und 7 (15 Min.)
5. `02-ablauforganisation.md`: Abschnitte 1, 4 und 6 (10 Min.)
6. `01-grundstruktur.md`: Abschnitte 3.3, 4.1 und 5 (10 Min.)

## Bezug zu offenen Punkten im Arbeitsbeziehungs-Kern

| Offener Punkt im Kern | Vorschlag hier |
|---|---|
| 1 · Hoch- und Rückstufung | Richtung im Kern festgelegt (Addon A4, Confidence Bands, Herabstufung per `ask`). `05`, Abschnitt 7: Kennzahlen, die der Regel-Agent vorschlagen kann; Freischaltung über Abnahmen; gebündelt für Klone (E8) |
| 2 · Namensraum | im Kern entschieden (Abschnitt 4.6); `05`, Abschnitt 3 setzt es um, inkl. `individual` und reservierter Wurzeln |
| 4 · Firmen-Grundstock je Rolle | `07`: zehn Blueprints und ein Beispielmandat |
| 6 · Führungsbeziehung, Asymmetrie | im Kern teilweise entschieden: `delegate.*`, Decke nur in der Linie, weitere Grenzen als Vorschlag, keine einseitig verlangten Codes (Regel 3); `05`, Abschnitt 4.1; `02`, D3 |

## Grenzen

- Das Modell ist ein Entwurf: Muster, Hypothesen und Annahmen, keine validierten Benchmarks.
- Andere Rollen brauchen eigene Profile.
- Die rechtliche Einordnung (Mitbestimmung, AI Act, Beschäftigtendatenschutz) ist wie im Kern, Punkt 12.7, offen und mit dem Anwalt zu prüfen.
