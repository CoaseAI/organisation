# Rechnung zum Fable-Auftrag (calc.py, Stand 2026-10-31) – Annahmen mit sichtbarem Rechenweg, keine Messungen

## 1 Korrelierte Fehler: Erkennungsrate zweier Prüfer
Modell: Einzel-Verfehlquote m je Prüfer; Anteil q der Fehler liegt im gemeinsamen blinden Fleck (dort verfehlen beide).
kombinierte Verfehlquote = q*m + (1-q)*m^2

| Einzel-d | Konstellation | q | kombiniert d | Gewinn |
|---|---|---|---|---|
| 0.70 | gleiches Modell, gleicher Prompt | 0.85 | 0.732 | +3.2 Pt |
| 0.70 | gleiches Modell, anderer Kontextzuschnitt/Aufgabe | 0.55 | 0.794 | +9.5 Pt |
| 0.70 | andere Modellfamilie | 0.30 | 0.847 | +14.7 Pt |
| 0.70 | unabhaengig (theoretisch) | 0.00 | 0.910 | +21.0 Pt |
| 0.80 | gleiches Modell, gleicher Prompt | 0.85 | 0.824 | +2.4 Pt |
| 0.80 | gleiches Modell, anderer Kontextzuschnitt/Aufgabe | 0.55 | 0.872 | +7.2 Pt |
| 0.80 | andere Modellfamilie | 0.30 | 0.912 | +11.2 Pt |
| 0.80 | unabhaengig (theoretisch) | 0.00 | 0.960 | +16.0 Pt |
| 0.90 | gleiches Modell, gleicher Prompt | 0.85 | 0.913 | +1.3 Pt |
| 0.90 | gleiches Modell, anderer Kontextzuschnitt/Aufgabe | 0.55 | 0.941 | +4.0 Pt |
| 0.90 | andere Modellfamilie | 0.30 | 0.963 | +6.3 Pt |
| 0.90 | unabhaengig (theoretisch) | 0.00 | 0.990 | +9.0 Pt |

Deterministische Zweitpruefung: d=1 fuer die spezifizierte Fehlerklasse, 0 sonst; keine Korrelation mit dem Modell.

## 2 Fehlerinjektion: wie viele Injektionen beweisen eine Erkennungsrate?
Clopper-Pearson, einseitig, 95 % Sicherheit: kleinste Zahl n Injektionen, bei der k Fehlschläge noch d >= Ziel belegen

| Ziel d | 0 Fehlschlaege | 1 | 2 | 3 |
|---|---|---|---|---|
| 0.90 | 29 | 46 | 61 | 76 |
| 0.95 | 59 | 93 | 124 | 153 |
| 0.98 | 149 | 236 | 313 | 386 |

Zeit bis zum Beweis bei Inline-Injektion (Beispiel: 40 Auftraege/Woche je Linie, Rate 2 %, 6 Fehlerklassen gleich verteilt):
- Ziel 0.90: 29 Injektionen je Klasse ohne Fehlschlag -> 218 Wochen je Klasse
- Ziel 0.98: 149 Injektionen je Klasse ohne Fehlschlag -> 1118 Wochen je Klasse
Folgerung: Inline-Injektion kann Erkennungsraten nur ueberwachen (Drift), nicht beweisen. Beweis durch Offline-Kampagnen: 150 markierte Artefakte je Klasse in einem Lauf.

Kosten einer Kampagne (Annahmen: 150 Artefakte x 6 Klassen = 900 Pruefungen; Pruefer-Aufruf 12k Input + 1k Output Tokens; Preise s. Abschnitt 4):
- Sonnet-Klasse: ca. 46 USD je Kampagne
- Opus-Klasse: ca. 230 USD je Kampagne

## 3 Entscheidungsmodell je Pruefpunkt
Erwarteter Schaden ohne Pruefung: p*S. Mit Pruefung (Erkennung d, Kosten c je Auftrag): p*S*(1-d) + c. Pruefung lohnt, wenn p*S*d > c.
Annahmen: Gruenders Zeit 150 EUR/h = 2,5 EUR/min; probabilistische Pruefung 0,05-0,25 USD je Aufruf (Abschnitt 4); deterministische Pruefung ~0 je Auftrag nach einmaligem Bau (2-8 h Architekt).

