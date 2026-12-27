"""S-1245 (F-305, R0.20; Ersatz für S-1053): Negativtests Q-7 (Merge-Queue und Reservierung unter Störung) und Q-8 (übrige fachliche Weigerungen der Queue).
Jeder Test stört genau eine Voraussetzung und prüft, dass die Queue weder abstürzt noch einen falschen Halter setzt. Basisklassen aus test_merge_queue."""
import copy
import unittest

import test_merge_queue  # als Modul, damit dessen Testklassen hier nicht noch einmal laufen

import kern
import mergequeue
from test_prueflauf import PRODUKT

LEER = {"enden": [], "halter": {}, "neu": [], "release": [], "release_aus": [], "verfallen": [], "pausen": []}


class Q7Stoerung(test_merge_queue.QueueTest):
    """Q-7: Störung der Queue."""

    def anzahl_reservierungen(self):
        with kern.lesen() as db:
            return db.execute("SELECT COUNT(*) FROM merge_reservierungen").fetchone()[0]

    def test_negativ_ohne_frist_im_modell_reserviert_niemand(self):
        a, b, _, _ = self.beide_berichtet()
        modell = copy.deepcopy(kern.modell())
        modell.setdefault("platforms", {}).setdefault("merge_queue", {}).pop("reservierung_frist_s", None)
        with kern.lesen() as db:
            self.assertEqual(mergequeue.plan(db, modell), LEER)

    def test_negativ_ungueltige_frist_gilt_als_keine(self):
        for wert in (0, -1, "60", 1.5, None, True):
            with self.subTest(wert=wert):
                self.assertIsNone(mergequeue.frist_s({"platforms": {"merge_queue": {"reservierung_frist_s": wert}}}))
        self.assertIsNone(mergequeue.frist_s({}))

    def test_negativ_verlorener_berichtsstand_beendet_die_reservierung_und_der_naechste_rueckt_nach(self):
        a, b, _, _ = self.beide_berichtet()
        self.assertEqual(self.halter(), {PRODUKT: a})
        self.sql("DELETE FROM berichtsstaende WHERE story = ?", a)
        self.fortschreiben()
        self.assertEqual(self.halter(), {PRODUKT: b})

    def test_negativ_zweimal_fortschreiben_aendert_nichts(self):
        self.beide_berichtet()
        self.fortschreiben()
        vorher, anzahl = self.halter(), self.anzahl_reservierungen()
        self.fortschreiben()
        self.assertEqual((self.halter(), self.anzahl_reservierungen()), (vorher, anzahl))

    def test_negativ_einreihen_doppelt_haelt_nur_einen_platz(self):
        a, _ = self.zwei_stories()
        for _ in range(3):
            with kern.transaktion() as db:
                mergequeue.einreihen(db, a, 1)
        self.assertEqual(self.anzahl("merge_warteschlange", a), 1)

    def test_negativ_ablauf_der_frist_gibt_den_platz_frei_und_stellt_hinten_an(self):
        a, b, _, _ = self.beide_berichtet()
        frist = mergequeue.frist_s(kern.modell())
        self.spaeter(frist + 1)
        self.fortschreiben()
        self.assertNotEqual(self.halter().get(PRODUKT), a)


class Q8Weigerung(test_merge_queue.QueueTest):
    """Q-8: fachliche Weigerungen ohne Nebenwirkung."""

    def test_negativ_zweite_story_kann_nicht_abgenommen_werden_solange_a_haelt(self):
        a, b, _, _ = self.beide_berichtet()
        self.bis_pruefungen(b)
        vorher = self.eintrag(b)["status"]
        self.nein(self.abnehmen(b), "hauptzweig_reserviert")
        self.assertEqual(self.eintrag(b)["status"], vorher)


if __name__ == "__main__":
    unittest.main()
