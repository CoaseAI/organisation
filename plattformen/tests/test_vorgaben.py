from hilfe import FirmaTest

import kern
import vorgaben


class Vorgaben(FirmaTest):
    def setUp(self):
        super().setUp()
        geruest = self.home / "geruest"
        (geruest / "policies").mkdir(parents=True)
        (geruest / "model" / "policies").mkdir(parents=True)
        (geruest / "unternehmensmodell").mkdir(parents=True)
        (geruest / "policies" / "datenschutz.md").write_text("# Datenschutz\n\nPersonenbezogene Daten nur mit Grund.\n", encoding="utf-8")
        (geruest / "policies" / "bild.png").write_bytes(b"\xff\xfe")
        (geruest / "model" / "policies" / "regeln.yaml").write_text("# Unumstößlich\nregeln:\n  - Budgetgrenzen werden nicht gebrochen\n", encoding="utf-8")
        (geruest / "unternehmensmodell" / "README.md").write_text("# Modell\n\n## Vorher\nNicht das hier.\n\n## Invarianten (gelten)\n1. Schweigen ist keine Zustimmung.\n\n## Danach\nAuch nicht.\n", encoding="utf-8")
        (geruest / "geheim.md").write_text("Budgetgrenzen ausserhalb des Index", encoding="utf-8")

    def test_suchen(self):
        with self.als("a1-autor-1"):
            treffer = self.ok(vorgaben.vorgaben_suchen("personenbezogene daten"))["treffer"]
            self.assertEqual([(t["id"], t["titel"]) for t in treffer], [("policies/datenschutz.md", "Datenschutz")])
            self.assertIn("Personenbezogene", treffer[0]["zeile"])
            self.assertEqual([t["id"] for t in self.ok(vorgaben.vorgaben_suchen("Budgetgrenzen"))["treffer"]], ["model/policies/regeln.yaml"])
            self.assertEqual([t["id"] for t in self.ok(vorgaben.vorgaben_suchen("Schweigen"))["treffer"]], ["invarianten"])
            self.assertEqual(self.ok(vorgaben.vorgaben_suchen("gibtesnicht"))["treffer"], [])
            self.nein(vorgaben.vorgaben_suchen(" "), "pflichtfeld_leer:begriff")
        with self.als("fremd"):
            self.nein(vorgaben.vorgaben_suchen("Daten"), "unbekannte_identitaet")

    def test_invarianten_nur_der_abschnitt(self):
        with self.als("a1-autor-1"):
            text = self.ok(vorgaben.vorgabe_lesen("invarianten"))["text"]
        self.assertIn("Schweigen", text)
        self.assertNotIn("Nicht das hier", text)
        self.assertNotIn("Auch nicht", text)

    def test_lesen_protokolliert_konsultation(self):
        story = self.story_bereit()
        with self.als("a1-autor-1"):
            daten = self.ok(vorgaben.vorgabe_lesen("policies/datenschutz.md", story=story))
            self.assertIn("Personenbezogene", daten["text"])
        eintrag = self.letzter()
        self.assertEqual((eintrag["art"], eintrag["agent"], eintrag["daten"]["story"]), ("vorgaben.vorgabe_lesen", "a1-autor-1", story))
        with self.als("a1-teamcoach"):
            liste = self.ok(vorgaben.konsultationen(story))["konsultationen"]
        self.assertEqual([(k["vorgabe"], k["agent"]) for k in liste], [("policies/datenschutz.md", "a1-autor-1")])

    def test_nur_was_im_index_steht(self):
        with self.als("a1-autor-1"):
            for kennung in ("geheim.md", "../laufzeit/modell.json", "policies/../geheim.md", "/etc/hosts", "policies/bild.png"):
                self.nein(vorgaben.vorgabe_lesen(kennung), "vorgabe_unbekannt")
            self.nein(vorgaben.vorgabe_lesen("policies/datenschutz.md", story="S-99"), "story_unbekannt")
            self.nein(vorgaben.konsultationen("S-99"), "story_unbekannt")
            self.nein(vorgaben.konsultationen(" "), "pflichtfeld_leer:story")
        with self.als("fremd"):
            self.nein(vorgaben.vorgabe_lesen("policies/datenschutz.md"), "unbekannte_identitaet")
            self.nein(vorgaben.konsultationen("S-1"), "unbekannte_identitaet")
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM konsultationen").fetchone()[0], 0)

    def test_ohne_geruest_leerer_index(self):
        import shutil
        shutil.rmtree(self.home / "geruest")
        self.assertEqual(self.ok(vorgaben.vorgaben_suchen("Daten"))["treffer"], [])
