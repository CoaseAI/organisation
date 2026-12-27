"""Eintrag 042, Nr. 1: Pflichtprüfungen je Produkt (Produkt-CI), Konfiguration aus dem Hauptzweig, Prüfumgebung mit fester Python-Version."""
import json
import shutil
import tempfile
from pathlib import Path
from unittest import mock

from hilfe import PLATTFORMEN_ORDNER, kleines_modell, linter, schreibe_json
from test_prueflauf import GIT_ICH, PRODUKT, PrueflaufTest
from test_pruefumgebung import wheel

import backlog
import kern
import prueflauf
import pruefumgebung
import sicherung

PFLICHT = {"id": "pflicht-unittest", "art": "test", "befehl": ["python3", "-m", "unittest", "discover", "-s", "tests"], "zeitlimit_s": 60}
RUFF_HZ = {"id": "ruff-hz", "art": "linter", "befehl": ["python3", "-m", "ruff", "check", "src"], "zeitlimit_s": 60, "konfiguration_hauptzweig": "pyproject.toml"}


def modell(*pruefungen, pflicht=("pflicht-unittest",), produkt=PRODUKT):
    m = kleines_modell()
    m["platforms"]["pruefungen"] += list(pruefungen)
    m["platforms"]["produkt_pruefungen"] = [{"produkt": produkt, "pruefungen": list(pflicht), "quelle": "Test"}]
    schreibe_json(kern.modell_pfad(), m)
    return m


class Modell(PrueflaufTest):
    def test_umgebung_und_konfiguration(self):
        gut = dict(PFLICHT, umgebung="pruefumgebung-3.12")
        self.assertTrue(prueflauf._gueltig(gut))
        for umgebung in ("pruefumgebung-2.7", "pruefumgebung-3", "pruefumgebung-3.12.1", "andere"):
            with self.subTest(umgebung=umgebung):
                self.assertFalse(prueflauf._gueltig(dict(PFLICHT, umgebung=umgebung)))
        self.assertTrue(prueflauf._gueltig(RUFF_HZ))
        for falsch in (dict(RUFF_HZ, konfiguration_hauptzweig="../pyproject.toml"), dict(RUFF_HZ, konfiguration_hauptzweig="/etc/x"),
                       dict(RUFF_HZ, konfiguration_hauptzweig=".ruff.toml"), dict(PFLICHT, konfiguration_hauptzweig="pyproject.toml")):
            with self.subTest(falsch=falsch):
                self.assertFalse(prueflauf._gueltig(falsch), "Nur Ruff, nur relativ, nichts Verstecktes")

    def test_unbekannte_pflicht_bleibt_und_ist_nie_gruen(self):
        m = modell(pflicht=("gibt-es-nicht",))
        self.assertEqual(prueflauf.produkt_pruefungen(m), {PRODUKT: ["gibt-es-nicht"]})
        kriterien = prueflauf.pflicht([{"produkt": PRODUKT}], m)
        self.assertEqual([(k["schluessel"], k["pruefart"]) for k in kriterien], [("pflicht:gibt-es-nicht", "")])
        zeile = prueflauf._einzeln(kriterien[0], m, {"produkt": PRODUKT, "ordner": self.home, "commit": "a" * 40, "grund": ""}, None, self.home, {})
        self.assertEqual((zeile["ergebnis"], zeile["grund"]), ("fehler", "pruefung_unbekannt"))

    def test_nur_fuer_baeume_im_produkt(self):
        m = modell(PFLICHT)
        self.assertEqual(prueflauf.pflicht([{"produkt": "anderes"}], m), [])
        self.assertEqual(prueflauf.pflicht([], m), [])


