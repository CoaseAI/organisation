"""S-539 (Z-39 B-k12; A-k24 Teil 2, T-96): Messplan als Pflichtfeld der Story, Vorschlag der Plattform, Grund bei Abweichung, Tor an team_fertig, Antrag und Freigabe."""
import json
import tempfile
import unittest
from datetime import timedelta
from pathlib import Path
from unittest import mock

from hilfe import FirmaTest, schreibe_json

import backlog
import bus
import freigabe
import is_alive
import kern
import messplan
import planung
import takt
import test_messlauf

A, B, NEU = "plattformen/tests/test_a.py", "plattformen/tests/test_b.py", "plattformen/tests/test_neu.py"
KARTE = {"bereiche": [{"id": "a", "module": ["plattformen/a.py"], "tests": [A]}, {"id": "b", "module": ["plattformen/b.py"], "tests": [B]}],
         "querschnitt": {"statisch": ["plattformen/tests/test_statisch.py"]}}
STAND = [{"produkt": "organisation", "karten": [KARTE], "suiten": ["suite-1", "unbekannt"],
          "dateien": {"plattformen/a.py", "plattformen/b.py", A, B, "plattformen/tests/test_statisch.py"}}]
BEKANNT = {"suite-1": {}, "probe": {}}


def story(aendert="plattformen/a.py", **anders):
    return {"id": "S-1", "aendert": aendert, "messplan": "", **anders}


def kriterium(schluessel="k1", messbar=f"{A} ist grün", **anders):
    return {"schluessel": schluessel, "version": 1, "messbar": messbar, "pruefart": "urteil", "pruefung": "", **anders}


def plan(kriterien=None, **anders):
    return {"stufen": [{"zeitpunkt": "je_commit", "tests": [A]}], "neue_tests": [], "kriterien": {"k1": [A]} if kriterien is None else kriterien, **anders}


class Daten(unittest.TestCase):
    def test_ausgeliefert_an(self):
        self.assertEqual((messplan.schalter(), messplan.neue_planung()), ("an", "pflicht"))

    def test_unlesbar_oder_unbekannt_verweigert_und_neue_planungen_sind_pflicht(self):
        gut = messplan.laden()
        with tempfile.TemporaryDirectory() as ordner:
            pfad = Path(ordner) / "messplan.json"
            for inhalt in ("{", "[]", json.dumps({**gut, "tor": "ja"}), json.dumps({**gut, "tor": ["aus"]}), json.dumps({**gut, "version": True}),
                           json.dumps({**gut, "zeitpunkte": []}), json.dumps({**gut, "mehr": 1})):
                pfad.write_text(inhalt, encoding="utf-8")
                with self.subTest(inhalt=inhalt), mock.patch.object(messplan, "DATEI", pfad):
                    with self.assertRaises(kern.Verweigert) as fang:
                        messplan.schalter()
                    self.assertEqual(fang.exception.grund, "messplan_daten_ungueltig")
                    self.assertEqual(messplan.neue_planung(), "pflicht")


