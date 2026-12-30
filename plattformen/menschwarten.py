"""S-472 (Z-38 A-k23 Teil 6, OPL-39): was auf einen Menschen wartet, als Daten. Abgeleitet aus den Tabellen der Plattform.
Lesend bis auf die Schreibwege aus S-1758: `mensch_warten`, `mensch_entschieden` und `onhold_setzen`.

Ein Eintrag ist `{art, kennung, bezug, an, seit, alter_min, frist_min, grund}`, die ältesten zuerst. Als Mensch zählen Gruender, das Sparring und der Architekt
(`uebergaenge_warten.json`, regel_wartezustand). Gesendet wird hier nichts: Meldungen zu Außenschritten sendet nur `takt._aussen_erinnern`.
Checked by: tests/test_menschwarten.py, tests/test_menschwarten_takt.py.
S-694 (C-09): Der Takt führt daraus die Warteschlange „wartet auf Mensch“ (`takt.warteschlange_mensch`): Außenschritte, Freigaben, Termine, Status wartet_mensch.
S-733 (D-6): `wartet` sagt, ob Story, Ziel oder Planung im Status wartet_mensch stehen. Daran hängen Is-alive, die Staffel (`eskalation.eskalieren`,
`eskalation.weiterstufen`), die Stufen der Außenschritte (`takt._aussen_erinnern`, `takt._aussen_frist`) und der Zielvorgang (`zielphase.frist_pruefen`):
kein Stufenlauf an T-PO, E-PO oder Stab. Die Erinnerung an den Gründer sendet `takt._mensch_erinnern`.
S-596 (G-37, NZ-11, R-10 Teil C-E2; E1 vom 03.12.): die Zeile „wartet auf Gründer“ (`GRUND_GRUENDER`, art `eskalation`, `an` gruender). Sie steht für eine Story in
onhold, deren Eskalation über die Staffel an der letzten Stufe im Ausgang onhold abgeschlossen ist (`eskalation.staffel_ende`, Marke `staffel_ende:<ES-n>`), ab dem Ende der Eskalation, ohne
Frist. Sie fällt von selbst weg, sobald ein Vorfahr (Feature, Epic, Ziel) abgenommen oder verworfen ist. Nur Anzeige: kein Übergang, kein Verb, keine Nachricht.
"""
import json

import aussen
import fristuhr
import kern
import uebergaenge
import uebergaenge_warten

GRUND_AUSSEN = "wartet auf Außenschritt"
GRUND_FREIGABE = "wartet auf Freigabe"
GRUND_TERMIN = "wartet auf Termin"
GRUND_STATUS = "wartet auf Mensch"
GRUND_GRUENDER = "wartet auf Gründer"  # S-596 (G-37): Wortlaut aus k1
VORFAHR_ENDE = ("abgenommen", "verworfen")  # S-596 (E1): ist ein Vorfahr so, fällt die Zeile weg
STATUS = "wartet_mensch"  # S-733 legt ihn in den Tabellen an; seit S-1758 schreibt ihn allein `mensch_warten`


def schluessel(wer):
    """Name des Wartenden in den Daten: `architekt` für die Kennung des Architekten, sonst der Wert selbst."""
    return "architekt" if kern.ist_architekt(wer) else wer


def wartet(db, gegenstand):
    """S-733 (D-6): True, wenn der Eintrag oder die Planung mit dieser Kennung im Status wartet_mensch steht. Liest nur die Spalte `status`, nie `liste`:
    Ein offener Außenschritt oder eine Freigabe macht einen Gegenstand nicht zu einem, der auf den Gründer wartet."""
    if not isinstance(gegenstand, str) or not gegenstand:
        return False
    zeile = db.execute("SELECT status FROM eintraege WHERE id = ? UNION ALL SELECT status FROM planungen WHERE id = ?", (gegenstand, gegenstand)).fetchone()
    return zeile is not None and zeile["status"] == STATUS


def _lage(db, gegenstand):
    """S-1758: (ebene, status) eines Eintrags oder einer Planung für die Schreibwege; unbekannt: `gegenstand_unbekannt`."""
    zeile = db.execute("SELECT ebene, status FROM eintraege WHERE id = ? UNION ALL SELECT 'planung', status FROM planungen WHERE id = ?",
                       (gegenstand, gegenstand)).fetchone()
    if zeile is None:
        raise kern.Verweigert("gegenstand_unbekannt", id=gegenstand)
    return zeile["ebene"], zeile["status"]