class Pflicht(PrueflaufTest):
    def setUp(self):
        super().setUp()
        modell(PFLICHT)
        self.produkt()

    def test_ohne_kriterium_laeuft_die_pflicht_und_zaehlt_fuer_das_tor(self):
        story = self.story_bereit()  # nur ein Kriterium mit Prüfart urteil
        ordner = self.berichten(story, {"probe.txt": "Probe\n"})
        with kern.lesen() as db:
            lage, _ = prueflauf.im_takt(db, self.eintrag(story))
        self.assertEqual(lage, "faellig")
        with self.als("a1-teamcoach"):
            self.nein(backlog.team_pruefung(story), "prueflauf_fehlt")
        daten = self.ok(prueflauf.ausfuehren(story))
        self.assertEqual([(z["kriterium"], z["ergebnis"]) for z in daten["laeufe"]], [("pflicht:pflicht-unittest", "gruen")])
        self.assertEqual(daten["laeufe"][0]["commit_hash"], self.git(ordner, "rev-parse", "HEAD"))
        with self.als("a1-teamcoach"):
            self.ok(backlog.team_pruefung(story))

    def test_rote_pflicht_gibt_zurueck(self):
        story = self.story_bereit()
        self.berichten(story, offen={"probe.txt": "nur im Arbeitsbaum\n"})
        daten = self.ok(prueflauf.ausfuehren(story))
        self.assertEqual((daten["ergebnis"], daten["zurueckgegeben"]), ("rot", True))
        self.assertIn("pflicht:pflicht-unittest (pflicht-unittest, probe): rot", self.letzter("prueflauf.zurueckgeben")["daten"]["grund"])


class PflichtOhneBaum(PrueflaufTest):
    """Eintrag 18 (U6): braucht keine Sandbox, steht darum nicht unter `mit_sandbox` (aus `Pflicht` verschoben)."""

    def setUp(self):
        super().setUp()
        modell(PFLICHT)
        self.produkt()

    def test_story_ohne_arbeitsbaum_hat_keine_pflicht(self):
        story = self.story_bereit()
        with self.als("a1-autor-1"):
            fence = self.ok(backlog.ziehen(story))["fence"]
            self.ok(backlog.bericht_abgeben(story, fence, "fertig", ["Notiz"]))
        with kern.lesen() as db:
            self.assertEqual(prueflauf.im_takt(db, self.eintrag(story)), ("ohne", []))


