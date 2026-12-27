"""Z-39 B-k6 (Etappe 7), zwei Teile.

Teil Pfadmuster (S-514, N-11): Jedes Pfadmuster eines Fachreviews trifft mindestens eine Datei, sonst ist es ein Befund LR24 des Modell-Linters.
Was der Linter nicht prüfen kann (Produkt ohne vorliegendes Repo, Teilkopie ohne Linter), nennt er als Hinweis, nie als erfüllt. Auf einer Kopie, nie auf dem Repo.
Fail-closed: Ohne PyYAML ist dieser Test rot, nicht übersprungen.

Teil S-537 (H-51, T-30): Nach dem Einarbeiten des Hauptzweigs durch den Takt gilt kein veralteter Prüfstand. Prüfläufe und
Pflicht-Reviews werden am Merge-Commit neu gerechnet; fehlt eines, verweigern Außenprüfung und Abnahme, und der Takt gibt zurück.

Der Dateiname liegt in test_[a-j]*.py (Suite org-plattform)."""
import contextlib
import io
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import yaml

import hilfe
from hilfe import PLATTFORMEN_ORDNER, kleines_modell, schreibe_json
import test_einarbeiten  # als Modul, damit dessen Testklassen hier nicht noch einmal laufen
import test_fachreview
from test_prueflauf import GIT_ICH, PRODUKT

import backlog  # nach hilfe: erst hilfe legt plattformen/ in den Suchpfad
import cli
import fachreview
import freigabe
import integration
import invarianten
import kern
import planung
import takt
import zustimmung

REPO = hilfe.PLATTFORMEN_ORDNER.parent
TEILE = ("model", "mandates", "playbooks", "plattformen", "bootstrap", "operator/uebergabe/linter")
LINTER = "operator/uebergabe/linter/lint_model.py"
OHNE_TREFFER = "Pfadmuster {} trifft keine Datei in {}"


def modul(pfad=REPO / LINTER):
    import importlib.util
    angabe = importlib.util.spec_from_file_location("lint_model_b_k6", pfad)
    geladen = importlib.util.module_from_spec(angabe)
    angabe.loader.exec_module(geladen)
    return geladen


class PfadmusterFunktionen(unittest.TestCase):
    """Die Bausteine der Regel, ohne Modell."""

    def setUp(self):
        self.linter = modul()
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.ordner = Path(temp.name)

    def datei(self, pfad):
        ziel = self.ordner / pfad
        ziel.parent.mkdir(parents=True, exist_ok=True)
        ziel.write_text("", encoding="utf-8")

    def test_dateien_ohne_git_und_zwischenablagen(self):
        for pfad in ("a.py", "src/core/b.py", ".git/config", "src/__pycache__/b.pyc", ".venv/x.py", "node_modules/y.js"):
            self.datei(pfad)
        (self.ordner / "leer").mkdir()
        self.assertEqual(sorted(self.linter.dateien_unter(self.ordner)), ["a.py", "src/core/b.py"])

    def test_git_als_datei_und_verweis_auf_ordner(self):
        self.datei(".git")
        self.datei("ziel/a.py")
        (self.ordner / "verweis").symlink_to(self.ordner / "ziel", target_is_directory=True)
        self.assertEqual(sorted(self.linter.dateien_unter(self.ordner)), ["verweis", "ziel/a.py"])

    def test_vergleich_wie_das_fachreview(self):
        """Für jedes Paar aus Muster und Datei urteilt der Linter wie `fachreview.pflichten`."""
        baum = {"produkt": "organisation", "commit": "a" * 40, "story": "S-1"}
        paare = [("src/*", "src/a/b/c.py", True), ("src/*/signer*", "src/x/y/signer_a.py", True), ("a.py", "a.py", True), ("test_[ab].py", "test_b.py", True),
                 ("A.py", "a.py", False), ("src", "src/a.py", False), ("src/", "src/a.py", False), ("*.py", "a.md", False)]
        for muster, datei, trifft in paare:
            with self.subTest(muster=muster, datei=datei):
                m = {"platforms": {"fachreviews": [{"id": "r", "produkt": "organisation", "faehigkeit": "f", "pfade": [muster]}]}}
                with mock.patch.object(integration, "geaenderte_dateien", return_value=[datei]):
                    self.assertEqual(bool(fachreview.pflichten([baum], m)), trifft)
                self.assertEqual(self.linter.muster_ohne_treffer([muster], [datei]), [] if trifft else [muster])

    def test_produkt_wie_in_der_plattform(self):
        self.assertEqual(self.linter.ORG_PRODUKT, zustimmung.ORG_PRODUKT)

    def test_aufruf(self):
        lesen = self.linter.aufruf_lesen
        self.assertEqual(lesen(["r"]), ("r", None, {}))
        self.assertEqual(lesen(["r", "--konfiguration", "k.json"]), ("r", "k.json", {}))
        self.assertEqual(lesen(["r", "--produkt", "a=/x=y", "--konfiguration", "k", "--produkt", "b=z"]), ("r", "k", {"a": "/x=y", "b": "z"}))
        for falsch in ([], ["r", "--produkt"], ["r", "--produkt", "coaseAI"], ["r", "--produkt", "=x"], ["r", "--produkt", "a="], ["r", "--produkt", "organisation=/x"],
                       ["r", "--produkt", "a=x", "--produkt", "a=y"], ["r", "--konfiguration", "k", "--konfiguration", "l"], ["r", "--anders", "x"]):
            with self.subTest(aufruf=falsch):
                self.assertIsNone(lesen(falsch))

    def test_s514_regeln_abtrennen(self):
        """S-514: `--regeln <datei>` höchstens einmal, an jeder Stelle nach der Wurzel; der Rest geht wie bisher an `aufruf_lesen`."""
        trennen = self.linter.regeln_abtrennen
        self.assertEqual(trennen(["r"]), (["r"], None))
        self.assertEqual(trennen(["r", "--regeln", "x.json", "--produkt", "a=b"]), (["r", "--produkt", "a=b"], "x.json"))
        self.assertEqual(trennen(["r", "--produkt", "a=b", "--regeln", "x.json"]), (["r", "--produkt", "a=b"], "x.json"))
        for falsch in (["r", "--regeln", "a", "--regeln", "b"], ["r", "--regeln", ""]):
            with self.subTest(aufruf=falsch):
                self.assertIsNone(trennen(falsch))
        for falsch in (["r", "--regeln"], ["r", "--regeln", "a", "--regeln", "b"], ["r", "--regeln", ""], ["r", "--regeln", "a", "--anders", "x"]):
            with self.subTest(aufruf=falsch), contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(self.linter.main(falsch), 2, "Negativfall: falscher Aufruf, Exit 2 vor jedem Lesen")


