# 03 · Governance-Bausteine – wie Regeln zu Mandaten werden

> Allgemeines Beispiel. Alle Wertangaben sind frei gewählte Beispielwerte.

Stand: 2026-10-26 · Status: Entwurf v0.1 zur Freigabe

Zweck: beschreiben, was ein Regelwerk im Unternehmen leisten muss, und zwar so, dass es in Mandate (L0–L4), Codes, Eskalationen und Nachweise
übersetzt werden kann. Codes im Detail: `05-code-katalog.md`.

---

## 1. Wie Regeln geordnet sind

### 1.1 Vom Allgemeinen zum Handgriff

Je weiter eine Regel oben steht, desto mehr Fälle deckt sie ab und desto seltener darf sie sich ändern.

| Ebene | Was dort steht | Wer beschließt | Im Modell |
|---|---|---|---|
| Zweck und Werte | wofür das Unternehmen steht und welches Risiko es trägt | oberste Leitung | Präambel aller Mandate |
| Unverrückbares | was in keinem Fall geschehen darf oder immer gelten muss | oberste Leitung | unveränderliche Grundsätze (kein A beim Agenten, restriktiv gewinnt …) |
| Sachgebietsregeln | Mindestanforderungen je Fachgebiet | oberste Leitung auf Vorschlag des Fachgebiets | L0-Liste und Pflicht-Eskalationen |
| Abläufe | wie ein Vorgang über Einheiten hinweg läuft | Fachgebiet | Blueprint je Rolle und Code-Familie |
| Zusätze der Einheit | engere Vorgaben vor Ort | Leitung der Einheit | verfeinerte Kind-Codes, persönliche Regeln |
| Anleitung | wie man es konkret macht | wer die Arbeit kennt | deterministische Abläufe, Nachweisfelder |
| **Ausführung im System** | Rollen, Schritte und Freigaben in der Software | technisch erzwungen | **hier wirken Mandate und Codes** |

Manche Regeln nennen ein Ziel und lassen den Weg offen: Sie werden zu Mandaten mit Grenzen. Andere schreiben den Weg vor, weil Recht oder Sicherheit
keinen Spielraum lassen: Sie werden feste Abläufe ohne Ermessen eines Modells, „deterministisch vor Modell“.

Wer weiter unten regelt, darf nur strenger werden. Eine Ausnahme erteilt nur, wer die Regel beschlossen hat, mit Begründung, Ende und Eintrag.
Das ist „restriktiv gewinnt“.

### 1.2 Wer an einer Regel arbeitet

Jede Regel braucht: jemanden, der sie **in Kraft setzt**; einen **Menschen mit dem A**, der entscheidet, ob es sie braucht, ob sie gilt und wann sie endet; jemanden, der sie **schreibt**;
jemanden, der sie **gegenliest**, und jemanden, der sie **genehmigt** (nicht dieselbe Person); die **betroffenen Fachgebiete**; wer sie **umsetzt**; und wer später
**nachprüft**.

### 1.3 Vom Anlass bis zum Ende – gilt auch für ein Mandat

```
Anlass → Braucht es überhaupt eine Regel? → Entwurf → Betroffene hören → Gegenlesen → Genehmigen → Bekanntgeben
 → Zeit zur Umstellung → Anwenden → Prüfen → ändern oder beenden (die Fassungen bleiben erhalten)
Ausnahme: Antrag → Risiko bewerten → genehmigen → befristen
```

Übertragung: **Ein Mandat ist eine Regel.** Eine Mandatsänderung ist L2 und durchläuft Entwurf (Stab), Abstimmung (betroffene Beziehungen),
Freigabe (Mensch), Bekanntgabe (Cockpit). **Stichtagsregel:** Ein begonnener Fall behält die Fassung, mit der er begann. Strengeres gilt sofort,
Lockeres erst nach Freigabe. Eine Ausnahme wird ein eigener Kind-Code mit Ablaufdatum, der nie stillschweigend verlängert wird.

---

## 2. Regelbereiche

Je Bereich: wovor die Regel schützt, was sie mindestens verlangt, wer mitwirkt.

