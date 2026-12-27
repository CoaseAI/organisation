"""S-425 (Z-38 A-k25, T-101): Verteilung und Zusammenführung der parallelen Suite (`parallel_suite.py`). Die Läufe hier gehen über `prueflauf.commit_pruefen`,
also denselben Weg wie Zustimmungs- und Messlauf, je einmal seriell und mit `prozesse` auf demselben Commit."""
import contextlib
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import unittest
from pathlib import Path
from unittest import mock

import hilfe  # noqa: F401  zuerst: legt plattformen/ in sys.path, auch unter pytest
import kern
import parallel_suite as ps
import prueflauf
import test_prueflauf as tp

BEFEHL = ["python3", "-m", "unittest", "discover", "-s", "tests"]


def quelltext(klasse, anzahl, zusatz=""):
    """Eine Testdatei mit `anzahl` grünen Tests, die ihren Namen ausgeben; `zusatz` sind weitere Zeilen der Klasse."""
    tests = "".join(f"    def test_{i}(self):\n        print('LIEF', self.id())\n" for i in range(anzahl))
    return f"import time\nimport unittest\n\n\nclass {klasse}(unittest.TestCase):\n{tests}{zusatz}"


GRUEN = {"tests/test_probe.py": quelltext("Probe", 1), "tests/test_b.py": quelltext("B", 2), "tests/test_c.py": quelltext("C", 3),
         "tests/test_d.py": quelltext("D", 1)}
ROT = quelltext("D", 1, "    def test_rot(self):\n        self.fail('absichtlich')\n")
UEBERSPRUNGEN = quelltext("D", 1, "    @unittest.skip('x')\n    def test_aus(self):\n        pass\n")


def lief(ausgabe):
    return sorted(z.split("LIEF ", 1)[1].strip() for z in ausgabe.splitlines() if "LIEF " in z)


class Verteilung(unittest.TestCase):
    def test_laengste_zuerst_auf_den_leichtesten_prozess(self):
        zeiten = {"test_a.py": 10.0, "test_b.py": 6.0, "test_c.py": 5.0, "test_d.py": 4.0}
        self.assertEqual(ps.verteilen(sorted(zeiten), zeiten, 2), [["test_a.py", "test_d.py"], ["test_b.py", "test_c.py"]])

    def test_jede_datei_genau_einmal_und_kein_prozess_leer(self):
        dateien = [f"test_{i:02}.py" for i in range(11)]
        for prozesse in (1, 2, 4, 11, 16):
            for zeiten in ({}, {"test_03.py": 100.0, "test_04.py": 0.0}):
                with self.subTest(prozesse=prozesse, zeiten=zeiten):
                    gruppen = ps.verteilen(dateien, zeiten, prozesse)
                    self.assertEqual(sorted(d for g in gruppen for d in g), dateien)
                    self.assertEqual(len(gruppen), min(prozesse, len(dateien)))
                    self.assertTrue(all(gruppen))

    def test_ohne_messung_gleich_viele_und_unbekannte_wiegen_den_median(self):
        self.assertEqual([len(g) for g in ps.verteilen(["a", "b", "c", "d"], {}, 2)], [2, 2])
        # a und b gemessen (9 und 1, Median 5): neu zählt 5 und kommt zu b.
        self.assertEqual(ps.verteilen(["a", "b", "neu"], {"a": 9.0, "b": 1.0}, 2), [["a"], ["neu", "b"]])

    def test_prozesse_nur_bei_discover(self):
        gut = {"art": "test", "befehl": [*BEFEHL, "-t", "tests", "-p", "test_*.py"], "prozesse": 4}
        self.assertTrue(ps.konfiguration_gueltig(gut))
        self.assertTrue(ps.konfiguration_gueltig({"art": "test", "befehl": ["npm", "test"]}))
        for aendern in ({"prozesse": 0}, {"prozesse": ps.PROZESSE_MAX + 1}, {"prozesse": True}, {"prozesse": "4"}, {"art": "linter"},
                        {"befehl": ["python3", "-m", "pytest", "tests"]}, {"befehl": [*BEFEHL, "-t", "anders"]}, {"befehl": [*BEFEHL, "-v"]},
                        {"befehl": [*BEFEHL, "-k", "x"]}, {"befehl": [*BEFEHL, "-s", "tests"]},
                        {"befehl": ["python3", "-m", "unittest", "discover", "-s", "../x"]}):
            with self.subTest(aendern=aendern):
                self.assertFalse(ps.konfiguration_gueltig({**gut, **aendern}))


class Dateien(tp.PrueflaufTest):
    def anlegen(self, *namen):
        for name in namen:
            ziel = self.home / "baum" / name
            ziel.parent.mkdir(parents=True, exist_ok=True)
            ziel.write_text("", encoding="utf-8")
        return ps.dateien_finden(self.home / "baum", "tests", "test*.py")

    def test_unterordner_oder_kein_modulname_heisst_seriell(self):
        self.assertEqual(self.anlegen("tests/test_b.py", "tests/test_a.py", "tests/hilfe.py"), ["test_a.py", "test_b.py"])
        self.assertIsNone(self.anlegen("tests/unter/test_c.py"))
        (self.home / "baum" / "tests" / "unter" / "test_c.py").unlink()
        self.assertIsNone(self.anlegen("tests/test-mit-strich.py"))

    def test_zeiten_aus_dem_prozess_nur_als_zahlen_ohne_link(self):
        datei = self.home / "zeiten.json"
        datei.write_text('{"a": 1.5, "b": -1, "c": "2", "d": NaN, "e": true, "f": 999999}', encoding="utf-8")
        self.assertEqual(ps._zeiten_lesen(datei), {"a": 1.5})
        link = self.home / "link.json"
        os.symlink(datei, link)
        self.assertEqual(ps._zeiten_lesen(link), {})
        for inhalt in ("[1]", "kein json", " " * (ps.ZEITEN_BYTES_MAX + 1)):
            datei.write_text(inhalt, encoding="utf-8")
            self.assertEqual(ps._zeiten_lesen(datei), {})


class Zusammenfuehrung(tp.PrueflaufTest):
    def test_gemeinsame_summe_liest_unittest_befund(self):
        text = ps.gemeinsame_summe([(3, "OK"), (4, "FAILED (failures=1, errors=2, skipped=1)"), (2, "OK (skipped=2)")], True, 1.0)
        datei = self.home / "s.ausgabe"
        datei.write_text("Ran 99 tests in 1s\n\nOK\n" + text, encoding="utf-8")
        self.assertEqual(prueflauf.unittest_befund(datei), {"tests": 9, "fehlschlaege": 1, "fehler": 2, "uebersprungen": 3, "namen": []})
        self.assertEqual(prueflauf.unittest_summe(ps.gemeinsame_summe([(3, "OK"), (4, "OK")], False, 1.0)), "")

    def test_ohne_summe_eines_prozesses_nie_gruen_und_keine_teilsumme(self):
        text = "Ran 5 tests in 1s\n\nOK\n" + ps.gemeinsame_summe([(5, "OK"), None], True, 1.0)
        self.assertNotEqual(prueflauf.unittest_summe(text), "")
        datei = self.home / "s.ausgabe"
        datei.write_text(text, encoding="utf-8")
        self.assertEqual(prueflauf.unittest_befund(datei), {})

    def test_fehler_vor_rot_vor_gruen(self):
        self.assertEqual(ps.zusammenfuehren([("gruen", ""), ("gruen", "")]), ("gruen", ""))
        self.assertEqual(ps.zusammenfuehren([("gruen", ""), ("rot", "exit 1")]), ("rot", "exit 1"))
        self.assertEqual(ps.zusammenfuehren([("rot", "exit 1"), ("fehler", "zeitlimit"), ("gruen", "")]), ("fehler", "zeitlimit"))
        self.assertEqual(ps.zusammenfuehren([])[0], "fehler")

    def test_prozesse_laufen_gleichzeitig_mit_eigenem_platz(self):
        """Jeder Prozess wartet an der Schranke auf den anderen: Nacheinander käme keiner durch."""
        schranke, plaetze = threading.Barrier(2, timeout=20), []
        temp = self.home / "temp"
        temp.mkdir()

        def exportieren(ziel):
            (ziel / "tests").mkdir(parents=True)
            for name in ("test_a.py", "test_b.py"):
                (ziel / "tests" / name).write_text("", encoding="utf-8")

        def einzellauf(art, argv, baum, platz, zeitlimit, lesbar):
            schranke.wait()
            plaetze.append((platz, baum, zeitlimit))
            (platz / "tmp").mkdir()
            (platz / "tmp" / ps.JUNIT_NAME).write_text('<testsuite tests="1" />', encoding="utf-8")
            (platz.parent / f"{platz.name}.ausgabe").write_text("Ran 1 test in 0s\n\nOK\n", encoding="utf-8")
            return "gruen", "", ""

        pruefung = {"id": "p", "befehl": BEFEHL, "zeitlimit_s": 60, "prozesse": 4}
        ergebnis, grund, ausgabe = ps.laufen(pruefung, None, "python3", temp, (), exportieren, einzellauf, lambda datei, _: datei.read_text(), 10 ** 7)
        self.assertEqual((ergebnis, grund), ("gruen", ""))
        self.assertIn("Ran 2 tests in", ausgabe)
        self.assertEqual(len({p for p, _, _ in plaetze}), 2)
        self.assertEqual({b for _, b, _ in plaetze}, {p / "baum" for p, _, _ in plaetze})
        self.assertEqual({z for _, _, z in plaetze}, {60})
        self.assertEqual(len(list(temp.glob("lauf-*.ausgabe"))), 1, "commit_pruefen liest den Befund nur bei genau einer Datei")


