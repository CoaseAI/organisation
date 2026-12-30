"""Z-40 k3: der Konsequenzautomat (`konsequenzautomat.py`, Daten `konsequenzen.json`). Er ist ausgeschaltet; die Tests schalten ihn in ihrer Testfirma ein.

Dateiname in test_[a-j]*.py (Suite org-plattform)."""
import ast
import contextlib
import contextvars
import importlib
import inspect
import io
import json
import os
import re
import sqlite3
import unittest
from datetime import timedelta
from pathlib import Path
from unittest import mock

import test_prueflauf
from hilfe import FirmaTest, schreibe_json
from nachweis import entscheidung_buchen
from test_handlung_weg import architekt
from test_launcher import LauferTest

import adhoc
import architekt_lage
import backlog
import cli
import dauerauftrag
import ergebnisse
import fristuhr
import handlung_weg
import is_alive
import kern
import konsequenzautomat
import konsequenzen
import planlinter
import planung
import profile
import prueflauf
import takt
import vergabe
import vollmacht
from test_b_k4_planlinter import TorFall

TAKT = "takt"


class AutomatTest(FirmaTest):
    def einschalten(self, **werte):
        schreibe_json(kern.konfiguration_pfad(), {konsequenzautomat.SCHALTER: True, **werte})

    def runden(self, story, n, agent="a1-autor-1"):
        for _ in range(n):
            with self.als(agent):
                self.ok(backlog.ziehen(story))
                self.ok(backlog.zurueckgeben(story, "geht nicht"))

    def eintrag(self, story):
        with kern.lesen() as db:
            return db.execute("SELECT * FROM eintraege WHERE id = ?", (story,)).fetchone()

    def setze(self, story, **werte):
        with kern.transaktion() as db:
            db.execute(f"UPDATE eintraege SET {', '.join(f'{k} = ?' for k in werte)} WHERE id = ?", (*werte.values(), story))

    def sperre(self, story):
        with kern.lesen() as db:
            return konsequenzautomat.sperre(db, self.eintrag(story))

    def ziehen(self, story, agent="a1-autor-1"):
        with self.als(agent):
            return backlog.ziehen(story)

    def im_takt(self, story):
        """(Agenten, die der Takt an der Story zur Umsetzung weckt, Gründe, aus denen er sie überspringt)"""
        arbeit, uebersprungen = takt.faellige_arbeit()
        return [a["agent"] for a in arbeit if a["gegenstand"] == story], [u["grund"] for u in uebersprungen if u["gegenstand"] == story]

    def durchgang(self):
        with kern.im_kontext(kern.plattform_kontext(TAKT)):
            return konsequenzautomat.durchgang(kern.modell())

    def zeilen(self, sql, *werte):
        with kern.lesen() as db:
            return [tuple(z) for z in db.execute(sql, werte).fetchall()]

    def auftraege(self, story):
        return [z[0] for z in self.zeilen("SELECT an FROM nachrichten WHERE vorgang = ? AND von = 'plattform' AND code = 'auftrag_an' ORDER BY rowid", story)]

    ADHOC = {"was": "Testdaten klären", "erwartet": "Testdaten liegen vor", "erwartet_typ": "befund", "empfaenger": "a1-po"}

    def adhoc(self, story):
        """Gibt den Impuls mit einem Adhoc-Task und liefert dessen Kennung."""
        (kennung,), = self.zeilen("SELECT id FROM adhoc WHERE impuls = ?", self.impuls(story, self.ADHOC))
        return kennung

    def impuls(self, story, *adhoc, akteur="einheit-a-po", ursache="regel"):
        eintrag = self.eintrag(story)
        erwartet = konsequenzautomat.rote_iterationen(eintrag) if eintrag else 0
        with mock.patch.object(konsequenzautomat, "impuls_recht", lambda db: True), self.als(akteur), kern.transaktion() as db:
            return konsequenzautomat.impuls_geben(db, story, akteur, ursache, adhoc, erwartet=erwartet)

    def impuls_verweigert(self, grund, *args, **kwargs):
        with self.assertRaises(kern.Verweigert) as r:
            self.impuls(*args, **kwargs)
        self.assertEqual(r.exception.grund, grund)

    def nach_impuls(self, story):
        """I2 rot, Impuls gegeben, sein Adhoc-Task abgenommen: I3 ist frei."""
        self.runden(story, 2)
        kennung = self.adhoc(story)
        self.setze(kennung, status="abgenommen")


class Ausgeschaltet(AutomatTest):
    def test_negativ_ohne_schalter_sperrt_und_bucht_er_nichts(self):
        story = self.story_bereit()
        self.runden(story, 3)
        for werte in ({}, {konsequenzautomat.SCHALTER: False}, {konsequenzautomat.SCHALTER: "true"}, {konsequenzautomat.SCHALTER: 1}):
            with self.subTest(werte=werte):
                schreibe_json(kern.konfiguration_pfad(), werte)
                self.assertEqual((self.sperre(story), self.durchgang()), ("", []))
        self.assertEqual(self.im_takt(story), (["a1-autor-2"], []))
        self.ok(self.ziehen(story, "a1-autor-2"))
        self.assertEqual(self.zeilen("SELECT * FROM konsequenz_schritte"), [])

    def test_negativ_impuls_ohne_schalter_und_ohne_recht(self):
        story = self.story_bereit()
        self.runden(story, 2)
        with self.als("einheit-a-po"), kern.transaktion() as db, self.assertRaises(kern.Verweigert) as r:
            konsequenzautomat.impuls_geben(db, story, "einheit-a-po", "regel", ["AH-1"])
        self.assertEqual(r.exception.grund, "automat_ausgeschaltet")
        self.einschalten()
        with kern.lesen() as db:
            self.assertIs(konsequenzautomat.impuls_recht(db), False, "ausgeliefert ohne Zeile im Schalter")
        for akteur in ("einheit-a-po", "einheit-a-teamcoach", "a1-po", "stabs-agent"):
            with self.subTest(akteur=akteur), self.als(akteur), kern.transaktion() as db, self.assertRaises(kern.Verweigert) as r:
                konsequenzautomat.impuls_geben(db, story, akteur, "regel", ["AH-1"])
            self.assertEqual(r.exception.grund, "impuls_ohne_recht")


class Tabelle(AutomatTest):
    def test_t69_sperre_und_impuls_nach_i2(self):
        """T-69: Die Story erreicht I2, das Team arbeitet weiter. Ziehen (auch der Lauf von Hand) und Takt verweigern, die Einheit wird je Stelle einmal geweckt."""
        self.einschalten()
        story = self.story_bereit()
        self.runden(story, 1)
        self.assertEqual((self.sperre(story), self.im_takt(story)), ("", (["a1-autor-2"], [])))  # nach I1 folgt I2
        self.assertEqual(self.durchgang(), [(story, "iteration")])
        self.assertEqual(self.auftraege(story), [])
        self.runden(story, 1)
        self.assertEqual(self.im_takt(story), ([], ["gesperrt_impuls"]))
        for agent in ("a1-autor-1", "a1-autor-2"):
            self.assertEqual(self.nein(self.ziehen(story, agent), "gesperrt_impuls")["daten"]["rote_iterationen"], 2)
        self.assertEqual(self.durchgang(), [(story, "impuls")])
        self.assertEqual(self.durchgang(), [])
        self.assertEqual(self.auftraege(story), ["einheit-a-po", "einheit-a-teamcoach"])
        termine = self.zeilen("SELECT teilnehmer, runden, status FROM termine WHERE story = ? AND thema LIKE 'Impuls %'", story)
        kreis = ["einheit-a-po", "einheit-a-teamcoach", "a1-po", "a1-teamcoach", "a1-autor-1", "a1-autor-2"]  # S-1646: Tandem der Einheit und Team der Story
        self.assertEqual([(json.loads(t), r, s) for t, r, s in termine], [(kreis, 1, "angefragt")])
        daten = self.letzter("konsequenz.schritt")["daten"]
        self.assertEqual((daten["zeile"], daten["rote_iterationen"], len(daten["nachrichten"])), ("nach_i2", 2, 2))

    def test_i3_erst_nach_erfuelltem_adhoc_dann_onhold(self):
        self.einschalten()
        story = self.story_bereit()
        self.runden(story, 2)
        self.durchgang()
        kennung = self.adhoc(story)
        self.nein(self.ziehen(story), "vorgaenger_offen")
        self.setze(kennung, status="verworfen")  # die Kante ist frei, der Adhoc-Task aber nicht erfüllt
        self.nein(self.ziehen(story), "gesperrt_impuls")
        self.setze(kennung, status="abgenommen")
        self.runden(story, 1)
        self.assertEqual((self.sperre(story), self.im_takt(story)), ("gesperrt_konsequenz", ([], ["gesperrt_konsequenz"])))
        self.nein(self.ziehen(story), "gesperrt_konsequenz")
        self.assertEqual(self.durchgang(), [(story, "onhold")])
        self.assertEqual(self.durchgang(), [])
        self.assertEqual(self.auftraege(story), ["einheit-a-po", "einheit-a-teamcoach", "einheit-a-po"])
        self.assertEqual(self.eintrag(story)["status"], "zurueck", "onhold schreibt nur S-460")

    def test_wechsel_nur_wenn_moeglich(self):
        self.einschalten()
        story = self.story_bereit()
        self.nach_impuls(story)
        self.runden(story, 1)
        with mock.patch.object(konsequenzautomat, "wechsel_moeglich", return_value=True):
            self.assertEqual(self.sperre(story), "gesperrt_konsequenz")
            self.assertEqual(self.durchgang(), [(story, "wechsel")])

    def test_tabelle_p5_ausnahme(self):
        """P5 ist die eine Ausnahme ohne Konsequenz; der Automat wählt sie nie und leitet keine Runde 4 daraus ab."""
        ausnahmen = [z for z in konsequenzen.pruefen() if "ausnahme" in z]
        self.assertEqual([(z["id"], z["ausnahme"], "konsequenz" in z) for z in ausnahmen], [("p5", "P5", False)])
        self.assertIn("keine Runde 4", ausnahmen[0]["offen"])
        self.assertIn("gescheiterten Ansatzwechsel", ausnahmen[0]["offen"])
        self.einschalten()
        story = self.story_bereit()
        self.nach_impuls(story)
        self.runden(story, 1)
        with kern.lesen() as db:
            self.assertEqual(konsequenzautomat.bestimmen(db, self.eintrag(story))["id"], "nach_i3_onhold")
        self.setze(story, runde=7)
        with kern.lesen() as db:
            self.assertEqual(konsequenzautomat.bestimmen(db, self.eintrag(story))["konsequenz"], "onhold")

    def test_negativ_impuls(self):
        self.einschalten()
        story = self.story_bereit()
        self.impuls_verweigert("eintrag_unbekannt", "S-999", "AH-1")
        self.runden(story, 1)
        self.impuls_verweigert("status_falsch", story, self.ADHOC)
        self.runden(story, 1)
        for fremd in ("a1-po", "a1-teamcoach", "a1-autor-1", "stabs-agent", "einheit-q-po"):
            with self.subTest(fremd=fremd):
                self.impuls_verweigert("nicht_tandem_der_einheit", story, self.ADHOC, akteur=fremd)
        self.impuls_verweigert("pflichtfeld_leer:ursache", story, self.ADHOC, ursache="")
        self.impuls_verweigert("ursache_unbekannt", story, self.ADHOC, ursache="laune")
        self.impuls_verweigert("pflichtfeld_leer:adhoc", story)
        for falsch in ("AH-9", story, {**self.ADHOC, "blockiert": "S-999"}, {k: v for k, v in self.ADHOC.items() if k != "empfaenger"}):
            self.impuls_verweigert("adhoc_ungueltig", story, self.ADHOC, falsch)
        self.impuls_verweigert("empfaenger_unbekannt", story, self.ADHOC, {**self.ADHOC, "empfaenger": "niemand"})
        self.impuls_verweigert("erwartet_platzhalter", story, {**self.ADHOC, "erwartet": "tbd"})
        for tabelle in ("story_impulse", "adhoc", "story_vorgaenger"):
            self.assertEqual(self.zeilen(f"SELECT * FROM {tabelle}"), [], "Ist ein Adhoc-Task ungültig, entsteht nichts")
        with self.als("stabs-agent"), kern.transaktion() as db:  # ein Adhoc-Task ohne Impuls erfüllt keinen
            lose = adhoc.anlegen(db, "einheit-a-po", "Nebensache", "geklärt", "a1-po", story)
        self.setze(lose, status="abgenommen")
        self.assertEqual(self.sperre(story), "gesperrt_impuls")
        neu = self.impuls(story, self.ADHOC, akteur="einheit-a-teamcoach")
        (kennung,), = self.zeilen("SELECT id FROM adhoc WHERE impuls = ?", neu)
        self.assertEqual(self.zeilen("SELECT vorgaengerin FROM story_vorgaenger WHERE story = ? AND vorgaengerin != ?", story, lose), [(kennung,)])
        self.assertEqual(self.zeilen("SELECT id, story, rote_iterationen, ursache, von FROM story_impulse"), [(neu, story, 2, "regel", "einheit-a-teamcoach")])
        self.assertEqual(self.letzter("konsequenz.impuls")["daten"]["adhoc"], [kennung])
        self.impuls_verweigert("impuls_schon_gegeben", story, self.ADHOC)
        self.setze(kennung, status="abgenommen")
        self.impuls_verweigert("status_falsch", story, self.ADHOC)

    def test_negativ_zweiter_impuls_derselben_iteration(self):
        self.einschalten()
        story = self.story_bereit()
        self.runden(story, 2)
        kennung = self.adhoc(story)
        self.impuls_verweigert("impuls_schon_gegeben", story, self.ADHOC)
        self.assertEqual(self.zeilen("SELECT id FROM adhoc"), [(kennung,)])

    def test_negativ_ohne_rote_iteration_frei(self):
        """Automatische Rückgaben und Rückgaben in der Wartezeit zählen nicht; die Tabelle wird dann gar nicht gefragt."""
        self.einschalten()
        story = self.story_bereit()
        self.setze(story, status="zurueck", runde=4, auto_rueckgaben=2, warte_rueckgaben=1)
        self.assertEqual((self.sperre(story), self.durchgang()), ("", []))
        self.ok(self.ziehen(story))

    def test_negativ_kaputte_tabelle_sperrt(self):
        self.einschalten()
        story = self.story_bereit()
        self.runden(story, 1)
        with mock.patch.object(konsequenzen, "laden", return_value={"zeilen": []}):
            self.assertEqual(self.sperre(story), "konsequenz_unbestimmt")
            self.nein(self.ziehen(story), "konsequenz_unbestimmt")
            with self.assertRaises(kern.Verweigert):
                self.durchgang()
        self.assertEqual(self.zeilen("SELECT * FROM konsequenz_schritte"), [])

    def test_negativ_formlose_daten_sperren_statt_den_takt_abzubrechen(self):
        """Kein gültiges JSON, keine Datei, falsche Formen: gesperrt ist die Story mit roter Iteration, die andere vergibt der Takt weiter."""
        self.einschalten()
        story, andere = self.story_bereit(), self.story_bereit()
        self.runden(story, 1)
        formen = [{"return_value": []}, {"return_value": None}, {"side_effect": json.JSONDecodeError("kaputt", "", 0)}, {"side_effect": OSError("weg")}]
        for aendern in (lambda d: d["codes"]["schritte"].update(impuls="auftrag_an"), lambda d: d["codes"]["schritte"]["impuls"].update(code=["auftrag_an"]),
                        lambda d: d["codes"]["schritte"]["impuls"].update(an=[["po_agent"]]), lambda d: d["codes"]["rueckgaben"].update(infra=[["agent"]]),
                        lambda d: d.update(codes=[])):
            daten = konsequenzen.laden()
            aendern(daten)
            formen.append({"return_value": daten})
        for form in formen:
            with self.subTest(form=str(form)[:80]), mock.patch.object(konsequenzen, "laden", **form):
                self.nein(self.ziehen(story), "konsequenz_unbestimmt")
                self.assertEqual(self.im_takt(story), ([], ["konsequenz_unbestimmt"]))
                self.assertTrue(self.im_takt(andere)[0])

    def test_negativ_ohne_e_po_kein_schritt_die_sperre_bleibt(self):
        self.einschalten()
        story = self.story_bereit()
        self.runden(story, 2)
        kern.json_schreiben(kern.overlay_ordner() / "einheit-a-teamcoach.json", {"id": "einheit-a-teamcoach", "status": "archiviert"})
        with self.assertRaises(kern.Verweigert) as r:
            self.durchgang()
        self.assertEqual(r.exception.grund, "empfaenger_unbekannt")
        self.assertEqual((self.zeilen("SELECT * FROM konsequenz_schritte"), self.auftraege(story), self.sperre(story)), ([], [], "gesperrt_impuls"))

    def test_laufender_claim_bleibt_die_sperre_gilt_erst_beim_ziehen(self):
        story = self.story_bereit()
        self.runden(story, 2)
        fence = self.ok(self.ziehen(story, "a1-autor-2"))["fence"]
        self.einschalten()
        self.assertEqual(self.durchgang(), [])
        with self.als("a1-autor-2"):
            self.ok(backlog.bericht_abgeben(story, fence, "fertig", ["beleg.txt"]))

    def test_altbestand_endet_nicht_ohne_i3(self):
        """Eine Story in Runde 4 ohne Impuls wartet auf ihn; nach dem Impuls folgt I3, nicht onhold."""
        story = self.story_bereit()
        self.runden(story, 3)
        self.einschalten()
        self.assertEqual(self.sperre(story), "gesperrt_impuls")
        kennung = self.adhoc(story)
        self.setze(kennung, status="abgenommen")
        self.assertEqual(self.sperre(story), "")
        self.ok(self.ziehen(story))
        self.assertEqual(self.zeilen("SELECT rote_iterationen FROM story_impulse"), [(3,)])
        self.setze(story, runde=5, status="zurueck", bericht_fertig=0, claim_agent=None)
        with kern.lesen() as db:
            self.assertEqual(konsequenzautomat.bestimmen(db, self.eintrag(story))["konsequenz"], "onhold")


