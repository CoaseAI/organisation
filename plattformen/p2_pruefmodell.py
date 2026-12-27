"""S-565 (G-51, Z-40 k1): Das Prüfmodell der P2 prüft Abhängigkeiten zu Einheiten, Plattformen, Artefakten und Rechten.

Vermutung: Der E-PO (Feature) oder T-PO (Story) nennt, wovon sein Eintrag vermutlich abhängt. Im Refinement wird jede zugesagt oder mit Grund verworfen, eine
offene sperrt den Abschluss (`vermutung_offen`). Prüfbericht: Das Prüfmodell bekommt das Paket der Einheit bzw. des Teams (Einträge, Vermutungen, Kanten, die übrigen
Features und Stories der Planung und was es im Modell an Einheiten, Plattformen und Rechten gibt) und antwortet je Art zu jedem Eintrag, gebunden an den sha256 des Pakets. Ohne bestandenen Bericht zum
heutigen Paket keine Marke Schritt 1, kein fertig und keine Freigabe (`pruefmodell_offen`).

Dieses Modul ruft kein Modell auf. Wer prüft, steht in `p2_pruefer`, das erteilt nur der Gründer (`./firma p2 pruefer-benennen`). Kein Werkzeug und kein Befehl ruft
`pruefung_abgeben`, `vermutung_melden` und `vermutung_klaeren` auf.

Jeder Bericht prüft genau einen Schritt: die erste Fassung (P2.4, P2.14), Refinement 1 (P2.7, P2.17) oder Refinement 2 (P2.9, P2.19). Die Plattform bestimmt, welcher
dran ist, und fertig braucht die letzten beiden (`_schritt`, `bestanden`).

S-566 (H-11 Teil C-E1): Welches Prüfmodell welche Schritte der P2 mit welchen Regeln prüft, liegt in `p2_pruefmodelle.json` fest. Der Stand der Datei steht im
Paket, ein Bericht zu einem anderen Stand zählt nicht. `kalibrieren` misst ein Prüfmodell an Fällen mit bekanntem Mangel. Checked by: tests/test_c_k1_p2.py.
"""
import json
import re
from pathlib import Path

import handlung_weg
import kern
import p2
import p2_halt
import p2_runden
import profile

ARTEN = ("einheit", "plattform", "artefakt", "recht")
SCHWEREN = ("hoch", "mittel")  # belegt ist nur hoch, mittel ist Annahme für „sperrt nicht“ (Festlegung 6)
OHNE_REGEL = "urteil"  # G-16: Einwand ohne Regel-ID, er sperrt nicht
REGELN = {f"G-51:{art}": art for art in ARTEN}
BERICHT_FELDER = {"paket_sha256", "schritte", "geprueft", "befunde", "text"}
BEFUND_FELDER = {"regel", "art", "kennung", "schwere", "text", "quelle"}

DATEI = Path(__file__).resolve().parent / "p2_pruefmodelle.json"
# S-566: Diese Werte kann die Datei weder ändern noch ergänzen. Andere Schritte, Regeln oder Läufe brauchen eine Änderung am Code.
FEST = {"version": 1, "modelle": {ebene: {"schritte": schritte, "regeln": list(REGELN), "sperrt": ["hoch"], "urteilstext": True}
                                  for ebene, schritte in (("einheit", ["P2.4", "P2.7", "P2.9"]), ("team", ["P2.14", "P2.17", "P2.19"]))}}
LAEUFE = 2
KALIBRIERUNG_SHA256 = "9e4d22ef5f42e7c01333cf02c63ec387184324e624495bd0ef2574702ec13f42"  # Läufe und Fälle: Eine andere Messlatte braucht eine Änderung am Code.


def modelle(daten=None):
    """Die festgelegten Prüfmodelle samt Kalibrierfällen; sonst verweigert mit `p2_pruefmodelle_ungueltig`."""
    import planung
    try:
        daten = json.loads(DATEI.read_text(encoding="utf-8")) if daten is None else daten
        gueltig = ({k: daten[k] for k in FEST} == FEST and set(daten) == {"_", "kalibrierung", *FEST} and type(daten["version"]) is int
                   and all(type(x["urteilstext"]) is bool for x in daten["modelle"].values())
                   and daten["kalibrierung"]["laeufe"] == LAEUFE and planung._sha256_kanonisch(daten["kalibrierung"]) == KALIBRIERUNG_SHA256)
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        gueltig = False
    if not gueltig:
        raise kern.Verweigert("p2_pruefmodelle_ungueltig")
    return daten


