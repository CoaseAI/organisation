"""S-1669: Ein roter Messlauf mit Abbruch in setUpClass, setUpModule, tearDownClass, beim Modulimport oder in load_tests behält seine echte JUnit und endet als
rot; der Abgleich mit `Ran N` wird dabei nicht schwächer. Die Berichte schreibt der echte Läufer (`parallel_suite.LAEUFER`) in eigenen Prozessen;
zusammengeführt wird mit den Funktionen der Plattform. Die JUnit eines Messrechners schreibt der echte Sammler (`container_lauf.SAMMLER`). Gelaufen sind testcases minus Abbrüche: Der Ersatztest eines Imports zählt in N, aber nicht als Test."""
import hashlib
import os
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from unittest import mock

import hilfe  # noqa: F401  setzt sys.path auf plattformen/; muss vor den Modulen stehen
import container_lauf
import kern
import messlauf
import parallel_suite
import prueflauf
import test_messpacht as pacht
import zaehlung

KOPF = "import unittest\n"
ABBRUECHE = KOPF + """
class Vorher(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        raise RuntimeError("setUpClass bricht ab")

    def test_nie(self):
        pass

class Nachher(unittest.TestCase):
    @classmethod
    def tearDownClass(cls):
        raise RuntimeError("tearDownClass bricht ab")

    def test_laeuft(self):
        pass
"""
MODUL = KOPF + """
def setUpModule():
    raise RuntimeError("setUpModule bricht ab")

class K(unittest.TestCase):
    def test_nie(self):
        pass
"""
ROT = KOPF + """
class K(unittest.TestCase):
    def test_ok(self):
        pass

    def test_rot(self):
        self.fail("rot")

    def test_fehler(self):
        raise RuntimeError("kaputt")

    @unittest.skip("kein Grund")
    def test_uebersprungen(self):
        pass
"""
GRUEN = KOPF + """
class K(unittest.TestCase):
    def test_eins(self):
        pass

    def test_zwei(self):
        pass
"""
IMPORT = "import gibt_es_nicht_s1669\n"
LADEN = KOPF + """
def load_tests(loader, tests, pattern):
    raise RuntimeError("load_tests bricht ab")
"""
ROTE_DATEIEN = {"test_abbrueche.py": ABBRUECHE, "test_import.py": IMPORT, "test_laden.py": LADEN, "test_modul.py": MODUL, "test_rot.py": ROT}
IMPORT_DATEIEN = {"test_gruen.py": GRUEN, "test_import.py": IMPORT}


def lauf(dateien, gruppen):
    """(JUnit, Ausgabe) wie ein verteilter Lauf: je Gruppe ein Prozess mit dem echten Läufer."""
    berichte, summen, ausgabe = [], [], ""
    with tempfile.TemporaryDirectory() as ordner:
        start = Path(ordner) / "start"
        start.mkdir()
        for name, inhalt in dateien.items():
            (start / name).write_text(inhalt, encoding="utf-8")
        for nummer, gruppe in enumerate(gruppen):
            tmp = Path(ordner) / f"tmp{nummer}"
            tmp.mkdir()
            roh = tmp / "ausgabe"
            with open(roh, "wb") as ziel:
                subprocess.run([sys.executable, "-B", "-c", parallel_suite.LAEUFER, str(start), "-", *gruppe], cwd=ordner, stdin=subprocess.DEVNULL,
                               env={**os.environ, "TMPDIR": str(tmp)}, stdout=ziel, stderr=subprocess.STDOUT, timeout=60, check=False)
            ausgabe += roh.read_text(encoding="utf-8")
            summen.append(parallel_suite.summe_lesen(roh, 1 << 20))
            berichte.append(parallel_suite.junit_lesen((tmp / parallel_suite.JUNIT_NAME).read_bytes()))
    rot = any(not ende.startswith("OK") for _, ende in summen)
    ausgabe += "\n== zusammengeführt aus den JUnit-Berichten\n" + parallel_suite.namen_zusammenfuehren(berichte)
    ausgabe += parallel_suite.gemeinsame_summe(summen, rot, 0.1)
    return parallel_suite.junit_zusammenfuehren(berichte), ausgabe


