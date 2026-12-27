"""Z-40 k2: Tickets P3. S-569 (T-61 bis T-64). Die Lücken liefert je Test ein eingesetzter Abgleich, die Uhr ist gesetzt; Fristen und Bearbeiter sind Werte der
Fixture, keine Produktionswerte. Nur T-62 geht durch `planung.team_fertig` und trifft dort auch die Prüfung von S-464, sobald sie im Stand liegt."""
import contextlib
import contextvars
import importlib
import io
import json
import os
import sqlite3
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from hilfe import FirmaTest, schreibe_json
from test_handlung_weg import architekt

import backlog
import bus
import cli
import dauerauftrag
import eskalation
import fristuhr
import handlung_weg
import kern
import p2
import p2_halt
import p2_runden
import planung
import profile
import takt
import tickets
import zielphase

BETRIEB = "q2-referent-1"
E_PO = "einheit-a-po"
ORDNER = Path(tickets.__file__).resolve().parent
E_AM = "einheit-a-teamcoach"
START = datetime(2027, 1, 4, 8, 0, tzinfo=timezone.utc)
GEAENDERTE_PFADE = tickets._geaenderte_pfade  # die ausgelieferte Funktion, bevor die Fixture sie ersetzt
SICHERHEIT = {"id": "security-org", "produkt": "organisation", "faehigkeit": "security_review", "pfade": ["plattformen/guard.py"], "quelle": "Fixture"}


class TicketTest(FirmaTest):
    """Story bereit in Phase C, eine Lücke im Abgleich, Werte der Fixture in einer Kopie von tickets.json."""

    def setUp(self):
        super().setUp()
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.echt = json.loads(tickets.DATEI.read_text(encoding="utf-8"))
        self.datei = Path(temp.name) / "tickets.json"
        for ziel, name, wert in ((tickets, "DATEI", self.datei), (tickets, "_abgleich", lambda db, p, s, m: [dict(l) for l in self.luecken]),
                                 (tickets, "_geaenderte_pfade", lambda db, t, m: self.geaendert)):  # S-575: in der Auslieferung None
            flicken = mock.patch.object(ziel, name, wert)
            flicken.start()
            self.addCleanup(flicken.stop)
        self.luecken, self.geaendert = [], []
        self.katalogdatei = Path(temp.name) / "betriebsteam_katalog.json"
        flicken = mock.patch.object(tickets, "KATALOG", self.katalogdatei)  # S-571
        flicken.start()
        self.addCleanup(flicken.stop)
        self.daten()
        # S-570: Erkennung und Rechte aus S-463 und S-464 als Attrappe, damit kein Test am Stand dieser Module hängt
        self.argv, self.darf = {}, set()
        attrappen = {"ausfuehrbarkeit": SimpleNamespace(BEFEHL_FAEHIGKEITEN={"netz": "curl a"}, erkannt=lambda db, s, m: (self.argv, []),
                                                        darf_ausfuehren=lambda a, text, m: (a, text) in self.darf),
                     "storyfelder": SimpleNamespace(umsetzer=lambda s, m: list(m["teams"][s["team"]]["umsetzung"]),
                                                    darf_schreiben=lambda a, sid, pfad, produkte, m: (a, pfad) in self.darf)}
        roh = json.loads(kern.modell_pfad().read_text(encoding="utf-8"))
        roh["platforms"]["fachreviews"] = [SICHERHEIT]
        for team in roh["teams"]:
            team["mandate"] = "mandates/team-muster.md@0.1"
        schreibe_json(kern.modell_pfad(), roh)
        self.sid = self.story_bereit(freigeben=False)
        self.p = self.planung_von(self.sid)["id"]
        for name, modul in attrappen.items():  # erst nach der Fixture: planung prüft mit dem echten Modul, sobald es im Stand liegt
            self.addCleanup(self._modul_zurueck, name, sys.modules.get(name))
            sys.modules[name] = modul
        self.jetzt = kern.jetzt()
        uhr = mock.patch.object(kern, "jetzt", lambda: self.jetzt)
        uhr.start()
        self.addCleanup(uhr.stop)

    @staticmethod
    def _modul_zurueck(name, modul):
        if modul is None:
            sys.modules.pop(name, None)
        else:
            sys.modules[name] = modul

    def daten(self, **mehr):
        schreibe_json(self.datei, {**self.echt, "fristen": {"standard": 10, "normal": 20, "groesser": 30}, "bearbeiter": BETRIEB, **mehr})

    def katalog(self, *eintraege, **mehr):
        schreibe_json(self.katalogdatei, {"version": 1, "hinweis": "Fixture", "eintraege": list(eintraege), **mehr})

    def eintrag(self, **mehr):
        return {"id": "K-1", "leistung": "curl im Profil", "art": "recht", "faehigkeit": "netz", "genehmiger": "gruender", **mehr}

    def luecke(self, faehigkeit="netz", art="recht", bezug="", ausweg="Rechte-Antrag an die Organisation"):
        return {"story": self.sid, "faehigkeit": faehigkeit, "art": art, "ausweg": ausweg, "bezug": bezug}

    def story(self, db):
        return db.execute("SELECT * FROM eintraege WHERE id = ?", (self.sid,)).fetchone()

    def anlegen(self, **luecke):
        with kern.transaktion() as db:
            return tickets.anlegen_intern(db, self.p, self.story(db), self.luecke(**luecke), kern.modell())

    def tun(self, funktion, agent, *argumente):
        with self.als(agent), kern.transaktion() as db:
            return funktion(db, *argumente, kern.modell())

    def weigert(self, grund, funktion, *argumente, **benannt):
        with self.assertRaises(kern.Verweigert) as fehler:
            funktion(*argumente, **benannt)
        self.assertEqual(fehler.exception.grund, grund, fehler.exception.daten)
        return fehler.exception.daten

    def anzahl(self):
        with kern.lesen() as db:
            return db.execute("SELECT COUNT(*) FROM tickets").fetchone()[0]

    def geloest(self):
        self.luecken = [self.luecke()]
        kennung = self.anlegen()
        self.tun(tickets.beginnen, BETRIEB, kennung)
        self.tun(tickets.norm_pruefen, E_AM, kennung, "in_ordnung", "R-1")
        self.tun(tickets.loesen, BETRIEB, kennung, "Recht am Profil ergänzt")
        return kennung

    def vor_team_fertig(self):
        """Alles, was `team_fertig` sonst verlangt."""
        self.traeger_nachtragen(self.p, team="A1")
        termin = self.sitzung_einig(self.p)
        with kern.lesen() as db:
            sprints = [s["id"] for s in planung._sprints(db, self.p, "A1") if s["schaetzung_h"] is None]
        with self.als("a1-po"):
            for sprint in sprints:
                self.ok(planung.sprint_schaetzen(sprint, 1.0, termin))

    def team_fertig(self):
        with self.als("a1-po"):
            return planung.team_fertig(self.p, "A1")


# --- S-569 -----------------------------------------------------------------------

class T61Uhr(TicketTest):
    def faellig(self, *gegenstaende, gemeldet=(), frist=30):
        with kern.lesen() as db:
            return tickets.eskalation_faellig(db, [(g, START.isoformat(), frist) for g in gegenstaende], gemeldet, self.jetzt)

    def test_t61_uhr_haelt_bei_offenem_ticket_und_laeuft_danach_weiter(self):
        self.jetzt = START + timedelta(minutes=10)
        kennung = self.geloest()
        self.jetzt = START + timedelta(minutes=500)
        barriere = f"{self.p}:A1"
        with kern.lesen() as db:
            self.assertEqual(tickets.ticket_haelt(db, barriere), [kennung])
            self.assertEqual(tickets.verstrichen(START.isoformat(), self.jetzt, tickets.haltezeiten(db, barriere)), 10)
        self.assertEqual(self.faellig(barriere, self.sid, self.p), [])
        self.luecken = []
        self.tun(tickets.schliessen, "a1-po", kennung)
        self.jetzt += timedelta(minutes=19)
        self.assertEqual(self.faellig(barriere), [], "29 Minuten")
        self.jetzt += timedelta(minutes=1)
        self.assertEqual(self.faellig(barriere), [barriere])

    def test_t61_je_gegenstand_hoechstens_eine_eskalation(self):
        self.jetzt = START + timedelta(minutes=31)
        self.assertEqual(self.faellig(self.p, self.sid, self.p, self.sid), [self.p, self.sid])
        self.assertEqual(self.faellig(self.p, self.sid, gemeldet={self.p}), [self.sid])
        self.assertEqual(self.faellig(self.p, frist=None), [], "ohne Frist keine Eskalation")

    def test_t61_negativ_ticket_einer_anderen_story_oder_eines_anderen_teams_haelt_nicht(self):
        self.anlegen()
        with kern.lesen() as db:
            for gegenstand in ("S-999", "PL-999", f"{self.p}:Q1"):
                self.assertEqual(tickets.ticket_haelt(db, gegenstand), [])

    def test_t61_ueberlappende_haltezeiten_zaehlen_einmal(self):
        def bei(minuten):
            return (START + timedelta(minutes=minuten)).isoformat()
        halte = [(bei(10), bei(30)), (bei(20), bei(40)), (bei(-20), bei(5)), (bei(90), "")]
        self.assertEqual(tickets.verstrichen(bei(0), START + timedelta(minutes=100), halte), 55)
        self.assertEqual(tickets.verstrichen(bei(0), START + timedelta(minutes=100), []), 100)

    def test_t61_barriere_ruht_bei_offenem_ticket_der_saeumigen(self):
        m = kern.modell()
        self.jetzt = START + timedelta(minutes=10)

        def minuten(ebene, saeumig):
            with kern.lesen() as db:
                return tickets.barriere_min(db, self.p, ebene, saeumig, START.isoformat(), self.jetzt, m)
        kennung = self.geloest()
        self.jetzt = START + timedelta(minutes=500)
        self.assertEqual([minuten("team", ["A1"]), minuten("team", ["Q1", "A1"]), minuten("einheit", ["A"])], [None] * 3)
        self.assertEqual([minuten("team", ["Q1"]), minuten("einheit", ["Q"])], [500, 500])
        self.luecken = []
        self.tun(tickets.schliessen, "a1-po", kennung)
        self.jetzt += timedelta(minutes=5)
        self.assertEqual([minuten("team", ["A1"]), minuten("einheit", ["A"])], [15, 15])

    def test_t61_die_barriere_aus_s564_haelt_sobald_sie_im_stand_liegt(self):
        if not (ORDNER / "p2.py").exists():
            return self.assertFalse(hasattr(planung, "p2"))
        import p2
        kennung, m = self.geloest(), kern.modell()
        with mock.patch.object(p2, "gilt", lambda db, plan: True), kern.transaktion() as db:  # den Schalter setzt der Gründer
            db.execute("DELETE FROM planung_fertig WHERE planung = ? AND ebene = ?", (self.p, p2.MARKE["team"]))
            p2.fristen(db, m, START)
            self.jetzt = START + timedelta(minutes=999)
            db.execute("UPDATE p2_barrieren SET beginn = ?, erinnert = '', eskaliert = ''", (START.isoformat(),))
            db.execute("UPDATE tickets SET erstellt = ?", (START.isoformat(),))
            self.assertEqual(p2.fristen(db, m, self.jetzt), [], "das Ticket hält die Barriere")
            db.execute("UPDATE tickets SET status = 'geschlossen', geschlossen = ? WHERE id = ?", (self.jetzt.isoformat(), kennung))
            self.assertEqual(p2.fristen(db, m, self.jetzt), [], "die Haltezeit zählt nicht")
            self.assertTrue(p2.fristen(db, m, self.jetzt + timedelta(minutes=999)))


class T62TeamFertig(TicketTest):
    def setUp(self):
        super().setUp()
        self.vor_team_fertig()

    def test_t62_luecke_ohne_ticket_verweigert_mit_ticket_nicht(self):
        self.luecken = [self.luecke()]
        antwort = self.nein(self.team_fertig(), "voraussetzung_offen")
        self.assertEqual([(l["story"], l["faehigkeit"]) for l in antwort["daten"]["luecken"]], [(self.sid, "netz")])
        self.anlegen()
        self.ok(self.team_fertig())

    def test_t62_luecke_mit_ausweg_nach_s464_oder_ohne_ticketausweg_verweigert_nicht(self):
        self.luecken = [self.luecke(bezug="AS-1"), self.luecke("pfad:x", bezug="rolle:a1-autor-2"), self.luecke("identitaet", "identitaet"),
                        self.luecke("schluessel", "schluessel"), self.luecke("fachreview_go", "fachreview")]
        self.ok(self.team_fertig())

    def test_t62_negativ_geschlossenes_ticket_und_ticket_einer_anderen_luecke_zaehlen_nicht(self):
        kennung = self.geloest()
        self.luecken = []
        self.tun(tickets.schliessen, "a1-po", kennung)
        self.anlegen(faehigkeit="datei_kopieren")
        self.luecken = [self.luecke()]
        self.nein(self.team_fertig(), "voraussetzung_offen")

    def test_t62_laufende_planung_aus_dem_bestand_bleibt_lauffaehig(self):
        self.luecken = [self.luecke()]
        with kern.transaktion() as db:
            db.execute("UPDATE planungen SET tickets = 'alt'")
        self.ok(self.team_fertig())

    def test_t62_unbekannter_schalterwert_gilt_als_pflicht(self):
        self.luecken = [self.luecke()]
        with kern.transaktion() as db:
            db.execute("UPDATE planungen SET tickets = ''")
        self.nein(self.team_fertig(), "voraussetzung_offen")

    def test_t62_negativ_abgleich_nicht_vorhanden_sperrt(self):
        with kern.transaktion() as db:
            if "ausfuehrbarkeit" not in {z["name"] for z in db.execute("PRAGMA table_info(planungen)")}:  # die Spalte bringt S-464
                db.execute("ALTER TABLE planungen ADD COLUMN ausfuehrbarkeit TEXT NOT NULL DEFAULT 'pflicht'")
        with mock.patch.object(tickets, "_abgleich", lambda *a: None), kern.lesen() as db:
            self.weigert("abgleich_fehlt", tickets.pruefen, db, self.p, kern.modell(), "A1")

    def test_t62_mit_s464_zaehlt_ein_offenes_ticket_als_ausweg(self):
        """Mit dem echten Modul, sobald es im Stand liegt: Das Ticket ist dort ein Ausweg, und `pruefen` verweigert die Lücke nicht mehr."""
        if not (ORDNER / "ausfuehrbarkeit.py").exists():
            return self.assertFalse(hasattr(planung, "ausfuehrbarkeit"))
        echt = planung.ausfuehrbarkeit
        roh = self.luecke()

        def abgleich(db, planung_id, story, m):
            return [{**roh, "bezug": echt._ausweg(db, planung_id, story, roh)}]
        with mock.patch.object(echt, "abgleich", abgleich):
            self.luecken = [roh]
            antwort = self.nein(self.team_fertig(), "voraussetzung_offen")
            self.assertEqual(antwort["daten"]["zeitpunkt"], "team_fertig")
            kennung = self.anlegen()
            with kern.lesen() as db:
                self.assertEqual(echt._ausweg(db, self.p, self.story(db), roh), kennung)
                self.assertEqual(echt._ausweg(db, self.p, self.story(db), self.luecke("terminal_mensch", "sperre")), "")
                self.weigert("voraussetzung_offen", echt.pruefen, db, self.p, "planfreigabe", kern.modell(), "A1")
            self.ok(self.team_fertig())


class Migration(FirmaTest):
    def test_bestand_alt_neue_planung_pflicht_und_idempotent(self):
        db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        db.row_factory = sqlite3.Row
        db.execute("CREATE TABLE planungen (id TEXT PRIMARY KEY)")
        db.execute("INSERT INTO planungen (id) VALUES ('PL-1')")
        with mock.patch.object(kern, "_schritt_tabellen", lambda db, neu: None):
            for _ in range(2):
                kern._schritt_tickets(db, set())
                db.execute("INSERT OR IGNORE INTO planungen (id) VALUES ('PL-2')")
        self.assertEqual({z["id"]: z["tickets"] for z in db.execute("SELECT * FROM planungen")}, {"PL-1": "alt", "PL-2": "pflicht"})


