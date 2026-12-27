"""S-564 (G-52, Z-40 k1): P2 mehrstufig, mit Barriere und Rollenbeiträgen.

- Schritt 1: erste Fassung je Einheit (Features) bzw. je Team (Stories). Die Plattform setzt die Marke, sobald Schritt 1 ohne Lücke ist und jeder Pflichtbeitrag
  zum heutigen Stand vorliegt (`fortschreiben`).
- Barriere: Refinement beginnt erst, wenn alle Einheiten der Planung bzw. alle Teams der Einheit Schritt 1 haben (`phase_nicht_frei`). Danach bleibt sie offen:
  Ändert ein Refinement einen Eintrag, fehlt der Beitrag wieder und sperrt fertig, Antrag und Erteilung, nie das Refinement selbst.
- Refinement 1 endet, wenn keine Anfrage der Planung mehr offen ist, erst dann meldet eine Einheit fertig (Refinement 2).
- Ein gemeinsamer Schätzwert und ein Einig zählen als Beitrag derer, die ihn in der Sitzung mitgetragen haben (S-567, `schaetzwert_beitrag`, `einig_beitrag`).
- Schleifen nach dem Konsequenzmodell: Rundenzähler je Stufe und Gegenstand (`p2_runden`, R-P2-3).
- Frist je Barriere (`fristen`): Erinnerung an die Säumigen, danach eine Eskalation. Läuft auch die ergebnislos ab, bleibt die Barriere zu.

Ausgeschaltet: Es gilt nur für eine Planung, die unter eingeschaltetem Schalter gestartet ist. Den Schalter (Tabelle `p2_schalter`) setzt nur der Gründer im
eigenen Terminal (`./firma p2 einschalten`, `ausschalten`). `beitrag_abgeben` ruft nur das Werkzeug `p2_beitrag_abgeben` auf (`p2_werkzeuge`, S-564 Rechte-Teil),
hinter seinem eigenen Schalter, ausgeliefert aus; das Recht dazu ist nicht erteilt. Beides zusammen heißt fail-closed: Ohne Beitrag
keine Freigabe. Ein späteres Ausschalten ändert an einer begonnenen Planung nichts. Nach einem Impuls unter eingeschaltetem Schalter läuft jede Planung mehrstufig,
auch eine aus dem Bestand: Der neue Durchgang beginnt ohne Ausnahme. Daten: `p2_stufen.json`. Checked by: tests/test_c_k1_p2.py.
"""
import hashlib
import json
import sqlite3
from pathlib import Path

import bus
import eskalation
import handlung_weg
import kern
import systemblick
import tickets

DATEI = Path(__file__).resolve().parent / "p2_stufen.json"
VERSION = 1
SPALTE = "p2"
PFLICHT, ALT = "pflicht", "alt"
AN, AUS = "an", "aus"
# Diese Rollen darf keine Änderung der Daten entfernen, umdeuten oder ergänzen: Wer sie sind, leitet `pflichtrollen` aus dem Modell ab.
ROLLEN = {"feature": ["E-AM", "E-UT"], "story": ["T-AM", "T-UT"]}
EBENEN = {"einheit": "feature", "team": "story"}
EBENE_VON = {"feature": "einheit", "story": "team"}
ESKALATION_AN = ("Stab", "E-PO")
TEXT_MAX = 4000
GRUND_FRIST = eskalation.VORLAEUFIG[0]  # S-574: Grund der Eskalation; endet, sobald Schritt 1 abgeschlossen ist
OFFENE_DER_PLANUNG = "SELECT gegenstand FROM eskalationen WHERE ende = '' AND gegenstand LIKE 'PL-%:%'"  # S-574: Einheit oder Team in der Planung
MARKE = {"einheit": "p2_einheit", "team": "p2_team"}  # Werte der Spalte `ebene` in planung_fertig


def stufen(daten=None):
    """Die gültigen Daten; sonst verweigert mit `p2_stufen_ungueltig`."""
    try:
        daten = json.loads(DATEI.read_text(encoding="utf-8")) if daten is None else daten
        gueltig = (type(daten["version"]) is int and daten["version"] == VERSION and daten["rollen"] == ROLLEN
                   and type(daten["frist_min"]) is int and daten["frist_min"] >= 1
                   and type(daten["eskalation_prozent"]) is int and daten["eskalation_prozent"] >= 100
                   and set(daten["eskalation_an"]) == set(EBENEN) and all(z in ESKALATION_AN for z in daten["eskalation_an"].values())
                   and daten["folge_nach_frist"] is None)
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        gueltig = False
    if not gueltig:
        raise kern.Verweigert("p2_stufen_ungueltig")
    return daten


def eingeschaltet(db):
    """An nur, wenn die letzte Entscheidung des Gründers ihn einschaltet. Ohne Zeile aus."""
    zeile = db.execute("SELECT stand FROM p2_schalter ORDER BY rowid DESC LIMIT 1").fetchone()
    return zeile is not None and zeile["stand"] == AN


