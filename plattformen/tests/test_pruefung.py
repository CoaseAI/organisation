from hilfe import FirmaTest

import kern
import pruefung

UNBEFUGT = ("a1-teamcoach", "a1-po", "a1-autor-1", "einheit-a-teamcoach", "q5-pruefer-1", "fehlerinjektion-1", "stabs-agent", "unternehmensarchitekt")


class Anker(FirmaTest):
    def test_k5_legt_an_und_liest(self):
        with self.als("qs-pruefer-1"):
            self.assertEqual(self.ok(pruefung.anker_lesen())["gegenstaende"], [])
            self.ok(pruefung.anker_anlegen("S-1", "Verdeckter Prüfpunkt"))
            self.ok(pruefung.anker_anlegen("S-1", "Noch einer"))
            self.ok(pruefung.anker_anlegen("S-2", "Dritter"))
            self.assertEqual(self.ok(pruefung.anker_lesen())["gegenstaende"], ["S-1", "S-2"])
            anker = self.ok(pruefung.anker_lesen("S-1"))["anker"]
        self.assertEqual([a["text"] for a in anker], ["Verdeckter Prüfpunkt", "Noch einer"])
        self.assertTrue(list((self.home / "laufzeit" / "pruefung" / "anker").glob("S-1--*.md")))

    def test_alle_anderen_nicht(self):
        with self.als("qs-pruefer-1"):
            self.ok(pruefung.anker_anlegen("S-1", "Verdeckter Prüfpunkt"))
        for agent in UNBEFUGT:
            with self.als(agent):
                self.nein(pruefung.anker_lesen("S-1"), "nur_k5")
                self.nein(pruefung.anker_lesen(), "nur_k5")
                self.nein(pruefung.anker_anlegen("S-1", "Text"), "nur_k5")
        with self.als("fremd"):
            self.nein(pruefung.anker_lesen(), "unbekannte_identitaet")

    def test_inhalt_nicht_in_der_kette(self):
        with self.als("qs-pruefer-1"):
            self.ok(pruefung.anker_anlegen("S-1", "GEHEIMER ANKER"))
            self.ok(pruefung.anker_lesen("S-1"))
        self.assertNotIn("GEHEIMER ANKER", kern.nachweis_pfad().read_text(encoding="utf-8"))
        self.assertEqual(self.letzter()["art"], "pruefung.anker_lesen")
        self.assertEqual(self.letzter()["daten"]["anzahl"], 1)

    def test_gegenstand_ohne_pfadwechsel(self):
        with self.als("qs-pruefer-1"):
            for gegenstand in ("../modell", "a/b", "..", "*", " "):
                self.nein(pruefung.anker_lesen(gegenstand), "gegenstand_ungueltig")
                self.nein(pruefung.anker_anlegen(gegenstand, "Text"), "gegenstand_ungueltig")
            self.nein(pruefung.anker_anlegen("S-1", " "), "pflichtfeld_leer:text")