class PfadmusterImLinter(unittest.TestCase):
    """Die Regel am echten Modell, je Test auf einer geänderten Kopie."""

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.ordner = Path(temp.name)
        self.wurzel = self.ordner / "repo"
        for teil in TEILE:
            shutil.copytree(REPO / teil, self.wurzel / teil, ignore=shutil.ignore_patterns("__pycache__"))

    def regeln_aendern(self, aendern):
        pfad = self.wurzel / "model" / "platforms.yaml"
        daten = yaml.safe_load(pfad.read_text(encoding="utf-8"))
        aendern({r["id"]: r for r in daten["fachreviews"]})
        pfad.write_text(yaml.safe_dump(daten, allow_unicode=True, sort_keys=False), encoding="utf-8")

    def lauf_mit_eigenem_linter(self, pfad):
        """Wie `lauf`, aber mit dem Linter der Kopie unter `pfad` (der laufende Linter liegt dann in der Wurzel)."""
        geladen = modul(self.wurzel / pfad)
        with mock.patch.object(hilfe, "linter", lambda *argumente: self.im_prozess(geladen, argumente)):
            return self.lauf()

    @staticmethod
    def im_prozess(geladen, argumente):
        aus = io.StringIO()
        with contextlib.redirect_stdout(aus):
            code = geladen.main([str(a) for a in argumente])
        return subprocess.CompletedProcess(argumente, code, aus.getvalue(), "")

    def lauf(self, *argumente):
        """(Befunde LR24, Hinweise LR24). Mit Befund ist der Exit-Code 1."""
        fertig = hilfe.linter(self.wurzel, *argumente)
        zeilen = fertig.stdout.splitlines()
        befunde = [z for z in zeilen if z.startswith("LR24:")]
        if befunde:
            self.assertEqual(fertig.returncode, 1)
        return befunde, [z for z in zeilen if z.startswith("Hinweis LR24:")]

    def coaseai(self):
        """Ein Repo coaseAI, in dem jedes Muster der Regel `security` eine Datei trifft."""
        ordner = self.ordner / "coaseAI"
        for pfad in ("src/core/receipts/a.py", "src/core/mandates/b.py", "src/core/a2a/tief/c.py", "src/adapters/aws/signer_kms.py"):
            (ordner / pfad).parent.mkdir(parents=True, exist_ok=True)
            (ordner / pfad).write_text("", encoding="utf-8")
        return ordner

    def test_modell_im_repo_ohne_befund_und_ungeprueftes_ist_genannt(self):
        befunde, hinweise = self.lauf()
        self.assertEqual(befunde, [])
        self.assertEqual(len(hinweise), 1)
        self.assertIn("nicht geprüft", hinweise[0])
        security = next(r for r in yaml.safe_load((REPO / "model" / "platforms.yaml").read_text(encoding="utf-8"))["fachreviews"] if r["id"] == "security")
        for muster in security["pfade"]:
            self.assertIn(muster, hinweise[0])

    def test_neues_muster_mit_treffer_ist_kein_befund(self):
        self.regeln_aendern(lambda r: r["security-org"]["pfade"].append("plattformen/*/test_b_k6_*.py"))
        self.assertEqual(self.lauf()[0], [])

    def test_muster_ohne_treffer_ist_ein_befund(self):
        """Negativfall k1: ein Muster ohne Datei (auch Ordner, Schreibweise, Datei in __pycache__), je Muster ein Befund; andere Muster bleiben ohne."""
        (self.wurzel / "plattformen" / "__pycache__").mkdir()
        (self.wurzel / "plattformen" / "__pycache__" / "nur_hier.pyc").write_text("", encoding="utf-8")
        schlecht = ["plattformen/gibt_es_nicht.py", "plattformen/gibt_es_nicht/*", "plattformen/tests", "plattformen/KERN.py", "plattformen/__pycache__/nur_hier.pyc"]
        self.regeln_aendern(lambda r: r["security-org"]["pfade"].extend(schlecht))
        befunde = self.lauf()[0]
        self.assertEqual(sorted(befunde), sorted(f"LR24: Fachreview security-org: {OHNE_TREFFER.format(m, 'organisation')}" for m in schlecht))

    def test_umbenannte_und_geloeschte_datei_ist_ein_befund(self):
        """Negativfall k1: Das Muster bleibt, die Datei geht."""
        (self.wurzel / "plattformen" / "parallel_suite.py").rename(self.wurzel / "plattformen" / "parallel_suite_neu.py")
        shutil.rmtree(self.wurzel / "bootstrap")
        befunde = self.lauf()[0]
        self.assertEqual(len(befunde), 2, befunde)
        for muster in ("plattformen/parallel_suite.py", "bootstrap/erzeugen.py"):
            self.assertTrue(any(OHNE_TREFFER.format(muster, "organisation") in z for z in befunde), befunde)

    def test_unbekanntes_produkt_ist_ein_befund_kein_hinweis(self):
        self.regeln_aendern(lambda r: r["security-org"].update(produkt="organisatoin"))
        befunde, hinweise = self.lauf()
        self.assertEqual(befunde, ["LR24: Fachreview security-org: Produkt organisatoin unbekannt, kein Pfadmuster prüfbar"])
        self.assertFalse(any("security-org" in z for z in hinweise))

    def test_kaputte_regel_bricht_den_linter_nicht_ab(self):
        for wert in (None, "plattformen/*", [1, ""], []):
            with self.subTest(pfade=wert):
                self.regeln_aendern(lambda r: r["security-org"].update(pfade=wert))
                self.assertIn("LR24: Fachreview security-org: pfade fehlen oder sind nicht relativ", self.lauf()[0])

    def test_anderes_produkt_mit_ordner_wird_geprueft(self):
        ordner = self.coaseai()
        self.assertEqual(self.lauf("--produkt", f"coaseAI={ordner}"), ([], []))
        (ordner / "src/adapters/aws/signer_kms.py").unlink()
        self.assertEqual(self.lauf("--produkt", f"coaseAI={ordner}")[0], [f"LR24: Fachreview security: {OHNE_TREFFER.format('src/adapters/*', 'coaseAI')}"])

    def test_dateien_dieses_repos_zaehlen_nicht_fuer_ein_anderes_produkt(self):
        self.regeln_aendern(lambda r: r["security"]["pfade"].append("plattformen/kern.py"))
        befunde = self.lauf("--produkt", f"coaseAI={self.coaseai()}")[0]
        self.assertEqual(befunde, [f"LR24: Fachreview security: {OHNE_TREFFER.format('plattformen/kern.py', 'coaseAI')}"])

    def test_genannter_ordner_fehlt_ist_ein_befund(self):
        befunde, hinweise = self.lauf("--produkt", f"coaseAI={self.ordner / 'weg'}")
        self.assertEqual(len(befunde), 1, befunde)
        self.assertIn("--produkt coaseAI: Ordner", befunde[0])
        self.assertEqual(len(hinweise), 1, "die Muster gelten nicht als erfüllt")

    def test_teilkopie_ohne_linter_gilt_nicht_als_erfuellt(self):
        (self.wurzel / LINTER).unlink()
        befunde, hinweise = self.lauf()
        self.assertEqual(befunde, [])
        self.assertTrue(any("security-org in organisation" in z for z in hinweise), hinweise)

    def test_verschobener_linter_schaltet_die_regel_nicht_ab(self):
        """Negativfall: Der laufende Linter liegt in der Wurzel, aber nicht an seinem festen Pfad. Das ist das Repo, keine Teilkopie."""
        neu = "operator/linter_neu/lint.py"
        (self.wurzel / neu).parent.mkdir(parents=True)
        (self.wurzel / LINTER).rename(self.wurzel / neu)
        self.regeln_aendern(lambda r: r["security-org"]["pfade"].append("plattformen/gibt_es_nicht.py"))
        befunde, hinweise = self.lauf_mit_eigenem_linter(neu)
        self.assertEqual(befunde, [f"LR24: Fachreview security-org: {OHNE_TREFFER.format('plattformen/gibt_es_nicht.py', 'organisation')}"])
        self.assertFalse(any("security-org" in z for z in hinweise), hinweise)

    def test_linter_kennt_seinen_festen_pfad(self):
        self.assertEqual(modul().LINTER_PFAD, LINTER)
        self.assertTrue(modul().enthaelt_linter(REPO))
        self.assertFalse(modul().enthaelt_linter(self.ordner))

    # S-514, Befund der Kriterienprüfung: Fachreviews aus dem Laufbetrieb (`./firma produkt regeln`) über --regeln

    def regeln_datei(self, inhalt):
        pfad = self.ordner / "regeln.json"
        pfad.write_text(inhalt if isinstance(inhalt, str) else json.dumps(inhalt), encoding="utf-8")
        return pfad

    def test_s514_regel_aus_dem_laufbetrieb_ohne_treffer_ist_ein_befund(self):
        """Negativfall k1: Ein Muster einer Regel aus dem Register trifft keine Datei im Repo ihres Produkts; mit der Datei ist es kein Befund mehr."""
        ordner = self.ordner / "webauftritt"
        (ordner / "seiten").mkdir(parents=True)
        (ordner / "seiten" / "start.md").write_text("", encoding="utf-8")
        datei = self.regeln_datei([{"id": "aussagen", "produkt": "webauftritt", "pfade": ["seiten/*", "belege/*"]}])
        befunde, hinweise = self.lauf("--regeln", datei, "--produkt", f"webauftritt={ordner}")
        self.assertEqual(befunde, [f"LR24: Fachreview aussagen (Laufbetrieb): {OHNE_TREFFER.format('belege/*', 'webauftritt')}"])
        self.assertFalse(any("aussagen" in z for z in hinweise), hinweise)
        (ordner / "belege").mkdir()
        (ordner / "belege" / "a.md").write_text("", encoding="utf-8")
        self.assertEqual(self.lauf("--produkt", f"webauftritt={ordner}", "--regeln", datei)[0], [])

    def test_s514_regel_aus_dem_laufbetrieb_ohne_ordner_gilt_nicht_als_erfuellt(self):
        befunde, hinweise = self.lauf("--regeln", self.regeln_datei([{"id": "aussagen", "produkt": "webauftritt", "pfade": ["seiten/*"]}]))
        self.assertEqual(befunde, [])
        self.assertIn("Hinweis LR24: Pfadmuster nicht geprüft, Dateien liegen nicht vor: aussagen (Laufbetrieb) in webauftritt (seiten/*)", hinweise)

    def test_s514_kaputte_regeln_sind_ein_befund(self):
        """Negativfall: Die Datei ist nicht lesbar oder keine Liste, eine Regel hat keine Form. Das ist ein Befund, kein Abbruch und kein Hinweis."""
        form = "LR24: Fachreview x (Laufbetrieb): pfade fehlen oder sind nicht relativ"
        faelle = (("kein json", "LR24: --regeln: nicht lesbar (JSONDecodeError)"), ({"id": "x"}, "LR24: --regeln: keine Liste von Regeln"),
                  (["text"], "LR24: --regeln: Regel ohne id oder produkt"), ([{"id": "x", "produkt": "", "pfade": ["a"]}], "LR24: --regeln: Regel ohne id oder produkt"),
                  ([{"id": "x", "produkt": "p", "pfade": []}], form), ([{"id": "x", "produkt": "p", "pfade": ["../a"]}], form),
                  ([{"id": "x", "produkt": "p", "pfade": ["/etc/*"]}], form), ([{"id": "x", "produkt": "p", "pfade": "a/*"}], form))
        for inhalt, befund in faelle:
            with self.subTest(inhalt=inhalt):
                befunde, hinweise = self.lauf("--regeln", self.regeln_datei(inhalt))
                self.assertEqual(befunde, [befund])
                self.assertFalse(any("(Laufbetrieb)" in z for z in hinweise), hinweise)
        self.assertEqual(self.lauf("--regeln", self.ordner / "fehlt.json")[0], ["LR24: --regeln: nicht lesbar (FileNotFoundError)"])


