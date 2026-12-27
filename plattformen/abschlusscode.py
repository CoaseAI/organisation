"""S-607 (G-61, Z-40 k9): Jedes Ziel und jede Retro endet mit einem Abschlusscode aus `abschlusscodes.json`. Die Plattform leitet ihn aus Verb und Zustand ab,
niemand wählt ihn; der Listenteil (wählbare Grund-Codes) liegt auf der OPL und ist nicht gebaut.

Ziel: `setzen` schreibt in derselben Transaktion wie der Statuswechsel eine Zeile in `abschlusscodes` und den Nachweis `abschlusscode.setzen`, beides vor dem
Nachweis des Verbs. Ein Ziel, das vor dieser Tabelle endete, hat keine Zeile. Wird eine Zielfreigabe zurückgenommen, bleibt die Zeile als Verlauf stehen und gilt
nicht mehr (`lesen` hält sie gegen den Status); der nächste Abschluss ersetzt sie.
Retro: der Code folgt aus dem Ende der Sitzung (`fuer_retro`), er steht in `sitzung.beendet`.
Checked by: tests/test_c_k9_retro.py."""
import json
from pathlib import Path

import kern

DATEI = Path(__file__).with_name("abschlusscodes.json")


def laden():
    return json.loads(DATEI.read_text(encoding="utf-8"))


def _geprueft(code, status):
    if not any(z["code"] == code and z["status"] == status for z in laden()["ziel"]):
        raise kern.Verweigert("abschlusscode_unbekannt", code=code, status=status)
    return code


def ableiten(status, vorher="", muss_offen=False, nach_planung=False):
    """Der Code eines Ziels aus Verb und Zustand: `status` ist der Endzustand, `vorher` der Status davor, `muss_offen` ob ein Muss nicht erfüllt ist,
    `nach_planung` ob das Ziel offen nach Planung war."""
    if status == "abgenommen":
        return _geprueft("abgenommen.trotz" if muss_offen else "abgenommen.erfuellt", status)
    if status == "verworfen":
        if vorher == "entwurf":
            return _geprueft("verworfen.vor_start", status)
        return _geprueft("verworfen.muss_verfehlt" if nach_planung and muss_offen else "verworfen", status)
    raise kern.Verweigert("abschlusscode_kein_ende", status=status)


def setzen(db, eintrag, status, akteur, **zustand):
    """In der offenen Transaktion des Verbs. Liefert den Code."""
    code = ableiten(status, **zustand)
    db.execute("INSERT OR REPLACE INTO abschlusscodes (eintrag, code, ts) VALUES (?, ?, ?)", (eintrag, code, kern.jetzt_iso()))
    kern.nachweis("abschlusscode.setzen", {"id": eintrag, "abschlusscode": code}, akteur=akteur, db=db)
    return code


def lesen(db, eintrag):
    """{code, ts} des Ziels, wenn der Code zum heutigen Status passt, sonst None."""
    zeile = db.execute("SELECT a.code, a.ts, e.status FROM abschlusscodes a JOIN eintraege e ON e.id = a.eintrag WHERE a.eintrag = ?", (eintrag,)).fetchone()
    if zeile is None or zeile["code"].split(".", 1)[0] != zeile["status"]:
        return None
    return {"code": zeile["code"], "ts": zeile["ts"]}


def fuer_retro(ende):
    """Der Code einer Retro aus dem Ende ihrer Sitzung."""
    code = next((z["code"] for z in laden()["retro"] if z["ende"] == ende), None)
    if code is None:
        raise kern.Verweigert("abschlusscode_unbekannt", ende=ende)
    return code
