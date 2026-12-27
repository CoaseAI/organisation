"""S-791 (F-217, Wort Gruender 09.12.): Grenzen im Container nach der Prozesszahl.

k1: Der Sammler im Container begrenzt die Threads je Prozess (git `pack.threads=1`, `PYTHON_CPU_COUNT` = Kerne // Prozesszahl, damit das Kern-Budget nach
der Prozesszahl rechnet statt nach allen Kernen); `--pids-limit` wächst mit der Prozesszahl (1024 je Prozess, Obergrenze 16384, nie ohne Grenze), am Mac und
am Messrechner gleich; im Modell `parallel: 4` für rechner-beispiel-2 und `parallel: 8` für rechner-beispiel-3.
k2 (Eintrag 088): Die Härtung des Aufrufs bleibt unverändert.
Der echte Container läuft hier nicht (kein Docker in der Prüfumgebung); der Sammler läuft als echter Prozess. Ohne PyYAML ist der Test rot, nicht übersprungen."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import yaml

from hilfe import PLATTFORMEN_ORDNER  # setzt sys.path auf plattformen/; muss vor container_lauf stehen

import container_lauf
import fern_lauf

from test_container_lauf import BEFEHL, DIGEST, modell

skript = fern_lauf.pruefskript().messrechner
PYTHON_BEFEHL = [sys.executable, "-m", "unittest", "discover", "-s", "tests"]
NAME = "coase-mess-0123456789abcdef"
HAERTUNG = (["--network", "none"], ["--read-only"], ["--cap-drop", "ALL"], ["--security-opt", "no-new-privileges"], ["--user", "65534:65534"], ["--init"],
            ["--rm"], ["--pull", "never"])
# Der Test im Kindprozess schreibt, was er sieht, in den Ordner aus GRENZEN_ZIEL (erbt der Sammler aus der Umgebung).
SICHT = ("import json, os, subprocess, sys, unittest\n\n\nclass T(unittest.TestCase):\n    def test_sicht(self):\n"
         "        git = subprocess.run(['git', 'config', '--get', 'pack.threads'], capture_output=True, text=True, cwd=os.environ['TMPDIR'],\n"
         "                             stdin=subprocess.DEVNULL)\n"
         "        with open(os.path.join(os.environ['GRENZEN_ZIEL'], str(os.getpid())), 'w', encoding='utf-8') as f:\n"
         "            json.dump({'python_cpu_count': os.environ.get('PYTHON_CPU_COUNT'), 'cpu_count': os.cpu_count(), 'pack_threads': git.stdout.strip(),\n"
         "                       'version': list(sys.version_info[:2]),\n"
         "                       'gitconfig': open(os.path.join(os.environ['HOME'], '.gitconfig'), encoding='utf-8').read()}, f)\n")


def kerne():
    try:
        return len(os.sched_getaffinity(0))
    except AttributeError:
        return os.cpu_count() or 1


def aufruf(parallel):
    befehl = container_lauf.container_befehl(BEFEHL, parallel)
    return befehl, container_lauf.aufruf({"digest": DIGEST}, "/x/coase-messraum/q", "/x/coase-messraum/e", befehl, 60, NAME)


def option(argv, name):
    return argv[argv.index(name) + 1]


class ThreadGrenze(unittest.TestCase):
    """k1: Threads je Prozess im Container, gemessen im echten Lauf des Sammlers."""

    def sicht(self, prozesse):
        ordner = tempfile.TemporaryDirectory()
        self.addCleanup(ordner.cleanup)
        wurzel = Path(ordner.name) / "repo"
        ziel = Path(ordner.name) / "sicht"
        ziel.mkdir()
        (wurzel / "model" / "abschnitte").mkdir(parents=True)
        (wurzel / "tests").mkdir()
        (wurzel / "model" / "abschnitte" / "macos_tests.yaml").write_text(yaml.safe_dump({"macos_tests": []}), encoding="utf-8")
        for name in ("test_a.py", "test_b.py"):
            (wurzel / "tests" / name).write_text(SICHT, encoding="utf-8")
        umgebung = {**os.environ, "GRENZEN_ZIEL": str(ziel)}
        fertig = subprocess.run(container_lauf.container_befehl(PYTHON_BEFEHL, prozesse), cwd=wurzel, env=umgebung, capture_output=True, text=True,
                                stdin=subprocess.DEVNULL, timeout=120)
        self.assertEqual(fertig.returncode, 0, fertig.stderr)
        self.assertIn("Ran 2 tests", fertig.stderr)
        sichten = [json.loads(p.read_text(encoding="utf-8")) for p in sorted(ziel.iterdir())]
        self.assertEqual(len(sichten), 2)
        return sichten

    def test_git_packt_mit_einem_thread_je_prozess(self):
        for s in self.sicht(2):
            self.assertEqual(s["pack_threads"], "1")
            self.assertIn("threads = 1", s["gitconfig"])

    def test_kernbudget_nach_der_prozesszahl_statt_nach_cpu_count(self):
        soll = str(max(1, kerne() // 2))
        for s in self.sicht(2):
            self.assertEqual(s["python_cpu_count"], soll)
            if tuple(s["version"]) >= (3, 13):  # PYTHON_CPU_COUNT wirkt ab 3.13 (Image: 3.14); davor bleibt die Umgebung der Beleg
                self.assertEqual(s["cpu_count"], int(soll))

    def test_viele_prozesse_bekommen_mindestens_einen_kern(self):
        for s in self.sicht(64):
            self.assertGreaterEqual(int(s["python_cpu_count"]), 1)
            self.assertEqual(s["python_cpu_count"], str(max(1, kerne() // 64)))


class PidGrenze(unittest.TestCase):
    """k1: `--pids-limit` nach der Prozesszahl, mit Obergrenze, nie ohne Grenze; k2: Härtung unverändert."""

    def test_grenze_waechst_mit_der_prozesszahl(self):
        for parallel, soll in ((1, 1024), (2, 2048), (4, 4096), (8, 8192), (16, 16384)):
            with self.subTest(parallel=parallel):
                befehl, argv = aufruf(parallel)
                self.assertEqual(container_lauf.pids_grenze(befehl), soll)
                self.assertEqual(option(argv, "--pids-limit"), str(soll))

    def test_obergrenze_im_code(self):
        self.assertEqual((container_lauf.PIDS_JE_PROZESS, container_lauf.PIDS_MAX), (1024, 16384))
        for parallel in (17, 32, 64, "default"):
            with self.subTest(parallel=parallel):
                befehl, argv = aufruf(parallel)
                self.assertEqual(option(argv, "--pids-limit"), "16384")

    def test_nie_ohne_grenze(self):
        for befehl in (BEFEHL, ["python3"], [], ["x", "--prozesse"], ["x", "--prozesse", "0"], ["x", "--prozesse", "abc"], ["x", "--prozesse", "99999"]):
            with self.subTest(befehl=befehl):
                grenze = container_lauf.pids_grenze(befehl)
                self.assertTrue(1024 <= grenze <= container_lauf.PIDS_MAX)
                self.assertEqual(grenze, skript.pids_grenze(befehl))

    def test_messrechner_rechnet_gleich(self):
        self.assertEqual((skript.PIDS_JE_PROZESS, skript.PIDS_MAX), (container_lauf.PIDS_JE_PROZESS, container_lauf.PIDS_MAX))
        for parallel in (1, 4, 8, 16, 64, "default"):
            with self.subTest(parallel=parallel):
                befehl, mac = aufruf(parallel)
                fern = skript.container_aufruf(DIGEST, "/x/coase-messraum/q", "/x/coase-messraum/e", befehl, 60, NAME)
                self.assertEqual(fern, [mac[0], *mac[3:]])
                container_lauf.aufruf_pruefen(fern)

    def test_haertung_bleibt_bei_jeder_prozesszahl(self):
        for parallel in (1, 8, "default"):
            befehl, argv = aufruf(parallel)
            for teil in HAERTUNG:
                with self.subTest(parallel=parallel, teil=teil):
                    i = argv.index(teil[0])
                    self.assertEqual(argv[i:i + len(teil)], teil)
            self.assertNotIn("--privileged", argv)
            self.assertNotIn("--cap-add", argv)
            container_lauf.aufruf_pruefen(argv)

    def test_aufruf_pruefen_weist_fehlende_oder_zu_hohe_grenze_ab(self):
        _, argv = aufruf(8)
        i = argv.index("--pids-limit")
        ohne = argv[:i] + argv[i + 2:]
        zu_hoch = [*argv[:i + 1], "16385", *argv[i + 2:]]
        null = [*argv[:i + 1], "0", *argv[i + 2:]]
        unbegrenzt = [*argv[:i + 1], "-1", *argv[i + 2:]]
        doppelt = argv[:i] + ["--pids-limit", "99999"] + argv[i:]
        for schlecht in (ohne, zu_hoch, null, unbegrenzt, doppelt):
            with self.subTest(schlecht=schlecht), self.assertRaises(container_lauf.Abgewiesen) as fehler:
                container_lauf.aufruf_pruefen(schlecht)
            self.assertEqual(fehler.exception.daten.get("detail"), "pids_limit")


class ModellWerte(unittest.TestCase):
    """k1: Parallelität je Messrechner nach Gruenders Wort vom 09.12."""

    def test_parallel_4_fuer_mr1_und_8_fuer_mr2(self):
        eintraege = yaml.safe_load((PLATTFORMEN_ORDNER.parent / "model" / "abschnitte" / "messrechner.yaml").read_text(encoding="utf-8"))["messrechner"]
        werte = {e["kennung"]: e.get("parallel") for e in eintraege}
        self.assertEqual((werte.get("rechner-beispiel-2"), werte.get("rechner-beispiel-3")), (4, 8))
        m = {**modell(), "messrechner": eintraege}
        for kennung, soll in (("rechner-beispiel-2", 4096), ("rechner-beispiel-3", 8192)):
            with self.subTest(kennung=kennung):
                self.assertEqual(container_lauf.pids_grenze(container_lauf.befehl_fuer(m, BEFEHL, None, kennung)), soll)


if __name__ == "__main__":
    unittest.main()