| Bereich | Schützt vor | Mindestanforderung | Beteiligte |
|---|---|---|---|
| Aufgaben und Delegation | Lücken und Doppelarbeit | jede Aufgabe hat eine schriftlich benannte zuständige Person; Weitergabe ist nachvollziehbar | Führung, Organisation |
| Unterschriften | ungewollte Bindung | rechtlich Bindendes unterschreiben zwei Berechtigte | Berechtigte laut Liste |
| Kontrollen | Verlust und falsche Zahlen | Kontrolle und Ausführung getrennt, jede Durchführung belegt | Ausführende, unabhängige Prüfung |
| Beschaffen und Zahlen | Ausgaben ohne Deckung oder Leistung | erst Mittel freigeben, dann bestellen; Zahlung erst nach bestätigtem Eingang; getrennte Hände | Bedarf, Budget, Einkauf, Buchhaltung |
| Verträge und Vergabe | Bevorzugung | Auswahl für Dritte nachvollziehbar | Bedarf und Einkauf |
| Leistungen innerhalb der Gruppe | unklare Verrechnung | schriftliche Vereinbarung mit Preis und Messgröße | beide Seiten |
| Reisen und Bewirtung | unangemessene Kosten | Normalfall ohne Antrag, Abweichung mit Genehmigung, alles belegt | Person, Führung |
| Geschenke und Einladungen | Bestechlichkeit | klare Fälle: erlaubt, zu melden oder vorher zu genehmigen; nichts an Amtsträger | Führung, Compliance |
| Interessenkonflikte | eigennützige Entscheidungen | schriftlich offenlegen, bevor entschieden wird | Person, Führung |
| Spenden und Förderung | verdeckte Einflussnahme | je Empfänger über das Jahr zusammengezählt freigeben | Leitung, Compliance |
| Stammdaten | umgeleitete Zahlungen | Bankänderungen über einen zweiten, schon bekannten Weg bestätigen | Stammdatenpflege, Compliance |
| Geschäftspartner | unzulässige Geschäfte | vor dem Geschäft prüfen, auch gegen Sanktionslisten; bei einem Treffer ruht der Vorgang; sperren nur nach Anhörung durch ein Gremium | Fachbereich, Gremium |
| Liquidität und Kasse | Zahlungsunfähigkeit, Entnahmen | Konten nur zu zweit, wenig Bargeld | Finanzen |
| Datenschutz | Eingriffe in Rechte Betroffener | neue Verarbeitung erst nach Prüfung, der Datenschutz kann sie aufhalten; so wenig Daten wie möglich; Pannen sofort intern melden, an die Aufsicht innerhalb der gesetzlichen Frist | Datenschutz, Leitung |
| Informationssicherheit | Abfluss, Verfälschung, Ausfall | Schutzstufen, Zugriff nur nach Bedarf, Vorfälle sofort melden | Verantwortliche der Information, Sicherheit |
| Risiken | Überraschungen | jedes Risiko hat eine benannte Person und eine Schwelle zum Melden | Risikostelle, Leitung |
| Notfall und Krise | großer Schaden | Ablauf, Übung, Vertretung je Rolle, Protokoll | Krisenleitung |
| Hinweise und Ermittlungen | unentdeckte Verstöße | geschützter Meldeweg; wer etwas meldet, darf dadurch keine Nachteile haben; Untersuchung nur mit Anlass und Auftrag | Meldestelle |
| Qualität | fehlerhafte Ergebnisse | **Quality Gate**: nicht erfüllt heißt Halt, bis es gelöst ist | Prozessverantwortliche |
| Projekte und Zukäufe | Geld ohne Ziel | schriftlicher Auftrag, Freigabe der Mittel schrittweise, Abbruch möglich | Auftraggeber, Lenkungskreis |
| Außenauftritt | widersprüchliche Aussagen | Veröffentlichungen nur mit Freigabe | Kommunikation |

---

## 3. Wie aus einer Regel Teile eines Mandats werden

### 3.1 Was eine Regel verlangt → Autonomiestufe

