"""Abnahme zu Baustein 2 von 0.14.0, Teil 2: Jede Aufrufstelle von `kern.nachweis` ist im Testlauf erreicht, und jede dort geschriebene Zeile beantwortet
wer, für wen, was, wann, wie (`nachweis.auskunft_luecken` leer). Eine neue Stelle ohne Test lässt den Lauf rot werden.

Der Dateiname sorgt dafür, dass diese Datei bei `discover` nach allen Fachtests läuft. Einzeln gestartet fehlen die Beobachtungen, dann wird übersprungen
(wie `test_zz_abdeckung`). Beobachtet wird über `kern.BEOBACHTER_NACHWEIS` (`hilfe._nachweis_beobachten`): Modul und Funktion der Aufrufstelle je Eintrag.
"""
import ast
import unittest

from hilfe import NACHWEIS_STELLEN, NACHWEIS_ZEILEN, PLATTFORMEN_ORDNER

PARALLEL = "zuletzt"  # S-426: braucht die Beobachtungen aller Prozesse (parallel_suite.py)

MINDESTENS = 100  # Unter so vielen beobachteten Stellen lief nur ein Ausschnitt der Suite: dann überspringen statt falsch rot


def aufrufstellen():
    """{(Modul, Funktion): [(erste Zeile, letzte Zeile, Art im Quelltext)]} aller Aufrufe `kern.nachweis(…)` und, im Kern selbst, `nachweis(…)`. Funktion ist die innerste umgebende, wie im Laufzeitrahmen."""
    stellen = {}
    for datei in sorted(PLATTFORMEN_ORDNER.glob("*.py")):
        baum = ast.parse(datei.read_text(encoding="utf-8"))

        def besuchen(knoten, funktion):
            for kind in ast.iter_child_nodes(knoten):
                name = funktion
                if isinstance(kind, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    name = kind.name
                elif isinstance(kind, ast.Lambda):
                    name = "<lambda>"
                if isinstance(kind, ast.Call):
                    ziel = kind.func
                    kern_aufruf = isinstance(ziel, ast.Attribute) and ziel.attr == "nachweis" and isinstance(ziel.value, ast.Name) and ziel.value.id == "kern"
                    eigen = datei.stem == "kern" and isinstance(ziel, ast.Name) and ziel.id == "nachweis"
                    if kern_aufruf or eigen:
                        stellen.setdefault((datei.stem, name), []).append((kind.lineno, kind.end_lineno, ast.unparse(kind.args[0]) if kind.args else ""))
                besuchen(kind, name)

        besuchen(baum, "<module>")
    return stellen


class JedeAufrufstelle(unittest.TestCase):
    """Seit S-378 (Weg b) prüft jede Suite ihre Aufrufstellen je Suite (abdeckung_suite.py, test_jz_abdeckung, test_zz_abdeckung_suite); hier bleibt das Inventar."""

    def setUp(self):
        self.stellen = aufrufstellen()

    def test_die_zaehlung_findet_die_stellen(self):
        self.assertGreater(sum(len(z) for z in self.stellen.values()), 150, "Inventar: 169 Stellen in 30 Dateien")
        self.assertIn(("kern", "_ausfuehren_im_kontext"), self.stellen, "die REFUSED-Hülle")
        self.assertIn(("kern", "sperre_nehmen"), self.stellen)


if __name__ == "__main__":
    unittest.main()
