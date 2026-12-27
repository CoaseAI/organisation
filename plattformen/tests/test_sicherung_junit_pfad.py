"""S-1250 (OPL-275): Altbestand laufzeit/messlauf_junit/ML-*.xml mit dem Pfad der Prüfumgebung, Sicherung ohne scan_treffer; Secret und andere Pfade bleiben verweigert."""
import json
import os
import subprocess
import tarfile
from unittest import mock

from test_launcher import LauferTest

import kern
import sicherung

GIT_UMGEBUNG = {"GIT_AUTHOR_NAME": "Test", "GIT_AUTHOR_EMAIL": "test@example.invalid", "GIT_COMMITTER_NAME": "Test", "GIT_COMMITTER_EMAIL": "test@example.invalid", "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_SYSTEM": os.devnull}
SECRET_BEISPIEL = "ghp_" + "a1B2c3D4e5" * 3  # zusammengesetzt, damit die Quelle den Scan besteht
PRUEFPFAD = "/home/" + "firma/laufzeit/pruefumgebung/lib/python3/site-packages/x.py"


def _repo(ordner, datei, inhalt):
    ordner.mkdir(parents=True, exist_ok=True)
    umgebung = {**os.environ, **GIT_UMGEBUNG}
    subprocess.run(["git", "init", "-q", "-b", "main"], cwd=ordner, check=True, env=umgebung)
    (ordner / datei).write_text(inhalt, encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=ordner, check=True, env=umgebung)
    subprocess.run(["git", "commit", "-q", "-m", "erster"], cwd=ordner, check=True, env=umgebung)


class JunitPfadTest(LauferTest):
    def setUp(self):
        super().setUp()
        patcher = mock.patch.dict(os.environ, {"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_SYSTEM": os.devnull})
        patcher.start()
        self.addCleanup(patcher.stop)
        _repo(self.home / "geruest", "README.md", "Inhalt\n")
        _repo(self.home / "produkte" / "coaseAI", "code.py", "print(1)\n")
        self.budget()
        self.junit = kern.laufzeit() / "messlauf_junit"
        self.junit.mkdir(parents=True, exist_ok=True)

    def xml(self, name, inhalt):
        (self.junit / name).write_text(f'<testsuite><testcase file="{inhalt}"/></testsuite>\n', encoding="utf-8")

    def archive(self):
        return sorted(p.name for p in (self.home / "sicherung").glob("firma-*.tar.gz")) if (self.home / "sicherung").exists() else []

    def test_altbestand_mit_pruefumgebungspfad_geht_durch_und_steht_im_manifest(self):
        for n in (6446, 6447, 6873):
            self.xml(f"ML-{n}.xml", PRUEFPFAD)
        daten = self.ok(sicherung.sichern())
        with tarfile.open(self.home / daten["archiv"]) as tar:
            manifest = json.loads(tar.extractfile("manifest.json").read())
            self.assertEqual(manifest["pfad_dateien"], [f"laufzeit/messlauf_junit/ML-{n}.xml" for n in (6446, 6447, 6873)])
            # Die rohe XML bleibt unverändert (Prüfsumme S-532).
            roh = tar.extractfile("laufzeit/messlauf_junit/ML-6446.xml").read().decode("utf-8")
            self.assertIn(PRUEFPFAD, roh)

    def test_secret_in_ml_xml_wird_weiter_verweigert(self):
        self.xml("ML-6446.xml", PRUEFPFAD)
        self.xml("ML-6447.xml", SECRET_BEISPIEL)
        antwort = self.nein(sicherung.sichern(), "scan_treffer")
        self.assertEqual(self.archive(), [])
        self.assertEqual([t["datei"] for t in antwort["daten"]["treffer"]], ["laufzeit/messlauf_junit/ML-6447.xml"])
        self.assertNotIn(SECRET_BEISPIEL, json.dumps(antwort))

    def test_secret_und_pfad_in_derselben_ml_xml_wird_verweigert(self):
        self.xml("ML-6448.xml", PRUEFPFAD + " " + SECRET_BEISPIEL)
        self.nein(sicherung.sichern(), "scan_treffer")

    def test_pfad_ausserhalb_des_junit_ordners_wird_verweigert(self):
        faelle = [kern.laufzeit() / "w.xml", kern.laufzeit() / "messlauf_junit" / "andere.xml", kern.laufzeit() / "messlauf_junit" / "unter" / "ML-1.xml",
                  kern.laufzeit() / "sonst" / "ML-1.xml"]
        for datei in faelle:
            with self.subTest(datei=str(datei.relative_to(kern.laufzeit()))):
                datei.parent.mkdir(parents=True, exist_ok=True)
                datei.write_text(PRUEFPFAD, encoding="utf-8")
                self.nein(sicherung.sichern(), "scan_treffer")
                self.assertEqual(self.archive(), [])
                datei.unlink()
        self.ok(sicherung.sichern())
