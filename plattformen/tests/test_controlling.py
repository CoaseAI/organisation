from datetime import timedelta
from unittest import mock

from hilfe import FirmaTest

import controlling
import kern


class Plan(FirmaTest):
    def _einheitenbudget(self, betrag=100, einheit="A", topf="betrieb"):
        with self.als(None):
            self.ok(controlling.plan_setzen_mensch("gruender", "einheit", einheit, topf, betrag))

    def test_mensch_setzt_jede_ebene(self):
        ziel = self.ziel_bereit()
        with self.als(None):
            self.ok(controlling.plan_setzen_mensch("gruender", "unternehmen", "", "betrieb", 1000))
            self.ok(controlling.plan_setzen_mensch("sparring", "ziel", ziel, "betrieb", 500))
            self.ok(controlling.plan_setzen_mensch("gruender", "einheit", "A", "weiterentwicklung", 50))
            self.assertEqual(self.letzter()["agent"], "mensch:gruender")
            self.nein(controlling.plan_setzen_mensch("wer", "einheit", "A", "betrieb", 1), "kein_mensch")
            self.nein(controlling.plan_setzen_mensch("gruender", "einheit", "X", "betrieb", 1), "einheit_unbekannt")
            self.nein(controlling.plan_setzen_mensch("gruender", "ziel", "Z-99", "betrieb", 1), "ziel_unbekannt")
            self.nein(controlling.plan_setzen_mensch("gruender", "einheit", "A", "spass", 1), "topf_ungueltig")
            self.nein(controlling.plan_setzen_mensch("gruender", "einheit", "A", "betrieb", -1), "betrag_ungueltig")
            self.nein(controlling.plan_setzen_mensch("gruender", "einheit", "A", "betrieb", float("nan")), "betrag_ungueltig")
            self.nein(controlling.plan_setzen_mensch("gruender", "einheit", "A", "betrieb", float("inf")), "betrag_ungueltig")
        self.nein(controlling.plan_setzen_mensch("gruender", "einheit", "A", "betrieb", 1), "nur_mensch_im_eigenen_terminal")

    def test_einheiten_po_plant_teams_im_budget(self):
        self._einheitenbudget(100)
        with self.als("einheit-a-po"):
            self.ok(controlling.plan_setzen("team", "A1", "betrieb", 80))
            self.ok(controlling.plan_setzen("team", "A1", "betrieb", 100))
            self.nein(controlling.plan_setzen("team", "A1", "betrieb", 101), "ueber_einheitenbudget")

    def test_summe_der_teams_bleibt_unter_der_decke(self):
        self._einheitenbudget(100, "Q")
        with self.als("einheit-q-po"):
            self.ok(controlling.plan_setzen("team", "Q1", "betrieb", 60))
            self.nein(controlling.plan_setzen("team", "Q2", "betrieb", 41), "ueber_einheitenbudget")
            self.ok(controlling.plan_setzen("team", "Q2", "betrieb", 40))

    def test_plan_verboten(self):
        self._einheitenbudget(100)
        for agent in ("a1-po", "a1-autor-1", "stabs-agent", "einheit-a-teamcoach"):
            with self.als(agent):
                self.nein(controlling.plan_setzen("team", "A1", "betrieb", 1), "nur_einheiten_po_oder_mensch")
        with self.als("einheit-a-po"):
            self.nein(controlling.plan_setzen("einheit", "A", "betrieb", 999), "nur_teams_der_einheit")
            self.nein(controlling.plan_setzen("unternehmen", "", "betrieb", 1), "nur_teams_der_einheit")
            self.nein(controlling.plan_setzen("team", "Q1", "betrieb", 1), "team_ausserhalb_der_einheit")
            self.nein(controlling.plan_setzen("team", "A1", "weiterentwicklung", 1), "kein_einheitenbudget")
            self.nein(controlling.plan_setzen("planet", "x", "betrieb", 1), "ebene_ungueltig")


