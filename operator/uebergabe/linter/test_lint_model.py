"""Pflichtprüfung org-modell des Produkts organisation (Eintrag 052): Der Linter ist auf dem Repo grün, in dem dieser Test liegt.
Fail-closed: Ohne PyYAML ist der Test rot, nicht übersprungen. Läuft nicht in der Suite von plattformen/tests oder bootstrap/tests.
S-683: Die Regeltests rufen `main` im Prozess auf. Als Prozess startet der Linter nur dort, wo der Befehl selbst die Aussage ist (`befehl`). Abwägung je Regeltest
und Grund je Prozessstart: internes Dokument (Gleichlauf: internes Dokument)."""
import contextlib
import importlib.util
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[3]
SKRIPT = REPO / "operator" / "uebergabe" / "linter" / "lint_model.py"


def modul():
    """lint_model.py frisch importiert. Ohne PyYAML ein ImportError: rot."""
    angabe = importlib.util.spec_from_file_location("lint_model_im_test", SKRIPT)
    geladen = importlib.util.module_from_spec(angabe)
    angabe.loader.exec_module(geladen)
    return geladen


def linter(*argumente):
    """Ein Lauf im Prozess; Ergebnis wie beim Befehl (returncode, stdout, stderr)."""
    aus, fehler = io.StringIO(), io.StringIO()
    geladen = modul()
    with contextlib.redirect_stdout(aus), contextlib.redirect_stderr(fehler):
        code = geladen.main([str(a) for a in argumente])
    return subprocess.CompletedProcess(argumente, code, aus.getvalue(), fehler.getvalue())


def befehl(*argumente):
    """Der Aufruf als Befehl, wie ihn die Plattform startet (`python3 -I`)."""
    return subprocess.run([sys.executable, "-I", str(SKRIPT), *map(str, argumente)], capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=120)


class LinterAufDemRepo(unittest.TestCase):
    def test_pyyaml_da(self):
        import yaml  # noqa: F401  Ohne PyYAML liefe der Linter nicht; ein ImportError macht den Lauf rot.

    def test_modell_gruen(self):
        """Als Befehl: Das ist die Pflichtprüfung je Story, auch Importe und `-I` gehören dazu."""
        fertig = befehl(REPO)
        self.assertEqual(fertig.returncode, 0, fertig.stdout[-3000:] + fertig.stderr[-1000:])
        self.assertIn("Befunde: 0", fertig.stdout)


class VerblintAufDemRepo(unittest.TestCase):
    """S-615 (G-63 Teil C): org-modell ruft die volle Prüfung Handlung gegen Verb, mit den Nachrichtenwegen aus dem Code (plattformen/verblint.py). Als Befehl
    ohne `-I`, denn das Skript braucht seinen Ordner im Pfad; `-B`, damit im Stand nichts entsteht."""

    def test_s615_org_modell_ruft_verblint(self):
        register = json.loads((REPO / "plattformen" / "verblint.json").read_text(encoding="utf-8"))["handlungen"]
        wege = sum(z.get("verb_art") != "offen" for z in register)
        fertig = subprocess.run([sys.executable, "-B", str(REPO / "plattformen" / "verblint.py")], cwd=REPO, capture_output=True, text=True, encoding="utf-8",
                                errors="replace", env={**os.environ, "PYTHONIOENCODING": "utf-8"}, stdin=subprocess.DEVNULL, timeout=240)
        self.assertEqual(fertig.returncode, 0, fertig.stdout[-3000:] + fertig.stderr[-2000:])
        letzte = fertig.stdout.strip().splitlines()[-1]
        self.assertTrue(letzte.startswith("verblint: 0 Befunde, "), letzte)
        self.assertIn(f", {wege} von {len(register)} Nachrichtenwegen aus dem Code", letzte)


