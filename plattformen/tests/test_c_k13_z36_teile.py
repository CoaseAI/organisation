"""Z-40 k13: Die Teile aus Z-36 über Tickets. S-577: Plattformprobe der Prüfbefehle und Betriebsteam. S-576: Erkennung, Vorbereitung, Rechte und Rolle über
Tickets. Kein Prüfbefehl läuft hier, das Ergebnis des Laufs ist eingesetzt; Fristen, Bearbeiter und Schalter sind Werte der Fixture, keine Produktionswerte."""
import copy
import json
import subprocess
import tempfile
from datetime import timedelta
from pathlib import Path
from unittest import mock

from hilfe import PLATTFORMEN_ORDNER, schreibe_json
from test_ausfuehrbarkeit import Basis

import ausfuehrbarkeit
import dauerauftrag
import guard
import integration
import kern
import plattformprobe
import profile
import prueflauf
import storyfelder
import takt
import tickets

BETRIEB = "q2-referent-1"
MANDAT = "mandates/team-muster.md@0.1"
PRUEFUNG = {"id": "p", "art": "test", "befehl": ["python3", "-m", "unittest"], "zeitlimit_s": 10}
NAME = "probe:p:produkt"


NAMEN = plattformprobe._namen  # die ausgelieferte Funktion, bevor die Fixture sie ersetzt


class Teile(Basis):
    """Eine Story mit dem Prüfbefehl p im Produkt `produkt`; der Lauf liefert `self.lauf`."""

    def setUp(self):
        super().setUp()
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.echt, self.schalter_echt = (json.loads(d.read_text(encoding="utf-8")) for d in (tickets.DATEI, Path(plattformprobe.__file__).with_name("plattformprobe.json")))  # S-869: die ausgelieferte Datei, nicht die Kopie der Testhilfe
        self.daten, self.schalter = Path(temp.name) / "tickets.json", Path(temp.name) / "plattformprobe.json"
        self.befehle, self.lauf, self.laeufe, self.kopf = [["python3", "-m", "unittest"]], {"ergebnis": "gruen", "grund": "", "ausgabe": ""}, [], "a" * 40
        self.definition, self.beginn, self.namen = dict(PRUEFUNG), kern.jetzt(), set()

        def commit_pruefen(name, produkt, commit, m, module=False):
            self.laeufe.append((name, produkt, commit))
            self.module_verlangt = module
            return self.lauf
        for ziel, name, wert in ((tickets, "DATEI", self.daten), (plattformprobe, "DATEI", self.schalter), (plattformprobe, "_kopf", lambda p: self.kopf),
                                 (plattformprobe, "_namen", lambda p, c: self.namen),
                                 (prueflauf, "commit_pruefen", commit_pruefen), (prueflauf, "pruefungen", lambda m: {"p": self.definition})):
            flicken = mock.patch.object(ziel, name, wert)
            flicken.start()
            self.addCleanup(flicken.stop)
        self.team(MANDAT)
        self.tickets_daten()
        self.schalten(True)

    def team(self, mandat):
        roh = json.loads(kern.modell_pfad().read_text(encoding="utf-8"))
        for team in roh["teams"]:
            if team["id"] == "Q2":
                team["mandate"] = mandat
            if team["id"] == "A1":
                team["produkte"] = ["produkt"]
        schreibe_json(kern.modell_pfad(), roh)

    def tickets_daten(self, **mehr):
        schreibe_json(self.daten, {**self.echt, "fristen": {"standard": 10, "normal": 20, "groesser": 30}, "bearbeiter": BETRIEB,
                                   "betriebsteam": {"team": "Q2", "mandat": MANDAT}, **mehr})

    def schalten(self, an):
        schreibe_json(self.schalter, {**self.schalter_echt, "eingeschaltet": an, "abstand_min": 60})

    def takt(self):
        return plattformprobe.takt(kern.modell())

    def tickets(self):
        with kern.lesen() as db:
            return [dict(z) for z in db.execute("SELECT * FROM tickets ORDER BY rowid")]

    def arten(self):
        return {l["faehigkeit"]: l["art"] for l in self.abgleich()}

    def spaeter(self, minuten):
        """Der Takt läuft so viele Minuten nach dem Beginn des Tests."""
        zeit = self.beginn + timedelta(minutes=minuten)
        flicken = mock.patch.object(kern, "jetzt", lambda: zeit)
        flicken.start()
        self.addCleanup(flicken.stop)

    def rot(self, ausgabe, grund="exit 1"):
        self.lauf = {"ergebnis": "rot", "grund": grund, "ausgabe": ausgabe}