class BF444Faelle:
    """S-1042 (F-268, AS-569): die zwei S-849-Tests (BF-444), einmal in echter Sandbox (GleichWieSeriell, über _Sandbox/_laufen, ohne Attrappe), einmal
    mit Attrappe (BF444OhneSandbox). Setup und Modell kommen von der Klasse, die sie erbt."""
    def test_s849_bf444_serieller_vollauf_mit_einer_testdatei_schreibt_echte_junit(self):
        """BF-444: Eine Suite mit einer einzigen Testdatei (wie org-modell) und ein Lauf mit einem Prozess liefern je Test einen echten testcase."""
        import xml.etree.ElementTree as ET
        repo = self.produkt({"tests/test_probe.py": quelltext("Probe", 3, "    def test_rot(self):\n        self.fail('absichtlich')\n")})
        commit = self.git(repo, "rev-parse", "HEAD")
        m = json.loads(kern.modell_pfad().read_text(encoding="utf-8"))
        for pruefung in ("seriell", "parallel"):
            with self.subTest(pruefung=pruefung):
                lauf = prueflauf.commit_pruefen(pruefung, tp.PRODUKT, commit, m, junit=True)
                self.assertEqual(lauf["ergebnis"], "rot", lauf["ausgabe"])
                self.assertTrue(lauf.get("junit"), "echte JUnit statt Ersatzdatei")
                wurzel = ET.fromstring(lauf["junit"])
                namen = sorted(f.get("name") for f in wurzel.findall("testcase"))
                self.assertEqual(namen, ["test_0", "test_1", "test_2", "test_rot"])
                self.assertEqual(wurzel.get("failures"), "1")
                self.assertEqual((lauf["befund"]["tests"], lauf["befund"]["fehlschlaege"]), (4, 1))

    def test_s849_bf444_auswahl_laeuft_weiter_ohne_junit_der_suite(self):
        repo = self.produkt({"tests/test_probe.py": quelltext("Probe", 1)})
        commit = self.git(repo, "rev-parse", "HEAD")
        m = json.loads(kern.modell_pfad().read_text(encoding="utf-8"))
        lauf = prueflauf.commit_pruefen("seriell", tp.PRODUKT, commit, m, junit=True, auswahl=["tests/test_probe.py"])
        self.assertNotIn("junit", lauf)


@tp.mit_sandbox
class GleichWieSeriell(BF444Faelle, tp.PrueflaufTest):
    def setUp(self):
        super().setUp()
        self.modell_mit({"id": "seriell", "art": "test", "befehl": BEFEHL, "zeitlimit_s": 120},
                        {"id": "parallel", "art": "test", "befehl": BEFEHL, "zeitlimit_s": 120, "prozesse": 3})

    def beide(self, dateien):
        repo = self.produkt(dateien)
        commit = self.git(repo, "rev-parse", "HEAD")
        m = json.loads(kern.modell_pfad().read_text(encoding="utf-8"))
        return [prueflauf.commit_pruefen(p, tp.PRODUKT, commit, m) for p in ("seriell", "parallel")]

    def test_gleiche_testzahl_und_gleiche_namen(self):
        seriell, parallel = self.beide(GRUEN)
        self.assertEqual((seriell["ergebnis"], parallel["ergebnis"]), ("gruen", "gruen"), parallel["ausgabe"])
        self.assertEqual(seriell["befund"]["tests"], 7)
        self.assertEqual(parallel["befund"], seriell["befund"])
        self.assertEqual(lief(parallel["ausgabe"]), lief(seriell["ausgabe"]))
        self.assertEqual(len(lief(parallel["ausgabe"])), 7)
        self.assertIn("von 3:", parallel["ausgabe"])
        self.assertNotIn("== Prozess", seriell["ausgabe"])
        self.assertNotIn(str(self.home), parallel["ausgabe"])
        self.assertEqual(sorted(ps._zeiten_lesen(ps.zeiten_pfad("parallel"))), ["test_b.py", "test_c.py", "test_d.py", "test_probe.py"])
        self.assertFalse(ps.zeiten_pfad("seriell").exists())

    def test_ein_roter_test_in_einem_prozess_macht_das_ergebnis_rot(self):
        """T-101."""
        seriell, parallel = self.beide({**GRUEN, "tests/test_d.py": ROT})
        self.assertEqual((seriell["ergebnis"], parallel["ergebnis"]), ("rot", "rot"), parallel["ausgabe"])
        self.assertEqual(parallel["befund"], seriell["befund"])
        self.assertEqual((parallel["befund"]["tests"], parallel["befund"]["fehlschlaege"]), (8, 1))
        self.assertEqual(len(parallel["befund"]["namen"]), 1)
        self.assertIn("absichtlich", parallel["ausgabe"], "Das gekürzte Ende zeigt den roten Prozess")

    def test_prozess_ohne_summe_ist_nie_gruen(self):
        _, parallel = self.beide({**GRUEN, "tests/test_d.py": "import os\nos._exit(0)\n"})
        self.assertEqual((parallel["ergebnis"], parallel["grund"]), ("rot", "tests_ohne_summe"), parallel["ausgabe"])
        self.assertEqual(parallel["befund"], {})

    def test_uebersprungen_zaehlt_wie_seriell(self):
        seriell, parallel = self.beide({**GRUEN, "tests/test_d.py": UEBERSPRUNGEN})
        self.assertEqual((parallel["ergebnis"], parallel["grund"]), (seriell["ergebnis"], seriell["grund"]), parallel["ausgabe"])
        self.assertEqual(parallel["grund"], "tests_uebersprungen")
        self.assertEqual(parallel["befund"], seriell["befund"])

    def test_importfehler_zaehlt_wie_seriell(self):
        seriell, parallel = self.beide({**GRUEN, "tests/test_d.py": "import gibt_es_nicht\n"})
        self.assertEqual((seriell["ergebnis"], parallel["ergebnis"]), ("rot", "rot"), parallel["ausgabe"])
        self.assertEqual({k: parallel["befund"][k] for k in ("tests", "fehler")}, {k: seriell["befund"][k] for k in ("tests", "fehler")})

    def test_dateien_im_unterordner_laufen_seriell_und_vollstaendig(self):
        seriell, parallel = self.beide({**GRUEN, "tests/unter/__init__.py": "", "tests/unter/test_e.py": quelltext("E", 2)})
        self.assertEqual(parallel["ergebnis"], "gruen", parallel["ausgabe"])
        self.assertEqual((parallel["befund"]["tests"], seriell["befund"]["tests"]), (9, 9))
        self.assertNotIn("== Prozess", parallel["ausgabe"])


class BF444OhneSandbox(BF444Faelle, tp.PrueflaufTest):
    """F-256: BF-444 prueft Laeufer und JUnit, nicht die Huelle. Ohne echte Sandbox (Attrappe fuer _Sandbox, _laufen als direkter Prozess wie
    U14cGleichWieSeriell.lauf), damit die Tests auch im Mess-Container laufen statt uebersprungen zu werden. Produktion unveraendert."""
    def setUp(self):
        super().setUp()
        self.modell_mit({"id": "seriell", "art": "test", "befehl": BEFEHL, "zeitlimit_s": 120},
                        {"id": "parallel", "art": "test", "befehl": BEFEHL, "zeitlimit_s": 120, "prozesse": 3})

    @staticmethod
    def direkt(art, argv, baum, platz, zeitlimit, lesbar=()):
        heim, tmp = platz / "home", platz / "tmp"
        heim.mkdir()
        tmp.mkdir()
        umgebung = {"PATH": prueflauf.PFAD, "HOME": str(heim), "TMPDIR": str(tmp), "LANG": "C.UTF-8", "PYTHONDONTWRITEBYTECODE": "1", "PYTHONUNBUFFERED": "1"}
        datei = platz.parent / f"{platz.name}.ausgabe"
        with open(datei, "wb") as aus:
            code = subprocess.run(argv, cwd=baum, env=umgebung, stdout=aus, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, timeout=zeitlimit).returncode
        text = datei.read_text(encoding="utf-8", errors="replace")
        return ("gruen", "", text) if code == 0 else ("rot", f"exit {code}", text)

    def run(self, result=None):
        sb = mock.Mock(art=None, return_value=True, schritt="")
        with mock.patch.object(prueflauf, "_Sandbox", lambda temp: sb), mock.patch.object(prueflauf, "_laufen", self.direkt):
            return super().run(result)


# --- U14c: Pflicht-Suiten parallel ----------------------------------------------------------------------------------------------------------------
REPO = Path(hilfe.PLATTFORMEN_ORDNER).parent
VOLL_BEFEHL = ["python3", "-m", "unittest", "discover", "-s", "plattformen/linux_voll", "-t", "plattformen/linux_voll", "-p", "linux_voll_lauf.py"]
# Läuft einen Befehl `[programm, "-c", code, …]` der Plattform mit sys.platform = linux (der Sammler des Vollaufs ist sonst rot), ohne Sandbox.
ALS_LINUX = "import sys\nsys.platform = 'linux'\ncode = sys.argv[1]\ndel sys.argv[1]\nexec(compile(code, '<lauf>', 'exec'), {'__name__': '__main__'})\n"
SERIELL = ("import unittest\nunittest.main(module=None, argv=['python3 -m unittest', 'discover', '-s', 'plattformen/linux_voll', '-t', "
           "'plattformen/linux_voll', '-p', 'linux_voll_lauf.py'])\n")


def kopf(ausgabe, art):
    return sorted({z.strip() for z in ausgabe.splitlines() if z.startswith(f"{art}: ")})


# U14c (k3): was die Erkennung (`parallel_suite.konflikte`) in den Testdateien der Pflicht-Suiten ohne eigene Kennzeichnung findet, je Datei mit Grund.
ERKANNT_IM_REPO = {}


