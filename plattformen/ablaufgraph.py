"""S-495 (Z-39 B-k1; Träger ON-k2, R-12, R-31, RN-9): Ablaufgraph einer Planung.

Knoten sind die Einträge der Planung (Story, Feature, Epic, Ziel), die Planung selbst und, worauf ihre Arbeit wartet: Außenschritte, Kriterien, Termine und
Freigaben; dazu je Kriterium mit benannter Prüfung oder Prüfskript (Regel messlauf_gezaehlt) der Prüfskript-Messlauf (S-503) und je Feature das
Review des Architekten (S-497); dazu Ticket und Change (S-572) und der Adhoc (S-590), auf den eine Story wartet. Ein Knoten heißt `<art>:<kennung>`, etwa `story:S-1`, `kriterium:F-2:f1` oder `termin:2027-01-15` (ein festes Datum, UTC). Eine Kante ist gerichtet:
(von, nach) heißt, `nach` wird erst fertig oder ziehbar, wenn `von` erfüllt ist.

Der Graph entsteht bei jedem Aufruf aus den vorhandenen Tabellen und ist darum immer der Stand der Datenbank; gleiche Datenbank, gleicher Graph. Gespeichert ist
nur, was keine Tabelle kennt: ausdrückliche Kanten auf eine Story in `ablauf_kanten`, auch über Planungen und Ziele hinweg. Solange eine davon offen ist, wartet
die Story (`planung.vorgaenger_offen`, also `ziehen`, Takt, Abnahme und Einarbeiten). Setzen und entfernen kann sie nur der Code der Plattform (`kante_setzen`,
`kante_entfernen`): Kein Werkzeug und kein Befehl ruft es, denn wer es darf, ist nicht entschieden (OFFEN.md).

Fail-closed: Ein unbekannter Knoten ist nie erfüllt, ein Kreis und ein Knoten ohne Kante werden verweigert (`pruefen`).
Checked by: tests/test_b_k1_ablaufgraph.py."""
import itertools
import json
import re
from datetime import date

import ergebnisse
import kern

EINTRAG = ("story", "feature", "epic", "ziel")
DATUM = re.compile(r"\d{4}-\d{2}-\d{2}")


def knoten_id(art, kennung):
    return f"{art}:{kennung}"


def _datum(kennung):
    """Das Datum eines Termin-Knotens mit festem Datum, sonst None (etwa T-3)."""
    if not DATUM.fullmatch(kennung):
        return None
    try:
        return date.fromisoformat(kennung)
    except ValueError:
        return None


# --- Ein Knoten -----------------------------------------------------------------

def zustand(db, knoten, jetzt=None):
    """{id, art, kennung, status, erfuellt, …} eines Knotens oder None, wenn es ihn nicht gibt. Ein Außenschritt ist nur abgeschlossen erfüllt, eine Freigabe nur
    erteilt, ein Kriterium nur mit dem Ergebnis erfuellt in seiner aktuellen Fassung."""
    art, _, kennung = str(knoten).partition(":")
    import planung  # spät: planung importiert dieses Modul ebenfalls nur spät
    import tickets
    status, fertig, mehr = None, False, {}
    if art in EINTRAG:
        zeile = db.execute("SELECT status FROM eintraege WHERE id = ? AND ebene = ?", (kennung, art)).fetchone()
        if zeile is not None:
            status, fertig = zeile["status"], zeile["status"] in planung.ENDE
            if art == "story":
                mehr = {"knotenzeit": knotenzeit(db, kennung)}  # S-499
    elif art == "adhoc":  # S-590
        zeile = db.execute("SELECT status FROM eintraege WHERE id = ? AND ebene = 'adhoc'", (kennung,)).fetchone()
        if zeile is not None:
            status, fertig = zeile["status"], zeile["status"] in planung.ENDE
    elif art == "planung":
        zeile = db.execute("SELECT status FROM planungen WHERE id = ?", (kennung,)).fetchone()
        if zeile is not None:
            status, fertig = zeile["status"], zeile["status"] in ("freigegeben", "abgeschlossen")
    elif art == "aussenschritt":
        import aussen
        zeile = db.execute("SELECT status, bediener FROM aussenschritte WHERE id = ?", (kennung,)).fetchone()
        if zeile is not None:
            status, fertig = zeile["status"], zeile["status"] == "abgeschlossen"
            mehr = {"bediener": zeile["bediener"], **aussen.angaben(db, kennung)}  # S-496
    elif art == "freigabe":
        zeile = db.execute("SELECT status FROM freigaben WHERE id = ?", (kennung,)).fetchone()
        if zeile is not None:
            status, fertig = zeile["status"], zeile["status"] == "erteilt"
    elif art == "kriterium":
        eintrag, _, schluessel = kennung.rpartition(":")
        stand = ergebnisse.ergebnisse_aktuell(db, eintrag).get(schluessel)
        if stand is not None:
            status, fertig = stand.get("status", "offen"), stand.get("status") == "erfuellt"
            mehr = {"messzeitpunkt": next((k["messzeitpunkt"] for k in _kriterien(db, eintrag) if k["schluessel"] == schluessel), "")}  # S-498
    elif art == "messlauf":
        status, fertig, mehr = _messlauf_stand(db, kennung)
    elif art == "review":
        import backlog
        if db.execute("SELECT 1 FROM eintraege WHERE id = ? AND ebene = 'feature'", (kennung,)).fetchone():
            status, beleg = backlog.review_stand(db, kennung)
            fertig, mehr = status == "erfuellt", {"beleg": beleg}
    elif art == "termin":
        tag = _datum(kennung)
        if tag is not None:
            fertig = (jetzt or kern.jetzt()).date() >= tag
            status = "erreicht" if fertig else "wartet"
        else:
            zeile = db.execute("SELECT status FROM termine WHERE id = ?", (kennung,)).fetchone()
            if zeile is not None:
                status, fertig = zeile["status"], zeile["status"] == "beendet"
    elif art in tickets.KNOTEN:  # S-572
        stand = tickets.knoten(db, art, kennung)
        if stand is not None:
            status, fertig, mehr = stand["status"], stand["erfuellt"], {k: stand[k] for k in ("klasse", "bearbeiter", "faellig", "ausgang")}
    if status is None:
        return None
    return {"id": knoten, "art": art, "kennung": kennung, "status": status, "erfuellt": fertig, **mehr}


