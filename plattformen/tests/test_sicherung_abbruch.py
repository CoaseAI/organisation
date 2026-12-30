"""S-1695: SIGTERM während der Sicherung. Die eigene STOP-Marke wird zurückgenommen und gemeldet, ein fremdes STOP bleibt unverändert stehen.

Das Signal kommt mit `signal.raise_signal` an einer festen Stelle. Ein Netz-Handler im Test fängt es auf, falls die Sicherung keinen eigenen setzt."""
import signal
import unittest
from unittest import mock

import bus
import kern
import sicherung
from test_s818_sicherung import DS, WslFirma

FREMD = "gruender\n"


class Abbruch(WslFirma):
    def setUp(self):
        super().setUp()
        self.durchgekommen = []

        def netz(*_):
            self.durchgekommen.append(True)

        vorher = signal.signal(signal.SIGTERM, netz)
        self.addCleanup(signal.signal, signal.SIGTERM, vorher)
        self.netz = netz

    def stop_text(self):
        return kern.stop_pfad().read_text(encoding="utf-8") if kern.stop_aktiv() else None

    def archive(self):
        ablage = self.home / "sicherung"
        return sorted(ablage.glob("firma-*.tar.gz")) if ablage.exists() else []

    def lauf_aktiv(self):
        self.assertTrue(kern.sperre_nehmen("a1-autor-2", "S-laeuft", "L-7", minuten=60))

    def beim_warten(self, vor_signal=lambda: None):
        """SIGTERM beim Warten auf Safe State: ein Lauf hält die Sperre, das Signal kommt beim zweiten Blick darauf. Liefert die gesehenen STOP-Texte."""
        self.lauf_aktiv()
        echt, gesehen = sicherung.safe_state_pruefen, []

        def pruefen():
            stand = echt()
            gesehen.append(self.stop_text())
            if len(gesehen) == 2:
                vor_signal()
                signal.raise_signal(signal.SIGTERM)
            return stand

        return mock.patch.object(sicherung, "safe_state_pruefen", pruefen), gesehen

    def beim_sichern(self, vor_signal=lambda: None):
        """SIGTERM beim Sichern: nach dem Schnappschuss, vor dem Archiv."""
        echt, gesehen = sicherung._bauen, []

        def bauen(arbeit):
            ergebnis = echt(arbeit)
            gesehen.append(self.stop_text())
            vor_signal()
            signal.raise_signal(signal.SIGTERM)
            return ergebnis

        return mock.patch.object(sicherung, "_bauen", bauen), gesehen

    def abbruch(self, naht, zurueckgenommen, **argumente):
        with naht:
            antwort = self.nein(sicherung.sichern(**{"frist_s": 30, **argumente}), "sicherung_abgebrochen")
        self.assertEqual(antwort["daten"], {"signal": "SIGTERM", "stop_zurueckgenommen": zurueckgenommen})
        zeile = [e for e in self.kette() if e["art"] == "sicherung.sichern"][-1]
        self.assertEqual((zeile["ergebnis"], zeile["daten"]["stop_zurueckgenommen"]), ("REFUSED", zurueckgenommen))
        self.assertEqual(self.archive(), [])
        self.assertEqual(list((self.home / "sicherung").glob(".bau-*")), [])
        self.assertIs(signal.getsignal(signal.SIGTERM), self.netz, "der Handler von vorher steht wieder")
        self.assertEqual(self.durchgekommen, [])


class Warten(Abbruch):
    """k1 (a)."""

    def test_k1a_eigene_marke_weg_und_gemeldet(self):
        naht, gesehen = self.beim_warten()
        self.abbruch(naht, True)
        self.assertTrue(gesehen[-1].startswith("sicherung "), "beim Signal stand die eigene Marke")
        self.assertFalse(kern.stop_aktiv())

    def test_k1a_in_der_startpause_gibt_es_keine_marke(self):
        self.lauf_aktiv()

        def warten(_):
            signal.raise_signal(signal.SIGTERM)

        self.abbruch(mock.patch.object(sicherung, "_warten", warten), False, ankuendigen=True)
        self.assertFalse(kern.stop_aktiv())
        self.assertFalse((kern.laufzeit() / sicherung.PAUSE_DATEI).exists(), "die Startpause endet")