class U14cProzesszahl(unittest.TestCase):
    """U14c k1, k7: Festwert vor Standard; Standard nur für die Pflicht-Suiten (org-*) unter linux und wsl, os.cpu_count gedeckelt auf prozesse_max und das
    Kern-Budget (Kerne minus 2 ohne kern_budget); sonst seriell."""

    DISCOVER = {"id": "org-p", "art": "test", "befehl": [*BEFEHL, "-t", "tests"], "zeitlimit_s": 60}
    MODELL = {"platforms": {"prozesse_max": 32}}

    def test_u14c_standard_kerne_bis_prozesse_max(self):
        # Kerne, Soll: Kern-Budget (Kerne minus 2 wie kernbudget.standard), ab 8 nochmals minus 2 (S-1323), höchstens prozesse_max.
        for art in ("linux", "wsl"):
            for kerne, soll in ((24, 20), (36, 32), (64, 32), (10, 6), (9, 7), (3, 1), (1, 1), (True, 1), (0, 1)):
                with self.subTest(art=art, kerne=kerne):
                    self.assertEqual(ps.prozesse(self.DISCOVER, self.MODELL, art, kerne), soll)
        with mock.patch.object(ps.os, "cpu_count", return_value=None):
            self.assertEqual(ps.prozesse(self.DISCOVER, self.MODELL, "linux"), 1, "os.cpu_count unbekannt: seriell")
        with mock.patch.object(ps.os, "cpu_count", return_value=24), mock.patch.object(kern, "betriebsart", return_value="linux"):
            self.assertEqual(ps.prozesse(self.DISCOVER, self.MODELL), 20, "os.cpu_count und kern.betriebsart, wenn nichts übergeben ist")
            self.assertEqual(ps.prozesse(self.DISCOVER, {"platforms": {"prozesse_max": 8}}), 8)

    def test_u14c_festwert_bleibt(self):
        """Antwort des Architekten 11.12., 4: Ein Festwert gilt auf jedem System, auch über und unter den Kernen. U17o: Das echte Modell trägt für
        org-plattform und org-plattform-2 keinen mehr (Gruender 14.12.); wie org-linux-voll gilt dort der Standard."""
        for art in ("linux", "wsl", "macos"):
            for kerne in (2, 24, 64):
                with self.subTest(art=art, kerne=kerne):
                    self.assertEqual(ps.prozesse({**self.DISCOVER, "prozesse": 4}, self.MODELL, art, kerne), 4)
        echt = {p["id"]: p for p in __import__("modell_abschnitte").laden(REPO / "model")["pruefungen"]}
        for kennung in ("org-plattform", "org-plattform-2", "org-linux-voll"):
            self.assertNotIn("prozesse", echt[kennung], f"{kennung} ohne Festwert: der Standard gilt")

    def test_u14c_sonst_seriell(self):
        """Negativ: macos, unbekannte Betriebsart, ohne oder mit ungültigem prozesse_max, kein discover: 1 (seriell, fail-closed)."""
        self.assertEqual(ps.prozesse(self.DISCOVER, self.MODELL, "macos", 24), 1, "auf dem Mac bleiben die heutigen Werte")
        with mock.patch.object(kern, "betriebsart", side_effect=kern.Verweigert("betriebsart_unbekannt", plattform="x")):
            self.assertEqual(ps.prozesse(self.DISCOVER, self.MODELL, kerne=24), 1)
        for modell in ({}, {"platforms": {}}, *({"platforms": {"prozesse_max": w}} for w in (0, 33, True, "8", 2.5, None))):
            with self.subTest(modell=modell):
                self.assertEqual(ps.prozesse(self.DISCOVER, modell, "linux", 24), 1)
        for anders in ({"befehl": ["python3", "-m", "pytest", "tests"]}, {"art": "linter"}, {"befehl": [*BEFEHL, "-t", "anders"]}):
            with self.subTest(anders=anders):
                self.assertEqual(ps.prozesse({**self.DISCOVER, **anders}, self.MODELL, "linux", 24), 1)

    def test_u14c_pflicht_suiten_je_betriebsart(self):
        """k1, k2: die echten Pflicht-Suiten (vor_zustimmung, Mac-Rest, Linux-Vollauf) aus dem Modell. Unter linux und wsl mit 24 Kernen bekommen alle die
        Kerne im Kern-Budget minus 2 (24 Kerne: 20, S-1323), seit U17o auch org-plattform und org-plattform-2 (vorher Festwert 4); mit 64 Kernen gedeckelt auf prozesse_max.
        Unter macos ohne Festwert seriell. Eine Prüfung, die sich nicht verteilen lässt (pytest), bleibt überall seriell."""
        platforms = __import__("modell_abschnitte").laden(REPO / "model")
        m = {"platforms": platforms}
        echt = {p["id"]: p for p in platforms["pruefungen"]}
        org = next(z for z in platforms["produkt_pruefungen"] if z["produkt"] == "organisation")
        suiten = [*org["vor_zustimmung"], "org-mac-rest", "org-linux-voll"]
        self.assertEqual(suiten, ["org-modell", "org-plattform", "org-plattform-2", "org-bootstrap", "org-mac-rest", "org-linux-voll"])
        for art in ("linux", "wsl"):
            for kerne, standard in ((24, 20), (64, 32)):
                with self.subTest(art=art, kerne=kerne):
                    self.assertEqual({s: ps.prozesse(echt[s], m, art, kerne) for s in suiten}, {s: standard for s in suiten})
                    self.assertEqual(ps.prozesse(echt["org-plattform-pytest"], m, art, kerne), 1)
        self.assertEqual({s: ps.prozesse(echt[s], m, "macos", 24) for s in suiten}, {s: 1 for s in suiten})

    def test_u14c_standard_nur_fuer_pflicht_suiten(self):
        """Nachbesserung 11.12. (Befund medium): Ohne Festwert bekommt nur eine Pflicht-Suite (Kennung org-*) den Standard. Die Kriteriumsprüfung `unittest`
        des Modells und jede andere Prüfung `unittest discover` bleiben unter linux und wsl seriell wie vor U14c."""
        platforms = __import__("modell_abschnitte").laden(REPO / "model")
        m = {"platforms": platforms}
        echt = {p["id"]: p for p in platforms["pruefungen"]}
        self.assertEqual(ps.discover_teile(echt["unittest"]["befehl"]), ("tests", "test*.py"), "verteilbar, also nur die Kennung entscheidet")
        for art in ("linux", "wsl"):
            with self.subTest(art=art):
                self.assertEqual(ps.prozesse(echt["unittest"], m, art, 24), 1)
                for kennung in ("p", "produkt-tests", "orgx", "ORG-p", "x-org-p", None, 5):
                    self.assertEqual(ps.prozesse({**self.DISCOVER, "id": kennung}, self.MODELL, art, 24), 1, kennung)
                self.assertEqual(ps.prozesse({**self.DISCOVER, "id": "org-linux"}, self.MODELL, art, 24), 20)
                self.assertEqual(ps.prozesse({**self.DISCOVER, "id": "p", "prozesse": 3}, self.MODELL, art, 24), 3, "ein Festwert gilt bei jeder Kennung")
        self.assertEqual(ps.STANDARD_PRAEFIX, "org-")

    def test_u14c_standard_im_kern_budget(self):
        """Nachbesserung 11.12. (Befund low): Ein Standardlauf belegt nie mehr Plätze als das Kern-Budget (`kern_budget`, sonst Kerne minus 2 wie
        `kernbudget.standard`); er wartet also nicht, bis die Maschine leer ist, und nimmt nicht die zwei frei gehaltenen Kerne."""
        import kernbudget
        for kerne in (2, 8, 24):
            with self.subTest(kerne=kerne), mock.patch.object(kernbudget.os, "cpu_count", return_value=kerne):
                self.assertEqual(ps.kern_budget(self.MODELL, kerne), kernbudget.budget(self.MODELL))
                self.assertLessEqual(ps.prozesse(self.DISCOVER, self.MODELL, "linux", kerne), kernbudget.budget(self.MODELL))
        for budget, soll in ((28, 24), (10, 8), (8, 6), (7, 7), (64, 24), (1, 1)):  # S-1323: ab 8 minus 2, höchstens die Kerne
            with self.subTest(budget=budget):
                modell = {"platforms": {"prozesse_max": 32, "kern_budget": budget}}
                self.assertEqual(ps.prozesse(self.DISCOVER, modell, "linux", 24), soll)
        for ungueltig in (0, True, "8", None):
            with self.subTest(ungueltig=ungueltig):
                self.assertEqual(ps.kern_budget({"platforms": {"kern_budget": ungueltig}}, 24), 22)

    def test_u14c_obergrenze_32_gleich_im_linter(self):
        self.assertEqual(ps.PROZESSE_MAX, 32)
        self.assertTrue(ps.konfiguration_gueltig({**self.DISCOVER, "prozesse": 32}))
        self.assertFalse(ps.konfiguration_gueltig({**self.DISCOVER, "prozesse": 33}))
        self.assertEqual(ps.prozesse_max({"platforms": {"prozesse_max": 32}}), 32)
        self.assertEqual(__import__("modell_abschnitte").laden(REPO / "model")["prozesse_max"], 32)
        baum = __import__("ast").parse((REPO / "operator" / "uebergabe" / "linter" / "lint_model.py").read_text(encoding="utf-8"))
        werte = [k.value.value for k in baum.body if isinstance(k, __import__("ast").Assign) and [getattr(t, "id", "") for t in k.targets] == ["PROZESSE_MAX"]]
        self.assertEqual(werte, [ps.PROZESSE_MAX], "LR22 und parallel_suite haben dieselbe Obergrenze")

    def test_u14c_einzeln_nutzt_die_prozesszahl(self):
        """k1, k7: `prueflauf._einzeln` verteilt mit der Zahl aus `prozesse`, hält genau so viele Kerne im Budget und gibt sie an `laufen` weiter."""
        gesehen = {}

        @contextlib.contextmanager
        def belegen(zahl, m=None):
            gesehen["budget"] = zahl
            yield 0.0

        def laufen(eintrag, *rest):
            gesehen["laufen"] = rest[-1]
            return "gruen", "", "Ran 1 test in 0s\n\nOK\n"

        eintrag = {**self.DISCOVER, "id": "voll"}
        sandbox = mock.Mock(art="bwrap", return_value=True)
        kriterium = {"schluessel": "k", "version": 0, "pruefung": "voll", "pruefart": "test"}
        baum = {"produkt": "organisation", "ordner": Path("/x"), "commit": "a" * 40, "grund": ""}
        with mock.patch.object(prueflauf, "pruefungen", lambda m: {"voll": eintrag}), mock.patch.object(prueflauf, "_programm", lambda e: ("python3", ())), \
                mock.patch.object(prueflauf.kernbudget, "belegen", belegen), mock.patch.object(ps, "laufen", laufen), \
                mock.patch.object(ps, "prozesse", lambda pruefung, m: 7):
            zeile = prueflauf._einzeln(kriterium, self.MODELL, baum, sandbox, Path("/x"), {})
        self.assertEqual((zeile["ergebnis"], gesehen), ("gruen", {"budget": 7, "laufen": 7}))

    def test_u14c_rueckfall_mit_rest_der_zeit_und_einem_beginn(self):
        """Nachbesserung 11.12. (Befund medium, k7): Gibt `laufen` None zurück (Liste des Sammlers rot, ungültig oder zu kurz), läuft der serielle Rückfall im
        selben Kern-Budget, ohne zweiten Beginn und nur mit dem Rest des Zeitlimits. Ist nichts übrig, startet nichts: `fehler`/`zeitlimit`."""
        for verbraucht, soll in ((1000.0, ("gruen", 2600.0)), (3600.0, ("fehler", None)), (5000.0, ("fehler", None))):
            with self.subTest(verbraucht=verbraucht):
                uhr, budget, beginne, laeufe = [100.0], [], [], []

                @contextlib.contextmanager
                def belegen(zahl, m=None):
                    budget.append(zahl)
                    yield 0.0

                def laufen(eintrag, *rest):
                    uhr[0] += verbraucht
                    return None

                def einzellauf(art, argv, baum, platz, zeitlimit, lesbar=()):
                    laeufe.append(zeitlimit)
                    return "gruen", "", "Ran 1 test in 0s\n\nOK\n"

                eintrag = {**self.DISCOVER, "id": "org-voll", "zeitlimit_s": 3600}
                sandbox = mock.Mock(art="bwrap", return_value=True)
                kriterium = {"schluessel": "k", "version": 0, "pruefung": "org-voll", "pruefart": "test"}
                baum = {"produkt": "organisation", "ordner": Path("/x"), "commit": "a" * 40, "grund": ""}
                with mock.patch.object(prueflauf, "pruefungen", lambda m: {"org-voll": eintrag}), \
                        mock.patch.object(prueflauf, "_programm", lambda e: ("python3", ())), \
                        mock.patch.object(prueflauf.kernbudget, "belegen", belegen), mock.patch.object(ps, "laufen", laufen), \
                        mock.patch.object(ps, "prozesse", lambda pruefung, m: 7), mock.patch.object(prueflauf.time, "monotonic", lambda: uhr[0]), \
                        mock.patch.object(prueflauf, "_seriell_vorbereiten", lambda *a: (["python3"], Path("/x/lauf-1"))), \
                        mock.patch.object(prueflauf, "_laufen", einzellauf), mock.patch.object(prueflauf, "beginnt", beginne.append):
                    zeile = prueflauf._einzeln(kriterium, self.MODELL, baum, sandbox, Path("/x"), {})
                self.assertEqual((budget, beginne), ([7], [0.0]), "ein Platz im Budget für Liste und Rückfall, ein Beginn")
                if soll[1] is None:
                    self.assertEqual((zeile["ergebnis"], zeile["grund"], laeufe), ("fehler", "zeitlimit", []))
                else:
                    self.assertEqual((zeile["ergebnis"], laeufe), soll[:1] + ([soll[1]],))

    def test_u14c_rueckfall_ohne_exportzeit(self):
        """Runde 1 (low, k7): Im seriellen Rückfall zählen die Exporte (der Probe, der Vorläufe und der eigene) nicht zum Zeitlimit, wie beim seriellen Lauf;
        es zählt nur, was `laufen` sonst verbraucht hat (Liste, Erkennung)."""
        uhr, laeufe = [100.0], []

        @contextlib.contextmanager
        def belegen(zahl, m=None):
            yield 0.0

        def export(ordner, commit, ziel):
            uhr[0] += 500.0

        def laufen(eintrag, art, programm, temp, lesbar, exportieren, *rest):
            exportieren(Path("/x/teil-probe"))
            uhr[0] += 1000.0  # Liste oder Erkennung in der Sandbox
            exportieren(Path("/x/teil-erkennung"))
            return None

        def vorbereiten(pruefung, programm, baum, temp, auswahl, junit):
            export(baum["ordner"], baum["commit"], Path("/x/lauf-1/baum"))
            return ["python3"], Path("/x/lauf-1")

        def einzellauf(art, argv, baum, platz, zeitlimit, lesbar=()):
            laeufe.append(zeitlimit)
            return "gruen", "", "Ran 1 test in 0s\n\nOK\n"

        eintrag = {**self.DISCOVER, "id": "org-voll", "zeitlimit_s": 3600}
        kriterium = {"schluessel": "k", "version": 0, "pruefung": "org-voll", "pruefart": "test"}
        baum = {"produkt": "organisation", "ordner": Path("/x"), "commit": "a" * 40, "grund": ""}
        with mock.patch.object(prueflauf, "pruefungen", lambda m: {"org-voll": eintrag}), \
                mock.patch.object(prueflauf, "_programm", lambda e: ("python3", ())), \
                mock.patch.object(prueflauf.kernbudget, "belegen", belegen), mock.patch.object(ps, "laufen", laufen), \
                mock.patch.object(ps, "prozesse", lambda pruefung, m: 7), mock.patch.object(prueflauf.time, "monotonic", lambda: uhr[0]), \
                mock.patch.object(prueflauf, "_export", export), mock.patch.object(prueflauf, "_seriell_vorbereiten", vorbereiten), \
                mock.patch.object(prueflauf, "_laufen", einzellauf), mock.patch.object(prueflauf, "beginnt", lambda w: None):
            zeile = prueflauf._einzeln(kriterium, self.MODELL, baum, mock.Mock(art="bwrap", return_value=True), Path("/x"), {})
        self.assertEqual((zeile["ergebnis"], laeufe), ("gruen", [2600.0]), "3600 s minus 1000 s in der Sandbox; 1500 s Exporte zählen nicht")