class Plattformprobe(Teile):
    def test_plattformprobe_pruefbefehle(self):
        self.assertEqual(self.arten(), {NAME: "probe"}, "ohne Probe gesperrt")
        self.assertEqual(self.tore(), ["voraussetzung_offen"] * 3)
        self.rot("ModuleNotFoundError: No module named 'cryptography'\n")
        self.takt()
        self.assertEqual(self.laeufe, [("p", "produkt", self.kopf)])
        (ticket,) = self.tickets()
        self.assertEqual((ticket["luecke"], ticket["art"], ticket["klasse"], ticket["bearbeiter"], ticket["kriterium"]),
                         (NAME, "pruefumgebung", "groesser", BETRIEB, f"{self.sid}:{NAME}"))
        self.assertTrue(ticket["erwartet"])
        self.assertEqual(self.tore(), ["", "", "voraussetzung_offen"], "das Ticket ist ein Ausweg, gelöst ist die Lücke erst nach dem neuen Abgleich")
        self.takt()
        self.assertEqual((len(self.laeufe), len(self.tickets())), (1, 1), "weder eine zweite Probe noch ein zweites Ticket")
        with self.als(BETRIEB), kern.transaktion() as db:
            tickets.beginnen(db, ticket["id"], kern.modell())
            with self.assertRaises(kern.Verweigert) as weigerung:
                tickets.loesen(db, ticket["id"], "Paket ergänzt", kern.modell())
        self.assertEqual(weigerung.exception.grund, "change_offen", "ein größerer Change ist erst eingespielt frei")
        self.definition["zeitlimit_s"] = 20  # der Change ist eingespielt: andere Definition, die Probe läuft neu
        self.assertEqual(self.arten(), {NAME: "probe"})
        self.lauf = {"ergebnis": "gruen", "grund": "", "ausgabe": ""}
        self.takt()
        self.assertEqual(self.arten(), {})
        with self.als(BETRIEB), kern.transaktion() as db:
            tickets.loesen(db, ticket["id"], "Paket ergänzt", kern.modell())
        with self.als("a1-po"), kern.transaktion() as db:
            self.assertEqual(tickets.schliessen(db, ticket["id"], kern.modell())["ausgang"], "erledigt")
        self.assertEqual(self.tore(), ["", "", ""])

    def test_plattformprobe_negativ_rot_ohne_fehlendes_paket_ist_keine_luecke(self):
        self.rot("FAILED (failures=1)\n")
        self.takt()
        self.assertEqual((self.arten(), self.tickets()), ({}, []))

    def test_plattformprobe_negativ_unlesbar_sperrt_ohne_ticket(self):
        for grund in ("zeitlimit", "sandbox_fehlt", "prozess_ueberlebt"):
            self.lauf, self.kopf = {"ergebnis": "fehler", "grund": grund, "ausgabe": ""}, grund
            self.takt()
            self.assertEqual((self.arten(), self.tickets()), ({NAME: "probe"}, []), grund)
        laeufe = len(self.laeufe)
        self.takt()
        self.assertEqual(len(self.laeufe), laeufe, "auf demselben Stand nicht vor dem Abstand")
        self.spaeter(59)
        self.takt()
        self.assertEqual(len(self.laeufe), laeufe)
        self.lauf = {"ergebnis": "gruen", "grund": "", "ausgabe": ""}
        self.spaeter(61)
        self.takt()
        self.assertEqual((len(self.laeufe), self.arten()), (laeufe + 1, {}), "eine vorübergehende Störung sperrt nicht dauerhaft")

    def test_plattformprobe_negativ_kein_dauerlauf_und_kein_verhungern(self):
        roh = json.loads(kern.modell_pfad().read_text(encoding="utf-8"))
        next(t for t in roh["teams"] if t["id"] == "A1")["produkte"] = ["produkt", "zweites"]
        schreibe_json(kern.modell_pfad(), roh)
        self.lauf = {"ergebnis": "fehler", "grund": "keine_sperrdatei", "ausgabe": ""}
        for _ in range(4):
            self.takt()
        self.assertEqual([p for _, p, _ in self.laeufe], ["produkt", "zweites"], "fehlt: nicht in jedem Durchgang wieder")
        self.spaeter(61)
        self.takt()
        self.spaeter(62)
        self.takt()
        self.assertEqual([p for _, p, _ in self.laeufe], ["produkt", "zweites"] * 2, "die älteste zuerst")

    def test_plattformprobe_negativ_eine_verweigerte_haelt_die_naechste_nicht_auf(self):
        with mock.patch.object(prueflauf, "commit_pruefen", side_effect=kern.Verweigert("fehler_x")):
            self.takt()
        self.assertEqual(self.arten(), {NAME: "probe"})
        self.takt()
        self.assertEqual(self.laeufe, [], "als Ergebnis verbucht, erst nach dem Abstand wieder")
        self.kopf = "b" * 40
        with mock.patch.object(prueflauf, "commit_pruefen", side_effect=kern.Verweigert("stop")), self.assertRaises(kern.Verweigert):
            self.takt()

    def test_plattformprobe_negativ_neuer_pflichttest_ist_keine_luecke(self):
        self.definition["befehl"] = ["python3", "-m", "unittest", "tests.test_neu"]
        self.rot("ModuleNotFoundError: No module named 'tests.test_neu'\n")
        self.takt()
        self.assertEqual((self.arten(), self.tickets()), ({}, []))

    def test_plattformprobe_kein_paket(self):
        def urteil(text, namen=(), befehl=("python3", "-m", "pytest")):
            return plattformprobe.bewerten({"ergebnis": "rot", "grund": "exit 1", "ausgabe": text}, befehl, namen)[0]
        self.assertEqual(urteil("No module named 'tests'", befehl=("python3", "-m", "unittest", "tests.test_neu")), "gelaufen")
        self.assertEqual(urteil("No module named 'paket.neu'", {"paket"}), "gelaufen", "produkteigen")
        for text in ("Cannot find module './x'", "Cannot find module '../x'", "Cannot find module '<temp>/x.js'"):
            self.assertEqual(urteil(text), "gelaufen", text)
        self.assertEqual(urteil("No module named pytest"), "fehlt", "der Läufer selbst")
        self.assertEqual(urteil("No module named 'paket.neu'", {"anderes"}), "fehlt")
        self.assertEqual(urteil("No module named 'tests.test_neu'\nNo module named 'cryptography'", {"tests"}), "fehlt")

    def test_plattformprobe_namen_aus_dem_git_des_produkts(self):
        repo = self.schalter.parent / "repo"
        for pfad in ("paket/kern.py", "src/inneres/x.py", "src/einzeln.py", "modul.py", "werkzeug.js", "pytest.ini", "ruff.toml", "jest.config.js", "mypy.json",
                     "cryptography", ".github/x.yml"):
            (repo / pfad).parent.mkdir(parents=True, exist_ok=True)
            (repo / pfad).write_text("x\n", encoding="utf-8")
        (repo / "coverage.py").symlink_to("modul.py")
        for teile in (("init", "-q"), ("add", "-A"), ("-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-q", "--no-verify", "-m", "x")):
            subprocess.run(["git", "-C", str(repo), *teile], check=True, capture_output=True)

        def namen(commit):
            with mock.patch.object(integration, "_repo", lambda p: repo), mock.patch.object(
                    integration, "_git", lambda ordner, *teile: subprocess.run(["git", "-C", str(ordner), *teile], capture_output=True, text=True)):
                return NAMEN("produkt", commit)
        self.assertEqual(namen("HEAD"), {"paket", "src", "inneres", "einzeln", "modul", "werkzeug", ".github"})
        self.assertEqual(namen("0" * 40), set(), "nicht lesbar")
        for text in ("No module named pytest", "Cannot find module 'jest'", "No module named 'ruff'", "No module named 'cryptography'", "No module named 'coverage'"):
            self.assertEqual(plattformprobe.bewerten({"ergebnis": "rot", "grund": "exit 1", "ausgabe": text}, (), namen("HEAD"))[0], "fehlt", text)

    def test_plattformprobe_verwertet_die_module_des_laufs(self):
        self.lauf = {"ergebnis": "rot", "grund": "exit 1", "ausgabe": "…\nFAILED (errors=99)", "module": ["cryptography"]}
        self.takt()
        self.assertEqual((self.module_verlangt, self.arten()), (True, {NAME: "pruefumgebung"}))
        self.lauf, self.kopf = {**self.lauf, "module": []}, "b" * 40
        self.takt()
        self.assertEqual(self.arten(), {}, "die volle Ausgabe zählt, nicht die gekürzte")

    def test_plattformprobe_negativ_gekuerzte_ausgabe(self):
        def urteil(**mehr):
            return plattformprobe.bewerten({"ergebnis": "rot", "grund": "exit 1", "ausgabe": "…\nFAILED (errors=99)", **mehr})
        self.assertEqual(urteil(), ("unlesbar", "ausgabe_gekuerzt"))
        self.assertEqual(urteil(module=None), ("unlesbar", "ausgabe_gekuerzt"))
        self.assertEqual(urteil(module=["cryptography"]), ("fehlt", "paket:cryptography"))
        self.assertEqual(urteil(module=[]), ("gelaufen", ""))

    def test_plattformprobe_module_aus_der_vollen_ausgabe(self):
        datei = self.schalter.parent / "lauf-1.ausgabe"
        datei.write_text("ModuleNotFoundError: No module named 'cryptography'\n" + "x\n" * 50000 + "FAILED (errors=1)\n", encoding="utf-8")
        self.assertEqual(prueflauf.fehlende_module([datei]), ["cryptography"])
        self.assertIsNone(prueflauf.fehlende_module([]))
        self.assertIsNone(prueflauf.fehlende_module([datei.parent / "fehlt"]))

    def test_plattformprobe_bewerten(self):
        def urteil(ergebnis, grund="", ausgabe=""):
            return plattformprobe.bewerten({"ergebnis": ergebnis, "grund": grund, "ausgabe": ausgabe})
        self.assertEqual(urteil("gruen"), ("gelaufen", ""))
        for grund in plattformprobe.FEHLT:
            self.assertEqual(urteil("fehler", grund), ("fehlt", grund))
        self.assertEqual(urteil("rot", "exit 1", "/usr/bin/python3: No module named pytest"), ("fehlt", "paket:pytest"))
        self.assertEqual(urteil("rot", "exit 1", "Error: Cannot find module 'jest'"), ("fehlt", "paket:jest"))
        self.assertEqual(urteil("rot", "exit 127"), ("fehlt", "befehl_fehlt"))
        self.assertEqual(urteil("rot", "exit 1", "assert 1 == 2"), ("gelaufen", ""))
        for ergebnis in ({}, {"ergebnis": "fehler", "grund": "zeitlimit"}, {"ergebnis": "anders"}, {"ergebnis": None}):
            self.assertEqual(plattformprobe.bewerten(ergebnis)[0], "unlesbar")

    def test_plattformprobe_ausgeliefert_an_mit_abstand(self):
        self.assertEqual((self.schalter_echt["eingeschaltet"], self.schalter_echt["abstand_min"]), (True, 60))  # S-869: Werte-Termin 19.12.2026
        schreibe_json(self.schalter, {**self.schalter_echt, "eingeschaltet": False, "abstand_min": None})
        self.rot("No module named 'x'")
        self.assertEqual((self.takt(), self.laeufe, self.arten(), self.tore()), ([], [], {}, ["", "", ""]))

    def test_plattformprobe_negativ_daten_fail_closed(self):
        for daten in ({}, {**self.schalter_echt, "eingeschaltet": "nein"}, {**self.schalter_echt, "version": 2}, {**self.schalter_echt, "mehr": 1}, [],
                      {**self.schalter_echt, "abstand_min": None}, {**self.schalter_echt, "abstand_min": 0}, {**self.schalter_echt, "abstand_min": True}):
            schreibe_json(self.schalter, daten)
            for funktion in (plattformprobe.eingeschaltet, self.abgleich, self.takt):
                with self.assertRaises(kern.Verweigert) as weigerung:
                    funktion()
                self.assertEqual(weigerung.exception.grund, "plattformprobe_ungueltig")

    def test_plattformprobe_negativ_ohne_produkt_bleibt_die_luecke(self):
        roh = json.loads(kern.modell_pfad().read_text(encoding="utf-8"))
        for team in roh["teams"]:
            team.pop("produkte", None)
        schreibe_json(kern.modell_pfad(), roh)
        self.takt()
        self.assertEqual((self.laeufe, self.arten()), ([], {"probe:p:": "probe"}))

    def test_plattformprobe_bestand_bleibt_lauffaehig(self):
        with kern.transaktion() as db:
            db.execute("UPDATE planungen SET ausfuehrbarkeit = 'alt'")
        self.assertEqual((self.takt(), self.laeufe, self.tore()), ([], [], ["", "", ""]))

    def test_plattformprobe_je_durchgang_eine_und_der_takt_ruft_sie(self):
        self.assertIs(takt.plattformprobe, plattformprobe)
        with mock.patch.object(plattformprobe, "faellig", lambda m: [("p", "produkt"), ("p", "zweites")]):
            self.takt()
        self.assertEqual(len(self.laeufe), 1)


