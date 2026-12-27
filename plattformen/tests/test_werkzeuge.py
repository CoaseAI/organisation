"""Patch 0.16.7, W1 und W3: Werkzeuge des Architekten unter operator/werkzeuge/ (Suitenwerkzeug, Versionsstempel).

Die Tests stehen in org-plattform und nicht in org-modell: org-modell ist die Pflichtprüfung je Story des Produkts organisation und läuft in der Sandbox
des Prüflaufs; diese Tests brauchen git und starten Kindprozesse, wie viele Tests hier. Das Suitenwerkzeug läuft im Test nie auf den echten Suiten (es
startet sich sonst selbst), sondern auf einem kleinen Repo mit eigener model/platforms.yaml."""
import contextlib
import importlib.util
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parents[2]
WERKZEUGE = REPO / "operator" / "werkzeuge"


def _laden(name):
    spec = importlib.util.spec_from_file_location(f"werkzeug_{name}", WERKZEUGE / f"{name}.py")
    modul = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modul)
    return modul


suiten = _laden("suiten_pruefen")
version = _laden("version_heben")
GIT_ENV = {**{k: v for k, v in os.environ.items() if not k.startswith("GIT_")}, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}
GIT_ICH = ["-c", "user.name=Probe", "-c", "user.email=probe@example.invalid", "-c", "commit.gpgsign=false"]

AUSGABE = textwrap.dedent("""\
    ..F.E
    2026-11-16 takt 1: ERROR: nur eine Protokollzeile
    ======================================================================
    ERROR: setUpClass (test_b.Klasse)
    ----------------------------------------------------------------------
    Traceback (most recent call last):
    ValueError: x

    ======================================================================
    FAIL: test_kein_git (test_git_konfiguration.AutoWartung.test_kein_git) (form='gc', befehl='fetch')
    ----------------------------------------------------------------------
    AssertionError: False is not true

    ======================================================================
    FAIL: test_alt (test_c.Alt)
    ----------------------------------------------------------------------
    AssertionError

    ----------------------------------------------------------------------
    Ran 12 tests in 3.210s

    FAILED (failures=2, errors=1)
    """)


class Parser(unittest.TestCase):
    def test_namen_und_summe(self):
        befund = suiten.ausgabe_lesen(AUSGABE)
        self.assertEqual(befund["rot"], ["test_b.Klasse.setUpClass", "test_git_konfiguration.AutoWartung.test_kein_git (form='gc', befehl='fetch')",
                                         "test_c.Alt.test_alt"])
        self.assertEqual((befund["tests"], befund["summe"]), (12, "Ran 12 tests in 3.210s · FAILED (failures=2, errors=1)"))

    def test_ohne_summe(self):
        self.assertEqual(suiten.ausgabe_lesen("..\n")["summe"], "")
        self.assertEqual(suiten.ausgabe_lesen("Ran 3 tests in 0.1s\n")["summe"], "", "ohne OK/FAILED keine Summe")

    def test_uebersprungen_ist_kein_gruen(self):
        befund = suiten.ausgabe_lesen("..s\n" + "-" * 70 + "\nRan 3 tests in 0.001s\n\nOK (skipped=1)\n")
        self.assertEqual((befund["tests"], befund["ende"], befund["rot"]), (3, "OK (skipped=1)", []))

    def test_bekannt_rot_und_abdeckung(self):
        eintraege = suiten.bekannt_lesen("# Kommentar\n\ntest_a.K.test_x | Grund mit # Zeichen | 2026-11-16\n")
        self.assertEqual(eintraege, [{"name": "test_a.K.test_x", "grund": "Grund mit # Zeichen", "datum": "2026-11-16"}])
        for falsch in ("test_a.K.test_x | Grund\n", "test_a.K.test_x | Grund | 16.11.2026\n", " | Grund | 2026-11-16\n"):
            with self.subTest(falsch=falsch), self.assertRaises(ValueError):
                suiten.bekannt_lesen(falsch)
        namen = {"test_a.K.test_x"}
        self.assertTrue(suiten.gedeckt("test_a.K.test_x (i=1)", namen), "ohne Untertest deckt der Eintrag alle Untertests")
        self.assertFalse(suiten.gedeckt("test_a.K.test_y", namen))
        self.assertFalse(suiten.gedeckt("test_a.K.test_x", {"test_a.K.test_x (i=1)"}), "ein Untertest deckt nicht den ganzen Test")

    def test_skip_eintrag_deckt_hoechstens_seine_zahl(self):
        namen = {"org-modell:uebersprungen=2"}
        self.assertTrue(suiten.gedeckt("org-modell:uebersprungen=1", namen))
        self.assertTrue(suiten.gedeckt("org-modell:uebersprungen=2", namen))
        self.assertFalse(suiten.gedeckt("org-modell:uebersprungen=3", namen), "ein weiterer Skip ist rot")
        self.assertFalse(suiten.gedeckt("org-plattform:uebersprungen=1", namen), "nur dieselbe Suite")
        self.assertFalse(suiten.gedeckt("org-modell:uebersprungen=1", {"org-modell:uebersprungen"}), "ein Eintrag ohne Zahl deckt keinen Skip")
        self.assertTrue(suiten.pseudo("org-modell:zeitlimit") and suiten.pseudo("basis:export_fehlgeschlagen"))
        self.assertFalse(suiten.pseudo("test_a.K.test_x (a='x:y')"))

    def test_bekannt_rot_im_repo_ist_lesbar(self):
        suiten.bekannt_lesen((WERKZEUGE / "bekannt_rot.txt").read_text(encoding="utf-8"))