class Vorschlag(unittest.TestCase):
    def vorschlag(self, s=None, kriterien=None, stand=None):
        return messplan.vorschlag(s or story(), kriterien or [kriterium()], STAND if stand is None else stand, BEKANNT)

    def stufe(self, v, zeitpunkt):
        return next((s["tests"] for s in v["stufen"] if s["zeitpunkt"] == zeitpunkt), [])

    def test_aus_testkarte_und_kriterien(self):
        v = self.vorschlag(kriterien=[kriterium(), kriterium("k2", "Prüfung", pruefart="test", pruefung="probe")])
        self.assertEqual(self.stufe(v, "je_commit"), [A, "plattformen/tests/test_statisch.py"])
        self.assertEqual(self.stufe(v, "vor_bericht"), ["pruefung:suite-1"])
        self.assertEqual(self.stufe(v, "vor_pruefung"), ["pruefung:probe"])
        self.assertEqual((v["kriterien"], v["neue_tests"]), ({"k1": [A], "k2": ["pruefung:probe"]}, []))
        self.assertEqual(messplan.form_fehler(v), [])

    def test_ordner_und_produkt_vor_dem_pfad(self):
        for aendert in ("plattformen/", "organisation/plattformen/b.py", "`plattformen/*.py`"):
            with self.subTest(aendert=aendert):
                self.assertIn(B, self.stufe(self.vorschlag(story(aendert)), "je_commit"))

    def test_neue_tests_aus_aendert_und_kriterium(self):
        self.assertEqual(self.vorschlag(story(f"plattformen/a.py; {NEU}"))["neue_tests"], [NEU])
        v = self.vorschlag(kriterien=[kriterium(messbar=f"{NEU}::Fall::test_x ist grün.")])
        self.assertEqual((v["neue_tests"], v["kriterien"]["k1"]), ([f"{NEU}::Fall::test_x"],) * 2)

    def test_kriterium_ohne_genannten_test_bleibt_leer(self):
        self.assertEqual(self.vorschlag(kriterien=[kriterium(messbar="sieht gut aus")])["kriterien"], {"k1": []})
        self.assertEqual(self.vorschlag(kriterien=[kriterium(messbar="x", pruefart="test", pruefung="fremd")])["kriterien"], {"k1": []})

    ZWEI = [{"produkt": "A", "karten": [KARTE], "suiten": [], "dateien": {"plattformen/a.py", A, "x/test_x.py"}},
            {"produkt": "B", "karten": [], "suiten": [], "dateien": {"y/test_y.py"}}]

    def test_zwei_produkte_ohne_phantomtest(self):
        v = self.vorschlag(story("A/x/test_x.py; y/test_y.py"), stand=self.ZWEI)
        self.assertEqual((v["neue_tests"], self.stufe(v, "je_commit")), ([], [A, "x/test_x.py", "y/test_y.py"]))
        v = self.vorschlag(story("B/x/test_x.py"), stand=self.ZWEI)  # in B gibt es die Datei noch nicht
        self.assertEqual(v["neue_tests"], ["x/test_x.py"])
        self.assertEqual(self.vorschlag(kriterien=[kriterium(messbar="B/y/test_y.py ist grün")], stand=self.ZWEI)["kriterien"], {"k1": ["y/test_y.py"]})

    def test_produkt_vor_dem_pfad_im_kriterium(self):
        for text in (f"organisation/{A}", f"organisation/{A}::Fall::test_x"):
            v = self.vorschlag(kriterien=[kriterium(messbar=f"{text} ist grün")])
            self.assertEqual((v["neue_tests"], v["kriterien"]["k1"]), ([], [text.removeprefix("organisation/")]))

    def test_einzelne_woerter_aus_aendert(self):
        stand = [{**STAND[0], "dateien": {*STAND[0]["dateien"], "plattformen/freigabe.py", "src_neu/test_w.py"},
                  "karten": [{**KARTE, "bereiche": [*KARTE["bereiche"], {"id": "f", "module": ["plattformen/freigabe.py"], "tests": [B]}]}]}]
        self.assertIn(B, self.stufe(self.vorschlag(story("freigabe.py"), stand=stand), "je_commit"))
        self.assertIn("src_neu/test_w.py", self.stufe(self.vorschlag(story("src_neu"), stand=stand), "je_commit"))
        v = self.vorschlag(story("test_a.py"))  # ein Name ohne Ordner, den es gibt, ist nicht neu
        self.assertEqual(v["neue_tests"], [])
        self.assertIn(B, self.stufe(self.vorschlag(story("test_b.py")), "je_commit"))

    def test_neue_datei_unter_einem_ordner_mit_punkt(self):
        neu = ".github/skripte/test_x.py"
        v = self.vorschlag(story(neu))
        self.assertEqual((v["neue_tests"], messplan.form_fehler(v)), ([neu], []))
        self.assertIn(neu, self.stufe(v, "je_commit"))
        v = self.vorschlag(story("../x/test_x.py"))
        self.assertEqual((v["neue_tests"], messplan.form_fehler(v)), ([], []))

    def test_ohne_produkt_nur_aus_den_kriterien(self):
        self.assertEqual(self.vorschlag(stand=[])["stufen"], [{"zeitpunkt": "je_commit", "tests": [A]}])

    def test_karte_in_falscher_form_verweigert(self):
        with self.assertRaises(kern.Verweigert) as fang:
            self.vorschlag(stand=[{**STAND[0], "karten": [{"bereiche": 1}]}])
        self.assertEqual((fang.exception.grund, fang.exception.daten["ursache"]), ("messplan_unlesbar", "testkarte_form"))