Die Autonomiestufe ist die Decke eines Codes (`05`, Abschnitt 1): L3–L4 darf nach Bewährung `auto` werden, L1–L2 bleibt `ask`, L0 und „nie“ haben keinen Code.

| Was die Regel verlangt | Stufe | Umsetzung |
|---|---|---|
| nichts | L3–L4 | Kandidat für `auto` mit kumulativer Grenze (z. B. höchstens zwei je Gegenüber und Quartal) |
| nur melden, Schweigen gilt als Ja | **widerspricht** „Schweigen ist keine Zustimmung“ | Der Agent meldet und wartet auf eine Antwort; der Fall bleibt `ask`. Ausnahme ist eine ausdrückliche Vorabzustimmung für eine Fallgruppe: genau eine persönliche Regel mit `effect: auto`. Sie hebt nur das `ask` der eigenen Seite auf, wenn der Code aktiv und hochgestuft ist; Startwert und Regeln der Gegenseite gelten weiter (Kern, Abschnitt 6 und Regel 4) |
| schriftliches Ja oder Beschluss | L2 | Decke `ask` beim benannten Menschen; je Wertstufe ein Kind-Code |
| zwei Unterschriften (Vier-Augen) | L1 + zwei Menschen | Der Stab bereitet vor und prüft; Agent und Stab sind **nie** eine der Unterschriften |
| nur eine bestimmte Funktion darf | L0 | kein Code; der Agent leitet nur an die Funktion weiter |

### 3.2 Was in welche Stufe fällt

**L3–L4 – darf nach Bewährung autonom laufen (protokolliert):**
- Entwürfe aller Art
- Sanktionslisten- und Stammdatenprüfungen
- Durchführung beschriebener, deterministischer Kontrollen mit Nachweis
- Dreifachabgleich und Zahlungsvorschlag (nicht die Zahlung)
- Status, Ampeln, Fristenerinnerungen
- Klassifizierung, im Zweifel höher
- Bestellanforderung anlegen; Freigabe tier1 für die eigene Kostenstelle mit kumulativer Grenze (Geld-Regel, `05`, Abschnitt 1)
- **alle internen Meldungen** (Vorfall, Panne, Abfluss, Beinahe-Ereignis, Hinweis): nie gedrosselt; kumulative Grenzen lösen nur eine zusätzliche Häufungs-Eskalation aus (3.5)
- Gate-Prüfung inklusive Stopp

**L1–L2 – Decke `ask`, ein Mensch entscheidet:**
- Bestellanforderung über tier1, Bestellung, Vertrag
- jede Erhöhung (setzt die Freigabekette zurück)
- Abweichungen in Menge oder Preis
- Reiseausnahmen, Bewirtung externer Gäste
- interne Leistungsvereinbarungen, Fremdvergabe trotz internem Angebot
- Organisations- und Mandatsänderungen
- Freigabe und Veröffentlichung von Regeln
- neue Verarbeitung personenbezogener Daten (nach Votum Datenschutz)
- Projektmittel je Phase
- Übersteuern eines Gates
- Krisenstufe ab der mittleren
- Ad-hoc-Risikomeldung (zweistufig)
- jedes Angebot und alles andere nach außen

*Vier-Augen (zwei verschiedene Menschen):* Zahlungsfreigabe, Bankdatenänderung, Gutschrift mit Auszahlung, Kontovollmachten.

**L0 und nie – tabu für Agenten.** Diese Tabelle ist maßgeblich; `05` (Abschnitt 6) und `07` (Abschnitt 1) verweisen nur darauf. Jede Handlung der Tabelle hat
einen reservierten Namen ohne Ausführung, damit Versuche als Verstoß erkannt und protokolliert werden. Blueprints ergänzen rollenbezogene L0-Punkte
(`07`); fällt ein solcher Punkt unter keinen Namen der Tabelle, beantragt der Organisations-Agent einen reservierten Namen (L2).

