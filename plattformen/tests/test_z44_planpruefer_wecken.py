"""S-867 (Z-44, F-243, F-246): Weckweg des Planprüfers. Mit Werkzeug-Schalter an und beantragter Planung weckt der Takt den Planprüfer zum Bericht
(Lauf planpruefer_bericht), mit Schalter aus nicht; planpruefung.py nennt keinen fehlenden Weckweg mehr.
Die Wiederholung der Vollmessung nach dem Flake ML-4588 (git maintenance.lock in test_zielauswertung) betrifft diesen Test nicht."""
import unittest

import test_s485_rechte as r

import kern
import launcher
import planpruefung
import takt
import weckregeln

PRUEFER = r.PRUEFER


class Z44PlanprueferWecken(r.S485Test):
    def arbeit(self):
        arbeit, aus = takt.faellige_arbeit()
        return ([(a["art"], a["agent"], a["gegenstand"], a["lauf_art"]) for a in arbeit if a["art"] == planpruefung.ART],
                {(u["gegenstand"], u["grund"]) for u in aus if u.get("regel") == planpruefung.ART})

    def test_schalter_an_und_beantragt_weckt_der_takt_zum_bericht(self):
        self.ein()
        self.ausloesen()
        self.assertEqual(self.arbeit(), ([(planpruefung.ART, PRUEFER, f"{self.p}:{PRUEFER}", planpruefung.ART)], set()))
        m = kern.modell()
        modell, grund, _ = launcher._modell_waehlen(m["agents"][PRUEFER], None, m, planpruefung.ART)
        self.assertEqual(grund, "rolle")
        self.assertIn(modell, m["platforms"]["modelle_gepinnt"])

    def test_schalter_aus_weckt_nicht(self):
        self.ausloesen()
        self.assertEqual(self.arbeit(), ([], set()))
        self.ein()
        self.aus()
        self.assertEqual(self.arbeit(), ([], set()))

    def test_weckzeile_steht_in_code_und_tabelle(self):
        m = kern.modell()
        self.assertEqual(weckregeln.REGELN.get(planpruefung.ART), ("planpruefer",))
        self.assertIsNone(weckregeln.hindernis(m, planpruefung.ART))

    def test_docstring_nennt_keinen_fehlenden_weckweg(self):
        self.assertNotIn("hat für die Art keine Zeile", planpruefung.__doc__)


if __name__ == "__main__":
    unittest.main()