class Fertigen(unittest.TestCase):
    """Das Feld entsteht nur aus gültiger Form, mit einem Test je Kriterium und mit Grund bei Abweichung."""
    VORLAGE = plan()
    MIT_NEU = plan({"k1": [NEU]}, neue_tests=[NEU], stufen=[{"zeitpunkt": "je_commit", "tests": [NEU]}])

    def fertigen(self, eingabe, kriterien=None, vorlage=None, **mehr):
        text = eingabe if isinstance(eingabe, str) else json.dumps(eingabe)
        return messplan.fertigen(text, story(), kriterien or [kriterium()], vorlage or self.VORLAGE, BEKANNT, STAND[0]["dateien"], **mehr)

    def nein(self, grund, *args, **kwargs):
        with self.assertRaises(kern.Verweigert) as fang:
            self.fertigen(*args, **kwargs)
        self.assertEqual(fang.exception.grund, grund)
        self.assertIn("vorschlag", fang.exception.daten)
        return fang.exception.daten

    def test_vorschlag_uebernehmen(self):
        feld = self.fertigen(" vorschlag ")
        self.assertEqual(messplan.story_luecken(story(messplan=feld), [kriterium()]), [])
        self.assertEqual(json.loads(feld)["stufen"], self.VORLAGE["stufen"])

    def test_gleicher_inhalt_braucht_keinen_grund(self):
        self.assertEqual(messplan.story_luecken(story(messplan=self.fertigen(plan())), [kriterium()]), [])

    def test_abweichung_braucht_einen_grund(self):
        anders = plan({"k1": [B]}, stufen=[{"zeitpunkt": "vor_bericht", "tests": [B]}])
        self.nein("messplan_grund_fehlt", anders)
        self.nein("messplan_grund_fehlt", {**anders, "grund": " "})
        self.nein("messplan_grund_fehlt", self.MIT_NEU)
        self.assertEqual(messplan.story_luecken(story(messplan=self.fertigen({**anders, "grund": "b deckt es"})), [kriterium()]), [])

    def test_kriterium_ohne_test_im_messplan(self):
        zwei = [kriterium(), kriterium("k2", "sieht gut aus")]
        self.assertEqual(self.nein("messplan_kriterium_ohne_test", {**plan(), "grund": "g"}, zwei)["kriterien"], ["k2"])
        self.assertEqual(self.nein("messplan_kriterium_ohne_test", {**plan({"k1": [A], "k2": []}), "grund": "g"}, zwei)["kriterien"], ["k2"])
        self.nein("messplan_kriterium_ohne_test", "vorschlag", zwei, plan({"k1": [A], "k2": []}))

    def test_fremdes_kriterium_und_unbekannte_pruefung(self):
        self.nein("messplan_ungueltig", {**plan({"k1": [A], "k9": [A]}), "grund": "g"})
        self.nein("messplan_ungueltig", {**plan(stufen=[{"zeitpunkt": "je_commit", "tests": [A, "pruefung:fremd"]}]), "grund": "g"})

    def test_erfundener_test_ist_kein_test(self):
        falsch = {**self.MIT_NEU, "neue_tests": [], "grund": "x"}
        self.assertEqual(self.nein("messplan_ungueltig", falsch)["fehler"], [f"test_unbekannt:{NEU}"])
        self.assertEqual(self.nein("messplan_ungueltig", plan(stufen=[{"zeitpunkt": "je_commit", "tests": [A, f"{NEU}::Fall"]}], grund="x"))["fehler"],
                         [f"test_unbekannt:{NEU}::Fall"])
        self.nein("messplan_ungueltig", "vorschlag", vorlage={**self.MIT_NEU, "neue_tests": []})
        self.fertigen({**self.MIT_NEU, "grund": "entsteht mit der Story"})

    def test_neuer_test_steht_in_einer_stufe(self):
        for neu in (NEU, f"{NEU}::Fall::test_x"):
            with self.subTest(neu=neu):
                self.assertEqual(self.nein("messplan_ungueltig", plan(neue_tests=[neu], grund="x"))["fehler"], [f"neuer_test_ohne_stufe:{neu}"])
        self.fertigen({**self.MIT_NEU, "neue_tests": [f"{NEU}::Fall::test_x"], "grund": "die Datei läuft ganz"})

    def test_ohne_testkarte_braucht_auch_der_vorschlag_einen_grund(self):
        for eingabe in ("vorschlag", plan()):
            self.assertEqual(self.nein("messplan_grund_fehlt", eingabe, ohne_karte=["organisation"])["ohne_testkarte"], ["organisation"])
        self.fertigen(plan(grund="kein Produktcode"), ohne_karte=["organisation"])

    def test_vorschlag_in_falscher_form_wird_nie_gespeichert(self):
        kaputt = plan(neue_tests=["kein Test"])
        for eingabe in ("vorschlag", plan(grund="x")):
            self.assertEqual(self.nein("messplan_unlesbar", eingabe, vorlage=kaputt)["ursache"], "vorschlag_form")

    def test_form(self):
        stufe = {"zeitpunkt": "je_commit", "tests": [A]}
        for falsch in ("kein json", "[]", "1", {}, plan(mehr=1), plan(basis="x"), plan(vorschlag={}), plan(stufen={}), plan(stufen=["x"]), plan(stufen=[{**stufe, "mehr": 1}]),
                       plan(stufen=[{**stufe, "zeitpunkt": "bald"}]), plan(stufen=[{**stufe, "zeitpunkt": ["je_commit"]}]), plan(stufen=[stufe, stufe]),
                       plan(stufen=[{**stufe, "zeitpunkt": "vor_bericht"}, stufe]), plan(stufen=[{**stufe, "tests": []}]), plan(stufen=[{**stufe, "tests": [A, A]}]),
                       plan(stufen=[{**stufe, "tests": ["Freitext"]}]), plan(stufen=[{**stufe, "tests": ["../test_a.py"]}]), plan(stufen=[{**stufe, "tests": ["pruefung:"]}]),
                       plan(neue_tests="x"), plan([]), plan({"k1": A}), plan({"k1": [B]}), plan(grund=1)):
            with self.subTest(falsch=falsch):
                self.nein("messplan_ungueltig", falsch)


class Luecken(unittest.TestCase):
    def feld(self, **anders):
        gut = json.loads(messplan.fertigen("vorschlag", story(), [kriterium()], plan(), BEKANNT, STAND[0]["dateien"]))
        return json.dumps({**gut, **anders})

    def codes(self, feld, s=None, kriterien=None):
        return [c for c, _ in messplan.story_luecken(s or story(messplan=feld), kriterien or [kriterium()])]

    def test_leer_und_ungueltig(self):
        for feld, code in (("", "messplan_fehlt"), (" ", "messplan_fehlt"), ("{", "messplan_ungueltig"), ("[]", "messplan_ungueltig"), (json.dumps(plan()), "messplan_ungueltig"),
                           (self.feld(vorschlag=None), "messplan_ungueltig"), (self.feld(stufen=[]), "messplan_ungueltig")):
            with self.subTest(feld=feld):
                self.assertEqual(self.codes(feld), [code])
                self.assertEqual(messplan.zaehlen(story(messplan=feld), [kriterium()]), {"k1": 0})

    def test_kriterium_ohne_test_im_messplan(self):
        self.assertEqual(messplan.story_luecken(story(messplan=self.feld(kriterien={})), [kriterium()])[0], ("messplan_kriterium_ohne_test", "S-1:k1"))
        self.assertIn("messplan_kriterium_ohne_test", self.codes(self.feld(), kriterien=[kriterium(), kriterium("k2")]))

    def test_veraltet_wenn_aendert_oder_ein_kriterium_sich_aendert(self):
        self.assertEqual(self.codes(self.feld()), [])
        self.assertEqual(self.codes("", story("plattformen/b.py", messplan=self.feld())), ["messplan_veraltet"])
        self.assertEqual(self.codes(self.feld(), kriterien=[kriterium(version=2)]), ["messplan_veraltet"])

    def test_abweichung_ohne_grund(self):
        anders = {"kriterien": {"k1": [B]}, "stufen": [{"zeitpunkt": "je_commit", "tests": [B]}]}
        self.assertEqual(self.codes(self.feld(**anders)), ["messplan_grund_fehlt"])
        self.assertEqual(self.codes(self.feld(**anders, grund="b")), [])

    def test_zaehlen(self):
        self.assertEqual(messplan.zaehlen(story(messplan=self.feld()), [kriterium(), kriterium("k2")]), {"k1": 1, "k2": 0})


