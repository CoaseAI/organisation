"""RS-03n2 (Nachbesserung zu RS-03n, Feature FK-38): Die Abbruch-Naht bleibt nach dem Lauf nicht im Faden stehen.

Befund (volle Suite org-plattform-2 am Stand 6fb5b1d1): `test_rs03n_naehte_getrennt_je_aufrufer` war rot, weil vorher im selben Prozess und Faden ein Test
`messlauf.ausfuehren` aufrief. Ursache im Produktionscode: `ausfuehren` setzte `prueflauf.ABBRUCH.pruefen` und `beginn` vor seinem `try` und im `finally` auf
None statt auf den Stand davor; bei einer Ausnahme zwischen Setzen und `try` blieb sogar die Naht des alten Laufs stehen. Seit RS-03n2 merkt sich `ausfuehren`
den Stand (`prueflauf.naht_stand`), setzt die Naht erst im `try` und stellt im `finally` den Stand davor her (`prueflauf.naht_herstellen`).

Keine echten Prozesse: `prueflauf.commit_pruefen` ist ersetzt wie in `test_rs03_verwerfen_bricht_messlauf.py`. Die Reihenfolge der Suite stellt `Reihenfolge`
nach: Sie lässt die verursachende Testdatei und `test_rs03n_abbruch_parallel.py` in diesem Prozess und Faden nacheinander laufen.
Der Dateiname liegt in test_[k-z]*.py (Suite org-plattform-2), wie die beiden Dateien.
"""
import contextlib
import threading
import unittest
from unittest import mock

from test_messlauf import GRUEN, MessTest

import kern
import messlauf
import parallel_suite as ps
import prueflauf
import test_rs03_verwerfen_bricht_messlauf as verursacher
import test_rs03n_abbruch_parallel as rs03n


def _naht():
    """Die Felder der Naht im aufrufenden Faden, wie sie stehen; ein fehlendes Feld fehlt auch hier."""
    return {feld: getattr(prueflauf.ABBRUCH, feld) for feld in ps.NAHT_FELDER if hasattr(prueflauf.ABBRUCH, feld)}


class NahtNachLauf(MessTest):
    def setUp(self):
        super().setUp()
        rs03n._naht_leeren()  # jeder Test setzt seinen Ausgangszustand selbst
        self.addCleanup(rs03n._naht_leeren)

    def _lauf(self, laufen):
        """Ein Messlauf ML-1 mit `laufen` als Ersatz für `commit_pruefen`."""
        story, _, _ = self.mit_baum()
        self.ok(self.anfordern("a1-po", story, "unittest"))
        with mock.patch.object(prueflauf, "commit_pruefen", side_effect=laufen):
            return messlauf.ausfuehren("ML-1")

    def test_rs03n2_naht_leer_nach_lauf(self):
        """k1, k2: Während des Laufs steht die Naht des Laufs im Faden, danach keine: kein Feld, auch nicht None."""
        im_lauf = []

        def laufen(*args, **kwargs):
            im_lauf.append((callable(getattr(prueflauf.ABBRUCH, "pruefen", None)), callable(getattr(prueflauf.ABBRUCH, "beginn", None)),
                            prueflauf._abgeloest()))
            return GRUEN

        self.assertEqual(self.ok(self._lauf(laufen))["ergebnis"], "gruen")
        self.assertEqual(im_lauf, [(True, True, False)], "im Lauf gilt seine eigene Naht")
        self.assertEqual(_naht(), {}, "nach dem Lauf steht keine Naht im Faden")

    def test_rs03n2_stand_davor_wiederhergestellt(self):
        """k1: Hat der Faden vor dem Lauf eine Naht, gilt im Lauf die des Laufs und danach wieder genau die von davor."""
        def aussen_pruefen():
            return True

        def aussen_beginn(gewartet_ms, gestartet=None):
            return True

        prueflauf.ABBRUCH.pruefen, prueflauf.ABBRUCH.beginn = aussen_pruefen, aussen_beginn
        im_lauf = []

        def laufen(*args, **kwargs):
            im_lauf.append((prueflauf.ABBRUCH.pruefen is aussen_pruefen, prueflauf.ABBRUCH.beginn is aussen_beginn, prueflauf._abgeloest()))
            return GRUEN

        self.assertEqual(self.ok(self._lauf(laufen))["ergebnis"], "gruen")
        self.assertEqual(im_lauf, [(False, False, False)], "im Lauf nicht die Naht von außen")
        self.assertEqual(_naht(), {"pruefen": aussen_pruefen, "beginn": aussen_beginn}, "danach wieder der Stand davor")

    def test_rs03n2_naht_leer_nach_ausnahme(self):
        """k1 (Negativtest): Auch wenn der Lauf mit einer Ausnahme endet (Absturz der Plattform, STOP), steht danach keine Naht im Faden."""
        def absturz(*args, **kwargs):
            raise RuntimeError("absturz")

        with contextlib.suppress(RuntimeError):
            self._lauf(absturz)
        self.assertEqual((self.zeile("ML-1")["zustand"], self.zeile("ML-1")["grund"]), ("fehler", "lauf_abgebrochen"))
        self.assertEqual(_naht(), {}, "nach einem Absturz keine Naht im Faden")

    def test_rs03n2_naht_leer_nach_stop(self):
        """k1 (Negativtest): STOP während des Laufs setzt die Anforderung zurück (Weigerung `stop`); die Naht ist danach weg."""
        def stop(*args, **kwargs):
            raise kern.Verweigert("stop")

        self.nein(self._lauf(stop), "stop")
        self.assertEqual(self.zeile("ML-1")["zustand"], "angefordert")
        self.assertEqual(_naht(), {}, "nach STOP keine Naht im Faden")


