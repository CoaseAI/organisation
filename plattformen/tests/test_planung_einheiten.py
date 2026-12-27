"""0.15.0, Baustein a (A2): `./firma planung starten … --einheiten O[,A]`. Nur genannte Einheiten weckt der Takt in Phase B, nur ihre Fertig-Marken zählen;
nicht genannte E-PO bekommen eine Mitteilung ohne Wecken (Decke ask) und können weder ein Feature anlegen noch fertig melden. Leer heißt alle (wie bisher)."""
import io
import contextlib
import json
from unittest import mock

from test_launcher import LauferTest

import backlog
import bus
import cli
import controlling
import kern
import planung
import takt

TEXT = dict(was="Feature", fuer_wen="Nutzer", wozu="Nutzen", konsequenz="Lücke", qualitaet="hoch")


class Einheiten(LauferTest):
    def setUp(self):
        super().setUp()
        self.budget()
        self.budget(einheit="Q")
        self.ziel = self.ziel_bereit()
        with self.als(None):
            self.ok(controlling.plan_setzen_mensch("gruender", "ziel", self.ziel, "betrieb", 1000.0))

    def starten(self, einheiten="", mensch="gruender"):
        with self.als(None):
            return planung.starten_mensch(mensch, 2, einheiten)

    def planung_einheit(self):
        return sorted(a["agent"] for a in takt.faellige_arbeit()[0] if a["art"] == "planung_einheit")

    def zeile(self, kennung):
        with kern.lesen() as db:
            return dict(db.execute("SELECT * FROM planungen WHERE id = ?", (kennung,)).fetchone())

    def nachrichten_an(self, agent, vorgang):
        with kern.lesen() as db:
            return [dict(z) for z in db.execute("SELECT * FROM nachrichten WHERE an = ? AND vorgang = ? ORDER BY rowid", (agent, vorgang))]

    def test_ohne_liste_alle_wie_bisher(self):
        kennung = self.ok(self.starten())["id"]
        self.assertEqual(self.zeile(kennung)["einheiten"], "")
        self.assertEqual(self.planung_einheit(), ["einheit-a-po", "einheit-q-po"])
        self.assertNotIn("einheiten", self.letzter("planung.starten")["daten"])
        self.assertEqual(self.nachrichten_an("einheit-q-po", kennung), [])

    def test_nur_genannte_werden_geweckt(self):
        daten = self.ok(self.starten("A"))
        kennung = daten["id"]
        self.assertEqual((daten["einheiten"], self.zeile(kennung)["einheiten"]), (["A"], "A"))
        self.assertEqual(self.planung_einheit(), ["einheit-a-po"])
        gestartet = [(g["art"], g["agent"]) for g in self.ok(takt.einmal())["gestartet"]]
        self.assertIn(("planung_einheit", "einheit-a-po"), gestartet)
        self.assertNotIn("einheit-q-po", [agent for _, agent in gestartet], "auch kein Eingang: die Mitteilung weckt nicht")
        mitteilung = self.nachrichten_an("einheit-q-po", kennung)
        self.assertEqual([(n["decke"], n["status"], n["code"]) for n in mitteilung], [("ask", "offen", "info.system.notice")])
        self.assertIn("einheit_nicht_in_planung", mitteilung[0]["inhalt"])
        nachweis = self.letzter("planung.starten")["daten"]
        self.assertEqual((nachweis["einheiten"], nachweis["mitteilungen"]), (["A"], {"Q": mitteilung[0]["id"]}))
        self.assertEqual(self.nachrichten_an("einheit-a-po", kennung), [], "die genannte Einheit weckt der Takt über die Planung, nicht über den Eingang")

    def test_phase_b_endet_mit_den_genannten_bis_zur_freigabe(self):
        kennung = self.ok(self.starten("A"))["id"]
        with self.als("einheit-a-po"):
            feature = self.ok(backlog.eintrag_anlegen("feature", parent=self.ziel, etappe="1", teams=["A1"], **TEXT))["id"]
            self.ok(backlog.kriterium_setzen(feature, "f1", "Test grün", "urteil"))
            self.ok(backlog.bereit_setzen(feature))
        self.traeger_setzen(feature)  # 0.16.6, OPL-51: f1 trägt das Zielkriterium
        with self.als("einheit-a-po"):
            self.assertEqual(self.ok(planung.einheit_fertig(kennung))["status"], "teams", "ohne Fertig-Marke von Q")
        story = self.story_bereit(feature)  # Phase C, Schätzung, Antrag und Freigabe über die Abkürzungen
        self.assertEqual(self.zeile(kennung)["status"], "freigegeben")
        self.assertIn(("umsetzung", story), [(a["art"], a["gegenstand"]) for a in takt.faellige_arbeit()[0]])

    def test_nicht_genannte_einheit_verweigert(self):
        kennung = self.ok(self.starten("A"))["id"]
        with self.als("einheit-q-po"):
            self.nein(backlog.eintrag_anlegen("feature", parent=self.ziel, etappe="1", teams=["Q1"], **TEXT), "einheit_nicht_in_planung")
            antwort = self.nein(planung.einheit_fertig(kennung), "einheit_nicht_in_planung")
            self.assertIn("--einheiten", antwort["daten"]["ersatz"])

    def test_impuls_behaelt_die_liste(self):
        kennung = self.ok(self.starten("A"))["id"]
        with self.als(None):
            self.ok(planung.impuls_mensch("gruender", kennung, "anders schneiden", "schnitt"))
        self.assertEqual(self.zeile(kennung)["einheiten"], "A")
        self.assertEqual(self.planung_einheit(), ["einheit-a-po"])
        with self.als(None):
            self.ok(planung.impuls_mensch("gruender", kennung, "Ziele neu", "ziele"))
        self.assertEqual(len(self.nachrichten_an("einheit-a-po", kennung)), 1, "Text des Impulses an die beteiligte Einheit")
        self.assertEqual([n["decke"] for n in self.nachrichten_an("einheit-q-po", kennung)], ["ask"], "an Q nur die Mitteilung vom Start")

    def test_weigerungen_beim_start(self):
        self.nein(self.starten("X"), "einheit_unbekannt")
        self.nein(self.starten(["A", 5]), "einheit_unbekannt")
        self.nein(self.starten(17), "einheit_unbekannt")
        m = json.loads(kern.modell_pfad().read_text(encoding="utf-8"))
        next(u for u in m["units"] if u["id"] == "Q")["tandem"]["po_agent"] = ""
        from hilfe import schreibe_json
        schreibe_json(kern.modell_pfad(), m)
        self.nein(self.starten("A,Q"), "einheit_ohne_epo")
        with kern.lesen() as db:
            self.assertIsNone(db.execute("SELECT 1 FROM planungen").fetchone(), "nichts angelegt")
        self.assertEqual(self.ok(self.starten(" A , A ,"))["einheiten"], ["A"])

    def test_nur_mensch_oder_architekt(self):
        with self.als("stabs-agent"):
            self.nein(planung.starten_mensch("gruender", 2, "A"), "nur_mensch_im_eigenen_terminal")
        with self.als("stabs-agent"):
            self.nein(planung.starten_mensch("stabs-agent", 2, "A"), "kein_mensch")

    def test_cli(self):
        ausgabe = io.StringIO()
        with self.als(None), contextlib.redirect_stdout(ausgabe), mock.patch("sys.argv", ["firma", "planung", "starten", "--etappen", "2", "--einheiten", "A",
                                                                                         "--mensch", "gruender"]):
            code = cli.main()
        self.assertEqual(code, 0, ausgabe.getvalue())
        with kern.lesen() as db:
            self.assertEqual([z["einheiten"] for z in db.execute("SELECT einheiten FROM planungen")], ["A"])