# --- S-499: die Wartezeit aus max_parallel als Knotenzeit ------------------------------------

def knotenzeit(db, story):
    """{max_parallel_s, durchgaenge}: wie lange und in wie vielen Durchgängen des Takts die Story nur auf einen freien Platz gewartet hat. Andere Gründe zählen
    nicht. Ein Warten über genau einen Durchgang hat die Dauer 0 (gemessen wird zwischen zwei Durchgängen); sichtbar macht es `durchgaenge`. Gelesen wird nur,
    was `planung.wartezeiten_buchen` und `wartezeit_im_durchgang` gebucht haben, nie die Uhr: gleiche Datenbank, gleiche Knotenzeit."""
    import planung
    zeilen = db.execute("SELECT von_durchgang, bis_durchgang, von, bis FROM wartezeiten WHERE gegenstand = ? AND grund = 'max_parallel'", (story,)).fetchall()
    return {"max_parallel_s": round(sum(planung._sekunden(z["von"], z["bis"]) for z in zeilen)),
            "durchgaenge": sum(z["bis_durchgang"] - z["von_durchgang"] + 1 for z in zeilen)}


# --- S-503 (R-16): der Prüfskript-Messlauf ------------------------------------------------

def _messlauf_stand(db, kennung):
    """(status, erfuellt, {pruefung, laeufe}) des Messlaufs zu einem Kriterium mit benannter Prüfung, sonst (None, False, {}). Erfüllt ist er, wenn am
    berichteten Commit jeder nicht verworfenen Story darunter (an einer Story: ihr eigener) der jüngste Lauf dieser Prüfung grün ist. Fail-closed: Ein Lauf
    mit Auswahl, ein Lauf an einem anderen Commit oder einer früheren Runde, kein Bericht und eine unbekannte Prüfung zählen nicht. Ausgeführt wird hier nichts."""
    import integration
    import prueflauf
    eintrag, _, schluessel = kennung.rpartition(":")
    k = next((k for k in _kriterien(db, eintrag) if k["schluessel"] == schluessel), None)
    if k is not None and _pruefskript(db, k):
        return _pruefskript_stand(db, k)
    if k is None or not k["pruefung"]:
        return None, False, {}
    stories = db.execute(f"SELECT * FROM eintraege WHERE ebene = 'story' AND status != 'verworfen' AND (id = ? OR id IN ({kern.NACHFAHREN_SQL})) ORDER BY id",
                         (eintrag, eintrag)).fetchall()
    laeufe, zustaende = [], []
    for s in stories:
        stand = integration.berichtet(db, s)
        treffer = next((z for z in db.execute("SELECT id, produkt, commit_hash, zustand FROM messlaeufe WHERE story = ? AND runde = ? AND pruefung = ? "
                                              "AND auswahl = '' AND vergleich = '' ORDER BY rowid DESC", (s["id"], s["runde"], k["pruefung"]))
                        if stand.get(z["produkt"]) == z["commit_hash"]), None)
        laeufe += [treffer["id"]] if treffer else []
        zustaende.append(treffer["zustand"] if treffer else "offen")
    mehr = {"pruefung": k["pruefung"], "laeufe": laeufe}
    if k["pruefung"] not in prueflauf.pruefungen(kern.modell()):
        return "pruefung_unbekannt", False, mehr
    if zustaende and all(z == "gruen" for z in zustaende):
        return "gruen", True, mehr
    return next((z for z in ("rot", "fehler", "laeuft", "angefordert") if z in zustaende), "offen"), False, mehr


def _pruefskript(db, k):
    """Misst die Plattform dieses Kriterium mit einem Prüfskript (Regel messlauf_gezaehlt, S-528)? Sie zählt nur an der Story."""
    import zaehlung
    return (k["pruefart"] == "zahl" and zaehlung.ist_messlauf_form(k["messung"]) and kern.plattform_zaehlt(k)
            and db.execute("SELECT 1 FROM eintraege WHERE id = ? AND ebene = 'story'", (k["eintrag"],)).fetchone() is not None)


