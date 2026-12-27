"""S-789 (F-215, Richtung Gruender 09.12.): Paralleler Messausführer im Container, Einstellung `parallel` im Modell, Prozesszahl in der Meldung.

k1: der Sammler im Container verteilt die Testdateien nach den Regeln von `parallel_suite` (echter Lauf des Sammlers hier, ohne Docker).
k2: `parallel` je Messrechner und für den Mac-Container: `default` oder 1 bis 64, jeder andere Wert ist `parallel_ungueltig`.
k4: die Meldung nennt die Prozesszahl; fehlt sie bei einer geforderten Verteilung, zählt der Lauf nie.
Der echte Container läuft hier nicht (kein Docker in der Prüfumgebung); `runner` ist die Naht. Ohne PyYAML ist der Test rot, nicht übersprungen."""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import yaml

from hilfe import PLATTFORMEN_ORDNER  # setzt sys.path auf plattformen/; muss vor container_lauf stehen

import container_lauf
import parallel_suite

from test_container_lauf import BEFEHL, DIGEST, Fake, Raum, modell

PYTHON_BEFEHL = [sys.executable, "-m", "unittest", "discover", "-s", "tests"]
OK = "import unittest\n\n\nclass T(unittest.TestCase):\n    def test_ok(self):\n        pass\n"
UMGEBUNG = ("import os, unittest\n\n\nclass T(unittest.TestCase):\n    def test_eigene_umgebung(self):\n"
            "        self.assertEqual(os.path.dirname(os.environ['HOME']), os.path.dirname(os.environ['TMPDIR']))\n"
            "        self.assertTrue(os.environ['COASE_HOME'].startswith(os.environ['TMPDIR']))\n")


class ParallelEinstellung(unittest.TestCase):
    """k2: `parallel_aus` und `befehl_fuer`."""

    def test_default_und_feste_zahl_gelten(self):
        self.assertEqual(container_lauf.parallel_aus({"parallel": "default"}), "default")
        for n in (1, 2, 10, 64):
            with self.subTest(n=n):
                self.assertEqual(container_lauf.parallel_aus({"parallel": n}), n)

    def test_fehlender_schluessel_heisst_ein_prozess(self):
        self.assertEqual(container_lauf.parallel_aus({}), 1)
        self.assertEqual(container_lauf.parallel_aus(None), 1)

    def test_ungueltige_werte_sind_ein_fehler_nie_ein_stilles_default(self):
        for wert in (0, -1, 65, 100, True, False, "4", "Default", "", " default", 2.0, 1.5, None, [], {}, "alle"):
            with self.subTest(wert=wert), self.assertRaises(container_lauf.Abgewiesen) as fehler:
                container_lauf.parallel_aus({"parallel": wert})
            self.assertEqual(fehler.exception.grund, "parallel_ungueltig")

    def test_container_befehl_ohne_parallel_bleibt_ein_prozess(self):
        befehl = container_lauf.container_befehl(BEFEHL)
        self.assertNotIn("--prozesse", befehl)
        self.assertEqual(container_lauf.prozesse_gefordert(befehl), "1")

    def test_container_befehl_traegt_die_prozesszahl_und_die_zeiten(self):
        befehl = container_lauf.container_befehl(BEFEHL, "default", {"test_b.py": 2.0})
        self.assertEqual(container_lauf.prozesse_gefordert(befehl), "default")
        self.assertEqual(json.loads(befehl[befehl.index("--zeiten") + 1]), {"test_b.py": 2.0})
        self.assertEqual(container_lauf.prozesse_gefordert(container_lauf.container_befehl(BEFEHL, 8)), "8")

    def test_container_befehl_weist_ungueltiges_ab(self):
        with self.assertRaises(container_lauf.Abgewiesen):
            container_lauf.container_befehl(BEFEHL, 65)

    def test_mac_container_liest_parallel_aus_messimage(self):
        m = modell()
        m["messimage"]["parallel"] = 4
        self.assertEqual(container_lauf.prozesse_gefordert(container_lauf.befehl_fuer(m, BEFEHL)), "4")
        m["messimage"]["parallel"] = "default"
        self.assertEqual(container_lauf.prozesse_gefordert(container_lauf.befehl_fuer(m, BEFEHL)), "default")
        self.assertEqual(container_lauf.prozesse_gefordert(container_lauf.befehl_fuer(modell(), BEFEHL)), "1")

    def test_messrechner_liest_parallel_aus_seinem_eintrag(self):
        m = {**modell(), "messrechner": [{"kennung": "R1", "parallel": "default"}, {"kennung": "R2", "parallel": 3}, {"kennung": "R3"}]}
        gefordert = {k: container_lauf.prozesse_gefordert(container_lauf.befehl_fuer(m, BEFEHL, None, k)) for k in ("R1", "R2", "R3")}
        self.assertEqual(gefordert, {"R1": "default", "R2": "3", "R3": "1"})

    def test_ungueltig_am_rechner_oder_mac_ist_abgewiesen(self):
        m = {**modell(), "messrechner": [{"kennung": "R1", "parallel": 0}]}
        with self.assertRaises(container_lauf.Abgewiesen):
            container_lauf.befehl_fuer(m, BEFEHL, None, "R1")
        m["messimage"]["parallel"] = "viele"
        with self.assertRaises(container_lauf.Abgewiesen):
            container_lauf.befehl_fuer(m, BEFEHL)

    def test_modell_des_repos_nennt_parallel_gueltig(self):
        eintraege = yaml.safe_load((PLATTFORMEN_ORDNER.parent / "model" / "abschnitte" / "messrechner.yaml").read_text(encoding="utf-8"))["messrechner"]
        for eintrag in eintraege:
            container_lauf.parallel_aus(eintrag)  # wirft bei einem ungültigen Wert


