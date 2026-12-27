# ADR-0004: `aendert` prüfen und in bereit oder zurück nur mit dem E-PO ändern
Datum: 2026-12-21 · Status: vorgeschlagen (Merge durch den Gründer) · Story: S-1163 (OPL-267, F-304, Z-45)
## Kontext
Am 21.12. trugen bereite Stories falsche `aendert`-Angaben: Pfade mit `produkte/mdoffice/…`, Freitext wie „Tests zur Eindeutigkeit je Ablauf“. Der Fehler fiel erst im Bau
auf (Dubletten, liegende Stories). Zugleich durfte der T-PO `aendert` einer bereiten Story allein ändern (S-464, S-508): Das Feld bestimmt über Fähigkeiten, Rechte und
Fachreview, ohne dass eine zweite Stelle es sah.
## Entscheidung
1. Anlegen und Ändern prüfen die Form. `eintrag_anlegen` und `eintrag_aendern` verweigern `aendert_kein_pfad` bei absolutem Pfad, Präfix `produkte/<produkt>/`, Freitext mit
   Leerraum und Klammern; die Antwort nennt den fehlerhaften Eintrag und alle Fehler (`planlinter.form_fehler`). `aendert` ist relativ zur Wurzel des Produkts der Story.
2. Der Plan-Linter gleicht jeden Pfad mit dem Baum des Produkts auf dem Hauptzweig ab (Datei, oder ihr Verzeichnis, oder Verzeichnis mit `/`) und meldet
   `aendert_unbekannt` in `planung_lesen` (`planlinter.aendert_befunde`), auch bei ausgeschaltetem Tor. Es ist ein Befund, kein Einwand: Er sperrt nie.
3. Neuer Weg: `aendert` einer Story in bereit oder zurück ändert nur der E-PO der Einheit der Story, allein in einem Aufruf (`eintrag_aendern`). Seine Änderung ist die
   Zustimmung; T-PO und T-UT bekommen `aendert_nur_mit_zustimmung` und bitten ihn über den Bus. Im Entwurf bleibt alles beim T-UT und T-PO des Teams.
## Optionen
- Antragstabelle mit Antrag und Zustimmung wie bei Kriterien: verworfen, weil sie ein neues Werkzeug auf der Positivliste (nur der Gründer) und eine Migration braucht.
- Nur der Linter: verworfen, weil der Fehler beim Anlegen billiger ist als im Plan.
## Konsequenzen
- Rechteänderung: Der E-PO erhält ein Recht an Stories seiner Einheit, der T-PO verliert eines (`aendert` in bereit). Tabelle E-16: Der Weg steht als Eintrag in `plattformen/SCHNITTSTELLEN.md`
  (Abschnitt „E-16: Eintrag `aendert` in bereit und zurück“): Rolle E-PO, ohne Terminal-Bindung, ohne Vollmacht, ohne Stab-Sitzung. Der Code von `handlung_weg.E16` bekommt keine Zeile, denn der Weg gehört zu den
  Handlungen der Rollen aus ihrem Mandat (`eintrag_aendern` steht schon in `operator/werkzeuge/k11-basis.json`). Den Eintrag bestätigt der Gründer mit dem Merge.
- Bestehende bereite Stories mit falschem `aendert` korrigiert der E-PO; ohne diesen Weg gäbe es keinen.
- Rollback: Revert des Commits; Daten entstehen keine (keine Migration).