def sammler_baum(ziel, module, sammler='SAMMLER = "module"  # Sammler\n', marken=None):
    """Ein kleiner Export mit einem Sammler in plattformen/linux_voll und den Testdateien `module` (leer, `marken` ergänzt Zeilen je Datei)."""
    (ziel / "plattformen" / "linux_voll").mkdir(parents=True)
    (ziel / "plattformen" / "linux_voll" / "linux_voll_lauf.py").write_text(sammler, encoding="utf-8")
    for datei in module:
        pfad = ziel / datei
        pfad.parent.mkdir(parents=True, exist_ok=True)
        pfad.write_text((marken or {}).get(datei, ""), encoding="utf-8")


def erkennung_starten(baum, platz, dateien):
    """ERKENNUNG als eigener Prozess mit dem Export als Arbeitsordner und eigenem TMPDIR, wie `_laufen` sie startet (ohne Sandbox)."""
    umgebung = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": str(platz), "TMPDIR": str(platz / "tmp"), "LANG": "C.UTF-8",
                "PYTHONDONTWRITEBYTECODE": "1"}
    return subprocess.run([sys.executable, "-c", ps.ERKENNUNG, *dateien], cwd=baum, env=umgebung, capture_output=True, text=True, timeout=120,
                          stdin=subprocess.DEVNULL)


