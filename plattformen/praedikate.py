"""S-412 (H-9; Z-38 A-k21): Prädikate der Zustände und Bedingungen als Daten (`praedikate.json`).

Die Übergangstabellen nennen Prädikate im Feld `wenn` (Bedingungen), `ende_praedikat` und `warten_praedikat` (Zustände). `gilt` wertet ein Prädikat über Fakten
aus, die der Aufrufer liefert. Fail-closed: unbekanntes Prädikat, fehlender oder falsch typisierter Fakt und eine ungültige Definition werden verweigert,
nie als „gilt nicht“ gelesen.
"""
import json
from pathlib import Path

import kern
import uebergaenge
import uebergaenge_warten

DATEI = Path(__file__).resolve().parent / "praedikate.json"
ARTEN = ("zustand", "bedingung")
TYPEN = ("text", "wahrheit", "zahl", "zeit")
VERGLEICHE = ("gleich", "in", "mindestens", "spaetestens", "ueber")  # ueber (S-625): Zahl eines Fakts echt größer als die eines zweiten


def laden():
    return json.loads(DATEI.read_text(encoding="utf-8"))


def _passt(typ, wert):
    """Passt der Wert zum Typ? Ein Wahrheitswert ist keine Zahl und eine Zahl kein Wahrheitswert."""
    if typ == "wahrheit":
        return type(wert) is bool
    if typ == "zahl":
        return type(wert) is int and wert >= 0
    if typ == "zeit":
        try:
            kern.zeit_lesen(wert)
        except kern.Verweigert:
            return False
        return True
    return isinstance(wert, str)


def _ausdruck_fehler(ausdruck, daten):
    """Fehler eines Ausdrucks als Liste von Texten, ohne die Verweise auf Kreise zu prüfen."""
    if not isinstance(ausdruck, dict):
        return ["ausdruck_kein_objekt"]
    if set(ausdruck) == {"alle"}:
        teile = ausdruck["alle"]
        if not isinstance(teile, list) or not teile:
            return ["alle_leer"]
        return [f for teil in teile for f in _ausdruck_fehler(teil, daten)]
    if set(ausdruck) == {"praedikat"}:
        return [] if ausdruck["praedikat"] in daten["praedikate"] else [f"praedikat_unbekannt:{ausdruck['praedikat']}"]
    operatoren = set(ausdruck) - {"fakt"}
    if "fakt" not in ausdruck or len(operatoren) != 1 or not operatoren <= set(VERGLEICHE):
        return ["operator_ungueltig"]
    name, operator = ausdruck["fakt"], operatoren.pop()
    if name not in daten["fakten"]:
        return [f"fakt_unbekannt:{name}"]
    typ, soll = daten["fakten"][name]["typ"], ausdruck[operator]
    if operator == "gleich":
        gut = typ != "zeit" and _passt(typ, soll)
    elif operator == "in":
        gut = typ == "text" and isinstance(soll, list) and bool(soll) and all(isinstance(w, str) for w in soll)
    elif operator == "mindestens":
        gut = typ == "zahl" and _passt(typ, soll)
    else:  # spaetestens und ueber vergleichen mit einem zweiten Fakt desselben Typs
        zweiter = "zeit" if operator == "spaetestens" else "zahl"
        gut = typ == zweiter and isinstance(soll, str) and soll in daten["fakten"] and daten["fakten"][soll]["typ"] == zweiter
    return [] if gut else [f"vergleich_passt_nicht:{name}:{operator}"]


def _verweise(ausdruck):
    if "alle" in ausdruck:
        return [n for teil in ausdruck["alle"] for n in _verweise(teil)]
    return [ausdruck["praedikat"]] if "praedikat" in ausdruck else []