class T63Pflichtfelder(TicketTest):
    def test_t63_ticket_traegt_bearbeiter_frist_und_klasse(self):
        self.jetzt = START
        kennung = self.anlegen()
        with kern.lesen() as db:
            ticket = tickets.lesen(db, kennung)
        self.assertEqual((ticket["bearbeiter"], ticket["frist"], ticket["klasse"], ticket["status"], ticket["runde"]), (BETRIEB, "20", "normal", "offen", 1))
        self.assertEqual(ticket["faellig"], (START + timedelta(minutes=20)).isoformat(timespec="seconds"))
        self.assertEqual((ticket["kriterium"], ticket["anfragend"], ticket["planung"], ticket["vor"]), (f"{self.sid}:netz", "a1-po", self.p, "planfreigabe"))
        with kern.lesen() as db:
            an = [z["an"] for z in db.execute("SELECT an FROM nachrichten WHERE inhalt LIKE ? AND code = 'auftrag_an'", (f"Ticket {kennung} %",))]
        self.assertEqual(an, [BETRIEB])

    def test_t63_negativ_ohne_bearbeiter(self):
        for wert in ("", "gibt-es-nicht", "a1-po"):
            self.daten(bearbeiter=wert)
            self.weigert("ticket_ohne_bearbeiter", self.anlegen)
        self.assertEqual(self.anzahl(), 0)

    def test_t63_negativ_betriebsteam_ohne_sein_mandat_ist_kein_bearbeiter(self):
        self.daten(betriebsteam={"team": "Q2", "mandat": "mandates/q3-plattform.md@0.3"})
        self.weigert("ticket_ohne_bearbeiter", self.anlegen)
        self.daten(betriebsteam={"team": "Q2", "mandat": "mandates/team-muster.md@0.1"})
        self.assertTrue(self.anlegen())

    def test_t63_negativ_ohne_frist(self):
        self.daten(fristen={"standard": 10, "normal": None, "groesser": 30})
        self.weigert("ticket_ohne_frist", self.anlegen)
        self.assertTrue(self.anlegen(faehigkeit="pruefung:p", art="pruefbefehl"))

    def test_t63_negativ_ohne_klasse(self):
        with mock.patch.object(tickets, "klasse", lambda *a: ""):
            self.weigert("ticket_ohne_klasse", self.anlegen)

    def test_t63_negativ_die_datenbank_nimmt_kein_ticket_ohne_bearbeiter_frist_oder_klasse(self):
        kennung = self.anlegen()
        for feld in ("bearbeiter", "frist", "faellig", "klasse"):
            with self.assertRaises(sqlite3.IntegrityError), kern.transaktion() as db:
                db.execute(f"UPDATE tickets SET {feld} = '' WHERE id = ?", (kennung,))

    def test_t63_ausgeliefert_ist_kein_wert_gesetzt(self):
        schreibe_json(self.datei, self.echt)
        self.assertEqual((set(self.echt["fristen"].values()), self.echt["bearbeiter"], self.echt["schliessen_nach_frist"]), ({None}, "", None))
        self.weigert("ticket_ohne_bearbeiter", self.anlegen)

    def test_t63_negativ_fremde_form_der_daten(self):
        for mehr in ({"schliessen_nach_frist": 60}, {"fristen": {"standard": 1, "normal": 1}}, {"fristen": {"standard": True, "normal": 1, "groesser": 1}},
                     {"fristen": {"standard": 0, "normal": 1, "groesser": 1}}, {"bearbeiter": None}, {"mehr": 1}, {"version": 2}):
            self.daten(**mehr)
            self.weigert("tickets_ungueltig", self.anlegen)

    def test_t63_klasse_groesser_wo_sie_es_sein_muss(self):
        m = kern.modell()
        normal = self.luecke()
        self.assertEqual(tickets.klasse(normal, ["docs/a.md"], ["A1"], m), "normal")
        for pfade in (None, [""], ["model/platforms.yaml"], ["Model/Platforms.yaml"], ["model/pruefumgebung-3.14.txt"], ["model/blueprints/x.yaml"], ["model"], ["model/"],
                      ["plattformen/guard.py"], ["organisation/plattformen/guard.py"], ["organisation"], ["plattformen"], ["plattformen/*"], ["plattformen/"], ["docs/../model/platforms.yaml"],
                      ["/etc/x"], ["~/x"], ["./"], ["mandates/q3-plattform.md"]):
            self.assertEqual(tickets.klasse(normal, pfade, ["A1"], m), "groesser", pfade)
        for art in ("identitaet", "schluessel", "sperre", "pruefbefehl", "unbekannt", ""):
            self.assertEqual(tickets.klasse(self.luecke(art=art), [], ["A1"], m), "groesser", art)
        self.assertEqual(tickets.klasse(normal, [], ["A1", "Q1"], m), "groesser")
        self.assertEqual(tickets.klasse(normal, [], [], m), "groesser")
        ohne_regel = {**m, "platforms": {**m["platforms"], "fachreviews": []}}
        self.assertEqual(tickets.klasse(normal, ["docs/a.md"], ["A1"], ohne_regel), "groesser")

    def test_t63_idempotent_und_unnoetig(self):
        self.assertEqual(self.anlegen(), self.anlegen())
        self.assertEqual(self.anzahl(), 1)
        self.weigert("ticket_unnoetig", self.anlegen, faehigkeit="schluessel", art="schluessel")
        self.weigert("ticket_unnoetig", self.anlegen, faehigkeit="terminal_mensch", art="sperre")
        with kern.transaktion() as db:
            db.execute("UPDATE eintraege SET team = 'Q99' WHERE id = ?", (self.sid,))
        self.weigert("empfaenger_unbekannt", self.anlegen, faehigkeit="datei_kopieren")

    def test_t63_kein_werkzeug_fuer_tickets(self):
        namen = {f.werkzeug["name"] for f in backlog.WERKZEUGE}
        self.assertEqual({n for n in namen if "ticket" in n}, set())
        self.assertFalse(any("ticket" in n for p in profile.PROFILE.values() for teil in ("eingebaut", "bash", "plattformen") for n in p.get(teil) or ()))