class Hauptschutz(unittest.TestCase):
    """S-683: main-Schutz. Ein Import prüft nichts und beendet den Prozess nicht; der Befehl gibt aus und endet wie `main`."""

    def test_import_prueft_nichts_und_beendet_nicht(self):
        import yaml
        for argumente in (["x"], ["x", str(REPO)]):  # ohne Schutz: Exit 2 beim ersten, ein ganzer Lauf beim zweiten
            with self.subTest(argumente=len(argumente)):
                aus, fehler = io.StringIO(), io.StringIO()
                with mock.patch.object(sys, "argv", argumente), mock.patch.object(yaml, "safe_load", side_effect=AssertionError("Import liest das Modell")), \
                        contextlib.redirect_stdout(aus), contextlib.redirect_stderr(fehler):
                    try:
                        geladen = modul()
                    except SystemExit as ende:  # SystemExit beendete sonst den Testlauf
                        self.fail(f"Import beendet den Prozess: {ende}")
                self.assertTrue(callable(geladen.main))
                self.assertEqual((aus.getvalue(), fehler.getvalue()), ("", ""))

    def test_befehl_mit_befund_endet_mit_1_wie_main(self):
        """Als Befehl: Exit 1 und dieselbe Ausgabe wie im Prozess."""
        with tempfile.TemporaryDirectory() as ordner:
            wurzel = Path(ordner)
            for teil in ("model", "playbooks"):
                shutil.copytree(REPO / teil, wurzel / teil)
            (wurzel / "model" / "verantwortung.yaml").unlink()
            als_befehl, im_prozess = befehl(wurzel), linter(wurzel)
        self.assertEqual(als_befehl.returncode, 1, als_befehl.stdout[-2000:] + als_befehl.stderr[-1000:])
        self.assertIn("LR28: model/verantwortung.yaml fehlt", als_befehl.stdout)
        self.assertEqual((im_prozess.returncode, im_prozess.stdout), (als_befehl.returncode, als_befehl.stdout))

    def test_befehl_mit_falschem_aufruf_endet_mit_2(self):
        """Als Befehl: Exit 2, die Aufrufzeile auf stderr, keine Prüfung."""
        for argumente in ((), (REPO, "--konfig", "x.json")):
            with self.subTest(argumente=len(argumente)):
                fertig = befehl(*argumente)
                self.assertEqual((fertig.returncode, fertig.stdout), (2, ""), fertig.stderr[-1000:])
                self.assertIn("Aufruf: lint_model.py", fertig.stderr)

    def test_jeder_lauf_beginnt_ohne_befunde(self):
        geladen = modul()
        with tempfile.TemporaryDirectory() as ordner, contextlib.redirect_stdout(io.StringIO()) as aus:
            wurzel = Path(ordner)
            for teil in ("model", "playbooks"):
                shutil.copytree(REPO / teil, wurzel / teil)
            self.assertEqual(geladen.main([str(wurzel)]), 1, "die Kopie ohne Mandate hat Befunde")
            aus.seek(0)
            aus.truncate()
            self.assertEqual(geladen.main([str(REPO)]), 0, aus.getvalue()[-3000:])
        self.assertIn("Befunde: 0", aus.getvalue())


class WeckTabelle(unittest.TestCase):
    """LR30 (S-418, Z-38 A-k17): Der Linter meldet eine Weckregel ohne Zeile der Weck-Tabelle. Auf einer Kopie, nie auf dem Repo."""

    def befunde(self, aendern=None, takt_zusatz=""):
        import yaml
        with tempfile.TemporaryDirectory() as ordner:
            wurzel = Path(ordner)
            shutil.copytree(REPO / "model", wurzel / "model")
            shutil.copytree(REPO / "playbooks", wurzel / "playbooks")
            (wurzel / "plattformen").mkdir()
            for datei in ("takt.py", "planung.py"):
                shutil.copy(REPO / "plattformen" / datei, wurzel / "plattformen" / datei)
            with (wurzel / "plattformen" / "takt.py").open("a", encoding="utf-8") as f:
                f.write(takt_zusatz)
            if aendern:
                pfad = wurzel / "model" / "platforms.yaml"
                daten = yaml.safe_load(pfad.read_text(encoding="utf-8"))
                aendern(daten["wecken"])
                pfad.write_text(yaml.safe_dump(daten, allow_unicode=True, sort_keys=False), encoding="utf-8")
            fertig = linter(wurzel)
        return [z for z in fertig.stdout.splitlines() if z.startswith("LR30:")]

    def zeile(self, tabelle, regel):
        return next(z for z in tabelle if z["id"] == regel)

    def test_unveraendert_ohne_befund(self):
        self.assertEqual(self.befunde(), [])

    def test_bremse_fehlt_ungueltig_oder_am_falschen_ort_ist_ein_befund(self):
        """S-461: die Weckbremse steht als Daten an jeder Zeile, die an einer Story weckt, und nur dort."""
        def aendern(t):
            del self.zeile(t, "abnahme")["bremse"]
            self.zeile(t, "umsetzung")["bremse"] = {"hoechstens": 0, "fenster_minuten": 30}
            self.zeile(t, "retry")["bremse"] = {"hoechstens": 3}
            self.zeile(t, "sitzung")["bremse"] = {"hoechstens": 3, "fenster_minuten": 30}
        befunde = self.befunde(aendern)
        self.assertEqual(len(befunde), 4, befunde)
        for regel in ("abnahme", "umsetzung", "retry", "sitzung"):
            self.assertTrue(any(f"Weckregel {regel}: bremse" in z for z in befunde), (regel, befunde))

    def test_weckregel_ohne_zeile_ist_ein_befund(self):
        befunde = self.befunde(lambda t: t.remove(self.zeile(t, "abnahme")))
        self.assertTrue(any("Weckregel abnahme: ohne Zeile der Weck-Tabelle" in z for z in befunde), befunde)

    def test_neue_weckregel_im_code_ohne_zeile_ist_ein_befund(self):
        befunde = self.befunde(takt_zusatz='\n_neu = lambda: _arbeit("erfunden", "a", "G-1", "x")\n')
        self.assertEqual(len(befunde), 1, befunde)
        self.assertIn("Weckregel erfunden (plattformen/takt.py): ohne Zeile", befunde[0])

    def test_ungueltige_zeilen_sind_befunde(self):
        def aendern(t):
            self.zeile(t, "abnahme")["wer"] = "e_po"
            self.zeile(t, "umsetzung")["weckt"] = "ja"
            self.zeile(t, "retry")["wann"] = ""
            self.zeile(t, "feature_leer_tpo")["ab_durchgang"] = 0
            self.zeile(t, "eingang")["decken"] = ["decke"]
            self.zeile(t, "stichtag")["decken"] = ["auto"]
            t.append({"id": "erfunden", "wer": "stab", "weckt": True, "wann": "x"})
            t.append(dict(self.zeile(t, "sitzung")))
        befunde = "\n".join(self.befunde(aendern))
        for teil in ("abnahme: wer e_po", "umsetzung: weckt ist nicht", "retry: wann fehlt", "feature_leer_tpo: ab_durchgang", "eingang: decken fehlt",
                     "stichtag: decken nur bei", "erfunden: der Code kennt sie nicht", "sitzung: Zeile doppelt"):
            self.assertIn(teil, befunde)