class Betriebsteam(Teile):
    def setUp(self):
        super().setUp()
        self.schalten(False)
        self.ablage = False
        self.befehle = []
        self.felder(aendert="go/text.md")

    def test_betriebsteam(self):
        self.assertEqual(self.arten(), {"ablage_go": "ablage_go"})
        with kern.lesen() as db:
            self.assertEqual(tickets.hindernis(db, self.sid), {})
        (kennung,) = self.takt()
        (ticket,) = self.tickets()
        self.assertEqual((ticket["id"], ticket["art"], ticket["bearbeiter"], ticket["klasse"]), (kennung, "ablage_go", BETRIEB, "normal"))
        self.assertEqual(self.tore()[:2], ["", ""])
        with kern.lesen() as db:
            self.assertEqual(tickets.hindernis(db, self.sid), {"art": "ticket", "bezug": kennung})
        self.assertEqual((self.takt(), len(self.tickets())), ([], 1), "idempotent")
        with self.als(BETRIEB), kern.transaktion() as db:
            tickets.ablehnen(db, kennung, "anderer Weg", kern.modell())
        with kern.lesen() as db:
            self.assertEqual(tickets.hindernis(db, self.sid), {})

    def test_betriebsteam_negativ_ohne_mandat_bleibt_der_schritt_des_architekten(self):
        self.team("mandates/q3-plattform.md@0.2")
        self.assertEqual((self.takt(), self.tickets()), ([], []))
        self.assertEqual(self.tore()[0], "voraussetzung_offen")
        self.ok(self.schritt("ablage_go"))
        self.assertEqual(self.tore()[:2], ["", ""], "der Weg nach S-464 gilt weiter")

    def test_betriebsteam_negativ_ohne_mandat_der_schritt_auch_fuer_die_probe(self):
        self.team("mandates/q3-plattform.md@0.2")
        self.schalten(True)
        self.ablage, self.befehle = True, [["python3", "-m", "unittest"]]
        self.rot("No module named 'cryptography'")
        self.takt()
        self.assertEqual((self.arten(), self.tickets(), self.tore()[0]), ({NAME: "pruefumgebung"}, [], "voraussetzung_offen"))
        self.nein(self.schritt("probe:p:fremd"), "erwartet_ungueltig")
        self.ok(self.schritt(NAME))
        self.assertEqual(self.tore()[:2], ["", ""])

    def test_betriebsteam_negativ_eine_story_haelt_die_uebrigen_nicht_auf(self):
        import ausfuehrbarkeit
        with kern.lesen() as db:
            plan, zeile = [(p, s) for p, s in plattformprobe._stories(db, ("teams",), kern.modell())][0]
        echt = ausfuehrbarkeit.abgleich

        def abgleich(db, planung_id, story, m):
            if story["id"] == "S-999":
                raise kern.Verweigert("katalog_ungueltig")
            return echt(db, planung_id, story, m)
        stories = [(plan, {**dict(zeile), "id": "S-999"}), (plan, zeile)]
        with mock.patch.object(ausfuehrbarkeit, "abgleich", abgleich), mock.patch.object(plattformprobe, "_stories", lambda db, phasen, m: stories):
            self.assertEqual(len(self.takt()), 1)

    def test_betriebsteam_negativ_schritt_zwischen_lesen_und_anlegen(self):
        import ausfuehrbarkeit
        echt, aufrufe = ausfuehrbarkeit.abgleich, []

        def abgleich(db, planung_id, story, m):
            aufrufe.append(1)
            luecken = echt(db, planung_id, story, m)
            return luecken if len(aufrufe) == 1 else [{**l, "bezug": "AS-1"} for l in luecken]
        with mock.patch.object(ausfuehrbarkeit, "abgleich", abgleich):
            self.assertEqual(self.takt(), [])
        self.assertEqual((len(aufrufe), self.tickets()), (2, []))

    def test_betriebsteam_negativ_bearbeiter_ausserhalb_des_teams(self):
        self.tickets_daten(betriebsteam={"team": "Q1", "mandat": MANDAT})
        self.assertFalse(tickets.betriebsteam_bedient(kern.modell()))
        self.assertEqual((self.takt(), self.tickets()), ([], []))

    def test_betriebsteam_negativ_kein_zweiter_weg_neben_dem_schritt(self):
        self.ok(self.schritt("ablage_go"))
        self.assertEqual((self.takt(), self.tickets()), ([], []))

    def test_betriebsteam_negativ_ohne_frist_kein_ticket(self):
        self.tickets_daten(fristen={"standard": None, "normal": None, "groesser": None})
        self.assertEqual((self.takt(), self.tickets()), ([], []))
        self.assertEqual(self.tore()[0], "voraussetzung_offen")

    def test_betriebsteam_negativ_schluessel_und_identitaet_nie(self):
        self.ablage, self.arbeitsplatz = True, False
        self.felder(faehigkeiten="schluessel, identitaet")
        self.befehle = []
        self.assertEqual(set(self.arten().values()), {"schluessel", "identitaet"})
        self.assertEqual((self.takt(), self.tickets()), ([], []))

    def test_betriebsteam_ausgeliefert_bedient_es_nicht(self):
        schreibe_json(self.daten, self.echt)
        self.assertFalse(tickets.betriebsteam_bedient(kern.modell()))
        self.assertEqual((self.echt["bearbeiter"], self.echt["betriebsteam"]), ("", {"team": "Q3", "mandat": "mandates/q3-plattform.md@0.3"}))

    def test_betriebsteam_negativ_bestand_ohne_ticketregel(self):
        with kern.transaktion() as db:
            db.execute("UPDATE planungen SET tickets = 'alt'")
        self.assertEqual((self.takt(), self.tickets()), ([], []))


