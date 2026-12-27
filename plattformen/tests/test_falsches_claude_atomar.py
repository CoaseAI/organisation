"""S-1605: Das falsche claude schreibt seine Aufrufdateien atomar. Der Test hält das Skript ohne Zufall mitten in jedem Schreiben an und liest dann."""
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

import falsches_claude

# Läuft statt des Skripts: Jedes Path.write_text schreibt die erste Hälfte, meldet `halb-<n>` und schreibt den Rest erst, wenn `weiter-<n>` da ist.
# Die Fristen begrenzen nur das Warten; laufen sie ab, endet der Test mit Fehler.
HALTEN = """
import pathlib, runpy, sys, time
skript, marken = sys.argv[1], pathlib.Path(sys.argv[2])
zahl = [0]
def geteilt(pfad, text, *args, **kwargs):
    zahl[0] += 1
    with open(pfad, "w", encoding="utf-8") as datei:
        datei.write(text[:len(text) // 2])
        datei.flush()
        (marken / f"halb-{zahl[0]}").touch()
        schluss = time.monotonic() + 30
        while not (marken / f"weiter-{zahl[0]}").exists():
            if time.monotonic() >= schluss:
                sys.exit(4)
            time.sleep(0.01)
        datei.write(text[len(text) // 2:])
    return len(text)
pathlib.Path.write_text = geteilt
sys.argv = [skript, *sys.argv[3:]]
runpy.run_path(skript, run_name="__main__")
"""
ARGUMENTE = ["--agent", "probe"]


class AtomaresSchreiben(unittest.TestCase):
    def setUp(self):
        self.claude = falsches_claude.FalschesClaude()
        self.addCleanup(self.claude.schliessen)
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.marken = Path(temp.name)

    def starten(self):
        prozess = subprocess.Popen([sys.executable, "-c", HALTEN, str(self.claude.ordner / "claude"), str(self.marken), *ARGUMENTE],
                                   stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        self.addCleanup(prozess.communicate)
        self.addCleanup(prozess.kill)
        return prozess

    def warten_auf_halb(self, prozess, nummer):
        schluss = time.monotonic() + 30
        while not (self.marken / f"halb-{nummer}").exists():
            self.assertIsNone(prozess.poll(), "Das Skript endete, ohne zum Teil zu schreiben")
            self.assertLess(time.monotonic(), schluss, "Das Skript schreibt nicht")
            time.sleep(0.01)

    def weiter(self, nummer):
        (self.marken / f"weiter-{nummer}").touch()

    def beenden(self, prozess):
        _, fehler = prozess.communicate(timeout=30)
        self.assertEqual(prozess.returncode, 0, fehler.decode())

    def test_lesen_waehrend_des_schreibens(self):
        prozess = self.starten()
        self.warten_auf_halb(prozess, 1)
        self.assertEqual(len(list((self.claude.ordner / "aufrufe").iterdir())), 1, "eine Datei ist zum Teil geschrieben")
        self.assertEqual(self.claude.aufrufe(), [])
        self.weiter(1)
        self.beenden(prozess)
        aufrufe = self.claude.aufrufe()
        self.assertEqual([a["argv"] for a in aufrufe], [ARGUMENTE])
        self.assertEqual(aufrufe[0]["pid"], prozess.pid)
        self.assertEqual([p.suffix for p in (self.claude.ordner / "aufrufe").iterdir()], [".json"], "keine vorläufige Datei bleibt zurück")

    def test_lesen_waehrend_das_ende_geschrieben_wird(self):
        self.claude.verhalten(schlafen=0.01)
        prozess = self.starten()
        self.warten_auf_halb(prozess, 1)
        self.assertEqual((self.claude.aufrufe(), self.claude.enden()), ([], []))
        self.weiter(1)
        self.warten_auf_halb(prozess, 2)
        self.assertEqual([a["argv"] for a in self.claude.aufrufe()], [ARGUMENTE])
        self.assertEqual(self.claude.enden(), [])
        self.weiter(2)
        self.beenden(prozess)
        enden = self.claude.enden()
        self.assertEqual(len(enden), 1)
        self.assertEqual(sorted(enden[0]), ["ende", "start"])


if __name__ == "__main__":
    unittest.main()