def mensch_warten(db, gegenstand):
    """S-1758 (D-6): der Schreibweg nach wartet_mensch, in der offenen Transaktion `db` der Plattform. Erlaubt sind genau die Zeilen der Übergangstabelle
    (Story aus gezogen oder in_arbeit, Ziel aus bereit, Planung aus freigegeben). Eine Story verliert dabei ihren Claim. Kein MCP- oder CLI-Verb."""
    ebene, vorher = _lage(db, gegenstand)
    uebergaenge.pruefen(ebene, vorher, STATUS)
    if ebene == "planung":
        db.execute("UPDATE planungen SET status = 'wartet_mensch', geaendert = ? WHERE id = ? AND status = ?", (kern.jetzt_iso(), gegenstand, vorher))
    else:
        db.execute("UPDATE eintraege SET status = 'wartet_mensch', claim_agent = NULL, claim_instanz = NULL, claim_ablauf = NULL, geaendert = ? "
                   "WHERE id = ? AND status = ?", (kern.jetzt_iso(), gegenstand, vorher))
    if ebene == "story":
        import spur  # spät: menschwarten bleibt für die lesenden Wege ohne spur; der Aufruf steht in der Funktion der Schreibstelle (RS-13)
        spur.uebergang(db, gegenstand, vorher, STATUS, "mensch_warten")
    _belegen(db, gegenstand, ebene, vorher, STATUS, "mensch_warten")


def mensch_entschieden(db, gegenstand, mensch):
    """S-1758 (D-6): der Weg zurück aus wartet_mensch, nur für Gruender oder das Sparring im eigenen Terminal (`kern.mensch_pruefen`), nie auf dem Weg des Architekten. Story und Ziel gehen
    nach bereit, die Planung nach freigegeben. Aus jedem anderen Status verweigert `wartet_nicht`: blockiert hat nach bereit seinen eigenen Ausgang."""
    if kern.architekt_auftrag():  # keine Zeile in E-16: der Weg des Architekten gilt hier nicht
        raise kern.Verweigert("nur_mensch_im_eigenen_terminal")
    kern.mensch_pruefen(mensch)
    ebene, vorher = _lage(db, gegenstand)
    if vorher != STATUS:
        raise kern.Verweigert("wartet_nicht", id=gegenstand, status=vorher)
    nach = "freigegeben" if ebene == "planung" else "bereit"
    uebergaenge.pruefen(ebene, vorher, nach)
    if ebene == "planung":
        db.execute("UPDATE planungen SET status = 'freigegeben', geaendert = ? WHERE id = ? AND status = ?", (kern.jetzt_iso(), gegenstand, vorher))
    else:
        db.execute("UPDATE eintraege SET status = 'bereit', geaendert = ? WHERE id = ? AND status = ?", (kern.jetzt_iso(), gegenstand, vorher))
    if ebene == "story":
        import spur  # spät, wie in `mensch_warten`
        spur.uebergang(db, gegenstand, vorher, nach, "mensch_entschieden")
    _belegen(db, gegenstand, ebene, vorher, nach, "mensch_entschieden")


def onhold_setzen(db, gegenstand, mensch):
    """S-1758: der Eingang nach onhold für Ziel (aus bereit) und Planung (aus freigegeben). onhold ist Endzustand ohne Ausgang, darum nur Gruender oder das
    Sparring im eigenen Terminal. Eine Story erreicht onhold allein über `eskalation.staffel_ende`: `nur_ziel_und_planung`."""
    if kern.architekt_auftrag():  # keine Zeile in E-16: der Weg des Architekten gilt hier nicht
        raise kern.Verweigert("nur_mensch_im_eigenen_terminal")
    kern.mensch_pruefen(mensch)
    ebene, vorher = _lage(db, gegenstand)
    if ebene not in ("ziel", "planung"):
        raise kern.Verweigert("nur_ziel_und_planung", id=gegenstand, ebene=ebene)
    uebergaenge.pruefen(ebene, vorher, "onhold")
    if ebene == "planung":
        db.execute("UPDATE planungen SET status = 'onhold', geaendert = ? WHERE id = ? AND status = ?", (kern.jetzt_iso(), gegenstand, vorher))
    else:
        db.execute("UPDATE eintraege SET status = 'onhold', geaendert = ? WHERE id = ? AND status = ?", (kern.jetzt_iso(), gegenstand, vorher))
    _belegen(db, gegenstand, ebene, vorher, "onhold", "staffel_onhold")