# --- S-576: Erkennung, Vorbereitung, Rechte und Rolle über Tickets -----------------------------------------------------

E_AM = "einheit-a-teamcoach"
PFLICHTFELDER = ("id", "schluessel", "planung", "story", "team", "luecke", "art", "klasse", "bearbeiter", "frist", "faellig", "kriterium", "erwartet", "nach",
                 "vor", "code", "status", "anfragend", "erstellt")


class T65(Teile):
    def test_t65_paket_fehlt_ticket_mit_erwartet(self):
        """T-65 (A2): Dem Prüfbefehl der Probe fehlt ein Paket, es entsteht genau ein Ticket mit erwartetem Zustand. Die Mechanik ist die von S-577; sie hängt an
        keinem Schalter von S-576, und ihr Ticket verlangt beim Beginnen keine Kosten."""
        self.assertEqual(tickets.erkennung_schalter(), {"erkennung": False, "rechte": False}, "ausgeliefert")
        self.rot("ModuleNotFoundError: No module named 'x'\n")
        self.takt()
        (ticket,) = self.tickets()
        self.assertEqual((ticket["art"], ticket["klasse"], ticket["kriterium"]), ("pruefumgebung", "groesser", f"{self.sid}:{NAME}"))
        self.assertTrue(ticket["erwartet"])
        self.assertEqual(tickets.schalter_fuer({"art": ticket["art"], "faehigkeit": ticket["luecke"]}), "")
        with self.als(BETRIEB), kern.transaktion() as db:
            self.assertEqual(tickets.beginnen(db, ticket["id"], kern.modell())["status"], "in_arbeit")


