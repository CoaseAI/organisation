"""Blueprint v0.2 (S-272): Einheiten und Teams stimmen mit dem Modell überein, die übernommenen Register aus v0.1 sind vorhanden,
jeder Eintrag trägt die Modellversion. Nur lesend, kein Netz; 0 Änderungen an Modelldateien."""
import unittest

import yaml

from bootstrap_hilfe import REPO

BP = REPO / "templates" / "blueprint-v0.2"
BP1 = REPO / "templates" / "blueprint-v0.1"


def _yaml(pfad):
    return yaml.safe_load(pfad.read_text(encoding="utf-8"))


class BlueprintV02(unittest.TestCase):
    def _pruefen(self, datei, art, ordner, feld):
        reg = _yaml(BP / datei)
        self.assertEqual(reg["art"], art)
        eintraege = reg[art]
        ids = [e["id"] for e in eintraege]
        self.assertEqual(len(ids), len(set(ids)))
        gerueset = {p.stem for p in (REPO / ordner).glob("*.yaml")}
        self.assertEqual(set(ids), gerueset)
        version = str(_yaml(REPO / "model" / "organisation.yaml")["version"])
        for e in eintraege:
            self.assertEqual(str(e["version"]), version)
            self.assertTrue((REPO / e["quelle"]).is_file())
            self.assertEqual(e["zweck"], _yaml(REPO / e["quelle"])[feld], e["id"])

    def test_einheiten(self):
        self._pruefen("einheiten.yaml", "einheiten", "model/units", "name")

    def test_teams(self):
        self._pruefen("teams.yaml", "teams", "model/teams", "zweck")

    def test_uebernommene_register_und_readme(self):
        for datei in ("rollen.yaml", "plattformen.yaml", "regeln.yaml", "prozesse.yaml"):
            self.assertTrue((BP1 / datei).is_file(), datei)
        text = (BP / "README.md").read_text(encoding="utf-8")
        self.assertIn("org-v0.18.0", text)
        self.assertIn("0 Dateien des Modells", text)

    def test_negativ_fehlendes_team_wird_erkannt(self):
        reg = _yaml(BP / "teams.yaml")["teams"]
        gerueset = {p.stem for p in (REPO / "model" / "teams").glob("*.yaml")}
        self.assertNotEqual({e["id"] for e in reg[1:]}, gerueset)


if __name__ == "__main__":
    unittest.main()
