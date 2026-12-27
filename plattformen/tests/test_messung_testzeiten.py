"""S-677: das Messhilfsmittel `messung_testzeiten.py` an einem kleinen Probe-Repo, ohne Sandbox (die Tests laufen selbst schon in einer).
Beide Läufer (unittest und pytest) laufen wirklich; pytest steht in der Prüfumgebung."""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import hilfe  # noqa: F401  legt plattformen/ in sys.path

import messung_testzeiten as mt

PLATTFORMEN = Path(__file__).resolve().parent.parent

PROBE = '''import sys
import time
import unittest

TAKT = [0]  # Stand der Taktuhr; als Uhr der Messung dient er nur in der Klasse Taktuhr


class Mit(unittest.TestCase):
    def setUp(self):
        time.sleep(0.05)

    def test_a(self):
        time.sleep(0.02)

    def test_b(self):
        innen = unittest.TestSuite([Innen("test_innen")])
        innen.run(unittest.TestResult())

    @unittest.skip("Probe")
    def test_c(self):
        pass


class Innen(unittest.TestCase):
    def setUp(self):
        time.sleep(0.2)
        TAKT[0] += 100

    def test_innen(self):
        pass


class Taktuhr(unittest.TestCase):
    """Die Uhr der Messung zählt hier nur die Takte der Probe: setup_s und zeit_s (unittest) hängen nicht von Laufzeit oder Last ab."""

    @classmethod
    def setUpClass(cls):
        cls.messung = sys.modules["__main__"]  # der Läufer des Messhilfsmittels
        cls.echt = cls.messung.uhr
        cls.messung.uhr = lambda: TAKT[0]

    @classmethod
    def tearDownClass(cls):
        cls.messung.uhr = cls.echt

    def setUp(self):
        TAKT[0] += 1

    def test_f(self):
        unittest.TestSuite([Innen("test_innen")]).run(unittest.TestResult())


class Klasse(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        raise RuntimeError("Probe")

    def test_d(self):
        pass
'''

# Die Kennzeichnung der Probe darf in dieser Datei an keinem Zeilenanfang stehen, sonst gilt sie für diese Datei selbst (parallel_suite.kennzeichen).
ZULETZT = 'import unittest\n\n' + 'PARALLEL = "zuletzt"\n' + '''

class Ende(unittest.TestCase):
    def test_e(self):
        pass
'''


def testzeiten_reste():
    """Die Ordner testzeiten-* im Arbeitsordner, neben den Tests und im Temp dieses Prozesses (U14c, Runde 1)."""
    orte = {Path.cwd(), PLATTFORMEN / "tests", Path(tempfile.gettempdir())}
    return {p.resolve() for ort in orte for p in ort.glob("testzeiten-*")}


def zeilen_von(text):
    """{(suite, testfall): {Spalte: Wert}} der Datenzeilen."""
    spalten = mt.SPALTEN.split("\t")
    daten = [z.split("\t") for z in text.splitlines() if z and not z.startswith("#") and z != mt.SPALTEN]
    return {(d[0], d[1]): dict(zip(spalten, d)) for d in daten}


class Zeilen(unittest.TestCase):
    def test_abbruch_laesst_nichts_geschaetzt(self):
        saetze = [{"art": "inventar", "ids": ["a", "b"]}, {"art": "test", "n": 0, "zeit": 1.5, "setup": None, "ergebnis": "ok", "grund": ""}]
        zeilen, zahlen, _ = mt.zeilen_bauen("org-plattform", saetze, "zeitlimit")
        self.assertEqual(zahlen, {"faelle": 2, "mit_zeit": 1, "mit_setup": 0, "vollstaendig_gelaufen": False})
        erste, zweite = (z.split("\t") for z in zeilen)
        self.assertEqual(erste[2:4], ["1.5000", mt.OHNE_WERT])
        self.assertEqual(zweite[2:4], [mt.OHNE_WERT, mt.OHNE_WERT])
        self.assertIn("Lauf endete vorher (zeitlimit)", zweite[-1])

    def test_ohne_inventar(self):
        self.assertEqual(mt.zeilen_bauen("org-bootstrap", [], "exit 2"), ([], None, []))

    def test_pytest_ohne_teardown_ist_nicht_gemessen(self):
        saetze = [{"art": "inventar", "ids": ["a"], "unittest": [False]}, {"art": "phase", "n": 0, "phase": "setup", "dauer": 0.1, "ergebnis": "passed"}]
        zeilen, zahlen, _ = mt.zeilen_bauen("org-plattform-pytest", saetze, "zeitlimit")
        self.assertEqual(zahlen["mit_zeit"], 0)
        self.assertIn("kein unittest.TestCase", zeilen[0])

    def test_muster_gleich_platforms_yaml(self):
        import yaml
        modell = yaml.safe_load((PLATTFORMEN.parent / "model" / "platforms.yaml").read_text(encoding="utf-8"))
        befehle = {p["id"]: p["befehl"] for p in modell["pruefungen"]}
        for suite, muster in mt.MUSTER.items():
            self.assertEqual(befehle[suite][-1], muster)