class ModellJeArt(unittest.TestCase):
    """LR27 (0.15.0, Baustein a): Der Linter findet Fehler in der Tabelle `arbeit`. Auf einer Kopie von model/ (und playbooks/ für LR26), nie auf dem Repo."""

    def befunde(self, aendern=None, ganz=None):
        import yaml
        with tempfile.TemporaryDirectory() as ordner:
            wurzel = Path(ordner)
            shutil.copytree(REPO / "model", wurzel / "model")
            shutil.copytree(REPO / "playbooks", wurzel / "playbooks")
            pfad = wurzel / "model" / "platforms.yaml"
            daten = yaml.safe_load(pfad.read_text(encoding="utf-8"))
            (ganz or (lambda d: aendern(d["arbeit"])))(daten)
            pfad.write_text(yaml.safe_dump(daten, allow_unicode=True, sort_keys=False), encoding="utf-8")
            fertig = linter(wurzel)
        return [z for z in fertig.stdout.splitlines() if z.startswith("LR27:")], fertig.returncode

    def zeile(self, arbeit, art):
        return next(z for z in arbeit if z["id"] == art)

    def test_unveraendert_ohne_befund(self):
        self.assertEqual(self.befunde(lambda arbeit: None)[0], [], "andere Regeln lesen Dateien außerhalb von model/, deshalb nur LR27")

    def test_nachfolger_falsch_eingetragen(self):
        """Entscheidung 123: altes Modell noch gepinnt, Nachfolger nicht gepinnt, andere Familie."""
        def ganz(daten):
            daten["modell_nachfolger"] = {"claude-opus-5-6": "claude-opus-5-6", "claude-sonnet-5-5": "claude-sonnet-9", "claude-opus-5-5": "claude-sonnet-5-6"}
        befunde, code = self.befunde(ganz=ganz)
        self.assertNotEqual(code, 0)
        for teil in ("claude-opus-5-6: das abgelöste Modell ist noch gepinnt", "Nachfolger claude-sonnet-9 nicht gepinnt",
                     "claude-opus-5-5: Nachfolger claude-sonnet-5-6 aus anderer Familie"):
            self.assertTrue(any(teil in b for b in befunde), (teil, befunde))

    def test_fehler_werden_gefunden(self):
        def aendern(arbeit):
            arbeit.remove(self.zeile(arbeit, "eingang"))
            self.zeile(arbeit, "fachreview").update(regel="hoechstens", modell="claude-sonnet-5-6")
            self.zeile(arbeit, "abnahme")["modell"] = "fremdes-modell"
            self.zeile(arbeit, "umsetzung")["modell"] = "claude-opus-5-6"
            self.zeile(arbeit, "prueflauf")["regel"] = "rolle"
            self.zeile(arbeit, "auftrag")["regel"] = "billig"
            arbeit.append({"id": "erfunden", "regel": "rolle", "grund": "x"})
            arbeit.append(dict(self.zeile(arbeit, "sitzung")))
        befunde, code = self.befunde(aendern)
        self.assertEqual(code, 1)
        for teil in ("Art eingang: fehlt in arbeit", "Art fachreview: letztes Tor", "Art abnahme: modell fremdes-modell nicht gepinnt",
                     "Art umsetzung: modell nur bei hoechstens oder fest", "Art prueflauf: regel code nur und immer", "Art auftrag: regel billig unbekannt",
                     "Art erfunden: erzeugt kein Weg", "Art sitzung: id doppelt"):
            with self.subTest(teil=teil):
                self.assertTrue(any(teil in z for z in befunde), befunde)


