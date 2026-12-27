"""S-614 Nachbesserung (Befund 1, Prüfregel 2): Kein Agentenweg schaltet die Lastregel ein oder bietet sie an. Die Lastregel (`lastregel.py`) rechnet nur
einen Vorschlag; sie ist weder MCP-Werkzeug (server.py, `profile.PLATTFORMEN`, `WERKZEUGE`) noch in cli.py, takt.py, einer Vollmacht oder einem anderen
Modul verdrahtet, und kein Modul schreibt oder liest `lastregel.json` außer `lastregel.py` selbst. Ein- und umschalten geht nur über den Repo-Weg
(Änderung an `plattformen/lastregel.json`, Review, Merge durch den Gründer).

Die Prüfung ist trennscharf: `_verweise` meldet jede Erwähnung des Namens als Wort; jeder Test prüft das zusätzlich an einer verdrahteten Gegenprobe.

Dateiname in test_[a-j]*.py (Suite org-plattform)."""
import re
import unittest
from pathlib import Path

from hilfe import PLATTFORMEN_ORDNER

import lastregel
import profile

WURZEL = PLATTFORMEN_ORDNER.parent
NAME = re.compile(r"\blastregel\b")
# Die einzigen Stellen, die den Namen tragen dürfen: das Modul, seine Daten, seine Tests, und die Listen des Pakets (Manifest, Testkarte).
ERLAUBT = {PLATTFORMEN_ORDNER / "lastregel.py", PLATTFORMEN_ORDNER / "lastregel.json"}


def _verweise(dateien):
    """Die Dateien (Pfad → Text), die den Namen `lastregel` als Wort enthalten."""
    return sorted(str(pfad) for pfad, text in dateien.items() if NAME.search(text))


def _lesen(pfade):
    return {p: p.read_text(encoding="utf-8", errors="replace") for p in pfade if p.is_file() and p not in ERLAUBT}


class KeinAgentenweg(unittest.TestCase):
    def test_s614_befund_kein_mcp_werkzeug(self):
        """Die Lastregel ist keine Plattform des MCP-Servers und bietet keine Werkzeuge an."""
        self.assertNotIn("lastregel", profile.PLATTFORMEN)
        self.assertFalse(hasattr(lastregel, "WERKZEUGE"))
        self.assertFalse(hasattr(lastregel, "main"))
        server = (PLATTFORMEN_ORDNER / "server.py").read_text(encoding="utf-8")
        self.assertEqual(_verweise({Path("server.py"): server}), [])
        # Gegenprobe: eine Verdrahtung im Server würde erkannt.
        self.assertEqual(_verweise({Path("server.py"): server + "\nimport lastregel\nwerkzeuge += [lastregel.vorschlag]\n"}), ["server.py"])

    def test_s614_befund_kein_modul_verdrahtet(self):
        """Kein Modul unter plattformen/ (auch nicht cli.py, takt.py, vollmacht.py) und kein Skript unter bootstrap/ oder operator/ nennt die Lastregel."""
        pfade = [*PLATTFORMEN_ORDNER.glob("*.py"), *WURZEL.glob("bootstrap/**/*.py"), *WURZEL.glob("operator/**/*.py")]
        pfade = [p for p in pfade if "tests" not in p.relative_to(WURZEL).parts]
        dateien = _lesen(pfade)
        for name in ("cli.py", "takt.py", "vollmacht.py", "server.py", "kern.py"):
            self.assertIn(PLATTFORMEN_ORDNER / name, dateien, name)
        self.assertEqual(_verweise(dateien), [])
        # Gegenprobe: ein Befehl in cli.py würde erkannt.
        cli = PLATTFORMEN_ORDNER / "cli.py"
        self.assertEqual(_verweise({cli: dateien[cli] + "\n    import lastregel\n"}), [str(cli)])

    def test_s614_befund_keine_daten_bieten_an(self):
        """Keine Datendatei unter plattformen/ (Positivlisten, Vollmacht, Schalter) und kein Modell unter model/ außer der Testkarte nennt die Lastregel;
        `lastregel.json` ist damit nur über den Repo-Weg änderbar."""
        pfade = [*PLATTFORMEN_ORDNER.glob("*.json"), *(p for p in WURZEL.glob("model/**/*") if p.suffix in {".yaml", ".yml", ".json"})]
        pfade = [p for p in pfade if p.name != "testkarte.yaml"]
        dateien = _lesen(pfade)
        # Das Register der Verantwortlichen (LR28) muss das Modul nennen; nur genau diese Zeile ist kein Weg und fällt aus der Prüfung.
        register = WURZEL / "model" / "verantwortung.yaml"
        if register in dateien:
            dateien[register] = "\n".join(z for z in dateien[register].splitlines() if "element: plattformen/lastregel.py, art: modul" not in z)
        self.assertIn(PLATTFORMEN_ORDNER / "plattformschalter.json", dateien)
        self.assertEqual(_verweise(dateien), [])
        # Gegenprobe: ein Eintrag im Plattformschalter würde erkannt.
        schalter = PLATTFORMEN_ORDNER / "plattformschalter.json"
        self.assertEqual(_verweise({schalter: '{"lastregel": {"aktiv": true}}'}), [str(schalter)])

    def test_s614_befund_ausgeliefert_aus_trennscharf(self):
        """Die ausgelieferte Datei ist aus; eine eingeschaltete Datei mit Werten wäre von `parameter` als an gelesen (die Prüfung unterscheidet)."""
        p = lastregel.parameter()
        self.assertEqual((p["aktiv"], p["faktor"], p["grundwert_usd"]), (False, None, None))
        an = lastregel._pruefen({"aktiv": True, "faktor": 1.0, "grundwert_usd": 1.0})
        self.assertNotEqual((an["aktiv"], an["faktor"], an["grundwert_usd"]), (p["aktiv"], p["faktor"], p["grundwert_usd"]))


if __name__ == "__main__":
    unittest.main()
