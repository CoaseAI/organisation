"""S-418 (G-12 Teil, H-42 Teil, Z-38 A-k17): Wer wann geweckt wird, steht als Tabelle `wecken` in model/platforms.yaml. Der Takt wendet sie an; hier steht nur,
was der Code je Regel kann. Je Zeile: `id` (die Weckregel), `wer` (ein Wert aus REGELN[id]), `wann` (der Anlass im Klartext), `weckt` (true oder false), bei
feature_leer_* `ab_durchgang`, bei eingang* `decken`. Fail-closed: Ohne genau eine gültige Zeile weckt der Takt für die Regel niemanden und nennt den Grund unter
`uebersprungen`. LR30 (operator/uebergabe/linter/lint_model.py) meldet eine Weckregel ohne Zeile. Checked by: tests/test_weckregeln.py.

S-461 (G-11, H-36, GC-Z05): die Weckbremse. Jede Zeile einer Regel, die an einer Story weckt (BREMSE_REGELN), trägt `bremse: {hoechstens: N, fenster_minuten: T}`:
höchstens N Weckrufe je T Minuten je Story und Agent ohne neuen Commit oder Bericht. Der Zähler steht in `takt_versuche` als `weckbremse:<Story>:<Agent>`
(zustand: die Zeitpunkte als JSON, gemeldet: der Fall ist gemeldet). Ein Weckruf zählt vor dem Start des Laufs, damit ein Commit oder Bericht aus dem Lauf ihn
löscht; startet kein Lauf, nimmt `zuruecknehmen` ihn zurück. `commit_erstellen` und ein angenommener oder abgegebener Bericht löschen die Zeilen der Story
(`bremse_loesen`). Die Bremse gilt zusätzlich zum Halt nach `takt.MAX_VERSUCHE` und ersetzt ihn nicht. Checked by: tests/test_weckbremse.py."""

import json
from datetime import timedelta

import kern

BREMSE_MARKE = "weckbremse:"
BREMSE_REGELN = ("umsetzung", "umsetzung_weiter", "fachreview", "team_pruefung", "aussen_pruefung", "abnahme", "retry")  # sie wecken an einer Story
BREMSE_FELDER = ("hoechstens", "fenster_minuten")

# Je Weckregel die Empfänger, die der Code wählen kann; der erste ist der Wert der ausgelieferten Tabelle. Mehr als einen gibt es nur bei einem Sitz des Teams.
REGELN = {
    "sitzung": ("teilnehmer",),
    "planung_einheit": ("e_po",),
    "planung_korrektur": ("e_po",),
    "planung_team": ("t_po",),
    "planung_nachplanen": ("t_po",),
    "planung_vorlage": ("stab",),
    "nachbestellung": ("bestellter_t_po",),
    "feature_abnahme": ("e_po",),
    "umsetzung": ("freier_t_ut",),
    "umsetzung_weiter": ("claim_inhaber",),
    "fachreview": ("fachpruefer",),
    "team_pruefung": ("t_am", "t_po"),
    "aussen_pruefung": ("pruefzelle",),
    "abnahme": ("t_po", "t_am"),
    "feature_leer_tpo": ("t_po",),
    "feature_leer_epo": ("e_po",),
    "stichtag": ("entscheider",),
    "eingang": ("empfaenger",),
    "eingang_stab": ("empfaenger",),
    "go_pruefung": ("stab",),
    "systemblick": ("e_am",),
    "zielblick": ("e_po",),
    "retry": ("lauf_agent",),
    "adhoc": ("empfaenger",),  # S-592 (G-12 Teil C-E2)
    "p2_beitrag": ("beitragender",),  # S-864 (Z-44 P2): der Beitragende mit fehlendem Rollenbeitrag; ohne Schalter `beitraege` und P2 an ist `p2_werkzeuge.wecken` leer
    "planpruefer_bericht": ("planpruefer",),  # S-485: erteilte Identität des Planprüfers; ohne Schalter des Gründers ist `planpruefung.wecken` leer
}
SITZE = {"t_po": "po_agent", "t_am": "teamcoach_agent"}  # Feld im Team je wählbarem Sitz
DECKEN = ("auto", "ask")  # `decke` geht nur an Menschen und weckt nie
# Arbeit des Takts ohne Modell: Sie weckt niemanden und braucht keine Zeile. `sitzung` fehlt hier, sie weckt ihre Teilnehmer.
OHNE_WECKEN = ("prueflauf", "integration", "einarbeiten", "zustimmungslauf", "messlauf")


