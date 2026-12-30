"""S-518 (Z-39 B-k4: ON-k4, R-14): Plan-Linter als Tor der Planfreigabe. Deterministisch, nur lesend.

`plan_lesen` liest den Plan aus der Datenbank, `einwaende` wendet jede Regel aus `planlinter.json` darauf an. Ein Einwand trägt Regel-ID, Version, Schwere, Code,
Kennung und Text. Die Schwere kommt nur aus der Zeile der Regel, nie aus dem Prüfcode. `tor` verweigert `planlinter_verstoss` mit Regel-ID und Schwere.

Schalter: `tor` in den Daten ist `aus`. Solange er aus ist, bekommt jede neue Planung `planungen.planlinter` = alt; laufende Planungen trifft das Einschalten
nie. Fail-closed: Ist das Tor an und fehlt eine Zeile, eine Schwere oder eine Prüffunktion, wird verweigert (`planlinter_ungueltig`). Schwere und Grenzwert
sind Startwerte des Architekten (RS-48, F7, Entscheidung 097): jede Regel `hoch`, L8-Grenze T-UT 20.0 USD; Gruender bestätigt oder ändert sie in der Datei.
Ein fehlendes Planfeld ist ein Einwand, nie ein Durchlass.

Jede Regel aus `SCHALTBAR` hat dazu einen eigenen Schalter (`schalter` in den Daten, ausgeliefert `aus`). Ausgeschaltet prüft sie nicht und braucht keine
Schwere. Welche Regeln beim Start einer Planung an sind, hält `planungen.planlinter_regeln` fest; ein späteres Einschalten trifft diese Planung nicht. Auch
eingeschaltet wirkt eine Regel nur unter dem Tor. Die Regeln aus `NUR_PLANFREIGABE` wirken nur bis zur Planfreigabe, nie danach.
"""
import fnmatch
import importlib.util
import json
import math
import posixpath
import re
import subprocess
import unicodedata
from datetime import date
from pathlib import Path

import kern
import planlinter_texte
import profile
import storyfelder

DATEI = Path(__file__).resolve().parent / "planlinter.json"
VERSION = 1
SCHALTER = ("aus", "an")
SCHALTBAR = ("R-20", "P-1", "P-2", "P-3", "P-6", "B-k13")  # Regeln mit eigenem Schalter
NUR_PLANFREIGABE = ("B-k13",)  # S-561 (Z-39): Nachgeplante Arbeit und Änderungen nach der Planfreigabe prüft die Regel nicht
SCHLUESSEL = frozenset({"version", "tor", "schalter", "schweren", "regeln", "checkliste", "vermerk_ohne_quelle", "l8"})
CHECKLISTE_FELDER = frozenset({"regel", "version", "schwere", "sperrt", "impuls_art", "adressat", "quelle"})
REGEL_FELDER = frozenset({"regel", "version", "schwere", "text", "quelle"})
ENTSCHEIDUNG = re.compile(r"(?<![\w-])D-\d+(?![\w-])")
KENNUNG = re.compile(r"(?<![\w-])(?:AS|[ASFEZ])-\d+(?![\w-])")
EBENEN = ("story", "feature", "epic", "ziel")
TERMIN = re.compile(r"termin:\d{4}-\d{2}-\d{2}(?!\d)")
MESSZEITPUNKT = re.compile(r"etappe:([1-9]\d*)|ziel_ende|termin:\d{4}-\d{2}-\d{2}")
FACHREVIEW_IM_TEXT = re.compile(r"\bFachreview", re.IGNORECASE)


# --- Daten -----------------------------------------------------------------

def laden():
    return json.loads(DATEI.read_text(encoding="utf-8"))


def schalter():
    """`aus` oder `an`. Unlesbar oder unbekannt: verweigert mit `planlinter_ungueltig`."""
    try:
        wert = laden()["tor"]
    except (OSError, ValueError, KeyError, TypeError):
        wert = None
    if not isinstance(wert, str) or wert not in SCHALTER:
        raise kern.Verweigert("planlinter_ungueltig", fehler=["tor: unbekannt"])
    return wert


def neue_planung():
    """Wert von `planungen.planlinter` beim Start einer Planung: alt nur, solange das Tor ausdrücklich aus ist; sonst pflicht."""
    try:
        return "alt" if schalter() == "aus" else "pflicht"
    except kern.Verweigert:
        return "pflicht"


def neue_planung_regeln():
    """Wert von `planungen.planlinter_regeln` beim Start einer Planung: die eingeschalteten Regeln aus `SCHALTBAR`, `alt` ohne eine. Unlesbar: pflicht, also alle."""
    try:
        werte = laden()["schalter"]
        an = [r for r in SCHALTBAR if werte[r] != "aus"]
    except (OSError, ValueError, KeyError, TypeError):
        return "pflicht"
    return ",".join(an) or "alt"


def regeln_der_planung(wert):
    """Die Regeln aus `SCHALTBAR`, die für diese Planung gelten, soweit ihr Schalter noch an ist. Ein unbekannter Wert gilt als pflicht, also alle."""
    regeln = [] if wert == "alt" else (wert or "").split(",")
    return regeln if set(regeln) <= set(SCHALTBAR) else list(SCHALTBAR)


def _gilt(regel, daten, plan):
    """Eine Regel ohne eigenen Schalter gilt immer, eine mit nur eingeschaltet und, wenn der Plan es nennt, nur für ihre Planungen."""
    an = plan.get("regeln_an")
    return regel not in SCHALTBAR or (daten["schalter"][regel] == "an" and (an is None or regel in an))


def _text(wert):
    return isinstance(wert, str) and bool(wert.strip())


def _zahl(wert):
    return type(wert) in (int, float) and math.isfinite(wert) and wert > 0


def strukturfehler(daten):
    """Alle Fehler als Liste von Texten `<stelle>: <fehler>`. Leer heißt gültig. Jede Regel aus `REGELN` hat genau eine Zeile mit Schwere."""
    if not isinstance(daten, dict) or set(daten) != SCHLUESSEL:
        return ["struktur: abschnitte_ungueltig"]
    fehler = [] if type(daten["version"]) is int and daten["version"] == VERSION else ["version: unbekannt"]
    if daten["tor"] not in SCHALTER:
        fehler.append("tor: unbekannt")
    werte = daten["schalter"]
    if not (isinstance(werte, dict) and set(werte) == set(SCHALTBAR) and all(isinstance(w, str) and w in SCHALTER for w in werte.values())):
        return [*fehler, "schalter: form_ungueltig"]
    schweren = daten["schweren"]
    if not (isinstance(schweren, list) and schweren and all(_text(s) for s in schweren) and len(set(schweren)) == len(schweren)):
        fehler.append("schweren: nicht_gesetzt")
        schweren = []
    zeilen = daten["regeln"]
    if not isinstance(zeilen, list) or not all(isinstance(z, dict) and set(z) == REGEL_FELDER and _text(z["regel"]) for z in zeilen):
        return [*fehler, "regeln: form_ungueltig"]
    namen = [z["regel"] for z in zeilen]
    fehler += [f"{r}: zeile_fehlt" for r in (*REGELN, *BEFUNDREGELN) if r not in namen]
    fehler += [f"{r}: ohne_prueffunktion" for r in sorted(set(namen) - set(REGELN) - set(BEFUNDREGELN))]
    fehler += [f"{r}: doppelt" for r in sorted({n for n in namen if namen.count(n) > 1})]
    for zeile in zeilen:
        if type(zeile["version"]) is not int or zeile["version"] < 1:
            fehler.append(f"{zeile['regel']}: version_ungueltig")
        leer_und_aus = zeile["schwere"] == "" and werte.get(zeile["regel"]) == "aus"
        if not leer_und_aus and (not isinstance(zeile["schwere"], str) or zeile["schwere"] not in schweren):
            fehler.append(f"{zeile['regel']}: schwere_fehlt")
        fehler += [f"{zeile['regel']}: {feld}_fehlt" for feld in ("text", "quelle") if not _text(zeile[feld])]
    # S-1645 (k3 (4)): Die Daten dürfen die Ausnahme nur streichen, nie weiter fassen. Vergleich ohne Hash: Die Werte aus der Datei können jede Form haben.
    moeglich = [{"regel": r, "code": "datenquelle_fehlt", "feld": f} for r, f in OHNE_QUELLE.items()]
    ausnahmen = daten["vermerk_ohne_quelle"]
    if not (isinstance(ausnahmen, list) and all(a in moeglich for a in ausnahmen)):
        fehler.append("vermerk_ohne_quelle: form_ungueltig")
    l8 = daten["l8"]
    if not (isinstance(l8, dict) and set(l8) == {"rolle", "grenze_usd", "quelle"} and _text(l8["rolle"]) and _text(l8["quelle"])
            and isinstance(l8["grenze_usd"], dict) and all(_text(r) and _zahl(g) for r, g in l8["grenze_usd"].items())):
        fehler.append("l8: form_ungueltig")
    return fehler


def daten_pruefen(daten=None):
    """Die gültigen Daten; sonst verweigert mit `planlinter_ungueltig`."""
    try:
        daten = laden() if daten is None else daten
        fehler = strukturfehler(daten)
    except (OSError, ValueError) as grund:
        fehler = [f"datei: {type(grund).__name__}"]
    if fehler:
        raise kern.Verweigert("planlinter_ungueltig", fehler=fehler)
    return daten


# --- Plan lesen ------------------------------------------------------------