class T64Schliessen(TicketTest):
    def test_t64_schliessen_erst_nach_neuem_abgleich_ohne_luecke(self):
        kennung = self.geloest()
        self.weigert("erwartet_fehlt", self.tun, tickets.schliessen, "a1-po", kennung)
        with kern.lesen() as db:
            self.assertEqual(tickets.lesen(db, kennung)["status"], "geloest")
        self.luecken = [self.luecke("andere")]
        self.assertEqual(self.tun(tickets.schliessen, "a1-po", kennung)["status"], "geschlossen")

    def test_t64_negativ_ohne_abgleich_schliesst_niemand(self):
        kennung = self.geloest()
        with mock.patch.object(tickets, "_abgleich", lambda *a: None):
            self.weigert("erwartet_fehlt", self.tun, tickets.schliessen, "a1-po", kennung)

    def test_t64_negativ_nur_der_t_po_des_anfragenden_teams(self):
        kennung = self.geloest()
        self.luecken = []
        for agent in (BETRIEB, "q1-po", "a1-teamcoach", "einheit-a-po", "unternehmensarchitekt", kern.STAB_AGENT):
            self.weigert("nur_anfragend", self.tun, tickets.schliessen, agent, kennung)

    def test_t64_negativ_bearbeiter_schliesst_auch_als_anfragender_nicht(self):
        kennung = self.geloest()
        self.luecken = []
        with kern.transaktion() as db:
            db.execute("UPDATE tickets SET anfragend = bearbeiter WHERE id = ?", (kennung,))
        self.weigert("bearbeiter_schliesst_nicht", self.tun, tickets.schliessen, BETRIEB, kennung)

    def test_t64_negativ_nicht_geloest(self):
        kennung = self.anlegen()
        self.weigert("status_falsch", self.tun, tickets.schliessen, "a1-po", kennung)
        self.weigert("status_falsch", self.tun, tickets.loesen, BETRIEB, kennung, "ohne Beginn")
        self.weigert("status_falsch", self.tun, tickets.zustand_pruefen, "a1-po", kennung)
        self.weigert("ticket_unbekannt", self.tun, tickets.schliessen, "a1-po", "TK-99")

    def test_t64_negativ_nur_der_bearbeiter_loest_und_nur_solange_er_es_ist(self):
        kennung = self.anlegen()
        self.weigert("nur_bearbeiter", self.tun, tickets.beginnen, "a1-po", kennung)
        self.tun(tickets.beginnen, BETRIEB, kennung)
        self.weigert("pflichtfeld_leer:loesung", self.tun, tickets.loesen, BETRIEB, kennung, " ")
        self.daten(bearbeiter="")
        self.weigert("nur_bearbeiter", self.tun, tickets.loesen, BETRIEB, kennung, "fertig")

    def test_t64_luecke_noch_da_geht_zurueck_als_neue_runde(self):
        kennung = self.geloest()
        ticket = self.tun(tickets.zustand_pruefen, "a1-po", kennung)
        self.assertEqual((ticket["status"], ticket["runde"], ticket["verlauf"][-1]["text"]), ("offen", 2, "erwartet_fehlt"))
        self.tun(tickets.beginnen, BETRIEB, kennung)
        self.weigert("normpruefung_offen", self.tun, tickets.loesen, BETRIEB, kennung, "Befund der alten Runde gilt nicht")
        self.tun(tickets.norm_pruefen, E_AM, kennung, "in_ordnung", "R-1")
        self.tun(tickets.loesen, BETRIEB, kennung, "zweiter Weg")
        self.luecken = []
        self.assertEqual(self.tun(tickets.zustand_pruefen, "a1-po", kennung)["status"], "geloest")

    def test_t64_wieder_oeffnen_nur_mit_dem_verfehlten_kriterium(self):
        kennung = self.geloest()
        self.weigert("kriterium_unbekannt", self.tun, tickets.wieder_oeffnen, "a1-po", kennung, "gefällt nicht", "Text")
        self.weigert("nur_anfragend", self.tun, tickets.wieder_oeffnen, BETRIEB, kennung, f"{self.sid}:netz", "Text")
        ticket = self.tun(tickets.wieder_oeffnen, "a1-po", kennung, f"{self.sid}:netz", "curl weiter verweigert")
        self.assertEqual((ticket["status"], ticket["runde"]), ("offen", 2))

    def test_t64_nach_dem_schliessen_entsteht_fuer_die_luecke_ein_neues_ticket(self):
        kennung = self.geloest()
        self.luecken = []
        self.tun(tickets.schliessen, "a1-po", kennung)
        self.assertNotEqual(self.anlegen(), kennung)
        self.assertEqual(self.anzahl(), 2)
        self.weigert("status_falsch", self.tun, tickets.beginnen, BETRIEB, kennung)


    def auftraege(self, an, code="auftrag_an"):
        with kern.lesen() as db:
            return [z["inhalt"] for z in db.execute("SELECT inhalt FROM nachrichten WHERE an = ? AND code = ? AND inhalt LIKE 'Ticket %' ORDER BY rowid", (an, code))]

    def nachfuehren(self):
        with kern.transaktion() as db:
            return tickets.nachfuehren(db, kern.modell(), self.jetzt)

    def ticket(self, kennung):
        with kern.lesen() as db:
            return tickets.lesen(db, kennung)

    def scheitern(self, kennung):
        """Zurück in die nächste Runde und dort wieder gelöst."""
        self.tun(tickets.zustand_pruefen, "a1-po", kennung)
        self.tun(tickets.beginnen, BETRIEB, kennung)
        self.tun(tickets.norm_pruefen, E_AM, kennung, "in_ordnung", "R-1")
        self.tun(tickets.loesen, BETRIEB, kennung, "weiterer Weg")

    def test_t64_ueberschrittene_frist_geht_einmal_an_bearbeiter_und_t_po(self):
        self.jetzt = START
        kennung = self.anlegen()
        vorher = len(self.auftraege(BETRIEB))
        self.jetzt = START + timedelta(minutes=19)
        self.assertEqual(self.nachfuehren(), [])
        self.jetzt = START + timedelta(minutes=20)
        self.assertEqual(self.nachfuehren(), [(kennung, "faellig")])
        self.assertEqual(self.nachfuehren(), [])
        self.assertEqual((len(self.auftraege(BETRIEB)) - vorher, len(self.auftraege("a1-po"))), (1, 1))
        ticket = self.ticket(kennung)
        self.assertEqual((ticket["runde"], ticket["status"], ticket["verlauf"]), (1, "offen", []), "der Vermerk ist kein Schritt")
        with kern.lesen() as db:
            self.assertEqual(tickets.ticket_haelt(db, self.sid), [kennung])

    def test_t64_neuer_bearbeiter_beginnt_von_vorn_und_kann_schliessen_lassen(self):
        kennung = self.anlegen()
        self.tun(tickets.beginnen, BETRIEB, kennung)
        self.tun(tickets.norm_pruefen, E_AM, kennung, "in_ordnung", "R-1")
        self.daten(bearbeiter="q1-controller-1")
        self.assertEqual(self.nachfuehren(), [(kennung, "neu_zugewiesen")])
        ticket = self.ticket(kennung)
        self.assertEqual((ticket["bearbeiter"], ticket["status"], ticket["runde"], ticket["durchgang"]), ("q1-controller-1", "offen", 1, 2))
        self.assertEqual(len(self.auftraege("q1-controller-1")), 1)
        self.weigert("nur_bearbeiter", self.tun, tickets.beginnen, BETRIEB, kennung)
        self.tun(tickets.beginnen, "q1-controller-1", kennung)
        self.weigert("normpruefung_offen", self.tun, tickets.loesen, "q1-controller-1", kennung, "Befund zum alten Bearbeiter gilt nicht")

    def test_t64_negativ_ohne_gueltigen_bearbeiter_bleibt_das_ticket_wie_es_ist(self):
        kennung = self.anlegen()
        for wert in ("", "gibt-es-nicht", "a1-po"):
            self.daten(bearbeiter=wert)
            self.assertEqual(self.nachfuehren(), [])
        self.assertEqual(self.ticket(kennung)["bearbeiter"], BETRIEB)

    def test_t64_negativ_kein_bearbeiter_aus_dem_team_des_e_am(self):
        """Wie beim Anlegen: Der E-AM könnte den nötigen Befund dann nicht geben."""
        kennung = self.anlegen()
        self.daten(bearbeiter="q1-controller-1")
        echt = tickets._selbes_team
        with mock.patch.object(tickets, "_selbes_team", lambda a, b, m: {a, b} == {E_AM, "q1-controller-1"} or echt(a, b, m)):
            self.assertEqual(self.nachfuehren(), [])
        self.assertEqual(self.ticket(kennung)["bearbeiter"], BETRIEB)

    def test_t64_gehaltenes_ticket_behaelt_den_weg_zurueck_in_die_planung(self):
        """Der alte Bearbeiter handelt nicht mehr, der neue bekommt es nicht: Der neue darf nur ablehnen und erfährt das einmal, wieder bei Ablauf der Frist."""
        neu, echt = "q1-controller-1", tickets._selbes_team
        im_team = mock.patch.object(tickets, "_selbes_team", lambda a, b, m: {a, b} == {E_AM, neu} or echt(a, b, m))
        ohne_e_am = mock.patch.object(tickets, "_e_am", lambda team, m: "")
        for lage, faehigkeit in ((im_team, "netz"), (ohne_e_am, "datei_kopieren")):
            self.daten()
            kennung = self.anlegen(faehigkeit=faehigkeit)
            self.luecken = [self.luecke(faehigkeit=faehigkeit)]
            self.daten(bearbeiter=neu)
            vorher = len(self.auftraege(neu))
            with lage:
                for _ in range(2):
                    self.nachfuehren()
                self.assertEqual(len(self.auftraege(neu)), vorher + 1)
                for wer in (BETRIEB, neu):
                    self.weigert("nur_bearbeiter", self.tun, tickets.beginnen, wer, kennung)
                self.weigert("nur_bearbeiter", self.tun, tickets.ablehnen, BETRIEB, kennung, "nein")
                self.weigert("nur_bearbeiter", self.tun, tickets.ablehnen, "a1-po", kennung, "nein")
                self.weigert("pflichtfeld_leer:grund", self.tun, tickets.ablehnen, neu, kennung, "")
                jetzt, self.jetzt = self.jetzt, self.jetzt + timedelta(days=1)
                self.nachfuehren()
                self.jetzt = jetzt
                self.assertEqual(len(self.auftraege(neu)), vorher + 2)
                self.assertEqual(self.tun(tickets.ablehnen, neu, kennung, "anders planen")["ausgang"], "abgelehnt")

    def gehalten(self, kennung, grund, ablehner, *andere):
        """Das Ticket ist aus `grund` gehalten: Niemand beginnt es, nur `ablehner` lehnt ab und erfährt es einmal."""
        self.luecken = [self.luecke(faehigkeit=self.ticket(kennung)["luecke"])]
        vorher = len(self.auftraege(ablehner))
        for _ in range(2):
            self.nachfuehren()
        self.assertEqual((self.ticket(kennung)["bearbeiter"], self.ticket(kennung)["status"]), (BETRIEB, "offen"))
        self.assertEqual(len(self.auftraege(ablehner)), vorher + 1)
        self.assertIn(f"({grund})", self.auftraege(ablehner)[-1])
        for wer in {BETRIEB, ablehner, *andere}:
            self.weigert("nur_bearbeiter", self.tun, tickets.beginnen, wer, kennung)
        for wer in {BETRIEB, *andere} - {ablehner}:
            self.weigert("nur_bearbeiter", self.tun, tickets.ablehnen, wer, kennung, "nein")
        self.weigert("pflichtfeld_leer:grund", self.tun, tickets.ablehnen, ablehner, kennung, " ")
        self.assertEqual(self.tun(tickets.ablehnen, ablehner, kennung, "anders planen")["ausgang"], "abgelehnt")

    def test_t64_haltegruende_des_bearbeiters_behalten_den_weg_zurueck_in_die_planung(self):
        """Neben der Normprüfung: aus dem Team des T-PO, kein aktiver T-PO."""
        neu, aktiv = "q1-controller-1", tickets._aktiv
        ohne_t_po = mock.patch.object(tickets, "_aktiv", lambda kennung, m: kennung != "a1-po" and aktiv(kennung, m))
        with self.subTest(grund="eigenes_team"):
            kennung = self.anlegen()
            self.daten(bearbeiter="a1-autor-1")
            self.gehalten(kennung, "eigenes_team", "a1-autor-1", "a1-po", E_PO)
        with self.subTest(grund="kein_t_po"), ohne_t_po:
            self.daten()
            kennung = self.anlegen()
            self.daten(bearbeiter=neu)
            self.gehalten(kennung, "kein_t_po", neu, E_PO)

    def test_t64_negativ_gehaltenes_begonnenes_ticket_ohne_luecke_nur_durch_das_change_tor(self):
        neu = "a1-autor-1"
        self.luecken = []
        kennung = self.anlegen()
        self.tun(tickets.beginnen, BETRIEB, kennung)
        self.daten(bearbeiter=neu)
        self.weigert("normpruefung_offen", self.tun, tickets.ablehnen, neu, kennung, "ist weg")
        self.luecken = [self.luecke()]
        self.tun(tickets.ablehnen, neu, kennung, "anders planen")

    def test_t64_negativ_ohne_bearbeiter_oder_beim_t_po_lehnt_niemand_ab_auch_nicht_der_e_po(self):
        kennung = self.anlegen()
        self.luecken = [self.luecke()]
        vorher = len(self.auftraege(E_PO))
        for wert, grund in (("", "kein_bearbeiter"), ("gibt-es-nicht", "kein_bearbeiter"), ("a1-po", "ist_t_po")):
            with self.subTest(wert=wert):
                self.daten(bearbeiter=wert)
                self.assertEqual(self.nachfuehren(), [])
                with kern.lesen() as db:
                    self.assertEqual(tickets._haltegrund(db, tickets.lesen(db, kennung), kern.modell()), grund)
                for wer in (BETRIEB, "a1-po", E_PO):
                    self.weigert("nur_bearbeiter", self.tun, tickets.beginnen, wer, kennung)
                    self.weigert("nur_bearbeiter", self.tun, tickets.ablehnen, wer, kennung, "nein")
        with self.subTest("der Anfragende, sein Team hat einen anderen T-PO"):
            self.daten(bearbeiter="q1-controller-1")
            with kern.transaktion() as db:
                db.execute("UPDATE tickets SET anfragend = 'q1-controller-1' WHERE id = ?", (kennung,))
            aktiv = tickets._aktiv
            with mock.patch.object(tickets, "_aktiv", lambda kennung, m: kennung != "a1-po" and aktiv(kennung, m)):
                self.nachfuehren()
                for wer in (BETRIEB, "q1-controller-1", E_PO):
                    self.weigert("nur_bearbeiter", self.tun, tickets.ablehnen, wer, kennung, "nein")
        self.assertEqual(len(self.auftraege(E_PO)), vorher)

    def test_t64_jede_haltephase_wird_gemeldet(self):
        """Zurück beim alten Bearbeiter endet die Phase; die nächste meldet neu, auch nach der überschrittenen Frist."""
        neu = "a1-autor-1"
        kennung = self.anlegen()
        for phase in range(1, 4):
            self.daten(bearbeiter=neu)
            for _ in range(2):
                self.nachfuehren()
            self.assertEqual(sum("niemand darf" in text for text in self.auftraege(neu)), phase)
            self.daten()
            self.nachfuehren()
            self.weigert("nur_bearbeiter", self.tun, tickets.ablehnen, neu, kennung, "nein")
            if phase == 2:
                self.jetzt += timedelta(days=1)
                self.nachfuehren()

    def test_t64_ein_fehler_an_einem_ticket_haelt_die_anderen_nicht_auf(self):
        kennungen = [self.anlegen(), self.anlegen(faehigkeit="datei_kopieren")]
        echt = tickets.neu_zuweisen

        def stolpert(db, kennung, m):
            if kennung == kennungen[0]:
                raise kern.Verweigert("status_falsch")
            return echt(db, kennung, m)

        self.daten(bearbeiter="q1-controller-1")
        with mock.patch.object(tickets, "neu_zuweisen", stolpert):
            self.weigert("status_falsch", tickets.fristen_takt, kern.modell())
        self.assertEqual([self.ticket(k)["bearbeiter"] for k in kennungen], [BETRIEB, "q1-controller-1"])

    def test_t64_negativ_kaputte_zeiten_halten_weder_takt_noch_andere_tickets_auf(self):
        """Im Betrieb schreibt jede Stelle eine Zeit (NOT NULL). Eine kaputte wirft nicht je Durchgang, und das Ticket verliert seine Frist nicht."""
        kaputt, heil = self.anlegen(), self.anlegen(faehigkeit="datei_kopieren")
        with kern.transaktion() as db:
            db.execute("INSERT INTO ticket_verlauf (ticket, nach, durch, von, text, ts) VALUES (?, 'offen', 'zustand_pruefen', 'planung', '', '')", (kaputt,))
            db.execute("UPDATE tickets SET faellig = 'kaputt' WHERE id = ?", (kaputt,))
        self.assertEqual(tickets.fristen_takt(kern.modell()), [(kaputt, "faellig")])
        self.assertEqual(tickets.fristen_takt(kern.modell()), [], "je Runde einmal")
        self.jetzt += timedelta(days=60)
        self.assertEqual(tickets.fristen_takt(kern.modell()), [(heil, "faellig")])

    def test_t64_runde_4_ohne_e_po_ist_nicht_umgesetzt(self):
        kennung = self.geloest()
        with kern.transaktion() as db:
            for _ in range(3):
                db.execute("INSERT INTO ticket_verlauf (ticket, nach, durch, von, text, ts) VALUES (?, 'offen', 'zustand_pruefen', 'planung', '', '')", (kennung,))
        self.luecken = [self.luecke()]
        with mock.patch.object(tickets, "_e_po", lambda team, m: ""):
            for _ in range(2):
                self.assertEqual(self.tun(tickets.zustand_pruefen, "a1-po", kennung)["gescheitert"], "erwartet_fehlt")
        self.assertEqual([v["durch"] for v in self.ticket(kennung)["vermerke"]].count("gescheitert"), 1)
        with kern.lesen() as db:
            self.assertFalse(tickets.knoten(db, "change", kennung)["erfuellt"])
        self.tun(tickets.zustand_pruefen, "a1-po", kennung)
        self.assertEqual(len(self.auftraege(E_PO, "escalation.raise")), 1)

    def test_t64_neuer_t_po_schliesst_und_der_loesende_bleibt_bearbeiter(self):
        kennung = self.geloest()
        self.luecken = []
        self.daten(bearbeiter="q1-controller-1")
        with kern.transaktion() as db:
            db.execute("UPDATE tickets SET anfragend = 'q1-po' WHERE id = ?", (kennung,))
        self.assertEqual(self.nachfuehren(), [(kennung, "neu_zugewiesen")])
        ticket = self.ticket(kennung)
        self.assertEqual((ticket["bearbeiter"], ticket["anfragend"], ticket["status"], ticket["durchgang"]), (BETRIEB, "a1-po", "geloest", 1))
        self.assertEqual(self.tun(tickets.schliessen, "a1-po", kennung)["ausgang"], "erledigt")

    def test_t64_story_am_ende_beendet_das_ticket(self):
        kennung = self.geloest()
        with kern.transaktion() as db:
            db.execute("UPDATE eintraege SET status = 'verworfen' WHERE id = ?", (self.sid,))
        self.assertEqual(tickets.fristen_takt(kern.modell()), [(kennung, "entfallen")])
        ticket = self.ticket(kennung)
        self.assertEqual((ticket["status"], ticket["ausgang"], bool(ticket["geschlossen"])), ("geschlossen", "entfallen", True))
        self.assertEqual(tickets.fristen_takt(kern.modell()), [])

    def test_t64_der_takt_gleicht_geloeste_tickets_neu_ab(self):
        kennung = self.geloest()
        self.luecken = []
        self.assertEqual(tickets.fristen_takt(kern.modell()), [], "Lücke weg: gelöst bleibt gelöst, geschlossen wird nichts")
        self.assertEqual(self.ticket(kennung)["status"], "geloest")
        self.luecken = [self.luecke()]
        self.assertEqual(tickets.fristen_takt(kern.modell()), [(kennung, "zustand_pruefen")])
        ticket = self.ticket(kennung)
        self.assertEqual((ticket["runde"], ticket["status"] in ("offen", "in_arbeit")), (2, True))
        self.assertEqual(tickets.fristen_takt(kern.modell()), [], "ein offenes Ticket gleicht der Takt nicht ab")

    def test_t64_der_takt_eskaliert_runde_4_nur_einmal(self):
        kennung = self.geloest()
        with kern.transaktion() as db:
            for _ in range(3):
                db.execute("INSERT INTO ticket_verlauf (ticket, nach, durch, von, text, ts) VALUES (?, 'offen', 'zustand_pruefen', 'planung', '', '')", (kennung,))
        self.luecken = [self.luecke()]
        self.assertEqual(tickets.fristen_takt(kern.modell()), [(kennung, "zustand_pruefen")])
        self.assertEqual(tickets.fristen_takt(kern.modell()), [])
        self.assertEqual(len(self.auftraege(E_PO, "escalation.raise")), 1)

    def test_t64_luecke_ohne_loesung_weg_der_t_po_beendet_als_entfallen(self):
        kennung = self.anlegen()
        self.luecken = [self.luecke()]
        self.weigert("erwartet_fehlt", self.tun, tickets.entfallen, "a1-po", kennung, "anders geschnitten")
        self.luecken = []
        self.weigert("nur_anfragend", self.tun, tickets.entfallen, BETRIEB, kennung, "anders geschnitten")
        self.weigert("pflichtfeld_leer:grund", self.tun, tickets.entfallen, "a1-po", kennung, " ")
        self.assertEqual(self.tun(tickets.entfallen, "a1-po", kennung, "anders geschnitten")["ausgang"], "entfallen")

    def test_t64_negativ_ein_begonnenes_ticket_entfaellt_nur_durch_das_tor_der_klasse(self):
        kennung = self.anlegen()
        self.tun(tickets.beginnen, BETRIEB, kennung)
        self.luecken = []
        self.weigert("normpruefung_offen", self.tun, tickets.entfallen, "a1-po", kennung, "ist weg")
        self.tun(tickets.norm_pruefen, E_AM, kennung, "in_ordnung", "R-1")
        self.assertEqual(self.tun(tickets.entfallen, "a1-po", kennung, "ist weg")["ausgang"], "entfallen")

    def test_t64_ablehnen_gibt_die_luecke_zurueck(self):
        kennung = self.anlegen()
        self.weigert("nur_bearbeiter", self.tun, tickets.ablehnen, "a1-po", kennung, "nein")
        self.weigert("pflichtfeld_leer:grund", self.tun, tickets.ablehnen, BETRIEB, kennung, "")
        self.assertEqual(self.tun(tickets.ablehnen, BETRIEB, kennung, "nicht umsetzbar")["ausgang"], "abgelehnt")
        with kern.lesen() as db:
            self.assertEqual((tickets.fuer_luecke(db, self.p, self.sid, self.luecke()), tickets.ticket_haelt(db, self.sid)), ("", []))
        geloest = self.geloest()
        self.weigert("status_falsch", self.tun, tickets.ablehnen, BETRIEB, geloest, "nach der Lösung")

    def test_t64_negativ_begonnen_und_luecke_weg_ablehnen_nur_durch_das_tor(self):
        kennung = self.anlegen()
        self.tun(tickets.beginnen, BETRIEB, kennung)
        self.luecken = []
        self.weigert("normpruefung_offen", self.tun, tickets.ablehnen, BETRIEB, kennung, "doch nicht")
        self.assertEqual(self.ticket(kennung)["status"], "in_arbeit")
        self.tun(tickets.norm_pruefen, E_AM, kennung, "in_ordnung", "R-1")
        self.assertEqual(self.tun(tickets.ablehnen, BETRIEB, kennung, "doch nicht")["ausgang"], "abgelehnt")

    def test_t64_begonnen_und_luecke_noch_da_ablehnen_geht(self):
        kennung = self.anlegen()
        self.luecken = [self.luecke()]
        self.tun(tickets.beginnen, BETRIEB, kennung)
        self.assertEqual(self.tun(tickets.ablehnen, BETRIEB, kennung, "nicht umsetzbar")["ausgang"], "abgelehnt")

    def test_t64_negativ_story_am_ende_beendet_kein_begonnenes_ohne_tor(self):
        kennung = self.anlegen()
        self.tun(tickets.beginnen, BETRIEB, kennung)
        self.luecken = []
        with kern.transaktion() as db:
            db.execute("UPDATE eintraege SET status = 'verworfen' WHERE id = ?", (self.sid,))
        self.assertEqual(tickets.fristen_takt(kern.modell()), [])
        self.assertEqual(self.ticket(kennung)["status"], "in_arbeit")
        self.tun(tickets.norm_pruefen, E_AM, kennung, "in_ordnung", "R-1")
        self.assertEqual(tickets.fristen_takt(kern.modell()), [(kennung, "entfallen")])

    def test_t64_ueberfaellig_ohne_empfaenger_wird_spaeter_gemeldet(self):
        self.jetzt = START
        kennung = self.anlegen()
        self.jetzt = START + timedelta(minutes=20)
        with mock.patch.object(tickets, "_auftrag", lambda *a: False):
            self.assertEqual(self.nachfuehren(), [])
        self.assertEqual(self.nachfuehren(), [(kennung, "faellig")])

    def test_t64_runde_3_mit_impuls_runde_4_anders_danach_eskalation_an_den_e_po(self):
        kennung = self.geloest()
        self.scheitern(kennung)
        self.assertEqual((self.auftraege(E_PO), self.auftraege(E_AM)), ([], []))
        self.scheitern(kennung)
        self.assertEqual((len(self.auftraege(E_PO)), len(self.auftraege(E_AM))), (1, 1))
        self.assertNotIn("andere Systematik", self.auftraege(BETRIEB)[-1])
        self.scheitern(kennung)
        self.assertIn("andere Systematik", self.auftraege(BETRIEB)[-1])
        self.weigert("nur_bearbeiter", self.tun, tickets.ablehnen, E_PO, kennung, "vor der Eskalation")
        for _ in range(2):
            ticket = self.tun(tickets.zustand_pruefen, "a1-po", kennung)
            self.assertEqual((ticket["status"], ticket["runde"], ticket["gescheitert"]), ("geloest", 4, "erwartet_fehlt"))
            with kern.lesen() as db:
                self.assertFalse(tickets.knoten(db, "change", kennung)["erfuellt"])
        self.assertEqual(self.tun(tickets.wieder_oeffnen, "a1-po", kennung, f"{self.sid}:netz", "weiter verweigert")["status"], "geloest")
        self.assertEqual(len(self.auftraege(E_PO, "escalation.raise")), 1)
        self.weigert("nur_e_po", self.tun, tickets.ablehnen, BETRIEB, kennung, "nein")
        self.weigert("erwartet_fehlt", self.tun, tickets.schliessen, "a1-po", kennung)
        self.assertEqual(self.tun(tickets.ablehnen, E_PO, kennung, "die Story ändern")["ausgang"], "abgelehnt")


# --- S-570 -----------------------------------------------------------------------