class Auswege(AutomatTest):
    """Nacharbeit S-582: Eine Fortsetzung hebt die Sperre nicht auf (E-8: G-33 ja). Sie wird verweigert, bevor sie etwas verbraucht, auch dem Menschen."""

    def fortsetzen_mensch(self, story):
        with self.als(None):
            return backlog.fortsetzen_mensch("gruender", story, "weiter")

    def verweigert(self, story, grund="gesperrt_impuls"):
        geaendert = self.eintrag(story)["geaendert"]
        self.nein(self.fortsetzen_mensch(story), grund)
        self.assertEqual((self.zeilen("SELECT * FROM fortsetzungen WHERE story = ?", story), self.eintrag(story)["geaendert"]), ([], geaendert))

    def halt_b(self, story):
        with kern.transaktion() as db:
            db.execute("INSERT INTO takt_versuche (schluessel, zustand, anzahl, gemeldet) VALUES (?, ?, 3, 1)", (f"umsetzung::{story}", backlog.zustand(self.eintrag(story))))

    def impuls_erfuellen(self, story):
        kennung = self.adhoc(story)
        self.setze(kennung, status="abgenommen")

    def test_halt_a_erst_der_impuls_dann_fortsetzen(self):
        story = self.story_bereit()
        self.runden(story, backlog.MAX_RUNDEN)
        self.einschalten()
        self.nein(self.ziehen(story), "gesperrt_impuls")
        self.assertEqual(self.im_takt(story), ([], ["gesperrt_impuls"]))
        self.verweigert(story)
        self.assertEqual(self.durchgang(), [(story, "impuls")])
        self.impuls_erfuellen(story)
        self.nein(self.ziehen(story), "angehalten")
        self.assertIn("runden", self.ok(self.fortsetzen_mensch(story))["halt"])
        self.ok(self.ziehen(story))

    def test_halt_b_hebt_die_sperre_nicht_auf(self):
        self.einschalten()
        story = self.story_bereit()
        self.runden(story, 2)
        self.halt_b(story)
        self.verweigert(story)
        self.assertEqual((self.durchgang(), self.im_takt(story)), ([(story, "impuls")], ([], ["gesperrt_impuls"])))

    def test_halt_b_ohne_sperre_fortsetzbar(self):
        self.einschalten()
        story = self.story_bereit()
        self.runden(story, 1)
        self.halt_b(story)
        self.assertEqual(self.ok(self.fortsetzen_mensch(story))["halt"], ["ohne_wirkung"])
        self.ok(self.ziehen(story, "a1-autor-2"))

    def test_nach_i3_rot_nicht_fortsetzbar(self):
        self.einschalten()
        story = self.story_bereit()
        self.nach_impuls(story)
        self.runden(story, 1)
        self.verweigert(story, "gesperrt_konsequenz")

    def test_fortsetzung_von_vor_dem_einschalten_gilt_nicht(self):
        story = self.story_bereit()
        self.runden(story, 2)
        self.halt_b(story)
        self.ok(self.fortsetzen_mensch(story))
        self.einschalten()
        self.assertEqual(self.sperre(story), "gesperrt_impuls")


class G33(AutomatTest):
    """S-585 (G-33, E-8: ja): Fortgesetzt wird nur über den Automaten. Eigener Schalter, ausgeliefert aus; wirkt nur mit eingeschaltetem Automaten."""

    def fortsetzen_mensch(self, story, mensch="gruender"):
        with self.als(None):
            return backlog.fortsetzen_mensch(mensch, story, "weiter")

    def fortsetzen_po(self, story, kennung=None):
        """T-PO mit eigener, gebuchter Entscheidung (wie in HaltC). Liefert (Antwort, Kennung der Entscheidung)."""
        with self.als("a1-po"):
            if kennung is None:
                kennung = self.ok(entscheidung_buchen("team", f"{story} fortsetzen", ["fortsetzen", "anders schneiden"], "fortsetzen", "Begründung", "eine Runde",
                                                      "2026-12-31", ["lesen"], story))["id"]
            return backlog.fortsetzen(story, kennung), kennung

    def halt_b(self, story):
        with kern.transaktion() as db:
            db.execute("INSERT INTO takt_versuche (schluessel, zustand, anzahl, gemeldet) VALUES (?, ?, 3, 1)", (f"umsetzung::{story}", backlog.zustand(self.eintrag(story))))

    def story_halt_b(self):
        """Halt B ohne Sperre, wie in `Auswege.test_halt_b_ohne_sperre_fortsetzbar`."""
        story = self.story_bereit()
        self.runden(story, 1)
        self.halt_b(story)
        return story

    def story_halt_a(self):
        """Halt A: die Runden laufen ausgeschaltet (sonst sperrt nach I2 der Automat das Ziehen), danach gilt wieder die Konfiguration des Tests."""
        pfad = kern.konfiguration_pfad()
        vorher = pfad.read_bytes()
        schreibe_json(pfad, {})
        story = self.story_bereit()
        self.runden(story, backlog.MAX_RUNDEN)
        pfad.write_bytes(vorher)
        return story

    def story_halt_a_nach_impuls(self):
        story = self.story_halt_a()
        self.setze(self.adhoc(story), status="abgenommen")
        return story

    def nur_automat_verweigert(self, antwort, story, geaendert):
        daten = self.nein(antwort, "fortsetzen_nur_automat")["daten"]
        self.assertEqual(daten["ersatz"], konsequenzautomat.FORTSETZEN_ERSATZ)
        self.assertEqual((self.zeilen("SELECT * FROM fortsetzungen WHERE story = ?", story), self.eintrag(story)["geaendert"]), ([], geaendert))

    def test_fortsetzen_nur_automat(self):
        """S-585 k1: Eingeschaltet verweigern beide Wege die Fortsetzung, vor jedem Schreiben, auch Gruender; die Entscheidung des T-PO bleibt unverbraucht."""
        self.einschalten(fortsetzen_nur_automat=True)
        self.assertIs(konsequenzautomat.fortsetzen_gesperrt(), True)
        for story in (self.story_halt_b(), self.story_halt_a_nach_impuls()):
            with self.subTest(story=story):
                geaendert = self.eintrag(story)["geaendert"]
                self.nur_automat_verweigert(self.fortsetzen_mensch(story), story, geaendert)
                antwort, kennung = self.fortsetzen_po(story)
                self.nur_automat_verweigert(antwort, story, geaendert)
                self.assertEqual(self.zeilen("SELECT * FROM fortsetzungen WHERE entscheidung = ?", kennung), [])
        # Die Entscheidung ist nicht verbraucht: Ausgeschaltet trägt dieselbe noch die Fortsetzung.
        story = self.story_halt_b()
        geaendert = self.eintrag(story)["geaendert"]
        antwort, kennung = self.fortsetzen_po(story)
        self.nur_automat_verweigert(antwort, story, geaendert)
        self.einschalten()
        with mock.patch.object(backlog, "FORTSETZEN_MAX", 1):
            self.assertEqual(self.ok(self.fortsetzen_po(story, kennung)[0])["halt"], ["ohne_wirkung"])
        self.assertEqual(self.zeilen("SELECT entscheidung FROM fortsetzungen WHERE story = ?", story), [(kennung,)])

    def test_s585_k1_alle_wege_verweigert(self):
        """S-585 k1, Teilaussage „außerhalb wird verweigert“: Das Sparring wie Gruender (CLI, Dauerauftrag und Vollmacht laufen über `fortsetzen_mensch`), und
        ein dritter Weg über `_fortsetzen` ebenso."""
        self.einschalten(fortsetzen_nur_automat=True)
        story = self.story_halt_b()
        eintrag = self.eintrag(story)
        self.nur_automat_verweigert(self.fortsetzen_mensch(story, "sparring"), story, eintrag["geaendert"])
        with kern.transaktion() as db, self.assertRaises(kern.Verweigert) as r:
            backlog._fortsetzen(db, eintrag, ["ohne_wirkung"], "mensch:gruender", None, "weiter", "backlog.fortsetzen_mensch", False)
        self.assertEqual(r.exception.grund, "fortsetzen_nur_automat")
        self.assertEqual((self.zeilen("SELECT * FROM fortsetzungen"), self.eintrag(story)["geaendert"]), ([], eintrag["geaendert"]))

    def test_s585_k1_halt_a_loest_der_automat(self):
        """S-585 k1 (P5.15): Eingeschaltet löst der erfüllte Impuls Halt A ohne Fortsetzung; ohne erfüllten Impuls bleibt die Sperre."""
        self.einschalten(fortsetzen_nur_automat=True)
        story = self.story_halt_a()
        self.nein(self.ziehen(story), "gesperrt_impuls")
        self.setze(self.adhoc(story), status="abgenommen")
        with kern.lesen() as db:
            self.assertIs(konsequenzautomat.runden_frei(db, self.eintrag(story)), True)
            self.assertIs(backlog.runden_ueber(db, self.eintrag(story)), False)
        self.ok(self.ziehen(story))
        self.assertEqual(self.zeilen("SELECT * FROM fortsetzungen WHERE story = ?", story), [])

    def test_s585_negativ_aus_bleibt_aus(self):
        """Ausgeliefert fehlt der Schlüssel: Mit eingeschaltetem Automaten wirkt Fortsetzen wie bisher. Jeder Wert außer true ist aus."""
        self.assertNotIn(konsequenzautomat.SCHALTER_G33, kern.KONFIG_STANDARD)
        for wert in (None, False, "true", 1, "ja"):
            werte = {} if wert is None else {konsequenzautomat.SCHALTER_G33: wert}
            with self.subTest(wert=wert):
                self.einschalten(**werte)
                self.assertIs(konsequenzautomat.fortsetzen_gesperrt(), False)
                story = self.story_halt_b()
                self.assertEqual(self.ok(self.fortsetzen_mensch(story))["halt"], ["ohne_wirkung"])
        story = self.story_halt_a_nach_impuls()
        self.nein(self.ziehen(story), "angehalten")
        self.assertIn("runden", self.ok(self.fortsetzen_mensch(story))["halt"])

    def test_s585_negativ_ohne_automat_wirkt_g33_nicht(self):
        """Nur `fortsetzen_nur_automat` an, der Automat fehlt oder ist aus: Fortsetzen wirkt wie heute, Halt A bleibt."""
        for automat in (None, False):
            schreibe_json(kern.konfiguration_pfad(), {konsequenzautomat.SCHALTER_G33: True, **({} if automat is None else {konsequenzautomat.SCHALTER: automat})})
            with self.subTest(automat=automat):
                self.assertIs(konsequenzautomat.fortsetzen_gesperrt(), False)
                story = self.story_halt_b()
                self.assertEqual(self.ok(self.fortsetzen_mensch(story))["halt"], ["ohne_wirkung"])
                antwort, _ = self.fortsetzen_po(self.story_halt_b())
                self.assertNotEqual(antwort.get("grund"), "fortsetzen_nur_automat")
        story = self.story_halt_a()
        self.nein(self.ziehen(story), "angehalten")

    def test_s585_negativ_kein_agentenweg_setzt_den_schalter(self):
        """Den Schalter setzt nur der Gründer in der Datei: kein Standardwert, keine ausgelieferte Datei, kein Aufruf von `konfiguration_setzen` mit ihm."""
        self.assertNotIn(konsequenzautomat.SCHALTER_G33, kern.KONFIG_STANDARD)
        self.assertNotIn(konsequenzautomat.SCHALTER, kern.KONFIG_STANDARD)
        ordner = Path(konsequenzautomat.__file__).resolve().parent
        literal = re.compile(r"fortsetzen_nur_automat")
        gesetzt = re.compile(r"fortsetzen_nur_automat[\"']?\s*[:=]\s*(true|True)")
        nennen = sorted(p.name for p in ordner.glob("*.py") if literal.search(p.read_text(encoding="utf-8")))
        self.assertEqual(nennen, ["konsequenzautomat.py"], "Nur das Modul des Automaten kennt den Schalter")
        schalter = {konsequenzautomat.SCHALTER_G33, konsequenzautomat.SCHALTER}
        for pfad in ordner.glob("*.py"):
            for knoten in ast.walk(ast.parse(pfad.read_text(encoding="utf-8"))):
                if isinstance(knoten, ast.Call) and getattr(knoten.func, "attr", getattr(knoten.func, "id", "")) == "konfiguration_setzen":
                    with self.subTest(datei=pfad.name, zeile=knoten.lineno):
                        for wort in knoten.keywords:
                            if wort.arg is None:  # **{…}: nur mit festen Schlüsseln, keiner davon ein Schalter des Automaten
                                self.assertIsInstance(wort.value, ast.Dict)
                                namen = {k.value if isinstance(k, ast.Constant) else ast.unparse(k) for k in wort.value.keys if k is not None}
                                namen &= {"SCHALTER_G33", "konsequenzautomat.SCHALTER", "konsequenzautomat.SCHALTER_G33", *schalter}
                            else:
                                namen = {wort.arg}
                            self.assertFalse(schalter & namen or (namen and wort.arg is None))
                        self.assertNotEqual(pfad.name, "konsequenzautomat.py", "Das Modul des Automaten setzt keine Konfiguration")
        ausgeliefert = [p for wurzel in (ordner, ordner.parent / "bootstrap", ordner.parent / "model") if wurzel.is_dir()
                        for p in wurzel.rglob("*") if p.is_file() and p.suffix in (".py", ".json", ".yaml", ".yml", ".sh", ".toml")
                        and "tests" not in p.relative_to(wurzel).parts]
        self.assertEqual([str(p) for p in ausgeliefert if gesetzt.search(p.read_text(encoding="utf-8", errors="replace"))], [])