def sammler(dateien, prozesse):
    """(JUnit, Ausgabe) wie im Container eines Messrechners: der echte Sammler, seriell (1) oder verteilt."""
    with tempfile.TemporaryDirectory() as ordner:
        wurzel = Path(ordner)
        for name in ("model/abschnitte", "tests", "tmp"):
            (wurzel / name).mkdir(parents=True)
        (wurzel / "model" / "abschnitte" / "macos_tests.yaml").write_text("macos_tests: []\n", encoding="utf-8")
        for name, inhalt in dateien.items():
            (wurzel / "tests" / name).write_text(inhalt, encoding="utf-8")
        ziel = wurzel / "junit.xml"
        fertig = subprocess.run([sys.executable, "-B", "-c", container_lauf.SAMMLER, "--prozesse", str(prozesse), "--junit", str(ziel), "-s", "tests"], cwd=wurzel,
                                env={**os.environ, "TMPDIR": str(wurzel / "tmp")}, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                timeout=60, check=False)
        return ziel.read_bytes(), fertig.stdout.decode("utf-8")


def abgleich(junit, ausgabe, gruen=False):
    return messlauf.junit_gegen_summe(zaehlung.junit_zahlen(junit), ausgabe, junit, gruen)


def aendern(junit, weg=(), dazu=(), umbenennen=None):
    """Die XML mit fehlenden, zusätzlichen (classname, name, art) oder umbenannten testcases."""
    wurzel = ET.fromstring(junit)
    for fall in list(wurzel):
        if fall.get("name") in weg:
            wurzel.remove(fall)
        elif umbenennen and fall.get("name") == umbenennen[0]:
            fall.set("classname", umbenennen[1])
            fall.set("name", umbenennen[2])
    for klasse, name, art in dazu:
        fall = ET.SubElement(wurzel, "testcase", classname=klasse, name=name)
        if art:
            ET.SubElement(fall, art)
    return ET.tostring(wurzel, encoding="utf-8")


class RoterLauf(unittest.TestCase):
    """k1: seriell (ein Prozess) und parallel (je Datei ein Prozess)."""

    def pruefen(self, gruppen):
        junit, ausgabe = lauf(ROTE_DATEIEN, gruppen)
        zahlen = abgleich(junit, ausgabe)
        self.assertNotIn("grund", zahlen)
        self.assertEqual((zahlen["fehler"], zahlen["fehlschlaege"], zahlen["uebersprungen"], zahlen["abbrueche"]), (6, 1, 1, 5))
        self.assertIn("Ran 7 tests", ausgabe.rsplit("\n== zusammengeführt", 1)[1])
        self.assertEqual(zahlen["tests"] - zahlen["abbrueche"], 5)  # N minus die zwei Ersatztests
        self.assertEqual(zahlen["sha256"], hashlib.sha256(junit).hexdigest())

    def pruefen_import(self, gruppen):
        junit, ausgabe = lauf(IMPORT_DATEIEN, gruppen)
        zahlen = abgleich(junit, ausgabe)
        self.assertNotIn("grund", zahlen)
        self.assertIn("Ran 3 tests", ausgabe.rsplit("\n== zusammengeführt", 1)[1])
        self.assertEqual((zahlen["tests"], zahlen["abbrueche"], zahlen["fehler"], zahlen["fehlschlaege"], zahlen["uebersprungen"]), (3, 1, 1, 0, 0))
        abbrueche = [f for f in ET.fromstring(junit) if f.get("classname") == "unittest.loader._FailedTest"]
        self.assertEqual([(f.get("name"), [k.tag for k in f]) for f in abbrueche], [("test_import", ["error"])])

    def test_seriell(self):
        self.pruefen([sorted(ROTE_DATEIEN)])

    def test_parallel(self):
        self.pruefen([[d] for d in sorted(ROTE_DATEIEN)])

    def test_import_seriell(self):
        self.pruefen_import([sorted(IMPORT_DATEIEN)])

    def test_import_parallel(self):
        self.pruefen_import([[d] for d in sorted(IMPORT_DATEIEN)])

    def test_ausgabe_ohne_namensteil(self):
        junit, ausgabe = lauf({"test_abbrueche.py": ABBRUECHE}, [["test_abbrueche.py"]])
        eigene = ausgabe.split("\n== zusammengeführt")[0]
        self.assertEqual(abgleich(junit, eigene)["abbrueche"], 2)


