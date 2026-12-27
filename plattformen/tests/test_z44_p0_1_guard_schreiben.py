"""S-890 (Z-44 P0-1): Schreib-Positivliste des Guards (`guard.Pruefung.schreib_positivliste`), Tabellentest über Write, Edit, MultiEdit und NotebookEdit.

Im Lauf ist nur `werkstatt/<Story des Laufs>/` frei, der Architekt darf nur `werkstatt/architekt/`; in der Stab-Sitzung sperren CLAUDE.md, CLAUDE.local.md,
AGENTS.md, .mcp.json und .claude in jedem Pfadteil."""
import json
import os
from unittest import mock

from hilfe import FirmaTest

import guard

STORY = "S-890"
WERKZEUGE = (("Write", "file_path"), ("Edit", "file_path"), ("MultiEdit", "file_path"), ("NotebookEdit", "notebook_path"))


class GuardSchreibenTabelle(FirmaTest):
    def setUp(self):
        super().setUp()
        (self.home / "geruest").mkdir(exist_ok=True)
        (self.home / "werkstatt" / STORY / "organisation").mkdir(parents=True)
        (self.home / "werkstatt" / "architekt" / "t").mkdir(parents=True)
        (self.home / "postfach" / "an-grundstruktur").mkdir(parents=True)
        lauf = self.home / "laufzeit" / "laeufe" / "run-test"
        lauf.mkdir(parents=True)
        (lauf / "prozess.json").write_text(json.dumps({"run": "run-test", "agent": "stabs-agent", "story": STORY}), encoding="utf-8")

    def schreib(self, name, feld, pfad):
        return guard.ausfuehren(json.dumps({"tool_name": name, "tool_input": {feld: pfad}, "cwd": str(self.home)}))

    def tabelle(self, erlaubt, gesperrt):
        for name, feld in WERKZEUGE:
            for pfad in erlaubt:
                with self.subTest(werkzeug=name, erlaubt=pfad):
                    code, ausgabe, fehler = self.schreib(name, feld, pfad)
                    self.assertEqual((code, ausgabe), (0, ""), f"gesperrt: {pfad}: {fehler}")
            for pfad in gesperrt:
                with self.subTest(werkzeug=name, gesperrt=pfad):
                    code, _, fehler = self.schreib(name, feld, pfad)
                    self.assertEqual(code, 2, f"nicht gesperrt: {pfad}")
                    self.assertTrue(fehler.startswith("REFUSED"), fehler)

    def test_lauf_nur_in_der_story(self):
        heim = os.path.expanduser("~")
        with self.als("stabs-agent"):
            self.tabelle(
                erlaubt=[f"werkstatt/{STORY}/organisation/x.py", f"werkstatt/{STORY}/neu/tief/x.md", str(self.home / "werkstatt" / STORY / "organisation" / "y.md")],
                gesperrt=["postfach/an-grundstruktur/x.md", "CLAUDE.local.md", "werkstatt/architekt/x.md", "werkstatt/S-1/organisation/x", f"werkstatt/{STORY}", "werkstatt/x.md",
                          "werkstatt/*/x", f"werkstatt/{STORY}/../S-1/x", f"{heim}/.local/bin/x", f"{heim}/.claude/projects/x/memory/MEMORY.md",
                          "../CLAUDE.md", "/tmp/x", "README.md"])

    def test_lauf_ohne_story_ist_gesperrt(self):
        (self.home / "laufzeit" / "laeufe" / "run-test" / "prozess.json").write_text(json.dumps({"run": "run-test", "story": ""}), encoding="utf-8")
        with self.als("stabs-agent"):
            self.tabelle(erlaubt=[], gesperrt=[f"werkstatt/{STORY}/organisation/x.py"])

    def test_architekt_nur_werkstatt_architekt(self):
        with self.als("unternehmensarchitekt"):
            self.tabelle(erlaubt=["werkstatt/architekt/t/x.md"],
                         gesperrt=[f"werkstatt/{STORY}/organisation/x.py", "postfach/an-grundstruktur/x.md", "CLAUDE.local.md", "werkstatt/architekt", "../CLAUDE.md"])

    def test_stab_sitzung_sperrt_anweisungsdateien(self):
        with self.als_sitzung("stabs-agent"), mock.patch.dict(os.environ, {"COASE_SITZUNG": "s-1"}):
            self.tabelle(
                erlaubt=["postfach/an-grundstruktur/x.md", "werkstatt/w/x.md"],
                gesperrt=["CLAUDE.md", "CLAUDE.local.md", "AGENTS.md", ".mcp.json", ".claude/x.md", "werkstatt/w/CLAUDE.md", "werkstatt/w/sub/AGENTS.md",
                          "werkstatt/w/.claude/settings.json", "werkstatt/w/.mcp.json", "werkstatt/w/claude.local.md"])
