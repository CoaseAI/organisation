"""S-378 (Weg b, Bauart 1): Abdeckung je Suite, unabhängig davon, in welcher Reihenfolge oder Teilung die Dateien laufen.

Jedes Werkzeug, jedes neue Argument, jeder Weg und jede Aufrufstelle von `kern.nachweis` (je Funktion) gehört genau einer Suite (Daten:
`abdeckung_zuordnung.json`; der statische Test `test_jz_abdeckung.Zuordnung` prüft: genau einmal). Eine Suite prüft ihre Einträge nur gegen die Beobachtungen
aus den Testmodulen, die in ihr laufen (`hilfe.*_JE_MODUL`); die Suite eines Testmoduls folgt aus den Dateimustern der Prüfungen in model/platforms.yaml
(test_[a-j]* → org-plattform, test_[k-z]* → org-plattform-2). Kein Überspringen: Fehlt eine Beobachtung, ist der Test rot.
"""
import fnmatch
import importlib
import json
from pathlib import Path

import hilfe
import profile

ZUORDNUNG = Path(__file__).resolve().parent / "abdeckung_zuordnung.json"
SUITEN = {"org-plattform": "test_[a-j]*.py", "org-plattform-2": "test_[k-z]*.py"}
KATEGORIEN = ("werkzeuge", "argumente", "wege", "nachweis")
# Werkzeuge, die für Agenten immer verweigern; der Erfolg läuft über den Weg für Menschen und ist dort getestet.
NUR_VERBOT = {"controlling.kosten_setzen"}


def werkzeuge():
    """`<Modul>.<Werkzeug>` aller Werkzeuge (die Planungsverben liegen in planung.py, gehören aber zu backlog)."""
    module = [importlib.import_module(p) for p in profile.PLATTFORMEN]
    return {f"{f.__module__}.{f.werkzeug['name']}": f for m in module for f in m.WERKZEUGE}


def argumente():
    """`<Werkzeug>.<Argument>` aller neuen Argumente (Liste in test_zz_abdeckung)."""
    neue = importlib.import_module("test_zz_abdeckung").NEUE_ARGUMENTE
    return sorted({f"{n}.{a}" for n, liste in neue.items() for a in liste})


def wege():
    return sorted(importlib.import_module("test_zz_abdeckung_b").wege())


def stellen():
    """`<Modul>.<Funktion>` je Funktion mit einem Aufruf von `kern.nachweis`, mit den Aufrufen (von, bis, Art)."""
    return {f"{m}.{f}": a for (m, f), a in importlib.import_module("test_zz_abdeckung_k").aufrufstellen().items()}


def universum():
    return {"werkzeuge": sorted(werkzeuge()), "argumente": argumente(), "wege": wege(), "nachweis": sorted(stellen())}


def zuordnung():
    return json.loads(ZUORDNUNG.read_text(encoding="utf-8"))


def suite_von_modul(modul):
    datei = modul.rsplit(".", 1)[-1] + ".py"
    treffer = [s for s, muster in SUITEN.items() if fnmatch.fnmatchcase(datei, muster)]
    return treffer[0] if len(treffer) == 1 else None


def _vereint(suite, je_modul):
    return [(modul, menge) for modul, menge in je_modul.items() if suite_von_modul(modul) == suite]


def beobachtungen(suite, je_modul=None):
    """Was die Testmodule der Suite gesehen haben: {'status': {(name, status)}, 'argument': {(name, status, arg)}, 'zeilen': {(modul, zeile)}, 'luecken': {...}}."""
    je = je_modul or {}
    wk = je.get("status", hilfe.BEOBACHTET_JE_MODUL)
    ag = je.get("argument", hilfe.BEOBACHTET_ARGUMENTE_JE_MODUL)
    ze = je.get("zeilen", hilfe.NACHWEIS_ZEILEN_JE_MODUL)
    st = je.get("luecken", hilfe.NACHWEIS_STELLEN_JE_MODUL)
    luecken = {}
    for _, stellen_je in _vereint(suite, st):
        for schluessel, menge in stellen_je.items():
            luecken.setdefault(schluessel, set()).update(menge)
    return {"status": {b for _, m in _vereint(suite, wk) for b in m}, "argument": {b for _, m in _vereint(suite, ag) for b in m},
            "zeilen": {b for _, m in _vereint(suite, ze) for b in m}, "luecken": luecken}