def _schalten(mensch, grund, stand):
    import planung
    art = "p2.einschalten" if stand == AN else "p2.ausschalten"
    handlung_weg.nur_gruender_terminal(mensch, art)
    akteur = kern.mensch_pruefen(mensch)
    kern.pflicht(grund=grund)
    if len(grund) > planung.GO_TEXT_MAX:
        raise kern.Verweigert("text_zu_lang:grund", hoechstens=planung.GO_TEXT_MAX)
    with kern.transaktion() as db:
        kennung = kern.neue_id(db, "P2S")
        db.execute("INSERT INTO p2_schalter (id, stand, grund, mensch, ts) VALUES (?, ?, ?, ?, ?)", (kennung, stand, grund, mensch, kern.jetzt_iso()))
        kern.nachweis(art, {"id": kennung, "grund_sha256": hashlib.sha256(grund.encode("utf-8")).hexdigest()}, akteur=akteur, db=db)
    return {"id": kennung, "stand": stand}


@kern.antwortet
def einschalten_mensch(mensch, grund):
    """`./firma p2 einschalten`: nur der Gründer im eigenen Terminal, nie Architekt, Stab oder Vollmacht. Gilt für jede Planung, die danach startet, und nach einem
    Impuls unter eingeschaltetem Schalter auch für eine aus dem Bestand. Ohne Werkzeug für Beitrag und Prüfung endet eine solche Planung nicht in einer Freigabe."""
    return _schalten(mensch, grund, AN)


@kern.antwortet
def ausschalten_mensch(mensch, grund):
    """`./firma p2 ausschalten`, derselbe Weg. Eine Planung, die schon mehrstufig läuft, bleibt es und wird dadurch nicht gelöst (`gilt`)."""
    return _schalten(mensch, grund, AUS)


def wert_beim_start(db):
    return PFLICHT if eingeschaltet(db) else ALT


def gilt(db, planung):
    """Läuft die Planung (Zeile oder Kennung) mehrstufig? Nur `alt` nimmt sie aus, jeder unbekannte Wert zählt als pflicht. War der Schalter noch nie an, gilt
    es für keine. Ein späteres Ausschalten lockert keine begonnene Planung."""
    if not isinstance(planung, sqlite3.Row):
        planung = db.execute("SELECT * FROM planungen WHERE id = ?", (str(planung or ""),)).fetchone()
    return (planung is not None and planung[SPALTE] != ALT
            and db.execute("SELECT 1 FROM p2_schalter WHERE stand = ?", (AN,)).fetchone() is not None)


# --- Rollenbeiträge -------------------------------------------------------

def _aktiv(kennung, m):
    return kennung if kennung and m["agents"].get(kennung, {"status": "archiviert"}).get("status") != "archiviert" else None


def pflichtrollen(db, eintrag, m):
    """[(Rolle, Agent)] der Pflichtbeiträge eines Features oder einer Story, aus dem Modell abgeleitet. Agent None: Die Rolle ist unbesetzt, der Beitrag fehlt.
    E-AM ist der Coach im Tandem, E-UT sind T-PO und T-AM jedes Teams des Features, T-UT alle aktiven Umsetzer. Ein Agent zählt für genau eine Rolle, und der
    planende PO des Eintrags für keine."""
    import planung
    if eintrag["ebene"] == "feature":
        po = planung.einheiten(m).get(eintrag["einheit"] or "")
        rollen = [("E-AM", systemblick.e_am(eintrag["einheit"], m))]
        teams = planung._feature_teams(db, eintrag["id"])
        rollen += [("E-UT", _aktiv(m["teams"].get(t, {}).get(feld), m)) for t in teams for feld in ("po_agent", "teamcoach_agent")] or [("E-UT", None)]
    else:
        team = m["teams"].get(eintrag["team"] or "", {})
        po = team.get("po_agent")
        rollen = [("T-AM", _aktiv(team.get("teamcoach_agent"), m))]
        rollen += [("T-UT", k) for k in team.get("umsetzung", []) if _aktiv(k, m)] or [("T-UT", None)]
    ergebnis, rolle_von = [], {}
    for rolle, agent in rollen:
        if agent is None or agent == po or rolle_von.setdefault(agent, rolle) != rolle:
            agent = None
        if (rolle, agent) not in ergebnis:
            ergebnis.append((rolle, agent))
    return ergebnis


def eintrag_stand(db, eintrag):
    """Fingerabdruck eines Features oder einer Story. Ein Beitrag gilt nur für diesen Stand. Status, Sprint und Kanten zählen nicht."""
    import planung
    daten = {f: eintrag[f] for f in ("id", "ebene", "parent", "fuer_wen", "was", "wozu", "konsequenz", "qualitaet", "einheit", "team", "etappe")}
    daten["kriterien"] = planung._kriterien_stand(db, eintrag["id"])
    if eintrag["ebene"] == "feature":
        daten["teams"] = planung._feature_teams(db, eintrag["id"])
    else:
        daten["felder"] = {**{f: eintrag[f] for f in planung.STORY_PFLICHTFELDER}, **planung.zusatzfelder(eintrag)}  # S-463
    return planung._sha256_kanonisch(daten)