class TorTest(FirmaTest):
    TOR = "an"

    def setUp(self):
        super().setUp()
        self.schalten(self.TOR)

    def schalten(self, tor):
        fuellung = mock.patch.object(messplan, "laden", return_value={**messplan.laden(), "tor": tor})
        fuellung.start()
        self.addCleanup(fuellung.stop)

    def story(self, messbar=f"{A} ist grün"):
        """Bereite Story in Phase C, noch ohne Messplan."""
        sid = self.story_entwurf()
        with self.als("a1-po"):
            self.ok(backlog.kriterium_setzen(sid, "s1", messbar, "urteil"))
            self.traeger_setzen(sid)
            self.ok(backlog.bereit_setzen(sid))
        self.p = self.planung_von(sid)["id"]
        return sid

    def setzen(self, sid, text="vorschlag", agent="a1-autor-1", **mehr):
        with self.als(agent):
            return backlog.eintrag_aendern(sid, messplan=text if isinstance(text, str) else json.dumps(text), **mehr)

    def sql(self, *args):
        with kern.transaktion() as db:
            db.execute(*args)

    def feld(self, sid):
        with kern.lesen() as db:
            return db.execute("SELECT messplan FROM eintraege WHERE id = ?", (sid,)).fetchone()[0]

    def antrag(self):
        with self.als("stabs-agent"):
            return freigabe.freigabe_anfragen("planung", "Planung", "Probe", "keines", "ablehnen", "Vorlage", {"planung": self.p})

    def schaetzen(self):
        termin = self.sitzung_einig(self.p)
        with kern.lesen() as db:
            sprints = [s["id"] for s in planung._sprints(db, self.p, "A1") if s["schaetzung_h"] is None]
        with self.als("a1-po"):
            for sprint in sprints:
                self.ok(planung.sprint_schaetzen(sprint, 1.0, termin))


class Setzen(TorTest):
    def test_vorschlag_an_einer_bereiten_story_in_phase_c(self):
        sid = self.story()
        self.ok(self.setzen(sid))
        self.assertEqual(json.loads(self.feld(sid))["kriterien"], {"s1": [A]})
        self.assertEqual(self.letzter("backlog.eintrag_aendern")["daten"]["felder"], ["messplan"])
        self.nein(self.setzen(sid), "keine_aenderung")

    def test_eigener_messplan_mit_und_ohne_grund(self):
        sid = self.story("sieht gut aus")
        eigen = plan({"s1": [A]}, neue_tests=[A])  # das Team hat kein Produkt, also liegt A nirgends
        self.nein(self.setzen(sid, plan({"s1": [A]}, grund="A misst es")), "messplan_ungueltig")
        self.nein(self.setzen(sid), "messplan_kriterium_ohne_test")
        self.nein(self.setzen(sid, eigen), "messplan_grund_fehlt")
        self.nein(self.setzen(sid, {}), "messplan_ungueltig")
        self.assertEqual(self.feld(sid), "")
        self.ok(self.setzen(sid, {**eigen, "grund": "A misst es"}, agent="a1-po"))

    def test_nur_allein_nur_an_der_story_nur_wer_anlegt(self):
        sid = self.story()
        self.nein(self.setzen(sid, aendert="plattformen/a.py"), "messplan_einzeln")
        self.nein(self.setzen(sid, agent="q1-controller-1"), "aendern_nur_wer_anlegt")
        with kern.lesen() as db:
            feature = db.execute("SELECT parent FROM eintraege WHERE id = ?", (sid,)).fetchone()[0]
        self.nein(self.setzen(feature, agent="einheit-a-po"), "story_feld_nur_story")
        self.nein(self.setzen("S-999"), "eintrag_unbekannt")

    def test_nach_team_fertig_und_in_einer_planung_aus_dem_bestand_nicht(self):
        sid = self.story()
        self.sql("UPDATE planungen SET messplan = 'alt' WHERE id = ?", (self.p,))
        self.nein(self.setzen(sid), "nur_im_entwurf")
        self.sql("UPDATE planungen SET messplan = 'pflicht' WHERE id = ?", (self.p,))
        self.ok(self.setzen(sid))
        self.teams_fertig(self.p)
        self.nein(self.setzen(sid), "nur_im_entwurf")

    def test_aenderung_zwischen_vorschlag_und_transaktion(self):
        sid, echt = self.story(), messplan.vorbereiten

        def dazwischen(*args):
            feld = echt(*args)
            self.sql("UPDATE eintraege SET aendert = 'plattformen/b.py' WHERE id = ?", (sid,))
            return feld
        with mock.patch.object(messplan, "vorbereiten", dazwischen):
            self.nein(self.setzen(sid), "messplan_veraltet")
        self.assertEqual(self.feld(sid), "")

    def test_auftrag_nennt_den_messplan_nur_mit_tor(self):
        self.story()
        with kern.lesen() as db:
            self.assertIn("messplan", planung._auftrag_team(db, self.p, "A1"))
            with mock.patch.object(messplan, "schalter", return_value="aus"):
                self.assertNotIn("messplan", planung._auftrag_team(db, self.p, "A1"))

    def test_im_planinhalt_und_hash_nur_gesetzt_und_die_vorlage_zaehlt(self):
        sid = self.story()
        with kern.lesen() as db:
            vorher = planung.plan_hash(db, self.p)["sha256"]
            self.assertNotIn("messplan", planung.planinhalt(db, self.p)["stories"][0])
        self.ok(self.setzen(sid))
        with kern.lesen() as db:
            self.assertEqual(planung.planinhalt(db, self.p)["stories"][0]["messplan"], self.feld(sid))
            self.assertNotEqual(planung.plan_hash(db, self.p)["sha256"], vorher)
            zeilen = [s for sprint in planung.vorlage(db, self.p)["sprints"] for s in sprint["stories"]]
        self.assertEqual([s["messplan_tests"] for s in zeilen], [{"s1": 1}])


