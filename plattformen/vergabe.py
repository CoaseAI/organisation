"""S-458 (Z-38 A-k9): wer noch eine Story ziehen darf und wie viele je Zeit. Nur lesend, bis auf `buchen` und `zweite_claims_beenden`.

- Ein Claim je T-UT (G-7): Offen ist ein Claim an einer Story in `gezogen` oder `in_arbeit` ohne fertigen Bericht, dessen Ablauf in der Zukunft liegt.
  S-505 (G-3): Ein Claim, den eine späte Kante anhält, bindet nicht an die Stories, auf die er wartet (`fuer`), sonst bliebe die Vorgängerin liegen; jede andere
  Story bekommt sein Halter weiter nicht.
  `backlog.ziehen` verweigert eine zweite Story mit `ut_hat_claim`, der Takt vergibt an den Halter keine und lässt ein `retry` offen, das er dafür ziehen müsste
  (`gebunden`), und nach einem Außenschritt lebt ein abgelaufener
  Claim nicht wieder auf, wenn der Halter inzwischen einen anderen hat (`aussen._claim_nach_warten`).
- Gestaffelter Start (k9-Staffel, SV-19): höchstens N Ziehungen je gleitendem Fenster F, über alle Planungen und Teams. N und F stehen in
  laufzeit/konfiguration.json (`staffel_stories`, `staffel_fenster_min`). Es gibt keinen Standardwert und keinen Schreibweg: Nur der Gründer setzt sie
  (k2-Zeile 5.4, Tor S-13). Fehlen beide, wirkt die Staffel nicht. Steht nur einer da oder ist einer keine positive Zahl, verweigert
  `konfiguration_ungueltig`, statt still ohne Grenze zu ziehen. Gezählt wird jede Ziehung (`ziehungen`), auch die nach einer Rückgabe.
  `planung.ziehbar` nennt das volle Fenster als Grund, darum wartet die Story auch für Is-alive mit Begründung. Ungültige Werte halten nur das Ziehen und die
  Vergabe an (Grund `konfiguration_ungueltig`), nicht den Durchgang des Takts; gemeldet wird einmal an den Gründer (`takt._staffel_melden`).
  S-599 (D-18): Unter STOP ruht das Fenster (`fristuhr.fenster_beginn`). Eine Sperre der Zielmittel gilt je Ziel, das Fenster für alle: Sie hält es nicht an.
  Das Fenster ist kein Halt: Rundengrenze, Deckel, MAX_VERSUCHE und „alle geben
  zurück“ prüft der Takt auch bei vollem Fenster, und der Zähler einer wartenden Story bleibt (`takt._alte_versuche_entfernen`).
- S-604 (Z-40 k15; Z36-k9, k9-nurBauend): Zur Umsetzung zieht und wird geweckt nur ein T-UT mit der Rolle `bauend` (`baut`), nie ein mitwirkender:
  `backlog.ziehen` verweigert `nur_bauend`, `takt._freier_ut` und der Weckruf an den Halter übergehen ihn, Halt C (`backlog.faehige_ut`) zählt ihn nicht.
  Auch Is-alive weckt einen mitwirkenden Halter nicht (`takt._naechster_akteur` nennt für T-UT dann niemanden; der Neustart nach `haengt` übergeht ihn in
  `is_alive_wecken._neu_starten`).

Checked by: `offener_claim`, `rest`; tests/test_staffel.py. `baut`: tests/test_c_k15_mitwirkend.py.
"""
from datetime import datetime, timedelta, timezone

import fristuhr
import kern

N_SCHLUESSEL = "staffel_stories"
F_SCHLUESSEL = "staffel_fenster_min"
FENSTER_VOLL = "staffel_fenster_voll"
UNGUELTIG = "konfiguration_ungueltig"
STAFFEL = (FENSTER_VOLL, UNGUELTIG)  # Gründe aus `sperrgrund`: Sie halten das Ziehen auf, nicht die Entscheidung über einen Halt
_OFFEN = "ebene = 'story' AND status IN ('gezogen', 'in_arbeit') AND bericht_fertig = 0 AND claim_agent IS NOT NULL AND claim_ablauf > ?"


# --- Ein Claim je T-UT -----------------------------------------------------------

def _wartet_darauf(db, claim, fuer):
    """S-505: Hält eine offene Kante diesen Claim an, und führt der Weg seiner Kanten zu `fuer`?"""
    import planung  # spät: planung importiert dieses Modul
    return bool(fuer) and planung.kante_haelt(db, claim) is not None and planung.wartet_mittelbar(db, claim["id"], fuer)


def offener_claim(db, agent, ausser="", fuer=""):
    """Kennung der Story, an der `agent` einen offenen Claim hat, sonst ''. `ausser`: Diese Story zählt nicht. `fuer`: Die Story, die er ziehen soll; ein
    angehaltener Claim, der auf sie wartet, zählt nicht (S-505)."""
    zeilen = db.execute(f"SELECT * FROM eintraege WHERE {_OFFEN} AND claim_agent = ? AND id != ? ORDER BY id", (kern.jetzt_iso(), agent, ausser)).fetchall()
    return next((z["id"] for z in zeilen if not _wartet_darauf(db, z, fuer)), "")


