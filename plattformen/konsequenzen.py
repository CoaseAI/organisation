"""S-413 (E-12; Z-38 A-k21): Konsequenztabelle als Daten (`konsequenzen.json`).

Eine Zeile verbindet einen Zustand der Übergangstabellen und Prädikate mit einer Konsequenz. Fail-closed: Hat die Tabelle eine ungültige Zeile, wird sie als
Ganzes verweigert. Passt keine Zeile oder mehr als eine, wird auch das verweigert. Die Ausnahmezeile P5 trägt keine Konsequenz und wird nie gewählt.
"""
import json
from pathlib import Path

import kern
import praedikate
import uebergaenge
import uebergaenge_warten

DATEI = Path(__file__).resolve().parent / "konsequenzen.json"
KONSEQUENZEN = ("iteration", "impuls", "wechsel", "onhold")
AUSNAHME = "P5"
FELDER_REGEL = frozenset({"id", "zustand", "wenn", "konsequenz", "quelle"})
FELDER_AUSNAHME = frozenset({"id", "zustand", "ausnahme", "offen", "quelle"})


def laden():
    return json.loads(DATEI.read_text(encoding="utf-8"))


def _text(wert):
    return isinstance(wert, str) and bool(wert.strip())


def _zustaende():
    """{(Tabelle, Zustand): ist Endzustand} über alle Übergangstabellen."""
    alle = {}
    for ebene in uebergaenge.EBENEN:
        tabelle = uebergaenge.laden()[ebene]
        alle.update({(ebene, z): z in tabelle["ende"] for z in tabelle["zustaende"]})
    for name, tabelle in uebergaenge_warten.laden()["tabellen"].items():
        mit_ausgang = {u["von"] for u in tabelle["uebergaenge"]}
        alle.update({(name, z): z not in mit_ausgang for z in tabelle["zustaende"]})
    return alle


def zeilenfehler(zeile, praedikat_daten=None):
    """Fehler einer einzelnen Zeile als Liste von Texten. Leer heißt gültig."""
    if not isinstance(zeile, dict):
        return ["zeile_kein_objekt"]
    ausnahme = "ausnahme" in zeile
    if set(zeile) != (FELDER_AUSNAHME if ausnahme else FELDER_REGEL):
        return ["felder_ungueltig"]
    fehler = [f"{feld}_fehlt" for feld in ("id", "quelle") if not _text(zeile[feld])]
    ort = zeile["zustand"]
    if not (isinstance(ort, dict) and set(ort) == {"tabelle", "zustand"} and all(isinstance(w, str) for w in ort.values())):
        fehler.append("zustand_ungueltig")
    else:
        am_ende = _zustaende().get((ort["tabelle"], ort["zustand"]))
        if am_ende is None:
            fehler.append("zustand_unbekannt")
        elif am_ende:
            fehler.append("zustand_am_ende")
    if ausnahme:
        if zeile["ausnahme"] != AUSNAHME:
            fehler.append("ausnahme_unbekannt")
        if not _text(zeile["offen"]):
            fehler.append("offen_fehlt")
        return fehler
    if zeile["konsequenz"] not in KONSEQUENZEN:
        fehler.append("konsequenz_unbekannt")
    namen = zeile["wenn"]
    if not (isinstance(namen, list) and namen and all(isinstance(n, str) for n in namen)):
        return fehler + ["wenn_ungueltig"]
    bekannt = (praedikate.laden() if praedikat_daten is None else praedikat_daten)["praedikate"]
    for name in namen:
        if name not in bekannt:
            fehler.append(f"praedikat_unbekannt:{name}")
        elif bekannt[name].get("art") != "bedingung":
            fehler.append(f"praedikat_keine_bedingung:{name}")
    return fehler


def tabellenfehler(daten=None, praedikat_daten=None):
    """Alle Fehler der Tabelle als Liste von Texten `<id oder Stelle>: <fehler>`. Leer heißt gültig."""
    daten = laden() if daten is None else daten
    praedikat_daten = praedikate.laden() if praedikat_daten is None else praedikat_daten
    zeilen = daten.get("zeilen") if isinstance(daten, dict) else None
    if not isinstance(zeilen, list) or not zeilen:
        return ["tabelle: zeilen_fehlen"]
    fehler = [f"praedikate: {f}" for f in praedikate.definitionsfehler(praedikat_daten)]
    if fehler:
        return fehler
    ids, bedingungen, ausnahmen = set(), set(), 0
    for nummer, zeile in enumerate(zeilen):
        eigene = zeilenfehler(zeile, praedikat_daten)
        kennung = zeile["id"] if isinstance(zeile, dict) and _text(zeile.get("id")) else f"zeile {nummer}"
        fehler += [f"{kennung}: {f}" for f in eigene]
        ausnahmen += isinstance(zeile, dict) and "ausnahme" in zeile
        if eigene:
            continue
        if zeile["id"] in ids:
            fehler.append(f"{kennung}: id_doppelt")
        ids.add(zeile["id"])
        if "wenn" in zeile:
            schluessel = (zeile["zustand"]["tabelle"], zeile["zustand"]["zustand"], frozenset(zeile["wenn"]))
            if schluessel in bedingungen:
                fehler.append(f"{kennung}: bedingung_doppelt")
            bedingungen.add(schluessel)
    if ausnahmen != 1:
        fehler.append(f"tabelle: ausnahme_anzahl:{ausnahmen}")
    return fehler


def pruefen(daten=None, praedikat_daten=None):
    """Die Zeilen einer gültigen Tabelle; sonst verweigert mit `konsequenztabelle_ungueltig`."""
    daten = laden() if daten is None else daten
    fehler = tabellenfehler(daten, praedikat_daten)
    if fehler:
        raise kern.Verweigert("konsequenztabelle_ungueltig", fehler=fehler)
    return daten["zeilen"]


def bestimmen(tabelle, zustand, fakten, daten=None):
    """Die eine Zeile, die im Zustand bei diesen Fakten gilt; sonst verweigert."""
    zeilen = pruefen(daten)
    if (tabelle, zustand) not in _zustaende():
        raise kern.Verweigert("zustand_unbekannt", tabelle=tabelle, zustand=zustand)
    ort = {"tabelle": tabelle, "zustand": zustand}
    treffer = []
    for zeile in zeilen:
        if "wenn" in zeile and zeile["zustand"] == ort:
            # Erst jedes Prädikat auswerten: Ein fehlender Fakt fällt auch dann auf, wenn ein früheres schon nicht gilt.
            if all([praedikate.gilt(name, fakten) for name in zeile["wenn"]]):
                treffer.append(zeile)
    if not treffer:
        raise kern.Verweigert("keine_konsequenz", tabelle=tabelle, zustand=zustand)
    if len(treffer) > 1:
        raise kern.Verweigert("konsequenz_mehrdeutig", zeilen=[z["id"] for z in treffer])
    return treffer[0]