def probe_repo(wurzel):
    """Legt unter wurzel/repo das Probe-Repo mit einem Commit an; Rückgabe: Pfad des Repos."""
    repo = wurzel / "repo"
    (repo / "plattformen" / "tests").mkdir(parents=True)
    (repo / "bootstrap" / "tests").mkdir(parents=True)
    for name in ("parallel_suite.py", "kern.py"):
        (repo / "plattformen" / name).write_text((PLATTFORMEN / name).read_text(encoding="utf-8"), encoding="utf-8")
    (repo / "plattformen" / "tests" / "test_a.py").write_text(PROBE, encoding="utf-8")
    (repo / "plattformen" / "tests" / "test_b.py").write_text(ZULETZT, encoding="utf-8")
    (repo / "plattformen" / "tests" / "test_k.py").write_text(ZULETZT.replace("Ende", "Zwei"), encoding="utf-8")
    (repo / "bootstrap" / "tests" / "test_boot.py").write_text(ZULETZT.replace("Ende", "Boot"), encoding="utf-8")
    umgebung = {**os.environ, "HOME": str(wurzel), "GIT_CONFIG_NOSYSTEM": "1", "GIT_AUTHOR_NAME": "probe", "GIT_AUTHOR_EMAIL": "probe@example.invalid",
                "GIT_COMMITTER_NAME": "probe", "GIT_COMMITTER_EMAIL": "probe@example.invalid"}
    for teile in (["init", "-q"], ["add", "-A"], ["commit", "-q", "-m", "probe"]):
        subprocess.run(["git", "-C", str(repo), *teile], check=True, env=umgebung, capture_output=True)
    return repo