def modelle_sha256():
    import planung
    return planung._sha256_kanonisch(modelle())


def _fall(fall, ebene):
    """Das Paket eines Kalibrierfalls. Es hat die Form von `paket`, ohne den erwarteten Befund und ohne den Namen des Falls: Eintrag K-1 der Einheit A, dazu ein
    Feature KF-2 der Einheit B, mit oder ohne angenommene Kante dorthin."""
    import planung
    feature = "K-1" if ebene == "einheit" else "KF-1"
    eintrag = {"id": "K-1", "was": fall["was"], "fuer_wen": "Nutzer", "wozu": "Nutzen", "konsequenz": "Lücke", "qualitaet": "hoch", "einheit": "A", "etappe": "1",
               "stand": "", "kriterien": []}
    if ebene == "einheit":
        eintrag.update(parent="KZ-1", teams=["A1"])
    else:
        eintrag.update(parent=feature, team="A1", aendert="keine", braucht="keine", erzeugt="keine")
    inhalt = {"planung": "K", "ebene": ebene, "bezug": "A" if ebene == "einheit" else "A1", "schritte": FEST["modelle"][ebene]["schritte"][:1],
              "pruefmodelle_sha256": modelle_sha256(), "eintraege": [eintrag],
              "vermutungen": [{"id": f"KV-{n}", "eintrag": "K-1", "art": art, "bezug": bezug, "grund": "vermutlich", "status": status, "geklaert_grund": ""}
                              for n, (art, bezug, status) in enumerate(fall["vermutungen"], 1)],
              "features": [{"id": nr, "einheit": einheit, "etappe": "1", "was": was, "fuer_wen": "Nutzer", "wozu": "Nutzen", "teams": [f"{einheit}1"]}
                           for nr, einheit, was in ((feature, "A", fall["was"]), ("KF-2", "B", "Ein Ergebnis liefern"))],
              "feature_kanten": [{"von": feature, "auf": "KF-2", "status": "angenommen"}] if fall["kante"] else [], "stories": [], "story_kanten": [],
              "umfeld": {"einheit": ["A", "B"], "plattform": list(profile.PLATTFORMEN), "recht": ["info.share"]}}
    return {**inhalt, "paket_sha256": planung._sha256_kanonisch(inhalt)}


def kalibrieren(laeufer, ebene):
    """Misst ein Prüfmodell (`laeufer`: Paket -> Bericht) an allen Fällen, je Fall in jedem Lauf. Ein Fall ohne den erwarteten sperrenden Befund, ein falscher
    Alarm und ein ungültiger Bericht fallen durch. Nur die Messung: Sie erteilt keine Identität."""
    daten, falsch = modelle(), []
    for lauf in range(1, LAEUFE + 1):
        for fall in daten["kalibrierung"]["faelle"]:
            paket_ = _fall(fall, ebene)
            try:
                bericht = laeufer(json.loads(json.dumps(paket_)))
                bericht_pruefen(bericht, paket_)
            except kern.Verweigert as fehler:
                falsch.append((lauf, fall["name"], fehler.grund))
                continue
            gefunden = {b["regel"] for b in bericht["befunde"] if b["schwere"] == "hoch" and b["regel"] != OHNE_REGEL}
            if gefunden != ({fall["erwartet"]} - {None}):
                falsch.append((lauf, fall["name"], "befund_falsch"))
    return {"bestanden": not falsch, "falsch": falsch}


def umfeld(m):
    """Was es im Modell gibt, gegen das eine Abhängigkeit geprüft wird. Artefakte führt das Modell nicht, dort ist der Bezug frei."""
    rechte = {r for b in m["blueprints"].values() for feld in ("autonom", "freigabe", "tabu") for r in b.get(feld) or []}
    return {"einheit": sorted(m["units"]), "plattform": sorted(profile.PLATTFORMEN), "recht": sorted(rechte)}


# --- Vermutungen -----------------------------------------------------------

