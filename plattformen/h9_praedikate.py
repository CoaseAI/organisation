"""S-625 (H-9; Z-38 A-k21): die 7 Prädikate aus der Vorgabe des Architekten als Daten (`h9_praedikate.json`).

Jede Zeile hat genau eines von beiden: eine Rechenregel aus Feldern (`regel`, ausgewertet wie in `praedikate`) oder die Wahl einer benannten Rolle mit Code
(`wahl`). Fail-closed: Fehlt eine der Nummern 1 bis 7 oder ist eine Zeile ungültig, wird die Tabelle als Ganzes verweigert. Eine Wahl wird nie berechnet.
Die Auswertung durch die Plattform gehört nicht dazu.
"""
import json
from pathlib import Path

import kern
import praedikate

DATEI = Path(__file__).resolve().parent / "h9_praedikate.json"
NUMMERN = tuple(range(1, 8))
ROLLEN = ("Stab", "E-PO", "T-PO", "T-AM", "T-UT", "Prüfzelle", "Architekt", "Gruender")  # wer wählt; die Plattform wählt nicht
FELDER = frozenset({"id", "nummer", "bedeutung", "quelle"})


def laden():
    return json.loads(DATEI.read_text(encoding="utf-8"))


def _text(wert):
    return isinstance(wert, str) and bool(wert.strip())


def _fakten_fehler(daten):
    return [f"fakt {n}: ungueltig" for n, f in daten["fakten"].items()
            if not (isinstance(f, dict) and f.get("typ") in praedikate.TYPEN and _text(f.get("bedeutung")) and _text(f.get("herkunft")))]


def zeilenfehler(zeile, daten):
    """Fehler einer einzelnen Zeile als Liste von Texten. Leer heißt gültig. Die Fakten der Daten müssen gültig sein."""
    if not isinstance(zeile, dict):
        return ["zeile_kein_objekt"]
    art = set(zeile) & {"regel", "wahl"}
    if not art:
        return ["weder_regel_noch_wahl"]
    if len(art) > 1:
        return ["regel_und_wahl"]
    if set(zeile) != FELDER | art:
        return ["felder_ungueltig"]
    fehler = [f"{feld}_fehlt" for feld in ("id", "bedeutung", "quelle") if not _text(zeile[feld])]
    if type(zeile["nummer"]) is not int or zeile["nummer"] not in NUMMERN:
        fehler.append("nummer_ungueltig")
    if "regel" in zeile:
        # Ohne Prädikate: Eine Regel steht ganz in ihrer Zeile und besteht nur aus Feldern, ein Verweis ist hier ungültig.
        return fehler + praedikate._ausdruck_fehler(zeile["regel"], {"fakten": daten["fakten"], "praedikate": {}})
    wahl = zeile["wahl"]
    if not (isinstance(wahl, dict) and set(wahl) == {"rolle", "code"}):
        return fehler + ["wahl_ungueltig"]
    if wahl["rolle"] not in ROLLEN:
        fehler.append("rolle_unbekannt")
    if not (isinstance(wahl["code"], str) and wahl["code"] in daten["codes"]):
        fehler.append("code_unbekannt")
    return fehler


def tabellenfehler(daten=None):
    """Alle Fehler der Tabelle als Liste von Texten `<id oder Stelle>: <fehler>`. Leer heißt gültig."""
    daten = laden() if daten is None else daten
    if not (isinstance(daten, dict) and isinstance(daten.get("fakten"), dict) and isinstance(daten.get("codes"), dict)
            and isinstance(daten.get("praedikate"), list)):
        return ["tabelle: aufbau_ungueltig"]
    fehler = _fakten_fehler(daten) + [f"code {c}: bedeutung_fehlt" for c, text in daten["codes"].items() if not _text(text)]
    if fehler:
        return fehler
    ids, nummern, codes = set(), set(), []
    for stelle, zeile in enumerate(daten["praedikate"]):
        eigene = zeilenfehler(zeile, daten)
        kennung = zeile["id"] if isinstance(zeile, dict) and _text(zeile.get("id")) else f"zeile {stelle}"
        fehler += [f"{kennung}: {f}" for f in eigene]
        if eigene:
            continue
        if zeile["id"] in ids:
            fehler.append(f"{kennung}: id_doppelt")
        ids.add(zeile["id"])
        nummern.add(zeile["nummer"])
        if "wahl" in zeile:
            codes.append(zeile["wahl"]["code"])
    fehler += [f"tabelle: nummer_fehlt:{n}" for n in NUMMERN if n not in nummern]
    # Ein Code benennt im Entscheidungsprotokoll genau eine Wahl.
    fehler += [f"tabelle: code_doppelt:{c}" for c in sorted(set(codes)) if codes.count(c) > 1]
    return fehler


def pruefen(daten=None):
    """Die Zeilen einer gültigen Tabelle; sonst verweigert mit `h9_ungueltig`."""
    daten = laden() if daten is None else daten
    fehler = tabellenfehler(daten)
    if fehler:
        raise kern.Verweigert("h9_ungueltig", fehler=fehler)
    return daten["praedikate"]


def _zeile(kennung, daten):
    for zeile in pruefen(daten):
        if zeile["id"] == kennung:
            return zeile
    raise kern.Verweigert("praedikat_unbekannt", praedikat=kennung)


def gilt(kennung, fakten, daten=None):
    """True oder False nach der Rechenregel; verweigert bei einer Wahl und wenn sich die Regel nicht entscheiden lässt."""
    daten = laden() if daten is None else daten
    zeile = _zeile(kennung, daten)
    if "regel" not in zeile:
        raise kern.Verweigert("wahl_nicht_berechenbar", praedikat=kennung, rolle=zeile["wahl"]["rolle"], code=zeile["wahl"]["code"])
    return praedikate._auswerten(zeile["regel"], fakten, daten)


def wahl_pruefen(kennung, rolle, code, daten=None):
    """Die Zeile, wenn diese Rolle mit diesem Code die Wahl treffen darf; sonst verweigert."""
    daten = laden() if daten is None else daten
    zeile = _zeile(kennung, daten)
    if "wahl" not in zeile:
        raise kern.Verweigert("keine_wahl", praedikat=kennung)
    if rolle != zeile["wahl"]["rolle"]:
        raise kern.Verweigert("rolle_falsch", praedikat=kennung, rolle=zeile["wahl"]["rolle"])
    if code != zeile["wahl"]["code"]:
        raise kern.Verweigert("code_falsch", praedikat=kennung, code=zeile["wahl"]["code"])
    return zeile