class Kandidatenliste(TicketTest):
    def liste(self):
        with kern.lesen() as db:
            return tickets.kandidatenliste(db, self.p, self.story(db), kern.modell())

    def test_kandidatenliste_mit_tickets(self):
        self.luecken = [self.luecke(), self.luecke("pfad:docs/a.md")]
        self.argv = {"netz": [["curl", "x y"], ["wget", "z"]]}
        self.darf = {("a1-autor-2", "curl 'x y'"), ("a1-autor-2", "wget z"), ("a1-autor-1", "wget z"), ("a1-autor-1", "docs/a.md")}
        kennung = self.anlegen()
        netz, pfad = self.liste()
        self.assertEqual([t["id"] for t in netz["tickets"]], [kennung])
        self.assertEqual((netz["tickets"][0]["bearbeiter"], netz["tickets"][0]["klasse"], netz["tickets"][0]["status"]), (BETRIEB, "normal", "offen"))
        self.assertEqual(netz["argv"], [{"befehl": ["curl", "x y"], "tickets": [kennung]}, {"befehl": ["wget", "z"], "tickets": [kennung]}])
        self.assertEqual(netz["kandidaten"], ["a1-autor-2"], "nur wer jedes argv der Lücke ausführen darf")
        self.assertEqual((pfad["kandidaten"], pfad["argv"], pfad["tickets"]), (["a1-autor-1"], [], []))

    def test_kandidatenliste_mit_tickets_negativ_geschlossen_und_fremde_planung(self):
        kennung = self.geloest()
        with kern.transaktion() as db:
            db.execute("UPDATE tickets SET planung = 'PL-99' WHERE id = ?", (kennung,))
        self.assertEqual(self.liste()[0]["tickets"], [])
        with kern.transaktion() as db:
            db.execute("UPDATE tickets SET planung = ?, status = 'geschlossen' WHERE id = ?", (self.p, kennung))
        self.assertEqual(self.liste()[0]["tickets"], [])

    def test_kandidatenliste_mit_tickets_negativ_kein_kandidat_ohne_recht_und_keiner_bei_anderer_art(self):
        self.darf = {(a, "curl a") for a in ("a1-autor-1", "a1-autor-2", "q1-controller-1")}
        self.luecken = [self.luecke(art="sperre"), self.luecke("unbekannt"), self.luecke("pfad:docs/a.md")]
        self.assertEqual([l["kandidaten"] for l in self.liste()], [[], [], []])
        self.luecken = [self.luecke()]
        self.assertEqual(self.liste()[0]["kandidaten"], ["a1-autor-1", "a1-autor-2"], "kein T-UT eines anderen Teams")
        with kern.transaktion() as db:
            db.execute("INSERT INTO eintraege (id, ebene, was, fuer_wen, wozu, konsequenz, qualitaet, status, claim_agent, ersteller, erstellt, geaendert) "
                       "VALUES ('S-900', 'story', '', '', '', '', '', 'in_arbeit', 'a1-autor-1', '', '', '')")
        self.assertEqual(self.liste()[0]["kandidaten"], ["a1-autor-2", "a1-autor-1"], "wer weniger hält, zuerst")

    def test_kandidatenliste_mit_tickets_in_der_weigerung_von_team_fertig(self):
        self.luecken = [self.luecke()]
        self.argv = {"netz": [["curl", "a"]]}
        self.darf = {("a1-autor-2", "curl a")}
        with kern.lesen() as db:
            daten = self.weigert("voraussetzung_offen", tickets.pruefen, db, self.p, kern.modell(), "A1")
        self.assertEqual([(l["argv"], l["kandidaten"], l["tickets"]) for l in daten["luecken"]], [([{"befehl": ["curl", "a"], "tickets": []}], ["a1-autor-2"], [])])

    def test_kandidatenliste_mit_tickets_ohne_abgleich_leer(self):
        with mock.patch.object(tickets, "_abgleich", lambda *a: None):
            self.assertEqual(self.liste(), [])

    def test_kandidatenliste_mit_tickets_lagen_fuer_die_weigerung_von_s464(self):
        self.argv = {"netz": [["curl", "a"]]}
        self.darf = {("a1-autor-2", "curl a")}
        fremd = {**self.luecke(), "story": "S-999"}
        with kern.lesen() as db:
            eins, zwei = tickets.lagen(db, self.p, [self.luecke(), fremd], kern.modell())
        self.assertEqual((eins["argv"], eins["kandidaten"], eins["tickets"]), ([{"befehl": ["curl", "a"], "tickets": []}], ["a1-autor-2"], []))
        self.assertEqual(zwei, fremd)

    def test_kandidatenliste_mit_tickets_in_der_weigerung_von_s464(self):
        """Mit dem echten Modul, sobald es im Stand liegt: Es steht in `team_fertig` vorn, also trägt seine Weigerung die Angaben."""
        if not (ORDNER / "ausfuehrbarkeit.py").exists():
            return self.assertFalse(hasattr(planung, "ausfuehrbarkeit"))
        self.argv = {"netz": [["curl", "a"]]}
        self.darf = {("a1-autor-2", "curl a")}
        echt = planung.ausfuehrbarkeit
        with mock.patch.object(echt, "abgleich", lambda db, p, s, m: [self.luecke()]), kern.lesen() as db:
            daten = self.weigert("voraussetzung_offen", echt.pruefen, db, self.p, "team_fertig", kern.modell(), "A1")
        self.assertEqual([(l["argv"], l["kandidaten"], l["tickets"]) for l in daten["luecken"]], [([{"befehl": ["curl", "a"], "tickets": []}], ["a1-autor-2"], [])])


class TicketsInTeamFertig(TicketTest):
    """S-570: Auf dem echten Weg durch `team_fertig` nennt die Antwort die offenen Tickets, obwohl ihre Lücken nicht sperren."""

    def setUp(self):
        super().setUp()
        self.vor_team_fertig()
        self.argv = {"pfad:docs/a.md": [["cp", "a", "b"]]}
        self.darf = {("a1-autor-2", "docs/a.md")}
        self.kennung = self.anlegen(faehigkeit="pfad:docs/a.md")
        echt = planung.ausfuehrbarkeit
        flicken = mock.patch.object(echt, "abgleich", lambda db, p, s, m: [{**l, "bezug": echt._ausweg(db, p, s, l)} for l in self.luecken])
        flicken.start()
        self.addCleanup(flicken.stop)
        self.gedeckt = self.luecke("pfad:docs/a.md")  # ohne Bezug: Das Ticket findet `ausfuehrbarkeit._ausweg`

    def zeilen_mit_ticket(self, daten):
        return [(l["faehigkeit"], [t["id"] for t in l["tickets"]], l["argv"], l["kandidaten"]) for l in daten["mit_ticket"]]

    def erwartet(self):
        return [("pfad:docs/a.md", [self.kennung], [{"befehl": ["cp", "a", "b"], "tickets": [self.kennung]}], ["a1-autor-2"])]

    def test_kandidatenliste_mit_tickets_in_der_weigerung(self):
        self.luecken = [self.luecke(), self.gedeckt]
        daten = self.nein(self.team_fertig(), "voraussetzung_offen")["daten"]
        self.assertEqual([l["faehigkeit"] for l in daten["luecken"]], ["netz"])
        self.assertEqual(self.zeilen_mit_ticket(daten), self.erwartet())

    def test_kandidatenliste_mit_tickets_in_der_antwort(self):
        self.luecken = [self.gedeckt]
        self.assertEqual(self.zeilen_mit_ticket(self.ok(self.team_fertig())), self.erwartet())

    def test_kandidatenliste_mit_tickets_negativ_geschlossen_steht_nichts_da(self):
        with kern.transaktion() as db:
            db.execute("UPDATE tickets SET status = 'geschlossen' WHERE id = ?", (self.kennung,))
        self.luecken = [self.luecke()]
        self.assertNotIn("mit_ticket", self.nein(self.team_fertig(), "voraussetzung_offen")["daten"])
        self.luecken = [self.gedeckt]
        daten = self.nein(self.team_fertig(), "voraussetzung_offen")["daten"]
        self.assertEqual([l["faehigkeit"] for l in daten["luecken"]], ["pfad:docs/a.md"], "ohne offenes Ticket ist es wieder eine offene Lücke")
        self.assertNotIn("mit_ticket", daten)
        self.luecken = []
        self.assertNotIn("mit_ticket", self.ok(self.team_fertig()))


# --- S-571 -----------------------------------------------------------------------

class Katalog(TicketTest):
    def ungueltig(self, *eintraege, **mehr):
        self.katalog(*eintraege, **mehr)
        return self.weigert("katalog_ungueltig", tickets.katalog, kern.modell())["fehler"]

    def test_katalog_mit_genehmiger(self):
        self.katalog(self.eintrag(), self.eintrag(id="K-2", faehigkeit="datei_kopieren", genehmiger="einheit-a-teamcoach"))
        self.assertEqual([e["genehmiger"] for e in tickets.katalog(kern.modell())], ["gruender", "einheit-a-teamcoach"])
        kennung = self.anlegen()
        with kern.lesen() as db:
            ticket = tickets.lesen(db, kennung)
        self.assertEqual((ticket["klasse"], ticket["genehmiger"], ticket["frist"]), ("standard", "gruender", "10"))
        self.assertEqual(self.letzter("tickets.anlegen_intern")["daten"]["genehmiger"], "gruender")

    def test_katalog_mit_genehmiger_ausgeliefert_gueltig_und_jeder_eintrag_mit_genehmiger(self):
        echt = Path(tickets.__file__).with_name("betriebsteam_katalog.json")
        with mock.patch.object(tickets, "KATALOG", echt):
            self.assertTrue(all(e["genehmiger"] for e in tickets.katalog(kern.modell())))
            self.assertEqual(tickets.katalog(kern.modell()), [], "Einträge setzt der Gründer")

    def test_katalog_mit_genehmiger_negativ_ohne_gueltigen_genehmiger_gilt_kein_eintrag(self):
        for genehmiger in ("", " ", None, "gibt-es-nicht", BETRIEB, "q2-po", "q2-teamcoach"):
            self.assertTrue(self.ungueltig(self.eintrag(genehmiger=genehmiger), self.eintrag(id="K-2", faehigkeit="datei_kopieren")), genehmiger)
            self.assertEqual(tickets.klasse(self.luecke("datei_kopieren"), [], ["A1"], kern.modell()), "normal")
        ohne = self.eintrag()
        del ohne["genehmiger"]
        self.assertEqual(self.ungueltig(ohne), ["eintrag 1: felder"])
        self.daten(betriebsteam={"team": "A1", "mandat": "mandates/q3-plattform.md@0.3"})
        self.assertEqual(self.ungueltig(self.eintrag(genehmiger="a1-po")), ["eintrag 1: genehmiger"])

    def test_katalog_mit_genehmiger_negativ_form(self):
        self.assertEqual(self.ungueltig(self.eintrag(), self.eintrag(faehigkeit="datei_kopieren")), ["doppelt: K-1"])
        self.assertEqual(self.ungueltig(self.eintrag(), self.eintrag(id="K-2")), ["doppelt: recht/netz"])
        self.assertEqual(self.ungueltig(self.eintrag(art="identitaet")), ["eintrag 1: art"])
        self.assertEqual(self.ungueltig(self.eintrag(), version=2), ["form"])
        self.assertEqual(self.ungueltig("K-1"), ["eintrag 1: felder"])
        self.katalogdatei.unlink()
        self.weigert("katalog_ungueltig", tickets.katalog, kern.modell())
        self.assertEqual(tickets.klasse(self.luecke(), [], ["A1"], kern.modell()), "normal")

    def test_katalog_mit_genehmiger_negativ_schlaegt_groesser_nie(self):
        self.katalog(self.eintrag())
        m = kern.modell()
        self.assertEqual(tickets.klasse(self.luecke(), ["model/platforms.yaml"], ["A1"], m), "groesser")
        self.assertEqual(tickets.klasse(self.luecke(), ["plattformen/betriebsteam_katalog.json"], ["A1"], m), "groesser")
        self.assertEqual(tickets.klasse(self.luecke(), [], ["A1", "Q1"], m), "groesser")
        self.assertEqual(tickets.klasse(self.luecke("datei_kopieren"), [], ["A1"], m), "normal")

    def test_katalog_mit_genehmiger_negativ_das_team_des_bearbeiters_schliesst_sein_ticket_nicht(self):
        kennung = self.geloest()
        self.luecken = []
        with kern.transaktion() as db:
            db.execute("UPDATE tickets SET anfragend = 'q2-po' WHERE id = ?", (kennung,))
        self.weigert("bearbeiter_schliesst_nicht", self.tun, tickets.schliessen, "q2-po", kennung)

    def eigenes_team(self):
        with kern.transaktion() as db:
            db.execute("UPDATE eintraege SET team = 'Q2' WHERE id = ?", (self.sid,))

    def test_katalog_mit_genehmiger_eigenes_ticket_schliesst_die_andere_rolle(self):
        self.daten(eigene_schliesst="einheit-q-po")
        self.eigenes_team()
        self.luecken = [self.luecke()]
        kennung = self.anlegen()
        self.tun(tickets.beginnen, BETRIEB, kennung)
        self.tun(tickets.norm_pruefen, "einheit-q-teamcoach", kennung, "in_ordnung", "R-1")
        self.tun(tickets.loesen, BETRIEB, kennung, "Recht ergänzt")
        self.weigert("erwartet_fehlt", self.tun, tickets.schliessen, "einheit-q-po", kennung)
        self.luecken = []
        self.weigert("bearbeiter_schliesst_nicht", self.tun, tickets.schliessen, "q2-po", kennung)
        self.weigert("nur_anfragend", self.tun, tickets.schliessen, BETRIEB, kennung)
        self.assertEqual(self.tun(tickets.schliessen, "einheit-q-po", kennung)["status"], "geschlossen")

    def test_katalog_mit_genehmiger_negativ_die_andere_rolle_schliesst_kein_fremdes_ticket(self):
        self.daten(eigene_schliesst="einheit-q-po")
        kennung = self.geloest()
        self.luecken = []
        self.weigert("nur_anfragend", self.tun, tickets.schliessen, "einheit-q-po", kennung)

    def test_katalog_mit_genehmiger_negativ_ohne_andere_rolle_entsteht_kein_eigenes_ticket(self):
        self.assertEqual(self.echt["eigene_schliesst"], "", "die Rolle setzt der Gründer")
        bestand = self.anlegen()
        self.eigenes_team()
        for wert in ("", "gibt-es-nicht", "q2-po", "q2-teamcoach", BETRIEB):
            self.daten(eigene_schliesst=wert)
            self.weigert("ticket_ohne_schliesser", self.anlegen, faehigkeit="datei_kopieren")
        self.daten(bearbeiter="a1-autor-1")
        with kern.transaktion() as db:
            self.assertEqual(tickets.neu_zuweisen(db, bestand, kern.modell())["bearbeiter"], BETRIEB, "kein Wechsel in das anfragende Team")


# --- S-572 -----------------------------------------------------------------------

class Knoten(TicketTest):
    def lage(self, kennung):
        with kern.lesen() as db:
            return [tickets.knoten(db, art, kennung) for art in tickets.KNOTEN]

    def test_ticket_change_knotentyp(self):
        self.assertEqual(tickets.KNOTEN, ("ticket", "change"))
        self.luecken = [self.luecke()]
        kennung = self.anlegen()
        ticket, change = self.lage(kennung)
        self.assertEqual((ticket["id"], ticket["art"], ticket["status"], ticket["erfuellt"]), (f"ticket:{kennung}", "ticket", "offen", False))
        self.assertEqual((change["id"], change["art"], change["status"], change["erfuellt"]), (f"change:{kennung}", "change", "offen", False))
        self.assertEqual((change["klasse"], change["bearbeiter"]), ("normal", BETRIEB))
        with kern.lesen() as db:
            self.assertEqual(tickets.kanten(db, self.p), [(f"change:{kennung}", f"ticket:{kennung}"), (f"ticket:{kennung}", f"story:{self.sid}")])
            self.assertEqual(tickets.planung_des(db, kennung), self.p)

    def test_ticket_change_knotentyp_geloest_ist_nicht_geschlossen(self):
        kennung = self.geloest()
        ticket, change = self.lage(kennung)
        self.assertEqual((ticket["erfuellt"], change["erfuellt"], change["status"]), (False, True, "umgesetzt"))
        self.tun(tickets.wieder_oeffnen, "a1-po", kennung, f"{self.sid}:netz", "weiter verweigert")
        self.assertFalse(self.lage(kennung)[1]["erfuellt"])

    def test_ticket_change_knotentyp_geschlossen_ist_erfuellt(self):
        kennung = self.geloest()
        self.luecken = []
        self.tun(tickets.schliessen, "a1-po", kennung)
        self.assertEqual([k["erfuellt"] for k in self.lage(kennung)], [True, True])

    def test_ticket_change_knotentyp_negativ(self):
        kennung = self.anlegen()
        with kern.lesen() as db:
            self.assertIsNone(tickets.knoten(db, "ticket", "TK-99"))
            self.assertIsNone(tickets.knoten(db, "aussenschritt", kennung))
            self.assertEqual((tickets.kanten(db, "PL-99"), tickets.planung_des(db, "TK-99")), ([], ""))

    def test_ticket_change_knotentyp_im_ablaufgraph(self):
        """Mit dem echten Graphen, sobald er im Stand liegt: Ohne Anbindung ist dieser Test rot."""
        if not (ORDNER / "ablaufgraph.py").exists():
            return self.assertNotIn("ablaufgraph", sys.modules)
        import ablaufgraph
        kennung = self.geloest()
        ticket, change, story = f"ticket:{kennung}", f"change:{kennung}", f"story:{self.sid}"
        with kern.lesen() as db:
            g = ablaufgraph.graph(db, self.p)
            self.assertEqual({k: (g["knoten"][k]["art"], g["knoten"][k]["erfuellt"]) for k in (ticket, change)}, {ticket: ("ticket", False), change: ("change", True)})
            self.assertEqual((g["knoten"][change]["klasse"], g["knoten"][change]["bearbeiter"]), ("normal", BETRIEB))
            self.assertLessEqual({(change, ticket), (ticket, story)}, set(g["kanten"]))
            self.assertTrue(ablaufgraph.pruefen(g))
            self.assertIsNone(ablaufgraph.zustand(db, "ticket:TK-99"))
            self.assertEqual([ablaufgraph._planung_des(db, k) for k in (ticket, change, "ticket:TK-99")], [self.p, self.p, ""])

    def test_ticket_change_knotentyp_abgelehnt_ist_nicht_umgesetzt(self):
        kennung = self.anlegen()
        self.tun(tickets.ablehnen, BETRIEB, kennung, "nicht umsetzbar")
        self.assertEqual([(k["status"], k["erfuellt"]) for k in self.lage(kennung)], [("geschlossen", False), ("abgelehnt", False)], "nichts umgesetzt")
        self.assertEqual(self.lage(kennung)[0]["ausgang"], "abgelehnt")