def _eigener_eintrag(db, eintrag_id, wer, m):
    """(Eintrag, Planung, Ebene, Bezug) für den planenden PO des Eintrags in der passenden Phase."""
    import planung
    eintrag = db.execute("SELECT * FROM eintraege WHERE id = ? AND ebene IN ('feature', 'story')", (eintrag_id or "",)).fetchone()
    plan = planung.planung_von(db, eintrag_id) if eintrag is not None else None
    if plan is None or eintrag["status"] in planung.ENDE:
        raise kern.Verweigert("eintrag_nicht_in_planung")
    if not p2.gilt(db, plan):
        raise kern.Verweigert("p2_ausgeschaltet")
    feature = eintrag["ebene"] == "feature"
    if plan["status"] != ("einheiten" if feature else "teams"):
        raise kern.Verweigert("planung_nicht_offen", status=plan["status"])
    if not (kern.einheit_des_po(wer, m) == eintrag["einheit"] if feature else kern.ist_team_po(wer, eintrag["team"], m)):
        raise kern.Verweigert("nur_planender_po")
    p2_halt.eintrag_pruefen(db, plan, eintrag)  # S-568 (D-8)
    return eintrag, plan, *(("einheit", eintrag["einheit"]) if feature else ("team", eintrag["team"]))


@kern.antwortet
def vermutung_melden(eintrag_id, art, bezug, grund):
    """Eine vermutete Abhängigkeit des eigenen Eintrags. Weigert art_unbekannt, bezug_unbekannt (Einheit, Plattform oder Recht steht nicht im Modell), duplikat."""
    m = kern.modell()
    wer = kern.ich(m)["id"]
    kern.pflicht(bezug=bezug, grund=grund)
    if art not in ARTEN:
        raise kern.Verweigert("art_unbekannt", erlaubt=list(ARTEN))
    if art in umfeld(m) and bezug not in umfeld(m)[art]:
        raise kern.Verweigert("bezug_unbekannt", art=art, bezug=bezug)
    with kern.transaktion() as db:
        eintrag, plan, ebene, name = _eigener_eintrag(db, eintrag_id, wer, m)
        if db.execute("SELECT 1 FROM p2_vermutungen WHERE planung = ? AND eintrag = ? AND art = ? AND bezug = ?", (plan["id"], eintrag_id, art, bezug)).fetchone():
            raise kern.Verweigert("duplikat")
        kennung = kern.neue_id(db, "VM")
        db.execute("INSERT INTO p2_vermutungen (id, planung, eintrag, art, bezug, grund, status, von, ts) VALUES (?, ?, ?, ?, ?, ?, 'offen', ?, ?)",
                   (kennung, plan["id"], eintrag_id, art, bezug, grund, wer, kern.jetzt_iso()))
        import planung
        planung._marke_loeschen(db, plan["id"], ebene, name)
        kern.nachweis("planung.vermutung", {"id": kennung, "planung": plan["id"], "eintrag": eintrag_id, "art": art}, db=db)
    return {"id": kennung, "status": "offen"}


def _kante_zur_einheit(db, plan, eintrag, einheit):
    """Gibt es eine angenommene Abhängigkeit des Features (bei einer Story: ihres Features) zu einem lebenden Feature der Einheit? Eine Story-Kante über Einheiten
    gilt nur, wenn eine Feature-Kante sie trägt. Innerhalb der eigenen Einheit stimmt der PO selbst ab. Ohne `einheit`: zu irgendeiner."""
    import planung
    if einheit is not None and eintrag["einheit"] == einheit:
        return True
    feature = eintrag["id"] if eintrag["ebene"] == "feature" else eintrag["parent"]
    return any(z["status"] not in planung.ENDE and einheit in (None, z["einheit"]) for z in db.execute(
        "SELECT e.status, e.einheit FROM abhaengigkeiten a JOIN eintraege e ON e.id = a.auf_feature WHERE a.planung = ? AND a.von_feature = ? AND a.status = 'angenommen'",
        (plan["id"], feature)))


def _erzeugt(db, plan, eintrag, artefakt):
    """Nennt eine andere lebende Story der Planung das Artefakt in `erzeugt`?"""
    import planung
    return any(artefakt in re.split(r"[\s,;]+", s["erzeugt"]) for s in planung._stories(db, [f["id"] for f in planung._features(db, plan["id"])])
               if s["id"] != eintrag["id"] and s["status"] not in planung.ENDE)


