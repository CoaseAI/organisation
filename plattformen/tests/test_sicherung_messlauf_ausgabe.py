"""S-1358 (OPL-374, ADR 156): Ausgaben der Messläufe stehen bereinigt in `messlaeufe.ausgabe` (k1); Altbestand nur mit absoluter_pfad in genau dieser Spalte
bricht die Sicherung nicht ab und steht mit ML-Kennung im Manifest, alles andere verweigert weiter (k2)."""
import json
import os
import sqlite3
import tarfile
import tempfile
from pathlib import Path
from unittest import mock

import test_messpacht as pacht  # als Modul: sonst liefen seine Testfälle hier noch einmal
from test_launcher import LauferTest
from test_sicherung_junit_pfad import SECRET_BEISPIEL, _repo

import kern
import messlauf
import sicherung

PFAD = "/home/" + "niemand/projekt/tests/beispiel.py"
MIT_PFAD = f"FAIL: test_x\n  Beispiel {PFAD}\n" + pacht.AUSGABE
MIT_SECRET = "FAIL: test_y\n  Schlüssel " + SECRET_BEISPIEL + "\n" + pacht.AUSGABE


class AusgabeBereinigt(pacht.FernAufbau):
    def setUp(self):
        super().setUp()
        p = mock.patch.object(kern, "betriebsart", return_value="macos")
        p.start()
        self.addCleanup(p.stop)

    def pruefen(self, roh):
        zeile = next(z for z in self.zeilen() if z["id"] == "ML-901")
        self.assertTrue(zeile["ausgabe"], zeile["grund"])
        self.assertEqual(sicherung.scan(zeile["ausgabe"].encode("utf-8")), [])
        self.assertIn("<pfad>" if PFAD in roh else "<entfernt>", zeile["ausgabe"])
        for datei in (kern.laufzeit() / "messlauf_junit" / "ML-901.xml", kern.laufzeit() / "detail" / "messlauf" / "ML-901.txt"):
            if datei.is_file():
                self.assertEqual(sicherung.scan(datei.read_bytes()), [], datei.name)

    def fernlauf(self, roh):
        self.ausgabe = roh
        messlauf.ausfuehren("ML-901")
        self.assertEqual(len(self.fernlaeufe), 1)
        self.pruefen(roh)

    def containerlauf(self, roh):
        kern.konfiguration_setzen(messlauf_fernvergabe=False)
        antwort = {"ergebnis": "gruen", "grund": "", "ausgabe": roh, "image_digest": self.digest, "dauer_ms": 1, "befund": {}}
        aufrufe = []
        with mock.patch.object(messlauf, "container_gewaehlt", lambda *a, **k: True), \
                mock.patch.object(messlauf, "container_messen", lambda *a: aufrufe.append(a) or antwort):
            messlauf.ausfuehren("ML-901")
        self.assertEqual(len(aufrufe), 1)
        self.pruefen(roh)

    def test_s1358_fernausgabe_mit_pfad(self):
        self.fernlauf(MIT_PFAD)

    def test_s1358_fernausgabe_mit_secret(self):
        self.fernlauf(MIT_SECRET)

    def test_s1358_containerausgabe_mit_pfad(self):
        self.containerlauf(MIT_PFAD)

    def test_s1358_containerausgabe_mit_secret(self):
        self.containerlauf(MIT_SECRET)


class Altbestand(LauferTest):
    def setUp(self):
        super().setUp()
        patcher = mock.patch.dict(os.environ, {"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_SYSTEM": os.devnull})
        patcher.start()
        self.addCleanup(patcher.stop)
        _repo(self.home / "geruest", "README.md", "Inhalt\n")
        _repo(self.home / "produkte" / "coaseAI", "code.py", "print(1)\n")
        self.budget()

    def lauf(self, kennung, ausgabe="", grund=""):
        with kern.transaktion() as db:
            db.execute("INSERT INTO messlaeufe (id, produkt, story, runde, team, commit_hash, pruefung, zustand, grund, angefordert_von, angefordert, ausgabe) "
                       "VALUES (?, 'organisation', 'S-1', 1, 'O1', ?, 'org-bootstrap', 'rot', ?, 'a1-ut', ?, ?)",
                       (kennung, "a" * 40, grund, kern.jetzt_iso(), ausgabe))

    def zeilen(self):
        with kern.lesen() as db:
            return [tuple(z) for z in db.execute("SELECT id, grund, ausgabe FROM messlaeufe ORDER BY id")]

    def archive(self):
        return sorted(p.name for p in (self.home / "sicherung").glob("firma-*.tar.gz")) if (self.home / "sicherung").exists() else []

    def verweigert(self):
        antwort = self.nein(sicherung.sichern(), "scan_treffer")
        self.assertEqual(self.archive(), [])
        self.assertNotIn(SECRET_BEISPIEL, json.dumps(antwort))
        self.assertNotIn(PFAD, json.dumps(antwort))
        self.assertIn("laufzeit/firma.sqlite", [t["datei"] for t in antwort["daten"]["treffer"]])

    def test_s1358_altbestand_nur_pfad_geht_durch_und_steht_im_manifest(self):
        self.lauf("ML-7947", MIT_PFAD)
        self.lauf("ML-7936", MIT_PFAD)
        self.lauf("ML-8000", pacht.AUSGABE)
        vorher = self.zeilen()
        daten = self.ok(sicherung.sichern())
        self.assertEqual(self.zeilen(), vorher)
        with tarfile.open(self.home / daten["archiv"]) as tar, tempfile.TemporaryDirectory() as ordner:
            manifest = json.loads(tar.extractfile("manifest.json").read())
            self.assertEqual(manifest["pfad_messlaeufe"], ["ML-7936", "ML-7947"])
            kopie = Path(ordner) / "firma.sqlite"
            kopie.write_bytes(tar.extractfile("laufzeit/firma.sqlite").read())
            db = sqlite3.connect(kopie)
            try:
                self.assertEqual(db.execute("SELECT id, grund, ausgabe FROM messlaeufe ORDER BY id").fetchall(), vorher)
            finally:
                db.close()
            self.assertEqual([n for n in tar.getnames() if ".bau-" in n], [])

    def test_s1358_secret_in_ausgabe_verweigert(self):
        self.lauf("ML-1", MIT_PFAD)
        self.lauf("ML-2", MIT_SECRET)
        self.verweigert()

    def test_s1358_secret_neben_pfad_in_derselben_zeile_verweigert(self):
        self.lauf("ML-1", MIT_PFAD + MIT_SECRET)
        self.verweigert()

    def test_s1358_pfad_in_anderer_spalte_verweigert(self):
        self.lauf("ML-1", MIT_PFAD)
        self.lauf("ML-2", grund=PFAD)
        self.verweigert()

    def test_s1358_pfad_in_anderer_spalte_derselben_zeile_verweigert(self):
        self.lauf("ML-1", MIT_PFAD, grund=PFAD)
        self.verweigert()

    def test_s1358_pfad_in_anderer_tabelle_verweigert(self):
        self.lauf("ML-1", MIT_PFAD)
        with kern.transaktion() as db:
            db.execute("INSERT INTO messrechner_sperren (rechner, messlauf, gegen, gesperrt) VALUES (?, 'ML-1', 'ML-2', 'jetzt')", (PFAD,))
        self.verweigert()

    def test_s1358_fremde_kennung_wird_nicht_ausgenommen(self):
        self.lauf("fremd-1", MIT_PFAD)
        self.verweigert()
