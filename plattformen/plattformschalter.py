"""S-608, S-616: Schalter der Plattform, die nicht in model/platforms.yaml stehen, als Daten in `plattformschalter.json`: `retro_kaskade` und `detail_leserechte`.

`mischen` setzt sie beim Kompilieren (`bootstrap/erzeugen.py`) in `platforms` von laufzeit/modell.json; gelesen werden sie dort wie jeder andere Schlüssel
(`retro_kaskade.schalter`, `detail.leserechte`). Die Datei ist die einzige Quelle: Ein gleichnamiger Schlüssel aus platforms.yaml zählt nicht.
Fehlend oder ungültig heißt streng: Beleg je Maßnahme verlangt, keine Kaskade, kein Recht der Einheit, jede Frist einer Lehre verweigert
(`konfiguration_ungueltig`), niemand liest das Detailprotokoll.
Checked by: `laden`, `mischen`; tests/test_c_k9_retro.py (Plattformschalter).
S-735 (H-17, F-127:A-k21): `wartefrist_auswerten` schaltet die Auswertung von bei_ablauf im Takt (`takt._wartefrist_auswerten`). Seit S-1199 ausgeliefert ein;
fehlt der Schlüssel, ist er aus. Nur genau `{"ein": true}` gilt; dann steht er in `laden`, sonst nicht (ein ungültiger Wert ist aus, die anderen Schlüssel bleiben gültig). Setzen
kann ihn nur, wer diese Datei schreibt, der Gründer im Terminal; kein Befehl und kein Werkzeug setzt ihn. Ein gleichnamiger Schlüssel aus platforms.yaml fällt in
`mischen` weg. Checked by: tests/test_wartefrist.py (Schalter).
S-472, Nachbesserung (Befund 1, Hinweis des Architekten): `aussen_bediener_architekt` lässt beim Anlegen eines Außenschritts der Arten werkzeug, review und
probe den Bediener Architekt zu (`aussen.bediener_architekt_ein`). Dieselbe Regel wie bei `wartefrist_auswerten`: seit S-1648 ausgeliefert ein; fehlt der
Schlüssel, ist er aus. Nur genau `{"ein": true}` aus dieser Datei gilt, ein gleichnamiger Schlüssel aus platforms.yaml fällt in `mischen` weg. Checked by: tests/test_menschwarten.py.
RS-11 (Architekt 09.12., F7-Startwert): `wartefrist_rolle_wecken` lässt einen Rollenwert bei wecken (ausgeliefert geprueft_team und geprueft_aussen: T-PO)
eine Kenntnis bekommen (`takt.wartefrist_rolle_wecken_ein`); aus bleibt es bei REFUSED `empfaenger_fehlt`. Seit S-1199 ausgeliefert ein; nur genau
`{"ein": true}` aus dieser Datei gilt, ein gleichnamiger Schlüssel aus platforms.yaml fällt in `mischen` weg; setzen darf ihn nur Gruender, und
`wartefrist_auswerten` schaltet ihn nicht mit ein. Checked by: tests/test_wartefrist.py (Schalter, RolleWecken).
RS-24 (Architekt 09.12., F7-Startwert): `vorbereitung_schwelle_b` lässt die Schwelle B aus plattformen/schwelle_b.json gelten (Startwert 0 EUR;
`ausfuehrbarkeit.schwelle_b`, `ausfuehrbarkeit.schwelle_b_ein`) und mit ihr die Weigerung `voraussetzung_zurueckgesetzt` beim Zurücksetzen auf „keine“
(`ausfuehrbarkeit.zuruecksetzen_pruefen`). Aus bleibt es bei `schwelle_b_fehlt`. Seit S-1199 ausgeliefert ein (Freigabe A-869 zu k1); nur genau `{"ein": true}`
aus dieser Datei gilt, ein gleichnamiger Schlüssel aus platforms.yaml fällt in `mischen` weg; setzen darf ihn nur Gruender.
Checked by: tests/test_ausfuehrbarkeit.py (RS24SchwelleB).
RS-14 (S-728 (b), RN-11 Teil M-12; Entscheidung des Architekten 09.12.): `beispielprodukt_ohne_pflicht` nennt die Beispielprodukte, deren Arbeitsbäume keine
Pflichtkriterien je Story auslösen (`prueflauf.pflicht`, nur dort). Gültig nur genau `{"ein": true, "produkte": ["<name>", …]}`: Liste nicht leer, jeder Eintrag
ein Text, der per `fullmatch` auf `PRODUKTNAME` passt (gleich `prueflauf.NAME`), `organisation` (`ORG_PRODUKT`, gleich `zustimmung.ORG_PRODUKT`) nie darin, kein
weiterer Schlüssel; dann steht er in `laden`, sonst fehlt er (aus). Steht `organisation` in der Liste, gilt der ganze Schlüssel als ungültig: Die Kopie des
Gerüsts bleibt immer unter Pflicht. Ausgeliefert fehlt er, also kein Beispielprodukt; Kennzahl „Beispielprodukte ohne Pflichtprüfung“ = Zahl der Namen in
`laden` (ausgeliefert 0). Setzen kann ihn nur, wer diese Datei schreibt, der Gründer im Terminal; kein Befehl, kein Werkzeug, kein Werkzeugschritt,
`paket/firma_gruenden.py` und `bootstrap/spawn.py` setzen ihn nicht. Ein gleichnamiger Schlüssel aus platforms.yaml fällt in `mischen` weg. Dieses Modul
importiert weder `prueflauf` noch `zustimmung` (es läuft beim Kompilieren in `bootstrap/erzeugen.py`); Muster und Name stehen hier als eigene Konstanten.
Checked by: tests/test_rs14_beispielprodukt.py.
U3bb (Nachbesserung Runde 3, Befund medium): `linux_pruefort_verbinden` gibt den Weg zum Linux-Prüfort frei (`fern_lauf.linux_pruefen`,
`fern_lauf.linux_nachweis`, `fern_lauf.linux_ein`). Seit U3bb steht `linux_pruefort` im Modell; ohne diesen Schalter baut keiner der beiden Wege eine Sitzung
auf (`linux_schalter_aus`). Dieselbe Regel wie bei `wartefrist_auswerten`: ausgeliefert fehlt er, nur genau `{"ein": true}` aus dieser Datei gilt, ein
gleichnamiger Schlüssel aus platforms.yaml fällt in `mischen` weg; setzen kann ihn nur, wer diese Datei schreibt, der Gründer im Terminal.
Checked by: tests/test_fern_lauf.py (U3bbSchalter).
S-1354 (Entscheidung 155): `lehren_sperre` schaltet die Sperre fälliger Lehren in `planung.team_fertig` ab. Umgekehrte Regel: fehlend oder ungültig heißt an,
nur genau `{"ein": false}` aus dieser Datei schaltet aus; nur dann steht er in `laden`. Ein gleichnamiger Schlüssel aus platforms.yaml fällt in `mischen` weg.
Ausgeliefert fehlt er. Checked by: tests/test_lehren_sperre.py (Schalter).
S-1670: `story_neuschnitt_zustimmung` gibt dem T-PO das Werkzeug `story_schneiden` (Neuschnitt einer vom Konsequenzautomaten gesperrten Story mit Zustimmung
des E-PO). Dieselbe Regel wie bei `wartefrist_auswerten`: ausgeliefert fehlt er, nur genau `{"ein": true}` aus dieser Datei gilt, ein gleichnamiger Schlüssel
aus platforms.yaml fällt in `mischen` weg; setzen kann ihn nur, wer diese Datei schreibt, der Gründer im Terminal.
Checked by: tests/test_story_schneiden_zustimmung.py.
S-1648 (Freigabe A-972): `aussen_bediener_architekt` ist seit dem Schalter-Release ausgeliefert ein. `zahl_nur_messlauf_ab` ist kein Ja/Nein-Schalter,
sondern der Zeitpunkt, ab dem S-528 gilt (`kern.zahl_nur_messlauf`), ausgeliefert 2027-01-08T00:00:00+00:00. Er kommt nur aus dieser Datei, ein
gleichnamiger Schlüssel aus platforms.yaml fällt in `mischen` weg. Fehlt er, ist die Regel aus; steht er mit falschem Typ, leer, null oder unlesbar da, gilt
sie für alle (`ZAHL_AB_UNLESBAR`). S-1737: Ebenso, wenn die Datei da, aber als Ganzes ungültig ist (nicht lesbar, kein JSON, doppelter oder unbekannter
Schlüssel, kein Objekt); die übrigen Schalter sind dann aus. Fehlt die Datei ganz, ist die Regel aus. Checked by: tests/test_b_k5_messregeln.py
(SchalterZahlNurMesslauf), tests/test_c_k9_retro.py (Plattformschalter)."""
import json
import re
from datetime import datetime
from pathlib import Path