class Tor(TorTest):
    def test_neue_planung_ist_pflicht(self):
        self.assertEqual(self.planung_von(self.story())["messplan"], "pflicht")

    def test_t96_team_fertig_ohne_messplan(self):
        sid = self.story()
        self.schaetzen()
        with self.als("a1-po"):
            daten = self.nein(planung.team_fertig(self.p), "messplan_fehlt")["daten"]
        self.assertEqual(daten["luecken"], [f"messplan_fehlt:{sid}"])
        self.assertEqual(self.planung_von(sid)["status"], "teams")

    def test_t96_antrag_und_planfreigabe_mit_messplan_gehen(self):
        sid = self.story()
        self.ok(self.setzen(sid))
        self.teams_fertig(self.p)
        self.planung_freigeben(self.p)
        self.assertEqual(self.planung_von(sid)["status"], "freigegeben")

    def test_t96_antrag_ohne_messplan(self):
        sid = self.story()
        self.ok(self.setzen(sid))
        self.teams_fertig(self.p)
        self.sql("UPDATE eintraege SET messplan = '' WHERE id = ?", (sid,))
        self.assertEqual(self.nein(self.antrag(), "messplan_fehlt")["daten"]["luecken"], [f"messplan_fehlt:{sid}"])
        self.assertEqual(self.planung_von(sid)["status"], "vorlage")

    def test_t96_wirkung_der_planfreigabe_ohne_messplan(self):
        sid = self.story()
        self.ok(self.setzen(sid))
        self.teams_fertig(self.p)
        antrag = self.ok(self.antrag())["id"]
        self.sql("UPDATE eintraege SET messplan = '' WHERE id = ?", (sid,))
        with self.als(None):
            self.nein(freigabe.erteilen(antrag, "gruender"), "messplan_fehlt")
        self.assertEqual(self.planung_von(sid)["status"], "beantragt")

    def test_kriterium_ohne_test_im_messplan(self):
        sid = self.story()
        self.ok(self.setzen(sid))
        self.teams_fertig(self.p)
        self.sql("UPDATE eintraege SET messplan = ? WHERE id = ?", (json.dumps({**json.loads(self.feld(sid)), "kriterien": {}}), sid))
        self.assertIn(f"messplan_kriterium_ohne_test:{sid}:s1", self.nein(self.antrag(), "messplan_kriterium_ohne_test")["daten"]["luecken"])

    def test_spaeteres_kriterium_macht_den_messplan_veraltet(self):
        sid = self.story()
        self.ok(self.setzen(sid))
        with self.als("a1-po"):
            self.ok(backlog.kriterium_setzen(sid, "s1", f"{B} ist grün", "urteil"))
        self.schaetzen()
        with self.als("a1-po"):
            self.nein(planung.team_fertig(self.p), "messplan_veraltet")
        self.ok(self.setzen(sid))
        with self.als("a1-po"):
            self.ok(planung.team_fertig(self.p))

    def test_verworfenes_zaehlt_nicht(self):
        sid = self.story()
        with kern.lesen() as db:
            self.assertEqual(messplan.luecken(db, self.p), [("messplan_fehlt", sid)])
            self.assertEqual(messplan.luecken(db, self.p, ohne={sid}), [])
            self.assertEqual(messplan.luecken(db, self.p, team="Q1"), [])
        self.sql("UPDATE eintraege SET status = 'verworfen' WHERE id = ?", (sid,))
        with kern.lesen() as db:
            self.assertEqual(messplan.luecken(db, self.p), [])

    def test_schalter_aus_und_unbekannter_spaltenwert(self):
        self.story()
        self.sql("UPDATE planungen SET messplan = 'irgendwas' WHERE id = ?", (self.p,))
        with kern.lesen() as db:
            self.assertTrue(messplan.gilt(db, self.p))
            with mock.patch.object(messplan, "schalter", return_value="aus"):
                self.assertFalse(messplan.gilt(db, self.p))
            with mock.patch.object(messplan, "laden", side_effect=OSError), self.assertRaises(kern.Verweigert) as fang:
                messplan.tor(db, self.p)
        self.assertEqual(fang.exception.grund, "messplan_daten_ungueltig")


