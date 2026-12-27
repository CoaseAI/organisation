"""S-877 (Z-44, F-242): Ein Fernlauf ohne Ergebnis fällt auf Main zurück, nie auf den Mac. Der Fall zum Entscheidungseintrag steht in internes Dokument."""
import inspect
import unittest

from hilfe import FirmaTest  # setzt sys.path auf plattformen/

import messlauf


class RueckfallAufMain(FirmaTest):
    def test_rueckfall_heisst_main_nicht_mac(self):
        self.assertTrue(callable(getattr(messlauf, "_neu_auf_main", None)))
        self.assertFalse(hasattr(messlauf, "_neu_auf_dem_mac"))

    def test_docstring_nennt_main(self):
        doc = inspect.getdoc(messlauf._neu_auf_main)
        self.assertIn("Main", doc)
        self.assertIn("nie auf dem Mac", doc)

    def test_abgebrochene_fernlaeufe_und_gegenmessung_nutzen_den_rueckfall(self):
        quelle = inspect.getsource(messlauf)
        self.assertNotIn("_neu_auf_dem_mac", quelle)
        self.assertGreaterEqual(quelle.count("_neu_auf_main("), 3)  # abgebrochene_schliessen, Fernlauf ohne Ergebnis, Stichprobe


if __name__ == "__main__":
    unittest.main()
