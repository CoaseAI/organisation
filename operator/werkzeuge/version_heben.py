#!/usr/bin/env python3
"""Versionsstempel des Gerüsts heben (Patch 0.16.7, W3). Aufruf: python3 operator/werkzeuge/version_heben.py <alt> <neu> [--erwartet <n>] [--wurzel <Repo>]

Ersetzt nur exakte Versionsstrings nach den Mustern aus f6eb05e (Organisation 0.16.3):
- `model/organisation.yaml`: die Zeile `version: "<alt>"` (ganz, ohne Einrückung), genau einmal;
- `templates/blueprint-v0.1/*.yaml`: `version: "<alt>"` in jeder Registerzeile mit einem Feld `version` (heute 134).

Erwartet werden 1 + so viele Treffer, wie die Register Zeilen mit einem Feld `version` haben, gleich welcher Wert darin steht. Bricht ohne jede Änderung ab
(Exit 1, `REFUSED <grund>` und JSON), wenn `<alt>` nicht die aktuelle Version aus model/organisation.yaml ist, wenn eine Registerzeile eine andere Version
trägt, wenn die Zahl der Treffer nicht der erwarteten entspricht oder wenn eine Version keine Form X.Y.Z hat. `<neu>` muss nicht größer sein (im Bau
von OPL-51 war eine kleinere neue Version vorgesehen; es wurde 0.16.6). Die erwartete Zahl kommt aus derselben Zeilensuche wie die Treffer und ist kein unabhängiger Abgleich; den gibt `--erwartet <n>`
(etwa die Zahl aus dem Auftrag oder aus dem letzten Lauf): weicht die Summe ab, bricht es ab (`zeilen_ungleich_vorgabe`). Geschrieben wird erst, wenn alle Dateien geprüft sind. Ausgabe: JSON mit Dateien, Zeilen je Datei und Summe; Exit 0.
Checked by: plattformen/tests/test_werkzeuge.py (VersionHeben)."""
import argparse
import json
import re
import sys
from pathlib import Path

WURZEL = Path(__file__).resolve().parents[2]
ORGANISATION = Path("model/organisation.yaml")
REGISTER = Path("templates/blueprint-v0.1")
FORM = re.compile(r"[0-9]+\.[0-9]+\.[0-9]+")
ZEILE_ORG = re.compile(r'^version: "([^"]*)"$', re.M)
FELD = re.compile(r'(?<![A-Za-z0-9_])version: "([^"]*)"')


class Abbruch(Exception):
    def __init__(self, grund, **daten):
        super().__init__(grund)
        self.grund, self.daten = grund, daten


def planen(wurzel, alt, neu, vorgabe=None):
    """Liefert {Pfad: (neuer Text, Zeilen)} ohne zu schreiben, oder wirft Abbruch. `vorgabe`: erwartete Zeilenzahl von außen (None: ohne)."""
    for wert, name in ((alt, "alt"), (neu, "neu")):
        if not FORM.fullmatch(wert):
            raise Abbruch("version_ungueltig", feld=name, wert=wert)
    if alt == neu:
        raise Abbruch("version_gleich", wert=alt)
    org = wurzel / ORGANISATION
    try:
        text = org.read_text(encoding="utf-8")
    except OSError:
        raise Abbruch("organisation_unlesbar", datei=str(ORGANISATION))
    zeilen = ZEILE_ORG.findall(text)
    if len(zeilen) != 1:
        raise Abbruch("organisation_ohne_version", datei=str(ORGANISATION), treffer=len(zeilen))
    if zeilen[0] != alt:
        raise Abbruch("alt_nicht_aktuell", aktuell=zeilen[0], alt=alt)
    plan = {ORGANISATION: (ZEILE_ORG.sub(f'version: "{neu}"', text, count=1), 1)}
    erwartet, treffer, fremd = 1, 1, []
    dateien = sorted((wurzel / REGISTER).glob("*.yaml"))
    if not dateien:
        raise Abbruch("register_fehlt", ordner=str(REGISTER))
    for datei in dateien:
        relativ = datei.relative_to(wurzel)
        alte_zeilen = datei.read_text(encoding="utf-8").splitlines(keepends=True)
        neue_zeilen, geaendert = [], 0
        for nummer, zeile in enumerate(alte_zeilen, 1):
            felder = FELD.findall(zeile)
            if not felder:
                neue_zeilen.append(zeile)
                continue
            erwartet += 1
            if len(felder) != 1 or felder[0] != alt:
                fremd.append(f"{relativ}:{nummer}")
                neue_zeilen.append(zeile)
                continue
            neue_zeilen.append(FELD.sub(f'version: "{neu}"', zeile))
            geaendert += 1
        treffer += geaendert
        if geaendert:
            plan[relativ] = ("".join(neue_zeilen), geaendert)
    if fremd:
        raise Abbruch("register_mit_anderer_version", stellen=fremd[:10], anzahl=len(fremd))
    if treffer != erwartet:
        raise Abbruch("treffer_ungleich_erwartet", treffer=treffer, erwartet=erwartet)
    if vorgabe is not None and treffer != vorgabe:
        raise Abbruch("zeilen_ungleich_vorgabe", treffer=treffer, vorgabe=vorgabe)
    return plan


def heben(wurzel, alt, neu, vorgabe=None):
    plan = planen(Path(wurzel), alt, neu, vorgabe)
    for relativ, (text, _) in plan.items():
        ziel = Path(wurzel) / relativ
        temp = ziel.with_name(ziel.name + ".tmp")
        temp.write_text(text, encoding="utf-8")
        temp.replace(ziel)
    zeilen = {str(p): n for p, (_, n) in plan.items()}
    return {"alt": alt, "neu": neu, "dateien": zeilen, "zeilen": sum(zeilen.values())}


def main(argumente=None):
    p = argparse.ArgumentParser(prog="version_heben", description="Versionsstempel in model/organisation.yaml und templates/blueprint-v0.1 heben")
    p.add_argument("alt")
    p.add_argument("neu")
    p.add_argument("--wurzel", default=str(WURZEL), help="Repo, Standard: das Repo dieser Datei")
    p.add_argument("--erwartet", type=int, default=None, help="erwartete Zahl der Zeilen (unabhängiger Abgleich); weicht sie ab, ändert es nichts")
    a = p.parse_args(argumente)
    try:
        ergebnis = heben(a.wurzel, a.alt, a.neu, a.erwartet)
    except Abbruch as fehler:
        print(f"REFUSED {fehler.grund}")
        print(json.dumps({"status": "REFUSED", "grund": fehler.grund, **fehler.daten}, ensure_ascii=False, sort_keys=True))
        return 1
    print(json.dumps({"status": "DECIDED", **ergebnis}, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