def definitionsfehler(daten=None):
    """Alle Fehler der Definitionen als Liste von Texten `<name>: <fehler>`. Leer heißt gültig."""
    daten = laden() if daten is None else daten
    fehler = [f"{n}: typ_ungueltig" for n, f in daten["fakten"].items() if f.get("typ") not in TYPEN or not f.get("bedeutung")]
    for name, p in daten["praedikate"].items():
        if p.get("art") not in ARTEN:
            fehler.append(f"{name}: art_ungueltig")
        fehler += [f"{name}: {feld}_fehlt" for feld in ("bedeutung", "quelle") if not p.get(feld)]
        fehler += [f"{name}: {f}" for f in _ausdruck_fehler(p.get("ausdruck"), daten)]
    if fehler:
        return fehler

    def im_kreis(name, weg):
        return name in weg or any(im_kreis(n, weg | {name}) for n in _verweise(daten["praedikate"][name]["ausdruck"]))

    return [f"{n}: kreis" for n in daten["praedikate"] if im_kreis(n, frozenset())]


def definition(name, daten=None):
    daten = laden() if daten is None else daten
    if name not in daten["praedikate"]:
        raise kern.Verweigert("praedikat_unbekannt", praedikat=name)
    return daten["praedikate"][name]


def _fakt(name, fakten, daten):
    if name not in fakten:
        raise kern.Verweigert("fakt_fehlt", fakt=name)
    if not _passt(daten["fakten"][name]["typ"], fakten[name]):
        raise kern.Verweigert("fakt_typ_falsch", fakt=name, typ=daten["fakten"][name]["typ"])
    return fakten[name]


def _auswerten(ausdruck, fakten, daten):
    if "alle" in ausdruck:
        # Erst jeden Teil auswerten: Ein fehlender Fakt fällt auch dann auf, wenn ein früherer Teil schon nicht gilt.
        return all([_auswerten(teil, fakten, daten) for teil in ausdruck["alle"]])
    if "praedikat" in ausdruck:
        return _auswerten(daten["praedikate"][ausdruck["praedikat"]]["ausdruck"], fakten, daten)
    wert = _fakt(ausdruck["fakt"], fakten, daten)
    if "gleich" in ausdruck:
        return wert == ausdruck["gleich"]
    if "in" in ausdruck:
        return wert in ausdruck["in"]
    if "mindestens" in ausdruck:
        return wert >= ausdruck["mindestens"]
    if "ueber" in ausdruck:
        return wert > _fakt(ausdruck["ueber"], fakten, daten)
    return kern.zeit_lesen(wert) <= kern.zeit_lesen(_fakt(ausdruck["spaetestens"], fakten, daten))


def gilt(name, fakten, daten=None):
    """True oder False; verweigert, wenn sich das nicht entscheiden lässt."""
    daten = laden() if daten is None else daten
    definition(name, daten)
    fehler = definitionsfehler(daten)
    if fehler:
        raise kern.Verweigert("praedikat_ungueltig", fehler=fehler)
    return _auswerten(daten["praedikate"][name]["ausdruck"], fakten, daten)


def tabellen_verweise():
    """Jeder Verweis der Übergangstabellen und der Konsequenztabelle (S-413) auf ein Prädikat als (Ort, Name)."""
    import konsequenzen  # erst hier: konsequenzen importiert dieses Modul

    verweise = [(f"konsequenz:{z['id']}", n) for z in konsequenzen.laden()["zeilen"] for n in z.get("wenn", [])]
    for ebene in uebergaenge.EBENEN:
        tabelle = uebergaenge.laden()[ebene]
        verweise.append((f"{ebene}.ende", tabelle["ende_praedikat"]))
        verweise += [(f"{ebene}:{z['von']}->{z['nach']}:{z['ereignis']}", n) for z in tabelle["uebergaenge"] for n in z.get("wenn", [])]
    for tname, tabelle in uebergaenge_warten.laden()["tabellen"].items():
        verweise.append((f"{tname}.warten", tabelle["warten_praedikat"]))
        verweise += [(f"{tname}:{z['von']}->{z['nach']}:{z['durch']}", n) for z in tabelle["uebergaenge"] for n in z.get("wenn", [])]
    return verweise


def undefinierte():
    """Verweise der Tabellen auf Prädikate ohne Definition. Soll: leer (A-k21)."""
    bekannt = laden()["praedikate"]
    return [(ort, name) for ort, name in tabellen_verweise() if name not in bekannt]