def zeile(m, regel):
    """Die eine Zeile der Regel, None ohne oder mit mehr als einer."""
    tabelle = m.get("platforms", {}).get("wecken")
    treffer = [z for z in tabelle if isinstance(z, dict) and z.get("id") == regel] if isinstance(tabelle, list) else []
    return treffer[0] if len(treffer) == 1 else None


def hindernis(m, regel):
    """Warum die Regel nicht weckt, oder None."""
    z = zeile(m, regel)
    if z is None or regel not in REGELN:
        return "weckregel_ohne_zeile"
    if z.get("weckt") is False:
        return "weckregel_aus"
    if z.get("weckt") is not True:
        return "weckregel_ungueltig"
    if z.get("wer") not in REGELN[regel]:
        return "weckregel_wer_unbekannt"
    if regel.startswith("feature_leer_") and ab_durchgang(m, regel) is None:
        return "weckregel_ungueltig"
    if regel.startswith("eingang") and decken(m, regel) is None:
        return "weckregel_ungueltig"
    if regel in BREMSE_REGELN and bremse(m, regel) is None:
        return "weckregel_ungueltig"
    return None


def bremse(m, regel):
    """(N, T in Minuten) der Zeile; None, wenn sie nicht genau beide Felder als ganze Zahlen ab 1 nennt."""
    wert = (zeile(m, regel) or {}).get("bremse")
    if not isinstance(wert, dict) or set(wert) != set(BREMSE_FELDER) or not all(type(wert[f]) is int and wert[f] >= 1 for f in BREMSE_FELDER):
        return None
    return wert["hoechstens"], wert["fenster_minuten"]


def _bremse_schluessel(eintrag):
    """Zeile des Weckzählers zu einer Arbeit, None, wenn die Bremse für sie nicht gilt."""
    if not eintrag.get("story") or not eintrag.get("agent") or regel_von(eintrag) not in BREMSE_REGELN:
        return None
    return f"{BREMSE_MARKE}{eintrag['story']}:{eintrag['agent']}"


def _rufe(db, schluessel, fenster_minuten):
    """(Zeitpunkte jünger als das Fenster, gemeldet). Ein Weckruf, der genau T Minuten alt ist, ist abgelaufen."""
    zeile_ = db.execute("SELECT zustand, gemeldet FROM takt_versuche WHERE schluessel = ?", (schluessel,)).fetchone()
    if zeile_ is None:
        return [], 0
    grenze = kern.jetzt() - timedelta(minutes=fenster_minuten)
    return [t for t in json.loads(zeile_["zustand"] or "[]") if kern.zeit_lesen(t) > grenze], zeile_["gemeldet"]


def _schreiben(db, schluessel, rufe, gemeldet):
    db.execute("INSERT OR REPLACE INTO takt_versuche (schluessel, zustand, anzahl, gemeldet) VALUES (?, ?, ?, ?)",
               (schluessel, json.dumps(rufe), len(rufe), gemeldet))


def _laengstes_fenster(m):
    """Gespeichert wird so lange, wie das längste Fenster der Tabelle reicht: Eine Regel mit kurzem T darf einer mit langem nichts wegschneiden."""
    return max((werte[1] for werte in (bremse(m, r) for r in BREMSE_REGELN) if werte), default=0)


