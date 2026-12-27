"""S-564 (G-52, R-P2-3): Runden der Schleifen von P2 nach dem Konsequenzmodell, je Stufe und Gegenstand (Einheit bzw. Team).

Zwei Stufen: `pruefung` (Prüfen und Validieren der ersten Fassung) und `refinement` (nach der Barriere). Eine Runde ist gescheitert, wenn das Prüfmodell sie
nicht bestehen lässt (je Paket einmal) oder der PO im Refinement meldet, dass etwas nicht umsetzbar ist. Runde 1 und 2 laufen aus eigener Kraft. Runde 3 beginnt
erst mit einem Impuls von außen, Runde 4 erst mit einem weiteren, der die andere Systematik nennt (`runde_ohne_impuls`). Scheitert auch Runde 4, eskaliert die
Plattform und es gibt keine weitere (`runden_erschoepft`); dann hilft nur ein Impuls des Gründers, er beginnt P2 von vorn. Den Impuls gibt der Stab (Einheit)
bzw. der E-PO (Team). Nur das Werkzeug `p2_werkzeuge.p2_impuls_geben` ruft `impuls_geben` bzw. `impuls_eintragen` auf, hinter seinem Schalter, ausgeliefert aus;
den Impuls des E-PO an ein Team trägt es erst ein, wenn der E-AM ihn zum selben Text bestätigt hat (S-564, E2). Checked by: tests/test_c_k1_p2.py,
tests/test_s564_rechte.py.
"""
import bus
import eskalation
import kern
import p2

STUFEN = ("pruefung", "refinement")
SELBST = 2  # Richtung Gründer: zwei Schleifen aus eigener Kraft
HOECHSTENS = 4


def stufe(db, kennung, ebene, bezug):
    import planung
    return "refinement" if planung._marke(db, kennung, p2.MARKE[ebene], bezug) else "pruefung"


def gescheitert(db, kennung, ebene, bezug, name):
    return db.execute("SELECT COUNT(*) FROM p2_runden WHERE planung = ? AND ebene = ? AND bezug = ? AND stufe = ?", (kennung, ebene, bezug, name)).fetchone()[0]


def _impulse(db, kennung, ebene, bezug, name):
    return db.execute("SELECT COUNT(*) FROM p2_runden_impulse WHERE planung = ? AND ebene = ? AND bezug = ? AND stufe = ?", (kennung, ebene, bezug, name)).fetchone()[0]


def sperre(db, kennung, ebene, bezug):
    """Warum in der laufenden Stufe keine weitere Runde beginnt; leer: sie darf."""
    name = stufe(db, kennung, ebene, bezug)
    runden = gescheitert(db, kennung, ebene, bezug, name)
    if runden >= HOECHSTENS:
        return "runden_erschoepft"
    return "runde_ohne_impuls" if _impulse(db, kennung, ebene, bezug, name) < runden + 1 - SELBST else ""


def frist_beginn(db, kennung, ebene, bezug, beginn):
    """S-574 (D-2): Die Frist gilt je Runde und beginnt mit deren Auftrag: der Beginn der Barriere oder, wenn später, die letzte gescheiterte Runde oder der letzte
    Impuls der ersten Fassung."""
    zeiten = [z[0] for tabelle in ("p2_runden", "p2_runden_impulse") for z in db.execute(
        f"SELECT ts FROM {tabelle} WHERE planung = ? AND ebene = ? AND bezug = ? AND stufe = ?", (kennung, ebene, bezug, STUFEN[0]))]
    return max([beginn, *zeiten], key=kern.zeit_lesen)


def pruefen(db, planung_zeile, ebene, bezug):
    grund = sperre(db, planung_zeile["id"], ebene, bezug) if p2.gilt(db, planung_zeile) else ""
    if grund:
        raise kern.Verweigert(grund, ebene=ebene, bezug=bezug)


def _geber(ebene, bezug, m):
    import planung
    return kern.STAB_AGENT if ebene == "einheit" else planung.einheiten(m).get(m["teams"].get(bezug, {}).get("unit"))