def _pruefskript_stand(db, k):
    """(status, erfuellt, {pruefung, laeufe}) des Messlaufs zum Prüfskript-Kriterium: die Messläufe mit genau diesem Zweck (`messlauf_zwecke`) am berichteten
    Commit. Erfüllt ist er, wenn die Zählung (`zaehlung`) daraus ein Ergebnis hat, das die Vorschrift erfüllt, und der jüngste Lauf es liefert. Ein
    übernommener Lauf zählt nicht; was sich nicht lesen lässt, ist nie erfüllt."""
    import integration
    import zaehlung
    m = kern.modell()
    story = db.execute("SELECT * FROM eintraege WHERE id = ?", (k["eintrag"],)).fetchone()
    mehr = {"pruefung": "", "laeufe": []}
    try:
        k = {**dict(k), "form": json.loads(k["messung"])}
        mehr["pruefung"] = zaehlung.messlauf_quelle(k["form"]["quelle"])[0]
        if mehr["pruefung"] not in zaehlung.messlauf_pruefungen(m):
            return "pruefung_unbekannt", False, mehr
        berichtet = integration.berichtet(db, story)
        ziel = zaehlung._messlauf_ziel(k["form"], berichtet, m)
        laeufe = [z for z in zaehlung._messlaeufe_zu(db, story["id"], k, berichtet[ziel[3]], ziel[3]) if not z["ursprung"]] if ziel else []
        if not laeufe:
            return "offen", False, mehr
        mehr["laeufe"] = [laeufe[-1]["id"]]
        ergebnis, grund = zaehlung._messlauf_zaehlen(db, story["id"], k, berichtet, m)
        if ergebnis and ergebnis["beleg"] == laeufe[-1]["id"]:
            fertig = zaehlung.erfuellt(ergebnis["wert"], k["form"]["soll"])
            return "gruen" if fertig else "rot", fertig, mehr
    except (AttributeError, KeyError, TypeError, ValueError):
        return "vorschrift_ungueltig", False, mehr
    return laeufe[-1]["zustand"] if laeufe[-1]["zustand"] not in ("gruen", "rot") else grund or "offen", False, mehr


# --- Der Graph --------------------------------------------------------------------

class _Sammler:
    def __init__(self, db, jetzt):
        self.db, self.jetzt, self.knoten, self.kanten = db, jetzt, {}, set()

    def rein(self, art, kennung):
        name = knoten_id(art, kennung)
        if name not in self.knoten:
            stand = zustand(self.db, name, self.jetzt)
            if stand is None:
                return None
            self.knoten[name] = stand
        return name

    def kante(self, von, nach):
        if von in self.knoten and nach in self.knoten:
            self.kanten.add((von, nach))


def _eintraege(db, kennung):
    """Alle Einträge der Planung: ihre Ziele, die Epics darunter, ihre Features und deren Stories, {id: Zeile}."""
    import planung
    features = planung._features(db, kennung)
    zeilen = [*features, *planung._stories(db, [f["id"] for f in features])]
    for ziel in planung._ziele(db, kennung):
        zeilen += kern.zeilen(db.execute("SELECT * FROM eintraege WHERE id = ? OR (parent = ? AND ebene = 'epic') ORDER BY id", (ziel, ziel)))
    return {z["id"]: z for z in sorted(zeilen, key=lambda z: z["id"])}


def _kriterien(db, eintrag):
    """Die aktuellen Kriterien (höchste Fassung je Schlüssel) eines Eintrags."""
    return kern.zeilen(db.execute(
        "SELECT k.* FROM kriterien k JOIN (SELECT schluessel, MAX(version) AS v FROM kriterien WHERE eintrag = ? GROUP BY schluessel) n "
        "ON k.schluessel = n.schluessel AND k.version = n.v WHERE k.eintrag = ? ORDER BY k.schluessel", (eintrag, eintrag)))


