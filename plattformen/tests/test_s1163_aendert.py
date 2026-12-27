"""S-1163 (OPL-267, F-304): `aendert` wird beim Anlegen geprüft (Teil 1), der Plan-Linter gleicht es mit dem Baum des Produkts ab (Teil 2), und in bereit oder
zurück ändert es nur der E-PO (Teil 3)."""
import unittest
from unittest import mock

from hilfe import FirmaTest
from test_bedarf_aendert import BedarfHilfe

import backlog
import kern
import planlinter

# Die Fehlmuster vom 21.12.: je Zeile (Text, Grund)
FEHLMUSTER = (
    ("/etc/hosts", "absolut"),
    ("~/x.txt", "absolut"),
    ("C:\\x\\a.py", "absolut"),
    ("produkte/mdoffice/src/a.py", "produkt_praefix"),
    ("produkte/mdoffice/", "produkt_praefix"),
    ("Tests zur Eindeutigkeit je Ablauf", "freitext"),
    ("plattformen/a.py (neu)", "klammern"),
    ("src/a.py, Doku (README)", "klammern"),
)
ECHTE_FEHLER = ("produkte/mdoffice/src/mdoffice/ablauf.py, Tests zur Eindeutigkeit je Ablauf", "produkte/mdoffice/tests/")


class Form(unittest.TestCase):
    def test_fehlmuster(self):
        for text, grund in FEHLMUSTER:
            with self.subTest(text=text):
                self.assertIn(grund, [f["grund"] for f in planlinter.form_fehler(text)])

    def test_gute_angaben(self):
        for text in ("keine", "", "plattformen/backlog.py, plattformen/tests/", "model/\nadr/\npaket/manifest.txt", "plattformen/tests/test_x.py::A::test_y",
                     "src/*.py", "S-12", "README.md"):
            with self.subTest(text=text):
                self.assertEqual(planlinter.form_fehler(text), [])


class Anlegen(BedarfHilfe):
    def neu(self, **felder):
        with self.als("a1-autor-1"):
            return backlog.eintrag_anlegen("story", "Story", "Nutzer", "Nutzen", "Lücke", "hoch", parent=self.feature, **felder)

    def test_anlegen_verweigert_je_fehlmuster(self):
        for text, grund in FEHLMUSTER:
            with self.subTest(text=text):
                daten = self.nein(self.neu(aendert=text), "aendert_kein_pfad")["daten"]
                self.assertIn(grund, [f["grund"] for f in daten["fehler"]])
                self.assertTrue(daten["eintrag"])

    def test_echte_fehlmuster_vom_21_12(self):
        for text in ECHTE_FEHLER:
            with self.subTest(text=text):
                daten = self.nein(self.neu(aendert=text), "aendert_kein_pfad")["daten"]
                self.assertTrue(daten["eintrag"].startswith("produkte/mdoffice/") or daten["eintrag"].startswith("Tests"))

    def test_anlegen_gueltig(self):
        self.ok(self.neu(aendert="plattformen/backlog.py, plattformen/tests/, adr/"))

    def test_aendern_im_entwurf_verweigert_und_nennt_den_eintrag(self):
        sid = self.story(aendert="src/a.py")
        for text, grund in FEHLMUSTER:
            with self.subTest(text=text), self.als("a1-autor-1"):
                daten = self.nein(backlog.eintrag_aendern(sid, aendert=text), "aendert_kein_pfad")["daten"]
                self.assertEqual((daten["story"], grund in [f["grund"] for f in daten["fehler"]]), (sid, True))
        self.assertEqual(self.zeile(sid)["aendert"], "src/a.py")
        with self.als("a1-autor-1"):
            self.ok(backlog.eintrag_aendern(sid, aendert="src/b.py"))