class Faellig(AutomatTest):
    def test_abgelaufener_claim_bekommt_schritt_und_impuls(self):
        """Altbestand: Beim Einschalten läuft ein Claim, danach läuft er ab. Die Story ist gesperrt, die Einheit wird geweckt und kann den Impuls geben."""
        story = self.story_bereit()
        self.runden(story, 2)
        self.ok(self.ziehen(story, "a1-autor-2"))
        self.einschalten()
        self.setze(story, claim_ablauf="2020-01-01T00:00:00Z")
        self.assertEqual(self.im_takt(story), ([], ["gesperrt_impuls"]))
        self.assertEqual(self.durchgang(), [(story, "impuls")])
        self.assertEqual(self.auftraege(story), ["einheit-a-po", "einheit-a-teamcoach"])
        kennung = self.adhoc(story)
        self.setze(kennung, status="abgenommen")
        self.ok(self.ziehen(story))

    def test_negativ_ohne_voraussetzung_kein_schritt(self):
        """Was der Takt schon vorher überspringt, weckt niemanden: defer, offene Vorgängerin, Planung nicht freigegeben."""
        self.einschalten()
        story = self.story_bereit()
        self.runden(story, 2)
        with kern.transaktion() as db:
            db.execute("INSERT INTO story_vorgaenger (story, vorgaengerin, von, ts) VALUES (?, 'S-999', 'plattform', ?)", (story, kern.jetzt_iso()))
        self.assertEqual(self.durchgang(), [])
        with kern.transaktion() as db:
            db.execute("DELETE FROM story_vorgaenger WHERE vorgaengerin = 'S-999'")
        with mock.patch.object(backlog.planung, "ziehbar", return_value=(False, "planung_nicht_freigegeben")):
            self.assertEqual(self.durchgang(), [])
        with mock.patch.object(backlog.aussen, "offen_an", return_value="AS-1"):
            self.assertEqual(self.durchgang(), [])
        with mock.patch.object(backlog, "halt", side_effect=kern.Verweigert("zurueckgestellt")):
            self.assertEqual(self.durchgang(), [])
        self.assertEqual((self.auftraege(story), self.zeilen("SELECT * FROM konsequenz_schritte")), ([], []))
        self.assertEqual(self.durchgang(), [(story, "impuls")])

    def test_text_nennt_die_zahl(self):
        story = self.story_bereit()
        self.runden(story, 3)
        self.einschalten()
        gesendet = []
        with mock.patch.object(konsequenzautomat.bus, "plattform_senden", side_effect=lambda db, von, an, code, vorgang, text: gesendet.append(text) or "N-1"):
            self.durchgang()
        self.assertTrue(gesendet and all("3 rote Iterationen" in t for t in gesendet))


class HaltC(AutomatTest):
    """P-11 Rest, PL-32 4.6: Halt C liegt außerhalb von FORTSETZEN_MAX."""

    def setUp(self):
        super().setUp()
        kern.json_schreiben(kern.overlay_ordner() / "a1-autor-2.json", {"id": "a1-autor-2", "status": "archiviert"})  # ein T-UT: jede Rückgabe ist Halt C

    def fortsetzen(self, story):
        with self.als("a1-po"):
            kennung = self.ok(entscheidung_buchen("team", f"{story} fortsetzen", ["fortsetzen", "anders schneiden"], "fortsetzen", "Begründung", "eine Runde",
                                                  "2026-12-31", ["lesen"], story))["id"]
            return backlog.fortsetzen(story, kennung)

    def test_halt_c_ohne_runde(self):
        """Negativ: Eine Fortsetzung aus Halt C verbraucht keine Fortsetzung und keine Runde, ausgeschaltet wie eingeschaltet, auch bei einer Grenze über 0."""
        self.assertEqual(backlog.FORTSETZEN_MAX, 2)
        for ein in (False, True):
            for grenze in (0, 2):
                schreibe_json(kern.konfiguration_pfad(), {konsequenzautomat.SCHALTER: ein})
                story = self.story_bereit()
                self.runden(story, 1)
                vorher = self.eintrag(story)
                with self.subTest(ein=ein, grenze=grenze), mock.patch.object(backlog, "FORTSETZEN_MAX", grenze):
                    daten = self.ok(self.fortsetzen(story))
                    self.assertEqual((daten["halt"], daten["zaehlt"], daten["grenze"]), (["alle_gaben_zurueck"], False, backlog.MAX_RUNDEN))
                    nachher = self.eintrag(story)
                    for feld in ("runde", "auto_rueckgaben", "warte_rueckgaben", "deckel_seit", "status"):
                        self.assertEqual(nachher[feld], vorher[feld], feld)
                    with kern.lesen() as db:
                        self.assertEqual(backlog.fortsetzungen_rest(db, story), grenze)
                    self.assertEqual(konsequenzautomat.rote_iterationen(nachher), 1)
                    self.assertEqual(self.zeilen("SELECT zaehlt FROM fortsetzungen WHERE story = ?", story), [(0,)])
                    self.ok(self.ziehen(story))
                    with self.als("a1-autor-1"):  # der eine T-UT ist wieder frei für die nächste Story
                        self.ok(backlog.zurueckgeben(story, "geht nicht"))

    def test_negativ_halt_c_hebt_die_sperre_nicht_auf(self):
        self.einschalten()
        story = self.story_bereit()
        self.runden(story, 1)
        self.ok(self.fortsetzen(story))
        self.runden(story, 1)
        self.assertEqual(self.sperre(story), "gesperrt_impuls")
        self.nein(self.fortsetzen(story), "gesperrt_impuls")  # die Fortsetzung wäre verbraucht, ohne dass die Story läuft
        self.assertEqual(self.sperre(story), "gesperrt_impuls")
        self.nein(self.ziehen(story), "gesperrt_impuls")
        self.assertEqual(self.zeilen("SELECT COUNT(*) FROM fortsetzungen WHERE story = ?", story), [(1,)])


class Codes(AutomatTest):
    def test_codewahl_passt_zum_schritt(self):
        """Was ein Agent wählt, zählt als Iteration; den Code der Übergabe setzt die Plattform aus dem Schritt."""
        self.einschalten()
        codes = konsequenzautomat.codes_pruefen()
        story = self.story_bereit()
        for art in ergebnisse.RUECKGABE_ARTEN:
            self.setze(story, status="bereit", runde=1)
            with self.subTest(art=art), self.als("a1-autor-1"):
                self.ok(backlog.ziehen(story))
                antwort = backlog.zurueckgeben(story, "geht nicht", art=art)
                if art in ("prueflauf", "zaehlung", "stand_geaendert"):  # setzt der Takt, der T-PO bei der Abnahme, jeder erst nach dem fertigen Bericht
                    self.nein(antwort, "code_passt_nicht_zum_schritt")
                    self.assertEqual((self.eintrag(story)["status"], self.eintrag(story)["runde"]), ("gezogen", 1))
                    self.ok(backlog.zurueckgeben(story, "geht nicht"))
                else:
                    self.ok(antwort)
                self.assertEqual(konsequenzautomat.rote_iterationen(self.eintrag(story)), 1)
        self.runden(story, 1)
        self.durchgang()
        gesendet = {z[0] for z in self.zeilen("SELECT code FROM nachrichten WHERE vorgang = ? AND von = 'plattform'", story)}
        self.assertEqual(gesendet, {codes["schritte"]["impuls"]["code"]})

    def test_code_je_schritt_und_rolle(self):
        """Tabelle `waehlbar`: zaehlung wählt nur der T-PO in geprueft_aussen, stand_geaendert jeder Berechtigte nach dem fertigen Bericht."""
        self.einschalten()
        story = self.story_bereit()
        for status, rolle in [(status, rolle) for status in backlog.RUECKGABE_STATUS for rolle in konsequenzautomat.ROLLEN]:
            for fertig in (0, 1):
                eintrag = dict(self.eintrag(story), status=status, bericht_fertig=fertig, claim_agent="a1-autor-1")
                for art, erlaubt in (("zaehlung", bool(fertig) and status == "geprueft_aussen" and rolle == "t_po"), ("stand_geaendert", bool(fertig)),
                                     ("prueflauf", False), ("hauptzweig", True), ("", True)):
                    with self.subTest(status=status, rolle=rolle, fertig=fertig, art=art):
                        if erlaubt:
                            konsequenzautomat.code_pruefen(eintrag, art, [rolle])
                        else:
                            with self.assertRaises(kern.Verweigert) as r:
                                konsequenzautomat.code_pruefen(eintrag, art, [rolle])
                            self.assertEqual(r.exception.grund, "code_passt_nicht_zum_schritt")
        self.setze(story, status="geprueft_aussen", bericht_fertig=1, claim_agent="a1-autor-1")
        with self.als("a1-teamcoach"):
            self.nein(backlog.zurueckgeben(story, "Zählung", art="zaehlung"), "code_passt_nicht_zum_schritt")
        with self.als("a1-po"):
            self.ok(backlog.zurueckgeben(story, "Zählung", art="zaehlung"))

    def test_negativ_ungueltige_codetabelle_haelt_keinen_claim_fest(self):
        self.einschalten()
        kaputt = konsequenzen.laden()
        kaputt["codes"].pop("schritte")
        for form in ({"return_value": kaputt}, {"return_value": []}, {"side_effect": json.JSONDecodeError("kaputt", "", 0)}):
            for art in ("", "sonstiges"):
                story = self.story_bereit()
                with self.subTest(form=str(form)[:60], art=art), self.als("a1-autor-1"):
                    self.ok(backlog.ziehen(story))
                    with mock.patch.object(konsequenzen, "laden", **form):
                        self.nein(backlog.zurueckgeben(story, "geht nicht", art="infra"), "codetabelle_ungueltig")
                        self.ok(backlog.zurueckgeben(story, "geht nicht", art=art))
                    self.assertEqual(konsequenzautomat.rote_iterationen(self.eintrag(story)), 1)

    def test_negativ_ausgeschaltet_bleibt_die_codewahl_frei(self):
        story = self.story_bereit()
        with self.als("a1-autor-1"):
            self.ok(backlog.ziehen(story))
            self.ok(backlog.zurueckgeben(story, "geht nicht", art="prueflauf"))

    def test_negativ_ungueltige_codetabelle(self):
        m = kern.modell()
        for aendern, erwartet in ((lambda c: c["rueckgaben"].pop("sonstiges"), "rueckgaben_unvollstaendig"),
                                  (lambda c: c["rueckgaben"].update(infra=["niemand"]), "infra: waehlt_ungueltig"),
                                  (lambda c: c["ereignisse"].update(rueckgabe=False), "ereignisse_abweichend"),
                                  (lambda c: c["schritte"].pop("onhold"), "schritte_unvollstaendig"),
                                  (lambda c: c["schritte"].update(onhold="auftrag_an"), "onhold: form_ungueltig"),
                                  (lambda c: c.pop("waehlbar"), "waehlbar_fehlt"),
                                  (lambda c: c["waehlbar"].update(gibtesnicht={"nach_bericht": True}), "gibtesnicht: waehlbar_ungueltig"),
                                  (lambda c: c["waehlbar"]["zaehlung"].update(rollen=["gruender"]), "zaehlung: waehlbar_ungueltig"),
                                  (lambda c: c["waehlbar"]["zaehlung"].update(status=["bereit"]), "zaehlung: waehlbar_ungueltig"),
                                  (lambda c: c["schritte"]["impuls"].update(code="info.share"), "impuls: code_keine_uebergabe"),
                                  (lambda c: c["schritte"]["impuls"].update(code="escalation.raise"), "impuls: code_keine_uebergabe"),
                                  (lambda c: c["schritte"]["impuls"].update(code="gibt.es.nicht"), "impuls: code_unbekannt"),
                                  (lambda c: c["schritte"]["impuls"].update(code=""), "impuls: code_unbekannt"),
                                  (lambda c: c["schritte"]["onhold"].update(an=["gruender"]), "onhold: an_ungueltig")):
            with self.subTest(erwartet=erwartet):
                codes = konsequenzen.laden()["codes"]
                self.assertEqual(konsequenzautomat.codefehler(codes, m), [])
                aendern(codes)
                self.assertEqual(konsequenzautomat.codefehler(codes, m), [erwartet])
        self.assertEqual(konsequenzautomat.codefehler(None, m), ["codes_fehlen"])

    def test_negativ_ungueltige_codetabelle_sperrt(self):
        self.einschalten()
        story = self.story_bereit()
        self.runden(story, 1)
        kaputt = konsequenzen.laden()
        kaputt["codes"]["ereignisse"]["rueckgabe"] = False
        with mock.patch.object(konsequenzen, "laden", return_value=kaputt):
            self.nein(self.ziehen(story), "konsequenz_unbestimmt")


