"""S-830 (Release 0.19.20, PL-35): Version gleich CHANGELOG-Kopf, Blueprints gleich Version, Release-Skript sichert vor dem Setzen von rechner=main.

Checked by: S-830:k1."""
import hashlib
import json
import os
import re
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SKRIPT = REPO / "umzug" / "release.sh"
VERSION = "0.19.32"


def _lauf(*argumente):
    umgebung = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "PYTHON": sys.executable, "LC_ALL": "C"}
    return subprocess.run(["sh", str(SKRIPT), *argumente], capture_output=True, text=True, env=umgebung, timeout=60)


def _summe(pfad):
    return hashlib.sha256(Path(pfad).read_bytes()).hexdigest()


class VersionUndChangelog(unittest.TestCase):
    # Die beiden Fälle zum internen CHANGELOG.md laufen aus internes Dokument.
    def pruefe_version_gleich_changelog_kopf(self):
        org = (REPO / "model" / "organisation.yaml").read_text(encoding="utf-8")
        self.assertEqual(re.findall(r'(?m)^version: "([^"]*)"$', org), [VERSION])
        kopf = re.findall(r"(?m)^## org-v(\S+) ", (REPO / "CHANGELOG.md").read_text(encoding="utf-8"))[0]
        self.assertEqual(kopf, VERSION)

    def pruefe_changelog_nennt_jede_abgenommene_story_der_etappe_1(self):
        paket = (REPO / "CHANGELOG.md").read_text(encoding="utf-8")
        abschnitt = paket.split("## org-v0.19.20", 1)[1].split("\n## ", 1)[0]
        for story in ("S-803", "S-807", "S-811", "S-817", "S-818", "S-822", "S-823", "S-830"):
            with self.subTest(story=story):
                self.assertIn(story, abschnitt)

    def test_blueprints_tragen_die_version(self):
        for ordner in ("blueprint-v0.1", "blueprint-v0.2"):
            for datei in sorted((REPO / "templates" / ordner).glob("*.yaml")):
                text = datei.read_text(encoding="utf-8")
                with self.subTest(datei=str(datei.relative_to(REPO))):
                    self.assertNotIn("0.19.20", text)
                    for wert in re.findall(r'(?<![A-Za-z0-9_])version: "([^"]*)"', text):
                        self.assertEqual(wert, VERSION)