class Linter(BedarfHilfe):
    BAUM = ["plattformen/backlog.py", "plattformen/tests/test_a.py", "model/platforms.yaml", "adr/0001-x.md", "README.md"]

    def befunde(self, aendert):
        story = {"id": "S-1", "aendert": aendert}
        return planlinter.aendert_befunde_story(story, ["probe"], {"probe": self.BAUM})

    def test_unbekannter_pfad_negativ(self):
        for text in ("fehlt/ordner/a.py", "fehlt/", "model/gibt_es_nicht/"):
            with self.subTest(text=text):
                (fund,) = self.befunde(text)
                self.assertEqual((fund["code"], fund["kennung"], fund["pfad"]), ("aendert_unbekannt", "S-1", text))

    def test_bekannter_pfad_positiv(self):
        for text in ("plattformen/backlog.py", "plattformen/neu.py", "plattformen/tests/", "plattformen/tests/test_neu.py", "model/", "adr/0002-neu.md", "neu.txt",
                     "plattformen/tests/test_a.py::A::test_x", "plattformen/*.py", "probe/README.md", "keine"):
            with self.subTest(text=text):
                self.assertEqual(self.befunde(text), [])

    def test_ohne_lesbaren_baum_kein_fund(self):
        self.assertEqual(planlinter.aendert_befunde_story({"id": "S-1", "aendert": "fehlt/a.py"}, ["probe"], {"probe": None}), [])

    def test_anzeige_auch_ohne_tor(self):
        self.assertEqual(planlinter.schalter(), "aus")
        sid = self.story(aendert="fehlt/ordner/a.py")
        m = kern.modell()
        m["teams"]["A1"]["produkte"] = ["probe"]
        with mock.patch.object(planlinter, "hauptbaum", return_value=self.BAUM), kern.lesen() as db:
            fund = planlinter.aendert_befunde(db, self.p, m)
        self.assertEqual([(f["kennung"], f["code"]) for f in fund], [(sid, "aendert_unbekannt")])
        with kern.lesen() as db:
            self.assertEqual(planlinter.aendert_befunde(db, self.p, kern.modell()), [], "ohne Produkt am Team gibt es keinen Baum")


class Zustimmung(FirmaTest):
    def eintrag(self, kennung):
        with kern.lesen() as db:
            return dict(db.execute("SELECT * FROM eintraege WHERE id = ?", (kennung,)).fetchone())

    def aendern(self, story, wer, **werte):
        with self.als(wer):
            return backlog.eintrag_aendern(story, **werte)

    def test_bereit_nur_mit_zustimmung_des_e_po(self):
        story = self.story_bereit()
        alt = self.eintrag(story)["aendert"]
        for wer in ("a1-po", "a1-autor-1", "einheit-q-po", "stabs-agent"):
            with self.subTest(wer=wer):
                self.nein(self.aendern(story, wer, aendert="docs/neu.md"), "aendert_nur_mit_zustimmung")
        self.assertEqual(self.eintrag(story)["aendert"], alt)
        self.nein(self.aendern(story, "einheit-a-po", aendert="docs/neu.md", was="Anderes"), "aendert_allein")
        self.nein(self.aendern(story, "einheit-a-po", aendert="/etc/hosts"), "aendert_kein_pfad")
        self.ok(self.aendern(story, "einheit-a-po", aendert="docs/neu.md"))
        self.assertEqual(self.eintrag(story)["aendert"], "docs/neu.md")
        with kern.lesen() as db:
            (von,) = db.execute("SELECT von FROM eintrag_aenderungen WHERE eintrag = ? AND feld = 'aendert' AND nachher = 'docs/neu.md'", (story,)).fetchone()
        self.assertEqual(von, "einheit-a-po")

    def test_zurueck_wie_bereit(self):
        story = self.story_bereit()
        with kern.transaktion() as db:
            db.execute("UPDATE eintraege SET status = 'zurueck' WHERE id = ?", (story,))
        self.nein(self.aendern(story, "a1-po", aendert="docs/neu.md"), "aendert_nur_mit_zustimmung")
        self.ok(self.aendern(story, "einheit-a-po", aendert="docs/neu.md"))

    def test_andere_felder_bleiben_beim_t_po(self):
        story = self.story_bereit()
        self.ok(self.aendern(story, "a1-po", konsequenz="Neu gefasst"))


if __name__ == "__main__":
    unittest.main()