def zusage_fehlt(db, plan, eintrag, art, bezug, m):
    """Gegenprobe einer Zusage, kein PO stellt sie sich selbst aus: zu einer Einheit die angenommene Kante (`kante_fehlt`), zu einer Plattform ihr Platz im
    Modell, zu einem Recht eine beteiligte Rolle, die es autonom oder mit Freigabe hat und nicht als Tabu, zu einem Artefakt eine andere Story der Planung, die
    es erzeugt, oder eine angenommene Kante des Features (`zusage_ohne_beleg`). Leer: belegt. Was als Beleg zählt, ist Annahme, dem Architekten vorzulegen."""
    import planung
    if art == "einheit":
        return "" if _kante_zur_einheit(db, plan, eintrag, bezug) else "kante_fehlt"
    if art == "plattform":
        belegt = bezug in umfeld(m)["plattform"]
    elif art == "recht":
        po = planung.einheiten(m).get(eintrag["einheit"]) if eintrag["ebene"] == "feature" else m["teams"].get(eintrag["team"], {}).get("po_agent")
        blueprints = [kern.blueprint_von(m["agents"][a], m) for a in {po, *(agent for _, agent in p2.pflichtrollen(db, eintrag, m))} if a in m["agents"]]
        belegt = any(bezug in [*(b.get("autonom") or []), *(b.get("freigabe") or [])] and bezug not in (b.get("tabu") or []) for b in blueprints)
    else:
        belegt = _erzeugt(db, plan, eintrag, bezug) or _kante_zur_einheit(db, plan, eintrag, None)
    return "" if belegt else "zusage_ohne_beleg"


@kern.antwortet
def vermutung_klaeren(vermutung_id, zugesagt, grund):
    """Refinement 1: Die Vermutung ist zugesagt (True) oder mit Grund verworfen (False). Zugesagt nur mit Beleg (`zusage_fehlt`:
    kante_fehlt, zusage_ohne_beleg). Weigert vermutung_unbekannt, status_falsch, phase_nicht_frei."""
    m = kern.modell()
    wer = kern.ich(m)["id"]
    kern.pflicht(grund=grund)
    if not isinstance(zugesagt, bool):
        raise kern.Verweigert("zugesagt_ungueltig")
    with kern.transaktion() as db:
        zeile = db.execute("SELECT * FROM p2_vermutungen WHERE id = ?", (vermutung_id or "",)).fetchone()
        if zeile is None:
            raise kern.Verweigert("vermutung_unbekannt")
        eintrag, plan, ebene, name = _eigener_eintrag(db, zeile["eintrag"], wer, m)
        if zeile["status"] != "offen" or zeile["planung"] != plan["id"]:
            raise kern.Verweigert("status_falsch", status=zeile["status"])
        p2.phase_pruefen(db, plan, ebene, name, m)
        fehlt = zusage_fehlt(db, plan, eintrag, zeile["art"], zeile["bezug"], m) if zugesagt else ""
        if fehlt:
            raise kern.Verweigert(fehlt, art=zeile["art"], bezug=zeile["bezug"],
                                  ersatz="Zur Einheit: abhaengigkeit_anfragen, erst die angenommene Kante sagt sie zu. Sonst mit Grund verwerfen.")
        status = "zugesagt" if zugesagt else "verworfen"
        db.execute("UPDATE p2_vermutungen SET status = ?, geklaert_grund = ?, geklaert_von = ?, geklaert = ? WHERE id = ?",
                   (status, grund, wer, kern.jetzt_iso(), vermutung_id))
        kern.nachweis("planung.vermutung_klaeren", {"id": vermutung_id, "status": status}, db=db)
    return {"id": vermutung_id, "status": status}


def vermutungen_offen(db, kennung, ebene, bezug):
    eigene = {e["id"] for e in p2._eintraege(db, kennung, ebene, bezug)}
    return [z["id"] for z in db.execute("SELECT id, eintrag FROM p2_vermutungen WHERE planung = ? AND status = 'offen' ORDER BY rowid", (kennung,)) if z["eintrag"] in eigene]


# --- Paket und Bericht -----------------------------------------------------