def _planung_sammeln(s, kennung):
    import aussen
    db = s.db
    plan = s.rein("planung", kennung)
    if plan is None:
        raise kern.Verweigert("planung_unbekannt", planung=kennung)
    eintraege = _eintraege(db, kennung)
    name = {e: s.rein(z["ebene"], e) for e, z in eintraege.items()}
    for e, z in eintraege.items():
        if z["ebene"] in ("story", "ziel"):
            s.kante(plan, name[e])
        if z["parent"] in name:
            s.kante(name[e], name[z["parent"]])
        elif z["ebene"] != "ziel":  # Das Ziel ist nachgeplant umgezogen (0.13.0, Block 7), der Eintrag blieb
            s.kante(plan, name[e])
    for e, z in eintraege.items():  # Vorgängerinnen und Feature-Abhängigkeiten
        if z["ebene"] == "story":
            for v in db.execute("SELECT v.vorgaengerin, e.ebene FROM story_vorgaenger v LEFT JOIN eintraege e ON e.id = v.vorgaengerin WHERE v.story = ? "
                                "ORDER BY v.vorgaengerin", (e,)).fetchall():
                s.kante(s.rein(v["ebene"] or "story", v["vorgaengerin"]), name[e])
        elif z["ebene"] == "feature":
            stories = [x for x, y in eintraege.items() if y["ebene"] == "story" and y["parent"] == e]
            for a in db.execute("SELECT auf_feature FROM abhaengigkeiten WHERE von_feature = ? AND status = 'angenommen' ORDER BY auf_feature", (e,)).fetchall():
                for ziel in stories or [e]:
                    s.kante(s.rein("feature", a["auf_feature"]), name[ziel])
    for e, z in eintraege.items():  # S-497 (G-27): Story → Review des Architekten → Feature
        if z["ebene"] == "feature":
            review = s.rein("review", e)
            s.kante(review, name[e])
            for unter, u in eintraege.items():
                if u["parent"] == e:
                    s.kante(name[unter], review)
    schritte = [a for e in eintraege for a in kern.zeilen(db.execute("SELECT * FROM aussenschritte WHERE bezug = ? ORDER BY rowid", (e,)))]
    for e, z in eintraege.items():  # ein Kriterium hält, was auf sein Ergebnis wartet: seinen Eintrag, gemessen am Feature das Feature
        for k in _kriterien(db, e):
            bezug = next((a["bezug"] for a in schritte if a["kriterium"] == f"{e}:{k['schluessel']}" and a["bezug"] in name), None)
            if bezug is None:
                bezug = z["parent"] if z["ebene"] == "story" and kern.misst_aussen(k) and z["parent"] in name else e
            s.kante(s.rein("kriterium", f"{e}:{k['schluessel']}"), name[bezug])
            if k["messzeitpunkt"].startswith("termin:"):  # S-518 (L6): Der Termin der Messung ist ein Knoten vor dem Kriterium
                s.kante(s.rein(*k["messzeitpunkt"].split(":", 1)), knoten_id("kriterium", f"{e}:{k['schluessel']}"))
            lauf = s.rein("messlauf", f"{e}:{k['schluessel']}") if k["pruefung"] or _pruefskript(db, k) else None  # S-503: gemessen wird, sobald alles unter dem Eintrag am Ende ist
            s.kante(lauf, knoten_id("kriterium", f"{e}:{k['schluessel']}"))
            for unter, u in eintraege.items():
                if u["parent"] == e:
                    s.kante(name[unter], lauf)
            if z["ebene"] == "story":
                s.kante(plan, lauf)
    import backlog
    for e, z in eintraege.items():  # S-497: Ein Kriterium „Review des Architekten“ ist Beleg des Reviews
        for k in backlog.review_kriterien(db, e) if z["ebene"] == "feature" else ():
            s.kante(knoten_id("kriterium", f"{e}:{k['schluessel']}"), knoten_id("review", e))
    for e in eintraege:
        for t in db.execute("SELECT schluessel, traeger FROM kriterium_traeger WHERE eintrag = ? ORDER BY schluessel, traeger", (e,)).fetchall():
            s.kante(knoten_id("kriterium", f"{e}:{t['schluessel']}"), knoten_id("kriterium", t["traeger"]))
    for a in schritte:
        schritt, bezug = s.rein("aussenschritt", a["id"]), eintraege[a["bezug"]]
        if a["art"] == "go" and bezug["ebene"] == "story":  # S-442: Ein go-Schritt sperrt seine Story nicht, das Go hängt am Paket
            s.kante(name[bezug["id"]], schritt)
            continue
        if aussen.mit_messbarkeit(a):  # messbar, sobald alles unter dem Bezug am Ende ist
            for e, z in eintraege.items():
                if z["parent"] == bezug["id"]:
                    s.kante(name[e], schritt)
        kriterium = knoten_id("kriterium", a["kriterium"])
        halt = knoten_id("review", a["bezug"]) if a["art"] == "review" and bezug["ebene"] == "feature" else name[bezug["id"]]
        s.kante(schritt, kriterium if a["kriterium"] and kriterium in s.knoten else halt)
    for f in db.execute("SELECT id, art, gegenstand FROM freigaben WHERE art IN ('planung', 'ziel', 'kriterium') ORDER BY rowid").fetchall():
        gegenstand = json.loads(f["gegenstand"])
        if f["art"] == "planung" and gegenstand.get("planung") == kennung or f["art"] == "ziel" and gegenstand.get("eintrag") in name:
            s.kante(s.rein("freigabe", f["id"]), plan)
        elif f["art"] == "kriterium" and gegenstand.get("eintrag") in name:
            kriterium = knoten_id("kriterium", f"{gegenstand['eintrag']}:{gegenstand.get('schluessel', '')}")
            s.kante(s.rein("freigabe", f["id"]), kriterium if kriterium in s.knoten else name[gegenstand["eintrag"]])
    for t in db.execute("SELECT id, story, planung FROM termine ORDER BY rowid").fetchall():
        if t["story"] in name:
            s.kante(s.rein("termin", t["id"]), name[t["story"]])
        elif t["planung"] == kennung:
            s.kante(s.rein("termin", t["id"]), plan)
    import tickets
    for von, nach in tickets.kanten(db, kennung):  # S-572 (H-22): Change → Ticket → Story
        s.kante(s.rein(*von.split(":", 1)), s.rein(*nach.split(":", 1)))
    for k in db.execute("SELECT von, nach FROM ablauf_kanten ORDER BY von, nach").fetchall():
        if k["nach"] in s.knoten or k["von"] in s.knoten:
            von, nach = (s.rein(*k[feld].partition(":")[::2]) for feld in ("von", "nach"))
            s.kante(von, nach)


def graph(db, *planungen, jetzt=None):
    """{knoten: {id: {id, art, kennung, status, erfuellt, …}}, kanten: [(von, nach)]} der genannten Planungen, beides sortiert. Nur lesend."""
    s = _Sammler(db, jetzt or kern.jetzt())
    for kennung in planungen:
        _planung_sammeln(s, kennung)
    return {"knoten": dict(sorted(s.knoten.items())), "kanten": sorted(s.kanten)}


# --- Regeln des Graphen -------------------------------------------------------------

def ohne_kante(g):
    """Knoten, an denen keine Kante hängt. Soll: 0."""
    beruehrt = {ende for kante in g["kanten"] for ende in kante}
    return sorted(set(g["knoten"]) - beruehrt)


def kreis(g):
    """Die Knoten, die auf einem Kreis liegen, sortiert. Soll: 0."""
    rest, kanten = set(g["knoten"]), set(g["kanten"])
    while True:
        kanten = {(v, n) for v, n in kanten if v in rest and n in rest}
        bleibt = {v for v, _ in kanten} & {n for _, n in kanten}  # wer keinen Ein- oder keinen Ausgang hat, liegt auf keinem Kreis
        if bleibt == rest:  # übrig sind Kreise und Wege zwischen zwei Kreisen; auf einem Kreis liegt, wer zu sich selbst zurückführt
            return sorted(k for k in rest if any(erreicht(kanten, n, k) for v, n in kanten if v == k))
        rest = bleibt