# --- S-575 -----------------------------------------------------------------------

class ChangeKlassen(TicketTest):
    def in_arbeit(self, **luecke):
        self.luecken = [self.luecke(**luecke)]
        kennung = self.anlegen(**luecke)
        self.tun(tickets.beginnen, BETRIEB, kennung)
        return kennung

    def loesen(self, kennung):
        return self.tun(tickets.loesen, BETRIEB, kennung, "Weg dokumentiert")

    def test_change_klassen(self):
        self.assertEqual(tuple(tickets.CHANGE_KLASSEN), tickets.KLASSEN)
        self.assertEqual({k: (v["freigabe"], v["normbefund"]) for k, v in tickets.CHANGE_KLASSEN.items()},
                         {"standard": ("katalog", False), "normal": ("betriebsteam", True), "groesser": ("gruender", False)})
        self.assertEqual(tickets.CHANGE_FREIGABE_ARTEN, ())
        self.katalog(self.eintrag(), self.eintrag(id="K-2", art="werkzeug", faehigkeit="pruefsumme"))
        self.assertEqual(self.loesen(self.in_arbeit(faehigkeit="pruefsumme", art="werkzeug"))["status"], "geloest", "standard: direkt")
        recht = self.in_arbeit()
        self.weigert("normpruefung_offen", self.loesen, recht)
        self.tun(tickets.norm_pruefen, E_AM, recht, "in_ordnung", "R-1")
        self.assertEqual(self.loesen(recht)["status"], "geloest", "standard, aber ein Recht: erst mit Befund")
        normal = self.in_arbeit(faehigkeit="datei_kopieren", art="werkzeug")
        self.weigert("normpruefung_offen", self.loesen, normal)
        self.tun(tickets.norm_pruefen, E_AM, normal, "in_ordnung", "R-1")
        self.assertEqual(self.loesen(normal)["status"], "geloest")
        groesser = self.in_arbeit(faehigkeit="pruefung:p", art="pruefbefehl")
        self.weigert("change_offen", self.loesen, groesser)
        self.tun(tickets.norm_pruefen, E_AM, groesser, "in_ordnung", "R-1")
        self.weigert("change_offen", self.loesen, groesser)

    def test_change_klassen_jeder_normale_change_in_kopie_an_den_e_am(self):
        self.anlegen(faehigkeit="datei_kopieren", art="werkzeug")
        self.anlegen(faehigkeit="pruefung:p", art="pruefbefehl")
        with kern.lesen() as db:
            kopien = db.execute("SELECT status FROM nachrichten WHERE an = ? AND inhalt LIKE 'Kopie: Ticket %' AND code = 'info.system.notice'", (E_AM,)).fetchall()
        self.assertEqual([k["status"] for k in kopien], ["erledigt"], "nur der normale, ohne zu wecken")

    def test_change_klassen_negativ_die_zweite_rechnung_hebt_die_klasse_und_senkt_sie_nie(self):
        self.katalog(self.eintrag())
        kennung = self.in_arbeit()
        for pfade in (["model/platforms.yaml"], ["docs/a.md", "plattformen/guard.py"], None):
            self.geaendert = pfade
            self.assertEqual(self.weigert("change_offen", self.loesen, kennung)["angelegt_als"], "standard")
        self.geaendert = ["docs/a.md"]
        self.katalog()
        self.weigert("normpruefung_offen", self.loesen, kennung)
        with kern.transaktion() as db:
            db.execute("UPDATE tickets SET klasse = 'groesser' WHERE id = ?", (kennung,))
        self.weigert("change_offen", self.loesen, kennung)

    def test_change_klassen_negativ_norm_verletzt_und_der_letzte_befund_zaehlt(self):
        kennung = self.in_arbeit()
        self.tun(tickets.norm_pruefen, E_AM, kennung, "in_ordnung", "R-1")
        self.tun(tickets.norm_pruefen, E_AM, kennung, "verletzt", "R-2")
        self.weigert("norm_verletzt", self.loesen, kennung)

    def test_change_klassen_negativ_nur_der_e_am_der_anfragenden_einheit_prueft_normativ(self):
        kennung = self.in_arbeit()
        for agent in ("a1-po", "a1-teamcoach", "einheit-a-po", "einheit-q-teamcoach", BETRIEB, "unternehmensarchitekt"):
            self.weigert("nur_e_am", self.tun, tickets.norm_pruefen, agent, kennung, "in_ordnung", "R-1")
        self.weigert("befund_unbekannt", self.tun, tickets.norm_pruefen, E_AM, kennung, "", "R-1")
        self.weigert("pflichtfeld_leer:regel", self.tun, tickets.norm_pruefen, E_AM, kennung, "in_ordnung", " ")
        self.weigert("ticket_unbekannt", self.tun, tickets.norm_pruefen, E_AM, "TK-99", "in_ordnung", "R-1")
        self.tun(tickets.norm_pruefen, E_AM, kennung, "in_ordnung", "R-1")
        self.loesen(kennung)
        self.weigert("status_falsch", self.tun, tickets.norm_pruefen, E_AM, kennung, "verletzt", "R-1")

    def test_change_klassen_ausgeliefert_kennt_die_plattform_keine_geaenderten_pfade(self):
        self.assertIsNone(GEAENDERTE_PFADE(None, None, None))

    def ticket(self, kennung):
        with kern.lesen() as db:
            return tickets.lesen(db, kennung)

    def ausgeliefert(self):
        flicken = mock.patch.object(tickets, "_geaenderte_pfade", GEAENDERTE_PFADE)
        flicken.start()
        self.addCleanup(flicken.stop)

    def test_change_klassen_ausgeliefert_loesen_takt_und_schliessen(self):
        """S-569, S-575: der ganze Weg mit der ausgelieferten Quelle. Gelöst wird erst, wenn die Änderung wirkt; der Takt öffnet es dann nicht wieder."""
        self.ausgeliefert()
        kennung = self.in_arbeit(faehigkeit="pruefung:p", art="pruefbefehl")
        self.weigert("change_offen", self.loesen, kennung)
        self.assertEqual(tickets.fristen_takt(kern.modell()), [])
        self.luecken = []
        self.assertEqual(self.loesen(kennung)["status"], "geloest")
        self.assertEqual(tickets.fristen_takt(kern.modell()), [])
        self.assertEqual((self.ticket(kennung)["status"], self.ticket(kennung)["runde"]), ("geloest", 1))
        self.assertEqual(self.tun(tickets.schliessen, "a1-po", kennung)["ausgang"], "erledigt")

    def test_change_klassen_ausgeliefert_kommt_die_luecke_zurueck_beginnt_die_naechste_runde(self):
        self.ausgeliefert()
        kennung = self.in_arbeit(faehigkeit="pruefung:p", art="pruefbefehl")
        luecken, self.luecken = self.luecken, []
        self.loesen(kennung)
        self.luecken = luecken
        self.assertEqual(tickets.fristen_takt(kern.modell()), [(kennung, "zustand_pruefen")])
        self.tun(tickets.beginnen, BETRIEB, kennung)
        self.luecken = []
        self.assertEqual(self.loesen(kennung)["status"], "geloest")
        self.assertEqual(tickets.fristen_takt(kern.modell()), [])

    def test_change_klassen_negativ_ein_nennender_bericht_oeffnet_das_tor_nicht(self):
        """Die Nennung im Bericht ist eine Angabe des Bearbeiters: normal bleibt `change_offen`, und der Takt ändert nichts."""
        self.ausgeliefert()
        kennung = self.in_arbeit(faehigkeit="datei_kopieren", art="werkzeug")
        self.tun(tickets.norm_pruefen, E_AM, kennung, "in_ordnung", "R-1")
        with kern.transaktion() as db:
            db.execute("INSERT INTO berichte (id, eintrag, runde, agent, instanz, fence, zusammenfassung, belege, fertig, ts) VALUES ('B-900', ?, 1, ?, '', 0, ?, '', 1, ?)",
                       (self.sid, BETRIEB, f"Weg zu {kennung} gebaut", kern.jetzt_iso()))
            db.execute("INSERT INTO berichtsstaende (story, runde, produkt, commit_hash, bericht, ts) VALUES (?, 1, 'probe', ?, 'B-900', ?)",
                       (self.sid, "a" * 40, kern.jetzt_iso()))
        self.weigert("change_offen", self.loesen, kennung)
        self.assertEqual((tickets.fristen_takt(kern.modell()), self.ticket(kennung)["status"]), ([], "in_arbeit"))

    def kopien(self):
        with kern.lesen() as db:
            return [z["inhalt"] for z in db.execute("SELECT inhalt FROM nachrichten WHERE an = ? AND inhalt LIKE 'Kopie: Ticket %' ORDER BY rowid", (E_AM,))]

    def nachfuehren(self):
        with kern.transaktion() as db:
            tickets.nachfuehren(db, kern.modell(), self.jetzt)

    def test_change_klassen_groesser_ist_loesbar_sobald_der_neue_abgleich_die_luecke_nicht_mehr_findet(self):
        for pfade in ([], None):  # None: wie ausgeliefert
            self.geaendert = pfade
            kennung = self.in_arbeit(faehigkeit="pruefung:p", art="pruefbefehl")
            self.weigert("change_offen", self.loesen, kennung)
            self.luecken = []
            self.assertEqual(self.loesen(kennung)["status"], "geloest")
            self.assertEqual(self.tun(tickets.schliessen, "a1-po", kennung)["ausgang"], "erledigt")

    def test_change_klassen_negativ_erst_durch_die_zweite_rechnung_groesser_bleibt_offen(self):
        kennung = self.in_arbeit()
        self.tun(tickets.norm_pruefen, E_AM, kennung, "in_ordnung", "R-1")
        self.luecken = []
        for pfade in (["model/platforms.yaml"], None):
            self.geaendert = pfade
            self.weigert("change_offen", self.loesen, kennung)
            self.weigert("change_offen", self.tun, tickets.entfallen, "a1-po", kennung, "ist weg")

    def test_change_klassen_rechte_ticket_in_kopie_in_jeder_klasse(self):
        self.katalog(self.eintrag())
        self.anlegen()
        self.assertEqual(len(self.kopien()), 1, "standard")
        with mock.patch.object(tickets, "klasse", lambda *a: "groesser"):
            kennung = self.anlegen(faehigkeit="datei_kopieren")
            self.assertEqual(len(self.kopien()), 2, "groesser")
            self.tun(tickets.beginnen, BETRIEB, kennung)
            self.weigert("normpruefung_offen", self.loesen, kennung)

    def test_change_klassen_kopie_wenn_erst_die_zweite_rechnung_normal_ergibt(self):
        self.katalog(self.eintrag(art="werkzeug", faehigkeit="pruefsumme"))
        kennung = self.in_arbeit(faehigkeit="pruefsumme", art="werkzeug")
        self.nachfuehren()
        self.assertEqual(self.kopien(), [])
        self.katalog()
        for _ in range(2):
            self.nachfuehren()
        self.assertEqual(len(self.kopien()), 1, "einmal je Durchgang")
        self.weigert("normpruefung_offen", self.loesen, kennung)

    def test_change_klassen_neue_runde_neue_kopie_mit_text(self):
        kennung = self.geloest()
        self.assertEqual(self.kopien(), [f"Kopie: Ticket {kennung} (normal), {self.sid}:netz, Durchgang 1. Offen: normative Prüfung."])
        self.tun(tickets.zustand_pruefen, "a1-po", kennung)
        self.assertEqual(self.kopien()[1:], [f"Kopie: Ticket {kennung} (normal), {self.sid}:netz, Durchgang 2. Offen: normative Prüfung."])

    def test_change_klassen_negativ_ohne_e_am_kein_ticket_das_seinen_befund_braucht(self):
        with mock.patch.object(tickets, "_e_am", lambda team, m: ""):
            self.weigert("empfaenger_unbekannt", self.anlegen)
            self.assertTrue(self.anlegen(faehigkeit="pruefung:p", art="pruefbefehl"))

    def test_change_klassen_negativ_der_e_am_aus_dem_team_des_bearbeiters_prueft_nicht(self):
        kennung = self.in_arbeit()
        with mock.patch.object(tickets, "_e_am", lambda team, m: "q2-teamcoach"):
            self.weigert("nur_e_am", self.tun, tickets.norm_pruefen, "q2-teamcoach", kennung, "in_ordnung", "R-1")
            self.weigert("empfaenger_unbekannt", self.anlegen, faehigkeit="datei_kopieren")


# --- S-573 -----------------------------------------------------------------------