def _schritt(db, kennung, ebene, bezug, kanten_sha256):
    """Der Schritt, den der nächste Bericht prüft: erste Fassung bis zur Marke Schritt 1, dann Refinement 1 (Kanten und Vermutungen), dann Refinement 2. Ändern
    sich die Kanten, ist wieder Refinement 1 zu prüfen; ein geänderter Eintrag allein nimmt nur Refinement 2 zurück."""
    import planung
    erster, kanten, letzter = FEST["modelle"][ebene]["schritte"]
    if not planung._marke(db, kennung, p2.MARKE[ebene], bezug):
        return erster
    berichte = _urteile(db, kennung, ebene, bezug, kanten, "kanten_sha256", kanten_sha256)
    if berichte and {u for paket_, u in berichte if paket_ == berichte[-1][0]} == {"bestanden"}:
        return letzter
    return kanten


def _story_kanten(db):
    """[(story, vorgaengerin)] ohne die Kanten der Adhoc (S-590), wie `planung._kanten`: Sie entstehen im Betrieb und sind kein Planinhalt."""
    return [(z["story"], z["vorgaengerin"]) for z in db.execute(
        "SELECT story, vorgaengerin FROM story_vorgaenger WHERE vorgaengerin NOT IN (SELECT id FROM eintraege WHERE ebene = 'adhoc') ORDER BY story, vorgaengerin")]


def paket(db, kennung, ebene, bezug, m):
    """Das Eingabepaket des Prüfmodells. `paket_sha256` bindet alles außer dem Umfeld; von ihm zählt nur, ob es den Bezug jeder Vermutung noch gibt. Sonst
    entwertete jedes neue Recht eines unbeteiligten Blueprints alle Berichte aller Planungen. Von fremden Einträgen zählt, was im Paket steht, nicht ihr Stand."""
    import planung
    eintraege = sorted(p2._eintraege(db, kennung, ebene, bezug), key=lambda e: e["id"])
    ids = {e["id"] for e in eintraege}
    features = sorted((f for f in planung._features(db, kennung) if f["status"] not in planung.ENDE), key=lambda f: f["id"])
    stories, story_kanten, eigene_features = [], [], ids
    if ebene == "team":
        stories = sorted((s for s in planung._stories(db, [f["id"] for f in features]) if s["status"] not in planung.ENDE and s["id"] not in ids), key=lambda s: s["id"])
        eigene_features = {e["parent"] for e in eintraege}
        story_kanten = [[story, vor] for story, vor in _story_kanten(db) if story in ids or vor in ids]
    vermutungen = [dict(z) for z in db.execute(
        "SELECT id, eintrag, art, bezug, grund, status, geklaert_grund FROM p2_vermutungen WHERE planung = ? ORDER BY rowid", (kennung,)) if z["eintrag"] in ids]
    feature_kanten = [dict(z) for z in db.execute("SELECT von_feature AS von, auf_feature AS auf, status FROM abhaengigkeiten WHERE planung = ? ORDER BY rowid", (kennung,))
                      if z["von"] in eigene_features or z["auf"] in eigene_features]
    modelle()
    kanten_sha256 = _kanten_sha256({"vermutungen": vermutungen, "feature_kanten": feature_kanten, "story_kanten": story_kanten})
    inhalt = {
        "planung": kennung, "ebene": ebene, "bezug": bezug, "schritte": [_schritt(db, kennung, ebene, bezug, kanten_sha256)], "pruefmodelle_sha256": modelle_sha256(),
        "eintraege": [_eintrag_im_paket(db, e) for e in eintraege],
        "vermutungen": vermutungen,
        "features": [{**{feld: f[feld] for feld in ("id", "einheit", "etappe", "was", "fuer_wen", "wozu")}, "teams": planung._feature_teams(db, f["id"])} for f in features],
        "feature_kanten": feature_kanten,
        "stories": [{feld: s[feld] for feld in ("id", "parent", "team", "was", *planung.STORY_PFLICHTFELDER)} for s in stories],
        "story_kanten": story_kanten,
    }
    da = umfeld(m)
    bezuege = [[v["id"], v["bezug"] in da[v["art"]]] for v in vermutungen if v["art"] in da]
    return {**inhalt, "umfeld": da, "paket_sha256": planung._sha256_kanonisch({**inhalt, "bezug_im_umfeld": bezuege})}