def plan_lesen(db, kennung, m=None, ohne=(), vorgemerkt=()):
    """Der Plan als reine Daten: offene Features und Stories mit Kanten, dazu jedes aktuelle Kriterium bis hinauf zum Ziel. Was es im Schema
    noch nicht gibt (`kosten_usd`), steht unter `ohne_quelle`; was eine Regel daraus braucht, nennt `nicht_anwendbar`. `faehigkeit_luecken` ist der Abgleich aus
    `ausfuehrbarkeit`, `termine` sind die Termin-Knoten des Ablaufgraphen. `messzeitpunkt` steht am Kriterium (S-498), `eingang` an der Story (S-504). `faehigkeiten` und `voraussetzungen` stehen an der Story, geprüft werden sie in `ausfuehrbarkeit.pruefen`. `eigene_kriterien` an der Story zählt R-20 (S-526).
    `ohne`: was der Antrag verwirft (G-9), ohne Knoten und Kanten. `vorgemerkt`: die Kriterien, die er zurückstellt; sie zählen wie eingetragene (L6)."""
    import backlog
    import fachreview
    import planung
    import zielblick
    m = m or kern.modell()
    kopf = planung._planung(db, kennung)
    alle = planung._features(db, kennung)
    features = [dict(f) for f in alle if f["status"] not in planung.ENDE and f["id"] not in ohne]
    zu_ziel = {f["id"]: planung._ziel_von(db, f) for f in alle}
    stories, eltern = [], {}
    for s in planung._stories(db, [f["id"] for f in alle]):
        zu_ziel[s["id"]] = zu_ziel.get(s["parent"])
        eltern[s["id"]] = s["parent"]  # S-538: auch die Stories am Ende
        if s["status"] not in planung.ENDE and s["id"] not in ohne:
            stories.append(dict(s))
    oben = [dict(z) for z in (db.execute("SELECT * FROM eintraege WHERE id = ?", (e,)).fetchone() for e in zielblick.ziel_menge(db, kennung))
            if z is not None and z["status"] not in planung.ENDE and z["id"] not in ohne]
    for z in oben:
        zu_ziel[z["id"]] = z["id"] if z["ebene"] == "ziel" else z["parent"]
    for a in db.execute("SELECT id, bezug FROM aussenschritte"):
        if a["bezug"] in zu_ziel:
            zu_ziel[a["id"]] = zu_ziel[a["bezug"]]
    _teams_darunter(oben, alle, stories)
    for f in features:
        f["teams"] = planung._feature_teams(db, f["id"])
        f["kanten"] = [z["auf_feature"] for z in db.execute(
            "SELECT auf_feature FROM abhaengigkeiten WHERE von_feature = ? AND status = 'angenommen' ORDER BY auf_feature", (f["id"],))]
    etappe = {f["id"]: planung._etappe(f) for f in alle}
    regeln = fachreview.regeln(m)
    for s in stories:
        s["teams"], s["kanten"] = [s["team"]], planung._kanten(db, s["id"])
        s["wartet_auf"] = sorted(planung._wartet_auf(db, s["id"]))
        s["fachreviewer"] = sorted(r for r in regeln if fachreview.faehige(s["team"], regeln[r]["faehigkeit"], m))
        s["eigene_kriterien"] = planung.eigene_kriterien(db, s)  # S-526 (R-20): gegen STORY_KRITERIEN_MAX
        etappe[s["id"]] = planung.etappe_der_story(s)
    kriterien = []
    for e in [*oben, *features, *stories]:
        for k in backlog._kriterien_aktuell(db, e["id"]):
            kriterien.append({**k, "ebene": e["ebene"], "ersteller": e["ersteller"], "misst_aussen": kern.misst_aussen(k),
                              "messakteure": messakteure(k, e, m), "ausnahme_gilt": bool(k["ausnahme"]) and _ausnahme_gilt(db, k)})
    traegt = {}
    for e in [*features, *stories]:
        for z in db.execute("SELECT schluessel, traeger FROM kriterium_traeger WHERE eintrag = ? ORDER BY schluessel, traeger", (e["id"],)):
            traegt.setdefault(z["traeger"], []).append(f"{e['id']}:{z['schluessel']}")
    graph = _graph(db, kennung, ohne)
    return {"planung": kennung, "etappen": kopf["etappen"], "regeln_an": regeln_der_planung(kopf["planlinter_regeln"]),
            "traegt": traegt, "graph": graph, "features": features, "stories": stories, "etappe": etappe, "zu_ziel": zu_ziel,
            "aussen_ende": [a["id"] for a in db.execute("SELECT id FROM aussenschritte WHERE status NOT IN ('anfrage', 'in_arbeit') ORDER BY rowid")],  # S-538
            "eltern": eltern, "kriterien": kriterien, "fachregeln": {r: list(regeln[r]["pfade"]) for r in regeln}, "termine": _termine(graph),
            "faehigkeit_luecken": _faehigkeit_luecken(db, kopf, stories, m), "ohne_quelle": _ohne_quelle(db),
            "alle_stories": {s: texte for s, texte in planlinter_texte.stories_lesen(db).items() if s not in ohne},
            "lieferungen": _lieferungen(db, alle, ohne), "aktive_etappe": kopf["aktive_etappe"],
            "zurueckgestellt": sorted({*vorgemerkt, *(z["kriterium"] for z in db.execute("SELECT kriterium FROM kriterium_zurueckgestellt WHERE planung = ?",
                                                                                          (kennung,)))})}


def _ohne_quelle(db):
    """Die Felder, aus denen eine Regel rechnet und die es im Schema nicht gibt. Die Schätzung in USD je Story ist zurückgestellt, bis sie in den Daten steht
    (vorgabe-e7-erkenntnisse, Zurückgestellt). Gibt es die Spalte, ist ein leerer Wert ein Einwand wie jeder andere."""
    spalten = {z["name"] for z in db.execute("PRAGMA table_info(eintraege)")}
    return [f for f in ("kosten_usd",) if f not in spalten]


def _termine(graph):
    """Die Termin-Knoten mit festem Datum (`termin:JJJJ-MM-TT`), an denen eine Kante hängt."""
    if graph is None:
        return []
    mit_kante = {ende for kante in graph["kanten"] for ende in kante}
    return [k for k in graph["knoten"] if TERMIN.fullmatch(k) and k in mit_kante]


NACH_FREIGABE = ("nach der Planfreigabe die Story ohne diese Fähigkeit schneiden (faehigkeiten, aendert oder Prüfbefehl ändern); geht das nicht, meldet der T-PO es dem "
                 "E-PO, und die Story wartet, bis Recht oder Infrastruktur da ist oder der Gründer entscheidet")


def _faehigkeit_luecken(db, kopf, stories, m):
    """L4: je offener Story die Fehler der Pflichtfelder und die Lücken aus `ausfuehrbarkeit` als (Story, Text); None, wenn sich das nicht prüfen lässt (Einwand
    `abgleich_fehlt`). Wie dort zählt vor der Planfreigabe (team_fertig, Planantrag) eine Lücke mit angelegtem Ausweg nicht, danach zählt jede. Nach der
    Planfreigabe (nachgeplante Stories) legt niemand mehr einen Vorbereitungsschritt an; der Text nennt dann den Weg, den es gibt (`NACH_FREIGABE`)."""
    vorher, danach = kopf["status"] in ("teams", "vorlage"), kopf["status"] == "freigegeben"
    fund = []
    try:
        import ausfuehrbarkeit
        for s in stories:
            fund += [(s["id"], code) for code, _ in ausfuehrbarkeit.felder_fehler(db, s, m)]
            fund += [(s["id"], f"{l['faehigkeit']} ({l['art']}), Ausweg: {NACH_FREIGABE if danach else l['ausweg']}") for l in ausfuehrbarkeit.abgleich(db, kopf["id"], s, m)
                     if not (vorher and l["bezug"])]
    except Exception:  # bewusst breit: Was sich nicht abgleichen lässt, ist ein Einwand, und `ziehbar` darf hier nie abbrechen
        return None
    return fund


def _teams_darunter(oben, features, stories):
    """S-523: an jedem Ziel und Epic `teams_darunter`, die Teams der offenen Stories darunter. Nicht `teams`: T-PO, T-AM und T-UT gibt es dort nicht."""
    ueber = {e["id"]: e["parent"] for e in [*oben, *features]}
    for z in oben:
        z["teams_darunter"] = set()
    ziele = {z["id"]: z for z in oben}
    for s in stories:
        kennung, gesehen = s["parent"], set()
        while kennung and kennung not in gesehen:
            gesehen.add(kennung)
            if kennung in ziele:
                ziele[kennung]["teams_darunter"].add(s["team"])
            kennung = ueber.get(kennung)


def _graph(db, kennung, ohne=()):
    """Der Ablaufgraph aus S-495 (`ablaufgraph.graph`) als {knoten: [id], kanten: [(von, nach)]}, id = `<art>:<kennung>`. None, wenn es das Modul nicht gibt;
    L1 und L3 melden das."""
    if importlib.util.find_spec("ablaufgraph") is None:
        return None
    import ablaufgraph
    g = ablaufgraph.graph(db, kennung)
    weg = {k for k in g["knoten"] if set(k.split(":")[1:]) & set(ohne)}
    return {"knoten": sorted(set(g["knoten"]) - weg), "kanten": [tuple(k) for k in g["kanten"] if not weg & set(k)]}


def _lieferungen(db, alle, ohne=()):
    """S-633 (P-5): je nicht verworfener Story, auch der abgenommenen, was sie liefert (`erzeugt`), ihre Etappe, ihre Kanten und das Release-Kennzeichen.
    Die Kanten aus angenommenen Feature-Abhängigkeiten stehen hier selbst: `planung._wartet_auf` kennt sie nur, solange die Story nicht am Ende ist."""
    import mergequeue
    import planung
    ueber = {}
    for z in db.execute("SELECT a.von_feature, t.id FROM abhaengigkeiten a JOIN eintraege t ON t.parent = a.auf_feature AND t.ebene = 'story' "
                        "WHERE a.status = 'angenommen'"):
        ueber.setdefault(z["von_feature"], set()).add(z["id"])
    return {s["id"]: {"erzeugt": s["erzeugt"], "etappe": planung.etappe_der_story(s), "release": mergequeue.ist_release(db, s),
                      "kanten": sorted({*planung._kanten(db, s["id"]), *ueber.get(s["parent"], ())})}
            for s in planung._stories(db, [f["id"] for f in alle]) if s["status"] != "verworfen" and s["id"] not in ohne}


def _ausnahme_gilt(db, kriterium):
    """S-521: Nennt das Feld eine Entscheidung, die `abnehmen` für dieses Kriterium auch annähme (gebucht, Ebene einheit oder unternehmen, passender Bezug)?"""
    import backlog
    try:
        backlog._entscheidung_zur_messung(db, kriterium["eintrag"], kriterium["schluessel"], kriterium["ausnahme"])
    except kern.Verweigert:
        return False
    return True


def messakteure(kriterium, eintrag, m):
    """Die Agenten, die dieses Kriterium messen können, als Liste; [] nur, wenn kein Agent misst; None, wenn niemand bestimmbar ist. Ohne Feld `misst` misst wie in
    `backlog` an der Story der T-PO und am Feature der E-PO, mechanische Prüfarten die Plattform. Zwei Fälle oberhalb der Story ohne Feld `misst`: Ein
    Fachreview ist vererbt (`backlog.VERERBT`); es messen die Fähigen der Teams darunter, und ob es welche gibt, prüft die Regel an jeder Story. Ein Kriterium
    der Prüfart urteil oder zahl an Ziel oder Epic beurteilt der Gründer bei der Zielabnahme; nur dafür gilt seine Ausnahme, nicht für `misst` Gruender (L9)."""
    import backlog
    import fachreview
    aussen = kern.misst_aussen(kriterium)
    if aussen == "Gruender":
        return ["mensch:gruender"]
    if aussen == "Architekt":
        return sorted(a for a in m["agents"] if kern.ist_architekt(a)) or None
    misst = (kriterium["misst"] or "").strip()
    if not misst:
        if kriterium["pruefart"] in backlog.prueflauf.MECHANISCH:
            return []
        if kriterium["pruefart"] == "fachreview":
            regel = fachreview.regeln(m).get(kriterium["pruefung"])
            if regel is None:
                return None
            teams = eintrag.get("teams") or eintrag.get("teams_darunter") or []
            return sorted({a for t in teams for a in fachreview.faehige(t, regel["faehigkeit"], m)}) or (None if eintrag["ebene"] == "story" else [])
        if eintrag["ebene"] in ("epic", "ziel") and kriterium["pruefart"] in ("urteil", "zahl"):
            return []
        misst = {"story": "T-PO", "feature": "E-PO"}.get(eintrag["ebene"], "")
    if misst == "Plattform":
        return []
    if misst == "E-PO":
        po = m["units"].get(eintrag.get("einheit") or "", {}).get("tandem", {}).get("po_agent")
        return [po] if po else None
    if misst == "Prüfzelle":
        return sorted(a for a, d in m["agents"].items() if kern.ist_pruefzelle(d)) or None
    teams = [m["teams"].get(t or "", {}) for t in eintrag.get("teams") or []]
    wer = {"T-PO": [t.get("po_agent") for t in teams], "T-AM": [t.get("teamcoach_agent") for t in teams],
           "T-UT": [a for t in teams for a in t.get("umsetzung", [])]}.get(misst, [])
    return sorted({a for a in wer if a}) or None


# --- Regeln: je Regel eine Funktion (plan, daten) -> [(kennung, code, text)] ---------------------------------------------------------------------------------

def _code(k):
    return f"{k['eintrag']}:{k['schluessel']}"


def _nachbarn(kanten):
    weiter = {}
    for von, nach in kanten:
        weiter.setdefault(von, []).append(nach)
    return weiter