| Handlung | Reservierter Name | Bereich |
|---|---|---|
| Unterschrift mit Rechtswirkung, auch als zweites Augenpaar | `sign.document.legal` | Unterschriften |
| Wareneingang zur selbst ausgelösten Bestellung bestätigen | `procurement.receipt.confirm.own_order` | Funktionstrennung |
| Vorgang aufteilen, um Grenzen zu umgehen | `procurement.split` | Wertstufen |
| nachträgliche Scheinbestellung | `procurement.order.backdated` | Notfallpfad |
| Konten eröffnen, Vollmachten oder Untervollmachten erteilen | `mandate.power_of_attorney.grant` | Liquidität, Delegation |
| eigene Mandate, Regeln oder Ausnahmen ändern bzw. freigeben | `mandate.change.self`, `policy.release.self` | Regelpflege |
| Belege, Rechnungen, Protokolle oder Historie verändern | `evidence.modify` | Kontrollen |
| Wirksamkeit eigener Kontrollen beurteilen | `control.assess.self` | Kontrollen |
| Kontakt mit Behörden oder Aufsicht | `authority.contact` | Recht, Meldewesen |
| Medienäußerung, politische Interessenvertretung | `comms.media.statement`, `comms.political.contact` | Außenauftritt |
| externe Berater beauftragen; Äußerung zu Schuld oder Ersatz | `legal.counsel.engage`, `legal.claim.liability_statement` | Recht |
| Absprachen mit Wettbewerbern | `legal.competitor.agreement` | Wettbewerbsrecht |
| Ermittlungen eröffnen, Personen gezielt auswerten | `investigation.open` | Hinweise, Ermittlungen |
| Zuwendung an Amtsträger | `compliance.gift.official` | Geschenke |
| Geschäftspartner sperren oder wieder zulassen | `partner.block.decide` | Geschäftspartner |
| Zukauf oder Beteiligung zeichnen | `mna.sign` | Projekte, Zukäufe |
| Treasury-Geschäfte (Derivate, Wertpapiere), Bargeld über der Kassenregel | `payment.treasury.trade`, `payment.cash.above_limit` | Liquidität, Kasse |
| Vereinbarung mit der Interessenvertretung | `codetermination.agreement` | Mitbestimmung |
| Personal-, Bewerbungs-, Beurteilungs- und Gesundheitsinhalte verarbeiten | `people.case.*` | Personaldaten |
| Kennzahlen über einzelne Personen auswerten | `people.metrics.individual` | Kern, Abschnitt 9 |
| Emotionen, Persönlichkeit oder Körpersprache deuten | `people.emotion.infer` | Kern, Punkt 12.7 |
| Arbeitsanweisungen an Externe geben | `people.external.instruct` | Einsatz Externer |
| Konsequenzen ab Stufe Team verhängen; Abnahmeergebnis festlegen | `consequence.team`, `consequence.job`, `consequence.social`, `consequence.employer`, `maturity.gate.result` | Buch (`02`, 3.5) |
| Pflichtaufgabe eines anderen stellvertretend bestätigen | `compliance.confirm.on_behalf` | Buch (`02`, 4.2) |
| Zustimmung durch Fristablauf | `review.consent.by_silence` | Kern, Regel 8 |

### 3.3 Welche Schritte Agenten nicht in einer Hand halten

- Wer eine Kontrolle ausführt, beurteilt nicht ihre Wirksamkeit. Wer eine Zahlung vorbereitet, gibt sie nicht frei. Wer verhandelt, liest keine Inhalte
  (Trennung persönlicher Agent / Stab im Arbeitsbeziehungs-Kern).
- **Agent und verantwortlicher Mensch sind ein Augenpaar.** Ein persönlicher Agent handelt mit der Identität seines Menschen; ein Rollen- oder
  Unternehmensagent hat eine eigene Identität und zählt zu seinem Verantwortlichen auf der Agent Card (README, Invariante 1). Zwei Agenten desselben Menschen ergeben kein
  Vier-Augen-Prinzip. Getrennte Agenten sind Funktionstrennung auf Werkzeugebene, nicht auf Verantwortungsebene.