def _eintrag_im_paket(db, eintrag):
    """Ein eigener Eintrag mit allen Feldern, aus denen eine Abhängigkeit hervorgeht, seinen Kriterien und seinem Stand."""
    import planung
    story = eintrag["ebene"] == "story"
    felder = ("id", "was", "fuer_wen", "wozu", "konsequenz", "qualitaet", "parent", "einheit", "etappe", *(("team", *planung.STORY_PFLICHTFELDER) if story else ()))
    return {**{feld: eintrag[feld] for feld in felder}, **({} if story else {"teams": planung._feature_teams(db, eintrag["id"])}), "stand": p2.eintrag_stand(db, eintrag),
            "kriterien": [[k["schluessel"], k["messbar"]] for k in db.execute(
                "SELECT schluessel, messbar FROM kriterien k WHERE eintrag = ? AND version = (SELECT MAX(version) FROM kriterien WHERE eintrag = k.eintrag "
                "AND schluessel = k.schluessel) ORDER BY schluessel", (eintrag["id"],))]}


def bericht_pruefen(bericht, zu):
    """Der Bericht zu genau diesem Paket; sonst verweigert. Je Art muss er jeden Eintrag des Pakets als geprüft nennen (`pruefmodell_unvollstaendig`). Liefert
    das Urteil, die Plattform rechnet es: nicht_bestanden, sobald ein Befund hoch ist und eine Regel-ID hat."""
    ids = sorted(e["id"] for e in zu["eintraege"])
    if not isinstance(bericht, dict) or set(bericht) != BERICHT_FELDER or not isinstance(bericht["geprueft"], dict) or not isinstance(bericht["befunde"], list):
        raise kern.Verweigert("pruefmodell_bericht_ungueltig")
    if not isinstance(bericht["text"], str) or not bericht["text"].strip():  # S-566, T-34
        raise kern.Verweigert("urteil_ohne_text")
    if bericht["paket_sha256"] != zu["paket_sha256"]:
        raise kern.Verweigert("pruefmodell_fremdes_paket")
    if bericht["schritte"] != zu["schritte"]:
        raise kern.Verweigert("pruefmodell_unvollstaendig", schritte=zu["schritte"])
    fehlt = [art for art in ARTEN if not isinstance(bericht["geprueft"].get(art), list) or sorted(map(str, bericht["geprueft"][art])) != ids]
    if fehlt or set(bericht["geprueft"]) != set(ARTEN):
        raise kern.Verweigert("pruefmodell_unvollstaendig", arten=fehlt)
    for nummer, befund in enumerate(bericht["befunde"]):
        if (not isinstance(befund, dict) or set(befund) != BEFUND_FELDER or not all(isinstance(w, str) and w.strip() for w in befund.values())
                or befund["art"] not in ARTEN or befund["kennung"] not in ids or befund["schwere"] not in SCHWEREN):
            raise kern.Verweigert("pruefmodell_befund_ungueltig", befund=nummer)
        if befund["regel"] != OHNE_REGEL and REGELN.get(befund["regel"]) != befund["art"]:
            raise kern.Verweigert("regel_id_unbekannt", befund=nummer, regel=befund["regel"])
    return "nicht_bestanden" if any(b["schwere"] == "hoch" and b["regel"] != OHNE_REGEL for b in bericht["befunde"]) else "bestanden"


def unabhaengig_pruefen(db, kennung, wer, m):
    """Das Prüfmodell ist nie Architekt, Stab oder jemand aus einer beteiligten Einheit."""
    import planung
    einheiten = set(planung.einheiten_der_planung(db, kennung, m))
    team = next((t for t, d in m["teams"].items() if wer in (d.get("po_agent"), d.get("teamcoach_agent"), *(d.get("umsetzung") or []))
                 and d.get("unit") in einheiten), None)
    if kern.ist_architekt(wer) or wer == kern.STAB_AGENT or m["agents"][wer].get("unit") in einheiten or team:
        raise kern.Verweigert("pruefer_nicht_unabhaengig", wer=wer)


def _kanten_sha256(zu):
    import planung
    return planung._sha256_kanonisch([zu["vermutungen"], zu["feature_kanten"], zu["story_kanten"]])


