# Webauftritt: Grundlagen für jede Firma aus dieser Grundstruktur

**Richtung Gruender (2026-11-09):** „Weiterhin bitte den Webauftritt unter einem Ordner der Firma aufsetzen. Die Webseite ist Teil der Firma und wird später nicht als separates Repo genutzt. Daher ist der Ort für organisation für die grundsätzlichen Themen, wenn später ein weiteres Unternehmen gebaut wird bzw. das bestehende aktualisiert wird. Wichtig, hier nur die grundlegenden Sachen zum Webauftritt ablegen, da wir nicht wissen, ob weitere Firmen auch Jimbdo oder eigene Lösungen einsetzen (heir wird sich ggf. ja dann auch das Teamsetup in der Einheit Marketing und Vertrieb anders aufstellen). Die konkreten Inhalte bzw. die Webseite selbst inkl. Designs gehören in den Firmenordner.“

Status: Entwurf. Eintrag 049. Geprüft durch LR26 (die Fähigkeit `aussagen_pruefen`, `../model/README.md`); alles Weitere prüfen die Plattformen in der Firma.

## 1. Zweck

Grundlagen für den Webauftritt jeder Firma, die aus dieser Grundstruktur entsteht. Sie gelten unabhängig vom Werkzeug: ein Baukasten (zum Beispiel Jimdo), ein statischer Generator oder eine eigene Lösung. Mit dem Werkzeug ändern sich Rollen und Teamsetup in der Einheit Vertrieb und Marketing (M), nicht diese Regeln.

## 2. Wo was liegt

| Ort | Was |
|---|---|
| Dieses Repo | nur diese Grundlagen und die allgemeine Fähigkeit `aussagen_pruefen` (`../model/platforms.yaml`, `review_faehigkeiten`) |
| Firmenordner, `produkte/<name>` | das Produkt Webauftritt, lokales Git ohne Remote (`./firma produkt anlegen <name>`): das Inhaltspaket (Seiten, Aussagen mit Beleg, Bilder mit Lizenz und Alt-Text), die Designs, die Belege und die Tests des Produkts |
| Firma, Laufbetrieb | das Team in der Einheit M (`./firma team anlegen`, `./firma team einstellen`, später `./firma team ergaenzen`) und die Regeln des Produkts, also Pflichtprüfungen und Fachreviews (`./firma produkt regeln`) |

## 3. Rollen und Fähigkeiten

Eine Empfehlung, keine feste Besetzung. Immer ein T-PO und ein T-AM (`team-setup.md`), dazu ein ausgewogenes Umsetzungsteam mit höchstens sieben T-UT:

- **Gestaltung und Marke:** Layout, Bilder, Wiedererkennung.
- **Texte in der Sprache der Zielgruppe.**
- **Web, SEO und Barrierefreiheit:** Struktur, Metadaten, Ladezeit, Prüfungen.
- **Faktenprüfung** mit der Fähigkeit `aussagen_pruefen`: jede Aussage gegen einen Beleg. Nie durch den Autor der Story, das erzwingt das Fachreview (`../plattformen/fachreview.py`).

Wer am Paket Tests oder den Diff braucht, bekommt das Profil `umsetzung_code` (in der Besetzung `committet: true`); committen tun seit 0.15.0 beide Profile über das Werkzeug `commit_erstellen`. Eine Rolle ohne Shell: Im Fachreview liest sie die geänderten Dateien, den Diff mit entfernten Zeilen sieht sie nicht (`../plattformen/OFFEN.md`, e049-22). Die Faktenprüfung kann statt bei einem T-UT beim T-AM liegen, mit lesendem Profil (`--am-faehigkeit aussagen_pruefen`; `../plattformen/OFFEN.md`, e040-1). Eine eigene Lösung braucht eher Entwicklung, ein Baukasten eher Übertragung ins Werkzeug. Ob die Mischung fachlich ausgewogen ist, urteilen Mensch und T-AM, nicht der Code.

## 4. Regeln

