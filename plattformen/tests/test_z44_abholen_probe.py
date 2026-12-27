"""S-874 (F-241): Fehlerwege der Probe in abholen.ps1. Jeder schreibt probe_fehlgeschlagen mit Grund ins Log und endet mit Exit 3.
Das beschädigte Archiv deckt S-861 ab (grund=entpacken).

Ohne Windows: Das Skript wird gelesen. Die Messung auf echtem Windows ist ein Außenschritt."""
import re
import unittest
from pathlib import Path

import hilfe  # noqa: F401  setzt sys.path auf plattformen/

REPO = Path(__file__).resolve().parents[2]
SKRIPT = REPO / "operator" / "werkzeuge" / "wsl" / "abholen.ps1"


def probe():
    t = SKRIPT.read_text(encoding="utf-8")
    anfang = t.index("if ($Probe) {")
    ende = t.index("probe_ok", anfang)
    return t[anfang:ende]


class AbholenProbeFehlerTest(unittest.TestCase):
    def test_jeder_fehlerweg_schreibt_grund_und_exit_3(self):
        p = probe()
        for grund in ("kein_stand", "probeordner_besteht", "tar_fehlt", "entpacken", "manifest_fehlt", "manifest_ungueltig"):
            self.assertRegex(p, r"Protokoll 'probe_fehlgeschlagen' 'grund=%s'; exit 3" % grund, grund)

    def test_alle_probe_fehlgeschlagen_enden_mit_exit_3(self):
        for zeile in probe().splitlines():
            if "probe_fehlgeschlagen" in zeile:
                self.assertRegex(zeile, r"exit 3\s*(\}|#|$)", zeile)

    def test_reihenfolge_prueft_vor_der_wirkung(self):
        p = probe()
        self.assertLess(p.index("probeordner_besteht"), p.index("New-Item -ItemType Directory"))
        self.assertLess(p.index("tar_fehlt"), p.index("New-Item -ItemType Directory"))
        self.assertLess(p.index("tar_fehlt"), p.index("-xzf"))
        self.assertLess(p.index("manifest_fehlt"), p.index("ConvertFrom-Json"))

    def test_ungueltiges_json_wird_gefangen(self):
        p = probe()
        m = re.search(r"try \{\s*\$manifest = .*ConvertFrom-Json\s*\} catch \{\s*Protokoll 'probe_fehlgeschlagen' 'grund=manifest_ungueltig'; exit 3", p, re.S)
        self.assertIsNotNone(m)


if __name__ == "__main__":
    unittest.main()