def gebremst(db, m, eintrag, vorgemerkt=0):
    """None oder {schluessel, rufe, hoechstens, fenster_minuten, gemeldet}: Ein weiterer Weckruf läge über der Bremse seiner Zeile. `vorgemerkt`: Weckrufe
    derselben Story und desselben Agenten, die dieser Durchgang schon zum Start vorgesehen hat. Liest nur."""
    schluessel, werte = _bremse_schluessel(eintrag), None
    if schluessel:
        werte = bremse(m, regel_von(eintrag))
    if werte is None:  # ohne gültige Zeile hat `anwenden` die Arbeit schon angehalten
        return None
    rufe, gemeldet = _rufe(db, schluessel, werte[1])
    if len(rufe) + vorgemerkt < werte[0]:
        return None
    return {"schluessel": schluessel, "rufe": len(rufe) + vorgemerkt, "hoechstens": werte[0], "fenster_minuten": werte[1], "gemeldet": bool(gemeldet)}


def als_gemeldet(db, schluessel):
    db.execute("UPDATE takt_versuche SET gemeldet = 1 WHERE schluessel = ?", (schluessel,))


def an_der_story_gebremst(db, m, story, agent):
    """O165r (k5): Hält die Weckbremse `agent` an `story`, gleich durch welche Regel? Ja, sobald eine Regel aus BREMSE_REGELN mit gültiger Bremse in ihrem
    Fenster so viele Weckrufe dieser Story und dieses Agenten sieht, wie sie höchstens zulässt (wie `gebremst`, aber ohne Arbeit einer Bremsregel). Für den
    Weckruf von oben im Eingang (`bus.von_oben_wecken`), der selbst keine Bremsregel ist und keinen Weckruf zählt. Liest nur."""
    if not story or not agent:
        return False
    schluessel = f"{BREMSE_MARKE}{story}:{agent}"
    for regel in BREMSE_REGELN:
        werte = bremse(m, regel)
        if werte is not None and len(_rufe(db, schluessel, werte[1])[0]) >= werte[0]:
            return True
    return False


def vormerken(m, eintrag):
    """Zählt den Weckruf vor dem Start des Laufs. Liefert den Zeitpunkt für `zuruecknehmen`, None ohne Bremse."""
    schluessel = _bremse_schluessel(eintrag)
    if schluessel is None:
        return None
    jetzt = kern.jetzt_iso()
    with kern.transaktion() as db:
        rufe, gemeldet = _rufe(db, schluessel, _laengstes_fenster(m))
        _schreiben(db, schluessel, [*rufe, jetzt], gemeldet)
    return jetzt


def zuruecknehmen(eintrag, zeitpunkt):
    """Es startete kein Lauf: Das war kein Weckruf. Hat inzwischen ein Commit oder Bericht die Zeile gelöscht, bleibt sie weg."""
    if zeitpunkt is None:
        return
    schluessel = _bremse_schluessel(eintrag)
    with kern.transaktion() as db:
        zeile_ = db.execute("SELECT zustand, gemeldet FROM takt_versuche WHERE schluessel = ?", (schluessel,)).fetchone()
        rufe = json.loads(zeile_["zustand"] or "[]") if zeile_ else []
        if zeitpunkt in rufe:
            rufe.remove(zeitpunkt)
            _schreiben(db, schluessel, rufe, zeile_["gemeldet"])


def bremse_loesen(db, story):
    """Neuer Commit oder Bericht an der Story: Wecken ist für jeden Agenten wieder erlaubt, und der nächste Halt der Bremse ist ein neuer Fall."""
    anfang = f"{BREMSE_MARKE}{story}:"
    db.execute("DELETE FROM takt_versuche WHERE substr(schluessel, 1, ?) = ?", (len(anfang), anfang))


def sitz(m, team, regel):
    """Der Agent auf dem Sitz des Teams, den die Zeile nennt. Ohne gültige Zeile der ausgelieferte Sitz; `anwenden` hält die Arbeit dann ohnehin an."""
    wer = (zeile(m, regel) or {}).get("wer")
    return m["teams"][team][SITZE[wer if wer in REGELN[regel] else REGELN[regel][0]]]


def ab_durchgang(m, regel):
    """Ab wie vielen Durchgängen der Wache die Stufe weckt; None, wenn die Zeile keine ganze Zahl ab 1 nennt."""
    wert = (zeile(m, regel) or {}).get("ab_durchgang")
    return wert if type(wert) is int and wert >= 1 else None


