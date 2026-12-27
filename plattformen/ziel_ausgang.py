"""S-611 (G-30, Z-40 k9): Ein Ziel mit offenem Muss nach seiner Planung bekommt einen Ausgang mit Frist.

Abgeleitet, kein Status: Ziel „offen nach Planung“ (`planung.offen_nach_planung`) mit mindestens einem offenen Muss (`backlog._muss_offen`). Ausgänge sind die drei
bestehenden Verben des Menschen: nachplanen, abnehmen mit `--trotz`, verwerfen. Dieses Modul gibt niemandem ein Recht und entscheidet nichts.
Die Frist zählt ab dem Abschluss der Planung. Ihr Wert (Minuten) gehört dem Gründer und steht in `platforms.ziel_ausgang_frist_min`; ohne Wert oder mit einem
ungültigen Wert gibt es keine Frist, `lesen` zeigt das offen (`frist_ohne_wert`), und es läuft keine Eskalation. Mit Wert meldet der Takt nach Ablauf einmal je
(Ziel, Planung) an MELDEN, die Empfänger der Meldung beim Abschluss (`planung._abschluss_melden`). Marke `retro_ausgang:<Z-n>:<PL-n>` in takt_versuche,
mit gemeldet 0: Sie merkt sich nur die Meldung und ist keine gemeldete Sperre (`backlog.gemeldet_aktuell`).
S-613 (N-12 Teil 2, Z-40 k9): ebenso ein Feature mit dauerhaft unerfülltem Muss, statt Stillstand. Dauerhaft heißt: Das Feature ist bereit, keine Story darunter
ist offen (alle abgenommen oder verworfen), und die Feature-Abnahme hält ein nicht erfülltes Muss (`backlog.feature_muss_nicht_erfuellt`, dieselbe Regel wie
`kriterium_nicht_erfuellt`). Ausgänge sind die bestehenden Wege: eine Story nachplanen (T-PO, E-PO) oder verwerfen (nur ein Mensch). Die Frist zählt ab
`seit`, dem jüngsten Zeitpunkt aus dem Ende der Stories und den haltenden Ergebnissen; eine nachgeplante Story beendet den Ausgang, ihr Ende beginnt einen
neuen. Ihr Wert (Minuten) gehört dem Gründer und steht in `platforms.feature_ausgang_frist_min`, ausgeliefert ohne Wert. Mit Wert meldet der Takt den Ablauf
einmal je (Feature, seit) an MELDEN und den E-PO der Einheit, Marke `retro_ausgang:<F-n>:<seit>` wie oben, Nachweis `feature.ausgang_frist`.
Checked by: `stand`, `pruefen`, `feature_stand`, `feature_pruefen`, die Marke in `takt.BLEIBEN`; tests/test_c_k9_retro.py."""
from datetime import timedelta

import ergebnisse
import fristuhr
import kern

SCHLUESSEL = "ziel_ausgang_frist_min"
MARKE = "retro_ausgang:"  # mit `retro_`, damit `./firma start` sie behält
AUSGAENGE = ("nachplanen", "trotz_abnehmen", "verwerfen")
MELDEN = ("gruender", kern.STAB_AGENT)
FEATURE_SCHLUESSEL = "feature_ausgang_frist_min"  # S-613: Wert des Gründers, ausgeliefert ohne
FEATURE_AUSGAENGE = ("nachplanen", "verwerfen")


def _minuten(wert):
    return wert if isinstance(wert, int) and not isinstance(wert, bool) and wert > 0 else None


def frist_min(m):
    """Der Wert des Gründers in Minuten, None ohne gültigen Wert."""
    return _minuten((m.get("platforms") or {}).get(SCHLUESSEL))


def feature_frist_min(m):
    """S-613: Der Wert des Gründers für Features in Minuten, None ohne gültigen Wert."""
    return _minuten((m.get("platforms") or {}).get(FEATURE_SCHLUESSEL))


def stand(db, ziel, m):
    """Der Ausgang eines Ziels: {planung, muss_offen, ausgaenge, frist, ueberfaellig, code}, None, wenn das Ziel nicht offen nach Planung ist oder kein Muss fehlt."""
    import backlog  # spät: backlog braucht dieses Modul
    import planung
    offen = planung.offen_nach_planung(db, ziel=ziel)
    muss = [k["kriterium"] for k in backlog._muss_offen(db, ziel)] if offen else []
    if not muss:
        return None
    minuten = frist_min(m)
    aus = {"planung": offen[0]["planung"], "muss_offen": muss, "ausgaenge": list(AUSGAENGE), "frist": "", "ueberfaellig": False, "code": "frist_ohne_wert"}
    if minuten is not None:
        ab = db.execute("SELECT geaendert FROM planungen WHERE id = ?", (aus["planung"],)).fetchone()["geaendert"]
        ende = kern.zeit_lesen(ab) + timedelta(minutes=minuten + fristuhr.ruhe_min(db, ab, kern.jetzt(), ziel))  # S-599
        aus.update({"frist": ende.isoformat(timespec="seconds"), "ueberfaellig": kern.jetzt() >= ende, "code": "frist_laeuft"})
        if aus["ueberfaellig"]:
            aus["code"] = "frist_abgelaufen"
    return aus