SECURITY_DATEIEN = ("src/core/receipts/a.py", "src/core/mandates/b.py", "src/core/a2a/tief/c.py", "src/adapters/aws/signer_kms.py")  # wie `coaseai`


class PfadmusterInPruefen(hilfe.FirmaTest):
    """S-514, Befund der Kriterienprüfung: Auf dem echten Weg (`./firma pruefen`, `cli._linter`) bekommt der Linter die Repos unter produkte/ und die
    Fachreviews aus dem Laufbetrieb. Der Linter des Gerüsts läuft im Prozess statt als Befehl, mit genau den Argumenten, die `cli._linter` baut."""

    def setUp(self):
        super().setUp()
        for teil in TEILE:
            shutil.copytree(REPO / teil, kern.geruest() / teil, ignore=shutil.ignore_patterns("__pycache__"))

    def repo(self, name, dateien=()):
        ordner = self.home / "produkte" / name
        (ordner / ".git").mkdir(parents=True)
        for pfad in dateien:
            (ordner / pfad).parent.mkdir(parents=True, exist_ok=True)
            (ordner / pfad).write_text("", encoding="utf-8")
        return ordner

    def register(self, pfade):
        kern.json_schreiben(kern.overlay_produkte_ordner() / "webauftritt.json", {"produkt": "webauftritt", "ort": "firma", "pruefungen": [], "fachreviews": [
            {"id": "aussagen", "faehigkeit": "aussagen_pruefen", "pfade": list(pfade), "quelle": "Register der Firma"}]})

    def linter_lauf(self):
        """(Ergebnis von `cli._linter`, gesehen): Argumente des Linters, seine Ausgabe, die Datei aus --regeln und ihr Inhalt während des Laufs."""
        gesehen = {}

        def lauf(befehl, **_):
            argumente = [str(a) for a in befehl[3:]]  # [python, -I, Skript, Wurzel, …]
            if "--regeln" in argumente:
                gesehen["datei"] = Path(argumente[argumente.index("--regeln") + 1])
                gesehen["regeln"] = json.loads(gesehen["datei"].read_text(encoding="utf-8"))
            fertig = PfadmusterImLinter.im_prozess(modul(Path(befehl[2])), argumente)
            gesehen.update(argumente=argumente, ausgabe=fertig.stdout)
            return fertig
        with mock.patch.object(cli.subprocess, "run", side_effect=lauf):
            ergebnis = cli._linter()
        return ergebnis, gesehen

    def test_s514_pruefen_gibt_die_repos_unter_produkte_mit(self):
        """Negativfall k1 auf dem echten Weg: Ein Muster von `security` (coaseAI) ohne Datei im Repo unter produkte/ macht `./firma pruefen` rot. Nicht
        übergeben werden `organisation` (prüft der Linter am Gerüst; als --produkt verweigerte er den Aufruf) und Ordner ohne Git."""
        _, gesehen = self.linter_lauf()
        self.assertEqual(gesehen["argumente"], [str(kern.geruest())])
        ordner = self.repo("coaseAI", SECURITY_DATEIEN)
        self.repo("organisation")
        (self.home / "produkte" / "ohne-git").mkdir()
        _, gesehen = self.linter_lauf()
        self.assertEqual(gesehen["argumente"], [str(kern.geruest()), "--produkt", f"coaseAI={ordner}"])
        self.assertEqual([z for z in gesehen["ausgabe"].splitlines() if "LR24" in z], [], "alle Muster geprüft, keins ohne Treffer")
        (ordner / "src" / "adapters" / "aws" / "signer_kms.py").unlink()
        ergebnis, gesehen = self.linter_lauf()
        self.assertFalse(ergebnis["ok"])
        self.assertTrue(ergebnis["info"].startswith("Befunde: "), ergebnis)
        self.assertEqual([z for z in gesehen["ausgabe"].splitlines() if "LR24" in z],
                         [f"LR24: Fachreview security: {OHNE_TREFFER.format('src/adapters/*', 'coaseAI')}"])

    def test_s514_pruefen_prueft_fachreviews_aus_dem_laufbetrieb(self):
        """Negativfall k1 auf dem echten Weg: Ein Muster einer Regel aus `./firma produkt regeln` ohne Datei macht `./firma pruefen` rot. Nur Regeln aus
        dem Laufbetrieb gehen in die Datei; die des Modells liest der Linter selbst. Die Datei fällt nach dem Lauf."""
        m = hilfe.kleines_modell()
        m["platforms"]["fachreviews"] = [{"id": "security", "produkt": "coaseAI", "faehigkeit": "security_review", "pfade": ["src/*"], "quelle": "Modell"}]
        schreibe_json(kern.modell_pfad(), m)
        self.register(["seiten/*", "belege/*"])
        ordner = self.repo("webauftritt", ["seiten/start.md"])
        ergebnis, gesehen = self.linter_lauf()
        self.assertEqual(gesehen["regeln"], [{"id": "aussagen", "produkt": "webauftritt", "pfade": ["seiten/*", "belege/*"]}])
        self.assertEqual(gesehen["argumente"][:3], [str(kern.geruest()), "--produkt", f"webauftritt={ordner}"])
        self.assertFalse(ergebnis["ok"])
        self.assertIn(f"LR24: Fachreview aussagen (Laufbetrieb): {OHNE_TREFFER.format('belege/*', 'webauftritt')}", gesehen["ausgabe"].splitlines())
        self.assertFalse(gesehen["datei"].exists(), "die Datei der Regeln fällt nach dem Lauf")
        (ordner / "belege").mkdir()
        (ordner / "belege" / "a.md").write_text("", encoding="utf-8")
        _, gesehen = self.linter_lauf()
        self.assertFalse([z for z in gesehen["ausgabe"].splitlines() if "aussagen" in z], gesehen["ausgabe"][-2000:])

    def test_s514_regel_aus_dem_laufbetrieb_ohne_repo_bleibt_genannt(self):
        """Ohne Repo unter produkte/ prüft der Linter die Regel nicht und nennt sie; als erfüllt gilt sie nicht (den fehlenden Ordner meldet `_produkte`)."""
        self.register(["seiten/*"])
        _, gesehen = self.linter_lauf()
        self.assertEqual([z for z in gesehen["ausgabe"].splitlines() if "aussagen" in z],
                         ["Hinweis LR24: Pfadmuster nicht geprüft, Dateien liegen nicht vor: aussagen (Laufbetrieb) in webauftritt (seiten/*)"])