def beitraege_fehlen(db, kennung, eintraege, m):
    """`rollenbeitrag_fehlt:<Eintrag>:<Rolle>` je Eintrag und Rolle, der ein Pflichtbeitrag zum heutigen Stand fehlt."""
    luecken = []
    for eintrag in eintraege:
        stand = eintrag_stand(db, eintrag)
        da = {(z["rolle"], z["agent"]) for z in db.execute("SELECT rolle, agent FROM planung_beitraege WHERE planung = ? AND eintrag = ? AND stand = ?",
                                                          (kennung, eintrag["id"], stand))}
        for rolle in ROLLEN[eintrag["ebene"]]:
            soll = {paar for paar in pflichtrollen(db, eintrag, m) if paar[0] == rolle}
            if not soll or not soll <= da:
                luecken.append(f"rollenbeitrag_fehlt:{eintrag['id']}:{rolle}")
    return luecken


def _eintraege(db, kennung, ebene, bezug):
    """Lebende Features der Einheit bzw. lebende Stories des Teams."""
    import planung
    features = [f for f in planung._features(db, kennung) if f["status"] not in planung.ENDE]
    if ebene == "einheit":
        return [f for f in features if f["einheit"] == bezug]
    return [s for s in planung._stories(db, [f["id"] for f in features], bezug) if s["status"] not in planung.ENDE]


def luecken(db, kennung, ebene, bezug, m=None):
    """Lücken der Einheit bzw. des Teams für `_einheit_luecken` und `_team_luecken`; leer, wo P2 mehrstufig nicht gilt. Ein Team wartet auch auf die Beiträge zu
    seinen Features: Nach der Vorlage ändert sie niemand mehr."""
    import planung
    if not gilt(db, kennung):
        return []
    m = m or kern.modell()
    eintraege = list(_eintraege(db, kennung, ebene, bezug))
    if ebene == "team":
        eintraege += [f for f in planung._features(db, kennung) if f["status"] not in planung.ENDE and bezug in planung._feature_teams(db, f["id"])]
    return beitraege_fehlen(db, kennung, eintraege, m)


def sperren(db, kennung, m=None):
    """Alle Lücken der Planung, für Antrag und Erteilung. Sie zählen auf jedem Weg, auch an den Verben vorbei."""
    import planung
    if not gilt(db, kennung):
        return []
    m = m or kern.modell()
    offen = [l for e in planung.einheiten_der_planung(db, kennung, m) for l in luecken(db, kennung, "einheit", e, m)]
    offen += [l for f in planung._features(db, kennung) if f["status"] not in planung.ENDE for l in beitraege_fehlen(db, kennung, [f], m)]
    offen += [l for t in planung._teams_der_planung(db, kennung) for l in luecken(db, kennung, "team", t, m)]
    return list(dict.fromkeys(offen))


def _pruefmodell_offen(db, kennung, m=None):
    """S-565 (G-51): offene Prüfungen und Vermutungen aller Einheiten und Teams der Planung."""
    import p2_pruefmodell
    import planung
    if not gilt(db, kennung):
        return []
    m = m or kern.modell()
    bezuege = [("einheit", e) for e in planung.einheiten_der_planung(db, kennung, m)] + [("team", t) for t in planung._teams_der_planung(db, kennung)]
    return [l for ebene, bezug in bezuege for l in p2_pruefmodell.offen(db, kennung, ebene, bezug, m)]


def freigabe_pruefen(db, kennung):
    """Vor Antrag und Erteilung: 0 Freigaben ohne alle Beiträge und ohne bestandene Prüfung der Abhängigkeiten (S-565). Ein Halt geht vor: Solange er gilt, kann
    niemand von den Betroffenen Beitrag oder Bericht nachreichen."""
    import p2_halt
    halte = p2_halt.sperren(db, kennung) if gilt(db, kennung) else []  # S-568 (D-8)
    if halte:
        raise kern.Verweigert("planung_angehalten", luecken=halte,
                              ersatz=f"Es geht weiter, sobald die Eskalation entschieden ist oder der Gründer die Planung mit `./firma planung impuls {kennung} --grund … --art schnitt` zurückgibt. Ist sie schon beantragt: `./firma freigabe ablehnen` mit Grund und --impuls.")
    offen = sperren(db, kennung) or _pruefmodell_offen(db, kennung)
    if offen:
        raise kern.Verweigert(offen[0].split(":", 1)[0], luecken=offen,
                              ersatz=f"Beiträge und Prüfberichte zum unveränderten Stand lassen sich nachreichen. Sonst gibt der Gründer sie mit `./firma planung impuls {kennung} --grund … --art schnitt` zurück. Ist sie schon beantragt: `./firma freigabe ablehnen` mit Grund und --impuls.")


