"""VZ-2: Lese-Skript. Weg und Wartezeit je Art der entschiedenen Freigaben (nur lesend).

`python3 freigabe_wege.py` gibt JSON aus: je Art die Zahl je Weg (`kern.WEGE`, ohne Weg: `unbekannt`, Bestand vor VZ-2) und die mittlere Wartezeit
in Sekunden zwischen `erstellt` und `entschieden`. Checked by: tests/test_freigabe_weg.py.
"""
import json
import sys
from datetime import datetime

import kern


def _sekunden(erstellt, entschieden):
    try:
        return (datetime.fromisoformat(entschieden) - datetime.fromisoformat(erstellt)).total_seconds()
    except (TypeError, ValueError):
        return None


def auswerten(db):
    """{art: {"anzahl": n, "wege": {weg: n}, "wartezeit_mittel_s": x oder None}} über alle entschiedenen Freigaben."""
    ergebnis = {}
    for z in db.execute("SELECT art, weg, erstellt, entschieden FROM freigaben WHERE status != 'offen' AND entschieden IS NOT NULL ORDER BY art, id"):
        art = ergebnis.setdefault(z["art"], {"anzahl": 0, "wege": {}, "_zeiten": []})
        art["anzahl"] += 1
        weg = z["weg"] or "unbekannt"
        art["wege"][weg] = art["wege"].get(weg, 0) + 1
        s = _sekunden(z["erstellt"], z["entschieden"])
        if s is not None:
            art["_zeiten"].append(s)
    for art in ergebnis.values():
        zeiten = art.pop("_zeiten")
        art["wartezeit_mittel_s"] = round(sum(zeiten) / len(zeiten), 1) if zeiten else None
    return ergebnis


def main():
    with kern.lesen() as db:
        print(json.dumps(auswerten(db), ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