def _erreichbar(weiter, start):
    """Alle Knoten hinter `start`; `start` selbst nur, wenn ein Kreis zu ihm zurückführt."""
    offen, gesehen = list(weiter.get(start, [])), set()
    while offen:
        knoten = offen.pop()
        if knoten not in gesehen:
            gesehen.add(knoten)
            offen.extend(weiter.get(knoten, []))
    return gesehen


def _l1(plan, daten):
    wartet = {s["id"]: s["wartet_auf"] for s in plan["stories"]}
    fund = []
    for start in sorted(wartet):
        offen, gesehen = list(wartet[start]), set()
        while offen:
            knoten = offen.pop()
            if knoten not in gesehen:
                gesehen.add(knoten)
                offen.extend(wartet.get(knoten, []))
        if start in gesehen:
            fund.append((start, "kreis", "wartet über Vorgängerinnen oder Feature-Abhängigkeiten auf sich selbst"))
    if plan["graph"] is None:  # nie ein Durchlass: Außenschritte, Kriterien, Termine und Freigaben stehen nur dort
        return [*fund, (plan["planung"], "graph_fehlt", "der Ablaufgraph liegt nicht vor")]
    gemeldet = {f"story:{f[0]}" for f in fund}
    weiter = _nachbarn(plan["graph"]["kanten"])
    return fund + [(k, "kreis", "liegt im Ablaufgraphen auf einem Kreis") for k in plan["graph"]["knoten"] if k not in gemeldet and k in _erreichbar(weiter, k)]


def _l2(plan, daten):
    kanten_feature = {f["id"]: f["kanten"] for f in plan["features"]}
    fund = []
    for s in plan["stories"]:
        eigene = {s["id"], s["parent"], plan["zu_ziel"].get(s["id"])}
        eingang = set(KENNUNG.findall(s["eingang"] if _text(s.get("eingang")) else s["braucht"])) - eigene
        kanten = {*s["kanten"], *s["wartet_auf"], *kanten_feature.get(s["parent"], [])}
        fund += [(s["id"], "eingang_ohne_kante", f"Eingang {e} ohne Kante") for e in sorted(eingang - kanten)]
        texte = [s["was"], s["wozu"], *(k["messbar"] for k in plan["kriterien"] if k["eintrag"] == s["id"])]
        genannt = {n for t in texte for n in KENNUNG.findall(t)} - eigene
        if genannt and not eingang:
            fund.append((s["id"], "eingang_leer", f"kein Eingang, der Text nennt {', '.join(sorted(genannt))}"))
    return fund


def _messzeitpunkt(wert):
    """Treffer der Form, sonst None; ein Termin nur mit einem Datum, das es gibt."""
    treffer = MESSZEITPUNKT.fullmatch(wert) if isinstance(wert, str) else None
    if treffer is not None and wert.startswith("termin:"):
        try:
            date.fromisoformat(wert.removeprefix("termin:"))
        except ValueError:
            return None
    return treffer


def _spaetester_bau(plan, code):
    """Die letzte Etappe, in der noch gebaut wird, was das Kriterium `code` erfüllt: über die Kriterien, die es tragen; ohne Träger alles Offene am Eintrag und
    darunter. 0, wenn nichts Offenes bleibt."""
    if code in plan["traegt"]:
        return max((_spaetester_bau(plan, t) for t in plan["traegt"][code]), default=0)
    eintrag = code.partition(":")[0]
    ueber = {f["id"]: f.get("parent") for f in plan["features"]}
    alle = [e["id"] for e in [*plan["features"], *plan["stories"]]
            if eintrag in (e["id"], e.get("parent"), ueber.get(e.get("parent")), plan["zu_ziel"].get(e["id"]))]
    return max((plan["etappe"].get(e, 0) for e in alle), default=0)


def _messung_nach_traeger(graph, code):
    """Muss ein Knoten vor der Messung von `code` liegen, der selbst erst nach einem Eintrag kommt, den dieses Kriterium hält?"""
    weiter = _nachbarn(graph["kanten"])
    vor = _erreichbar(_nachbarn((nach, von) for von, nach in graph["kanten"]), f"kriterium:{code}")
    halter = [k for k in weiter.get(f"kriterium:{code}", []) if k.partition(":")[0] in EBENEN]
    return any(vor & ({h} | _erreichbar(weiter, h)) for h in halter)


def _l3(plan, daten):
    graph = plan["graph"]
    fund = [(plan["planung"], "graph_fehlt", "der Ablaufgraph liegt nicht vor")] if graph is None else []
    for k in plan["kriterien"]:
        wert = k.get("messzeitpunkt")
        treffer = _messzeitpunkt(wert)
        if treffer is None:
            fund.append((_code(k), "messzeitpunkt_fehlt", "Messzeitpunkt fehlt oder hat keine der Formen etappe:n, ziel_ende, termin:JJJJ-MM-TT"))
        elif treffer.group(1) and int(treffer.group(1)) > plan["etappen"]:
            fund.append((_code(k), "etappe_unbekannt", f"{wert} liegt außerhalb der Etappen der Planung"))
        elif treffer.group(1) and int(treffer.group(1)) < _spaetester_bau(plan, _code(k)):
            fund.append((_code(k), "messzeitpunkt_vor_bau", f"{wert} liegt vor Etappe {_spaetester_bau(plan, _code(k))}, in der noch gebaut wird, was {_code(k)} erfüllt"))
        if graph is not None and f"kriterium:{_code(k)}" not in graph["knoten"]:
            fund.append((_code(k), "messung_ohne_knoten", "das Kriterium steht nicht im Ablaufgraphen"))
        elif graph is not None and _messung_nach_traeger(graph, _code(k)):
            fund.append((_code(k), "messung_nach_traeger", "vor der Messung liegt ein Knoten, der erst nach dem Eintrag kommt, den das Kriterium hält"))
    return fund


def _l4(plan, daten):
    if plan["faehigkeit_luecken"] is None:
        return [(plan["planung"], "abgleich_fehlt", "der Abgleich der Fähigkeiten liegt nicht vor")]
    return [(kennung, "faehigkeit_fehlt", text) for kennung, text in plan["faehigkeit_luecken"]]


def _l5(plan, daten):
    return [(_code(k), "zaehlregel_fehlt", f"Prüfart {k['pruefart']} ohne Messvorschrift") for k in plan["kriterien"]
            if not _text(k["messung"]) and (k["pruefart"] == "zahl" or (k["pruefart"] == "urteil" and (k["stufe"] or "muss").lower() == "muss"))]


def _l6(plan, daten):
    eintraege = {e["id"]: e for e in [*plan["features"], *plan["stories"]]}
    kanten_graph = {tuple(k) for k in (plan["graph"] or {}).get("kanten", ())}
    fund = []
    for k in plan["kriterien"]:
        if _code(k) in plan["zurueckgestellt"]:
            continue
        eigen = eintraege.get(k["eintrag"], {})
        ziel = plan["zu_ziel"].get(k["eintrag"])
        kanten = {*eigen.get("kanten", []), *eigen.get("wartet_auf", [])}
        genannt = set(KENNUNG.findall(k["messbar"])) | set(KENNUNG.findall(eigen.get("voraussetzungen") or ""))
        fund += [(_code(k), "extern_ohne_kante", f"{n} gehört nicht zum Ziel {ziel}; Kante, Termin oder Zurückstellung fehlt")
                 for n in sorted(genannt) if n != ziel and plan["zu_ziel"].get(n, "") != ziel and n not in kanten]
        fund += [(_code(k), "frist_ohne_termin", f"{t} ohne Termin-Knoten am Kriterium oder an seinem Eintrag; messzeitpunkt {t} "
          "setzen, oder die Frist aus dem Text nehmen und als eigenes Kriterium mit diesem Messzeitpunkt führen")
                 for t in sorted(set(TERMIN.findall(k["messbar"])))
                 if t not in plan["termine"] or not {(t, f"kriterium:{_code(k)}"), (t, f"{k['ebene']}:{k['eintrag']}")} & kanten_graph]
    return fund


def _pfade(text):
    return [p.strip().strip("`") for p in re.split(r"[\n;,]", text or "") if p.strip()]


def _l7(plan, daten):
    stories = {s["id"]: s for s in plan["stories"]}
    am_ziel = {(k["eintrag"], k["pruefung"]) for k in plan["kriterien"] if k["pruefart"] == "fachreview" and k["ebene"] == "ziel"}
    fund = []
    for k in plan["kriterien"]:
        if k["pruefart"] != "fachreview":
            if FACHREVIEW_IM_TEXT.search(k["messbar"]):
                fund.append((_code(k), "pruefart_unpassend", f"der Text nennt ein Fachreview, die Prüfart ist {k['pruefart']}"))
            continue
        pfade = plan["fachregeln"].get(k["pruefung"])
        if pfade is None:
            fund.append((_code(k), "fachregel_fehlt", f"keine gültige Regel {k['pruefung']!r} in fachreviews"))
            continue
        story = stories.get(k["eintrag"])
        if story is None:  # an Feature, Epic und Ziel vererbt: geprüft an jeder Story
            continue
        if k["pruefung"] not in story["fachreviewer"]:
            fund.append((_code(k), "fachreviewer_fehlt", f"niemand im Team {story['team']} hat die Fähigkeit der Regel {k['pruefung']}"))
        # S-525: Aus dem Ziel vererbt, genügt eine Story mit passendem Pfad (R-19); die anderen prüft das Mitglied auch ohne Diff (Eintrag 042).
        if (plan["zu_ziel"].get(story["id"]), k["pruefung"]) in am_ziel:
            continue
        if not any(fnmatch.fnmatchcase(p, muster) for p in _pfade(story["aendert"]) for muster in pfade):
            fund.append((_code(k), "pfad_ohne_regel", f"kein Pfad aus aendert fällt unter die Regel {k['pruefung']}"))
    return fund


def _l8(plan, daten):
    rolle = daten["l8"]["rolle"]
    grenze = daten["l8"]["grenze_usd"].get(rolle)
    fund = []
    for s in plan["stories"]:
        wert = s.get("kosten_usd")
        if grenze is None:
            fund.append((s["id"], "grenze_fehlt", f"kein Grenzwert für {rolle}"))
        elif "kosten_usd" in plan.get("ohne_quelle", ()):  # keine Datenquelle: `nicht_anwendbar` zählt die Story
            continue
        elif not _zahl(wert):
            fund.append((s["id"], "schaetzung_fehlt", "keine Schätzung kosten_usd je Story"))
        elif wert > grenze:
            teile = math.ceil(wert / grenze)
            schluessel = [k["schluessel"] for k in plan["kriterien"] if k["eintrag"] == s["id"]]
            gruppen = "; ".join(", ".join(schluessel[i::teile]) or "ohne Kriterium" for i in range(teile))
            fund.append((s["id"], "zu_gross", f"Teilungsvorschlag: {teile} Stories, Kriterien {gruppen}"))
    return fund


def _r20(plan, daten):
    """S-526 (R-20): Keine Story ist zu groß für das Laufbudget. Gemessen an der vorhandenen Grenze `planung.STORY_KRITERIEN_MAX` (eigene aktuelle Kriterien
    ohne die vererbten Prüfungen, `planung.eigene_kriterien`), wie die Lücke `story_zu_gross` in Phase C; der Bezug zum Laufbudget ist nur eine Näherung.
    Kein Budgetwert und kein Feld je Story (ON-L8, VK-2(e),(j) liegen nicht vor); die Schätzung in USD bleibt bei L8. Über der Grenze steht ein
    Teilungsvorschlag. Fehlt die Liste der eigenen Kriterien im Plan, ist das ein Einwand, nie ein Durchlass."""
    import planung
    grenze = planung.STORY_KRITERIEN_MAX
    fund = []
    for s in plan["stories"]:
        eigene = s.get("eigene_kriterien")
        if not isinstance(eigene, list):
            fund.append((s["id"], "kriterien_unbekannt", "die eigenen Kriterien der Story liegen nicht vor"))
        elif len(eigene) > grenze:
            teile = math.ceil(len(eigene) / grenze)
            gruppen = "; ".join(", ".join(eigene[i::teile]) for i in range(teile))
            fund.append((s["id"], "zu_gross", f"{len(eigene)} eigene Kriterien, höchstens {grenze}; Teilungsvorschlag: {teile} Stories, Kriterien {gruppen}"))
    return fund