class Topf(FirmaTest):
    def test_rest_und_warnung(self):
        self.assertEqual(controlling.rest_im_topf("A", "betrieb")["rest_usd"], 0)
        with self.als(None):
            self.ok(controlling.plan_setzen_mensch("gruender", "einheit", "A", "betrieb", 92))
        self.assertAlmostEqual(controlling.rest_im_topf("A", "betrieb")["rest_usd"], 100)
        self.lauf_buchen("r1", kosten=50)
        stand = controlling.rest_im_topf("A", "betrieb")
        self.assertAlmostEqual(stand["rest_usd"], 50)
        self.assertAlmostEqual(stand["ist_eur"], 46)
        self.assertFalse(stand["warnung"])
        self.lauf_buchen("r2", kosten=35)
        self.assertTrue(controlling.rest_im_topf("A", "betrieb")["warnung"])
        self.lauf_buchen("r3", kosten=100)
        self.assertEqual(controlling.rest_im_topf("A", "betrieb")["rest_usd"], 0)

    def test_kurs_aendert_rest(self):
        with self.als(None):
            self.ok(controlling.plan_setzen_mensch("gruender", "einheit", "A", "betrieb", 100))
        kern.konfiguration_setzen(eur_je_usd=0.5)
        self.assertAlmostEqual(controlling.rest_im_topf("A", "betrieb")["rest_usd"], 200)

    def test_steuerung_tagesdeckel(self):
        self.assertEqual(controlling.steuerung_rest_usd(), 5)
        self.lauf_buchen("r1", agent="stabs-agent", topf="steuerung", kosten=2)
        self.assertEqual(controlling.steuerung_rest_usd(), 3)
        self.lauf_buchen("r2", agent="stabs-agent", topf="steuerung", kosten=9)
        self.assertEqual(controlling.steuerung_rest_usd(), 0)
        morgen = kern.jetzt() + timedelta(days=1)
        with mock.patch.object(kern, "jetzt", lambda: morgen):
            self.assertEqual(controlling.steuerung_rest_usd(), 5)


class SollIst(FirmaTest):
    def test_soll_ist(self):
        with self.als(None):
            self.ok(controlling.plan_setzen_mensch("gruender", "team", "A1", "betrieb", 10))
        self.lauf_buchen("r1", kosten=10)
        with self.als("a1-po"):
            zeile = self.ok(controlling.soll_ist("team", "A1", "betrieb"))["zeilen"][0]
            self.assertEqual(zeile["soll_eur"], 10)
            self.assertAlmostEqual(zeile["ist_eur"], 9.2)
            self.assertTrue(zeile["warnung"])
            self.assertEqual(len(self.ok(controlling.soll_ist("einheit", "A"))["zeilen"]), 2)
            self.assertAlmostEqual(self.ok(controlling.soll_ist("unternehmen", topf="betrieb"))["zeilen"][0]["ist_eur"], 9.2)
            self.nein(controlling.soll_ist("team", "A9"), "team_unbekannt")
            self.nein(controlling.soll_ist("team", "A1", "spass"), "topf_ungueltig")
        with self.als("fremd"):
            self.nein(controlling.soll_ist("team", "A1"), "unbekannte_identitaet")

    def test_forecast_linear(self):
        with self.als(None):
            self.ok(controlling.plan_setzen_mensch("gruender", "einheit", "A", "betrieb", 100))
        self.assertEqual(self.ok(controlling.forecast("einheit", "A"))["prognose_eur"], 0.0)
        self.lauf_buchen("r1", kosten=10)
        spaeter = kern.jetzt() + timedelta(days=10)
        with mock.patch.object(kern, "jetzt", lambda: spaeter):
            daten = self.ok(controlling.forecast("einheit", "A", horizont_tage=90))
        self.assertAlmostEqual(daten["tagesrate_eur"], 0.92, places=2)
        self.assertAlmostEqual(daten["prognose_eur"], 82.8, places=0)
        self.assertLess(daten["abweichung_eur"], 0)
        self.nein(controlling.forecast("einheit", "A", horizont_tage=0), "horizont_ungueltig")
        self.nein(controlling.forecast("planet", "A"), "ebene_ungueltig")


class Massnahmen(FirmaTest):
    def test_anlegen_und_nachhalten(self):
        with self.als("a1-po"):
            kennung = self.ok(controlling.massnahme_anlegen("team", "A1", "Kosten senken", "a1-autor-1", "2026-12-01"))["id"]
        with self.als("a1-autor-1"):
            self.assertEqual(self.ok(controlling.massnahme_nachhalten(kennung, "laeuft", "angefangen"))["status"], "laeuft")
        with self.als("stabs-agent"):
            self.ok(controlling.massnahme_nachhalten(kennung, "erledigt"))
            self.assertEqual(self.ok(controlling.massnahmen(status="erledigt"))["zeilen"][0]["id"], kennung)
            self.assertEqual(self.ok(controlling.massnahmen(status="offen"))["zeilen"], [])
        self.assertEqual(self.letzter()["art"], "controlling.massnahme_nachhalten")

    def test_verboten(self):
        with self.als("a1-autor-1"):
            self.nein(controlling.massnahme_anlegen("team", "A1", "x", "a1-po", "2026-12-01"), "massnahme_nicht_erlaubt")
        with self.als("q1-controller-1"):
            kennung = self.ok(controlling.massnahme_anlegen("team", "A1", "x", "a1-po", "2026-12-01"))["id"]
        with self.als("a1-po"):
            self.nein(controlling.massnahme_anlegen("team", "A1", "x", "niemand", "2026-12-01"), "unbekannte_identitaet")
            self.nein(controlling.massnahme_anlegen("team", "A1", "x", "a1-po", "bald"), "frist_ungueltig")
            self.nein(controlling.massnahme_anlegen("team", "A1", " ", "a1-po", "2026-12-01"), "pflichtfeld_leer:was")
            self.nein(controlling.massnahme_nachhalten(kennung, "vielleicht"), "status_ungueltig")
            self.nein(controlling.massnahme_nachhalten("M-99", "offen"), "massnahme_unbekannt")
        with self.als("a1-autor-2"):
            self.nein(controlling.massnahme_nachhalten(kennung, "erledigt"), "nicht_zustaendig")
        with self.als("fremd"):
            self.nein(controlling.massnahmen(), "unbekannte_identitaet")