class ReleaseSkript(unittest.TestCase):
    def setUp(self):
        self._temp = tempfile.TemporaryDirectory()
        self.addCleanup(self._temp.cleanup)
        self.firma = Path(self._temp.name) / "firma"
        (self.firma / "laufzeit").mkdir(parents=True)
        self.konfig = self.firma / "laufzeit" / "konfiguration.json"

    def _konfig_schreiben(self, inhalt, modus=0o640):
        self.konfig.write_text(inhalt, encoding="utf-8")
        os.chmod(self.konfig, modus)

    def _sicherungen(self):
        ordner = self.firma / "sicherung" / "release-konfiguration"
        return sorted(ordner.glob("konfiguration-*.json")) if ordner.is_dir() else []

    def test_sichert_konfiguration_und_setzt_danach_rechner_main(self):
        original = json.dumps({"budget": 5, "schalter": {"a": True}}, indent=2) + "\n"
        self._konfig_schreiben(original)
        vorher = _summe(self.konfig)
        ergebnis = _lauf("--ziel", str(self.firma), "--rechner", "main")
        self.assertEqual(ergebnis.returncode, 0, ergebnis.stdout + ergebnis.stderr)
        kopien = self._sicherungen()
        self.assertEqual(len(kopien), 1)
        self.assertEqual(_summe(kopien[0]), vorher, "die Sicherung ist der Stand vor dem Setzen")
        self.assertEqual(kopien[0].read_text(encoding="utf-8"), original)
        neu = json.loads(self.konfig.read_text(encoding="utf-8"))
        self.assertEqual(neu, {"budget": 5, "schalter": {"a": True}, "rechner": "main"})
        self.assertEqual(stat.S_IMODE(self.konfig.stat().st_mode), 0o640)
        self.assertIn(vorher, ergebnis.stdout)
        self.assertEqual([p.name for p in self.konfig.parent.iterdir()], ["konfiguration.json"], "keine temporäre Datei bleibt")

    def test_eigener_sicherungsordner(self):
        self._konfig_schreiben("{}\n")
        ziel = Path(self._temp.name) / "woanders"
        ergebnis = _lauf("--ziel", str(self.firma), "--rechner", "main", "--sicherung", str(ziel))
        self.assertEqual(ergebnis.returncode, 0, ergebnis.stdout + ergebnis.stderr)
        self.assertEqual(len(list(ziel.glob("konfiguration-*.json"))), 1)

    def test_negativ_sicherung_scheitert_konfiguration_bleibt(self):
        original = '{"budget": 5}\n'
        self._konfig_schreiben(original)
        blockiert = Path(self._temp.name) / "datei_statt_ordner"
        blockiert.write_text("x", encoding="utf-8")
        ergebnis = _lauf("--ziel", str(self.firma), "--rechner", "main", "--sicherung", str(blockiert))
        self.assertEqual(ergebnis.returncode, 1)
        self.assertIn("REFUSED sicherung_nicht_anlegbar", ergebnis.stderr)
        self.assertEqual(self.konfig.read_text(encoding="utf-8"), original, "ohne Sicherung kein Setzen")

    def test_negativ_kaputte_konfiguration(self):
        for inhalt in ("{kaputt", "[1, 2]\n"):
            with self.subTest(inhalt=inhalt):
                self._konfig_schreiben(inhalt)
                ergebnis = _lauf("--ziel", str(self.firma), "--rechner", "main")
                self.assertEqual(ergebnis.returncode, 1)
                self.assertIn("REFUSED konfiguration_ungueltig", ergebnis.stderr)
                self.assertEqual(self.konfig.read_text(encoding="utf-8"), inhalt)
                self.assertEqual(self._sicherungen(), [], "nichts gesichert, nichts geändert")

    def test_negativ_konfiguration_fehlt(self):
        ergebnis = _lauf("--ziel", str(self.firma), "--rechner", "main")
        self.assertEqual(ergebnis.returncode, 1)
        self.assertIn("REFUSED konfiguration_fehlt", ergebnis.stderr)
        self.assertFalse(self.konfig.exists(), "das Skript legt keine Konfiguration an")

    def test_negativ_rechner_ungueltig_oder_fehlt(self):
        self._konfig_schreiben("{}\n")
        for argumente, grund in ((("--rechner", "ma in"), "rechner_ungueltig"), (("--rechner", "-x"), "rechner_ungueltig"), ((), "rechner_fehlt")):
            with self.subTest(argumente=argumente):
                ergebnis = _lauf("--ziel", str(self.firma), *argumente)
                self.assertEqual(ergebnis.returncode, 1)
                self.assertIn(f"REFUSED {grund}", ergebnis.stderr)
                self.assertEqual(self.konfig.read_text(encoding="utf-8"), "{}\n")

    def test_zweiter_lauf_sichert_wieder_und_bleibt_main(self):
        self._konfig_schreiben("{}\n")
        for _ in range(2):
            ergebnis = _lauf("--ziel", str(self.firma), "--rechner", "main")
            self.assertEqual(ergebnis.returncode, 0, ergebnis.stdout + ergebnis.stderr)
        self.assertEqual(json.loads(self.konfig.read_text(encoding="utf-8")), {"rechner": "main"})
        self.assertEqual(len(self._sicherungen()), 2, "jeder Lauf sichert den Stand davor")

    def test_unbekanntes_argument(self):
        ergebnis = _lauf("--ziel", str(self.firma), "--rechner", "main", "--anders", "x")
        self.assertEqual(ergebnis.returncode, 1)
        self.assertIn("REFUSED argument_unbekannt", ergebnis.stderr)


if __name__ == "__main__":
    unittest.main()