class Stillstaende(unittest.TestCase):
    def namen(self, art):
        return {kennung for a, kennung in konsequenzautomat.stillstaende() if a == art}

    def test_stillstand_im_modell(self):
        """D-4: Was die Plattform als Stillstand kennt, steht im Modell, und das Modell nennt nichts, was es im Code nicht gibt."""
        self.assertEqual(self.namen("is_alive"), set(is_alive.ZUSTAENDE) - {"laeuft", "wartet"})
        self.assertEqual(self.namen("wartet"), set(is_alive.laden()["gruende"]))
        self.assertEqual(self.namen("halt"), set(architekt_lage.HALT_ALS_GRUND))
        # `halt` nennt seine Gründe nur im Code: jeder gruende.append dort steht im Modell.
        funktion = next(k for k in ast.parse(inspect.getsource(backlog)).body if isinstance(k, ast.FunctionDef) and k.name == "halt")
        genannt = {k.args[0].value for k in ast.walk(funktion) if isinstance(k, ast.Call) and getattr(k.func, "attr", "") == "append"}
        self.assertEqual(self.namen("halt"), genannt)
        self.assertEqual(self.namen("automat"), {*konsequenzautomat.GESPERRT.values(), "konsequenz_unbestimmt"})
        self.assertEqual(self.namen("pruefung"), {"rot_max"})

    def test_uebersprunggruende_des_takts_im_modell(self):
        """Jeder Grund, aus dem der Takt eine Story bei der Fälligkeit überspringt, steht im Modell. Ein neuer Grund lässt den Test rot werden, auch ein berechneter."""
        nicht_story = {"nichts_zu_schaetzen", "nachbestellt", "paket_geaendert", "retro_paket_fehlt", "adhoc_empfaenger_nicht_geweckt"}  # Termin, Feature, go-Schritt, Retro-Termin, Adhoc (S-592)
        berechnet = {"grund", "gesperrt", "integration.GRUND_UNSICHER"}  # planung.ziehbar (Art wartet), konsequenzautomat.sperre (Art automat)
        texte, ausdruecke = set(), set()
        for funktion in ast.parse(inspect.getsource(takt)).body:
            if not (isinstance(funktion, ast.FunctionDef) and funktion.name in ("faellige_arbeit", "_git_unsicher", "_nach_dem_bericht")):
                continue
            for knoten in ast.walk(funktion):
                for k, v in zip(knoten.keys, knoten.values) if isinstance(knoten, ast.Dict) else ():
                    if isinstance(k, ast.Constant) and k.value == "grund":
                        (texte.add(v.value) if isinstance(v, ast.Constant) else ausdruecke.add(ast.unparse(v)))
        self.assertEqual(ausdruecke, berechnet)
        bekannt = {kennung for _, kennung in konsequenzautomat.stillstaende()}
        self.assertEqual(texte - nicht_story - bekannt, set())
        self.assertEqual(self.namen("takt"), (texte - nicht_story - self.namen("wartet") - self.namen("halt")) | {"integration.GRUND_UNSICHER"})
        # `planung.ziehbar` nennt seine Gründe nur im Code: jeder steht als Wartegrund im Modell.
        ziehbar = next(k for k in ast.parse(inspect.getsource(backlog.planung)).body if isinstance(k, ast.FunctionDef) and k.name == "ziehbar")
        rueckgaben = [k.value.elts[1] for k in ast.walk(ziehbar) if isinstance(k, ast.Return) and isinstance(k.value, ast.Tuple)]
        self.assertLessEqual({ast.unparse(r) for r in rueckgaben if not isinstance(r, ast.Constant)}, {"staffel"})  # S-458: berechnet, `vergabe.STAFFEL`
        gruende = ({r.value for r in rueckgaben if isinstance(r, ast.Constant)} | set(vergabe.STAFFEL)) - {None}
        self.assertEqual(gruende - self.namen("wartet"), set())

    def test_negativ_kein_stillstand_zaehlt(self):
        self.assertEqual([z for z in konsequenzautomat.stillstaende().values() if z["zaehlt"] or z["ab"] is not None], [])

    def test_negativ_stillstandstabelle(self):
        for aendern, erwartet in ((lambda z: z[0].update(ab=2), "wert_nicht_entschieden"), (lambda z: z[0].update(zaehlt=True), "wert_nicht_entschieden"),
                                  (lambda z: z[0].update(art="sonst"), "art_unbekannt"), (lambda z: z[0].update(umgang=" "), "umgang_fehlt"),
                                  (lambda z: z[0].pop("ab"), "felder_ungueltig"), (lambda z: z.append(dict(z[0])), "doppelt"), (lambda z: z.clear(), "stillstaende_fehlen")):
            daten = konsequenzen.laden()
            aendern(daten["stillstaende"]["zeilen"])
            with self.subTest(erwartet=erwartet), mock.patch.object(konsequenzen, "laden", return_value=daten):
                self.assertIn(erwartet, konsequenzautomat.stillstandfehler(daten["stillstaende"])[0])
                with self.assertRaises(kern.Verweigert) as r:
                    konsequenzautomat.stillstaende()
                self.assertEqual(r.exception.grund, "stillstaende_ungueltig")


class ImTakt(LauferTest):
    def test_durchgang_bucht_weckt_und_startet_nichts_an_der_story(self):
        story = self.story_bereit()
        with self.als("a1-autor-1"):
            for _ in range(2):
                self.ok(backlog.ziehen(story))
                self.ok(backlog.zurueckgeben(story, "geht nicht"))
        self.budget()
        schreibe_json(kern.konfiguration_pfad(), {konsequenzautomat.SCHALTER: True})
        antwort = self.ok(takt.einmal())
        self.assertIn("gesperrt_impuls", [u["grund"] for u in antwort["uebersprungen"] if u["gegenstand"] == story])
        self.assertFalse([g for g in antwort["gestartet"] if g["gegenstand"] == story])
        self.assertEqual(self.letzter("konsequenz.schritt")["daten"]["konsequenz"], "impuls")


class Prueflaeufe(test_prueflauf.PrueflaufTest):
    """T-41: drei rote Prüfläufe in Folge. Das sind automatische Rückgaben, keine gezählten Iterationen."""

    def rot(self, kriterium, m, baum, *rest):
        return {"kriterium": kriterium["schluessel"], "version": kriterium["version"], "pruefung": kriterium["pruefung"] or "", "produkt": baum["produkt"],
                "commit_hash": baum["commit"], "ergebnis": "rot", "grund": "exit 1", "ausgabe": "", "dauer_ms": 1}

    def drei_rote(self):
        story, _ = self.story_mit_bericht()
        with mock.patch.object(prueflauf, "_einzeln", self.rot):
            for nummer in range(1, prueflauf.ROT_MAX + 1):
                with kern.im_kontext(kern.plattform_kontext(TAKT)):
                    antwort = self.ok(prueflauf.ausfuehren(story))
                if nummer < prueflauf.ROT_MAX:
                    self.berichten(story)
        return story, antwort

    def test_t41_dreimal_rot_folgeschritt(self):
        """Drei rote Prüfläufe enden nie ohne Folgeschritt: Halt mit genau einer Meldung an T-PO und Stab, und die Rückgabe des T-PO führt weiter."""
        story, antwort = self.drei_rote()
        self.assertEqual((antwort["steht"], antwort["zurueckgegeben"]), (True, False))
        with kern.lesen() as db:
            vorher = db.execute("SELECT COUNT(*) FROM nachrichten WHERE vorgang = ?", (story,)).fetchone()[0]
        for _ in range(2):
            self.assertFalse([g for g in self.ok(takt.einmal())["gestartet"] if g["gegenstand"] == story])
        with kern.lesen() as db:
            an = sorted(z["an"] for z in db.execute("SELECT an FROM nachrichten WHERE vorgang = ? ORDER BY rowid", (story,)).fetchall()[vorher:])
        self.assertEqual(an, ["a1-po", kern.STAB_AGENT])
        with self.als("a1-po"):
            self.ok(backlog.zurueckgeben(story, "Prüfung klären"))
        self.assertEqual((self.eintrag(story)["rote_folge"], self.eintrag(story)["status"]), (0, "zurueck"))
        self.assertIn(("umsetzung", "a1-autor-1", story), self.arbeit())

    def einschalten(self):
        schreibe_json(kern.konfiguration_pfad(), {konsequenzautomat.SCHALTER: True})

    def test_rot_max_uebergang(self):
        """G-28: Der ROT_MAX-te rote Lauf zählt als eine Iteration, danach gilt die Tabelle: I1 → I2, nach I2 die Sperre. Nichts steht ohne Akteur."""
        self.einschalten()
        story, antwort = self.drei_rote()
        eintrag = self.eintrag(story)
        self.assertEqual((antwort["zurueckgegeben"], antwort["steht"]), (True, False))
        self.assertEqual((eintrag["status"], eintrag["rote_folge"], eintrag["auto_rueckgaben"]), ("zurueck", 0, prueflauf.ROT_MAX - 1))
        self.assertEqual(konsequenzautomat.rote_iterationen(eintrag), 1)
        with kern.lesen() as db:
            arten = [(z["art"], z["automatisch"]) for z in db.execute("SELECT art, automatisch FROM rueckgaben WHERE eintrag = ? ORDER BY rowid", (story,))]
        self.assertEqual(arten, [("prueflauf", 1), ("prueflauf", 1), ("prueflauf_grenze", 1)])
        self.assertIn(("umsetzung", "a1-autor-1", story), self.arbeit())
        self.berichten(story)
        with mock.patch.object(prueflauf, "_einzeln", self.rot):
            for nummer in range(1, prueflauf.ROT_MAX + 1):
                with kern.im_kontext(kern.plattform_kontext(TAKT)):
                    self.ok(prueflauf.ausfuehren(story))
                if nummer < prueflauf.ROT_MAX:
                    self.berichten(story)
        with kern.lesen() as db:
            self.assertEqual(konsequenzautomat.sperre(db, self.eintrag(story)), "gesperrt_impuls")
        self.assertFalse([a for a in self.arbeit() if a[2] == story])

    def test_negativ_rot_max_zaehlt_in_der_wartezeit_nicht(self):
        """S-468 (H-37, E1 des Gründers 03.12.): geänderte Testerwartung, der Name bleibt für die Messung. Wie jede Rückgabe im Wartezustand zählt jetzt auch
        der ROT_MAX-te rote Lauf bei offener Vorgängerin als Runde, mit neuem Deckel; der Nachweis nennt das Warten weiter (vorher `warte_rueckgaben` 1).
        S-1733 (FR-596 B2): Als rote Iteration des Automaten zählt ein roter Prüflauf auch im Warten (unter S-1658 kurz 0)."""
        self.einschalten()
        story, _ = self.story_mit_bericht()
        with mock.patch.object(prueflauf, "_einzeln", self.rot):
            for nummer in range(1, prueflauf.ROT_MAX + 1):
                if nummer == prueflauf.ROT_MAX:
                    with kern.transaktion() as db:
                        db.execute("INSERT INTO story_vorgaenger (story, vorgaengerin, von, ts) VALUES (?, 'S-999', 'plattform', ?)", (story, kern.jetzt_iso()))
                    deckel = self.eintrag(story)["deckel_seit"]
                with kern.im_kontext(kern.plattform_kontext(TAKT)):
                    self.assertTrue(self.ok(prueflauf.ausfuehren(story))["zurueckgegeben"])
                if nummer < prueflauf.ROT_MAX:
                    self.berichten(story)
        eintrag = self.eintrag(story)
        self.assertEqual((eintrag["status"], eintrag["rote_folge"], eintrag["auto_rueckgaben"], eintrag["warte_rueckgaben"]),
                         ("zurueck", 0, prueflauf.ROT_MAX - 1, 0))
        self.assertTrue(eintrag["deckel_seit"] and eintrag["deckel_seit"] >= (deckel or ""), "eine gezählte Iteration beginnt einen neuen Deckel")
        self.assertEqual((konsequenzautomat.rote_iterationen(eintrag), backlog.gezaehlte_runden(eintrag)), (1, 2))
        self.assertEqual(self.letzter("prueflauf.zurueckgeben")["daten"]["vorgaengerinnen"], ["S-999"])

    def test_s468_befund_3_rot_max_im_warten_beginnt_neuen_deckel(self):
        """Nachbesserung S-468, Befund 3: trennscharf zu `test_negativ_rot_max_zaehlt_in_der_wartezeit_nicht`. Vor dem ROT_MAX-ten roten Lauf steht ein älterer
        Deckel; die gezählte Iteration im Warten setzt `deckel_seit` auf jetzt. Bliebe er stehen, wäre der Test rot."""
        self.einschalten()
        story, _ = self.story_mit_bericht()
        alt = "2000-01-01T00:00:00+00:00"
        with mock.patch.object(prueflauf, "_einzeln", self.rot):
            for nummer in range(1, prueflauf.ROT_MAX + 1):
                if nummer == prueflauf.ROT_MAX:
                    with kern.transaktion() as db:
                        db.execute("INSERT INTO story_vorgaenger (story, vorgaengerin, von, ts) VALUES (?, 'S-999', 'plattform', ?)", (story, kern.jetzt_iso()))
                        db.execute("UPDATE eintraege SET deckel_seit = ? WHERE id = ?", (alt, story))
                    vorher = kern.jetzt_iso()
                with kern.im_kontext(kern.plattform_kontext(TAKT)):
                    self.assertTrue(self.ok(prueflauf.ausfuehren(story))["zurueckgegeben"])
                if nummer < prueflauf.ROT_MAX:
                    self.berichten(story)
        eintrag = self.eintrag(story)
        self.assertEqual((konsequenzautomat.rote_iterationen(eintrag), backlog.gezaehlte_runden(eintrag)), (1, 2))  # S-1733: roter Lauf zählt immer
        self.assertNotEqual(eintrag["deckel_seit"], alt, "eine gezählte Iteration beginnt einen neuen Deckel")
        self.assertGreaterEqual(kern.zeit_lesen(eintrag["deckel_seit"]), kern.zeit_lesen(vorher))

    def test_negativ_formlose_zeile_bricht_den_prueflauf_nicht_ab(self):
        self.einschalten()
        for form in ([], None, {"rot_max": []}, {"rot_max": {"grenze": "prueflauf.ROT_MAX", "code": "prueflauf_grenze", "ereignis": ["rueckgabe"]}}):
            with self.subTest(form=form), mock.patch.object(konsequenzen, "laden", return_value=form):
                self.assertEqual(konsequenzautomat.rot_max_code(), "")
        with mock.patch.object(konsequenzen, "laden", side_effect=json.JSONDecodeError("kaputt", "", 0)):
            self.assertEqual(konsequenzautomat.rot_max_code(), "")
            story, antwort = self.drei_rote()
        self.assertTrue(antwort["steht"])

    def test_negativ_rot_max_ohne_gueltige_zeile_steht_wie_bisher(self):
        self.einschalten()
        kaputt = konsequenzen.laden()
        kaputt["rot_max"]["code"] = "sonstiges"
        with mock.patch.object(konsequenzen, "laden", return_value=kaputt):
            story, antwort = self.drei_rote()
        self.assertEqual((antwort["steht"], self.eintrag(story)["status"], self.eintrag(story)["rote_folge"]), (True, "in_arbeit", prueflauf.ROT_MAX))

    def test_negativ_agent_waehlt_prueflauf_grenze_nie(self):
        story = self.story_bereit()
        for ein in (False, True):
            if ein:
                self.einschalten()
            with self.subTest(ein=ein), self.als("a1-autor-1"):
                if not ein:
                    self.ok(backlog.ziehen(story))
                self.nein(backlog.zurueckgeben(story, "geht nicht", art="prueflauf_grenze"), "rueckgabe_art_unbekannt")
        with kern.transaktion() as db, self.assertRaises(kern.Verweigert):
            ergebnisse.rueckgabe_schreiben(db, story, 2, "prueflauf_grenze", "a1-autor-1")