def ungerichtet(g):
    """Paare, die in beiden Richtungen stehen, und Schlingen. Soll: 0."""
    kanten = set(g["kanten"])
    return sorted((v, n) for v, n in kanten if v == n or (v < n and (n, v) in kanten))


def pruefen(g):
    """Verweigert `kante_unbekannt`, `kante_ungerichtet`, `kreis` und `knoten_ohne_kante`, jeweils mit den Stellen."""
    fremd = sorted((v, n) for v, n in g["kanten"] if v not in g["knoten"] or n not in g["knoten"])
    if fremd:
        raise kern.Verweigert("kante_unbekannt", kanten=fremd)
    if ungerichtet(g):
        raise kern.Verweigert("kante_ungerichtet", kanten=ungerichtet(g))
    if kreis(g):
        raise kern.Verweigert("kreis", knoten=kreis(g))
    if ohne_kante(g):
        raise kern.Verweigert("knoten_ohne_kante", knoten=ohne_kante(g))
    return True


def erreicht(kanten, start, ziel):
    """Führt ein Weg entlang der Kanten von `start` nach `ziel`?"""
    weiter = {}
    for von, nach in kanten:
        weiter.setdefault(von, []).append(nach)
    offen, gesehen = [start], set()
    while offen:
        knoten = offen.pop()
        if knoten == ziel:
            return True
        if knoten not in gesehen:
            gesehen.add(knoten)
            offen.extend(weiter.get(knoten, ()))
    return False


def schliesst_kreis(db, von, nach, *planungen):
    """Schlösse die neue Kante (von, nach) einen Kreis? Gezählt wird, was noch nicht fertig ist: Ein Knoten am Ende wartet auf nichts (wie `planung._wartet_auf`).
    Neben den genannten zählt jede Planung, aus der eine ausdrückliche Kante kommt oder in die eine führt. „Ziehbar“ und „fertig“ sind im Graphen derselbe Knoten;
    darum zählt hier zusätzlich `_erst_nach_arbeit`: Sonst sperrte sich eine Story selbst, die auf ihren eigenen Messlauf wartet."""
    return erreicht(_offene_kanten(db, *planungen), nach, von)


def _offene_kanten(db, *planungen):
    """Die Kanten, mit denen `schliesst_kreis` rechnet."""
    alle = {p for p in planungen if p}
    for k in db.execute("SELECT von, nach FROM ablauf_kanten").fetchall():
        alle |= {_planung_des(db, k["von"]), _planung_des(db, k["nach"])} - {""}
    g = graph(db, *sorted(alle))
    fertig = {i for i, k in g["knoten"].items() if k["art"] in EINTRAG and k["erfuellt"]}
    return [(v, n) for v, n in [*g["kanten"], *_erst_nach_arbeit(g)] if v not in fertig and n not in fertig]


def _erst_nach_arbeit(g):
    """Kanten vom Eintrag zu seinen Kriterien und von der Story zu ihrem Messlauf: Beide werden erst mit der getanen Arbeit erfüllt. Nur für die Kreisprüfung, im
    Graphen selbst schlössen sie jeden Knoten zum Kreis. Ein Kriterium über der Story, das an einem anderen Eintrag gemessen wird, wartet nicht auf seinen eigenen."""
    eintraege = {k["kennung"]: i for i, k in g["knoten"].items() if k["art"] in EINTRAG}
    kanten, neu = set(g["kanten"]), []
    for i, k in g["knoten"].items():
        oben = eintraege.get(k["kennung"].rpartition(":")[0]) if k["art"] in ("kriterium", "messlauf") else None
        if oben and (oben.startswith("story:") or (k["art"] == "kriterium" and (i, oben) in kanten)):
            neu.append((oben, i))
    return neu


# --- Ausdrückliche Kanten (nur Code der Plattform) ---------------------------------------

def _knoten_pruefen(db, knoten):
    stand = zustand(db, knoten)
    if stand is None:
        raise kern.Verweigert("knoten_unbekannt", knoten=str(knoten))
    return stand


def _planung_des(db, knoten):
    """Die Planung, in deren Graph der Knoten liegt, sonst leer (festes Datum, Unbekanntes)."""
    import planung
    import tickets
    art, _, kennung = str(knoten).partition(":")
    if art in tickets.KNOTEN:
        return tickets.planung_des(db, kennung)
    if art == "adhoc":  # S-590: in der Planung der Story, die auf ihn wartet
        zeile = db.execute("SELECT blockiert FROM adhoc WHERE id = ?", (kennung,)).fetchone()
        return _planung_des(db, f"story:{zeile['blockiert']}") if zeile else ""
    eintrag = kennung if art in (*EINTRAG, "review") else kennung.rpartition(":")[0] if art in ("kriterium", "messlauf") else ""
    if art == "planung":
        return kennung if db.execute("SELECT 1 FROM planungen WHERE id = ?", (kennung,)).fetchone() else ""
    if art == "aussenschritt":
        zeile = db.execute("SELECT bezug FROM aussenschritte WHERE id = ?", (kennung,)).fetchone()
        eintrag = zeile["bezug"] if zeile else ""
    elif art == "freigabe":
        zeile = db.execute("SELECT gegenstand FROM freigaben WHERE id = ?", (kennung,)).fetchone()
        gegenstand = json.loads(zeile["gegenstand"]) if zeile else {}
        if gegenstand.get("planung"):
            return _planung_des(db, f"planung:{gegenstand['planung']}")
        eintrag = gegenstand.get("eintrag", "")
    elif art == "termin":
        zeile = db.execute("SELECT story, planung FROM termine WHERE id = ?", (kennung,)).fetchone()
        if zeile and not zeile["story"] and zeile["planung"]:
            return _planung_des(db, f"planung:{zeile['planung']}")
        eintrag = zeile["story"] if zeile else ""
    plan = planung.planung_von(db, eintrag) if eintrag else None
    return plan["id"] if plan is not None else ""


