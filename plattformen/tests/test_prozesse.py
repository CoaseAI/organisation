from hilfe import FirmaTest

import freigabe
import prozesse

SCHRITTE = ["Planen", "Prüfen"]
TEXTE = dict(was="Was", warum="Warum", risiko="R1", rollback="Zurück", nachweis="Beleg")


class Prozess(FirmaTest):
    def test_anlegen_aendern_versioniert(self):
        with self.als("q2-referent-1"):
            kennung = self.ok(prozesse.prozess_anlegen("Abnahme", "qualitaet", SCHRITTE, vier_augen=True))["id"]
            self.assertEqual(self.ok(prozesse.prozess_aendern(kennung, schritte=["Nur einer"]))["version"], 2)
            aktuell = self.ok(prozesse.prozesse())["prozesse"]
        self.assertEqual(len(aktuell), 1)
        self.assertEqual((aktuell[0]["version"], aktuell[0]["schritte"], aktuell[0]["vier_augen"], aktuell[0]["name"]), (2, ["Nur einer"], 1, "Abnahme"))
        self.assertEqual(self.letzter()["art"], "prozesse.prozess_aendern")

    def test_verboten(self):
        with self.als("a1-autor-1"):
            self.nein(prozesse.prozess_anlegen("X", "geschaeft", SCHRITTE), "prozess_nicht_erlaubt")
            self.nein(prozesse.prozess_aendern("PZ-1", name="Y"), "prozess_nicht_erlaubt")
        with self.als("einheit-a-po"):
            self.nein(prozesse.prozess_anlegen("X", "spass", SCHRITTE), "art_ungueltig")
            self.nein(prozesse.prozess_anlegen("X", "geschaeft", []), "schritte_fehlen")
            self.nein(prozesse.prozess_anlegen(" ", "geschaeft", SCHRITTE), "pflichtfeld_leer:name")
            self.nein(prozesse.prozess_aendern("PZ-9", name="Y"), "prozess_unbekannt")
            self.nein(prozesse.prozess_aendern("PZ-9", art="spass"), "art_ungueltig")
            self.nein(prozesse.prozess_aendern("PZ-9", schritte=[]), "schritte_fehlen")
        with self.als("fremd"):
            self.nein(prozesse.prozesse(), "unbekannte_identitaet")


class Durchlauf(FirmaTest):
    def _prozess(self, vier_augen=False):
        with self.als("stabs-agent"):
            return self.ok(prozesse.prozess_anlegen("P", "geschaeft", SCHRITTE, vier_augen=vier_augen))["id"]

    def test_kosten_aus_p12(self):
        prozess = self._prozess()
        story = self.story_bereit()
        with self.als("a1-autor-1"):
            kennung = self.ok(prozesse.durchlauf_start(prozess, story=story))["id"]
        self.lauf_buchen("r1", story=story, kosten=0.5)
        self.lauf_buchen("r2", story=story, kosten=0.25)
        self.lauf_buchen("r3", kosten=9.0)
        with self.als("a1-autor-1"):
            daten = self.ok(prozesse.durchlauf_ende(kennung, "fertig"))
            self.assertEqual((daten["kosten_usd"], daten["tokens"]), (0.75, 66))
            self.nein(prozesse.durchlauf_ende(kennung, "nochmal"), "bereits_beendet")

    def test_kosten_je_kette(self):
        prozess = self._prozess()
        with self.als("einheit-a-po"):
            kette = self.ok(prozesse.kette_anlegen("Auftrag", "Gruender", ["A1", "Q1"], "a1-po", "Regelwerk"))["id"]
            kennung = self.ok(prozesse.durchlauf_start(prozess, kette=kette))["id"]
        self.lauf_buchen("r1", kette=kette, kosten=0.5)
        with self.als("einheit-a-po"):
            self.assertEqual(self.ok(prozesse.durchlauf_ende(kennung, "fertig"))["kosten_usd"], 0.5)

    def test_ohne_bezug_keine_kosten(self):
        prozess = self._prozess()
        kennung = self.ok(prozesse.durchlauf_start(prozess))["id"]
        self.lauf_buchen("r1", kosten=0.5)
        self.assertEqual(self.ok(prozesse.durchlauf_ende(kennung, "fertig"))["kosten_usd"], 0.0)

    def test_verboten(self):
        prozess = self._prozess()
        self.nein(prozesse.durchlauf_start("PZ-9"), "prozess_unbekannt")
        self.nein(prozesse.durchlauf_start(prozess, story="S-9"), "story_unbekannt")
        self.nein(prozesse.durchlauf_start(prozess, kette="K-9"), "kette_unbekannt")
        self.nein(prozesse.durchlauf_ende("DL-9", "x"), "durchlauf_unbekannt")
        kennung = self.ok(prozesse.durchlauf_start(prozess))["id"]
        self.nein(prozesse.durchlauf_ende(kennung, " "), "pflichtfeld_leer:ergebnis")
        with self.als("fremd"):
            self.nein(prozesse.durchlauf_start(prozess), "unbekannte_identitaet")

    def test_vier_augen_nicht_selbst_und_nur_mit_menschen(self):
        prozess = self._prozess(vier_augen=True)
        with self.als("a1-autor-1"):
            kennung = self.ok(prozesse.durchlauf_start(prozess))["id"]
            self.nein(prozesse.durchlauf_ende(kennung, "fertig"), "vier_augen_selbst")
            anfrage = self.ok(freigabe.freigabe_anfragen("aktion", **TEXTE))["id"]
        with self.als("a1-autor-2"):
            self.nein(prozesse.durchlauf_ende(kennung, "fertig"), "vier_augen_ohne_menschen")
            self.nein(prozesse.durchlauf_ende(kennung, "fertig", freigabe_id=anfrage), "vier_augen_ohne_menschen")
        with self.als(None):
            self.ok(freigabe.erteilen(anfrage, "gruender"))
        with self.als("a1-autor-2"):
            self.ok(prozesse.durchlauf_ende(kennung, "fertig", freigabe_id=anfrage))


