"""S-1506 (F-329): das Freigabe-Tor für Antworten an Externe, die eine Stelle hinaus. Entscheidung: internes Dokument.

Ein Antwortentwurf liegt am Anfrageticket: zu vertraulichen Tickets nur von Q3 (`anfrage_vertraulich`), sonst von Q7 oder, bei zugewiesener Beratung, von Q8.
Hinaus geht er nur, wenn der Gründer im eigenen Terminal die Prüfsumme über genau diesen Entwurf (Text) und den Empfängerbezug am Ticket freigegeben hat. Kein
Agent, keine Stab-Sitzung, nicht der Weg des Architekten (auch nicht mit Vollmacht) und kein Ablauf ohne Terminal gibt frei; Zeit allein ändert nichts.
`senden` prüft alles neu und ruft `versenden` höchstens einmal je Freigabe. Dieses Modul öffnet keine Netzverbindung; ein Transport ist nicht gebaut, und der
Schalter `versand` (S-1554) ist aus ausgeliefert. Checked by: tests/test_antwort_tor.py, tests/test_anfrage_schalter.py."""
import email.utils
import hashlib
import os
import re

import anfrage_eingang
import anfrage_schalter
import anfrage_vertraulich
import detail
import kern
import sicherung
import tickets

ANNAHME_TEAM, BERATUNG_TEAM = "Q7", "Q8"
ANFRAGE_TEAMS = (ANNAHME_TEAM, BERATUNG_TEAM, anfrage_vertraulich.TEAM)  # wer Kundenkontakt nur als Antwort auf eine Anfrage hat
TICKET = re.compile(r"(?<![A-Za-z0-9])TK-[0-9]+", re.IGNORECASE)


def _summe(daten):
    return hashlib.sha256(kern.json_text(daten).encode("utf-8")).hexdigest()


def _vertraulich(db, kennung):
    if db.execute("SELECT 1 FROM anfrage_vertraulich WHERE ticket = ?", (kennung,)).fetchone():
        return True
    zeile = db.execute("SELECT klasse FROM anfrage_klassen WHERE ticket = ?", (kennung,)).fetchone()
    if zeile is not None and zeile["klasse"] == anfrage_vertraulich.KLASSE:
        return True
    return bool(db.execute("SELECT 1 FROM anfrage_tickets WHERE id = ?", (kennung,)).fetchone()) and anfrage_eingang.zurueckgehalten(kennung)


def _teams(wer, m):
    """Q7 und Q8, in denen `wer` T-PO oder Umsetzung ist."""
    return [t for t in (ANNAHME_TEAM, BERATUNG_TEAM) if wer == (m["teams"].get(t) or {}).get("po_agent") or kern.ist_ut(wer, t, m)]


def _ablegen(ticket_id, text, wer, teams):
    with kern.transaktion() as db:
        ticket = tickets.anfrage_lesen(db, ticket_id)
        kennung = ticket["id"]
        if _vertraulich(db, kennung):  # noch einmal unter der Sperre: Eine Klassifikation kann dazwischen gekommen sein
            raise kern.Verweigert("anfrage_entwurf_nur_q3", team=anfrage_vertraulich.TEAM)
        klasse = db.execute("SELECT zugewiesen FROM anfrage_klassen WHERE ticket = ?", (kennung,)).fetchone()
        if klasse is None:  # erst die Triage sagt, ob das Ticket vertraulich ist; vorher entwirft niemand
            raise kern.Verweigert("anfrage_nicht_klassifiziert", ticket=kennung)
        if ANNAHME_TEAM not in teams and klasse["zugewiesen"] != BERATUNG_TEAM:
            raise kern.Verweigert("anfrage_nicht_zugewiesen", ticket=kennung)
        if ticket["geschlossen"]:
            raise kern.Verweigert("anfrage_ticket_beendet", ticket=kennung)
        text = sicherung.bereinigen(text.strip())
        if not text:
            raise kern.Verweigert("pflichtfeld_leer:text")
        if len(text) > anfrage_vertraulich.ENTWURF_MAX:
            raise kern.Verweigert("text_zu_lang:text", hoechstens=anfrage_vertraulich.ENTWURF_MAX)
        arten = sicherung.scan(kern.json_text({"text": text}).encode("utf-8"))
        if arten:
            raise kern.Verweigert("anfrage_entwurf_befund", arten=arten)
        nr = db.execute("SELECT COUNT(*) FROM anfrage_entwuerfe WHERE ticket = ?", (kennung,)).fetchone()[0] + 1
        sha = anfrage_vertraulich._summe(text)
        db.execute("INSERT INTO anfrage_entwuerfe (ticket, nr, sha256, von, ts) VALUES (?, ?, ?, ?, ?)", (kennung, nr, sha, wer, kern.jetzt_iso()))
        kern.nachweis("anfrage.entwurf", {"id": kennung, "nr": nr, "sha256": sha}, db=db)
        kern.json_schreiben(anfrage_vertraulich._entwurf_pfad(kennung, nr), {"text": text})
    return {"ticket": kennung, "nr": nr, "gesendet": False}