def _schritt_frei(db, plan, ebene, bezug, zu, m):
    """Niemand bescheinigt einen Schritt, der noch nicht begonnen hat: Refinement 1 erst nach der Barriere, mit geklärten Vermutungen und ohne offene Anfrage zu den
    eigenen Features, Refinement 2 erst ohne offene Anfrage der Planung."""
    erster, kanten, _ = FEST["modelle"][ebene]["schritte"]
    schritt = zu["schritte"][0]
    if schritt == erster:
        return
    p2.phase_pruefen(db, plan, ebene, bezug, m)
    vermutet = vermutungen_offen(db, plan["id"], ebene, bezug)
    if vermutet:
        raise kern.Verweigert("vermutung_offen", luecken=[f"vermutung_offen:{v}" for v in vermutet])
    if ebene != "einheit":
        return
    eigene = {e["id"] for e in zu["eintraege"]}
    anfragen = [z["id"] for z in db.execute("SELECT id, von_feature, auf_feature FROM abhaengigkeiten WHERE planung = ? AND status = 'offen' ORDER BY id", (plan["id"],))
                if schritt != kanten or eigene & {z["von_feature"], z["auf_feature"]}]
    if anfragen:
        raise kern.Verweigert("phase_nicht_frei", anfragen=anfragen, ersatz="Der Bericht folgt, sobald die Anfragen beantwortet sind.")


@kern.antwortet
def pruefung_abgeben(planung_id, ebene, bezug, bericht):
    """Der Bericht des Prüfmodells zu einer Einheit oder einem Team. Weigert p2_ausgeschaltet, planung_nicht_offen, bezug_unbekannt, pruefer_nicht_unabhaengig,
    phase_nicht_frei, vermutung_offen, nur_pruefmodell, pruefung_bereits_da, runde_ohne_impuls, runden_erschoepft, sonst wie `bericht_pruefen`."""
    import planung
    m = kern.modell()
    wer = kern.ich(m)["id"]
    p2.nachziehen(planung_id, m)  # Eine Einheit ohne Feature ist durch Schritt 1, sobald sie das erklärt hat.
    with kern.transaktion() as db:
        plan = planung._planung(db, planung_id)
        if not p2.gilt(db, plan):
            raise kern.Verweigert("p2_ausgeschaltet")
        if plan["status"] not in planung.OFFEN + planung.EINGEFROREN:  # Nach einem Wechsel am Modell lässt sich der Bericht auch in Vorlage und Antrag erneuern.
            raise kern.Verweigert("planung_nicht_offen", status=plan["status"])
        namen = {"einheit": list(planung.einheiten_der_planung(db, planung_id, m)), "team": planung._teams_der_planung(db, planung_id)}.get(ebene, [])
        if bezug not in namen:
            raise kern.Verweigert("bezug_unbekannt", ebene=ebene, bezug=bezug)
        unabhaengig_pruefen(db, planung_id, wer, m)
        if db.execute("SELECT 1 FROM p2_pruefer WHERE agent = ? AND widerrufen = ''", (wer,)).fetchone() is None:
            raise kern.Verweigert("nur_pruefmodell", wer=wer)
        p2_halt.pruefen(db, plan, ebene, bezug)  # S-568 (D-8)
        p2_runden.pruefen(db, plan, ebene, bezug)  # R-P2-3
        zu = paket(db, planung_id, ebene, bezug, m)
        _schritt_frei(db, plan, ebene, bezug, zu, m)
        urteil = bericht_pruefen(bericht, zu)
        if db.execute("SELECT 1 FROM p2_pruefungen WHERE planung = ? AND ebene = ? AND bezug = ? AND paket_sha256 = ? AND wer = ?",
                      (planung_id, ebene, bezug, zu["paket_sha256"], wer)).fetchone():
            raise kern.Verweigert("pruefung_bereits_da")
        kennung = kern.neue_id(db, "P2P")
        db.execute("INSERT INTO p2_pruefungen (id, planung, ebene, bezug, schritt, paket_sha256, kanten_sha256, bericht, urteil, wer, ts) "
                   "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                   (kennung, planung_id, ebene, bezug, zu["schritte"][0], zu["paket_sha256"], _kanten_sha256(zu),
                    json.dumps(bericht, ensure_ascii=False, sort_keys=True), urteil, wer, kern.jetzt_iso()))
        if urteil == "nicht_bestanden":
            p2_runden.scheitert(db, plan, ebene, bezug, zu["paket_sha256"], m)
        p2.fortschreiben(db, planung_id, m)
        kern.nachweis("planung.p2_pruefung", {"id": kennung, "planung": planung_id, "ebene": ebene, "bezug": bezug, "schritt": zu["schritte"][0],
                                              "paket_sha256": zu["paket_sha256"], "urteil": urteil}, db=db)
    return {"id": kennung, "urteil": urteil}


