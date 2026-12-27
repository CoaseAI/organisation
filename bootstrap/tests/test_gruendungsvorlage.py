"""Gründungsvorlage templates/gruendung (S-84): Aus der Vorlage entsteht in einer Kopie des Repos eine Einheit mit einem Team; der Modell-Linter bleibt grün.
Negativfälle: eine kaputte Vorlage macht den Linter rot. Das Repo selbst wird nie verändert, alles geschieht in einer Kopie im Temp-Ordner. Kein Netz."""
import contextlib
import importlib.util
import io
import json
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

import yaml

from bootstrap_hilfe import REPO

VORLAGE = REPO / "templates" / "gruendung"
LINTER = REPO / "operator" / "uebergabe" / "linter" / "lint_model.py"
PLATZHALTER = re.compile(r"@@[A-Z_]+@@")


def _beschreibung(vorlage):
    return json.loads((vorlage / "gruendung.json").read_text(encoding="utf-8"))


def gruenden(vorlage, ziel, einheit, team):
    """Füllt die Platzhalter und schreibt die Dateien der Vorlage nach `ziel/model/...`. Gibt die geschriebenen Pfade zurück."""
    werte = {"@@EINHEIT@@": einheit, "@@TEAM@@": team, "@@EINHEIT_KLEIN@@": einheit.lower(), "@@TEAM_KLEIN@@": team.lower()}

    def fuellen(text):
        for platzhalter, wert in werte.items():
            text = text.replace(platzhalter, wert)
        return text

    geschrieben = []
    for quelle, zielpfad in _beschreibung(vorlage)["dateien"].items():
        datei = vorlage / quelle
        if not datei.exists():
            continue
        pfad = ziel / fuellen(zielpfad)
        pfad.parent.mkdir(parents=True, exist_ok=True)
        pfad.write_text(fuellen(datei.read_text(encoding="utf-8")), encoding="utf-8")
        geschrieben.append(pfad)
    return geschrieben


def linter(wurzel):
    """S-683: im Prozess, Ergebnis wie beim Befehl. Den Aufruf als Befehl prüft org-modell (test_lint_model.py, Hauptschutz)."""
    angabe = importlib.util.spec_from_file_location("lint_model_im_test", LINTER)
    modul = importlib.util.module_from_spec(angabe)
    angabe.loader.exec_module(modul)
    aus, fehler = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(aus), contextlib.redirect_stderr(fehler):
        code = modul.main([str(wurzel)])
    return subprocess.CompletedProcess([str(wurzel)], code, aus.getvalue(), fehler.getvalue())


class GruendungsvorlageTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory(prefix="gruendung-test-")
        cls.addClassCleanup(cls.temp.cleanup)
        cls.basis = Path(cls.temp.name).resolve() / "basis"
        shutil.copytree(REPO, cls.basis, ignore=shutil.ignore_patterns(".git", "__pycache__", "_lokal", "input", ".DS_Store"))

    def kopie(self):
        ziel = Path(self.temp.name).resolve() / f"kopie-{self.id().rsplit('.', 1)[-1]}"
        shutil.copytree(self.basis, ziel)
        return ziel

    def test_basis_ist_gruen(self):
        fertig = linter(self.basis)
        self.assertEqual(fertig.returncode, 0, fertig.stdout[-2000:] + fertig.stderr[-1000:])

    def test_vorlage_ist_vollstaendig(self):
        beschreibung = _beschreibung(VORLAGE)
        vorhanden = {p.name for p in VORLAGE.glob("*.yaml")}
        self.assertEqual(vorhanden, set(beschreibung["dateien"]), "jede Vorlagendatei hat ein Ziel und umgekehrt")
        for name in vorhanden:
            text = (VORLAGE / name).read_text(encoding="utf-8")
            self.assertTrue(set(PLATZHALTER.findall(text)) <= set(beschreibung["platzhalter"]), name)

    def test_gruendung_einheit_mit_team_haelt_das_modell_gueltig(self):
        ziel = self.kopie()
        geschrieben = gruenden(VORLAGE, ziel, "X", "X1")
        self.assertEqual(len(geschrieben), 7)
        for pfad in geschrieben:
            self.assertEqual(PLATZHALTER.findall(pfad.read_text(encoding="utf-8")), [], pfad.name)
            self.assertIsInstance(yaml.safe_load(pfad.read_text(encoding="utf-8")), dict, pfad.name)
        einheit = yaml.safe_load((ziel / "model" / "units" / "X.yaml").read_text(encoding="utf-8"))
        team = yaml.safe_load((ziel / "model" / "teams" / "X1.yaml").read_text(encoding="utf-8"))
        self.assertEqual(einheit["teams"], ["X1"])
        self.assertEqual(team["unit"], "X")
        self.assertEqual(len(team["umsetzung"]), 1)
        fertig = linter(ziel)
        self.assertEqual(fertig.returncode, 0, fertig.stdout[-3000:] + fertig.stderr[-1000:])
        self.assertIn("Befunde: 0", fertig.stdout)
        # Das Repo selbst bleibt unberührt.
        self.assertFalse((REPO / "model" / "units" / "X.yaml").exists())

    def test_negativ_team_datei_fehlt_ist_rot(self):
        ziel = self.kopie()
        gruenden(VORLAGE, ziel, "X", "X1")
        (ziel / "model" / "teams" / "X1.yaml").unlink()
        fertig = linter(ziel)
        self.assertEqual(fertig.returncode, 1, fertig.stdout[-2000:])
        self.assertIn("Team X1 fehlt", fertig.stdout)

    def test_negativ_tandem_mit_gleichem_denkstil_ist_rot(self):
        ziel = self.kopie()
        gruenden(VORLAGE, ziel, "X", "X1")
        pfad = ziel / "model" / "agents" / "einheit-x-teamcoach.yaml"
        pfad.write_text(pfad.read_text(encoding="utf-8").replace("style: analysis", "style: result"), encoding="utf-8")
        fertig = linter(ziel)
        self.assertEqual(fertig.returncode, 1, fertig.stdout[-2000:])
        self.assertIn("gleichem Denkstil", fertig.stdout)

    def test_negativ_doppelte_identitaet_ist_rot(self):
        ziel = self.kopie()
        gruenden(VORLAGE, ziel, "X", "X1")
        pfad = ziel / "model" / "agents" / "x1-po.yaml"
        pfad.write_text(pfad.read_text(encoding="utf-8").replace("lokal:x1-po", "lokal:x1-teamcoach"), encoding="utf-8")
        fertig = linter(ziel)
        self.assertEqual(fertig.returncode, 1, fertig.stdout[-2000:])
        self.assertIn("Identität", fertig.stdout)


if __name__ == "__main__":
    unittest.main()