class Sicherung(AutomatTest):
    """S-586 (H-21): Ereignisordnung, Idempotenz, Pausen."""

    ALT = "2026-01-01T00:00:00+00:00"

    def setUp(self):
        super().setUp()
        self.einschalten()
        recht = mock.patch.object(konsequenzautomat, "impuls_recht", lambda db: True)
        recht.start()
        self.addCleanup(recht.stop)

    def gesperrt(self, **werte):
        story = self.story_bereit()
        self.runden(story, 2)
        if werte:
            self.setze(story, **werte)
        return story

    def schritt(self, eintrag):
        with kern.im_kontext(kern.plattform_kontext(TAKT)), kern.transaktion() as db:
            return konsequenzautomat.schritt(db, eintrag, kern.modell())

    def schritte(self, story):
        return self.zeilen("SELECT rote_iterationen, konsequenz FROM konsequenz_schritte WHERE story = ? ORDER BY rowid", story)

    def stoppen(self):
        kern.stop_pfad().write_text("x", encoding="utf-8")

    def pausen(self, story):
        """Zu jeder Pause des Automaten an der Story: läuft sie?"""
        return [bis == "" for bis, in self.zeilen("SELECT bis FROM pausen WHERE art = 'automat' AND gegenstand = ? ORDER BY rowid", story)]

    def pause(self, art, gegenstand, von, bis=""):
        with kern.transaktion() as db:
            db.execute("INSERT INTO pausen (art, gegenstand, von, bis) VALUES (?, ?, ?, ?)", (art, gegenstand, von and von.isoformat(), bis and bis.isoformat()))

    # --- Ordnung

    def test_ereignisordnung(self):
        """Nach Zeitstempel, bei Gleichstand nach Kennung, unabhängig von der Reihenfolge der Anlage; je Story impuls vor iteration vor wechsel oder onhold."""
        spaet, gleich, frueh = self.gesperrt(), self.gesperrt(), self.gesperrt()
        self.setze(frueh, geaendert=self.ALT)
        for story in (spaet, gleich):
            self.setze(story, geaendert="2026-01-02T00:00:00+00:00")
        self.assertEqual(self.durchgang(), [(frueh, "impuls"), (spaet, "impuls"), (gleich, "impuls")])
        kennungen = [{"id": k, "geaendert": self.ALT} for k in ("S-10", "S-2", "S-1")]
        self.assertEqual([k["id"] for k in sorted(kennungen, key=konsequenzautomat._ordnung)], ["S-1", "S-2", "S-10"])
        self.assertEqual(set(konsequenzautomat.RANG), set(konsequenzen.KONSEQUENZEN))
        self.setze(self.adhoc(frueh), status="abgenommen")
        self.assertEqual(self.durchgang(), [(frueh, "iteration")])
        self.runden(frueh, 1)
        self.assertEqual(self.durchgang(), [(frueh, "onhold")])
        self.assertEqual(self.schritte(frueh), [(2, "impuls"), (2, "iteration"), (3, "onhold")])

    def test_ereignisordnung_negativ_veralteter_stand_bucht_nicht(self):
        """Ein Ereignis nach dem Lesen gilt erst im nächsten Durchgang: Der Schritt zum gelesenen Stand wird nicht gebucht."""
        story = self.gesperrt(geaendert=self.ALT)
        alt = self.eintrag(story)
        for werte in ({"geaendert": "2026-01-02T00:00:00+00:00"}, {"runde": 4}, {"status": "gezogen"}):
            with self.subTest(werte=werte):
                self.setze(story, **werte)
                self.assertIsNone(self.schritt(alt))
        self.setze(story, geaendert=self.ALT, runde=3, status="zurueck")
        self.assertEqual(self.schritte(story), [])
        self.assertEqual(self.schritt(alt), "impuls")

    def test_ereignisordnung_negativ_ereignis_im_durchgang(self):
        erste, zweite = self.gesperrt(geaendert=self.ALT), self.gesperrt()
        echt = konsequenzautomat.schritt

        def dazwischen(db, eintrag, m):
            if eintrag["id"] == erste:
                db.execute("UPDATE eintraege SET geaendert = '2026-01-03T00:00:00+00:00' WHERE id = ?", (zweite,))
            return echt(db, eintrag, m)
        with mock.patch.object(konsequenzautomat, "schritt", dazwischen):
            self.assertEqual(self.durchgang(), [(erste, "impuls")])
        self.assertEqual(self.durchgang(), [(zweite, "impuls")])

    def test_ereignisordnung_negativ_ueberholter_schritt(self):
        """Ein früherer Schritt wird nach einem späteren nicht nachgebucht. Wechsel und onhold sperren einander nicht, jeder wird einmal gebucht."""
        story = self.gesperrt()
        for rot, konsequenz in ((3, "iteration"), (2, "onhold"), (2, "iteration")):
            with self.subTest(rot=rot, konsequenz=konsequenz):
                with kern.transaktion() as db:
                    db.execute("DELETE FROM konsequenz_schritte")
                    db.execute("INSERT INTO konsequenz_schritte (story, rote_iterationen, zeile, konsequenz, ts) VALUES (?, ?, 'z', ?, '')", (story, rot, konsequenz))
                self.assertEqual(self.durchgang(), [])
        with kern.transaktion() as db:
            db.execute("DELETE FROM konsequenz_schritte")
        self.setze(self.adhoc(story), status="abgenommen")
        self.runden(story, 1)
        self.assertEqual(self.durchgang(), [(story, "onhold")])
        with mock.patch.object(konsequenzautomat, "wechsel_moeglich", return_value=True):
            self.assertEqual([self.durchgang(), self.durchgang()], [[(story, "wechsel")], []])
        self.assertEqual(self.durchgang(), [])
        self.assertEqual(self.auftraege(story), ["einheit-a-po"] * 2)
        self.assertEqual(self.schritte(story), [(3, "onhold"), (3, "wechsel")])

    def test_ereignisordnung_negativ_onhold_nach_wechsel(self):
        story = self.gesperrt()
        self.setze(self.adhoc(story), status="abgenommen")
        self.runden(story, 1)
        with mock.patch.object(konsequenzautomat, "wechsel_moeglich", return_value=True):
            self.assertEqual(self.durchgang(), [(story, "wechsel")])
        self.assertEqual([self.durchgang(), self.durchgang()], [[(story, "onhold")], []])

    def test_ereignisordnung_negativ_impuls_mit_falschem_stand(self):
        story = self.gesperrt()
        fehlt = "pflichtfeld_leer:erwartet"
        for erwartet, grund in ((None, fehlt), ("2", fehlt), (True, fehlt), (1, "stand_veraltet"), (3, "stand_veraltet"), (2, "")):
            with self.subTest(erwartet=erwartet), mock.patch.object(konsequenzautomat, "impuls_recht", lambda db: True), self.als("einheit-a-po"), kern.transaktion() as db:
                if grund:
                    with self.assertRaises(kern.Verweigert) as r:
                        konsequenzautomat.impuls_geben(db, story, "einheit-a-po", "regel", [self.ADHOC], erwartet=erwartet)
                    self.assertEqual(r.exception.grund, grund)
                else:
                    self.assertTrue(konsequenzautomat.impuls_geben(db, story, "einheit-a-po", "regel", [self.ADHOC], erwartet=erwartet))

    # --- Idempotenz

    def test_idempotenz(self):
        """Dasselbe Ereignis zweimal, auch aus zwei Durchgängen mit demselben gelesenen Stand: ein Schritt, ein Termin, je Stelle eine Nachricht, ein Nachweis."""
        story = self.gesperrt()
        stand = self.eintrag(story)
        self.assertEqual([self.schritt(stand), self.schritt(stand)], ["impuls", None])
        self.assertEqual([self.durchgang(), self.durchgang()], [[], []])
        self.assertEqual(self.schritte(story), [(2, "impuls")])
        self.assertEqual(self.auftraege(story), ["einheit-a-po", "einheit-a-teamcoach"])
        self.assertEqual(self.zeilen("SELECT COUNT(*) FROM termine WHERE story = ? AND thema LIKE 'Impuls %'", story), [(1,)])
        belege = [n["daten"] for n in kern.nachweise_lesen() if n["art"] == "konsequenz.schritt"]
        self.assertEqual([b["schluessel"] for b in belege], [f"{story}:impuls:2"])

    def test_idempotenz_negativ_abbruch_hinterlaesst_nichts(self):
        story = self.gesperrt()
        echt, gesendet = konsequenzautomat.bus.plattform_senden, []

        def zweite_scheitert(*args):
            gesendet.append(args)
            if len(gesendet) == 2:
                raise kern.Verweigert("empfaenger_unbekannt")
            return echt(*args)
        with mock.patch.object(konsequenzautomat.bus, "plattform_senden", zweite_scheitert), self.assertRaises(kern.Verweigert):
            self.durchgang()
        self.assertEqual((self.schritte(story), self.auftraege(story), self.sperre(story)), ([], [], "gesperrt_impuls"))
        self.assertEqual(self.durchgang(), [(story, "impuls")])
        self.assertEqual(self.auftraege(story), ["einheit-a-po", "einheit-a-teamcoach"])

    def test_idempotenz_negativ_aus_und_ein_bucht_nicht_noch_einmal(self):
        story = self.gesperrt()
        self.durchgang()
        schreibe_json(kern.konfiguration_pfad(), {})
        self.assertEqual(self.durchgang(), [])
        self.einschalten()
        self.assertEqual(self.durchgang(), [])
        self.assertEqual(self.schritte(story), [(2, "impuls")])

    # --- Pausen

    def test_pausen(self):
        """STOP hält den Automaten an, danach folgt jeder Schritt genau einmal. Solange die Story auf den Impuls wartet, ruht ihre Frist, danach läuft sie weiter."""
        story, andere = self.gesperrt(), self.story_bereit()
        self.stoppen()
        self.assertEqual((self.durchgang(), self.schritte(story), self.pausen(story)), ([], [], []))
        self.assertEqual(self.sperre(story), "gesperrt_impuls")
        kern.stop_pfad().unlink()
        self.assertEqual([self.durchgang(), self.durchgang()], [[(story, "impuls")], []])
        self.assertEqual((self.pausen(story), self.pausen(andere)), ([True], []))
        jetzt = kern.jetzt()
        with kern.transaktion() as db:
            db.execute("UPDATE pausen SET von = ?", ((jetzt - timedelta(minutes=40)).isoformat(),))
        seit = (jetzt - timedelta(minutes=100)).isoformat()
        with kern.lesen() as db:
            self.assertEqual([fristuhr.verstrichen_min(db, seit, jetzt + timedelta(minutes=spaeter), story) for spaeter in (0, 500)], [60, 60])
            self.assertEqual([fristuhr.verstrichen_min(db, seit, jetzt, g) for g in (andere, None)], [100, 100])
        kennung = self.adhoc(story)
        self.durchgang()
        self.assertEqual(self.pausen(story), [True], "Der Impuls ist gegeben, aber nicht erfüllt")
        self.setze(kennung, status="abgenommen")
        self.assertEqual([self.durchgang(), self.durchgang()], [[(story, "iteration")], []])
        self.assertEqual(self.pausen(story), [False])
        with kern.transaktion() as db:
            db.execute("UPDATE pausen SET bis = ?", (jetzt.isoformat(),))
        with kern.lesen() as db:
            self.assertEqual(fristuhr.verstrichen_min(db, seit, jetzt + timedelta(minutes=30), story), 90)
        arten = [n["art"] for n in kern.nachweise_lesen() if n["art"].startswith("fristuhr.pause")]
        self.assertEqual(arten, ["fristuhr.pause_beginnen", "fristuhr.pause_beenden"])

    def test_pausen_negativ_stop_im_durchgang(self):
        erste, zweite = self.gesperrt(geaendert=self.ALT), self.gesperrt()
        echt = konsequenzautomat.schritt

        def dann_stop(db, eintrag, m):
            self.stoppen()
            return echt(db, eintrag, m)
        with mock.patch.object(konsequenzautomat, "schritt", dann_stop):
            self.assertEqual(self.durchgang(), [], "STOP nach der Schreibsperre: Auch dieser Schritt wird nicht gebucht")
        self.assertEqual((self.schritte(erste), self.schritte(zweite), self.auftraege(erste), self.pausen(erste)), ([], [], [], []))
        self.assertEqual(self.zeilen("SELECT COUNT(*) FROM termine WHERE story = ?", erste), [(0,)])
        kern.stop_pfad().unlink()
        self.assertEqual(self.durchgang(), [(erste, "impuls"), (zweite, "impuls")])
        self.assertEqual((self.pausen(erste), self.pausen(zweite)), ([True], [True]))

    def test_pausen_negativ_stop_zwischen_den_pausen(self):
        erste, zweite = self.gesperrt(geaendert=self.ALT), self.gesperrt()
        echt = fristuhr.pause_beginnen

        def dann_stop(*args):
            self.stoppen()
            return echt(*args)
        with mock.patch.object(fristuhr, "pause_beginnen", dann_stop):
            self.assertEqual(self.durchgang(), [(erste, "impuls"), (zweite, "impuls")])
        self.assertEqual((self.pausen(erste), self.pausen(zweite)), ([True], []))

    def test_pausen_negativ_adhoc_gescheitert(self):
        """Der Impuls ist gegeben, sein Adhoc-Task verworfen: Die Frist läuft wieder, die Story bleibt gesperrt."""
        story = self.gesperrt()
        self.durchgang()
        kennung = self.adhoc(story)
        self.durchgang()
        self.assertEqual(self.pausen(story), [True])
        self.setze(kennung, status="verworfen")
        self.durchgang()
        self.assertEqual((self.pausen(story), self.sperre(story)), ([False], "gesperrt_impuls"))

    def test_pausen_ersetzte_adhoc(self):
        """S-1664: Die ersetzte Adhoc ist verworfen, ihr Ersatz offen: Die Pause läuft weiter und endet erst mit dessen Abnahme."""
        story = self.gesperrt()
        self.durchgang()
        alt = self.adhoc(story)
        self.durchgang()
        self.assertEqual(self.pausen(story), [True])
        self.assertEqual(len(self.zeilen("SELECT id FROM story_impulse WHERE story = ?", story)), 1)
        with self.als(None):
            self.ok(adhoc.ersetzen_einschalten_mensch("gruender", "Fixture"))
        with kern.transaktion() as db:
            db.execute("INSERT INTO adhoc_gelegenheiten (adhoc, empfaenger, ts) VALUES (?, 'a1-po', ?)", (alt, kern.jetzt_iso()))
        with self.als("einheit-a-po"), kern.transaktion() as db:
            neu, _ = adhoc.ersetzen(db, alt, "Testdaten über den zweiten Weg klären", "Testdaten liegen vor", "befund", "einheit-a-teamcoach",
                                    "Eigner reagiert nicht", "einheit-a-po")
        self.durchgang()
        self.assertEqual((self.pausen(story), self.sperre(story)), ([True], "gesperrt_impuls"))
        self.setze(neu, status="abgenommen")
        self.durchgang()
        self.assertEqual(self.pausen(story), [False])

    def test_pausen_negativ_niemand_geweckt(self):
        story = self.gesperrt()
        kern.json_schreiben(kern.overlay_ordner() / "einheit-a-teamcoach.json", {"id": "einheit-a-teamcoach", "status": "archiviert"})
        with self.assertRaises(kern.Verweigert) as r:
            self.durchgang()
        self.assertEqual((r.exception.grund, self.schritte(story), self.pausen(story)), ("empfaenger_unbekannt", [], []))

    def test_pausen_negativ_ohne_recht(self):
        story = self.gesperrt()
        with mock.patch.object(konsequenzautomat, "impuls_recht", lambda db: False):
            self.assertEqual(self.durchgang(), [(story, "impuls")])
            self.assertEqual(self.pausen(story), [])
        self.durchgang()
        self.assertEqual(self.pausen(story), [True])
        with mock.patch.object(konsequenzautomat, "impuls_recht", lambda db: False):
            self.durchgang()
        self.assertEqual(self.pausen(story), [False])

    def test_pausen_negativ_unlesbare_story_haelt_die_uebrigen_nicht_auf(self):
        kaputt, endet = self.gesperrt(), self.gesperrt()
        self.durchgang()
        beginnt = self.gesperrt()
        self.setze(endet, status="verworfen")
        self.setze(kaputt, status="in_arbeit", claim_ablauf="kaputt")
        with self.assertRaises(kern.Verweigert) as r:
            self.durchgang()
        self.assertEqual(r.exception.grund, "zeit_ungueltig")
        self.assertEqual([self.pausen(s) for s in (kaputt, endet, beginnt)], [[False], [False], [True]])
        with mock.patch.object(konsequenzautomat, "schritt", side_effect=kern.Verweigert("schritt_kaputt")), self.assertRaises(kern.Verweigert) as r:
            self.durchgang()
        self.assertEqual(r.exception.grund, "schritt_kaputt", "Der Fehler der Pausen verdeckt den der Schritte nicht")

    def test_pausen_negativ_kein_impuls_unter_stop(self):
        story = self.gesperrt()
        self.stoppen()
        self.impuls_verweigert("stop", story, self.ADHOC)
        self.assertEqual(self.zeilen("SELECT * FROM story_impulse"), [])

    def test_pausen_negativ_nur_die_wartende_story(self):
        """Nicht pausiert: ausgeschaltet, nach I1, unter einer ungültigen Tabelle, nach I3 rot, am Ende."""
        story = self.story_bereit()
        self.runden(story, 1)
        self.durchgang()
        self.assertEqual(self.pausen(story), [])
        self.runden(story, 1)
        with mock.patch.object(konsequenzen, "laden", return_value=[]), self.assertRaises(Exception):
            self.durchgang()
        self.assertEqual(self.pausen(story), [])
        schreibe_json(kern.konfiguration_pfad(), {})
        self.durchgang()
        self.assertEqual(self.pausen(story), [])
        self.einschalten()
        self.durchgang()
        self.assertEqual(self.pausen(story), [True])
        schreibe_json(kern.konfiguration_pfad(), {})
        self.durchgang()
        self.assertEqual(self.pausen(story), [False], "Ausgeschaltet bleibt keine Frist stehen")
        self.einschalten()
        self.durchgang()
        self.assertEqual(self.pausen(story), [False, True])
        self.setze(story, status="verworfen")
        self.durchgang()
        self.assertEqual(self.pausen(story), [False, False])
        self.setze(story, status="zurueck")
        self.setze(self.adhoc(story), status="abgenommen")
        self.runden(story, 1)
        self.assertEqual(self.durchgang(), [(story, "onhold")])
        self.assertEqual(self.pausen(story), [False, False])

    def test_pausen_negativ_fristuhr(self):
        """Überlappungen zählen einmal, leerer Gegenstand gilt für alle, verkehrte und fremde Pausen nicht; Ungültiges wird verweigert."""
        jetzt = kern.jetzt()

        def vor(minuten):
            return jetzt - timedelta(minutes=minuten)
        self.pause("automat", "S-1", vor(50), vor(30))
        self.pause("ticket", "S-1", vor(40), vor(20))
        self.pause("stop", "", vor(200), vor(90))
        self.pause("ticket", "S-2", vor(100), vor(0))
        self.pause("ticket", "S-1", vor(10), vor(15))
        with kern.lesen() as db:
            stand = [fristuhr.verstrichen_min(db, vor(100).isoformat(), jetzt, g) for g in ("S-1", "S-2", "S-3", None)]
            self.assertEqual(stand, [60, 0, 90, 90])
            self.assertEqual(fristuhr.verstrichen_min(db, vor(-5).isoformat(), jetzt, "S-1"), 0)
        with kern.transaktion() as db, self.assertRaises(kern.Verweigert) as r:
            fristuhr.pause_beginnen(db, "kontingent", "S-1", "plattform")
        self.assertEqual(r.exception.grund, "pause_art_unbekannt")
        with kern.transaktion() as db, self.assertRaises(kern.Verweigert) as r:
            fristuhr.pause_beenden(db, "kontingent", "S-1", "plattform")
        self.assertEqual(r.exception.grund, "pause_art_unbekannt")
        with kern.transaktion() as db:
            db.execute("INSERT INTO pausen (art, gegenstand, von) VALUES ('ticket', 'S-1', 'gestern')")
        with kern.lesen() as db, self.assertRaises(kern.Verweigert) as r:
            fristuhr.verstrichen_min(db, vor(100).isoformat(), jetzt, "S-1")
        self.assertEqual(r.exception.grund, "zeit_ungueltig")

    def test_pausen_negativ_doppelter_beginn_und_doppeltes_ende(self):
        with kern.im_kontext(kern.plattform_kontext(TAKT)), kern.transaktion() as db:
            self.assertEqual([fristuhr.pause_beenden(db, "automat", "S-1", "plattform"), fristuhr.pause_beginnen(db, "automat", "S-1", "plattform"),
                              fristuhr.pause_beginnen(db, "automat", "S-1", "plattform"), fristuhr.pause_beenden(db, "automat", "S-1", "plattform"),
                              fristuhr.pause_beenden(db, "automat", "S-1", "plattform")], [False, True, False, True, False])
        self.assertEqual(self.pausen("S-1"), [False])