class U14cSammlerVerteilung(hilfe.FirmaTest):
    """U14c k1, k3, k4: Mit einem Sammler kommt die Liste der Testdateien aus einem eigenen Prozess; verteilt wird je Datei, jeder Prozess hat eigenen Platz
    und Export, die serielle Restgruppe steht mit Grund in der Ausgabe. Jede Unsicherheit über die Liste heißt seriell (None). Ohne Sandbox: `einzellauf`
    ist ersetzt."""

    MODULE = ["plattformen/tests/test_a.py", "plattformen/tests/test_b.py", "bootstrap/tests/test_c.py", "operator/uebergabe/linter/test_d.py",
              "plattformen/tests/test_s.py"]
    MARKEN = {"plattformen/tests/test_s.py": 'PARALLEL = "seriell"  # gemeinsamer Port 8080\n'}

    def setUp(self):
        super().setUp()
        self.temp = self.home / "temp"
        self.temp.mkdir()
        self.aufrufe, self.exporte = [], []
        self.bei_export = None

    def laufen(self, liste=None, liste_ergebnis=("gruen", ""), module=None, sammler='SAMMLER = "module"  # Sammler\n', prozesse=3, bei_liste=None,
               bei_erkennung=None, zeitlimit=60):
        module = self.MODULE if module is None else module

        def exportieren(ziel):
            self.exporte.append(ziel)
            sammler_baum(ziel, module, sammler, self.MARKEN)
            if self.bei_export:
                self.bei_export()

        def einzellauf(art, argv, baum, platz, zeitlimit, lesbar):
            (platz / "tmp").mkdir()
            ausgabe = platz.parent / f"{platz.name}.ausgabe"
            if argv[2] == ps.LISTE:
                self.aufrufe.append(("liste", platz, argv[3:]))
                if bei_liste:
                    bei_liste(baum)
                if liste is not None:
                    (platz / "tmp" / ps.MODULE_NAME).write_text(liste if isinstance(liste, str) else json.dumps(liste), encoding="utf-8")
                ausgabe.write_text("Liste\n", encoding="utf-8")
                return (*liste_ergebnis, "")
            if argv[2] == ps.ERKENNUNG:  # U14c (Runde 1): die echte Erkennung als eigener Prozess, wie in der Sandbox mit dem Export als Arbeitsordner
                self.aufrufe.append(("erkennung", platz, argv[3:], baum, zeitlimit))
                if bei_erkennung:
                    return bei_erkennung(platz, argv[3:])
                lauf = erkennung_starten(baum, platz, argv[3:])
                ausgabe.write_text(lauf.stdout + lauf.stderr, encoding="utf-8")
                return ("gruen", "", "") if lauf.returncode == 0 else ("rot", f"exit {lauf.returncode}", "")
            self.assertEqual((argv[2], argv[3], argv[5]), (ps.LAEUFER_SAMMLER, "plattformen/linux_voll", "linux_voll_lauf"))
            gruppe = argv[6:]
            self.aufrufe.append(("teil", platz, gruppe, baum, zeitlimit))
            (platz / "tmp" / ps.JUNIT_NAME).write_text(f'<testsuite tests="{len(gruppe)}" />', encoding="utf-8")
            (platz / "tmp" / ps.ZEITEN_NAME).write_text(json.dumps({d: 1.0 for d in gruppe}), encoding="utf-8")
            ausgabe.write_text(f"Ran {len(gruppe)} tests in 0s\n\nOK\n", encoding="utf-8")
            return "gruen", "", ""

        pruefung = {"id": "voll", "befehl": VOLL_BEFEHL, "zeitlimit_s": zeitlimit}
        return ps.laufen(pruefung, None, "python3", self.temp, (), exportieren, einzellauf, lambda datei, _: datei.read_text(), 10 ** 7, prozesse)

    def test_u14c_je_modul_verteilt_und_zusammengefuehrt(self):
        ergebnis, grund, ausgabe = self.laufen(self.MODULE)
        self.assertEqual((ergebnis, grund), ("gruen", ""), ausgabe)
        listen = [a for a in self.aufrufe if a[0] == "liste"]
        teile = [a for a in self.aufrufe if a[0] == "teil"]
        self.assertEqual(len(listen), 1)
        self.assertEqual(listen[0][2], ["plattformen/linux_voll", "linux_voll_lauf"])
        self.assertEqual(sorted(d for a in teile for d in a[2]), sorted(self.MODULE), "jede Datei genau einmal, nichts still weggelassen")
        self.assertEqual(len(teile), 4, "drei parallele Prozesse und die serielle Restgruppe")
        self.assertEqual(teile[-1][2], ["plattformen/tests/test_s.py"], "seriell danach, allein")
        self.assertIn("Ran 5 tests in", ausgabe)
        self.assertIn("== Sammler linux_voll_lauf: 5 Testdateien aus seiner Liste", ausgabe)
        self.assertIn("Grund: plattformen/tests/test_s.py: gemeinsamer Port 8080", ausgabe)
        self.assertEqual(len(list(self.temp.glob("lauf-*.ausgabe"))), 1)
        self.assertEqual(sorted(ps._zeiten_lesen(ps.zeiten_pfad("voll"))), sorted(self.MODULE), "die Laufzeit je Datei für die nächste Verteilung")

    def test_u14c_isolation_je_prozess(self):
        """k4: Liste und jeder Prozess haben einen eigenen Platz (HOME, TMPDIR und COASE_HOME setzt `_laufen` darunter) und einen eigenen Export."""
        self.laufen(self.MODULE)
        plaetze = [a[1] for a in self.aufrufe]
        self.assertEqual(len(set(plaetze)), len(plaetze))
        self.assertEqual({a[3] for a in self.aufrufe if a[0] == "teil"}, {a[1] / "baum" for a in self.aufrufe if a[0] == "teil"})
        self.assertEqual(len(set(self.exporte)), len(self.exporte))
        self.assertEqual(len(self.exporte), len(plaetze), "die Liste mit eigenem Export, der erste Prozess nimmt den Export der Probe")
        self.assertIn("COASE_HOME", ps.LAEUFER_SAMMLER)
        self.assertIn("COASE_HOME", ps.LISTE)

    def test_u14c_liste_fasst_den_export_der_probe_nicht_an(self):
        """Negativ: Der Prozess der Liste schreibt in seinen Export eine Kennzeichnung. Gelesen wird die Kennzeichnung aus der Probe, die kein Code berührt hat."""
        def kennzeichnen(baum):
            (baum / "plattformen" / "tests" / "test_a.py").write_text('PARALLEL = "zuletzt"  # untergeschoben\n', encoding="utf-8")
        _, _, ausgabe = self.laufen(self.MODULE, bei_liste=kennzeichnen)
        teile = [a for a in self.aufrufe if a[0] == "teil"]
        self.assertIn("plattformen/tests/test_a.py", [d for a in teile[:-1] for d in a[2]])
        self.assertNotIn("untergeschoben", ausgabe)

    def test_u14c_zweifel_an_der_liste_heisst_seriell(self):
        ordner = self.home / "fremd"
        ordner.mkdir()
        (ordner / "test_x.py").write_text("", encoding="utf-8")
        faelle = {
            "keine Datei": None, "kein JSON": "kein json", "kein Liste": {"a": 1}, "leer": [], "eine": ["plattformen/tests/test_a.py"],
            "doppelt": ["plattformen/tests/test_a.py", "plattformen/tests/test_a.py"], "kein Text": ["plattformen/tests/test_a.py", 5],
            "absolut": ["plattformen/tests/test_a.py", str(ordner / "test_x.py")], "oben": ["plattformen/tests/test_a.py", "../fremd/test_x.py"],
            "versteckt": ["plattformen/tests/test_a.py", "plattformen/.x/test_y.py"], "kein py": ["plattformen/tests/test_a.py", "plattformen/tests/test_b.txt"],
            "fehlt": ["plattformen/tests/test_a.py", "plattformen/tests/test_fehlt.py"],
        }
        for fall, liste in faelle.items():
            with self.subTest(fall):
                self.aufrufe.clear()
                self.assertIsNone(self.laufen(liste))
                self.assertEqual([a[0] for a in self.aufrufe], ["liste"], "kein Prozess mit Tests")
                self.assertEqual(list(self.temp.glob("lauf-*.ausgabe")), [], "nichts angelegt, was zählt")

    def test_u14c_link_in_der_liste_heisst_seriell(self):
        def exportieren_mit_link(baum):
            ziel = baum / "plattformen" / "tests" / "test_link.py"
            ziel.symlink_to(baum / "plattformen" / "tests" / "test_a.py")
        echt = sammler_baum

        def mit_link(ziel, module, sammler, marken):
            echt(ziel, module, sammler, marken)
            exportieren_mit_link(ziel)
        with mock.patch(f"{__name__}.sammler_baum", mit_link):
            self.assertIsNone(self.laufen(["plattformen/tests/test_a.py", "plattformen/tests/test_link.py"]))

    def test_u14c_rote_liste_heisst_seriell_fehler_endet_als_fehler(self):
        self.assertIsNone(self.laufen(self.MODULE, liste_ergebnis=("rot", "exit 1")))
        self.assertEqual(list(self.temp.glob("lauf-*.ausgabe")), [])
        self.aufrufe.clear()
        ergebnis, grund, ausgabe = self.laufen(None, liste_ergebnis=("fehler", "zeitlimit"))
        self.assertEqual((ergebnis, grund), ("fehler", "zeitlimit"))
        self.assertEqual([a[0] for a in self.aufrufe], ["liste"])
        self.assertIn("== Liste des Sammlers linux_voll_lauf: fehler zeitlimit", ausgabe)
        self.assertNotEqual(prueflauf.unittest_summe(ausgabe), "", "nie Grün")
        self.assertEqual(len(list(self.temp.glob("lauf-*.ausgabe"))), 1)

    def test_u14c_ohne_kennzeichen_kein_sammler(self):
        """Eine einzelne Datei ohne die Zeile SAMMLER bleibt seriell wie vor U14c; die Liste wird nie gefragt."""
        for zeile in ("", 'SAMMLER = "anders"\n', '# SAMMLER = "module"\n'):
            with self.subTest(zeile=zeile):
                self.aufrufe.clear()
                self.assertIsNone(self.laufen(self.MODULE, sammler=zeile))
                self.assertEqual(self.aufrufe, [])

    def test_u14c_jede_kennzeichnung_im_repo_hat_eine_begruendung(self):
        """k3: Jede Datei der Pflicht-Suiten mit `PARALLEL = "seriell"` oder `"zuletzt"` nennt ihren Grund (Liste und Begründung der Restgruppe)."""
        gefunden = {}
        for ordner in ("plattformen/tests", "bootstrap/tests", "operator/uebergabe/linter", "plattformen/linux_tests"):
            for pfad in sorted((REPO / ordner).glob("*.py")):
                marke = ps.kennzeichen(pfad)
                if marke:
                    gefunden[str(pfad.relative_to(REPO))] = (marke, ps.begruendung(pfad))
        self.assertTrue(gefunden)
        self.assertEqual([d for d, (_, grund) in gefunden.items() if not grund], [])
        ohne = self.home / "ohne.py"
        ohne.write_text('PARALLEL = "seriell"\n', encoding="utf-8")
        self.assertEqual((ps.kennzeichen(ohne), ps.begruendung(ohne)), ("seriell", ""))

    def test_u14c_erkennung_fester_port_und_pfad(self):
        """k3 (Nachbesserung 11.12., Befund medium): Ohne Kennzeichnung erkennt die Plattform am Text einen festen Port und einen festen Pfad außerhalb von
        TMPDIR und HOME; jede andere Form zählt nicht. Nichts wird ausgeführt."""
        faelle = {
            "bind": ("import socket\ns = socket.socket()\ns.bind(('127.0.0.1', 8080))\n", ["fester Port 8080 (Zeile 3)"]),
            "create_server": ("import socket\nsocket.create_server(('', 9000))\n", ["fester Port 9000 (Zeile 2)"]),
            "HTTPServer": ("from http.server import HTTPServer\ndef nie():\n    HTTPServer(('localhost', 8000), None)\n", ["fester Port 8000 (Zeile 3)"]),
            "open": ("def f():\n    open('/tmp/gemeinsam.txt', 'w')\n", ["fester Pfad /tmp/gemeinsam.txt (Zeile 2)"]),
            "Path": ("from pathlib import Path\nPath('/var/tmp/x').mkdir()\n", ["fester Pfad /var/tmp/x (Zeile 2)"]),
            "Path schreiben": ("from pathlib import Path\nPath('/tmp/gemeinsam.txt').write_text('x')\n", ["fester Pfad /tmp/gemeinsam.txt (Zeile 2)"]),
            "Path nur als Wert": ("from pathlib import Path\nimport prueflauf\nprueflauf.in_sandbox('bwrap', [], Path('/tmp/x/lauf'), [Path('/tmp/x')], [])\n",
                                  []),
            "makedirs": ("import os\nos.makedirs('/dev/shm/coase', exist_ok=True)\n", ["fester Pfad /dev/shm/coase (Zeile 2)"]),
            "sqlite": ("import sqlite3\nsqlite3.connect('/run/coase.db')\n", ["fester Pfad /run/coase.db (Zeile 2)"]),
            "Unix-Socket": ("import socket\nsocket.socket(socket.AF_UNIX).bind('/tmp/coase.sock')\n", ["fester Pfad /tmp/coase.sock (Zeile 2)"]),
            "zwei": ("import socket\nsocket.create_server(('', 1))\nopen('/tmp/a')\n", ["fester Port 1 (Zeile 2)", "fester Pfad /tmp/a (Zeile 3)"]),
            "Port 0": ("import socket\nsocket.socket().bind(('127.0.0.1', 0))\n", []),
            "Port als Variable": ("import socket\nPORT = 8080\nsocket.socket().bind(('127.0.0.1', PORT))\n", []),
            "Port als bool": ("import socket\nsocket.socket().bind(('127.0.0.1', True))\n", []),
            "tmp ohne Namen": ("from pathlib import Path\nPath('/tmp')\nopen('/tmp/')\n", []),
            "mkdtemp": ("import tempfile\ntempfile.mkdtemp(dir='/tmp')\n", []),
            "Text als Daten": ("import sicherung\nsicherung.bereinigen('/tmp/x')\nTEXT = \"s.bind(('', 8080))\"\n", []),
            "eigenes Temp": ("import os\nopen(os.path.join(os.environ['TMPDIR'], 'x'), 'w')\n", []),
        }
        for fall, (text, soll) in faelle.items():
            with self.subTest(fall):
                datei = self.home / "test_fall.py"
                datei.write_text(text, encoding="utf-8")
                self.assertEqual(ps.konflikte(datei), soll)
        for fall, text in (("Syntax", "def (:\n"), ("Nullbyte", "x = 1\0\n")):
            with self.subTest(fall):
                datei = self.home / "test_fall.py"
                datei.write_text(text, encoding="utf-8")
                self.assertEqual(ps.konflikte(datei), ["nicht analysierbar"])
        link = self.home / "test_link.py"
        link.symlink_to(datei)
        self.assertEqual(ps.konflikte(link), ["nicht analysierbar"], "kein Link")
        datei.write_text("".join(f"open('/tmp/d{i}')\n" for i in range(9)), encoding="utf-8")
        self.assertEqual(len(ps.konflikte(datei)), ps.KONFLIKTE_MAX)
        datei.write_text("raise SystemExit('ausgeführt')\nimport os\nos._exit(3)\n", encoding="utf-8")
        self.assertEqual(ps.konflikte(datei), [], "nur Text, nichts ausgeführt")

    def test_u14c_erkannte_datei_in_der_seriellen_restgruppe(self):
        """k3: Eine erkannte Datei ohne Kennzeichnung läuft allein nach den parallelen Prozessen, mit Liste und Begründung (`Grund: …: erkannt: …`); jede
        Datei genau einmal. Eine gekennzeichnete behält ihren eigenen Grund."""
        self.MARKEN = {**self.MARKEN, "plattformen/tests/test_a.py": "import socket\nsocket.create_server(('', 8080))\n",
                       "bootstrap/tests/test_c.py": "open('/tmp/gemeinsam')\n",
                       "operator/uebergabe/linter/test_d.py": 'PARALLEL = "seriell"  # eigener Grund\nopen("/tmp/x")\n'}
        ergebnis, grund, ausgabe = self.laufen(self.MODULE)
        self.assertEqual((ergebnis, grund), ("gruen", ""), ausgabe)
        teile = [a for a in self.aufrufe if a[0] == "teil"]
        self.assertEqual(sorted(d for a in teile for d in a[2]), sorted(self.MODULE), "jede Datei genau einmal, nichts still weggelassen")
        self.assertEqual(sorted(teile[-1][2]), ["bootstrap/tests/test_c.py", "operator/uebergabe/linter/test_d.py", "plattformen/tests/test_a.py",
                                                "plattformen/tests/test_s.py"], "die serielle Restgruppe, allein nach den parallelen")
        self.assertEqual([a[2] for a in teile[:-1]], [["plattformen/tests/test_b.py"]])
        self.assertIn("Grund: plattformen/tests/test_a.py: erkannt: fester Port 8080 (Zeile 2)", ausgabe)
        self.assertIn("Grund: bootstrap/tests/test_c.py: erkannt: fester Pfad /tmp/gemeinsam (Zeile 1)", ausgabe)
        self.assertIn("Grund: plattformen/tests/test_s.py: gemeinsamer Port 8080", ausgabe)
        self.assertIn("Grund: operator/uebergabe/linter/test_d.py: eigener Grund", ausgabe)
        self.assertIn("Ran 5 tests in", ausgabe)

    def test_u14c_erkennung_in_der_sandbox_nicht_im_plattformprozess(self):
        """Runde 1 (medium): Der Plattformprozess zerlegt keinen Code des Commits (kein `ast.parse`). Die Erkennung läuft als eigener Prozess (ERKENNUNG) mit
        eigenem Platz und Export und dem Zeitlimit, mit den Testdateien ohne Kennzeichnung (leere nicht); ihr Ergebnis legt die Restgruppe fest."""
        self.MARKEN = {**self.MARKEN, "plattformen/tests/test_a.py": "import socket\nsocket.create_server(('', 8080))\n",
                       "bootstrap/tests/test_c.py": "x = 1\n"}
        with mock.patch.object(ps.ast, "parse", side_effect=AssertionError("ast.parse im Plattformprozess")):
            ergebnis, grund, ausgabe = self.laufen(self.MODULE)
        self.assertEqual((ergebnis, grund), ("gruen", ""), ausgabe)
        erkennung = [a for a in self.aufrufe if a[0] == "erkennung"]
        self.assertEqual(len(erkennung), 1)
        _, platz, dateien, baum, zeitlimit = erkennung[0]
        self.assertEqual(sorted(dateien), ["bootstrap/tests/test_c.py", "plattformen/tests/test_a.py"], "nur ohne Kennzeichnung und nicht leer")
        self.assertEqual(baum, platz / "baum")
        self.assertNotIn(platz, [a[1] for a in self.aufrufe if a[0] != "erkennung"], "eigener Platz")
        self.assertEqual(len(self.exporte), len(self.aufrufe), "eigener Export, der erste Prozess nimmt den Export der Probe")
        self.assertTrue(0 < zeitlimit <= 60)
        teile = [a for a in self.aufrufe if a[0] == "teil"]
        self.assertEqual(sorted(teile[-1][2]), ["plattformen/tests/test_a.py", "plattformen/tests/test_s.py"])
        self.assertEqual(sorted(d for a in teile for d in a[2]), sorted(self.MODULE))
        self.assertIn("Grund: plattformen/tests/test_a.py: erkannt: fester Port 8080 (Zeile 2)", ausgabe)

    def test_u14c_erkennung_ohne_ergebnis_heisst_seriell_fehler_endet_als_fehler(self):
        """Runde 1 (medium), negativ: Ein fehlendes oder ungültiges Ergebnis der Erkennung und eine rote Erkennung heißen seriell (None, nichts angelegt,
        was zählt); `fehler` (etwa `zeitlimit`) ist das Ergebnis, nie Grün. Ein gültiges Ergebnis gilt, wie es steht."""
        self.MARKEN = {**self.MARKEN, "plattformen/tests/test_a.py": "x = 1\n"}
        eine = "plattformen/tests/test_a.py"

        def schreiben(inhalt, ergebnis=("gruen", "")):
            def lauf(platz, dateien):
                self.assertEqual(dateien, [eine])
                if inhalt is not None:
                    (platz / "tmp" / ps.ERKENNUNG_NAME).write_text(inhalt if isinstance(inhalt, str) else json.dumps(inhalt), encoding="utf-8")
                return (*ergebnis, "")
            return lauf

        faelle = {"keine Datei": None, "kein JSON": "kein json", "keine Zuordnung": [], "Datei fehlt": {}, "fremde Datei": {eine: [], "x.py": []},
                  "kein Text": {eine: [5]}, "keine Liste": {eine: "fester Port"}, "zu viele": {eine: ["a"] * (ps.KONFLIKTE_MAX + 1)}, "leerer Grund": {eine: [" "]}}
        for fall, inhalt in faelle.items():
            with self.subTest(fall):
                self.aufrufe.clear()
                self.assertIsNone(self.laufen(self.MODULE, bei_erkennung=schreiben(inhalt)))
                self.assertEqual([a[0] for a in self.aufrufe], ["liste", "erkennung"], "kein Prozess mit Tests")
                self.assertEqual(list(self.temp.glob("lauf-*.ausgabe")), [], "nichts angelegt, was zählt")
        self.aufrufe.clear()
        self.assertIsNone(self.laufen(self.MODULE, bei_erkennung=schreiben({eine: []}, ("rot", "exit 1"))))
        self.aufrufe.clear()
        ergebnis, grund, ausgabe = self.laufen(self.MODULE, bei_erkennung=schreiben(None, ("fehler", "zeitlimit")))
        self.assertEqual((ergebnis, grund), ("fehler", "zeitlimit"))
        self.assertEqual([a[0] for a in self.aufrufe], ["liste", "erkennung"])
        self.assertIn("== Erkennung (k3): fehler zeitlimit", ausgabe)
        self.assertNotEqual(prueflauf.unittest_summe(ausgabe), "", "nie Grün")
        self.aufrufe.clear()
        ergebnis, _, ausgabe = self.laufen(self.MODULE, bei_erkennung=schreiben({eine: ["von der   Erkennung"]}))
        self.assertEqual(ergebnis, "gruen", ausgabe)
        self.assertIn("Grund: plattformen/tests/test_a.py: erkannt: von der Erkennung", ausgabe)

    def test_u14c_liste_und_erkennung_zaehlen_zur_uhr_exporte_nicht(self):
        """Runde 1 (low, k7): Die Zeit von Liste und Erkennung in der Sandbox zählt zum Zeitlimit, die Exporte nicht. Ist nach der Liste nichts übrig, startet
        die Erkennung nicht: `fehler`/`zeitlimit`."""
        self.MARKEN = {**self.MARKEN, "plattformen/tests/test_a.py": "x = 1\n"}
        uhr = [1000.0]

        def weiter(sekunden):
            def schritt(*_):
                uhr[0] += sekunden
            return schritt

        def erkennung(platz, dateien):
            uhr[0] += 20.0
            (platz / "tmp" / ps.ERKENNUNG_NAME).write_text(json.dumps({d: [] for d in dateien}), encoding="utf-8")
            return "gruen", "", ""

        self.bei_export = weiter(5.0)
        with mock.patch.object(ps.time, "monotonic", lambda: uhr[0]):
            ergebnis, _, ausgabe = self.laufen(self.MODULE, bei_liste=weiter(10.0), bei_erkennung=erkennung)
            self.assertEqual(ergebnis, "gruen", ausgabe)
            self.assertEqual([a[4] for a in self.aufrufe if a[0] == "erkennung"], [50.0], "60 s minus 10 s Liste, ohne Exporte")
            teile = [a for a in self.aufrufe if a[0] == "teil"]
            self.assertEqual({a[4] for a in teile[:-1]}, {30.0}, "die erste Phase: 60 s minus Liste und Erkennung, ohne Exporte")
            self.aufrufe.clear()
            ergebnis, grund, ausgabe = self.laufen(self.MODULE, bei_liste=weiter(70.0), bei_erkennung=erkennung)
        self.assertEqual((ergebnis, grund), ("fehler", "zeitlimit"))
        self.assertEqual([a[0] for a in self.aufrufe], ["liste"], "die Erkennung startet ohne Rest nicht")
        self.assertIn("== Erkennung (k3): fehler zeitlimit", ausgabe)

    def test_u14c_erkennung_pfadformen_und_abstrakter_socket(self):
        """Runde 1 (low, k3): Die Erkennung sieht auch `Path("/tmp") / "x"`, `os.path.join("/tmp", …)`, f-Strings mit festem Anfang und abstrakte
        Unix-Sockets (eine Sperre für den ganzen Rechner). Der Prozess ERKENNUNG liefert dasselbe wie `konflikte`."""
        faelle = {
            "Path geteilt": ("from pathlib import Path\n(Path('/tmp') / 'gemeinsam').mkdir()\n", ["fester Pfad /tmp/gemeinsam (Zeile 2)"]),
            "Path geteilt open": ("from pathlib import Path\nopen(Path('/tmp') / 'a' / 'b')\n", ["fester Pfad /tmp/a/b (Zeile 2)"]),
            "join": ("import os\nopen(os.path.join('/var/tmp', 'x'))\n", ["fester Pfad /var/tmp/x (Zeile 2)"]),
            "join mit Variable": ("import os\nname = 'x'\nos.makedirs(os.path.join('/run', name))\n", ["fester Pfad /run/… (Zeile 3)"]),
            "f-String": ("n = 1\nopen(f'/tmp/sperre-{n}', 'w')\n", ["fester Pfad /tmp/sperre-… (Zeile 2)"]),
            "abstrakter Socket": ("import socket\nsocket.socket(socket.AF_UNIX).bind('\\0coase')\n", ["abstrakter Socket coase (Zeile 2)"]),
            "abstrakter Socket bytes": ("import socket\nsocket.socket(socket.AF_UNIX).connect(b'\\0coase')\n", ["abstrakter Socket coase (Zeile 2)"]),
            "Text-join": ("open(''.join(['/tmp/', 'x']))\n", []),
            "join eigenes Temp": ("import os\nopen(os.path.join(os.environ['TMPDIR'], 'x'))\n", []),
            "Division ohne Pfad": ("a, b = 4, 2\nopen(a / b)\n", []),
            "geteilt nur als Wert": ("from pathlib import Path\nZIEL = Path('/tmp') / 'x'\n", []),
            "nur NUL": ("import socket\nsocket.socket(socket.AF_UNIX).bind('\\0')\n", []),
        }
        baum = self.home / "export"
        (baum / "tests").mkdir(parents=True)
        namen = {}
        for i, (fall, (text, soll)) in enumerate(faelle.items()):
            with self.subTest(fall):
                datei = baum / "tests" / f"test_{i}.py"
                datei.write_text(text, encoding="utf-8")
                namen[f"tests/test_{i}.py"] = soll
                self.assertEqual(ps.konflikte(datei), soll)
        platz = self.home / "platz"
        (platz / "tmp").mkdir(parents=True)
        lauf = erkennung_starten(baum, platz, list(namen))
        self.assertEqual(lauf.returncode, 0, lauf.stderr)
        self.assertEqual(ps.erkennung_lesen(platz, list(namen)), namen)

    def test_u14c_erkennung_ohne_module_des_exports(self):
        """Runde 1 (medium), negativ: Eine committete `ast.py`, `json.py` oder `stat.py` im Export läuft nicht statt der Standardbibliothek, die Testdatei
        wird nur gelesen. Ein Link und eine fehlende Datei sind `nicht analysierbar`."""
        baum = self.home / "export"
        (baum / "tests").mkdir(parents=True)
        for name in ("ast.py", "json.py", "stat.py"):
            (baum / name).write_text("raise SystemExit(7)\n", encoding="utf-8")
        (baum / "tests" / "test_x.py").write_text("open('/tmp/gemeinsam')\nraise SystemExit(9)\n", encoding="utf-8")
        (baum / "tests" / "test_link.py").symlink_to(baum / "tests" / "test_x.py")
        platz = self.home / "platz"
        (platz / "tmp").mkdir(parents=True)
        dateien = ["tests/test_x.py", "tests/test_link.py", "tests/test_fehlt.py"]
        lauf = erkennung_starten(baum, platz, dateien)
        self.assertEqual(lauf.returncode, 0, lauf.stdout + lauf.stderr)
        self.assertEqual(ps.erkennung_lesen(platz, dateien), {"tests/test_x.py": ["fester Pfad /tmp/gemeinsam (Zeile 1)"],
                                                              "tests/test_link.py": ["nicht analysierbar"], "tests/test_fehlt.py": ["nicht analysierbar"]})

    def test_u14c_erkennung_im_repo(self):
        """k3: Die Erkennung läuft über jede Testdatei der Pflicht-Suiten ohne `nicht analysierbar`; was sie im Repo erkennt, steht hier mit Grund
        (die serielle Restgruppe neben den Dateien mit eigener Kennzeichnung)."""
        erkannt = {}
        for ordner in ("plattformen/tests", "bootstrap/tests", "operator/uebergabe/linter", "plattformen/linux_tests"):
            for pfad in sorted((REPO / ordner).glob("*.py")):
                if ps.kennzeichen(pfad) is None and (funde := ps.konflikte(pfad)):
                    erkannt[str(pfad.relative_to(REPO))] = funde
        self.assertEqual([d for d, f in erkannt.items() if "nicht analysierbar" in f], [])
        self.assertEqual(erkannt, ERKANNT_IM_REPO)