NAME = "plattformschalter.json"
WARTEFRIST = "wartefrist_auswerten"  # S-735; wie `takt.WARTEFRIST_SCHALTER`
AUSSEN_ARCHITEKT = "aussen_bediener_architekt"  # S-472, Nachbesserung; wie `aussen.BEDIENER_ARCHITEKT_SCHALTER`
ROLLE_WECKEN = "wartefrist_rolle_wecken"  # RS-11; wie `takt.WARTEFRIST_ROLLE_WECKEN_SCHALTER`
SCHWELLE_B = "vorbereitung_schwelle_b"  # RS-24; wie `ausfuehrbarkeit.SCHWELLE_B_SCHALTER`
LINUX_PRUEFORT = "linux_pruefort_verbinden"  # U3bb; wie `fern_lauf.LINUX_SCHALTER`
NEUSCHNITT = "story_neuschnitt_zustimmung"  # S-1670; wie `planung.neuschnitt_an`
NUR_AUS_DER_DATEI = (WARTEFRIST, AUSSEN_ARCHITEKT, ROLLE_WECKEN, SCHWELLE_B, LINUX_PRUEFORT, NEUSCHNITT)  # Schalter des Gründers: nur genau {"ein": true}, nur aus dieser Datei
BEISPIELPRODUKT = "beispielprodukt_ohne_pflicht"  # RS-14; wie `prueflauf.BEISPIELPRODUKT_SCHALTER`
PRODUKTNAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}")  # RS-14: gleich `prueflauf.NAME` (Test), ohne Import von prueflauf
ORG_PRODUKT = "organisation"  # RS-14: gleich `zustimmung.ORG_PRODUKT` (Test), ohne Import von zustimmung
LEHREN_SPERRE = "lehren_sperre"  # S-1354; wie `retro_kaskade.SPERRE_SCHALTER`
ZAHL_AB = "zahl_nur_messlauf_ab"  # S-528, S-1648; wie in `kern.zahl_nur_messlauf`
ZAHL_AB_UNLESBAR = "unlesbar"  # steht für jeden ungültigen Wert: `kern.zahl_nur_messlauf` kann ihn nicht lesen und wendet die Regel auf alle an
AUS_DER_DATEI = (*NUR_AUS_DER_DATEI, BEISPIELPRODUKT, ZAHL_AB)  # in `mischen` fällt ein gleichnamiger Schlüssel aus platforms.yaml weg
# S-1354: LEHREN_SPERRE steht nicht in AUS_DER_DATEI, weil fehlend dort „aus“ heißt und hier „an“; `mischen` lässt ihn aus platforms.yaml ebenso weg.
SCHLUESSEL = {"hinweis", "retro_kaskade", "detail_leserechte", LEHREN_SPERRE, *AUS_DER_DATEI}
JA_NEIN = {"ein", "massnahme_beleg", "lehren_einheit"}
STRENG_KASKADE = {"massnahme_beleg": True, "frist_wochenschnitte": "ungueltig"}  # kein Wert, den `retro_kaskade.frist_pruefen` annimmt