class Nachgeplant(TorTest):
    """Nach der Planfreigabe sieht kein Planantrag die Story; dann prüft `bereit_setzen`."""

    def neue_story(self):
        sid = self.story()
        self.ok(self.setzen(sid))
        self.teams_fertig(self.p)
        self.planung_freigeben(self.p)
        with kern.lesen() as db:
            feature = db.execute("SELECT parent FROM eintraege WHERE id = ?", (sid,)).fetchone()[0]
        neu = self.story_entwurf(feature)
        with self.als("a1-po"):
            self.ok(backlog.kriterium_setzen(neu, "s1", f"{A} ist grün", "urteil"))
            self.traeger_setzen(neu)
        return neu

    def bereit(self, sid):
        with self.als("a1-po"):
            return backlog.bereit_setzen(sid)

    def test_ohne_messplan_wird_sie_nicht_bereit(self):
        sid = self.neue_story()
        self.assertEqual(self.nein(self.bereit(sid), "messplan_fehlt")["daten"]["luecken"], [f"messplan_fehlt:{sid}"])
        self.ok(self.setzen(sid))
        self.ok(self.bereit(sid))

    def test_veraltet_und_bestand(self):
        sid = self.neue_story()
        self.ok(self.setzen(sid))
        with self.als("a1-po"):
            self.ok(backlog.kriterium_setzen(sid, "s1", f"{B} ist grün", "urteil"))
        self.nein(self.bereit(sid), "messplan_veraltet")
        self.sql("UPDATE planungen SET messplan = 'alt' WHERE id = ?", (self.p,))
        self.ok(self.bereit(sid))

    def test_unlesbarer_schalter_verweigert(self):
        sid = self.neue_story()
        self.ok(self.setzen(sid))
        with mock.patch.object(messplan, "laden", side_effect=OSError):
            self.nein(self.bereit(sid), "messplan_daten_ungueltig")

    def test_der_auftrag_zum_nachplanen_nennt_den_messplan(self):
        self.neue_story()

        def auftrag():
            with kern.lesen() as db:
                return next(a[3] for a in planung.faellige_arbeit(db, kern.modell()) if a[0] == "planung_nachplanen")
        self.assertIn("messplan", auftrag())
        with mock.patch.object(messplan, "schalter", return_value="aus"):
            self.assertNotIn("messplan", auftrag())