@kern.werkzeug("Antwortentwurf am Anfrageticket anlegen (S-1501, S-1506). Vertrauliche Tickets: nur Q3, jede andere Rolle anfrage_entwurf_nur_q3. Andere "
               "Tickets: Q7, und Q8 nur bei zugewiesener Beratung, erst nach der Klassifikation. Legt nur den Entwurf an und sendet nichts; hinaus geht er nur "
               "nach Freigabe des Gründers in seinem Terminal. Ohne Zusage.")
@detail.ohne_zitat
def anfrage_entwurf_anlegen(ticket_id: str, text: str):
    m = kern.modell()
    kern.ich(m)  # ohne bekannte Identität `unbekannte_identitaet`
    wer = kern.agent_id()
    teams = _teams(wer, m)
    with kern.lesen() as db:
        vertraulich = _vertraulich(db, str(ticket_id))
    if vertraulich or not teams:  # der Weg von S-1501 mit seinen Weigerungen
        return anfrage_vertraulich.anfrage_entwurf_anlegen.__wrapped__(ticket_id, text)
    return _ablegen(ticket_id, text, wer, teams)


# Ersetzt an der Plattform bus das gleichnamige Werkzeug aus `anfrage_vertraulich`; der Name steht in model/werkzeug_positivliste.json und `detail.NUR_SUMME`.
WERKZEUGE = [anfrage_vertraulich.anfrage_vertraulich_lesen, anfrage_entwurf_anlegen]


def _empfaenger(ticket):
    """Die eine Adresse, an die eine Antwort ginge: beim Issue sein Link, beim Formular das Feld, bei Mail Reply-To, sonst From. Nur für die Plattform."""
    absender = anfrage_eingang.absender_lesen(ticket["id"])["absender"]
    if ticket["kanal"] == "github_issues":
        werte = [absender.get("link")]
    elif ticket["kanal"] == "formular":
        werte = [(absender.get("formular") or {}).get("email")]
    else:
        kopf = absender.get("kopfzeilen") or []
        felder = [w for n, w in kopf if n.lower() == "reply-to"] or [w for n, w in kopf if n.lower() == "from"]
        werte = [adresse for _, adresse in email.utils.getaddresses(felder)]
    werte = sorted({w.strip() for w in werte if isinstance(w, str) and w.strip()})
    if len(werte) != 1:
        raise kern.Verweigert("anfrage_empfaenger_unklar", ticket=ticket["id"])
    return werte[0]


