"""SubagentStart-Hook als Prozess: Die Regeln kommen an, auch wenn die Nachweiskette gestört ist oder die Kodierung keinen Gedankenstrich kennt (Prüfung 2026-11-03)."""
import json
import os
import subprocess
import sys

from hilfe import PLATTFORMEN_ORDNER, FirmaTest, kleines_modell, schreibe_json

import kern

HOOK = str(PLATTFORMEN_ORDNER / "subagent_start.py")


class SubagentStart(FirmaTest):
    def setUp(self):
        super().setUp()
        m = kleines_modell()
        m["policies"]["unumstoesslich"]["regeln"].append({"id": "U-STRICH", "regel": "Ränge 1–9 nie überspringen", "status": "gilt"})
        schreibe_json(self.home / "laufzeit" / "modell.json", m)
        kern.nachweis("test.start", {})

    def hook(self, **umgebung):
        env = {**os.environ, "COASE_AGENT": "a1-autor-1", **umgebung}
        return subprocess.run([sys.executable, HOOK], input=json.dumps({"agent_type": "Explore", "agent_id": "s1"}), capture_output=True, text=True, encoding="utf-8", env=env)

    def regeln(self, lauf):
        self.assertEqual(lauf.returncode, 0, lauf.stderr)
        text = json.loads(lauf.stdout)["hookSpecificOutput"]["additionalContext"]
        self.assertIn("Kein Cashout ohne Freigabe", text)
        self.assertIn("Ränge 1–9 nie überspringen", text)
        return text

    def test_regeln_und_nachweis(self):
        self.regeln(self.hook())
        self.assertEqual(self.letzter("guard.subagent_start")["daten"]["typ"], "Explore")

    def test_abgeschnittene_kette_regeln_kommen_trotzdem(self):
        kette = self.home / "laufzeit" / "nachweis.jsonl"
        kette.write_bytes(kette.read_bytes()[:-20])
        lauf = self.hook()
        self.regeln(lauf)
        self.assertIn("Nachweis nicht geschrieben", lauf.stderr)

    def test_jede_kodierung(self):
        for lang in ("C", "en_US.US-ASCII", "de_DE.ISO8859-1", "de_DE.UTF-8"):
            with self.subTest(lang=lang):
                self.regeln(self.hook(LANG=lang, LC_ALL=lang, PYTHONIOENCODING=""))