# --- S-582, Rechte-Teil: Impulsrecht des Tandems hinter dem Schalter des Gründers, ausgeliefert aus ----------------------------

def befehl_s582(*argumente):
    """Ein Aufruf der CLI im selben Prozess, in einer eigenen Kopie des Kontexts. Liefert die Ausgabe."""
    ausgabe = io.StringIO()
    with contextlib.redirect_stdout(ausgabe):
        contextvars.copy_context().run(cli.main, list(argumente))
    return ausgabe.getvalue()


class S582Test(AutomatTest):
    """Den Schalter setzt hier nur die Fixture, über den Weg des Gründers im eigenen Terminal; kein Test dieser Klassen ersetzt `impuls_recht`."""

    def recht_ein(self, grund="Fixture"):
        with self.als(None):
            self.ok(konsequenzautomat.impulsrecht_einschalten_mensch("gruender", grund))

    def recht_aus(self, grund="Befund im Betrieb"):
        with self.als(None):
            self.ok(konsequenzautomat.impulsrecht_ausschalten_mensch("gruender", grund))

    def recht_an(self):
        with kern.lesen() as db:
            return konsequenzautomat.impuls_recht(db)

    def schalterzeile(self, stand, ts=None):
        with kern.transaktion() as db:
            db.execute("INSERT INTO konsequenzimpuls_schalter (id, stand, grund, mensch, ts) VALUES (?, ?, 'g', 'gruender', ?)",
                       (kern.neue_id(db, "KIS"), stand, ts or kern.jetzt_iso()))

    def schalterzeilen(self):
        return self.zeilen("SELECT COUNT(*) FROM konsequenzimpuls_schalter")[0][0]

    def gesperrt(self):
        """Eine Story nach I2 rot."""
        story = self.story_bereit()
        self.runden(story, 2)
        return story

    def per_werkzeug(self, agent, story, *tasks, ursache="regel"):
        eintrag = self.eintrag(story)
        erwartet = konsequenzautomat.rote_iterationen(eintrag) if eintrag else 0
        with self.als(agent):
            return backlog.konsequenz_impuls_geben(story, ursache, list(tasks) or [dict(self.ADHOC)], erwartet)

    def per_verb(self, akteur, story):
        """Das Verb selbst, ohne Ersatz des Rechts; liefert den Grund der Weigerung."""
        erwartet = konsequenzautomat.rote_iterationen(self.eintrag(story))
        with self.als(akteur), kern.transaktion() as db, self.assertRaises(kern.Verweigert) as r:
            konsequenzautomat.impuls_geben(db, story, akteur, "regel", [dict(self.ADHOC)], erwartet=erwartet)
        return r.exception.grund

    def pausen(self, story):
        return [bis == "" for bis, in self.zeilen("SELECT bis FROM pausen WHERE art = 'automat' AND gegenstand = ? ORDER BY rowid", story)]


class S582Impulsrecht(S582Test):
    def test_s582_ausgeliefert_ist_das_impulsrecht_aus(self):
        self.assertIn("143_konsequenzimpuls_schalter", [name for name, _ in kern.MIGRATIONEN])
        self.assertEqual(self.schalterzeilen(), 0)
        self.assertFalse(self.recht_an())
        self.assertFalse(hasattr(konsequenzautomat, "IMPULS_RECHT"), "das Recht steht nur im Schalter des Gründers")

    def test_s582_unlesbarer_oder_fremder_wert_ist_aus_und_die_juengste_zeile_gilt(self):
        for stand in ("AN", "ja", "", "true", " an", "an ", "1"):
            self.schalterzeile(stand)
            self.assertFalse(self.recht_an(), repr(stand))
        self.schalterzeile("an")
        self.assertTrue(self.recht_an())
        self.schalterzeile("kaputt")
        self.assertFalse(self.recht_an(), "die jüngste Zeile gilt, ein unbekannter Wert ist aus")
        self.schalterzeile("an", "2999-01-01T00:00:00+00:00")
        self.schalterzeile("aus", "2000-01-01T00:00:00+00:00")
        self.assertFalse(self.recht_an(), "die zuletzt eingefügte Zeile gilt, nicht die mit dem größten ts (S-582 Nachbesserung, Befund 1)")
        leer = sqlite3.connect(":memory:")
        self.addCleanup(leer.close)
        leer.row_factory = sqlite3.Row
        self.assertFalse(konsequenzautomat.impuls_recht(leer), "ohne Tabelle aus")

    def test_s582_einschalten_nur_mit_grund(self):
        with self.als(None):
            for grund in ("", "  ", None):
                self.nein(konsequenzautomat.impulsrecht_einschalten_mensch("gruender", grund), "pflichtfeld_leer:grund")
            self.nein(konsequenzautomat.impulsrecht_einschalten_mensch("gruender", "x" * (planung.GO_TEXT_MAX + 1)), "text_zu_lang:grund")
        self.assertEqual((self.schalterzeilen(), self.recht_an()), (0, False))

    def test_s582_kein_agentenweg_setzt_den_schalter(self):
        """Je Richtung: Agent (Stab, Architekt, Tandem, T-PO), Architektenweg (Chat, Dauerauftrag, Vollmacht), Stab-Sitzung, fehlendes Terminal und das Sparring
        verweigern `nur_gruender_terminal`, vor jeder anderen Prüfung. Es entsteht keine Zeile."""
        wege = set()
        for aufruf in (konsequenzautomat.impulsrecht_einschalten_mensch, konsequenzautomat.impulsrecht_ausschalten_mensch):
            for agent in (kern.STAB_AGENT, "unternehmensarchitekt", "einheit-a-po", "einheit-a-teamcoach", "a1-po"):
                with self.subTest(aufruf=aufruf.__name__, agent=agent), self.als(agent):
                    wege.add(self.nein(aufruf("gruender", "g"), "nur_gruender_terminal")["daten"]["weg"])
            for art in ("chat", "dauerauftrag", "vollmacht"):
                with self.subTest(aufruf=aufruf.__name__, art=art), kern.im_kontext(architekt(art)):
                    wege.add(self.nein(aufruf("gruender", "g"), "nur_gruender_terminal")["daten"]["weg"])
            with self.als(None), mock.patch.dict(os.environ, {"COASE_SITZUNG": "S-1"}):
                wege.add(self.nein(aufruf("gruender", "g"), "nur_gruender_terminal")["daten"]["weg"])
            with self.als(None), mock.patch.object(kern, "terminal_fehlt", lambda *a, **k: "stdin"):
                wege.add(self.nein(aufruf("gruender", "g"), "nur_gruender_terminal")["daten"]["weg"])
            with self.als(None):
                wege.add(self.nein(aufruf("sparring", "g"), "nur_gruender_terminal")["daten"]["weg"])
        self.assertEqual(wege, {"agent", "architektenweg", "sitzung", "kein_terminal", "nur_gruender"})
        self.assertEqual((self.schalterzeilen(), self.recht_an()), (0, False))

    def test_s582_kein_agent_schaltet_ueber_den_befehl(self):
        for agent in (kern.STAB_AGENT, "unternehmensarchitekt"):
            with self.als(agent):
                for aktion in ("einschalten", "ausschalten"):
                    text = befehl_s582("konsequenzimpuls", aktion, "--grund", "g")
                    self.assertTrue(text.startswith("REFUSED nur_gruender_terminal"), text)
        self.assertEqual((self.schalterzeilen(), self.recht_an()), (0, False))

    def test_s582_schalter_ist_weder_werkzeug_noch_konfiguration_noch_vollmacht(self):
        namen = {f.werkzeug["name"] for p in profile.PLATTFORMEN for f in importlib.import_module(p).WERKZEUGE}
        self.assertEqual({n for n in namen if "konsequenzimpuls" in n or "impulsrecht" in n}, set(), "kein Werkzeug schaltet")
        for handlung in ("konsequenzimpuls.einschalten", "konsequenzimpuls.ausschalten"):
            self.assertIsNone(handlung_weg.zeile_fuer(handlung), "keine Zeile von E-16, also keine der Vollmacht")
            self.assertIn(handlung, handlung_weg.CLI_NUR_GRUENDER)
            self.assertNotIn(handlung, dauerauftrag.HANDLUNGEN, "kein Dauerauftrag trägt es")
            self.assertNotIn(handlung, vollmacht.WIRKSAM)
        self.assertIn("konsequenzautomat:_impulsrecht_schalten", handlung_weg.AUFRUFSTELLEN)
        self.assertIsNone(handlung_weg.AUFRUFSTELLEN["konsequenzautomat:_impulsrecht_schalten"], "nie in der Stab-Sitzung")
        kern.konfiguration_setzen(konsequenzimpuls=True, impuls_recht=True, konsequenzimpuls_schalter="an")
        self.assertFalse(self.recht_an(), "die Konfiguration schaltet nichts")
        ordner = Path(konsequenzautomat.__file__).resolve().parent
        stellen = [d.name for d in sorted(ordner.glob("*.py")) for _ in range(d.read_text(encoding="utf-8").count("INTO konsequenzimpuls_schalter"))]
        self.assertEqual(stellen, ["konsequenzautomat.py"])
        rumpf = inspect.getsource(konsequenzautomat._impulsrecht_schalten)
        self.assertLess(rumpf.index("nur_gruender_terminal"), rumpf.index("INTO konsequenzimpuls_schalter"))

    def test_s582_ausschalten_nimmt_das_recht_zurueck(self):
        self.einschalten()
        story = self.gesperrt()
        self.recht_ein()
        self.assertTrue(self.recht_an())
        self.recht_aus()
        self.assertFalse(self.recht_an())
        self.nein(self.per_werkzeug("einheit-a-po", story), "impuls_ohne_recht")
        self.assertEqual(self.zeilen("SELECT * FROM story_impulse"), [])
        ein, aus = self.letzter("konsequenzimpuls.einschalten"), self.letzter("konsequenzimpuls.ausschalten")
        self.assertEqual((ein["agent"], aus["agent"], ein["daten"]["stand"], aus["daten"]["stand"]), ("mensch:gruender", "mensch:gruender", "an", "aus"))
        self.assertNotIn("Befund im Betrieb", json.dumps(aus["daten"], ensure_ascii=False), "der Grund steht nur in der Tabelle")

    def test_s582_gruender_schaltet_ueber_den_befehl_ein_und_aus(self):
        with self.als(None):
            text = befehl_s582("konsequenzimpuls", "einschalten", "--grund", "Gründer", "--mensch", "gruender")
        self.assertTrue(text.startswith("DECIDED"), text)
        self.assertTrue(self.recht_an())
        with self.als(None):
            self.assertTrue(befehl_s582("konsequenzimpuls", "einschalten", "--grund", "").startswith("REFUSED pflichtfeld_leer:grund"))
            self.assertTrue(befehl_s582("konsequenzimpuls", "ausschalten", "--grund", "Befund").startswith("DECIDED"))
        self.assertFalse(self.recht_an())