- **a) Go je Paket:** Was nach außen geht, eine Seite oder mehrere, braucht Gruenders Go, bevor es hinausgeht (X6 in `../model/policies/unumstoesslich.yaml`, M2.10 in `../unternehmensmodell/12-pruefpunkte-und-bedrohungsmodell.md`). Seit 0.13.0 ist das Go ein Außenschritt der Art go mit Paket (`internes Dokument`): Der T-PO, E-PO oder Stab legt ihn mit `aussenschritt_anlegen` an (legt ihn der Stab an, prüft er ihn unter einem Go vorab nicht, dann gibt Gruender das Go), `wirkung` ist wie an jedem Außenschritt Pflicht (keine, veroeffentlichung, kundenkontakt, zahlung, merge; die Angabe ersetzt kein Go), `paket` ist genau das, was hinausgeht (Ordner oder Datei im Arbeitsbaum einer Story des Bezugs, `werkstatt/<Story>/<Produkt ihres Teams>/`, oder unter `produkte/<Produkt>/`, wenn ein Team des Bezugs dieses Produkt ausdrücklich in seiner Liste `produkte` nennt, ohne Liste nie; sonst `paket_ausserhalb_bezug`), und die Plattform hält es mit Prüfsumme fest. Aus dem Produkt `organisation` (und jedem anderen aus dem Gerüst) und für die Einheit O gibt es keinen go-Schritt, auch nicht für Gruender, auch wenn das Team das Produkt nennt (`go_nicht_aus_organisation`, Rollenschnitt 0.14.0). Gruender gibt das Go mit `./firma aussen beginnen <AS-n> --mensch gruender` für genau diese Prüfsumme und nimmt es mit `./firma aussen widerrufen` zurück. Go vorab (Gruenders Wahl vom 2026-11-13: „Je Planung, nach Prüfung: Du setzt das Go vorab mit der Planfreigabe. Je Rubrik prüft der Architekt den Inhalt und beginnt dann den Go-Schritt, gebunden an die Prüfsumme. Bei einem Befund fragt er dich. Widerrufbar.“): Gruender setzt es je Planung (`./firma planung go-vorab`). Es gibt nichts frei. Je go-Schritt prüft der Stab den Inhalt genau dieses Pakets gegen die Regeln b bis e und beginnt den Schritt dann (`go_pruefung_vermerken`, ok), gebunden an die Prüfsumme; der Takt weckt ihn dafür (Rollenschnitt 0.14.0, vorher der Architekt). Einen go-Schritt, den der Stab selbst angelegt hat, prüft er nie, auch keinen mit derselben Prüfsumme wie einer seiner Schritte (`go_selbst_angelegt`), dann gibt Gruender das Go. Bei einem Befund (einwand) beginnt er nicht, und Gruender entscheidet. Der Befund bindet die Prüfsumme, gleich wer ihn vermerkt hat: Ein neuer go-Schritt mit demselben Paket bekommt nur Gruenders Go (`einwand_bindet`). Kein go-Schritt gilt schon beim Anlegen. Ändert sich das Paket, gilt das Go nicht mehr, dann braucht es einen neuen go-Schritt; vor der Prüfung weckt der Takt den Stab dann nicht, und Stab und Gruender bekommen eine Nachricht. Eine Freigabe der Art `aktion` ist kein Go, ein Außenschritt anderer Art mit Paket auch nicht.
- **b) Belegpflicht:** Jede Aussage über Produkt, Firma, Zahlen, Kunden oder Personen hat einen Beleg im Paket (M2.3). Ohne Beleg ist sie ein Befund.
- **c) Rechtstexte** (Impressum, Datenschutz, AGB, Hinweise zu Cookies) prüft und veröffentlicht nur ein Mensch. Agenten liefern höchstens Platzhalter (`../policies/datenschutz-checkliste.md`).
- **d) Keine Daten Dritter** (M2.6).
- **e) Personen** (Name, Bild, Zitat) nur mit dokumentierter Zustimmung.
- **f) Das Inhaltspaket im Firmenordner ist die Quelle.** Nichts wird nur im Werkzeug geändert.
- **g) Übertragen ins Werkzeug** macht ein Mensch oder ein Browser-Arbeitsplatz unter seiner Aufsicht, nie ein Agent der Firma direkt, und nur aus der Ablage: `./firma aussen ablegen <AS-n> --mensch gruender` legt ein Paket mit gültigem Go bytegenau samt `go.json` (Prüfsumme je Datei und des Pakets, Go von wem und wann) am Ablageort ab, einem Ordner außerhalb der Firma (`ablage_go` in `<firma>/laufzeit/konfiguration.json`, etwa der Sync-Ordner des Arbeitsplatzes). Vor dem Übertragen prüft der Arbeitsplatz jede sha256 aus `go.json`; weicht etwas ab, überträgt er nichts. Übertragen wird nur aus der Ablage, nie aus dem Paket eines Außenschritts anderer Art (`./firma aussen zeigen` sagt dort „Kein Go nach X6“). Kein Agent hat ein Recht zum Veröffentlichen (Bedrohung T6 in `../unternehmensmodell/12-pruefpunkte-und-bedrohungsmodell.md`); der Architekt bedient keinen Außenschritt, dessen Zweck oder Erwartung eine Veröffentlichung nennt (`ausserhalb_mandat`).
- **h) Abgleich nach dem Aufbau:** Live-Stand gegen das Paket, je Seite. Eine Abweichung ist ein Befund und geht zurück ins Paket.
- **i) Kennzeichnung von KI-Inhalten, Bildrechte und Barrierefreiheit** nach M2.4, M2.5 und M2.9.

