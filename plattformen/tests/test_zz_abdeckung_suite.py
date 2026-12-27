"""S-378 (Weg b): Abdeckung der Suite org-plattform-2 (test_[k-z]*.py). Läuft nach den Fachtests aus k bis z, nichts wird übersprungen (siehe test_jz_abdeckung)."""
import abdeckung_suite as ab
from hilfe import FirmaTest

PARALLEL = "zuletzt"  # S-426: braucht die Beobachtungen aller Prozesse (parallel_suite.py)


class AbdeckungOrgPlattform2(FirmaTest):
    def test_werkzeuge_argumente_wege_und_nachweisstellen_der_suite_sind_beobachtet(self):
        fehl = ab.fehlende("org-plattform-2", ab.zuordnung())
        self.assertEqual({k: v for k, v in fehl.items() if v}, {})
        self.assertGreater(len(ab.beobachtungen("org-plattform-2")["status"]), 50, "die Suite hat nichts beobachtet")