class Meldung(Raum):
    """k4: die Prozesszahl steht in der Meldung; ohne sie zählt ein verteilter Lauf nie."""

    def parallel(self, fake, parallel):
        befehl = container_lauf.container_befehl(BEFEHL, parallel)
        return container_lauf.ausfuehren(modell(), self.quelle, befehl, 600, runner=fake, ergebnis_ordner=self.raum)

    def test_verteilter_lauf_nennt_die_prozesszahl(self):
        ergebnis = self.parallel(Fake(ausgabe_ende="Ran 3 tests in 1s\n\nOK\nprozesse: 3\n"), 3)
        self.assertEqual((ergebnis["ergebnis"], ergebnis["prozesse"]), ("gruen", 3))

    def test_verteilter_lauf_ohne_prozesszahl_zaehlt_nie(self):
        ergebnis = self.parallel(Fake(ausgabe_ende="Ran 3 tests in 1s\n\nOK\n"), "default")
        self.assertEqual((ergebnis["ergebnis"], ergebnis["grund"]), ("abgewiesen", "prozesszahl_fehlt"))

    def test_serieller_lauf_meldet_einen_prozess(self):
        ergebnis = self.lauf(Fake())
        self.assertEqual((ergebnis["ergebnis"], ergebnis["prozesse"]), ("gruen", 1))

    def test_rote_meldung_bleibt_rot(self):
        ergebnis = self.parallel(Fake(exit=1, ausgabe_ende="FAILED\nprozesse: 2\n"), 2)
        self.assertEqual((ergebnis["ergebnis"], ergebnis["prozesse"]), ("rot", 2))

    def test_letzte_prozesszeile_gilt(self):
        self.assertEqual(container_lauf.prozesszahl("prozesse: 1\nRan\nprozesse: 4\n"), 4)
        self.assertIsNone(container_lauf.prozesszahl("nichts"))
        self.assertIsNone(container_lauf.prozesszahl(None))


