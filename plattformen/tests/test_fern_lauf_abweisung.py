"""S-912 k2: fern_lauf speichert bei einer Abweisung JUnit, Testnamen und Skip-Gründe; das Ergebnis bleibt abgewiesen (fail-closed)."""
import base64
import unittest
import zlib

from hilfe import FirmaTest  # setzt sys.path auf plattformen/

import fern_lauf
import test_fern_lauf as tf

AUSGABE = ("Ran 3 tests\nuebersprungen: tests.test_a.A.test_eins: braucht macOS\nuebersprungen: tests.test_b.B.test_zwei: kein Docker hier\n"
           "uebersprungen: tests.test_a.A.test_eins: braucht macOS\n")
JUNIT = b'<testsuite tests="3" skipped="2"><testcase name="test_eins"><skipped message="braucht macOS"/></testcase></testsuite>'


class AbweisungBleibtNachvollziehbar(tf.Fern):
    def setUp(self):
        super().setUp()
        self.meldung = {**self.meldung, "uebersprungen": 2, "ausgabe_ende": AUSGABE}
        junit = base64.b64encode(zlib.compress(JUNIT)).decode("ascii")
        self.verfaelschen = lambda antwort: {**antwort, "junit_zlib_base64": junit}

    def test_uebersprungene_tests_werden_festgehalten_und_abgewiesen(self):
        ergebnis = self.messen()
        self.assertEqual((ergebnis["ergebnis"], ergebnis["grund"], ergebnis["image_digest"]), ("fehler", "uebersprungene_tests", ""))
        self.assertEqual(ergebnis["junit"], JUNIT)
        self.assertEqual(ergebnis["uebersprungene"], ["tests.test_a.A.test_eins", "tests.test_b.B.test_zwei"])
        self.assertEqual(ergebnis["uebersprungene_gruende"], [{"test": "tests.test_a.A.test_eins", "grund": "braucht macOS"},
                                                              {"test": "tests.test_b.B.test_zwei", "grund": "kein Docker hier"}])
        self.assertEqual(ergebnis["ausgabe"], AUSGABE)

    def test_ungueltige_junit_bleibt_weg_und_die_abweisung_bleibt(self):
        self.verfaelschen = lambda antwort: {**antwort, "junit_zlib_base64": "kein base64!"}
        ergebnis = self.messen()
        self.assertEqual((ergebnis["ergebnis"], ergebnis["grund"]), ("fehler", "uebersprungene_tests"))
        self.assertNotIn("junit", ergebnis)

    def test_andere_abweisung_nennt_keine_uebersprunge_bleibt_aber_fehler(self):
        self.meldung = {**self.meldung, "uebersprungen": 0}
        self.verfaelschen = lambda antwort: {**antwort, "commit": "0" * 40}
        ergebnis = self.messen()
        self.assertEqual((ergebnis["ergebnis"], ergebnis["grund"]), ("fehler", "commit_abweichend"))
        self.assertNotIn("uebersprungene", ergebnis)

    def test_gruende_aus_der_ausgabe(self):
        self.assertEqual(fern_lauf.uebersprungene_gruende(AUSGABE)[0], {"test": "tests.test_a.A.test_eins", "grund": "braucht macOS"})
        self.assertEqual(fern_lauf.uebersprungene_gruende(None), [])


if __name__ == "__main__":
    unittest.main()
