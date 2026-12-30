"""S-568 (D-8, R-P2-2, Z-40 k1): Meldet ein PO Einträge als nicht umsetzbar, hält die Plattform nur die Betroffenen an, nie die ganze Planung.

Betroffen ist, wer eskaliert, und wer über eine Kante direkt mit einem der eskalierten Einträge verbunden ist: je Einheit über `abhaengigkeiten`, je Team über
`story_vorgaenger`. Nur ihre Fertig-Marken fallen, nur sie laufen das Refinement erneut, die Marken der übrigen bleiben. Solange der Halt gilt, weigert jedes Verb,
mit dem die Betroffenen planen, mit `planung_angehalten` (anlegen, ändern, Kriterien, Kanten, Sprints, Schätzung, Beiträge, Vermutungen, Prüfbericht, fertig), eine
Sitzung trägt nichts ein, und es gibt weder Antrag noch Erteilung. Beenden kann ihn der Stab (Einheit) bzw. der E-PO (Team).

Nachbesserung S-568 (Befunde 1 und 3): Erreichbar sind beide Funktionen nur über die zwei MCP-Werkzeuge in der eigenen Liste `GESCHALTET`, nie in
`backlog.WERKZEUGE` oder `planung.WERKZEUGE`: `p2_halt_melden` ruft `nicht_umsetzbar` (E-PO in Phase B, T-PO in Phase C), `p2_halt_beenden` ruft
`halt_beenden` (Stab für die Einheit, E-PO für das Team). Wer darf, prüft das Verb gegen das Modell, nie die Eingabe; neue Rechte gibt es nicht. Beide prüfen
zuerst die Identität, dann den Schalter P2 des Gründers (`p2.eingeschaltet`, sonst `p2_ausgeschaltet`), dann die Zeile der Positivliste unter `backlog`
(`werkzeug_nicht_auf_positivliste`), danach gelten die Prüfungen des Verbs. Der Server bietet sie nur an (`angebot`), wenn P2 an ist und der Name auf der
Positivliste steht; diese Zeile setzt der Gründer beim Erteilen, sie wird nicht ausgeliefert. Ausgeliefert ist also keines erreichbar. Ist P2 aus, bleibt
nur das Beenden eines Halts, der noch anhält (Befund 2: Ausschalten nimmt das Melden, löst aber nicht über einen Impuls die ganze Planung). Checked by:
tests/test_c_k1_p2.py.
"""
import json

import bus
import detail
import eskalation
import kern
import p2
import p2_runden
import profile

GRUND = "nicht_umsetzbar"  # S-574: Grund der Eskalation; sie endet mit dem letzten Halt, den dieselbe Einheit bzw. dasselbe Team ausgelöst hat


def aktive(db, kennung, ebene=None, bezug=None):
    """Die laufenden Halte der Planung, wenn genannt nur die dieser Einheit bzw. dieses Teams."""
    zeilen = db.execute("SELECT * FROM p2_halte WHERE planung = ? AND ende = '' ORDER BY rowid", (kennung,)).fetchall()
    return [z for z in zeilen if ebene is None or (z["ebene"] == ebene and bezug in json.loads(z["betroffene"]))]


def sperren(db, kennung):
    return [f"planung_angehalten:{z['id']}" for z in aktive(db, kennung)]


def haelt(db, planung_zeile, ebene, bezug):
    """Die Halte, die diese Einheit bzw. dieses Team jetzt anhalten."""
    return aktive(db, planung_zeile["id"], ebene, bezug) if p2.gilt(db, planung_zeile) else []


def pruefen(db, planung_zeile, ebene, bezug):
    halte = haelt(db, planung_zeile, ebene, bezug)
    if halte:
        raise kern.Verweigert("planung_angehalten", halte=[z["id"] for z in halte], ersatz="Es geht weiter, sobald die Eskalation entschieden ist.")


