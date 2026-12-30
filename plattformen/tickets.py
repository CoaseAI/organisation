"""S-569 (Z-40 k2, Träger G-54): Tickets P3 mit Bearbeiter, Frist und Klasse.

Ein Ticket schließt eine Lücke des Abgleichs (`ausfuehrbarkeit.abgleich`, S-464). Die Plattform legt es an (`anlegen_intern`), alle Felder kommen aus der Lücke;
ein Anlegerecht gibt es für niemanden sonst. Die Klasse setzt nur die Plattform (`klasse`): Was sich nicht bestimmen lässt, ist groesser. Geschlossen ist
ein Ticket erst, wenn der neue Abgleich die Lücke nicht mehr findet und der T-PO des anfragenden Teams es schließt, nie der Bearbeiter.

Ausgeschaltet, bis der Gründer es setzt (`tickets.json`): Fristen, Bearbeiter und das Schließen nach Frist. Ohne Frist oder Bearbeiter entsteht kein Ticket
(`ticket_ohne_frist`, `ticket_ohne_bearbeiter`). S-569, Rechte-Teil (Entscheidung des Gründers 03.12.): Beginnen, Lösen, Ablehnen, Wiederöffnen, Schließen und
Entfallen haben je ein Werkzeug an der Plattform bus (`WERKZEUGE`, kein Profil und kein Bash-Muster). Jedes hängt an seinem Recht (`RECHTE`, Tabelle
`ticket_rechte`), ausgeliefert aus: Ohne Zeile, mit unbekanntem oder unlesbarem Stand verweigert es `ticket_recht_aus`, vor jeder anderen Prüfung des Verbs.
Ein- und ausschalten nur der Gründer im eigenen Terminal (`./firma ticket einschalten|ausschalten --recht <name> --grund …`); dafür gibt es kein Werkzeug,
keine Zeile der Positivliste und keine der Vollmacht. Prüfen und Neuzuweisen führt nur die Plattform aus, ohne Recht. Die Schritte eines Tickets stehen in
`ticket_verlauf`; die Runde zählt daraus und hat keine eigene Spalte.
Ausgang eines geschlossenen Tickets (I-14): `erledigt` (schliessen), `entfallen` (die Story ist am Ende, oder die Lücke ist ohne gemeldete Lösung weg) oder
`abgelehnt` (der Bearbeiter lehnt ab, nach Runde 4 der E-PO). Der Takt führt offene Tickets nach (`fristen_takt`): neuer Bearbeiter oder T-PO, überschrittene
Frist (einmal gemeldet, das Ticket hält die Uhr weiter an, D-1), Story am Ende. Nach Runde 4 öffnet nichts mehr, der E-PO bekommt eine Eskalation (P3.12).
S-574 (D-2): Jede Runde hat ihre Frist, sie beginnt mit dem Auftrag der Runde. Je Ticket gibt es höchstens eine offene Eskalation; sie endet mit ihm.
S-573 (D-1): Solange ein Ticket offen ist, ruht die Fristuhr an Story, Team in der Planung und Planung (`pausen_nachziehen`).
S-576 (Z-40 k13): Anlegen aus der Erkennung (`anlegen_erkannt`, aufgerufen nur aus `plattformprobe.takt`): ein Ticket je nicht zerlegbarem Prüfbefehl
(Schalter `erkennung`) und je fehlendem Recht ohne andere Rolle (Schalter `rechte`), beide ausgeliefert aus (`tickets_erkennung.json`, nur der Gründer setzt
sie). Höchstens OFFEN_JE_ANFRAGENDER offene Tickets aus der Erkennung je anfragender Rolle (`zu_viele_offen`). Ein solches Ticket beginnt nur mit Kosten bis zur Schwelle B
(`beginnen`, wie `ausfuehrbarkeit.vorbereitung_pruefen`). Eine andere Rolle ist kein Ticket (P3.4); wo ein Vorbereitungsschritt angelegt ist, entsteht keines.
Nicht hier: die Stufe Stab nach dem E-PO (P3.12). Die Barriere aus S-564 (`p2.fristen`) rechnet über `barriere_min`; die Aufrufstelle liegt dort.
Ausgeschaltet, weil die Plattform die geänderten Pfade eines Tickets nicht kennt: das Lösen von standard und normal (`change_offen`, S-575). groesser ist
lösbar, sobald der neue Abgleich die Lücke nicht mehr findet (P3.11). Ein begonnenes Ticket der Klassen standard und normal, dessen Lücke weg ist, endet bis
dahin nicht (OFFEN.md).
S-1494: Die Ticketart Anfrage (`anfrage_anlegen`, `anfrage_weiter`) steht unten im eigenen Abschnitt; Anfrageschalter ausgeliefert aus.
Checked by: tests/test_c_k2_tickets.py, tests/test_anfrage_tickets.py.
"""
import fnmatch
import hashlib
import json
import posixpath
import re
import shlex
import sqlite3
from datetime import timedelta
from pathlib import Path

import detail
import eskalation
import fristuhr
import handlung_weg
import kern

DATEI = Path(__file__).resolve().parent / "tickets.json"
KATALOG = Path(__file__).resolve().parent / "betriebsteam_katalog.json"
KATALOG_FELDER = ("id", "leistung", "art", "faehigkeit", "genehmiger")
ABSCHNITTE = {"version", "hinweis", "fristen", "bearbeiter", "betriebsteam", "eigene_schliesst", "schliessen_nach_frist", "code", "uebergaenge", "anfrage"}
ANFRAGE_STATUS_ENDE = ("geschlossen", "archiviert")  # S-1494: so endet jede Kette der Anfragetickets
# Bezug: die Kennung der Anfrage im Kanal, nie Text von außen und keine Adresse (kein @, kein Leerraum).
ANFRAGE_BEZUG = re.compile(r"[A-Za-z0-9._#-]{1,80}")
# S-1652: Produkt eines Anfragetickets, geschlossene Liste. `unklar` ist Vorgabe und Ergebnis jeder unbekannten Angabe.
ANFRAGE_PRODUKTE = ("organisation", "a2a", "website", "mdoffice", "unklar")
ANFRAGE_PRODUKT_UNKLAR = "unklar"
VERSION = 1
KLASSEN = ("standard", "normal", "groesser")  # aufsteigend; eine Klasse steigt, sie sinkt nie
OFFEN = ("offen", "in_arbeit", "geloest")
# Lücken, deren Ausweg kein Ticket ist (P3.1): Identität und Schlüssel erteilt der Gründer, den fehlenden Fachreviewer beantragt der T-AM. Eine Sperre
# (terminal_mensch) ändert nach S-464 kein Schritt: Der neue Abgleich fände die Lücke immer, das Ticket ließe sich nie schließen. Eine fehlende Probe (S-577)
# holt die Plattform selbst nach.
KEIN_TICKET = ("identitaet", "schluessel", "fachreview", "sperre", "probe")
AUSGANG = {"schliessen": "erledigt", "entfallen": "entfallen", "ablehnen": "abgelehnt"}
RUNDE = ("zustand_pruefen", "wieder_oeffnen")  # diese Schritte beginnen eine neue Runde
VERMERKE = ("faellig", "eskaliert", "gescheitert", "kopie", "gehalten", "erkannt")  # Zeilen im Verlauf, die keinen Status ändern
# S-576: Schalter der Tickets aus der Erkennung, ausgeliefert aus. Der Vermerk `erkannt` (Text: der Schalter) markiert ein solches Ticket.
ERKENNUNG_DATEI = Path(__file__).resolve().parent / "tickets_erkennung.json"
ERKENNUNG_SCHALTER = ("erkennung", "rechte")
ERKANNT = "erkannt"
OFFEN_JE_ANFRAGENDER = 5  # P3.2 (e-tobe-ablauf.md:272): je anfragender Rolle, nur für Tickets aus der Erkennung
IMPULS_RUNDE, RUNDEN_MAX = 3, 4  # P3.10: Runde 3 mit Impuls von E-PO und E-AM, Runde 4 mit anderer Systematik, danach P3.12
NORMAL_ARTEN = ("recht", "werkzeug", "ablage_go", "konfiguration")  # jede andere Art ist groesser
SICHERHEITSREGEL = "security-org"
GROESSER_PFADE = ("model/platforms.yaml", "model/abschnitte/*", "model/pruefumgebung*", "model/blueprints/*", "model/agents/*", "model/teams/*", "model/units/*",
                  "plattformen/profile.py", "plattformen/tickets.json", "plattformen/betriebsteam_katalog.json", "plattformen/plattformprobe.json", "plattformen/tickets_erkennung.json", "mandates/*")


def laden():
    """Die Daten des Ticketsystems. Fehlt die Datei oder hat sie eine andere Form: `tickets_ungueltig`."""
    try:
        daten = json.loads(DATEI.read_text(encoding="utf-8"))
        fristen, team = daten["fristen"], daten["betriebsteam"]
        gueltig = set(daten) == ABSCHNITTE and daten["version"] == VERSION and set(fristen) == set(KLASSEN) and isinstance(daten["bearbeiter"], str)
        gueltig = gueltig and isinstance(daten["eigene_schliesst"], str)
        gueltig = gueltig and all(f is None or (type(f) is int and f > 0) for f in fristen.values())
        gueltig = gueltig and set(team) == {"team", "mandat"} and all(isinstance(w, str) and w for w in (*team.values(), daten["code"]))
        gueltig = gueltig and daten["schliessen_nach_frist"] is None  # nicht gebaut: Ein Wert darf nicht so aussehen, als wirke er
        gueltig = gueltig and all(set(u) == {"von", "nach", "durch"} for u in daten["uebergaenge"])
        anfrage = daten["anfrage"]
        gueltig = gueltig and set(anfrage) == {"kanaele", "kette"} and all(
            isinstance(l, list) and l and all(isinstance(w, str) and w for w in l) and len(l) == len(set(l)) for l in anfrage.values())
        gueltig = gueltig and tuple(anfrage["kette"][-len(ANFRAGE_STATUS_ENDE):]) == ANFRAGE_STATUS_ENDE
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        gueltig = False
    if not gueltig:
        raise kern.Verweigert("tickets_ungueltig")
    return daten


def frist_min(klasse_):
    """Die Frist der Klasse in Minuten oder None, solange sie nicht gesetzt ist."""
    return laden()["fristen"].get(klasse_)


def bearbeiter(m):
    """Der Agent, der Tickets bearbeitet, oder leer: nicht gesetzt, unbekannt, archiviert, oder im Betriebsteam ohne dessen Mandat."""
    daten = laden()
    kennung = daten["bearbeiter"]
    agent = m["agents"].get(kennung)
    if agent is None or agent.get("status") == "archiviert":
        return ""
    team = daten["betriebsteam"]
    if team["team"] in (kern.team_von(kennung, m), agent.get("team")) and (m["teams"].get(team["team"]) or {}).get("mandate") != team["mandat"]:
        return ""
    return kennung


