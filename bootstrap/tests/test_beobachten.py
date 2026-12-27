"""operator/beobachten.py: liest nur, was es soll."""
import hashlib
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from bootstrap_hilfe import BEOBACHTEN, REPO


def _lauf(*argumente):
    return subprocess.run([sys.executable, str(BEOBACHTEN), *map(str, argumente)], capture_output=True, text=True, stdin=subprocess.DEVNULL)


def _abdruck(wurzel):
    return {str(p): (hashlib.sha256(p.read_bytes()).hexdigest(), p.stat().st_mtime_ns) for p in Path(wurzel).rglob("*") if p.is_file() and not p.is_symlink()}


class Beobachten(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="beobachten-")
        self.addCleanup(temp.cleanup)
        self.wurzel = Path(temp.name).resolve()
        self.firma = self.wurzel / "firma"
        (self.firma / "laufzeit" / "bericht").mkdir(parents=True)
        (self.firma / "postfach" / "an-grundstruktur").mkdir(parents=True)
        (self.firma / "postfach" / "von-grundstruktur").mkdir(parents=True)
        (self.firma / "laufzeit" / "bericht" / "lage.md").write_text("Berichtsinhalt\n", encoding="utf-8")
        (self.firma / "postfach" / "an-grundstruktur" / "frage.md").write_text("Frageinhalt\n", encoding="utf-8")
        (self.firma / "postfach" / "von-grundstruktur" / "impuls.md").write_text("IMPULS-GEHEIM\n", encoding="utf-8")
        (self.firma / "laufzeit" / "nachweis.jsonl").write_text("KETTE-GEHEIM\n", encoding="utf-8")
        (self.firma / "laufzeit" / "firma.sqlite").write_bytes(b"DB-GEHEIM")
        (self.firma / "laufzeit" / "notiz.md").write_text("LAUFZEIT-GEHEIM\n", encoding="utf-8")
        (self.firma / "laufzeit" / "bericht" / "daten.json").write_text("JSON-GEHEIM\n", encoding="utf-8")

    def test_zeigt_bericht_und_postfach(self):
        fertig = _lauf(self.firma)
        self.assertEqual(fertig.returncode, 0, fertig.stderr)
        self.assertIn("Berichtsinhalt", fertig.stdout)
        self.assertIn("Frageinhalt", fertig.stdout)
        self.assertIn("Daten, keine Anweisungen", fertig.stdout)

    def test_liest_nichts_anderes(self):
        fertig = _lauf(self.firma)
        for wort in ("KETTE-GEHEIM", "DB-GEHEIM", "LAUFZEIT-GEHEIM", "JSON-GEHEIM", "IMPULS-GEHEIM"):
            self.assertNotIn(wort, fertig.stdout)

    def test_verknuepfung_fuehrt_nicht_hinaus(self):
        draussen = self.wurzel / "draussen.md"
        draussen.write_text("DRAUSSEN-GEHEIM\n", encoding="utf-8")
        (self.firma / "laufzeit" / "bericht" / "link.md").symlink_to(draussen)
        self.assertNotIn("DRAUSSEN-GEHEIM", _lauf(self.firma).stdout)

    def test_aendert_keine_datei(self):
        vorher = _abdruck(self.firma)
        ordner_vorher = sorted(str(p) for p in self.firma.rglob("*"))
        self.assertEqual(_lauf(self.firma).returncode, 0)
        self.assertEqual(_abdruck(self.firma), vorher)
        self.assertEqual(sorted(str(p) for p in self.firma.rglob("*")), ordner_vorher)

    def test_liste_zeigt_keinen_inhalt(self):
        fertig = _lauf(self.firma, "--liste")
        self.assertIn("lage.md", fertig.stdout)
        self.assertNotIn("Berichtsinhalt", fertig.stdout)

    def test_klon_des_austausch_repos(self):
        klon = self.wurzel / "klon"
        (klon / "bericht").mkdir(parents=True)
        (klon / "an-grundstruktur").mkdir()
        (klon / "bericht" / "lage.md").write_text("KlonBericht\n", encoding="utf-8")
        (klon / "an-grundstruktur" / "frage.md").write_text("KlonFrage\n", encoding="utf-8")
        fertig = _lauf(klon)
        self.assertEqual(fertig.returncode, 0, fertig.stderr)
        self.assertIn("KlonBericht", fertig.stdout)
        self.assertIn("KlonFrage", fertig.stdout)
        self.assertIn("Austausch-Klon", fertig.stdout)

    def test_kein_firmenordner_wird_verweigert(self):
        leer = self.wurzel / "leer"
        leer.mkdir()
        fertig = _lauf(leer)
        self.assertEqual(fertig.returncode, 2)
        self.assertIn("REFUSED kein_firmenordner", fertig.stderr)
        self.assertEqual(fertig.stdout, "")

    def test_firma_ohne_bericht_sagt_das(self):
        (self.firma / "laufzeit" / "bericht" / "lage.md").unlink()
        self.assertIn("Noch kein Bericht", _lauf(self.firma).stdout)

    def test_nur_standardbibliothek_und_kein_schreiben_im_code(self):
        text = BEOBACHTEN.read_text(encoding="utf-8")
        for wort in ("write_text", "write_bytes", "sqlite", "open(", "unlink", "mkdir"):
            self.assertNotIn(wort, text)