def aufloesen(daten, soll):
    """Die Aufrufstellen von `kern.nachweis` (rund 170 Funktionen) listet die Datei nur für org-plattform-2; für org-plattform steht "Rest" = alle übrigen.
    Eine neue Stelle landet so in org-plattform und muss dort erreicht sein; ihre Zuordnung zu org-plattform-2 ist ein bewusster Eintrag."""
    erg = {k: dict(v) for k, v in daten.items()}
    nachweis = erg.get("nachweis", {})
    for suite, eintraege in list(nachweis.items()):
        if eintraege == "Rest":
            andere = {n for s, e in nachweis.items() if s != suite and e != "Rest" for n in e}
            nachweis[suite] = [n for n in soll["nachweis"] if n not in andere]
    return erg


def statische_fehler(daten, soll=None):
    """Jeder Eintrag jeder Kategorie genau einer Suite, nur bekannte Suiten, nichts Unbekanntes."""
    soll = soll or universum()
    daten = aufloesen(daten, soll)
    fehler = []
    for kategorie in KATEGORIEN:
        gesehen = {}
        for suite, eintraege in daten.get(kategorie, {}).items():
            if suite not in SUITEN:
                fehler.append(f"{kategorie}: unbekannte Suite {suite}")
            for name in eintraege:
                gesehen.setdefault(name, []).append(suite)
        fehler += [f"{kategorie}: {n} mehrfach zugeordnet: {s}" for n, s in gesehen.items() if len(s) != 1]
        fehler += [f"{kategorie}: {n} keiner Suite zugeordnet" for n in soll[kategorie] if n not in gesehen]
        fehler += [f"{kategorie}: {n} unbekannt" for n in gesehen if n not in soll[kategorie]]
    return fehler


def _argument_teile(eintrag):
    name, _, argument = eintrag.rpartition(".")
    return name, argument


def fehlende(suite, daten, beob=None):
    """Die Beobachtungen, die `suite` für ihre zugeordneten Einträge nicht gemacht hat, je Kategorie."""
    b = beob or beobachtungen(suite)
    if "Rest" in daten.get("nachweis", {}).values():
        daten = aufloesen(daten, universum())
    fehl = {k: [] for k in KATEGORIEN}
    zugeordnet = {k: daten.get(k, {}).get(suite, []) for k in KATEGORIEN}
    for name in zugeordnet["werkzeuge"]:
        fehl["werkzeuge"] += [(name, s) for s in (("REFUSED",) if name in NUR_VERBOT else ("DECIDED", "REFUSED")) if (name, s) not in b["status"]]
    for eintrag in zugeordnet["argumente"]:
        name, argument = _argument_teile(eintrag)
        fehl["argumente"] += [(name, argument, s) for s in ("DECIDED", "REFUSED") if (name, s, argument) not in b["argument"]]
    for name in zugeordnet["wege"]:
        fehl["wege"] += [(name, s) for s in ("DECIDED", "REFUSED") if (name, s) not in b["status"]]
    aufrufe = stellen()
    for name in zugeordnet["nachweis"]:
        modul = name.split(".", 1)[0]
        for von, bis, art in aufrufe[name]:
            if not any((modul, z) in b["zeilen"] for z in range(von, bis + 1)):
                fehl["nachweis"].append(f"{modul}.py:{von} {name} {art}")
        if b["luecken"].get(tuple(name.split(".", 1)), set()):
            fehl["nachweis"].append(f"{name}: Auskunft unvollständig")
    return fehl


def diagnose():
    """Für die Herleitung der Zuordnung: je Eintrag, in welchen Suiten er vollständig gesehen wurde."""
    erg = {k: {s: [] for s in (*SUITEN, "offen")} for k in KATEGORIEN}
    beob = {s: beobachtungen(s) for s in SUITEN}
    for kategorie, eintraege in universum().items():
        for e in eintraege:
            for suite in SUITEN:
                if not fehlende(suite, {kategorie: {suite: [e]}}, beob[suite])[kategorie]:
                    erg[kategorie][suite].append(e)
                    break
            else:
                erg[kategorie]["offen"].append(e)
    return erg