def betriebsteam_bedient(m):
    """S-577 (Z36-was-2): Bearbeitet ein Mitglied des Betriebsteams mit dessen Mandat die Tickets? Bis dahin bleiben die Schritte von P3 beim Architekten."""
    kennung = bearbeiter(m)
    return bool(kennung) and laden()["betriebsteam"]["team"] in (kern.team_von(kennung, m), m["agents"][kennung].get("team"))


def hindernis(db, story_id):
    """S-577 (k13-Hindernis, Ticketweg): das älteste offene Ticket der Story als Hindernis {art, bezug}, sonst {}. Nur lesend; den Zustand blockiert setzt S-467."""
    zeile = db.execute("SELECT id FROM tickets WHERE story = ? AND status != 'geschlossen' ORDER BY rowid LIMIT 1", (story_id,)).fetchone()
    return {"art": "ticket", "bezug": zeile["id"]} if zeile else {}


# --- Abgleich (S-464) ------------------------------------------------------------

def _abgleich(db, planung_id, story, m):
    """Die Lücken der Story aus `ausfuehrbarkeit.abgleich`. None, solange es das Modul nicht gibt; ein eigener Abgleich entsteht hier nie."""
    try:
        import ausfuehrbarkeit
    except ModuleNotFoundError as fehler:
        if fehler.name != "ausfuehrbarkeit":
            raise
        return None
    return ausfuehrbarkeit.abgleich(db, planung_id, story, m)


def ticketpflichtig(luecke):
    """Ist der Ausweg dieser Lücke nach der festen Tabelle (P3.1) ein Ticket? Nicht bei einer anderen Rolle, Identität, Schlüssel oder fehlendem Prüfer."""
    return luecke["art"] not in KEIN_TICKET and not luecke["bezug"].startswith("rolle:")


def fuer_luecke(db, planung_id, story_id, luecke):
    """Die Kennung des offenen Tickets zu dieser Lücke oder leer."""
    zeile = db.execute("SELECT id FROM tickets WHERE planung = ? AND story = ? AND luecke = ? AND status != 'geschlossen'",
                       (planung_id, story_id, luecke["faehigkeit"])).fetchone()
    return zeile["id"] if zeile else ""


def pruefen(db, planung_id, m, team=None):
    """Vor `team_fertig` (T-62): verweigert `voraussetzung_offen` je Lücke, deren Ausweg ein Ticket ist und die weder eines noch einen Ausweg nach S-464 hat.
    Nicht für den Bestand (`planungen.tickets` alt). Planantrag und Planfreigabe prüft weiter `ausfuehrbarkeit`."""
    import planung
    zeile = planung._planung(db, planung_id)
    if zeile["tickets"] == "alt" or ("ausfuehrbarkeit" in zeile.keys() and zeile["ausfuehrbarkeit"] == "alt"):
        return
    features = [f["id"] for f in planung._features(db, planung_id) if f["status"] not in planung.ENDE]
    offen = []
    for story in planung._stories(db, features, team):
        if story["status"] not in planung.ENDE:
            luecken = _abgleich(db, planung_id, story, m)
            if luecken is None and "ausfuehrbarkeit" in zeile.keys():  # S-464 ist im Stand der Datenbank, sein Modul fehlt: nicht prüfbar heißt gesperrt
                raise kern.Verweigert("abgleich_fehlt", story=story["id"])
            fehlt = [l for l in luecken or []
                     if ticketpflichtig(l) and not l["bezug"] and not fuer_luecke(db, planung_id, story["id"], l)]
            gefunden = _argv(db, story, m) if fehlt else {}
            offen += [_lage(db, planung_id, story, l, gefunden, m) for l in fehlt]  # S-570: der T-PO sieht argv und Kandidaten
    if offen:
        raise kern.Verweigert("voraussetzung_offen", zeitpunkt="team_fertig", luecken=offen)


# --- S-570 (G-53 Teil C-E1): argv und Kandidatenliste nennen Tickets ------------------

def _argv(db, story, m):
    """{Fähigkeit: [argv, …]} der Prüfbefehle der Story nach der Erkennung von S-464; ohne das Modul leer."""
    try:
        import ausfuehrbarkeit
    except ModuleNotFoundError as fehler:
        if fehler.name != "ausfuehrbarkeit":
            raise
        return {}
    return ausfuehrbarkeit.erkannt(db, story, m)[0]


def _deckt(agent, story, luecke, argv, m):
    """Deckt der Agent die Lücke nach Profil und Guard? Nur ein fehlendes Recht lässt sich durch eine andere Rolle decken, sonst nein."""
    import ausfuehrbarkeit
    import storyfelder
    name = luecke["faehigkeit"]
    if luecke["art"] != "recht":
        return False
    if name.startswith("pfad:"):
        produkte = (m["teams"].get(story["team"] or "") or {}).get("produkte") or []
        return storyfelder.darf_schreiben(agent, story["id"], name.removeprefix("pfad:"), produkte, m)
    if name not in ausfuehrbarkeit.BEFEHL_FAEHIGKEITEN:
        return False
    texte = [shlex.join(a) for a in argv] or [ausfuehrbarkeit.BEFEHL_FAEHIGKEITEN[name]]
    return all(ausfuehrbarkeit.darf_ausfuehren(agent, t, m) for t in texte)


def _kandidaten(db, story, luecke, argv, m):
    """Die T-UT des Teams, die die Lücke decken: wer weniger Stories hält, zuerst, dann nach Kennung. Besetzt wird hier niemand (S-459)."""
    import storyfelder
    last = {z["claim_agent"]: z["n"] for z in db.execute(
        "SELECT claim_agent, COUNT(*) AS n FROM eintraege WHERE ebene = 'story' AND status IN ('gezogen', 'in_arbeit') GROUP BY claim_agent")}
    return sorted((a for a in storyfelder.umsetzer(story, m) if _deckt(a, story, luecke, argv, m)), key=lambda a: (last.get(a, 0), a))


def _lage(db, planung_id, story, luecke, gefunden, m):
    """Die Lücke mit den auslösenden argv, den Kandidaten und den offenen Tickets. Jede argv-Zeile nennt die Tickets ihrer Lücke."""
    name = luecke["faehigkeit"]
    offen = [{"id": t["id"], "klasse": t["klasse"], "bearbeiter": t["bearbeiter"], "faellig": t["faellig"], "status": t["status"]} for t in db.execute(
        "SELECT * FROM tickets WHERE planung = ? AND story = ? AND luecke = ? AND status != 'geschlossen' ORDER BY rowid", (planung_id, story["id"], name))]
    argv = gefunden.get(name, [])
    return {**luecke, "argv": [{"befehl": list(a), "tickets": [t["id"] for t in offen]} for a in argv],
            "kandidaten": _kandidaten(db, story, luecke, argv, m), "tickets": offen}


def kandidatenliste(db, planung_id, story, m):
    """Je Lücke der Story: argv, Kandidaten für eine andere Rolle und offene Tickets. Nur lesend; ohne Abgleich (S-464) leer."""
    luecken = _abgleich(db, planung_id, story, m) or []
    gefunden = _argv(db, story, m) if luecken else {}
    return [_lage(db, planung_id, story, l, gefunden, m) for l in luecken]


def lagen(db, planung_id, luecken, m):
    """Die Lücken aus `ausfuehrbarkeit.pruefen` mit argv, Kandidaten und Tickets: So trägt auch die Weigerung von S-464 an `team_fertig` diese Angaben."""
    ergebnis = []
    for luecke in luecken:
        story = db.execute("SELECT * FROM eintraege WHERE id = ?", (luecke["story"],)).fetchone()
        ergebnis.append(luecke if story is None else _lage(db, planung_id, story, luecke, _argv(db, story, m), m))
    return ergebnis


# --- Klasse ----------------------------------------------------------------------

def _pfad_groesser(pfad, m):
    """Trifft der Pfad eine Stelle der Klasse groesser oder die Regel security-org? Was sich nicht sicher vergleichen lässt, trifft."""
    import fachreview
    regel = fachreview.regeln(m).get(SICHERHEITSREGEL)
    if regel is None or not isinstance(pfad, str) or not pfad or pfad.startswith(("/", "~")) or re.search(r"[*?\[\\]|(^|/)\.\.(/|$)", pfad):
        return True
    name = posixpath.normpath(pfad)
    ohne = name.removeprefix(regel["produkt"] + "/")
    muster = (*GROESSER_PFADE, *regel["pfade"])
    if name in (".", regel["produkt"]) or any(g.casefold().startswith(ohne.casefold() + "/") for g in muster):  # ein Ordner über einer solchen Stelle
        return True
    return any(fnmatch.fnmatchcase(p.casefold(), g.casefold()) for p in (name, ohne) for g in muster)


def _genehmiger_gueltig(kennung, m):
    """Ein Mensch oder ein aktiver Agent, nie der Bearbeiter und nie ein Mitglied des Betriebsteams oder des Teams des Bearbeiters: Niemand genehmigt sich selbst."""
    if kennung in kern.MENSCHEN:
        return True
    agent, daten = m["agents"].get(kennung), laden()
    if agent is None or agent.get("status") == "archiviert" or kennung == daten["bearbeiter"]:
        return False
    eigene = {daten["betriebsteam"]["team"], kern.team_von(daten["bearbeiter"], m)} - {None}
    return not eigene & {kern.team_von(kennung, m), agent.get("team")}


def katalog(m):
    """S-571 (H-12): die Einträge des Katalogs, jeder mit Genehmiger. Fehlt die Datei, hat sie eine andere Form oder ein Eintrag keinen gültigen Genehmiger,
    wird der Katalog als Ganzes verweigert (`katalog_ungueltig`)."""
    try:
        daten = json.loads(KATALOG.read_text(encoding="utf-8"))
        eintraege = daten["eintraege"]
        fehler = [] if set(daten) == {"version", "hinweis", "eintraege"} and daten["version"] == VERSION and isinstance(eintraege, list) else ["form"]
        for nummer, e in enumerate(eintraege, 1):
            if not (isinstance(e, dict) and set(e) == set(KATALOG_FELDER) and all(isinstance(w, str) and w.strip() for w in e.values())):
                fehler.append(f"eintrag {nummer}: felder")
            elif e["art"] not in NORMAL_ARTEN:
                fehler.append(f"eintrag {nummer}: art")
            elif not _genehmiger_gueltig(e["genehmiger"], m):
                fehler.append(f"eintrag {nummer}: genehmiger")
        if not fehler:
            for feld in (("id",), ("art", "faehigkeit")):
                werte = [tuple(e[f] for f in feld) for e in eintraege]
                fehler += [f"doppelt: {'/'.join(w)}" for w in sorted({w for w in werte if werte.count(w) > 1})]
    except (OSError, ValueError, KeyError, TypeError):
        fehler = ["unlesbar"]
    if fehler:
        raise kern.Verweigert("katalog_ungueltig", fehler=fehler)
    return eintraege


def _katalogeintrag(luecke, m):
    """Der Katalogeintrag zu genau dieser Lücke oder None. Ein ungültiger Katalog genehmigt nichts."""
    try:
        eintraege = katalog(m)
    except kern.Verweigert:
        return None
    return next((e for e in eintraege if (e["art"], e["faehigkeit"]) == (luecke["art"], luecke["faehigkeit"])), None)