class AbgleichNichtGelockert(unittest.TestCase):
    """k2: Jede Abweichung wird verworfen."""

    @classmethod
    def setUpClass(cls):
        cls.junit, cls.ausgabe = lauf(ROTE_DATEIEN, [sorted(ROTE_DATEIEN)])
        namen = [f.get("name") for f in ET.fromstring(cls.junit)]
        cls.ok = next(n for n in namen if n == "test_ok")
        cls.fehler = next(n for n in namen if n == "test_fehler")

    def verworfen(self, junit, ausgabe=None):
        self.assertEqual(abgleich(junit, ausgabe or self.ausgabe), {"grund": "junit_abweichung"})

    def test_ein_testcase_fehlt(self):
        self.verworfen(aendern(self.junit, weg=(self.ok,)))

    def test_ein_testcase_ist_zu_viel(self):
        self.verworfen(aendern(self.junit, dazu=(("m.K", "test_neu", ""),)))

    def test_abbrueche_passen_nicht_zur_ausgabe(self):
        ausgabe = "\n".join(z for z in self.ausgabe.split("\n") if not z.startswith("ERROR: setUpModule"))
        self.verworfen(self.junit, ausgabe)

    def test_fehlend_und_ueberzaehlig_heben_sich_nicht_auf(self):
        self.verworfen(aendern(self.junit, weg=(self.ok,), dazu=(("", "setUpClass (m.K)", "error"),)))
        abbruch = next(f.get("name") for f in ET.fromstring(self.junit) if f.get("classname", "").startswith("setUpClass"))
        self.verworfen(aendern(self.junit, weg=(abbruch,), dazu=(("m.K", "test_neu", "error"),)))

    def test_roter_test_als_abbruch(self):
        self.verworfen(aendern(self.junit, umbenennen=(self.fehler, "setUpClass (test_rot", "K)")))

    def test_roter_test_als_importabbruch(self):
        self.verworfen(aendern(self.junit, umbenennen=(self.fehler, "unittest.loader._FailedTest", "test_rot")))

    def test_importabbruch_passt_nicht_zur_ausgabe(self):
        ausgabe = "\n".join(z for z in self.ausgabe.split("\n") if not z.startswith("ERROR: test_import "))
        self.verworfen(self.junit, ausgabe)

    def test_importabbruch_fehlt_in_der_junit(self):
        self.verworfen(aendern(self.junit, weg=("test_import",)))
        self.verworfen(aendern(self.junit, weg=("test_import",), dazu=(("m.K", "test_neu", "error"),)))

    def test_fehlender_roter_test_ersetzt_durch_bestandenen(self):
        self.verworfen(aendern(self.junit, weg=(self.fehler,), dazu=(("m.K", "test_neu", ""),)))

    def test_ohne_ende_der_summe(self):
        self.verworfen(self.junit, self.ausgabe.replace("\nFAILED (", "\nabgeschnitten ("))