class Sichern(Abbruch):
    """k1 (b)."""

    def test_k1b_eigene_marke_weg_und_gemeldet(self):
        naht, gesehen = self.beim_sichern()
        self.abbruch(naht, True)
        self.assertTrue(gesehen[0].startswith("sicherung "))
        self.assertFalse(kern.stop_aktiv())

    def test_k1b_zweites_signal_unterbricht_das_aufraeumen_nicht(self):
        echt = sicherung.shutil.rmtree

        def raeumen(*args, **kwargs):
            signal.raise_signal(signal.SIGTERM)
            echt(*args, **kwargs)

        naht, _ = self.beim_sichern()
        with mock.patch.object(sicherung.shutil, "rmtree", raeumen):
            self.abbruch(naht, True)
        self.assertFalse(kern.stop_aktiv())

    def test_k1b_taegliche_sicherung_meldet_die_ruecknahme(self):
        texte = []
        naht, _ = self.beim_sichern()
        with naht, mock.patch.object(bus, "plattform_senden", lambda *args, **kwargs: texte.append(args[5])):
            with self.assertRaises(kern.Verweigert):
                DS.lauf(umgebung={})
        self.assertEqual(len(texte), len(DS.EMPFAENGER))
        self.assertIn("sicherung_abgebrochen", texte[0])
        self.assertIn("eigene STOP-Marke zurückgenommen", texte[0])
        protokoll = (kern.laufzeit() / DS.PROTOKOLL).read_text(encoding="utf-8")
        self.assertIn("stop_zurueckgenommen=ja", protokoll)
        self.assertFalse(kern.stop_aktiv())

    def test_k1b_umzug_nimmt_die_eigene_marke_zurueck(self):
        naht, gesehen = self.beim_sichern()
        with naht, mock.patch("handlung_weg.lesen_nur_terminal", return_value="mensch:gruender"):
            antwort = self.nein(sicherung.umzug_sichern(frist_s=30), "sicherung_abgebrochen")
        self.assertTrue(antwort["daten"]["stop_zurueckgenommen"])
        self.assertTrue(gesehen[0].startswith("sicherung "))
        self.assertFalse(kern.stop_aktiv())
        self.assertEqual(list((self.home / "sicherung").rglob("*.tar.gz")), [])


class FremderStop(Abbruch):
    """k1 (c): Gegenfall."""

    def gruender_stoppt(self):
        kern.text_schreiben(kern.stop_pfad(), FREMD)

    def test_k1c_vorher_gesetzt_beim_warten(self):
        self.gruender_stoppt()
        naht, _ = self.beim_warten()
        self.abbruch(naht, False)
        self.assertEqual(self.stop_text(), FREMD)

    def test_k1c_vorher_gesetzt_beim_sichern(self):
        self.gruender_stoppt()
        naht, _ = self.beim_sichern()
        self.abbruch(naht, False)
        self.assertEqual(self.stop_text(), FREMD)

    def test_k1c_waehrend_des_wartens_ueberschrieben(self):
        naht, gesehen = self.beim_warten(vor_signal=self.gruender_stoppt)
        self.abbruch(naht, False)
        self.assertTrue(gesehen[0].startswith("sicherung "), "erst stand die eigene Marke")
        self.assertEqual(self.stop_text(), FREMD)

    def test_k1c_waehrend_des_sicherns_ueberschrieben(self):
        naht, _ = self.beim_sichern(vor_signal=self.gruender_stoppt)
        self.abbruch(naht, False)
        self.assertEqual(self.stop_text(), FREMD)

    def test_k1c_taegliche_sicherung_meldet_keine_ruecknahme(self):
        self.gruender_stoppt()
        texte = []
        naht, _ = self.beim_sichern()
        with naht, mock.patch.object(bus, "plattform_senden", lambda *args, **kwargs: texte.append(args[5])):
            with self.assertRaises(kern.Verweigert):
                DS.lauf(umgebung={})
        self.assertNotIn("STOP-Marke", texte[0])
        self.assertNotIn("stop_zurueckgenommen", (kern.laufzeit() / DS.PROTOKOLL).read_text(encoding="utf-8"))
        self.assertEqual(self.stop_text(), FREMD)


if __name__ == "__main__":
    unittest.main()