def _urteile(db, kennung, ebene, bezug, schritt_, feld, wert):
    """[(Paket, Urteil)] der Berichte gültiger Identitäten zu diesem Schritt, älteste zuerst."""
    return [(z["paket_sha256"], z["urteil"]) for z in db.execute(
        f"SELECT paket_sha256, urteil FROM p2_pruefungen WHERE planung = ? AND ebene = ? AND bezug = ? AND schritt = ? AND {feld} = ? "
        "AND wer IN (SELECT agent FROM p2_pruefer WHERE widerrufen = '') ORDER BY rowid", (kennung, ebene, bezug, schritt_, wert))]


def bestanden(db, kennung, ebene, bezug, m):
    """Vor der Marke Schritt 1: die Validierung der ersten Fassung (P2.4, P2.14) zum heutigen Paket. Danach die zu den heutigen Kanten und Vermutungen (P2.7, P2.17)
    und die zum heutigen Paket (P2.9, P2.19). Es zählt ein bestandener und kein nicht bestandener Bericht. Ohne Einträge gibt es nichts zu prüfen."""
    zu = paket(db, kennung, ebene, bezug, m)
    if not zu["eintraege"]:
        return True
    kanten = FEST["modelle"][ebene]["schritte"][1]
    if zu["schritte"] == [kanten]:
        return False
    return {u for _, u in _urteile(db, kennung, ebene, bezug, zu["schritte"][0], "paket_sha256", zu["paket_sha256"])} == {"bestanden"}


def offen(db, kennung, ebene, bezug, m, vermutungen=True):
    """`pruefmodell_offen:<Ebene>:<Bezug>` und, sobald das Refinement läuft, `vermutung_offen:<VM-n>`."""
    luecken = [] if bestanden(db, kennung, ebene, bezug, m) else [f"pruefmodell_offen:{ebene}:{bezug}"]
    return luecken + ([f"vermutung_offen:{v}" for v in vermutungen_offen(db, kennung, ebene, bezug)] if vermutungen else [])


# --- Identität des Prüfmodells, nur der Gründer ----------------------------------

def _identitaet(mensch, agent, art):
    import planpruefung
    handlung_weg.nur_gruender_terminal(mensch, art)
    akteur = kern.mensch_pruefen(mensch)
    with kern.transaktion() as db:
        zeile = db.execute("SELECT widerrufen FROM p2_pruefer WHERE agent = ?", (agent,)).fetchone()
        if art == "p2.pruefer_benennen":
            planpruefung.benennbar_pruefen(agent)
            if zeile is not None:  # Auch eine widerrufene: Neu erteilt würden ihre alten Berichte wieder gelten.
                raise kern.Verweigert("identitaet_widerrufen" if zeile["widerrufen"] else "identitaet_bereits_da", agent=agent)
            db.execute("INSERT INTO p2_pruefer (agent, erteilt) VALUES (?, ?)", (agent, kern.jetzt_iso()))
        else:
            if zeile is None or zeile["widerrufen"]:
                raise kern.Verweigert("nur_pruefmodell", wer=agent)
            db.execute("UPDATE p2_pruefer SET widerrufen = ? WHERE agent = ?", (kern.jetzt_iso(), agent))
        kern.nachweis(art, {"agent": agent}, akteur=akteur, db=db)
    return {"agent": agent}


@kern.antwortet
def pruefer_benennen_mensch(mensch, agent):
    """`./firma p2 pruefer-benennen <agent>`: nur der Gründer im eigenen Terminal. Werkzeug, Recht und Modellstart bekommt der Agent damit nicht."""
    return _identitaet(mensch, agent, "p2.pruefer_benennen")


@kern.antwortet
def pruefer_widerrufen_mensch(mensch, agent):
    """`./firma p2 pruefer-widerrufen <agent>`: Seine Berichte zählen nicht mehr; endgültig."""
    return _identitaet(mensch, agent, "p2.pruefer_widerrufen")
