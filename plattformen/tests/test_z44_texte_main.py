"""S-878 (Z-44, F-242): Kommentare und Meldetexte der Messwege nennen Main statt Mac (der Mac ist abgebaut, Entscheidung 106).

Geprüft werden die Quelldateien der Messwege auf Wendungen, die den Mac als Ort der Plattform nennen. Bezeichner und Namen wie `Mac-Rest`, `Mac-Liste`,
`org-mac-rest`, `macos_tests` und der Wert `mac` des Vergleichs bleiben, ebenso der Satz „nie auf dem Mac“ (Entscheidung 121)."""
import os
import re
import unittest

from hilfe import FirmaTest  # setzt sys.path auf plattformen/

PLATTFORMEN = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

DATEIEN = (
    "messlauf.py",
    "fern_lauf.py",
    "container_lauf.py",
    "messrechner/messrechner.py",
    "messrechner/ssh_pruefen.py",
    "linux_pruefort/linux_pruefort.py",
    "messcontainer/bauen.py",
)

# Der Mac als Ort: „auf/von/vor/an dem Mac“, „der Mac“, „des (Firmen-)Macs“, „Firmen-Mac“, „Mac-Lauf/-Container/-Weg“, „Mac und Container“.
MAC_ALS_ORT = re.compile(
    r"(?<!nie )(?<!nie auf )\b(?:dem|den|der|des|vom|am|Der) (?:Firmen-)?Macs?\b(?!-)"
    r"|Firmen-Macs?\b"
    r"|\bMac-(?:Lauf|Container|Weg)\b"
    r"|\bMac und Container\b"
)


class TexteNennenMain(FirmaTest):
    def test_messwege_nennen_den_mac_nicht_als_ort(self):
        funde = []
        for rel in DATEIEN:
            with open(os.path.join(PLATTFORMEN, rel), encoding="utf-8") as f:
                for nr, zeile in enumerate(f, 1):
                    if "Gruender" in zeile:  # Wortlaut einer Richtung von Gruender bleibt
                        continue
                    if "nie auf dem Mac" in zeile:
                        zeile = zeile.replace("nie auf dem Mac", "")
                    for m in MAC_ALS_ORT.finditer(zeile):
                        funde.append(f"{rel}:{nr}: {m.group(0)}")
        self.assertEqual(funde, [], "Mac statt Main:\n" + "\n".join(funde))

    def test_texte_nennen_main(self):
        with open(os.path.join(PLATTFORMEN, "messlauf.py"), encoding="utf-8") as f:
            quelle = f.read()
        self.assertIn("(Main und Container nacheinander)", quelle)
        self.assertIn("läuft sie wie bisher auf Main", quelle)


if __name__ == "__main__":
    unittest.main()