def pruefen(m):
    """Je Durchgang des Takts: meldet jede abgelaufene Frist einmal. Liefert die gemeldeten Ziele."""
    import bus
    import planung
    if frist_min(m) is None:
        return []
    gemeldet = []
    with kern.transaktion() as db:
        for z in planung.offen_nach_planung(db):
            schluessel = f"{MARKE}{z['ziel']}:{z['planung']}"
            aus = stand(db, z["ziel"], m)
            if aus is None or not aus["ueberfaellig"] or db.execute("SELECT 1 FROM takt_versuche WHERE schluessel = ?", (schluessel,)).fetchone():
                continue
            db.execute("INSERT INTO takt_versuche (schluessel, zustand, anzahl, gemeldet) VALUES (?, ?, 1, 0)", (schluessel, kern.jetzt_iso()))
            text = (f"Ziel {z['ziel']} ist seit Planung {z['planung']} ohne Ausgang, die Frist {aus['frist']} ist abgelaufen. Offenes Muss: "
                    f"{', '.join(aus['muss_offen'])}. Nachplanen, mit --trotz abnehmen oder verwerfen entscheidet nur ein Mensch.")
            for an in MELDEN:
                bus.systemnachricht(db, "takt", an, bus.meldung_code(an), z["ziel"], text)
            kern.nachweis("ziel.ausgang_frist", {"id": z["ziel"], "planung": z["planung"], "frist": aus["frist"], "an": list(MELDEN)}, akteur="takt", db=db)
            gemeldet.append(z["ziel"])
    return gemeldet


# --- S-613 (N-12 Teil 2): Feature mit dauerhaft unerfülltem Muss ---------------------------------------------------------------------------------------

def feature_stand(db, feature_id, m):
    """Der Ausgang eines Features: {feature, seit, muss_offen, ausgaenge, frist, ueberfaellig, code}, None, wenn das Feature nicht bereit ist, eine Story
    darunter offen ist oder kein Muss die Abnahme hält. Liest nur."""
    import backlog  # spät: backlog braucht dieses Modul
    import planung
    feature = db.execute("SELECT id, ebene, status, geaendert FROM eintraege WHERE id = ?", (feature_id,)).fetchone()
    if feature is None or feature["ebene"] != "feature" or feature["status"] != "bereit":
        return None
    stories = db.execute("SELECT status, geaendert FROM eintraege WHERE parent = ? AND ebene = 'story'", (feature_id,)).fetchall()
    if any(s["status"] not in planung.ENDE for s in stories):
        return None
    muss = backlog.feature_muss_nicht_erfuellt(db, feature_id)
    if not muss:
        return None
    zeiten = [s["geaendert"] for s in stories if s["geaendert"]]
    for kriterium in muss:
        eintrag, _, schluessel = kriterium.rpartition(":")
        ts = ergebnisse.ergebnisse_aktuell(db, eintrag).get(schluessel, {}).get("ts")
        if ts:
            zeiten.append(ts)
    seit = max((kern.zeit_lesen(z) for z in zeiten), default=None) or kern.zeit_lesen(feature["geaendert"])
    aus = {"feature": feature_id, "seit": seit.isoformat(timespec="seconds"), "muss_offen": muss, "ausgaenge": list(FEATURE_AUSGAENGE), "frist": "",
           "ueberfaellig": False, "code": "frist_ohne_wert"}
    minuten = feature_frist_min(m)
    if minuten is not None:
        ende = seit + timedelta(minutes=minuten + fristuhr.ruhe_min(db, seit, kern.jetzt(), feature_id))  # wie S-599
        aus.update({"frist": ende.isoformat(timespec="seconds"), "ueberfaellig": kern.jetzt() >= ende, "code": "frist_laeuft"})
        if aus["ueberfaellig"]:
            aus["code"] = "frist_abgelaufen"
    return aus


def feature_pruefen(m):
    """Je Durchgang des Takts: meldet jede abgelaufene Frist eines Features einmal je (Feature, seit). Die Frist entscheidet nichts. Liefert die Features."""
    import bus
    import planung
    if feature_frist_min(m) is None:
        return []
    gemeldet = []
    with kern.transaktion() as db:
        for zeile in db.execute("SELECT id, einheit FROM eintraege WHERE ebene = 'feature' AND status = 'bereit' ORDER BY rowid").fetchall():
            aus = feature_stand(db, zeile["id"], m)
            if aus is None or not aus["ueberfaellig"]:
                continue
            schluessel = f"{MARKE}{zeile['id']}:{aus['seit']}"
            if db.execute("SELECT 1 FROM takt_versuche WHERE schluessel = ?", (schluessel,)).fetchone():
                continue
            db.execute("INSERT INTO takt_versuche (schluessel, zustand, anzahl, gemeldet) VALUES (?, ?, 1, 0)", (schluessel, kern.jetzt_iso()))
            e_po = planung.einheiten(m).get(zeile["einheit"] or "")
            an = list(dict.fromkeys([*MELDEN, *([e_po] if e_po else [])]))
            text = (f"Feature {zeile['id']} hat seit {aus['seit']} keine offene Story mehr, und ein Muss hält die Abnahme: {', '.join(aus['muss_offen'])}. "
                    f"Die Frist {aus['frist']} ist abgelaufen. Ausgänge: eine Story nachplanen (T-PO, E-PO) oder verwerfen (nur ein Mensch). "
                    "Die Frist entscheidet nichts.")
            for empfaenger in an:
                bus.systemnachricht(db, "takt", empfaenger, bus.meldung_code(empfaenger), zeile["id"], text)
            kern.nachweis("feature.ausgang_frist", {"id": zeile["id"], "seit": aus["seit"], "frist": aus["frist"], "an": an}, akteur="takt", db=db)
            gemeldet.append(zeile["id"])
    return gemeldet