def _ohne_doppelte(paare):
    daten = dict(paare)
    if len(daten) != len(paare):
        raise ValueError("schluessel_doppelt")
    return daten


def _kaskade(wert):
    if not isinstance(wert, dict) or set(wert) - JA_NEIN - {"frist_wochenschnitte"} or any(not isinstance(wert[k], bool) for k in JA_NEIN & set(wert)):
        return dict(STRENG_KASKADE)
    return {"massnahme_beleg": True, **wert}  # ein ungültiger Wert der Frist bleibt stehen: `frist_pruefen` verweigert ihn


def beispielprodukt_gueltig(wert):
    """RS-14: True nur für genau {"ein": true, "produkte": [Name, …]}, Liste nicht leer, jeder Name passt auf PRODUKTNAME, `organisation` nicht darin."""
    if not isinstance(wert, dict) or set(wert) != {"ein", "produkte"} or wert["ein"] is not True:
        return False
    produkte = wert["produkte"]
    return (isinstance(produkte, list) and bool(produkte) and all(isinstance(p, str) and PRODUKTNAME.fullmatch(p) for p in produkte)
            and ORG_PRODUKT not in produkte)


def _zeitpunkt(wert):
    """S-1648: der Zeitpunkt, wie er dasteht, wenn er ein lesbarer ISO-Text ist, sonst `ZAHL_AB_UNLESBAR` (streng)."""
    try:
        datetime.fromisoformat(wert)
    except (TypeError, ValueError):
        return ZAHL_AB_UNLESBAR
    return wert


