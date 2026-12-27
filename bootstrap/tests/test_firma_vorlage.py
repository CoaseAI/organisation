"""S-682: Die Testhilfe erzeugt eine Firma je Klasse nur einmal (`BootstrapTest.firma_vorlage`) und stellt sie je Test am selben Pfad wieder her
(`FirmaVorlage.frisch`). Geprüft wird die Hilfe selbst an einem kleinen Ordner von Hand, ohne `spawn`: Nach jedem Wiederherstellen ist der Stand gleich dem
nach dem Erzeugen, gleich was der Test davor geändert oder zerstört hat. Darauf beruht, dass kein Test von der Reihenfolge abhängt."""
import hashlib
import os
import shutil
import subprocess
import tempfile
import types
import unittest
from pathlib import Path

from bootstrap_hilfe import BootstrapTest, FirmaVorlage


def _bild(wurzel):
    """Jeder Eintrag unter `wurzel` mit Art, Inhalt, Rechten und Änderungszeit (Dateien) oder Ziel (Verknüpfungen)."""
    bild = {}
    for pfad in sorted(wurzel.rglob("*")):
        name = pfad.relative_to(wurzel).as_posix()
        if pfad.is_symlink():
            bild[name] = ("verknuepfung", os.readlink(pfad))
        elif pfad.is_file():
            werte = pfad.stat()
            bild[name] = ("datei", hashlib.sha256(pfad.read_bytes()).hexdigest(), werte.st_mode, werte.st_mtime_ns)
        else:
            bild[name] = ("ordner", pfad.stat().st_mode)
    return bild


class Wiederherstellen(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="vorlage-test-")
        self.addCleanup(temp.cleanup)
        self.wurzel = Path(temp.name).resolve()
        self.firma = self.wurzel / "firma-1"
        (self.firma / "laufzeit" / "overlay").mkdir(parents=True)
        (self.firma / "geruest" / "model").mkdir(parents=True)
        (self.firma / "laufzeit" / "nachweis.jsonl").write_text('{"seq": 1}\n', encoding="utf-8")
        (self.firma / "geruest" / "model" / "a.yaml").write_text("a: 1\n", encoding="utf-8")
        (self.firma / ".mcp.json").write_text(f'{{"ort": "{self.firma}"}}\n', encoding="utf-8")
        wrapper = self.firma / "firma"
        wrapper.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
        wrapper.chmod(0o755)
        (self.firma / "zeiger").symlink_to("laufzeit/nachweis.jsonl")
        (self.firma / "ins-leere").symlink_to("gibt-es-nicht")
        os.utime(self.firma / "laufzeit" / "nachweis.jsonl", ns=(1_600_000_000_000_000_000, 1_600_000_000_000_000_000))
        self.erwartet = _bild(self.firma)
        self.vorlage = FirmaVorlage(self.firma)

    def _zerstoeren(self):
        shutil.rmtree(self.firma / "geruest" / "model")
        (self.firma / "firma").unlink()
        (self.firma / "zeiger").unlink()
        (self.firma / "laufzeit" / "nachweis.jsonl").write_text("gefaelscht\n", encoding="utf-8")
        (self.firma / "laufzeit" / "overlay" / "neu.json").write_text("{}", encoding="utf-8")
        (self.firma / ".mcp.json").chmod(0o600)

    def test_anlegen_legt_die_firma_beiseite(self):
        self.assertFalse(self.firma.exists(), "bis zum ersten frisch() gibt es die Firma nicht")
        self.assertEqual(_bild(self.vorlage.vorlage), self.erwartet)
        self.assertEqual(self.vorlage.vorlage.parent, self.firma.parent)

    def test_frisch_liefert_denselben_pfad_mit_dem_stand_der_vorlage(self):
        self.assertEqual(self.vorlage.frisch(), self.firma)
        self.assertEqual(_bild(self.firma), self.erwartet)
        self.assertIn(str(self.firma), (self.firma / ".mcp.json").read_text(encoding="utf-8"), "absolute Pfade in der Firma zeigen weiter auf sie")
        self.assertTrue(os.access(self.firma / "firma", os.X_OK))
        self.assertEqual(subprocess.run([str(self.firma / "firma")]).returncode, 0)

    def test_nach_zerstoerung_wieder_der_stand_der_vorlage(self):
        for runde in range(3):
            with self.subTest(runde=runde):
                self.vorlage.frisch()
                self._zerstoeren()
                self.assertNotEqual(_bild(self.firma), self.erwartet)
                self.assertEqual(_bild(self.vorlage.frisch()), self.erwartet)

    def test_aenderungen_an_der_firma_erreichen_die_vorlage_nicht(self):
        self.vorlage.frisch()
        self._zerstoeren()
        self.assertEqual(_bild(self.vorlage.vorlage), self.erwartet)

    def test_fehlende_oder_durch_datei_ersetzte_firma(self):
        self.vorlage.frisch()
        shutil.rmtree(self.firma)
        self.assertEqual(_bild(self.vorlage.frisch()), self.erwartet)
        shutil.rmtree(self.firma)
        self.firma.write_text("x", encoding="utf-8")
        self.assertEqual(_bild(self.vorlage.frisch()), self.erwartet)
        shutil.rmtree(self.firma)
        self.firma.symlink_to(self.vorlage.vorlage)
        self.assertEqual(_bild(self.vorlage.frisch()), self.erwartet)
        self.assertFalse(self.firma.is_symlink())
        self.assertEqual(_bild(self.vorlage.vorlage), self.erwartet, "eine Verknüpfung auf die Vorlage wird entfernt, nicht verfolgt")


class EinSpawnJeKlasse(unittest.TestCase):
    """`BootstrapTest.firma_vorlage` ruft `spawn` genau einmal; `frisch()` ruft es nie. Die Werkbank ist hier ersetzt, `spawn` selbst prüft test_spawn.py."""

    def _klasse(self, code):
        temp = tempfile.TemporaryDirectory(prefix="vorlage-test-")
        self.addCleanup(temp.cleanup)
        wurzel = Path(temp.name).resolve()
        aufrufe = []

        def spawn(ziel):
            aufrufe.append(ziel)
            if code == 0:
                ziel.mkdir()
                (ziel / "firma").write_text("x", encoding="utf-8")
            return subprocess.CompletedProcess([], code, "aus", "fehler")

        class Probe(BootstrapTest):
            bank = types.SimpleNamespace(neues_ziel=lambda name="firma": wurzel / f"{name}-1", spawn=spawn)

        return Probe, aufrufe, wurzel

    def test_ein_spawn_und_danach_nur_kopien(self):
        probe, aufrufe, wurzel = self._klasse(0)
        vorlage = probe.firma_vorlage("erste")
        self.assertEqual(aufrufe, [wurzel / "erste-1"])
        for _ in range(3):
            firma = vorlage.frisch()
            self.assertEqual((firma, (firma / "firma").read_text(encoding="utf-8")), (wurzel / "erste-1", "x"))
            (firma / "firma").unlink()
        self.assertEqual(len(aufrufe), 1)

    def test_roter_spawn_bricht_ab(self):
        probe, aufrufe, _ = self._klasse(2)
        with self.assertRaises(AssertionError) as fehler:
            probe.firma_vorlage()
        self.assertIn("fehler", str(fehler.exception))
        self.assertEqual(len(aufrufe), 1)


if __name__ == "__main__":
    unittest.main()
