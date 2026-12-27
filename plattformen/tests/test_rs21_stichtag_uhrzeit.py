"""RS-21 (F-173, Quelle OPL-110 b, BR-97, D-767): Stichtag-Weckruf erst zur Uhrzeit.

k1: Ein Stichtag als reines Datum weckt erst nach Ende des Tages in Europe/Berlin (ab 00:00 des Folgetags), einer mit Uhrzeit nicht vor dieser Uhrzeit.
Ohne Zone gilt weiter UTC (`kern.zeit_lesen`, unverändert). Die Uhr ist injiziert (`mock.patch.object(kern, "jetzt", ...)`), die Entscheidung kommt über
`nachweis.entscheidung_buchen` wie in test_retro_stichtag.py. k2 (erneut wecken) ist gestrichen: Entscheidung 068 („weckt einmal“) gilt."""
from datetime import datetime, timezone
from unittest import mock

from test_launcher import LauferTest

import kern
import nachweis
import tagesblatt

DATUM = "2026-12-08"
MIT_UHRZEIT = "2026-12-08T08:00:00+01:00"


def utc(text):
    return datetime.fromisoformat(text).replace(tzinfo=timezone.utc)


class StichtagUhrzeit(LauferTest):
    def setUp(self):
        super().setUp()
        self.budget()

    def buchen(self, stichtag, agent="a1-po"):
        with self.als(agent):
            return self.ok(nachweis.entscheidung_buchen("agent", "Titel", ["a", "b"], "a", "weil", "Kosten sinken", stichtag, ["Quelle"], "Bezug"))["id"]

    def wecken_um(self, jetzt):
        with mock.patch.object(kern, "jetzt", return_value=jetzt):
            return nachweis.stichtage_wecken(kern.modell())

    def test_rs21_k1_datum_um_0239_mez_weckt_nicht(self):
        """(1) D-767: Stichtag 2026-12-08, beobachtet 02:39 MEZ (01:39Z). Alter Stand: fällig ab 00:00Z, also ein Weckruf."""
        self.buchen(DATUM)
        self.assertEqual(self.wecken_um(utc("2026-12-08T01:39:00")), [])

    def test_rs21_k1_datum_um_2359_mez_weckt_nicht(self):
        """(2) Letzte Minute des Tages in Berlin (22:59Z) weckt noch nicht."""
        self.buchen(DATUM)
        self.assertEqual(self.wecken_um(utc("2026-12-08T22:59:00")), [])

    def test_rs21_k1_datum_weckt_ab_mitternacht_berlin_genau_einmal(self):
        """(3) Erst um 23:00Z (00:00 MEZ am 09.12.) genau ein Eintrag; vorher um 22:59Z keiner, danach kein zweiter."""
        kennung = self.buchen(DATUM)
        self.assertEqual(self.wecken_um(utc("2026-12-08T22:59:00")), [])
        geweckt = self.wecken_um(utc("2026-12-08T23:00:00"))
        self.assertEqual([(g["entscheidung"], g["agent"]) for g in geweckt], [(kennung, "a1-po")])
        self.assertEqual(self.wecken_um(utc("2026-12-09T23:00:00")), [], "weckt einmal (Entscheidung 068)")

    def test_rs21_k1_mit_uhrzeit_nicht_vorher(self):
        """(4) Mit Uhrzeit 08:00+01:00: um 06:59Z nichts, um 07:00Z ein Eintrag. Regressionstest, der alte Stand tat das schon."""
        kennung = self.buchen(MIT_UHRZEIT)
        self.assertEqual(self.wecken_um(utc("2026-12-08T06:59:00")), [])
        self.assertEqual([g["entscheidung"] for g in self.wecken_um(utc("2026-12-08T07:00:00"))], [kennung])

    def test_rs21_k1_uhrzeit_ohne_zone_bleibt_utc(self):
        """(c) Mit Uhrzeit ohne Zone gilt UTC wie bisher: 2026-12-08T00:00:00 ist um 00:00Z fällig, nicht erst nach dem Tag."""
        kennung = self.buchen("2026-12-08T00:00:00")
        self.assertEqual(self.wecken_um(utc("2026-12-07T23:59:00")), [])
        self.assertEqual([g["entscheidung"] for g in self.wecken_um(utc("2026-12-08T00:00:00"))], [kennung])

    def test_rs21_k1_zeitzone_gleich_tagesblatt(self):
        """(b) Die Zeitzone spiegelt `tagesblatt.TAG_ZEITZONE`."""
        self.assertEqual(nachweis.STICHTAG_ZEITZONE, tagesblatt.TAG_ZEITZONE)

    def test_rs21_k1_werkzeugtext_nennt_faelligkeit(self):
        """Der Werkzeugtext von `entscheidung_buchen` sagt dem Agenten, wann sein Stichtag fällig ist."""
        self.assertIn("Stichtag als Datum ist erst nach Ende des Tages (Europe/Berlin) fällig, mit Uhrzeit ab dieser Uhrzeit, ohne Zone UTC.",
                      nachweis.entscheidung_buchen.werkzeug["description"])


if __name__ == "__main__":
    import unittest
    unittest.main()