def decken(m, regel):
    """Die Decken offener Nachrichten, für die der Eingang weckt; None, wenn die Zeile keine gültige Liste nennt."""
    wert = (zeile(m, regel) or {}).get("decken")
    gueltig = isinstance(wert, list) and wert and all(w in DECKEN for w in wert)
    return tuple(dict.fromkeys(wert)) if gueltig else None


# O165c (k4; Befunde O165b low k1b, O165r low): Die Ausnahme „Auftrags-Code von oben weckt den Eingang“ steht als Feld `auftrag_von_oben` an der Zeile
# `eingang` der Weck-Tabelle, nicht im Code: `decken` (für offene Nachrichten welcher Decke die Ausnahme gilt, aus DECKEN) und `wege` (die Hierarchie, aus
# AUFTRAG_WEGE: e_po_an_t_po vom E-PO an einen T-PO seiner Einheit, t_po_an_t_ut vom T-PO an einen T-UT seines Teams). Welche Codes Auftrags-Codes sind
# (`task.*`, die ein Agent senden darf), bestimmt `bus.auftrags_code`. Fehlt das Feld oder ist es ungültig, gibt es keine Ausnahme: Es weckt nur die Tabelle
# (fail-closed). Die Weckbremse (`an_der_story_gebremst`) gilt für jede Nachricht der Ausnahme, gleich welcher der genannten Decken. Checked by:
# tests/test_weckregeln.py (S165cAusnahme), tests/test_auftrag_an.py (S165cNegativImModell).
AUFTRAG_FELD = "auftrag_von_oben"
AUFTRAG_FELDER = ("decken", "wege")
AUFTRAG_REGEL = "eingang"  # an den Stab (eingang_stab) geht kein Auftrag von oben
WEG_VON_OBEN, WEG_IM_TEAM = "e_po_an_t_po", "t_po_an_t_ut"
AUFTRAG_WEGE = (WEG_VON_OBEN, WEG_IM_TEAM)


def auftrag_von_oben(m):
    """(Decken, Wege) der Ausnahme aus der Zeile `eingang`; None, wenn es keine gültige Zeile oder kein gültiges Feld gibt (genau `decken` und `wege`, je eine
    nicht leere Liste aus DECKEN bzw. AUFTRAG_WEGE). Liest nur das Modell."""
    wert = (zeile(m, AUFTRAG_REGEL) or {}).get(AUFTRAG_FELD)
    if not isinstance(wert, dict) or set(wert) != set(AUFTRAG_FELDER):
        return None
    decken_, wege = wert["decken"], wert["wege"]
    if not (isinstance(decken_, list) and decken_ and all(isinstance(w, str) and w in DECKEN for w in decken_)):
        return None
    if not (isinstance(wege, list) and wege and all(isinstance(w, str) and w in AUFTRAG_WEGE for w in wege)):
        return None
    return tuple(dict.fromkeys(decken_)), tuple(dict.fromkeys(wege))


def regel_von(eintrag):
    """Die Weckregel zu einer Arbeit des Takts. Eine Art, die REGELN nicht kennt, bleibt ihr eigener Name und hat damit keine Zeile."""
    art = eintrag["art"]
    if art == "umsetzung":
        return "umsetzung_weiter" if eintrag.get("zustand", "").startswith("weiter|") else "umsetzung"
    if art in ("eingang", "feature_leer"):
        return eintrag["lauf_art"]
    return art


def anwenden(m, arbeit):
    """(Arbeit, Übersprungen): lässt nur Arbeit durch, deren Weckregel weckt. Arbeit ohne Modell und Meldungen zu einem Halt (`steht`) wecken niemanden."""
    bleibt, aus = [], []
    for eintrag in arbeit:
        if eintrag["art"] in OHNE_WECKEN or eintrag.get("steht"):
            bleibt.append(eintrag)
            continue
        regel = regel_von(eintrag)
        grund = hindernis(m, regel)
        if grund:
            aus.append({"gegenstand": eintrag["gegenstand"], "grund": grund, "regel": regel})
        else:
            bleibt.append(eintrag)
    return bleibt, aus