class FristRuht(TicketTest):
    def minuten(self, gegenstand, seit=START):
        with kern.lesen() as db:
            return fristuhr.verstrichen_min(db, seit.isoformat(), self.jetzt, gegenstand)

    def gegenstaende(self):
        return (self.sid, f"{self.p}:A1", self.p)

    def pausen(self):
        with kern.lesen() as db:
            return [tuple(z) for z in db.execute("SELECT art, gegenstand, bis = '' FROM pausen ORDER BY rowid")]

    def test_frist_ruht_bei_offenem_ticket(self):
        self.jetzt = START + timedelta(minutes=10)
        kennung = self.geloest()
        self.jetzt = START + timedelta(minutes=500)
        self.assertEqual([self.minuten(g) for g in self.gegenstaende()], [10, 10, 10], "auch gelöst, aber nicht geschlossen ruht die Frist")
        self.luecken = []
        self.tun(tickets.schliessen, "a1-po", kennung)
        self.jetzt += timedelta(minutes=7)
        self.assertEqual([self.minuten(g) for g in self.gegenstaende()], [17, 17, 17], "nach dem Schließen läuft sie weiter")

    def test_frist_laeuft_ohne_ticket(self):
        self.jetzt = START + timedelta(minutes=500)
        self.assertEqual([self.minuten(g) for g in self.gegenstaende()], [500] * 3, "ohne Ticket keine Pause")
        self.anlegen()
        self.jetzt += timedelta(minutes=100)
        self.assertEqual([self.minuten(g) for g in ("S-999", "PL-999", f"{self.p}:Q1", "", None)], [600] * 5, "fremder Gegenstand")
        self.assertEqual(self.minuten(self.sid), 500)

    def test_frist_ruht_bei_offenem_ticket_bis_zum_letzten(self):
        self.jetzt = START
        erstes, zweites = self.anlegen(), self.anlegen(faehigkeit="datei_kopieren")
        self.assertEqual(self.pausen(), [("ticket", g, 1) for g in self.gegenstaende()], "je Gegenstand eine, auch bei zwei Tickets")
        self.jetzt += timedelta(minutes=10)
        self.tun(tickets.ablehnen, BETRIEB, erstes, "anderer Weg")
        self.jetzt += timedelta(minutes=10)
        self.assertEqual(self.minuten(self.sid), 0)
        self.tun(tickets.ablehnen, BETRIEB, zweites, "anderer Weg")
        self.jetzt += timedelta(minutes=10)
        self.assertEqual(self.minuten(self.sid), 10)
        self.assertEqual(self.pausen(), [("ticket", g, 0) for g in self.gegenstaende()])

    def test_frist_ruht_bei_offenem_ticket_bis_die_story_endet(self):
        self.jetzt = START
        self.anlegen()
        with kern.transaktion() as db:
            db.execute("UPDATE eintraege SET status = 'verworfen' WHERE id = ?", (self.sid,))
            tickets.nachfuehren(db, kern.modell(), self.jetzt)
        self.assertEqual({offen for _, _, offen in self.pausen()}, {0})

    def test_frist_laeuft_ohne_ticket_wenn_keines_entsteht(self):
        self.daten(bearbeiter="")
        self.weigert("ticket_ohne_bearbeiter", self.anlegen)
        self.assertEqual(self.pausen(), [])

    def test_frist_ruht_ueberlappung_und_leerer_gegenstand(self):
        def bei(minuten):
            return (START + timedelta(minutes=minuten)).isoformat()
        self.jetzt = START + timedelta(minutes=100)
        with kern.transaktion() as db:
            db.executemany("INSERT INTO pausen (art, gegenstand, von, bis) VALUES (?, ?, ?, ?)",
                           [("ticket", "S-1", bei(10), bei(30)), ("stop", "", bei(20), bei(40)), ("automat", "S-2", bei(50), bei(60))])
        self.assertEqual([self.minuten(g) for g in ("S-1", "S-2", "S-3")], [70, 70, 80])

    def test_frist_ruht_bei_offenem_ticket_aus_dem_bestand(self):
        self.jetzt = START
        kennung = self.anlegen()
        zweites = self.anlegen(faehigkeit="datei_kopieren")
        self.jetzt = START + timedelta(minutes=20)
        self.tun(tickets.ablehnen, BETRIEB, zweites, "anderer Weg")
        with kern.transaktion() as db:
            db.execute("DELETE FROM pausen")  # Bestand vor S-573
            for _ in range(2):
                kern._schritt_pausen(db, set())
        self.jetzt = START + timedelta(minutes=100)
        self.assertEqual([self.minuten(g) for g in self.gegenstaende()], [0, 0, 0], "ab der Anlage des Tickets, nicht erst ab dem Einspielen")
        self.assertEqual(sorted(self.pausen()), sorted(("ticket", g, o) for g in self.gegenstaende() for o in (0, 1)), "idempotent")
        self.tun(tickets.ablehnen, BETRIEB, kennung, "anderer Weg")
        self.jetzt += timedelta(minutes=7)
        self.assertEqual([self.minuten(g) for g in self.gegenstaende()], [7, 7, 7])

    def test_frist_ruht_an_der_barriere_bei_jeder_pausenart(self):
        m = kern.modell()
        self.jetzt = START + timedelta(minutes=100)

        def minuten(saeumig):
            with kern.lesen() as db:
                return tickets.barriere_min(db, self.p, "team", saeumig, START.isoformat(), self.jetzt, m)

        def pause(art, gegenstand, von, bis):
            with kern.transaktion() as db:
                db.execute("INSERT INTO pausen (art, gegenstand, von, bis) VALUES (?, ?, ?, ?)",
                           (art, gegenstand, *((START + timedelta(minutes=n)).isoformat() for n in (von, bis))))
        pause("stop", "", 10, 30)
        pause("zielmittel", self.p, 20, 40)
        pause("automat", f"{self.p}:A1", 50, 60)
        pause("ticket", self.p, 60, 90)  # das Ticket eines anderen Teams hält die Barriere dieses Teams nicht
        self.assertEqual((minuten(["A1"]), minuten(["Q1"])), (60, 70), "Überlappungen zählen einmal")
        with kern.lesen() as db:
            self.assertEqual(tickets.eskalation_faellig(db, [(f"{self.p}:A1", START.isoformat(), 61)], (), self.jetzt), [])
        with kern.transaktion() as db:
            fristuhr.pause_beginnen(db, "stop", "", "planung")
        self.assertIsNone(minuten(["A1"]), "eine offene Pause für alle hält die Uhr")

    def test_frist_ruht_pause_beginnen_und_beenden(self):
        with kern.transaktion() as db:
            self.assertEqual([fristuhr.pause_beginnen(db, "ticket", "S-1", "planung") for _ in range(2)], [True, False])
            self.assertEqual([fristuhr.pause_beenden(db, "ticket", "S-1", "planung") for _ in range(2)], [True, False])
            for funktion in (fristuhr.pause_beginnen, fristuhr.pause_beenden):
                self.weigert("pause_art_unbekannt", funktion, db, "kontingent", "S-1", "planung")
            self.assertTrue(fristuhr.pause_beginnen(db, "ticket", "S-1", "planung"), "nach dem Ende eine neue")
            with self.assertRaises(sqlite3.IntegrityError):
                db.execute("INSERT INTO pausen (art, gegenstand, von) VALUES ('ticket', 'S-1', 'x')")
            self.weigert("zeit_ungueltig", fristuhr.verstrichen_min, db, "gestern")


# --- S-574 -----------------------------------------------------------------------

class EineEskalation(TicketTest):
    def setUp(self):
        super().setUp()
        self.jetzt = START
        self.m = kern.modell()
        flicken = mock.patch.object(p2, "gilt", lambda db, plan: True)  # den Schalter setzt der Gründer
        flicken.start()
        self.addCleanup(flicken.stop)
        with kern.transaktion() as db:
            db.execute("DELETE FROM planung_fertig WHERE planung = ? AND ebene = ?", (self.p, p2.MARKE["team"]))
            p2.fristen(db, self.m, START)

    def fristen(self, minuten):
        self.jetzt = START + timedelta(minutes=minuten)
        with kern.transaktion() as db:
            return [was for _, _, _, was in p2.fristen(db, self.m, self.jetzt)]

    def scheitern(self, anlass, minuten=None):
        if minuten is not None:
            self.jetzt = START + timedelta(minutes=minuten)
        with kern.transaktion() as db:
            p2_runden.scheitert(db, planung._planung(db, self.p), "team", "A1", anlass, self.m)

    def eskalationen(self):
        with kern.lesen() as db:
            return [tuple(z) for z in db.execute("SELECT gegenstand, grund, stufe, ausgang FROM eskalationen ORDER BY rowid")]

    def gesendet(self, vorgang):
        with kern.lesen() as db:
            return [z["an"] for z in db.execute("SELECT an FROM nachrichten WHERE code = 'escalation.raise' AND vorgang = ? ORDER BY rowid", (vorgang,))]

    def test_eine_eskalation_je_gegenstand(self):
        self.assertEqual(self.fristen(45), ["erinnert", "eskaliert"])
        self.assertEqual(self.gesendet(self.p), [E_PO])
        for anlass in "abcd":
            self.scheitern(anlass, 46)
        self.assertEqual(self.gesendet(self.p), [E_PO], "Frist und Runden am selben Gegenstand: eine Eskalation")
        self.assertEqual(self.eskalationen(), [(f"{self.p}:A1", "runden_erschoepft", 1, "")])
        with kern.lesen() as db:
            auftraege = [z["inhalt"] for z in db.execute("SELECT inhalt FROM nachrichten WHERE an = ? AND code = 'auftrag_an' AND status = 'offen' AND vorgang = ?",
                                                         (E_PO, self.p))]
        self.assertTrue(any(a.startswith("Zur offenen Eskalation ES-") and "Runde 4" in a for a in auftraege), "der neue Grund ist offene Arbeit des E-PO")
        self.assertNotIn("eskaliert", self.fristen(999))
        self.assertEqual(self.eskalationen(), [(f"{self.p}:A1", "runden_erschoepft", 1, "")], "die Frist ersetzt den Grund nicht, der eine Entscheidung braucht")

    def test_eine_eskalation_je_gegenstand_die_frist_gilt_je_runde(self):
        self.scheitern("a", 20)
        self.assertEqual(self.fristen(49), [], "Runde 2 hat ihre Frist ab ihrem Auftrag")
        self.assertEqual(self.fristen(50), ["erinnert"])
        self.scheitern("b", 55)
        self.assertEqual(self.fristen(66), [], "die Frist der Runde 2 gilt nicht weiter")
        self.assertEqual(self.fristen(85), ["erinnert"], "je Runde eine Erinnerung")
        self.assertEqual(self.fristen(100), ["eskaliert"])
        self.jetzt = START + timedelta(minutes=101)
        with self.als(E_PO):
            self.ok(p2_runden.impuls_geben(self.p, "team", "A1", "Impuls"))
        self.assertEqual(self.fristen(130), [])
        self.assertEqual(self.fristen(200), ["erinnert"], "Runde 3 erinnert, die offene Eskalation gibt es kein zweites Mal")
        self.assertEqual(len(self.gesendet(self.p)), 1)

    def halt(self):
        """Ein Halt des Teams; was ihm vorausgeht (Phase, Runden), ist nicht Gegenstand dieses Tests."""
        with mock.patch.object(p2, "phase_pruefen", lambda *a: None), mock.patch.object(p2_runden, "pruefen", lambda *a: None), self.als("a1-po"):
            return self.ok(p2_halt.nicht_umsetzbar(self.p, [self.sid], "geht nicht"))["id"]

    def test_eine_eskalation_je_gegenstand_auch_beim_halt(self):
        for anlass in "abc":
            self.scheitern(anlass, 1)
        erster = self.halt()
        self.assertEqual(self.gesendet(self.p), [E_PO], "Halt und vierte Runde: eine Eskalation")
        self.assertEqual(self.eskalationen(), [(f"{self.p}:A1", "runden_erschoepft", 1, "")])
        with self.als(E_PO):
            self.ok(p2_halt.halt_beenden(erster, "anders"))
        self.assertEqual(self.eskalationen()[0][3], "", "die Entscheidung über die Runden steht noch aus")

    def test_eine_eskalation_je_gegenstand_der_halt_beendet_sie(self):
        self.fristen(45)
        self.assertEqual(self.gesendet(self.p), [E_PO])
        erster = self.halt()
        self.assertEqual(self.gesendet(self.p), [E_PO], "bei offener Eskalation keine zweite")
        with kern.lesen() as db:
            inhalte = [z["inhalt"] for z in db.execute("SELECT inhalt FROM nachrichten WHERE an = ? AND code = 'auftrag_an' AND vorgang = ?", (E_PO, self.p))]
        self.assertTrue(any("nicht umsetzbar" in i for i in inhalte), "der Halt erreicht ihn als Auftrag")
        with self.als(E_PO):
            self.ok(p2_halt.halt_beenden(erster, "anders"))
        self.assertEqual(self.eskalationen(), [(f"{self.p}:A1", "nicht_umsetzbar", 1, "halt_beendet")])
        self.halt()
        self.assertEqual(self.gesendet(self.p), [E_PO, E_PO], "nach dem Ende ist eine neue möglich")

    def test_eine_eskalation_je_gegenstand_runden_ohne_e_po(self):
        with mock.patch.object(p2_runden, "_geber", lambda *a: None):
            for anlass in "abcd":
                self.scheitern(anlass, 1)
        self.assertEqual(self.gesendet(self.p), [])
        self.assertEqual(self.fristen(60), ["erinnert", "eskaliert"], "in der ersten Fassung bekommt der spätere E-PO sie mit der Frist")
        self.assertEqual((self.gesendet(self.p), self.eskalationen()), ([E_PO], [(f"{self.p}:A1", "runden_erschoepft", 1, "")]))

    def test_eine_eskalation_je_gegenstand_endet_mit_der_phase(self):
        for anlass in "abcd":
            self.scheitern(anlass, 1)
        self.fristen(2)
        self.assertEqual(self.eskalationen()[0][3], "")
        with kern.transaktion() as db:
            db.execute("UPDATE planungen SET status = 'verworfen' WHERE id = ?", (self.p,))
        self.jetzt = START + timedelta(minutes=3)
        p2.fristen_takt(self.m)
        self.assertEqual(self.eskalationen(), [(f"{self.p}:A1", "runden_erschoepft", 1, "phase_beendet")])

    def test_eine_eskalation_je_gegenstand_bestand_der_barriere(self):
        self.fristen(45)
        vorher = self.alles_gesendet()
        with kern.transaktion() as db:
            for tabelle in ("p2_fristen", "eskalationen", "eskalation_empfaenger"):
                db.execute(f"DELETE FROM {tabelle}")  # Bestand vor S-574
            for _ in range(2):
                kern._schritt_eskalationen(db, set())
        self.assertEqual(self.fristen(60), [], "weder erinnert noch eskaliert die Barriere noch einmal")
        self.assertEqual(self.alles_gesendet(), vorher)
        self.assertEqual(self.eskalationen(), [(f"{self.p}:A1", "barriere_frist", 1, "")])
        self.scheitern("a", 61)
        self.assertEqual(self.fristen(62), [])
        self.assertEqual(self.fristen(120), ["erinnert"], "die neue Runde hat ihre Frist")

    def test_eine_eskalation_je_gegenstand_bestand_der_runden(self):
        with kern.transaktion() as db:
            db.executemany("INSERT INTO p2_runden (planung, ebene, bezug, stufe, anlass, ts) VALUES (?, 'team', 'A1', 'pruefung', ?, ?)",
                           [(self.p, a, START.isoformat()) for a in "abcd"])
        self.assertNotIn("eskaliert", self.fristen(45))
        self.assertEqual((self.gesendet(self.p), self.eskalationen()), ([], [(f"{self.p}:A1", "runden_erschoepft", 1, "")]))

    def test_eine_eskalation_je_gegenstand_ticket_aus_dem_bestand_meldet_je_runde(self):
        kennung = self.geloest()
        with kern.transaktion() as db:
            tickets._vermerken(db, tickets.lesen(db, kennung), "faellig")  # vor S-574 ohne Text
            self.assertEqual(tickets.nachfuehren(db, self.m, self.jetzt + timedelta(minutes=99)), [], "in seiner Runde gilt er")
        self.jetzt += timedelta(minutes=60)
        self.tun(tickets.zustand_pruefen, "a1-po", kennung)
        with kern.transaktion() as db:
            self.assertEqual(tickets.nachfuehren(db, self.m, self.jetzt + timedelta(minutes=99)), [(kennung, "faellig")])

    def alles_gesendet(self):
        with kern.lesen() as db:
            return db.execute("SELECT COUNT(*) FROM nachrichten WHERE vorgang = ? AND von = 'planung'", (self.p,)).fetchone()[0]

    def test_eine_eskalation_je_gegenstand_endet_und_ist_danach_wieder_moeglich(self):
        self.fristen(45)
        with kern.transaktion() as db:
            db.execute("INSERT INTO planung_fertig VALUES (?, ?, 'A1', 'a1-po', ?)", (self.p, p2.MARKE["team"], kern.jetzt_iso()))
        self.fristen(46)
        self.assertEqual(self.eskalationen(), [(f"{self.p}:A1", "barriere_frist", 1, "schritt_1_fertig")])
        with kern.transaktion() as db:
            self.assertEqual(eskalation.aufnehmen(db, f"{self.p}:A1", "barriere_frist", E_PO)[1], True)
            p2.zuruecksetzen(db, self.p)
        self.assertEqual([e[3] for e in self.eskalationen()], ["schritt_1_fertig", "impuls"])

    def test_eine_eskalation_je_gegenstand_negativ_offenes_ticket(self):
        self.anlegen()
        self.assertEqual(self.fristen(999), [], "die Uhr ruht (D-1)")
        self.assertEqual(self.eskalationen(), [])

    def test_eine_eskalation_je_gegenstand_anderer_empfaenger_naechste_stufe(self):
        with kern.transaktion() as db:
            erste = eskalation.aufnehmen(db, "G", "barriere_frist", "stabs-agent")
            self.assertEqual(eskalation.aufnehmen(db, "G", "runden_erschoepft", "gruender", 4), (erste[0], True), "dieselbe Eskalation, nächste Stufe")
            self.assertEqual(eskalation.aufnehmen(db, "G", "runden_erschoepft", "gruender", 4), (erste[0], False))
            self.assertFalse(eskalation.beenden(db, "G", "x", "barriere_frist"), "nur, wenn sie den Grund noch trägt")
            self.assertNotEqual(eskalation.aufnehmen(db, "H", "barriere_frist", "stabs-agent")[0], erste[0], "anderer Gegenstand, eigene Eskalation")
            with self.assertRaises(sqlite3.IntegrityError):
                db.execute("INSERT INTO eskalationen (id, gegenstand, grund, seit) VALUES ('ES-99', 'G', 'x', 'x')")
            self.assertTrue(eskalation.beenden(db, "G", "x"))
            self.assertFalse(eskalation.beenden(db, "G", "x"))

    def test_eine_eskalation_je_gegenstand_offene_wird_nicht_noch_einmal_faellig(self):
        self.jetzt = START + timedelta(minutes=60)
        with kern.transaktion() as db:
            eskalation.aufnehmen(db, self.sid, "x", E_PO)
            self.assertEqual(tickets.eskalation_faellig(db, [(g, START.isoformat(), 30) for g in (self.sid, self.p)], (), self.jetzt), [self.p])

    def test_eine_eskalation_je_gegenstand_am_ticket_und_je_runde_eine_frist(self):
        kennung = self.geloest()
        for runde in (2, 3, 4):
            self.jetzt += timedelta(minutes=60)
            ticket = self.tun(tickets.zustand_pruefen, "a1-po", kennung)
            self.assertEqual(ticket["runde"], runde)
            self.assertEqual(ticket["faellig"], (self.jetzt + timedelta(minutes=20)).isoformat(timespec="seconds"))
            with kern.transaktion() as db:
                self.assertEqual(tickets.nachfuehren(db, self.m, self.jetzt + timedelta(minutes=19)), [])
                self.assertEqual(tickets.nachfuehren(db, self.m, self.jetzt + timedelta(minutes=20)), [(kennung, "faellig")])
                self.assertEqual(tickets.nachfuehren(db, self.m, self.jetzt + timedelta(minutes=21)), [], "je Runde einmal")
            self.tun(tickets.beginnen, BETRIEB, kennung)
            self.tun(tickets.norm_pruefen, E_AM, kennung, "in_ordnung", "R-1")
            self.tun(tickets.loesen, BETRIEB, kennung, "weiterer Weg")
        for _ in range(2):
            self.tun(tickets.zustand_pruefen, "a1-po", kennung)
        self.assertEqual((self.gesendet(self.sid), self.eskalationen()), ([E_PO], [(kennung, "ticket_runden", 1, "")]))
        self.tun(tickets.ablehnen, E_PO, kennung, "die Story ändern")
        self.assertEqual(self.eskalationen(), [(kennung, "ticket_runden", 1, "abgelehnt")])