PLATTFORMEN = """pruefungen:
  - {id: org-modell, art: test, befehl: [python3, -m, unittest, discover, -s, eins, -p, "test_*.py"], zeitlimit_s: 120}
  - {id: org-plattform, art: test, befehl: [python3, -m, unittest, discover, -s, zwei, -t, zwei], zeitlimit_s: %d}
  - {id: org-bootstrap, art: test, befehl: [python3, -m, unittest, discover, -s, drei, -t, drei], zeitlimit_s: 120}
"""
GRUEN = "import unittest\n\nclass Gruen(unittest.TestCase):\n    def test_ok(self):\n        self.assertTrue(True)\n"
ROT = "import unittest\n\nclass Absicht(unittest.TestCase):\n    def test_rot(self):\n        self.fail('absichtlich')\n"


class SuitenPruefen(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="werkzeug-")
        self.addCleanup(temp.cleanup)
        self.wurzel = Path(temp.name).resolve()
        self.repo = self.wurzel / "repo"
        for ordner in ("eins", "zwei", "drei"):
            (self.repo / ordner).mkdir(parents=True)
            (self.repo / ordner / "test_gruen.py").write_text(GRUEN, encoding="utf-8")
        (self.repo / "model").mkdir()
        self.plattformen(120)
        self.git("init", "--quiet", "-b", "main")
        self.einchecken("Start")
        self.bekannt = self.wurzel / "bekannt_rot.txt"
        self.bekannt.write_text("# leer\n", encoding="utf-8")

    def plattformen(self, zeitlimit):
        (self.repo / "model" / "platforms.yaml").write_text(PLATTFORMEN % zeitlimit, encoding="utf-8")

    def git(self, *teile):
        return subprocess.run(["git", *teile], cwd=self.repo, env=GIT_ENV, check=True, capture_output=True, text=True, stdin=subprocess.DEVNULL).stdout.strip()

    def einchecken(self, nachricht):
        self.git("add", "-A")
        self.git(*GIT_ICH, "commit", "--quiet", "-m", nachricht)

    def wegwerfzweig(self, datei="zwei/test_absicht.py", inhalt=ROT):
        self.git("checkout", "--quiet", "-b", "wegwerf")
        (self.repo / datei).write_text(inhalt, encoding="utf-8")
        self.einchecken("absichtlich rot")
        self.git("checkout", "--quiet", "main")

    def pruefen(self, ref, **mehr):
        return suiten.pruefen(self.repo, ref, python=sys.executable, bekannt=self.bekannt, **mehr)

    def test_gruen_auf_main(self):
        ergebnis = self.pruefen("main")
        self.assertEqual((ergebnis["urteil"], ergebnis["neu"]), ("gruen", []))
        self.assertEqual([s["suite"] for s in ergebnis["suiten"]], list(suiten.SUITEN))
        self.assertTrue(all(s["summe"].startswith("Ran 1 test in ") and s["summe"].endswith("· OK") for s in ergebnis["suiten"]), ergebnis)
        self.assertEqual(ergebnis["commit"], self.git("rev-parse", "main"))

    def test_absichtlich_rot_mit_genau_diesem_namen_und_bekannt(self):
        self.wegwerfzweig()
        ergebnis = self.pruefen("wegwerf")
        self.assertEqual((ergebnis["urteil"], ergebnis["neu"]), ("rot", ["test_absicht.Absicht.test_rot"]))
        self.assertEqual(next(s for s in ergebnis["suiten"] if s["suite"] == "org-plattform")["neu"], ["test_absicht.Absicht.test_rot"])
        self.bekannt.write_text("test_absicht.Absicht.test_rot | absichtlich rot im Test | 2026-11-16\n", encoding="utf-8")
        self.assertEqual(self.pruefen("wegwerf")["urteil"], "gruen")
        self.assertEqual(self.git("rev-parse", "--abbrev-ref", "HEAD"), "main", "das Werkzeug ändert das Repo nicht")

    def test_basis_statt_liste(self):
        self.wegwerfzweig()
        ergebnis = self.pruefen("wegwerf", basis="main", auswahl=("org-plattform",))
        self.assertEqual((ergebnis["urteil"], ergebnis["neu"], ergebnis["abgleich"]["art"]), ("rot", ["test_absicht.Absicht.test_rot"], "basis"))
        self.assertEqual(self.pruefen("wegwerf", basis="wegwerf", auswahl=("org-plattform",))["urteil"], "gruen", "auf der Basis schon rot: nicht neu")

    def test_basis_deckt_keine_pseudotests(self):
        """Befund 1 der Prüfung: Eine Suite, die auf Basis und Ref nicht läuft, ist nie grün; ein Fehler der Basis ist rot."""
        ergebnis = self.pruefen("gibtsnicht1", basis="gibtsnicht2", auswahl=("org-modell",))
        self.assertEqual((ergebnis["urteil"], ergebnis["neu"]), ("rot", ["basis:export_fehlgeschlagen", "org-modell:nicht_gestartet"]))
        self.assertEqual(ergebnis["abgleich"]["fehler"], "export_fehlgeschlagen")
        ergebnis = self.pruefen("main", basis="gibtsnicht2", auswahl=("org-modell",))
        self.assertEqual((ergebnis["urteil"], ergebnis["neu"]), ("rot", ["basis:export_fehlgeschlagen"]), "ein Ref grün, aber die Basis lief nicht")
        self.wegwerfzweig("eins/test_weg.py", "import os\nos._exit(0)\n")
        ergebnis = self.pruefen("wegwerf", basis="wegwerf", auswahl=("org-modell",))
        self.assertEqual((ergebnis["urteil"], ergebnis["neu"]), ("rot", ["org-modell:ohne_summe"]), "ohne Summe auf beiden Seiten")
        self.bekannt.write_text("org-modell:ohne_summe | Probe | 2026-11-16\n", encoding="utf-8")
        self.assertEqual(self.pruefen("wegwerf", basis="wegwerf", auswahl=("org-modell",))["urteil"], "gruen", "nur bekannt_rot.txt deckt Pseudotests")

    def test_basis_weniger_tests_ist_rot(self):
        self.git("checkout", "--quiet", "-b", "mehr")
        (self.repo / "eins" / "test_mehr.py").write_text(GRUEN.replace("Gruen", "Mehr"), encoding="utf-8")
        self.einchecken("mehr")
        self.git("checkout", "--quiet", "main")
        ergebnis = self.pruefen("main", basis="mehr", auswahl=("org-modell",))
        self.assertEqual((ergebnis["urteil"], ergebnis["neu"]), ("rot", ["org-modell:weniger_tests"]))
        self.assertEqual(self.pruefen("mehr", basis="main", auswahl=("org-modell",))["urteil"], "gruen")

    def test_keine_tests_ist_rot(self):
        self.git("checkout", "--quiet", "-b", "leer")
        (self.repo / "eins" / "test_gruen.py").unlink()
        (self.repo / "eins" / "test_leer.py").write_text("import unittest\n", encoding="utf-8")
        self.einchecken("leer")
        ergebnis = self.pruefen("leer", auswahl=("org-modell",))
        self.assertEqual(ergebnis["urteil"], "rot")
        self.assertIn("org-modell:keine_tests", ergebnis["neu"])

    def test_untertest_heisst_mit_seinem_teil(self):
        inhalt = ("import unittest\n\nclass U(unittest.TestCase):\n    def test_u(self):\n        for i in range(3):\n"
                  "            with self.subTest(i=i):\n                self.assertNotEqual(i, 1)\n")
        self.wegwerfzweig("eins/test_unter.py", inhalt)
        self.assertEqual(self.pruefen("wegwerf", auswahl=("org-modell",))["neu"], ["test_unter.U.test_u (i=1)"])

    def test_fail_closed_ohne_summe_und_zeitlimit(self):
        self.wegwerfzweig("drei/test_weg.py", "import os\nos._exit(0)\n")
        ergebnis = self.pruefen("wegwerf", auswahl=("org-bootstrap",))
        self.assertEqual((ergebnis["urteil"], ergebnis["neu"]), ("rot", ["org-bootstrap:ohne_summe"]))
        self.git("checkout", "--quiet", "-b", "langsam")
        self.plattformen(2)
        (self.repo / "zwei" / "test_langsam.py").write_text("import time\nimport unittest\n\nclass L(unittest.TestCase):\n    def test_l(self):\n"
                                                           "        time.sleep(30)\n", encoding="utf-8")
        self.einchecken("langsam")
        ergebnis = self.pruefen("langsam", auswahl=("org-plattform",))
        self.assertEqual((ergebnis["urteil"], ergebnis["neu"]), ("rot", ["org-plattform:zeitlimit"]))
        self.assertLess(ergebnis["suiten"][0]["dauer_s"], 20)

    def test_umgebung_leer_und_ohne_autowartung(self):
        probe = ("import os, subprocess, unittest\n\nclass E(unittest.TestCase):\n    def test_e(self):\n"
                 "        self.assertEqual(sorted(k for k in os.environ if not k.startswith(('GIT_CONFIG_', '__CF', 'LC_CTYPE'))), ['HOME', 'LANG', 'PATH', 'TMPDIR'])\n"
                 "        for k, w in (('maintenance.auto', 'false'), ('gc.auto', '0')):\n"
                 "            self.assertEqual(subprocess.run(['git', 'config', '--get', k], capture_output=True, text=True).stdout.strip(), w)\n")
        self.wegwerfzweig("eins/test_umgebung.py", probe)
        ergebnis = self.pruefen("wegwerf", auswahl=("org-modell",))
        self.assertEqual(ergebnis["urteil"], "gruen", ergebnis)

    def test_aufruf_text_json_und_exit(self):
        self.wegwerfzweig()
        for ref, code in (("main", 0), ("wegwerf", 1)):
            with self.subTest(ref=ref):
                aus = io.StringIO()
                with contextlib.redirect_stdout(aus):
                    self.assertEqual(suiten.main([ref, "--repo", str(self.repo), "--bekannt", str(self.bekannt), "--python", sys.executable,
                                                  "--suite", "org-plattform"]), code)
                zeilen = aus.getvalue().splitlines()
                self.assertTrue(zeilen[0].startswith(f"Suiten auf {ref} "), zeilen)
                self.assertEqual(json.loads(zeilen[-1])["urteil"], "gruen" if code == 0 else "rot")
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(suiten.main(["--repo", str(self.repo), "--", "-x"]), 2)

    def test_skip_ist_rot_ausser_bekannt(self):
        inhalt = ("import unittest\n\nclass S(unittest.TestCase):\n    @unittest.skip('ohne Grund')\n    def test_s(self):\n        pass\n")
        self.wegwerfzweig("eins/test_skip.py", inhalt)
        ergebnis = self.pruefen("wegwerf", auswahl=("org-modell",))
        self.assertEqual((ergebnis["urteil"], ergebnis["neu"]), ("rot", ["org-modell:uebersprungen=1"]))
        self.bekannt.write_text("org-modell:uebersprungen=1 | Skip geprüft, Grund im Test | 2026-11-16\n", encoding="utf-8")
        self.assertEqual(self.pruefen("wegwerf", auswahl=("org-modell",))["urteil"], "gruen")
        (self.repo / "eins" / "test_skip2.py").write_text(inhalt.replace("class S", "class S2"), encoding="utf-8")
        self.einchecken("zweiter Skip")
        self.assertEqual(self.pruefen("main", auswahl=("org-modell",))["urteil"], "gruen", "main hat einen Skip (test_skip2), gedeckt")
        self.git(*GIT_ICH, "merge", "--quiet", "--no-edit", "wegwerf")
        ergebnis = self.pruefen("main", auswahl=("org-modell",))
        self.assertEqual((ergebnis["urteil"], ergebnis["neu"]), ("rot", ["org-modell:uebersprungen=2"]), "ein weiterer Skip ist rot trotz Eintrag")

    def test_unbekannter_ref_ist_rot(self):
        ergebnis = self.pruefen("gibt-es-nicht", auswahl=("org-modell",))
        self.assertEqual((ergebnis["urteil"], ergebnis["neu"], ergebnis["fehler"]), ("rot", ["org-modell:nicht_gestartet"], "export_fehlgeschlagen"))