def laden(ordner):
    """{retro_kaskade, detail_leserechte} aus der Datei in `ordner`, je Schlüssel streng, wenn er fehlt oder ungültig ist. Ist die Datei da, aber als Ganzes
    ungültig (S-1737), steht zusätzlich `zahl_nur_messlauf_ab` als unlesbar da: Die Zahl-Regel gilt dann für alle. Fehlt die Datei, bleibt sie aus."""
    ungueltig = False
    try:
        roh = json.loads((Path(ordner) / NAME).read_text(encoding="utf-8"), object_pairs_hook=_ohne_doppelte)
    except FileNotFoundError:
        roh = {}
    except (OSError, ValueError, RecursionError):
        roh, ungueltig = {}, True
    if not isinstance(roh, dict) or set(roh) - SCHLUESSEL:
        roh, ungueltig = {}, True
    liste = roh.get("detail_leserechte")
    ergebnis = {"retro_kaskade": _kaskade(roh.get("retro_kaskade")),
                "detail_leserechte": liste if isinstance(liste, list) and all(isinstance(k, str) for k in liste) else []}
    for schalter in NUR_AUS_DER_DATEI:
        wert = roh.get(schalter)
        if isinstance(wert, dict) and set(wert) == {"ein"} and wert["ein"] is True:  # S-735, S-472: nur genau ein, sonst fehlt er (aus)
            ergebnis[schalter] = {"ein": True}
    wert = roh.get(BEISPIELPRODUKT)
    if beispielprodukt_gueltig(wert):  # RS-14: nur die gültige Form, sonst fehlt er (aus)
        ergebnis[BEISPIELPRODUKT] = {"ein": True, "produkte": list(wert["produkte"])}
    wert = roh.get(LEHREN_SPERRE)
    if isinstance(wert, dict) and set(wert) == {"ein"} and wert["ein"] is False:  # S-1354: nur ausdrücklich false schaltet aus
        ergebnis[LEHREN_SPERRE] = {"ein": False}
    if ungueltig:  # S-1737: niemand kann sagen, ob der Zeitpunkt dasteht, also streng
        ergebnis[ZAHL_AB] = ZAHL_AB_UNLESBAR
    elif ZAHL_AB in roh:  # S-1648: auch null und "" stehen da und gelten streng
        ergebnis[ZAHL_AB] = _zeitpunkt(roh[ZAHL_AB])
    return ergebnis


def mischen(platforms, ordner):
    """`platforms` aus model/platforms.yaml mit den Schaltern; ein Inhalt, der kein Verzeichnis ist, bleibt, wie er ist. S-735, S-472, RS-14: die Schalter
    des Gründers (`AUS_DER_DATEI`, auch `beispielprodukt_ohne_pflicht`) kommen nur aus der Datei, ein gleichnamiger Schlüssel aus platforms.yaml fällt weg."""
    if not isinstance(platforms, dict):
        return platforms
    return {**{k: v for k, v in platforms.items() if k not in AUS_DER_DATEI and k != LEHREN_SPERRE}, **laden(ordner)}
