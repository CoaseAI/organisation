"""S-1646: der zweite Ausgang aus der Sperre, „Systematik ändern“. Der Konsequenzautomat ist ausgeschaltet; die Tests schalten ihn in ihrer Testfirma ein.

(a) Impuls nur mit Ursache am System und mindestens einer Aufgabe dagegen. (b) Die Meldung an die E-PO nennt beide Ausgänge. (c) Der Impuls-Termin lädt
genau das Tandem der Einheit und das Team der Story ein."""
import copy
import json
import unittest

from test_c_k3_automat import TAKT, AutomatTest

import backlog
import ergebnisse
import kern
import konsequenzautomat

KREIS = ["einheit-a-po", "einheit-a-teamcoach", "a1-po", "a1-teamcoach", "a1-autor-1", "a1-autor-2"]


class ImpulsAusgang(AutomatTest):
    def gesperrt(self):
        self.einschalten()
        story = self.story_bereit()
        self.runden(story, 2)
        return story

    def nichts_entstanden(self):
        for tabelle in ("story_impulse", "adhoc", "story_vorgaenger"):
            self.assertEqual(self.zeilen(f"SELECT * FROM {tabelle}"), [], tabelle)

    def termin(self, story, m):
        with kern.im_kontext(kern.plattform_kontext(TAKT)):
            self.assertEqual(konsequenzautomat.durchgang(m), [(story, "impuls")])
        (teilnehmer,), = self.zeilen("SELECT teilnehmer FROM termine WHERE story = ?", story)
        return json.loads(teilnehmer)

    def test_a_ohne_ursache_oder_aufgabe_verweigert(self):
        story = self.gesperrt()
        self.impuls_verweigert("pflichtfeld_leer:ursache", story, self.ADHOC, ursache="")
        self.impuls_verweigert("ursache_unbekannt", story, self.ADHOC, ursache="laune")
        self.impuls_verweigert("pflichtfeld_leer:adhoc", story)
        self.nichts_entstanden()
        self.assertEqual(self.sperre(story), "gesperrt_impuls")

    def test_a_ursache_einer_rueckgabe_ist_keine_ursache_am_system(self):
        story = self.gesperrt()
        for ursache in ergebnisse.URSACHEN:
            with self.subTest(ursache=ursache), self.assertRaises(kern.Verweigert) as r:
                self.impuls(story, self.ADHOC, ursache=ursache)
            self.assertEqual((r.exception.grund, r.exception.daten["erlaubt"]), ("ursache_unbekannt", list(konsequenzautomat.SYSTEM_URSACHEN)))
        self.nichts_entstanden()

    def test_a_mit_ursache_und_aufgabe_gilt(self):
        story = self.gesperrt()
        impuls = self.impuls(story, self.ADHOC, ursache="werkzeug")
        self.assertEqual(self.zeilen("SELECT id, ursache FROM story_impulse"), [(impuls, "werkzeug")])
        self.assertEqual(len(self.zeilen("SELECT id FROM adhoc WHERE impuls = ?", impuls)), 1)

    def test_s1698_werkzeugbeschreibung_nennt_die_angenommenen_ursachen(self):
        """Die ganze Aufzählung, nicht einzelne Wörter: „regel“ oder „werkzeug“ stünden sonst auch zufällig im Text."""
        beschreibung = backlog.konsequenz_impuls_geben.werkzeug["description"]
        self.assertIn(f"einer von {', '.join(konsequenzautomat.SYSTEM_URSACHEN)} (", beschreibung)
        self.assertNotIn("Liste der Rückgabe-Ursachen", beschreibung)

    def test_b_meldung_an_e_po_nennt_beide_ausgaenge(self):
        story = self.gesperrt()
        self.assertEqual(self.durchgang(), [(story, "impuls")])
        (text,), = self.zeilen("SELECT inhalt FROM nachrichten WHERE vorgang = ? AND an = 'einheit-a-po' AND code = 'auftrag_an'", story)
        for teil in ("Zwei Ausgänge", "neu schneiden", "Systematik ändern", "Ursache am System", "mindestens eine Aufgabe dagegen", *konsequenzautomat.SYSTEM_URSACHEN):
            self.assertIn(teil, text)

    def test_c_termin_genau_tandem_und_team_der_story(self):
        """Die Einheit hat ein zweites Team: Weder dessen T-PO noch dessen T-AM oder Umsetzung sind eingeladen."""
        story = self.gesperrt()
        m = copy.deepcopy(kern.modell())
        m["teams"]["A2"] = {**m["teams"]["A1"], "id": "A2", "po_agent": "q1-po", "teamcoach_agent": "q1-teamcoach", "umsetzung": ["q1-controller-1"]}
        m["units"]["A"]["teams"] = ["A1", "A2"]
        self.assertEqual(self.termin(story, m), KREIS)

    def test_c_negativ_archivierte_fehlen(self):
        story = self.gesperrt()
        m = copy.deepcopy(kern.modell())
        m["agents"]["a1-autor-2"]["status"] = "archiviert"
        self.assertEqual(self.termin(story, m), [a for a in KREIS if a != "a1-autor-2"])


if __name__ == "__main__":
    unittest.main()