def _l9(plan, daten):
    # Zielabnahme und Go sind Handlungen des Gründers, keine Kriterien; eine Ausnahme für Zielkriterien gibt es darum nicht.
    return [(_code(k), "misst_gruender", "der Gründer misst nur bei Zielabnahme und Go") for k in plan["kriterien"] if k["misst_aussen"] == "Gruender"]


def _l10(plan, daten):
    """S-523 (H-16, G-40): Wer den Eintrag erstellt oder das Kriterium gesetzt hat, misst es nicht. Keine Ausnahme, auch nicht für den E-PO am eigenen
    Feature und den T-PO an der eigenen Story; sie zu setzen, steht dem Gründer zu."""
    fund = []
    for k in plan["kriterien"]:
        if k["messakteure"] is None:
            fund.append((_code(k), "messakteur_unbekannt", "niemand ist als Messakteur bestimmbar"))
        elif k["ersteller"] in k["messakteure"]:
            fund.append((_code(k), "misst_ersteller", f"{k['ersteller']} hat {k['eintrag']} erstellt und misst selbst"))
        elif k["gesetzt_von"] in k["messakteure"]:
            fund.append((_code(k), "misst_setzer", f"{k['gesetzt_von']} hat {_code(k)} gesetzt und misst selbst"))
    return fund


def _rueckwaerts(plan, daten):
    """S-519 und S-520: Kanten auf eine Story oder ein Feature in einer späteren Etappe; wartete die frühere darauf, endete ihre Etappe nie. `wartet_auf` zählt
    auch die Stories des Ziel-Features einer angenommenen Abhängigkeit, die über ihren Sprint weitergeplant sein können."""
    etappe = plan["etappe"]
    offen = {e["id"] for e in [*plan["features"], *plan["stories"]]}
    return [(e["id"], "spaetere_etappe", f"wartet auf {k} in Etappe {etappe[k]}, steht selbst in Etappe {etappe[e['id']]}")
            for e in [*plan["features"], *plan["stories"]] for k in sorted({*e["kanten"], *e.get("wartet_auf", [])})
            if k in offen and etappe[k] > etappe[e["id"]]]


def _g40(plan, daten):
    """S-521: Die Ausnahme zu einem Soll oder Kann steht im Feld `ausnahme`, nie nur im Text. Ein Muss hat keine."""
    fund = []
    for k in plan["kriterien"]:
        offen = (k["stufe"] or "").lower() in ("soll", "kann")
        if k["ausnahme"] and not offen:
            fund.append((_code(k), "ausnahme_an_muss", "eine Ausnahme gibt es nur an Soll und Kann"))
        elif k["ausnahme"] and not k["ausnahme_gilt"]:
            fund.append((_code(k), "ausnahme_ohne_entscheidung", f"{k['ausnahme']} ist keine gebuchte Entscheidung der Einheit oder des Unternehmens zu {k['eintrag']}"))
        im_text = sorted(set(ENTSCHEIDUNG.findall(k["messbar"])) - {k["ausnahme"]}) if offen else []
        if im_text:
            fund.append((_code(k), "ausnahme_nur_im_text", f"{', '.join(im_text)} steht im Text, nicht im Feld ausnahme"))
    return fund


def _r19(plan, daten):
    """S-525 (R-19): Ein Fachreview am Ziel ist zulässig. Es vererbt sich an jede Story darunter (`backlog.VERERBT`); unmöglich ist es, wenn dort keine Story
    einen Pfad der Regel ändert, deren Team jemanden mit der Fähigkeit hat."""
    traegt = {(k["eintrag"], k["pruefung"]) for k in plan["kriterien"] if k["pruefart"] == "fachreview"}
    fund = []
    for k in plan["kriterien"]:
        if k["pruefart"] != "fachreview" or k["ebene"] != "ziel":
            continue
        pfade = plan["fachregeln"].get(k["pruefung"])
        if pfade is None:
            fund.append((_code(k), "fachregel_fehlt", f"keine gültige Regel {k['pruefung']!r} in fachreviews"))
            continue
        darunter = [s for s in plan["stories"] if plan["zu_ziel"].get(s["id"]) == k["eintrag"]]
        fund += [(s["id"], "fachreview_nicht_vererbt", f"die Story trägt das Fachreview {k['pruefung']} aus {_code(k)} nicht")
                 for s in darunter if (s["id"], k["pruefung"]) not in traegt]
        if not darunter and _code(k) not in plan["zurueckgestellt"]:
            fund.append((_code(k), "fachreview_ohne_story", "unter dem Ziel steht keine offene Story, an der das Fachreview laufen kann"))
        elif darunter and not any(k["pruefung"] in s["fachreviewer"] and any(fnmatch.fnmatchcase(p, muster) for p in _pfade(s["aendert"]) for muster in pfade)
                                  for s in darunter):
            fund.append((_code(k), "fachreview_unmoeglich", f"keine Story unter dem Ziel ändert einen Pfad der Regel {k['pruefung']} in einem Team mit der Fähigkeit"))
    return fund


# S-632 (Planprüfung P-4): die feste Liste der Felder der Klasse A, je Feld (Name, woran der Text es nennt, woran er einen Wert dafür nennt). Ein Wert ist
# bei jedem Feld auch eine Zahl oder ein Zahlwort im selben Satz, gleich auf welcher Seite. Im Zweifel berührt ein Kriterium das Feld; nur die Stufe des
# Messplans und die Vertretung einer Rolle sind andere Dinge, solange kein Wert der Klasse A danebensteht.
_ZAHL = re.compile(r"(?<![\w.-])\d|\b(?:null|zwei|drei|vier|f(?:ü|ue)nf|sechs|sieben|acht|neun|zehn|elf|zw(?:ö|oe)lf)\b|hundert|tausend|million|\wzehn\b"
                   r"|(?:zwan|vier|f(?:ü|ue)nf|sech|sieb|acht|neun)zig|drei(?:ß|ss)ig|\bein(?:e[mnrs]?)?\s+(?:Euro|EUR|USD|Dollar|Cent)\b", re.IGNORECASE)
_ZURUECK = re.compile(r"\s*(?:Es|Er|Sie|Dies\w*|Das\s+(?:ist|sind)|Davon|Darin)\b")  # ein Satz, der den vorigen weiterführt
_SATZ = re.compile(r"[.;](?=\s|$)|\n")
GRUENDER_FELDER = (
    ("stufe", re.compile(r"\bstufen?\b(?!\s+des\s+Messplans)|\bstufen?\b[^.;\n]*\bL[0-4]\b|\bL[0-4]\b[^.;\n]*\bstufen?\b", re.IGNORECASE), re.compile(r"\bL[0-4]\b")),
    ("vertretung", re.compile(r"\bvertretung(?:en)?\b(?!\s+(?:des|der)\s+[TE]-(?:PO|AM|UT)\b)|\bvertretung(?:en)?\b[^.;\n]*\bS[0-2]\b"
                              r"|\bS[0-2]\b[^.;\n]*\bvertretung(?:en)?\b", re.IGNORECASE), re.compile(r"\bS[0-2]\b")),
    ("k2-Datei", re.compile(r"\bk2[-_ ]?(?:datei|hash|wert)|klasse-a\.json|k2_hash\.txt", re.IGNORECASE), re.compile(r"\b[0-9a-f]{64}\b|\b(?:L[0-4]|S[0-2])\b")),
    ("Budgetwerte", re.compile(r"budget", re.IGNORECASE), re.compile(r"\d\s*(?:EUR|USD|Euro|€|\$)|(?:EUR|USD|€|\$)[\s-]*\d")),
    ("unumstoesslich.yaml", re.compile(r"unumstoesslich|unumstößlich", re.IGNORECASE), _ZAHL),
    ("Daueraufträge", re.compile(r"dauerauftr|\bDA-\d", re.IGNORECASE), re.compile(r"\d\s*(?:EUR|USD|Euro|€|\$)")),
)
WERTE_VON = "gruender"
LUECKE = re.compile(r"Gr(?:ü|ue)nder setzt")
_ZU = r"\s+(?:für|fuer|zu|zum|zur|der|des|von|vom|in|im)\b"
NUR_STRUKTUR = re.compile(r"\bStruktur(?:en)?" + _ZU)
VORSCHLAG = re.compile(r"\bVorschlag" + _ZU)
MEHR_ALS_STRUKTUR = re.compile(r"\b(?:gesetzt|festgelegt)\b")
TEILSATZ = re.compile(r"[.;](?=\s|$)|\n|,|:|\s[-–—]\s|\s(?:und|sowie|oder)\s+(?!DA-\d)|(?<!\d)\s(?:und|sowie|oder)\s+(?=DA-\d)")  # „Z-39 und DA-1“ bleibt ganz
KENNUNG_JEDE = re.compile(r"(?<![\w-])(?!(?:EUR|USD)-)[A-Z]{1,3}-\w+(?::\w+)?")


def gruender_felder(text):
    """Die Felder der Klasse A, die der Text berührt, als [(Name, nennt einen Wert)]."""
    text = unicodedata.normalize("NFKC", text)  # ein zerlegter Umlaut versteckt kein Feld
    saetze = [(satz, KENNUNG_JEDE.sub("", satz)) for satz in _SATZ.split(text)]
    bezug, vorher = [], ""  # je Satz, wovon er handelt: er selbst und, wenn er mit einem Rückbezug beginnt, die Sätze davor
    for satz, _ in saetze:
        vorher = f"{vorher} {satz}" if _ZURUECK.match(satz) else satz
        bezug.append(vorher)
    return [(name, any(wert.search(ohne) or (feld.search(wovon) and _ZAHL.search(ohne)) for (_, ohne), wovon in zip(saetze, bezug)))
            for name, feld, wert in GRUENDER_FELDER if feld.search(text)]


def _nur_form(text):
    """Verlangt der Text zu den Feldern nur Struktur oder einen Vorschlag mit der Lücke? Jeder Teilsatz, der ein Feld nennt, bindet es an „Struktur für …“ oder
    „Vorschlag für …“ davor; dass das Wort irgendwo steht, genügt nicht. Getrennt wird an Satzzeichen, Doppelpunkt, Gedankenstrich und jedem und, sowie, oder:
    Zwei Felder brauchen zweimal „Struktur für …“."""
    luecke = LUECKE.search(text) is not None

    def gebunden(teil):
        treffer = [t for t in (NUR_STRUKTUR.search(teil), VORSCHLAG.search(teil) if luecke else None) if t]
        return bool(treffer) and not gruender_felder(teil[:min(t.start() for t in treffer)])

    teile = [t for t in TEILSATZ.split(text) if gruender_felder(t)]
    return MEHR_ALS_STRUKTUR.search(text) is None and (
        all(gebunden(t) for t in teile) if teile else NUR_STRUKTUR.search(text) is not None or (luecke and VORSCHLAG.search(text) is not None))