def _belegen(db, gegenstand, ebene, vorher, nach, ereignis):
    """S-1758: Kettenzeile je Wechsel. Die Spur einer Story schreibt die rufende Funktion davor. `nachweis` steht als Letztes in der Transaktion."""
    kern.nachweis(f"menschwarten.{ereignis}", {"id": gegenstand, "ebene": ebene, "von": vorher, "nach": nach}, db=db)


def _aussenschritte(db, jetzt):
    """Offene Außenschritte, je mit dem, auf den sie warten (`aussen.bediener_wirksam`), und ab dem Eintritt in den Zustand: anfrage ab der Anlage, in_arbeit ab
    dem Beginn, wie Is-alive. Messungen der Plattform erst ab messbar, gezählt ab der Marke des Takts; ist der Bezug verworfen, wartet niemand mehr.
    Ein go-Schritt, der unter einem Go vorab auf den Stab wartet, fehlt (`aussen.go_pruefung_offen`)."""
    m = kern.modell()
    eintraege = []
    for z in db.execute("SELECT a.*, e.status AS bezug_status FROM aussenschritte a LEFT JOIN eintraege e ON e.id = a.bezug "
                        "WHERE a.status IN ('anfrage', 'in_arbeit') ORDER BY a.rowid").fetchall():
        if z["bezug_status"] == "verworfen":
            continue
        if z["art"] == "go" and z["status"] == "anfrage" and aussen.go_pruefung_offen(db, z, m):  # S-694: wartet auf die Prüfung des Stabs, keines Menschen
            continue
        if aussen.ruht(db, z):  # S-527: Während der Nacharbeit wartet niemand auf ihn
            continue
        seit = z["erstellt"]
        if z["von"] in aussen.INTERN or aussen.misst_an_story(db, z):
            marke = db.execute("SELECT zustand FROM takt_versuche WHERE schluessel = ?", (f"aussen_messbar:{z['id']}",)).fetchone()
            if marke is None and not aussen.messbar(db, z)[0]:
                continue
            seit = marke["zustand"] if marke else jetzt.isoformat(timespec="seconds")
        if z["status"] == "in_arbeit" and z["begonnen"]:
            seit = z["begonnen"]
        an = schluessel(aussen.bediener_wirksam(db, z))
        try:
            je_bediener = uebergaenge_warten.bediener_frist(an) if z["status"] == "anfrage" else None
        except uebergaenge_warten.UebergangVerweigert:  # die Weigerung steht in der Kette (`takt._aussen_frist`); die Anzeige nimmt den Standard
            je_bediener = None
        frist = (je_bediener or uebergaenge_warten.frist("aussenschritt", z["status"]))[0]
        eintraege.append({"art": "aussenschritt", "kennung": z["id"], "bezug": z["bezug"], "an": an, "seit": seit, "frist_min": frist, "grund": GRUND_AUSSEN})
    return eintraege


def _json(text, art):
    try:
        wert = json.loads(text or "")
    except ValueError:
        return art()
    return wert if isinstance(wert, art) else art()