def kante_setzen(db, von, nach, akteur):
    """Die Story `nach` wartet auf den Knoten `von`. Verweigert: unbekannter Knoten, Ziel keine Story (nur dort wirkt die Kante), Story am Ende, Duplikat, Kreis."""
    _knoten_pruefen(db, von)
    hinten = _knoten_pruefen(db, nach)
    if hinten["art"] != "story":
        raise kern.Verweigert("nur_stories", knoten=nach)
    if von == nach:
        raise kern.Verweigert("sich_selbst")
    if hinten["erfuellt"]:
        raise kern.Verweigert("status_falsch", status=hinten["status"])
    if db.execute("SELECT 1 FROM ablauf_kanten WHERE von = ? AND nach = ?", (von, nach)).fetchone():
        raise kern.Verweigert("duplikat")
    if schliesst_kreis(db, von, nach, _planung_des(db, von), _planung_des(db, nach)):
        raise kern.Verweigert("kreis", von=von, nach=nach)
    db.execute("INSERT INTO ablauf_kanten (von, nach, gesetzt_von, ts) VALUES (?, ?, ?, ?)", (von, nach, akteur, kern.jetzt_iso()))
    kern.nachweis("ablaufgraph.kante_setzen", {"von": von, "nach": nach}, akteur=akteur, db=db)


def kante_entfernen(db, von, nach, akteur):
    if db.execute("DELETE FROM ablauf_kanten WHERE von = ? AND nach = ?", (von, nach)).rowcount == 0:
        raise kern.Verweigert("unbekannt", von=von, nach=nach)
    kern.nachweis("ablaufgraph.kante_entfernen", {"von": von, "nach": nach}, akteur=akteur, db=db)


def eingang_offen(db, story):
    """Die Knoten, auf die die Story über eine ausdrückliche Kante noch wartet, sortiert. Ein Knoten, den es nicht (mehr) gibt, ist nie erfüllt. S-572: Ein
    abgelehntes oder entfallenes Ticket hat nichts umgesetzt; wie bei Außenschritt und Freigabe lässt es die Story nicht weiter."""
    offen = []
    for k in db.execute("SELECT von FROM ablauf_kanten WHERE nach = ? ORDER BY von", (knoten_id("story", story),)).fetchall():
        stand = zustand(db, k["von"])
        if stand is None or not stand["erfuellt"] or stand.get("ausgang") in ("abgelehnt", "entfallen"):
            offen.append(k["von"])
    return offen


# --- S-502, H-23: Richtung einer Konfliktkante ohne Kreis ------------------------------------

def _ordnung(kennung):
    """S-2 vor S-10: Zahlen zählen als Zahlen."""
    return [(1, int(t), "") if t.isdigit() else (0, 0, t) for t in re.split(r"(\d+)", str(kennung)) if t]


def wellen(knoten, kanten):
    """{Knoten: Welle}, ab 1: die Länge des längsten Wegs bis zu ihm. Verweigert `knoten_unbekannt` (Kante mit fremdem Ende) und `kreis`."""
    knoten, kanten = sorted(knoten, key=_ordnung), set(kanten)
    fremd = sorted({ende for kante in kanten for ende in kante} - set(knoten), key=_ordnung)
    if fremd:
        raise kern.Verweigert("knoten_unbekannt", knoten=fremd)
    stand = kreis({"knoten": dict.fromkeys(knoten), "kanten": sorted(kanten)})
    if stand:
        raise kern.Verweigert("kreis", knoten=stand)
    welle = dict.fromkeys(knoten, 1)
    for _ in knoten:
        for von, nach in kanten:
            welle[nach] = max(welle[nach], welle[von] + 1)
    return welle


# --- S-500: Restpfade in fester Reihenfolge ---------------------------------------------------

def laengste_wege(gewicht, kanten):
    """{Knoten: Gewicht des schwersten Wegs, der bei ihm beginnt, ihn eingeschlossen}. Verweigert `knoten_unbekannt` und `kreis`. Das Ergebnis hängt nicht von
    der Reihenfolge der Eingabe ab."""
    kanten = set(kanten)
    fremd = sorted({ende for kante in kanten for ende in kante} - set(gewicht))
    if fremd:
        raise kern.Verweigert("knoten_unbekannt", knoten=fremd)
    nachfolger, vorgaenger = {k: 0 for k in gewicht}, {}
    for von, nach in kanten:
        nachfolger[von] += 1
        vorgaenger.setdefault(nach, []).append(von)
    weg, hinten = {}, {k: 0 for k in gewicht}
    frei = [k for k, zahl in nachfolger.items() if zahl == 0]
    while frei:
        knoten = frei.pop()
        weg[knoten] = gewicht[knoten] + hinten[knoten]
        for davor in vorgaenger.get(knoten, ()):
            hinten[davor] = max(hinten[davor], weg[knoten])
            nachfolger[davor] -= 1
            if nachfolger[davor] == 0:
                frei.append(davor)
    if len(weg) != len(gewicht):
        raise kern.Verweigert("kreis", knoten=kreis({"knoten": gewicht, "kanten": kanten}))  # nur, was auf einem Kreis liegt
    return weg


