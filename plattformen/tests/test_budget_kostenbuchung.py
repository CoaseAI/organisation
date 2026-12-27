"""S-923 (Q-5, D-1831): Budget- und Kostenbuchung korrekt belegt.

Regeln: Unbekannte Kosten buchen den Deckel (`kosten_unbekannt` gesetzt); eine Rücknahme geht nie unter den Verbrauch (REFUSED `zielmittel_unter_verbrauch`);
`zielmittel_ausloesen` wirft nie. Fixture wie test_zielmittelregel: B = 100, f = 2, eur_je_usd = 0,5.
Vermerk Runde 6: Neumessung nach einem fremden Race (maintenance.lock in test_s723_werkzeugschritte); Inhalt der Tests unverändert."""
import json
import unittest
from unittest import mock

import test_zielmittelregel as zm

import controlling
import freigabe
import kern
import launcher


class BudgetKostenbuchung(zm.Basis):

    def test_q5_ruecknahme_unter_verbrauch_verweigert(self):
        """BF-479: Der Weg der Freigabe (`freigabe.ablehnen` einer erteilten budget-Freigabe der Ebene ziel, `_zuruecknehmen`), nicht `plan_setzen_mensch`.
        Erteilt 100 -> 200, Verbrauch 150, Rücknahme auf den Vorbetrag 100: REFUSED, Budget bleibt 200."""
        self.ok(self.zielmittel_setzen(100))
        with kern.transaktion() as db:
            planung_id = controlling.budget_planung(db, self.ziel)
            jetzt = kern.jetzt_iso()
            db.execute("INSERT INTO freigaben (id, art, gegenstand, was, warum, risiko, rollback, nachweis, von, status, mensch, grund, vorher, erstellt, entschieden) "
                       "VALUES ('A-923', 'budget', ?, 'w', 'w', 'r', 'r', 'n', 'stabs-agent', 'erteilt', 'sparring', '', ?, ?, ?)",
                       (json.dumps({"ebene": "ziel", "id": self.ziel, "topf": "betrieb", "betrag": 200}),
                        json.dumps({"betrag": 100.0, "planung": planung_id}), jetzt, jetzt))
        self.ok(self.zielmittel_setzen(200))  # die Wirkung der Erteilung
        self.buchen(300)  # 150,00 EUR Verbrauch
        with self.als(None):
            self.nein(freigabe.ablehnen("A-923", "gruender", "Rücknahme"), "zielmittel_unter_verbrauch")
        self.assertEqual(self.zielmittel(), 200.0)
        self.nein(self.zielmittel_setzen(100), "zielmittel_unter_verbrauch")  # auch der Direktweg
        self.assertEqual(self.zielmittel(), 200.0)
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT status FROM freigaben WHERE id = 'A-923'").fetchone()["status"], "erteilt")

    def test_q5_exit0_abgeschnittenes_json_bucht_deckel(self):
        ergebnis = launcher._ergebnis_lesen('{"type":"result","total_cost', "", 0, False, 2.5)
        self.assertEqual(ergebnis["total_cost_usd"], 2.5)
        self.assertTrue(ergebnis["kosten_unbekannt"])
        self.assertTrue(ergebnis["is_error"])

    def test_q5_abbruch_bucht_deckel_und_markiert(self):
        ergebnis = launcher._ergebnis_lesen("", "", 1, True, 3.0)
        self.assertEqual(ergebnis["total_cost_usd"], 3.0)
        self.assertTrue(ergebnis["kosten_unbekannt"])
        self.assertTrue(ergebnis["kosten_geschaetzt"])

    def test_q5_zielmittel_fehlen_laesst_budget_unveraendert(self):
        self.schalter_fixture("G-35")
        self.erschoepft(300)
        self.weigert("zielmittel_fehlen", self.anwenden, "weiterentwicklung")
        self.assertEqual(self.zielmittel(), 150.0)
        self.assertIsNone(self.zielmittel("weiterentwicklung"))

    def test_q5_d_fehlt_laesst_budget_unveraendert(self):
        self.schalter_fixture("G-35")
        self.erschoepft(300)
        kern.konfiguration_setzen(deckel_faktor_f=None)
        self.weigert("d_fehlt", self.anwenden)
        self.assertEqual(self.zielmittel(), 150.0)

    def test_q5_ausloesen_wirft_nie_bei_d_fehlt(self):
        self.schalter_fixture("G-35")
        self.erschoepft(300)
        kern.konfiguration_setzen(deckel_faktor_f=None)
        self.assertEqual(controlling.zielmittel_ausloesen(self.ziel, "betrieb"), {"ergebnis": "verweigert", "grund": "d_fehlt"})
        with mock.patch.object(controlling, "rest_im_ziel", side_effect=RuntimeError("kaputt")):
            antwort = controlling.zielmittel_ausloesen(self.ziel, "betrieb")
        self.assertEqual(antwort["ergebnis"], "verweigert")
        self.assertEqual(self.zielmittel(), 150.0)


if __name__ == "__main__":
    unittest.main()