def _p4(plan, daten):
    """S-632: Ein Kriterium, das ein Feld der Klasse A berührt, trägt `werte_von: gruender`, nennt keinen Wert dafür und verlangt entweder nur Struktur oder einen
    Vorschlag mit der Lücke „Gründer setzt“. Geprüft ist nur diese Form; was sonst im Text steht, liest der Planprüfer."""
    fund = []
    for k in plan["kriterien"]:
        text = unicodedata.normalize("NFKC", f"{k['messbar']}\n{k['messung'] or ''}")
        felder = gruender_felder(text)
        if not felder:
            continue
        namen = ", ".join(name for name, _ in felder)
        if (k.get("werte_von") or "") != WERTE_VON:
            fund.append((_code(k), "gruenderwert_im_kriterium", f"berührt {namen} ohne das Feld werte_von: {WERTE_VON}"))
        if any(wert for _, wert in felder):
            fund.append((_code(k), "gruenderwert_im_kriterium", f"nennt einen Wert für {', '.join(name for name, wert in felder if wert)}; den setzt der Gründer"))
        elif not _nur_form(unicodedata.normalize("NFKC", k["messbar"])):
            fund.append((_code(k), "gruenderwert_im_kriterium", f"verlangt zu {namen} weder nur Struktur noch einen Vorschlag mit der Lücke „Gründer setzt“"))
    return fund


# S-633 (Planprüfung P-5): `liefert` ist das Feld `erzeugt`; das installierte Gerüst ist der Ordner, aus dem diese Datei läuft.
GERUEST = Path(__file__).resolve().parents[1]
CODE_ORTE = ("plattformen/*.py", "plattformen/*.json", "model/**/*.yaml", "model/**/*.json")


def _datei_da(wert):
    """Liegt die Datei oder der Ordner im Gerüst? Absolut, mit `~` oder `..` nie."""
    pfad = storyfelder.normal(wert)
    if not pfad or pfad.startswith(("/", "~")) or ".." in pfad.split("/"):
        return False
    if storyfelder.JOKER.search(pfad):
        return next(GERUEST.glob(pfad.rstrip("/")), None) is not None
    return (GERUEST / pfad).is_dir() if pfad.endswith("/") else (GERUEST / pfad).exists()


def _testknoten_da(wert):
    datei, *namen = re.split(r"::", wert.partition("[")[0])
    if not datei.endswith(".py"):
        namen = [n for n in (datei, *namen) if n]
        dateien = sorted(GERUEST.glob("plattformen/tests/*.py"))
    else:
        dateien = [GERUEST / datei] if _datei_da(datei) else []
    namen_da = [re.compile(rf"^\s*(?:class|(?:async )?def) {re.escape(n)}\b", re.MULTILINE) for n in namen]
    texte = (d.read_text(encoding="utf-8", errors="replace") for d in dateien)
    return bool(namen) and any(all(n.search(t) for n in namen_da) for t in texte)


def _verb_da(wert):
    modul, _, name = wert.partition(".")
    return modul in profile.PLATTFORMEN and any(w.werkzeug["name"] == name for w in importlib.import_module(modul).WERKZEUGE)


def _code_da(wert):
    """Steht der Code als Literal in Code oder Daten des Gerüsts? In YAML auch ohne Anführungszeichen, dort aber nie in einem Kommentar."""
    literal = re.compile(rf"""(["']){re.escape(wert)}(?:\1|:)""")
    nackt = re.compile(rf"^[^#\n]*(?:^|[\s\[{{,]){re.escape(wert)}(?=\s*(?:[:,\]}}#]|$))", re.MULTILINE)
    for ort in CODE_ORTE:
        for datei in GERUEST.glob(ort):
            text = datei.read_text(encoding="utf-8", errors="replace")
            if literal.search(text) or (datei.suffix == ".yaml" and nackt.search(text)):
                return True
    return False


def im_geruest(angabe):
    """Steht die Angabe aus `braucht` ({art, wert}) im installierten Gerüst? `unklar` nie. Ein Verb (`freigabe.py`) kann eine Datei sein, ein Pfad ohne
    Schrägstrich (`task.deliverable.submit`) ein Code."""
    art, wert = angabe["art"], angabe["wert"]
    if art == "verb":
        return _verb_da(wert) or _datei_da(wert)
    if art == "testknoten":
        return _testknoten_da(wert)
    if art == "code":
        return _code_da(wert)
    return art == "pfad" and (_datei_da(wert) or ("/" not in wert and not storyfelder.JOKER.search(wert) and _code_da(wert)))


def _geliefert(angabe, erzeugt):
    """Nennt `erzeugt` dieselbe Angabe, bei einer Datei auch ihren Ordner oder ein Muster, das sie trifft?"""
    for a in storyfelder.zerlegen(erzeugt or ""):
        if a["art"] == angabe["art"] and a["wert"] == angabe["wert"]:
            return True
        if a["art"] == angabe["art"] == "pfad":
            if fnmatch.fnmatchcase(storyfelder.normal(angabe["wert"]), storyfelder.pfad_muster(storyfelder.normal(a["wert"]))):
                return True
    return False


def _lieferungen_des_plans(plan):
    """Was `_lieferungen` gelesen hat; ohne das die Stories des Plans, keine mit Release-Kennzeichen."""
    return plan.get("lieferungen") or {s["id"]: {"erzeugt": s.get("erzeugt") or "", "etappe": plan["etappe"].get(s["id"], 0), "release": False,
                                                 "kanten": sorted({*s["kanten"], *s["wartet_auf"]})} for s in plan["stories"]}


def _p5(plan, daten):
    """S-633: Jedes `braucht` (Verb, Code, Datei, Testknoten) steht im installierten Gerüst oder ist `erzeugt` einer Vorgängerin, zu der Kanten führen. Liegt
    sie in einer früheren Etappe, führt der Weg über eine Story mit Release-Kennzeichen, die nach ihr kommt und vor der Etappe der wartenden liegt (Einspielen
    zwischen den Etappen). Eine Kennung prüft L2; eine unklare Angabe ist eine Lücke."""
    lieferungen = _lieferungen_des_plans(plan)
    weiter = {k: z["kanten"] for k, z in lieferungen.items()}
    fund = []
    for s in plan["stories"]:
        angaben = [a for a in storyfelder.zerlegen(s["braucht"]) if a["art"] != "kennung" and not im_geruest(a)]
        if not angaben:
            continue
        vor = {v: _erreichbar(weiter, v) for v in _erreichbar(weiter, s["id"]) if v in lieferungen and v != s["id"]}
        for a in angaben:
            von = [] if a["art"] == "unklar" else [v for v in sorted(vor) if _geliefert(a, lieferungen[v]["erzeugt"])]
            if any(_eingespielt(v, s["id"], vor, lieferungen) for v in von):
                continue
            grund = (f"{', '.join(von)} liefert es, aber zwischen den Etappen liegt kein Einspielen" if von else
                     "nicht als Verb, Code, Datei oder Testknoten lesbar" if a["art"] == "unklar" else
                     "weder im installierten Gerüst noch in erzeugt einer Vorgängerin mit Kante")
            fund.append((s["id"], "voraussetzung_fehlt", f"braucht {a['wert']}: {grund}"))
    return fund


def _eingespielt(liefernde, wartende, vor, lieferungen):
    von, bis = lieferungen[liefernde]["etappe"], lieferungen[wartende]["etappe"] if wartende in lieferungen else 0
    if von < 1 or bis < 1:  # ohne lesbare Etappe ist die Folge unbekannt
        return False
    return von == bis or any(lieferungen[r]["release"] and von <= lieferungen[r]["etappe"] < bis and (r == liefernde or liefernde in vor[r]) for r in vor)


ESKALATIONSFOLGE = ("T-PO", "E-PO", "Stab")  # S-524: diese drei in dieser Folge; weitere Zeilen schließt die Regel weder ein noch aus


def _planung_uebergaenge():
    """Die Verstöße der Übergangstabelle der Planung (`uebergaenge.json`) als Texte: Jeder Zustand einer Zeile ist bekannt, aus einem Endzustand führt keine
    Zeile, und jeder erreichbare Zustand, der kein Ende ist, führt zu einem Ende. `freigegeben` ist erreichbar."""
    import uebergaenge
    try:
        tabelle = uebergaenge.laden()["planung"]
        zustaende, ende = set(tabelle["zustaende"]), set(tabelle["ende"])
        kanten = [(z["von"], z["nach"]) for z in tabelle["uebergaenge"]]
    except (OSError, ValueError, KeyError, TypeError) as grund:
        return [f"die Tabelle ist unlesbar ({type(grund).__name__})"]
    weiter = _nachbarn(kanten)
    fehler = [f"{z} ist kein Zustand der Planung" for z in sorted({z for kante in kanten for z in kante if z is not None} - zustaende)]
    fehler += [f"aus dem Endzustand {z} führt ein Übergang" for z in sorted(ende & set(weiter))]
    erreicht = _erreichbar(weiter, None)
    fehler += [f"aus {z} führt kein Weg zu einem Ende" for z in sorted(erreicht - ende) if not _erreichbar(weiter, z) & ende]
    return fehler + ([] if "freigegeben" in erreicht else ["freigegeben ist nicht erreichbar"])


def _planung_fristen():
    """Die Verstöße der Fristfolge der Planung als Texte: je Stufe der Eskalation genau eine Frist, T-PO vor E-PO vor Stab, keine Stelle doppelt."""
    import eskalation
    try:
        ziele = [z["ziel"] for z in eskalation.stufen()]
    except kern.Verweigert as grund:
        return [f"die Stufen sind ungültig ({grund.grund})"]
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as grund:
        return [f"die Stufen sind unlesbar ({type(grund).__name__})"]
    fehler = [f"{z} steht doppelt" for z in sorted({z for z in ziele if ziele.count(z) > 1})]
    return fehler + ([] if tuple(z for z in ziele if z in ESKALATIONSFOLGE) == ESKALATIONSFOLGE or fehler else ["die Folge ist nicht T-PO, E-PO, Stab"])


def _h20(plan, daten):
    """S-524 (H-20): Nachgeplante Arbeit liegt nie in einer vergangenen Etappe, die Übergänge und die Fristen der Planung bilden eine Folge mit Ende, und kein
    Termin liegt vor dem Termin einer Vorgängerin. Dass eine nachgeplante Story dieselben Regeln besteht wie der Plan, prüft `nachgeplant_tor`."""
    aktiv = plan.get("aktive_etappe") or 0
    fund = [(s["id"], "nachgeplant_vorbei", f"nachgeplant in Etappe {plan['etappe'].get(s['id'], 0)}, aktiv ist {aktiv}; erst in einen Sprint der aktiven oder "
             "einer späteren Etappe einplanen") for s in plan["stories"] if s.get("nachgeplant") and plan["etappe"].get(s["id"], 0) < aktiv]
    fund += [(plan["planung"], "uebergang_ungueltig", text) for text in _planung_uebergaenge()]
    fund += [(plan["planung"], "fristfolge_ungueltig", text) for text in _planung_fristen()]
    termine = {}
    for k in plan["kriterien"]:
        if _messzeitpunkt(k.get("messzeitpunkt")) is not None and k["messzeitpunkt"].startswith("termin:"):
            termine.setdefault(k["eintrag"], []).append(k["messzeitpunkt"].removeprefix("termin:"))
    return fund + [(s["id"], "frist_vor_vorgaengerin", f"Messung am {min(termine[s['id']])}, die Vorgängerin {v} wird erst am {max(termine[v])} gemessen")
                   for s in plan["stories"] if s["id"] in termine for v in sorted({*s["kanten"], *s["wartet_auf"]})
                   if v in termine and min(termine[s["id"]]) < max(termine[v])]


def _genannt(kriterium, art):
    """Die Kennungen dieser Art (`S-` oder `AS-`), die das Kriterium nennt: im Satz und in der Messvorschrift."""
    return {n for feld in ("messbar", "messung") for n in KENNUNG.findall(kriterium[feld] or "") if n.startswith(art)}


AUSWEG_STORY = ("Ausweg: der T-PO setzt story_vorgaenger_setzen; am Feature abhaengigkeit_anfragen. Wird die Kante verweigert (andere Planung, ausserhalb), gibt es kein "
                "Verb dafür: an Gruender mit escalate.gruender")