def klasse(luecke, pfade, teams, m):
    """Die Klasse nach fester Regel. groesser: jede Art außerhalb von NORMAL_ARTEN, unbekannte oder sicherheitsrelevante Pfade, nicht genau ein Team.
    standard nur mit Katalogeintrag, und der schlägt groesser nie. Sonst normal."""
    if luecke["art"] not in NORMAL_ARTEN or pfade is None or len(set(teams)) != 1 or any(_pfad_groesser(p, m) for p in pfade):
        return "groesser"
    return "standard" if _katalogeintrag(luecke, m) else "normal"


def _luecken_pfade(luecke):
    name = luecke["faehigkeit"]
    return [name.removeprefix("pfad:")] if name.startswith("pfad:") else []


# --- Ticket ------------------------------------------------------------------------

def _ticket(db, kennung):
    zeile = db.execute("SELECT * FROM tickets WHERE id = ?", (str(kennung),)).fetchone()
    if zeile is None:
        raise kern.Verweigert("ticket_unbekannt", ticket=str(kennung))
    return zeile


def lesen(db, kennung):
    """Das Ticket mit Runde (1 plus jedes Wiederöffnen), Durchgang (zählt auch jeden Wechsel des Bearbeiters), Verlauf und den Vermerken, die nichts ändern."""
    zeile = dict(_ticket(db, kennung))
    alle = kern.zeilen(db.execute("SELECT nach, durch, von, text, ts FROM ticket_verlauf WHERE ticket = ? ORDER BY rowid", (kennung,)))
    verlauf = [v for v in alle if v["durch"] not in VERMERKE]
    return {**zeile, "runde": 1 + sum(v["durch"] in RUNDE for v in verlauf), "durchgang": 1 + sum(v["durch"] in (*RUNDE, "neu_zuweisen") for v in verlauf),
            "verlauf": verlauf, "vermerke": [v for v in alle if v["durch"] in VERMERKE]}


def _aktiv(kennung, m):
    agent = m["agents"].get(kennung)
    return agent is not None and agent.get("status") != "archiviert"


def anlegen_intern(db, planung_id, story, luecke, m):
    """Legt das Ticket zu einer Lücke an und weist es zu; idempotent je Lücke, solange eines offen ist. Alle Felder kommen aus der Lücke und den Daten.
    Verweigert `ticket_unnoetig`, `ticket_ohne_klasse`, `ticket_ohne_bearbeiter`, `ticket_ohne_frist` und `empfaenger_unbekannt` (Team ohne T-PO)."""
    if not ticketpflichtig(luecke):
        raise kern.Verweigert("ticket_unnoetig", luecke=luecke["faehigkeit"])
    vorhanden = fuer_luecke(db, planung_id, story["id"], luecke)
    if vorhanden:
        neu_zuweisen(db, vorhanden, m)
        return vorhanden
    andere = {z["team"] for z in db.execute("SELECT DISTINCT team FROM tickets WHERE luecke = ? AND status != 'geschlossen'", (luecke["faehigkeit"],))}
    stufe = klasse(luecke, _luecken_pfade(luecke), {story["team"] or "", *andere}, m)
    an = bearbeiter(m)
    anfragend = (m["teams"].get(story["team"] or "") or {}).get("po_agent") or ""
    if not an or an == anfragend:
        raise kern.Verweigert("ticket_ohne_bearbeiter", story=story["id"], luecke=luecke["faehigkeit"])
    if stufe not in KLASSEN:
        raise kern.Verweigert("ticket_ohne_klasse", story=story["id"], luecke=luecke["faehigkeit"])
    minuten = frist_min(stufe)
    if not minuten:
        raise kern.Verweigert("ticket_ohne_frist", story=story["id"], luecke=luecke["faehigkeit"], klasse=stufe)
    if anfragend not in m["agents"]:
        raise kern.Verweigert("empfaenger_unbekannt", an="T-PO", gegenstand=story["id"])
    if _selbes_team(anfragend, an, m) and not _schliesst_eigene(an, m):  # S-571 (H-12): Ohne die andere Rolle schlösse es nie jemand
        raise kern.Verweigert("ticket_ohne_schliesser", story=story["id"], luecke=luecke["faehigkeit"])
    e_am = _e_am(story["team"], m)
    if _norm_noetig(luecke["art"], stufe) and (not _aktiv(e_am, m) or _selbes_team(e_am, an, m)):
        raise kern.Verweigert("empfaenger_unbekannt", an="E-AM", gegenstand=story["id"])
    genehmiger = (_katalogeintrag(luecke, m) or {}).get("genehmiger", "") if stufe == "standard" else ""
    import bus
    ts, kriterium = kern.jetzt(), f"{story['id']}:{luecke['faehigkeit']}"
    frueher = len(db.execute("SELECT 1 FROM tickets WHERE planung = ? AND story = ? AND luecke = ?", (planung_id, story["id"], luecke["faehigkeit"])).fetchall())
    kennung = kern.neue_id(db, "TK")
    erstellt, faellig = ts.isoformat(timespec="seconds"), (ts + timedelta(minutes=minuten)).isoformat(timespec="seconds")
    db.execute("INSERT INTO tickets (id, schluessel, planung, story, team, luecke, art, klasse, bearbeiter, frist, faellig, kriterium, erwartet, nach, vor, code, "
               "status, anfragend, erstellt, genehmiger) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'offen', ?, ?, ?)",
               (kennung, f"{planung_id}|{kriterium}|{frueher + 1}", planung_id, story["id"], story["team"], luecke["faehigkeit"], luecke["art"], stufe, an,
                str(minuten), faellig, kriterium, f"{kriterium} im neuen Abgleich ohne Lücke", "team_fertig", "planfreigabe", laden()["code"], anfragend, erstellt, genehmiger))
    bus.plattform_senden(db, "planung", an, bus.AUFTRAG, story["id"],
                         f"Ticket {kennung} ({stufe}): {kriterium}, Art {luecke['art']}. Fällig {faellig}. Erwartet: im neuen Abgleich keine Lücke mehr.")
    kern.nachweis("tickets.anlegen_intern", {"id": kennung, "story": story["id"], "planung": planung_id, "luecke": luecke["faehigkeit"], "klasse": stufe,
                                             "bearbeiter": an, "faellig": faellig, **({"genehmiger": genehmiger} if genehmiger else {})}, db=db)
    pausen_nachziehen(db, _ticket(db, kennung))
    _norm_kopie(db, _ticket(db, kennung), m)
    return kennung


# --- S-576 (Z-40 k13): Tickets aus der Erkennung, ausgeschaltet ausgeliefert -----------------

def erkennung_schalter():
    """{erkennung, rechte} aus `tickets_erkennung.json`, je True nur bei genau true. Fehlt die Datei oder hat sie eine andere Form: `tickets_erkennung_ungueltig`,
    nie still an. Es gibt keinen Schreibweg: kein Werkzeug, kein Befehl, keine Konfiguration; den Wert setzt der Gründer in der Datei."""
    try:
        daten = json.loads(ERKENNUNG_DATEI.read_text(encoding="utf-8"))
        schalter = daten["eingeschaltet"]
        gueltig = set(daten) == {"version", "hinweis", "eingeschaltet"} and daten["version"] == VERSION and isinstance(daten["hinweis"], str)
        gueltig = gueltig and isinstance(schalter, dict) and set(schalter) == set(ERKENNUNG_SCHALTER) and all(type(w) is bool for w in schalter.values())
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        gueltig = False
    if not gueltig:
        raise kern.Verweigert("tickets_erkennung_ungueltig")
    return {name: schalter[name] for name in ERKENNUNG_SCHALTER}


def schalter_fuer(luecke):
    """Der Schalter, der ein Ticket aus der Erkennung zu dieser Lücke trägt, sonst leer. `erkennung`: ein Prüfbefehl, der sich nicht zerlegen lässt. `rechte`:
    ein fehlendes Recht an einer Befehlsfähigkeit oder einem Pfad. Erkennung ist die Herkunft, keine Art: Das Ticket trägt die Art der Lücke. Ein Rechte-Antrag
    aus den Voraussetzungen (`A-…`) ist kein Ticket, die Infrastruktur trägt S-577 (`plattformprobe.INFRA_ARTEN`)."""
    import ausfuehrbarkeit
    name = luecke["faehigkeit"]
    if luecke["art"] == "pruefbefehl" and name.startswith("pruefung:"):
        return "erkennung"
    if luecke["art"] == "recht" and (name.startswith("pfad:") or name in ausfuehrbarkeit.BEFEHL_FAEHIGKEITEN):
        return "rechte"
    return ""


def _erkannt(db, ticket):
    return db.execute("SELECT 1 FROM ticket_verlauf WHERE ticket = ? AND durch = ?", (ticket["id"], ERKANNT)).fetchone() is not None


def anlegen_erkannt(db, planung_id, story, luecke, m):
    """Das Ticket zu einer Lücke aus der Erkennung, nur für die Plattform (`plattformprobe.takt`), über `anlegen_intern` mit dessen Weigerungen. Verweigert
    `ticket_erkennung_aus` (die Lücke gehört zu keinem Schalter oder er ist aus), `ticket_unnoetig` (ein anderer Ausweg ist angelegt, etwa ein Vorbereitungsschritt
    oder eine andere Rolle) und `zu_viele_offen` (schon OFFEN_JE_ANFRAGENDER offene Tickets des T-PO aus der Erkennung; andere Tickets zählen nicht). Idempotent je Lücke."""
    schalter = schalter_fuer(luecke)
    if not schalter or not erkennung_schalter()[schalter]:
        raise kern.Verweigert("ticket_erkennung_aus", luecke=luecke["faehigkeit"], schalter=schalter)
    vorhanden = fuer_luecke(db, planung_id, story["id"], luecke)
    if luecke["bezug"] and luecke["bezug"] != vorhanden:
        raise kern.Verweigert("ticket_unnoetig", luecke=luecke["faehigkeit"], bezug=luecke["bezug"])
    if not vorhanden:
        anfragend = (m["teams"].get(story["team"] or "") or {}).get("po_agent") or ""
        # Nur Tickets aus der Erkennung (Vermerk ERKANNT) zählen; Infrastruktur-Tickets aus S-577 sperren die Erkennung nicht (P3.2, A4).
        offen = db.execute("SELECT COUNT(*) FROM tickets t WHERE t.anfragend = ? AND t.status != 'geschlossen' AND EXISTS "
                           "(SELECT 1 FROM ticket_verlauf v WHERE v.ticket = t.id AND v.durch = ?)", (anfragend, ERKANNT)).fetchone()[0]
        if offen >= OFFEN_JE_ANFRAGENDER:
            raise kern.Verweigert("zu_viele_offen", anfragend=anfragend, hoechstens=OFFEN_JE_ANFRAGENDER)
    kennung = anlegen_intern(db, planung_id, story, luecke, m)
    if not vorhanden:
        _vermerken(db, _ticket(db, kennung), ERKANNT, schalter)
    return kennung


