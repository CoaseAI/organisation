"""S-393 (G-48, R-2, H-28, GC-Z02, ON-k1 Kern): Die Plattform sendet Nachrichten als eigener Absender mit Code; ein Absender ohne Berechtigung wird verweigert."""
from test_launcher import LauferTest

import bus
import kern


class PlattformAbsender(LauferTest):
    def nachricht(self, kennung):
        with kern.lesen() as db:
            return dict(db.execute("SELECT * FROM nachrichten WHERE id = ?", (kennung,)).fetchone())

    def test_plattform_sendet_mit_code(self):
        with kern.transaktion() as db:
            kennung = bus.plattform_senden(db, "plattform", "stabs-agent", "info.system.notice", "v-s393", "Weckruf")
        zeile = self.nachricht(kennung)
        self.assertEqual((zeile["von"], zeile["an"], zeile["code"], zeile["decke"], zeile["status"]), ("plattform", "stabs-agent", "info.system.notice", "auto", "offen"))
        nachweise = [e for e in self.kette() if e["art"] == "bus.plattform_senden"]
        self.assertEqual(nachweise[-1]["daten"]["von"], "plattform")

    def test_eskalation_an_mensch(self):
        with kern.transaktion() as db:
            kennung = bus.plattform_senden(db, "takt", "gruender", "escalation.raise", "v-s393e", "Eskalation")
        self.assertEqual(self.nachricht(kennung)["decke"], "ask")

    def test_absender_ohne_berechtigung_verweigert(self):
        for absender in ("a1-po", "gruender", "unbekannt", ""):
            with self.subTest(absender=absender), self.assertRaises(kern.Verweigert) as r:
                with kern.transaktion() as db:
                    bus.plattform_senden(db, absender, "stabs-agent", "info.system.notice", "v-s393n")
            self.assertIn("absender_nicht_berechtigt", str(r.exception))
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM nachrichten WHERE vorgang = 'v-s393n'").fetchone()[0], 0)

    def test_code_und_empfaenger_werden_geprueft(self):
        faelle = [("kein.code", "stabs-agent", "code_unbekannt"), ("meeting.reschedule", "stabs-agent", "nur_ueber_termin_verschieben"),
                  ("info.system.notice", "niemand-da", "empfaenger_unbekannt")]
        for code, an, grund in faelle:
            with self.subTest(code=code), self.assertRaises(kern.Verweigert) as r:
                with kern.transaktion() as db:
                    bus.plattform_senden(db, "plattform", an, code, "v-s393c")
            self.assertIn(grund, str(r.exception))