def halter(db, fuer=""):
    """Alle Agenten mit einem offenen Claim, `fuer` wie in `offener_claim`."""
    zeilen = db.execute(f"SELECT * FROM eintraege WHERE {_OFFEN}", (kern.jetzt_iso(),)).fetchall()
    return {z["claim_agent"] for z in zeilen if not _wartet_darauf(db, z, fuer)}


def baut(agent, m):
    """S-604 (Z-40 k15; Z36-k9, k9-nurBauend): Darf `agent` zur Umsetzung ziehen und geweckt werden? Nur mit der Rolle `bauend` am Agenten (`tut_rolle`, ohne
    Feld ebenso, `hr.TUT_ROLLE_STANDARD`). Ein mitwirkender T-UT (S-579) bekommt weder Claim noch Weckruf zur Umsetzung, ein ungültiger Wert auch nicht (im
    Zweifel nicht; `hr.tut_rolle` nennt ihn mit `tut_rolle_unbekannt`), ein unbekannter Agent ebenso. Liest nur das Datenfeld; Rechte, Profil und Skills
    bleiben, wie sie sind."""
    import hr  # spät, wie `planung` oben
    daten = m["agents"].get(agent) if isinstance(agent, str) else None
    if not isinstance(daten, dict):
        return False
    return daten.get("tut_rolle", hr.TUT_ROLLE_STANDARD) == hr.TUT_ROLLE_STANDARD


# --- Gestaffelter Start ------------------------------------------------------------

def _zeit(zeitpunkt):
    return zeitpunkt.isoformat(timespec="microseconds")


def staffel():
    """(N, F in Minuten) oder None, solange der Gründer beide nicht gesetzt hat."""
    werte = kern.konfiguration()
    fehlt = [s for s in (N_SCHLUESSEL, F_SCHLUESSEL) if werte.get(s) is None]
    if len(fehlt) == 2:
        return None
    if fehlt:
        raise kern.Verweigert(UNGUELTIG, schluessel=fehlt[0], wert="")
    try:
        n, f_min = kern.konfig_grenze(N_SCHLUESSEL, None, ganz=True), kern.konfig_grenze(F_SCHLUESSEL, None)
        kern.jetzt() - timedelta(minutes=f_min)
    except (OverflowError, ValueError):  # unendlich, keine Zahl oder ein Fenster, das über den Kalender hinausgeht
        raise kern.Verweigert(UNGUELTIG, schluessel=f"{N_SCHLUESSEL}, {F_SCHLUESSEL}", wert="")
    return n, f_min


def _ziehbarer_stand(story):
    """Bereit, zurück oder mit abgelaufenem Claim: Hier kann ein Lauf noch ziehen (wie in `backlog.ziehen`)."""
    if story["ebene"] != "story":
        return False
    return story["status"] in ("bereit", "zurueck") or (story["status"] in ("gezogen", "in_arbeit") and not story["bericht_fertig"]
                                                         and kern.zeit_lesen(story["claim_ablauf"]) <= kern.jetzt())


def _unterwegs(db, agent="", ausser=""):
    """Zahl der Läufe (mit `agent` nur seine, ohne die an `ausser`), die noch ziehen können: gesperrte Stories in einem
    ziehbaren Stand. Eine Sperre `retry:V-n` gilt der Story ihres Laufs; ohne auffindbare
    Story zählt sie mit."""
    stories, unbekannt = set(), 0
    for sperre in db.execute("SELECT gegenstand FROM sperren WHERE ablauf > ? AND (? = '' OR agent = ?)", (kern.jetzt_iso(), agent, agent)).fetchall():
        gegenstand = sperre["gegenstand"]
        if not gegenstand.startswith("retry:"):
            stories.add(gegenstand)
            continue
        betroffen = {z["story"] for z in db.execute("SELECT l.story FROM verben v JOIN laeufe l ON l.run = v.gegenstand OR l.story = v.gegenstand WHERE v.id = ?",
                                                    (gegenstand[len("retry:"):],))} - {"", None}
        stories |= betroffen
        unbekannt += not betroffen
    zeilen = (db.execute("SELECT * FROM eintraege WHERE id = ?", (s,)).fetchone() for s in stories - {ausser})
    return unbekannt + sum(1 for z in zeilen if z is not None and _ziehbarer_stand(z))