@kern.antwortet
def beitrag_abgeben(planung_id, eintrag_id, text):
    """Der Rollenbeitrag eines E-AM oder E-UT zu einem Feature, eines T-AM oder T-UT zu einer Story. Die Rolle kommt aus dem Modell, nie aus der Eingabe. Nur das
    Werkzeug `p2_werkzeuge.p2_beitrag_abgeben` ruft das auf, hinter seinem Schalter. Weigert p2_ausgeschaltet, planung_nicht_offen, eintrag_nicht_in_planung, planung_angehalten, kein_beitragender,
    text_zu_lang."""
    import p2_halt
    import planung
    m = kern.modell()
    wer = kern.ich(m)
    kern.pflicht(text=text)
    if len(text) > TEXT_MAX:
        raise kern.Verweigert("text_zu_lang", hoechstens=TEXT_MAX)
    with kern.transaktion() as db:
        plan = planung._planung(db, planung_id)
        if not gilt(db, plan):
            raise kern.Verweigert("p2_ausgeschaltet")
        if plan["status"] not in planung.OFFEN + planung.EINGEFROREN:  # In Vorlage und Antrag ändert sich kein Eintrag, ein Beitrag lässt sich nachreichen.
            raise kern.Verweigert("planung_nicht_offen", status=plan["status"])
        eintrag = db.execute("SELECT * FROM eintraege WHERE id = ? AND ebene IN ('feature', 'story')", (eintrag_id or "",)).fetchone()
        if eintrag is None or eintrag["status"] in planung.ENDE or (planung.planung_von(db, eintrag_id) or {"id": None})["id"] != planung_id:
            raise kern.Verweigert("eintrag_nicht_in_planung")
        p2_halt.eintrag_pruefen(db, plan, eintrag)  # S-568 (D-8)
        rolle = next((r for r, agent in pflichtrollen(db, eintrag, m) if agent == wer["id"]), None)
        if rolle is None:
            raise kern.Verweigert("kein_beitragender", eintrag=eintrag_id)
        _beitrag_schreiben(db, planung_id, eintrag, rolle, wer["id"], text)
        fortschreiben(db, planung_id, m)
        kern.nachweis("planung.beitrag", {"planung": planung_id, "eintrag": eintrag_id, "rolle": rolle, "laenge": len(text)}, db=db)
    return {"planung": planung_id, "eintrag": eintrag_id, "rolle": rolle}


def _beitrag_schreiben(db, kennung, eintrag, rolle, agent, text):
    db.execute("INSERT OR REPLACE INTO planung_beitraege (planung, eintrag, rolle, agent, stand, text, ts) VALUES (?, ?, ?, ?, ?, ?, ?)",
               (kennung, eintrag["id"], rolle, agent, eintrag_stand(db, eintrag), text, kern.jetzt_iso()))


def _beitrag_da(db, kennung, eintrag, rolle, agent):
    return db.execute("SELECT 1 FROM planung_beitraege WHERE planung = ? AND eintrag = ? AND rolle = ? AND agent = ? AND stand = ?",
                      (kennung, eintrag["id"], rolle, agent, eintrag_stand(db, eintrag))).fetchone() is not None


# --- Einig und Schätzwert als Beitrag (S-567, H-41) -------------------------

def sitzung_merken(db, termin_id, story, kennung):
    """Beim Anfragen einer Sitzung: der Stand ihres Features bzw. ihrer Story, bei einer Schätzrunde aller lebenden Stories der Planung. Außerhalb der Phasen B
    und C und ohne mehrstufige Planung nichts."""
    import planung
    if kennung:
        plan = db.execute("SELECT * FROM planungen WHERE id = ?", (kennung,)).fetchone()
        eintraege = planung._stories(db, [f["id"] for f in planung._features(db, kennung)]) if plan is not None else []
    else:
        eintraege = db.execute("SELECT * FROM eintraege WHERE id = ? AND ebene IN ('feature', 'story')", (story or "",)).fetchall()
        plan = planung.planung_von(db, story) if eintraege else None
    if plan is None or not gilt(db, plan["id"]) or plan["status"] not in planung.OFFEN:
        return
    for eintrag in eintraege:
        if eintrag["status"] not in planung.ENDE:
            db.execute("INSERT INTO p2_sitzung_staende (termin, planung, eintrag, stand) VALUES (?, ?, ?, ?)",
                       (termin_id, plan["id"], eintrag["id"], eintrag_stand(db, eintrag)))


def _sitzung_zaehlt(db, termin, eintrag):
    """Nur der Stand, über den die Sitzung angefragt ist: Wer danach Feld oder Kriterium ändert, braucht die Beiträge neu. Ohne gemerkten Stand, auch nach einem
    Impuls, zählt sie nicht."""
    zeile = db.execute("SELECT stand FROM p2_sitzung_staende WHERE termin = ? AND eintrag = ?", (termin["id"], eintrag["id"])).fetchone()
    return zeile is not None and zeile["stand"] == eintrag_stand(db, eintrag)


def _aus_sitzung(db, termin, plan, eintraege, aus, text):
    """Der Beitrag jedes Teilnehmers, der am Eintrag eine Pflichtrolle hat. Nur die Plattform ruft das, nach einer einigen Sitzung. Wer nicht teilnahm, hat
    nichts beigetragen, und die Rolle kommt aus dem Modell."""
    import p2_halt
    m = kern.modell()
    teilnehmer, neu = json.loads(termin["teilnehmer"]), []
    for eintrag in eintraege:
        halt = p2_halt.haelt(db, plan, EBENE_VON[eintrag["ebene"]], eintrag[EBENE_VON[eintrag["ebene"]]])  # S-568 (D-8)
        if halt or not _sitzung_zaehlt(db, termin, eintrag):
            continue
        for rolle, agent in pflichtrollen(db, eintrag, m):
            if agent in teilnehmer and not _beitrag_da(db, plan["id"], eintrag, rolle, agent):  # Ein ausdrücklicher Beitrag zum selben Stand bleibt.
                _beitrag_schreiben(db, plan["id"], eintrag, rolle, agent, text)
                neu.append([eintrag["id"], rolle, agent])
    if neu:
        fortschreiben(db, plan["id"], m)
        kern.nachweis("planung.beitrag", {"planung": plan["id"], "termin": termin["id"], "aus": aus, "beitraege": neu}, akteur="sitzung", db=db)
    return neu