def _kosten_pruefen(kosten):
    """S-576 (E2): dieselbe Regel wie am Vorbereitungsschritt. Kosten in EUR sind Pflicht (`kosten_ungueltig`), ohne Schwelle B `schwelle_b_fehlt`, darüber
    `kosten_ueber_b`. Liefert den Text für den Verlauf."""
    import decimal

    import ausfuehrbarkeit
    wert = ausfuehrbarkeit.kosten_lesen(kosten)
    grenze = ausfuehrbarkeit.schwelle_b()
    if grenze is None:
        raise kern.Verweigert("schwelle_b_fehlt", ersatz="Die Schwelle B setzt der Gründer in den Stufendaten.")
    if wert > decimal.Decimal(str(grenze)):
        raise kern.Verweigert("kosten_ueber_b")
    return f"kosten_eur {wert}"


def _schritt(db, ticket, durch, akteur, text=""):
    """Der eine Schreibweg des Status: nur ein Übergang aus den Daten, mit Zeile im Verlauf und Nachweis."""
    nach = [u["nach"] for u in laden()["uebergaenge"] if u["von"] == ticket["status"] and u["durch"] == durch]
    if len(nach) != 1:
        raise kern.Verweigert("status_falsch", ticket=ticket["id"], status=ticket["status"])
    ts = kern.jetzt_iso()
    db.execute("UPDATE tickets SET status = ?, geloest = CASE WHEN ? = 'loesen' THEN ? ELSE geloest END, "
               "geschlossen = CASE WHEN ? = 'geschlossen' THEN ? ELSE geschlossen END, ausgang = ? WHERE id = ?",
               (nach[0], durch, ts, nach[0], ts, AUSGANG.get(durch, ""), ticket["id"]))
    db.execute("INSERT INTO ticket_verlauf (ticket, nach, durch, von, text, ts) VALUES (?, ?, ?, ?, ?, ?)", (ticket["id"], nach[0], durch, akteur, text, ts))
    kern.nachweis("tickets.schritt", {"id": ticket["id"], "story": ticket["story"], "durch": durch, "von": ticket["status"], "nach": nach[0]}, db=db)
    pausen_nachziehen(db, ticket)
    if nach[0] == "geschlossen":
        eskalation.beenden(db, ticket["id"], AUSGANG[durch])
    return lesen(db, ticket["id"])


def _vermerken(db, ticket, art, text=""):
    """Eine Zeile im Verlauf ohne Wechsel des Status (VERMERKE); die Nachricht dazu trägt ihren eigenen Nachweis."""
    db.execute("INSERT INTO ticket_verlauf (ticket, nach, durch, von, text, ts) VALUES (?, ?, ?, 'planung', ?, ?)",
               (ticket["id"], ticket["status"], art, text, kern.jetzt_iso()))


def _auftrag(db, ticket, an, text, m):
    """Auftrag an einen Agenten des Tickets; ein fehlender oder archivierter bekommt keinen. True, wenn er ihn bekommen hat."""
    import bus
    if _aktiv(an, m):
        bus.plattform_senden(db, "planung", an, bus.AUFTRAG, ticket["story"], f"Ticket {ticket['id']} ({ticket['klasse']}), {ticket['kriterium']}: {text}")
        return True
    return False


def _tandem(team, m):
    einheit = (m["teams"].get(team) or {}).get("unit")
    return (m["units"].get(einheit) or {}).get("tandem") or {}


def _e_po(team, m):
    """Der E-PO der Einheit des anfragenden Teams oder leer."""
    return _tandem(team, m).get("po_agent") or ""


def _norm_haelt(db, ticket, an, m):
    """Bekommt `an` das Ticket nicht, weil dann niemand den nötigen normativen Befund geben könnte (kein aktiver E-AM oder `an` in dessen Team)?"""
    e_am = _e_am(ticket["team"], m)
    return an != ticket["bearbeiter"] and (not _aktiv(e_am, m) or _selbes_team(e_am, an, m)) and _norm_noetig(ticket["art"], ticket["klasse"], klasse_aktuell(db, ticket, m))


def _haltegrund(db, ticket, m):
    """Warum das ungelöste Ticket dem Bearbeiter nach den Daten nicht zugewiesen wird, leer: Es ist seins oder wird es. `kein_bearbeiter`, `kein_t_po` (das Team
    hat keinen aktiven), `ist_t_po`, `eigenes_team` (dann schlösse es niemand, H-12) oder `kein_normbefund`. Der alte Bearbeiter handelt so lange nicht."""
    an, po = bearbeiter(m), (m["teams"].get(ticket["team"]) or {}).get("po_agent") or ""
    if ticket["status"] not in ("offen", "in_arbeit") or an == ticket["bearbeiter"]:
        return ""
    if not an:
        return "kein_bearbeiter"
    if not _aktiv(po, m):
        return "kein_t_po"
    if an == po:
        return "ist_t_po"
    if _selbes_team(po, an, m) and not _schliesst_eigene(an, m):
        return "eigenes_team"
    return "kein_normbefund" if _norm_haelt(db, ticket, an, m) else ""


def _gehalten_fuer(db, ticket, m):
    """Wer ein gehaltenes Ticket ablehnen darf, sonst nichts daran: So bleibt der Weg zurück in die Planung (P2.12). Nur der Bearbeiter nach den Daten.
    Leer, dann lehnt niemand ab: nicht gehalten, kein Bearbeiter, der Anfragende oder der T-PO des Teams (der nur, wenn auch die Normprüfung hält)."""
    if not (grund := _haltegrund(db, ticket, m)):
        return ""
    an = bearbeiter(m)
    if an == ticket["anfragend"] or (grund == "ist_t_po" and not _norm_haelt(db, ticket, an, m)):
        return ""
    return an


def neu_zuweisen(db, kennung, m):
    """Das offene Ticket folgt den Daten und dem Modell: neuer Bearbeiter (beginnt von vorn, neuer Durchgang) und neuer T-PO des Teams. Frist und Klasse bleiben.
    Gibt es keinen gültigen, bleibt es, wie es ist. Wer gelöst hat, steht weiter als Bearbeiter da und schließt nicht."""
    ticket = lesen(db, kennung)
    po = (m["teams"].get(ticket["team"]) or {}).get("po_agent") or ""
    an = ticket["bearbeiter"] if ticket["status"] == "geloest" or _haltegrund(db, ticket, m) else bearbeiter(m)  # gehalten: wie beim Anlegen bekäme er es nicht
    if ticket["status"] not in OFFEN or not _aktiv(po, m) or an == po or (_selbes_team(po, an, m) and not _schliesst_eigene(an, m)):
        return ticket
    if an != ticket["bearbeiter"]:
        db.execute("UPDATE tickets SET bearbeiter = ?, anfragend = ? WHERE id = ?", (an, po, kennung))
        ticket = _schritt(db, ticket, "neu_zuweisen", "planung", an)
        _auftrag(db, ticket, an, f"dir neu zugewiesen. Fällig {ticket['faellig']}. Erwartet: im neuen Abgleich keine Lücke mehr.", m)
        _norm_kopie(db, ticket, m)
    elif po != ticket["anfragend"]:
        db.execute("UPDATE tickets SET anfragend = ? WHERE id = ?", (po, kennung))
        ticket = _schritt(db, ticket, "anfragend_neu", "planung", po)
    return ticket


def _zeit(text):
    """Der Zeitpunkt oder None. Der Code schreibt nur lesbare; ein kaputter Eintrag zählt nicht und hält weder Frist noch Takt auf."""
    try:
        return kern.zeit_lesen(text)
    except kern.Verweigert:
        return None


def nachfuehren(db, m, jetzt=None, nur=None):
    """Je offenem Ticket: Ist die Story am Ende, ist es entfallen, ein begonnenes ungelöstes ohne Lücke nur durch das Tor der
    Change-Klasse; sonst folgt es Daten und Modell (`neu_zuweisen`), und eine überschrittene Frist geht einmal an Bearbeiter und T-PO. Das Ticket hält die Uhr danach weiter an (D-1). `nur`: allein dieses Ticket. Liefert [(Ticket, was)]."""
    import planung
    jetzt, ergebnis = jetzt or kern.jetzt(), []
    for zeile in db.execute("SELECT * FROM tickets WHERE status != 'geschlossen' AND (? IS NULL OR id = ?) ORDER BY rowid", (nur, nur)).fetchall():
        story = db.execute("SELECT status FROM eintraege WHERE id = ? AND ebene = 'story'", (zeile["story"],)).fetchone()
        if story is not None and story["status"] in planung.ENDE and (zeile["status"] == "geloest" or _ende_frei(db, zeile, m)):
            _schritt(db, zeile, "entfallen", "planung", f"Story {story['status']}")
            ergebnis.append((zeile["id"], "entfallen"))
            continue
        ticket = neu_zuweisen(db, zeile["id"], m)
        if (ticket["bearbeiter"], ticket["anfragend"]) != (zeile["bearbeiter"], zeile["anfragend"]):
            ergebnis.append((ticket["id"], "neu_zugewiesen"))
        _norm_kopie(db, zeile, m)
        ticket = lesen(db, ticket["id"])
        ablehner = _gehalten_fuer(db, ticket, m)
        gehalten = next((v["text"] for v in reversed(ticket["vermerke"]) if v["durch"] == "gehalten"), "")
        if ablehner != gehalten:  # je Haltephase einmal; ohne Ablehner endet sie mit einem leeren Vermerk. Kein Schritt, darum nicht im Ergebnis
            if not ablehner or _auftrag(db, ticket, ablehner, f"niemand darf daran arbeiten ({_haltegrund(db, ticket, m)}). Du kannst es nur ablehnen, dann führt der Weg zurück in die Planung.", m):
                _vermerken(db, ticket, "gehalten", ablehner)
        runde = f"Runde {ticket['runde']}"
        zeiten = [_zeit(t) for t in (ticket["erstellt"], *(v["ts"] for v in ticket["verlauf"] if v["durch"] in RUNDE))]
        seit, faellig = max(filter(None, zeiten), default=jetzt), _zeit(ticket["faellig"])  # ohne lesbaren Beginn ruht nichts
        gemeldet = any(v["durch"] == "faellig" and (v["text"] == runde or not v["text"] and (_zeit(v["ts"]) or seit) >= seit)
                       for v in ticket["vermerke"])  # ein Vermerk ohne Text stammt aus dem Bestand und gilt nur für die Runde, in der er entstand
        ruhe = timedelta(minutes=fristuhr.ruhe_min(db, seit, jetzt, ticket["id"]))  # S-599: STOP und Sperre der Zielmittel, ab dem Beginn der Runde (S-574)
        if (faellig is None or jetzt - ruhe >= faellig) and not gemeldet:
            erreicht = False
            for an in filter(None, (ticket["bearbeiter"], ticket["anfragend"], ablehner)):
                erreicht |= _auftrag(db, ticket, an, f"seit {ticket['faellig']} überfällig, Stand {ticket['status']}. Die Uhr des Gegenstands ruht, bis es geschlossen ist.", m)
            if erreicht:  # hat es niemand bekommen, meldet der nächste Durchgang
                _vermerken(db, ticket, "faellig", runde)
                ergebnis.append((ticket["id"], "faellig"))
    return ergebnis


