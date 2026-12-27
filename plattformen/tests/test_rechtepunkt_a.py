"""OPL-205 (S-1168, ADR 2026-12-21-opl-205): Ablehnen einer Planung auch mit Chat-Klausel des Architekten (Zeile E16-01a).

Vier Fälle: Chat-Klausel lehnt eine Planung ab (DECIDED); Chat-Klausel erteilt eine Planung (REFUSED nur_gruender_terminal); Chat-Klausel lehnt ein Ziel ab (REFUSED
nur_gruender_terminal); nur Vollmacht lehnt eine Planung ab (REFUSED nur_gruender_terminal). Dazu der Dauerauftrag, der wie bisher verweigert wird."""
from unittest import mock

import test_wochenbudget

import handlung_weg
import kern

KLAUSEL = "Lehne die Planung ab."
SITZUNG = "session_opl205"


class RechtepunktA(test_wochenbudget.PlanfreigabeTest):
    def chat(self, aktion, antrag, *extra):
        with self.architekt_sitzung():
            return self.firma("freigabe", aktion, antrag, "--mensch", "gruender", "--als", "architekt", "--chat-klausel", KLAUSEL, "--chat-zeit", kern.jetzt_iso(),
                              "--chat-sitzung", SITZUNG, *extra)

    def test_1_chat_klausel_lehnt_planung_ab(self):
        p, antrag = self.beantragt()
        code, text = self.chat("ablehnen", antrag, "--grund", "nein", "--impuls", "ziele")
        self.assertEqual(code, 0, text)
        self.assertEqual(self.status(antrag), "abgelehnt")
        self.assertEqual(self.letzter("freigabe.ablehnen")["ergebnis"], "DECIDED")

    def test_2_chat_klausel_erteilt_planung_nicht(self):
        p, antrag = self.beantragt()
        self.verweigert(self.chat("erteilen", antrag), "nur_gruender_terminal")
        self.assertEqual(self.status(antrag), "offen")

    def test_3_chat_klausel_lehnt_ziel_nicht_ab(self):
        _, antrag = self.beantragt()
        with kern.transaktion() as db:  # Probe: dieselbe Freigabe als Art ziel; die Bindung greift vor jeder weiteren Prüfung
            db.execute("UPDATE freigaben SET art = 'ziel' WHERE id = ?", (antrag,))
        antwort = self.chat("ablehnen", antrag, "--grund", "nein")
        self.verweigert(antwort, "nur_gruender_terminal")
        self.assertEqual(self.status(antrag), "offen")

    def test_4_nur_vollmacht_lehnt_planung_nicht_ab(self):
        with mock.patch.object(kern, "architekt_auftrag", return_value={"art": "vollmacht", "fassung": "x"}):
            with self.assertRaises(kern.Verweigert) as weigerung:
                handlung_weg.architektenweg_pruefen("freigabe.ablehnen", "planung")
        self.assertEqual(weigerung.exception.grund, "nur_gruender_terminal")

    def test_dauerauftrag_lehnt_planung_nicht_ab(self):
        with mock.patch.object(kern, "architekt_auftrag", return_value={"art": "dauerauftrag", "id": "DA-1"}):
            with self.assertRaises(kern.Verweigert) as weigerung:
                handlung_weg.architektenweg_pruefen("freigabe.ablehnen", "planung")
        self.assertEqual((weigerung.exception.grund, weigerung.exception.daten["zeile"]), ("nur_gruender_terminal", "E16-01a"))

    def test_zeilen(self):
        self.assertEqual(handlung_weg.zeile_fuer("freigabe.ablehnen", "planung")["id"], "E16-01a")
        self.assertEqual(handlung_weg.zeile_fuer("freigabe.erteilen", "planung")["id"], "E16-01")
        self.assertEqual(handlung_weg.zeile_fuer("freigabe.ablehnen", "ziel")["id"], "E16-01")
        self.assertTrue(handlung_weg.ZEILEN["E16-01a"]["stab_sitzung"])