def _freigaben(db, jetzt):
    """Offene Anträge auf Freigabe. Entschieden werden sie beim Menschen (`an` gruender); ob der Architekt dafür einen Weg hat, entscheidet diese Anzeige nicht.
    S-692 (A4): Ausnahme ist eine Zwischenfreigabe der Art kriterium, die nach `planpruefung.zwischen_an` beim Architekten liegt (`an` architekt). Abgeleitet
    beim Lesen aus Schalter und Lage, ohne Spalte: Nach dem Ausschalten wartet sie wieder auf den Gründer."""
    import planpruefung  # spät: planpruefung liest planung und backlog
    frist = uebergaenge_warten.frist("freigabe", "offen")[0]
    eintraege = []
    for z in db.execute("SELECT id, art, gegenstand, erstellt FROM freigaben WHERE status = 'offen' ORDER BY rowid").fetchall():
        gegenstand = _json(z["gegenstand"], dict)
        bezug = next((gegenstand[f] for f in ("eintrag", "planung", "id") if isinstance(gegenstand.get(f), str)), "")
        an = planpruefung.zwischen_an(db, gegenstand) if z["art"] == "kriterium" else "gruender"
        eintraege.append({"art": "freigabe", "kennung": z["id"], "bezug": bezug, "an": an, "seit": z["erstellt"], "frist_min": frist, "grund": GRUND_FREIGABE})
    return eintraege


def _termine(db, jetzt):
    """Offene Termine mit einem Menschen als Teilnehmer, ab ihrem Zeitpunkt. Ein Termin nur unter Agenten oder in der Zukunft wartet auf niemanden hier."""
    eintraege = []
    for z in db.execute("SELECT id, story, planung, teilnehmer, zeitpunkt, status FROM termine WHERE status IN ('angefragt', 'laeuft') ORDER BY rowid").fetchall():
        try:
            if kern.zeit_lesen(z["zeitpunkt"]) > jetzt:
                continue
        except kern.Verweigert:
            pass  # unlesbar: steht ohne Alter vorn
        for an in _json(z["teilnehmer"], list):
            if an in kern.MENSCHEN or kern.ist_architekt(an):
                eintraege.append({"art": "termin", "kennung": z["id"], "bezug": z["story"] or z["planung"], "an": schluessel(an), "seit": z["zeitpunkt"],
                                  "frist_min": uebergaenge_warten.frist("termin", z["status"])[0], "grund": GRUND_TERMIN})
    return eintraege


def _status_wartet(db, jetzt):
    """Story, Ziel oder Planung im Status wartet_mensch. Gezählt ab der letzten Änderung, einen Eintritt in den Zustand speichert keine Tabelle. Die Frist
    steht je Ebene in `uebergaenge.json` (wartezustaende), ohne Zeile keine. S-763: Der Wartende ist das Feld `empfaenger` der Zeile, wenn es ein Mensch der
    Geschäftsführung ist (`uebergaenge_warten.WARTENDE_MENSCHEN`, etwa `sparring`), sonst wie bisher Gruender."""
    daten = uebergaenge.laden()
    eintraege = []
    for tabelle, spalte in (("eintraege", "ebene"), ("planungen", "'planung'")):
        for z in db.execute(f"SELECT id, {spalte} AS ebene, geaendert FROM {tabelle} WHERE status = ? ORDER BY rowid", (STATUS,)).fetchall():
            regel = daten.get(z["ebene"], {}).get("wartezustaende", {}).get(STATUS, {})
            wer = regel.get("empfaenger")
            an = wer if wer in uebergaenge_warten.WARTENDE_MENSCHEN else "gruender"
            eintraege.append({"art": z["ebene"], "kennung": z["id"], "bezug": z["id"], "an": an, "seit": z["geaendert"], "frist_min": regel.get("frist_min"),
                              "grund": GRUND_STATUS})
    return eintraege


def _vorfahr_am_ende(db, kennung):
    """Ist ein Vorfahr des Eintrags (Feature, Epic, Ziel) abgenommen oder verworfen? Eine Schleife in `parent` endet beim ersten Wiederkehren."""
    gesehen = {kennung}
    zeile = db.execute("SELECT parent FROM eintraege WHERE id = ?", (kennung,)).fetchone()
    while zeile is not None and zeile["parent"] and zeile["parent"] not in gesehen:
        gesehen.add(zeile["parent"])
        zeile = db.execute("SELECT status, parent FROM eintraege WHERE id = ?", (zeile["parent"],)).fetchone()
        if zeile is not None and zeile["status"] in VORFAHR_ENDE:
            return True
    return False