class NachDerFreigabe(TorTest):
    """S-539 und S-508: Eine Änderung nach der Planfreigabe geht nicht am Messplan vorbei; das Ziehen hält, bis der T-PO ihn neu setzt."""

    def freigegeben(self):
        sid = self.story()
        self.ok(self.setzen(sid))
        self.teams_fertig(self.p)
        self.planung_freigeben(self.p)
        return sid

    def ziehen(self, sid):
        with self.als("a1-autor-1"):
            return backlog.ziehen(sid)

    def test_veralteter_messplan_haelt_das_ziehen(self):
        sid = self.freigegeben()
        self.sql("UPDATE eintraege SET aendert = 'plattformen/b.py' WHERE id = ?", (sid,))
        self.nein(self.ziehen(sid), "messplan_veraltet")
        with kern.lesen() as db:
            zeile = db.execute("SELECT * FROM eintraege WHERE id = ?", (sid,)).fetchone()
            self.assertEqual(planung.ziehbar(db, zeile), (False, "messplan_veraltet"))
            with mock.patch.object(messplan, "schalter", return_value="aus"):
                self.assertEqual(planung.ziehbar(db, zeile), (True, None))
        self.ok(self.setzen(sid, agent="a1-po"))  # der Weg heraus, nach der Freigabe nur der T-PO
        self.ok(self.ziehen(sid))

    def test_verweigerung_nennt_den_weg(self):
        sid = self.freigegeben()
        self.sql("UPDATE eintraege SET aendert = 'plattformen/b.py' WHERE id = ?", (sid,))
        self.assertEqual(self.nein(self.ziehen(sid), "messplan_veraltet")["daten"]["ersatz"], planung.ZIEHEN_ERSATZ["messplan_veraltet"])
        with mock.patch.object(messplan, "laden", side_effect=OSError):
            self.assertIn("E-PO", self.nein(self.ziehen(sid), "messplan_daten_ungueltig")["daten"]["ersatz"])

    def test_jeder_grund_mit_handlung_hat_weg_und_wartegrund(self):
        self.assertEqual(set(planung.ZIEHEN_ERSATZ), {g for g in is_alive.laden()["gruende"] if g.startswith(("messplan_", "planlinter_"))})

    def wecken(self):
        """Die Meldungen eines Durchgangs: was der Takt überspringt, an den T-PO."""
        m = kern.modell()
        uebersprungen = takt.faellige_arbeit(m)[1]
        takt._ziehsperre_melden(uebersprungen, m)
        takt._marken_raeumen(uebersprungen)
        with kern.lesen() as db:
            return [(z["an"], z["code"], z["status"]) for z in db.execute("SELECT * FROM nachrichten WHERE von = 'takt' AND inhalt LIKE '%messplan_veraltet%' ORDER BY rowid")]

    def test_stehen_weckt_den_t_po_einmal_und_nach_der_loesung_neu(self):
        sid = self.freigegeben()
        self.assertEqual(self.wecken(), [])
        self.sql("UPDATE eintraege SET aendert = 'plattformen/b.py' WHERE id = ?", (sid,))
        auftrag = ("a1-po", bus.AUFTRAG, "offen")
        self.assertEqual(self.wecken(), [auftrag])
        self.assertEqual(self.letzter("takt.ziehsperre")["daten"]["story"], sid)
        self.assertEqual(self.wecken(), [auftrag], "einmal je Story, Runde und Grund")
        self.ok(self.setzen(sid, agent="a1-po"))
        self.assertEqual(self.wecken(), [auftrag], "gelöst: keine neue Meldung, die Marke fällt")
        self.sql("UPDATE eintraege SET aendert = 'plattformen/a.py' WHERE id = ?", (sid,))
        self.assertEqual(self.wecken(), [auftrag, auftrag], "in derselben Runde wieder veraltet")

    def test_verdeckter_grund_meldet_nicht_neu(self):
        sid = self.freigegeben()
        self.sql("UPDATE eintraege SET aendert = 'plattformen/b.py' WHERE id = ?", (sid,))
        self.assertEqual(len(self.wecken()), 1)
        takt._marken_raeumen([])  # ein Durchgang, in dem ein anderer Halt den Grund verdeckt
        self.assertEqual(len(self.wecken()), 1)

    def test_ohne_t_po_geht_die_meldung_an_den_stab(self):
        sid = self.freigegeben()
        m = kern.modell()
        for team in m["teams"].values():
            team["po_agent"] = ""
        takt._ziehsperre_melden([{"gegenstand": sid, "grund": "messplan_veraltet"}], m)
        self.assertEqual(self.letzter("takt.ziehsperre")["daten"]["an"], "stabs-agent")

    def test_archivierter_t_po_zaehlt_wie_keiner(self):
        sid, m = self.freigegeben(), kern.modell()
        with kern.lesen() as db:
            po = m["teams"][db.execute("SELECT team FROM eintraege WHERE id = ?", (sid,)).fetchone()["team"]]["po_agent"]
        m["agents"][po]["status"] = "archiviert"
        takt._ziehsperre_melden([{"gegenstand": sid, "grund": "messplan_daten_ungueltig"}], m)
        self.assertEqual(self.letzter("takt.ziehsperre")["daten"]["an"], "stabs-agent")
        self.assertEqual(len(self.datenmeldungen()), 1)

    def test_nach_der_meldung_archivierter_t_po_der_stab_erfaehrt_es_einmal(self):
        sid, m = self.freigegeben(), kern.modell()
        with kern.lesen() as db:
            po = m["teams"][db.execute("SELECT team FROM eintraege WHERE id = ?", (sid,)).fetchone()["team"]]["po_agent"]
        for grund in ("messplan_veraltet", "messplan_daten_ungueltig"):
            m["agents"][po]["status"] = "aktiv"
            lage, an = [{"gegenstand": sid, "grund": grund}], []
            for status in ("aktiv", "aktiv", "archiviert", "archiviert"):
                m["agents"][po]["status"] = status
                takt._ziehsperre_melden(lage, m)
                with kern.lesen() as db:
                    an.append([z["an"] for z in db.execute("SELECT an FROM nachrichten WHERE von = 'takt' AND inhalt LIKE ? ORDER BY rowid", (f"%verweigert {grund};%",))])
            self.assertEqual(an, [[po], [po], [po, "stabs-agent"], [po, "stabs-agent"]], grund)

    def datenmeldungen(self):
        with kern.lesen() as db:
            return [z["inhalt"] for z in db.execute("SELECT inhalt FROM nachrichten WHERE von = 'takt' AND inhalt LIKE '%messplan_daten_ungueltig%' ORDER BY rowid")]

    def test_ungueltige_daten_eine_meldung_je_grund(self):
        sid, m = self.freigegeben(), kern.modell()
        with kern.lesen() as db:
            andere = db.execute("SELECT id FROM eintraege WHERE id != ? AND ebene = 'feature' LIMIT 1", (sid,)).fetchone()["id"]
        lage = [{"gegenstand": g, "grund": "messplan_daten_ungueltig"} for g in (sid, andere)]
        with mock.patch.object(messplan, "laden", side_effect=OSError):
            for _ in range(2):
                takt._ziehsperre_melden(lage, m)
                takt._marken_raeumen(lage)
            takt._marken_raeumen([])  # verdeckt: Die Datei ist weiter unlesbar
            takt._ziehsperre_melden(lage, m)
        (text,) = self.datenmeldungen()
        self.assertIn(sid, text)
        self.assertIn(andere, text)
        takt._marken_raeumen([])  # die Datei ist wieder lesbar
        takt._ziehsperre_melden(lage, m)
        self.assertEqual(len(self.datenmeldungen()), 2)

    def test_die_frist_zaehlt_ab_der_sperre(self):
        sid = self.freigegeben()
        self.sql("UPDATE eintraege SET aendert = 'plattformen/b.py' WHERE id = ?", (sid,))

        def befund(minuten):
            with kern.lesen() as db:
                zeile = db.execute("SELECT * FROM eintraege WHERE id = ?", (sid,)).fetchone()
                with mock.patch.object(is_alive, "_letzte_bewegung", return_value=kern.jetzt() - timedelta(days=2)):
                    return is_alive.pruefen(db, zeile, jetzt=kern.jetzt() + timedelta(minutes=minuten), weiter={})
        self.assertEqual(befund(0)["zustand"], "steht", "noch nicht gebucht: ab der letzten Bewegung")
        planung.wartezeiten_buchen([{"gegenstand": sid, "grund": "messplan_veraltet"}])
        self.assertEqual(befund(30)["begruendung"]["grund"], "messplan_veraltet")
        self.assertEqual(befund(61)["zustand"], "steht")
        planung.wartezeiten_buchen([])
        self.assertEqual(befund(30)["zustand"], "steht", "im letzten Durchgang nicht gebucht")

    def test_unlesbarer_schalter_haelt_das_ziehen(self):
        sid = self.freigegeben()
        with mock.patch.object(messplan, "laden", side_effect=OSError):
            self.nein(self.ziehen(sid), "messplan_daten_ungueltig")

    def test_nach_dem_ziehen_und_im_bestand_haelt_nichts(self):
        sid = self.freigegeben()
        self.sql("UPDATE eintraege SET messplan = '' WHERE id = ?", (sid,))
        self.sql("UPDATE planungen SET messplan = 'alt' WHERE id = ?", (self.p,))
        self.ok(self.ziehen(sid))
        self.sql("UPDATE planungen SET messplan = 'pflicht' WHERE id = ?", (self.p,))
        with kern.lesen() as db:
            zeile = db.execute("SELECT * FROM eintraege WHERE id = ?", (sid,)).fetchone()
            self.assertEqual(planung.ziehbar(db, zeile), (True, None))