class EineEskalationAlleWege(FirmaTest):
    """S-574 (D-2), Befund der Kriterienprüfung: Auch die Weigerung in P1 (`zielphase._weigerung_schreiben`) und die `escalation.raise` eines Agenten über
    `bus.code_senden` stehen in der einen Zeile je Gegenstand. Der Gegenstand ist der Vorgang, wie bei der Staffel."""

    def esk_zeilen(self, gegenstand):
        with kern.lesen() as db:
            return [tuple(z) for z in db.execute("SELECT grund, stufe, ende != '' FROM eskalationen WHERE gegenstand = ? ORDER BY rowid", (gegenstand,))]

    def esk_empfaenger(self, gegenstand):
        with kern.lesen() as db:
            return sorted(z["an"] for z in db.execute("SELECT p.an FROM eskalation_empfaenger p JOIN eskalationen e ON e.id = p.eskalation WHERE e.gegenstand = ?",
                                                      (gegenstand,)))

    def anlass_beenden(self):
        with kern.im_kontext(kern.plattform_kontext("takt")):
            eskalation.anlass_beenden()

    def zielvorgang(self, kennung):
        ts = kern.jetzt_iso()
        with kern.transaktion() as db:
            db.execute("INSERT INTO ziel_vorgaenge (id, thema, stand, ersteller, eroeffnet_von, auftrag, stufe, seit, erstellt) VALUES (?, ?, 'offen', ?, 'mensch:gruender', '', 0, ?, ?)",
                       (kennung, f"Thema {kennung}", kern.STAB_AGENT, ts, ts))

    def weigern(self, vorgang, *gruende):
        with kern.transaktion() as db:
            zielphase._weigerung_schreiben(db, vorgang, [("pruefung", grund) for grund in gruende])

    def an_gruender(self, vorgang):
        with kern.lesen() as db:
            return [z["code"] for z in db.execute("SELECT code FROM nachrichten WHERE an = 'gruender' AND vorgang = ? ORDER BY rowid", (vorgang,))]

    def test_s574_weigerung_in_p1_steht_in_der_einen_eskalation(self):
        self.zielvorgang("ZV-901")
        self.weigern("ZV-901", "k2_hash_fehlt")
        self.assertEqual((self.an_gruender("ZV-901"), self.esk_zeilen("ZV-901")), (["info.system.notice"], []), "eine Meldung ohne Eskalation steht nicht in der Tabelle")
        self.weigern("ZV-901", "sicherheit_treffer")
        self.weigern("ZV-901", "zielrunden_erschoepft")
        self.assertEqual(self.an_gruender("ZV-901"), ["info.system.notice", "escalation.raise", "escalation.raise"], "Gruender bekommt jeden Fall, wie aus melden")
        self.assertEqual(self.esk_zeilen("ZV-901"), [(eskalation.P1_WEIGERUNG, 1, 0)], "geänderter Grund: dieselbe Eskalation")
        self.assertEqual(self.esk_empfaenger("ZV-901"), ["gruender"])

    def test_s574_weigerung_in_p1_endet_mit_ihrem_anlass(self):
        self.zielvorgang("ZV-901")
        self.weigern("ZV-901", "sicherheit_treffer")
        self.anlass_beenden()
        self.assertEqual(self.esk_zeilen("ZV-901"), [(eskalation.P1_WEIGERUNG, 1, 0)], "solange die escalation.raise bei Gruender offen ist")
        with kern.transaktion() as db:
            db.execute("UPDATE nachrichten SET status = 'erledigt' WHERE an = 'gruender' AND vorgang = 'ZV-901'")
        self.anlass_beenden()
        self.assertEqual(self.esk_zeilen("ZV-901"), [(eskalation.P1_WEIGERUNG, 1, 1)])
        self.weigern("ZV-901", "sicherheit_treffer")
        self.assertEqual([ende for _, _, ende in self.esk_zeilen("ZV-901")], [1, 0], "danach ist wieder eine möglich")

    def test_s574_weigerung_in_p1_gehoert_zur_staffel_am_selben_zv(self):
        self.zielvorgang("ZV-902")
        with kern.transaktion() as db:
            bus.plattform_senden(db, "plattform", "Stab", "escalation.raise", "ZV-902", "Ein gültiger Zielentwurf bleibt aus.")
        with kern.lesen() as db:
            vorher = dict(db.execute("SELECT * FROM eskalationen WHERE gegenstand = 'ZV-902'").fetchone())
        self.weigern("ZV-902", "sicherheit_treffer")
        self.anlass_beenden()
        with kern.lesen() as db:
            zeilen = [dict(z) for z in db.execute("SELECT * FROM eskalationen WHERE gegenstand = 'ZV-902'")]
        self.assertEqual(len(zeilen), 1, "neben der Staffel keine zweite")
        self.assertEqual({f: zeilen[0][f] for f in ("id", "stufe", "runde", "nachricht", "ende")}, {f: vorher[f] for f in ("id", "stufe", "runde", "nachricht", "ende")},
                         "die Staffel bleibt, wie sie ist")
        self.assertEqual(self.esk_empfaenger("ZV-902"), sorted([kern.STAB_AGENT, "gruender"]))
        self.assertEqual(self.an_gruender("ZV-902"), ["escalation.raise"])

    def test_s574_code_senden_eskalation_steht_in_der_einen_eskalation(self):
        story = self.story_bereit(freigeben=False)
        with self.als("a1-autor-2"):
            self.ok(bus.code_senden("a1-teamcoach", "info.share", story))
        self.assertEqual(self.esk_zeilen(story), [], "nur escalation.raise ist eine Eskalation")
        with self.als("a1-autor-1"):
            self.ok(bus.code_senden("a1-po", "escalation.raise", story))
            self.nein(bus.code_senden("a1-po", "escalation.raise", story), "duplikat")
        with self.als("a1-autor-2"):
            self.ok(bus.code_senden("a1-po", "escalation.raise", story))
        self.assertEqual((self.esk_zeilen(story), self.esk_empfaenger(story)), ([(eskalation.AGENT_CODE, 1, 0)], ["a1-po"]),
                         "derselbe Empfänger: keine zweite, auch nicht von einem anderen Agenten")
        with self.als("a1-autor-1"):
            self.ok(bus.code_senden("a1-teamcoach", "escalation.raise", story))
        self.assertEqual(self.esk_zeilen(story), [(eskalation.AGENT_CODE, 2, 0)], "ein anderer Empfänger ist die nächste Stufe derselben")
        self.assertEqual(self.esk_empfaenger(story), ["a1-po", "a1-teamcoach"])

    def test_s574_code_senden_eskalation_endet_mit_ihrem_anlass(self):
        story = self.story_bereit(freigeben=False)
        with self.als("a1-autor-1"):
            kennung = self.ok(bus.code_senden("a1-po", "escalation.raise", story))["id"]
        self.anlass_beenden()
        self.assertEqual(self.esk_zeilen(story), [(eskalation.AGENT_CODE, 1, 0)], "solange die escalation.raise offen ist")
        with kern.transaktion() as db:
            db.execute("UPDATE nachrichten SET status = 'erledigt' WHERE id = ?", (kennung,))
        self.anlass_beenden()
        self.assertEqual(self.esk_zeilen(story), [(eskalation.AGENT_CODE, 1, 1)])
        with self.als("a1-autor-2"):
            self.ok(bus.code_senden("a1-po", "escalation.raise", story))
        self.assertEqual([ende for _, _, ende in self.esk_zeilen(story)], [1, 0], "danach ist wieder eine möglich")

    def test_s574_code_senden_ein_grund_des_agenten_ersetzt_keinen_der_plattform(self):
        story = self.story_bereit(freigeben=False)
        with kern.transaktion() as db:
            eskalation.aufnehmen(db, story, "ticket_runden", E_PO, 4)
        with self.als("a1-autor-1"):
            self.ok(bus.code_senden("a1-po", "escalation.raise", story))
        self.assertEqual(self.esk_zeilen(story), [("ticket_runden", 2, 0)], "der Grund, der eine Entscheidung braucht, bleibt")
        self.assertEqual(self.esk_empfaenger(story), ["a1-po", E_PO])
        with kern.transaktion() as db:
            db.execute("UPDATE nachrichten SET status = 'erledigt' WHERE vorgang = ?", (story,))
        self.anlass_beenden()
        self.assertEqual(self.esk_zeilen(story), [("ticket_runden", 2, 0)], "und endet nicht mit der Nachricht des Agenten")

    # Nachbesserung S-574, Befunde 5 und 6: erst der Agent, dann die Plattform am selben Gegenstand.

    def agent_eskaliert(self):
        story = self.story_bereit(freigeben=False)
        with self.als("a1-autor-1"):
            agent = self.ok(bus.code_senden("a1-teamcoach", "escalation.raise", story))["id"]
        self.assertEqual(self.esk_zeilen(story), [(eskalation.AGENT_CODE, 1, 0)])
        return story, agent

    def staffel_zeile(self, story):
        with kern.lesen() as db:
            zeilen = [dict(z) for z in db.execute("SELECT * FROM eskalationen WHERE gegenstand = ?", (story,))]
            raise_po = [z["von"] for z in db.execute("SELECT von FROM nachrichten WHERE an = 'a1-po' AND code = 'escalation.raise' AND vorgang = ?", (story,))]
        self.assertEqual(len(zeilen), 1, "eine Eskalation je Gegenstand, auch nach der Staffel")
        return zeilen[0], raise_po

    def test_s574_befund_agentenzeile_haelt_die_grenze_der_fortsetzungen_nicht_auf(self):
        story, agent = self.agent_eskaliert()
        with kern.im_kontext(kern.plattform_kontext("takt")), kern.transaktion() as db:
            kennung = takt._grenze_eskalieren(db, story, "Grenze der Fortsetzungen")
        self.assertIsNotNone(kennung, "die escalation.raise eines Agenten unterdrückt die Staffel nicht")
        zeile, raise_po = self.staffel_zeile(story)
        self.assertEqual((zeile["id"], zeile["stufe"], zeile["runde"], zeile["empfaenger"], zeile["ende"]), (kennung, 1, 1, "a1-po", ""),
                         "die Staffel übernimmt dieselbe Zeile als erste Stufe")
        self.assertNotIn(zeile["nachricht"], ("", agent))
        self.assertEqual(raise_po, ["plattform"])

    def test_s574_grund_der_plattform_haelt_die_grenze_weiter_auf(self):
        story = self.story_bereit(freigeben=False)
        with kern.transaktion() as db:
            eskalation.aufnehmen(db, story, "ticket_runden", E_PO, 4)
        with self.als("a1-autor-1"):
            self.ok(bus.code_senden("a1-teamcoach", "escalation.raise", story))
        with kern.im_kontext(kern.plattform_kontext("takt")), kern.transaktion() as db:
            self.assertIsNone(takt._grenze_eskalieren(db, story, "Grenze der Fortsetzungen"), "eine offene der Plattform bleibt, wo sie ist")
        self.assertEqual(self.esk_zeilen(story), [("ticket_runden", 2, 0)])

    def test_s574_befund_agentenzeile_haelt_die_eskalation_des_hindernisses_nicht_auf(self):
        story, _ = self.agent_eskaliert()
        with kern.lesen() as db:
            eintrag = db.execute("SELECT * FROM eintraege WHERE id = ?", (story,)).fetchone()
        hindernis = {"id": "HN-901", "ts": kern.jetzt_iso(), "art": "ticket", "kennung": "TK-901"}
        with mock.patch.object(backlog, "hindernisse_blockiert", lambda db: [(eintrag, hindernis)]), \
                mock.patch.object(backlog, "hindernis_ausgang", lambda *a: None), \
                mock.patch.object(fristuhr, "verstrichen_min", lambda *a: 10 ** 6), \
                kern.im_kontext(kern.plattform_kontext("takt")):
            reaktionen = takt._hindernisse_fuehren(kern.modell())
        self.assertEqual([(r["story"], r["reaktion"]) for r in reaktionen], [(story, "eskaliert")], "blockiert über die Frist: die Staffel geht los")
        zeile, raise_po = self.staffel_zeile(story)
        self.assertEqual((zeile["id"], zeile["stufe"], zeile["runde"], zeile["empfaenger"]), (reaktionen[0]["eskalation"], 1, 1, "a1-po"))
        self.assertEqual(raise_po, ["plattform"])

    def test_s574_befund_agentenzeile_haelt_die_eskalation_der_barriere_nicht_auf(self):
        """Nachbesserung S-574, Befund 3: `tickets.eskalation_faellig` (Barriere, S-564) prüft wie Grenze und Hindernis nur, ob eine Eskalation offen ist, die die
        Plattform aufhält. Die `escalation.raise` eines Agenten über `bus.code_senden` an Story oder Planung (PL-n) unterdrückt sie nicht."""
        story, _ = self.agent_eskaliert()
        plan = self.planung_von(story)["id"]
        with self.als("a1-autor-1"):
            self.ok(bus.code_senden("a1-po", "escalation.raise", plan))
        self.assertEqual(self.esk_zeilen(plan), [(eskalation.AGENT_CODE, 1, 0)])
        jetzt = kern.jetzt()
        seit = (jetzt - timedelta(minutes=60)).isoformat(timespec="seconds")
        barrieren = [(story, seit, 30), (plan, seit, 30)]
        with kern.lesen() as db:
            self.assertEqual(tickets.eskalation_faellig(db, barrieren, (), jetzt), [story, plan], "die Zeile des Agenten hält die Barriere nicht auf")
        with kern.transaktion() as db:
            eskalation.aufnehmen(db, story, "ticket_runden", E_PO, 4)
            self.assertEqual(tickets.eskalation_faellig(db, barrieren, (), jetzt), [plan], "ein Grund der Plattform am Gegenstand hält sie weiter auf")


class Auskunft(TicketTest):
    """S-577: `./firma ticket liste`, der Weg zu `tickets.hindernis`."""

    def befehl(self):
        ausgabe = io.StringIO()
        with contextlib.redirect_stdout(ausgabe):
            contextvars.copy_context().run(cli.main, ["ticket", "liste"])
        return ausgabe.getvalue()

    def test_liste_zeigt_tickets_und_hindernis(self):
        with self.als(None):
            self.assertEqual(self.ok(tickets.liste_mensch("gruender")), {"tickets": [], "hindernisse": {}})
        kennung = self.anlegen()
        with self.als(None):
            text, daten = self.befehl(), self.ok(tickets.liste_mensch("gruender"))
        self.assertTrue(text.startswith("DECIDED") and kennung in text, text)
        self.assertEqual(daten["hindernisse"], {self.sid: {"art": "ticket", "bezug": kennung}})
        self.assertEqual([(t["id"], t["bearbeiter"], t["status"]) for t in daten["tickets"]], [(kennung, BETRIEB, "offen")])
        self.tun(tickets.ablehnen, BETRIEB, kennung, "nicht umsetzbar")
        with self.als(None):
            self.assertEqual(self.ok(tickets.liste_mensch("gruender"))["hindernisse"], {}, "geschlossen hindert nicht")

    def test_negativ_nur_der_gruender_im_eigenen_terminal(self):
        for agent in (BETRIEB, "stabs-agent", "unternehmensarchitekt"):
            with self.als(agent):
                self.nein(tickets.liste_mensch("gruender"), "nur_gruender_terminal")
        for art in ("chat", "dauerauftrag", "vollmacht"):
            with kern.im_kontext(architekt(art)):
                self.nein(tickets.liste_mensch("gruender"), "nur_gruender_terminal")


# --- S-569, Rechte-Teil: Werkzeuge der Ticketverben und ihre Schalter, ausgeliefert aus ----------------------------

def befehl(*argumente):
    """Ein Aufruf der CLI im selben Prozess, in einer eigenen Kopie des Kontexts. Liefert die Ausgabe."""
    ausgabe = io.StringIO()
    with contextlib.redirect_stdout(ausgabe):
        contextvars.copy_context().run(cli.main, list(argumente))
    return ausgabe.getvalue()