# --- S-537: Prüfstand nach dem Einarbeiten ---

ZWEITE = {**test_fachreview.REGEL, "id": "zweite"}  # dieselben Pfade, eine weitere Regel


class PruefstandHilfe(test_einarbeiten.EinarbeitenTest):
    def setUp(self):
        super().setUp()
        test_fachreview.modell()

    def geprueft(self, dateien=None, aussen=True):
        """Story mit grünem Prüflauf und Fachreview (wenn Pflicht), nach der Team- und auf Wunsch der Außenprüfung."""
        story, ordner = self.story_mit_bericht(dateien or {"src/sicher/a.py": "A = 1\n"})
        self.pruefen(story)
        if dateien is None:
            with self.als("a1-autor-2"):
                self.ok(fachreview.fachreview_abgeben(story, "security", "ok"))
        with self.als("a1-teamcoach"):
            self.ok(backlog.team_pruefung(story))
        if aussen:
            with self.als("qs-pruefer-1"):
                self.ok(backlog.aussen_pruefung(story))
        return story, ordner

    def eingearbeitet(self, story):
        self.main_weiter({"weiter.txt": "weiter\n"})
        self.assertEqual(self.ok(self.schritt(story))["status"], "eingearbeitet")
        return self.letzter("integration.einarbeiten")["daten"].get("pruefstand")  # .get: Ohne das Feld fallen nur die Tests, die es prüfen

    def abnehmen(self, story):
        with self.als("a1-po"):
            return backlog.abnehmen(story, messungen=self.abnahme_messungen(story))

    def zweite_regel(self):
        """Eine weitere Regel und die echte Tabelle der Ursachen (model/platforms.yaml)."""
        test_fachreview.modell(regeln=(test_fachreview.REGEL, ZWEITE))
        m = json.loads(kern.modell_pfad().read_text(encoding="utf-8"))
        echt = yaml.safe_load((Path(PLATTFORMEN_ORDNER).parent / "model" / "platforms.yaml").read_text(encoding="utf-8"))
        m["platforms"]["rueckgabe_ursachen"] = echt["rueckgabe_ursachen"]
        schreibe_json(kern.modell_pfad(), m)

    def rueckgabe(self, story):
        with kern.lesen() as db:
            return dict(db.execute("SELECT * FROM rueckgaben WHERE eintrag = ? ORDER BY rowid DESC LIMIT 1", (story,)).fetchone())