class U14cGleichWieSeriell(hilfe.FirmaTest):
    """U14c k3: An einer festen Auswahl (grün, rot, Importfehler, Mac-Einträge mit, ohne und mit `tests`) ergibt der echte Sammler des Vollaufs über
    `parallel_suite.laufen` dieselben Tests, dieselbe Zahl und dieselben FAIL und ERROR wie der serielle Lauf. Echte Prozesse ohne Sandbox, sys.platform
    im Kindprozess auf linux gesetzt (ALS_LINUX)."""

    def lauf(self, argv, baum, platz, zeitlimit):
        heim, tmp = platz / "home", platz / "tmp"
        heim.mkdir()
        tmp.mkdir()
        umgebung = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": str(heim), "TMPDIR": str(tmp), "LANG": "C.UTF-8",
                    "PYTHONDONTWRITEBYTECODE": "1", "PYTHONUNBUFFERED": "1"}
        datei = platz.parent / f"{platz.name}.ausgabe"
        with open(datei, "wb") as ausgabe:
            code = subprocess.run([sys.executable, "-c", ALS_LINUX, *argv], cwd=baum, env=umgebung, stdout=ausgabe, stderr=subprocess.STDOUT,
                                  stdin=subprocess.DEVNULL, timeout=zeitlimit).returncode
        text = datei.read_text(encoding="utf-8", errors="replace")
        return ("gruen", "", text) if code == 0 else ("rot", f"exit {code}", text)

    def test_u14c_echter_sammler_seriell_gleich_parallel(self):
        from test_mac_liste import U14C_DATEIEN, voll_baum
        vorlage = voll_baum(self, dateien=U14C_DATEIEN)
        temp = self.home / "temp"
        temp.mkdir()
        seriell = temp / "seriell"
        seriell.mkdir()
        shutil.copytree(vorlage, seriell / "baum")
        _, grund, aus_seriell = self.lauf([SERIELL], seriell / "baum", seriell, 120)
        self.assertEqual(grund, "exit 1", aus_seriell[-3000:])

        def einzellauf(art, argv, baum, platz, zeitlimit, lesbar):
            return self.lauf(argv[2:], baum, platz, zeitlimit)

        pruefung = {"id": "org-linux-voll", "befehl": VOLL_BEFEHL, "zeitlimit_s": 300}
        ergebnis, grund, ausgabe = ps.laufen(pruefung, None, sys.executable, temp, (), lambda ziel: shutil.copytree(vorlage, ziel), einzellauf,
                                             lambda datei, _: datei.read_text(encoding="utf-8"), 10 ** 7, 3)
        self.assertEqual(ergebnis, "rot", ausgabe[-3000:])
        self.assertIn("== Sammler linux_voll_lauf: 6 Testdateien", ausgabe)
        self.assertEqual(lief(ausgabe), lief(aus_seriell))
        self.assertEqual(len(lief(aus_seriell)), 4)
        self.assertEqual(re.findall(r"Ran (\d+) tests? in", ausgabe)[-1], re.findall(r"Ran (\d+) tests? in", aus_seriell)[-1])
        self.assertEqual(re.findall(r"Ran (\d+) tests? in", aus_seriell)[-1], "7")
        for art in ("FAIL", "ERROR"):
            with self.subTest(art=art):
                self.assertEqual(kopf(ausgabe, art), kopf(aus_seriell, art))
                self.assertTrue(kopf(aus_seriell, art))
        self.assertIn("von 3:", ausgabe)

    def test_u14c_erkannte_datei_seriell_gleich_parallel(self):
        """k3: Mit einer erkannten Datei (fester Port, nie geöffnet) ergeben seriell und parallel dieselben Tests, dieselbe Zahl und dieselben FAIL und ERROR;
        die erkannte Datei läuft in der seriellen Restgruppe, mit Grund in der Ausgabe."""
        from test_mac_liste import U14C_DATEIEN, voll_baum
        port = ("import socket\nimport unittest\n\n\nclass Port(unittest.TestCase):\n    def test_port(self):\n        print('LIEF port')\n\n"
                "    def nie(self):\n        socket.create_server(('127.0.0.1', 8080))\n")
        vorlage = voll_baum(self, dateien={**U14C_DATEIEN, "plattformen/tests/test_port.py": port})
        temp = self.home / "temp"
        temp.mkdir()
        seriell = temp / "seriell"
        seriell.mkdir()
        shutil.copytree(vorlage, seriell / "baum")
        _, grund, aus_seriell = self.lauf([SERIELL], seriell / "baum", seriell, 120)
        self.assertEqual(grund, "exit 1", aus_seriell[-3000:])

        def einzellauf(art, argv, baum, platz, zeitlimit, lesbar):
            return self.lauf(argv[2:], baum, platz, zeitlimit)

        pruefung = {"id": "org-linux-voll", "befehl": VOLL_BEFEHL, "zeitlimit_s": 300}
        ergebnis, grund, ausgabe = ps.laufen(pruefung, None, sys.executable, temp, (), lambda ziel: shutil.copytree(vorlage, ziel), einzellauf,
                                             lambda datei, _: datei.read_text(encoding="utf-8"), 10 ** 7, 3)
        self.assertEqual(ergebnis, "rot", ausgabe[-3000:])
        self.assertIn("== Sammler linux_voll_lauf: 7 Testdateien", ausgabe)
        self.assertIn("Grund: plattformen/tests/test_port.py: erkannt: fester Port 8080 (Zeile 10)", ausgabe)
        self.assertRegex(ausgabe, r"== Prozess \d von 4 \(seriell\): 1 Dateien")
        self.assertEqual(lief(ausgabe), lief(aus_seriell))
        self.assertIn("port", lief(aus_seriell))
        self.assertEqual(re.findall(r"Ran (\d+) tests? in", ausgabe)[-1], re.findall(r"Ran (\d+) tests? in", aus_seriell)[-1])
        self.assertEqual(re.findall(r"Ran (\d+) tests? in", aus_seriell)[-1], "8")
        for art in ("FAIL", "ERROR"):
            with self.subTest(art=art):
                self.assertEqual(kopf(ausgabe, art), kopf(aus_seriell, art))
                self.assertTrue(kopf(aus_seriell, art))