def _gruender(db, jetzt):
    """S-596 (G-37): je Story in onhold die Eskalation der Staffel, die an der letzten Stufe im Ausgang onhold endete. Nachbesserung S-596, Befund 2: Quelle
    ist die Marke, die `eskalation.staffel_ende` mit dem Ausgang schreibt (`eskalation.STAFFEL_ENDE_MARKE`), nicht die Zahl der Stufen in den Daten. Ändern
    sich die Stufen später oder sind sie ungültig, bleibt die Zeile."""
    import eskalation  # erst hier: eskalation liest dieses Modul ebenfalls erst beim Aufruf
    eintraege = []
    for z in db.execute("SELECT s.id, s.gegenstand, s.ende FROM eskalationen s JOIN eintraege e ON e.id = s.gegenstand "
                        "JOIN takt_versuche v ON v.schluessel = ? || s.id WHERE s.ausgang = 'onhold' "
                        "AND s.ende != '' AND s.nachricht != '' AND e.ebene = 'story' AND e.status = 'onhold' ORDER BY s.rowid",
                        (eskalation.STAFFEL_ENDE_MARKE,)).fetchall():
        if _vorfahr_am_ende(db, z["gegenstand"]):
            continue
        eintraege.append({"art": "eskalation", "kennung": z["id"], "bezug": z["gegenstand"], "an": "gruender", "seit": z["ende"], "frist_min": None,
                          "grund": GRUND_GRUENDER})
    return eintraege


QUELLEN = (_aussenschritte, _freigaben, _termine, _status_wartet, _gruender)


def liste(db, jetzt=None, an=None):
    """Alles, was auf einen Menschen wartet, die ältesten zuerst. `an`: nur was auf diesen wartet. Eine unlesbare Zeit hat kein Alter und steht vorn."""
    jetzt = jetzt or kern.jetzt()
    eintraege = []
    for quelle in QUELLEN:
        for e in quelle(db, jetzt):
            try:
                alter = max(0, int((jetzt - kern.zeit_lesen(e["seit"])).total_seconds() // 60))
            except kern.Verweigert:
                alter = None
            eintraege.append({**e, "alter_min": alter})
    if an is not None:
        eintraege = [e for e in eintraege if e["an"] == schluessel(an)]
    return sorted(eintraege, key=lambda e: (e["alter_min"] is not None, -(e["alter_min"] or 0)))


def stories_warten(db, jetzt=None):
    """Wartezustand je Story als Daten: die Einträge aus `liste`, auf die eine Story wartet (`aussen.wartend`: ein go-Schritt hält sie nicht), je mit
    `frist_ueberschritten`. Endet der Außenschritt, ist der Eintrag weg; wecken tut der Takt (`_aussen_frisch`)."""
    warten = {z["id"] for z in db.execute("SELECT a.id FROM aussenschritte a JOIN eintraege e ON e.id = a.bezug WHERE e.ebene = 'story' AND a.art != 'go'")}
    jetzt = jetzt or kern.jetzt()
    return [_signal(db, e, "story", jetzt) for e in liste(db, jetzt) if e["art"] == "aussenschritt" and e["kennung"] in warten]


def signale(db, jetzt=None):
    """Signal „wartet auf Außenschritt“ im Lagebild: was auf einen Außenschritt wartet (Feld `bezug`). Die Stories aus `stories_warten` und dazu Feature, Epic und
    Ziel, deren Schritt auf den Architekten wartet. Die Messungen der Plattform, die er misst, hängen dort oder nach S-527 an der Story."""
    jetzt = jetzt or kern.jetzt()
    stories = [{"bezug": z.pop("story"), **z} for z in stories_warten(db, jetzt)]
    dabei = {z["kennung"] for z in stories}
    return stories + [_signal(db, e, "bezug", jetzt) for e in liste(db, jetzt, an="architekt") if e["art"] == "aussenschritt" and e["kennung"] not in dabei]


def _signal(db, e, feld, jetzt):
    """`alter_min` ist die ganze Wartezeit; die Frist rechnet ohne die Ruhe (S-599: STOP, Sperre der Zielmittel), wie Is-alive."""
    return {feld: e["bezug"], **{k: e[k] for k in ("kennung", "an", "seit", "alter_min", "frist_min", "grund")},
            "frist_ueberschritten": e["alter_min"] is None or e["alter_min"] - fristuhr.ruhe_min(db, e["seit"], jetzt, e["kennung"]) >= e["frist_min"]}