class Kosten(FirmaTest):
    def test_nur_menschen(self):
        for agent in ("stabs-agent", "einheit-a-po", "q1-controller-1", "unternehmensarchitekt"):
            with self.als(agent):
                self.nein(controlling.kosten_setzen("Domains", "fix", 100), "nur_menschen")
        with self.als(None):
            self.ok(controlling.kosten_setzen_mensch("gruender", "Domains", "fix", 730))
            self.nein(controlling.kosten_setzen_mensch("gruender", "Domains", "mal so mal so", 730), "kostenart_ungueltig")
            self.nein(controlling.kosten_setzen_mensch("gruender", "Domains", "fix", -1), "betrag_ungueltig")
            self.nein(controlling.kosten_setzen_mensch("gruender", " ", "fix", 1), "pflichtfeld_leer:posten")
        self.nein(controlling.kosten_setzen_mensch("gruender", "Domains", "fix", 1), "nur_mensch_im_eigenen_terminal")

    def test_umlage(self):
        with self.als(None):
            self.ok(controlling.kosten_setzen_mensch("gruender", "Domains", "fix", 6000))
            self.ok(controlling.kosten_setzen_mensch("gruender", "Cloud", "variabel", 1300))
        daten = self.ok(controlling.umlage())
        self.assertEqual(daten["agenten"], 20)
        self.assertAlmostEqual(daten["umlage_eur_je_agent_tag"], 7300 / 20 / 365)
        self.assertEqual(len(daten["posten"]), 2)
        with self.als("fremd"):
            self.nein(controlling.umlage(), "unbekannte_identitaet")

    def test_umlage_ohne_agenten(self):
        modell = kern.modell()
        import json
        modell["agents"] = {"stabs-agent": {**modell["agents"]["stabs-agent"], "status": "archiviert"}}
        kern.modell_pfad().write_text(json.dumps(modell), encoding="utf-8")
        self.nein(controlling.umlage(), "identitaet_archiviert")

    def test_kosten_durchlauf(self):
        with self.als(None):
            self.ok(controlling.kosten_setzen_mensch("gruender", "Domains", "fix", 7300))
        story = self.story_bereit()
        self.lauf_buchen("r1", story=story, kosten=1.0, dauer_ms=86400000)
        self.lauf_buchen("r2", kette="K-1", kosten=2.0, dauer_ms=43200000)
        daten = self.ok(controlling.kosten_durchlauf(story=story))
        self.assertAlmostEqual(daten["tokens_eur"], 0.92)
        self.assertAlmostEqual(daten["umlage_eur"], 7300 / 20 / 365)
        self.assertAlmostEqual(daten["gesamt_eur"], 0.92 + 1.0)
        self.assertEqual(self.ok(controlling.kosten_durchlauf(kette="K-1"))["laeufe"], 1)
        self.nein(controlling.kosten_durchlauf(), "genau_eins_von_story_oder_kette")
        self.nein(controlling.kosten_durchlauf(story="S", kette="K"), "genau_eins_von_story_oder_kette")

    def test_abrechnung(self):
        with self.als(None):
            self.ok(controlling.plan_setzen_mensch("gruender", "einheit", "A", "betrieb", 100))
        self.story_abgenommen()
        self.lauf_buchen("r1", kosten=10)
        with self.als("einheit-a-po"):
            daten = self.ok(controlling.abrechnung("einheit", "A"))
            betrieb = daten["toepfe"][0]
            self.assertEqual((betrieb["topf"], betrieb["soll_eur"]), ("betrieb", 100))
            self.assertAlmostEqual(betrieb["ist_eur"], 9.2)
            self.assertEqual((daten["laeufe"], daten["stories_abgenommen"]), (1, 1))
            self.assertEqual(self.ok(controlling.abrechnung("unternehmen"))["laeufe"], 1)
            self.nein(controlling.abrechnung("planet"), "ebene_ungueltig")
        with self.als("fremd"):
            self.nein(controlling.abrechnung("einheit", "A"), "unbekannte_identitaet")