class S569Test(TicketTest):
    """Die Schalter setzt hier nur die Fixture, über den Weg des Gründers im eigenen Terminal."""

    def ein(self, *rechte):
        with self.als(None):
            for recht in rechte:
                self.ok(tickets.einschalten_mensch("gruender", recht, "Fixture"))

    def an(self, recht):
        with kern.lesen() as db:
            return tickets.recht_an(db, recht)

    def alle_an(self):
        return [r for r in tickets.RECHTE if self.an(r)]

    def werkzeug(self, recht, agent, *argumente):
        with self.als(agent):
            return getattr(tickets, f"ticket_{recht}")(*argumente)

    def status(self, kennung):
        with kern.lesen() as db:
            return tickets.lesen(db, kennung)["status"]

    def zeile(self, recht, stand):
        with kern.transaktion() as db:
            db.execute("INSERT INTO ticket_rechte (id, recht, stand, grund, mensch, ts) VALUES (?, ?, ?, 'g', 'gruender', ?)",
                       (kern.neue_id(db, "TKR"), recht, stand, kern.jetzt_iso()))


class S569Schalter(S569Test):
    def test_s569_ausgeliefert_ist_jedes_recht_aus(self):
        self.assertEqual(tickets.RECHTE, ("beginnen", "loesen", "ablehnen", "wieder_oeffnen", "schliessen", "entfallen"))
        self.assertIn("075_ticket_rechte", [name for name, _ in kern.MIGRATIONEN])
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM ticket_rechte").fetchone()[0], 0)
        self.assertEqual(self.alle_an(), [])

    def test_s569_unlesbarer_oder_fremder_wert_ist_aus_und_die_letzte_zeile_gilt(self):
        for stand in ("AN", "ja", "", "true", " an", "an "):
            self.zeile("beginnen", stand)
            self.assertFalse(self.an("beginnen"), repr(stand))
        self.zeile("beginnen", "an")
        self.assertTrue(self.an("beginnen"))
        self.zeile("beginnen", "kaputt")
        self.assertFalse(self.an("beginnen"), "die letzte Zeile gilt, unlesbar ist aus")
        self.zeile("loesen", "an")
        self.assertEqual(self.alle_an(), ["loesen"], "je Recht ein eigener Schalter")
        for recht in ("gibt_es_nicht", "zustand_pruefen", "neu_zuweisen", ""):
            self.zeile(recht, "an")
            self.assertFalse(self.an(recht), recht)
        leer = sqlite3.connect(":memory:")
        self.addCleanup(leer.close)
        leer.row_factory = sqlite3.Row
        self.assertFalse(tickets.recht_an(leer, "beginnen"), "ohne Tabelle aus")

    def test_s569_einschalten_nur_mit_bekanntem_recht_und_grund(self):
        with self.als(None):
            for recht in ("", "gibt_es_nicht", "zustand_pruefen", "neu_zuweisen", None):
                self.nein(tickets.einschalten_mensch("gruender", recht, "g"), "recht_unbekannt")
            for grund in ("", "  ", None):
                self.nein(tickets.einschalten_mensch("gruender", "beginnen", grund), "pflichtfeld_leer:grund")
            self.nein(tickets.einschalten_mensch("gruender", "beginnen", "x" * (planung.GO_TEXT_MAX + 1)), "text_zu_lang:grund")
        self.assertEqual(self.alle_an(), [])

    def test_s569_ausschalten_nimmt_das_recht_zurueck(self):
        kennung = self.anlegen()
        self.ein("beginnen")
        self.assertEqual(self.alle_an(), ["beginnen"])
        with self.als(None):
            self.ok(tickets.ausschalten_mensch("gruender", "beginnen", "Befund im Betrieb"))
        self.assertEqual(self.alle_an(), [])
        self.nein(self.werkzeug("beginnen", BETRIEB, kennung), "ticket_recht_aus")
        self.assertEqual(self.status(kennung), "offen")
        ein, aus = self.letzter("ticket.einschalten"), self.letzter("ticket.ausschalten")
        self.assertEqual((ein["agent"], aus["agent"], ein["daten"]["recht"], aus["daten"]["stand"]), ("mensch:gruender", "mensch:gruender", "beginnen", "aus"))
        self.assertNotIn("Befund im Betrieb", json.dumps(aus["daten"], ensure_ascii=False), "der Grund steht nur in der Tabelle")

    def test_s569_kein_agentenweg_setzt_einen_schalter(self):
        """Je Recht und je Richtung: Agent, Architektenweg (Chat, Dauerauftrag, Vollmacht), Stab-Sitzung, fehlendes Terminal und das Sparring verweigert
        `nur_gruender_terminal`, vor jeder anderen Prüfung."""
        wege = set()
        for recht in tickets.RECHTE:
            for aufruf in (tickets.einschalten_mensch, tickets.ausschalten_mensch):
                for agent in (kern.STAB_AGENT, "unternehmensarchitekt", BETRIEB):
                    with self.subTest(recht=recht, agent=agent), self.als(agent):
                        wege.add(self.nein(aufruf("gruender", recht, "g"), "nur_gruender_terminal")["daten"]["weg"])
                for art in ("chat", "dauerauftrag", "vollmacht"):
                    with self.subTest(recht=recht, art=art), kern.im_kontext(architekt(art)):
                        wege.add(self.nein(aufruf("gruender", recht, "g"), "nur_gruender_terminal")["daten"]["weg"])
                with self.als(None), mock.patch.dict(os.environ, {"COASE_SITZUNG": "S-1"}):
                    wege.add(self.nein(aufruf("gruender", recht, "g"), "nur_gruender_terminal")["daten"]["weg"])
                with self.als(None), mock.patch.object(kern, "terminal_fehlt", lambda *a, **k: "stdin"):
                    wege.add(self.nein(aufruf("gruender", recht, "g"), "nur_gruender_terminal")["daten"]["weg"])
                with self.als(None):
                    wege.add(self.nein(aufruf("sparring", recht, "g"), "nur_gruender_terminal")["daten"]["weg"])
        self.assertEqual(wege, {"agent", "architektenweg", "sitzung", "kein_terminal", "nur_gruender"})
        self.assertEqual(self.alle_an(), [])
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM ticket_rechte").fetchone()[0], 0)

    def test_s569_kein_agent_schaltet_ueber_den_befehl(self):
        for agent in (kern.STAB_AGENT, "unternehmensarchitekt"):
            with self.als(agent):
                for aktion in ("einschalten", "ausschalten"):
                    text = befehl("ticket", aktion, "--recht", "beginnen", "--grund", "g")
                    self.assertTrue(text.startswith("REFUSED nur_gruender_terminal"), text)
        self.assertEqual(self.alle_an(), [])

    def test_s569_schalter_ist_weder_werkzeug_noch_konfiguration_noch_vollmacht(self):
        namen = {f.werkzeug["name"] for p in profile.PLATTFORMEN for f in importlib.import_module(p).WERKZEUGE}
        self.assertEqual({n for n in namen if "schalten" in n}, set())
        self.assertFalse([n for liste in profile.werkzeug_positivliste().values() for n in liste if "schalten" in n])
        for handlung in ("ticket.einschalten", "ticket.ausschalten"):
            self.assertNotIn(handlung, dauerauftrag.HANDLUNGEN, "kein Dauerauftrag trägt es")
            self.assertIsNone(handlung_weg.zeile_fuer(handlung), "keine Zeile von E-16, also keine der Vollmacht")
            self.assertIn(handlung, handlung_weg.CLI_NUR_GRUENDER)
        self.assertIsNone(handlung_weg.AUFRUFSTELLEN["tickets:_schalten"], "nie in der Stab-Sitzung")
        kern.konfiguration_setzen(ticket_rechte={r: "an" for r in tickets.RECHTE})
        self.assertEqual(self.alle_an(), [], "die Konfiguration schaltet nichts")

    def test_s569_befehl_des_gruenders_schaltet_ein_und_aus(self):
        with self.als(None):
            text = befehl("ticket", "einschalten", "--recht", "beginnen", "--grund", "Gründer", "--mensch", "gruender")
        self.assertTrue(text.startswith("DECIDED"), text)
        self.assertEqual(self.alle_an(), ["beginnen"])
        with self.als(None):
            self.assertTrue(befehl("ticket", "einschalten", "--recht", "x", "--grund", "g").startswith("REFUSED recht_unbekannt"))
            self.assertTrue(befehl("ticket", "ausschalten", "--recht", "beginnen", "--grund", "Befund").startswith("DECIDED"))
            self.assertTrue(befehl("ticket", "liste").startswith("DECIDED"), "liste bleibt")
        self.assertEqual(self.alle_an(), [])


class S569Werkzeuge(S569Test):
    def test_s569_werkzeuge_an_bus_und_in_der_positivliste(self):
        namen = [f"ticket_{r}" for r in tickets.RECHTE]
        self.assertEqual([f.werkzeug["name"] for f in tickets.WERKZEUGE], namen)
        self.assertLessEqual(set(namen), {f.werkzeug["name"] for f in bus.WERKZEUGE})
        self.assertLessEqual(set(namen), set(profile.werkzeug_positivliste()["bus"]))
        self.assertFalse([f for f in tickets.WERKZEUGE if f.werkzeug["liest"]])

    def test_s569_aus_bleibt_aus_je_werkzeug_auch_fuer_die_richtige_rolle(self):
        geloest = self.geloest()
        offen = self.anlegen(faehigkeit="datei_kopieren")
        in_arbeit = self.anlegen(faehigkeit="pruefsumme")
        self.tun(tickets.beginnen, BETRIEB, in_arbeit)
        self.tun(tickets.norm_pruefen, E_AM, in_arbeit, "in_ordnung", "R-1")
        with kern.transaktion() as db:
            tickets._vermerken(db, tickets.lesen(db, geloest), "eskaliert", "Runde 4")  # P3.12: danach entscheidet der E-PO
        self.luecken = []
        faelle = (("beginnen", BETRIEB, (offen,)), ("loesen", BETRIEB, (in_arbeit, "Recht am Profil ergänzt")), ("ablehnen", BETRIEB, (offen, "anderer Weg")),
                  ("ablehnen", E_PO, (geloest, "Story ändern")), ("wieder_oeffnen", "a1-po", (geloest, f"{self.sid}:netz", "curl weiter verweigert")),
                  ("schliessen", "a1-po", (geloest,)), ("entfallen", "a1-po", (offen, "Lücke ist weg")))
        for recht, agent, argumente in faelle:
            with self.subTest(recht=recht, agent=agent):
                antwort = self.nein(self.werkzeug(recht, agent, *argumente), "ticket_recht_aus")
                self.assertEqual(antwort["daten"]["recht"], recht)
        self.nein(self.werkzeug("beginnen", BETRIEB, "TK-99"), "ticket_recht_aus")  # vor jeder Prüfung des Verbs
        self.assertEqual([self.status(k) for k in (offen, in_arbeit, geloest)], ["offen", "in_arbeit", "geloest"])
        self.assertEqual([e for e in self.kette() if e["art"] == "tickets.werkzeug"], [])
        self.ein("beginnen")
        self.assertEqual(self.ok(self.werkzeug("beginnen", BETRIEB, offen))["status"], "in_arbeit", "Gegenprobe: eingeschaltet geht derselbe Aufruf")

    def test_s569_je_recht_ein_eigener_schalter(self):
        self.ein("beginnen")
        kennung = self.anlegen()
        self.nein(self.werkzeug("ablehnen", BETRIEB, kennung, "nein"), "ticket_recht_aus")
        self.ok(self.werkzeug("beginnen", BETRIEB, kennung))
        self.nein(self.werkzeug("loesen", BETRIEB, kennung, "Weg"), "ticket_recht_aus")
        self.assertEqual(self.status(kennung), "in_arbeit")

    def test_s569_beginnen_und_loesen_nur_der_bearbeiter(self):
        self.ein("beginnen", "loesen")
        kennung = self.anlegen()
        self.nein(self.werkzeug("beginnen", "a1-po", kennung), "nur_bearbeiter")
        self.nein(self.werkzeug("beginnen", BETRIEB, "TK-99"), "ticket_unbekannt")
        self.assertEqual(self.ok(self.werkzeug("beginnen", BETRIEB, kennung))["status"], "in_arbeit")
        self.nein(self.werkzeug("loesen", BETRIEB, kennung, "Weg"), "normpruefung_offen")
        self.tun(tickets.norm_pruefen, E_AM, kennung, "in_ordnung", "R-1")
        self.nein(self.werkzeug("loesen", "a1-po", kennung, "Weg"), "nur_bearbeiter")
        self.nein(self.werkzeug("loesen", BETRIEB, kennung, " "), "pflichtfeld_leer:loesung")
        daten = self.ok(self.werkzeug("loesen", BETRIEB, kennung, "Recht am Profil ergänzt"))
        self.assertEqual((daten["id"], daten["status"], daten["recht"]), (kennung, "geloest", "loesen"))
        eintrag = self.letzter("tickets.werkzeug")
        self.assertEqual((eintrag["agent"], eintrag["daten"]["recht"], eintrag["daten"]["id"], eintrag["daten"]["status"]), (BETRIEB, "loesen", kennung, "geloest"))

    def test_s569_ablehnen_nur_der_bearbeiter_und_nach_runde_4_nur_der_e_po(self):
        self.ein("ablehnen")
        kennung = self.anlegen()
        self.luecken = [self.luecke()]
        self.nein(self.werkzeug("ablehnen", "a1-po", kennung, "nein"), "nur_bearbeiter")
        self.nein(self.werkzeug("ablehnen", BETRIEB, kennung, ""), "pflichtfeld_leer:grund")
        daten = self.ok(self.werkzeug("ablehnen", BETRIEB, kennung, "anderer Weg"))
        self.assertEqual((daten["status"], daten["ausgang"]), ("geschlossen", "abgelehnt"))
        geloest = self.geloest()
        with kern.transaktion() as db:
            tickets._vermerken(db, tickets.lesen(db, geloest), "eskaliert", "Runde 4")
        for agent in (BETRIEB, "a1-po", E_AM):
            with self.subTest(agent=agent):
                self.nein(self.werkzeug("ablehnen", agent, geloest, "nein"), "nur_e_po")
        self.assertEqual(self.ok(self.werkzeug("ablehnen", E_PO, geloest, "Story ändern"))["ausgang"], "abgelehnt")

    def test_s569_wieder_oeffnen_und_schliessen_nur_der_t_po_des_anfragenden_teams(self):
        self.ein("schliessen", "wieder_oeffnen")
        kennung = self.geloest()
        self.nein(self.werkzeug("schliessen", "a1-po", kennung), "erwartet_fehlt")
        self.nein(self.werkzeug("wieder_oeffnen", "a1-po", kennung, "gefällt nicht", "Text"), "kriterium_unbekannt")
        self.nein(self.werkzeug("wieder_oeffnen", BETRIEB, kennung, f"{self.sid}:netz", "Text"), "nur_anfragend")
        daten = self.ok(self.werkzeug("wieder_oeffnen", "a1-po", kennung, f"{self.sid}:netz", "curl weiter verweigert"))
        self.assertEqual((daten["status"], daten["runde"]), ("offen", 2))
        self.tun(tickets.beginnen, BETRIEB, kennung)
        self.tun(tickets.norm_pruefen, E_AM, kennung, "in_ordnung", "R-1")
        self.tun(tickets.loesen, BETRIEB, kennung, "zweiter Weg")
        self.luecken = []
        for agent in (BETRIEB, "q1-po", E_PO):
            with self.subTest(agent=agent):
                self.nein(self.werkzeug("schliessen", agent, kennung), "nur_anfragend")
        daten = self.ok(self.werkzeug("schliessen", "a1-po", kennung))
        self.assertEqual((daten["status"], daten["ausgang"]), ("geschlossen", "erledigt"))

    def test_s569_der_bearbeiter_schliesst_auch_als_anfragender_nicht(self):
        self.ein("schliessen")
        kennung = self.geloest()
        self.luecken = []
        with kern.transaktion() as db:
            db.execute("UPDATE tickets SET anfragend = bearbeiter WHERE id = ?", (kennung,))
        self.nein(self.werkzeug("schliessen", BETRIEB, kennung), "bearbeiter_schliesst_nicht")
        self.assertEqual(self.status(kennung), "geloest")

    def test_s569_entfallen_nur_der_t_po_und_nur_ohne_luecke(self):
        self.ein("entfallen")
        kennung = self.anlegen()
        self.luecken = [self.luecke()]
        self.nein(self.werkzeug("entfallen", "a1-po", kennung, "weg"), "erwartet_fehlt")
        self.luecken = []
        self.nein(self.werkzeug("entfallen", BETRIEB, kennung, "weg"), "nur_anfragend")
        self.nein(self.werkzeug("entfallen", "a1-po", kennung, " "), "pflichtfeld_leer:grund")
        daten = self.ok(self.werkzeug("entfallen", "a1-po", kennung, "Lücke ist weg"))
        self.assertEqual((daten["status"], daten["ausgang"]), ("geschlossen", "entfallen"))
