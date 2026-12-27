"""Z-40 k14, S-599 (D-18): Auch der Auftrag des Planprüfers ruht bei STOP und bei Sperre der Zielmittel. Die übrigen Fälle stehen in
tests/test_c_k14_eskalation.py (FristRuht, ClaimNachStop).

Dateiname in test_[a-j]*.py (Suite org-plattform)."""
from datetime import timedelta
from unittest import mock

import test_planfreigabe

import fristuhr
import kern
import launcher
import planpruefung


class PruefauftragRuht(test_planfreigabe.MitAntrag):
    def test_pruefauftrag_ruht_mit(self):
        with kern.im_kontext(kern.plattform_kontext("takt")):
            planpruefung.ausloesen()
        kern.konfiguration_setzen(planpruefer_frist_min=20)
        with kern.lesen() as db:
            beginn = kern.zeit_lesen(db.execute("SELECT ts FROM planpruef_auftraege").fetchone()["ts"].replace("Z", "+00:00"))

        def ueberfaellig(minute):
            with kern.lesen() as db, mock.patch.object(kern, "jetzt", return_value=beginn + timedelta(minutes=minute)):
                return bool(planpruefung.ueberfaellig(db, self.p))
        self.assertTrue(ueberfaellig(20))
        with mock.patch.object(kern, "jetzt", return_value=beginn + timedelta(minutes=5)):
            self.ok(launcher.stoppen())
        self.assertFalse(ueberfaellig(60))
        with mock.patch.object(kern, "jetzt", return_value=beginn + timedelta(minutes=65)), self.als(None):
            self.ok(launcher.oeffnen("gruender"))
        self.assertFalse(ueberfaellig(79))
        self.assertTrue(ueberfaellig(80))

    def test_pruefauftrag_ruht_bei_offenem_ticket_der_planung(self):
        """S-573 (D-1): Ein offenes Ticket hält die Frist des Prüfauftrags an; eines einer anderen Planung nicht."""
        with kern.im_kontext(kern.plattform_kontext("takt")):
            planpruefung.ausloesen()
        kern.konfiguration_setzen(planpruefer_frist_min=20)
        with kern.lesen() as db:
            beginn = kern.zeit_lesen(db.execute("SELECT ts FROM planpruef_auftraege").fetchone()["ts"].replace("Z", "+00:00"))
        for gegenstand, faelle in (("PL-999", ((20, True),)), (self.p, ((79, False), (80, True)))):
            for minute, tat in ((5, fristuhr.pause_beginnen), (65, fristuhr.pause_beenden)):
                with mock.patch.object(kern, "jetzt", return_value=beginn + timedelta(minutes=minute)), kern.transaktion() as db:
                    tat(db, "ticket", gegenstand, "tickets")
            for minute, soll in faelle:
                with kern.lesen() as db, mock.patch.object(kern, "jetzt", return_value=beginn + timedelta(minutes=minute)):
                    self.assertEqual(bool(planpruefung.ueberfaellig(db, self.p)), soll, (gegenstand, minute))

    def test_pruefauftrag_ruht_bei_sperre_der_zielmittel(self):
        with kern.im_kontext(kern.plattform_kontext("takt")):
            planpruefung.ausloesen()
        kern.konfiguration_setzen(planpruefer_frist_min=20)
        with kern.lesen() as db:
            beginn = kern.zeit_lesen(db.execute("SELECT ts FROM planpruef_auftraege").fetchone()["ts"].replace("Z", "+00:00"))
        for minute, tat in ((5, fristuhr.pause_beginnen), (65, fristuhr.pause_beenden)):
            with mock.patch.object(kern, "jetzt", return_value=beginn + timedelta(minutes=minute)), kern.transaktion() as db:
                tat(db, "zielmittel", self.ziel, "takt")
        for minute, soll in ((79, False), (80, True)):
            with kern.lesen() as db, mock.patch.object(kern, "jetzt", return_value=beginn + timedelta(minutes=minute)):
                self.assertEqual(bool(planpruefung.ueberfaellig(db, self.p)), soll, minute)
