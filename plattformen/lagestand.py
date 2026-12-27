"""S-615 (G-63, Z-40 A-k16): `./firma stand [--json]`, die Stand-Seite auf stdout. Ein Datensatz für HTML und JSON: die Lage (`architekt_lage.daten`) und die
Übersicht des Dashboards (`dashboard.export_json`) aus demselben gelesenen Stand. Beide Fassungen nennen dieselbe Prüfsumme `stand_sha256` (über den Datensatz
als kanonisches JSON ohne dieses Feld). Keine Daten über die beiden Quellen hinaus; von den Sperren des Guards nur Zeit, Art, Agent, Nummer und Regel.
Schreibt weder Datei noch Kette. Keine externen Verweise, jeder Wert maskiert. Checked by: tests/test_c_k16_lage.py (Lagebefehle)."""
import hashlib
import html
import json

import architekt_lage
import dashboard

SPERRE_FELDER = ("ts", "art", "agent", "seq")


def _sperre(eintrag):
    """Eine Sperre ohne den übrigen Inhalt des Nachweises (etwa Klauseln oder Befehle im Wortlaut)."""
    return {**{f: eintrag[f] for f in SPERRE_FELDER if f in eintrag}, "daten": {k: v for k, v in (eintrag.get("daten") or {}).items() if k == "regel"}}


def pruefsumme(datensatz):
    rest = {k: v for k, v in datensatz.items() if k != "stand_sha256"}
    return hashlib.sha256(json.dumps(rest, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str).encode("utf-8")).hexdigest()


def daten():
    """Der eine Datensatz. Einmal gelesen, dann für beide Ausgaben derselbe."""
    s = dashboard.stand()
    uebersicht = json.loads(dashboard.export_json(s))
    uebersicht["guard_sperren"] = [_sperre(e) for e in uebersicht["guard_sperren"]]
    roh = json.dumps({"lage": architekt_lage.daten(s), "dashboard": uebersicht}, ensure_ascii=False, default=str)
    datensatz = json.loads(roh)  # nur JSON-Werte, damit HTML, JSON und Prüfsumme dasselbe sehen
    return {**datensatz, "stand_sha256": pruefsumme(datensatz)}


def als_json(datensatz):
    return json.dumps(datensatz, ensure_ascii=False, indent=2, sort_keys=True) + "\n"


def _wert(wert):
    if isinstance(wert, dict):
        return "<table>" + "".join(f"<tr><th>{html.escape(str(k))}</th><td>{_wert(wert[k])}</td></tr>" for k in sorted(wert)) + "</table>" if wert else "–"
    if isinstance(wert, list):
        return "<ul>" + "".join(f"<li>{_wert(w)}</li>" for w in wert) + "</ul>" if wert else "–"
    return html.escape("–" if wert is None or wert == "" else str(wert))


def als_html(datensatz):
    teile = "".join(f"<h2>{html.escape(titel)}</h2>{_wert(datensatz[name])}" for name, titel in (("lage", "Lage"), ("dashboard", "Übersicht")))
    return ('<!doctype html>\n<html lang="de"><head><meta charset="utf-8"><title>Stand der Firma</title>'
            "<style>body{font-family:sans-serif;margin:1.5rem}table{border-collapse:collapse}th,td{border:1px solid #bbb;padding:.2rem .5rem;text-align:left;"
            "vertical-align:top}</style></head><body><h1>Stand der Firma</h1>"
            f"<p>stand_sha256: <code>{html.escape(datensatz['stand_sha256'])}</code></p>{teile}</body></html>\n")


def ausgeben(als_daten=False):
    datensatz = daten()
    return als_json(datensatz) if als_daten else als_html(datensatz)