def schaetzwert_beitrag(db, termin_id, kennung, werte):
    """Am Ende einer einigen Schätzrunde: Der gemeinsame Schätzwert ist der Beitrag der T-AM und T-UT, die ihn mitgetragen haben, zu jeder lebenden Story der
    geschätzten Sprints. Entscheidet der T-PO nach der dritten Runde allein, entsteht keiner."""
    import planung
    plan = planung._planung(db, kennung)
    termin = db.execute("SELECT * FROM termine WHERE id = ?", (termin_id,)).fetchone()
    if termin is None or termin["ende"] != "einig" or not werte or not gilt(db, plan) or plan["status"] not in planung.OFFEN:
        return []
    stories = [s for s in planung._stories(db, [f["id"] for f in planung._features(db, kennung)]) if s["sprint"] in werte and s["status"] not in planung.ENDE]
    return _aus_sitzung(db, termin, plan, stories, "schaetzwert", " ".join(f"{s}={h}" for s, h in sorted(werte.items())))


def einig_beitrag(db, termin_id):
    """Am Ende einer einigen Sitzung zu einem Feature oder einer Story (nicht Schätzrunde, nicht Retro): Das Einig ist der Beitrag der Teilnehmer."""
    import planung
    import retro
    termin = db.execute("SELECT * FROM termine WHERE id = ?", (termin_id,)).fetchone()
    if termin is None or termin["ende"] != "einig" or termin["planung"] or not termin["story"] or retro.ist_retro(termin):
        return []
    eintrag = db.execute("SELECT * FROM eintraege WHERE id = ? AND ebene IN ('feature', 'story')", (termin["story"],)).fetchone()
    plan = planung.planung_von(db, termin["story"]) if eintrag is not None and eintrag["status"] not in planung.ENDE else None
    if plan is None or not gilt(db, plan) or plan["status"] not in planung.OFFEN:
        return []
    return _aus_sitzung(db, termin, plan, [eintrag], "einig", "einig")


# --- Barriere -------------------------------------------------------------

def _gruppe(db, kennung, ebene, bezug, m):
    """Wer an der Barriere zusammen wartet: alle Einheiten der Planung bzw. alle planenden Teams der Einheit des Teams."""
    import planung
    if ebene == "einheit":
        return list(planung.einheiten_der_planung(db, kennung, m))
    einheit = m["teams"].get(bezug, {}).get("unit")
    return [t for t in planung._teams_der_planung(db, kennung) if m["teams"].get(t, {}).get("unit") == einheit]


def offen_in_schritt1(db, kennung, ebene, bezug, m):
    import planung
    return [b for b in _gruppe(db, kennung, ebene, bezug, m) if not planung._marke(db, kennung, MARKE[ebene], b)]


def phase_pruefen(db, planung_zeile, ebene, bezug, m):
    """Vor jedem Verb des Refinements und vor fertig: `phase_nicht_frei`, solange jemand Schritt 1 nicht abgeschlossen hat."""
    if not gilt(db, planung_zeile):
        return
    import p2_halt
    p2_halt.pruefen(db, planung_zeile, ebene, bezug)  # S-568 (D-8)
    offen = offen_in_schritt1(db, planung_zeile["id"], ebene, bezug, m)
    if offen:
        raise kern.Verweigert("phase_nicht_frei", offen=offen, ersatz="Refinement beginnt, sobald alle Schritt 1 abgeschlossen haben, mit allen Rollenbeiträgen.")


def fertig_pruefen(db, planung_zeile, ebene, bezug, m):
    """Vor `einheit_fertig` und `team_fertig`: Barriere offen und, je Einheit, Refinement 1 zu Ende (keine Anfrage der Planung offen)."""
    import p2_pruefmodell
    import p2_runden
    phase_pruefen(db, planung_zeile, ebene, bezug, m)
    p2_runden.pruefen(db, planung_zeile, ebene, bezug)
    if ebene == "einheit" and gilt(db, planung_zeile):
        anfragen = [z["id"] for z in db.execute("SELECT id FROM abhaengigkeiten WHERE planung = ? AND status = 'offen' ORDER BY id", (planung_zeile["id"],))]
        if anfragen:
            raise kern.Verweigert("phase_nicht_frei", anfragen=anfragen, ersatz="Refinement 2 beginnt, sobald keine Anfrage der Planung mehr offen ist.")
    if gilt(db, planung_zeile):  # S-565 (G-51)
        vermutet = p2_pruefmodell.vermutungen_offen(db, planung_zeile["id"], ebene, bezug)
        if vermutet:
            raise kern.Verweigert("vermutung_offen", luecken=[f"vermutung_offen:{v}" for v in vermutet])
        offen = p2_pruefmodell.offen(db, planung_zeile["id"], ebene, bezug, m)
        if offen:
            raise kern.Verweigert(offen[0].split(":", 1)[0], luecken=offen)


