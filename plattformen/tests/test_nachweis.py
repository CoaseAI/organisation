from hilfe import FirmaTest

import kern
import nachweis


ARGS = dict(titel="T", optionen=["a", "b"], entscheidung="a", begruendung="weil", erwartung="besser", stichtag="2026-12-01", quellen=["Q1"], bezug="S-401")


class Nachweis(FirmaTest):
    def test_eintrag_lesen(self):
        self.ok(nachweis.entscheidung_buchen("unternehmen", **ARGS))
        with self.als("a1-autor-1"):
            daten = self.ok(nachweis.eintrag_lesen())
            self.assertEqual(daten["eintraege"][-1]["art"], "nachweis.entscheidung_buchen")
            self.assertEqual(len(self.ok(nachweis.eintrag_lesen(seq=1))["eintraege"]), 1)
            self.nein(nachweis.eintrag_lesen(seq=999), "eintrag_unbekannt")
            self.assertEqual(self.ok(nachweis.eintrag_lesen(art="gibt.es.nicht"))["eintraege"], [])

    def test_eintrag_lesen_nur_bekannte_identitaet(self):
        with self.als("fremd"):
            self.nein(nachweis.eintrag_lesen(), "unbekannte_identitaet")

    def test_kein_schreibwerkzeug(self):
        namen = {f.werkzeug["name"] for f in nachweis.WERKZEUGE}
        self.assertEqual(namen, {"eintrag_lesen", "kette_pruefen", "entscheidung_buchen", "entscheidung_pruefen", "brief_an_grundstruktur"})  # entscheidung_pruefen: 0.16.0, Baustein 3

    def test_brief_an_grundstruktur(self):
        with self.als("stabs-agent"):
            daten = self.ok(nachweis.brief_an_grundstruktur("Verb fehlt: Beispiel!", "Der Fall kommt oft vor."))
        datei = kern.home() / daten["datei"]
        self.assertTrue(datei.is_file())
        self.assertRegex(datei.name, r"^\d{8}T\d{6}-BR-1-verb-fehlt-beispiel\.md$")
        text = datei.read_text(encoding="utf-8")
        self.assertIn("Von: stabs-agent", text)
        self.assertIn("Der Fall kommt oft vor.", text)
        self.assertEqual(self.letzter()["art"], "nachweis.brief_an_grundstruktur")

    def test_brief_nur_fuehrung_und_mit_inhalt(self):
        with self.als("a1-autor-1"):
            self.nein(nachweis.brief_an_grundstruktur("x", "y"), "brief_nur_fuehrung")
        with self.als("qs-pruefer-1"):
            self.nein(nachweis.brief_an_grundstruktur("x", "y"), "brief_nur_fuehrung")
        with self.als("stabs-agent"):
            self.nein(nachweis.brief_an_grundstruktur("", "y"), "pflichtfeld_leer:betreff")
        for agent in ("unternehmensarchitekt", "einheit-a-po", "a1-po"):
            with self.als(agent):
                self.ok(nachweis.brief_an_grundstruktur("x", "y"))

    def test_kette_pruefen(self):
        self.assertTrue(self.ok(nachweis.kette_pruefen())["ok"])

    def test_entscheidung_buchen_je_ebene(self):
        kennung = self.ok(nachweis.entscheidung_buchen("unternehmen", **ARGS))["id"]
        self.assertEqual(self.letzter()["daten"]["id"], kennung)
        with self.als("a1-po"):
            self.ok(nachweis.entscheidung_buchen("team", **ARGS))
        with self.als("einheit-a-teamcoach"):
            self.ok(nachweis.entscheidung_buchen("einheit", **ARGS))
        with self.als("a1-autor-1"):
            self.ok(nachweis.entscheidung_buchen("agent", **ARGS))

    def test_entscheidung_verboten(self):
        with self.als("a1-autor-1"):
            self.nein(nachweis.entscheidung_buchen("unternehmen", **ARGS), "ebene_nicht_erlaubt")
            self.nein(nachweis.entscheidung_buchen("team", **ARGS), "ebene_nicht_erlaubt")
            self.nein(nachweis.entscheidung_buchen("einheit", **ARGS), "ebene_nicht_erlaubt")
            self.nein(nachweis.entscheidung_buchen("kosmos", **ARGS), "ebene_ungueltig")
            self.nein(nachweis.entscheidung_buchen("agent", **{**ARGS, "stichtag": "bald"}), "stichtag_ungueltig")
            self.nein(nachweis.entscheidung_buchen("agent", **{**ARGS, "erwartung": " "}), "pflichtfeld_leer:erwartung")
            self.nein(nachweis.entscheidung_buchen("agent", **{**ARGS, "optionen": []}), "optionen_fehlen")

    def test_entscheidungsprotokoll_pflichtfelder(self):
        """G-60 / S-401: Entscheidung, Grund, Alternativen, Quellen, Bezug sind Pflicht; leer oder gleichlautend wird verweigert."""
        with self.als("a1-autor-1"):
            for feld in ("titel", "entscheidung", "begruendung", "bezug"):
                self.nein(nachweis.entscheidung_buchen("agent", **{**ARGS, feld: " "}), f"pflichtfeld_leer:{feld}")
            self.nein(nachweis.entscheidung_buchen("agent", **{**ARGS, "optionen": ["a", " "]}), "pflichtfeld_leer:optionen")
            self.nein(nachweis.entscheidung_buchen("agent", **{**ARGS, "quellen": []}), "quellen_fehlen")
            self.nein(nachweis.entscheidung_buchen("agent", **{**ARGS, "quellen": [""]}), "pflichtfeld_leer:quellen")
            self.nein(nachweis.entscheidung_buchen("agent", **{**ARGS, "begruendung": " A "}), "gleichlautend:entscheidung_begruendung")
            self.nein(nachweis.entscheidung_buchen("agent", **{**ARGS, "bezug": "weil"}), "gleichlautend:bezug")
            self.nein(nachweis.entscheidung_buchen("agent", **{**ARGS, "optionen": ["a", "A"]}), "gleichlautend:optionen")
            kennung = self.ok(nachweis.entscheidung_buchen("agent", **ARGS))["id"]
        self.assertEqual(self.letzter()["daten"]["bezug"], "S-401")
        self.assertEqual(self.letzter()["daten"]["id"], kennung)