def eintrag_pruefen(db, planung_zeile, eintrag):
    """Vor jeder Änderung an einem Feature in Phase B oder an einer Story in Phase C."""
    if planung_zeile["status"] == "einheiten" and eintrag["ebene"] == "feature":
        pruefen(db, planung_zeile, "einheit", eintrag["einheit"])
    elif planung_zeile["status"] == "teams" and eintrag["ebene"] == "story":
        pruefen(db, planung_zeile, "team", eintrag["team"])


def betroffene(db, kennung, ebene, bezug, ids, m):
    """Einheiten bzw. Teams der Planung, sortiert. Eine abgelehnte Anfrage ist keine Kante."""
    import planung
    if ebene == "einheit":
        kanten = db.execute("SELECT von_feature, auf_feature FROM abhaengigkeiten WHERE planung = ? AND status IN ('offen', 'angenommen')", (kennung,)).fetchall()
        feld, moeglich = "einheit", set(planung.einheiten_der_planung(db, kennung, m))
    else:
        kanten = db.execute("SELECT story, vorgaengerin FROM story_vorgaenger").fetchall()
        feld, moeglich = "team", set(planung._teams_der_planung(db, kennung))
    nachbarn = {n for von, auf in kanten for n in (von, auf) if von in ids or auf in ids}
    namen = {db.execute(f"SELECT {feld} FROM eintraege WHERE id = ?", (n,)).fetchone()[0] for n in nachbarn}
    return sorted({bezug} | (namen & moeglich))