class Erkennungsweg(Teile):
    """Probe aus, Schalter von S-576 in einer Kopie (ausgeliefert aus), Profil und Guard je T-UT eingesetzt (`self.duerfen`)."""

    def setUp(self):
        super().setUp()
        self.schalten(False)
        self.befehle = []
        self.erkennung_echt = json.loads(tickets.ERKENNUNG_DATEI.read_text(encoding="utf-8"))
        self.erkennung_datei = self.daten.parent / "tickets_erkennung.json"
        self.duerfen = set()
        for ziel, name, wert in ((tickets, "ERKENNUNG_DATEI", self.erkennung_datei),
                                 (ausfuehrbarkeit, "darf_ausfuehren", lambda agent, text, m: agent in self.duerfen)):
            flicken = mock.patch.object(ziel, name, wert)
            flicken.start()
            self.addCleanup(flicken.stop)
        schreibe_json(self.erkennung_datei, self.erkennung_echt)

    def erkennen(self, erkennung, rechte):
        schreibe_json(self.erkennung_datei, {**self.erkennung_echt, "eingeschaltet": {"erkennung": erkennung, "rechte": rechte}})

    def agent_status(self, agent, status):
        roh = json.loads(kern.modell_pfad().read_text(encoding="utf-8"))
        next(a for a in roh["agents"] if a["id"] == agent)["status"] = status
        schreibe_json(kern.modell_pfad(), roh)

    def story_zeile(self, db):
        return db.execute("SELECT * FROM eintraege WHERE id = ?", (self.sid,)).fetchone()

    def lesen(self, kennung):
        with kern.lesen() as db:
            return tickets.lesen(db, kennung)

    def weigert(self, grund, funktion, agent=None):
        with self.als(agent), kern.transaktion() as db, self.assertRaises(kern.Verweigert) as fehler:
            funktion(db)
        self.assertEqual(fehler.exception.grund, grund, fehler.exception.daten)

    def tun(self, agent, funktion):
        with self.als(agent), kern.transaktion() as db:
            return funktion(db)

    def runden(self):
        with kern.lesen() as db:
            return [db.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in ("p2_runden", "p2_runden_impulse")]

    def test_erkennung(self):
        """A3: nur über argv; ohne Lücke (echo, grep, Ersatzweg, Prosa) kein Ticket. `cp a b` ohne fähigen T-UT: genau ein Ticket mit allen Pflichtfeldern, Art der
        Lücke recht, ein zweiter Durchgang legt kein zweites an. Ein nicht zerlegbarer Prüfbefehl trägt der Schalter erkennung, ein Recht der Schalter rechte."""
        self.erkennen(True, True)
        for befehl, faehigkeit in ((["echo", "cp"], "keine"), (["grep", "shasum", "datei"], "keine"), (["rm", "a"], "datei_loeschen")):
            self.befehl(befehl, faehigkeit)
            self.assertEqual((self.abgleich(), self.takt(), self.tickets()), ([], [], []), befehl)
        self.befehle = []
        self.felder(faehigkeiten="keine", voraussetzungen="", aendert="Kopiert die Datei mit cp a b")
        self.assertEqual((self.abgleich(), self.takt(), self.tickets()), ([], [], []), "Prosa")
        self.befehl(["cp", "a", "b"], "datei_kopieren")
        (kennung,) = self.takt()
        (ticket,) = self.tickets()
        self.assertEqual([f for f in PFLICHTFELDER if not ticket[f]], [])
        self.assertEqual((ticket["id"], ticket["luecke"], ticket["art"], ticket["bearbeiter"], ticket["anfragend"], ticket["kriterium"], ticket["status"]),
                         (kennung, "datei_kopieren", "recht", BETRIEB, "a1-po", f"{self.sid}:datei_kopieren", "offen"))
        self.assertIn(("erkannt", "rechte"), [(v["durch"], v["text"]) for v in self.lesen(kennung)["vermerke"]])
        self.assertEqual((self.takt(), len(self.tickets())), ([], 1), "der zweite Abgleich legt kein zweites an")
        with kern.transaktion() as db:
            (luecke,) = ausfuehrbarkeit.abgleich(db, self.p, self.story_zeile(db), kern.modell())
            self.assertEqual(luecke["bezug"], kennung)
            self.assertEqual(tickets.anlegen_erkannt(db, self.p, self.story_zeile(db), luecke, kern.modell()), kennung, "idempotent je Lücke")
        self.befehle = ["cp 'a"]
        self.felder(faehigkeiten="keine")
        self.assertEqual({l["faehigkeit"]: l["art"] for l in self.abgleich()}, {"pruefung:p": "pruefbefehl"})
        self.erkennen(False, True)
        self.assertEqual(self.takt(), [], "ein Prüfbefehl hängt nicht am Schalter rechte")
        self.erkennen(True, False)
        (neu,) = self.takt()
        ticket = self.lesen(neu)
        self.assertEqual((ticket["luecke"], ticket["art"], ticket["klasse"]), ("pruefung:p", "pruefbefehl", "groesser"))
        self.assertIn(("erkannt", "erkennung"), [(v["durch"], v["text"]) for v in ticket["vermerke"]])

    def test_vorbereitung(self):
        """A4, E3: Der Interimweg bleibt neben dem Ticket, ohne Doppelanlage. Ein Vorbereitungsschritt ist der Ausweg, dann entsteht kein Ticket; abgelehnt, entsteht
        eines. Bedient wird der Schritt weiter nur mit Dauerauftrag, angelegt nur von Stab oder E-PO, nie vom Architekten. Eine Infra-Lücke ergibt ein Ticket,
        ohne Runde und ohne Rotation."""
        self.erkennen(True, True)
        self.befehl(["cp", "a", "b"], "datei_kopieren")
        schritt = self.ok(self.schritt("datei_kopieren"))["id"]
        self.assertEqual([(l["faehigkeit"], l["bezug"]) for l in self.abgleich()], [("datei_kopieren", schritt)])
        self.assertEqual((self.takt(), self.tickets()), ([], []), "wo ein Vorbereitungsschritt angelegt ist, entsteht kein Ticket")
        with kern.transaktion() as db:
            luecke = {**ausfuehrbarkeit.abgleich(db, self.p, self.story_zeile(db), kern.modell())[0]}
        self.weigert("ticket_unnoetig", lambda db: tickets.anlegen_erkannt(db, self.p, self.story_zeile(db), luecke, kern.modell()))
        with kern.lesen() as db:
            zeile = dict(db.execute("SELECT * FROM aussenschritte WHERE id = ?", (schritt,)).fetchone())
            with self.assertRaises(kern.Verweigert) as fehler:
                ausfuehrbarkeit.kette(db, zeile, "unternehmensarchitekt", "aussen.beginnen")
        self.assertEqual(fehler.exception.grund, "dauerauftrag_fehlt")
        with self.als(None):
            auftrag = self.ok(dauerauftrag.erteilen_mensch("gruender", ["aussen.beginnen"]))["id"]
        with kern.lesen() as db:
            self.assertEqual(ausfuehrbarkeit.kette(db, zeile, "unternehmensarchitekt", "aussen.beginnen"), {"planung": self.p, "grundlage": f"dauerauftrag:{auftrag}"})
        self.nein(self.schritt("datei_kopieren", agent="unternehmensarchitekt", zweck="Architekt"), "anlegen_nicht_erlaubt")
        self.assertEqual([w.werkzeug["name"] for w in tickets.WERKZEUGE if "anlegen" in w.werkzeug["name"] or "erkenn" in w.werkzeug["name"]], [])
        with kern.transaktion() as db:
            db.execute("UPDATE aussenschritte SET status = 'abgelehnt' WHERE id = ?", (schritt,))
        (kennung,) = self.takt()
        self.assertEqual(self.lesen(kennung)["luecke"], "datei_kopieren", "ohne den Schritt ist das Ticket der Ausweg")
        self.assertEqual(self.runden(), [0, 0])
        self.befehle = []
        self.felder(faehigkeiten="keine", voraussetzungen="", aendert="go/text.md")
        self.ablage = False
        (infra,) = self.takt()
        ticket = self.lesen(infra)
        self.assertEqual((ticket["art"], ticket["runde"]), ("ablage_go", 1))
        self.assertEqual(self.runden(), [0, 0], "das Ticket zählt keine Runde der Story und rotiert nicht")

    def test_rechte_ticket(self):
        """A5: Recht ohne Kandidaten ergibt ein Ticket mit Kopie an den E-AM. Vor der Lösung das Tor: change_offen, solange der neue Abgleich die Lücke zeigt, dann
        normpruefung_offen ohne Befund und norm_verletzt; den Befund gibt nur der E-AM, nie der Bearbeiter oder dessen Team. Kein Profil, kein Recht und keine
        Freigabe ändert sich durch das Ticket."""
        self.erkennen(False, True)
        self.felder(aendert="/etc/hosts")
        self.assertEqual({l["faehigkeit"]: (l["art"], l["ausweg"]) for l in self.abgleich()}, {"pfad:/etc/hosts": ("recht", ausfuehrbarkeit.AUSWEG_RECHT)})
        modell, profile_vorher = kern.modell_pfad().read_bytes(), copy.deepcopy(profile.PROFILE)
        with kern.lesen() as db:
            freigaben = db.execute("SELECT COUNT(*) FROM freigaben").fetchone()[0]
        (kennung,) = self.takt()
        ticket = self.lesen(kennung)
        self.assertEqual((ticket["art"], ticket["luecke"], ticket["klasse"]), ("recht", "pfad:/etc/hosts", "groesser"))
        self.assertIn("kopie", [v["durch"] for v in ticket["vermerke"]], "Kopie an den E-AM")
        m = kern.modell()
        with mock.patch.object(ausfuehrbarkeit, "schwelle_b", return_value=10):
            self.tun(BETRIEB, lambda db: tickets.beginnen(db, kennung, m, kosten="2"))
        self.weigert("change_offen", lambda db: tickets.loesen(db, kennung, "Recht ergänzt", m), BETRIEB)
        with mock.patch.object(storyfelder, "darf_schreiben", lambda *a: True):  # eingespielt: der neue Abgleich findet die Lücke nicht mehr
            self.assertEqual(self.abgleich(), [])
            self.weigert("normpruefung_offen", lambda db: tickets.loesen(db, kennung, "Recht ergänzt", m), BETRIEB)
            for wer in (BETRIEB, "q2-po", "a1-po"):
                self.weigert("nur_e_am", lambda db: tickets.norm_pruefen(db, kennung, "in_ordnung", "R-1", m), wer)
            self.tun(E_AM, lambda db: tickets.norm_pruefen(db, kennung, "verletzt", "R-1", m))
            self.weigert("norm_verletzt", lambda db: tickets.loesen(db, kennung, "Recht ergänzt", m), BETRIEB)
            self.tun(E_AM, lambda db: tickets.norm_pruefen(db, kennung, "in_ordnung", "R-1", m))
            self.assertEqual(self.tun(BETRIEB, lambda db: tickets.loesen(db, kennung, "Recht ergänzt", m))["status"], "geloest")
            self.assertEqual(self.tun("a1-po", lambda db: tickets.schliessen(db, kennung, m))["ausgang"], "erledigt")
        self.assertEqual((kern.modell_pfad().read_bytes(), profile.PROFILE), (modell, profile_vorher), "das Ticket ändert kein Profil und kein Recht")
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM freigaben").fetchone()[0], freigaben, "keine Freigabe für Tickets")
        self.assertEqual(tickets.CHANGE_FREIGABE_ARTEN, ())

    def test_rolle_ticket(self):
        """E1, A6: Eine Lücke mit Kandidat ist kein Ticket, der Ausweg andere Rolle zählt an team_fertig. Fällt der Kandidat weg, entsteht ein Rechte-Ticket. Ist
        die Lücke weg, endet das offene Ticket als entfallen durch den T-PO, nie durch den Bearbeiter."""
        self.erkennen(True, True)
        self.duerfen = {"a1-autor-2"}
        self.befehl(["cp", "a", "b"], "datei_kopieren")
        (luecke,) = self.abgleich()
        self.assertEqual((luecke["ausweg"], luecke["bezug"]), (ausfuehrbarkeit.AUSWEG_ROLLE, "rolle:a1-autor-2"))
        self.assertFalse(tickets.ticketpflichtig(luecke))
        self.assertEqual((self.takt(), self.tickets()), ([], []))
        with kern.lesen() as db:
            (lage,) = tickets.kandidatenliste(db, self.p, self.story_zeile(db), kern.modell())
        self.assertEqual(lage["kandidaten"], ["a1-autor-2"])
        self.assertEqual(self.tor("team_fertig"), "", "der Ausweg andere Rolle zählt")
        self.weigert("ticket_unnoetig", lambda db: tickets.anlegen_erkannt(db, self.p, self.story_zeile(db), luecke, kern.modell()))
        self.agent_status("a1-autor-2", "archiviert")
        (kennung,) = self.takt()
        self.assertEqual((self.lesen(kennung)["art"], self.lesen(kennung)["luecke"]), ("recht", "datei_kopieren"))
        self.assertEqual(self.takt(), [])
        self.agent_status("a1-autor-2", "draft")
        self.agent_status("a1-autor-1", "archiviert")
        self.assertEqual(self.abgleich(), [], "alle bauenden decken")
        self.weigert("nur_anfragend", lambda db: tickets.entfallen(db, kennung, "Lücke weg", kern.modell()), BETRIEB)
        ticket = self.tun("a1-po", lambda db: tickets.entfallen(db, kennung, "Lücke weg", kern.modell()))
        self.assertEqual((ticket["status"], ticket["ausgang"]), ("geschlossen", "entfallen"))

    def test_s576_aus_bleibt_aus(self):
        """A9: Mit der ausgelieferten Datei, Fristen und Bearbeiter der Fixture und Lücken recht und pruefung: entsteht kein Ticket."""
        self.assertEqual(self.erkennung_echt["eingeschaltet"], {"erkennung": False, "rechte": False})
        self.befehle = ["cp 'a"]
        self.felder(aendert="/etc/hosts")
        self.assertEqual({l["faehigkeit"]: l["art"] for l in self.abgleich()}, {"pruefung:p": "pruefbefehl", "pfad:/etc/hosts": "recht"})
        self.assertEqual((self.takt(), self.tickets()), ([], []))
        for luecke in self.abgleich():
            self.weigert("ticket_erkennung_aus", lambda db: tickets.anlegen_erkannt(db, self.p, self.story_zeile(db), luecke, kern.modell()))
        self.assertEqual(self.tore()[0], "voraussetzung_offen", "die Lücke sperrt weiter")

    def test_s576_negativ_kein_agentenweg_zum_schalter(self):
        """A9 (a), (b): Den Schalter setzt kein Agentenweg: keine Konfiguration, kein Werkzeug, kein Befehl, kein Schreibweg im Code, kein Schreiben über den Guard."""
        kern.konfiguration_setzen(erkennung=True, rechte=True, tickets_erkennung=True)
        self.assertEqual(tickets.erkennung_schalter(), {"erkennung": False, "rechte": False})
        for datei in PLATTFORMEN_ORDNER.glob("*.py"):
            text = datei.read_text(encoding="utf-8")
            if datei.name == "tickets.py":
                self.assertEqual(text.count("ERKENNUNG_DATEI"), 2, "nur die Angabe und das Lesen")
                self.assertIn("ERKENNUNG_DATEI.read_text", text)
            else:
                self.assertNotIn("ERKENNUNG_DATEI", text, datei.name)
                self.assertNotIn("erkennung_schalter_setzen", text, datei.name)
        positivliste = (PLATTFORMEN_ORDNER.parent / "model" / "werkzeug_positivliste.json").read_text(encoding="utf-8")
        self.assertNotIn("erkennung", positivliste)
        self.assertNotIn("tickets_erkennung", (PLATTFORMEN_ORDNER / "cli.py").read_text(encoding="utf-8"))
        self.assertIn("plattformen/tickets_erkennung.json", tickets.GROESSER_PFADE, "eine Änderung der Datei ist ein größerer Change")
        (self.home / "geruest" / "plattformen").mkdir(parents=True, exist_ok=True)
        ziele = (self.home / "geruest" / "plattformen" / "tickets_erkennung.json",)  # dort liegt der Code der laufenden Firma
        for agent in ("stabs-agent", "unternehmensarchitekt", BETRIEB, "a1-po", E_AM):
            for ziel in ziele:
                for werkzeug, eingabe in (("Write", {"file_path": str(ziel), "content": "{}"}),
                                          ("Edit", {"file_path": str(ziel), "old_string": "false", "new_string": "true"})):
                    with self.subTest(agent=agent, ziel=str(ziel), werkzeug=werkzeug), self.als(agent):
                        code, _, fehler = guard.ausfuehren(json.dumps({"tool_name": werkzeug, "tool_input": eingabe, "cwd": str(self.home)}))
                        self.assertEqual(code, 2, fehler)
                        self.assertTrue(fehler.startswith("REFUSED"), fehler)
        self.assertEqual(json.loads((PLATTFORMEN_ORDNER / "tickets_erkennung.json").read_text(encoding="utf-8"))["eingeschaltet"],
                         {"erkennung": False, "rechte": False})

    def test_s576_negativ_schalter_fail_closed(self):
        """Eine unlesbare oder anders geformte Datei verweigert `tickets_erkennung_ungueltig`, im Takt wie beim Lesen; nie still an."""
        echt = self.erkennung_echt
        for daten in ({}, [], "an", {**echt, "version": 2}, {**echt, "mehr": 1}, {k: v for k, v in echt.items() if k != "hinweis"},
                      {**echt, "eingeschaltet": True}, {**echt, "eingeschaltet": [True, True]}, {**echt, "eingeschaltet": {"erkennung": True}},
                      {**echt, "eingeschaltet": {"erkennung": "ja", "rechte": False}}, {**echt, "eingeschaltet": {"erkennung": 1, "rechte": 0}},
                      {**echt, "eingeschaltet": {"erkennung": False, "rechte": False, "rolle": True}}):
            with self.subTest(daten=daten):
                schreibe_json(self.erkennung_datei, daten)
                for funktion in (tickets.erkennung_schalter, self.takt):
                    with self.assertRaises(kern.Verweigert) as fehler:
                        funktion()
                    self.assertEqual(fehler.exception.grund, "tickets_erkennung_ungueltig")
        self.erkennung_datei.unlink()
        with self.assertRaises(kern.Verweigert) as fehler:
            tickets.erkennung_schalter()
        self.assertEqual(fehler.exception.grund, "tickets_erkennung_ungueltig")

    def test_s576_negativ_zu_viele_offen(self):
        """P3.2: höchstens fünf offene Tickets je anfragender Rolle aus der Erkennung, sonst `zu_viele_offen`. Schließt eines, entsteht das nächste."""
        self.erkennen(False, True)
        self.felder(aendert=", ".join(f"/etc/{n}" for n in "abcdef"))
        self.assertEqual(len(self.abgleich()), 6)
        neu = self.takt()
        self.assertEqual((len(neu), len(self.tickets())), (tickets.OFFEN_JE_ANFRAGENDER, 5))
        (frei,) = [l for l in self.abgleich() if not l["bezug"]]
        self.weigert("zu_viele_offen", lambda db: tickets.anlegen_erkannt(db, self.p, self.story_zeile(db), frei, kern.modell()))
        self.tun(BETRIEB, lambda db: tickets.ablehnen(db, neu[0], "anderer Weg", kern.modell()))
        self.assertEqual(len(self.takt()), 1)
        self.assertEqual(len([t for t in self.tickets() if t["status"] != "geschlossen"]), 5)

    def test_s576_negativ_kosten_beim_beginnen(self):
        """E2: Ein Ticket aus der Erkennung beginnt nur mit Kosten bis B, ohne B `schwelle_b_fehlt`; ein Infrastruktur-Ticket (S-577) beginnt wie bisher."""
        self.erkennen(True, True)
        self.felder(aendert="go/text.md")
        self.ablage = False
        (infra,) = self.takt()
        m = kern.modell()
        self.assertEqual(self.tun(BETRIEB, lambda db: tickets.beginnen(db, infra, m))["status"], "in_arbeit")
        self.ablage = True
        self.felder(aendert="")
        self.befehl(["cp", "a", "b"], "datei_kopieren")
        (kennung,) = self.takt()
        for kosten in (None, "", "-1", "nan", "x"):
            self.weigert("kosten_ungueltig", lambda db: tickets.beginnen(db, kennung, m, kosten=kosten), BETRIEB)
        self.assertIsNone(ausfuehrbarkeit.schwelle_b(), "den Wert setzt der Gründer")
        self.weigert("schwelle_b_fehlt", lambda db: tickets.beginnen(db, kennung, m, kosten="1"), BETRIEB)
        with mock.patch.object(ausfuehrbarkeit, "schwelle_b", return_value=10):
            self.weigert("kosten_ueber_b", lambda db: tickets.beginnen(db, kennung, m, kosten="10.01"), BETRIEB)
            self.weigert("nur_bearbeiter", lambda db: tickets.beginnen(db, kennung, m, kosten="1"), "a1-po")
            self.assertEqual(self.tun(BETRIEB, lambda db: tickets.beginnen(db, kennung, m, kosten="10"))["status"], "in_arbeit")
        self.assertEqual([v["text"] for v in self.lesen(kennung)["verlauf"] if v["durch"] == "beginnen"], ["kosten_eur 10"])

    def test_rs24_ticket_bis_b(self):
        """RS-24 k6: Schalter `vorbereitung_schwelle_b` an (nur im Modell der Fixture), B aus der ausgelieferten plattformen/schwelle_b.json (0 EUR), ohne Mock.
        Ein Ticket aus der Erkennung: kosten 1 endet mit `kosten_ueber_b`, kosten 0 kommt an `schwelle_b_fehlt` vorbei und beginnt. Das Werkzeug
        ticket_beginnen verweigert weiter vorher `ticket_recht_aus`. Am Stand vor RS-24 endet kosten 1 mit `schwelle_b_fehlt`."""
        roh = json.loads(kern.modell_pfad().read_text(encoding="utf-8"))
        roh["platforms"]["vorbereitung_schwelle_b"] = {"ein": True}
        schreibe_json(kern.modell_pfad(), roh)
        self.erkennen(True, True)
        self.befehl(["cp", "a", "b"], "datei_kopieren")
        (kennung,) = self.takt()
        m = kern.modell()
        self.assertEqual(str(ausfuehrbarkeit.schwelle_b()), "0")
        with self.als(BETRIEB):
            self.nein(tickets.ticket_beginnen(kennung, kosten="0"), "ticket_recht_aus")
        self.weigert("kosten_ueber_b", lambda db: tickets.beginnen(db, kennung, m, kosten="1"), BETRIEB)
        self.weigert("kosten_ueber_b", lambda db: tickets.beginnen(db, kennung, m, kosten="0.01"), BETRIEB)
        self.assertEqual(self.tun(BETRIEB, lambda db: tickets.beginnen(db, kennung, m, kosten="0"))["status"], "in_arbeit")
        self.assertEqual([v["text"] for v in self.lesen(kennung)["verlauf"] if v["durch"] == "beginnen"], ["kosten_eur 0"])

    def test_s576_befund_ticket_beginnen_reicht_kosten_durch(self):
        """Nachbesserung, Befund 1: Das Werkzeug ticket_beginnen nimmt `kosten` an (optional im Schema) und reicht sie an `tickets.beginnen` durch. Ohne Angabe
        verweigert es wie das Verb `kosten_ungueltig`, über B `kosten_ueber_b`; bis B beginnt das Ticket aus der Erkennung, die Kosten stehen im Verlauf. Ein
        Infrastruktur-Ticket (S-577) beginnt über das Werkzeug weiter ohne Kosten. Das Recht beginnen ist nur in der Fixture an."""
        schema = tickets.ticket_beginnen.werkzeug["inputSchema"]
        self.assertEqual((schema["properties"]["kosten"]["type"], "kosten" in schema["required"]), ("string", False))
        with kern.transaktion() as db:
            db.execute("INSERT INTO ticket_rechte (id, recht, stand, grund, mensch, ts) VALUES ('TKR-T1', 'beginnen', ?, 'Fixture', 'gruender', ?)",
                       (tickets.RECHT_AN, kern.jetzt_iso()))
        self.erkennen(True, True)
        self.felder(aendert="go/text.md")
        self.ablage = False
        (infra,) = self.takt()
        with self.als(BETRIEB):
            self.assertEqual(self.ok(tickets.ticket_beginnen(infra))["status"], "in_arbeit")
        self.ablage = True
        self.felder(aendert="")
        self.befehl(["cp", "a", "b"], "datei_kopieren")
        (kennung,) = self.takt()
        with self.als(BETRIEB), mock.patch.object(ausfuehrbarkeit, "schwelle_b", return_value=10):
            self.nein(tickets.ticket_beginnen(kennung), "kosten_ungueltig")
            self.nein(tickets.ticket_beginnen(kennung, kosten="10.01"), "kosten_ueber_b")
            self.assertEqual(self.ok(tickets.ticket_beginnen(kennung, kosten="2"))["status"], "in_arbeit")
        self.assertEqual([v["text"] for v in self.lesen(kennung)["verlauf"] if v["durch"] == "beginnen"], ["kosten_eur 2"])

    def test_s576_befund_zu_viele_offen_zaehlt_nur_erkannte(self):
        """Nachbesserung, Befund 1: Die Grenze zu_viele_offen zählt nur offene Tickets aus der Erkennung (Vermerk erkannt). Fünf offene Infrastruktur-Tickets
        (S-577) desselben T-PO sperren die Erkennung nicht: Eine neue Lücke pfad:… ergibt trotzdem ihr Rechte-Ticket."""
        self.erkennen(False, True)
        self.felder(aendert="go/text.md")
        self.ablage = False
        (infra,) = self.takt()
        with kern.transaktion() as db:
            zeile = dict(db.execute("SELECT * FROM tickets WHERE id = ?", (infra,)).fetchone())
            for n in range(2, tickets.OFFEN_JE_ANFRAGENDER + 1):  # weitere offene Infrastruktur-Tickets desselben T-PO, ohne Vermerk erkannt
                kopie = {**zeile, "id": f"{infra}-{n}", "schluessel": f"{zeile['schluessel']}-{n}", "luecke": f"{zeile['luecke']}-{n}"}
                db.execute(f"INSERT INTO tickets ({', '.join(kopie)}) VALUES ({', '.join('?' * len(kopie))})", tuple(kopie.values()))
        offen = [t for t in self.tickets() if t["status"] != "geschlossen" and t["anfragend"] == "a1-po"]
        self.assertEqual((len(offen), {t["art"] for t in offen}), (tickets.OFFEN_JE_ANFRAGENDER, {"ablage_go"}))
        self.ablage = True
        self.felder(aendert="/etc/x")
        with kern.transaktion() as db:
            (luecke,) = [l for l in ausfuehrbarkeit.abgleich(db, self.p, self.story_zeile(db), kern.modell()) if l["faehigkeit"] == "pfad:/etc/x"]
            kennung = tickets.anlegen_erkannt(db, self.p, self.story_zeile(db), luecke, kern.modell())
        ticket = self.lesen(kennung)
        self.assertEqual((ticket["luecke"], ticket["art"], ticket["anfragend"]), ("pfad:/etc/x", "recht", "a1-po"))
        self.assertIn(("erkannt", "rechte"), [(v["durch"], v["text"]) for v in ticket["vermerke"]])
