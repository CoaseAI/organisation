"""S-861 (F-227): abholen.ps1 unter Windows PowerShell 5.1. Die Schleife über mehrere Archive darf den Parameter $Ziel nicht überschreiben
(PowerShell unterscheidet Groß- und Kleinschreibung bei Variablen nicht), und jeder Abbruch schreibt abholen_fehlgeschlagen mit Grund ins Log.

Ohne Windows: Das Skript wird gelesen und seine Schleife in Python nachgebildet. Die Messung auf echtem Windows 5.1 ist ein Außenschritt."""
import re
import unittest
from pathlib import Path

import hilfe  # noqa: F401  setzt sys.path auf plattformen/

REPO = Path(__file__).resolve().parents[2]
SKRIPT = REPO / "operator" / "werkzeuge" / "wsl" / "abholen.ps1"


def text():
    return SKRIPT.read_text(encoding="utf-8")


def schleife():
    t = text()
    anfang = t.index("foreach ($stand in Get-Staende $Quelle)")
    ende = t.index("$alle = @(Get-Staende $Ziel)")
    return t[anfang:ende]


class AbholenSchleifeTest(unittest.TestCase):
    def test_s861_keine_variable_ueberschattet_ziel_in_anderer_schreibweise(self):
        t = text().split("Set-StrictMode", 1)[1]  # nach dem param-Block, der den Parameter Ziel selbst deklariert
        # Alle Zuweisungen an Variablen; keine heißt (ohne Beachtung der Schreibweise) wie der Parameter Ziel.
        zuweisungen = re.findall(r"^\s*\$([A-Za-z_][A-Za-z0-9_]*)\s*=", t, flags=re.M)
        self.assertNotIn("ziel", [z.lower() for z in zuweisungen])
        # foreach-Variablen und Funktionsparameter ebenso.
        for name in re.findall(r"foreach\s*\(\s*\$([A-Za-z_]\w*)", t) + re.findall(r"\[string\]\$([A-Za-z_]\w*)", t):
            self.assertNotEqual(name.lower(), "ziel", name)

    def test_s861_schleife_mit_mehreren_archiven_baut_jeden_pfad_aus_dem_parameter(self):
        s = schleife()
        self.assertIn("$standZiel = Join-Path $Ziel $stand.Name", s)
        # Nachbildung: Mit dem Fehler hängt jeder Stand am Pfad des vorigen, mit dem Fix liegt jeder direkt unter dem Ziel.
        ziel = "D:\\Sicherung"
        staende = ["firma-20261215T030000Z.tar.gz", "firma-20261216T030000Z.tar.gz", "firma-20261217T030000Z.tar.gz"]
        pfade = [ziel + "\\" + name for name in staende]  # Join-Path $Ziel $stand.Name, $Ziel bleibt unverändert
        self.assertEqual(len(set(pfade)), 3)
        for pfad in pfade:
            self.assertEqual(pfad.count("firma-"), 1, pfad)
        # Die Schleife schreibt $Ziel nicht neu.
        self.assertNotRegex(s, r"(?i)\$ziel\s*=")
        # Temp-Datei und Sidecar hängen am Zielpfad des jeweiligen Stands.
        self.assertIn("$temp = $standZiel + '.tmp'", s)
        self.assertIn("Move-Item -LiteralPath $temp -Destination $standZiel", s)
        self.assertIn("($standZiel + '.sha256')", s)

    def test_s861_jeder_abbruch_schreibt_abholen_fehlgeschlagen_mit_grund(self):
        t = text()
        anfang = t.index("try {\n")
        self.assertLess(anfang, t.index("ConvertFrom-Json", t.index("$konfig = Join-Path")))
        self.assertLess(anfang, t.index("Get-Content -LiteralPath $konfig"))
        self.assertIn("foreach ($stand in Get-Staende $Quelle)", t[anfang:])
        fang = t.index("} catch {", anfang)
        self.assertGreater(fang, t.index("Protokoll 'abholen_ok'"))
        block = t[fang:]
        self.assertIn("Protokoll 'abholen_fehlgeschlagen' ('grund=' +", block)
        self.assertIn("$_.Exception.Message", block)
        self.assertIn("exit 3", block)
        # Die Schleife und das Aufräumen liegen im try, vor dem catch.
        self.assertLess(anfang, t.index("$alle = @(Get-Staende $Ziel)"))
        self.assertLess(t.index("$alle = @(Get-Staende $Ziel)"), fang)

    def test_s861_weg_ist_immer_ein_array_unter_strictmode(self):
        t = text()
        # Kein Ausdruck, der 0 Treffer zu $null und 1 Treffer zum Einzelobjekt entpackt.
        self.assertNotRegex(t, r"\$weg\s*=\s*if\b")
        self.assertIn("$weg = @()", t)
        self.assertIn("$weg = @($alle | Select-Object -First ($alle.Count - $n))", t)
        # Jede .Count-Stelle hängt an einer Variablen, die als @() gebildet ist, oder an @(...) selbst.
        for var in re.findall(r"\$(\w+)\.Count", t):
            if var in ("n",):
                continue
            self.assertRegex(t, r"\$%s\s*=\s*@\(" % var, var)
        # Array-Form mit 0, 1 und mehreren Treffern (Nachbildung der Auswahl).
        for anzahl, erwartet in ((7, 0), (8, 1), (10, 3), (0, 0)):
            alle = list(range(anzahl))
            weg = alle[: len(alle) - 7] if len(alle) > 7 else []
            self.assertEqual(len(weg), erwartet)
        # ABH2 liegt im Repo.
        self.assertTrue((SKRIPT.parent / "tests" / "abholen-test.ps1").is_file())

    def test_s861_loeschen_bleibt_nach_der_pruefung(self):
        t = text()
        self.assertLess(t.index("-ne $soll"), t.index("Remove-Item -LiteralPath $alt.FullName"))


if __name__ == "__main__":
    unittest.main()
