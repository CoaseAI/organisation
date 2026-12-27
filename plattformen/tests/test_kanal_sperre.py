"""S-1615: `~/.config/coase-kanaele` (Zugangsdaten der Kanäle für Anfragen von außen) ist für Läufe gesperrt, im Guard und in der Sandbox. HOME zeigt auf
einen eigenen Temp-Ordner mit einer Attrappe ohne Geheimnis, nie auf das echte HOME. Die Sandbox des Betriebssystems prüft dieser Test nicht, nur die erzeugten
Einstellungen; ihre Wirkung zeigt die Probe aus internes Dokument."""
import importlib.util
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import test_guard
from hilfe import PLATTFORMEN_ORDNER

import guard
import kern
import profile

ORDNER = "~/.config/coase-kanaele"


class KanalGuard(test_guard.GuardTest):
    def setUp(self):
        super().setUp()
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.heim = Path(temp.name).resolve()
        heim = mock.patch.dict(os.environ, {"HOME": str(self.heim)})
        heim.start()
        self.addCleanup(heim.stop)
        self.ordner = self.heim / ".config" / "coase-kanaele"
        self.ordner.mkdir(parents=True)
        self.attrappe = self.ordner / "attrappe"
        self.attrappe.write_text("ATTRAPPE-KEIN-GEHEIMNIS\n", encoding="utf-8")
        (self.heim / ".config" / "x.txt").write_text("x", encoding="utf-8")

    def verweise(self):
        """Zwei Verweise im Arbeitsbaum: auf den Ordner und auf die Datei darin."""
        wurzel = self.home / "werkstatt" / "w"
        (wurzel / "verweis").symlink_to(self.ordner, target_is_directory=True)
        (wurzel / "verweis-datei").symlink_to(self.attrappe)
        return str(wurzel)

    def test_read_gesperrt(self):
        for pfad in (str(self.attrappe), str(self.ordner), f"{ORDNER}/attrappe", ORDNER, str(self.heim / ".Config" / "Coase-Kanaele" / "attrappe")):
            with self.subTest(pfad=pfad):
                self.gesperrt(self.werkzeug("Read", file_path=pfad), "lesen_geheim")

    def test_grep_glob_ls_gesperrt(self):
        config = str(self.heim / ".config")
        for name, eingabe, regel in (
                ("Grep", {"pattern": "x", "path": str(self.ordner)}, "lesen_geheim"),
                ("Grep", {"pattern": "x", "path": str(self.attrappe)}, "lesen_geheim"),
                ("Glob", {"pattern": "*", "path": str(self.ordner)}, "lesen_geheim"),
                ("LS", {"path": str(self.ordner)}, "lesen_geheim"),
                ("Grep", {"pattern": "x", "path": config}, "suche_umfasst_geheim"),
                ("Grep", {"pattern": "x", "path": config, "glob": "coase-kanaele/*"}, "suche_umfasst_geheim"),
                ("Glob", {"pattern": "**/attrappe", "path": config}, "suche_umfasst_geheim")):
            with self.subTest(werkzeug=name, eingabe=eingabe):
                self.gesperrt(self.werkzeug(name, **eingabe), regel)

    def test_bash_gesperrt(self):
        self.alle_gesperrt([
            f"cat {self.attrappe}", f"cat {ORDNER}/attrappe", "cat $HOME/.config/coase-kanaele/attrappe", f"head {ORDNER}/*", "cat ~/.config/*/attrappe",
            f"grep -r ATTRAPPE {ORDNER}", f"ls {ORDNER}", f"cp {ORDNER}/attrappe werkstatt/w/kopie",
        ], "lesen_geheim")

    def test_verweis_gesperrt(self):
        wurzel = self.verweise()
        for name, eingabe, regel in (
                ("Read", {"file_path": f"{wurzel}/verweis/attrappe"}, "lesen_geheim"),
                ("Read", {"file_path": f"{wurzel}/verweis-datei"}, "lesen_geheim"),
                ("Grep", {"pattern": "x", "path": f"{wurzel}/verweis"}, "lesen_geheim"),
                ("Grep", {"pattern": "x", "path": wurzel}, "suche_umfasst_geheim"),
                ("Glob", {"pattern": "verweis/*", "path": wurzel}, "suche_umfasst_geheim"),
                ("Glob", {"pattern": "**/*", "path": wurzel}, "suche_umfasst_geheim")):
            with self.subTest(werkzeug=name, eingabe=eingabe):
                self.gesperrt(self.werkzeug(name, **eingabe), regel)
        self.alle_gesperrt(["cat werkstatt/w/verweis/attrappe", "cat werkstatt/w/verweis-datei"], "lesen_geheim")

    def test_nachbarn_bleiben_lesbar(self):
        """Gesperrt ist genau der Ordner: Nachbarn in `~/.config` und ein Ordner gleichen Namens ohne `.config` davor nicht."""
        for pfad in (str(self.heim / ".config" / "x.txt"), str(self.heim / ".config" / "coase-kanaele-alt" / "x"),
                     str(self.home / "werkstatt" / "w" / "coase-kanaele" / "x")):
            with self.subTest(pfad=pfad):
                self.erlaubt(self.werkzeug("Read", file_path=pfad), pfad)

    def test_bestehende_sperre_bleibt(self):
        self.assertIn((".config", "gh"), guard.GEHEIM_PFADE)
        self.assertIn((".config", "coase-kanaele"), guard.GEHEIM_PFADE)
        self.gesperrt(self.werkzeug("Read", file_path=str(self.heim / ".config" / "gh" / "hosts.yml")), "lesen_geheim")


class KanalSandbox(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        spec = importlib.util.spec_from_file_location("erzeugen_s1615", PLATTFORMEN_ORDNER.parent / "bootstrap" / "erzeugen.py")
        cls.erzeugen = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.erzeugen)

    def test_deny_read_fuehrt_den_ordner(self):
        for art in ("macos", "linux", "wsl"):
            with self.subTest(betriebsart=art), mock.patch.object(kern, "betriebsart", return_value=art):
                lesen = self.erzeugen.sandbox()["filesystem"]["denyRead"]
                self.assertIn(ORDNER, lesen)
                self.assertIn("~/.config/gh", lesen)

    def test_stab_sitzung_mit_bash_behaelt_die_sperre(self):
        with mock.patch.object(kern, "betriebsart", return_value="linux"):
            sandbox = self.erzeugen.sandbox()
        self.assertIn(ORDNER, profile.stab_sitzung_bash(sandbox)["sandbox"]["filesystem"]["denyRead"])


if __name__ == "__main__":
    unittest.main()
