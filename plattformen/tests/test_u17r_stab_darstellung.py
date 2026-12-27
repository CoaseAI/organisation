"""U17r (Wort des Gründers 14.12.: „Selbst die Farbgebung ist nur weiß ohne Hervorhebung.“), gebauter Teil k2: Die Stab-Sitzung bekommt die Darstellung
aus dem Terminal des Gründers.

Befund: `launcher.interaktiv` startet die Sitzung mit `saubere_umgebung` (HOME, PATH, USER, LANG, TMPDIR); TERM und COLORTERM fehlen, Claude Code zeichnet
darum ohne Farben. Weg: `launcher.darstellung` liest TERM, COLORTERM, LANG, LC_* und COLUMNS/LINES aus der Umgebung des Gründers, `interaktiv` gibt sie nur
der Stab-Sitzung dazu. NO_COLOR und FORCE_COLOR setzt der Launcher nie und reicht sie nicht weiter. Läufe und die Sitzung des Architekten bleiben unverändert.
Nicht gebaut (Ergebnisdatei der Umsetzung): k1 alle Werkzeuge, k3 Auto-Modus, k4b Guard nur harte Sperren; sie erweitern Rechte bzw. lockern Prüfungen.
Alter Stand: `launcher.darstellung` fehlt, die Umgebung der Stab-Sitzung hat weder TERM noch COLORTERM noch LC_*/COLUMNS/LINES; jeder Test hier ist dort rot."""
import os
import subprocess
from unittest import mock

from test_launcher import LauferTest

import kern
import launcher

ARCHITEKT = "unternehmensarchitekt"
GRUENDER = {"TERM": "xterm-256color", "COLORTERM": "truecolor", "LANG": "de_DE.UTF-8", "LC_ALL": "de_DE.UTF-8", "LC_CTYPE": "UTF-8",
            "COLUMNS": "132", "LINES": "43"}


class Darstellung(LauferTest):
    """k2: Umgebung, mit der `launcher.interaktiv` claude startet."""

    def starten(self, agent=kern.STAB_AGENT, umgebung=None):
        """Startet die Sitzung mit `umgebung` zusätzlich in der Umgebung des Gründers und liefert die Umgebung, die claude bekommt."""
        gesehen = {}

        def claude(argv, **kwargs):
            gesehen["env"] = dict(kwargs["env"])
            return subprocess.CompletedProcess(argv, 0)

        with mock.patch.dict(os.environ, umgebung or GRUENDER), self.als(None), \
                mock.patch.object(launcher.subprocess, "run", side_effect=claude):
            self.ok(launcher.interaktiv(agent))
        return gesehen["env"]

    def test_s2_stab_sitzung_traegt_terminal_farben_sprache_und_groesse(self):
        env = self.starten()
        for name, wert in GRUENDER.items():
            with self.subTest(name=name):
                self.assertEqual(env.get(name), wert)
        self.assertEqual(env["COASE_AGENT"], kern.STAB_AGENT, "die Identität der Sitzung bleibt")
        self.assertIn("COASE_SITZUNG", env)
        self.assertNotIn("COASE_RUN", env)

    def test_s2_negativ_kein_no_color_und_kein_force_color(self):
        """Auch wenn sie in der Umgebung des Gründers stehen: Der Launcher setzt NO_COLOR und FORCE_COLOR nie und reicht sie nicht weiter."""
        for wert in ("1", "0", ""):
            with self.subTest(wert=wert):
                env = self.starten(umgebung={**GRUENDER, "NO_COLOR": wert or "1", "FORCE_COLOR": wert})
                self.assertNotIn("NO_COLOR", env)
                self.assertNotIn("FORCE_COLOR", env)
                self.assertEqual(env.get("TERM"), GRUENDER["TERM"])
                self.assertEqual(env.get("COLORTERM"), GRUENDER["COLORTERM"])

    def test_s2_negativ_nur_die_darstellung_kommt_dazu(self):
        """Nur TERM, COLORTERM, LANG, LC_* und COLUMNS/LINES; Schlüssel, Claude-Variablen und ähnlich klingende Namen bleiben draußen."""
        fremd = {"ANTHROPIC_API_KEY": "geheim", "CLAUDECODE": "1", "CLAUDE_CODE_ENTRYPOINT": "cli", "TERM_PROGRAM": "x", "TERMINFO": "/x",
                 "LC_": "x", "lc_all": "x", "LCX": "x", "COLUMNS_X": "1", "NO_COLOR": "1", "FORCE_COLOR": "0"}
        with mock.patch.dict(os.environ, {**GRUENDER, **fremd}):
            self.assertEqual(launcher.darstellung(), GRUENDER)
        # Mit CLAUDECODE in der Umgebung verweigert `kern.mensch_pruefen` die Sitzung ohnehin (nur_mensch_im_eigenen_terminal); gestartet wird ohne.
        ohne_claude = {k: v for k, v in fremd.items() if not k.startswith("CLAUDE")}
        env = self.starten(umgebung={**GRUENDER, **ohne_claude})
        for name in ohne_claude:
            with self.subTest(name=name):
                self.assertNotIn(name, env)

    def test_s2_negativ_architekt_und_lauf_ohne_darstellung(self):
        """Nur die Stab-Sitzung: `./firma architekt` und jeder Lauf, auch der des Stabs, bekommen die Darstellung nicht."""
        self.assertEqual(self.starten()["TERM"], GRUENDER["TERM"])
        env = self.starten(ARCHITEKT)
        for name in ("TERM", "COLORTERM", "LC_ALL", "COLUMNS", "LINES"):
            with self.subTest(sitzung=ARCHITEKT, name=name):
                self.assertNotIn(name, env)
        with mock.patch.dict(os.environ, GRUENDER), mock.patch.object(launcher, "budget_rest", return_value=(10.0, False)):
            self.assertEqual(launcher.darstellung(), GRUENDER, "die Darstellung gäbe es")
            self.ok(launcher.lauf(kern.STAB_AGENT, "Lauf U17r"))
        umgebung = self.claude.aufrufe()[-1]["umgebung"]
        for name in ("TERM", "COLORTERM", "LC_ALL", "COLUMNS", "LINES"):
            with self.subTest(lauf=kern.STAB_AGENT, name=name):
                self.assertNotIn(name, umgebung)


if __name__ == "__main__":
    import unittest
    unittest.main()