class PruefstandNachEinarbeiten(PruefstandHilfe):
    def test_pruefstand_neu_gerechnet_und_nach_gruen_abgenommen(self):
        story, ordner = self.geprueft()
        stand = self.eingearbeitet(story)
        self.assertEqual({s["stand"] for s in stand["prueflauf"]}, {"veraltet"}, "der grüne Lauf am alten Commit zählt am Merge-Commit nicht")
        self.assertEqual({s["produkt"] for s in stand["prueflauf"]}, {PRODUKT})
        self.assertEqual(stand["fachreview"], [], "das Review gilt über die Kette der Einarbeitung (Eintrag 060)")
        self.assertEqual([a[0] for a in self.arbeit() if a[2] == story], ["prueflauf"])
        self.pruefen(story)
        gemessen = self.kopf(ordner)  # vor der Abnahme: Danach räumt die Plattform den Arbeitsbaum weg
        self.ok(self.abnehmen(story))
        self.assertEqual(self.kopf(self.repo), gemessen)

    def test_negativ_veralteter_prueflauf_haelt_die_abnahme(self):
        story, _ = self.geprueft()
        self.eingearbeitet(story)
        self.nein(self.abnehmen(story), "prueflauf_veraltet")

    def test_negativ_veralteter_prueflauf_haelt_die_aussenpruefung(self):
        story, _ = self.geprueft(aussen=False)
        self.eingearbeitet(story)
        with self.als("qs-pruefer-1"):
            self.nein(backlog.aussen_pruefung(story), "prueflauf_veraltet")

    def test_negativ_fehlendes_review_haelt_die_abnahme_und_geht_zurueck(self):
        story, _ = self.geprueft()
        self.zweite_regel()
        stand = self.eingearbeitet(story)
        self.assertEqual(stand["fachreview"], ["zweite"])
        self.pruefen(story)  # am Prüflauf liegt es nicht
        antwort = self.abnehmen(story)
        self.nein(antwort, "fachreview_fehlt")
        self.assertEqual(antwort["daten"]["reviews"], ["zweite"])
        vorher = self.eintrag(story)
        self.assertEqual([a for a in self.arbeit() if a[2] == story], [("integration", "", story)], "der Takt weckt nicht zur Abnahme")
        self.ok(takt._integration_zurueck(next(a for a in takt.faellige_arbeit()[0] if a["gegenstand"] == story)))
        nachher = self.eintrag(story)
        self.assertEqual((nachher["status"], nachher["runde"], nachher["auto_rueckgaben"]), ("zurueck", vorher["runde"] + 1, vorher["auto_rueckgaben"] + 1))
        daten = self.letzter("prueflauf.zurueckgeben")["daten"]
        self.assertEqual((daten["art"], self.rueckgabe(story)["ursache"]), ("hauptzweig", "infrastruktur"))
        self.assertIn("`zweite`", daten["grund"])

    def test_negativ_fehlendes_review_haelt_die_aussenpruefung(self):
        story, _ = self.geprueft(aussen=False)
        test_fachreview.modell(regeln=(test_fachreview.REGEL, ZWEITE))
        self.eingearbeitet(story)
        self.pruefen(story)
        with self.als("qs-pruefer-1"):
            self.nein(backlog.aussen_pruefung(story), "fachreview_fehlt")
        self.assertEqual(self.eintrag(story)["status"], "geprueft_team")

    def test_negativ_geprueft_team_geht_durch_den_takt_zurueck(self):
        story, _ = self.geprueft(aussen=False)
        self.zweite_regel()
        self.eingearbeitet(story)
        arbeit = [a for a in takt.faellige_arbeit()[0] if a["gegenstand"] == story]
        self.assertEqual([(a["art"], a.get("rueckgabe_code")) for a in arbeit], [("integration", "pruefstand_veraltet")])
        self.ok(takt._integration_zurueck(arbeit[0]))
        self.assertEqual((self.eintrag(story)["status"], self.rueckgabe(story)["ursache"]), ("zurueck", "infrastruktur"))

    def test_gegenprobe_in_arbeit_geht_nicht_zurueck(self):
        """Vor der Teamprüfung holt der normale Weg Prüflauf und Review nach; der Takt gibt nicht zurück."""
        story, _ = self.story_mit_bericht({"src/sicher/a.py": "A = 1\n"})
        self.zweite_regel()
        self.eingearbeitet(story)
        self.assertEqual([a[0] for a in self.arbeit() if a[2] == story], ["prueflauf"])
        self.pruefen(story)
        self.assertNotIn("integration", [a[0] for a in self.arbeit() if a[2] == story])
        self.assertEqual(self.eintrag(story)["status"], "in_arbeit")

    def test_negativ_anderer_stand_vor_der_transaktion(self):
        """Was `vorab_nach_einarbeiten` las, gilt in der Transaktion nur, wenn es zu Einarbeitung und Prüfaufträgen passt."""
        story, _ = self.geprueft(aussen=False)
        self.eingearbeitet(story)
        self.pruefen(story)
        for vorab in (None, ({"security": "s9:1"}, [])):
            with self.subTest(vorab=vorab), self.als("qs-pruefer-1"), mock.patch.object(fachreview, "vorab_nach_einarbeiten", return_value=vorab):
                self.nein(backlog.aussen_pruefung(story), "story_geaendert")
        with self.als("qs-pruefer-1"):
            self.ok(backlog.aussen_pruefung(story))
        with mock.patch.object(fachreview, "vorab_nach_einarbeiten", return_value=None):
            self.nein(self.abnehmen(story), "story_geaendert")

    def test_nachweis_nennt_die_fehlende_vollmessung(self):
        story, _ = self.geprueft()
        m = kleines_modell()
        m["platforms"]["fachreviews"] = [test_fachreview.REGEL]
        m["platforms"]["produkt_pruefungen"] = [{"produkt": PRODUKT, "pruefungen": [], "vor_zustimmung": ["org-probe"], "quelle": "Test"}]
        schreibe_json(kern.modell_pfad(), m)
        self.assertEqual(self.eingearbeitet(story)["vollmessung"], [{"pruefung": "org-probe", "produkt": PRODUKT, "stand": "fehlt"}])

    def test_git_fehler_im_pruefstand_nimmt_keinen_merge_zurueck(self):
        """Nach dem Merge rechnet der Prüfstand ohne git: Der Diff wird nur vorher gelesen."""
        story, ordner = self.geprueft()
        alt, echt = self.kopf(ordner), integration.geaenderte_dateien

        def nur_vorher(baum):
            self.assertEqual(self.kopf(ordner), alt, "git nach dem Merge")
            return echt(baum)
        with mock.patch.object(integration, "geaenderte_dateien", side_effect=nur_vorher):
            self.eingearbeitet(story)
        self.assertNotEqual(self.kopf(ordner), alt)

    def test_gegenprobe_regel_auf_anderen_pfaden_haelt_nichts_an(self):
        story, _ = self.geprueft({"doku.md": "x\n"})
        test_fachreview.modell(regeln=(test_fachreview.REGEL, ZWEITE))
        self.assertEqual(self.eingearbeitet(story)["fachreview"], [])
        self.pruefen(story)
        self.ok(self.abnehmen(story))

    def test_gegenprobe_ohne_einarbeiten_bleibt_der_pruefstand(self):
        story, _ = self.geprueft()
        test_fachreview.modell(regeln=(test_fachreview.REGEL, ZWEITE))
        self.assertEqual([a[0] for a in self.arbeit() if a[2] == story], ["abnahme"])
        self.ok(self.abnehmen(story))