class ProbeRepo(unittest.TestCase):
    def test_alle_vier_suiten(self):
        with tempfile.TemporaryDirectory() as roh:
            wurzel = Path(roh).resolve()
            repo = probe_repo(wurzel)
            # U14c (Runde 1, high): Das Hilfsmittel legt sein Temp (testzeiten-*) mit tempfile an und lässt es für den Menschen liegen. Hier liegt es im
            # Temp des Tests; ohne TMPDIR fiele es auf den Arbeitsordner zurück (unter ./test plattformen/tests) und käme in den Commit.
            vorher = testzeiten_reste()
            lauf = subprocess.run([sys.executable, "-B", str(PLATTFORMEN / "messung_testzeiten.py"), "--firma", str(wurzel), "--repo", str(repo),
                                   "--commit", "HEAD", "--quelle", "AS-0", "--aus", str(wurzel / "aus"), "--zeitlimit", "120",
                                   "--selbsttest-ohne-sandbox"], capture_output=True, text=True, timeout=300, env={**os.environ, "TMPDIR": str(wurzel)})
            self.assertEqual(lauf.returncode, 0, lauf.stdout + lauf.stderr)
            self.assertEqual(testzeiten_reste(), vorher, "kein Rest außerhalb des Temps des Tests")
            self.assertEqual(len(list((wurzel / "aus").glob("testzeiten-*"))), 1)  # U6c: Export unter --aus
            text = (wurzel / "aus" / "testzeiten.tsv").read_text(encoding="utf-8")

        zeilen = zeilen_von(text)
        self.assertIn("# quelle: Außenschritt AS-0", text)
        self.assertEqual({s for s, _ in zeilen}, set(mt.SUITEN), text)
        a = zeilen["org-plattform", "plattformen/tests/test_a.py::Mit::test_a"]
        self.assertGreaterEqual(float(a["setup_s"]), 0.05, text)
        self.assertGreaterEqual(float(a["zeit_s"]), 0.07, text)
        b = zeilen["org-plattform", "plattformen/tests/test_a.py::Mit::test_b"]
        self.assertGreaterEqual(float(b["setup_s"]), 0.05, text)
        self.assertGreaterEqual(float(b["zeit_s"]), 0.2, text)  # die innere Suite (setUp 0,2 s) lief im Test
        # Das setUp der inneren Suite (100 Takte) überschreibt das des äußeren Tests (1 Takt) nicht und zählt nicht dazu.
        f = zeilen["org-plattform", "plattformen/tests/test_a.py::Taktuhr::test_f"]
        self.assertEqual((f["setup_s"], f["zeit_s"]), ("1.0000", "101.0000"), text)
        fp = zeilen["org-plattform-pytest", "plattformen/tests/test_a.py::Taktuhr::test_f"]
        self.assertEqual(fp["setup_s"], "1.0000", text)  # zeit_s misst pytest selbst
        c = zeilen["org-plattform", "plattformen/tests/test_a.py::Mit::test_c"]
        self.assertEqual((c["ergebnis"], c["setup_s"]), ("skip", mt.OHNE_WERT), text)
        d = zeilen["org-plattform", "plattformen/tests/test_a.py::Klasse::test_d"]
        self.assertEqual((d["zeit_s"], d["setup_s"]), (mt.OHNE_WERT, mt.OHNE_WERT), text)
        self.assertIn("# außerhalb eines Testfalls, org-plattform: setUpClass", text)
        self.assertIn(("org-plattform", "plattformen/tests/test_b.py::Ende::test_e"), zeilen)
        self.assertIn(("org-plattform-2", "plattformen/tests/test_k.py::Zwei::test_e"), zeilen)
        self.assertIn(("org-bootstrap", "bootstrap/tests/test_boot.py::Boot::test_e"), zeilen)
        p = zeilen["org-plattform-pytest", "plattformen/tests/test_a.py::Mit::test_a"]
        self.assertGreaterEqual(float(p["setup_s"]), 0.05, text)
        self.assertGreaterEqual(float(p["zeit_s"]), 0.07, text)
        self.assertEqual(sum(1 for s, _ in zeilen if s == "org-plattform-pytest"), 8, text)  # test_a: a, b, c, innen, d, f; test_b; test_k
        self.assertNotIn("in diesem Aufruf nicht", text)

    def test_s5_negativ_messung_laesst_nichts_im_temp_oder_aktuellen_verzeichnis(self):
        """U6c, Nachbesserung Runde 2: Der Export des Commits und die Ausgaben der Läufe liegen unter --aus. Vorher lagen sie im Temp des
        Aufrufers und, ohne nutzbares Temp, im aktuellen Verzeichnis (so kamen Kopien von kern.py in den Arbeitsbaum)."""
        with tempfile.TemporaryDirectory() as roh:
            wurzel = Path(roh).resolve()
            repo = probe_repo(wurzel)
            fremd_temp, aufruf, aus = wurzel / "temp_des_aufrufers", wurzel / "aufruf", wurzel / "aus"
            fremd_temp.mkdir()
            aufruf.mkdir()
            umgebung = {**os.environ, "TMPDIR": str(fremd_temp), "TEMP": str(fremd_temp), "TMP": str(fremd_temp)}
            lauf = subprocess.run([sys.executable, "-B", str(PLATTFORMEN / "messung_testzeiten.py"), "--firma", str(wurzel), "--repo", str(repo),
                                   "--commit", "HEAD", "--quelle", "AS-0", "--aus", str(aus), "--zeitlimit", "120", "--suite", "org-bootstrap",
                                   "--selbsttest-ohne-sandbox"], capture_output=True, text=True, timeout=300, cwd=aufruf, env=umgebung)
            self.assertEqual(lauf.returncode, 0, lauf.stdout + lauf.stderr)
            self.assertEqual(sorted(p.name for p in fremd_temp.iterdir()), [], "nichts im Temp des Aufrufers")
            self.assertEqual(sorted(p.name for p in aufruf.iterdir()), [], "nichts im aktuellen Verzeichnis")
            export = [p for p in aus.iterdir() if p.is_dir() and p.name.startswith("testzeiten-")]
            self.assertEqual(len(export), 1, sorted(p.name for p in aus.iterdir()))
            self.assertTrue((export[0] / "org-bootstrap" / "baum" / "bootstrap" / "tests" / "test_boot.py").is_file())
            self.assertIn(str(export[0]), lauf.stdout)  # die Meldung nennt den Ort der Ausgaben
            self.assertTrue((aus / "testzeiten.tsv").is_file())

    def test_s5_negativ_rueckfall_auf_den_testordner_legt_dort_keinen_ordner_an(self):
        """U6c, Nachbesserung (blinde Prüfung an 784282d5): der Auslöser der Testreste selbst. Ohne nutzbares Temp fällt `tempfile` auf das
        aktuelle Verzeichnis zurück; beim Testlauf war das `plattformen/tests` dieses Repos. Nachgestellt mit TMPDIR, TEMP und TMP auf genau
        diesem Ordner als aktuellem Verzeichnis (das ist der Ort, den `tempfile.gettempdir` im Rückfall wählt). Nach dem Lauf liegt dort kein
        neuer Eintrag. Am alten Stand (mkdtemp ohne dir) entstand dort ein Ordner `testzeiten-*`; der Test räumt ihn dann weg und ist rot."""
        testordner = PLATTFORMEN / "tests"
        vorher = {p.name for p in testordner.iterdir()}
        neu = set()
        try:
            with tempfile.TemporaryDirectory() as roh:
                wurzel = Path(roh).resolve()
                repo = probe_repo(wurzel)
                umgebung = {**os.environ, "TMPDIR": str(testordner), "TEMP": str(testordner), "TMP": str(testordner)}
                lauf = subprocess.run([sys.executable, "-B", str(PLATTFORMEN / "messung_testzeiten.py"), "--firma", str(wurzel), "--repo", str(repo),
                                       "--commit", "HEAD", "--quelle", "AS-0", "--aus", str(wurzel / "aus"), "--zeitlimit", "120",
                                       "--suite", "org-bootstrap", "--selbsttest-ohne-sandbox"],
                                      capture_output=True, text=True, timeout=300, cwd=testordner, env=umgebung)
                neu = {p.name for p in testordner.iterdir()} - vorher
                self.assertEqual(lauf.returncode, 0, lauf.stdout + lauf.stderr)
                self.assertEqual(sorted(neu), [], "kein neuer Eintrag in plattformen/tests nach dem Lauf")
                self.assertTrue((wurzel / "aus" / "testzeiten.tsv").is_file())
        finally:
            for name in neu:  # nur was dieser Lauf angelegt hat, damit ein roter Lauf keine Reste hinterlässt
                pfad = testordner / name
                if pfad.is_dir() and not pfad.is_symlink():
                    shutil.rmtree(pfad, ignore_errors=True)
                else:
                    pfad.unlink(missing_ok=True)