def _abgleichen(db, kennung, m):
    """P3.9: Der Takt gleicht ein gelöstes Ticket neu ab. Ist die Lücke noch da, beginnt die nächste Runde; nach der letzten schreibt er nur einmal.
    Lösbar ist ausgeliefert nur groesser und erst ohne Lücke: Findet er sie wieder, ist sie wirklich zurück."""
    ticket = lesen(db, kennung)
    if ticket["status"] != "geloest":
        return []
    danach = zustand_pruefen(db, kennung, m)
    return [(kennung, "zustand_pruefen")] if (danach["status"], len(danach["vermerke"])) != ("geloest", len(ticket["vermerke"])) else []


def fristen_takt(m):
    """Je Durchgang des Takts. Ohne offenes Ticket keine Schreibtransaktion. Jedes Ticket hat seine eigene: Ein Fehler an einem nimmt die Schritte der anderen
    nicht zurück; er geht danach an den Takt (`_nebenher` meldet ihn)."""
    with kern.lesen() as db:
        offen = [z["id"] for z in db.execute("SELECT id FROM tickets WHERE status != 'geschlossen' ORDER BY rowid")]
    ergebnis, fehler = [], None
    for kennung in offen:
        try:
            with kern.transaktion() as db:
                ergebnis += nachfuehren(db, m, nur=kennung)
            with kern.transaktion() as db:
                ergebnis += _abgleichen(db, kennung, m)
        except Exception as e:  # bewusst breit: erst die übrigen Tickets, dann der erste Fehler
            fehler = fehler or e
    if fehler is not None:
        raise fehler
    return ergebnis


def _neue_runde(db, ticket, durch, akteur, text, m):
    """P3.10, P3.12: öffnet neu und beauftragt den Bearbeiter; Runde 3 mit Impuls von E-PO und E-AM, Runde 4 mit anderer Systematik. Nach Runde 4 öffnet nichts
    mehr: Der E-PO bekommt einmal `escalation.raise`, das Ticket bleibt gelöst und ungeschlossen, bis er entscheidet (`ablehnen`) oder die Lücke weg ist. Das
    Ergebnis trägt dann `gescheitert` mit dem Grund, damit es niemand mit einer belegten Lösung verwechselt. Ohne aktiven E-PO bleibt der Vermerk `gescheitert`, und erst der nächste Aufruf mit E-PO eskaliert."""
    ticket = lesen(db, ticket["id"])
    if ticket["status"] == "geloest" and ticket["runde"] >= RUNDEN_MAX:
        if _aktiv(_e_po(ticket["team"], m), m) and not any(v["durch"] == "eskaliert" for v in ticket["vermerke"]):
            import bus
            an = _e_po(ticket["team"], m)
            if eskalation.aufnehmen(db, ticket["id"], "ticket_runden", an, ticket["runde"])[1]:
                bus.plattform_senden(db, "planung", an, "escalation.raise", ticket["story"],
                                     f"Ticket {ticket['id']}: Runde {ticket['runde']} ist gescheitert ({text}). Entscheide: anderer Weg und neuer Abgleich, oder die Story ändern.", stufe=None)
            _vermerken(db, ticket, "eskaliert", text)
        elif not any(v["durch"] in ("eskaliert", "gescheitert") for v in ticket["vermerke"]):
            _vermerken(db, ticket, "gescheitert", text)
        return {**lesen(db, ticket["id"]), "gescheitert": text}
    ticket = _schritt(db, ticket, durch, akteur, text)
    faellig = (kern.jetzt() + timedelta(minutes=int(ticket["frist"]))).isoformat(timespec="seconds")  # S-574 (D-2): je Runde eine Frist ab deren Auftrag
    db.execute("UPDATE tickets SET faellig = ? WHERE id = ?", (faellig, ticket["id"]))
    ticket = lesen(db, ticket["id"])
    anders = " Wähle eine andere Systematik als in den Runden davor." if ticket["runde"] == RUNDEN_MAX else ""
    _auftrag(db, ticket, ticket["bearbeiter"], f"Runde {ticket['runde']}, {text}. Fällig {faellig}.{anders}", m)
    _norm_kopie(db, ticket, m)
    if ticket["runde"] == IMPULS_RUNDE:
        for an in (_e_po(ticket["team"], m), _e_am(ticket["team"], m)):
            _auftrag(db, ticket, an, f"Runde {IMPULS_RUNDE}, gib einen Impuls. Zuletzt: {text}.", m)
    return ticket


def _nur(ticket, rolle, m):
    """Handelt der Agent, der in dieser Rolle am Ticket steht? Der Bearbeiter muss es nach den Daten noch sein."""
    wer = kern.ich(m)["id"]
    if wer != ticket[rolle] or (rolle == "bearbeiter" and wer != bearbeiter(m)):
        raise kern.Verweigert("nur_bearbeiter" if rolle == "bearbeiter" else "nur_anfragend", ticket=ticket["id"])
    return wer


def beginnen(db, kennung, m, kosten=None):
    """Der Bearbeiter beginnt. S-576 (E2): Ein Ticket aus der Erkennung nur mit `kosten` (EUR, höchstens B); die Angabe steht im Verlauf."""
    ticket = _ticket(db, kennung)
    wer = _nur(ticket, "bearbeiter", m)
    return _schritt(db, ticket, "beginnen", wer, _kosten_pruefen(kosten) if _erkannt(db, ticket) else "")


def loesen(db, kennung, loesung, m):
    """Der Bearbeiter meldet die Lösung mit Weg, erst wenn die Change-Klasse sie zulässt (S-575). Geschlossen ist damit nichts."""
    ticket = _ticket(db, kennung)
    wer = _nur(ticket, "bearbeiter", m)
    kern.pflicht(loesung=loesung)
    if ticket["status"] != "in_arbeit":
        raise kern.Verweigert("status_falsch", ticket=ticket["id"], status=ticket["status"])
    _change_frei(db, ticket, m)
    return _schritt(db, ticket, "loesen", wer, loesung)


def _luecke_da(db, ticket, m):
    """Findet der neue Abgleich die Lücke noch? Ohne Abgleich oder Story gilt sie als da (fail-closed)."""
    story = db.execute("SELECT * FROM eintraege WHERE id = ? AND ebene = 'story'", (ticket["story"],)).fetchone()
    luecken = _abgleich(db, ticket["planung"], story, m) if story is not None else None
    return luecken is None or any(l["faehigkeit"] == ticket["luecke"] for l in luecken)


def zustand_pruefen(db, kennung, m):
    """P3.9: Die Plattform gleicht ein gelöstes Ticket neu ab. Ist die Lücke noch da, geht es zurück an den Bearbeiter und zählt als neue Runde."""
    ticket = _ticket(db, kennung)
    if ticket["status"] != "geloest":
        raise kern.Verweigert("status_falsch", ticket=ticket["id"], status=ticket["status"])
    if not _luecke_da(db, ticket, m):
        return lesen(db, kennung)
    return _neue_runde(db, ticket, "zustand_pruefen", "planung", "erwartet_fehlt", m)


def wieder_oeffnen(db, kennung, kriterium, text, m):
    """P3.10: Ein Kommentar öffnet nur mit dem konkret verfehlten Kriterium des Tickets; sonst gilt die Lösung."""
    ticket = _ticket(db, kennung)
    wer = _nur(ticket, "anfragend", m)
    if kriterium != ticket["kriterium"]:
        raise kern.Verweigert("kriterium_unbekannt", ticket=ticket["id"], kriterium=ticket["kriterium"])
    kern.pflicht(text=text)
    return _neue_runde(db, ticket, "wieder_oeffnen", wer, f"{kriterium}: {text}", m)


def _teams_von(kennung, m):
    return {kern.team_von(kennung, m), (m["agents"].get(kennung) or {}).get("team")} - {None, ""}


def _selbes_team(a, b, m):
    return a == b or bool(_teams_von(a, m) & _teams_von(b, m))


def _schliesst_eigene(bearbeiter_, m):
    """S-571 (H-12): die andere Rolle, die Tickets aus dem Team des Bearbeiters schließt (`eigene_schliesst`), oder leer: nicht gesetzt, nicht aktiv, selbes Team."""
    kennung = laden()["eigene_schliesst"]
    return kennung if _aktiv(kennung, m) and not _selbes_team(kennung, bearbeiter_, m) else ""


def _darf_schliessen(ticket, m):
    """Der T-PO des anfragenden Teams; bei einem Ticket aus dem Team des Bearbeiters nur die andere Rolle."""
    if _selbes_team(ticket["anfragend"], ticket["bearbeiter"], m):
        wer = kern.ich(m)["id"]
        if wer == _schliesst_eigene(ticket["bearbeiter"], m):
            return wer
    wer = _nur(ticket, "anfragend", m)
    if _selbes_team(wer, ticket["bearbeiter"], m):  # S-571 (H-12): auch nicht das eigene Team
        raise kern.Verweigert("bearbeiter_schliesst_nicht", ticket=ticket["id"])
    return wer


def schliessen(db, kennung, m):
    """T-64: Der T-PO des anfragenden Teams schließt, nie der Bearbeiter, und erst nach einem neuen Abgleich ohne die Lücke (`erwartet_fehlt`)."""
    ticket = _ticket(db, kennung)
    wer = _darf_schliessen(ticket, m)
    if ticket["status"] != "geloest":
        raise kern.Verweigert("status_falsch", ticket=ticket["id"], status=ticket["status"])
    if _luecke_da(db, ticket, m):
        raise kern.Verweigert("erwartet_fehlt", ticket=ticket["id"], erwartet=ticket["erwartet"])
    return _schritt(db, ticket, "schliessen", wer)


def entfallen(db, kennung, grund, m):
    """Wer schließen darf, beendet ein ungelöstes Ticket, dessen Lücke der neue Abgleich nicht mehr findet. Ein begonnenes nur durch das Tor der Change-Klasse."""
    ticket = lesen(db, kennung)
    wer = _darf_schliessen(ticket, m)
    kern.pflicht(grund=grund)
    if ticket["status"] not in ("offen", "in_arbeit"):
        raise kern.Verweigert("status_falsch", ticket=ticket["id"], status=ticket["status"])
    if _luecke_da(db, ticket, m):
        raise kern.Verweigert("erwartet_fehlt", ticket=ticket["id"], erwartet=ticket["erwartet"])
    _begonnen_frei(db, ticket, m)
    return _schritt(db, ticket, "entfallen", wer, grund)


def _begonnen_frei(db, ticket, m):
    """Ein begonnenes Ticket, dessen Lücke weg ist, hat vielleicht etwas geändert: Es endet nur durch das Tor der Change-Klasse, gleich auf welchem Weg."""
    ticket = lesen(db, ticket["id"])
    if any(v["durch"] == "beginnen" for v in ticket["verlauf"]) and not _luecke_da(db, ticket, m):
        _change_frei(db, ticket, m)