class SammlerParallel(unittest.TestCase):
    """k1: der Sammler selbst, im echten Prozess, mit mehreren Testdateien."""

    def sammeln(self, dateien, *teile, mac=()):
        ordner = tempfile.TemporaryDirectory()
        self.addCleanup(ordner.cleanup)
        wurzel = Path(ordner.name)
        (wurzel / "model" / "abschnitte").mkdir(parents=True)
        (wurzel / "tests").mkdir()
        liste = [{"id": Path(d).stem, "datei": "tests/" + d, "behandlung": "bleibt_auf_dem_mac"} for d in mac]
        (wurzel / "model" / "abschnitte" / "macos_tests.yaml").write_text(yaml.safe_dump({"macos_tests": liste}), encoding="utf-8")
        for name, text in dateien.items():
            (wurzel / "tests" / name).write_text(text, encoding="utf-8")
        befehl = container_lauf.container_befehl(PYTHON_BEFEHL, *teile)
        return subprocess.run(befehl, cwd=wurzel, capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=120)

    def test_dateien_laufen_in_mehreren_prozessen_mit_gemeinsamer_summe(self):
        fertig = self.sammeln({"test_a.py": OK, "test_b.py": OK, "test_c.py": OK}, 2)
        self.assertEqual(fertig.returncode, 0, fertig.stderr)
        self.assertIn("Ran 3 tests", fertig.stderr)
        self.assertEqual(container_lauf.prozesszahl(fertig.stderr), 2)

    def test_default_nutzt_hoechstens_so_viele_prozesse_wie_dateien(self):
        fertig = self.sammeln({"test_a.py": OK, "test_b.py": OK}, "default")
        self.assertEqual(fertig.returncode, 0, fertig.stderr)
        self.assertIn(container_lauf.prozesszahl(fertig.stderr), (1, 2))
        self.assertIn("Ran 2 tests", fertig.stderr)

    def test_je_prozess_eigenes_home_tmpdir_und_coase_home(self):
        fertig = self.sammeln({"test_a.py": UMGEBUNG, "test_b.py": UMGEBUNG}, 2)
        self.assertEqual(fertig.returncode, 0, fertig.stderr)
        self.assertIn("Ran 2 tests", fertig.stderr)

    def test_ein_roter_test_macht_den_lauf_rot(self):
        rot = "import unittest\n\n\nclass T(unittest.TestCase):\n    def test_rot(self):\n        self.fail('absichtlich')\n"
        fertig = self.sammeln({"test_a.py": OK, "test_b.py": rot}, 2)
        self.assertEqual(fertig.returncode, 1, fertig.stderr)
        self.assertIn("FAIL: test_rot", fertig.stderr)
        self.assertIn("FAILED", fertig.stderr)

    def test_fehlende_summe_ist_nie_gruen(self):
        ohne = "import os\nos._exit(0)\n"
        fertig = self.sammeln({"test_a.py": OK, "test_b.py": ohne}, 2)
        self.assertNotEqual(fertig.returncode, 0, fertig.stderr)
        self.assertIn("Ran 0 tests", fertig.stderr)
        self.assertNotIn("\nOK", fertig.stderr)

    def test_phasen_seriell_und_zuletzt_laufen_nach_den_parallelen(self):
        fertig = self.sammeln({"test_a.py": OK, "test_b.py": OK, "test_s.py": 'PARALLEL = "seriell"\n' + OK, "test_zz.py": 'PARALLEL = "zuletzt"\n' + OK}, 2)
        self.assertEqual(fertig.returncode, 0, fertig.stderr)
        self.assertIn("Ran 4 tests", fertig.stderr)
        self.assertIn("(seriell)", fertig.stderr)
        self.assertIn("(zuletzt)", fertig.stderr)
        self.assertLess(fertig.stderr.index("(seriell)"), fertig.stderr.index("(zuletzt)"))

    def test_ungueltige_kennzeichnung_ist_ein_fehler(self):
        fertig = self.sammeln({"test_a.py": OK, "test_b.py": 'PARALLEL = "egal"\n' + OK}, 2)
        self.assertEqual(fertig.returncode, 1)
        self.assertIn("Kennzeichnung PARALLEL ungueltig", fertig.stderr)

    def test_beobachtungs_uebergabe_geht_an_zuletzt(self):
        hilfe = ("DATEN = []\n\n\ndef beobachtungen_ausgeben():\n    return ['x']\n\n\ndef beobachtungen_laden(daten):\n    DATEN.append(daten)\n")
        zuletzt = ('PARALLEL = "zuletzt"\nimport unittest\nimport hilfe\n\n\nclass T(unittest.TestCase):\n    def test_uebergabe(self):\n'
                   "        self.assertEqual(hilfe.DATEN, [['x'], ['x']])\n")
        fertig = self.sammeln({"hilfe.py": hilfe, "test_a.py": "import hilfe\n" + OK, "test_b.py": "import hilfe\n" + OK, "test_zz.py": zuletzt}, 2)
        self.assertEqual(fertig.returncode, 0, fertig.stderr)
        self.assertIn("Ran 3 tests", fertig.stderr)

    def test_mac_dateien_bleiben_draussen(self):
        fertig = self.sammeln({"test_a.py": OK, "test_b.py": OK, "test_mac.py": OK}, 2, mac=("test_mac.py",))
        self.assertEqual(fertig.returncode, 0, fertig.stderr)
        self.assertIn("Ran 2 tests", fertig.stderr)

    def test_ungueltige_prozesszahl_im_sammler_ist_ein_fehler(self):
        for wert in ("0", "65", "abc", "1.5"):
            with self.subTest(wert=wert):
                fertig = subprocess.run([sys.executable, "-c", container_lauf.SAMMLER, "--prozesse", wert, "-s", "tests"], capture_output=True, text=True,
                                        stdin=subprocess.DEVNULL, timeout=60)
                self.assertNotEqual(fertig.returncode, 0)
                self.assertIn("parallel_ungueltig", fertig.stderr)

    def test_sammler_nutzt_die_regeln_und_den_quelltext_von_parallel_suite(self):
        for name in container_lauf.PARALLEL_KONSTANTEN:
            self.assertTrue(hasattr(parallel_suite, name), name)
        for name in container_lauf.PARALLEL_FUNKTIONEN:
            self.assertTrue(callable(getattr(parallel_suite, name)), name)
        self.assertIn("def verteilen", container_lauf.SAMMLER)