class U14cTempImRam(hilfe.FirmaTest):
    """U14c (Nachtrag Messbefund Main 11.12.): Unter linux und wsl liegt das Temp eines Laufs, darunter Export, HOME, TMPDIR und COASE_HOME jedes Prozesses,
    im RAM: zuerst $XDG_RUNTIME_DIR, dann /dev/shm, je mit Größenprüfung; sonst die Platte wie bisher. Die Orte sind hier eigene Ordner.
    U14ba: Ausgeliefert ist nur noch $XDG_RUNTIME_DIR ein Ort (/dev/shm gestrichen); die Reihenfolge mehrerer Orte prüfen die Fälle mit eigenen Ordnern."""

    def ort(self, name, modus=0o700):
        pfad = self.home / name
        pfad.mkdir()
        pfad.chmod(modus)
        self.addCleanup(pfad.chmod, 0o700)
        return str(pfad)

    def test_u14c_temp_im_ram_nur_unter_linux_und_wsl(self):
        xdg, shm = self.ort("xdg"), self.ort("shm", 0o1777)
        with mock.patch.object(prueflauf, "TEMP_RAM_ORTE", ("$XDG_RUNTIME_DIR", shm)), mock.patch.object(prueflauf, "TEMP_RAM_FREI_MIN", 0):
            for art in ("linux", "wsl"):
                with self.subTest(art=art):
                    self.assertEqual(prueflauf.temp_wurzel(art, {"XDG_RUNTIME_DIR": xdg}), xdg, "XDG_RUNTIME_DIR zuerst")
                    self.assertEqual(prueflauf.temp_wurzel(art, {}), shm, "dann /dev/shm")
            self.assertIsNone(prueflauf.temp_wurzel("macos", {"XDG_RUNTIME_DIR": xdg}), "auf dem Mac die Platte wie bisher")
            with mock.patch.object(kern, "betriebsart", side_effect=kern.Verweigert("betriebsart_unbekannt", plattform="x")):
                self.assertIsNone(prueflauf.temp_wurzel(umgebung={"XDG_RUNTIME_DIR": xdg}))
            with mock.patch.object(kern, "betriebsart", return_value="wsl"):
                self.assertEqual(prueflauf.temp_wurzel(umgebung={"XDG_RUNTIME_DIR": xdg}), xdg, "kern.betriebsart, wenn nichts übergeben ist")
        # U14ba (Architekt 11.12. abends): /dev/shm ist kein Ort mehr (bwrap baut /dev neu, `_temp_ziel` ließ /dev nie zu); nur $XDG_RUNTIME_DIR.
        self.assertEqual(prueflauf.TEMP_RAM_ORTE, ("$XDG_RUNTIME_DIR",))
        self.assertFalse([o for o in prueflauf.TEMP_RAM_ORTE if not o.startswith("$") and prueflauf._unter_geraeten(o)], "kein fester Ort unter /dev")
        with mock.patch.object(prueflauf, "TEMP_RAM_FREI_MIN", 0):
            for art in ("linux", "wsl"):
                with self.subTest(art=art, ohne="XDG_RUNTIME_DIR"):
                    self.assertIsNone(prueflauf.temp_wurzel(art, {}), "ohne $XDG_RUNTIME_DIR die Platte, nie /dev/shm")

    def test_u14c_temp_im_ram_negativ_heisst_platte(self):
        """Jeder Zweifel heißt Platte: zu wenig Platz, fremder Besitzer, Rechte für andere, Link, relativer Pfad, nicht beschreibbar, /dev/shm ohne Sticky."""
        xdg, shm = self.ort("xdg"), self.ort("shm", 0o1777)
        link = self.home / "link"
        link.symlink_to(xdg)
        offen, ohne_sticky = self.ort("offen", 0o755), self.ort("ohne_sticky", 0o777)
        with mock.patch.object(prueflauf, "TEMP_RAM_FREI_MIN", 0):
            with mock.patch.object(prueflauf, "TEMP_RAM_ORTE", ("$XDG_RUNTIME_DIR",)):
                for fall, wert in (("Rechte für andere", offen), ("Link", str(link)), ("relativ", "xdg"), ("leer", ""), ("fehlt", str(self.home / "x"))):
                    with self.subTest(fall):
                        self.assertIsNone(prueflauf.temp_wurzel("linux", {"XDG_RUNTIME_DIR": wert}))
                with mock.patch.object(prueflauf.os, "getuid", return_value=os.getuid() + 1):
                    self.assertIsNone(prueflauf.temp_wurzel("linux", {"XDG_RUNTIME_DIR": xdg}), "fremder Besitzer")
                if os.getuid() != 0:
                    nur_lesen = self.ort("nur_lesen", 0o500)
                    self.assertIsNone(prueflauf.temp_wurzel("linux", {"XDG_RUNTIME_DIR": nur_lesen}), "nicht beschreibbar")
            with mock.patch.object(prueflauf, "TEMP_RAM_ORTE", ("$XDG_RUNTIME_DIR", ohne_sticky)):
                self.assertIsNone(prueflauf.temp_wurzel("linux", {}), "für alle beschreibbar ohne Sticky-Bit")
        with mock.patch.object(prueflauf, "TEMP_RAM_ORTE", ("$XDG_RUNTIME_DIR", shm)), mock.patch.object(prueflauf, "TEMP_RAM_FREI_MIN", 2 ** 62):
            self.assertIsNone(prueflauf.temp_wurzel("linux", {"XDG_RUNTIME_DIR": xdg}), "zu wenig Platz")

    def test_u14c_commit_pruefen_legt_das_temp_dort_an(self):
        """k4: `commit_pruefen` (Zustimmungs- und Messlauf der Pflicht-Suiten) legt sein Temp unter `temp_wurzel()` an und räumt es danach weg."""
        ram = Path(self.ort("ram")).resolve()
        gesehen = []

        def einzeln(kriterium, m, baum, sandbox, temp, schon, *rest, **kw):
            gesehen.append(temp)
            self.assertTrue(temp.is_dir())
            return {"ergebnis": "gruen", "grund": "", "ausgabe": "", "dauer_ms": 0}

        with mock.patch.object(prueflauf, "temp_wurzel", lambda: str(ram)), mock.patch.object(prueflauf, "_einzeln", einzeln):
            ergebnis = prueflauf.commit_pruefen("org-x", "organisation", "a" * 40, {})
        self.assertEqual(ergebnis["ergebnis"], "gruen")
        self.assertEqual([t.parent for t in gesehen], [ram])
        self.assertTrue(gesehen[0].name.startswith("coase-zustimmung-"))
        self.assertFalse(gesehen[0].exists(), "aufgeräumt")