- Bestätigen kann nur, wer etwas gesehen hat. Ein Agent bestätigt deshalb nur bei maschinellem Nachweis, etwa einer digitalen Lieferung
  oder einem automatischen Eingang aus einer Katalogbestellung unter einer Grenze. Der verantwortliche Mensch darf dabei nicht derselbe sein wie bei der
  Bestellanforderung. Sonst gilt `ask`.
- Klauseln, nach denen eine Lieferung mit Zeitablauf als angenommen gilt, betreffen nur den Vertrag mit Externen. Intern begründen sie keine Autonomie.

### 3.4 Wie Wertstufen wirken

1. **Je höher der Wert, desto mehr Freigaben.** Einheiten dürfen Grenzen nur senken oder Stufen hinzufügen. Eine Stufe zu streichen ist eine Ausnahme der beschließenden Ebene (1.1).
2. **Wird es teurer oder mehr, beginnt die Freigabe von vorn.**
3. **Kein Zerteilen:** Gezählt wird der ganze Vorgang. Eine Monatssumme je Code und Gegenüber fängt viele kleine Freigaben auf.
4. **Dreifachabgleich:** Passen Bestellung, Eingang und Rechnung zusammen, entsteht ein Zahlungsvorschlag. Stimmt die Menge nicht, klärt es der Bedarfsträger, stimmt der Preis nicht, der Einkauf.
5. **Notfall:** Bei Gefahr darf sofort gehandelt werden, wenn das Ereignis belegt, sofort gemeldet und später auf Missbrauch ausgewertet wird.
6. **Uneinigkeit** entscheidet die nächste Ebene.

**Beispielwerte** (frei gewählt, einzige Fundstelle im Modell): Für persönliche Freigaben einer Führungskraft gilt `tier1` bis 1.000 €, `tier2` bis
10.000 €, `tier3` darüber (nächste Ebene oder Gremium). Für Einheiten skaliert die Struktur, z. B. 10.000 € / 250.000 € / Gremium. Es bleiben drei Stufen.

### 3.5 Wie ein Agent meldet, was gemeldet werden muss

Wer etwas meldet, weiß am Anfang wenig. Darum gibt es drei Meldungen:
1. sofort, mit dem bekannten Stand,
2. bei neuen Erkenntnissen,
3. zum Abschluss.

Daraus wird `incident.report.{first|followup|final}`, je Art verfeinert (`.security`, `.safety`, `.privacy`, `.damage`). Die Zustellung ist nie
blockiert: `ask` heißt hier „liegt sofort beim verantwortlichen Menschen“. Einstufen und Abschließen bleiben beim Menschen. Kumulative Grenzen
unterdrücken nie eine Meldung; ihr Erreichen erzeugt zusätzlich eine Eskalation („Häufung“). Meldungen an externe Stellen sind L0.

### 3.6 Bei welchen Codes ein Beleg verlangt wird

Belege kosten Aufwand. Das Arbeitsprofil verlangt sie im Kern nicht, das Grundmuster erlaubt, sie je Code zuzuschalten. Zugeschaltet werden sie dort, wo
später jemand beweisen muss, was geschah:
- Geld: Zahlungsfreigabe (beide Vermerke), Bankdatenänderung (zweiter Weg), Notfallbeschaffung, Bewirtung, interne Verrechnung
- Integrität: Geschenke, Interessenkonflikte, Spenden, Partnerprüfung
- Pflichten: Datenschutz, Kontrolldurchführung, Regelfreigabe
- Entscheidungen: Krise, Gate, Vier-Augen-Unterschrift, Ausnahmen

Ein Beleg bleibt unveränderbar und ist auch für Vertretung und Prüfung erreichbar.

### 3.7 Was beim Wechsel und beim Fehler geschieht

- **Ende:** Ein Mandat erlischt, wenn der verantwortliche Mensch seine Rolle wechselt oder geht (README, Invariante 1). Ein Rollen- oder
  Unternehmensagent läuft erst weiter, wenn ein neuer Verantwortlicher benannt ist (*Vorschlag*).