class Modellwahl(unittest.TestCase):
    """LR27 (S-420, E-6, R-9, R-30): modellwahl und subagenten. Auf einer Kopie von model/, playbooks/ und mandates/."""

    def befunde(self, aendern, mandatszeile=""):
        import yaml
        with tempfile.TemporaryDirectory() as ordner:
            wurzel = Path(ordner)
            for teil in ("model", "playbooks", "mandates"):
                shutil.copytree(REPO / teil, wurzel / teil)
            if mandatszeile:
                with open(wurzel / "mandates" / "o1-organisation.md", "a", encoding="utf-8") as f:
                    f.write(f"\n{mandatszeile}\n")
            pfad = wurzel / "model" / "platforms.yaml"
            daten = yaml.safe_load(pfad.read_text(encoding="utf-8"))
            aendern(daten)
            pfad.write_text(yaml.safe_dump(daten, allow_unicode=True, sort_keys=False), encoding="utf-8")
            fertig = linter(wurzel)
        return [z for z in fertig.stdout.splitlines() if z.startswith("LR27:")]

    def test_ausnahme_nur_mit_zeile_im_mandat(self):
        def aendern(daten):
            daten["modellwahl"]["ausnahmen"] = [{"agent": "o1-modell-mandate-1", "mandat": "mandates/o1-organisation.md@0.1", "grund": "Probe"}]
        self.assertTrue(any("nennt keine Ausnahme für o1-modell-mandate-1" in z for z in self.befunde(aendern)))
        self.assertEqual(self.befunde(aendern, "Modellausnahme (E-6): o1-modell-mandate-1"), [])

    def test_fehler_werden_gefunden(self):
        def aendern(daten):
            zeile = lambda art: next(z for z in daten["arbeit"] if z["id"] == art)
            zeile("umsetzung")["regel"] = "rolle"
            zeile("abnahme")["modell"] = "claude-opus-5-6"
            zeile("eingang").update(regel="fest")
            daten["modellwahl"].update(mittel="claude-opus-5-6", vertrauensbasis=["erfunden"], ausnahmen=[{"agent": "o1-po"}])
            daten["subagenten"] += [{"typ": "o1-po", "grund": "x"}, {"typ": "Plan", "grund": "x"}]
        befunde = self.befunde(aendern)
        for teil in ("Art umsetzung: regel bau nur und immer", "Art abnahme: stark nur für Prüfer", "Art eingang: fest nur für Prüfer",
                     "mittel und stark verschieden", "vertrauensbasis erfunden ist keine Sicherheitsregel", "braucht agent, mandat und grund",
                     "Typ o1-po nicht erlaubt", "Typ Plan doppelt"):
            with self.subTest(teil=teil):
                self.assertTrue(any(teil in z for z in befunde), befunde)

    def test_ohne_abschnitte_befund(self):
        befunde = self.befunde(lambda daten: (daten.pop("modellwahl"), daten.pop("subagenten")))
        self.assertTrue(any("modellwahl fehlt" in z for z in befunde) and any("subagenten fehlt" in z for z in befunde), befunde)