class AbweichenderArbeitsbaum(PruefstandHilfe):
    """T-30 (I-1): Bericht bei abweichendem Arbeitsbaum, Rückgabe `stand_geaendert`. Der Prüfstand gilt nur für den berichteten Commit."""

    def eigener_commit(self, ordner):
        (ordner / "danach.txt").write_text("danach\n", encoding="utf-8")
        self.git(ordner, "add", "-A")
        self.git(ordner, *GIT_ICH, "commit", "--quiet", "-m", "danach")

    def abweichend(self, story):
        runde = self.eintrag(story)["runde"]
        arbeit = [a for a in takt.faellige_arbeit()[0] if a["gegenstand"] == story]
        self.assertEqual([a["art"] for a in arbeit], ["integration"])
        self.ok(takt._integration_zurueck(arbeit[0]))
        self.assertEqual((self.eintrag(story)["status"], self.eintrag(story)["runde"]), ("zurueck", runde + 1))
        self.assertEqual(self.rueckgabe(story)["art"], "stand_geaendert")

    def test_t30_abweichender_arbeitsbaum_nach_dem_bericht(self):
        story, ordner = self.story_mit_bericht({"doku.md": "x\n"})
        self.eigener_commit(ordner)
        with self.als("a1-teamcoach"):
            self.nein(backlog.team_pruefung(story), "stand_geaendert")
        self.abweichend(story)

    def test_t30_abweichender_arbeitsbaum_nach_dem_einarbeiten(self):
        story, ordner = self.geprueft()
        self.eingearbeitet(story)
        self.pruefen(story)
        self.eigener_commit(ordner)
        self.nein(self.abnehmen(story), "stand_geaendert")
        self.abweichend(story)

    def test_negativ_t30_unveraenderter_arbeitsbaum_geht_nicht_zurueck(self):
        story, _ = self.geprueft()
        self.eingearbeitet(story)
        self.pruefen(story)
        self.assertEqual([a[0] for a in self.arbeit() if a[2] == story], ["abnahme"])



# --- S-536: Vererbung von Invarianten und Pfadregeln ---