- **Vertretung:** Je L2-Freigeber mindestens zwei benannte menschliche Vertreter; ein Agent ist nie Vertreter. Fehlt ein Freigeber, bleibt der Fall offen.
- **Verstoß gegen die Funktionstrennung:** Rechte entziehen **und** alles nachprüfen, was mit diesen Rechten erledigt wurde.
- **Neue Einheiten:** Sie beginnen mit dem gültigen Blueprint; Abweichungen werden mit dem Regelverantwortlichen vereinbart.

---

## 4. Wie viel Governance bei welcher Größe

Die Codes sind von Anfang an dieselben. Mit der Größe kommen mehr Menschen als Freigeber und Prüfer und mehr Belege dazu. Klein genügt, was Geld,
Recht und Daten schützt. Übernimmt ein Mensch einen Bereich, wird er Freigeber der zugehörigen Code-Familie; Codes, Grenzen und Belege bleiben.

| Stufe | Auslöser | Was hinzukommt |
|---|---|---|
| **0 – Gründer und Agenten** | Gründung | siehe Liste unter der Tabelle |
| **1 – zweiter Mensch** | erste Beschäftigte, Mitgründer | internes Vier-Augen für Zahlungen; Codes Mitarbeitende ↔ Führungskraft (Reise, Bewirtung, Anlässe); Arbeitsschutz-Grundpflichten; Personaldaten getrennt; Anzeige von Interessenkonflikten |
| **2 – Budget getrennt vom Bedarf** | mehrere Teams, Kostenstellen | Freigaben nach Wertstufen; Rollen und Rechte; Stammdaten getrennt von Buchung; Rahmenverträge und Katalog; Projekt-Gates; Meldekette für Vorfälle; Regeln zentral und je Einheit; bestellte Rollen und Hinweisgeberweg ab gesetzlicher Schwelle. **Ab hier dürfen Geld-Codes auto-Kandidaten werden** (`05`, Geld-Regel) |
| **3 – Einkauf und Kontrolle als eigene Aufgabe** | Kontrollen lassen sich nicht mehr nebenbei leisten | Vergabe und Lieferantenpflege mit Sperrweg; Kontrollsystem mit unabhängiger Prüfung; Compliance; Managementsystem für Informationssicherheit; Vorsorge für Ausfälle; Verantwortliche für Daten; Ausnahmen und Regeln mit Wiedervorlage; Mitbestimmung bei Kontrolleinrichtungen (betrifft Agenten) |
| **4 – mehrere Gesellschaften** | Tochter, Joint Venture | Leistungsvereinbarungen mit Verrechnungspreisen; Delegation an die Gesellschaften; gemeinsame Finanzierung; Zustimmungsvorbehalte; unabhängige Revision; Krisenstab |

**Stufe 0 im Einzelnen:**
- eine Seite Leitlinie
- Mandat je Agent mit Kill-Switch und Verweis auf die L0-Tabelle (3.2); ohne freigegebenes Mandat läuft kein Agent
- alles mit Rechts-, Geld- oder Außenwirkung ist L1 oder L2 beim Gründer
- getrennte Agentenidentitäten
- Beleg- und Aufbewahrungspflicht
- Zweitkanal bei Bankdaten, Partner-Screening, Melde-Codes
- Verzeichnis der Verarbeitungen
- keine Barkasse

**Vier-Augen ist mit einer Person nicht möglich.** Deshalb ein Ausgleichspaket:
- Zahlungen führt nur der Gründer manuell aus.
- Vor der Ausführung gilt eine Wartefrist (Beispiel 24 Stunden).
- Kumulative Grenzen sind niedrig.
- Die Steuerberatung prüft alle Zahlungen monatlich anhand der Belege.
- Das Protokoll ist unveränderbar.

Leistungen zwischen Gesellschaften entsprechen dem Kandidaten-Profil „Konzerntöchter, Joint Venture“ aus
`grundmuster.md` (Technik-Repo `coaseAI`, Konzepte): nahe am Arbeitsprofil, aber mit B2B-Nachweis. Die Leistungsvereinbarung ist der Blueprint-Anker.