class Verantwortung(unittest.TestCase):
    """LR28 (0.16.0, Baustein 1): Register der fachlich Verantwortlichen und Playbooks. Auf einer Kopie von model/, playbooks/ und den Modulen in plattformen/."""

    def lauf(self, aendern=None, vorher=None):
        """aendern(eintraege) ändert das Register, vorher(wurzel) die Kopie. Gibt (Befunde LR28, Hinweiszeilen) zurück."""
        import yaml
        with tempfile.TemporaryDirectory() as ordner:
            wurzel = Path(ordner)
            shutil.copytree(REPO / "model", wurzel / "model")
            shutil.copytree(REPO / "playbooks", wurzel / "playbooks")
            (wurzel / "plattformen").mkdir()
            for modul in (REPO / "plattformen").glob("*.py"):
                shutil.copy(modul, wurzel / "plattformen" / modul.name)
            pfad = wurzel / "model" / "verantwortung.yaml"
            if aendern:
                daten = yaml.safe_load(pfad.read_text(encoding="utf-8"))
                aendern(daten["eintraege"])
                pfad.write_text(yaml.safe_dump(daten, allow_unicode=True, sort_keys=False), encoding="utf-8")
            if vorher:
                vorher(wurzel)
            fertig = linter(wurzel)
        zeilen = fertig.stdout.splitlines()
        return [z for z in zeilen if z.startswith("LR28:")], [z for z in zeilen if z.startswith("Hinweis LR28")]

    def eintrag(self, eintraege, element):
        return next(e for e in eintraege if e["element"] == element)

    def test_unveraendert_ohne_befund_mit_gezaehlten_luecken(self):
        befunde, hinweise = self.lauf()
        self.assertEqual(befunde, [])
        self.assertTrue(any(z.startswith("Hinweis LR28: kommissarisch (") for z in hinweise), hinweise)
        self.assertTrue(any(z.startswith("Hinweis LR28: ohne Playbook (") for z in hinweise), hinweise)

    def test_luecke_ist_kein_befund_und_wird_gezaehlt(self):
        """Ein besetztes Element mit Playbook fällt aus beiden Hinweislisten; kommissarisch ohne Playbook bleibt ohne Befund. P1 wird in der Kopie erst
        in die Lücke gesetzt, damit der Test nicht am Bestand des Registers hängt."""
        def luecke(eintraege):
            self.eintrag(eintraege, "P1").update(fachlich_verantwortlich="architekt-kommissarisch", playbook="")

        def besetzt(eintraege):
            luecke(eintraege)
            self.eintrag(eintraege, "P1").update(fachlich_verantwortlich="q1-po", playbook="playbooks/dashboards.md")
        befunde, hinweise = self.lauf(besetzt)
        self.assertEqual(befunde, [])
        befunde_vorher, vorher = self.lauf(luecke)
        self.assertEqual(befunde_vorher, [])
        self.assertIn(" P1,", next(z for z in vorher if z.startswith("Hinweis LR28: kommissarisch")))
        zahl = lambda zeilen, art: int(next(z for z in zeilen if z.startswith(f"Hinweis LR28: {art} (")).split("(")[1].split(")")[0])
        for art in ("kommissarisch", "ohne Playbook"):
            with self.subTest(art=art):
                self.assertEqual(zahl(hinweise, art), zahl(vorher, art) - 1)
        self.assertNotIn(" P1,", next(z for z in hinweise if z.startswith("Hinweis LR28: kommissarisch")))

    def test_fehler_werden_gefunden(self):
        def aendern(eintraege):
            eintraege.remove(self.eintrag(eintraege, "P3"))
            eintraege.append({"element": "P99", "art": "plattform", "fachlich_verantwortlich": "architekt-kommissarisch", "playbook": "", "stand": "2026-11-15"})
            self.eintrag(eintraege, "plattformen/kern.py")["fachlich_verantwortlich"] = "niemand-1"
            self.eintrag(eintraege, "hr")["playbook"] = "playbooks/gibt-es-nicht.md"
            self.eintrag(eintraege, "vorgaben")["playbook"] = "../aussen.md"
            self.eintrag(eintraege, "P5")["stand"] = "15.11.2026"
            eintraege.append(dict(self.eintrag(eintraege, "P2")))
            eintraege.append({"element": "P4", "art": "abteilung", "fachlich_verantwortlich": "architekt-kommissarisch", "playbook": "", "stand": "2026-11-15"})
        befunde, _ = self.lauf(aendern)
        for teil in ("plattform P3: ohne Eintrag", "plattform P99: Element gibt es nicht", "modul plattformen/kern.py: fachlich_verantwortlich niemand-1 unbekannt",
                     "fachgebiet hr: Playbook playbooks/gibt-es-nicht.md fehlt", "fachgebiet vorgaben: Playbook ../aussen.md fehlt",
                     "plattform P5: stand 15.11.2026", "plattform P2: Eintrag doppelt", "Eintrag P4: element fehlt oder art abteilung unbekannt"):
            with self.subTest(teil=teil):
                self.assertTrue(any(teil in z for z in befunde), befunde)

    def test_neues_element_ohne_eintrag_ist_ein_befund(self):
        """Ein neues Modul, ein Prozess im Modell oder eine neue Plattform ohne Eintrag macht den Linter rot; Tests in plattformen/ zählen nicht."""
        import yaml

        def vorher(wurzel):
            (wurzel / "plattformen" / "neu.py").write_text("", encoding="utf-8")
            (wurzel / "plattformen" / "test_neu.py").write_text("", encoding="utf-8")
            (wurzel / "model" / "processes").mkdir()
            (wurzel / "model" / "processes" / "abnahme.yaml").write_text("id: abnahme\n", encoding="utf-8")
            pfad = wurzel / "model" / "platforms.yaml"
            daten = yaml.safe_load(pfad.read_text(encoding="utf-8"))
            daten["platforms"].append({**daten["platforms"][0], "id": "P14"})
            pfad.write_text(yaml.safe_dump(daten, allow_unicode=True, sort_keys=False), encoding="utf-8")
        befunde, _ = self.lauf(vorher=vorher)
        self.assertEqual(sorted(befunde), sorted(["LR28: modul plattformen/neu.py: ohne Eintrag in model/verantwortung.yaml",
                                                  "LR28: plattform P14: ohne Eintrag in model/verantwortung.yaml",
                                                  "LR28: prozess abnahme: ohne Eintrag in model/verantwortung.yaml"]))

    def test_register_fehlt(self):
        befunde, _ = self.lauf(vorher=lambda wurzel: (wurzel / "model" / "verantwortung.yaml").unlink())
        self.assertEqual(befunde, ["LR28: model/verantwortung.yaml fehlt oder ohne Liste eintraege"])