class VersionHeben(unittest.TestCase):
    """Auf einer Kopie von model/organisation.yaml und templates/blueprint-v0.1."""

    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="version-")
        self.addCleanup(temp.cleanup)
        self.wurzel = Path(temp.name).resolve()
        (self.wurzel / "model").mkdir()
        shutil.copy2(REPO / "model" / "organisation.yaml", self.wurzel / "model" / "organisation.yaml")
        shutil.copytree(REPO / "templates" / "blueprint-v0.1", self.wurzel / "templates" / "blueprint-v0.1")
        self.alt = yaml.safe_load((self.wurzel / "model" / "organisation.yaml").read_text(encoding="utf-8"))["version"]
        teile = self.alt.split(".")
        self.neu = ".".join([*teile[:2], str(int(teile[2]) + 1)])

    def stand(self):
        return {p.relative_to(self.wurzel).as_posix(): p.read_text(encoding="utf-8") for p in sorted(self.wurzel.rglob("*.yaml"))}

    def eintraege(self):
        """Zahl der Registerzeilen mit einem Feld version, aus der YAML-Struktur."""
        zahl = 0
        for datei in (self.wurzel / "templates" / "blueprint-v0.1").glob("*.yaml"):
            daten = yaml.safe_load(datei.read_text(encoding="utf-8"))
            zahl += sum(1 for wert in daten.values() if isinstance(wert, list) for e in wert if isinstance(e, dict) and "version" in e)
        return zahl

    def test_heben_genau_die_zeilen_dann_abbruch(self):
        vorher = self.stand()
        erwartet = 1 + self.eintraege()
        self.assertGreater(erwartet, 100, "Stand 0.16.7: 135 (1 + 134); die Zahl folgt dem Register, nicht festgeschrieben")
        ergebnis = version.heben(self.wurzel, self.alt, self.neu)
        self.assertEqual(ergebnis["zeilen"], erwartet)
        nachher = self.stand()
        geaendert = 0
        for datei, text in vorher.items():
            alt_z, neu_z = text.splitlines(), nachher[datei].splitlines()
            self.assertEqual(len(alt_z), len(neu_z), datei)
            unterschiede = [(a, b) for a, b in zip(alt_z, neu_z) if a != b]
            geaendert += len(unterschiede)
            for a, b in unterschiede:
                self.assertEqual(a.replace(f'version: "{self.alt}"', f'version: "{self.neu}"'), b)
        self.assertEqual(geaendert, erwartet)
        self.assertEqual(yaml.safe_load(nachher["model/organisation.yaml"])["version"], self.neu)
        with self.assertRaises(version.Abbruch) as fehler:
            version.heben(self.wurzel, self.alt, self.neu)
        self.assertEqual((fehler.exception.grund, fehler.exception.daten["aktuell"]), ("alt_nicht_aktuell", self.neu))
        self.assertEqual(self.stand(), nachher, "ein Abbruch ändert nichts")

    def test_abbruch_ohne_aenderung(self):
        vorher = self.stand()
        datei = self.wurzel / "templates" / "blueprint-v0.1" / "regeln.yaml"
        text = datei.read_text(encoding="utf-8")
        datei.write_text(text.replace(f'version: "{self.alt}"', 'version: "0.0.1"', 1), encoding="utf-8")
        with self.assertRaises(version.Abbruch) as fehler:
            version.heben(self.wurzel, self.alt, self.neu)
        self.assertEqual(fehler.exception.grund, "register_mit_anderer_version")
        datei.write_text(text, encoding="utf-8")
        for alt, neu, grund in ((self.alt, "1.2", "version_ungueltig"), (self.alt, self.alt, "version_gleich"), ("0.0.1", self.neu, "alt_nicht_aktuell")):
            with self.subTest(grund=grund), self.assertRaises(version.Abbruch) as fehler:
                version.heben(self.wurzel, alt, neu)
            self.assertEqual(fehler.exception.grund, grund)
        self.assertEqual(self.stand(), vorher)

    def test_vorgabe_von_aussen(self):
        """Befund 13 der Prüfung: `--erwartet` ist der unabhängige Abgleich; weicht die Zahl ab, ändert sich nichts."""
        vorher = self.stand()
        erwartet = 1 + self.eintraege()
        with self.assertRaises(version.Abbruch) as fehler:
            version.heben(self.wurzel, self.alt, self.neu, erwartet + 1)
        self.assertEqual((fehler.exception.grund, fehler.exception.daten), ("zeilen_ungleich_vorgabe", {"treffer": erwartet, "vorgabe": erwartet + 1}))
        self.assertEqual(self.stand(), vorher)
        fertig = subprocess.run([sys.executable, str(WERKZEUGE / "version_heben.py"), self.alt, self.neu, "--erwartet", str(erwartet), "--wurzel",
                                 str(self.wurzel)], capture_output=True, text=True, stdin=subprocess.DEVNULL)
        self.assertEqual((fertig.returncode, json.loads(fertig.stdout)["zeilen"]), (0, erwartet), fertig.stdout + fertig.stderr)

    def test_kleinere_neue_version_geht(self):
        """Neu muss nicht größer sein (für OPL-51 war eine kleinere Version vorgesehen, es wurde 0.16.6)."""
        self.assertEqual(version.heben(self.wurzel, self.alt, "0.0.9")["zeilen"], 1 + self.eintraege())

    def test_aufruf(self):
        fertig = subprocess.run([sys.executable, str(WERKZEUGE / "version_heben.py"), self.alt, self.neu, "--wurzel", str(self.wurzel)],
                                capture_output=True, text=True, stdin=subprocess.DEVNULL)
        self.assertEqual(fertig.returncode, 0, fertig.stdout + fertig.stderr)
        self.assertEqual(json.loads(fertig.stdout)["zeilen"], 1 + self.eintraege())
        fertig = subprocess.run([sys.executable, str(WERKZEUGE / "version_heben.py"), self.alt, self.neu, "--wurzel", str(self.wurzel)],
                                capture_output=True, text=True, stdin=subprocess.DEVNULL)
        self.assertEqual(fertig.returncode, 1)
        self.assertTrue(fertig.stdout.startswith("REFUSED alt_nicht_aktuell"), fertig.stdout)