class Ketten(FirmaTest):
    def test_anlegen_und_warnung_ueber_drei(self):
        with self.als("stabs-agent"):
            for nummer in range(3):
                self.assertEqual(self.ok(prozesse.kette_anlegen(f"Auftrag {nummer}", "Gruender", ["A1", "Q1"], "a1-po", "R"))["warnungen"], [])
            warnungen = self.ok(prozesse.kette_anlegen("Auftrag 4", "Gruender", ["A1", "Q2"], "a1-po", "R"))["warnungen"]
            self.assertEqual(len(warnungen), 1)
            self.assertIn("A1", warnungen[0])
            self.assertEqual(self.ok(prozesse.ketten())["warnungen"], warnungen)
            self.assertEqual(len(self.ok(prozesse.ketten(team="Q2"))["ketten"]), 1)
            self.assertEqual(len(self.ok(prozesse.ketten())["ketten"]), 4)
        self.assertEqual(self.letzter()["daten"]["warnungen"], warnungen)

    def test_verboten(self):
        for agent in ("a1-po", "a1-autor-1", "qs-pruefer-1"):
            with self.als(agent):
                self.nein(prozesse.kette_anlegen("A", "Gruender", ["A1", "Q1"], "a1-po", "R"), "kette_nicht_erlaubt")
        with self.als("stabs-agent"):
            self.nein(prozesse.kette_anlegen("A", "Gruender", ["A1"], "a1-po", "R"), "mindestens_zwei_teams")
            self.nein(prozesse.kette_anlegen("A", "Gruender", ["A1", "A1"], "a1-po", "R"), "mindestens_zwei_teams")
            self.nein(prozesse.kette_anlegen("A", "Gruender", ["A1", "X9"], "a1-po", "R"), "team_unbekannt")
            self.nein(prozesse.kette_anlegen("A", "Gruender", ["A1", "Q1"], "niemand", "R"), "unbekannte_identitaet")
            self.nein(prozesse.kette_anlegen("A", " ", ["A1", "Q1"], "a1-po", "R"), "pflichtfeld_leer:auftraggeber")
            self.nein(prozesse.kette_anlegen("A", "Gruender", ["A1", "Q1"], "a1-po", " "), "pflichtfeld_leer:regelwerk")
        with self.als("fremd"):
            self.nein(prozesse.ketten(), "unbekannte_identitaet")
