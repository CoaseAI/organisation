from hilfe import FirmaTest

import buchung
import kern

# Genau das Format aus der Bauanleitung (falsches claude-Skript).
ERGEBNIS = {
    "type": "result", "subtype": "success", "is_error": False, "duration_ms": 10, "num_turns": 1, "result": "ok", "session_id": "x", "total_cost_usd": 0.002,
    "usage": {"input_tokens": 2, "output_tokens": 5, "cache_read_input_tokens": 0, "cache_creation_input_tokens": 0},
    "modelUsage": {"claude-haiku-5-5": {"inputTokens": 2, "outputTokens": 5, "cacheReadInputTokens": 0, "cacheCreationInputTokens": 0, "costUSD": 0.002}},
    "permission_denials": [],
}


class Buchen(FirmaTest):
    def test_lauf_aus_ergebnis_json(self):
        story = self.story_bereit()
        ziel = self.ok(__import__("backlog").liste(ebene="ziel"))["eintraege"][0]["id"]
        self.ok(buchung.lauf_buchen("r1", "a1-autor-1", "1", "claude-haiku-5-5", ERGEBNIS, story=story, org_version="0.3.0", ausloeser_code="test.buchung"))
        with kern.lesen() as db:
            lauf = dict(db.execute("SELECT * FROM laeufe WHERE run = 'r1'").fetchone())
            zeile = dict(db.execute("SELECT * FROM buchungen WHERE run = 'r1'").fetchone())
        self.assertEqual((lauf["einheit"], lauf["team"], lauf["ziel"], lauf["org_version"], lauf["dauer_ms"]), ("A", "A1", ziel, "0.3.0", 10))
        self.assertEqual((zeile["modell"], zeile["input_tokens"], zeile["output_tokens"], zeile["story"], zeile["topf"]), ("claude-haiku-5-5", 2, 5, story, "betrieb"))
        self.assertEqual(self.letzter()["art"], "buchung.lauf_buchen")

    def test_je_modell_eine_zeile(self):
        ergebnis = {**ERGEBNIS, "modelUsage": {"m1": {"inputTokens": 1, "costUSD": 0.1}, "m2": {"inputTokens": 2, "costUSD": 0.2}}}
        self.assertEqual(self.ok(buchung.lauf_buchen("r1", "a1-autor-1", "1", "m1", ergebnis, ausloeser_code="test.buchung"))["zeilen"], 2)
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM buchungen").fetchone()[0], 2)

    def test_abgebrochener_lauf_ohne_model_usage(self):
        self.ok(buchung.lauf_buchen("r1", "a1-autor-1", "1", "m1", {"is_error": True, "total_cost_usd": 0.3}, ausloeser_code="test.buchung"))
        with kern.lesen() as db:
            zeile = db.execute("SELECT modell, kosten_usd FROM buchungen").fetchone()
            self.assertEqual((zeile["modell"], zeile["kosten_usd"]), ("m1", 0.3))
            self.assertEqual(db.execute("SELECT is_error FROM laeufe").fetchone()[0], 1)

    def test_nicht_doppelt(self):
        self.ok(buchung.lauf_buchen("r1", "a1-autor-1", "1", "m", ERGEBNIS, ausloeser_code="test.buchung"))
        self.nein(buchung.lauf_buchen("r1", "a1-autor-1", "1", "m", ERGEBNIS, ausloeser_code="test.buchung"), "lauf_bereits_gebucht")
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM buchungen").fetchone()[0], 1)

    def test_kein_mcp_werkzeug_bucht(self):
        namen = {f.werkzeug["name"] for f in buchung.WERKZEUGE}
        self.assertEqual(namen, {"aufwand_je", "kosten_je_ergebnis", "arbeitszeit"})
        self.assertTrue(all(f.werkzeug["liest"] for f in buchung.WERKZEUGE))
        self.nein(buchung.lauf_buchen("", "a1-autor-1", "1", "m", ERGEBNIS), "pflichtfeld_leer:run")


class Abfragen(FirmaTest):
    def setUp(self):
        super().setUp()
        self.story = self.story_bereit()
        self.lauf_buchen("r1", "a1-autor-1", story=self.story, kette="K-1", kosten=0.5)
        self.lauf_buchen("r2", "a1-autor-2", story=self.story, kosten=0.25)
        self.lauf_buchen("r3", "q1-controller-1", kette="K-1", kosten=1.0)

    def test_aufwand_je_dimension(self):
        with self.als("a1-po"):
            agent = {z["bezug"]: z for z in self.ok(buchung.aufwand_je("agent"))["zeilen"]}
            self.assertEqual(agent["a1-autor-1"]["kosten_usd"], 0.5)
            self.assertEqual(agent["a1-autor-1"]["tokens"], 33)
            team = {z["bezug"]: z["kosten_usd"] for z in self.ok(buchung.aufwand_je("team"))["zeilen"]}
            self.assertEqual(team, {"A1": 0.75, "Q1": 1.0})
            einheit = {z["bezug"]: z["laeufe"] for z in self.ok(buchung.aufwand_je("einheit"))["zeilen"]}
            self.assertEqual(einheit, {"A": 2, "Q": 1})
            self.assertEqual(self.ok(buchung.aufwand_je("story", self.story))["zeilen"][0]["kosten_usd"], 0.75)
            self.assertEqual(self.ok(buchung.aufwand_je("kette", "K-1"))["zeilen"][0]["kosten_usd"], 1.5)
            self.assertEqual(self.ok(buchung.aufwand_je("ziel"))["zeilen"][0]["kosten_usd"], 0.75)

    def test_aufwand_verboten(self):
        with self.als("a1-po"):
            self.nein(buchung.aufwand_je("planet"), "dimension_ungueltig")
        with self.als("fremd"):
            self.nein(buchung.aufwand_je("agent"), "unbekannte_identitaet")

    def test_kosten_je_ergebnis_nur_abgenommene(self):
        self.assertEqual(self.ok(buchung.kosten_je_ergebnis())["zeilen"], [])
        fertig = self.story_abgenommen()
        self.lauf_buchen("r4", "a1-autor-1", story=fertig, kosten=2.0)
        daten = self.ok(buchung.kosten_je_ergebnis())
        self.assertEqual([(z["story"], z["kosten_usd"]) for z in daten["zeilen"]], [(fertig, 2.0)])
        self.assertEqual((daten["summe_usd"], daten["durchschnitt_usd"]), (2.0, 2.0))
        self.assertEqual(self.ok(buchung.kosten_je_ergebnis(einheit="Q"))["zeilen"], [])
        with self.als("fremd"):
            self.nein(buchung.kosten_je_ergebnis(), "unbekannte_identitaet")

    def test_arbeitszeit(self):
        zeilen = {z["agent"]: z["stunden"] for z in self.ok(buchung.arbeitszeit())["zeilen"]}
        self.assertEqual(zeilen["a1-autor-1"], 1.0)
        self.assertEqual(len(self.ok(buchung.arbeitszeit("a1-autor-2"))["zeilen"]), 1)
        with self.als("fremd"):
            self.nein(buchung.arbeitszeit(), "unbekannte_identitaet")