def scheitert(db, planung_zeile, ebene, bezug, anlass, m):
    """Zählt eine gescheiterte Runde, je Anlass (Paket oder Halt) einmal. Vor Runde 3 und 4 bekommt der Impulsgeber einen Auftrag, nach Runde 4 geht eine
    Eskalation hinaus: Feature-Ebene an den Gründer, Story-Ebene an den E-PO. Zählt nur in der Phase der Ebene."""
    if planung_zeile["status"] != {"einheit": "einheiten", "team": "teams"}[ebene]:
        return
    kennung, name = planung_zeile["id"], stufe(db, planung_zeile["id"], ebene, bezug)
    if db.execute("INSERT OR IGNORE INTO p2_runden (planung, ebene, bezug, stufe, anlass, ts) VALUES (?, ?, ?, ?, ?, ?)",
                  (kennung, ebene, bezug, name, anlass, kern.jetzt_iso())).rowcount == 0:
        return
    runden = gescheitert(db, kennung, ebene, bezug, name)
    geber = _geber(ebene, bezug, m)
    if runden >= HOECHSTENS:
        an = "gruender" if ebene == "einheit" else geber
        # S-574 (D-2): Ist sie wegen der Frist schon bei ihm, gehört der Grund zu ihr und kommt als Auftrag, nicht als zweite Eskalation.
        # Ohne E-PO ist sie ohne Empfänger offen, und `uebernehmen` trägt niemanden still nach. Nur in der ersten Fassung bekommt sie ein späterer E-PO, mit der
        # Nachricht der Frist, die den Grund nicht nennt. Im Refinement läuft keine Frist, sie erreicht ihn nicht (OFFEN W6-T5).
        text = f"Planung {kennung}: {bezug} ist in der Stufe {name} auch in Runde {runden} gescheitert. Eine weitere Runde gibt es nicht."
        eskaliert, neu = eskalation.aufnehmen(db, f"{kennung}:{bezug}", "runden_erschoepft", an or "", runden)
        if neu:
            bus.plattform_senden(db, "planung", an, "escalation.raise", kennung, text, stufe=None)
        elif an:  # als Auftrag: Die erste Nachricht kann längst beantwortet sein, der neue Grund braucht eine Entscheidung
            bus.plattform_senden(db, "planung", an, bus.AUFTRAG, kennung, f"Zur offenen Eskalation {eskaliert}: {text}")
    elif runden >= SELBST and geber:
        bus.plattform_senden(db, "planung", geber, bus.AUFTRAG, kennung,
                             f"Planung {kennung}: {bezug} ist in der Stufe {name} {runden}-mal gescheitert. Runde {runden + 1} beginnt erst mit deinem Impuls"
                             + (", er nennt eine andere Systematik." if runden + 1 == HOECHSTENS else "."))
    kern.nachweis("planung.p2_runde", {"planung": kennung, "ebene": ebene, "bezug": bezug, "stufe": name, "gescheitert": runden, "anlass": anlass}, db=db)


def uebernehmen(db, kennung, ebene, bezug, m):
    """S-574: Waren die Runden der ersten Fassung schon vor dem Einspielen erschöpft, ist die Eskalation gesendet; sie wird nur noch als offen geführt."""
    an = "gruender" if ebene == "einheit" else _geber(ebene, bezug, m)
    if an and gescheitert(db, kennung, ebene, bezug, STUFEN[0]) >= HOECHSTENS and eskalation.offen(db, f"{kennung}:{bezug}") is None:
        eskalation.aufnehmen(db, f"{kennung}:{bezug}", "runden_erschoepft", an, HOECHSTENS)


def impuls_pruefen(db, planung_id, ebene, bezug, wer, m):
    """Die Prüfungen eines Impulses von `wer`, ohne zu schreiben: (Stufe, Runde), die er beginnen ließe. Weigert p2_ausgeschaltet, planung_nicht_offen,
    bezug_unbekannt, nur_eskalationsstelle, impuls_nicht_faellig. S-564 (E2): `p2_werkzeuge` prüft damit auch den Vorschlag des E-PO an ein Team."""
    import planung
    plan = planung._planung(db, planung_id)
    if not p2.gilt(db, plan):
        raise kern.Verweigert("p2_ausgeschaltet")
    if plan["status"] not in planung.OFFEN:
        raise kern.Verweigert("planung_nicht_offen", status=plan["status"])
    phase = "einheit" if plan["status"] == "einheiten" else "team"
    namen = list(planung.einheiten_der_planung(db, planung_id, m)) if phase == "einheit" else planung._teams_der_planung(db, planung_id)
    if ebene != phase or bezug not in namen:
        raise kern.Verweigert("bezug_unbekannt", ebene=ebene, bezug=bezug)
    if wer is None or wer != _geber(ebene, bezug, m):
        raise kern.Verweigert("nur_eskalationsstelle")
    if sperre(db, planung_id, ebene, bezug) != "runde_ohne_impuls":
        raise kern.Verweigert("impuls_nicht_faellig")
    name = stufe(db, planung_id, ebene, bezug)
    return name, gescheitert(db, planung_id, ebene, bezug, name) + 1


def impuls_eintragen(db, planung_id, ebene, bezug, text, wer, m, bestaetigt=""):
    """Prüft wie `impuls_pruefen` und trägt den Impuls von `wer` ein; ab dann darf die nächste Runde beginnen. `bestaetigt`: der E-AM, der den Impuls des
    E-PO an ein Team zum selben Text bestätigt hat (S-564, E2), steht dann im Nachweis."""
    name, runde = impuls_pruefen(db, planung_id, ebene, bezug, wer, m)
    kennung = kern.neue_id(db, "PI")
    db.execute("INSERT INTO p2_runden_impulse (id, planung, ebene, bezug, stufe, runde, text, von, ts) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
               (kennung, planung_id, ebene, bezug, name, runde, text, wer, kern.jetzt_iso()))
    daten = {"id": kennung, "planung": planung_id, "ebene": ebene, "bezug": bezug, "stufe": name, "runde": runde}
    kern.nachweis("planung.p2_impuls", {**daten, "bestaetigt": bestaetigt} if bestaetigt else daten, db=db)
    return {"id": kennung, "runde": runde}


@kern.antwortet
def impuls_geben(planung_id, ebene, bezug, text):
    """Der Impuls von außen vor Runde 3, die andere Systematik vor Runde 4. Weigert p2_ausgeschaltet, planung_nicht_offen, bezug_unbekannt,
    nur_eskalationsstelle, impuls_nicht_faellig. Das Werkzeug `p2_werkzeuge.p2_impuls_geben` ruft das nur für die Ebene einheit; auf der Ebene team verlangt
    es die Bestätigung des E-AM (E2)."""
    m = kern.modell()
    wer = kern.ich(m)["id"]
    kern.pflicht(text=text)
    with kern.transaktion() as db:
        return impuls_eintragen(db, planung_id, ebene, bezug, text, wer, m)
