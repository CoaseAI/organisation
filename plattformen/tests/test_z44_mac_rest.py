"""S-875 (Z44): Unter linux und wsl liest kein Code Mac-Pfade (/opt/homebrew, sandbox-exec)."""
import unittest
from unittest import mock

from hilfe import PLATTFORMEN_ORDNER

import fern_lauf
import prueflauf
import pruefumgebung

linux_pruefort = fern_lauf.linux_skript()

MAC_PFAD = "/opt/homebrew"


class MacPfade(unittest.TestCase):
    def test_pfad_ohne_homebrew(self):
        for modul in (prueflauf, pruefumgebung, linux_pruefort):
            with self.subTest(modul.__name__):
                self.assertNotIn(MAC_PFAD, modul.PFAD)
        self.assertEqual(prueflauf.PFAD, pruefumgebung.PFAD)
        self.assertEqual(linux_pruefort.PFAD, pruefumgebung.PFAD)

    def test_kein_code_nennt_homebrew(self):
        """Kein Python-Code der Plattformen (ohne Tests) nennt den Mac-Pfad."""
        funde = []
        for datei in PLATTFORMEN_ORDNER.rglob("*.py"):
            if "tests" in datei.parts or "linux_tests" in datei.parts:
                continue
            if MAC_PFAD in datei.read_text(encoding="utf-8", errors="replace"):
                funde.append(str(datei.relative_to(PLATTFORMEN_ORDNER)))
        self.assertEqual(funde, [])

    def test_sandbox_art_unter_linux_nie_seatbelt(self):
        for system in ("Linux",):
            with mock.patch("platform.system", return_value=system), mock.patch("shutil.which", return_value=None), \
                    mock.patch("os.access", return_value=True):
                self.assertIsNone(prueflauf.sandbox_art())
            with mock.patch("platform.system", return_value=system), mock.patch("shutil.which", return_value="/usr/bin/bwrap"):
                self.assertEqual(prueflauf.sandbox_art(), "bwrap")


if __name__ == "__main__":
    unittest.main()