class S582Werkzeug(S582Test):
    def test_s582_aus_bleibt_aus_werkzeug_und_verb(self):
        """Ausgeliefert, mit konsequenzautomat true: Werkzeug und Verb verweigern impuls_ohne_recht, die Pause automat beginnt nicht, kein SI-n entsteht."""
        self.einschalten()
        story = self.gesperrt()
        self.assertEqual(self.durchgang(), [(story, "impuls")])
        self.assertEqual(self.pausen(story), [], "ohne Recht beginnt die Pause automat nicht")
        antwort = self.nein(self.per_werkzeug("einheit-a-po", story), "impuls_ohne_recht")
        self.assertIn("konsequenzimpuls einschalten", antwort["daten"]["ersatz"])
        self.nein(self.per_werkzeug("einheit-a-teamcoach", "S-999"), "impuls_ohne_recht")  # vor jedem Lesen der Story
        self.assertEqual(self.per_verb("einheit-a-po", story), "impuls_ohne_recht")
        self.durchgang()
        self.assertEqual(self.pausen(story), [])
        for tabelle in ("story_impulse", "adhoc", "konsequenzimpuls_schalter"):
            self.assertEqual(self.zeilen(f"SELECT * FROM {tabelle}"), [], tabelle)
        self.assertEqual([e for e in self.kette() if e["art"] in ("konsequenz.impuls", "backlog.konsequenz_impuls_geben") and e["ergebnis"] == "DECIDED"], [])
        self.assertEqual(self.sperre(story), "gesperrt_impuls")

    def test_s582_recht_an_aber_automat_aus(self):
        self.recht_ein()
        story = self.gesperrt()
        for werte in ({}, {konsequenzautomat.SCHALTER: False}, {konsequenzautomat.SCHALTER: "true"}):
            with self.subTest(werte=werte):
                schreibe_json(kern.konfiguration_pfad(), werte)
                self.nein(self.per_werkzeug("einheit-a-po", story), "automat_ausgeschaltet")
                self.assertEqual(self.per_verb("einheit-a-po", story), "automat_ausgeschaltet")
        self.assertEqual(self.zeilen("SELECT * FROM story_impulse"), [])

    def test_s582_eingeschaltet_gibt_der_e_po_den_impuls_ueber_das_werkzeug(self):
        self.einschalten()
        self.recht_ein()
        story = self.gesperrt()
        self.assertEqual(self.durchgang(), [(story, "impuls")])
        self.assertEqual(self.pausen(story), [True], "mit Recht ruht die Frist, solange der Impuls kommen kann")
        daten = self.ok(self.per_werkzeug("einheit-a-po", story))
        self.assertEqual((daten["story"], daten["rote_iterationen"]), (story, 2))
        self.assertEqual(self.zeilen("SELECT id, story, rote_iterationen, ursache, von FROM story_impulse"), [(daten["id"], story, 2, "regel", "einheit-a-po")])
        (kennung,), = self.zeilen("SELECT id FROM adhoc WHERE impuls = ?", daten["id"])
        eintrag = self.letzter("backlog.konsequenz_impuls_geben")
        self.assertEqual((eintrag["agent"], eintrag["ergebnis"], eintrag["daten"]["id"]), ("einheit-a-po", "DECIDED", daten["id"]))
        self.assertEqual(self.letzter("konsequenz.impuls")["daten"]["adhoc"], [kennung])
        self.nein(self.per_werkzeug("einheit-a-teamcoach", story), "impuls_schon_gegeben")
        self.setze(kennung, status="abgenommen")
        self.assertEqual(self.sperre(story), "", "nach dem erfüllten Impuls folgt I3")

    def test_s582_nur_das_tandem_der_einheit(self):
        """Recht an: T-PO, T-AM (E-UT), T-UT, Architekt und Stab erhalten nicht_tandem_der_einheit; der E-PO der Einheit kommt durch."""
        self.einschalten()
        self.recht_ein()
        story = self.gesperrt()
        for fremd in ("a1-po", "a1-teamcoach", "a1-autor-1", "unternehmensarchitekt", kern.STAB_AGENT):
            with self.subTest(fremd=fremd):
                self.nein(self.per_werkzeug(fremd, story), "nicht_tandem_der_einheit")
        self.assertEqual(self.zeilen("SELECT * FROM story_impulse"), [])
        self.assertEqual(self.ok(self.per_werkzeug("einheit-a-po", story))["story"], story)

    def test_s582_nach_ausschalten_verweigert_das_werkzeug(self):
        self.einschalten()
        self.recht_ein()
        erste, zweite = self.gesperrt(), self.gesperrt()
        self.ok(self.per_werkzeug("einheit-a-po", erste))
        self.recht_aus()
        self.nein(self.per_werkzeug("einheit-a-po", zweite), "impuls_ohne_recht")
        self.assertEqual(self.per_verb("einheit-a-teamcoach", zweite), "impuls_ohne_recht")
        self.assertEqual(self.zeilen("SELECT story FROM story_impulse"), [(erste,)], "der gegebene Impuls bleibt")
        self.durchgang()
        self.assertEqual((self.pausen(erste), self.pausen(zweite)), ([], []))

    def test_s582_werkzeug_an_backlog_und_in_der_positivliste(self):
        werkzeuge = {f.werkzeug["name"]: f for f in backlog.WERKZEUGE}
        self.assertIn("konsequenz_impuls_geben", werkzeuge)
        werkzeug = werkzeuge["konsequenz_impuls_geben"].werkzeug
        self.assertFalse(werkzeug["liest"])
        self.assertEqual({k: v["type"] for k, v in werkzeug["inputSchema"]["properties"].items()},
                         {"story": "string", "ursache": "string", "tasks": "array", "erwartet": "integer"})
        self.assertEqual(sorted(werkzeug["inputSchema"]["required"]), ["erwartet", "story", "tasks", "ursache"])
        self.assertIn("konsequenz_impuls_geben", profile.werkzeug_positivliste()["backlog"])


class S582Befund(S582Test):
    """Nachbesserung, Befund 1: Die jüngste Entscheidung des Gründers ist die zuletzt eingefügte Zeile, nicht die mit dem größten ts (Wanduhr)."""

    def uhr(self, ts):
        return mock.patch.object(kern, "jetzt_iso", lambda *a, **k: ts)

    def test_s582_befund_ausschalten_nach_uhrruecksprung_nimmt_das_recht_zurueck(self):
        """Echter Weg des Gründers: ein um 12:00, Uhr 10 Minuten zurück, aus um 11:55. Das Recht ist aus, das Werkzeug verweigert impuls_ohne_recht."""
        self.einschalten()
        story = self.gesperrt()
        with self.uhr("2026-12-04T12:00:00+00:00"):
            self.recht_ein()
        self.assertTrue(self.recht_an())
        with self.uhr("2026-12-04T11:55:00+00:00"):
            self.recht_aus()
        self.assertEqual(self.zeilen("SELECT stand, ts FROM konsequenzimpuls_schalter ORDER BY rowid"),
                         [("an", "2026-12-04T12:00:00+00:00"), ("aus", "2026-12-04T11:55:00+00:00")])
        self.assertFalse(self.recht_an(), "das spätere Ausschalten gilt, auch mit kleinerem ts")
        self.nein(self.per_werkzeug("einheit-a-po", story), "impuls_ohne_recht")
        self.assertEqual(self.per_verb("einheit-a-teamcoach", story), "impuls_ohne_recht")
        self.assertEqual(self.zeilen("SELECT * FROM story_impulse"), [])

    def test_s582_befund_es_gilt_die_einfuegereihenfolge_nicht_der_ts(self):
        """Trennscharf auf den Grund: nicht „aus gewinnt“, sondern die zuletzt eingefügte Zeile; ts entscheidet in keiner Richtung."""
        self.schalterzeile("an", "2999-01-01T00:00:00+00:00")
        self.schalterzeile("aus", "2000-01-01T00:00:00+00:00")
        self.assertFalse(self.recht_an(), "aus zuletzt eingefügt, trotz kleinerem ts")
        self.schalterzeile("an", "1999-01-01T00:00:00+00:00")
        self.assertTrue(self.recht_an(), "an zuletzt eingefügt, trotz kleinstem ts")
        rumpf = inspect.getsource(konsequenzautomat.impuls_recht)
        self.assertIn("ORDER BY rowid DESC LIMIT 1", rumpf)
        self.assertNotIn("ORDER BY ts", rumpf)


