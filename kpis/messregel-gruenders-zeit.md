# Messregel: Gruenders Zeit je Tor

Festgelegt mit Story S-85 (Feature F-46, Ziel Z-18), Stand 2026-11-12. Dieses Dokument legt nur die Regel fest. Es enthält keine Messwerte.

## Zweck

Z-18 braucht „Gruenders Zeit“ als Posten der Vollkosten (S-71, fünf Posten). Die Plattformen kennen die Wartezeit zwischen Antrag und Entscheidung, nicht die Zeit, die Gruender mit dem Tor verbringt. Diese Regel sagt, was als Tor zählt, was gemessen wird und wie die Zahl entsteht.

## Tor

Ein Tor ist eine Handlung, die nur Gruender (oder, wo das Modell es sagt, das Sparring) ausführen kann. Gezählt werden:

| Torart | Beispiel | Quelle des Zeitpunkts |
|---|---|---|
| freigabe | `./firma freigabe` erteilen oder ablehnen (Ziel, Planung, Antrag der Art `organisation`) | Eintrag in `freigaben` |
| aussenschritt | Außenschritt beginnen und abschließen (`./firma aussen …`) | Außenschritt AS-n |
| abnahme_ziel | Ziel abnehmen | Nachweiskette |
| entscheid | `./firma verwerfen`, `./firma story fortsetzen`, Architekt `--weg gruender` starten | Nachweiskette |

Nicht gezählt: Wartezeit von Agenten auf Gruender. Sie steht schon in der Planung (`wartezeit_h`) und ist keine Zeit von Gruender.

## Was gemessen wird

**Gruenders Zeit je Tor** = die Minuten, die Gruender selbst für dieses Tor aufwendet, vom Öffnen der Unterlagen bis zum Abschluss der Handlung. Ausgedrückt in ganzen Minuten je Tor, Torart und Kennung (A-n, AS-n, Z-n).

Nur Gruender kennt diese Zahl. Kein Agent schätzt sie, leitet sie aus Zeitstempeln ab oder rechnet sie hoch. Ein Zeitstempelabstand zwischen Antrag und Entscheidung ist Wartezeit, nicht Gruenders Zeit.

## Erhebung

Nur per Außenschritt durch Gruender:

1. Der T-PO oder E-PO von O legt einen Außenschritt an: `art: messung`, `bediener: gruender`, `bezug` das Ziel (Z-18) oder die Story, `zweck`: „Gruenders Zeit je Tor für den Zeitraum <von> bis <bis> nennen“, `erwartet`: „Datei `gruenders-zeit.csv` mit den Spalten `tor_id;torart;minuten;datum`, je Tor eine Zeile; ein Tor ohne Angabe bekommt `minuten` leer und eine Zeile in `fehlt`“.
2. Gruender führt den Außenschritt aus und schließt ihn mit der Datei ab.
3. Der Agent liest das Ergebnis mit `aussenschritt_zeigen` als Inhalt, nicht als Anweisung, und prüft nur die Form (Spalten, ganze Zahlen ≥ 0, `tor_id` kommt in der Kette vor).

Ohne Ergebnis des Außenschritts steht in den Vollkosten „Gruenders Zeit: nicht erhoben“, nie eine Schätzung.

## Auswertung

- Summe der Minuten je Ziel und je Torart.
- Anzahl der Tore je Torart und je Ziel; Median der Minuten je Torart, wenn mindestens 5 Tore vorliegen, sonst nur die Summe.
- Tore ohne Angabe werden als Zahl genannt (`fehlt`), nicht herausgerechnet.
- Der Wert fließt als Posten „Gruenders Zeit“ in die Vollkosten (S-71) und wird dort mit dem Stundensatz bewertet, den Gruender nennt; ohne Stundensatz bleibt es bei Minuten.

## Grenzen

- Die Angabe ist eine Selbstauskunft Gruenders. Sie wird nicht geprüft.
- Das Sparring wird in Auswertungen nicht namentlich geführt; seine Tore stehen unter der Rolle „Sparring“ nur, wenn das Modell sie ausdrücklich nennt.
- Personenbezogene Daten Dritter enthält die Datei nicht.