@kern.antwortet
def nicht_umsetzbar(planung_id, eintraege, grund):
    """Der E-PO (Features, Phase B) bzw. T-PO (Stories eines Teams, Phase C) meldet eigene Einträge als nicht umsetzbar. Weigert p2_ausgeschaltet,
    planung_nicht_offen, eintraege_ungueltig, nur_planender_po, phase_nicht_frei, planung_angehalten."""
    import planung
    m = kern.modell()
    wer = kern.ich(m)["id"]
    kern.pflicht(grund=grund)
    with kern.transaktion() as db:
        plan = planung._planung(db, planung_id)
        if not p2.gilt(db, plan):
            raise kern.Verweigert("p2_ausgeschaltet")
        if plan["status"] not in planung.OFFEN:
            raise kern.Verweigert("planung_nicht_offen", status=plan["status"])
        ebene = "einheit" if plan["status"] == "einheiten" else "team"
        if not isinstance(eintraege, list) or not eintraege or not all(isinstance(e, str) for e in eintraege):
            raise kern.Verweigert("eintraege_ungueltig")
        zeilen = [db.execute("SELECT * FROM eintraege WHERE id = ? AND ebene = ?", (e, p2.EBENEN[ebene])).fetchone() for e in eintraege]
        if (any(z is None or z["status"] in planung.ENDE or (planung.planung_von(db, z["id"]) or {"id": None})["id"] != planung_id for z in zeilen)
                or len({z[ebene] for z in zeilen}) != 1):
            raise kern.Verweigert("eintraege_ungueltig")
        bezug = zeilen[0][ebene]
        if not (kern.einheit_des_po(wer, m) == bezug if ebene == "einheit" else kern.ist_team_po(wer, bezug, m)):
            raise kern.Verweigert("nur_planender_po")
        p2.phase_pruefen(db, plan, ebene, bezug, m)
        p2_runden.pruefen(db, plan, ebene, bezug)  # R-P2-3
        treffer = betroffene(db, planung_id, ebene, bezug, set(eintraege), m)
        an = kern.STAB_AGENT if ebene == "einheit" else planung.einheiten(m).get(m["teams"].get(bezug, {}).get("unit"))
        if not an:
            raise kern.Verweigert("keine_eskalationsstelle", team=bezug)
        kennung = kern.neue_id(db, "PH")
        db.execute("INSERT INTO p2_halte (id, planung, ebene, ausloeser, betroffene, eintraege, grund, von, beginn) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                   (kennung, planung_id, ebene, bezug, json.dumps(treffer), json.dumps(sorted(set(eintraege))), grund, wer, kern.jetzt_iso()))
        for name in treffer:
            planung._marke_loeschen(db, planung_id, ebene, name)
        text = f"Planung {planung_id}: {', '.join(sorted(set(eintraege)))} ist nicht umsetzbar ({kennung}). Angehalten sind nur {', '.join(treffer)}. Grund: {grund}"
        eskaliert, neu = eskalation.aufnehmen(db, f"{planung_id}:{bezug}", GRUND, an)  # S-574 (D-2): je Gegenstand eine
        if neu:
            bus.plattform_senden(db, "planung", an, "escalation.raise", planung_id, text, stufe=None)
        else:
            bus.plattform_senden(db, "planung", an, bus.AUFTRAG, planung_id, f"Zur offenen Eskalation {eskaliert}: {text}")
        p2_runden.scheitert(db, plan, ebene, bezug, kennung, m)
        kern.nachweis("planung.halt", {"id": kennung, "planung": planung_id, "ebene": ebene, "betroffene": treffer, "eintraege": sorted(set(eintraege))}, db=db)
    return {"id": kennung, "betroffene": treffer}


@kern.antwortet
def halt_beenden(halt_id, entscheidung):
    """Nach der Entscheidung laufen die Betroffenen das Refinement erneut. Nur der Stab (Einheit) bzw. der E-PO des auslösenden Teams. Weigert halt_unbekannt,
    halt_beendet, nur_eskalationsstelle."""
    m = kern.modell()
    wer = kern.ich(m)["id"]
    kern.pflicht(entscheidung=entscheidung)
    with kern.transaktion() as db:
        zeile = db.execute("SELECT * FROM p2_halte WHERE id = ?", (halt_id or "",)).fetchone()
        if zeile is None:
            raise kern.Verweigert("halt_unbekannt")
        if zeile["ende"]:
            raise kern.Verweigert("halt_beendet")
        einheit = m["teams"].get(zeile["ausloeser"], {}).get("unit")
        if not (wer == kern.STAB_AGENT if zeile["ebene"] == "einheit" else einheit and kern.einheit_des_po(wer, m) == einheit):
            raise kern.Verweigert("nur_eskalationsstelle")
        db.execute("UPDATE p2_halte SET ende = ?, ende_von = ?, entscheidung = ? WHERE id = ?", (kern.jetzt_iso(), wer, entscheidung, halt_id))
        if not any(z["ausloeser"] == zeile["ausloeser"] for z in aktive(db, zeile["planung"], zeile["ebene"])):
            eskalation.beenden(db, f"{zeile['planung']}:{zeile['ausloeser']}", "halt_beendet", GRUND)
        kern.nachweis("planung.halt_ende", {"id": halt_id, "planung": zeile["planung"]}, db=db)
    return {"id": halt_id, "status": "beendet", "betroffene": json.loads(zeile["betroffene"])}


# --- Werkzeuge (Nachbesserung S-568, Befunde 1 und 3) -----------------------------

PLATTFORM = "backlog"  # die Plattform, an der der Server die Werkzeuge anbietet
ERSATZ = ("Das Werkzeug wirkt erst, wenn der Gründer P2 im eigenen Terminal einschaltet (./firma p2 einschalten --grund \"…\" --mensch gruender) und beim "
          "Erteilen die Zeile des Werkzeugs in die Positivliste unter backlog setzt.")


def _wirkt(db, halt_id):
    """Nachbesserung S-568, Befund 2: Hält dieser Halt noch an? Laufend und seine Planung läuft mehrstufig (`p2.gilt`), auch nach einem Ausschalten."""
    if not isinstance(halt_id, str) or not halt_id:
        return False
    zeile = db.execute("SELECT planung, ende FROM p2_halte WHERE id = ?", (halt_id,)).fetchone()
    return zeile is not None and not zeile["ende"] and p2.gilt(db, zeile["planung"])


def _wirksame(db):
    """Gibt es einen Halt, der noch anhält?"""
    return any(_wirkt(db, z["id"]) for z in db.execute("SELECT id FROM p2_halte WHERE ende = ''").fetchall())


def _frei(name, halt_id=None):
    """Die erste Prüfung jedes Werkzeugs nach der Identität: Schalter P2 des Gründers, dann Positivliste. Liest nur. Fail-closed: eine unlesbare Positivliste
    heißt nicht auf der Liste. Nachbesserung S-568, Befund 2: Beenden nimmt nur eine Sperre zurück. Ist P2 aus, bleibt es für einen Halt erlaubt, der noch
    anhält (`_wirkt`); die Zeile der Positivliste braucht es weiter. Melden bleibt bei P2 aus verweigert."""
    with kern.lesen() as db:
        if not p2.eingeschaltet(db) and not (halt_id is not None and _wirkt(db, halt_id)):
            raise kern.Verweigert("p2_ausgeschaltet", ersatz=ERSATZ)
    try:
        zugelassen = name in profile.werkzeug_positivliste().get(PLATTFORM, [])
    except kern.Verweigert:
        zugelassen = False
    if not zugelassen:
        raise kern.Verweigert("werkzeug_nicht_auf_positivliste", werkzeug=name, ersatz=ERSATZ)


@kern.werkzeug("Eigene Einträge der mehrstufigen Planung P2 als nicht umsetzbar melden: der E-PO Features seiner Einheit in Phase B, der T-PO Stories seines "
               "Teams in Phase C. Angehalten werden nur die Betroffenen (die eigene Einheit bzw. das eigene Team und wer über eine Kante verbunden ist), "
               "die Eskalation geht an den Stab bzw. den E-PO. Die Rolle kommt aus dem Modell. Verweigert p2_ausgeschaltet, solange der Gründer P2 nicht "
               "eingeschaltet hat.")
@detail.ohne_zitat
def p2_halt_melden(planung_id: str, eintraege: list, grund: str):
    kern.ich()
    _frei("p2_halt_melden")
    return nicht_umsetzbar.__wrapped__(planung_id, eintraege, grund)


@kern.werkzeug("Einen Halt der mehrstufigen Planung P2 nach der Entscheidung beenden: der Stab für einen Halt einer Einheit, der E-PO für einen Halt eines "
               "Teams seiner Einheit. Danach laufen die Betroffenen das Refinement erneut. Verweigert p2_ausgeschaltet, solange der Gründer P2 nicht "
               "eingeschaltet hat; ein Halt, der nach dem Ausschalten weiter anhält, lässt sich trotzdem beenden.")
@detail.ohne_zitat
def p2_halt_beenden(halt_id: str, entscheidung: str):
    kern.ich()
    _frei("p2_halt_beenden", halt_id)
    return halt_beenden.__wrapped__(halt_id, entscheidung)


# Eigene Liste, nicht an einer Plattform: Der Server nimmt sie nur unter beiden Bedingungen dazu (`angebot`).
GESCHALTET = [p2_halt_melden, p2_halt_beenden]


def angebot():
    """Die Werkzeuge aus GESCHALTET, die der Server der Plattform backlog jetzt anbietet: P2 an und Name auf der Positivliste. Ist P2 aus, nur
    `p2_halt_beenden`, solange ein Halt noch anhält (Befund 2). Jeder Fehler beim Lesen heißt: kein Angebot."""
    try:
        with kern.lesen() as db:
            an = list(GESCHALTET) if p2.eingeschaltet(db) else [p2_halt_beenden] if _wirksame(db) else []
        return profile.werkzeuge_zugelassen(PLATTFORM, an)
    except Exception:  # bewusst breit: fail-closed, der Server startet ohne diese Werkzeuge
        return []