class NieGruen(unittest.TestCase):
    """k3: Eine grüne Rückmeldung mit Abbruch, failure oder error in der JUnit zählt nie."""

    AUSGABE = "Ran 1 test in 0.1s\n\nOK\n"

    def gruen(self, junit, ausgabe=AUSGABE):
        return abgleich(junit, ausgabe, gruen=True)

    def test_abbruch(self):
        for art in ("error", "skipped", ""):
            with self.subTest(art=art):
                junit = aendern(b"<testsuite />", dazu=(("m.K", "test_a", ""), ("", "setUpClass (m.K)", art)))
                self.assertEqual(self.gruen(junit), {"grund": "junit_abweichung"})

    def test_importabbruch(self):
        for art in ("error", "skipped", ""):
            with self.subTest(art=art):
                junit = aendern(b"<testsuite />", dazu=(("unittest.loader._FailedTest", "test_a", art),))
                self.assertEqual(self.gruen(junit), {"grund": "junit_abweichung"})

    def test_failure_und_error(self):
        for art in ("failure", "error"):
            with self.subTest(art=art):
                self.assertEqual(self.gruen(aendern(b"<testsuite />", dazu=(("m.K", "test_a", art),))), {"grund": "junit_abweichung"})

    def test_rot_auch_ohne_zahlen(self):
        """Ein doppelter testcase nimmt der JUnit die Zahlen, nicht den error."""
        for klasse, name, art in (("m.K", "test_b", "error"), ("m.K", "test_b", "failure"), ("", "setUpClass (m.K)", "skipped")):
            with self.subTest(name=name, art=art):
                junit = aendern(b"<testsuite />", dazu=(("m.K", "test_a", ""), ("m.K", "test_a", ""), (klasse, name, art)))
                self.assertEqual(zaehlung.junit_zahlen(junit), {"grund": "junit_doppelt"})
                self.assertEqual(self.gruen(junit), {"grund": "junit_abweichung"})
        doppelt = aendern(b"<testsuite />", dazu=(("m.K", "test_a", ""), ("m.K", "test_a", "")))
        self.assertEqual(self.gruen(doppelt), {"grund": "junit_doppelt"})  # nur doppelt, nichts rot: wie bisher

    def test_sauber_bleibt(self):
        junit, ausgabe = lauf({"test_gruen.py": GRUEN}, [["test_gruen.py"]])
        zahlen = self.gruen(junit, ausgabe)
        self.assertEqual((zahlen["tests"], zahlen.get("abbrueche")), (2, None))