class Testkarte(unittest.TestCase):
    """LR29 (Z-38 A-k24 Teil 1): model/testkarte.yaml. Auf einer Kopie von model/, plattformen/tests und diesem Test (Ziel der Knoten), nie auf dem Repo."""

    def lauf(self, aendern=None, vorher=None, regel="LR29"):
        """aendern(karte) ändert die geladene Testkarte, vorher(wurzel) die Kopie. Gibt (Befunde der Regel, Exit-Code) zurück."""
        import yaml
        with tempfile.TemporaryDirectory() as ordner:
            wurzel = Path(ordner)
            shutil.copytree(REPO / "model", wurzel / "model")
            shutil.copytree(REPO / "playbooks", wurzel / "playbooks")
            shutil.copytree(REPO / "plattformen" / "tests", wurzel / "plattformen" / "tests", ignore=shutil.ignore_patterns("__pycache__"))
            for modul in (REPO / "plattformen").glob("*.py"):
                shutil.copy(modul, wurzel / "plattformen" / modul.name)
            (wurzel / "operator" / "uebergabe" / "linter").mkdir(parents=True)
            shutil.copy(Path(__file__), wurzel / "operator" / "uebergabe" / "linter" / "test_lint_model.py")
            if aendern:
                pfad = wurzel / "model" / "testkarte.yaml"
                karte = yaml.safe_load(pfad.read_text(encoding="utf-8"))
                aendern(karte)
                pfad.write_text(yaml.safe_dump(karte, allow_unicode=True, sort_keys=False), encoding="utf-8")
            if vorher:
                vorher(wurzel)
            fertig = linter(wurzel)
        return [z for z in fertig.stdout.splitlines() if z.startswith(f"{regel}:")], fertig.returncode

    def test_unveraendert_ohne_befund(self):
        befunde, _ = self.lauf()
        self.assertEqual(befunde, [])

    def test_testdatei_ohne_bereich_ist_ein_befund(self):
        """Negativtest: Eine neue Testdatei, die kein Bereich und kein Querschnittsmuster nennt, macht den Linter rot."""
        befunde, code = self.lauf(vorher=lambda wurzel: (wurzel / "plattformen" / "tests" / "test_ohne_bereich.py").write_text("", encoding="utf-8"))
        self.assertEqual(befunde, ["LR29: Testdatei plattformen/tests/test_ohne_bereich.py: ohne Bereich in model/testkarte.yaml"])
        self.assertEqual(code, 1)

    def test_fehlender_knoten_ist_ein_befund(self):
        """Negativtest: Ein Testknoten, den es nicht gibt (Datei, Klasse oder Methode), und ein Teil ohne Knoten sind Befunde."""
        def aendern(karte):
            teile = karte["kriterien"][0]["teile"]
            teile[0]["knoten"].append("plattformen/tests/test_testkarte.py::Testkarte::test_gibt_es_nicht")
            teile[0]["knoten"].append("plattformen/tests/test_gibt_es_nicht.py")
            teile[0]["knoten"].append("plattformen/tests/test_testkarte.py::KlasseGibtEsNicht::test_jede_testdatei_hat_einen_bereich")
            teile[1]["knoten"] = []
        befunde, code = self.lauf(aendern)
        self.assertEqual(code, 1)
        for teil in ("Teil 1a: Knoten plattformen/tests/test_testkarte.py::Testkarte::test_gibt_es_nicht gibt es nicht",
                     "Teil 1a: Knoten plattformen/tests/test_gibt_es_nicht.py gibt es nicht",
                     "Teil 1a: Knoten plattformen/tests/test_testkarte.py::KlasseGibtEsNicht::test_jede_testdatei_hat_einen_bereich gibt es nicht",
                     "Teil 1b: ohne Testknoten"):
            with self.subTest(teil=teil):
                self.assertTrue(any(teil in z for z in befunde), befunde)

    def test_bereich_ohne_treffer_und_fehlender_querschnitt(self):
        def aendern(karte):
            karte["bereiche"][0]["tests"].append("plattformen/tests/test_nie_da_*.py")
            del karte["querschnitt"]["statisch"]
        befunde, code = self.lauf(aendern)
        self.assertEqual(code, 1)
        self.assertTrue(any("Bereich backlog: tests plattformen/tests/test_nie_da_*.py trifft keine Datei" in z for z in befunde), befunde)
        self.assertTrue(any("querschnitt statisch fehlt" in z for z in befunde), befunde)

    def test_zeitlimit_ueber_3600_ist_ein_befund(self):
        """N-10: Ein Zeitlimit über 3600 s in platforms.yaml macht den Linter rot, auch ohne Testkarte."""
        import yaml

        def vorher(wurzel):
            pfad = wurzel / "model" / "platforms.yaml"
            daten = yaml.safe_load(pfad.read_text(encoding="utf-8"))
            next(p for p in daten["pruefungen"] if p["id"] == "org-plattform")["zeitlimit_s"] = 3601
            pfad.write_text(yaml.safe_dump(daten, allow_unicode=True, sort_keys=False), encoding="utf-8")
        befunde, code = self.lauf(vorher=vorher)
        self.assertEqual(code, 1)
        self.assertTrue(any("org-plattform: zeitlimit_s 3601 über 3600 s" in z for z in befunde), befunde)

    def test_prozesse_nur_bei_unittest_discover(self):
        """S-425 (A-k25): `prozesse` ist 1 bis 32 (U14c, vorher 16) und nur bei unittest discover erlaubt (LR22)."""
        import yaml

        for pid, wert, befund in (("org-plattform", 4, False), ("org-plattform", 32, False), ("org-plattform", 33, True), ("org-plattform", True, True),
                                  ("org-plattform-pytest", 4, True)):
            def vorher(wurzel, pid=pid, wert=wert):
                pfad = wurzel / "model" / "platforms.yaml"
                daten = yaml.safe_load(pfad.read_text(encoding="utf-8"))
                next(p for p in daten["pruefungen"] if p["id"] == pid)["prozesse"] = wert
                pfad.write_text(yaml.safe_dump(daten, allow_unicode=True, sort_keys=False), encoding="utf-8")
            with self.subTest(pid=pid, wert=wert):
                befunde, _ = self.lauf(vorher=vorher, regel="LR22")
                self.assertEqual(any(f"Prüfung {pid}: prozesse nur 1 bis 32" in z for z in befunde), befund, befunde)

    def test_u14c_prozesse_max_1_bis_32(self):
        """U14c: `prozesse_max` (Grenze des Standards unter linux und wsl) ist eine ganze Zahl von 1 bis 32; das Repo trägt 32 ohne Befund (LR22)."""
        import yaml

        self.assertEqual(modul().PROZESSE_MAX, 32)
        for wert, befund in ((32, False), (1, False), (0, True), (33, True), (True, True), ("32", True), (None, True)):
            def vorher(wurzel, wert=wert):
                pfad = wurzel / "model" / "platforms.yaml"
                daten = yaml.safe_load(pfad.read_text(encoding="utf-8"))
                daten["prozesse_max"] = wert
                pfad.write_text(yaml.safe_dump(daten, allow_unicode=True, sort_keys=False), encoding="utf-8")
            with self.subTest(wert=wert):
                befunde, _ = self.lauf(vorher=vorher, regel="LR22")
                self.assertEqual(any(z.startswith(f"LR22: prozesse_max {wert} nicht 1 bis 32") for z in befunde), befund, befunde)
        befunde, _ = self.lauf(regel="LR22")
        self.assertEqual(befunde, [])

    def test_ohne_testordner_keine_testdatei_befunde(self):
        """Die Gründungsvorlage hat kein plattformen/tests: Die Testkarte meldet dann keine Dateibefunde."""
        with tempfile.TemporaryDirectory() as ordner:
            wurzel = Path(ordner)
            shutil.copytree(REPO / "model", wurzel / "model")
            shutil.copytree(REPO / "playbooks", wurzel / "playbooks")
            fertig = linter(wurzel)
        self.assertEqual([z for z in fertig.stdout.splitlines() if z.startswith("LR29:")], [])