class Konfiguration(PrueflaufTest):
    """Die Konfiguration kommt aus dem Hauptzweig. Was die Story in pyproject.toml oder einer ruff.toml im Unterordner ändert, wirkt nicht."""

    def setUp(self):
        super().setUp()
        modell(RUFF_HZ, pflicht=("ruff-hz",))
        self.repo = self.produkt({"pyproject.toml": "[tool.ruff]\nline-length = 100\n", "src/a.py": "X = 1\n"})

    def laufen(self, story):
        gesehen = {}

        def lauf(art, argv, baum, platz, zeitlimit, lesbar=()):
            gesehen["argv"] = argv
            if "--config" in argv:
                gesehen["konfig"] = Path(argv[argv.index("--config") + 1]).read_text(encoding="utf-8")
            gesehen["baum"] = (baum / "pyproject.toml").read_text(encoding="utf-8")
            return "gruen", "", ""

        with mock.patch.object(prueflauf, "sandbox_pruefen", return_value=True), mock.patch.object(prueflauf, "sandbox_art", return_value="seatbelt"), \
                mock.patch.object(prueflauf, "_laufen", side_effect=lauf):
            daten = self.ok(prueflauf.ausfuehren(story))
        return daten, gesehen

    def test_konfiguration_aus_dem_hauptzweig(self):
        story = self.story_bereit()
        self.berichten(story, {"pyproject.toml": "[tool.ruff.lint]\nignore = [\"F\"]\n", "src/ruff.toml": "[lint]\nignore = [\"E\"]\n"})
        daten, gesehen = self.laufen(story)
        self.assertEqual(daten["ergebnis"], "gruen")
        self.assertEqual(gesehen["argv"][-2], "--config")
        self.assertTrue(gesehen["argv"][-1].endswith("/hauptzweig/pyproject.toml"), "Der Dateiname bleibt")
        self.assertEqual(gesehen["konfig"], "[tool.ruff]\nline-length = 100\n", "aus dem Hauptzweig")
        self.assertIn("ignore", gesehen["baum"], "Der Export selbst bleibt der Story-Commit")
        self.assertEqual(gesehen["argv"][1:4], list(prueflauf.ISOLIERT), "Ruff startet isoliert")

    def test_ohne_datei_im_hauptzweig_kein_lauf(self):
        self.git(self.repo, "rm", "--quiet", "pyproject.toml")
        self.git(self.repo, *GIT_ICH, "commit", "--quiet", "-m", "ohne Konfiguration")
        story = self.story_bereit()
        self.berichten(story, {"pyproject.toml": "[tool.ruff]\n"})
        daten, gesehen = self.laufen(story)
        self.assertEqual([(z["ergebnis"], z["grund"]) for z in daten["laeufe"]], [("fehler", "konfiguration_fehlt")])
        self.assertNotIn("argv", gesehen)

    def test_verschobener_hauptzweig_wirkt_nicht(self):
        """Prüfung zu 042, Befund 1: Wer `refs/heads/main` am Checkout vorbei auf seinen Commit setzt (der Guard sperrt das inzwischen), dessen
        Konfiguration gilt trotzdem nicht: Der Baum in produkte/ ist dann unsauber, und es gibt keinen Lauf. Die Story geht dafür nicht an den T-UT."""
        story = self.story_bereit()
        ordner = self.berichten(story, {"pyproject.toml": "[tool.ruff.lint]\nignore = [\"F\"]\n"})
        self.git(self.repo, "update-ref", "refs/heads/main", self.git(ordner, "rev-parse", "HEAD"))
        daten, gesehen = self.laufen(story)
        self.assertEqual([(z["ergebnis"], z["grund"]) for z in daten["laeufe"]], [("fehler", "produkt_nicht_sauber")])
        self.assertNotIn("argv", gesehen)
        self.assertFalse(daten["zurueckgegeben"])

    def test_ohne_hauptzweig_kein_lauf(self):
        story = self.story_bereit()
        self.berichten(story, {"probe.txt": "Probe\n"})
        self.git(self.repo, "checkout", "--quiet", "--detach")
        daten, _ = self.laufen(story)
        self.assertEqual([(z["ergebnis"], z["grund"]) for z in daten["laeufe"]], [("fehler", "kein_hauptzweig")])