OHNE_ARBEIT = ("termin", "freigabe", "planung")  # vor ihnen liegt im Graphen keine Story


def _arbeit_vor(db, kanten, planungen):
    """{Knoten: Einträge, deren Arbeit vor ihm liegt} für die Anfänge ausdrücklicher Kanten. Story und Feature sind es selbst. Vor jedem anderen Knoten (Review,
    Kriterium, Messlauf, Außenschritt, Epic, Ziel) liegen die offenen Stories, von denen im Graphen ein Weg zu ihm führt, gerechnet wie `schliesst_kreis`: was am
    Ende ist, hält keinen Weg. Der Graph wird nur gebildet, wenn eine solche Kante besteht."""
    vor = {von: [von.partition(":")[2]] for von, _ in kanten if von.partition(":")[0] in ("story", "feature")}
    rest = sorted({von for von, _ in kanten if von not in vor and von.partition(":")[0] not in OHNE_ARBEIT})
    if not rest:
        return vor
    g = graph(db, *sorted({*planungen, *(_planung_des(db, von) for von in rest)} - {""}))
    fertig = {i for i, k in g["knoten"].items() if k["art"] in EINTRAG and k["erfuellt"]}
    davor = {}
    for von, nach in [*g["kanten"], *_erst_nach_arbeit(g)]:
        if von not in fertig and nach not in fertig:
            davor.setdefault(nach, []).append(von)
    for knoten in rest:
        offen, gesehen = [knoten], set()
        while offen:
            hier = offen.pop()
            if hier not in gesehen:
                gesehen.add(hier)
                offen.extend(davor.get(hier, ()))
        vor[knoten] = sorted(k.partition(":")[2] for k in gesehen if k.startswith("story:"))
    return vor


def restpfade(db, *planungen):
    """{Story: Restpfad} der offenen Stories dieser Planungen, zusammen gerechnet: wie viele offene Stories auf dem längsten Weg ab ihr liegen, sie selbst
    eingeschlossen. Wege laufen über Vorgängerinnen, angenommene Feature-Abhängigkeiten und ausdrückliche Kanten. Nur lesend, ohne Uhr. Verweigert `kreis`."""
    import planung
    gewicht, kanten = {}, set()
    for kennung in sorted(set(planungen)):
        features = planung._features(db, kennung)
        gewicht.update({f["id"]: 0 for f in features if f["status"] not in planung.ENDE})
        for s in planung._stories(db, [f["id"] for f in features]):
            if s["status"] not in planung.ENDE:
                gewicht[s["id"]] = 1
                kanten.add((s["id"], s["parent"]))
    stories = {k for k, g in gewicht.items() if g}
    for story in stories:
        kanten |= {(v, story) for v in planung._kanten(db, story)}
    darunter = {}
    for story, feature in kanten.copy():
        if story in stories and feature not in stories:
            darunter.setdefault(feature, []).append(story)
    for a in db.execute("SELECT von_feature, auf_feature FROM abhaengigkeiten WHERE status = 'angenommen'").fetchall():
        kanten |= {(a["auf_feature"], hinten) for hinten in darunter.get(a["von_feature"], ())}
    eigene = [(k["von"], k["nach"]) for k in db.execute("SELECT von, nach FROM ablauf_kanten ORDER BY von, nach").fetchall() if k["nach"].partition(":")[2] in stories]
    vor = _arbeit_vor(db, eigene, planungen)
    kanten |= {(davor, nach.partition(":")[2]) for von, nach in eigene for davor in vor.get(von, ())}
    wege = laengste_wege(gewicht, {(v, n) for v, n in kanten if v in gewicht and n in gewicht and v != n})
    return {story: wege[story] for story in sorted(stories, key=_ordnung)}


def reihenfolge(stories, pfade):
    """Die Stories (Zeilen aus `eintraege`) in der Reihenfolge, in der sie laufen (TS-3): längster Restpfad zuerst, dann Etappe, dann Kennung (S-2 vor S-10). Jede
    Story hat genau einen Platz, gleich in welcher Reihenfolge sie hereinkommen."""
    import planung
    return sorted(stories, key=lambda s: (-pfade[s["id"]], planung.etappe_der_story(s), _ordnung(s["id"])))


def _huelle(knoten, kanten):
    """{Knoten: alle Knoten aus `knoten`, zu denen ein Weg führt}."""
    weiter, hinter = {}, {}
    for von, nach in kanten:
        weiter.setdefault(von, []).append(nach)
    for start in knoten:
        offen, gesehen = list(weiter.get(start, ())), set()
        while offen:
            hier = offen.pop()
            if hier not in gesehen:
                gesehen.add(hier)
                offen.extend(weiter.get(hier, ()))
        hinter[start] = gesehen & set(knoten)
    return hinter


def _richten(paare, welle, hinter, rang):
    """Je Paar ohne Weg eine Kante, in der Reihenfolge der Paare: Richtung nach `rang`, dann Welle, dann Kennung (das Paar ist nach ihr geordnet). `hinter` wächst mit."""
    for a, b in paare:
        if b in hinter[a] or a in hinter[b]:
            continue
        von, nach = (a, b) if (rang.get(a, 0), welle[a]) <= (rang.get(b, 0), welle[b]) else (b, a)
        dazu = {nach, *hinter[nach]}
        for davor in hinter:
            if davor == von or von in hinter[davor]:
                hinter[davor] |= dazu
        yield von, nach


