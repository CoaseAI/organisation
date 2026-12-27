"""S-614 (Z-40 k10, ON-k12 Teil C-E4, R-37 Teil C-E4, MP-c-R37): Lastregel nach E-25. Die Plattform rechnet aus der gemessenen Last einen Sollwert für den
Tagesdeckel R-37 (`steuerung_deckel_usd_tag`) und legt ihn als Vorschlag vor. Sie setzt den Wert nie selbst: Den Tagesdeckel setzt der Gründer am Ende mit der
Abnahme von Z-40 (E-25; festlegungen.md:36, zieltext-Z-40.md Abschnitt „Am Ende durch den Gründer“). Ohne Lastdaten verweigert sie.

Rechenformel und Parameter sind nirgends belegt (Risiko: erfundene Formel). Darum stehen sie als Daten in `lastregel.json`, ohne Wert und ausgeschaltet
(`aktiv` false, `faktor`/`grundwert_usd` null); dem Gründer vorzulegen. Testwerte stehen nur in der Probefirma. Keine Tabelle und keine Migration: Die Last kommt
aus den Tagesprotokollen (`tagesprotokoll.py`), die als Datei je Tag liegen. Die gewählte Kennzahl ist die höchste Tagessumme der gemessenen Tage; auch sie ist
vorläufig und mit den Parametern dem Gründer vorzulegen.

Keine neuen Rechte: Dieses Modul ist kein MCP-Werkzeug und in keiner CLI verdrahtet; es rechnet und schlägt vor, es handelt nicht. Checked by:
tests/test_c_k10_lastregel.py.
"""
import json
import math
from pathlib import Path

import kern
import tagesprotokoll

DATEI = Path(__file__).resolve().parent / "lastregel.json"
STEUERUNG_DECKEL = "steuerung_deckel_usd_tag"  # den Tagesdeckel setzt der Gründer; dieses Modul schreibt ihn nie
PARAMETER = ("faktor", "grundwert_usd")


def _pruefen(daten):
    """Prüft die Form der Parameter: `aktiv` als bool, jeder Wert in PARAMETER null oder eine endliche, nicht-negative Zahl (kein bool). Wirft ValueError."""
    if not isinstance(daten, dict) or not isinstance(daten.get("aktiv"), bool):
        raise ValueError("lastregel_parameter_ungueltig")
    for name in PARAMETER:
        wert = daten.get(name)
        if wert is not None and (isinstance(wert, bool) or not isinstance(wert, (int, float)) or not math.isfinite(wert) or wert < 0):
            raise ValueError(f"lastregel_parameter_ungueltig:{name}")
    return daten


def parameter(pfad=None):
    """Die Parameter aus den Daten (`lastregel.json`), geprüft. Ausgeliefert: aktiv false, Werte null."""
    return _pruefen(json.loads(Path(pfad or DATEI).read_text(encoding="utf-8")))


def last_aus_protokollen(db, tage):
    """Die gemessene Tageslast (summe.kosten_usd) je genanntem UTC-Tag mit Läufen, aus den Tagesprotokollen. Ein Tag ohne Lauf zählt nicht als Lastdaten."""
    werte = []
    for tag in tage:
        protokoll = tagesprotokoll.protokoll(db, tag)
        if protokoll["summe"]["laeufe"] > 0:
            werte.append(protokoll["summe"]["kosten_usd"])
    return werte


def sollwert(last_je_tag, parameter_daten=None):
    """Der Vorschlag für den Tagesdeckel R-37 aus der gemessenen Last (E-25). `last_je_tag` sind die Tageslasten in USD (`last_aus_protokollen`). Ohne
    Lastdaten `lastregel_ohne_lastdaten`; ausgeschaltet oder ohne gesetzte Parameter `lastregel_aus`. Setzt nie einen Wert (`setzt` False, nur Vorschlag)."""
    last_je_tag = [float(x) for x in last_je_tag]
    p = parameter() if parameter_daten is None else _pruefen(parameter_daten)
    if not last_je_tag:
        raise kern.Verweigert("lastregel_ohne_lastdaten")
    if not p["aktiv"] or p["faktor"] is None or p["grundwert_usd"] is None:
        raise kern.Verweigert("lastregel_aus", meldung="Parameter nicht gesetzt; der Gründer setzt den Tagesdeckel mit der Abnahme von Z-40 (E-25)")
    tageslast = max(last_je_tag)
    wert = p["grundwert_usd"] + p["faktor"] * tageslast
    return {"schluessel": STEUERUNG_DECKEL, "sollwert_usd": round(wert, 2), "tageslast_usd": round(tageslast, 4), "tage": len(last_je_tag),
            "faktor": p["faktor"], "grundwert_usd": p["grundwert_usd"], "setzt": False}


def vorschlag(tage, parameter_daten=None):
    """Der Vorschlag aus den Tagesprotokollen der genannten Tage. Liest nur, setzt nichts."""
    with kern.lesen() as db:
        last = last_aus_protokollen(db, tage)
    return sollwert(last, parameter_daten)