class UeberDenMessrechner(pacht.FernAufbau):
    """k1 und k3 über `messlauf.ausfuehren` mit dem Ergebnis eines Fernlaufs."""

    def setUp(self):
        super().setUp()
        p = mock.patch.object(kern, "betriebsart", return_value="macos")
        p.start()
        self.addCleanup(p.stop)
        self.verifiziert()

    def ausfuehren(self, dateien, ergebnis, grund):
        return self.melden(*lauf(dateien, [sorted(dateien)]), ergebnis, grund)

    def melden(self, junit, ausgabe, ergebnis, grund):
        self.ausgabe = ausgabe
        self.antwort = {"ergebnis": ergebnis, "grund": grund, "junit": junit}
        messlauf.ausfuehren("ML-901")
        with kern.transaktion() as db:
            zeile = dict(db.execute("SELECT zustand, grund FROM messlaeufe WHERE id = 'ML-901'").fetchone())
            abgelegt = [z["sha256"] for z in db.execute("SELECT sha256 FROM messlauf_junit WHERE messlauf = 'ML-901'")]
        return zeile, abgelegt, hashlib.sha256(junit).hexdigest()

    def test_roter_lauf_ist_rot_mit_echter_junit(self):
        zeile, abgelegt, sha = self.ausfuehren(ROTE_DATEIEN, "rot", "exit 1")
        self.assertEqual((zeile["zustand"], zeile["grund"]), ("rot", "exit 1"))
        self.assertEqual(abgelegt, [sha])

    def test_roter_import_ist_rot_mit_echter_junit(self):
        zeile, abgelegt, sha = self.ausfuehren(IMPORT_DATEIEN, "rot", "exit 1")
        self.assertEqual((zeile["zustand"], zeile["grund"]), ("rot", "exit 1"))
        self.assertEqual(abgelegt, [sha])

    def test_gruener_vergleichslauf(self):
        zeile, abgelegt, sha = self.ausfuehren({"test_gruen.py": GRUEN}, "gruen", "")
        self.assertEqual(zeile["zustand"], "gruen")
        self.assertEqual(abgelegt, [sha])

    def test_gruene_rueckmeldung_mit_abbruch_zaehlt_nie(self):
        zeile, abgelegt, sha = self.ausfuehren(ROTE_DATEIEN, "gruen", "")
        self.assertEqual((zeile["zustand"], zeile["grund"]), ("fehler", "junit_abweichung"))
        self.assertNotIn(sha, abgelegt)

    def test_gruene_rueckmeldung_mit_error_ohne_zahlen_zaehlt_nie(self):
        junit = aendern(b"<testsuite />", dazu=(("m.K", "test_a", ""), ("m.K", "test_a", ""), ("m.K", "test_b", "error")))
        zeile, abgelegt, sha = self.melden(junit, "Ran 3 tests in 0.1s\n\nOK\n", "gruen", "")
        self.assertEqual((zeile["zustand"], zeile["grund"]), ("fehler", "junit_abweichung"))
        self.assertNotIn(sha, abgelegt)

    def test_gruene_rueckmeldung_mit_unlesbarer_junit_zaehlt_nie(self):
        zeile, abgelegt, sha = self.melden(b"<testsuite><testcase name='a'><error/>", "Ran 1 test in 0.1s\n\nOK\n", "gruen", "")
        self.assertEqual((zeile["zustand"], zeile["grund"]), ("fehler", "junit_unlesbar"))
        self.assertNotIn(sha, abgelegt)

    def pruefen_sammler(self, dateien, prozesse, tests, abbrueche):
        """Ein roter Lauf mit der JUnit und der Ausgabe des echten Sammlers."""
        junit, ausgabe = sammler(dateien, prozesse)
        self.assertIn(f"prozesse: {prozesse}\n", ausgabe)
        zahlen = abgleich(junit, ausgabe)
        self.assertEqual((zahlen.get("tests"), zahlen.get("abbrueche")), (tests, abbrueche))
        zeile, abgelegt, sha = self.melden(junit, ausgabe, "rot", "exit 1")
        self.assertEqual((zeile["zustand"], zeile["grund"]), ("rot", "exit 1"))
        self.assertEqual(abgelegt, [sha])

    def test_sammler_nur_eine_datei_mit_importabbruch(self):
        self.pruefen_sammler({"test_import.py": IMPORT}, 1, 1, 1)

    def test_sammler_seriell(self):
        self.pruefen_sammler(ROTE_DATEIEN, 1, 10, 5)

    def test_sammler_parallel(self):
        self.pruefen_sammler(ROTE_DATEIEN, 2, 10, 5)

    def pruefen_sammler_gruen(self, prozesse):
        junit, ausgabe = sammler({"test_eins.py": GRUEN, "test_zwei.py": GRUEN}, prozesse)
        zahlen = abgleich(junit, ausgabe, gruen=True)
        self.assertEqual((zahlen.get("tests"), zahlen.get("abbrueche")), (4, None))
        zeile, abgelegt, sha = self.melden(junit, ausgabe, "gruen", "")
        self.assertEqual((zeile["zustand"], abgelegt), ("gruen", [sha]))

    def test_sammler_gruen_seriell(self):
        self.pruefen_sammler_gruen(1)

    def test_sammler_gruen_parallel(self):
        self.pruefen_sammler_gruen(2)

    def test_abbruch_im_sammler_ohne_zeile_in_der_ausgabe(self):
        """Auch mit der Kennung in `id` gilt ein Abbruch nur, wenn die Ausgabe ihn nennt."""
        junit, ausgabe = sammler({"test_import.py": IMPORT}, 1)
        zeile, abgelegt, sha = self.melden(junit, ausgabe.replace("\nERROR: test_import ", "\nERROR: test_anders "), "rot", "exit 1")
        self.assertEqual((zeile["zustand"], zeile["grund"]), ("fehler", "junit_abweichung"))
        self.assertNotIn(sha, abgelegt)


