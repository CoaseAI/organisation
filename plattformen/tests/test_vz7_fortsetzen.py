#!/usr/bin/env python3
"""S-1375 (F-322, VZ-7): `FORTSETZEN_MAX` ist 2 (Gründer 23.12.2026, ADR 125 Nachtrag).

(a) Zwei Fortsetzungen des T-PO wegen Rundengrenze, Deckel oder ohne Wirkung gehen durch, die dritte verweigert `grenze_fortsetzen`.
(b) Halt C zählt nicht mit; Gruender und das Sparring setzen nach der Weigerung weiter fort.
(c) Die Meldung des Takts nennt den Rest und eskaliert nicht, solange der T-PO noch darf; danach eskaliert sie."""
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from hilfe import FirmaTest  # noqa: E402

import backlog  # noqa: E402
import kern  # noqa: E402
import takt  # noqa: E402
from nachweis import entscheidung_buchen  # noqa: E402


class Vz7Basis(FirmaTest):
    def runden(self, story, n, agent="a1-autor-1"):
        for _ in range(n):
            with self.als(agent):
                self.ok(backlog.ziehen(story))
                self.ok(backlog.zurueckgeben(story, "geht nicht"))

    def fortsetzen(self, story):
        with self.als("a1-po"):
            beschluss = self.ok(entscheidung_buchen("team", f"{story} fortsetzen", ["fortsetzen", "anders schneiden"], "fortsetzen", "Begründung",
                                                    "eine Runde", "2026-12-31", ["lesen"], story))["id"]
            return backlog.fortsetzen(story, beschluss)

    def angehalten(self):
        story = self.story_bereit()
        self.runden(story, backlog.MAX_RUNDEN)
        return story

    def rest(self, story):
        with kern.lesen() as db:
            return backlog.fortsetzungen_rest(db, story)

    def meldung(self, story):
        with kern.lesen() as db:
            return takt._halt_meldung(db, db.execute("SELECT * FROM eintraege WHERE id = ?", (story,)).fetchone())


class ZweiFortsetzungen(Vz7Basis):
    def test_wert_ist_zwei(self):
        self.assertEqual(backlog.FORTSETZEN_MAX, 2)

    def test_rundengrenze_zwei_gehen_die_dritte_nicht(self):
        story = self.angehalten()
        for nummer in (1, 2):
            daten = self.ok(self.fortsetzen(story))
            self.assertEqual((daten["halt"], daten["zaehlt"]), (["runden"], True), nummer)
            self.assertEqual(self.rest(story), 2 - nummer)
            self.runden(story, 1)
        antwort = self.nein(self.fortsetzen(story), "grenze_fortsetzen")
        self.assertEqual(antwort["daten"]["hoechstens"], 2)

    def test_deckel_und_ohne_wirkung_zaehlen_in_dieselbe_grenze(self):
        story = self.story_bereit()
        kern.json_schreiben(kern.laufzeit() / "konfiguration.json", {"deckel_laeufe": 1})
        self.runden(story, 1)
        with kern.transaktion() as db:
            stand = db.execute("SELECT * FROM eintraege WHERE id = ?", (story,)).fetchone()
            db.execute("INSERT OR REPLACE INTO takt_versuche (schluessel, zustand, anzahl, gemeldet) VALUES (?, ?, ?, 1)",
                       (f"umsetzung::{story}", backlog.zustand(stand), takt.MAX_VERSUCHE))
        daten = self.ok(self.fortsetzen(story))
        self.assertEqual((daten["halt"], daten["zaehlt"]), (["ohne_wirkung"], True))
        self.assertEqual(self.rest(story), 1)
        with mock.patch.object(backlog, "deckel_erreicht", return_value=True):
            daten = self.ok(self.fortsetzen(story))
            self.assertEqual((daten["halt"], daten["zaehlt"]), (["deckel"], True))
            self.assertEqual(self.nein(self.fortsetzen(story), "grenze_fortsetzen")["daten"]["hoechstens"], 2)


class HaltCUndMenschen(Vz7Basis):
    def test_halt_c_zaehlt_nicht_mit(self):
        story = self.story_bereit()
        self.runden(story, 1, "a1-autor-1")
        self.runden(story, 1, "a1-autor-2")
        daten = self.ok(self.fortsetzen(story))
        self.assertEqual((daten["halt"], daten["zaehlt"]), (["alle_gaben_zurueck"], False))
        self.assertEqual(self.rest(story), 2)

    def test_menschen_setzen_nach_der_weigerung_fort(self):
        for mensch in ("gruender", "sparring"):
            with self.subTest(mensch):
                story = self.angehalten()
                for _ in range(2):
                    self.ok(self.fortsetzen(story))
                    self.runden(story, 1)
                self.nein(self.fortsetzen(story), "grenze_fortsetzen")
                with self.als(None):
                    daten = self.ok(backlog.fortsetzen_mensch(mensch, story, "weiter"))
                self.assertEqual((daten["halt"], daten["zaehlt"]), (["runden"], False))


class MeldungDesTakts(Vz7Basis):
    def test_nennt_den_rest_und_eskaliert_erst_nach_der_zweiten(self):
        story = self.angehalten()
        for rest in (2, 1):
            meldung = self.meldung(story)
            self.assertIn(f"noch {rest} von 2", meldung["meldung"])
            self.assertNotIn("eskalieren", meldung)
            self.ok(self.fortsetzen(story))
            self.runden(story, 1)
        meldung = self.meldung(story)
        self.assertTrue(meldung["eskalieren"])
        self.assertIn("seine Fortsetzungen sind verbraucht (höchstens 2, VZ-7)", meldung["meldung"])
        self.assertNotIn("noch 0 von", meldung["meldung"])


class WiderrufDerErweiterung(Vz7Basis):
    """Widerrufstest zum Eintrag in `internes Dokument`."""

    def test_s1375_wert_null_nimmt_die_fortsetzungen_zurueck(self):
        story = self.angehalten()
        with mock.patch.object(backlog, "FORTSETZEN_MAX", 0):
            self.assertEqual(self.nein(self.fortsetzen(story), "grenze_fortsetzen")["daten"]["hoechstens"], 0)
            meldung = self.meldung(story)
        self.assertTrue(meldung["eskalieren"])
        self.assertIn("seine Fortsetzungen sind verbraucht (höchstens 0, VZ-7)", meldung["meldung"])


if __name__ == "__main__":
    unittest.main()
