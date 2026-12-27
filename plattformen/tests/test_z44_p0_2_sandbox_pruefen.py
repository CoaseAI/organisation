"""Z-44 P0-2 (S-891): Sandbox-Sperren nachziehen und `./firma pruefen` auf Fremddateien.
k1: `denyWrite` in `erzeugen.sandbox()` enthält ./postfach, CLAUDE.local.md (in der Wurzel) und ./werkstatt/architekt (und weiter ./werkstatt nicht); `pruefen` (Bootstrap) meldet
fehlende Sperren; `./firma pruefen` meldet die Prüfung `wurzel` rot für jede unbekannte Datei in der Wurzel und jede Datei in postfach/an-grundstruktur ohne
Kettenzeile `nachweis.brief_an_grundstruktur`; der Stab-Auftrag liest nur Briefe mit Nachweis.
Alter Stand: die Sperren fehlen, `cli.wurzel_unbekannt`, `cli.briefe_ohne_kettenzeile` und der Satz im Auftakt gibt es nicht; jeder Test hier ist dort rot.
BF-464: CLAUDE.local.md gilt in der Wurzel als fremd; Shell- und Editor-Namen nur als leerer Platzhalter.
S-1320 (OPL-342): Einzige Ausnahme zu BF-464 ist CLAUDE.local.md als leere reguläre Datei ohne Schreibbit (Platzhalter der Bash-Sandbox); leer und
beschreibbar, mit Inhalt, als Link oder Ordner bleibt sie fremd. Die Fälle über `cli._pruefen` stehen in test_z44_p0_2_pruefen_wurzel_brief.py.
Neumessung (Runde 5): org-plattform-2 war durch ein Race in test_werkstatt_schreibrecht (maintenance.lock) rot, nicht durch diese Datei.
Neumessung (Runde 6): org-linux-voll war durch dasselbe Race (maintenance.lock) in test_prueflauf rot, nicht durch diese Datei.
Neumessung (Runde 7): org-plattform-2 und org-linux-voll waren durch dasselbe Race (maintenance.lock) in test_prueflauf rot, nicht durch diese Datei."""
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from hilfe import PLATTFORMEN_ORDNER

import cli
import kern
import profile

REPO = Path(PLATTFORMEN_ORDNER).parent


def _erzeugen_laden():
    util = __import__("importlib.util").util
    spec = util.spec_from_file_location("erzeugen_z44", REPO / "bootstrap" / "erzeugen.py")
    modul = util.module_from_spec(spec)
    spec.loader.exec_module(modul)
    return modul


class Sandboxsperren(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.erzeugen = _erzeugen_laden()

    def test_deny_write_nennt_die_neuen_orte(self):
        for art in ("macos", "linux", "wsl"):
            with self.subTest(betriebsart=art), mock.patch.object(kern, "betriebsart", return_value=art):
                schreiben = self.erzeugen.sandbox()["filesystem"]["denyWrite"]
                for pfad in ("./postfach", "./CLAUDE.local.md", "./werkstatt/architekt"):
                    self.assertIn(pfad, schreiben)
                self.assertNotIn("./werkstatt", schreiben, "Im Arbeitsbaum ändert der T-UT seine Dateien")
                self.assertIn("./postfach/von-grundstruktur", schreiben, "bisherige Sperren bleiben")

    def test_pruefen_meldet_fehlende_sperre(self):
        quelle = (REPO / "bootstrap" / "erzeugen.py").read_text(encoding="utf-8")
        self.assertIn('sandbox_offen:{pfad}', quelle)
        for pfad in ("./postfach", "./CLAUDE.local.md", "./werkstatt/architekt"):
            self.assertIn(f'"{pfad}"', quelle)


class Wurzel(unittest.TestCase):
    def setUp(self):
        self._temp = tempfile.TemporaryDirectory()
        self.addCleanup(self._temp.cleanup)
        self.home = Path(self._temp.name)
        for name in ("laufzeit", "geruest", "postfach", "produkte", "werkstatt", "sicherung", ".claude", ".venv"):
            (self.home / name).mkdir()
        for name in ("CLAUDE.md", "firma", "firma.cmd", ".mcp.json"):
            (self.home / name).write_text("", encoding="utf-8")
        (self.home / "postfach" / "an-grundstruktur").mkdir()

    def test_bekannte_wurzel_ist_gruen(self):
        self.assertEqual(cli.wurzel_unbekannt(self.home), [])

    def test_unbekannte_datei_und_ordner_sind_rot(self):
        (self.home / "x.lock").write_text("", encoding="utf-8")
        (self.home / "notizen").mkdir()
        self.assertEqual(cli.wurzel_unbekannt(self.home), ["notizen", "x.lock"])

    def test_claude_local_md_ist_rot(self):
        (self.home / "CLAUDE.local.md").write_text("", encoding="utf-8")
        self.assertEqual(cli.wurzel_unbekannt(self.home), ["CLAUDE.local.md"])

    def test_bashrc_mit_inhalt_ist_rot_leer_ist_gruen(self):
        (self.home / ".bashrc").write_text("export X=1", encoding="utf-8")
        self.assertEqual(cli.wurzel_unbekannt(self.home), [".bashrc"])
        (self.home / ".bashrc").write_text("", encoding="utf-8")
        self.assertEqual(cli.wurzel_unbekannt(self.home), [])

    def test_vscode_ordner_ist_rot(self):
        (self.home / ".vscode").mkdir()
        self.assertEqual(cli.wurzel_unbekannt(self.home), [".vscode"])

    def test_brief_mit_kettenzeile_ist_gruen(self):
        (self.home / "postfach" / "an-grundstruktur" / "a-BR-1-x.md").write_text("x", encoding="utf-8")
        kette = [{"art": cli.BRIEF_ART, "daten": {"id": "BR-1", "datei": "a-BR-1-x.md"}}]
        self.assertEqual(cli.briefe_ohne_kettenzeile(self.home, kette), [])

    def test_brief_ohne_kettenzeile_ist_rot(self):
        (self.home / "postfach" / "an-grundstruktur" / "a-BR-1-x.md").write_text("x", encoding="utf-8")
        (self.home / "postfach" / "an-grundstruktur" / "fremd.md").write_text("x", encoding="utf-8")
        kette = [{"art": cli.BRIEF_ART, "daten": {"id": "BR-1", "datei": "a-BR-1-x.md"}},
                 {"art": "nachweis.andere", "daten": {"datei": "fremd.md"}}]
        self.assertEqual(cli.briefe_ohne_kettenzeile(self.home, kette), ["fremd.md"])

    def test_ordner_fehlt_ist_gruen(self):
        (self.home / "postfach" / "an-grundstruktur").rmdir()
        self.assertEqual(cli.briefe_ohne_kettenzeile(self.home, []), [])

    def test_art_gleich_art_im_brief_werkzeug(self):
        quelle = (PLATTFORMEN_ORDNER / "nachweis.py").read_text(encoding="utf-8")
        self.assertIn(f'kern.nachweis("{cli.BRIEF_ART}"', quelle)


class StabAuftrag(unittest.TestCase):
    def test_auftakt_liest_nur_briefe_mit_nachweis(self):
        self.assertIn("nur Briefe, zu denen die Kette eine Zeile nachweis.brief_an_grundstruktur trägt", profile.STAB_AUFTAKT)
        self.assertIn("ohne Kettenzeile liest du nicht", profile.STAB_AUFTAKT)
        self.assertFalse(profile.STAB_AUFTAKT.startswith("-"))


if __name__ == "__main__":
    unittest.main()