class SchnittZumWechsel(AutomatTest, TorFall):
    """S-1645 k1: `wechsel_moeglich` nur nach `planung.story_schneiden` einer gesperrten Story ohne neuen Planmangel. Das Tor gilt mit der echten Regel L2."""

    def setUp(self):
        super().setUp()
        self.einschalten()
        self.mit("L2")  # vor der Planung: Eine Planung, die bei ausgeschaltetem Tor entsteht, bleibt `alt`
        self.alt = self.story_bereit()
        feature = self.eintrag(self.alt)["parent"]
        self.teile = [self.story_bereit(feature), self.story_bereit(feature)]
        traeger = mock.patch.object(planung, "_schnitt_muss_ohne_traeger", return_value=[])  # Träger sind nicht der Gegenstand
        traeger.start()
        self.addCleanup(traeger.stop)

    def bis_i3(self):
        self.nach_impuls(self.alt)
        self.runden(self.alt, 1)

    def schneiden(self):
        with self.als("a1-po"):
            return planung.story_schneiden(self.alt, self.teile, "neuer Ansatz")

    def moeglich(self):
        with kern.lesen() as db:
            return konsequenzautomat.wechsel_moeglich(db, self.alt)

    def vermerke(self):
        return self.zeilen("SELECT eintrag, vorher, nachher FROM eintrag_aenderungen WHERE feld = ?", konsequenzautomat.SCHNITT)

    def einwand(self, kennung):
        return {"regel": "L2", "version": 1, "schwere": "test", "code": "eingang_ohne_kante", "kennung": kennung, "text": "t"}

    def test_a_gruener_schnitt_macht_den_wechsel_moeglich(self):
        self.bis_i3()
        self.assertEqual(self.durchgang(), [(self.alt, "onhold")])
        self.assertFalse(self.moeglich())
        self.ok(self.schneiden())
        self.assertTrue(self.moeglich())
        self.assertEqual(self.vermerke(), [(self.alt, "3", json.dumps(self.teile))])
        self.assertEqual(self.durchgang(), [(self.alt, "wechsel")])
        self.assertEqual(self.sperre(self.alt), "gesperrt_konsequenz")

    def test_b_ohne_schnitt_falsch(self):
        self.bis_i3()
        self.assertFalse(self.moeglich())
        self.assertEqual(self.durchgang(), [(self.alt, "onhold")])

    def test_b_verweigerter_schnitt_falsch(self):
        self.bis_i3()
        with mock.patch.object(planlinter, "pruefen", side_effect=[[], [self.einwand(self.teile[0])]]):
            self.nein(self.schneiden(), "planlinter_verstoss")
        self.assertEqual((self.moeglich(), self.vermerke()), (False, []))

    def test_b_einwand_nur_am_teil_ist_neu(self):
        self.bis_i3()
        with mock.patch.object(planlinter, "einwaende", return_value=[self.einwand(self.teile[1])]):
            self.ok(self.schneiden())
        self.assertEqual((self.moeglich(), self.vermerke()), (False, []))

    def schnitt_mit(self, *funde):
        """Jeder Lauf des Linters liefert `funde`, auch der vor dem Schnitt; das Tor ist aus, damit nur der Vermerk zählt."""
        self.bis_i3()
        self.alt_und_tor_aus()
        with mock.patch.object(planlinter, "einwaende", return_value=list(funde)):
            return self.nachweis_zum_schnitt()

    def kurz(self, kennung, **anders):
        return {"regel": "L2", "code": "eingang_ohne_kante", "kennung": kennung, **anders}

    def test_a_alter_mangel_vermerkt_und_steht_als_uebernommen(self):
        befund = self.schnitt_mit(self.einwand(self.alt), *(self.einwand(t) for t in self.teile))
        self.assertEqual((befund["einwaende"], befund["vermerk"]), ([], True))
        self.assertEqual(befund["uebernommen"], [{"teil": t, **self.kurz(t)} for t in self.teile])
        self.assertTrue(self.moeglich())

    def test_b_mehr_einwaende_als_an_der_alten_story_sind_neu(self):
        eins, zwei = self.teile
        befund = self.schnitt_mit(self.einwand(self.alt), self.einwand(eins), self.einwand(f"{eins}:k1"), self.einwand(zwei))
        self.assertEqual((befund["einwaende"], befund["vermerk"]), ([self.kurz(eins), self.kurz(f"{eins}:k1")], False))
        self.assertEqual(befund["uebernommen"], [{"teil": zwei, **self.kurz(zwei)}])
        self.assertEqual((self.moeglich(), self.vermerke()), (False, []))

    def test_b_anderer_code_oder_andere_regel_ist_neu(self):
        self.bis_i3()
        self.alt_und_tor_aus()
        for anders in (dict(code="anderer"), dict(regel="R-20")):
            funde = [self.einwand(self.alt), {**self.einwand(self.teile[0]), **anders}]
            with self.subTest(anders=anders), mock.patch.object(planlinter, "einwaende", return_value=funde):
                befund = self.nachweis_zum_schnitt()
                self.assertEqual((befund["einwaende"], befund["uebernommen"], befund["vermerk"]), ([self.kurz(self.teile[0], **anders)], [], False))
        self.assertEqual((self.moeglich(), self.vermerke()), (False, []))

    def test_b_nicht_pruefbar_wird_nie_uebernommen(self):
        self.bis_i3()
        self.alt_und_tor_aus()
        with kern.lesen() as db:
            plan_id = planung.planung_von(db, self.alt)["id"]
        for code in planung.SCHNITT_NICHT_PRUEFBAR:
            kennungen = (self.alt, self.teile[0], plan_id)
            with self.subTest(code=code), mock.patch.object(planlinter, "einwaende", return_value=[{**self.einwand(k), "code": code} for k in kennungen]):
                befund = self.nachweis_zum_schnitt()
                self.assertEqual((befund["einwaende"], befund["uebernommen"], befund["vermerk"]),
                                 ([self.kurz(self.teile[0], code=code), self.kurz(plan_id, code=code)], [], False))
        self.assertEqual((self.moeglich(), self.vermerke()), (False, []))

    def test_b_alter_stand_nicht_zu_rechnen(self):
        self.bis_i3()
        self.alt_und_tor_aus()
        echt = planlinter.plan_lesen

        def ohne_alte(*args, **kwargs):
            plan = echt(*args, **kwargs)
            return {**plan, "stories": [s for s in plan["stories"] if s["id"] != self.alt]}

        for erster in (OSError(), ohne_alte):
            gelesen = []

            def lesen(*args, **kwargs):
                gelesen.append(True)
                if len(gelesen) > 1:
                    return echt(*args, **kwargs)
                if isinstance(erster, OSError):
                    raise erster
                return erster(*args, **kwargs)

            with self.subTest(erster=erster), mock.patch.object(planlinter, "plan_lesen", side_effect=lesen):
                befund = self.nachweis_zum_schnitt()
                self.assertEqual((befund["alter_stand"], befund["vermerk"]), ("nicht_gerechnet", False))
        self.assertEqual((self.moeglich(), self.vermerke()), (False, []))

    def test_b_alter_stand_wird_vor_dem_schnitt_gerechnet(self):
        vorgaengerin = self.story_bereit(self.eintrag(self.alt)["parent"])
        self.bis_i3()
        self.alt_und_tor_aus()
        with kern.transaktion() as db:
            db.execute("INSERT INTO story_vorgaenger (story, vorgaengerin, von, ts) VALUES (?, ?, 'a1-po', ?)", (self.alt, vorgaengerin, kern.jetzt_iso()))
        echt = planlinter.plan_lesen
        kanten = []

        def gezaehlt(db, *args, **kwargs):
            kanten.append(db.execute("SELECT COUNT(*) FROM story_vorgaenger").fetchone()[0])
            return echt(db, *args, **kwargs)

        with kern.lesen() as db:
            stand = db.execute("SELECT COUNT(*) FROM story_vorgaenger").fetchone()[0]
        with mock.patch.object(planlinter, "plan_lesen", side_effect=gezaehlt):
            self.ok(self.schneiden())
        self.assertEqual(kanten[:2], [stand, stand + len(self.teile)], "erst die alte Story ohne Kanten des Schnitts, dann die Teile")

    def alt_und_tor_aus(self):
        with kern.transaktion() as db:
            db.execute("UPDATE planungen SET planlinter = 'alt', planlinter_regeln = 'alt'")
        self.mit("L2", tor="aus")

    def nachweis_zum_schnitt(self):
        with mock.patch.object(kern, "nachweis", wraps=kern.nachweis) as nachweis:
            self.ok(self.schneiden())
        return next(a.args[1]["linter_zum_schnitt"] for a in nachweis.call_args_list if a.args[0] == "planung.story_schneiden")

    def test_e_alte_planung_ohne_tor_wird_gerechnet(self):
        self.bis_i3()
        self.alt_und_tor_aus()
        self.assertEqual(self.nachweis_zum_schnitt(), {"einwaende": [], "uebernommen": [], "ungeprueft": [], "gilt_hier_nicht": [], "vermerk": True})
        self.assertTrue(self.moeglich())

    def test_e_einwand_bei_ausgeschaltetem_tor_verweigert_nicht_und_vermerkt_nicht(self):
        self.bis_i3()
        self.alt_und_tor_aus()
        with mock.patch.object(planlinter, "einwaende", return_value=[self.einwand(self.teile[0])]):
            befund = self.nachweis_zum_schnitt()
        self.assertEqual((befund["vermerk"], befund["einwaende"]), (False, [{"regel": "L2", "code": "eingang_ohne_kante", "kennung": self.teile[0]}]))
        self.assertEqual((self.moeglich(), self.vermerke()), (False, []))

    def test_linter_unlesbar_kein_vermerk_und_keine_weigerung(self):
        self.bis_i3()
        self.alt_und_tor_aus()
        with mock.patch.object(planlinter, "plan_lesen", side_effect=OSError):
            self.assertEqual(self.nachweis_zum_schnitt(), {"fehler": "OSError", "vermerk": False})
        self.assertEqual((self.moeglich(), self.vermerke()), (False, []))

    L8_OHNE_QUELLE = {"regel": "L8", "code": "datenquelle_fehlt", "feld": "kosten_usd"}

    def mit_l8(self):
        """Zur Regel L2 aus `setUp` die echte Regel L8 mit der ausgelieferten Zeile, Tor aus. Liefert die Testdaten zum Ändern."""
        patch = mock.patch.dict(planlinter.REGELN, {"L8": planlinter._l8})
        patch.start()
        self.addCleanup(patch.stop)
        daten = planlinter.laden()  # die Daten aus `mit`, nicht die Datei
        zeile = next(z for z in json.loads(planlinter.DATEI.read_text(encoding="utf-8"))["regeln"] if z["regel"] == "L8")
        daten["regeln"].append({**zeile, "schwere": daten["schweren"][0]})
        daten["tor"] = "aus"
        return daten

    def test_ungepruefte_regel_steht_im_nachweis_und_verhindert_den_vermerk(self):
        self.bis_i3()
        for anders in (dict(regel="R-20"), dict(code="grenze_fehlt"), dict(feld="tokens")):
            zeile = {**self.L8_OHNE_QUELLE, **anders}
            with self.subTest(anders=anders), mock.patch.object(planlinter, "nicht_anwendbar", return_value=[self.L8_OHNE_QUELLE, zeile]):
                befund = self.nachweis_zum_schnitt()
                self.assertEqual((befund["ungeprueft"], befund["vermerk"]), ([self.L8_OHNE_QUELLE, zeile], False))
                self.assertEqual((self.moeglich(), self.vermerke()), (False, []))

    def test_l8_ohne_datenquelle_steht_ungeprueft_im_nachweis_und_vermerkt(self):
        self.bis_i3()
        self.mit_l8()
        befund = self.nachweis_zum_schnitt()
        self.assertEqual((befund["einwaende"], befund["ungeprueft"], befund["vermerk"]), ([], [self.L8_OHNE_QUELLE], True))
        self.assertTrue(self.moeglich())

    def test_regel_nur_zur_planfreigabe_gilt_hier_nicht_und_vermerkt(self):
        self.bis_i3()
        daten = planlinter.laden()  # die Daten aus `mit`, nicht die Datei
        zeile = next(z for z in json.loads(planlinter.DATEI.read_text(encoding="utf-8"))["regeln"] if z["regel"] == "B-k13")
        daten["regeln"].append({**zeile, "schwere": daten["schweren"][0]})
        with mock.patch.dict(planlinter.REGELN, {"B-k13": lambda plan, daten: []}):
            befund = self.nachweis_zum_schnitt()
        self.assertEqual((befund["gilt_hier_nicht"], befund["ungeprueft"], befund["vermerk"]), ([{"regel": "B-k13", "code": "nur_planfreigabe"}], [], True))
        self.assertTrue(self.moeglich())

    def test_l8_mit_datenquelle_gilt_voll(self):
        """Die alte Story hat eine Schätzung, die Teile keine: Der Einwand ist neu."""
        self.bis_i3()
        self.mit_l8()
        echt = planlinter.plan_lesen

        def alte_geschaetzt(*args, **kwargs):
            plan = echt(*args, **kwargs)
            return {**plan, "stories": [{**s, "kosten_usd": 0.01} if s["id"] == self.alt else s for s in plan["stories"]]}

        with mock.patch.object(planlinter, "_ohne_quelle", return_value=[]), mock.patch.object(planlinter, "plan_lesen", side_effect=alte_geschaetzt):
            befund = self.nachweis_zum_schnitt()
        self.assertEqual(([(e["regel"], e["code"]) for e in befund["einwaende"]], befund["ungeprueft"], befund["vermerk"]),
                         ([("L8", "schaetzung_fehlt")] * 2, [], False))
        self.assertEqual((self.moeglich(), self.vermerke()), (False, []))

    def test_l8_ohne_grenzwert_vermerkt_nicht(self):
        self.bis_i3()
        self.mit_l8()["l8"]["grenze_usd"] = {}
        befund = self.nachweis_zum_schnitt()
        self.assertEqual(([(e["regel"], e["code"]) for e in befund["einwaende"]], befund["vermerk"]), ([("L8", "grenze_fehlt")] * 2, False))
        self.assertEqual((self.moeglich(), self.vermerke()), (False, []))

    def test_ohne_eintrag_in_den_daten_gibt_es_keine_ausnahme(self):
        self.bis_i3()
        self.mit_l8()["vermerk_ohne_quelle"] = []
        befund = self.nachweis_zum_schnitt()
        self.assertEqual((befund["ungeprueft"], befund["vermerk"]), ([self.L8_OHNE_QUELLE], False))
        self.assertEqual((self.moeglich(), self.vermerke()), (False, []))

    def test_die_daten_koennen_die_ausnahme_nicht_weiter_fassen(self):
        ausgeliefert = json.loads(planlinter.DATEI.read_text(encoding="utf-8"))
        self.assertEqual(ausgeliefert["vermerk_ohne_quelle"], [self.L8_OHNE_QUELLE])
        daten = planlinter.laden()  # die Daten aus `mit`, passend zu den eingehängten Regeln
        self.assertEqual(planlinter.strukturfehler(daten), [])
        fremd = [{**self.L8_OHNE_QUELLE, **a} for a in (dict(regel="L2"), dict(regel=["L8"]), dict(code="grenze_fehlt"), dict(feld="tokens"), dict(zusatz=1))]
        for wert in (*[[self.L8_OHNE_QUELLE, f] for f in fremd], {}, "L8", None):
            with self.subTest(wert=wert):
                self.assertEqual(planlinter.strukturfehler({**daten, "vermerk_ohne_quelle": wert}), ["vermerk_ohne_quelle: form_ungueltig"])

    def test_b_schnitt_einer_frueheren_iteration_zaehlt_nicht(self):
        self.runden(self.alt, 2)
        self.ok(self.schneiden())
        self.assertTrue(self.moeglich())
        self.setze(self.adhoc(self.alt), status="abgenommen")
        self.runden(self.alt, 1)
        self.assertFalse(self.moeglich())
        self.assertEqual(self.durchgang(), [(self.alt, "onhold")])

    def test_b_ohne_rote_iteration_kein_vermerk(self):
        self.ok(self.schneiden())
        self.assertEqual((self.moeglich(), self.vermerke()), (False, []))

    def test_c_teile_zaehlen_ab_null_und_die_alte_story_bleibt(self):
        self.bis_i3()
        alt = self.eintrag(self.alt)
        schritte = self.zeilen("SELECT * FROM konsequenz_schritte ORDER BY rowid")
        self.ok(self.schneiden())
        self.assertEqual([konsequenzautomat.rote_iterationen(self.eintrag(t)) for t in self.teile], [0, 0])
        self.assertEqual([self.sperre(t) for t in self.teile], ["", ""])
        neu = self.eintrag(self.alt)
        self.assertEqual((neu["status"], neu["runde"], konsequenzautomat.rote_iterationen(neu)), (alt["status"], alt["runde"], 3))
        self.assertEqual(self.zeilen("SELECT * FROM konsequenz_schritte ORDER BY rowid"), schritte)

    def test_d_kein_neues_werkzeug_und_kein_neues_recht(self):
        self.assertNotIn("story_schneiden", profile.werkzeug_positivliste().get("planung", []))
        werkzeuge = [w.werkzeug["name"] for w in profile.werkzeuge_zugelassen("planung", planung.WERKZEUGE)]
        self.assertNotIn("story_schneiden", werkzeuge)
        self.assertNotIn("schnitt_vermerken", werkzeuge)

    # --- S-1696: der Nachweis nennt eine Änderung der alten Story zwischen Sperre und Schnitt ---

    def alles_davor(self):
        """Die Zeiten sind sekundengenau: Was bis hier an der alten Story geschrieben wurde, liegt sicher vor ihrer Sperre."""
        with kern.transaktion() as db:
            for tabelle, spalte in (("kriterien", "eintrag"), ("eintrag_aenderungen", "eintrag")):
                db.execute(f"UPDATE {tabelle} SET ts = '2000-01-01T00:00:00+00:00' WHERE {spalte} = ?", (self.alt,))

    def aendern(self, ts=None):
        """Ein geändertes Feld und eine neue Fassung ihres Kriteriums s1 an der alten Story, wie die Werkzeuge sie schreiben. Liefert die Kennung der Änderung."""
        ts = ts or kern.jetzt_iso()
        with kern.transaktion() as db:
            kennung = kern.neue_id(db, "EA")
            db.execute("INSERT INTO eintrag_aenderungen (id, eintrag, feld, vorher, nachher, von, ts) VALUES (?, ?, 'was', 'alt', 'neu', 'a1-po', ?)",
                       (kennung, self.alt, ts))
            zeile = dict(db.execute("SELECT * FROM kriterien WHERE eintrag = ? AND schluessel = 's1' ORDER BY version DESC LIMIT 1", (self.alt,)).fetchone())
            zeile.update(version=zeile["version"] + 1, ts=ts)
            db.execute(f"INSERT INTO kriterien ({', '.join(zeile)}) VALUES ({', '.join('?' * len(zeile))})", list(zeile.values()))
        return kennung

    def nachweis_des_schnitts(self):
        with mock.patch.object(kern, "nachweis", wraps=kern.nachweis) as nachweis:
            ergebnis = self.ok(self.schneiden())
        daten = next(a.args[1] for a in nachweis.call_args_list if a.args[0] == "planung.story_schneiden")
        return daten, ergebnis

    def test_s1696_a_aenderung_nach_der_sperre_steht_im_nachweis(self):
        self.bis_i3()
        self.alles_davor()
        kennung = self.aendern()
        genannt = self.nachweis_des_schnitts()[0]["geaendert_seit_sperre"]
        self.assertEqual((genannt["felder"], genannt["aenderungen"], genannt["kriterien"]), (["was"], [kennung], ["s1:2"]))

    def test_s1696_a_sperre_gilt_ab_der_zweiten_roten_iteration_auch_nach_weiteren_rueckgaben(self):
        self.runden(self.alt, 2)
        self.alles_davor()
        with kern.transaktion() as db:  # die beiden Rückgaben und eine dritte mit Abstand, dazwischen die Änderung
            db.execute("UPDATE rueckgaben SET ts = '2001-01-01T00:00:00+00:00' WHERE eintrag = ?", (self.alt,))
        kennung = self.aendern("2002-01-01T00:00:00+00:00")
        self.runden_ohne_sperre(1)
        self.assertEqual(self.nachweis_des_schnitts()[0]["geaendert_seit_sperre"]["aenderungen"], [kennung])

    def runden_ohne_sperre(self, n):
        """Rückgaben an der schon gesperrten Story, die niemand ziehen kann: wie von AM oder PO."""
        with mock.patch.object(konsequenzautomat, "sperre", return_value=""):
            self.runden(self.alt, n)

    def test_s1696_b_ohne_aenderung_keine_nennung(self):
        self.bis_i3()
        self.alles_davor()
        daten = self.nachweis_des_schnitts()[0]
        self.assertNotIn("geaendert_seit_sperre", daten)

    def test_s1696_b_aenderung_vor_der_sperre_wird_nicht_genannt(self):
        self.aendern("2000-01-01T00:00:00+00:00")
        self.bis_i3()
        self.alles_davor()
        self.assertNotIn("geaendert_seit_sperre", self.nachweis_des_schnitts()[0])

    def test_s1696_b_ohne_sperre_keine_nennung(self):
        self.runden(self.alt, 1)
        self.aendern()
        self.assertEqual(self.sperre(self.alt), "")
        self.assertNotIn("geaendert_seit_sperre", self.nachweis_des_schnitts()[0])

    def test_s1696_c_mit_aenderung_laeuft_der_schnitt_wie_ohne(self):
        self.bis_i3()
        self.alles_davor()
        self.aendern()
        daten, ergebnis = self.nachweis_des_schnitts()
        self.assertEqual((ergebnis["story"], ergebnis["teile"]), (self.alt, self.teile))
        self.assertNotIn("geaendert_seit_sperre", ergebnis)
        self.assertTrue(daten["linter_zum_schnitt"]["vermerk"])
        self.assertTrue(self.moeglich())


if __name__ == "__main__":
    unittest.main()
