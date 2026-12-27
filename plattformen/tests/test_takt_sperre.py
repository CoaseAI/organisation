"""S-421 (Z-38 A-k18; ON-k16, R-32, H-50, RN-1): Die Sperre eines Takt-Durchgangs, mit Halterprüfung und Herzschlag.

Der Dateiname liegt in test_[k-z]*.py (Suite org-plattform-2).
"""
import threading
from datetime import timedelta
from unittest import mock

from test_launcher import LauferTest

import bus
import kern
import takt


class TaktSperre(LauferTest):
    def setUp(self):
        super().setUp()
        self.budget(betrag=1000)
        self.beginn = kern.jetzt().replace(microsecond=0)

    def um(self, sekunden):
        """Die Uhr der Firma steht `sekunden` nach `self.beginn`."""
        return mock.patch.object(kern, "jetzt", return_value=self.beginn + timedelta(seconds=sekunden))

    def zeile(self):
        return next((z for z in self.sperren() if z["agent"] == takt.TAKT_SPERRE and z["gegenstand"] == takt.TAKT_SPERRE), None)

    def halter_ohne_herzschlag(self, sekunden=0):
        """Wie ein Durchgang, dessen Prozess hart beendet wurde: Die Sperre steht, niemand schlägt und niemand löst sie."""
        with self.um(sekunden):
            self.assertTrue(kern.sperre_nehmen(takt.TAKT_SPERRE, takt.TAKT_SPERRE, "takt:tot", minuten=takt.TAKT_SPERRE_MINUTEN))

    def uebernehmen_lassen(self):
        """Ein anderer Durchgang hält die Sperre, wie nach einer Übernahme."""
        with kern.transaktion() as db:
            db.execute("UPDATE sperren SET run = 'takt:anderer', ablauf = ? WHERE agent = ? AND gegenstand = ?",
                       (kern.in_minuten(takt.TAKT_SPERRE_MINUTEN), takt.TAKT_SPERRE, takt.TAKT_SPERRE))

    def eingang(self, *an):
        """Weckende Meldung je Empfänger. `auftrag_an`, denn seit S-419 weckt `info.*` nicht."""
        with kern.transaktion() as db:
            for kennung in an:
                bus.systemnachricht(db, "x", kennung, "auftrag_an", "v", "Hallo")

    def schlaege(self):
        return [t for t in threading.enumerate() if t.name == "takt-sperre-herzschlag"]

    def test_frist_ist_zwei_taktperioden(self):
        self.assertEqual(takt.TAKT_SPERRE_PERIODEN, 2)
        self.assertEqual(takt.TAKT_SPERRE_FRIST_S, 2 * takt.TAKT_PERIODE_S)
        self.assertEqual(takt.dauer.__defaults__[0], takt.TAKT_PERIODE_S, "Die Periode ist die Standardpause des Dauerlaufs")
        self.assertLess(takt.TAKT_SPERRE_HERZSCHLAG_S * 2, takt.TAKT_SPERRE_FRIST_S)

    def test_zweiter_start_waehrend_eines_durchgangs_wird_verweigert(self):
        """Negativtest: Der zweite Start kommt, während der erste unter seiner Sperre arbeitet."""
        zweite = []

        def waehrenddessen(m):
            vorher = self.zeile()
            zweite.append(takt.einmal())
            self.assertEqual(self.zeile()["run"], vorher["run"], "Der verweigerte Start lässt die Sperre des ersten stehen")
            return []

        with mock.patch.object(takt, "_vormerkungen_ausfuehren", waehrenddessen):
            self.ok(takt.einmal())
        self.assertEqual(len(zweite), 1)
        self.nein(zweite[0], "takt_laeuft_schon")
        self.assertIsNone(self.zeile(), "Wer endet, gibt die Sperre frei")
        self.assertEqual(self.schlaege(), [])
        self.ok(takt.einmal())

    def test_jeder_durchgang_hat_einen_eigenen_halter(self):
        halter = []

        def merken(m):
            halter.append(self.zeile()["run"])
            return []

        with mock.patch.object(takt, "_vormerkungen_ausfuehren", merken):
            self.ok(takt.einmal())
            self.ok(takt.einmal())
        self.assertEqual(len(set(halter)), 2)

    def test_keine_uebernahme_vor_ablauf_von_zwei_perioden(self):
        """Negativtest: auch eine Sekunde vor Ablauf und mit Bruchteilen einer Sekunde beim Nehmen nicht."""
        self.beginn = self.beginn.replace(microsecond=999000)
        self.halter_ohne_herzschlag()
        for sekunden in (1, takt.TAKT_PERIODE_S, takt.TAKT_SPERRE_FRIST_S - 1, takt.TAKT_SPERRE_FRIST_S - 0.001):
            with self.subTest(sekunden=sekunden), self.um(sekunden):
                self.nein(takt.einmal(), "takt_laeuft_schon")
            self.assertEqual(self.zeile()["run"], "takt:tot")

    def test_uebernahme_nach_zwei_perioden_ohne_herzschlag(self):
        self.halter_ohne_herzschlag()
        halter = []

        def merken(m):
            halter.append(self.zeile()["run"])
            return []

        with self.um(takt.TAKT_SPERRE_FRIST_S + 1), mock.patch.object(takt, "_vormerkungen_ausfuehren", merken):
            self.ok(takt.einmal())
        self.assertEqual(len(halter), 1, "Der neue Durchgang arbeitet")
        self.assertNotEqual(halter[0], "takt:tot")
        self.assertIsNone(self.zeile())

    def test_herzschlag_haelt_die_sperre_ueber_die_frist(self):
        with self.um(0):
            sperre = takt._TaktSperre()
            self.assertTrue(sperre.nehmen())
        self.addCleanup(sperre.loesen)
        for sekunden in (100, 200, 300):
            with self.um(sekunden):
                self.assertTrue(sperre.haelt())
        with self.um(300 + takt.TAKT_SPERRE_FRIST_S - 1):
            self.nein(takt.einmal(), "takt_laeuft_schon")
        with self.um(300 + takt.TAKT_SPERRE_FRIST_S + 1):
            self.ok(takt.einmal())

    def test_der_thread_erneuert_waehrend_des_durchgangs_auch_nach_einem_fehler(self):
        echt, fehler = kern.sperre_erneuern, []

        def einmal_belegt(*argumente):
            if not fehler:
                fehler.append(True)
                raise RuntimeError("database is locked")
            return echt(*argumente)

        erneuert = []

        def warten(m):
            fast_ab = kern.in_minuten(1 / 60)
            with kern.transaktion() as db:
                db.execute("UPDATE sperren SET ablauf = ? WHERE agent = ?", (fast_ab, takt.TAKT_SPERRE))
            for _ in range(200):
                if kern.zeit_lesen(self.zeile()["ablauf"]) > kern.jetzt() + timedelta(seconds=takt.TAKT_SPERRE_FRIST_S - 10):
                    erneuert.append(True)
                    break
                threading.Event().wait(0.05)
            return []

        with mock.patch.object(takt, "TAKT_SPERRE_HERZSCHLAG_S", 0.05), mock.patch.object(kern, "sperre_erneuern", einmal_belegt), \
                mock.patch.object(takt, "_vormerkungen_ausfuehren", warten):
            self.ok(takt.einmal())
        self.assertEqual((fehler, erneuert), ([True], [True]))
        self.assertEqual(self.schlaege(), [])
        self.assertIsNone(self.zeile())

    def test_alter_halter_loest_und_erneuert_die_fremde_sperre_nicht(self):
        """Negativtest: Nach der Übernahme darf der frühere Halter die Sperre des neuen weder lösen noch verlängern."""
        alt = takt._TaktSperre()
        self.assertTrue(alt.nehmen())
        self.uebernehmen_lassen()
        vorher = self.zeile()
        anzahl = len([e for e in self.kette() if e["art"] == "kern.sperre_loesen"])
        self.assertFalse(alt.haelt())
        alt.loesen()
        self.assertEqual(self.zeile(), vorher)
        self.assertEqual(len([e for e in self.kette() if e["art"] == "kern.sperre_loesen"]), anzahl, "Was nicht gelöst wurde, steht nicht als gelöst da")

    def test_abbruch_beim_nehmen_laesst_keine_sperre_stehen(self):
        """SIGTERM (über cli ein KeyboardInterrupt) direkt nach dem Commit der Sperre, noch bevor der Durchgang arbeitet (OFFEN r4-6)."""
        echt = kern.sperre_nehmen

        def danach_abbrechen(*argumente, **benannt):
            echt(*argumente, **benannt)
            raise KeyboardInterrupt

        with mock.patch.object(kern, "sperre_nehmen", danach_abbrechen), self.assertRaises(KeyboardInterrupt):
            takt.einmal()
        self.assertIsNone(self.zeile())
        self.assertEqual(self.schlaege(), [])

    def test_abbruch_beim_loesen_laesst_keine_sperre_stehen(self):
        """Der Abbruch trifft das Warten auf den Herzschlag oder das Lösen selbst."""
        sperre = takt._TaktSperre()
        self.assertTrue(sperre.nehmen())
        with mock.patch.object(sperre._schlag, "is_alive", return_value=True), mock.patch.object(sperre._schlag, "join", side_effect=KeyboardInterrupt), \
                self.assertRaises(KeyboardInterrupt):
            sperre.loesen()
        self.assertIsNone(self.zeile())
        sperre._schlag.join(timeout=10)

        sperre = takt._TaktSperre()
        self.assertTrue(sperre.nehmen())
        echt, abgebrochen = kern.sperre_loesen, []

        def einmal_abbrechen(*argumente):
            if not abgebrochen:
                abgebrochen.append(True)
                raise KeyboardInterrupt
            echt(*argumente)

        with mock.patch.object(kern, "sperre_loesen", einmal_abbrechen), self.assertRaises(KeyboardInterrupt):
            sperre.loesen()
        self.assertIsNone(self.zeile())
        self.assertEqual(self.schlaege(), [])

    def test_verlorene_sperre_wird_nicht_neu_angelegt(self):
        """Hat der neue Halter schon geendet, ist die Zeile weg. Der frühere nimmt sie nicht zurück: Seine Arbeitsliste ist alt."""
        alt = takt._TaktSperre()
        self.assertTrue(alt.nehmen())
        self.addCleanup(alt.loesen)
        kern.sperre_loesen(takt.TAKT_SPERRE, takt.TAKT_SPERRE)
        self.assertFalse(alt.haelt())
        self.assertIsNone(self.zeile())

    def test_wer_die_sperre_verloren_hat_startet_nichts(self):
        """Negativtest: Der frühere Halter wacht wieder auf, etwa nach dem Ruhezustand des Rechners. Er startet weder abgekoppelt noch im Block."""
        self.eingang("a1-po")

        def verlieren(m):
            self.uebernehmen_lassen()
            return []

        for abgekoppelt in (False, True):
            with self.subTest(abgekoppelt=abgekoppelt), mock.patch.object(takt, "_vormerkungen_ausfuehren", verlieren):
                daten = self.ok(takt.einmal(abgekoppelt=abgekoppelt))
                self.assertEqual(daten["gestartet"], [])
                self.assertIn(("a1-po", "takt_sperre_verloren"), [(u["agent"], u["grund"]) for u in daten["uebersprungen"]])
                self.assertEqual(self.claude.aufrufe(), [])
                self.assertEqual(self.zeile()["run"], "takt:anderer")
            kern.sperre_loesen(takt.TAKT_SPERRE, takt.TAKT_SPERRE)

    def test_verlust_zwischen_zwei_bloecken_haelt_den_naechsten_an(self):
        self.eingang("a1-po", "einheit-a-po")
        gestartet = []

        def starten(eintrag):
            gestartet.append(eintrag["agent"])
            self.uebernehmen_lassen()
            return {"art": eintrag["art"], "agent": eintrag["agent"], "gegenstand": eintrag["gegenstand"], "status": "DECIDED", "grund": None, "run": "L-x",
                    "is_error": False, "ursache": ""}

        with mock.patch.object(takt, "_starten", starten):
            daten = self.ok(takt.einmal(max_parallel=1, abgekoppelt=False))
        self.assertEqual(len(gestartet), 1)
        verloren = [u["agent"] for u in daten["uebersprungen"] if u["grund"] == "takt_sperre_verloren"]
        self.assertEqual(sorted(gestartet + verloren), ["a1-po", "einheit-a-po"])
        self.assertEqual(self.zeile()["run"], "takt:anderer")