class U17oKerne(unittest.TestCase):
    """U17o (Gruender 14.12.: „bitte mehr als nur 4 Kerne? Warum nur vier Kerne? wir haben deutlich mehr...“): org-plattform und org-plattform-2 tragen im echten
    Modell keinen Festwert mehr. k1: Unter linux und wsl gilt der Standard aus U14c, auf Main (24 Kerne, kein kern_budget) seit S-1323 20 Prozesse, und
    `prueflauf._einzeln` hält genau so viele Plätze im Kern-Budget. k4: Unter macos ändert sich der Code nicht; ohne Festwert laufen beide dort seriell."""

    SUITEN = ("org-plattform", "org-plattform-2")

    def echt(self):
        platforms = __import__("modell_abschnitte").laden(REPO / "model")
        return {"platforms": platforms}, {p["id"]: p for p in platforms["pruefungen"]}

    def test_u17o_k1_main_bekommt_20_prozesse_ohne_festwert(self):
        import kernbudget
        m, echt = self.echt()
        self.assertNotIn("kern_budget", m["platforms"], "auf Main gilt das Kern-Budget Kerne minus 2")
        with mock.patch.object(ps.os, "cpu_count", return_value=24):
            for art in ("linux", "wsl"):
                with mock.patch.object(kern, "betriebsart", return_value=art):
                    for kennung in self.SUITEN:
                        with self.subTest(art=art, suite=kennung):
                            self.assertNotIn("prozesse", echt[kennung])
                            self.assertEqual(ps.prozesse(echt[kennung], m), 20, "os.cpu_count und kern.betriebsart, wie im Betrieb")
                            self.assertEqual(ps.prozesse(echt[kennung], m), kernbudget.budget(m) - kernbudget.RESERVE, "Kern-Budget minus Reserve")
        with mock.patch.object(ps.os, "cpu_count", return_value=64), mock.patch.object(kern, "betriebsart", return_value="linux"):
            self.assertEqual({k: ps.prozesse(echt[k], m) for k in self.SUITEN}, {k: 32 for k in self.SUITEN}, "gedeckelt auf prozesse_max")

    def test_u17o_k1_einzeln_haelt_20_plaetze_fuer_die_echte_suite(self):
        """Der Lauf der echten Definition über `prueflauf._einzeln`, ohne Ersatz für `parallel_suite.prozesse`: 20 Plätze im Kern-Budget, 20 Prozesse."""
        m, echt = self.echt()
        for kennung in self.SUITEN:
            gesehen = {}

            @contextlib.contextmanager
            def belegen(zahl, m=None):
                gesehen["budget"] = zahl
                yield 0.0

            def laufen(eintrag, *rest):
                gesehen["laufen"] = rest[-1]
                return "gruen", "", "Ran 1 test in 0s\n\nOK\n"

            eintrag = echt[kennung]
            sandbox = mock.Mock(art="bwrap", return_value=True)
            kriterium = {"schluessel": "k", "version": 0, "pruefung": kennung, "pruefart": "test"}
            baum = {"produkt": "organisation", "ordner": Path("/x"), "commit": "a" * 40, "grund": ""}
            with self.subTest(suite=kennung), mock.patch.object(prueflauf, "pruefungen", lambda m: {kennung: eintrag}), \
                    mock.patch.object(prueflauf, "_programm", lambda e: ("python3", ())), mock.patch.object(prueflauf.kernbudget, "belegen", belegen), \
                    mock.patch.object(ps, "laufen", laufen), mock.patch.object(ps.os, "cpu_count", return_value=24), \
                    mock.patch.object(kern, "betriebsart", return_value="linux"):
                zeile = prueflauf._einzeln(kriterium, m, baum, sandbox, Path("/x"), {})
                self.assertEqual((zeile["ergebnis"], gesehen), ("gruen", {"budget": 20, "laufen": 20}))

    def test_u17o_k4_unter_macos_seriell_ohne_festwert(self):
        """Negativ: unter macos und bei unbekannter Betriebsart gibt es keinen Standard; ohne Festwert läuft jede der beiden Suiten seriell (1)."""
        m, echt = self.echt()
        with mock.patch.object(ps.os, "cpu_count", return_value=24):
            with mock.patch.object(kern, "betriebsart", return_value="macos"):
                self.assertEqual({k: ps.prozesse(echt[k], m) for k in self.SUITEN}, {k: 1 for k in self.SUITEN})
            with mock.patch.object(kern, "betriebsart", side_effect=kern.Verweigert("betriebsart_unbekannt", plattform="x")):
                self.assertEqual({k: ps.prozesse(echt[k], m) for k in self.SUITEN}, {k: 1 for k in self.SUITEN})
        # Der Code für macos ist unverändert: Ein Festwert gälte dort weiter, wie er steht.
        self.assertEqual(ps.prozesse({**echt["org-plattform"], "prozesse": 4}, m, "macos", 24), 4)


if __name__ == "__main__":
    unittest.main()
