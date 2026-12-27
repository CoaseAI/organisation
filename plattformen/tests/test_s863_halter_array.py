"""S-863: halter.ps1 unter Windows PowerShell 5.1 mit Set-StrictMode 3.

Get-Halter entpackt sein Array bei der Ausgabe: kein Halter ergibt $null, einer ein Einzelobjekt. `.Count` darauf scheitert unter StrictMode 3
(Exit 1, Start-Process nie erreicht). k1/k2: Jede .Count-Stelle steht in Array-Form `@(...).Count`, Zeile 93 als `if (@(Get-Halter).Count -eq 0)`;
damit zählen Fall 0 Halter (null -> @() -> 0) und Fall 1 Halter (Objekt -> @(obj) -> 1).
Nachweis auf echtem Windows 5.1: Außenschritt (k3, Architekt)."""
import re
import unittest
from pathlib import Path

HALTER = Path(__file__).resolve().parents[2] / 'operator' / 'werkzeuge' / 'wsl' / 'halter.ps1'


def _zeilen():
    return HALTER.read_text(encoding='utf-8').splitlines()


class HalterArrayForm(unittest.TestCase):
    def test_entscheidungszeile_in_array_form(self):
        self.assertIn('    if (@(Get-Halter).Count -eq 0) {', _zeilen())

    def test_jede_count_stelle_in_array_form(self):
        # Fall 0 und Fall 1 Halter: Vor jedem .Count steht die schliessende Klammer eines @(...)-Ausdrucks.
        stellen = 0
        for nr, zeile in enumerate(_zeilen(), 1):
            code = zeile.split('#', 1)[0]
            for treffer in re.finditer(r'\.Count\b', code):
                stellen += 1
                davor = code[:treffer.start()]
                self.assertTrue(davor.endswith(')'), f'Zeile {nr}: .Count ohne Klammer davor')
                tiefe, start = 0, None
                for i in range(len(davor) - 1, -1, -1):
                    if davor[i] == ')':
                        tiefe += 1
                    elif davor[i] == '(':
                        tiefe -= 1
                        if tiefe == 0:
                            start = i
                            break
                self.assertIsNotNone(start, f'Zeile {nr}: Klammer unausgeglichen')
                self.assertTrue(start >= 1 and davor[start - 1] == '@', f'Zeile {nr}: .Count nicht in Array-Form @(...)')
        self.assertGreaterEqual(stellen, 1)

    def test_strictmode_bleibt(self):
        self.assertIn('Set-StrictMode -Version 3', _zeilen())


if __name__ == '__main__':
    unittest.main()