def fortschreiben(db, kennung, m):
    """Setzt die Marke Schritt 1 für jede Einheit bzw. jedes Team ohne Lücke und mit bestandener Prüfung der Abhängigkeiten (S-565). Nur die Plattform setzt sie.
    Liefert die neu gesetzten."""
    import p2_pruefmodell
    import planung
    plan = planung._planung(db, kennung)
    if not gilt(db, plan) or plan["status"] not in planung.OFFEN:
        return []
    ebene = "einheit" if plan["status"] == "einheiten" else "team"
    namen = list(planung.einheiten_der_planung(db, kennung, m)) if ebene == "einheit" else planung._teams_der_planung(db, kennung)
    neu = []
    for bezug in namen:
        offen = planung._einheit_luecken(db, kennung, bezug) if ebene == "einheit" else planung._team_luecken(db, kennung, bezug)
        if not offen and not planung._marke(db, kennung, MARKE[ebene], bezug) and p2_pruefmodell.bestanden(db, kennung, ebene, bezug, m):
            db.execute("INSERT INTO planung_fertig VALUES (?, ?, ?, 'plattform', ?)", (kennung, MARKE[ebene], bezug, kern.jetzt_iso()))
            neu.append(bezug)
    if neu:
        kern.nachweis("planung.schritt1", {"planung": kennung, "ebene": ebene, "bezug": neu}, db=db)
    return neu


def marken_pruefen(db, kennung, m):
    """Nimmt die Fertig-Marke jeder Einheit bzw. jedes Teams zurück, dessen Beiträge oder Prüfbericht zum heutigen Paket fehlen oder dessen Vermutung offen ist:
    Eine neue Kante oder ein geänderter Eintrag der Gegenseite ändert auch ihr Paket, der Takt weckt sie dann wieder. Liefert die Gefallenen."""
    import p2_pruefmodell
    import planung
    plan = planung._planung(db, kennung)
    if not gilt(db, plan) or plan["status"] not in planung.OFFEN:
        return []
    ebene = "einheit" if plan["status"] == "einheiten" else "team"
    namen = list(planung.einheiten_der_planung(db, kennung, m)) if ebene == "einheit" else planung._teams_der_planung(db, kennung)
    gefallen = [b for b in namen if planung._marke(db, kennung, ebene, b)
                and (luecken(db, kennung, ebene, b, m) or p2_pruefmodell.offen(db, kennung, ebene, b, m))]
    for bezug in gefallen:
        planung._marke_loeschen(db, kennung, ebene, bezug)
    return gefallen


def nachziehen(kennung, m):
    """Vor `einheit_fertig` und `team_fertig`, in eigener Transaktion: Eine Weigerung danach nimmt die Marke nicht zurück."""
    with kern.lesen() as db:
        if not gilt(db, kennung):
            return
    with kern.transaktion() as db:
        fortschreiben(db, kennung, m)


def zuruecksetzen(db, kennung):
    """Nach einem Impuls beginnt P2 von vorn: ohne Beiträge, Runden und Startmarken (die Marken Schritt 1 fallen mit `planung_fertig`). Ist der Schalter an,
    gilt der neue Durchgang als mehrstufig, auch wenn die Planung bisher `alt` war."""
    if eingeschaltet(db):
        db.execute("UPDATE planungen SET p2 = ? WHERE id = ?", (PFLICHT, kennung))
    db.execute("DELETE FROM p2_runden WHERE planung = ?", (kennung,))
    db.execute("DELETE FROM p2_runden_impulse WHERE planung = ?", (kennung,))
    db.execute("DELETE FROM planung_beitraege WHERE planung = ?", (kennung,))
    db.execute("DELETE FROM p2_sitzung_staende WHERE planung = ?", (kennung,))  # S-567: Eine Sitzung von vorher trägt zum neuen Durchgang nichts bei.
    db.execute("DELETE FROM p2_barrieren WHERE planung = ?", (kennung,))
    db.execute("DELETE FROM p2_fristen WHERE planung = ?", (kennung,))
    for zeile in db.execute("SELECT gegenstand FROM eskalationen WHERE ende = '' AND substr(gegenstand, 1, ?) = ?",
                            (len(kennung) + 1, f"{kennung}:")).fetchall():  # S-574: Der neue Durchgang beginnt ohne offene Eskalation
        eskalation.beenden(db, zeile["gegenstand"], "impuls")
    db.execute("DELETE FROM p2_vermutungen WHERE planung = ?", (kennung,))  # S-565
    db.execute("DELETE FROM p2_pruefungen WHERE planung = ?", (kennung,))  # S-565: Urteil und Paket jedes Berichts stehen in der Kette
    db.execute("UPDATE p2_halte SET ende = ?, ende_von = 'impuls' WHERE planung = ? AND ende = ''", (kern.jetzt_iso(), kennung))  # S-568


# --- Takt ------------------------------------------------------------------

def wartet(db, planung_zeile, ebene, bezug, m):
    """True: angehalten (S-568), keine Runde mehr ohne Impuls (R-P2-3), oder Schritt 1 ist geschafft und die Barriere noch zu. Dann weckt der Takt den PO nicht."""
    import p2_halt
    import p2_runden
    import planung
    if gilt(db, planung_zeile) and (p2_halt.aktive(db, planung_zeile["id"], ebene, bezug) or p2_runden.sperre(db, planung_zeile["id"], ebene, bezug)):
        return True
    return (gilt(db, planung_zeile) and planung._marke(db, planung_zeile["id"], MARKE[ebene], bezug)
            and bool(offen_in_schritt1(db, planung_zeile["id"], ebene, bezug, m)))