def konflikt_kanten(knoten, kanten, konflikte, rang=None):
    """Neue Kanten für Paare, die sich nur gegenseitig ausschließen. „Richtung nach Kennung“ allein kann Kreise erzeugen (H-23). Darum: Paare in fester
    Reihenfolge, nach jeder neuen Kante der Weg neu, Richtung nach `rang` (wo genannt), dann nach der Welle der Ausgangsliste, dann nach Kennung. Besteht schon
    ein Weg, kommt keine dazu. Verweigert `kreis` (schon die Ausgangsliste), `knoten_unbekannt` und `sich_selbst`."""
    bekannt, stand = set(knoten), list(kanten)
    paare = {tuple(sorted(paar, key=_ordnung)) for paar in konflikte}
    for a, b in paare:
        if not {a, b} <= bekannt:
            raise kern.Verweigert("knoten_unbekannt", paar=[a, b])
        if a == b:
            raise kern.Verweigert("sich_selbst", knoten=a)
    welle = wellen(knoten, kanten)
    return list(_richten(sorted(paare, key=lambda p: (_ordnung(p[0]), _ordnung(p[1]))), welle, _huelle(bekannt, stand), rang or {}))


def _story_vor(db, story, bekannt):
    """Die Stories aus `bekannt`, auf die die Story wartet, auch über Einträge außerhalb (eine andere Planung)."""
    import planung
    offen, gesehen, vor = [story], set(), set()
    while offen:
        for v in planung._wartet_auf(db, offen.pop()):
            if v in bekannt:
                vor.add(v)
            elif v not in gesehen:
                gesehen.add(v)
                offen.append(v)
    return vor


def konflikt_vorschlag(db, kennung, m):
    """H-23, PS-8: {konflikt_kanten: [{von, nach, pfade}]} für die offenen Stories der Planung, deren `aendert` sich überlappt und zwischen denen kein Weg liegt,
    auch keiner über andere Knoten oder Planungen. Richtung: frühere Etappe zuerst (sonst `spaetere_etappe`), dann wie `konflikt_kanten`. Höchstens
    `zielblick.LISTE_MAX`; gibt es mehr, steht `konflikt_gekuerzt` dabei. Nur ein Vorschlag: Gesetzt wird nichts. Wer die Kante will, setzt sie mit
    `story_vorgaenger_setzen`. Im Zweifel überlappen zwei Pfade (`storyfelder.trifft`), mit oder ohne vorangestelltes Produkt; Stories aus Teams ohne
    gemeinsames Produkt nie."""
    import planung
    import storyfelder
    import zielblick
    stories = [s for s in planung._stories(db, [f["id"] for f in planung._features(db, kennung)]) if s["status"] not in planung.ENDE]
    produkte = {s["id"]: set((m["teams"].get(s["team"] or "") or {}).get("produkte") or []) for s in stories}
    alle_produkte = sorted({p for team in m["teams"].values() for p in team.get("produkte") or []})
    pfade = {s["id"]: {storyfelder.normal(p) for p in storyfelder.pfade(s)} for s in stories}
    kennungen = sorted(pfade, key=_ordnung)
    kanten = {(v, s) for s in pfade for v in _story_vor(db, s, pfade)}
    ausdruecklich = [(k["von"], k["nach"]) for k in db.execute("SELECT von, nach FROM ablauf_kanten").fetchall()]
    kanten |= {(v, n) for v, n in ((v.removeprefix("story:"), n.removeprefix("story:")) for v, n in ausdruecklich) if v in pfade and n in pfade}
    welle, wege = wellen(kennungen, sorted(kanten)), set(kanten)
    if ausdruecklich:  # nur dann gibt es Wege über andere Knoten; gerechnet wie `schliesst_kreis` am Setzen
        knoten = {knoten_id("story", s): s for s in kennungen}
        wege |= {(knoten[v], knoten[n]) for v, hinten in _huelle(knoten, _offene_kanten(db, kennung)).items() for n in hinten if n != v}
    formen, gemerkt = {}, {}

    def schreibweisen(pfad):
        if pfad not in formen:
            formen[pfad] = [("", pfad)] + [(p, "*" if pfad.rstrip("/") == p else pfad.removeprefix(p + "/")) for p in alle_produkte
                                           if pfad.rstrip("/") == p or pfad.startswith(p + "/")]
        return formen[pfad]

    def ueberlappt(x, y):
        if (x, y) not in gemerkt:
            gemerkt[x, y] = any(a == b or storyfelder.trifft(a, b) or storyfelder.trifft(b, a) for p, a in schreibweisen(x) for q, b in schreibweisen(y)
                                if not (p and q and p != q))  # zwei genannte Produkte sind zwei Bäume
        return gemerkt[x, y]

    def gemeinsam(a, b):
        return sorted(x for x in pfade[a] if any(ueberlappt(x, y) for y in pfade[b]))

    paare = ((a, b) for i, a in enumerate(kennungen) for b in kennungen[i + 1:]
             if not (produkte[a] and produkte[b] and not produkte[a] & produkte[b]) and gemeinsam(a, b))
    neu = list(itertools.islice(_richten(paare, welle, _huelle(kennungen, wege), {s["id"]: planung.etappe_der_story(s) for s in stories}), zielblick.LISTE_MAX + 1))
    ergebnis = {"konflikt_kanten": [{"von": v, "nach": n, "pfade": gemeinsam(*sorted((v, n), key=_ordnung))} for v, n in neu[:zielblick.LISTE_MAX]]}
    return {**ergebnis, "konflikt_gekuerzt": True} if len(neu) > zielblick.LISTE_MAX else ergebnis
