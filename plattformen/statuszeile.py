"""Statuszeile interaktiver Sitzungen (Eintrag 040, ziel2-8): Claude Code übergibt der Statuszeile die Kosten der Sitzung (`cost.total_cost_usd`, Basis Listenpreis).
Das Skript legt den letzten Stand unter `laufzeit/interaktiv/<session_id>.json` ab. `launcher.interaktiv` startet die Sitzung mit fester `--session-id` und bucht sie
nach dem Ende. Ohne Statuszeile bleibt die Sitzung ungebucht, und der Nachweis sagt das. Läuft ohne Plattform-Import, schnell, schreibt nur diese eine Datei.
"""
import json
import math
import os
import re
import sys
from pathlib import Path

UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")


def ordner():
    """Firma aus COASE_HOME (Launcher und Einstellungen setzen es), sonst aus dem Ort des Skripts: <firma>/geruest/plattformen/statuszeile.py."""
    wert = os.environ.get("COASE_HOME")
    firma = Path(wert) if wert else Path(__file__).resolve().parents[2]
    return firma / "laufzeit" / "interaktiv"


def zahl(wert):
    """Endliche Zahl ab 0, kein bool. `json.load` liest auch NaN und Infinity."""
    return isinstance(wert, (int, float)) and not isinstance(wert, bool) and math.isfinite(wert) and wert >= 0


def ablegen(daten):
    """Liefert den abgelegten Stand oder None, wenn die Eingabe nicht passt."""
    if not isinstance(daten, dict):
        return None
    sitzung = daten.get("session_id")
    kosten = (daten.get("cost") or {}).get("total_cost_usd") if isinstance(daten.get("cost"), dict) else None
    if not isinstance(sitzung, str) or not UUID.fullmatch(sitzung) or not zahl(kosten):
        return None
    modell = daten.get("model") if isinstance(daten.get("model"), dict) else {}
    dauer = (daten.get("cost") or {}).get("total_duration_ms")
    stand = {"session_id": sitzung, "kosten_usd": float(kosten), "modell": str(modell.get("id") or "")[:80],
             "dauer_ms": int(min(dauer, 10 ** 12)) if zahl(dauer) else 0}
    ziel = ordner() / f"{sitzung}.json"
    ziel.parent.mkdir(parents=True, exist_ok=True)
    zwischen = ziel.with_suffix(".tmp")
    zwischen.write_text(json.dumps(stand), encoding="utf-8")
    os.replace(zwischen, ziel)
    return stand


def main(eingabe=None, ausgabe=None):
    eingabe, ausgabe = eingabe or sys.stdin, ausgabe or sys.stdout
    try:
        daten = json.load(eingabe)
    except ValueError:
        daten = None
    try:
        stand = ablegen(daten)
    except OSError:
        stand = None
    agent = os.environ.get("COASE_AGENT", "")
    teile = ["Firma"] + ([agent] if agent else []) + (["%.2f USD" % stand["kosten_usd"]] if stand else [])
    ausgabe.write(" · ".join(teile) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
