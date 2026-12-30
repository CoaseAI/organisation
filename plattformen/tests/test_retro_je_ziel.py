"""S-1640: Die Retro je Ziel kommt zu den Retros je Etappe und je Planung dazu, sie ersetzt sie nicht. Teile (a) bis (d) von k1; (e) ist
bootstrap/test_ende_zu_ende.py."""
from datetime import timedelta

from hilfe import PLATTFORMEN_ORDNER
from test_c_k9_retro import Kaskade

import kern
import plattformschalter
import retro
import retro_kaskade


class JeZiel(Kaskade):
    """Planung mit zwei Etappen und zwei Zielen; nach jeder abgenommenen Story läuft ein Durchgang, `angelegt` sammelt alle neuen Retros."""

    def setUp(self):
        super().setUp()
        self.angelegt = []
        self.nach_story = []  # Handlungen vor dem Durchgang nach der n-ten Story, der Reihe nach

    def durchgang(self, zeit=None):
        with self.um(zeit or kern.jetzt()), self.als(None):
            neu = retro.anlegen(kern.modell())
        self.angelegt += neu
        return [self.termin(t)["thema"] for t in neu]

    def story_durch(self, story):
        super().story_durch(story)
        if self.nach_story:
            self.nach_story.pop(0)()
        self.durchgang()

    def themen(self):
        with kern.lesen() as db:
            return [z["thema"] for z in db.execute("SELECT thema FROM termine WHERE von = ? ORDER BY rowid", (retro.VON,))]

    def je_etappe_und_planung(self, p):
        return [f"Retro A1 {p}-E1", f"Retro A1 {p}"]

    def pruefe_je_planung(self, p):
        """Thema, Runden, Teilnehmer und Marke der Retros je Etappe und Planung, gleich bei jeder Stellung des Schalters."""
        je_thema = {self.termin(t)["thema"]: self.termin(t) for t in self.angelegt}
        for thema, schluessel in zip(self.je_etappe_und_planung(p), (f"{p}-E1", p)):
            termin = je_thema[thema]
            self.assertEqual((termin["runden"], termin["planung"], termin["status"]), (retro.RUNDEN, "", "angefragt"))
            self.assertIn("a1-po", termin["teilnehmer"])
            self.assertEqual(self.marke(f"{retro.MARKE}A1:{schluessel}"), termin["id"])
            self.assertFalse(retro_kaskade.ist_kaskade(termin))


class Ein(JeZiel):
    def test_a_etappe_und_planung_wie_ohne_schalter(self):
        self.durchgang()
        daten = self.zwei_ziele_abgeschlossen()
        self.assertEqual(self.themen(), self.je_etappe_und_planung(daten["p"]))
        self.pruefe_je_planung(daten["p"])

    def test_b_genau_eine_retro_je_ziel_dazu(self):
        self.durchgang()
        daten = self.zwei_ziele_abgeschlossen()
        za, schnitt = daten["za"], self.schnitt
        self.assertEqual(self.durchgang(schnitt), [f"Retro A1 {za}"])
        self.beenden(self.angelegt[-1])
        self.assertEqual(self.durchgang(schnitt + timedelta(minutes=1)), [f"Retro A {za}"])
        self.beenden(self.angelegt[-1])
        for zeit in (schnitt + timedelta(minutes=2), schnitt + timedelta(days=7, minutes=1)):
            self.assertEqual(self.durchgang(zeit), [], "je Ziel genau einmal")
        self.assertEqual(self.themen(), [*self.je_etappe_und_planung(daten["p"]), f"Retro A1 {za}", f"Retro A {za}"], "zb ist nicht am Ende")

    def test_b_ziel_und_planung_im_selben_durchgang(self):
        """Planung und Ziel enden vor demselben Durchgang: Keine Marke der Kaskade verhindert die Retro der Planung."""
        self.durchgang()
        with self.um(kern.jetzt()):
            self.story_durch = super(JeZiel, self).story_durch  # ohne Durchgang zwischen den Stories
            daten = self.zwei_ziele_abgeschlossen()
        self.assertIsNone(self.marke(f"{retro.MARKE}A1:{daten['p']}"))
        self.assertEqual(self.durchgang(self.schnitt), [f"Retro A1 {daten['p']}", f"Retro A1 {daten['za']}"])
        self.assertEqual(self.marke(f"{retro.MARKE}A1:{daten['p']}"), self.angelegt[0])


class Aus(JeZiel):
    SCHALTER = {}

    def test_c_aus_nur_etappe_und_planung(self):
        self.durchgang()
        daten = self.zwei_ziele_abgeschlossen()
        for zeit in (self.schnitt, self.schnitt + timedelta(minutes=retro_kaskade.FRIST_MIN + 1)):
            self.assertEqual(self.durchgang(zeit), [])
        self.assertEqual(self.themen(), self.je_etappe_und_planung(daten["p"]))
        self.pruefe_je_planung(daten["p"])
        self.assertIsNone(self.marke(retro_kaskade.BEGINN))
        self.assertIsNone(self.marke(f"{retro_kaskade.ZIEL_MARKE}{daten['za']}"))

    def test_c_ausgeliefert_ein(self):
        """S-1644 (Freigabe A-897): ausgeliefert sind Retro je Ziel und Lehren der Einheit an."""
        ausgeliefert = plattformschalter.laden(PLATTFORMEN_ORDNER)["retro_kaskade"]
        modell = {"platforms": {"retro_kaskade": ausgeliefert}}
        self.assertTrue(retro_kaskade.ein(modell))
        self.assertTrue(retro_kaskade.lehren_einheit(modell))


class AusUndWiederEin(JeZiel):
    def test_d_etappe_und_planung_aus_der_pause(self):
        self.durchgang()
        self.nach_story = [self.schalten, lambda: None]  # aus, bevor die erste Etappe endet
        daten = self.zwei_ziele_abgeschlossen()
        self.assertEqual(self.themen(), self.je_etappe_und_planung(daten["p"]), "in der Pause entstanden, nichts bleibt liegen")
        self.schalten(ein=True)
        self.assertEqual([t for t in self.durchgang() if "PL-" in t], [])
        self.assertEqual(self.themen(), self.je_etappe_und_planung(daten["p"]))

    def test_d_etappe_und_planung_aus_der_zeit_davor(self):
        self.durchgang()
        daten = self.zwei_ziele_abgeschlossen()
        for stellung in ({}, {"ein": True}, {}, {"ein": True}):
            self.schalten(**stellung)
            self.assertEqual(self.durchgang(), [], stellung)
        self.assertEqual(self.themen(), self.je_etappe_und_planung(daten["p"]))

    def test_d_ziel_aus_der_pause(self):
        self.durchgang()
        self.schalten()
        self.durchgang()
        daten = self.zwei_ziele_abgeschlossen()
        self.schalten(ein=True)
        schnitt = self.schnitt
        for zeit in (schnitt, schnitt + timedelta(minutes=retro_kaskade.FRIST_MIN + 1), schnitt + timedelta(days=7)):
            self.assertEqual(self.durchgang(zeit), [])
        self.assertEqual(self.marke(f"{retro.MARKE}{daten['za']}:A1"), retro_kaskade.VOR)
        self.assertEqual(self.themen(), self.je_etappe_und_planung(daten["p"]))