class Takt(TorTest):
    def test_unlesbarer_schalter_haelt_die_faellige_arbeit_nicht_an(self):
        self.story()
        with kern.lesen() as db, mock.patch.object(messplan, "laden", side_effect=OSError):
            arbeit = {a[0]: a[3] for a in planung.faellige_arbeit(db, kern.modell())}
        self.assertIn("messplan", arbeit["planung_team"])


class Bestand(TorTest):
    TOR = "aus"

    def test_planung_von_vor_dem_einschalten_laeuft_weiter(self):
        sid = self.story()
        self.assertEqual(self.planung_von(sid)["messplan"], "alt")
        self.schalten("an")
        self.teams_fertig(self.p)
        self.planung_freigeben(self.p)
        self.assertEqual(self.planung_von(sid)["status"], "freigegeben")

    def test_migration_bestand_bekommt_alt_und_ein_zweiter_lauf_stellt_nichts_um(self):
        sid = self.story()
        schritt = next(s for n, s in kern.MIGRATIONEN if n.endswith("_messplan"))
        with kern.transaktion() as db:
            db.execute("ALTER TABLE planungen DROP COLUMN messplan")
            db.execute("ALTER TABLE eintraege DROP COLUMN messplan")
            schritt(db, set())
            self.assertEqual(db.execute("SELECT messplan FROM planungen WHERE id = ?", (self.p,)).fetchone()[0], "alt")
            self.assertEqual(db.execute("SELECT messplan FROM eintraege WHERE id = ?", (sid,)).fetchone()[0], "")
            db.execute("UPDATE planungen SET messplan = 'pflicht'")
            schritt(db, set())
            self.assertEqual(db.execute("SELECT messplan FROM planungen WHERE id = ?", (self.p,)).fetchone()[0], "pflicht")


class Quellen(test_messlauf.MessTest):
    """Der Vorschlag liest Testkarte und Dateien vom Hauptzweig des echten Produkts."""

    def setUp(self):
        super().setUp()
        schreibe_json(kern.modell_pfad(), test_messlauf.modell_mit_messplan())

    def test_quellen_vom_hauptzweig(self):
        self.committen(self.repo, {**test_messlauf.PLAN_DATEIEN, "model/testkarte.yaml": json.dumps(test_messlauf.PLAN_KARTE)}, "Basis")
        q = messplan.quellen("A1", kern.modell())
        self.assertEqual([(x["produkt"], x["karten"], x["suiten"]) for x in q], [("organisation", [test_messlauf.PLAN_KARTE], list(test_messlauf.PLAN_VOR))])
        v = messplan.vorschlag(story("plattformen/alpha.py"), [kriterium()], q, messplan_pruefungen())
        self.assertEqual(v["stufen"][0]["tests"], sorted({A, "operator/uebergabe/linter/test_lint.py", *test_messlauf.PLAN_AUSWAHL}))

    def test_kaputte_karte_verweigert(self):
        self.committen(self.repo, {"model/testkarte.yaml": "a: [1\n"}, "Basis")
        with self.assertRaises(kern.Verweigert) as fang:
            messplan.quellen("A1", kern.modell())
        self.assertEqual((fang.exception.grund, fang.exception.daten["ursache"]), ("messplan_unlesbar", "kein_yaml"))

    def test_ohne_hauptzweig_oder_repo_verweigert(self):
        self.committen(self.repo, {**test_messlauf.PLAN_DATEIEN, "model/testkarte.yaml": json.dumps(test_messlauf.PLAN_KARTE)}, "Basis")
        self.git(self.repo, "checkout", "--quiet", "--detach")
        fehlt = json.loads(kern.modell_pfad().read_text(encoding="utf-8"))
        next(t for t in fehlt["teams"] if t["id"] == "A1")["produkte"] = ["gibt-es-nicht"]
        for modell in (None, fehlt):
            if modell:
                schreibe_json(kern.modell_pfad(), modell)
            with self.subTest(modell=bool(modell)), self.assertRaises(kern.Verweigert) as fang:
                messplan.quellen("A1", kern.modell())
            self.assertEqual((fang.exception.grund, fang.exception.daten["ursache"]), ("messplan_unlesbar", "kein_hauptzweig"))

    def test_ohne_testkarte_braucht_der_vorschlag_einen_grund(self):
        self.committen(self.repo, test_messlauf.PLAN_DATEIEN, "ohne Karte")
        s = story("plattformen/alpha.py", team="A1")
        k = [kriterium(messbar="plattformen/tests/test_alpha.py ist grün")]
        with self.assertRaises(kern.Verweigert) as fang:
            messplan.vorbereiten(s, k, "vorschlag", kern.modell())
        self.assertEqual((fang.exception.grund, fang.exception.daten["ohne_testkarte"]), ("messplan_grund_fehlt", ["organisation"]))
        eigener = json.dumps({**fang.exception.daten["vorschlag"], "grund": "keine Testkarte"})
        self.assertEqual(json.loads(messplan.vorbereiten(s, k, eigener, kern.modell()))["grund"], "keine Testkarte")

    def test_team_ohne_produkt(self):
        self.assertEqual(messplan.quellen("gibt-es-nicht", kern.modell()), [])


def messplan_pruefungen():
    import prueflauf
    return prueflauf.pruefungen(kern.modell())


if __name__ == "__main__":
    unittest.main()