REPO = PLATTFORMEN.parent
# Ordner, in denen Testläufe arbeiten (aktuelles Verzeichnis der Suiten und ihr Elternordner) und die Wurzel des Repos.
ARBEITSORTE = ("plattformen/tests", "bootstrap/tests", "plattformen", "bootstrap", ".")
# Namen, die Testreste tragen: Export von messung_testzeiten.py (`testzeiten-*`) und der Standardname von tempfile (`tmp*`).
RESTE = ("testzeiten-", "tmp")


def testreste(wurzel):
    """Ordner mit dem Namen eines Testrests an den Arbeitsorten unter wurzel, als Pfade relativ zu wurzel."""
    return sorted(f"{ort}/{p.name}" for ort in ARBEITSORTE if (wurzel / ort).is_dir()
                  for p in (wurzel / ort).iterdir() if p.is_dir() and p.name.startswith(RESTE))


class Arbeitsbaum(unittest.TestCase):
    def test_s5_negativ_kein_unversionierter_ordner_im_baum(self):
        """U6c, Nachbesserung (Hinweis des Architekten 11.12. 13:12, Punkt 3, und 13:45): Im Baum liegt kein Ordner, den ein Testlauf anlegt.
        Immer: kein Ordner `testzeiten-*` oder `tmp*` an den Arbeitsorten der Suiten. Ist der Baum ein git-Arbeitsbaum, dazu: kein nicht
        versionierter Ordner unter plattformen/tests und bootstrap/tests (`git status --porcelain`, Zeilen `?? …/`). Am Stand 8f38c238 rot
        (`plattformen/tests/testzeiten-cr6py7gf/`, `testzeiten-4z973ipe/`)."""
        self.assertEqual(testreste(REPO), [], "Testreste im Baum")
        wurzel = subprocess.run(["git", "-C", str(REPO), "rev-parse", "--show-toplevel"], capture_output=True, text=True)
        if wurzel.returncode != 0 or Path(wurzel.stdout.strip()).resolve() != REPO.resolve():
            return  # kein git-Arbeitsbaum (etwa ein Export): nur die Prüfung oben
        status = subprocess.run(["git", "-C", str(REPO), "status", "--porcelain", "--untracked-files=normal", "--", "plattformen/tests",
                                 "bootstrap/tests"], capture_output=True, text=True, check=True)
        ordner = sorted(z[3:] for z in status.stdout.splitlines() if z.startswith("?? ") and z.endswith("/"))
        self.assertEqual(ordner, [], "nicht versionierte Ordner im Baum")

    def test_s5_negativ_pruefung_findet_reste(self):
        """Gegenprobe der Prüfung oben an einem eigenen Baum: `testzeiten-*` und `tmp*` werden an jedem Arbeitsort gefunden, gewöhnliche
        Ordner, Dateien und Ordner außerhalb der Arbeitsorte nicht."""
        with tempfile.TemporaryDirectory() as roh:
            wurzel = Path(roh)
            for teil in ("plattformen/tests/testzeiten-abc", "plattformen/tests/daten_k10", "bootstrap/tests/tmpx1y2", "tmpwurzel",
                         "plattformen/messungen", "model/tmpanders"):
                (wurzel / teil).mkdir(parents=True)
            (wurzel / "plattformen" / "tests" / "tmp_datei").write_text("", encoding="utf-8")
            self.assertEqual(testreste(wurzel), ["./tmpwurzel", "bootstrap/tests/tmpx1y2", "plattformen/tests/testzeiten-abc"])


if __name__ == "__main__":
    unittest.main()