def _stand(db, kennung):
    """Der heutige Stand dessen, was hinausginge: jüngster Entwurf, Empfänger und die Prüfsumme über beides."""
    ticket = tickets.anfrage_lesen(db, kennung)
    kennung = ticket["id"]
    entwurf = anfrage_vertraulich._entwurf(db, kennung)
    if entwurf is None:
        raise kern.Verweigert("anfrage_entwurf_fehlt", ticket=kennung)
    if entwurf["text"] is None:  # Datei fehlt oder passt nicht zur Prüfsumme des Entwurfs
        raise kern.Verweigert("anfrage_text_geaendert", ticket=kennung)
    if _vertraulich(db, kennung):
        m = kern.modell()
        if not anfrage_vertraulich._ist_q3(entwurf["von"], m):  # ein Entwurf von vor der Einstufung geht nicht hinaus
            raise kern.Verweigert("anfrage_entwurf_nur_q3", team=anfrage_vertraulich.TEAM)
    empfaenger = _empfaenger(ticket)
    teile = {"ticket": kennung, "kanal": ticket["kanal"], "bezug": ticket["bezug"], "nr": entwurf["nr"],
             "text_sha256": anfrage_vertraulich._summe(entwurf["text"]), "empfaenger_sha256": _summe({"empfaenger": empfaenger})}
    return {**teile, "text": entwurf["text"], "empfaenger": empfaenger, "von": entwurf["von"], "pruefsumme": _summe(teile)}


def _nur_gruender_freigibt(mensch, handlung):
    """Die Freigabe: Jeder Weg, auf dem nicht der Gründer selbst am Terminal sitzt, hat seine eigene Weigerung; danach gilt `nur_gruender_terminal`."""
    grund = ("anfrage_freigabe_vollmacht" if kern.architekt_auftrag() else "anfrage_freigabe_sitzung" if os.environ.get("COASE_SITZUNG")
             else "anfrage_freigabe_agent" if kern.agent_umgebung_roh() else "anfrage_freigabe_ohne_terminal" if kern.terminal_fehlt() else "")
    if grund:
        raise kern.Verweigert(grund, handlung=handlung)
    return anfrage_eingang._gruender(mensch, handlung)


@kern.antwortet
def antwort_mensch(mensch, kennung):
    """`./firma anfrage antwort TK-n`: zeigt Text, Empfänger und Prüfsumme, nur im Terminal des Gründers."""
    anfrage_eingang._gruender(mensch, "anfrage.antwort")
    with kern.lesen() as db:
        stand = _stand(db, kennung)
    return {n: stand[n] for n in ("ticket", "kanal", "nr", "von", "empfaenger", "text", "pruefsumme")}


@kern.antwortet
def freigeben_mensch(mensch, kennung, summe):
    """`./firma anfrage freigeben TK-n --summe <Prüfsumme>`: die Freigabe genau dieses Standes. Sendet nichts."""
    akteur = _nur_gruender_freigibt(mensch, "anfrage.freigeben")
    kern.pflicht(summe=summe)
    with kern.transaktion() as db:
        stand = _stand(db, kennung)
        if summe != stand["pruefsumme"]:
            raise kern.Verweigert("anfrage_pruefsumme_veraltet", ticket=stand["ticket"], ersatz=f"./firma anfrage antwort {stand['ticket']}")
        if db.execute("SELECT 1 FROM anfrage_freigaben WHERE ticket = ? AND nr = ? AND gesendet != ''", (stand["ticket"], stand["nr"])).fetchone():
            raise kern.Verweigert("anfrage_schon_gesendet", ticket=stand["ticket"])
        db.execute("INSERT OR REPLACE INTO anfrage_freigaben (ticket, nr, pruefsumme, text_sha256, empfaenger_sha256, mensch, ts, gesendet) "
                   "VALUES (?, ?, ?, ?, ?, ?, ?, '')",
                   (stand["ticket"], stand["nr"], summe, stand["text_sha256"], stand["empfaenger_sha256"], mensch, kern.jetzt_iso()))
        kern.nachweis("anfrage.freigegeben", {"id": stand["ticket"], "nr": stand["nr"], "sha256": summe}, akteur=akteur, db=db)
    return {"ticket": stand["ticket"], "nr": stand["nr"], "gesendet": False}