AUSWEG_SCHRITT = "Ausweg: den Schritt an der Story anlegen, vor oder nach der er liegt, und diesen abschließen oder zurückziehen lassen"


def _an_story(weiter, zurueck, schritt):
    """Liegt der Außenschritt im Ablaufgraphen vor oder nach einer Story? Ein Review hält den Review-Knoten seines Features, zu dem jede Story führt; auch das
    gilt als nach der Story."""
    hinter = _erreichbar(weiter, schritt)
    if any(k.startswith("story:") for k in hinter | _erreichbar(zurueck, schritt)):
        return True
    return any(v.startswith("story:") for k in hinter if k.startswith("review:") for v in zurueck.get(k, ()))


def _bk11(plan, daten):
    """S-538 (B-k11, A-k23 Teil 5, T-94): Nennt ein Kriterium das Ergebnis einer anderen Story, steht sie als Vorgängerin da: als Kante, über eine angenommene
    Feature-Abhängigkeit oder im Ablaufgraphen. Aus einem Text liest die Plattform nicht, ob er das Ergebnis meint; jede genannte Story zählt, auch eine am Ende
    oder unbekannte. Am Feature zählt eine Story darunter nicht als andere; am Ziel und am Epic gibt es keine Kante, dort prüft L6. Ein genannter Außenschritt
    ist ein Knoten vor oder nach der Story, am Feature auch vor oder nach dem Feature selbst. Jeder offene Außenschritt des Plans liegt vor oder nach einer Story;
    eine Kante allein genügt nicht, denn am Feature oder Ziel hat jeder eine. Ein beendeter hält nichts mehr und zählt dort nicht.
    Eine Vorgängerin in einer späteren Etappe ist immer ein Einwand."""
    graph = plan["graph"]
    kanten = graph["kanten"] if graph is not None else []
    weiter, zurueck = _nachbarn(kanten), _nachbarn((nach, von) for von, nach in kanten)
    stories, features = {s["id"]: s for s in plan["stories"]}, {f["id"]: f for f in plan["features"]}
    eltern = {**plan.get("eltern", {}), **{s["id"]: s["parent"] for s in plan["stories"]}}
    vor = {s: {*z["kanten"], *z["wartet_auf"]} for s, z in stories.items()}
    for von, nach in kanten:
        if von.startswith("story:") and nach.removeprefix("story:") in vor and nach.startswith("story:"):
            vor[nach.removeprefix("story:")].add(von.removeprefix("story:"))
    fund = []
    for k in plan["kriterien"]:
        if k["eintrag"] in stories:
            fehlt = _genannt(k, "S-") - {k["eintrag"]} - vor[k["eintrag"]]
            orte = {f"story:{k['eintrag']}"}
        elif k["eintrag"] in features:
            fehlt = {s for s in _genannt(k, "S-") if eltern.get(s) not in (k["eintrag"], *features[k["eintrag"]]["kanten"])}
            orte = {f"feature:{k['eintrag']}", *(f"story:{s}" for s in stories if eltern[s] == k["eintrag"])}
        else:
            continue
        fund += [(_code(k), "ergebnis_ohne_kante", f"nennt {s}, aber {k['eintrag']} hat keine Kante darauf. {AUSWEG_STORY}") for s in sorted(fehlt)]
        for schritt in sorted(_genannt(k, "AS-")):
            a = f"aussenschritt:{schritt}"
            if not orte & (_erreichbar(weiter, a) | _erreichbar(zurueck, a)):
                fund.append((_code(k), "aussenschritt_ohne_kante", f"{schritt} ist kein Knoten vor oder nach {k['eintrag']}. {AUSWEG_SCHRITT}"))
    if graph is not None:
        ende = {f"aussenschritt:{a}" for a in plan.get("aussen_ende", ())}
        fund += [(a.partition(":")[2], "aussenschritt_ohne_kante", f"der Außenschritt liegt weder vor noch nach einer Story. {AUSWEG_SCHRITT}")
                 for a in graph["knoten"] if a.startswith("aussenschritt:") and a not in ende and not _an_story(weiter, zurueck, a)]
    etappe = plan["etappe"]
    return fund + [(s, "vorgaengerin_spaeter", f"wartet auf {v} in Etappe {etappe[v]}, steht selbst in Etappe {etappe[s]}")
                   for s in sorted(vor) for v in sorted(vor[s]) if v in stories and etappe[v] > etappe[s]]


def _bk13(plan, daten):
    """S-561 (B-k13, N-7 Teil 1): Jede Etappe mit Stories hat genau eine Release-Story, und jede andere Story der Etappe ist ihre Vorgängerin, als Kante, über
    eine angenommene Feature-Abhängigkeit oder als Kante Story vor Story im Ablaufgraphen (wie B-k11); ein Weg über andere Stories genügt nicht. Release-Story ist
    nur, was in den Daten so gekennzeichnet ist (`mergequeue.ist_release`), nie ein Text. Verworfene Stories zählen nicht, abgenommene ja. Eine Etappe ohne
    Stories braucht keine Release-Story. Stories ohne lesbare Etappe bilden zusammen eine eigene.
    S-562 (N-7 Teil 2): Ab der zweiten Etappe mit Stories hat jede Story ohne Vorgängerin in ihrer Etappe die Release-Story der Vor-Etappe als Vorgängerin. Die
    Vor-Etappe ist die letzte Etappe davor mit Stories; eine leere dazwischen zählt nicht. Aus der Nummer der Etappe entsteht keine Kante (R-33)."""
    stories = _lieferungen_des_plans(plan)
    kanten = {s: set(z["kanten"]) for s, z in stories.items()}
    for von, nach in (plan["graph"] or {}).get("kanten", ()):
        if von.startswith("story:") and nach.startswith("story:") and nach.removeprefix("story:") in kanten:
            kanten[nach.removeprefix("story:")].add(von.removeprefix("story:"))
    etappen = {}
    for s in sorted(stories):
        etappen.setdefault(stories[s]["etappe"], []).append(s)
    release = {e: [s for s in etappen[e] if stories[s]["release"]] for e in etappen}
    folge = sorted(etappen)
    fund = [(s, "release_vorgaengerin_fehlt", f"{s} hat in ihrer Etappe {e} keine Vorgängerin und wartet nicht auf die Release-Story der Vor-Etappe {vor}. "
             f"{AUSWEG_STORY}")
            for vor, e in zip(folge, folge[1:]) for s in etappen[e]
            if not set(etappen[e]) & (kanten[s] - {s}) and not set(release[vor]) & kanten[s]]
    for e in folge:
        if len(release[e]) != 1:
            fund.append((plan["planung"], "release_story_mehrfach", f"Etappe {e} hat mehrere Release-Stories: {', '.join(release[e])}") if release[e] else
                        (plan["planung"], "release_story_fehlt", f"Etappe {e} hat Stories, aber keine Release-Story"))
            continue
        (ende,) = release[e]
        fund += [(s, "release_kante_fehlt", f"{s} ist keine Vorgängerin der Release-Story {ende} ihrer Etappe {e}. {AUSWEG_STORY}")
                 for s in etappen[e] if s != ende and s not in kanten[ende]]
    return fund


REGELN = {"L1": _l1, "L2": _l2, "L3": _l3, "L4": _l4, "L5": _l5, "L6": _l6, "L7": _l7, "L8": _l8, "L9": _l9, "L10": _l10,
          "G-5": _rueckwaerts, "G-32": _rueckwaerts, "G-40": _g40, "R-20": _r20,  # R-20 (S-526): an STORY_KRITERIEN_MAX, nicht an kosten_usd wie L8
          "P-1": planlinter_texte.p1, "P-2": planlinter_texte.p2, "P-3": planlinter_texte.p3,
          "P-6": planlinter_texte.p6,
          "R-19": _r19,
          "P-4": _p4,
          "P-5": _p5,
          "H-20": _h20,
          "B-k11": _bk11,
          "B-k13": _bk13}


# --- Prüfen und Tor --------------------------------------------------------

def _einwand(zeile, kennung, code, text):
    return {"regel": zeile["regel"], "version": zeile["version"], "schwere": zeile["schwere"], "code": code, "kennung": kennung, "text": text}


def einwaende(plan, daten=None):
    """Alle Einwände in der Reihenfolge der Regeln in den Daten. Jeder trägt Regel-ID, Version und Schwere seiner Zeile."""
    daten = daten_pruefen(daten)
    return [_einwand(zeile, *fund) for zeile in daten["regeln"] if zeile["regel"] in REGELN and _gilt(zeile["regel"], daten, plan)
            for fund in REGELN[zeile["regel"]](plan, daten)]


OHNE_QUELLE = {"L8": "kosten_usd"}  # Regeln, die ohne dieses Feld im Schema nichts prüfen können; R-20 hat ihre Quelle (S-526)


def nicht_anwendbar(plan, daten=None):
    """Die geltenden Regeln, die mangels Datenquelle nichts geprüft haben, mit der Zahl der ungeprüften Stories: kein Einwand und kein Grün. Fehlt der Grenzwert,
    bleibt es beim Einwand `grenze_fehlt`."""
    daten = daten_pruefen(daten)
    if daten["l8"]["grenze_usd"].get(daten["l8"]["rolle"]) is None or not plan["stories"]:
        return []
    return [{"regel": z["regel"], "version": z["version"], "code": "datenquelle_fehlt", "feld": OHNE_QUELLE[z["regel"]], "anzahl": len(plan["stories"]),
             "kennungen": [s["id"] for s in plan["stories"]]}
            for z in daten["regeln"] if z["regel"] in REGELN and OHNE_QUELLE.get(z["regel"]) in plan.get("ohne_quelle", ())
            and _gilt(z["regel"], daten, plan)]


# --- S-1163 (OPL-267), Teil 2: aendert gegen den Baum des Produkts auf main ---------

AENDERT_UNBEKANNT = "aendert_unbekannt"
_ABSOLUT = re.compile(r"^(?:[/\\~]|[A-Za-z]:[/\\])")


def form_fehler(text):
    """S-1163 (OPL-267), Teil 1: die Angaben aus `aendert`, die kein Repo-Pfad sind, als [{wert, grund}]. Gründe: `absolut` (Wurzel, `~`, Laufwerk), `produkt_praefix`
    (`produkte/<produkt>/…`: `aendert` ist relativ zum Produkt der Story), `klammern` (Anmerkung statt Pfad) und `freitext` (Leerraum: kein Pfad). „keine“ und Kennungen
    sind keine Fehler. Eine Klammer steht auch quer über Trenner; darum prüft sie den ganzen Text. Aufrufer: `backlog._story_felder`."""
    fehler = []
    roh = text.replace("`", "")
    if "(" in roh or ")" in roh:
        fehler += [{"wert": t, "grund": "klammern"} for t in storyfelder._teile(roh) if "(" in t or ")" in t] or [{"wert": roh.strip(), "grund": "klammern"}]
    for angabe in storyfelder.zerlegen(text):
        wert = angabe["wert"]
        if "(" in wert or ")" in wert or angabe["art"] == "kennung":
            continue
        if _ABSOLUT.match(wert):
            fehler.append({"wert": wert, "grund": "absolut"})
        elif storyfelder.normal(wert).startswith("produkte/") or storyfelder.normal(wert).rstrip("/") == "produkte":
            fehler.append({"wert": wert, "grund": "produkt_praefix"})
        elif re.search(r"\s", wert):
            fehler.append({"wert": wert, "grund": "freitext"})
    return fehler