| Fall | p | S (EUR) | p*S | d_det | d_prob | 2. Prob (Familie) | Mensch | Empfehlung |
|---|---|---|---|---|---|---|---|---|
| R0 Formatfehler in interner Notiz | 0.2 | 5 | 1.0 | 1 (spez.) | 0.8 | - | - | D (Kosten ~0); P lohnt (0.8 EUR > 0.12 USD) |
| R1 Verweis bricht in internem Werkzeug | 0.1 | 120 | 12.0 | 1 (spez.) | 0.85 | - | - | D (Kosten ~0); P lohnt (10.2 EUR > 0.12 USD) |
| R1 Spec-Abschnitt inkonsistent (nicht spezifizierbar) | 0.08 | 400 | 32.0 | nicht spez. | 0.8 | 0.93 | - | P lohnt (25.6 EUR > 0.12 USD); 2. Familie lohnt (4.16 EUR) |
| R2 Falsche Aussage in Doku/Website | 0.05 | 1500 | 75.0 | nicht spez. | 0.8 | 0.93 | 4 min | P lohnt (60.0 EUR > 0.12 USD); 2. Familie lohnt (9.75 EUR); Mensch 4 min: Rest p*S*(1-d)=5.2 EUR |
| R2 Support-Antwort falsch | 0.05 | 800 | 40.0 | nicht spez. | 0.85 | 0.95 | 3 min | P lohnt (34.0 EUR > 0.12 USD); 2. Familie lohnt (4.00 EUR); Mensch 3 min: Rest p*S*(1-d)=2.0 EUR |
| R3 Kompatibilitaetsbruch im Spec-Release | 0.03 | 15000 | 450.0 | 1 (spez.) | 0.9 | 0.97 | 15 min | D (Kosten ~0); P lohnt (405.0 EUR > 0.12 USD); 2. Familie lohnt (31.50 EUR); Mensch 15 min: Rest p*S*(1-d)=13.5 EUR |
| R3 Zahlung falsch | 0.02 | 3000 | 60.0 | 1 (spez.) | - | - | 2 Menschen | D (Kosten ~0); Mensch 2 Menschen: Rest p*S*(1-d)=Vier-Augen-Pflicht |

Regel daraus: D immer, wenn spezifizierbar. P, wenn p*S*d > c (bei c ~0,1 USD fast immer ab p*S > 1 EUR). Zweite Familie nur, wenn p*S*(d2-d1) > c, also ab p*S > ~5 EUR -> R2/R3. Mensch, wenn irreversibel oder Rest p*S*(1-d) > 2,5 EUR je Minute Pruefzeit.

## 4 Mini-Lauf Einheit A und B
Annahmen: Auftraege je Woche und Verteilung auf R0-R3 frei gewaehlt; Produzentenlauf 1 je Auftrag; probabilistische Reviews je Klasse 0/1/2/3; Start-Reviews auf Opus-Klasse, nach DoR auf Sonnet-Klasse mit deterministischem Anteil; Tandem 20-25 Aufrufe/Woche; Preise USD je 1M Token: Sonnet-Klasse 3/15, Opus-Klasse 15/75 (Listenpreise, Annahme; Subscription ersetzt sie in Phase 0).

| Szenario | Auftraege/Wo | Produktion USD/Wo | Reviews USD/Wo | Tandem+Scout USD/Wo | Summe USD/Wo | Summe USD/Monat | Gruender min/Wo | Tandem-Anteil an Teamkosten |
|---|---|---|---|---|---|---|---|---|
| A Start | 40 | 6.0 | 10.8 | 9.8 | 26.6 | 115 | 82 | 58 % |
| A nach DoR | 60 | 9.0 | 3.2 | 9.8 | 22.0 | 95 | 81 | 80 % |
| B Start | 50 | 10.5 | 15.3 | 12.0 | 37.8 | 164 | 112 | 47 % |
| B nach DoR | 80 | 16.8 | 4.9 | 12.0 | 33.7 | 146 | 96 | 55 % |

Gruenders Fixkosten je Woche zusaetzlich: Einheitenbericht lesen 2 x 15 min, Unternehmenstakt 90 min/Monat (~21 min/Wo), Architektur-Sitzung 90 min/Monat (~21 min/Wo), Freigabefenster Stab (bestehend).

- Start: Gruender gesamt ca. 266 min/Woche = 4.4 h (Ziel < 5 h inkl. uebriger Freigaben)
- nach DoR: Gruender gesamt ca. 249 min/Woche = 4.2 h (Ziel < 5 h inkl. uebriger Freigaben)

Lesart: Beim Start liegt Gruender mit zwei Linien bei ~4.4 h/Woche allein aus Qualitaetsfreigaben; der Hebel ist R1 ohne Gruender nach DoR (QE2), nicht die Modellkosten.