def _ende_frei(db, ticket, m):
    """Darf der Takt das Ticket am Ende der Story beenden? Sonst bleibt es offen und wird wie jedes andere überfällig gemeldet."""
    try:
        _begonnen_frei(db, ticket, m)
    except kern.Verweigert:
        return False
    return True


def ablehnen(db, kennung, grund, m):
    """Der Bearbeiter lehnt ein ungelöstes Ticket ab, ein gehaltenes lehnt ab, wen `_gehalten_fuer` nennt;
    ist nach Runde 4 eskaliert, entscheidet der E-PO. Die Lücke bleibt: Ohne Ticket sperrt sie `team_fertig` wieder, der Weg führt zurück in die Planung (P2.12). Ist die Lücke nach begonnener Arbeit weg, geht auch das Ablehnen nur durch das Tor der Change-Klasse."""
    ticket = lesen(db, kennung)
    if ticket["status"] == "geloest" and any(v["durch"] == "eskaliert" for v in ticket["vermerke"]):
        wer = kern.ich(m)["id"]
        if wer != _e_po(ticket["team"], m):
            raise kern.Verweigert("nur_e_po", ticket=ticket["id"])
    elif kern.ich(m)["id"] == _gehalten_fuer(db, ticket, m):
        wer = kern.ich(m)["id"]
    else:
        wer = _nur(ticket, "bearbeiter", m)
        if ticket["status"] == "geloest":
            raise kern.Verweigert("status_falsch", ticket=ticket["id"], status=ticket["status"])
    kern.pflicht(grund=grund)
    if ticket["status"] != "geloest":  # ein gelöstes ist schon durch das Tor gegangen
        _begonnen_frei(db, ticket, m)
    return _schritt(db, ticket, "ablehnen", wer, grund)


# --- S-575 (D-15, H-12): Change-Klassen des Betriebsteams ------------------------------
# Wer je Klasse entscheidet. standard: im Katalog vorab genehmigt, das Betriebsteam setzt um. normal: das Betriebsteam gibt frei, mit normativem Befund des
# E-AM, gleich welcher Art das Ticket ist. groesser: nur der Gründer. Ein Rechte-Ticket braucht den Befund in jeder Klasse (P3.5 geht P3.3 vor: strenger).
CHANGE_KLASSEN = {"standard": {"freigabe": "katalog", "normbefund": False}, "normal": {"freigabe": "betriebsteam", "normbefund": True},
                  "groesser": {"freigabe": "gruender", "normbefund": False}}
CHANGE_FREIGABE_ARTEN = ()  # Freigabe-Arten, die einen größeren Change tragen. Leer: Der Gründer hat keine festgelegt, es gibt keinen Weg daran vorbei.
NORMBEFUNDE = ("in_ordnung", "verletzt")


def _geaenderte_pfade(db, ticket, m):
    """Die Pfade, die der Change wirklich geändert hat, aus der Plattform und nie aus Angaben. Es gibt keine Quelle: Kein Feld bindet einen Bericht oder eine
    Story an das Ticket, und eine Nennung im Bericht wäre eine Angabe des Bearbeiters. Darum None, also groesser. Wer eine Quelle anschließt, prüft zuerst
    `_abgleichen`: Ein Ticket, das vor dem Wirksamwerden gelöst werden kann, öffnete der Takt sonst zu Unrecht wieder. Kein git: läuft in Transaktionen."""
    return None


def klasse_aktuell(db, ticket, m):
    """Die zweite Rechnung der Klasse (H-12) aus den wirklich geänderten Pfaden. Sie steigt, sie sinkt nie; nicht bestimmbar ist groesser."""
    pfade = _geaenderte_pfade(db, ticket, m)
    luecke = {"art": ticket["art"], "faehigkeit": ticket["luecke"]}
    teams = {z["team"] for z in db.execute("SELECT DISTINCT team FROM tickets WHERE luecke = ? AND status != 'geschlossen'", (ticket["luecke"],))}
    neu = klasse(luecke, None if pfade is None else [*pfade, *_luecken_pfade(luecke)], teams, m)
    return max(ticket["klasse"], neu, key=KLASSEN.index)


def _e_am(team, m):
    """Der E-AM der Einheit des anfragenden Teams oder leer."""
    return _tandem(team, m).get("teamcoach_agent") or ""


def _norm_noetig(art, *stufen):
    """Braucht der Change den normativen Befund des E-AM? Jeder normale (D-15) und jedes Recht gleich welcher Klasse (P3.2, P3.5)."""
    return art == "recht" or any(CHANGE_KLASSEN[s]["normbefund"] for s in stufen)


def _norm_kopie(db, ticket, m):
    """Einmal je Durchgang eine Kopie an den E-AM, sobald der Befund nötig ist, auch wenn erst die zweite Rechnung die Klasse hebt. Weckt nicht."""
    ticket = lesen(db, ticket["id"])
    text, e_am = f"Durchgang {ticket['durchgang']}", _e_am(ticket["team"], m)
    if (ticket["status"] not in ("offen", "in_arbeit") or not _aktiv(e_am, m) or any(v["durch"] == "kopie" and v["text"] == text for v in ticket["vermerke"])
            or not _norm_noetig(ticket["art"], ticket["klasse"], klasse_aktuell(db, ticket, m))):
        return
    import bus
    bus.mitteilung(db, "planung", e_am, "info.system.notice", ticket["story"],
                   f"Kopie: Ticket {ticket['id']} ({ticket['klasse']}), {ticket['kriterium']}, {text}. Offen: normative Prüfung.")
    _vermerken(db, ticket, "kopie", text)


def norm_pruefen(db, kennung, befund, regel, m):
    """P3.5: Der E-AM der Einheit des anfragenden Teams prüft normativ. `befund` ist einer aus NORMBEFUNDE, `regel` nennt die Regel. Er gilt für den laufenden
    Durchgang (neue Runde oder neuer Bearbeiter beginnt einen neuen), der letzte zählt. Nie der Bearbeiter oder dessen Team."""
    ticket = lesen(db, kennung)
    wer = kern.ich(m)["id"]
    if wer != _e_am(ticket["team"], m) or _selbes_team(wer, ticket["bearbeiter"], m):
        raise kern.Verweigert("nur_e_am", ticket=ticket["id"])
    if befund not in NORMBEFUNDE:
        raise kern.Verweigert("befund_unbekannt", erwartet=list(NORMBEFUNDE))
    kern.pflicht(regel=regel)
    if ticket["status"] not in ("offen", "in_arbeit"):
        raise kern.Verweigert("status_falsch", ticket=ticket["id"], status=ticket["status"])
    db.execute("INSERT INTO ticket_normbefunde (ticket, runde, befund, regel, von, ts) VALUES (?, ?, ?, ?, ?, ?)",
               (ticket["id"], str(ticket["durchgang"]), befund, regel, wer, kern.jetzt_iso()))
    kern.nachweis("tickets.norm_pruefen", {"id": ticket["id"], "story": ticket["story"], "befund": befund, "durchgang": ticket["durchgang"]}, db=db)
    return befund


def _change_frei(db, ticket, m):
    """Das Tor vor der Lösung: `change_offen`, `normpruefung_offen`, `norm_verletzt`. Ein größerer Change ist frei, wenn er eingespielt ist, also der neue Abgleich
    die Lücke nicht mehr findet (P3.11). Wird ein Ticket erst durch die zweite Rechnung größer, bleibt es `change_offen`: Es geht nach P3.11 (H-12)."""
    stufe = klasse_aktuell(db, ticket, m)
    if CHANGE_KLASSEN[stufe]["freigabe"] == "gruender" and (ticket["klasse"] != stufe or _luecke_da(db, ticket, m)):  # CHANGE_FREIGABE_ARTEN ist leer
        raise kern.Verweigert("change_offen", ticket=ticket["id"], klasse=stufe, angelegt_als=ticket["klasse"])
    if not _norm_noetig(ticket["art"], ticket["klasse"], stufe):
        return
    stand = db.execute("SELECT befund FROM ticket_normbefunde WHERE ticket = ? AND runde = ? ORDER BY rowid DESC LIMIT 1",
                       (ticket["id"], str(lesen(db, ticket["id"])["durchgang"]))).fetchone()
    if stand is None:
        raise kern.Verweigert("normpruefung_offen", ticket=ticket["id"], e_am=_e_am(ticket["team"], m))
    if stand["befund"] != "in_ordnung":
        raise kern.Verweigert("norm_verletzt", ticket=ticket["id"])


# --- S-572 (H-22): Ticket und Change als Knoten des Ablaufgraphen -----------------------
# Ein Change ist kein eigenes Objekt, sondern die Änderung, die ein Ticket mit seiner Klasse verlangt: gleiche Kennung, eigene Art. Die Aufrufe von `knoten`,
# `kanten` und `planung_des` liegen in `ablaufgraph` (S-495); hier entsteht kein zweiter Graph.
KNOTEN = ("ticket", "change")


def knoten(db, art, kennung):
    """{id, art, kennung, status, erfuellt, klasse, bearbeiter, faellig} oder None. Ein Ticket ist nur geschlossen und erledigt erfüllt,
    ein Change ab gemeldeter Lösung. Abgelehnt, entfallen oder nach Runde 4 gescheitert (Lücke im Abgleich gefunden) ist nichts umgesetzt."""
    zeile = db.execute("SELECT * FROM tickets WHERE id = ?", (kennung,)).fetchone() if art in KNOTEN else None
    if zeile is None:
        return None
    if art == "ticket":
        status, erfuellt = zeile["status"], zeile["status"] == "geschlossen" and zeile["ausgang"] not in ("abgelehnt", "entfallen")
    else:
        gescheitert = zeile["status"] == "geloest" and db.execute("SELECT 1 FROM ticket_verlauf WHERE ticket = ? AND durch IN ('eskaliert', 'gescheitert')", (kennung,)).fetchone()
        erfuellt = zeile["status"] in ("geloest", "geschlossen") and not gescheitert and zeile["ausgang"] not in ("abgelehnt", "entfallen")
        status = zeile["ausgang"] if zeile["ausgang"] in ("abgelehnt", "entfallen") else "umgesetzt" if erfuellt else "offen"
    return {"id": f"{art}:{kennung}", "art": art, "kennung": kennung, "status": status, "erfuellt": erfuellt,
            "klasse": zeile["klasse"], "bearbeiter": zeile["bearbeiter"], "faellig": zeile["faellig"], "ausgang": zeile["ausgang"]}


def kanten(db, planung_id):
    """[(von, nach)] der Tickets einer Planung: der Change hält sein Ticket, das Ticket hält seine Story."""
    paare = []
    for t in db.execute("SELECT id, story FROM tickets WHERE planung = ? ORDER BY rowid", (planung_id,)):
        paare += [(f"change:{t['id']}", f"ticket:{t['id']}"), (f"ticket:{t['id']}", f"story:{t['story']}")]
    return paare


def planung_des(db, kennung):
    """Die Planung, in deren Graph Ticket und Change liegen, sonst leer."""
    zeile = db.execute("SELECT planung FROM tickets WHERE id = ?", (kennung,)).fetchone()
    return zeile["planung"] if zeile else ""


