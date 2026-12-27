"""Nachbesserung S-483, Befund 1 und 3 (k7-Richtwert „Richtwert ≤ Planbudget ≤ B“, KA-Ziel „Ziel freigeben (mit B)“): Für B gab es keinen Schreibweg, die Tests
schrieben `zielfreigabe_b` nur per SQL. Eingeschaltet scheiterte deshalb jeder Planantrag an `b_fehlt`. Jetzt setzt der Gründer B im eigenen Terminal mit
`./firma planpruefer b-setzen <Z-n> --betrag <EUR> --mensch gruender`, einmal je Zielfreigabe. Die Zielfreigabe selbst ist hier Fixture, B nie. Alle Werte sind
Testwerte."""
import contextlib
import math
import os
import unittest
from unittest import mock

from test_handlung_weg import architekt
from test_planpruefung_schalter import befehl
import test_planpruefung

import handlung_weg
import kern
import planpruefung
import planung


class BSchreibweg(test_planpruefung.Aufbau):
    """Wie `test_planpruefung.Aufbau`, aber ohne B per SQL: Die erteilte Zielfreigabe A-900 steht, B setzt nur der neue Weg."""

    def b(self, betrag):
        super().b(None)

    def ziel(self):
        with kern.lesen() as db:
            return planung._ziele(db, self.p)[0]

    def b_lesen(self):
        with kern.lesen() as db:
            return planpruefung.freigabewert_eur(db, self.ziel())

    def zeilen(self):
        with kern.lesen() as db:
            return db.execute("SELECT COUNT(*) FROM zielfreigabe_b").fetchone()[0]

    def setzen(self, betrag, ziel=None, mensch="gruender"):
        with self.als(None):
            return planpruefung.b_setzen_mensch(mensch, ziel or self.ziel(), betrag)

    def test_s483_befund_b_schreibweg_gruender_setzt_b_und_der_antrag_geht(self):
        self.nein(self.beantragen(), "b_fehlt")
        with self.als(None):
            ausgabe = befehl("planpruefer", "b-setzen", self.ziel(), "--betrag", str(self.ZIELBUDGET_EUR), "--mensch", "gruender")
        self.assertTrue(ausgabe.startswith("DECIDED"), ausgabe)
        self.assertEqual(self.b_lesen(), self.ZIELBUDGET_EUR)
        eintrag = self.letzter("planpruefer.b_setzen")
        self.assertEqual((eintrag["agent"], eintrag["daten"]["freigabe"], eintrag["daten"]["b_eur"]), ("mensch:gruender", "A-900", self.ZIELBUDGET_EUR))
        self.ok(self.beantragen())

    def test_s483_befund_b_schreibweg_b_begrenzt_das_planbudget(self):
        self.ok(self.setzen(self.ZIELBUDGET_EUR - 1))
        antwort = self.nein(self.beantragen(), "budget_ueber_b")
        self.assertEqual(antwort["daten"]["b_eur"], self.ZIELBUDGET_EUR - 1)

    def test_s483_befund_b_schreibweg_nur_gruender_im_eigenen_terminal(self):
        for agent in ("stabs-agent", "unternehmensarchitekt", "a1-po", "einheit-a-po"):
            with self.subTest(agent=agent), self.als(agent):
                self.nein(planpruefung.b_setzen_mensch("gruender", self.ziel(), 100.0), "nur_gruender_terminal")
        for art in ("chat", "dauerauftrag", "vollmacht"):
            with self.subTest(art=art), kern.im_kontext(architekt(art)):
                self.nein(planpruefung.b_setzen_mensch("gruender", self.ziel(), 100.0), "nur_gruender_terminal")
        self.nein(self.setzen(100.0, mensch="sparring"), "nur_gruender_terminal")
        with self.als("stabs-agent"):
            ausgabe = befehl("planpruefer", "b-setzen", self.ziel(), "--betrag", "100")
        self.assertTrue(ausgabe.startswith("REFUSED nur_gruender_terminal"), ausgabe)
        self.assertEqual((self.b_lesen(), self.zeilen()), (None, 0))
        self.nein(self.beantragen(), "b_fehlt")

    def test_s483_befund_b_schreibweg_ungueltiger_betrag_ohne_vorgabewert(self):
        for wert in (None, 0, 0.0, -1.0, math.nan, math.inf, True, "100"):
            with self.subTest(wert=wert):
                self.nein(self.setzen(wert), "b_ungueltig")
        self.assertEqual((self.b_lesen(), self.zeilen()), (None, 0))

    def test_s483_befund_b_rundung_auf_null_ist_ungueltig_und_sperrt_nicht(self):
        """Nachbesserung S-483, Befund 3: Ein Betrag, der erst durch das Runden auf Cent 0 wird, wird mit `b_ungueltig` verweigert und legt keine Zeile an.
        Vorher bestand er die Prüfung, wurde als 0.0 gespeichert, `freigabewert_eur` las None (`b_fehlt`) und jeder weitere Aufruf scheiterte an
        `b_bereits_gesetzt`. Danach bleibt der Weg offen: Ein gültiger Betrag setzt B. Testwerte."""
        for wert in (0.004, 0.0049, 1e-9):
            with self.subTest(wert=wert):
                self.nein(self.setzen(wert), "b_ungueltig")
        self.assertEqual((self.b_lesen(), self.zeilen()), (None, 0))
        self.ok(self.setzen(self.ZIELBUDGET_EUR))
        self.assertEqual((self.b_lesen(), self.zeilen()), (self.ZIELBUDGET_EUR, 1))

    def test_s483_befund_b_schreibweg_nur_an_erteilter_zielfreigabe_und_einmal(self):
        self.nein(self.setzen(100.0, ziel="Z-999"), "zielfreigabe_fehlt")
        self.sql("UPDATE freigaben SET status = 'abgelehnt' WHERE id = 'A-900'")
        self.nein(self.setzen(100.0), "zielfreigabe_fehlt")
        self.sql("UPDATE freigaben SET status = 'erteilt' WHERE id = 'A-900'")
        self.ok(self.setzen(self.ZIELBUDGET_EUR))
        antwort = self.nein(self.setzen(self.ZIELBUDGET_EUR * 2), "b_bereits_gesetzt")
        self.assertEqual(antwort["daten"]["b_eur"], self.ZIELBUDGET_EUR)
        self.assertEqual((self.b_lesen(), self.zeilen()), (self.ZIELBUDGET_EUR, 1))

    @contextlib.contextmanager
    def sitzung(self):
        """Die Session des Architekten: Claude Code außerhalb der Firma (wie `test_s692_zwischenfreigabe.S692BefundTerminal.sitzung`)."""
        werte = {k: v for k, v in os.environ.items() if k not in ("COASE_AGENT", "COASE_RUN", "COASE_INSTANZ", "COASE_SITZUNG")}
        with mock.patch.dict(os.environ, {**werte, "CLAUDECODE": "1"}, clear=True), kern.im_kontext(None):
            yield

    def test_s483_befund_b_setzen_steht_bei_cli_nur_gruender(self):
        """Auftrag des Architekten 06.12., Punkt 2 (wie S-692, Befund 3): `planpruefer.b-setzen` ist eine Handlung nur für den Gründer im eigenen Terminal
        ohne Zeile in E16 (`AUFRUFSTELLEN` „planpruefung:b_setzen_mensch“: None) und steht deshalb in `handlung_weg.CLI_NUR_GRUENDER`."""
        self.assertIsNone(handlung_weg.AUFRUFSTELLEN["planpruefung:b_setzen_mensch"])
        self.assertIn("planpruefer.b-setzen", handlung_weg.CLI_NUR_GRUENDER)

    def test_s483_befund_b_setzen_architektenweg_ueber_cli_verweigert(self):
        """Auftrag des Architekten 06.12., Punkt 2 (wie S-692, Befund 1 und 3): Der Weg des Architekten über denselben Befehl verweigert
        `nur_gruender_terminal`; B bleibt ungesetzt, die Kette trägt kein DECIDED, der Planantrag scheitert weiter an `b_fehlt`."""
        with self.sitzung():
            ausgabe = befehl("planpruefer", "b-setzen", self.ziel(), "--betrag", str(self.ZIELBUDGET_EUR), "--als", "architekt",
                             "--chat-klausel", "Setze B für das Ziel.", "--chat-zeit", kern.jetzt_iso(), "--chat-sitzung", "s-1")
        self.assertTrue(ausgabe.startswith("REFUSED nur_gruender_terminal"), ausgabe)
        self.assertEqual((self.b_lesen(), self.zeilen()), (None, 0))
        self.assertEqual([e for e in self.kette() if e["art"] == "planpruefer.b_setzen" and e["ergebnis"] == "DECIDED"], [])
        self.nein(self.beantragen(), "b_fehlt")


if __name__ == "__main__":
    unittest.main()