def hauptbaum(produkt):
    """Die Dateien des Hauptzweigs von `produkte/<produkt>` (ls-tree), None, wenn git keine Auskunft gibt (kein Repo, kein Zweig, Fehler). Liest nur."""
    import integration
    try:
        zweig = integration.hauptzweig(produkt)
        if not zweig:
            return None
        antwort = integration._git(integration._repo(produkt), "ls-tree", "-r", "-z", "--name-only", f"refs/heads/{zweig}")
    except (kern.Verweigert, OSError, subprocess.SubprocessError):
        return None
    return [z for z in antwort.stdout.split("\0") if z] if antwort.returncode == 0 else None


def _pfad_im_baum(pfad, dateien):
    """Gibt es die Datei, oder ihr Verzeichnis, oder (mit `/` am Ende oder als Ordner mit Inhalt) das Verzeichnis? Ein Muster mit Joker trifft eine Datei."""
    ganz = storyfelder.normal(pfad)
    if ganz == "*":
        return True
    if storyfelder.JOKER.search(ganz):
        return any(fnmatch.fnmatchcase(d, storyfelder.pfad_muster(ganz)) for d in dateien)
    ohne = ganz.rstrip("/")
    ordner = {o for d in dateien for o in _ordner_von(d)}
    if ganz.endswith("/"):
        return ohne in ordner
    return ohne in dateien or ohne in ordner or posixpath.dirname(ohne) in ordner or "/" not in ohne


def _ordner_von(datei):
    teile = datei.split("/")[:-1]
    return ["/".join(teile[:i]) for i in range(1, len(teile) + 1)]


def aendert_befunde_story(story, produkte, baeume):
    """Die Befunde `aendert_unbekannt` einer Story: je Pfad aus `aendert`, den im Baum keines ihrer Produkte hat (`baeume`: {produkt: Dateien oder None}). Ein
    Produkt ohne lesbaren Baum zählt nicht als Fund. Ein vorangestelltes `<produkt>/` gilt wie in `eingriff.passt`. Reiner Rechenschritt."""
    gelesen = {p: d for p, d in baeume.items() if d is not None and (not produkte or p in produkte)}
    if not gelesen:
        return []
    fund = []
    for pfad in storyfelder.pfade(story):
        if form_fehler(pfad):
            continue  # Teil 1 verweigert es beim Anlegen; hier nur Pfade der Form nach
        if not any(_pfad_im_baum(k, d) for p, d in gelesen.items()
                   for k in {pfad, storyfelder.normal(pfad).removeprefix(p + "/") if storyfelder.normal(pfad).startswith(p + "/") else pfad}):
            fund.append({"kennung": story["id"], "code": AENDERT_UNBEKANNT, "pfad": pfad, "produkte": sorted(gelesen),
                         "text": f"{pfad} gibt es im Hauptzweig von {', '.join(sorted(gelesen))} weder als Datei noch als Verzeichnis; auch ihr Verzeichnis fehlt"})
    return fund


def aendert_befunde(db, planung, m=None):
    """Die Befunde aendert_unbekannt der offenen Stories einer Planung, in jedem Zustand des Tors und des Schalters; sie sperren nie. Liest git je Produkt einmal."""
    import planung as planungsmodul
    m = m or kern.modell()
    stories = [s for s in planungsmodul._stories(db, [f["id"] for f in planungsmodul._features(db, planung)]) if s["status"] not in planungsmodul.ENDE]
    baeume = {}
    fund = []
    for s in stories:
        produkte = m["teams"].get(s["team"] or "", {}).get("produkte") or []
        for p in produkte:
            if p not in baeume:
                baeume[p] = hauptbaum(p)
        fund += aendert_befunde_story(s, produkte, {p: baeume[p] for p in produkte})
    return fund


def anzeige(db, planung):
    """Was `planung_lesen` vom Plan-Linter zeigt: {} ohne Tor, sonst `planlinter` mit den nicht anwendbaren Regeln und, solange geplant wird, den vorgeschlagenen
    Konfliktkanten (S-502). Nach der Planfreigabe prüft der Linter nachgeplante Stories und Änderungen; dann steht `planlinter` da, wenn eine Regel nichts prüfen
    konnte. Bricht das Lesen nie ab: Bei ungültigen Daten steht ihr Grund da. Nur Anzeige, geprüft wird hier nichts."""
    import planung as planungsmodul
    try:
        status = planungsmodul._planung(db, planung)["status"]
        if status not in ("teams", "vorlage", "beantragt", "freigegeben") or not aktiv(db, planung):
            unbekannt = aendert_befunde(db, planung) if status in ("teams", "vorlage", "beantragt", "freigegeben") else []  # S-1163: auch ohne Tor
            return {"planlinter": {"aendert_unbekannt": unbekannt}} if unbekannt else {}
        features = [f["id"] for f in planungsmodul._features(db, planung)]
        zeilen = nicht_anwendbar({"stories": [s for s in planungsmodul._stories(db, features) if s["status"] not in planungsmodul.ENDE], "ohne_quelle": _ohne_quelle(db),
                                  "regeln_an": regeln_der_planung(planungsmodul._planung(db, planung)["planlinter_regeln"])})
    except Exception as fehler:
        return {"planlinter": {"fehler": _grund(fehler)}}
    try:
        unbekannt = aendert_befunde(db, planung)  # S-1163: ein Befund, kein Einwand; er sperrt nie
    except Exception:  # das Lesen bricht nie ab
        unbekannt = []
    extra = {"aendert_unbekannt": unbekannt} if unbekannt else {}
    if status == "freigegeben":
        return {"planlinter": {"nicht_anwendbar": zeilen, **extra}} if zeilen or extra else {}
    try:
        import ablaufgraph
        vorschlag = ablaufgraph.konflikt_vorschlag(db, planung, kern.modell())
    except Exception as fehler:  # ein Fehler des Vorschlags löscht die Zählung nicht
        vorschlag = {"konflikt_kanten": [], "konflikt_fehler": _grund(fehler)}
    return {"planlinter": {"nicht_anwendbar": zeilen, **vorschlag, **extra}}


def _grund(fehler):
    return fehler.grund if isinstance(fehler, kern.Verweigert) else type(fehler).__name__


def pruefen(db, planung, m=None, ohne=(), vorgemerkt=()):
    return einwaende(plan_lesen(db, planung, m, ohne, vorgemerkt))


# --- H-5 (S-522): Befunde des Planprüfers ------------------------------------

def checkliste_pruefen(daten=None):
    """{Regel-ID: Zeile} der Checkliste. Eine leere Liste, eine Zeile mit leerem Pflichtwert oder eine doppelte Regel: verweigert mit `planlinter_ungueltig`.
    Schwere, Sperrwirkung, Impuls-Art und Adressat je Regel-ID setzt der Gründer; bis dahin ist die Liste leer."""
    import planung
    daten = daten_pruefen(daten)
    zeilen = daten["checkliste"]
    fehler = [] if isinstance(zeilen, list) and zeilen else ["checkliste: leer"]
    for z in zeilen if not fehler else []:
        if not isinstance(z, dict) or set(z) != CHECKLISTE_FELDER or not all(_text(z[f]) for f in ("regel", "schwere", "impuls_art", "adressat", "quelle")):
            fehler.append("checkliste: form_ungueltig")
        elif not (type(z["version"]) is int and z["version"] >= 1 and type(z["sperrt"]) is bool and z["schwere"] in daten["schweren"]
                  and z["impuls_art"] in planung.IMPULS_ARTEN):
            fehler.append(f"checkliste {z['regel']}: wert_ungueltig")
    if not fehler and len({z["regel"] for z in zeilen}) != len(zeilen):
        fehler.append("checkliste: doppelt")
    if fehler:
        raise kern.Verweigert("planlinter_ungueltig", fehler=fehler)
    return {z["regel"]: z for z in zeilen}


FREITEXT = ("was", "messbar", "grund", "aendert", "braucht", "erzeugt")  # Felder des Planinhalts, aus denen ein Zitat stammen kann
URTEIL_OHNE_REGEL = "urteil"  # G-16: so steht ein Einwand ohne Regel-ID im Feld regel


def _objekte(wert):
    if isinstance(wert, dict):
        yield wert
    for teil in wert.values() if isinstance(wert, dict) else wert if isinstance(wert, (list, tuple)) else ():
        yield from _objekte(teil)


def _stellen(planinhalt):
    """{Kennung: [Texte]} des Pakets. Kennung ist nur, was dort etwas bezeichnet: ein Feld `id`, der Eintrag eines Kriteriums, `<Eintrag>:<Schlüssel>`, ein
    zurückgestelltes Kriterium oder ein Ziel mit Budget. Zu einem Kriterium gehören auch die Texte seines Eintrags und zu einem Eintrag die seiner Kriterien."""
    stellen, eigene, objekte = {}, {}, list(_objekte(planinhalt))
    for o in objekte:
        texte = [o[f] for f in FREITEXT if _text(o.get(f))]
        kennungen = [o[f] for f in ("id", "kriterium", "ziel", "eintrag") if _text(o.get(f))]
        if _text(o.get("eintrag")) and _text(o.get("schluessel")):
            kennungen.append(f"{o['eintrag']}:{o['schluessel']}")
        if _text(o.get("id")):
            eigene.setdefault(o["id"], []).extend(texte)
        for k in kennungen:
            stellen.setdefault(k, []).extend(texte)
    for k in stellen:
        if ":" in k:
            stellen[k] += eigene.get(k.partition(":")[0], [])
    return stellen


def _zitiert(zitat, texte):
    """Ein Zitat ist ein ganzes Feld oder mindestens zwei Wörter daraus, an Wortgrenzen. Eine Kennung ohne jeden Text im Paket (Sprint, go-Schritt) hat nichts
    zu zitieren: Dort ist das Zitat leer, und nur dort."""
    zitat = zitat.strip()
    if not texte or not zitat:
        return not texte and not zitat
    teil = re.compile(rf"(?<!\w){re.escape(zitat)}(?!\w)") if len(zitat.split()) > 1 else None
    return any(t.strip() == zitat or (teil is not None and teil.search(t) is not None) for t in texte)


def _hinweis(befund):
    return isinstance(befund, dict) and (not _text(befund.get("regel")) or befund["regel"] == URTEIL_OHNE_REGEL)


def _h5(befund, zeilen, stellen):
    """Die Ursachen, aus denen dieser Befund die Regel H-5 verletzt. Ohne Regel-ID ist er ein Hinweis (`urteil`, G-16) und nie ein Sperrgrund."""
    if not isinstance(befund, dict):
        return ["befund_ungueltig"]
    if _hinweis(befund):
        return []
    zeile = zeilen.get(befund["regel"])
    if zeile is None:
        return ["regel_unbekannt"]
    ursachen = []
    if not _text(befund.get("schwere")):
        ursachen.append("schwere_fehlt")
    elif befund["schwere"] != zeile["schwere"]:
        ursachen.append("schwere_abweichend")
    if not _text(befund.get("kennung")) or befund["kennung"] not in stellen:
        ursachen.append("kennung_nicht_im_paket")
    elif not isinstance(befund.get("zitat"), str) or not _zitiert(befund["zitat"], stellen[befund["kennung"]]):
        ursachen.append("zitat_nicht_im_paket")
    return ursachen


BEFUNDREGELN = {"H-5": _h5}


def befunde_einwaende(befunde, paket, daten=None):
    """Einwände der Regel H-5 gegen die Befunde zu genau diesem Eingabepaket (`planung.eingabepaket`)."""
    daten = daten_pruefen(daten)
    zeilen = checkliste_pruefen(daten)
    if not isinstance(befunde, list):
        raise kern.Verweigert("planlinter_ungueltig", fehler=["befunde: keine_liste"])
    stellen = _stellen(paket["planinhalt"])
    h5 = next(z for z in daten["regeln"] if z["regel"] == "H-5")
    return [_einwand(h5, befund.get("kennung", "") if isinstance(befund, dict) else "", ursache, f"Befund {nummer}: {ursache}")
            for nummer, befund in enumerate(befunde) for ursache in _h5(befund, zeilen, stellen)]