def senden(kennung, versenden):
    """Die eine Stelle hinaus, nur für die Plattform. Ruft `versenden(kanal, empfaenger, text)` erst, wenn der Schalter an ist und die Freigabe zum heutigen
    Stand passt. REFUSED als `kern.Verweigert`. Die Freigabe gilt als verbraucht, bevor `versenden` läuft: Ein Abbruch sendet nie ein zweites Mal."""
    anfrage_schalter.pruefen("versand")
    if kern.agent_umgebung_roh():
        raise kern.Verweigert("anfrage_versand_gesperrt")
    with kern.transaktion() as db:
        ticket = tickets.anfrage_lesen(db, kennung)["id"]
        frei = db.execute("SELECT * FROM anfrage_freigaben WHERE ticket = ? ORDER BY nr DESC LIMIT 1", (ticket,)).fetchone()
        if frei is None:
            raise kern.Verweigert("anfrage_freigabe_fehlt", ticket=ticket)
        if frei["gesendet"] and db.execute("SELECT MAX(nr) FROM anfrage_entwuerfe WHERE ticket = ?", (ticket,)).fetchone()[0] == frei["nr"]:
            raise kern.Verweigert("anfrage_schon_gesendet", ticket=ticket)
        stand = _stand(db, ticket)
        if frei["nr"] != stand["nr"]:  # seit der Freigabe gibt es einen neueren Entwurf
            raise kern.Verweigert("anfrage_pruefsumme_veraltet", ticket=ticket)
        if frei["text_sha256"] != stand["text_sha256"]:
            raise kern.Verweigert("anfrage_text_geaendert", ticket=ticket)
        if frei["empfaenger_sha256"] != stand["empfaenger_sha256"]:
            raise kern.Verweigert("anfrage_empfaenger_geaendert", ticket=ticket)
        if frei["pruefsumme"] != stand["pruefsumme"]:
            raise kern.Verweigert("anfrage_pruefsumme_veraltet", ticket=ticket)
        db.execute("UPDATE anfrage_freigaben SET gesendet = ? WHERE ticket = ? AND nr = ?", (kern.jetzt_iso(), ticket, stand["nr"]))
        kern.nachweis("anfrage.versand", {"id": ticket, "nr": stand["nr"], "sha256": stand["pruefsumme"]}, db=db)
    versenden(stand["kanal"], stand["empfaenger"], stand["text"])
    return {"ticket": ticket, "nr": stand["nr"]}


def aussenschritt_pruefen(db, wirkung, texte, von, eintrag):
    """S-1506: Kein Außenschritt mit Wirkung kundenkontakt zu einem Anfrageticket. Zwei Merkmale, je eines genügt: (1) Zweck, Erwartung oder Paket (`texte`:
    Pfad, Dateinamen, Inhalte) nennen ein Ticket; (2) auch ohne Kennung: Wer ihn angelegt hat (`von`) oder sein Bezug (`eintrag`) gehört zu einem Team, das
    Anfragen bearbeitet."""
    if wirkung != "kundenkontakt":
        return
    ersatz = "Antwortentwurf am Ticket und Freigabe des Gründers"
    for kennung in sorted({k.upper() for t in texte for k in TICKET.findall(t)}):
        if db.execute("SELECT 1 FROM anfrage_tickets WHERE id = ?", (kennung,)).fetchone():
            raise kern.Verweigert("anfrage_aussenschritt_am_tor_vorbei", ticket=kennung, ersatz=ersatz)
    m = kern.modell()
    beteiligt = {eintrag["team"]} | {z["team"] for z in db.execute("SELECT team FROM feature_teams WHERE feature = ?", (eintrag["id"],))}
    for team in ANFRAGE_TEAMS:
        daten = m["teams"].get(team) or {}
        if team in beteiligt or von in (daten.get("po_agent"), daten.get("teamcoach_agent")) or kern.ist_ut(von, team, m):
            raise kern.Verweigert("anfrage_aussenschritt_am_tor_vorbei", team=team, ersatz=ersatz)
