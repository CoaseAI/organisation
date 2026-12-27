"""S-1211 (OPL-272): Eine Ordnerangabe in `aendert` besteht die Rechteprüfung, wenn der T-UT im Ordner schreiben darf. Geprüft wird mit einem Probepfad im Ordner,
nicht mit dem Stern (die Namenssperre des Guards verweigert ihn). `darf_schreiben` wird echt aufgerufen."""
import unittest
from unittest import mock

from hilfe import FirmaTest

import kern
import profile
import storyfelder

STORY = "S-1211"
AGENT = "a1-autor-1"


class Probepfad(unittest.TestCase):
    def test_ordner_wird_zur_probedatei(self):
        self.assertEqual(storyfelder.probepfad("x/"), "x/" + storyfelder.PROBEDATEI)
        self.assertEqual(storyfelder.probepfad("plattformen/tests/"), "plattformen/tests/" + storyfelder.PROBEDATEI)
        self.assertEqual(storyfelder.probepfad("."), storyfelder.PROBEDATEI)

    def test_datei_bleibt(self):
        self.assertEqual(storyfelder.probepfad("plattformen/storyfelder.py"), "plattformen/storyfelder.py")

    def test_kein_stern(self):
        for pfad in ("x/", ".", "a/b/"):
            self.assertNotIn("*", storyfelder.probepfad(pfad))


class Ordnerrecht(FirmaTest):
    def test_ordner_mit_schreibrecht_ist_frei(self):
        m = kern.modell()
        for pfad in ("plattformen/tests/", "docs/", "x.py"):
            with self.subTest(pfad=pfad):
                self.assertTrue(storyfelder.darf_schreiben(AGENT, STORY, pfad, ["organisation"], m))

    def test_ordner_ausserhalb_bleibt_gesperrt(self):
        m = kern.modell()
        for pfad in ("../", "/etc/", "~/x/", "../x/"):
            with self.subTest(pfad=pfad):
                self.assertFalse(storyfelder.darf_schreiben(AGENT, STORY, pfad, ["organisation"], m))

    def test_ordner_ohne_schreibrecht_bleibt_gesperrt(self):
        m = kern.modell()
        ohne = {**profile.PROFILE[kern.profil_von(m["agents"][AGENT], m)], "eingebaut": ["Read", "Grep", "Glob"]}
        with mock.patch.dict(profile.PROFILE, {kern.profil_von(m["agents"][AGENT], m): ohne}):
            self.assertFalse(storyfelder.darf_schreiben(AGENT, STORY, "plattformen/tests/", ["organisation"], m))
            self.assertFalse(storyfelder.darf_schreiben(AGENT, STORY, "x.py", ["organisation"], m))


if __name__ == "__main__":
    unittest.main()