def befunde_tor(befunde, paket, daten=None):
    """Aufrufer: `planpruefer.ergebnis_pruefen`, sobald das Tor an ist. Verweigert Befunde, die H-5 verletzen; sonst je Befund mit Regel-ID Schwere, Sperrwirkung, Impuls-Art und Adressat, nur aus der Checkliste."""
    verweigern(befunde_einwaende(befunde, paket, daten))
    zeilen = checkliste_pruefen(daten)
    return [{"regel": b["regel"], "kennung": b["kennung"], **{f: zeilen[b["regel"]][f] for f in ("schwere", "sperrt", "impuls_art", "adressat")}}
            for b in befunde if not _hinweis(b)]


def aktiv(db, planung):
    """Gilt das Tor für diese Planung? Nie für eine aus dem Bestand (alt) und nie, solange der Schalter aus ist."""
    import planung as planungsmodul
    return planungsmodul.regel_gilt(db, planung, "planlinter") and schalter() == "an"


def verweigern(funde):
    """Verweigert bei mindestens einem Einwand; Grund, Regel-ID und Schwere des ersten, alle unter `einwaende`."""
    if funde:
        raise kern.Verweigert("planlinter_verstoss", regel=funde[0]["regel"], schwere=funde[0]["schwere"], einwaende=funde,
                              ersatz="Den Plan ändern. In der Vorlage ändert niemand mehr etwas: Gruender oder das Sparring gibt sie mit `./firma planung impuls` "
                                     "und `--art schnitt` an die Einheiten zurück.")


def folge_verletzt(db, planung, story, etappe=None):
    """S-519 (G-5): die Paare [wartende Story, Vorgängerin], die rückwärts laufen, mit `etappe` so, als wäre `story` dort eingeplant. Leer, wo das Tor nicht
    gilt; dann bleibt es bei S-O2.1 (dort verweigert eine spätere Etappe nicht)."""
    import planung as planungsmodul
    return planungsmodul._etappen_folge_verletzt(db, story, etappe) if aktiv(db, planung) else []


def folge_verweigern(paare):
    zeile = next(z for z in daten_pruefen()["regeln"] if z["regel"] == "G-5")
    raise kern.Verweigert("spaetere_etappe", regel="G-5", schwere=zeile["schwere"], kanten=paare,
                          ersatz="Eine Vorgängerin löst der T-PO der wartenden Story mit `story_vorgaenger_entfernen`. Eine angenommene Feature-Abhängigkeit löst "
                                 "niemand mehr: Dann melde es deinem E-PO, er meldet es Gruender mit escalate.gruender; Gruender verwirft eine der Stories. Ist eine von "
                                 "beiden am Ende, geht es ohne Weiteres.")


def folge_pruefen(db, planung, story):
    """S-519 (G-5): an `story_vorgaenger_setzen`, nach dem Schreiben in derselben Transaktion. `story_einplanen` fragt `folge_verletzt` vorher, damit seine
    Meldung die Weigerung überlebt."""
    paare = folge_verletzt(db, planung, story)
    if paare:
        folge_verweigern(paare)


def _nach_freigabe(funde):
    return [e for e in funde if e["regel"] not in NUR_PLANFREIGABE]


def vor_aenderung(db, planung, m=None):
    """S-508: die Einwände vor einer Änderung nach der Planfreigabe, für `nach_aenderung`; None, wo das Tor nicht gilt."""
    return _nach_freigabe(pruefen(db, planung, m)) if aktiv(db, planung) else None


def nach_aenderung(db, planung, vorher, m=None, zeitpunkt="eintrag_aendern"):
    """S-508: verweigert, was die Änderung an Einwänden neu bringt, mit dem Grund des Tors. Was schon vorher bestand, hält sie nicht auf. In derselben
    Transaktion nach dem Schreiben; eine Weigerung rollt es zurück."""
    neu = [e for e in _nach_freigabe(pruefen(db, planung, m)) if e not in vorher] if vorher is not None else []
    if neu:
        raise kern.Verweigert("planlinter_verstoss", regel=neu[0]["regel"], schwere=neu[0]["schwere"], einwaende=neu, zeitpunkt=zeitpunkt,
                              ersatz="Die Felder so ändern, dass kein neuer Einwand entsteht; sonst eine neue Planung (`./firma planung impuls`).")


def tor(db, planung, m=None, ohne=(), vorgemerkt=()):
    """Verweigert einen Plan mit Einwand (`planlinter_verstoss`). Aufrufer: Planantrag, Wirkung der Planfreigabe und das letzte `team_fertig`.
    `ohne` und `vorgemerkt` wie in `plan_lesen`, aus den Listen des Antrags; beim letzten `team_fertig` gibt es ihn noch nicht, dort zählen die wirkenden
    Vormerkungen aus Phase B (S-484). Der Planantrag prüft danach seine eigene Liste."""
    if aktiv(db, planung):
        verweigern(pruefen(db, planung, m, ohne, vorgemerkt))


def _betrifft(kennung, story):
    """Gehört der Einwand zur Story (`S-1`, `S-1:k1`, im Graphen `story:S-1`, `kriterium:S-1:k1`)?"""
    return story in kennung.split(":")


def _ohne_story(plan, story):
    """Derselbe Plan, als gäbe es die Story nicht."""
    def fremd(knoten):
        return knoten != f"story:{story}" and not knoten.startswith(f"kriterium:{story}:")

    graph = plan["graph"] and {"knoten": [k for k in plan["graph"]["knoten"] if fremd(k)],
                               "kanten": [k for k in plan["graph"]["kanten"] if fremd(k[0]) and fremd(k[1])]}
    return {**plan, "graph": graph, "stories": [s for s in plan["stories"] if s["id"] != story],
            "kriterien": [k for k in plan["kriterien"] if k["eintrag"] != story],
            **({"lieferungen": {s: z for s, z in plan["lieferungen"].items() if s != story}} if "lieferungen" in plan else {}),
            **({"faehigkeit_luecken": [l for l in plan["faehigkeit_luecken"] if l[0] != story]} if plan.get("faehigkeit_luecken") else {}),
            "eltern": {s: f for s, f in plan.get("eltern", {}).items() if s != story},
            "alle_stories": {s: z for s, z in plan.get("alle_stories", {}).items() if s != story},
            "traegt": {k: [t for t in traeger if t.partition(":")[0] != story] for k, traeger in plan["traegt"].items()}}


def nachgeplant_einwaende(db, story, m=None):
    """S-524 (H-20, T-21): die Einwände gegen eine nachgeplante Story einer freigegebenen Planung und gegen die Planung selbst. Leer, wo das Tor nicht gilt.
    Dazu jeder Einwand an einem anderen Eintrag, den es ohne sie nicht gäbe (eine wartende Story, ein Kriterium darüber). Was auch ohne sie besteht, hält sie
    nicht auf."""
    import planung as planungsmodul
    kopf = planungsmodul.planung_von(db, story["id"])
    if kopf is None or kopf["status"] != "freigegeben" or not story["nachgeplant"] or not aktiv(db, kopf["id"]):
        return []
    plan = plan_lesen(db, kopf["id"], m)
    funde = _nach_freigabe(einwaende(plan))
    if not funde:
        return []
    andere = [z["id"] for z in db.execute("SELECT id FROM eintraege WHERE ebene = 'story' AND nachgeplant = 1 AND fence = 0 AND status IN ('entwurf', 'bereit') "
                                          "AND id != ?", (story["id"],))]
    neu = verursacht(plan, story["id"], andere, einwaende, _fachreview_belegt(db, plan, m or kern.modell()))
    return [e for e in funde if e["kennung"] == kopf["id"] or _betrifft(e["kennung"], story["id"]) or e in neu]


def _fachreview_belegt(db, plan, m):
    """S-524, S-525: die Kriterien am Ziel mit Fachreview, zu denen eine abgenommene Story unter dem Ziel das Review trägt (`fachreview.belegt`)."""
    import fachreview
    belegt = set()
    for k in plan["kriterien"]:
        if k["ebene"] == "ziel" and k["pruefart"] == "fachreview":
            stories = db.execute(f"SELECT id, runde FROM eintraege WHERE ebene = 'story' AND status = 'abgenommen' AND id IN ({kern.NACHFAHREN_SQL})",
                                 (k["eintrag"],)).fetchall()
            if any(fachreview.belegt(db, s, k["pruefung"], m) for s in stories):
                belegt.add(_code(k))
    return belegt


def verursacht(plan, story, andere, pruefe, belegt=frozenset()):
    """S-524: die Einwände im Plan, die es ohne die Story nicht gäbe: gegen den ganzen Plan und gegen den ohne die `andere`n noch nicht gezogenen nachgeplanten
    Stories. Sonst deckten zwei, die denselben Einwand an einem Dritten bringen, einander. Fehlt ohne sie nur die Story zum Fachreview
    (fachreview_ohne_story), ist fachreview_unmoeglich am selben Kriterium nur dann kein neuer Einwand, wenn es in `belegt` steht: Eine abgenommene Story trägt
    das Review. Verworfene Stories und gar keine zählen nicht."""
    funde = pruefe(plan)

    def neu(voll):
        bestand = pruefe(_ohne_story(voll, story))
        ohne = {e["kennung"] for e in bestand if e["code"] == "fachreview_ohne_story"}
        return [e for e in pruefe(voll) if e not in bestand and not (e["code"] == "fachreview_unmoeglich" and e["kennung"] in ohne and e["kennung"] in belegt)]

    allein = plan
    for kennung in andere:
        allein = _ohne_story(allein, kennung)
    gefunden = [*neu(plan), *(neu(allein) if andere else [])]
    return [e for e in funde if e in gefunden]


def nachgeplant_tor(db, story, m=None):
    """Aufrufer: `bereit_setzen`, solange sich an der Story noch alles ändern lässt."""
    funde = nachgeplant_einwaende(db, story, m)
    if funde:
        raise kern.Verweigert("planlinter_verstoss", regel=funde[0]["regel"], schwere=funde[0]["schwere"], einwaende=funde,
                              ersatz="Die Story ist im Entwurf: Felder mit `eintrag_aendern`, Kriterien mit `kriterium_setzen`, Kanten mit "
                                     "`story_vorgaenger_setzen` und den Sprint mit `story_einplanen` ändern, dann `bereit_setzen`.")


def nachgeplant_sperrt(db, story):
    """Der Grund, aus dem `ziehbar` eine nachgeplante Story noch nicht vergibt, sonst None. Nur vor dem ersten Ziehen (bereit). Ungültige Daten sperren mit
    `planlinter_ungueltig`, gleich welche."""
    if story["status"] != "bereit" or not story["nachgeplant"]:
        return None
    try:
        return "planlinter_verstoss" if nachgeplant_einwaende(db, story) else None
    except kern.Verweigert:
        return "planlinter_ungueltig"


def feature_geaendert(db, planung, feature):
    """S-524 (H-20, T-13): Ändert der E-PO in Phase C ein Feature, sind die Teams, die daran bauen, nicht mehr fertig. Die Teams, deren Marke fällt; leer, wo
    das Tor nicht gilt, und beim Verwerfen: Dann bleibt am Feature nichts zu planen, die Marke fällt nur über die Stories, die mit ihm fallen."""
    import planung as planungsmodul
    if db.execute("SELECT status FROM eintraege WHERE id = ?", (feature,)).fetchone()["status"] in planungsmodul.ENDE:
        return []
    return planungsmodul._feature_teams(db, feature) if aktiv(db, planung) else []