def takt_stand(db, planung_zeile, ebene, bezug, m):
    """Zusatz zum Zustand der Arbeit im Takt, damit eine offene Barriere, ein neuer Beitrag, ein Bericht, ein Impuls, eine gemeldete
    oder geklärte Vermutung und ein Halt samt seinem Ende als Wirkung zählen. Leer, wo P2 mehrstufig nicht gilt."""
    if not gilt(db, planung_zeile):
        return ""
    anzahl = sum(db.execute(f"SELECT COUNT(*) FROM {t} WHERE planung = ?", (planung_zeile["id"],)).fetchone()[0]
                 for t in ("planung_beitraege", "p2_pruefungen", "p2_runden_impulse", "p2_vermutungen", "p2_halte"))
    anzahl += sum(db.execute(f"SELECT COUNT(*) FROM {t} WHERE planung = ? AND {ende} != ''", (planung_zeile["id"],)).fetchone()[0]
                  for t, ende in (("p2_vermutungen", "geklaert"), ("p2_halte", "ende")))  # auch Klären und das Ende eines Halts
    return f"|p2:{anzahl}:{','.join(offen_in_schritt1(db, planung_zeile['id'], ebene, bezug, m))}"


def auftrag(db, planung_zeile, ebene, bezug, m):
    if not gilt(db, planung_zeile):
        return ""
    rollen = " und ".join(ROLLEN[EBENEN[ebene]])
    if offen_in_schritt1(db, planung_zeile["id"], ebene, bezug, m):
        return (f" P2 ist mehrstufig, jetzt läuft Schritt 1: Lege die erste Fassung vor. Jeder Eintrag braucht die Beiträge von {rollen}. "
                "Abhängigkeiten und Reihenfolge klärst du erst im Refinement, sobald alle Schritt 1 abgeschlossen haben.")
    return f" P2 ist mehrstufig, jetzt läuft das Refinement. Ändert sich ein Eintrag, braucht er die Beiträge von {rollen} erneut."


def _ziel(daten, ebene, bezug, m):
    import planung
    return kern.STAB_AGENT if daten["eskalation_an"][ebene] == "Stab" else planung.einheiten(m).get(bezug)


def _frist_stand(db, kennung, ebene, gruppe, wer, saeumig, beginn, jetzt, m):
    """S-574 (D-2): (Minuten, Zeile) der Frist der laufenden Runde dieses Säumigen. Solange ein Ticket der Gruppe offen ist, ruht sie (vorher geprüft)."""
    import p2_runden
    beginn = p2_runden.frist_beginn(db, kennung, ebene, wer, beginn)
    neu = db.execute("INSERT OR IGNORE INTO p2_fristen (planung, ebene, bezug, beginn) VALUES (?, ?, ?, ?)", (kennung, ebene, wer, beginn)).rowcount == 1
    alt = db.execute("SELECT * FROM p2_fristen WHERE planung = ? AND ebene = ? AND bezug = ?", (kennung, ebene, f"alt:{gruppe}")).fetchone() if neu else None
    for feld in ("erinnert", "eskaliert") if alt else ():  # Bestand: Was die Barriere in dieser Runde schon gesendet hat, geht nicht noch einmal hinaus
        if alt[feld] and kern.zeit_lesen(beginn) <= kern.zeit_lesen(alt[feld]):
            db.execute(f"UPDATE p2_fristen SET {feld} = ? WHERE planung = ? AND ebene = ? AND bezug = ? AND beginn = ?", (alt[feld], kennung, ebene, wer, beginn))
            if feld == "eskaliert" and (an := _ziel(stufen(), ebene, gruppe, m)):
                eskalation.aufnehmen(db, f"{kennung}:{wer}", GRUND_FRIST, an)
    zeile = db.execute("SELECT * FROM p2_fristen WHERE planung = ? AND ebene = ? AND bezug = ? AND beginn = ?", (kennung, ebene, wer, beginn)).fetchone()
    return tickets.barriere_min(db, kennung, ebene, saeumig, beginn, jetzt, m), zeile