class U17oFernlauf(unittest.TestCase):
    """U17o k3: Die Prozesszahl eines Fernlaufs entsteht in `messlauf.fern_messen` über `messlauf.befehl_im_container` und `container_lauf.befehl_fuer` aus
    `parallel` im Eintrag des Messrechners (S-789), nie aus `parallel_suite.prozesse` des Firmenrechners. Der Wert von Main (seit S-1323 20 für org-plattform
    und org-plattform-2) geht deshalb nie an einen Messrechner; ohne `parallel` am Eintrag läuft der Fernlauf in einem Prozess."""

    def setUp(self):
        import kern
        import modell_abschnitte
        ordner = tempfile.TemporaryDirectory()
        self.addCleanup(ordner.cleanup)
        for ziel, name, ersatz in ((kern, "home", lambda: Path(ordner.name)), (kern, "betriebsart", lambda: "linux"),
                                   (parallel_suite.os, "cpu_count", lambda: 24)):
            patcher = mock.patch.object(ziel, name, ersatz)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.platforms = modell_abschnitte.laden(PLATTFORMEN_ORDNER.parent / "model")
        self.echt = {p["id"]: p for p in self.platforms["pruefungen"]}

    def gefordert(self, platforms, kennung, rechner):
        import messlauf
        return container_lauf.prozesse_gefordert(messlauf.befehl_im_container(platforms, self.echt[kennung], None, rechner))

    def test_u17o_k3_fernlauf_nimmt_die_zahl_des_messrechners_nicht_die_von_main(self):
        """Auf Main gilt für beide Suiten der Standard (20); an jeden echten Messrechner geht seine eigene Zahl aus dem Register. Negativ: Ein Messrechner
        ohne `parallel` bekommt 1, nie die Zahl von Main; ein Festwert `prozesse` an der Prüfung ändert den Fernlauf nicht."""
        rechner = {e["kennung"]: e["parallel"] for e in self.platforms["messrechner"]}
        self.assertEqual(rechner, {"rechner-beispiel-2": 4, "rechner-beispiel-3": 8}, "Registereinträge mit eigener Zahl (S-791)")
        for kennung in ("org-plattform", "org-plattform-2"):
            with self.subTest(suite=kennung):
                self.assertEqual(parallel_suite.prozesse(self.echt[kennung], {"platforms": self.platforms}), 20, "auf Main der Standard")
                self.assertEqual({r: self.gefordert(self.platforms, kennung, r) for r in rechner}, {r: str(n) for r, n in rechner.items()})
        ohne = {**self.platforms, "messrechner": [{k: v for k, v in e.items() if k != "parallel"} for e in self.platforms["messrechner"]]}
        for eintrag in ohne["messrechner"]:
            with self.subTest(rechner=eintrag["kennung"], parallel="fehlt"):
                self.assertEqual(self.gefordert(ohne, "org-plattform", eintrag["kennung"]), "1")
        self.echt["org-plattform"] = {**self.echt["org-plattform"], "prozesse": 22}
        self.assertEqual(self.gefordert(self.platforms, "org-plattform", "rechner-beispiel-2"), "4", "ein Festwert an der Prüfung wirkt nur auf Main")


if __name__ == "__main__":
    unittest.main()