class Reihenfolge(unittest.TestCase):
    """k2: Die Reihenfolge der parallelen Suite nachgestellt. Erst der verursachende Test im selben Faden, dann die Prüfung der Naht; und beide Dateien
    zusammen in einem Prozess."""

    def setUp(self):
        rs03n._naht_leeren()
        self.addCleanup(rs03n._naht_leeren)

    @staticmethod
    def _laufen(tests):
        ergebnis = unittest.TestResult()
        unittest.TestSuite(tests).run(ergebnis)
        return ergebnis

    def _gruen(self, ergebnis, anzahl):
        self.assertEqual(ergebnis.testsRun, anzahl)
        self.assertEqual([(str(t), text) for t, text in ergebnis.failures + ergebnis.errors], [])
        self.assertEqual((ergebnis.skipped, ergebnis.expectedFailures, ergebnis.unexpectedSuccesses), ([], [], []))

    def test_rs03n2_verursacher_dann_naht_leer(self):
        """k2: Der verursachende Test läuft im selben Faden; danach ist die Naht leer."""
        faeden = []
        test = verursacher.VerwerfenBrichtMesslauf("test_rs03_verwerfen_beendet_laufenden_messlauf")
        test.addCleanup(lambda: faeden.append(threading.get_ident()))
        self._gruen(self._laufen([test]), 1)
        self.assertEqual(faeden, [threading.get_ident()], "im selben Faden")
        self.assertEqual(_naht(), {}, "der Messlauf des Tests lässt keine Naht stehen")

    def test_rs03n2_zusammen_in_einem_prozess(self):
        """k2, Tests: Die verursachende Testdatei und `test_rs03n_abbruch_parallel.py` nacheinander in diesem Prozess und Faden, wie in der Suite. Nach der
        verursachenden Datei ist die Naht leer, danach sind die Tests von RS-03n grün."""
        lader = unittest.TestLoader()
        vorher, nachher = list(lader.loadTestsFromModule(verursacher)), list(lader.loadTestsFromModule(rs03n))
        zahlen = [unittest.TestSuite(t).countTestCases() for t in (vorher, nachher)]
        self.assertGreaterEqual(zahlen[0], 4, "vier Tests der verursachenden Datei")
        self.assertGreaterEqual(zahlen[1], 3, "drei Tests aus test_rs03n_abbruch_parallel.py")
        self._gruen(self._laufen(vorher), zahlen[0])
        self.assertEqual(_naht(), {}, "nach der verursachenden Datei steht keine Naht im Faden")
        self._gruen(self._laufen(nachher), zahlen[1])
        self.assertEqual(_naht(), {})


if __name__ == "__main__":
    unittest.main()