def fristen(db, m, jetzt=None):
    """R-P2-1: Je offener Barriere eine Startmarke, nach der Frist einmal eine Erinnerung an jeden Säumigen (`auftrag_an`), danach einmal `escalation.raise`.
    S-574 (D-2): Die Frist gilt je Säumigem und Runde und beginnt mit deren Auftrag, die Eskalation gibt es je Säumigem einmal, solange sie offen ist.
    Die Barriere bleibt in jedem Fall zu. Liefert [(Planung, Ebene, Bezug, was)]."""
    import p2_runden
    import planung
    jetzt = jetzt or kern.jetzt()
    ergebnis, offen, in_phase = [], set(), set()
    for plan in db.execute("SELECT * FROM planungen WHERE status IN ('einheiten', 'teams') ORDER BY erstellt, id").fetchall():
        if not gilt(db, plan):
            continue
        daten, kennung = stufen(), plan["id"]
        if plan["status"] == "einheiten":
            ebene, barrieren = "einheit", {"": list(planung.einheiten_der_planung(db, kennung, m))}
        else:
            ebene, barrieren = "team", {}
            for team in planung._teams_der_planung(db, kennung):
                barrieren.setdefault(m["teams"].get(team, {}).get("unit") or "", []).append(team)
        for bezug, gruppe in barrieren.items():
            saeumig = [b for b in gruppe if not planung._marke(db, kennung, MARKE[ebene], b)]
            in_phase |= {f"{kennung}:{wer}" for wer in gruppe}
            for wer in saeumig:
                p2_runden.uebernehmen(db, kennung, ebene, wer, m)
            offen |= {f"{kennung}:{wer}" for wer in saeumig}
            if not saeumig:
                continue
            zeile = db.execute("SELECT * FROM p2_barrieren WHERE planung = ? AND ebene = ? AND bezug = ?", (kennung, ebene, bezug)).fetchone()
            if zeile is None:
                db.execute("INSERT INTO p2_barrieren (planung, ebene, bezug, beginn) VALUES (?, ?, ?, ?)", (kennung, ebene, bezug, jetzt.isoformat(timespec="seconds")))
                continue
            if tickets.barriere_min(db, kennung, ebene, saeumig, zeile["beginn"], jetzt, m) is None:  # S-569 (T-61, D-1): ein offenes Ticket hält die Uhr
                continue
            stand = {wer: _frist_stand(db, kennung, ebene, bezug, wer, saeumig, zeile["beginn"], jetzt, m) for wer in saeumig}
            ts = jetzt.isoformat(timespec="seconds")
            erinnern = [wer for wer, (minuten, frist) in stand.items() if minuten >= daten["frist_min"] and not frist["erinnert"]]
            for wer in erinnern:
                po = planung.einheiten(m).get(wer) if ebene == "einheit" else m["teams"].get(wer, {}).get("po_agent")
                if po:
                    bus.plattform_senden(db, "planung", po, bus.AUFTRAG, kennung,
                                         f"Planung {kennung}: Schritt 1 von {wer} ist nach {daten['frist_min']} Minuten nicht abgeschlossen, die anderen warten. "
                                         "Lies mit `planung_lesen`, was fehlt, auch die Rollenbeiträge.")
                db.execute("UPDATE p2_fristen SET erinnert = ? WHERE planung = ? AND ebene = ? AND bezug = ? AND beginn = ?",
                           (ts, kennung, ebene, wer, stand[wer][1]["beginn"]))
            if erinnern:
                db.execute("UPDATE p2_barrieren SET erinnert = ? WHERE planung = ? AND ebene = ? AND bezug = ?", (ts, kennung, ebene, bezug))
                ergebnis.append((kennung, ebene, bezug, "erinnert"))
            an = _ziel(daten, ebene, bezug, m)
            faellig = [wer for wer, (minuten, frist) in stand.items()
                       if minuten * 100 >= daten["frist_min"] * daten["eskalation_prozent"] and not frist["eskaliert"]]
            if faellig and an:
                neu = [wer for wer in faellig if eskalation.aufnehmen(db, f"{kennung}:{wer}", GRUND_FRIST, an, p2_runden.gescheitert(
                    db, kennung, ebene, wer, p2_runden.STUFEN[0]) + 1)[1]]  # S-574 (D-2): je Gegenstand eine, auch über mehrere Runden
                for wer in faellig:
                    db.execute("UPDATE p2_fristen SET eskaliert = ? WHERE planung = ? AND ebene = ? AND bezug = ? AND beginn = ?",
                               (ts, kennung, ebene, wer, stand[wer][1]["beginn"]))
                if neu:
                    bus.plattform_senden(db, "planung", an, "escalation.raise", kennung,
                                         f"Planung {kennung}: Die Barriere nach Schritt 1 ist überfällig, es fehlen {', '.join(neu)}. Sie bleibt zu, bis alle Beiträge da sind.", stufe=None)
                    db.execute("UPDATE p2_barrieren SET eskaliert = ? WHERE planung = ? AND ebene = ? AND bezug = ?", (ts, kennung, ebene, bezug))
                    ergebnis.append((kennung, ebene, bezug, "eskaliert"))
    for zeile in db.execute("SELECT gegenstand FROM eskalationen WHERE ende = '' AND grund = ?", (GRUND_FRIST,)).fetchall():
        if zeile["gegenstand"] not in offen:
            eskalation.beenden(db, zeile["gegenstand"], "schritt_1_fertig", GRUND_FRIST)
    for zeile in db.execute(OFFENE_DER_PLANUNG).fetchall():  # Die Planung ist aus der Phase (weiter, verworfen) oder der Bezug aus der Planung
        if zeile["gegenstand"] not in in_phase:
            eskalation.beenden(db, zeile["gegenstand"], "phase_beendet")
    return ergebnis


def fristen_takt(m):
    """Je Durchgang des Takts. Ohne mehrstufige Planung keine Schreibtransaktion."""
    with kern.lesen() as db:
        if (not any(gilt(db, p) for p in db.execute("SELECT * FROM planungen WHERE status IN ('einheiten', 'teams')").fetchall())
                and not db.execute(OFFENE_DER_PLANUNG).fetchone()):
            return []
    with kern.transaktion() as db:
        return fristen(db, m)