class Vererbung(test_einarbeiten.EinarbeitenTest):
    """ON-k6, R-22: Was am Ziel oder Feature gesetzt ist, gilt an jedem Feature und jeder Story darunter."""

    def setUp(self):
        super().setUp()
        test_fachreview.modell()

    def setzen(self, agent, eintrag, art="pfad_gesperrt", pfade=("plattformen/",), pruefart="", pruefung="", produkt=PRODUKT):
        with self.als(agent):
            return invarianten.invariante_setzen(eintrag, art, produkt, list(pfade), "Grund", pruefart, pruefung)

    def ziel_mit(self, *regeln):
        """Freigegebenes Ziel; die Regeln setzt der Stab im Entwurf."""
        with self.als("stabs-agent"):
            ziel = self.ok(backlog.eintrag_anlegen("ziel", "Ziel", "Kunden", "Nutzen", "Lücke", "hoch"))["id"]
            self.ok(backlog.kriterium_setzen(ziel, "k1", "Umsatz > 0", "zahl"))
        for regel in regeln:
            self.ok(self.setzen("stabs-agent", ziel, **regel))
        with self.als("stabs-agent"):
            antrag = self.ok(freigabe.freigabe_anfragen("ziel", "Ziel", "w", "r", "b", "n", {"eintrag": ziel}))["id"]
        self.assertEqual(self.setzen("stabs-agent", ziel, pfade=("x/",))["grund"], "ziel_liegt_zur_freigabe")
        with self.als(None):
            self.ok(freigabe.erteilen(antrag, "gruender"))
        return ziel

    def geltende(self, eintrag):
        with kern.lesen() as db:
            return invarianten.geltende(db, eintrag)

    def im_bau(self, story, dateien, agent="a1-autor-1"):
        """Wie `berichten`, aber ohne Bericht. Liefert (Fence, Ordner)."""
        with self.als(agent):
            fence = self.ok(backlog.ziehen(story))["fence"]
            ordner = self.home / self.ok(backlog.arbeitsbaum_anlegen(story, fence, PRODUKT))["ordner"]
        for name, text in dateien.items():
            (ordner / name).parent.mkdir(parents=True, exist_ok=True)
            (ordner / name).write_text(text, encoding="utf-8")
        self.git(ordner, "add", "-A")
        self.git(ordner, *GIT_ICH, "commit", "--quiet", "-m", f"Story {story}")
        return fence, ordner

    def bericht(self, story, fence):
        with self.als("a1-autor-1"):
            return backlog.bericht_abgeben(story, fence, "fertig", ["commit"])

    def kriterien(self, story):
        with kern.lesen() as db:
            return {k["schluessel"]: k for k in backlog._kriterien_aktuell(db, story)}

    def test_ziel_vererbt_an_feature_und_story_auch_an_spaetere(self):
        ziel = self.ziel_mit({})
        feature = self.feature_bereit(ziel)
        self.ok(self.setzen("einheit-a-po", feature, pfade=("doku/*", "doku/*")))
        story = self.story_entwurf(feature)
        self.assertEqual([(r["id"], r["geerbt"], r["pfade"]) for r in self.geltende(feature)], [("IV-1", True, ["plattformen/*"]), ("IV-2", False, ["doku/*"])])
        with self.als("a1-autor-1"):
            gelesen = self.ok(backlog.lesen(story))["invarianten"]
        self.assertEqual([(r["id"], r["eintrag"], r["geerbt"]) for r in gelesen], [("IV-1", ziel, True), ("IV-2", feature, True)])

    def test_negativ_anderes_ziel_und_nach_oben_vererbt_nichts(self):
        ziel, anderes = self.ziel_mit({}), self.ziel_bereit()
        feature = self.feature_bereit(ziel)
        fremd = self.feature_bereit(anderes)
        self.ok(self.setzen("einheit-a-po", feature, pfade=("doku/*",)))
        self.assertEqual([r["id"] for r in self.geltende(ziel)], ["IV-1"])
        self.assertEqual(self.geltende(fremd), [])
        self.assertEqual(self.geltende("S-999"), [])

    def test_negativ_geerbte_invariante_verweigert_den_bericht(self):
        """Fall S-269 gegen S-275 (R-22): Am Ziel ist plattformen/ gesperrt, eine Story darunter ändert es. Erst ohne
        die Änderung wird der Bericht angenommen."""
        story = self.story_bereit(self.feature_bereit(self.ziel_mit({})))
        fence, ordner = self.im_bau(story, {"plattformen/tief/kern.py": "A = 1\n", "doku.md": "x\n"})
        antwort = self.bericht(story, fence)
        self.nein(antwort, "invariante_verletzt")
        self.assertEqual([(v["invariante"], v["dateien"]) for v in antwort["daten"]["verletzt"]], [("IV-1", ["plattformen/tief/kern.py"])])
        self.assertFalse(self.eintrag(story)["bericht_fertig"])
        self.git(ordner, "rm", "--quiet", "plattformen/tief/kern.py")
        self.git(ordner, *GIT_ICH, "commit", "--quiet", "-m", "zurück")
        self.ok(self.bericht(story, fence))

    def test_gegenprobe_andere_pfade_und_zwischenbericht(self):
        story = self.story_bereit(self.feature_bereit(self.ziel_mit({})))
        fence, _ = self.im_bau(story, {"doku.md": "x\n"})
        with self.als("a1-autor-1"):
            self.ok(backlog.bericht_abgeben(story, fence, "halb", fertig=False))
        self.ok(self.bericht(story, fence))
        self.assertEqual(set(self.kriterien(story)), {"s1"})

    def test_negativ_ohne_auskunft_von_git_gilt_die_regel(self):
        story = self.story_bereit(self.feature_bereit(self.ziel_mit({})))
        fence, _ = self.im_bau(story, {"doku.md": "x\n"})
        for antwort in (None, ['"plattformen/\\303\\244.py"']):
            with self.subTest(git=antwort), mock.patch.object(invarianten.integration, "geaenderte_dateien", return_value=antwort):
                self.nein(self.bericht(story, fence), "invariante_verletzt")

    def test_negativ_ohne_auskunft_von_git_kein_kriterium_auf_verdacht(self):
        story = self.story_bereit(self.feature_bereit(self.ziel_mit({"art": "pfad_pruefung", "pruefart": "test", "pruefung": "unittest"})))
        fence, _ = self.im_bau(story, {"doku.md": "x\n"})
        with mock.patch.object(invarianten.integration, "geaenderte_dateien", return_value=None):
            self.nein(self.bericht(story, fence), "aenderungen_unbekannt")
        self.ok(self.bericht(story, fence))
        self.assertNotIn("pfad-IV-1", self.kriterien(story))

    def test_muster_ohne_schraegstrich_sperrt_den_ordner(self):
        story = self.story_bereit(self.feature_bereit(self.ziel_mit({"pfade": ("plattformen",)})))
        fence, _ = self.im_bau(story, {"plattformen/tief/kern.py": "A = 1\n"})
        self.nein(self.bericht(story, fence), "invariante_verletzt")
        self.assertFalse(invarianten._trifft("plattformen2/a.py", ["plattformen"]))

    def test_negativ_muster_die_nie_treffen(self):
        for muster in ("a//b", "[abc", "a/./b", "x//", "[z-a]"):
            with self.subTest(muster=muster), self.assertRaises(kern.Verweigert) as halt:
                invarianten.muster_pruefen([muster])
            self.assertEqual(halt.exception.grund, "pfade_ungueltig")
        self.assertEqual(invarianten.muster_pruefen([" a/ ", "b[0-9].py"]), ["a/*", "b[0-9].py"])

    def test_negativ_schluessel_der_pfadregel_ist_reserviert(self):
        story = self.story_entwurf(self.feature_bereit())
        with self.als("a1-po"):
            self.nein(backlog.kriterium_setzen(story, "pfad-IV-1", "Test grün", "test", "unittest"), "schluessel_reserviert")
            self.ok(backlog.kriterium_setzen(story, "pfad-eigen", "Test grün", "test", "unittest"))

    def test_negativ_fremdes_kriterium_wird_nicht_ersetzt(self):
        story = self.story_bereit(self.feature_bereit(self.ziel_mit({"art": "pfad_pruefung", "pruefart": "test", "pruefung": "unittest"})))
        with kern.transaktion() as db:
            backlog._kriterium_einfuegen(db, story, "pfad-IV-1", "eigenes", "urteil", "a1-po", "story")
        fence, _ = self.im_bau(story, {"plattformen/a.py": "A = 1\n"})
        self.nein(self.bericht(story, fence), "kriterium_schluessel_belegt")
        self.assertEqual(self.kriterien(story)["pfad-IV-1"]["messbar"], "eigenes")

    def test_pfadregel_laeuft_nur_im_produkt_der_regel(self):
        story = self.story_bereit(self.feature_bereit(self.ziel_mit({"art": "pfad_pruefung", "pruefart": "test", "pruefung": "unittest"})))
        fence, _ = self.im_bau(story, {"plattformen/a.py": "A = 1\n"})
        self.ok(self.bericht(story, fence))
        hier, fremd = {"produkt": PRODUKT, "commit": "a"}, {"produkt": "fremd", "commit": "b"}
        with kern.lesen() as db:
            eintrag = backlog._eintrag(db, story)

            def produkte(baeume):
                return [b["produkt"] for k, b in invarianten.prueflauf._paare(db, eintrag, baeume, {"platforms": {}}) if k["schluessel"] == "pfad-IV-1"]
            self.assertEqual(produkte([hier, fremd]), [PRODUKT])
            self.assertEqual(produkte([fremd]), ["fremd"], "ohne Baum der Regel fällt das Kriterium nicht weg")

    def test_negativ_pfadregel_ersetzt_keine_vererbte_pruefung(self):
        ziel = self.ziel_mit({"art": "pfad_pruefung", "pruefart": "test", "pruefung": "unittest"})
        story = self.story_bereit(self.feature_bereit(ziel))
        fence, _ = self.im_bau(story, {"plattformen/a.py": "A = 1\n"})
        self.ok(self.bericht(story, fence))
        with kern.lesen() as db, mock.patch.object(backlog, "_vererbte_pruefungen", return_value={("test", "unittest")}):
            self.assertEqual(backlog._vererbte_fehlen(db, backlog._eintrag(db, story)), [("test", "unittest")])

    def test_entscheidungsgrundlage_zeigt_die_invarianten(self):
        import cli
        ziel = self.ziel_mit({}, {"art": "pfad_pruefung", "pruefart": "test", "pruefung": "unittest"})
        text = "\n".join(cli._ziel_zeilen(ziel))
        self.assertIn(f"Invariante IV-1 an {ziel}, nach der Erteilung nicht zurückzunehmen: pfad_gesperrt in {PRODUKT}: plattformen/*, Grund: Grund", text)
        self.assertIn(f"IV-2 an {ziel}, nach der Erteilung nicht zurückzunehmen: pfad_pruefung in {PRODUKT}: plattformen/* (test unittest)", text)
        feature = self.feature_bereit(ziel)
        self.ok(self.setzen("einheit-a-po", feature, pfade=("doku/",)))
        zeile = {"id": "A-1", "art": "planung", "von": "x", "gegenstand": {"planung": self.planung_von(feature)["id"]},
                 "was": "w", "warum": "w", "risiko": "r", "rollback": "r", "nachweis": "n"}
        text = cli._freigabe_zeile(zeile)
        self.assertIn(f"Invariante IV-3 an {feature}", text)
        self.assertNotIn("Invariante IV-1", text)

    def test_negativ_andere_regeln_als_vor_der_transaktion(self):
        story = self.story_bereit(self.feature_bereit(self.ziel_mit({})))
        fence, _ = self.im_bau(story, {"doku.md": "x\n"})
        with mock.patch.object(invarianten, "vor_bericht", return_value=([], [])):
            self.nein(self.bericht(story, fence), "story_geaendert")

    def test_pfadregel_gibt_der_story_die_pruefung(self):
        """Mit dem Bericht trägt die Story das Kriterium; ohne grünen Prüflauf keine Teamprüfung."""
        story = self.story_bereit(self.feature_bereit(self.ziel_mit({"art": "pfad_pruefung", "pruefart": "test", "pruefung": "unittest"})))
        fence, _ = self.im_bau(story, {"plattformen/a.py": "A = 1\n"})
        self.ok(self.bericht(story, fence))
        k = self.kriterien(story)["pfad-IV-1"]
        self.assertEqual((k["pruefart"], k["pruefung"], k["version"], k["gesetzt_von"]), ("test", "unittest", 1, "plattform"))
        self.assertEqual(self.letzter("invarianten.pfadregeln_wirken")["daten"], {"story": story, "kriterien": ["pfad-IV-1"]})
        with self.als("a1-teamcoach"):
            self.nein(backlog.team_pruefung(story), "prueflauf_fehlt")
        with self.als("a1-po"):
            self.nein(backlog.kriterium_aendern_beantragen(story, "pfad-IV-1", "egal", "urteil", "weg damit"), "kriterium_aus_pfadregel")
        self.pruefen(story)
        with self.als("a1-teamcoach"):
            self.ok(backlog.team_pruefung(story))

    def test_pfadregel_wirkt_schon_mit_der_vorgemerkten_abgabe(self):
        """Verlangt das Produkt eine Vollmessung, weist die erste Abgabe ab und merkt vor; das Kriterium steht schon."""
        story = self.story_bereit(self.feature_bereit(self.ziel_mit({"art": "pfad_pruefung", "pruefart": "test", "pruefung": "unittest"})))
        fence, _ = self.im_bau(story, {"plattformen/a.py": "A = 1\n"})
        m = kleines_modell()
        m["platforms"]["produkt_pruefungen"] = [{"produkt": PRODUKT, "pruefungen": [], "vor_zustimmung": ["unittest"], "quelle": "Test"}]
        schreibe_json(kern.modell_pfad(), m)
        self.nein(self.bericht(story, fence), "messplan_offen")
        self.assertIn("pfad-IV-1", self.kriterien(story))
        self.assertEqual(self.letzter("invarianten.pfadregeln_wirken")["daten"], {"story": story, "kriterien": ["pfad-IV-1"]})

    def test_negativ_abgewiesener_bericht_schreibt_keine_kettenzeile(self):
        story = self.story_bereit(self.feature_bereit(self.ziel_mit({"art": "pfad_pruefung", "pruefart": "test", "pruefung": "unittest"})))
        fence, _ = self.im_bau(story, {"plattformen/a.py": "A = 1\n"})
        with self.als("a1-autor-1"):
            self.nein(backlog.bericht_abgeben(story, fence, "fertig", ["commit"], messungen={"gibt-es-nicht": {"status": "erfuellt"}}))
        self.assertIsNone(self.letzter("invarianten.pfadregeln_wirken"))
        self.assertNotIn("pfad-IV-1", self.kriterien(story))

    def test_pfadregel_verlangt_das_fachreview(self):
        regel = {"art": "pfad_pruefung", "pfade": ("doku/",), "pruefart": "fachreview", "pruefung": "security"}
        story = self.story_bereit(self.feature_bereit(self.ziel_mit(regel)))
        fence, _ = self.im_bau(story, {"doku/a.md": "x\n"})  # nicht auf den Pfaden der Regel selbst
        self.ok(self.bericht(story, fence))
        with self.als("a1-teamcoach"):
            self.nein(backlog.team_pruefung(story), "fachreview_fehlt")

    def test_negativ_pfadregel_auf_anderen_pfaden_und_kein_zweites_kriterium(self):
        regel = {"art": "pfad_pruefung", "pruefart": "test", "pruefung": "unittest"}
        story = self.story_bereit(self.feature_bereit(self.ziel_mit(regel)))
        fence, ordner = self.im_bau(story, {"doku.md": "x\n"})
        with kern.lesen() as db:
            eintrag = backlog._eintrag(db, story)
        vorab = invarianten.vor_bericht(story, [{"produkt": PRODUKT, "ordner": ordner, "commit": self.kopf(ordner)}])
        self.assertEqual(vorab[1], [])
        mit_treffer = (vorab[0], [(vorab[0][0], ["plattformen/a.py"])])
        with kern.transaktion() as db:
            self.assertEqual(invarianten.tor_bericht(db, eintrag, vorab, kern.modell()), [])
            self.assertEqual(invarianten.tor_bericht(db, eintrag, mit_treffer, kern.modell()), ["pfad-IV-1"])
            self.assertEqual(invarianten.tor_bericht(db, eintrag, mit_treffer, kern.modell()), [])
        self.assertEqual(self.kriterien(story)["pfad-IV-1"]["version"], 1)

    def test_negativ_rechte_und_eingaben(self):
        ziel = self.ziel_mit({})
        feature = self.feature_bereit(ziel)
        for agent, eintrag, grund in (("a1-po", feature, "kriterien_nur_po"), ("einheit-q-po", feature, "kriterien_nur_po"), ("stabs-agent", feature, "kriterien_nur_po"),
                                      ("einheit-a-po", ziel, "kriterien_nur_po"), ("stabs-agent", ziel, "kriterien_gesperrt")):
            with self.subTest(agent=agent, eintrag=eintrag):
                self.nein(self.setzen(agent, eintrag, pfade=("neu/",)), grund)
        for werte, grund in (({"art": "frei"}, "invariante_art_ungueltig"), ({"produkt": "gibt-es-nicht"}, "produkt_unbekannt"), ({"produkt": "../x"}, "produkt_unbekannt"),
                             ({"pfade": ()}, "pfade_ungueltig"), ({"pfade": ("/etc/*",)}, "pfade_ungueltig"), ({"pfade": ("a/../b",)}, "pfade_ungueltig"),
                             ({"pruefart": "test", "pruefung": "unittest"}, "pruefung_nur_pfadregel"), ({"art": "pfad_pruefung"}, "pruefart_ungueltig"),
                             ({"art": "pfad_pruefung", "pruefart": "urteil"}, "pruefart_ungueltig"),
                             ({"art": "pfad_pruefung", "pruefart": "fachreview", "pruefung": "unbekannt"}, "fachreview_unbekannt")):
            with self.subTest(**werte):
                self.nein(self.setzen("einheit-a-po", feature, **werte), grund)
        self.ok(self.setzen("einheit-a-po", feature))
        self.nein(self.setzen("einheit-a-po", feature), "duplikat")
        story = self.story_entwurf(feature)
        self.nein(self.setzen("a1-po", story), "invariante_nur_ziel_oder_feature")

    def test_planinhalt_nur_wenn_gesetzt_und_nach_der_fertigmeldung_gesperrt(self):
        feature = self.feature_bereit()
        p = self.planung_von(feature)["id"]

        def stand():
            with kern.lesen() as db:
                return planung.planinhalt(db, p)["features"][0], planung.plan_hash(db, p)["sha256"]
        eintrag, vorher = stand()
        self.assertNotIn("invarianten", eintrag)
        self.ok(self.setzen("einheit-a-po", feature))
        eintrag, nachher = stand()
        self.assertEqual([r["id"] for r in eintrag["invarianten"]], ["IV-1"])
        self.assertNotEqual(vorher, nachher)
        self.story_bereit(feature)  # die Planung ist danach freigegeben
        self.nein(self.setzen("einheit-a-po", feature, pfade=("neu/",)), "kriterien_gesperrt")


if __name__ == "__main__":
    unittest.main()
