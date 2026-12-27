"""Der Hash der Fähigkeiten-Tabelle (S-466; H-k10-Regel, H-k10-Wert, Q-Begriff-Vorb; Z-38 A-k10). Nur lesend.

`block_hash` rechnet über den Markdown-Tabellenblock, nicht über die Bytes von `model/k10-faehigkeiten.yaml`: von der Kopfzeile `| Fähigkeit |` mit Trennzeile
bis zur letzten zusammenhängenden `|`-Zeile; UTF-8; Zeilen mit LF verbunden, kein LF am Ende; Leerzeichen am Zeilenende entfernt; CRLF als LF. Der Referenzwert
`k10_hash` steht im `gegenstand` der Zielfreigabe. Ihn setzt der Gründer, dieses Modul nie.
Vorbereitungsschritt zur Planung: ein Außenschritt werkzeug des Architekten vor dem Planantrag, der eine Infrastrukturlücke schließt (`ausfuehrbarkeit`).
S-557: `bloecke` liefert alle Blöcke zu einer Kopfzeile; mit `| Inventar |` rechnet `zielrunden.k2_block_hash` dieselbe Regel für k2.
Checked by: tests/test_k10.py, tests/test_b_k10_p1_teile.py.
"""
import hashlib
import json

import ausfuehrbarkeit
import kern

KOPF = ("Fähigkeit", "Erkennung im argv der Prüfbefehle", "Zuordnung eines Eintrags in `permission_denials`", "Ersatzweg")
KOPF_ANFANG = "| Fähigkeit |"
REFERENZ_FEHLT = "Referenz fehlt (Gründer setzt)"


def bloecke(text, kopf=KOPF_ANFANG):
    """Alle normalisierten Tabellenblöcke des Texts, die mit einer Zeile `kopf` und einer Trennzeile beginnen, in der Reihenfolge im Text. S-557: dieselbe
    Hash-Regel gilt für den k2-Block (`zielrunden.K2_KOPF`)."""
    zeilen = [z.rstrip(" ") for z in text.replace("\r\n", "\n").split("\n")]  # nur Leerzeichen: Tab, geschütztes Leerzeichen und CR ändern den Wert
    gefunden = []
    for i, zeile in enumerate(zeilen):
        if zeile.startswith(kopf) and zeilen[i + 1:i + 2] and zeilen[i + 1].startswith("|") and not set(zeilen[i + 1]) - set("|-: "):
            ende = i
            while ende < len(zeilen) and zeilen[ende].startswith("|"):
                ende += 1
            gefunden.append("\n".join(zeilen[i:ende]))
    return gefunden


def tabellenblock(text):
    """Der normalisierte Tabellenblock aus dem Text, der erste mit der Kopfzeile. Ohne Kopfzeile mit Trennzeile: `k10_block_fehlt`."""
    gefunden = bloecke(text)
    if not gefunden:
        raise kern.Verweigert("k10_block_fehlt")
    return gefunden[0]


def block_hash(text):
    return hashlib.sha256(tabellenblock(text).encode("utf-8")).hexdigest()


def block_aus_modell():
    """Der Tabellenblock, erzeugt aus `model/k10-faehigkeiten.yaml`."""
    zeilen = [KOPF, *([z[s] for s in ausfuehrbarkeit.SPALTEN] for z in ausfuehrbarkeit.tabelle())]
    text = [f"| {' | '.join(z)} |" for z in zeilen]
    return "\n".join([text[0], "|" + "---|" * len(KOPF), *text[1:]])


def hash_rechnen():
    """S-559 (B-k10): der `k10_hash`, aus `model/k10-faehigkeiten.yaml` neu gerechnet, nie gelesen. Ohne gültige Tabelle `k10_tabelle_ungueltig`."""
    return block_hash(block_aus_modell())


def vergleich(gegenstand):
    """Vergleicht den Wert der Tabelle aus `model/k10-faehigkeiten.yaml` mit `k10_hash` im `gegenstand` (dict oder JSON-Text): {gleich, gerechnet, grund}. Fehlt
    die Referenz, nie gleich."""
    if isinstance(gegenstand, str):
        try:
            gegenstand = json.loads(gegenstand)
        except ValueError:
            gegenstand = None
    referenz = gegenstand.get("k10_hash") if isinstance(gegenstand, dict) else None
    gerechnet = hash_rechnen()
    if not isinstance(referenz, str) or not referenz.strip():
        return {"gleich": False, "gerechnet": gerechnet, "grund": REFERENZ_FEHLT}
    gleich = referenz == gerechnet
    return {"gleich": gleich, "gerechnet": gerechnet, "grund": "" if gleich else "k10_hash_abweichend"}


def pruefen(gegenstand):
    """Verweigert `k10_hash_abweichend` oder `k10_referenz_fehlt`, sonst der gerechnete Wert."""
    ergebnis = vergleich(gegenstand)
    if not ergebnis["gleich"]:
        fehlt = ergebnis["grund"] == REFERENZ_FEHLT
        raise kern.Verweigert("k10_referenz_fehlt" if fehlt else "k10_hash_abweichend", meldung=ergebnis["grund"], gerechnet=ergebnis["gerechnet"])
    return ergebnis["gerechnet"]