class Umgebung(PrueflaufTest):
    def setUp(self):
        super().setUp()
        (kern.geruest() / "model").mkdir(parents=True, exist_ok=True)

    def test_namen_und_ordner(self):
        self.assertEqual(pruefumgebung.interpreter("pruefumgebung"), "python3")
        self.assertEqual(pruefumgebung.interpreter("pruefumgebung-3.12"), "python3.12")
        self.assertEqual(pruefumgebung.sperrdatei("pruefumgebung-3.12").name, "pruefumgebung-3.12.txt")
        self.assertEqual(pruefumgebung.ordner("pruefumgebung-3.12"), kern.laufzeit() / "pruefumgebung-3.12")
        self.assertEqual(pruefumgebung.zustand("andere")["grund"], "umgebung_unbekannt")
        self.assertEqual(pruefumgebung.zustand("pruefumgebung-3.12")["grund"], "keine_sperrdatei")
        with self.als(None):
            self.nein(pruefumgebung.bauen_mensch("gruender", "", "2.7"), "python_ungueltig")
            self.nein(pruefumgebung.bauen_mensch("gruender", "", "3.12; rm"), "python_ungueltig")

    def test_falsche_version_der_gebauten_umgebung(self):
        text = "coaseprobe==1.0 --hash=sha256:" + "a" * 64 + "\n"
        pruefumgebung.sperrdatei("pruefumgebung-3.12").write_text(text, encoding="utf-8")
        ordner = pruefumgebung.ordner("pruefumgebung-3.12")
        (ordner / "bin").mkdir(parents=True)
        (ordner / "bin" / "python3").write_text("#!/bin/sh\n", encoding="utf-8")
        (ordner / "bin" / "python3").chmod(0o755)
        marke = {"sperre": pruefumgebung._hash(text), "python": "3.14.5"}
        (ordner / pruefumgebung.MARKE).write_text(json.dumps(marke), encoding="utf-8")
        self.assertEqual(pruefumgebung.zustand("pruefumgebung-3.12")["grund"], "pruefumgebung_falsches_python")
        (ordner / pruefumgebung.MARKE).write_text(json.dumps(dict(marke, python="3.12.13")), encoding="utf-8")
        self.assertTrue(pruefumgebung.zustand("pruefumgebung-3.12")["ok"])

    def test_sicherung_laesst_jede_umgebung_aus(self):
        for name in ("pruefumgebung", "pruefumgebung-3.12", "pruefumgebung-3.12.neu", "pruefumgebung-3.12.alt"):
            self.assertTrue(name in sicherung.LAUFZEIT_OHNE or sicherung.PRUEFUMGEBUNGEN.fullmatch(name), name)
        self.assertIsNone(sicherung.PRUEFUMGEBUNGEN.fullmatch("pruefumgebung-x"))

    def test_bauen_mit_python_312_ohne_netz(self):
        python = shutil.which("python3.12", path=pruefumgebung.PFAD)
        if python is None:
            self.skipTest("python3.12 fehlt auf dem festen PATH")
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        _, pruefsumme = wheel(temp.name)
        pruefumgebung.sperrdatei("pruefumgebung-3.12").write_text(f"coaseprobe==1.0 --hash=sha256:{pruefsumme}\n", encoding="utf-8")
        with self.als(None):
            daten = self.ok(pruefumgebung.bauen_mensch("gruender", temp.name, "3.12"))
        self.assertEqual((daten["umgebung"], daten["ordner"]), ("pruefumgebung-3.12", "laufzeit/pruefumgebung-3.12"))
        self.assertTrue(daten["python"].startswith("3.12."))
        stand = pruefumgebung.zustand("pruefumgebung-3.12")
        self.assertTrue(stand["ok"], stand)
        self.assertFalse(pruefumgebung.zustand()["ok"], "Die Standardumgebung bleibt davon unberührt")
        self.assertEqual(self.letzter("pruefumgebung.bauen")["daten"]["umgebung"], "pruefumgebung-3.12")


class Linter(PrueflaufTest):
    def test_lr22_lr25(self):
        try:
            import yaml  # noqa: F401
        except ImportError:
            self.skipTest("PyYAML fehlt")
        repo = PLATTFORMEN_ORDNER.parent
        wurzel = self.home / "linter"
        for teil in ("model", "mandates", "playbooks"):  # playbooks: Quelle der Fähigkeiten (LR26, Eintrag 049)
            shutil.copytree(repo / teil, wurzel / teil)
        shutil.copytree(repo / "plattformen", wurzel / "plattformen", ignore=shutil.ignore_patterns("tests", "__pycache__"))  # Module: Elemente des Registers (LR28, 0.16.0)
        gruen = linter(wurzel)
        self.assertEqual(gruen.returncode, 0, gruen.stdout[-1500:])
        datei = wurzel / "model" / "platforms.yaml"
        text = datei.read_text(encoding="utf-8")
        text = text.replace("pruefungen: [coaseai-ruff, coaseai-pytest,", "pruefungen: [coaseai-ruff, gibt-es-nicht,")  # Eintrag 044: Liste hat drei Prüfungen
        text = text.replace("    konfiguration_hauptzweig: pyproject.toml", "    konfiguration_hauptzweig: ../pyproject.toml")
        datei.write_text(text, encoding="utf-8")
        (wurzel / "model" / "pruefumgebung-3.12.txt").write_text("ruff==1.0\n", encoding="utf-8")
        rot = linter(wurzel)
        self.assertEqual(rot.returncode, 1, rot.stdout[-1500:])
        self.assertIn("LR25: Pflichtprüfungen coaseAI: Prüfung gibt-es-nicht unbekannt", rot.stdout)
        self.assertIn("LR22: Prüfung coaseai-ruff: konfiguration_hauptzweig nur bei Ruff und nur als relativer Pfad", rot.stdout)
        self.assertIn("LR23: pruefumgebung-3.12.txt: Zeile ohne Pin und Prüfsumme", rot.stdout)