# --- S-1494 (F-328): Ticketart Anfrage ------------------------------------------------
# Eine Anfrage von außen hat keine Planung, Story, Lücke, Klasse oder Bearbeiterfrist. Sie steht darum in `anfrage_tickets` und nicht in `tickets`: Takt,
# Fristuhr, Ablaufgraph und die Ticketverben lesen nur `tickets` und fassen sie nicht an. Gemeinsam sind Kennung (TK-n), Verlauf (`ticket_verlauf`), Daten
# (`tickets.json`), Nachweis und Schaltertabelle (`ticket_rechte`). Den Status führt nur die Plattform; ein Werkzeug gibt es nicht. Ausgeliefert aus.

def _anfrage_an(db):
    if not recht_an(db, ANFRAGE_SCHALTER):
        raise kern.Verweigert("anfrage_schalter_aus", ersatz=RECHT_ERSATZ)


def anfrage_lesen(db, kennung):
    """Das Anfrageticket mit Verlauf. Verweigert `ticket_unbekannt`."""
    zeile = db.execute("SELECT * FROM anfrage_tickets WHERE id = ?", (str(kennung),)).fetchone()
    if zeile is None:
        raise kern.Verweigert("ticket_unbekannt", ticket=str(kennung))
    verlauf = kern.zeilen(db.execute("SELECT nach, durch, von, text, ts FROM ticket_verlauf WHERE ticket = ? ORDER BY rowid", (zeile["id"],)))
    return {**dict(zeile), "verlauf": verlauf}


def anfrage_produkt(wert):
    """S-1652: `wert`, wenn er in der geschlossenen Liste steht, sonst `unklar`."""
    return wert if isinstance(wert, str) and wert in ANFRAGE_PRODUKTE else ANFRAGE_PRODUKT_UNKLAR


def anfrage_anlegen(db, kanal, bezug, produkt=ANFRAGE_PRODUKT_UNKLAR, produkt_fest=False):
    """Legt das Ticket zu einer Anfrage an, idempotent je (Kanal, Bezug). Verweigert `anfrage_schalter_aus`, `kanal_unbekannt` und `bezug_ungueltig`.
    S-1652: `produkt` und `produkt_fest` gelten nur beim Anlegen, ein vorhandenes Ticket behält seine."""
    _anfrage_an(db)
    daten = laden()["anfrage"]
    if kanal not in daten["kanaele"]:
        raise kern.Verweigert("kanal_unbekannt", erwartet=daten["kanaele"])
    if not isinstance(bezug, str) or not ANFRAGE_BEZUG.fullmatch(bezug):
        raise kern.Verweigert("bezug_ungueltig")
    vorhanden = db.execute("SELECT id FROM anfrage_tickets WHERE kanal = ? AND bezug = ?", (kanal, bezug)).fetchone()
    if vorhanden:
        return vorhanden["id"]
    kennung, status, ts = kern.neue_id(db, "TK"), daten["kette"][0], kern.jetzt_iso()
    db.execute("INSERT INTO anfrage_tickets (id, kanal, bezug, status, erstellt, produkt, produkt_fest) VALUES (?, ?, ?, ?, ?, ?, ?)",
               (kennung, kanal, bezug, status, ts, anfrage_produkt(produkt), int(bool(produkt_fest))))
    db.execute("INSERT INTO ticket_verlauf (ticket, nach, durch, von, text, ts) VALUES (?, ?, 'anfrage_anlegen', 'planung', ?, ?)", (kennung, status, kanal, ts))
    kern.nachweis("tickets.anfrage_anlegen", {"id": kennung, "kanal": kanal, "status": status}, db=db)  # ohne Bezug: die Kette trägt nichts von außen
    return kennung


def anfrage_produkt_waehlen(db, kennung, wert):
    """S-1652: Die Wahl der Triage. Liefert das Produkt, das danach am Ticket steht. Ein GitHub-Ticket und ein von der Plattform gesetzter Wert ändern sich nicht:
    Jede andere Angabe als der gespeicherte Wert verweigert `anfrage_produkt_fest`, eine leere ist keine Angabe. Sonst gilt `anfrage_produkt(wert)`."""
    ticket = anfrage_lesen(db, kennung)
    wert = str(wert or "").strip()
    if ticket["kanal"] == "github_issues" or ticket["produkt_fest"]:
        if wert and wert != ticket["produkt"]:
            raise kern.Verweigert("anfrage_produkt_fest", ticket=ticket["id"], produkt=ticket["produkt"])
        return ticket["produkt"]
    produkt = anfrage_produkt(wert)
    db.execute("UPDATE anfrage_tickets SET produkt = ? WHERE id = ?", (produkt, ticket["id"]))
    return produkt


def anfrage_weiter(db, kennung, nach):
    """Genau ein Schritt der Kette. Verweigert `anfrage_schalter_aus`, `ticket_unbekannt`, `status_unbekannt` (Ziel nicht in der Kette),
    `status_uebersprungen` (mehr als ein Schritt voraus) und `status_falsch` (derselbe oder ein früherer Status)."""
    _anfrage_an(db)
    ticket = anfrage_lesen(db, kennung)
    kette = laden()["anfrage"]["kette"]
    for status in (ticket["status"], nach):
        if status not in kette:
            raise kern.Verweigert("status_unbekannt", ticket=ticket["id"], status=str(status), erwartet=kette)
    ist, soll = kette.index(ticket["status"]), kette.index(nach)
    import anfrage_eingang  # spät: anfrage_eingang lädt tickets
    if anfrage_eingang.zurueckgehalten(ticket["id"]):  # S-1497: endet nur durch den Gründer (`anfrage_verwerfen`)
        raise kern.Verweigert("anfrage_zurueckgehalten", ticket=ticket["id"])
    if soll <= ist:
        raise kern.Verweigert("status_falsch", ticket=ticket["id"], status=ticket["status"])
    if soll > ist + 1:
        raise kern.Verweigert("status_uebersprungen", ticket=ticket["id"], status=ticket["status"], erwartet=kette[ist + 1])
    ts = kern.jetzt_iso()
    db.execute("UPDATE anfrage_tickets SET status = ?, geschlossen = CASE WHEN ? = 'geschlossen' THEN ? ELSE geschlossen END, "
               "archiviert = CASE WHEN ? = 'archiviert' THEN ? ELSE archiviert END WHERE id = ?", (nach, nach, ts, nach, ts, ticket["id"]))
    db.execute("INSERT INTO ticket_verlauf (ticket, nach, durch, von, text, ts) VALUES (?, ?, 'anfrage_weiter', 'planung', '', ?)", (ticket["id"], nach, ts))
    kern.nachweis("tickets.anfrage_schritt", {"id": ticket["id"], "von": ticket["status"], "nach": nach}, db=db)
    if nach == "triagiert":
        import anfrage_vertraulich  # spät: anfrage_vertraulich lädt tickets erst beim Weitergeben
        anfrage_vertraulich.nach_triage(db, ticket["id"])  # S-1501: bei der Klasse sicherheit beginnt der vertrauliche Weg
    return anfrage_lesen(db, ticket["id"])


def anfrage_verwerfen(db, kennung):
    """S-1497: Ein zurückgehaltenes Ticket endet geschlossen und archiviert, ohne die Schritte dazwischen. Nur `anfrage_eingang.verwerfen_mensch` ruft das."""
    ticket = anfrage_lesen(db, kennung)
    if ticket["status"] != laden()["anfrage"]["kette"][0]:
        raise kern.Verweigert("status_falsch", ticket=ticket["id"], status=ticket["status"])
    ts = kern.jetzt_iso()
    db.execute("UPDATE anfrage_tickets SET status = 'archiviert', geschlossen = ?, archiviert = ? WHERE id = ?", (ts, ts, ticket["id"]))
    for nach in ANFRAGE_STATUS_ENDE:
        db.execute("INSERT INTO ticket_verlauf (ticket, nach, durch, von, text, ts) VALUES (?, ?, 'anfrage_verwerfen', 'gruender', '', ?)", (ticket["id"], nach, ts))
    kern.nachweis("tickets.anfrage_verwerfen", {"id": ticket["id"], "von": ticket["status"], "nach": "archiviert"}, db=db)
    return "archiviert"


# --- Frist ---------------------------------------------------------------------------

def _am_gegenstand(db, gegenstand):
    """Die Tickets zu einer Story, einer Planung oder einem Team in der Planung (`PL-n:<Team>`)."""
    planung_id, _, team = str(gegenstand).partition(":")
    return db.execute("SELECT * FROM tickets WHERE story = ? OR (planung = ? AND (? = '' OR team = ?)) ORDER BY rowid", (gegenstand, planung_id, team, team)).fetchall()


def ticket_haelt(db, gegenstand):
    """Die offenen Tickets, die die Uhr am Gegenstand anhalten. Leer: Die Uhr läuft."""
    return [t["id"] for t in _am_gegenstand(db, gegenstand) if t["status"] in OFFEN]


def haltezeiten(db, gegenstand):
    """[(von, bis)] der Tickets am Gegenstand; bis leer, solange das Ticket offen ist."""
    return [(t["erstellt"], t["geschlossen"]) for t in _am_gegenstand(db, gegenstand)]


def pausen_nachziehen(db, ticket):
    """S-573 (D-1): Je Gegenstand des Tickets (Story, Team in der Planung, Planung) ruht die Fristuhr, solange dort ein Ticket offen ist; nach dem letzten läuft sie."""
    for gegenstand in (ticket["story"], f"{ticket['planung']}:{ticket['team']}", ticket["planung"]):
        if ticket_haelt(db, gegenstand):
            fristuhr.pause_beginnen(db, "ticket", gegenstand, "planung")
        else:
            fristuhr.pause_beenden(db, "ticket", gegenstand, "planung")


def verstrichen(seit, jetzt, halte):
    """Volle Minuten von `seit` bis `jetzt` ohne die Haltezeiten, gerechnet von der Fristuhr. Überlappungen zählen einmal."""
    return fristuhr.ohne_pausen_min(seit, jetzt, halte)


def barriere_min(db, planung_id, ebene, saeumig, beginn, jetzt, m):
    """Die Minuten der Barriere (S-564) ohne die Haltezeiten der säumigen Einheiten oder Teams; None, solange eines ihrer Tickets offen ist: Die Uhr hält, es wird
    weder erinnert noch eskaliert. Pausen anderer Art (S-573) an ihnen, an der Planung oder für alle halten sie genauso; Überlappungen zählen einmal."""
    teams = [t for t, d in m["teams"].items() if d.get("unit") in saeumig] if ebene == "einheit" else saeumig
    halte = [h for team in teams for h in haltezeiten(db, f"{planung_id}:{team}")]
    for gegenstand in (planung_id, *(f"{planung_id}:{name}" for name in (*saeumig, *teams))):  # S-573, S-599: Tickets stehen schon da, je Team
        halte += fristuhr.pausen(db, gegenstand, fristuhr.OHNE_TICKET)
    return None if any(not bis for _, bis in halte) else verstrichen(beginn, jetzt, halte)