## 5. Was Code prüft und was nicht

| Prüft Code | Wie |
|---|---|
| Belegfeld je Aussage, Lizenz und Alt-Text je Bild, interne Links, keine absoluten Pfade | Tests im Produkt, als Pflichtprüfung `unittest` (`./firma produkt regeln <name> --pruefung unittest`) |
| Jede Änderung an Seiten und Belegen sieht ein Fähiger | Fachreview, etwa `--fachreview "aussagen|aussagen_pruefen|seiten/*,belege/*"`; für den ganzen Stand ohne Diff setzt der T-PO einen Prüfauftrag (Prüfart `fachreview`, `pruefung aussagen`) |
| Das Go gilt für genau ein Paket | Außenschritt der Art go (0.13.0): Go nur durch Gruender oder, unter seinem Go vorab, durch den Stab (0.14.0) nach der Prüfung genau dieses Pakets, nie an einem eigenen Schritt, gebunden an die Prüfsumme; beim Go und beim Ablegen rechnet die Plattform sie aus der festgehaltenen Kopie und der Quelle neu. Abgelegt wird nur mit gültigem Go, bytegenau, mit `go.json`. Das Paket stammt aus Story oder Produkt des Bezugs, nie aus `organisation` und nie für die Einheit O |

Was Code nicht prüft: die Wahrheit im Einzelfall, die Tonalität (M2.7, `internes Dokument`), die Gestaltung. Das urteilen das Fachreview und der Mensch. Auch den Inhalt des Pakets beim Go prüft kein Code, etwa ob eine Person ohne Zustimmung genannt ist (Regel e): Das urteilt Gruender beim Go, unter dem Go vorab der Stab je go-Schritt an genau diesem Paket, bevor er ihn beginnt (seine Notiz steht am Schritt, `./firma aussen zeigen`). Der Code stellt nur sicher, dass er das Paket sieht, das hinausgeht: Das Go hängt an dessen Prüfsumme. Und kein Code sieht, was nach der Ablage geschieht: ob der Arbeitsplatz nur aus der Ablage überträgt und vorher die Prüfsummen prüft. Das trägt Regel g (`../plattformen/OFFEN.md`, e049-23 und b9).

## 6. Anschluss an die Einheit Vertrieb und Marketing

Das Ziel kommt vom Stab oder von Gruender, mit Abnahmekriterien (`anforderungen-und-abnahme.md`). Der E-PO von M plant die Features und die Teams. Das Budget hat die Einheit. Ein eigenes Team nur, wenn die bestehenden Teams der Einheit die Fähigkeiten nicht haben. Verwandt: `internes Dokument` (Warteliste, Beiträge), `../policies/datenschutz-checkliste.md` (Pflichten vor dem ersten öffentlichen Beitrag).

## 7. Was nicht ins Repo gehört

- Konkrete Inhalte: Seitentexte, Claims, Belege, Übersetzungen, Platzhalter der Firma.
- Designs, Logos, Bilder, Fotos, Farb- und Schriftwerte, Entwürfe, Exporte.
- Werkzeugspezifisches zu Jimdo oder einem anderen Baukasten: Tarif, Bedienschritte, Login, Domain, AGB-Fragen, Antworten des Anbieters.
- Das konkrete Team (Kennungen, Agenten, Mandatstexte, Besetzung, Fähigkeiten, Budget).
- Das Produkt der Firma mit Namen und Regeln. Pflichtprüfung und Fachreview stehen im Register der Firma, nie in `../model/platforms.yaml`.
- Domain, URL, Impressum- und Kontaktdaten, Rechtstexte der Firma.
- Die Sicherung der alten Seite, Screenshots, Abgleichprotokolle, Freigaben je Seite.
- Zugangsdaten, Sitzungen und Profil des Browser-Arbeitsplatzes und dessen Anleitung.
- Ein bisher eigenes Repo für die Webseite: Es zieht in die Firma um (`produkte/<name>`), nicht in dieses Repo.

## 8. Gegenposition

- **Kosten der Prüfkette:** Fachreview, Teamprüfung, Prüfzelle und Abnahme je kleiner Textänderung kosten Tokens und Zeit. Über P12 ist das messbar und sollte gemessen werden.
- **Bindung an den Anbieter:** Ein Baukasten bindet an seinen Anbieter. Das Paket im Firmenordner hält den Umzug offen, solange Regel f gilt.
- **Nur auf diesem Rechner:** Ein Produkt ohne Remote liegt nur im Firmenordner und in `./firma sichern`. Was zwischen zwei Sicherungen entsteht, geht bei einem Verlust des Rechners verloren (`../plattformen/OFFEN.md`, e049).