class Pflichtteams(unittest.TestCase):
    """LR32 (S-493, A-k27, N-13): Ein Modell ohne M2 ist ein Befund. Auf einer Kopie, nie auf dem Repo."""

    def befunde(self, aendern=None):
        """aendern(model) ändert die Kopie. Gibt (Befunde LR32, Exit-Code) zurück; andere Regeln lesen Dateien, die der Kopie fehlen."""
        with tempfile.TemporaryDirectory() as ordner:
            wurzel = Path(ordner)
            for teil in ("model", "playbooks", "mandates"):
                shutil.copytree(REPO / teil, wurzel / teil)
            if aendern:
                aendern(wurzel / "model")
            fertig = linter(wurzel)
        return [z for z in fertig.stdout.splitlines() if z.startswith("LR32:")], fertig.returncode

    def test_unveraendert_ohne_befund(self):
        self.assertEqual(self.befunde()[0], [])

    def test_ohne_teamdatei_ist_ein_befund(self):
        befunde, code = self.befunde(lambda model: (model / "teams" / "M2.yaml").unlink())
        self.assertEqual((befunde, code), (["LR32: Pflichtteam M2: fehlt in model/teams/"], 1))


class E16Kennungen(unittest.TestCase):
    """LR35 (OPL-345, S-1316): Jede E16-Kennung ist höchstens einmal als Tabellenzeile unter decisions/ vergeben. Auf einer Kopie, nie auf dem Repo;
    dass der Stand selbst 0 Befunde hat, prüft LinterAufDemRepo."""

    KOPF = "| Zeile | Handlung |\n|---|---|\n"

    def befunde(self, dateien):
        """dateien: {Pfad relativ zur Wurzel: Inhalt}. Gibt (Befunde LR35, Exit-Code) zurück; andere Regeln lesen Dateien, die der Kopie fehlen."""
        with tempfile.TemporaryDirectory() as ordner:
            wurzel = Path(ordner)
            for teil in ("model", "playbooks"):
                shutil.copytree(REPO / teil, wurzel / teil)
            for pfad, inhalt in dateien.items():
                (wurzel / pfad).parent.mkdir(parents=True, exist_ok=True)
                (wurzel / pfad).write_text(inhalt, encoding="utf-8")
            fertig = linter(wurzel)
        return [z for z in fertig.stdout.splitlines() if z.startswith("LR35:")], fertig.returncode

    def test_doppelt_ueber_unterordner_ist_ein_befund(self):
        befunde, code = self.befunde({"decisions/a.md": self.KOPF + "| E16-18 | x |\n", "decisions/system/b.md": self.KOPF + "| E16-18 | y |\n"})
        self.assertEqual((befunde, code), (["LR35: E16-18: 2-mal als Tabellenzeile vergeben (decisions/a.md:3, decisions/system/b.md:3)"], 1))

    def test_doppelt_in_einer_datei_auch_ausgezeichnet(self):
        befunde, _ = self.befunde({"decisions/a.md": self.KOPF + "| E16-15a | x |\n  | **E16-15a** | y |\n"})
        self.assertEqual(befunde, ["LR35: E16-15a: 2-mal als Tabellenzeile vergeben (decisions/a.md:3, decisions/a.md:4)"])

    def test_verweise_und_verschiedene_kennungen_ohne_befund(self):
        text = ("# E-16, Eintrag E16-18\n\nTabellenzeile: E16-18 in einer anderen Datei. E16-18 bleibt.\n\n" + self.KOPF
                + "| E16-18 | siehe E16-18 |\n| E16-19 | wie | E16-18 |\n| E16-15a | x |\n| E16-15b | y |\n| E16-1 | z |\n")
        self.assertEqual(self.befunde({"decisions/a.md": text, "decisions/b.md": "Verweis auf E16-18 und `| E16-19 |` im Text.\n"})[0], [])

    def test_probeliste_in_notweg_zaehlt_nicht(self):
        zeile = self.KOPF + "| E16-18 | x |\n"
        self.assertEqual(self.befunde({"decisions/a.md": zeile, "plattformen/NOTWEG.md": zeile})[0], [])

    def test_ohne_ordner_decisions_ohne_befund(self):
        self.assertEqual(self.befunde({})[0], [])


if __name__ == "__main__":
    unittest.main()