def eskalation_faellig(db, barrieren, gemeldet=(), jetzt=None):
    """Die Gegenstände aus [(gegenstand, seit, frist_min)], deren Frist abgelaufen ist: jeder höchstens einmal, keiner aus `gemeldet`, keiner mit offenem Ticket
    oder offener Eskalation (S-574) und keiner ohne Frist. Gesendet und gespeichert wird hier nichts. Nachbesserung S-574 (Befund 3): Offen heißt hier offen für
    die Plattform (`eskalation.offen_fuer_plattform`): Eine Zeile, die nur die `escalation.raise` eines Agenten aus `bus.code_senden` trägt, hält die Eskalation
    der Barriere nicht auf, wie an der Grenze der Fortsetzungen und am Hindernis (Befund 5)."""
    jetzt, faellig = jetzt or kern.jetzt(), []
    for gegenstand, seit, frist in barrieren:
        if frist and gegenstand not in gemeldet and gegenstand not in faellig and not ticket_haelt(db, gegenstand) \
                and eskalation.offen_fuer_plattform(db, gegenstand) is None \
                and verstrichen(seit, jetzt, haltezeiten(db, gegenstand) + fristuhr.pausen(
                    db, gegenstand, fristuhr.OHNE_TICKET)) >= frist:
            faellig.append(gegenstand)
    return faellig


# --- Auskunft für den Gründer, nur lesend -----------------------------------------------

@kern.antwortet
def liste_mensch(mensch):
    """`./firma ticket liste` (S-577): die offenen Tickets und je Story ihr Hindernis (k13-Hindernis, Ticketweg). Nur der Gründer im eigenen Terminal, liest nur."""
    handlung_weg.nur_gruender_terminal(mensch, "ticket.liste")
    kern.mensch_pruefen(mensch)
    m = kern.modell()
    with kern.lesen() as db:
        offen = [lesen(db, z["id"]) for z in db.execute("SELECT id FROM tickets WHERE status != 'geschlossen' ORDER BY rowid").fetchall()]
        return {"tickets": [{**{f: t[f] for f in ("id", "story", "team", "luecke", "art", "status", "klasse", "bearbeiter", "anfragend", "faellig", "runde")},
                             "klasse_aktuell": klasse_aktuell(db, t, m)} for t in offen],
                "hindernisse": {s: hindernis(db, s) for s in sorted({t["story"] for t in offen})}}


# --- S-569, Rechte-Teil (Entscheidung des Gründers 03.12.: jetzt bauen, ausgeschaltet) ---------------------------
# Je Verb mit Rolle ein Recht. Wer handelt, legt das Verb selbst fest (`_nur`, `_darf_schliessen`, `nur_e_po`); das Recht schaltet nur den Weg über das
# Werkzeug frei. `zustand_pruefen` und `neu_zuweisen` führt nur die Plattform aus (Takt, `nachfuehren`): Sie sind keine Befugnis einer Rolle, ohne Recht.
RECHTE = ("beginnen", "loesen", "ablehnen", "wieder_oeffnen", "schliessen", "entfallen")
RECHT_AN, RECHT_AUS = "an", "aus"
# S-1494: der Schalter der Anfragetickets. Kein Recht an einem Ticketverb (kein Werkzeug), aber in derselben Tabelle und über denselben Weg des Gründers.
ANFRAGE_SCHALTER = "anfrage"
SCHALTBAR = (*RECHTE, ANFRAGE_SCHALTER)
RECHT_ERSATZ = "Das Recht schaltet nur der Gründer im eigenen Terminal ein: ./firma ticket einschalten --recht <name> --grund \"…\" --mensch gruender."


def recht_an(db, recht):
    """Ist das Recht am Ticketverb eingeschaltet? An nur, wenn die letzte Zeile des Rechts in `ticket_rechte` genau `an` sagt. Ohne Zeile, bei einem
    unbekannten Recht, einem anderen Wert oder einer unlesbaren Tabelle aus (fail-closed für eine Befugnis)."""
    if recht not in SCHALTBAR:
        return False
    try:
        zeile = db.execute("SELECT stand FROM ticket_rechte WHERE recht = ? ORDER BY rowid DESC LIMIT 1", (recht,)).fetchone()
        return zeile is not None and zeile["stand"] == RECHT_AN
    except (sqlite3.Error, IndexError, KeyError, TypeError):
        return False


def _recht_pruefen(db, recht):
    """Die erste Prüfung jedes Ticketwerkzeugs nach der Identität: Ist das Recht aus, verweigert es `ticket_recht_aus`, vor jeder Prüfung des Verbs."""
    if not recht_an(db, recht):
        raise kern.Verweigert("ticket_recht_aus", recht=recht, ersatz=RECHT_ERSATZ)


def _werkzeug(recht, verb, kennung, *argumente):
    """Der eine Weg der Ticketwerkzeuge: Identität, dann das Recht, dann das Verb mit seinen Prüfungen, alles in einer Transaktion. Der Nachweis nennt den Weg
    über das Werkzeug und das Recht; den Schritt selbst weist das Verb nach (`tickets.schritt`)."""
    m = kern.modell()
    kern.ich(m)  # ohne bekannte Identität `unbekannte_identitaet`, wie an jedem Werkzeug
    with kern.transaktion() as db:
        _recht_pruefen(db, recht)
        ticket = verb(db, kennung, *argumente, m)
        kern.nachweis("tickets.werkzeug", {"recht": recht, "id": ticket["id"], "story": ticket["story"], "status": ticket["status"]}, db=db)
    return {**ticket, "recht": recht}


@kern.werkzeug("Ticket beginnen (P3.3): nur der Bearbeiter nach den Daten, an einem offenen Ticket. Ein Ticket aus der Erkennung (S-576) nur mit kosten in EUR "
               "bis zur Schwelle B (kosten_ungueltig, schwelle_b_fehlt, kosten_ueber_b). Verweigert ticket_recht_aus, solange der Gründer das Recht "
               "beginnen nicht eingeschaltet hat.")
@detail.ohne_zitat
def ticket_beginnen(ticket_id: str, kosten: str = ""):
    # S-576 Nachbesserung (Befund 1): Der Weg über das Werkzeug reicht die Kosten an `beginnen` durch (E2); ohne Angabe prüft `_kosten_pruefen` wie bisher.
    return _werkzeug("beginnen", lambda db, kennung, m: beginnen(db, kennung, m, kosten=kosten), ticket_id)


@kern.werkzeug("Lösung eines begonnenen Tickets melden (P3.3): nur der Bearbeiter, mit dem Weg der Lösung, erst wenn die Change-Klasse sie zulässt. Geschlossen ist "
               "damit nichts. Verweigert ticket_recht_aus, solange das Recht loesen aus ist.")
@detail.ohne_zitat
def ticket_loesen(ticket_id: str, loesung: str):
    return _werkzeug("loesen", loesen, ticket_id, loesung)


@kern.werkzeug("Ticket ablehnen mit Grund: der Bearbeiter an einem ungelösten, ein gehaltenes der, den die Plattform nennt, nach Runde 4 nur der E-PO (P3.12). "
               "Der Weg führt zurück in die Planung. Verweigert ticket_recht_aus, solange das Recht ablehnen aus ist.")
@detail.ohne_zitat
def ticket_ablehnen(ticket_id: str, grund: str):
    return _werkzeug("ablehnen", ablehnen, ticket_id, grund)


@kern.werkzeug("Gelöstes Ticket wieder öffnen (P3.10): nur der T-PO des anfragenden Teams, mit dem konkret verfehlten Kriterium des Tickets und Text. Verweigert "
               "ticket_recht_aus, solange das Recht wieder_oeffnen aus ist.")
@detail.ohne_zitat
def ticket_wieder_oeffnen(ticket_id: str, kriterium: str, text: str):
    return _werkzeug("wieder_oeffnen", wieder_oeffnen, ticket_id, kriterium, text)


@kern.werkzeug("Gelöstes Ticket schließen (P3.10, T-64): nur der T-PO des anfragenden Teams, nie der Bearbeiter, und erst wenn der neue Abgleich die Lücke nicht mehr "
               "findet. Verweigert ticket_recht_aus, solange das Recht schliessen aus ist.")
def ticket_schliessen(ticket_id: str):
    return _werkzeug("schliessen", schliessen, ticket_id)


@kern.werkzeug("Ungelöstes Ticket beenden, dessen Lücke der neue Abgleich nicht mehr findet: wer schließen darf, mit Grund. Verweigert ticket_recht_aus, solange "
               "das Recht entfallen aus ist.")
@detail.ohne_zitat
def ticket_entfallen(ticket_id: str, grund: str):
    return _werkzeug("entfallen", entfallen, ticket_id, grund)


# An der Plattform bus (wie `retro.WERKZEUGE`): Bearbeiter, T-PO und E-PO haben sie in jedem Profil. Die Namen stehen in model/werkzeug_positivliste.json.
WERKZEUGE = [ticket_beginnen, ticket_loesen, ticket_ablehnen, ticket_wieder_oeffnen, ticket_schliessen, ticket_entfallen]


def _schalten(mensch, recht, grund, stand):
    """Eine Entscheidung des Gründers über ein Recht. Erst der Weg (`nur_gruender_terminal`: nie Architekt, Dauerauftrag, Vollmacht, Stab-Sitzung, Lauf oder
    Agent), dann der Mensch, dann Recht und Grund. Der Grund steht nur in der Tabelle, die Kette trägt sha256."""
    import planung
    art = "ticket.einschalten" if stand == RECHT_AN else "ticket.ausschalten"
    handlung_weg.nur_gruender_terminal(mensch, art)
    akteur = kern.mensch_pruefen(mensch)
    if recht not in SCHALTBAR:
        raise kern.Verweigert("recht_unbekannt", recht=str(recht or ""), erwartet=list(SCHALTBAR))
    kern.pflicht(grund=grund)
    if len(grund) > planung.GO_TEXT_MAX:
        raise kern.Verweigert("text_zu_lang:grund", hoechstens=planung.GO_TEXT_MAX)
    with kern.transaktion() as db:
        kennung = kern.neue_id(db, "TKR")
        db.execute("INSERT INTO ticket_rechte (id, recht, stand, grund, mensch, ts) VALUES (?, ?, ?, ?, ?, ?)", (kennung, recht, stand, grund, mensch, kern.jetzt_iso()))
        kern.nachweis(art, {"id": kennung, "recht": recht, "stand": stand, "grund_sha256": hashlib.sha256(grund.encode("utf-8")).hexdigest()}, akteur=akteur, db=db)
    return {"id": kennung, "recht": recht, "stand": stand}


@kern.antwortet
def einschalten_mensch(mensch, recht, grund):
    """`./firma ticket einschalten --recht <name> --grund …`: nur der Gründer im eigenen Terminal. Danach geht das Werkzeug des Verbs, mit dessen Prüfungen."""
    return _schalten(mensch, recht, grund, RECHT_AN)


@kern.antwortet
def ausschalten_mensch(mensch, recht, grund):
    """`./firma ticket ausschalten --recht <name> --grund …`, derselbe Weg. Danach verweigert das Werkzeug wieder `ticket_recht_aus`."""
    return _schalten(mensch, recht, grund, RECHT_AUS)
