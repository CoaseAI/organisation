"""S-378 (Weg b): Abdeckung der Suite org-plattform (test_[a-j]*.py) und die statische Prüfung der Zuordnung beider Suiten.

Der Dateiname sorgt dafür, dass diese Datei als letzte der Suite läuft (nach allen Fachtests aus a bis j). Nichts wird übersprungen: Fehlt eine Beobachtung, ist der Test rot.
"""
import copy

import abdeckung_suite as ab
from hilfe import FirmaTest

PARALLEL = "zuletzt"  # S-426: braucht die Beobachtungen aller Prozesse (parallel_suite.py)


class Zuordnung(FirmaTest):
    def test_jeder_eintrag_genau_einer_suite(self):
        self.assertEqual(ab.statische_fehler(ab.zuordnung()), [])

    def test_fehler_wird_erkannt(self):
        """Eingebauter Fehler: doppelt zugeordnet, unbekannt, nicht zugeordnet und eine Suite ohne Beobachtung für ein erfundenes Werkzeug."""
        daten = copy.deepcopy(ab.zuordnung())
        name = daten["werkzeuge"]["org-plattform"][0]
        daten["werkzeuge"]["org-plattform-2"].append(name)
        daten["wege"]["org-plattform"].append("gibt.es_nicht")
        daten["argumente"]["org-plattform"].pop()
        fehler = ab.statische_fehler(daten)
        self.assertTrue(any("mehrfach" in f and name in f for f in fehler), fehler)
        self.assertTrue(any("unbekannt" in f and "gibt.es_nicht" in f for f in fehler), fehler)
        self.assertTrue(any("keiner Suite zugeordnet" in f for f in fehler), fehler)

    def test_suite_ohne_beobachtung_wird_rot(self):
        for suite in ab.SUITEN:
            daten = {"werkzeuge": {suite: ["kern.gibt_es_nicht"]}}
            self.assertEqual(ab.fehlende(suite, daten)["werkzeuge"], [("kern.gibt_es_nicht", "DECIDED"), ("kern.gibt_es_nicht", "REFUSED")])


class AbdeckungOrgPlattform(FirmaTest):
    def test_werkzeuge_argumente_wege_und_nachweisstellen_der_suite_sind_beobachtet(self):
        fehl = ab.fehlende("org-plattform", ab.zuordnung())
        self.assertEqual({k: v for k, v in fehl.items() if v}, {})
        self.assertGreater(len(ab.beobachtungen("org-plattform")["status"]), 100, "die Suite hat nichts beobachtet")