class LokalAufMain(pacht.FernAufbau):
    """k1 über `messlauf.ausfuehren` mit einem lokalen Lauf: `ausgabe` ist nur das Ende (`prueflauf.AUSGABE_MAX`), `ausgabe_voll` alles."""

    # Mehr Namen, als in das Ende der Ausgabe passen; `test_aaa` steht vorn und fehlt dort
    VIELE = {"test_aaa.py": ABBRUECHE, "test_import.py": IMPORT,
             "test_viele.py": KOPF + "\nclass K(unittest.TestCase):\n" + "".join(f"    def test_{i:03}_rot(self):\n        self.fail()\n\n" for i in range(150))}

    def setUp(self):
        super().setUp()
        kern.konfiguration_setzen(messlauf_fernvergabe=False)

    def ausfuehren(self, dateien, gruppen, ergebnis, voll=lambda text: text):
        junit, ausgabe = lauf(dateien, gruppen)
        self.ende = ausgabe if len(ausgabe) <= prueflauf.AUSGABE_MAX else "…\n" + ausgabe[-prueflauf.AUSGABE_MAX:]
        antwort = {"ergebnis": ergebnis, "grund": "" if ergebnis == "gruen" else "exit 1", "ausgabe": self.ende, "ausgabe_voll": voll(ausgabe), "dauer_ms": 1,
                   "befund": {}, "junit": junit}
        with mock.patch.object(prueflauf, "commit_pruefen", return_value=antwort) as lokal:
            messlauf.ausfuehren("ML-901")
        lokal.assert_called_once()
        self.assertEqual(self.fernlaeufe, [])
        with kern.transaktion() as db:
            zeile = dict(db.execute("SELECT zustand, grund FROM messlaeufe WHERE id = 'ML-901'").fetchone())
        return (zeile["zustand"], zeile["grund"]), (kern.laufzeit() / "messlauf_junit" / "ML-901.xml").read_bytes() == junit

    def test_rot_seriell(self):
        self.assertEqual(self.ausfuehren(ROTE_DATEIEN, [sorted(ROTE_DATEIEN)], "rot"), (("rot", "exit 1"), True))

    def test_rot_parallel(self):
        self.assertEqual(self.ausfuehren(ROTE_DATEIEN, [[d] for d in sorted(ROTE_DATEIEN)], "rot"), (("rot", "exit 1"), True))

    def test_import_seriell(self):
        self.assertEqual(self.ausfuehren(IMPORT_DATEIEN, [sorted(IMPORT_DATEIEN)], "rot"), (("rot", "exit 1"), True))

    def test_import_parallel(self):
        self.assertEqual(self.ausfuehren(IMPORT_DATEIEN, [[d] for d in sorted(IMPORT_DATEIEN)], "rot"), (("rot", "exit 1"), True))

    def test_viele_namen(self):
        stand = self.ausfuehren(self.VIELE, [[d] for d in sorted(self.VIELE)], "rot")
        self.assertNotIn("ERROR: setUpClass", self.ende)
        self.assertEqual(stand, (("rot", "exit 1"), True))

    def test_viele_namen_mit_fehlender_zeile_bleibt_fehler(self):
        """Die volle Ausgabe lockert nicht: Fehlt ein Abbruch auch dort, wird der Lauf verworfen."""
        def ohne(text):
            return "\n".join(z for z in text.split("\n") if not z.startswith("ERROR: setUpClass"))
        self.assertEqual(self.ausfuehren(self.VIELE, [[d] for d in sorted(self.VIELE)], "rot", ohne), (("fehler", "junit_abweichung"), False))

    def test_gruen_seriell(self):
        self.assertEqual(self.ausfuehren({"test_eins.py": GRUEN, "test_zwei.py": GRUEN}, [["test_eins.py", "test_zwei.py"]], "gruen"), (("gruen", ""), True))

    def test_gruen_parallel(self):
        self.assertEqual(self.ausfuehren({"test_eins.py": GRUEN, "test_zwei.py": GRUEN}, [["test_eins.py"], ["test_zwei.py"]], "gruen"), (("gruen", ""), True))


if __name__ == "__main__":
    unittest.main()
