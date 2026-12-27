"""S-599 (D-18, F-4), Nachbesserung: Ein Hand-STOP, den kein Takt-Durchgang sieht, ist eine bewusste Grenze (OFFEN W6-lauf).
Legt jemand die STOP-Datei zwischen zwei Durchgängen an und löscht sie wieder, bleibt keine Spur, aus der die Plattform den Stopp erkennen könnte:
keine Marke `stop_offen`, keine Pause, der Claim bleibt, die Frist läuft durch. Die Gegenprobe zeigt, dass ein gesehener Hand-STOP wie `./firma stop` zählt.

Dieser Test legt die Grenze fest; er beschreibt das Verhalten des Stands und ist deshalb am alten Stand nicht rot.
Dateiname in test_[k-z]*.py (Suite org-plattform-2)."""
import contextlib
import io
import os
import unittest
from datetime import timedelta
from unittest import mock

import test_c_k14_eskalation as k14

import kern
import launcher
import takt


class S599BefundUnbeobachteterStop(k14.RuheTest):
    def von_hand(self, minute):
        """Die STOP-Datei, ohne `./firma stop` angelegt, mit der Zeit der Datei bei `minute`."""
        kern.text_schreiben(kern.stop_pfad(), "")
        zeit = (self.start + timedelta(minutes=minute)).timestamp()
        os.utime(kern.stop_pfad(), (zeit, zeit))

    def im_takt(self, minute, aufruf):
        with self.um(minute), mock.patch("time.sleep"), contextlib.redirect_stdout(io.StringIO()):
            return aufruf()

    def test_s599_befund_3_unbeobachteter_hand_stop_ist_bewusste_grenze(self):
        story, _ = self.story_gezogen("a1-autor-1")
        vorher = self.claim(story)

        # Grenze: Hand-STOP bei Minute 10, wieder gelöscht, bevor ein Durchgang ihn sieht; der Takt läuft erst bei Minute 20.
        self.von_hand(10)
        kern.stop_pfad().unlink()
        self.im_takt(20, takt.einmal)
        self.assertFalse(launcher._stop_merker().exists(), "keine Marke stop_offen")
        self.assertEqual(self.zeilen("SELECT * FROM pausen"), [], "keine Pause")
        self.assertEqual(self.claim(story), vorher, "der Claim bleibt unverändert")
        self.assertEqual(self.minuten("", 30), 30, "die Frist läuft durch")
        self.assertEqual(self.minuten(story, 30), 30)

        # Gegenprobe: Hand-STOP bei Minute 40, den der Takt bei Minute 42 sieht; gelöscht, der nächste Durchgang bei Minute 50 holt nach.
        self.von_hand(40)
        self.im_takt(42, takt.einmal)
        self.assertTrue(launcher._stop_merker().exists(), "der gesehene STOP hinterlässt die Marke")
        self.assertEqual((self.zeilen("SELECT * FROM pausen"), self.claim(story)), ([], vorher), "unter STOP nur die Marke")
        kern.stop_pfad().unlink()
        self.pausen_fuehren(50)
        status, agent, ablauf = self.claim(story)
        self.assertEqual((status, agent), vorher[:2], "der Status bleibt")
        self.assertEqual(kern.zeit_lesen(ablauf), self.start + timedelta(minutes=50), "der Claim endet bei Minute 50")
        self.assertEqual(self.minuten("", 60), 50, "die Frist ruht von Minute 40 bis 50")
        self.assertEqual(self.minuten(story, 60), 50)
        self.assertFalse(launcher._stop_merker().exists())


if __name__ == "__main__":
    unittest.main()
