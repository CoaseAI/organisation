"""0.16.0, Baustein 1: Register der fachlich Verantwortlichen und Playbooks (model/verantwortung.yaml, LR28), gelesen mit `./firma verantwortung [--luecken]`.

Geprüft: Zeilen und Zählung, Filter auf Lücken, Weigerung ohne Register (Modell von vor 0.16.0), lesend für Mensch und Agent, dieselbe Kennung für kommissarisch
in CLI und Linter, das echte Register kompiliert wie bootstrap/erzeugen.py. Die Fehler des Registers prüft der Linter (operator/uebergabe/linter/test_lint_model.py)."""
import ast
import contextlib
import io
import json
import unittest

from hilfe import PLATTFORMEN_ORDNER, FirmaTest, kleines_modell, schreibe_json

import cli
import kern

try:
    import yaml
except ImportError:  # pragma: no cover - die Prüfumgebung hat PyYAML
    yaml = None

REPO = PLATTFORMEN_ORDNER.parent
LINTER = REPO / "operator" / "uebergabe" / "linter" / "lint_model.py"
REGISTER = [
    {"element": "P1", "art": "plattform", "fachlich_verantwortlich": "architekt-kommissarisch", "playbook": "", "stand": "2026-11-15"},
    {"element": "P11", "art": "plattform", "fachlich_verantwortlich": "q3-po", "playbook": "playbooks/anforderungen-und-abnahme.md", "stand": "2026-11-15"},
    {"element": "plattformen/hr.py", "art": "modul", "fachlich_verantwortlich": "architekt-kommissarisch", "playbook": "playbooks/team-setup.md", "stand": "2026-11-15"},
    {"element": "vorgaben", "art": "fachgebiet", "fachlich_verantwortlich": "q2-po", "playbook": "", "stand": "2026-11-15"},
]


class Verantwortung(FirmaTest):
    def mit_register(self, register):
        schreibe_json(kern.modell_pfad(), {**kleines_modell(), "verantwortung": register})

    def rufe(self, *argumente, agent=None):
        ausgabe = io.StringIO()
        with self.als(agent), contextlib.redirect_stdout(ausgabe):
            code = cli.main(["verantwortung", *argumente])
        return code, ausgabe.getvalue().splitlines()

    def test_register_mit_luecken(self):
        self.mit_register(REGISTER)
        code, zeilen = self.rufe()
        self.assertEqual(code, 0)
        self.assertEqual(zeilen[0], "Register der Verantwortung: 4 Einträge, 3 mit Lücke (kommissarisch 2, ohne Playbook 2)")
        self.assertEqual(zeilen[1:], [
            "P1 · plattform · architekt-kommissarisch · - · 2026-11-15 · Lücke: kommissarisch, ohne Playbook",
            "P11 · plattform · q3-po · playbooks/anforderungen-und-abnahme.md · 2026-11-15",
            "plattformen/hr.py · modul · architekt-kommissarisch · playbooks/team-setup.md · 2026-11-15 · Lücke: kommissarisch",
            "vorgaben · fachgebiet · q2-po · - · 2026-11-15 · Lücke: ohne Playbook",
        ])

    def test_nur_luecken(self):
        self.mit_register(REGISTER)
        code, zeilen = self.rufe("--luecken")
        self.assertEqual(code, 0)
        self.assertEqual([z.split(" · ")[0] for z in zeilen[1:]], ["P1", "plattformen/hr.py", "vorgaben"])

    def test_leeres_register(self):
        self.mit_register([])
        code, zeilen = self.rufe("--luecken")
        self.assertEqual((code, zeilen), (0, ["Register der Verantwortung: 0 Einträge, 0 mit Lücke (kommissarisch 0, ohne Playbook 0)"]))

    def test_ohne_register_verweigert(self):
        """Ein Modell von vor 0.16.0 hat keinen Teil `verantwortung`; der Befehl rät nicht, er verweigert."""
        code, zeilen = self.rufe()
        self.assertEqual((code, zeilen), (1, ["REFUSED register_fehlt"]))

    def test_lesend_auch_fuer_agenten(self):
        """Lesend (Nachprüfung 0.14.0, R1-3): frei für jeden, ohne `--mensch` und ohne `--als architekt`."""
        self.assertIn("verantwortung", cli.LESEND)
        self.mit_register(REGISTER)
        code, zeilen = self.rufe("--luecken", agent="stabs-agent")
        self.assertEqual(code, 0)
        self.assertEqual(len(zeilen), 4)

    def test_kennung_wie_im_linter(self):
        zuweisung = next(k for k in ast.parse(LINTER.read_text(encoding="utf-8")).body
                         if isinstance(k, ast.Assign) and getattr(k.targets[0], "id", "") == "KOMMISSARISCH")
        self.assertEqual(ast.literal_eval(zuweisung.value), cli.KOMMISSARISCH)

    @unittest.skipIf(yaml is None, "PyYAML fehlt")
    def test_echtes_register(self):
        """Das echte Register, kompiliert wie bootstrap/erzeugen.py (`stand` als Text): jede Zeile erscheint, Lücken sind gezählt."""
        eintraege = yaml.safe_load((REPO / "model" / "verantwortung.yaml").read_text(encoding="utf-8"))["eintraege"]
        self.mit_register(json.loads(json.dumps(eintraege, default=str)))
        code, zeilen = self.rufe()
        self.assertEqual(code, 0)
        self.assertEqual(len(zeilen), len(eintraege) + 1)
        self.assertTrue(any(z.startswith("plattformen/kern.py · modul · ") for z in zeilen), zeilen)


if __name__ == "__main__":
    unittest.main()