def rest(db, unterwegs=False):
    """Wie viele Ziehungen das Fenster noch zulässt; None: Die Staffel wirkt nicht. Ungültige Werte lassen keine zu. Mit `unterwegs` zählt jeder laufende Lauf
    schon mit, der noch ziehen kann."""
    try:
        werte = staffel()
    except kern.Verweigert:
        return 0
    if werte is None:
        return None
    n, f_min = werte
    try:
        ab = fristuhr.fenster_beginn(db, kern.jetzt(), f_min)
    except OverflowError:  # das Fenster reicht mit der Ruhe über den Kalender hinaus
        ab = datetime.min.replace(tzinfo=timezone.utc)
    belegt = db.execute("SELECT COUNT(*) FROM ziehungen WHERE ts > ?", (_zeit(ab),)).fetchone()[0]
    if unterwegs:
        belegt += _unterwegs(db)
    return max(0, n - belegt)


def sperrgrund(db):
    """None, FENSTER_VOLL oder UNGUELTIG. Verweigert nie selbst: Ein falscher Wert hält die Vergabe an, nicht den Durchgang."""
    try:
        staffel()
    except kern.Verweigert:
        return UNGUELTIG
    return FENSTER_VOLL if rest(db) == 0 else None


def neue_vergabe(db, eintrag, m):
    """Kann diese Arbeit des Takts zu einer Ziehung führen? Der Weckruf `weiter` an den Halter des Claims nicht; ein `retry` eines T-UT schon, wenn seine Story
    in einem ziehbaren Stand ist."""
    if eintrag["art"] == "retry":
        story = db.execute("SELECT * FROM eintraege WHERE id = ?", (eintrag.get("story") or "",)).fetchone()
        return story is not None and _ziehbarer_stand(story) and kern.ist_ut(eintrag["agent"], story["team"], m)
    return eintrag["art"] == "umsetzung" and not eintrag.get("steht") and not str(eintrag.get("zustand", "")).startswith("weiter|")


def gebunden(db, agent, story):
    """Hat der T-UT schon eine andere Story: einen offenen Claim, oder einen Lauf, der noch zieht?"""
    return bool(offener_claim(db, agent, ausser=story, fuer=story) or _unterwegs(db, agent, ausser=story))


def zweite_claims_beenden():
    """S-458 (G-7): je Durchgang des Takts. Ein angehaltener Claim bindet nicht an die Vorgängerin (S-505); wird die Kante danach gelöst, hielte der T-UT zwei.
    Dann endet der ältere, der nicht über seine Kanten auf jeden jüngeren wartet: sein Ablauf wird jetzt, der Status bleibt (wie nach STOP,
    `launcher._claims_enden`), keine Rückgabe zählt. Er bleibt, solange ein Lauf des Halters an ihm arbeiten kann (jeder außer dem an einer anderen Story, deren Claim
    er hält: Eingang, Auftrag, Sitzung und retry zählen) oder ein Messlauf der Story offen ist. Nur Claims, deren Ziehung gebucht ist. Welcher weicht, ist eine Annahme (OFFEN S-505). Checked by: tests/test_b_k2_kanten_korrektur.py."""
    with kern.lesen() as db:
        if not _zweite_claims(db):
            return
    with kern.transaktion() as db:
        for story, agent, neuer in _zweite_claims(db):
            db.execute("UPDATE eintraege SET claim_ablauf = ? WHERE id = ?", (kern.jetzt_iso(), story))
            kern.nachweis("vergabe.claim_beendet", {"id": story, "agent": agent, "neuer": neuer}, akteur="takt", db=db)


def _zweite_claims(db):
    """(Story, Agent, jüngster Claim) je Claim, der hinter einem jüngeren Claim desselben Agenten zurücktritt."""
    jetzt, je_agent, zurueck = kern.jetzt_iso(), {}, []
    for zeile in db.execute(f"SELECT * FROM eintraege WHERE {_OFFEN} ORDER BY id", (jetzt,)).fetchall():
        nr = db.execute("SELECT MAX(nr) FROM ziehungen WHERE story = ? AND agent = ?", (zeile["id"], zeile["claim_agent"])).fetchone()[0]
        if nr is not None:
            je_agent.setdefault(zeile["claim_agent"], []).append((nr, zeile))
    for agent, claims in je_agent.items():
        claims.sort(key=lambda c: c[0])
        laeufe = {z["gegenstand"] for z in db.execute("SELECT gegenstand FROM sperren WHERE agent = ? AND ablauf > ?", (agent, jetzt)).fetchall()}
        for stelle, (_, zeile) in enumerate(claims[:-1]):
            arbeitet = laeufe - {z["id"] for _, z in claims if z["id"] != zeile["id"]}
            misst = db.execute("SELECT 1 FROM messlaeufe WHERE story = ? AND zustand IN ('angefordert', 'laeuft')", (zeile["id"],)).fetchone()
            if not arbeitet and misst is None and not all(_wartet_darauf(db, zeile, j["id"]) for _, j in claims[stelle + 1:]):
                zurueck.append((zeile["id"], agent, claims[-1][1]["id"]))
    return zurueck


def buchen(db, story, agent):
    """Eine Ziehung, in der Transaktion von `backlog.ziehen`."""
    db.execute("INSERT INTO ziehungen (story, agent, ts) VALUES (?, ?, ?)", (story, agent, _zeit(kern.jetzt())))
