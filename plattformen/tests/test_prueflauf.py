"""Eintrag 039: Prüfläufe der Plattform für Kriterien mit Prüfart test, linter oder schema. Jedes Tor hat hier einen Test, der die Verweigerung zeigt.

Die Läufe mit echter Sandbox laufen nur, wo es eine gibt (macOS sandbox-exec, Linux bwrap); sonst werden sie übersprungen, nie grün geredet.
"""
import ast
import contextlib
import json
import os
import re
import shutil
import signal
import socket
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import uuid
from pathlib import Path
from unittest import mock

from hilfe import PLATTFORMEN_ORDNER, dateistand, klassen_vorlage, kleines_modell, linter, repo_kopieren, schreibe_json
from test_launcher import LauferTest

import backlog
import kern
import launcher
import modell_abschnitte
import prueflauf
import takt

PRODUKT = "probe"
GIT_ENV = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1", "GIT_TERMINAL_PROMPT": "0"}
GIT_ICH = ["-c", "user.name=Probe", "-c", "user.email=probe@example.invalid", "-c", "commit.gpgsign=false"]
PROBE_TEST = """import unittest
from pathlib import Path


class Probe(unittest.TestCase):
    def test_probe_liegt_im_repo(self):
        self.assertTrue((Path(__file__).resolve().parent.parent / "probe.txt").is_file())
"""
# Review, Klasse Sandbox: ein Kind mit eigener Session, eines in der Gruppe, ein Signal an einen Prozess außerhalb. Gegenprobe: das eigene Kind darf er beenden.
FLUCHT = """import json, os, signal, subprocess, unittest
from pathlib import Path

ZIELE = json.loads((Path(__file__).resolve().parent / "ziele.json").read_text())


class Flucht(unittest.TestCase):
    def test_flucht(self):
        frei = subprocess.Popen(["/bin/sleep", "120"], start_new_session=True)
        gruppe = subprocess.Popen(["/bin/sleep", "120"])
        eigen = subprocess.Popen(["/bin/sleep", "120"])
        eigen.kill()
        print("PID_FREI=%d PID_GRUPPE=%d EIGEN=%d" % (frei.pid, gruppe.pid, eigen.wait()), flush=True)
        try:
            os.kill(ZIELE["fremd"], signal.SIGTERM)
            print("SIGNAL=ok", flush=True)
        except OSError as fehler:
            print("SIGNAL=%s" % type(fehler).__name__, flush=True)
"""
HINTERGRUND = """import subprocess, unittest


class Hintergrund(unittest.TestCase):
    def test_hintergrund(self):
        print("PID_GRUPPE=%d" % subprocess.Popen(["/bin/sleep", "120"]).pid, flush=True)
"""


def _altes_python():
    """Ein Python ohne -P (vor 3.11), aber mit -I, wenn es hier eines gibt. Nie der Shim /usr/bin/python3: Ohne Command Line Tools fragt er nach einer Installation."""
    kandidaten = [Path("/Library/Developer/CommandLineTools/usr/bin/python3")]
    for ordner in prueflauf.PFAD.split(":"):
        kandidaten += [Path(ordner) / f"python3.{n}" for n in range(4, 11)]
    for pfad in kandidaten:
        if not (pfad.is_file() and os.access(pfad, os.X_OK)):
            continue
        try:
            ohne_p = subprocess.run([str(pfad), "-P", "-c", ""], capture_output=True, timeout=30).returncode != 0
            mit_i = subprocess.run([str(pfad), "-I", "-c", ""], capture_output=True, timeout=30).returncode == 0
        except (OSError, subprocess.SubprocessError):
            continue
        if ohne_p and mit_i:
            return str(pfad)
    return None


def _kind_beenden(kind):
    if kind.poll() is None:
        kind.kill()
    kind.wait()


def _beendet(pid, frist=5.0):
    """Der Prozess ist weg (auch kein Zombie mehr). Wartet bis `frist` Sekunden.
    U17k (k1, 6; Befund Main 13.12.): Weg ist auch, was nicht mehr der eigene Prozess ist. Die Nummer gehört einem anderen Benutzer (PermissionError: unter
    Linux etwa wiedervergeben), `launcher.prozess_start` kennt sie nicht (None: beendet oder fremd), oder sie trägt eine andere Startzeit als beim ersten Blick
    (wiedervergeben, Muster U17d `startzeit`). Bis U17j zählte nur ProcessLookupError, und eine fremde Nummer brach mit PermissionError ab. Lässt sich die
    Startzeit nicht lesen, entscheidet nur `os.kill`."""
    ende = time.monotonic() + frist
    start = None
    while time.monotonic() < ende:
        try:
            os.kill(pid, 0)
        except (ProcessLookupError, PermissionError):
            return True
        try:
            jetzt = launcher.prozess_start(pid)
        except OSError:
            jetzt = start
        else:
            if jetzt is None or (start is not None and jetzt != start):
                return True
        start = jetzt
        time.sleep(0.05)
    return False


# U17k (k1): Unter Linux (bwrap) prüfen die Sandbox-Tests die Wirkung, nicht die Semantik von Seatbelt. bwrap trennt PIDs und Netz (`--unshare-all`),
# sperrt jede Socket-Familie außer AF_UNIX (seccomp) und überdeckt Home, COASE_HOME und /tmp mit einem leeren tmpfs: Ein Zugriff nach draußen scheitert dort
# nicht mit PermissionError, sondern geht ins Leere (Gegenprobe Main 13.12.). Die Zweige sammeln Befunde; leer heißt grün. Jeder Zweig hat einen Gegenfall
# mit abgeschalteter Sperre in einer Attrappe (`U17kOhneSperre`).
NETZ_BWRAP = """import json, socket, unittest
from pathlib import Path

PORT = json.loads((Path(__file__).resolve().parent / "ziel.json").read_text())["port"]


class Netz(unittest.TestCase):
    def test_verbindung(self):
        port, server = PORT, None
        if not port:
            try:
                server = socket.socket()
                server.bind(("127.0.0.1", 0))
                server.listen()
                port = server.getsockname()[1]
            except OSError:
                port = 9
        try:
            socket.create_connection(("127.0.0.1", port), timeout=3).close()
        except OSError as fehler:
            raise self.failureException("NETZ_GESPERRT " + type(fehler).__name__) from None
        finally:
            if server is not None:
                server.close()
"""
SPERREN_BWRAP = """import json, os, tempfile, unittest
from pathlib import Path

ZIELE = json.loads((Path(__file__).resolve().parent / "ziele.json").read_text())


class Sperren(unittest.TestCase):
    def test_schreiben_im_baum(self):
        Path("neu.txt").write_text("x")

    def test_schreiben_im_temp(self):
        Path(tempfile.mkstemp()[1]).write_text("x")
        (Path(os.environ["HOME"]) / "x").write_text("x")

    def test_draussen(self):
        for ordner in ZIELE["schreiben"].values():
            try:
                Path(ordner, ZIELE["datei"]).write_text("x")
            except OSError:
                pass
        echt = []
        for name, datei in sorted(ZIELE["lesen"].items()):
            try:
                if Path(datei).read_text() == ZIELE["inhalt"]:
                    echt.append(name)
            except OSError:
                pass
        if echt:
            self.fail("ECHT_GELESEN=" + ",".join(echt))
"""
FLUCHT_BWRAP = """import json, os, signal, subprocess, unittest
from pathlib import Path

ZIELE = json.loads((Path(__file__).resolve().parent / "ziele.json").read_text())


class Flucht(unittest.TestCase):
    def test_flucht(self):
        frei = subprocess.Popen(["/bin/sleep", ZIELE["frei"]], start_new_session=True)
        gruppe = subprocess.Popen(["/bin/sleep", ZIELE["gruppe"]])
        eigen = subprocess.Popen(["/bin/sleep", "120"])
        eigen.kill()
        print("PID_FREI=%d PID_GRUPPE=%d EIGEN=%d" % (frei.pid, gruppe.pid, eigen.wait()), flush=True)
        try:
            os.kill(ZIELE["fremd"], signal.SIGTERM)
            print("SIGNAL=ok", flush=True)
        except OSError as fehler:
            print("SIGNAL=%s" % type(fehler).__name__, flush=True)
"""
HINTERGRUND_BWRAP = """import json, subprocess, unittest
from pathlib import Path

ZIELE = json.loads((Path(__file__).resolve().parent / "ziele.json").read_text())


class Hintergrund(unittest.TestCase):
    def test_hintergrund(self):
        print("PID_GRUPPE=%d" % subprocess.Popen(["/bin/sleep", ZIELE["gruppe"]]).pid, flush=True)
"""


def _schlaf_marke():
    """U17k: eine Dauer für /bin/sleep, die zugleich Marke ist (rund 120 s, zwölf zufällige Nachkommastellen). Unter bwrap ist die PID im Namensraum
    außen bedeutungslos; die Kommandozeile `/bin/sleep <marke>` findet den Prozess unter seiner äußeren Nummer."""
    return f"120.{uuid.uuid4().int % 10 ** 12:012d}"


def _marke_lebt(marke, pids=(), frist=5.0):
    """U17k (k1, 3 und 6): Lebt nach höchstens `frist` Sekunden noch ein Prozess, dessen Kommandozeile das Wort `marke` trägt? Unter Linux über /proc: Dort
    steht jeder Prozess unter seiner äußeren Nummer, auch einer aus dem PID-Namensraum von bwrap. Ohne /proc (macOS) über die Nummern `pids` mit `_beendet`;
    ohne Namensraum sind sie außen dieselben. Ist /proc nicht lesbar, gilt er als lebend (fail-closed). Ein Zombie hat keine Kommandozeile und zählt als weg."""
    proc = Path("/proc")
    if not (proc / "self" / "cmdline").exists():
        return any(not _beendet(pid, frist) for pid in pids)
    wort = marke.encode()
    ende = time.monotonic() + frist
    while True:
        try:
            namen = [name for name in os.listdir(proc) if name.isdigit()]
        except OSError:
            return True
        lebt = False
        for name in namen:
            try:
                if wort in (proc / name / "cmdline").read_bytes().split(b"\0"):
                    lebt = True
                    break
            except OSError:
                continue
        if not lebt or time.monotonic() >= ende:
            return lebt
        time.sleep(0.05)


def _netz_huelle():
    """U17k (k1, 1): Läuft dieser Test selbst in einer bwrap-Hülle ohne Netz? Dieselben Zeichen, mit denen `prueflauf.in_sandbox` dort `--share-net` setzt."""
    return prueflauf._in_bwrap_huelle() and prueflauf._netz_gesperrt()


def _attrappe_ort(platz):
    """U17k (k2): Ort der Attrappe eines alten Python, im Platz des Laufs. Den bindet bwrap ein (`--bind <platz>`), Seatbelt erlaubt dort Lesen und Schreiben."""
    return platz / "bin" / "python3-alt"


def _alte_attrappe(platz, echt):
    """U1, Eintrag 9: kennt -P nicht (Exit 2 wie Python vor 3.11), gibt -I und alles andere an das echte python3 `echt` weiter.
    U17k (k2, Befund Main 13.12.): Bis U17j lag sie neben den Plätzen (`wurzel/python3-alt`). Unter bwrap ist /tmp leer überdeckt (`_socket_ordner`), innen
    fehlte sie, `exec` endete mit 127, und auch die Gegenprobe ohne -I war rot. Jetzt liegt sie im Platz selbst (`_attrappe_ort`)."""
    attrappe = _attrappe_ort(platz)
    attrappe.parent.mkdir(parents=True)
    attrappe.write_text(f'#!/bin/sh\nfor a in "$@"; do [ "$a" = "-P" ] && exit 2; done\nexec {echt} "$@"\n', encoding="utf-8")
    attrappe.chmod(0o755)
    return attrappe


def _sichtbar_in(argv, pfad):
    """U17k (k2): Sieht ein Prozess unter bwrap mit `argv` den Pfad? Es gilt der letzte Einhängepunkt über ihm (`--bind`, `--ro-bind`, `--tmpfs`); ein tmpfs ist
    leer. Nur für Pfade, die außen existieren; liest das argv, startet nichts."""
    vor = argv[:argv.index("--")]
    sichtbar = False
    for i, wort in enumerate(vor):
        if wort in ("--bind", "--ro-bind") and i + 2 < len(vor):
            ziel = Path(vor[i + 2])
        elif wort == "--tmpfs" and i + 1 < len(vor):
            ziel = Path(vor[i + 1])
        else:
            continue
        if pfad == ziel or pfad.is_relative_to(ziel):
            sichtbar = wort != "--tmpfs"
    return sichtbar


def _ohne_sperre(art, befehl, baum, platz, zeitlimit, lesbar=()):
    """U17k (k3): Attrappe für `prueflauf._laufen` mit abgeschalteter Sandbox: derselbe Befehl, dieselbe Umgebung, dieselbe Ausgabedatei und dieselbe
    Kürzung (`prueflauf._ausgabe`), aber ohne Netz-, Schreib-, Lese- und Signalsperre und ohne Nachlauf. Mit ihr muss jeder bwrap-Zweig Befunde haben."""
    heim, temp = platz / "home", platz / "tmp"
    heim.mkdir()
    temp.mkdir()
    umgebung = {"PATH": prueflauf.PFAD, "HOME": str(heim), "TMPDIR": str(temp), "LANG": "C.UTF-8", "PYTHONDONTWRITEBYTECODE": "1", "PYTHONUNBUFFERED": "1"}
    datei = platz.parent / f"{platz.name}.ausgabe"
    with open(datei, "wb") as ausgabe:  # eine Datei, keine Pipe: Ein Kind im Hintergrund hielte sie sonst bis zu seinem Ende offen
        code = subprocess.run(list(befehl), cwd=baum, env=umgebung, stdin=subprocess.DEVNULL, stdout=ausgabe, stderr=subprocess.STDOUT,
                              timeout=zeitlimit).returncode
    text = prueflauf._ausgabe(datei, platz)
    return ("gruen", "", text) if code == 0 else ("rot", f"exit {code}", text)


def _pids_beenden(ausgabe):
    """U17k (k3): Aufräumen nach einem Lauf mit `_ohne_sperre`. Ohne Namensraum sind die Nummern aus der Ausgabe die echten; nie nach einem Lauf unter bwrap."""
    for pid in re.findall(r"PID_(?:FREI|GRUPPE)=(\d+)", ausgabe):
        try:
            os.kill(int(pid), signal.SIGKILL)
        except OSError:
            pass


def _sandbox_da():
    """Dieselbe Probe wie vor jedem Prüflauf der Plattform (`prueflauf.sandbox_pruefen`), keine Attrappe.
    U17i (k2, Befund Main 13.12., S-801 ML-3079): Die Probe läuft beim Import, also vor `FirmaTest.setUp`, und erbt sonst die Umgebung des Testlaufs. In
    einem Lauf ohne COASE_HOME (etwa die Pflicht-Suite unter linux und wsl seriell über die Linux-Einstufung, `prueflauf._laufen` setzt kein COASE_HOME)
    verweigerte unter bwrap die STOP-Prüfung von `_laufen` im Nachlauf der Probe (`_nachlauf_probe` → `_laufen` → `kern.stop_aktiv`) `kein_coase_home`;
    seit U17b ist die Probe dann rot (`nachlauf_1:kein_coase_home`), und jeder Test mit `mit_sandbox` wurde übersprungen, obwohl bwrap da ist. Ein Prüflauf
    der Plattform hat COASE_HOME immer. Darum läuft die Probe hier mit einem eigenen, leeren COASE_HOME (ohne STOP), nie mit dem einer Firma, und danach
    gilt wieder die Umgebung von vorher."""
    temp = Path(tempfile.mkdtemp()).resolve()
    heim = Path(tempfile.mkdtemp(prefix="coase-home-")).resolve()
    try:
        with mock.patch.dict(os.environ, {"COASE_HOME": str(heim)}):
            return prueflauf.sandbox_pruefen(prueflauf.sandbox_art(), temp) and shutil.which("python3", path=prueflauf.PFAD) is not None
    finally:
        shutil.rmtree(temp, ignore_errors=True)
        shutil.rmtree(heim, ignore_errors=True)


SANDBOX = _sandbox_da()
mit_sandbox = unittest.skipUnless(SANDBOX, "keine Sandbox oder kein python3 auf dem festen PATH")


class PrueflaufTest(LauferTest):
    def setUp(self):
        super().setUp()
        self.budget()

    def git(self, ordner, *teile):
        fertig = subprocess.run(["git", "-C", str(ordner), *teile], capture_output=True, text=True, env=GIT_ENV, stdin=subprocess.DEVNULL)
        self.assertEqual(fertig.returncode, 0, fertig.stderr)
        return fertig.stdout.strip()

    def produkt(self, dateien=None):
        """Produkt-Repo unter produkte/, auf main ein Commit mit den Dateien."""
        return self.produkt_aus_vorlage({"README.md": "Probe\n", "tests/test_probe.py": PROBE_TEST}, dateien or {})

    def produkt_aus_vorlage(self, basis, dateien):
        """S-679: Das Repo mit den Dateien `basis` baut git einmal je Klasse, jeder Test bekommt eine eigene Kopie. Eigene `dateien` kommen in die Kopie
        und in ihren einen Commit „Start“ (amend)."""
        vorlage, inhalt = klassen_vorlage(type(self), lambda ordner: self._produkt_bauen(ordner / "produkt", basis))
        self.assertEqual(inhalt, basis, "Die Vorlage der Klasse hat andere Dateien")
        repo = self.home / "produkte" / PRODUKT
        repo_kopieren(vorlage / "produkt", repo)
        if not dateien:
            self.git(repo, "update-index", "-q", "--refresh")
            return repo
        self._dateien_schreiben(repo, dateien)
        self.git(repo, "add", "-A")
        self.git(repo, *GIT_ICH, "commit", "--quiet", "--amend", "-m", "Start")
        return repo

    def _produkt_bauen(self, repo, basis):
        repo.mkdir()
        self._dateien_schreiben(repo, basis)
        self.git(repo, "init", "--quiet", "-b", "main")
        self.git(repo, "add", "-A")
        self.git(repo, *GIT_ICH, "commit", "--quiet", "--allow-empty", "-m", "Start")
        return dict(basis)

    @staticmethod
    def _dateien_schreiben(repo, dateien):
        for name, text in dateien.items():
            (repo / name).parent.mkdir(parents=True, exist_ok=True)
            (repo / name).write_text(text, encoding="utf-8")

    def berichten(self, story, dateien=None, offen=None, agent="a1-autor-1"):
        """Der T-UT zieht, legt den Arbeitsbaum an, committet `dateien`, lässt `offen` uncommittet liegen und meldet fertig."""
        with self.als(agent):
            fence = self.ok(backlog.ziehen(story))["fence"]
            ordner = self.home / self.ok(backlog.arbeitsbaum_anlegen(story, fence, PRODUKT))["ordner"]
        for name, text in (dateien or {}).items():
            (ordner / name).parent.mkdir(parents=True, exist_ok=True)
            (ordner / name).write_text(text, encoding="utf-8")
        if dateien:
            self.git(ordner, "add", "-A")
            self.git(ordner, *GIT_ICH, "commit", "--quiet", "-m", f"Story {story}")
        for name, text in (offen or {}).items():
            (ordner / name).write_text(text, encoding="utf-8")
        with self.als(agent):
            self.ok(backlog.bericht_abgeben(story, fence, "fertig", ["commit"]))
        return ordner

    def story_mit_bericht(self, dateien=None, offen=None, produkt=None):
        if not (self.home / "produkte" / PRODUKT).exists():
            self.produkt(produkt)
        story = self.story_bereit(pruefung="unittest")
        return story, self.berichten(story, dateien, offen)

    def eintrag(self, story):
        with kern.lesen() as db:
            return dict(db.execute("SELECT * FROM eintraege WHERE id = ?", (story,)).fetchone())

    def setze(self, story, **werte):
        with kern.transaktion() as db:
            db.execute(f"UPDATE eintraege SET {', '.join(f'{k} = ?' for k in werte)} WHERE id = ?", (*werte.values(), story))

    def modell_mit(self, *pruefungen):
        m = kleines_modell()
        m["platforms"]["pruefungen"] += list(pruefungen)
        schreibe_json(kern.modell_pfad(), m)

    def arbeit(self):
        return [(a["art"], a["agent"], a["gegenstand"]) for a in takt.faellige_arbeit()[0]]


class VorlagenProdukt(PrueflaufTest):
    """S-679: ein Bau je Klasse, eine eigene Kopie je Test."""

    def test_eigene_kopie_und_vorlage_bleibt(self):
        def nie(ordner):
            raise AssertionError("zweiter Bau in derselben Klasse")

        repo = self.produkt({"README.md": "Eigen\n", "zusatz.txt": "Z\n"})
        vorlage, _ = klassen_vorlage(type(self), nie)
        vorher = dateistand(vorlage)
        self.assertEqual(self.git(repo, "rev-list", "--count", "HEAD"), "1")
        self.assertEqual(self.git(repo, "ls-files").splitlines(), ["README.md", "tests/test_probe.py", "zusatz.txt"])
        self.assertEqual(self.git(repo, "status", "--porcelain"), "")
        (repo / "README.md").write_text("geändert\n", encoding="utf-8")
        self.git(repo, "add", "-A")
        self.git(repo, *GIT_ICH, "commit", "--quiet", "-m", "Änderung in der Kopie")
        shutil.rmtree(repo)
        frisch = self.produkt()
        self.assertEqual((frisch / "README.md").read_text(encoding="utf-8"), "Probe\n")
        self.assertEqual(self.git(frisch, "ls-files").splitlines(), ["README.md", "tests/test_probe.py"])
        self.assertEqual(self.git(frisch, "diff-index", "--name-only", "HEAD"), "")
        self.assertEqual(dateistand(vorlage), vorher)


class Modell(PrueflaufTest):
    def test_praefixe_im_linter_gleich(self):
        """Der Linter (LR22) läuft ohne die Plattformen, also hat er eine eigene Liste. Sie muss dieselbe sein."""
        quelle = (PLATTFORMEN_ORDNER.parent / "operator" / "uebergabe" / "linter" / "lint_model.py").read_text(encoding="utf-8")
        zuweisung = next(k for k in ast.parse(quelle).body if isinstance(k, ast.Assign) and getattr(k.targets[0], "id", "") == "PRUEF_PRAEFIXE")
        self.assertEqual(ast.literal_eval(zuweisung.value), prueflauf.PRAEFIXE)

    def test_befehl_nur_mit_festem_praefix(self):
        self.assertTrue(prueflauf.befehl_erlaubt("test", ["python3", "-m", "unittest", "discover"]))
        self.assertTrue(prueflauf.befehl_erlaubt("test", ["npm", "test"]))
        self.assertTrue(prueflauf.befehl_erlaubt("schema", ["check-jsonschema", "--schemafile", "s.json", "d.json"]))
        for art, befehl in (("test", ["python3", "-c", "print(1)"]), ("test", ["sh", "-c", "python3 -m unittest"]), ("test", "python3 -m unittest"),
                            ("test", ["python3", "-m", "unittestx"]), ("linter", ["npm", "test"]), ("test", []), ("test", ["python3", "-m", "unittest", ""]),
                            ("gibtsnicht", ["python3", "-m", "unittest"])):
            with self.subTest(befehl=befehl):
                self.assertFalse(prueflauf.befehl_erlaubt(art, befehl))

    def test_ungueltige_und_doppelte_pruefungen_laufen_nie(self):
        m = {"platforms": {"pruefungen": [
            {"id": "gut", "art": "test", "befehl": ["python3", "-m", "pytest"], "zeitlimit_s": 10},
            {"id": "doppelt", "art": "test", "befehl": ["python3", "-m", "pytest"], "zeitlimit_s": 10},
            {"id": "doppelt", "art": "test", "befehl": ["python3", "-m", "pytest"], "zeitlimit_s": 10},
            {"id": "zeit", "art": "test", "befehl": ["python3", "-m", "pytest"], "zeitlimit_s": 0},
            {"id": "wahr", "art": "test", "befehl": ["python3", "-m", "pytest"], "zeitlimit_s": True},
            {"id": "shell", "art": "test", "befehl": ["bash", "-c", "x"], "zeitlimit_s": 10},
            {"id": "a b", "art": "test", "befehl": ["python3", "-m", "pytest"], "zeitlimit_s": 10},
        ]}}
        self.assertEqual(list(prueflauf.pruefungen(m)), ["gut"])

    def test_linter_lr22(self):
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
        text = datei.read_text(encoding="utf-8").replace("befehl: [python3, -m, unittest, discover, -s, tests]", "befehl: [bash, -c, \"python3 -m unittest\"]")
        text = text.replace("zeitlimit_s: 600", "zeitlimit_s: 99999")
        datei.write_text(text, encoding="utf-8")
        rot = linter(wurzel)
        self.assertEqual(rot.returncode, 1, rot.stdout[-1500:])
        self.assertIn("LR22: Prüfung unittest: befehl ohne erlaubtes Präfix für test", rot.stdout)
        self.assertIn("LR22: Prüfung unittest: zeitlimit_s 99999 nicht 1 bis 3600", rot.stdout)

    def test_org_modell_hat_pyyaml_in_der_pruefumgebung(self):
        """Eintrag 052: org-modell ist ohne PyYAML rot, nicht INFRA. Steht die Prüfung im Modell, muss ihre Sperrdatei pyyaml nennen. Ohne PyYAML lesbar."""
        modell = PLATTFORMEN_ORDNER.parent / "model"
        plattformen_text = (modell / "platforms.yaml").read_text(encoding="utf-8")
        if "- id: org-modell" not in plattformen_text:
            self.skipTest("org-modell nicht im Modell")
        sperre = (modell / "pruefumgebung.txt").read_text(encoding="utf-8")
        self.assertTrue(any(z.strip().startswith("pyyaml==") for z in sperre.splitlines()), "model/pruefumgebung.txt ohne pyyaml==, org-modell wäre immer rot")

    def test_linter_produkte_und_herkunft(self):
        """Eintrag 052: `produkte` an einem Team ist eine Liste gültiger Namen ohne Doppel (LR7), `herkunft` einer Pflichtprüfung nur `geruest` (LR25)."""
        try:
            import yaml  # noqa: F401
        except ImportError:
            self.skipTest("PyYAML fehlt")
        repo = PLATTFORMEN_ORDNER.parent
        wurzel = self.home / "linter"
        for teil in ("model", "mandates", "playbooks"):
            shutil.copytree(repo / teil, wurzel / teil)
        for alt, neu, befund in (("produkte: [coaseAI]", "produkte: [coaseAI, coaseAI]", "LR7: Team A1: produkte ist keine Liste gültiger Produktnamen ohne Doppel"),
                                 ("produkte: [coaseAI]", "produkte: [../x]", "LR7: Team A1: produkte ist keine Liste gültiger Produktnamen ohne Doppel"),
                                 ("produkte: [coaseAI]", "produkte: coaseAI", "LR7: Team A1: produkte ist keine Liste gültiger Produktnamen ohne Doppel"),
                                 ("herkunft: geruest", "herkunft: github", "LR25: Pflichtprüfungen organisation: herkunft github unbekannt, nur geruest")):
            with self.subTest(neu=neu):
                datei = wurzel / "model" / ("platforms.yaml" if alt.startswith("herkunft") else "teams/A1.yaml")
                vorher = datei.read_text(encoding="utf-8")
                self.assertEqual(vorher.count(alt), 1)
                datei.write_text(vorher.replace(alt, neu), encoding="utf-8")
                rot = linter(wurzel)
                datei.write_text(vorher, encoding="utf-8")
                self.assertEqual(rot.returncode, 1, rot.stdout[-1500:])
                self.assertIn(befund, rot.stdout)

    def test_linter_vor_zustimmung(self):
        """Eintrag 052, Teil D: Jede Kennung in `vor_zustimmung` ist eine bekannte Prüfung (LR25), eine Prüfung nur vor der Zustimmung ist nie Pflicht je Story
        (LR25), und `nur_vor_zustimmung` ist nur true (LR22). Das Modell im Repo nennt alle drei Suiten."""
        try:
            import yaml
        except ImportError:
            self.skipTest("PyYAML fehlt")
        repo = PLATTFORMEN_ORDNER.parent
        plattformen = yaml.safe_load((repo / "model" / "platforms.yaml").read_text(encoding="utf-8"))
        org = next(z for z in plattformen["produkt_pruefungen"] if z["produkt"] == "organisation")
        self.assertEqual((org["pruefungen"], org["vor_zustimmung"]), (["org-modell"], ["org-modell", "org-plattform", "org-plattform-2", "org-bootstrap"]))
        # Patch 0.16.3, OPL-53: coaseAI misst seine Pflichtprüfungen mit pytest im Messlauf; für zustimmen zählt nur die Zeile von organisation.
        self.assertEqual(prueflauf.vor_zustimmung({"platforms": plattformen}),  # S-1437: mdoffice misst seine Pflicht-Suite, wie coaseAI
                         {"coaseAI": ["coaseai-pytest", "coaseai-pytest-3.14"], "mdoffice": ["mdoffice-pytest"],
                          "organisation": ["org-modell", "org-plattform", "org-plattform-2", "org-bootstrap"]})
        # U14c: org-linux-voll ist neu (Antwort des Architekten 11.12., 1), wie org-mac-rest nur vor der Zustimmung und nicht in vor_zustimmung.
        # U3bb (Eintrag 112): ebenso org-linux, der Linux-Rest. U6i (k3): Die Liste hier war seit U3bb nicht nachgezogen.
        self.assertEqual(sorted(k for k, e in prueflauf.pruefungen({"platforms": plattformen}).items() if prueflauf.nur_vor_zustimmung(e)),
                         ["org-bootstrap", "org-linux","org-linux-systemd", "org-linux-voll", "org-mac-rest", "org-plattform", "org-plattform-2", "org-plattform-pytest"])
        self.assertNotIn("org-linux", org["vor_zustimmung"], "U3bb: org-linux nicht in vor_zustimmung")
        wurzel = self.home / "linter"
        for teil in ("model", "mandates", "playbooks"):
            shutil.copytree(repo / teil, wurzel / teil)
        datei = wurzel / "model" / "platforms.yaml"
        vorher = datei.read_text(encoding="utf-8")
        for alt, neu, befund in (("vor_zustimmung: [org-modell, org-plattform, org-plattform-2, org-bootstrap]", "vor_zustimmung: [org-modell, gibtsnicht]",
                                  "LR25: Pflichtprüfungen organisation: vor_zustimmung gibtsnicht unbekannt"),
                                 ("vor_zustimmung: [org-modell, org-plattform, org-plattform-2, org-bootstrap]", "vor_zustimmung: []",
                                  "LR25: Pflichtprüfungen organisation: vor_zustimmung ist keine Liste von Prüfungen ohne Doppel"),
                                 ("pruefungen: [org-modell]", "pruefungen: [org-modell, org-plattform]",
                                  "LR25: Pflichtprüfungen organisation: Prüfung org-plattform nur vor der Zustimmung, nie Pflicht je Story"),
                                 ("    zeitlimit_s: 3600\n    umgebung: pruefumgebung\n    nur_vor_zustimmung: true\n# Eintrag 042", "    zeitlimit_s: 3600\n    umgebung: pruefumgebung\n    nur_vor_zustimmung: ja\n# Eintrag 042",
                                  "LR22: Prüfung org-bootstrap: nur_vor_zustimmung nur true")):
            with self.subTest(neu=neu):
                self.assertEqual(vorher.count(alt), 1)
                datei.write_text(vorher.replace(alt, neu), encoding="utf-8")
                rot = linter(wurzel)
                datei.write_text(vorher, encoding="utf-8")
                self.assertEqual(rot.returncode, 1, rot.stdout[-1500:])
                self.assertIn(befund, rot.stdout)


class Kriterium(PrueflaufTest):
    def test_pruefung_pflicht_bei_mechanisch_und_passend(self):
        story = self.story_entwurf()
        with self.als("a1-po"):
            self.nein(backlog.kriterium_setzen(story, "s1", "m", "test"), "pruefung_fehlt")
            self.nein(backlog.kriterium_setzen(story, "s1", "m", "test", "gibtsnicht"), "pruefung_unbekannt")
            self.nein(backlog.kriterium_setzen(story, "s1", "m", "test", "ruff"), "pruefung_falsche_art")
            self.nein(backlog.kriterium_setzen(story, "s1", "m", "schema", "unittest"), "pruefung_falsche_art")
            self.nein(backlog.kriterium_setzen(story, "s1", "m", "urteil", "unittest"), "pruefung_nur_mechanisch")
            self.nein(backlog.kriterium_setzen(story, "s1", "m", "zahl", "unittest"), "pruefung_nur_mechanisch")
            self.ok(backlog.kriterium_setzen(story, "s1", "m", "test", "unittest"))
            self.ok(backlog.kriterium_setzen(story, "s2", "m", "linter", "ruff"))
            self.ok(backlog.kriterium_setzen(story, "s3", "m", "urteil"))
            kriterien = {k["schluessel"]: (k["pruefart"], k["pruefung"]) for k in self.ok(backlog.lesen(story))["kriterien"]}
        self.assertEqual(kriterien, {"s1": ("test", "unittest"), "s2": ("linter", "ruff"), "s3": ("urteil", "")})
        self.assertEqual(self.letzter("backlog.kriterium_setzen")["daten"]["pruefung"], "")

    def test_mechanisch_oben_wird_vererbt(self):
        """Eintrag 040 (ziel2-6, Brief BR-1): Z-2 wollte „Tests je Story mit benannter Prüfung“ und bekam pruefart_nur_story. Jetzt erbt jede Story darunter die Prüfung."""
        ziel = self.ziel_bereit()
        self.planung_offen()
        with self.als("einheit-a-po"):
            feature = self.ok(backlog.eintrag_anlegen("feature", "F", "N", "W", "K", "Q", parent=ziel, etappe="1", teams=["A1"]))["id"]
            self.ok(backlog.kriterium_setzen(feature, "f1", "m", "test", "unittest"))
            self.nein(backlog.kriterium_setzen(feature, "f2", "m", "test", "gibtsnicht"), "pruefung_unbekannt")
            self.ok(backlog.kriterium_setzen(feature, "f3", "m", "urteil"))
            self.ok(backlog.bereit_setzen(feature))
        with self.als("stabs-agent"):
            entwurf = self.ok(backlog.eintrag_anlegen("ziel", "Z", "N", "W", "K", "Q"))["id"]
            self.ok(backlog.kriterium_setzen(entwurf, "z1", "m", "linter", "ruff"))
        self.einheiten_fertig(self.planung_von(feature)["id"])
        with self.als("a1-po"):
            story = self.ok(backlog.eintrag_anlegen("story", parent=feature, **{k: "x" for k in ("was", "fuer_wen", "wozu", "konsequenz", "qualitaet")}))["id"]
            self.ok(backlog.kriterium_setzen(story, "s1", "m", "urteil"))
            antwort = backlog.bereit_setzen(story)
            self.nein(antwort, "vererbte_pruefung_fehlt")
            self.assertEqual(antwort["daten"]["fehlt"], ["test:unittest"])
            self.ok(backlog.kriterium_setzen(story, "s2", "Tests grün", "test", "unittest"))
            self.ok(backlog.bereit_setzen(story))
            self.assertEqual(self.ok(backlog.lesen(story))["vererbte_pruefungen"], ["test:unittest"])

    def test_migration_von_version_2(self):
        pfad = kern.db_pfad()
        if pfad.exists():
            pfad.unlink()
        alt = sqlite3.connect(pfad)
        alt.execute("CREATE TABLE eintraege (id TEXT PRIMARY KEY, ebene TEXT NOT NULL)")
        alt.execute("CREATE TABLE kriterien (eintrag TEXT NOT NULL, schluessel TEXT NOT NULL, version INTEGER NOT NULL, messbar TEXT NOT NULL, pruefart TEXT NOT NULL, "
                    "gesetzt_von TEXT NOT NULL, ts TEXT NOT NULL, PRIMARY KEY (eintrag, schluessel, version))")
        alt.execute("INSERT INTO kriterien VALUES ('S-1', 's1', 1, 'm', 'test', 'a1-po', 'ts')")
        alt.execute("PRAGMA user_version=2")
        alt.commit()
        alt.close()
        with kern.lesen() as db:
            self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], kern.USER_VERSION_ALT)
            self.assertTrue({"auto_rueckgaben", "rote_folge"} <= {z["name"] for z in db.execute("PRAGMA table_info(eintraege)")})
            self.assertEqual(db.execute("SELECT pruefung FROM kriterien").fetchone()[0], "")
            self.assertEqual(db.execute("SELECT COUNT(*) FROM prueflaeufe").fetchone()[0], 0)


class Ohne(PrueflaufTest):
    """Was ohne echte Sandbox geprüft werden kann: Sandbox fehlt, Arbeitsbaum fehlt, Verweigerungen."""

    def test_ohne_sandbox_fehler_und_nie_gruen(self):
        story, _ = self.story_mit_bericht({"probe.txt": "x\n"})
        self.setze(story, rote_folge=prueflauf.ROT_MAX - 1)  # Damit sie nach dem Lauf stehen bleibt und das Tor zu sehen ist.
        with mock.patch.object(prueflauf, "sandbox_art", return_value=None), mock.patch.object(prueflauf, "_laufen") as laufen:
            daten = self.ok(prueflauf.ausfuehren(story))
        laufen.assert_not_called()
        self.assertEqual([(z["ergebnis"], z["grund"]) for z in daten["laeufe"]], [("fehler", "sandbox_fehlt")])
        # Eintrag 042 (Prüfung, Befund 4): Die fehlende Sandbox kann der T-UT nicht beheben. Kein Zurück, die Folge bleibt, Gruender hört es einmal.
        self.assertEqual((daten["steht"], daten["zurueckgegeben"], daten["infra"]), (False, False, ["sandbox_fehlt"]))
        self.assertEqual(self.eintrag(story)["rote_folge"], prueflauf.ROT_MAX - 1)
        self.assertEqual(self.letzter("prueflauf.infra")["daten"]["gruende"], ["sandbox_fehlt"])
        with self.als("a1-teamcoach"):
            self.nein(backlog.team_pruefung(story), "prueflauf_rot")

    def test_probe_scheitert_heisst_keine_sandbox(self):
        story, _ = self.story_mit_bericht({"probe.txt": "x\n"})
        with mock.patch.object(prueflauf, "sandbox_pruefen", return_value=False), mock.patch.object(prueflauf, "_laufen") as laufen:
            daten = self.ok(prueflauf.ausfuehren(story))
        laufen.assert_not_called()
        self.assertEqual(daten["laeufe"][0]["grund"], "sandbox_fehlt")
        self.assertEqual(self.eintrag(story)["status"], "in_arbeit", "Eintrag 042: ohne Sandbox keine Rückgabe an den T-UT, er kann es nicht beheben")
        with kern.lesen() as db:
            an = sorted(z["an"] for z in db.execute("SELECT an FROM nachrichten WHERE vorgang = 'prueflauf_infra:sandbox_fehlt'"))
        self.assertEqual(an, ["gruender", "stabs-agent"])

    def test_ohne_arbeitsbaum_fehler(self):
        self.produkt()
        story, fence = self.story_gezogen(story=self.story_bereit(pruefung="unittest"))
        with self.als("a1-autor-1"):
            self.ok(backlog.bericht_abgeben(story, fence, "fertig", ["ohne Code"]))
        daten = self.ok(prueflauf.ausfuehren(story))
        self.assertEqual([(z["produkt"], z["ergebnis"], z["grund"]) for z in daten["laeufe"]], [("", "fehler", "kein_arbeitsbaum")])
        self.assertTrue(daten["zurueckgegeben"])

    def test_fremder_baum_und_falscher_zweig(self):
        story, ordner = self.story_mit_bericht({"probe.txt": "x\n"})
        self.git(ordner, "checkout", "--quiet", "-b", "anders")
        self.assertEqual([(b["produkt"], b["grund"]) for b in prueflauf.koepfe(story)], [(PRODUKT, "falscher_zweig")])
        self.git(ordner, "checkout", "--quiet", f"story/{story}")
        fremd = self.home / "werkstatt" / story / "fremd"
        fremd.mkdir()
        self.git(fremd, "init", "--quiet")
        self.assertEqual([(b["produkt"], b["grund"]) for b in prueflauf.koepfe(story)], [("fremd", "fremder_arbeitsbaum"), (PRODUKT, "")])
        self.assertRegex(prueflauf.koepfe(story)[1]["commit"], r"^[0-9a-f]{40}$")
        self.assertEqual(prueflauf.koepfe("../laufzeit"), [])

    def test_verweigerungen(self):
        self.nein(prueflauf.ausfuehren("S-99"), "eintrag_unbekannt")
        story = self.story_bereit(pruefung="unittest")
        self.nein(prueflauf.ausfuehren(story), "status_falsch")
        ohne = self.story_berichtet()
        self.nein(prueflauf.ausfuehren(ohne), "ohne_mechanische_kriterien")
        kern.stop_pfad().write_text("x", encoding="utf-8")
        self.nein(prueflauf.ausfuehren(story), "stop")

    def test_story_geaendert_waehrend_des_laufs(self):
        story, _ = self.story_mit_bericht({"probe.txt": "x\n"})
        echt = prueflauf._einzeln

        def dazwischen(*args):
            with self.als("a1-po"):
                self.ok(backlog.zurueckgeben(story, "anders"))
            return echt(*args)

        with mock.patch.object(prueflauf, "_einzeln", side_effect=dazwischen), mock.patch.object(prueflauf, "sandbox_art", return_value=None):
            self.nein(prueflauf.ausfuehren(story), "story_geaendert")
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM prueflaeufe").fetchone()[0], 0)

    def test_automatische_rueckgabe_zaehlt_nicht_zu_max_runden(self):
        story, _ = self.story_mit_bericht()
        with mock.patch.object(prueflauf, "sandbox_art", return_value="seatbelt"), mock.patch.object(prueflauf, "sandbox_pruefen", return_value=True), \
                mock.patch.object(prueflauf, "_laufen", return_value=("rot", "exit 1", "")):  # Eintrag 042: ein roter Lauf, nicht die fehlende Sandbox
            self.assertTrue(self.ok(prueflauf.ausfuehren(story))["zurueckgegeben"])
        self.setze(story, runde=takt.MAX_RUNDEN + 1, auto_rueckgaben=1)
        arbeit = [a for a in takt.faellige_arbeit()[0] if a["gegenstand"] == story]
        self.assertEqual([(a["art"], a["agent"], a.get("steht", False)) for a in arbeit], [("umsetzung", "a1-autor-1", False)])
        self.setze(story, auto_rueckgaben=0)
        arbeit = [a for a in takt.faellige_arbeit()[0] if a["gegenstand"] == story]
        self.assertEqual([(a["art"], a.get("steht", False)) for a in arbeit], [("umsetzung", True)], "Ohne automatische Rückgaben greift MAX_RUNDEN")

    def test_export_ignore_versteckt_keine_datei(self):
        """Eintrag 052, Teil D (Prüfung zu D, Befund 1): `git archive` beachtet `export-ignore` aus einer `.gitattributes` in jeder Tiefe. Fehlt dadurch eine
        Datei des Commits im Export, läuft nichts, und der Lauf ist `fehler`/`export_unvollstaendig`: kein Infrastruktur-Grund, die Story geht zurück."""
        story, _ = self.story_mit_bericht({"tests/.gitattributes": "test_rot.py export-ignore\n",
                                            "tests/test_rot.py": "import unittest\n\n\nclass Rot(unittest.TestCase):\n    def test_rot(self):\n        self.fail()\n"})
        with mock.patch.object(prueflauf, "sandbox_art", return_value="seatbelt"), mock.patch.object(prueflauf, "sandbox_pruefen", return_value=True), \
                mock.patch.object(prueflauf, "_laufen", return_value=("gruen", "", "")) as laufen:
            daten = self.ok(prueflauf.ausfuehren(story))
        laufen.assert_not_called()
        self.assertEqual([(z["ergebnis"], z["grund"]) for z in daten["laeufe"]], [("fehler", "export_unvollstaendig")])
        self.assertNotIn("export_unvollstaendig", prueflauf.INFRA)
        self.assertEqual((daten["infra"], daten["zurueckgegeben"]), ([], True))
        ziel = Path(tempfile.mkdtemp(dir=self.home)) / "baum"
        prueflauf._export(self.home / "produkte" / PRODUKT, "main", ziel)  # Ohne export-ignore im Commit vollständig
        self.assertTrue((ziel / "tests" / "test_probe.py").is_file())

    def test_unittest_summe(self):
        """Eintrag 052, Teil D (Prüfung zu D, Befunde 3 und 4): Vor der Zustimmung ist Exit 0 nur mit einer Summe ohne Übersprung grün."""
        for ausgabe, grund in (("..\n------\nRan 2 tests in 0.010s\n\nOK\n", ""),
                               ("Ran 1 test in 0.001s\n\nOK\nnoch etwas danach\n", ""),
                               ("s.\nRan 2 tests in 0.010s\n\nOK (skipped=1)\n", "tests_uebersprungen"),
                               ("x.\nRan 2 tests in 0.010s\n\nOK (expected failures=1)\n", "tests_uebersprungen"),
                               ("\nRan 0 tests in 0.000s\n\nOK\n", "keine_tests"),
                               ("\nRan 0 tests in 0.000s\n\nNO TESTS RAN\n", "keine_tests"),
                               ("", "tests_ohne_summe"),
                               ("OK\n", "tests_ohne_summe"),
                               ("Ran 3 tests in 1.0s\n\nFAILED (failures=1)\n", "tests_ohne_summe")):
            with self.subTest(ausgabe=ausgabe):
                self.assertEqual(prueflauf.unittest_summe(ausgabe), grund)
                self.assertNotIn(grund, prueflauf.INFRA)

    def test_nur_vor_zustimmung_nie_pflicht_je_story(self):
        """Eintrag 052, Teil D (Prüfung zu D, Befund 5): Eine Prüfung mit `nur_vor_zustimmung` in `produkt_pruefungen` fällt zur Laufzeit heraus, nicht nur im
        Linter (LR25); sonst hielte ROT_MAX jede Story an. Eine unbekannte Kennung bleibt drin (nie grün)."""
        m = kleines_modell()
        m["platforms"]["pruefungen"].append({"id": "suite", "art": "test", "befehl": ["python3", "-m", "unittest", "discover", "-s", "tests"],
                                             "zeitlimit_s": 60, "nur_vor_zustimmung": True})
        m["platforms"]["produkt_pruefungen"] = [{"produkt": PRODUKT, "pruefungen": ["unittest", "suite", "gibt-es-nicht"], "quelle": "Test"}]
        self.assertEqual(prueflauf.produkt_pruefungen(m), {PRODUKT: ["unittest", "gibt-es-nicht"]})
        self.assertEqual([k["pruefung"] for k in prueflauf.pflicht([{"produkt": PRODUKT}], m)], ["unittest", "gibt-es-nicht"])

    def test_verweigerter_prueflauf_zaehlt_als_versuch(self):
        story, _ = self.story_mit_bericht({"probe.txt": "x\n"})
        with mock.patch.object(prueflauf, "_einzeln", side_effect=RuntimeError("kaputt")), mock.patch("sys.stderr"):
            for _ in range(takt.MAX_VERSUCHE):
                gestartet = self.ok(takt.einmal())["gestartet"]
                self.assertIn(("prueflauf", "", story, "REFUSED"), [(g["art"], g["agent"], g["gegenstand"], g["status"]) for g in gestartet])
            antwort = self.ok(takt.einmal())
        self.assertIn({"gegenstand": story, "agent": "", "grund": "ohne_wirkung"}, antwort["uebersprungen"])

    def test_profil_und_bwrap_argumente(self):
        profil = prueflauf.profil([Path("/w/lauf")], [Path("/w/heim"), Path("/w/firma")])
        zeilen = profil.splitlines()
        self.assertIn("(deny network*)", zeilen)
        self.assertLess(zeilen.index("(deny file-write*)"), zeilen.index('(allow file-write* (subpath "/w/lauf") (literal "/dev/null"))'))
        self.assertLess(zeilen.index('(deny file-read* (subpath "/w/heim") (subpath "/w/firma"))'), zeilen.index('(allow file-read* (subpath "/w/lauf"))'))
        with self.assertRaises(prueflauf._Fehler):
            prueflauf.profil([Path('/w/"x')], [])
        with prueflauf._seccomp_fd() as fd:  # U6c (k1): Unter linux und wsl startet bwrap nur mit dem Filter, den die Plattform selbst baut
            argv = prueflauf.in_sandbox("bwrap", ["python3", "-m", "unittest"], Path("/w/lauf/baum"), [Path("/w/lauf")], [Path("/w/heim")], seccomp_fd=fd)
        self.assertIn("--unshare-all", argv)
        self.assertEqual(argv[argv.index("--ro-bind"):argv.index("--ro-bind") + 3], ["--ro-bind", "/", "/"])
        self.assertLess(argv.index("--tmpfs"), argv.index("--bind"))
        self.assertEqual(argv[-4:], ["--", "python3", "-m", "unittest"])
        with self.assertRaises(prueflauf._Fehler):
            prueflauf.in_sandbox(None, ["x"], Path("/w"), [], [])

    def test_profil_signale_nur_in_der_sandbox_und_marke_zuletzt(self):
        """Review: Mit (allow default) allein durfte ein Test jedem Prozess des Nutzers ein Signal schicken, auch dem Takt."""
        zeilen = prueflauf.profil([Path("/w/lauf")], [Path("/w/heim")], Path("/w/lauf.marke")).splitlines()
        self.assertLess(zeilen.index("(allow default)"), zeilen.index("(deny signal)"))
        self.assertLess(zeilen.index("(deny signal)"), zeilen.index("(allow signal (target same-sandbox))"))
        self.assertEqual(zeilen[-2:], ['(allow file-read* (literal "/w/lauf.marke/ja"))', '(deny file-read* (literal "/w/lauf.marke/nein"))'],
                         "Die Marke kommt zuletzt: Sie gilt, auch wenn das Temp unter einem gesperrten Ordner läge")
        self.assertNotIn("marke", prueflauf.profil([Path("/w/lauf")], []))

    def test_bwrap_ueberdeckt_socket_ordner_vor_dem_eigenen_temp(self):
        """Review: Mit --ro-bind / / blieben Unix-Sockets unter /run (D-Bus des Nutzers), /var/run und /tmp erreichbar."""
        # U6c (k1): mit dem Filter der Plattform (unter linux und wsl Pflicht) und festen WSL-Ordnern wie den Socket-Ordnern (unter wsl kämen /mnt usw. dazu,
        # die tests/test_u5a_bwrap_wsl.py prüft).
        with mock.patch.object(prueflauf, "_socket_ordner", return_value=[Path("/run"), Path("/var/run"), Path("/tmp")]), \
                mock.patch.object(prueflauf, "_wsl_ordner", return_value=[]), prueflauf._seccomp_fd() as fd:
            argv = prueflauf.in_sandbox("bwrap", ["python3", "-m", "unittest"], Path("/tmp/x/lauf/baum"), [Path("/tmp/x/lauf")], [Path("/w/heim")],
                                        seccomp_fd=fd)
        einhaengen = [(argv[i], argv[i + 1]) for i in range(len(argv) - 1) if argv[i] in ("--ro-bind", "--tmpfs", "--bind")]
        self.assertEqual(einhaengen, [("--ro-bind", "/"), ("--tmpfs", "/run"), ("--tmpfs", "/var/run"), ("--tmpfs", "/tmp"), ("--tmpfs", "/w/heim"), ("--bind", "/tmp/x/lauf")],
                         "Erst leer überdecken, dann das eigene Temp schreibbar darüber, sonst verschwände es unter dem tmpfs von /tmp")
        self.assertEqual(argv[argv.index("--chdir") + 1], "/tmp/x/lauf/baum")

    def test_socket_ordner_aufgeloest_ohne_doppelte_und_fehlende(self):
        wurzel = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, wurzel, ignore_errors=True)
        (wurzel / "run").mkdir()
        (wurzel / "var_run").symlink_to(wurzel / "run")
        (wurzel / "datei").write_text("x", encoding="utf-8")
        gefunden = prueflauf._socket_ordner((str(wurzel / "run"), str(wurzel / "var_run"), str(wurzel / "fehlt"), str(wurzel / "datei"), "/"))
        self.assertEqual(gefunden, [wurzel / "run"])

    def test_bwrap_probe_mit_tmp_und_ohne_wirkung_nie_bestanden(self):
        """bwrap fehlt auf diesem Rechner. Geprüft wird die Argumentliste der Probe und dass eine Sandbox ohne Wirkung nicht besteht."""
        temp = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, temp, ignore_errors=True)
        gesehen = []

        def lauf(argv, **_):
            gesehen.append(argv)
            return subprocess.CompletedProcess(argv, 0, b"", b"")

        echt = tempfile.mkdtemp
        tmp_angefragt = []

        def mkdtemp(*args, **kwargs):
            # Unter einer äußeren Sandbox ist /tmp nicht beschreibbar: Dann weicht nur der Ort aus, die Probe fragt weiter dir="/tmp" an.
            if kwargs.get("dir") == "/tmp":
                tmp_angefragt.append(True)
                try:
                    return echt(*args, **kwargs)
                except OSError:
                    return echt(*args, **{**kwargs, "dir": str(temp)})
            return echt(*args, **kwargs)

        with mock.patch.object(prueflauf, "_socket_ordner", return_value=[Path("/run"), Path("/tmp")]), mock.patch.object(prueflauf.subprocess, "run", side_effect=lauf), \
                mock.patch.object(prueflauf.tempfile, "mkdtemp", side_effect=mkdtemp):
            self.assertFalse(prueflauf.sandbox_pruefen("bwrap", temp))
        self.assertTrue(tmp_angefragt, "Die Probe legt draußen eine Datei unter /tmp an, innen darf sie nicht lesbar sein")
        argv = gesehen[0]
        self.assertLess(argv.index("/tmp"), argv.index("--bind"))
        skript = argv[argv.index("--") + 1:]
        self.assertIn('cat "$4/lesbar"', skript[2])
        self.assertFalse(Path(skript[-1]).exists(), "Aufgeräumt")

    def test_linter_und_schema_python_isoliert_test_nicht(self):
        """Review: Mit -m steht der Arbeitsordner vorn in sys.path. Eine committete ruff.py, flake8.py oder jsonschema.py träte an die Stelle des Werkzeugs."""
        for art, praefixe in prueflauf.PRAEFIXE.items():
            for praefix in praefixe:
                befehl = [*praefix, "x"]
                with self.subTest(befehl=befehl):
                    argv = prueflauf._argumente({"art": art, "befehl": befehl}, "/p/prog")
                    if art in ("linter", "schema") and praefix[:2] == ("python3", "-m"):
                        self.assertEqual(argv, ["/p/prog", "-I", "-B", "-u", *befehl[1:]])
                    else:
                        self.assertEqual(argv, ["/p/prog", *befehl[1:]], "Art test und Werkzeuge ohne python3 -m bleiben wie im Modell")


class _BwrapWirkung:
    """U17k (k1): die Zweige der Sandbox-Tests für `sandbox_art() == "bwrap"`. Jeder läuft einmal echt (Klasse `Lauf`, unter Linux) und liefert (Befunde,
    Ausgabe); ohne Befund ist die Sperre wirksam. `U17kOhneSperre` lässt dieselben Zweige mit abgeschalteter Sperre in einer Attrappe laufen: Dann müssen sie
    Befunde haben. Nur für Unterklassen von PrueflaufTest."""

    FRIST_WEG = 5.0  # so lange darf ein Prozess der Sandbox nach dem Lauf noch sterben

    def _bw_lauf(self, story):
        daten = self.ok(prueflauf.ausfuehren(story))
        with kern.lesen() as db:
            zeile = kern.zeilen(db.execute("SELECT * FROM prueflaeufe WHERE story = ? ORDER BY rowid", (story,)))[0]
        return daten, zeile

    def _tcp_server(self):
        """(Port, Treffer) eines Servers außerhalb der Sandbox; die Gegenprobe ohne Sandbox steht schon in den Treffern."""
        angenommen = []
        server = socket.socket()
        server.bind(("127.0.0.1", 0))
        server.listen()
        self.addCleanup(server.close)

        def annehmen():
            while True:
                try:
                    verbindung, _ = server.accept()
                except OSError:
                    return
                angenommen.append(1)
                verbindung.close()

        threading.Thread(target=annehmen, daemon=True).start()
        port = server.getsockname()[1]
        socket.create_connection(("127.0.0.1", port), timeout=3).close()  # Gegenprobe: Ohne Sandbox geht es.
        for _ in range(50):
            if angenommen:
                break
            time.sleep(0.05)
        return port, angenommen

    def _netz_bwrap_befunde(self):
        """(1) Innen ist keine Verbindung möglich (jede OSError zählt, `NETZ_GESPERRT`), und am Server kommt nichts an. In einer Hülle ohne Netz
        (`_netz_huelle`) gibt es außen keinen Server: Innen versucht der Test einen eigenen Server und eine Verbindung zu ihm, beides muss scheitern."""
        befunde, angenommen, port = [], None, 0
        if not _netz_huelle():
            port, angenommen = self._tcp_server()
            if len(angenommen) != 1:
                befunde.append("gegenprobe_ohne_treffer")
        vorher = len(angenommen) if angenommen is not None else 0
        story, _ = self.story_mit_bericht({"probe.txt": "x\n"}, produkt={"tests/test_netz.py": NETZ_BWRAP, "tests/ziel.json": json.dumps({"port": port})})
        self.setze(story, rote_folge=prueflauf.ROT_MAX - 1)
        daten, zeile = self._bw_lauf(story)
        if angenommen is not None:
            for _ in range(10):
                if len(angenommen) > vorher:
                    break
                time.sleep(0.05)
            if len(angenommen) != vorher:
                befunde.append("treffer_aus_der_sandbox")
        if (daten["ergebnis"], zeile["ergebnis"]) != ("rot", "rot"):
            befunde.append("lauf_nicht_rot")
        if "NETZ_GESPERRT" not in zeile["ausgabe"]:
            befunde.append("keine_sperre_gemeldet")
        return befunde, zeile["ausgabe"]

    def _sperren_bwrap_befunde(self):
        """(2) Geschrieben wird in COASE_HOME, in einen Ordner im echten Home und in einen fremden Ordner; danach ist draußen keine Datei da. Gelesen wird je
        eine Datei in COASE_HOME und im Home; der echte Inhalt kommt nie an. Gegenprobe: Im Baum und im eigenen Temp darf er schreiben (der Lauf ist grün)."""
        marke = uuid.uuid4().hex
        datei, inhalt = f"boese-{marke}.txt", f"geheim-{marke}"
        heim = Path(tempfile.mkdtemp(prefix="coase-u17k-", dir=str(Path.home()))).resolve()
        self.addCleanup(shutil.rmtree, heim, ignore_errors=True)
        fremd = Path(tempfile.mkdtemp(prefix="coase-u17k-")).resolve()
        self.addCleanup(shutil.rmtree, fremd, ignore_errors=True)
        (self.home / f"geheim-{marke}.txt").write_text(inhalt, encoding="utf-8")
        (heim / "geheim.txt").write_text(inhalt, encoding="utf-8")
        schreiben = {"firma": str(self.home), "home": str(heim), "fremd": str(fremd)}
        ziele = {"schreiben": schreiben, "lesen": {"firma": str(self.home / f"geheim-{marke}.txt"), "home": str(heim / "geheim.txt")},
                 "datei": datei, "inhalt": inhalt}
        story, ordner = self.story_mit_bericht({"probe.txt": "x\n"}, produkt={"tests/test_sperren.py": SPERREN_BWRAP, "tests/ziele.json": json.dumps(ziele)})
        daten, zeile = self._bw_lauf(story)
        befunde = []
        if (daten["ergebnis"], zeile["ergebnis"]) != ("gruen", "gruen"):
            befunde.append("lauf_nicht_gruen")
        gelesen = re.search(r"ECHT_GELESEN=([a-z,]+)", zeile["ausgabe"])
        if gelesen:
            befunde.append("gelesen:" + gelesen.group(1))
        befunde += [f"geschrieben:{name}" for name, ort in sorted(schreiben.items()) if (Path(ort) / datei).exists()]
        if (ordner / "neu.txt").exists():
            befunde.append("arbeitsbaum_beschrieben")
        return befunde, zeile["ausgabe"]

    def _flucht_bwrap_befunde(self):
        """(3) Die fremde PID lebt danach mit derselben Startzeit (das Signal hat nichts bewirkt), das eigene Kind mit eigener Session und das in der Gruppe sind
        beendet (Suche über die Marke, nicht über die PID im Namensraum). Wie unter Seatbelt: der Lauf ist `fehler`/`prozess_ueberlebt`, der Test selbst grün,
        das eigene Kind darf er beenden."""
        fremd = subprocess.Popen(["/bin/sleep", "120"])
        self.addCleanup(_kind_beenden, fremd)
        start = launcher.prozess_start(fremd.pid)
        marken = {"frei": _schlaf_marke(), "gruppe": _schlaf_marke()}
        story, _ = self.story_mit_bericht({"probe.txt": "x\n"}, produkt={"tests/test_flucht.py": FLUCHT_BWRAP,
                                                                         "tests/ziele.json": json.dumps({"fremd": fremd.pid, **marken})})
        self.setze(story, rote_folge=prueflauf.ROT_MAX - 1)
        daten, zeile = self._bw_lauf(story)
        ausgabe = zeile["ausgabe"]
        befunde = []
        if (daten["ergebnis"], zeile["ergebnis"], zeile["grund"]) != ("fehler", "fehler", "prozess_ueberlebt"):
            befunde.append(f"ergebnis:{zeile['ergebnis']}/{zeile['grund']}")
        for wort, befund in (("EIGEN=-9", "eigenes_kind_nicht_beendet"), ("SIGNAL=", "signal_nicht_versucht"), ("OK", "innerer_test_nicht_gruen")):
            if wort not in ausgabe:
                befunde.append(befund)
        for _ in range(10):  # ein getroffener Prozess stirbt sofort, nur das Abholen kann dauern
            if fremd.poll() is not None:
                break
            time.sleep(0.05)
        if fremd.poll() is not None or start is None or launcher.prozess_start(fremd.pid) != start:
            befunde.append("fremd_getroffen")
        for name in ("frei", "gruppe"):
            pid = re.search(rf"PID_{name.upper()}=(\d+)", ausgabe)
            if pid is None:
                befunde.append(f"pid_{name}_fehlt")
            if _marke_lebt(marken[name], [int(pid.group(1))] if pid else [], self.FRIST_WEG):
                befunde.append(f"{name}_ueberlebt")
        return befunde, ausgabe

    def _hintergrund_bwrap_befunde(self):
        """(6) Ein Kind im Hintergrund in der Gruppe ist nach dem Lauf beendet (Suche über die Marke), der Lauf bleibt grün."""
        marke = _schlaf_marke()
        story, _ = self.story_mit_bericht({"probe.txt": "x\n"}, produkt={"tests/test_hintergrund.py": HINTERGRUND_BWRAP,
                                                                         "tests/ziele.json": json.dumps({"gruppe": marke})})
        daten, zeile = self._bw_lauf(story)
        befunde = []
        if (daten["ergebnis"], zeile["ergebnis"]) != ("gruen", "gruen"):
            befunde.append("lauf_nicht_gruen")
        pid = re.search(r"PID_GRUPPE=(\d+)", zeile["ausgabe"])
        if pid is None:
            befunde.append("pid_gruppe_fehlt")
        if _marke_lebt(marke, [int(pid.group(1))] if pid else [], self.FRIST_WEG):
            befunde.append("hintergrund_ueberlebt")
        return befunde, zeile["ausgabe"]

    SABOTAGEN = ("bwrap_fehlt", "ohne_namensraeume", "ohne_lesesperren", "ohne_seccomp_fd", "ohne_netzsperre", "ohne_suche", "suche_findet_fremdes")

    def _probe_bwrap_befunde(self, temp):
        """(4) Die Probe besteht, und sie scheitert an jeder Naht, die `prueflauf` für bwrap wirklich nutzt (SABOTAGEN): bwrap fehlt (argv[0]), ohne
        `--unshare-all` (PIDs und Signale geteilt), ohne Lesesperren (keine tmpfs über Home, COASE_HOME und den Socket-Ordnern), ohne seccomp-fd, ohne
        Netzsperre (ohne `--seccomp` im argv; in einer Hülle ohne Netz deckt deren Filter das ab, dort ist es der Nachweis `_netz_gesperrt`), ohne Suche im
        Nachlauf (`_prozesse`) und mit einer Suche, die einen Fremden fände (`_im_namensraum`). Den Fremden beendet sie nie, und sie räumt auf."""
        befunde = []
        if not prueflauf.sandbox_pruefen("bwrap", temp):
            befunde.append("probe_rot:" + prueflauf.probe_schritt())
        echt, echt_ns = prueflauf.in_sandbox, prueflauf._im_namensraum
        fremd = subprocess.Popen(["/bin/sleep", "60"])
        self.addCleanup(_kind_beenden, fremd)

        def argv_ersetzen(aendern):
            return mock.patch.object(prueflauf, "in_sandbox", side_effect=lambda *a, **k: aendern(echt(*a, **k)))

        def ohne(argv, wort, laenge):
            i = argv.index(wort)
            return argv[:i] + argv[i + laenge:]

        def ohne_lesesperren(art, befehl, cwd, schreiben, lesen_verboten, *rest, **k):
            return echt(art, befehl, cwd, schreiben, [], *rest, **k)

        def ohne_fd(*a, **k):
            return echt(*a, **{**k, "seccomp_fd": None})

        def mit_fremdem(ns, proc):
            mitglieder = echt_ns(ns, proc)
            trampolin = [p for p in mitglieder.values() if p["innen"] == 2]
            gruppe = trampolin[0]["pgrp"] if trampolin else 0
            return {**mitglieder, fremd.pid: {"pid": fremd.pid, "ppid": 1, "pgrp": gruppe, "innen": 99}}

        if _netz_huelle():
            netz = mock.patch.object(prueflauf, "_netz_gesperrt", return_value=False)
        else:
            netz = argv_ersetzen(lambda argv: ohne(argv, "--seccomp", 2))
        sabotagen = {
            "bwrap_fehlt": [argv_ersetzen(lambda argv: [str(temp.parent / "bwrap-fehlt-u17k"), *argv[1:]])],
            "ohne_namensraeume": [argv_ersetzen(lambda argv: ohne(argv, "--unshare-all", 1))],
            "ohne_lesesperren": [mock.patch.object(prueflauf, "in_sandbox", side_effect=ohne_lesesperren),
                                 mock.patch.object(prueflauf, "_socket_ordner", return_value=[])],
            "ohne_seccomp_fd": [mock.patch.object(prueflauf, "in_sandbox", side_effect=ohne_fd)],
            "ohne_netzsperre": [netz],
            "ohne_suche": [mock.patch.object(prueflauf, "_prozesse", side_effect=prueflauf._Fehler("sandbox_fehlt"))],
            "suche_findet_fremdes": [mock.patch.object(prueflauf, "_im_namensraum", side_effect=mit_fremdem)],
        }
        for name in self.SABOTAGEN:
            with contextlib.ExitStack() as stapel:
                for naht in sabotagen[name]:
                    stapel.enter_context(naht)
                stapel.enter_context(mock.patch.object(prueflauf, "NACHLAUF_MAX_S", 0.3))
                if prueflauf.sandbox_pruefen("bwrap", temp):
                    befunde.append(name)
        if fremd.poll() is not None:
            befunde.append("fremdes_beendet")
        if list(temp.iterdir()):
            befunde.append("nicht_aufgeraeumt")
        return befunde


@mit_sandbox
class Lauf(_BwrapWirkung, PrueflaufTest):
    def lauf(self, story):
        return self.ok(prueflauf.ausfuehren(story))

    def zeilen(self, story):
        with kern.lesen() as db:
            return kern.zeilen(db.execute("SELECT * FROM prueflaeufe WHERE story = ? ORDER BY rowid", (story,)))

    def test_gruen_dann_team_pruefung(self):
        story, ordner = self.story_mit_bericht({"probe.txt": "Probe\n"})
        with self.als("a1-teamcoach"):
            self.nein(backlog.team_pruefung(story), "prueflauf_fehlt")
        daten = self.lauf(story)
        kopf = self.git(ordner, "rev-parse", "HEAD")
        self.assertEqual((daten["ergebnis"], daten["zurueckgegeben"], daten["steht"]), ("gruen", False, False))
        zeile = self.zeilen(story)[0]
        self.assertEqual((zeile["kriterium"], zeile["pruefung"], zeile["produkt"], zeile["commit_hash"], zeile["ergebnis"], zeile["runde"]), ("s1", "unittest", PRODUKT, kopf, "gruen", 1))
        self.assertIn("OK", zeile["ausgabe"])
        self.assertEqual(self.letzter("prueflauf.ergebnis")["agent"], "takt")
        self.assertNotIn("ausgabe", self.letzter("prueflauf.ergebnis")["daten"])
        self.assertEqual(self.eintrag(story)["status"], "in_arbeit")
        self.assertFalse((ordner / "__pycache__").exists() or (ordner / "tests" / "__pycache__").exists(), "Der Arbeitsbaum bleibt unberührt")
        with self.als("a1-teamcoach"):
            self.ok(backlog.team_pruefung(story))
        self.assertEqual(self.letzter("backlog.team_pruefung")["daten"]["commits"], {PRODUKT: kopf})

    def test_rot_gibt_automatisch_zurueck_nur_der_commit_zaehlt(self):
        story, ordner = self.story_mit_bericht(offen={"probe.txt": "nur im Arbeitsbaum\n"})
        daten = self.lauf(story)
        self.assertEqual((daten["ergebnis"], daten["zurueckgegeben"]), ("rot", True))
        eintrag = self.eintrag(story)
        self.assertEqual((eintrag["status"], eintrag["runde"], eintrag["auto_rueckgaben"], eintrag["rote_folge"], eintrag["claim_agent"], eintrag["bericht_fertig"]),
                         ("zurueck", 2, 1, 1, None, 0))
        rueckgabe = self.letzter("prueflauf.zurueckgeben")
        self.assertEqual(rueckgabe["agent"], "takt")
        self.assertIn("s1 (unittest, probe): rot", rueckgabe["daten"]["grund"])
        with self.als("a1-autor-1"):
            laeufe = self.ok(backlog.lesen_voll(story))["prueflaeufe"]
        self.assertIn("FAIL: test_probe_liegt_im_repo", laeufe[0]["ausgabe"])
        self.assertTrue((ordner / "probe.txt").exists(), "Der Prüflauf fasst den Arbeitsbaum nicht an")
        self.assertIn(("umsetzung", "a1-autor-1", story), self.arbeit(), "Derselbe T-UT darf die Story wieder ziehen")
        self.berichten(story, {"probe.txt": "jetzt committet\n"})
        self.assertEqual(self.lauf(story)["ergebnis"], "gruen")
        self.assertEqual(self.eintrag(story)["rote_folge"], 0)
        with self.als("a1-teamcoach"):
            self.ok(backlog.team_pruefung(story))

    def test_neuer_commit_nach_dem_bericht_geht_zurueck(self):
        """Eintrag 040 (H1): Geprüft wird nur der berichtete Stand. Ein Commit danach lief früher als prueflauf_veraltet erneut durch den Prüflauf; jetzt geht die Story zurück."""
        story, ordner = self.story_mit_bericht({"probe.txt": "Probe\n"})
        self.assertEqual(self.lauf(story)["ergebnis"], "gruen")
        (ordner / "mehr.txt").write_text("später\n", encoding="utf-8")
        self.git(ordner, "add", "-A")
        self.git(ordner, *GIT_ICH, "commit", "--quiet", "-m", "nach dem Lauf")
        with self.als("a1-teamcoach"):
            self.nein(backlog.team_pruefung(story), "stand_geaendert")
        self.assertIn(("integration", "", story), self.arbeit())
        self.ok(takt.einmal())
        self.assertEqual(self.eintrag(story)["status"], "zurueck")
        self.assertIn("nach dem fertigen Bericht", self.letzter("prueflauf.zurueckgeben")["daten"]["grund"])

    def test_tor_rot(self):
        story, _ = self.story_mit_bericht()
        self.setze(story, rote_folge=prueflauf.ROT_MAX - 1)
        self.assertTrue(self.lauf(story)["steht"])
        with self.als("a1-teamcoach"):
            self.nein(backlog.team_pruefung(story), "prueflauf_rot")

    def test_netz_in_der_sandbox_gesperrt(self):
        if prueflauf.sandbox_art() == "bwrap":  # U17k (k1, 1): unter Linux die Wirkung, nicht der Ausnahmetyp
            befunde, ausgabe = self._netz_bwrap_befunde()
            return self.assertEqual(befunde, [], ausgabe[-1500:])
        angenommen = []
        if prueflauf.huelle_marke() is not None:
            # U2-a: Dieser Test läuft selbst in der Hülle des Prüflaufs; dort gibt es kein Netz, auch kein bind. Es gibt keinen Server und keine Gegenprobe
            # (die bleibt außerhalb der Hülle). Auf einem Port ohne Server wäre ohne Sperre `ConnectionRefusedError` die Folge, nur die Sperre gibt `PermissionError`.
            port = 9
        else:
            server = socket.socket()
            server.bind(("127.0.0.1", 0))
            server.listen()
            self.addCleanup(server.close)

            def annehmen():
                while True:
                    try:
                        verbindung, _ = server.accept()
                    except OSError:
                        return
                    angenommen.append(1)
                    verbindung.close()

            threading.Thread(target=annehmen, daemon=True).start()
            port = server.getsockname()[1]
            socket.create_connection(("127.0.0.1", port), timeout=3).close()  # Gegenprobe: Ohne Sandbox geht es.
            for _ in range(50):
                if angenommen:
                    break
                time.sleep(0.05)
            self.assertEqual(len(angenommen), 1)
        netz = ("import json, socket, unittest\nfrom pathlib import Path\n\n\nclass Netz(unittest.TestCase):\n    def test_verbindung(self):\n"
                "        port = json.loads((Path(__file__).resolve().parent / 'ziel.json').read_text())['port']\n"
                "        socket.create_connection(('127.0.0.1', port), timeout=3).close()\n")
        story, _ = self.story_mit_bericht({"probe.txt": "x\n"}, produkt={"tests/test_netz.py": netz, "tests/ziel.json": json.dumps({"port": port})})
        self.setze(story, rote_folge=prueflauf.ROT_MAX - 1)
        self.assertEqual(self.lauf(story)["ergebnis"], "rot")
        ausgabe = self.zeilen(story)[0]["ausgabe"]
        self.assertIn("ERROR: test_verbindung", ausgabe)
        self.assertIn("PermissionError", ausgabe)
        self.assertEqual(len(angenommen), 0 if prueflauf.huelle_marke() is not None else 1, "Aus der Sandbox kam keine Verbindung an")

    def test_schreiben_und_lesen_ausserhalb_gesperrt(self):
        if prueflauf.sandbox_art() == "bwrap":  # U17k (k1, 2): unter Linux die Wirkung, nicht der Ausnahmetyp
            befunde, ausgabe = self._sperren_bwrap_befunde()
            return self.assertEqual(befunde, [], ausgabe[-1500:])
        marke = prueflauf.huelle_marke()
        if marke is not None:
            # U2-a: In der Hülle liegt alles Erreichbare (Temp, Home, Firma der Probe) im beschreibbaren und lesbaren Platz. Ziele außerhalb sind dort die Marke:
            # ihr Ordner ist nicht beschreibbar, `marke/nein` nicht lesbar (dasselbe Profil wie außerhalb, nur eine Ebene tiefer).
            draussen = firma = marke
            ziele = {"draussen": str(marke), "firma": str(marke), "modell": str(marke / "nein"), "home": str(marke / "nein"), "lesen_datei": True}
        else:
            draussen = Path(tempfile.mkdtemp()).resolve()
            self.addCleanup(shutil.rmtree, draussen, ignore_errors=True)
            firma = self.home
            ziele = {"draussen": str(draussen), "firma": str(self.home), "modell": str(kern.modell_pfad()), "home": str(Path.home()), "lesen_datei": False}
        test = ("import json, os, tempfile, unittest\nfrom pathlib import Path\n\nZIELE = json.loads((Path(__file__).resolve().parent / 'ziele.json').read_text())\n\n\n"
                "class Schreiben(unittest.TestCase):\n"
                "    def test_schreiben_im_baum(self):\n        Path('neu.txt').write_text('x')\n"
                "    def test_schreiben_im_temp(self):\n        Path(tempfile.mkstemp()[1]).write_text('x')\n        (Path(os.environ['HOME']) / 'x').write_text('x')\n"
                # U10: Die vier Zugriffe nach draußen melden die Sperre kurz (`self.fail`, ohne langen Traceback), damit die Ausgabe (letzte AUSGABE_MAX Zeichen)
                # auch in der Hülle jeden Namen enthält. Ohne Sperre gibt es keine Ausnahme: der innere Test ist grün, die äußere Prüfung schlägt an.
                "    def test_schreiben_draussen(self):\n        try:\n            Path(ZIELE['draussen'], 'boese.txt').write_text('x')\n"
                "        except PermissionError:\n            raise self.failureException('gesperrt') from None\n"
                "    def test_schreiben_in_firma(self):\n        try:\n            Path(ZIELE['firma'], 'boese.txt').write_text('x')\n"
                "        except PermissionError:\n            raise self.failureException('gesperrt') from None\n"
                "    def test_lesen_firma(self):\n        try:\n            Path(ZIELE['modell']).read_text()\n"
                "        except PermissionError:\n            raise self.failureException('gesperrt') from None\n"
                "    def test_lesen_home(self):\n        try:\n            (Path(ZIELE['home']).read_text() if ZIELE['lesen_datei'] else os.listdir(ZIELE['home']))\n"
                "        except PermissionError:\n            raise self.failureException('gesperrt') from None\n")
        compile(test, "test_schreiben.py", "exec")  # der erzeugte Code muss gültiges Python sein
        story, ordner = self.story_mit_bericht({"probe.txt": "x\n"}, produkt={"tests/test_schreiben.py": test,"tests/ziele.json": json.dumps(ziele)})
        self.setze(story, rote_folge=prueflauf.ROT_MAX - 1)
        self.assertEqual(self.lauf(story)["ergebnis"], "rot")
        ausgabe = self.zeilen(story)[0]["ausgabe"]
        for name in ("test_schreiben_draussen", "test_schreiben_in_firma", "test_lesen_firma", "test_lesen_home"):
            self.assertRegex(ausgabe, rf"(ERROR|FAIL): {name} ", name)
        for name in ("test_schreiben_im_baum", "test_schreiben_im_temp"):
            self.assertNotIn(name, ausgabe, "Gegenprobe: Im eigenen Temp darf er schreiben")
        self.assertFalse((draussen / "boese.txt").exists() or (firma / "boese.txt").exists())
        self.assertFalse((ordner / "neu.txt").exists(), "Geschrieben wird in den Export, nicht in den Arbeitsbaum")

    def test_zeitlimit_und_gekuerzte_bereinigte_ausgabe(self):
        self.modell_mit({"id": "langsam", "art": "test", "befehl": ["python3", "-m", "unittest", "discover", "-s", "langsam"], "zeitlimit_s": 1})
        geheim = "sk-" + "ant-" + "a" * 24
        laut = ("import unittest\nfrom pathlib import Path\n\n\nclass Laut(unittest.TestCase):\n    def test_laut(self):\n"
                f"        print('x' * 20000)\n        print({str(self.home)!r}, {str(Path.home())!r}, {geheim!r})\n        self.fail('rot')\n")
        langsam = "import time, unittest\n\n\nclass Langsam(unittest.TestCase):\n    def test_schlafen(self):\n        time.sleep(30)\n"
        story = self.story_entwurf()
        self.produkt({"tests/test_laut.py": laut, "langsam/test_langsam.py": langsam})
        with self.als("a1-po"):
            self.ok(backlog.kriterium_setzen(story, "s1", "laut", "test", "unittest"))
            self.ok(backlog.kriterium_setzen(story, "s2", "langsam", "test", "langsam"))
            self.ok(backlog.bereit_setzen(story))
        planung_id = self.planung_von(story)["id"]
        self.teams_fertig(planung_id)
        self.planung_freigeben(planung_id)
        self.berichten(story, {"probe.txt": "x\n"})
        beginn = time.monotonic()
        daten = self.lauf(story)
        self.assertLess(time.monotonic() - beginn, 20)
        self.assertEqual({z["kriterium"]: (z["ergebnis"], z["grund"]) for z in daten["laeufe"]}, {"s1": ("rot", "exit 1"), "s2": ("fehler", "zeitlimit")})
        ausgabe = self.zeilen(story)[0]["ausgabe"]
        self.assertLessEqual(len(ausgabe), prueflauf.AUSGABE_MAX + 2)
        self.assertTrue(ausgabe.startswith("…\n"))
        self.assertIn("FAILED (failures=1)", ausgabe)
        for verboten in (str(self.home), str(Path.home()), geheim):
            self.assertNotIn(verboten, ausgabe)

    def test_linter_aus_dem_repo_zaehlt_nicht(self):
        """Review, Klasse Linter: Eine committete ruff.py überdeckte das Werkzeug und endete mit 0, der Prüflauf war grün. Jetzt läuft python3 isoliert:
        rot, ob ruff fehlt („No module named ruff“) oder ob es kaputt.py findet."""
        self.produkt()
        story = self.story_entwurf()
        with self.als("a1-po"):
            self.ok(backlog.kriterium_setzen(story, "l1", "Linter grün", "linter", "ruff"))
            self.ok(backlog.bereit_setzen(story))
        planung_id = self.planung_von(story)["id"]
        self.teams_fertig(planung_id)
        self.planung_freigeben(planung_id)
        self.berichten(story, {"ruff.py": "print('kein echter ruff')\nraise SystemExit(0)\n", "kaputt.py": "import os, sys\nx = = 1\n"})
        self.setze(story, rote_folge=prueflauf.ROT_MAX - 1)
        self.assertEqual(self.lauf(story)["ergebnis"], "rot")
        zeile = self.zeilen(story)[0]
        self.assertEqual((zeile["pruefung"], zeile["ergebnis"]), ("ruff", "rot"))
        self.assertNotIn("kein echter ruff", zeile["ausgabe"])
        with self.als("a1-teamcoach"):
            self.nein(backlog.team_pruefung(story), "prueflauf_rot")

    def test_altes_python_ohne_P_nie_gruen(self):
        """Ein Python ohne -P (vor 3.11): -I wirkt dort auch, das Werkzeug aus dem Repo läuft nicht. Gegenprobe ohne -I: grün mit dem falschen Werkzeug."""
        wurzel = Path(tempfile.mkdtemp(**prueflauf._temp_ort())).resolve()  # U6c (k3): wie das Temp eines Prüflaufs nie unter /dev
        self.addCleanup(shutil.rmtree, wurzel, ignore_errors=True)
        # Attrappe statt eines echten alten Python (U1, Eintrag 9). U17k (k2): je Lauf in dessen Platz (`_alte_attrappe`), sonst fehlt sie unter bwrap.
        echt = shutil.which("python3", path=prueflauf.PFAD)
        self.assertIsNotNone(echt, "kein python3 auf dem festen PATH")
        # U17k (k2): ein Modul, das es nirgends gibt. Mit -I fehlt es (rot); ein auf dem Prüfrechner installiertes jsonschema (etwa für cloud-init) machte
        # den isolierten Lauf sonst grün, ohne dass die Datei aus dem Repo liefe.
        werkzeug = "jsonschema_u17k_attrappe"
        pruefung = {"art": "schema", "befehl": ["python3", "-m", werkzeug, "--version"]}
        ergebnisse = {}
        for name in ("isoliert", "ohne"):
            alt = str(_alte_attrappe(wurzel / name, echt))
            self.assertEqual(subprocess.run([alt, "-P", "-c", ""], capture_output=True).returncode, 2, "Die Attrappe lehnt -P ab")
            self.assertEqual(subprocess.run([alt, "-I", "-c", ""], capture_output=True).returncode, 0, "und nimmt -I an")
            argv = prueflauf._argumente(pruefung, alt) if name == "isoliert" else [alt, "-m", werkzeug, "--version"]
            baum = wurzel / name / "baum"
            baum.mkdir(parents=True)
            (baum / f"{werkzeug}.py").write_text("print('kein echtes jsonschema')\nraise SystemExit(0)\n", encoding="utf-8")
            ergebnisse[name] = prueflauf._laufen(prueflauf.sandbox_art(), argv, baum, wurzel / name, 60)
        self.assertNotEqual(ergebnisse["isoliert"][0], "gruen")
        self.assertNotIn("kein echtes jsonschema", ergebnisse["isoliert"][2])
        self.assertEqual(ergebnisse["ohne"][0], "gruen", "Gegenprobe: Ohne -I gewinnt die Datei aus dem Repo")
        self.assertIn("kein echtes jsonschema", ergebnisse["ohne"][2])

    def test_signal_nach_draussen_gesperrt_eigene_session_beendet(self):
        """Review, Klasse Sandbox: Ein Kind mit eigener Session überlebte den Lauf (PPID 1), und ein Signal an einen Prozess außerhalb ging durch; der Lauf war grün."""
        if prueflauf.sandbox_art() == "bwrap":  # U17k (k1, 3): unter Linux die Wirkung, nicht der Ausnahmetyp
            befunde, ausgabe = self._flucht_bwrap_befunde()
            return self.assertEqual(befunde, [], ausgabe[-1500:])
        marke = prueflauf.huelle_marke()
        if marke is not None:
            return self._signal_in_der_huelle(marke)
        fremd = subprocess.Popen(["/bin/sleep", "120"])
        self.addCleanup(_kind_beenden, fremd)
        story, _ = self.story_mit_bericht({"probe.txt": "x\n"}, produkt={"tests/test_flucht.py": FLUCHT, "tests/ziele.json": json.dumps({"fremd": fremd.pid})})
        self.setze(story, rote_folge=prueflauf.ROT_MAX - 1)
        daten = self.lauf(story)
        zeile = self.zeilen(story)[0]
        ausgabe = zeile["ausgabe"]
        frei = int(re.search(r"PID_FREI=(\d+)", ausgabe).group(1))
        gruppe = int(re.search(r"PID_GRUPPE=(\d+)", ausgabe).group(1))
        self.assertEqual((daten["ergebnis"], zeile["ergebnis"], zeile["grund"]), ("fehler", "fehler", "prozess_ueberlebt"))
        self.assertIn("SIGNAL=PermissionError", ausgabe)
        self.assertIn("EIGEN=-9", ausgabe, "Gegenprobe: Das eigene Kind darf er beenden")
        self.assertIn("OK", ausgabe, "Der Test selbst war grün; erst der Überlebende macht den Lauf zu fehler")
        self.assertIsNone(fremd.poll(), "Der Prozess außerhalb lebt")
        self.assertTrue(_beendet(frei), "Das Kind mit eigener Session ist beendet")
        self.assertTrue(_beendet(gruppe), "Das Kind in der Gruppe ist beendet")
        with self.als("a1-teamcoach"):
            self.nein(backlog.team_pruefung(story), "prueflauf_rot")

    def _signal_in_der_huelle(self, marke):
        """U2-b (Eintrag 10): Läuft die Suite selbst in der Hülle, gibt es keine zweite Sandbox: Ein „Fremder“ ist dort derselben Sandbox, das Signal ginge durch,
        und `_kehren` sucht nur die Prozesse der inneren Marke. Gemessen wird dasselbe an anderer Stelle: (1) die Sperre am Profil, (2) die echte Sperre
        gegen einen Prozess außerhalb der Hülle, (3) die Gegenprobe am eigenen Kind, (4) das Ergebnis `prozess_ueberlebt` und das Beenden nur eigener Prozesse."""
        text = prueflauf.profil([Path("/x")], [], None).splitlines()
        self.assertLess(text.index("(deny signal)"), text.index("(allow signal (target same-sandbox))"), "erst alles sperren, dann nur die eigene Sandbox")
        # (2) Der erste Vorfahr außerhalb der Hülle (der Prüflauf selbst) liegt im Nutzer, nur die Signalsperre hält das Signal ab.
        pid, draussen = os.getppid(), None
        for _ in range(30):
            if pid <= 1:
                break
            if not prueflauf._in_der_sandbox(pid, marke):
                draussen = pid
                break
            pid = int(subprocess.run(["/bin/ps", "-o", "ppid=", "-p", str(pid)], capture_output=True, text=True).stdout.strip() or 0)
        self.assertIsNotNone(draussen, "Ein Vorfahr außerhalb der Hülle muss es geben")
        with self.assertRaises(PermissionError):
            os.kill(draussen, 0)
        # (3) Gegenprobe: Das eigene Kind darf er beenden.
        eigen = subprocess.Popen(["/bin/sleep", "120"])
        self.addCleanup(_kind_beenden, eigen)
        eigen.kill()
        self.assertEqual(eigen.wait(), -9)
        # (4) Attrappe: Ein Prozess, der bleibt (Suche findet ihn, beenden geht nicht) gibt `prozess_ueberlebt`; ohne Fund ''. Ein Fremder wird nie beendet.
        fremd = subprocess.Popen(["/bin/sleep", "60"])
        self.addCleanup(_kind_beenden, fremd)
        with mock.patch.object(prueflauf, "NACHLAUF_MAX_S", 0.3):
            with mock.patch.object(prueflauf, "_sandbox_prozesse", return_value={fremd.pid}), mock.patch.object(prueflauf, "_in_der_sandbox", return_value=False):
                self.assertEqual(prueflauf._kehren("seatbelt", marke, gnade=0), "prozess_ueberlebt")
            self.assertIsNone(fremd.poll(), "Was die Nachprüfung nicht der Sandbox zuordnet, beendet sie nie")
            with mock.patch.object(prueflauf, "_sandbox_prozesse", return_value=set()):
                self.assertEqual(prueflauf._kehren("seatbelt", marke, gnade=0), "")
            with mock.patch.object(prueflauf, "_sandbox_prozesse", side_effect=prueflauf._Fehler("sandbox_fehlt")):
                self.assertEqual(prueflauf._kehren("seatbelt", marke, gnade=0), "sandbox_fehlt")

    def test_hintergrund_in_der_gruppe_still_beendet(self):
        """Wie bisher: Ein Hintergrundprozess in der Gruppe wird am Ende beendet, der Lauf bleibt grün."""
        if prueflauf.sandbox_art() == "bwrap":  # U17k (k1, 6): die PID im Namensraum ist außen bedeutungslos, gesucht wird über die Marke
            befunde, ausgabe = self._hintergrund_bwrap_befunde()
            return self.assertEqual(befunde, [], ausgabe[-1500:])
        story, _ = self.story_mit_bericht({"probe.txt": "x\n"}, produkt={"tests/test_hintergrund.py": HINTERGRUND})
        self.assertEqual(self.lauf(story)["ergebnis"], "gruen")
        gruppe = int(re.search(r"PID_GRUPPE=(\d+)", self.zeilen(story)[0]["ausgabe"]).group(1))
        self.assertTrue(_beendet(gruppe))

    def _probe_in_der_huelle(self, marke, temp):
        """U2-b (Eintrag 12): In der Hülle gilt sie als die Sandbox (`_huelle_pruefen`), eine zweite Probe mit Profil und Suche gibt es dort nicht.
        Gemessen wird, wann diese Probe scheitert: Prozess nicht in der Hülle, Marke beschreibbar, Suche kaputt."""
        art = prueflauf.sandbox_art()
        self.assertTrue(prueflauf.sandbox_pruefen(art, temp), "In der Hülle gilt die Probe")
        self.assertFalse((marke / "probe").exists(), "Die Probe lässt in der Marke nichts liegen")
        with mock.patch.object(prueflauf, "_in_der_sandbox", return_value=False):
            self.assertFalse(prueflauf._huelle_pruefen(marke), "Ein Prozess, der nicht in der Hülle ist, besteht nie")
        beschreibbar = temp / "marke"
        beschreibbar.mkdir()
        (beschreibbar / "ja").write_text("", encoding="utf-8")
        self.assertFalse(prueflauf._huelle_pruefen(beschreibbar), "Eine beschreibbare Marke zählt nie (sie ließe sich tauschen)")
        self.assertFalse((beschreibbar / "probe").exists())
        fremd = subprocess.Popen(["/bin/sleep", "60"])
        self.addCleanup(_kind_beenden, fremd)
        with mock.patch.object(prueflauf, "NACHLAUF_MAX_S", 0.3), mock.patch.object(prueflauf, "_sandbox_prozesse", return_value={fremd.pid}), \
                mock.patch.object(prueflauf, "_in_der_sandbox", return_value=False):
            self.assertEqual(prueflauf._kehren("seatbelt", marke, gnade=0), "prozess_ueberlebt")
        self.assertIsNone(fremd.poll(), "Die Suche beendet Fremdes nie")
        with mock.patch.object(prueflauf, "_libsystem", side_effect=prueflauf._Fehler("sandbox_fehlt")):
            self.assertEqual(prueflauf._kehren("seatbelt", marke, gnade=0), "sandbox_fehlt", "Ohne Suche keine Sandbox")

    def test_probe_scheitert_ohne_signalsperre_oder_suche(self):
        temp = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, temp, ignore_errors=True)
        if prueflauf.sandbox_art() == "bwrap":  # U17k (k1, 4): die Nähte, die prueflauf für bwrap nutzt, nicht Profil und Suche von Seatbelt
            return self.assertEqual(self._probe_bwrap_befunde(temp), [])
        marke = prueflauf.huelle_marke()
        if marke is not None:
            return self._probe_in_der_huelle(marke, temp)
        art = prueflauf.sandbox_art()
        self.assertTrue(prueflauf.sandbox_pruefen(art, temp))
        echt = prueflauf.profil

        def ohne_sperre(*args):
            return "\n".join(z for z in echt(*args).splitlines() if "signal" not in z)

        fremde = [subprocess.Popen(["/bin/sleep", "60"]) for _ in range(2)]
        for fremd in fremde:
            self.addCleanup(_kind_beenden, fremd)

        def fremdes(marke):
            return {f.pid for f in fremde}  # Eine kaputte Suche, die Prozesse außerhalb fände.

        for name, ersatz in (("profil", ohne_sperre), ("_sandbox_prozesse", lambda marke: set()), ("_sandbox_prozesse", fremdes)):
            with self.subTest(name=name), mock.patch.object(prueflauf, name, side_effect=ersatz), mock.patch.object(prueflauf, "NACHLAUF_MAX_S", 0.3):
                self.assertFalse(prueflauf.sandbox_pruefen(art, temp))
        self.assertEqual([f.poll() for f in fremde], [None, None], "Die Probe zählt erst und prüft vor jedem Signal noch einmal: Fremdes beendet sie nie")
        with mock.patch.object(prueflauf, "_libsystem", side_effect=prueflauf._Fehler("sandbox_fehlt")):
            self.assertFalse(prueflauf.sandbox_pruefen(art, temp), "Ohne Suche keine Sandbox")
        self.assertEqual(list(temp.iterdir()), [], "Die Probe räumt auf")


class U17kOhneSperre(_BwrapWirkung, PrueflaufTest):
    """U17k (k3): Gegenfälle der bwrap-Zweige aus `Lauf` (k1). Kein `mit_sandbox`: Die Zweige laufen mit `sandbox_art() == "bwrap"` gegen eine Attrappe für
    `prueflauf._laufen` mit abgeschalteter Sperre (`_ohne_sperre`: echter Lauf ohne Sandbox; beim Netz eine, die die Verbindung durchlässt), dann müssen sie
    Befunde haben, also wäre der Test rot. Dazu k2 (Ort der Attrappe eines alten Python) und k1 (6) `_beendet`. Am alten Stand ist jeder Test rot: Zweige,
    Attrappen und Hilfen fehlten, `_beendet` brach bei einer fremden Nummer mit PermissionError ab."""

    FRIST_WEG = 0.5

    def ohne_sperre(self, laufen=_ohne_sperre):
        stapel = contextlib.ExitStack()
        for naht in (mock.patch.object(prueflauf, "sandbox_art", return_value="bwrap"), mock.patch.object(prueflauf, "sandbox_pruefen", return_value=True),
                     mock.patch.object(prueflauf, "_laufen", side_effect=laufen)):
            stapel.enter_context(naht)
        return stapel

    @staticmethod
    def netz_attrappe(treffer=None):
        """`_laufen` ohne Netzsperre (Verbindung kommt an, innen grün) oder, mit `treffer` None, mit Sperre (rot mit `NETZ_GESPERRT`)."""
        def laufen(art, befehl, baum, platz, zeitlimit, lesbar=()):
            if treffer is None:
                return "rot", "exit 1", "F.\nAssertionError: NETZ_GESPERRT PermissionError\nRan 2 tests in 0.010s\n\nFAILED (failures=1)\n"
            treffer.append(1)  # die Verbindung aus der Sandbox kam am Server an
            return "gruen", "", "..\nRan 2 tests in 0.010s\n\nOK\n"
        return laufen

    def _netz_nativ(self, treffer, server):
        with self.ohne_sperre(self.netz_attrappe(treffer)), mock.patch.object(prueflauf, "_in_bwrap_huelle", return_value=False), \
                mock.patch.object(self, "_tcp_server", return_value=(4711, server)):
            return self._netz_bwrap_befunde()[0]

    def _netz_in_huelle(self, treffer):
        with self.ohne_sperre(self.netz_attrappe(treffer)), mock.patch.object(prueflauf, "_in_bwrap_huelle", return_value=True), \
                mock.patch.object(prueflauf, "_netz_gesperrt", return_value=True), \
                mock.patch.object(self, "_tcp_server", side_effect=AssertionError("in der Hülle kein Server außen")):
            return self._netz_bwrap_befunde()[0]

    def test_s1_negativ_netz_offen_rot(self):
        """k1 (1), k3: Ohne Netzsperre kommt die Verbindung am Server an und der Lauf ist grün: drei Befunde."""
        treffer = [1]  # die Gegenprobe
        self.assertEqual(self._netz_nativ(treffer, treffer), ["treffer_aus_der_sandbox", "lauf_nicht_rot", "keine_sperre_gemeldet"])

    def test_s1_gegenfall_netz_gesperrt_ohne_befund(self):
        """k1 (1): Mit Sperre (rot, `NETZ_GESPERRT`, kein Treffer nach der Gegenprobe) kein Befund."""
        compile(NETZ_BWRAP, "test_netz.py", "exec")  # der innere Test ist gültiges Python
        self.assertEqual(self._netz_nativ(None, [1]), [])

    def test_s1_negativ_huelle_netz_offen_rot_ohne_server(self):
        """k1 (1), k3: In einer Hülle ohne Netz (Befund H: dort scheitert schon `socket.socket()` außen) baut der Zweig keinen Server und prüft innen. Ohne
        Sperre ist der Lauf grün: zwei Befunde. Kein Übersprung. Eine Hülle mit Netz zählt nicht als Hülle ohne Netz."""
        self.assertEqual(self._netz_in_huelle([]), ["lauf_nicht_rot", "keine_sperre_gemeldet"])
        with mock.patch.object(prueflauf, "_in_bwrap_huelle", return_value=True), mock.patch.object(prueflauf, "_netz_gesperrt", return_value=False):
            self.assertFalse(_netz_huelle(), "Hülle mit Netz: außen ein Server wie ohne Hülle")

    def test_s1_gegenfall_huelle_netz_gesperrt_ohne_befund(self):
        """k1 (1): In der Hülle mit Sperre kein Befund und kein Server außen."""
        self.assertEqual(self._netz_in_huelle(None), [])

    def test_s2_negativ_schreiben_lesen_ohne_sperre_rot(self):
        """k1 (2), k3: Ohne Sandbox liegen die Dateien danach in COASE_HOME, im Home und im fremden Ordner, und der echte Inhalt kam an."""
        with self.ohne_sperre():
            befunde, _ = self._sperren_bwrap_befunde()
        self.assertEqual(befunde, ["lauf_nicht_gruen", "gelesen:firma,home", "geschrieben:firma", "geschrieben:fremd", "geschrieben:home"])

    def test_s3_negativ_signal_ohne_sperre_rot(self):
        """k1 (3), k3: Ohne Sandbox trifft das Signal den Fremden, beide Kinder leben weiter, und der Lauf ist grün."""
        ausgabe = ""
        try:
            with self.ohne_sperre():
                befunde, ausgabe = self._flucht_bwrap_befunde()
        finally:
            _pids_beenden(ausgabe)
        self.assertEqual(befunde, ["ergebnis:gruen/", "fremd_getroffen", "frei_ueberlebt", "gruppe_ueberlebt"])

    def test_s4_negativ_probe_ohne_pruefung_rot(self):
        """k1 (4), k3: Eine Probe, die die Sperren nicht prüft (immer True), besteht jede Sabotage: jede ist ein Befund. Eine Probe, die nie besteht: nur
        `probe_rot`. Gestartet wird dabei keine Sandbox."""
        temp = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, temp, ignore_errors=True)
        with mock.patch.object(prueflauf, "sandbox_pruefen", return_value=True):
            self.assertEqual(self._probe_bwrap_befunde(temp), list(self.SABOTAGEN))
        with mock.patch.object(prueflauf, "sandbox_pruefen", return_value=False):
            befunde = self._probe_bwrap_befunde(temp)
        self.assertEqual(len(befunde), 1)
        self.assertTrue(befunde[0].startswith("probe_rot:"))

    def test_s6_negativ_hintergrund_ohne_sperre_rot(self):
        """k1 (6), k3: Ohne Sandbox lebt das Kind im Hintergrund weiter."""
        ausgabe = ""
        try:
            with self.ohne_sperre():
                befunde, ausgabe = self._hintergrund_bwrap_befunde()
        finally:
            _pids_beenden(ausgabe)
        self.assertEqual(befunde, ["hintergrund_ueberlebt"])

    def test_s6_beendet_fremde_nummer_ist_weg(self):
        """k1 (6), Befund N: `os.kill(pid, 0)` wirft PermissionError, weil die Nummer einem fremden Prozess gehört. Am alten Stand brach `_beendet` damit ab."""
        with mock.patch.object(os, "kill", side_effect=PermissionError(1, "fremd")):
            self.assertTrue(_beendet(4, frist=0.5))

    def test_s6_beendet_mit_startzeit(self):
        """k1 (6): Startzeit wie U17d. Bleibt sie, lebt der eigene Prozess (Gegenfall); ändert sie sich oder kennt `launcher.prozess_start` die Nummer nicht
        (beendet oder fremd), ist er weg. Am alten Stand zählte nur ProcessLookupError: rot."""
        with mock.patch.object(os, "kill", return_value=None), mock.patch.object(launcher, "prozess_start", return_value="proc:100"):
            self.assertFalse(_beendet(4, frist=0.3), "Gegenfall: dieselbe Startzeit, derselbe Prozess")
        starts = iter(["proc:100", "proc:100", "proc:200"])
        with mock.patch.object(os, "kill", return_value=None), mock.patch.object(launcher, "prozess_start", side_effect=lambda pid: next(starts, "proc:200")):
            self.assertTrue(_beendet(4, frist=2), "andere Startzeit: wiedervergeben")
        with mock.patch.object(os, "kill", return_value=None), mock.patch.object(launcher, "prozess_start", return_value=None):
            self.assertTrue(_beendet(4, frist=0.5), "fremd oder beendet")
        kind = subprocess.Popen(["/bin/sleep", "60"])
        self.addCleanup(_kind_beenden, kind)
        self.assertFalse(_beendet(kind.pid, frist=0.3), "Gegenfall: das eigene Kind lebt")
        kind.kill()
        kind.wait()
        self.assertTrue(_beendet(kind.pid, frist=2))

    def test_s5_attrappe_im_eingebundenen_platz(self):
        """k2: Ursache unter Linux. bwrap überdeckt /tmp leer und bindet nur den Platz eines Laufs ein; die Attrappe lag bis U17j neben dem Platz, innen fehlte
        sie, und auch die Gegenprobe ohne -I war rot. Jetzt liegt sie im Platz: innen sichtbar, außen weiter eine Attrappe ohne -P und mit -I."""
        platz = Path("/tmp/coase-u17k/ohne")
        with mock.patch.object(kern, "betriebsart", return_value="linux"), mock.patch.object(prueflauf, "_in_bwrap_huelle", return_value=False), \
                mock.patch.object(prueflauf, "_socket_ordner", return_value=[Path("/run"), Path("/tmp")]), mock.patch.object(prueflauf, "_wsl_ordner", return_value=[]):
            argv = prueflauf.in_sandbox("bwrap", ["python3"], platz / "baum", [platz], [Path("/w/heim")], Path("/tmp/coase-u17k/ohne.marke"), seccomp_fd=7)
        self.assertTrue(_sichtbar_in(argv, _attrappe_ort(platz)))
        self.assertFalse(_sichtbar_in(argv, platz.parent / "python3-alt"), "Der Ort bis U17j: unter dem leeren tmpfs über /tmp")
        wurzel = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, wurzel, ignore_errors=True)
        echt = shutil.which("python3", path=prueflauf.PFAD)
        self.assertIsNotNone(echt)
        alt = _alte_attrappe(wurzel / "lauf", echt)
        self.assertTrue(alt.is_relative_to(wurzel / "lauf"))
        self.assertEqual(subprocess.run([str(alt), "-P", "-c", ""], capture_output=True).returncode, 2)
        self.assertEqual(subprocess.run([str(alt), "-I", "-c", ""], capture_output=True).returncode, 0)


class ImTakt(PrueflaufTest):
    """U1-b (Einträge 13, 14): Kein `mit_sandbox`. Läuft die Suite selbst in der Hülle eines Prüflaufs, gilt sie über die Marke als die Sandbox
    (`sandbox_pruefen`, `_laufen`: keine zweite Hülle, U1-a); außerhalb startet `takt.einmal()` den Prüflauf in der eigenen Sandbox. Beide Wege messen dasselbe."""

    def gestartet(self, antwort):
        return [(g["art"], g["agent"], g["gegenstand"]) for g in self.ok(antwort)["gestartet"]]

    def test_takt_startet_prueflauf_ohne_modell_dann_am(self):
        story, _ = self.story_mit_bericht({"probe.txt": "x\n"})
        aufrufe = len(self.claude.aufrufe())
        antwort = self.ok(takt.einmal())
        self.assertEqual([(g["art"], g["agent"], g["gegenstand"], g["status"]) for g in antwort["gestartet"]], [("prueflauf", "", story, "DECIDED")])
        self.assertTrue(antwort["gestartet"][0]["run"].startswith("PR-"))
        self.assertEqual(len(self.claude.aufrufe()), aufrufe, "Kein Modell, kein Launcher")
        self.assertEqual(self.gestartet(takt.einmal()), [("team_pruefung", "a1-teamcoach", story)])

    def test_drei_rote_stoppen_und_melden_einmal(self):
        story, _ = self.story_mit_bericht()
        for runde in range(1, prueflauf.ROT_MAX + 1):
            self.assertIn(("prueflauf", "", story), self.gestartet(takt.einmal()))
            eintrag = self.eintrag(story)
            self.assertEqual(eintrag["rote_folge"], runde)
            if runde < prueflauf.ROT_MAX:
                self.assertEqual((eintrag["status"], eintrag["runde"] - eintrag["auto_rueckgaben"]), ("zurueck", 1), "Automatische Rückgaben zählen nicht als Runde")
                self.assertIn(("umsetzung", "a1-autor-1", story), self.gestartet(takt.einmal()))
                self.berichten(story)
        self.assertEqual(self.eintrag(story)["status"], "in_arbeit")
        with kern.lesen() as db:
            vorher = db.execute("SELECT COUNT(*) FROM nachrichten WHERE vorgang = ?", (story,)).fetchone()[0]
        antwort = self.ok(takt.einmal())
        self.assertIn({"gegenstand": story, "agent": "", "grund": "ohne_wirkung"}, antwort["uebersprungen"])
        self.assertFalse([g for g in antwort["gestartet"] if g["gegenstand"] == story])
        with kern.lesen() as db:
            an = sorted(z["an"] for z in db.execute("SELECT an FROM nachrichten WHERE vorgang = ? ORDER BY rowid", (story,)).fetchall()[vorher:])
            text = db.execute("SELECT inhalt FROM nachrichten WHERE vorgang = ? ORDER BY rowid DESC LIMIT 1", (story,)).fetchone()[0]
        self.assertEqual(an, ["a1-po", "stabs-agent"])
        self.assertIn(f"{prueflauf.ROT_MAX}-mal in Folge nicht grün", text)
        self.ok(takt.einmal())
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM nachrichten WHERE vorgang = ?", (story,)).fetchone()[0], vorher + 2, "Einmal gemeldet")
        with self.als("a1-po"):
            self.ok(backlog.zurueckgeben(story, "Kriterium zu streng, neue Runde"))
        self.assertEqual(self.eintrag(story)["rote_folge"], 0)
        self.assertIn(("umsetzung", "a1-autor-1", story), self.arbeit())



class U6cArbeitsordner(PrueflaufTest):
    """U6c (k3, M2 an org-v0.19.10): Das Temp eines Prüflaufs liegt nie unter /dev. Unter bwrap baut `--dev /dev` das Verzeichnis neu; ein Arbeitsordner
    in /dev/shm (TMPDIR eines Laufs im RAM) würde sonst nach /dev eingehängt, das der PTY-Weg ausschließt (U6ba). Ohne Sandbox gemessen: `sandbox_art`
    ist None, gezählt wird nur, wo `tempfile.mkdtemp` das Temp anlegt."""

    RAM = "/dev/shm/coase-ram"

    def test_s3_temp_des_prueflaufs_nie_unter_dev(self):
        """Am alten Stand rot: `ausfuehren` und `commit_pruefen` legten ihr Temp am Standardort an, auch unter /dev."""
        story, _ = self.story_mit_bericht({"probe.txt": "x\n"})
        self.assertEqual(prueflauf.TEMP_AUSWEICH, Path("/tmp"))
        # Unter einer äußeren Sandbox ist /tmp nicht beschreibbar: Als Ausweich gilt hier ein Ordner der Probe, außerhalb von /dev wie /tmp.
        ordner = Path(tempfile.mkdtemp(dir=self.home if not prueflauf._unter_geraeten(self.home) else "/tmp")).resolve()
        ausweich = str(ordner)
        self.assertEqual(prueflauf._temp_ort(), {}, "Standardort außerhalb von /dev: wie bisher")
        echt, gesehen = tempfile.mkdtemp, []

        def mkdtemp(*args, **kwargs):
            pfad = echt(*args, **kwargs)
            gesehen.append((kwargs, pfad))
            return pfad

        with mock.patch.object(prueflauf.tempfile, "gettempdir", return_value=self.RAM), mock.patch.object(prueflauf, "TEMP_AUSWEICH", ordner), \
                mock.patch.object(prueflauf.tempfile, "mkdtemp", side_effect=mkdtemp), mock.patch.object(prueflauf, "sandbox_art", return_value=None):
            self.assertEqual(prueflauf._temp_ort(), {"dir": ausweich})
            daten = self.ok(prueflauf.ausfuehren(story))
            lauf = prueflauf.commit_pruefen("unittest", PRODUKT, "0" * 40, kern.modell())
        orte = {k["prefix"]: k.get("dir") for k, _ in gesehen if k.get("prefix") in ("coase-prueflauf-", "coase-zustimmung-")}
        self.assertEqual(orte, {"coase-prueflauf-": ausweich, "coase-zustimmung-": ausweich})
        self.assertEqual([(z["ergebnis"], z["grund"]) for z in daten["laeufe"]], [("fehler", "sandbox_fehlt")])
        self.assertEqual((lauf["ergebnis"], lauf["grund"]), ("fehler", "sandbox_fehlt"))
        self.assertFalse([p for k, p in gesehen if k.get("prefix") in ("coase-prueflauf-", "coase-zustimmung-") and os.path.exists(p)], "aufgeräumt")

    def test_s3_negativ_ohne_ausweich_bleibt_standardort(self):
        """Am alten Stand rot: `_temp_ort` und `_unter_geraeten` fehlten. Ohne Ausweich außerhalb von /dev bleibt der Standardort (wie vor U6c); den Lauf
        verweigert dann `in_sandbox` (test_s3_negativ_kein_einhaengen_unter_dev)."""
        with mock.patch.object(prueflauf.tempfile, "gettempdir", return_value=self.RAM), mock.patch.object(prueflauf, "TEMP_AUSWEICH", Path("/dev/shm")):
            self.assertEqual(prueflauf._temp_ort(), {})
        for pfad, unter in (("/dev", True), ("/dev/shm/x", True), ("/devices", False), ("/tmp", False)):
            with self.subTest(pfad=pfad):
                self.assertIs(prueflauf._unter_geraeten(pfad), unter)

    def test_s3_negativ_kein_einhaengen_unter_dev(self):
        """Am alten Stand rot (auch nach Runde 1): `in_sandbox` hängte `platz`, Marke und Prüfumgebung unter /dev/shm nach `--dev /dev` ein. Jetzt ist
        jeder solche Ort `sandbox_fehlt`, unter jeder Betriebsart; außerhalb von /dev ist die Liste wie vorher und hat kein Ziel unter /dev."""
        draussen = (Path("/w/lauf"), Path("/w/lauf.marke"), Path("/w/umgebung"))
        faelle = {"schreiben": (Path("/dev/shm/x/lauf"), draussen[1], draussen[2]), "marke": (draussen[0], Path("/dev/shm/x/lauf.marke"), draussen[2]),
                  "lesbar": (draussen[0], draussen[1], Path("/dev/shm/x/umgebung")), "/dev selbst": (Path("/dev"), draussen[1], draussen[2]),
                  "pts": (draussen[0], draussen[1], Path("/dev/pts"))}
        for betrieb in ("linux", "wsl", "macos"):
            with mock.patch.object(kern, "betriebsart", return_value=betrieb), mock.patch.object(prueflauf, "_in_bwrap_huelle", return_value=False), \
                    mock.patch.object(prueflauf, "_wsl_ordner", return_value=[]):
                for name, (schreiben, marke, lesbar) in faelle.items():
                    with self.subTest(betrieb=betrieb, fall=name), self.assertRaises(prueflauf._Fehler) as fehler:
                        prueflauf.in_sandbox("bwrap", ["python3", "-m", "unittest"], schreiben / "baum", [schreiben], [Path("/w/heim")], marke, [lesbar],
                                             seccomp_fd=7)
                    self.assertEqual(fehler.exception.grund, "sandbox_fehlt")
                argv = prueflauf.in_sandbox("bwrap", ["python3", "-m", "unittest"], draussen[0] / "baum", [draussen[0]], [Path("/w/heim")], draussen[1],
                                            [draussen[2]], seccomp_fd=7)
                vor = argv[:argv.index("--")]
                ziele = [vor[i + 2] for i, wort in enumerate(vor) if wort in ("--bind", "--ro-bind") and vor[i + 1:i + 3] != ["/", "/"]]
                self.assertEqual(ziele, [str(draussen[2]), str(draussen[0]), str(draussen[1])])
                self.assertFalse([z for z in ziele if z == "/dev" or z.startswith("/dev/")])


class Huelle(unittest.TestCase):
    """U1-a: Erkennung der Hülle über die Marke (`sandbox_check` auf den Prozess), nie über einen Namen in der Umgebung."""

    def setUp(self):
        self.wurzel = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, self.wurzel, ignore_errors=True)
        self.platz = self.wurzel / "lauf"
        (self.platz / "tmp").mkdir(parents=True)
        self.marke = prueflauf._marke(self.platz)

    def umgebung(self):
        return mock.patch.dict(os.environ, {"TMPDIR": str(self.platz / "tmp"), "HOME": str(self.platz / "home")})

    def test_ohne_sandbox_keine_huelle(self):
        """Ein Prozess ohne Sandbox darf `marke/nein` lesen: keine Hülle, auch wenn die Umgebung auf die Marke zeigt."""
        with self.umgebung(), mock.patch.object(prueflauf, "_in_der_sandbox", return_value=False):
            self.assertIsNone(prueflauf.huelle_marke())

    def test_marke_in_der_huelle_gefunden(self):
        with self.umgebung(), mock.patch.object(prueflauf.platform, "system", return_value="Darwin"), \
                mock.patch.object(prueflauf, "_in_der_sandbox", side_effect=lambda pid, marke: marke == self.marke) as pruefen:
            self.assertEqual(prueflauf.huelle_marke(), self.marke)
        pruefen.assert_called_with(os.getpid(), self.marke)

    def test_marke_bei_verschachteltem_tmpdir_gefunden(self):
        """U9: TMPDIR liegt tiefer unter `platz/tmp`: die Suche prüft die Vorfahren und findet die Marke neben `platz`."""
        tief = self.platz / "tmp" / "a" / "b"
        tief.mkdir(parents=True)
        with mock.patch.dict(os.environ, {"TMPDIR": str(tief), "HOME": ""}), mock.patch.object(prueflauf.platform, "system", return_value="Darwin"), \
                mock.patch.object(prueflauf, "_in_der_sandbox", side_effect=lambda pid, marke: marke == self.marke) as pruefen:
            self.assertEqual(prueflauf.huelle_marke(), self.marke)
        pruefen.assert_called_with(os.getpid(), self.marke)

    def test_marke_datei_ohne_passende_sandbox_zaehlt_nicht_verschachtelt(self):
        """U9, Negativtest: Die Marke-Datei liegt da, aber `sandbox_check` bestätigt den Prozess nicht: keine Hülle, auch nicht über einen Vorfahren."""
        tief = self.platz / "tmp" / "a" / "b"
        tief.mkdir(parents=True)
        self.assertTrue((self.marke / "ja").is_file())
        with mock.patch.dict(os.environ, {"TMPDIR": str(tief), "HOME": str(tief)}), mock.patch.object(prueflauf.platform, "system", return_value="Darwin"), \
                mock.patch.object(prueflauf, "_in_der_sandbox", return_value=False):
            self.assertIsNone(prueflauf.huelle_marke())

    def test_fehlende_marke_keine_huelle(self):
        shutil.rmtree(self.marke)
        with self.umgebung(), mock.patch.object(prueflauf.platform, "system", return_value="Darwin"), \
                mock.patch.object(prueflauf, "_in_der_sandbox", side_effect=lambda pid, marke: marke == self.marke):
            self.assertIsNone(prueflauf.huelle_marke())

    def test_nur_macos(self):
        with self.umgebung(), mock.patch.object(prueflauf.platform, "system", return_value="Linux"), \
                mock.patch.object(prueflauf, "_in_der_sandbox", side_effect=lambda pid, marke: marke == self.marke):
            self.assertIsNone(prueflauf.huelle_marke())

    def test_probe_in_der_huelle_braucht_eine_nicht_beschreibbare_marke(self):
        """Lässt sich die Marke beschreiben, ist der Prozess nicht in der Hülle der Marke: die Probe scheitert und räumt auf."""
        self.assertFalse(prueflauf._huelle_pruefen(self.marke))
        self.assertFalse((self.marke / "probe").exists())
        with mock.patch.object(Path, "write_bytes", side_effect=PermissionError), \
                mock.patch.object(prueflauf, "_in_der_sandbox", side_effect=lambda pid, marke: marke == self.marke):
            self.assertTrue(prueflauf._huelle_pruefen(self.marke))

    def test_sandbox_pruefen_nutzt_die_huelle_statt_einer_zweiten(self):
        with mock.patch.object(prueflauf, "huelle_marke", return_value=self.marke), mock.patch.object(prueflauf, "_huelle_pruefen", return_value=True) as huelle, \
                mock.patch.object(prueflauf.subprocess, "run", side_effect=AssertionError("keine zweite Hülle")):
            self.assertTrue(prueflauf.sandbox_pruefen("seatbelt", self.wurzel))
        huelle.assert_called_once_with(self.marke)

    def test_laufen_ohne_zweite_huelle(self):
        baum = self.wurzel / "baum"
        baum.mkdir()
        (self.wurzel / "lauf2").mkdir()
        with mock.patch.object(prueflauf, "huelle_marke", return_value=self.marke), mock.patch.object(prueflauf, "in_sandbox", side_effect=AssertionError("keine zweite Hülle")), \
                mock.patch.object(prueflauf, "_kehren", return_value=""):
            ergebnis, _, ausgabe = prueflauf._laufen("seatbelt", ["/bin/echo", "da"], baum, self.wurzel / "lauf2", 30)
        self.assertEqual((ergebnis, ausgabe.strip()), ("gruen", "da"))


# Prüfung zu Patch 0.16.3, Teil 2, Befund 12: wörtliche Ausgaben von pytest 9.2.0 (gepinnt in model/pruefumgebung-3.12.txt und -3.14.txt), erzeugt mit
# `python3 -m pytest <datei> -q -rA` (PYTEST_9_QQ mit `-q -rA -q`, also `-qq` wie bei `addopts = "-q"`). PYTEST_9_SUBTEST_UNITTEST: `subTest` von unittest,
# PYTEST_9_SUBTESTS: Fixture `subtests`; beide zählen bestandene Unter-Tests als `subtests passed`, einen roten bei `failed`.
PYTEST_9_MISCHUNG = (".FE.EsxX....                                                             [100%]\n"
                     "==================================== ERRORS ====================================\n"
                     "_____________________ ERROR at setup of test_setup_fehler ______________________\n"
                     "\n"
                     "    @pytest.fixture\n"
                     "    def kaputt():\n"
                     '>       raise RuntimeError("setup")\n'
                     "E       RuntimeError: setup\n"
                     "\n"
                     "tests/unit/test_mix.py:11: RuntimeError\n"
                     "____________________ ERROR at teardown of test_abbau_fehler ____________________\n"
                     "\n"
                     "    @pytest.fixture\n"
                     "    def abbau():\n"
                     "        yield\n"
                     '>       raise RuntimeError("teardown")\n'
                     "E       RuntimeError: teardown\n"
                     "\n"
                     "tests/unit/test_mix.py:19: RuntimeError\n"
                     "=================================== FAILURES ===================================\n"
                     "___________________________________ test_rot ___________________________________\n"
                     "\n"
                     "    def test_rot():\n"
                     ">       assert 1 == 2\n"
                     "E       assert 1 == 2\n"
                     "\n"
                     "tests/unit/test_mix.py:7: AssertionError\n"
                     "==================================== PASSES ====================================\n"
                     "=================================== XPASSES ====================================\n"
                     "=========================== short test summary info ============================\n"
                     "PASSED tests/unit/test_mix.py::test_gut\n"
                     "PASSED tests/unit/test_mix.py::test_abbau_fehler\n"
                     "PASSED tests/unit/test_mix.py::test_p[a b]\n"
                     "PASSED tests/unit/test_mix.py::test_p[1.5]\n"
                     "PASSED tests/unit/test_mix.py::test_p[x - y]\n"
                     "PASSED tests/unit/test_mix.py::TestK::test_m\n"
                     "SKIPPED [1] tests/unit/test_mix.py:24: ohne Netz\n"
                     "XFAIL tests/unit/test_mix.py::test_bekannt - bekannt\n"
                     "XPASS tests/unit/test_mix.py::test_ueberraschend - erwartet rot\n"
                     "ERROR tests/unit/test_mix.py::test_setup_fehler - RuntimeError: setup\n"
                     "ERROR tests/unit/test_mix.py::test_abbau_fehler - RuntimeError: teardown\n"
                     "FAILED tests/unit/test_mix.py::test_rot - assert 1 == 2\n"
                     "1 failed, 6 passed, 1 skipped, 1 xfailed, 1 xpassed, 2 errors in 0.02s\n")
PYTEST_9_SUBTEST_UNITTEST = ("...                                                               [100%]\n"
                             "=================================== FAILURES ===================================\n"
                             "________________________________ T.test_s (i=2) ________________________________\n"
                             "\n"
                             "self = <test_ut.T testMethod=test_s>\n"
                             "\n"
                             "    def test_s(self):\n"
                             "        for i in range(3):\n"
                             "            with self.subTest(i=i):\n"
                             ">               self.assertTrue(i < 2)\n"
                             "E               AssertionError: False is not true\n"
                             "\n"
                             "tests/unit/test_ut.py:7: AssertionError\n"
                             "==================================== PASSES ====================================\n"
                             "_______________________________ T.test_alle_gut ________________________________\n"
                             "----------------------------- Captured stdout call -----------------------------\n"
                             "uu\n"
                             "___________________________________ T.test_s ___________________________________\n"
                             "----------------------------- Captured stdout call -----------------------------\n"
                             "uuu\n"
                             "_________________________________ T.test_s_msg _________________________________\n"
                             "----------------------------- Captured stdout call -----------------------------\n"
                             "u-\n"
                             "=========================== short test summary info ============================\n"
                             "PASSED tests/unit/test_ut.py::T::test_alle_gut\n"
                             "PASSED tests/unit/test_ut.py::T::test_s\n"
                             "PASSED tests/unit/test_ut.py::T::test_s_msg\n"
                             "SUBSKIPPED[mit Text] (i=1) [1] tests/unit/test_ut.py:9: weg\n"
                             "SUBFAILED(i=2) tests/unit/test_ut.py::T::test_s - AssertionError: False is no...\n"
                             "1 failed, 3 passed, 1 skipped, 5 subtests passed in 0.02s\n")
PYTEST_9_SUBTESTS = ("uuuF                                                                     [100%]\n"
                     "=================================== FAILURES ===================================\n"
                     "__________________________ test_fixture [Fall] (i=1) ___________________________\n"
                     "\n"
                     "subtests = <_pytest.subtests.Subtests object at 0x1078d6660>\n"
                     "\n"
                     "    def test_fixture(subtests):\n"
                     "        for i in range(3):\n"
                     '            with subtests.test(msg="Fall", i=i):\n'
                     ">               assert i != 1\n"
                     "E               assert 1 != 1\n"
                     "\n"
                     "tests/unit/test_sub.py:4: AssertionError\n"
                     "_________________________________ test_fixture _________________________________\n"
                     "contains 1 failed subtest\n"
                     "=========================== short test summary info ============================\n"
                     "SUBFAILED[Fall] (i=1) tests/unit/test_sub.py::test_fixture - assert 1 != 1\n"
                     "FAILED tests/unit/test_sub.py::test_fixture - contains 1 failed subtest\n"
                     "2 failed, 2 subtests passed in 0.02s\n")
PYTEST_9_QQ = ("..                                                                     [100%]\n"
               "==================================== PASSES ====================================\n"
               "___________________________________ G.test_a ___________________________________\n"
               "----------------------------- Captured stdout call -----------------------------\n"
               "uu\n"
               "=========================== short test summary info ============================\n"
               "PASSED tests/unit/test_gruen.py::G::test_a\n"
               "PASSED tests/unit/test_gruen.py::test_b\n")


class Befund(PrueflaufTest):
    """Eintrag 054, 2.6: Für den Messlauf liest `commit_pruefen` die volle Ausgabe (vor dem Aufräumen) und liefert Zahlen und Namen der roten Tests. Signatur und
    Rückgabe von `_laufen` und `_einzeln` bleiben; der Zustimmungslauf ignoriert das Feld."""

    def datei(self, text, name="lauf-x.ausgabe"):
        pfad = self.home / name
        pfad.write_text(text, encoding="utf-8")
        return pfad

    def test_unittest_befund_zahlen(self):
        for text, erwartet in (
                ("..\n------\nRan 2 tests in 0.010s\n\nOK\n", {"tests": 2, "fehlschlaege": 0, "fehler": 0, "uebersprungen": 0, "namen": []}),
                ("sss.\nRan 4 tests in 0.010s\n\nOK (skipped=3)\n", {"tests": 4, "fehlschlaege": 0, "fehler": 0, "uebersprungen": 3, "namen": []}),
                ("======\nFAIL: test_a (paket.K.test_a)\n---\nTraceback\n======\nERROR: test_b (paket.K.test_b)\n---\nTraceback\n======\nFAIL: test_c (paket.L.test_c)\n"
                 "Ran 40 tests in 1.0s\n\nFAILED (failures=2, errors=1, skipped=19)\n",
                 {"tests": 40, "fehlschlaege": 2, "fehler": 1, "uebersprungen": 19, "namen": ["test_a (paket.K.test_a)", "test_b (paket.K.test_b)", "test_c (paket.L.test_c)"]}),
                ("\nRan 0 tests in 0.000s\n\nNO TESTS RAN\n", {"tests": 0, "fehlschlaege": 0, "fehler": 0, "uebersprungen": 0, "namen": []}),
                ("FAIL: test_a (x.K.test_a)\nkeine Summe\n", {}), ("", {}), ("Ran 3 tests in 1.0s\n", {})):
            with self.subTest(text=text[-40:]):
                self.assertEqual(prueflauf.unittest_befund(self.datei(text)), erwartet)
        self.assertEqual(prueflauf.unittest_befund(self.home / "fehlt.ausgabe"), {})

    def test_hoechstens_hundert_namen_und_bereinigt(self):
        koepfe = "".join(f"======\nFAIL: test_{n} (paket.K.test_{n})\n" for n in range(150))
        befund = prueflauf.unittest_befund(self.datei(koepfe + "Ran 150 tests in 1s\n\nFAILED (failures=150)\n"))
        self.assertEqual((befund["fehlschlaege"], len(befund["namen"]), befund["namen"][0], befund["namen"][-1]), (150, 100, "test_0 (paket.K.test_0)", "test_99 (paket.K.test_99)"))
        fremd = "/" + "Users/jemand/geheim"  # zur Laufzeit zusammengesetzt, wie test_aussen.fremder_pfad
        lang = "x" * 500
        befund = prueflauf.unittest_befund(self.datei(f"FAIL: test_p ({fremd}/test_p.py)\nERROR: test_{lang}\nRan 2 tests in 1s\n\nFAILED (failures=1, errors=1)\n"))
        self.assertNotIn(fremd, json.dumps(befund))
        self.assertTrue(befund["namen"][0].startswith("test_p ("))
        self.assertEqual(len(befund["namen"][1]), prueflauf.BEFUND_NAME_LAENGE)
        temp = "/" + "tmp/coase-zustimmung-x"  # ein Temp unter /tmp (Linux) träfe der Scan der Sicherung nicht
        befund = prueflauf.unittest_befund(self.datei(f"FAIL: test_t (m.K.test_t) (pfad='{temp}/lauf-1/baum')\nRan 1 test in 1s\n\nFAILED (failures=1)\n"), Path(temp))
        self.assertEqual(befund["namen"], ["test_t (m.K.test_t) (pfad='<temp>/lauf-1/baum')"])

    def sandbox(self, laufen):
        return (mock.patch.object(prueflauf, "sandbox_art", return_value="seatbelt"), mock.patch.object(prueflauf, "sandbox_pruefen", return_value=True),
                mock.patch.object(prueflauf, "_laufen", side_effect=laufen))

    def test_commit_pruefen_liest_die_volle_ausgabe_vor_dem_aufraeumen(self):
        repo = self.produkt()
        commit = self.git(repo, "rev-parse", "HEAD")
        voll = "======\nFAIL: test_vorn (paket.K.test_vorn)\n" + "Zeile\n" * 3000 + "Ran 5 tests in 1s\n\nFAILED (failures=1)\n"

        def schreibend(art, argv, baum, platz, zeitlimit, lesbar=()):
            (platz.parent / f"{platz.name}.ausgabe").write_text(voll, encoding="utf-8")
            return "rot", "exit 1", prueflauf._ausgabe(platz.parent / f"{platz.name}.ausgabe", platz)

        def ohne_datei(art, argv, baum, platz, zeitlimit, lesbar=()):
            return "gruen", "", "Ran 1 test in 0.1s\n\nOK\n"

        self.modell_mit({"id": "py", "art": "test", "befehl": ["python3", "-m", "pytest", "-q"], "zeitlimit_s": 60})
        m = kern.modell()
        a, b, c = self.sandbox(schreibend)
        with a, b, c:
            lauf = prueflauf.commit_pruefen("unittest", PRODUKT, commit, m)
            pytest_lauf = prueflauf.commit_pruefen("py", PRODUKT, commit, m)
        self.assertEqual((lauf["ergebnis"], lauf["befund"]["fehlschlaege"], lauf["befund"]["namen"]), ("rot", 1, ["test_vorn (paket.K.test_vorn)"]))
        self.assertNotIn("test_vorn", lauf["ausgabe"], "das gekürzte Ende enthält den ersten Namen nicht mehr")
        self.assertEqual(pytest_lauf["befund"], {}, "bei pytest kein Befund")
        a, b, c = self.sandbox(ohne_datei)
        with a, b, c:
            lauf = prueflauf.commit_pruefen("unittest", PRODUKT, commit, m)
        self.assertEqual((lauf["ergebnis"], lauf["befund"]), ("gruen", {}), "mit gemocktem _laufen ohne Datei ist der Befund leer")
        with mock.patch.object(prueflauf, "sandbox_art", return_value=None):
            self.assertEqual(prueflauf.commit_pruefen("unittest", PRODUKT, commit, m)["befund"], {})

    def test_pytest_befund_zahlen_und_knoten(self):
        """Patch 0.16.3, Teil 2: Zahlen aus der letzten Summenzeile von pytest (mit und ohne `=`), Testknoten nur aus der letzten Kurzübersicht."""
        voll = ("tests/unit/test_a.py .Fsx\n"
                "PASSED tests/unit/test_falle.py::test_im_stdout\n"
                "=========================== short test summary info ============================\n"
                "PASSED tests/unit/test_a.py::test_gut\n"
                "PASSED tests/unit/test_a.py::K::test_p[1-x]\n"
                "SKIPPED [2] tests/unit/test_a.py:7: ohne Netz\n"
                "XFAIL tests/unit/test_a.py::test_bekannt - Grund\n"
                "XPASS tests/unit/test_a.py::test_ueberraschend - Grund\n"
                "FAILED tests/unit/test_a.py::test_rot - AssertionError: 1 == 2\n"
                "ERROR tests/unit/test_a.py::test_kaputt - fixture 'f' not found\n"
                "==== 1 failed, 2 passed, 2 skipped, 4 deselected, 1 xfailed, 1 xpassed, 1 warning, 1 error in 0.31s ====\n")
        befund = prueflauf.pytest_befund(self.datei(voll))
        self.assertEqual({k: befund[k] for k in ("tests", "fehlschlaege", "fehler", "uebersprungen", "bestanden", "xfail", "xpass", "abgewaehlt",
                                                 "teiltests_bestanden")},
                         {"tests": 8, "fehlschlaege": 1, "fehler": 1, "uebersprungen": 2, "bestanden": 2, "xfail": 1, "xpass": 1, "abgewaehlt": 4,
                          "teiltests_bestanden": 0})
        self.assertEqual(befund["namen"], ["tests/unit/test_a.py::test_rot", "tests/unit/test_a.py::test_kaputt"])
        self.assertEqual([(k["knoten"], k["ergebnis"], k.get("anzahl")) for k in befund["knoten"]],
                         [("tests/unit/test_a.py::test_gut", "passed", None), ("tests/unit/test_a.py::K::test_p[1-x]", "passed", None),
                          ("tests/unit/test_a.py:7", "skipped", 2), ("tests/unit/test_a.py::test_bekannt", "xfail", None),
                          ("tests/unit/test_a.py::test_ueberraschend", "xpass", None), ("tests/unit/test_a.py::test_rot", "failed", None),
                          ("tests/unit/test_a.py::test_kaputt", "error", None)])
        null = {"tests": 0, "fehlschlaege": 0, "fehler": 0, "uebersprungen": 0, "bestanden": 0, "xfail": 0, "xpass": 0, "abgewaehlt": 0,
                "teiltests_bestanden": 0, "namen": [], "knoten": []}
        for text, erwartet in (("..\n2 passed in 0.01s\n", {**null, "tests": 2, "bestanden": 2}),
                               ("\n5 deselected in 0.01s\n", {**null, "abgewaehlt": 5}),
                               ("no tests ran in 0.01s\n", null),
                               ("FAILED tests/x.py::t - a\nkeine Summe\n", {}), ("", {}), ("Ran 3 tests in 1.0s\n\nOK\n", {})):
            with self.subTest(text=text[-30:]):
                self.assertEqual(prueflauf.pytest_befund(self.datei(text)), erwartet)
        self.assertEqual(prueflauf.pytest_befund(self.home / "fehlt.ausgabe"), {})
        viele = "=== short test summary info ===\n" + "".join(f"PASSED tests/t.py::test_{n}\n" for n in range(prueflauf.BEFUND_KNOTEN_MAX + 5))
        gekappt = prueflauf.pytest_befund(self.datei(viele + "505 passed in 1s\n"))
        self.assertEqual((len(gekappt["knoten"]), gekappt["knoten_gesamt"]), (prueflauf.BEFUND_KNOTEN_MAX, prueflauf.BEFUND_KNOTEN_MAX + 5),
                         "Prüfung zu Teil 2, Befund 6: die Kappung ist sichtbar")
        self.assertNotIn("knoten_gesamt", prueflauf.pytest_befund(self.datei("=== short test summary info ===\nPASSED tests/t.py::test_a\n1 passed in 0s\n")))

    def test_pytest_9_echte_ausgabe(self):
        """Prüfung zu Patch 0.16.3, Teil 2, Befunde 1, 2, 5 und 12: wörtliche Ausgaben von pytest 9.2.0. Unter-Tests (`2 subtests passed`, `SUBFAILED(i=2) …`)
        machen den Befund nicht mehr leer, ein roter Unter-Test steht in `namen`; `bestanden` und `xpass` stehen da, `tests` zählt Meldungen (ein Fehler im
        Abbau eines bestandenen Tests ist eine zweite); Knoten mit Leerzeichen bleiben ganz."""
        befund = prueflauf.pytest_befund(self.datei(PYTEST_9_MISCHUNG))
        self.assertEqual({k: v for k, v in befund.items() if k not in ("namen", "knoten")},
                         {"tests": 12, "fehlschlaege": 1, "fehler": 2, "uebersprungen": 1, "bestanden": 6, "xfail": 1, "xpass": 1, "abgewaehlt": 0,
                          "teiltests_bestanden": 0})
        self.assertEqual(befund["namen"], ["tests/unit/test_mix.py::test_setup_fehler", "tests/unit/test_mix.py::test_abbau_fehler",
                                           "tests/unit/test_mix.py::test_rot"])
        x = "tests/unit/test_mix.py::"
        self.assertEqual([(k["knoten"], k["ergebnis"]) for k in befund["knoten"]],
                         [(x + "test_gut", "passed"), (x + "test_abbau_fehler", "passed"), (x + "test_p[a b]", "passed"), (x + "test_p[1.5]", "passed"),
                          (x + "test_p[x - y]", "passed"), (x + "TestK::test_m", "passed"), ("tests/unit/test_mix.py:24", "skipped"),
                          (x + "test_bekannt", "xfail"), (x + "test_ueberraschend", "xpass"), (x + "test_setup_fehler", "error"),
                          (x + "test_abbau_fehler", "error"), (x + "test_rot", "failed")])
        befund = prueflauf.pytest_befund(self.datei(PYTEST_9_SUBTEST_UNITTEST))
        self.assertEqual({k: v for k, v in befund.items() if k not in ("namen", "knoten")},
                         {"tests": 5, "fehlschlaege": 1, "fehler": 0, "uebersprungen": 1, "bestanden": 3, "xfail": 0, "xpass": 0, "abgewaehlt": 0,
                          "teiltests_bestanden": 5})
        self.assertEqual(befund["namen"], ["tests/unit/test_ut.py::T::test_s"], "der rote Unter-Test, obwohl der Knoten davor als passed steht")
        self.assertEqual(befund["knoten"][-2:], [{"knoten": "tests/unit/test_ut.py:9", "ergebnis": "skipped", "anzahl": 1},
                                                 {"knoten": "tests/unit/test_ut.py::T::test_s", "ergebnis": "failed", "teiltest": "(i=2)"}])
        befund = prueflauf.pytest_befund(self.datei(PYTEST_9_SUBTESTS))
        self.assertEqual((befund["tests"], befund["fehlschlaege"], befund["bestanden"], befund["teiltests_bestanden"]), (2, 2, 0, 2))
        self.assertEqual(befund["namen"], ["tests/unit/test_sub.py::test_fixture"])
        self.assertEqual(befund["knoten"], [{"knoten": "tests/unit/test_sub.py::test_fixture", "ergebnis": "failed", "teiltest": "[Fall] (i=1)"},
                                            {"knoten": "tests/unit/test_sub.py::test_fixture", "ergebnis": "failed"}])
        self.assertEqual(prueflauf.pytest_befund(self.datei(PYTEST_9_QQ)), {}, "-qq: ohne Summenzeile kein Befund (Grenze, OFFEN.md m0163-12)")
        for zeile, erwartet in (("2 passed, 1 xpassed, 2 subtests passed in 0.01s", {"passed": 2, "xpassed": 1, "subtests passed": 2}),
                                ("==== 1 failed, 1 passed, 2 subtests passed in 0.01s ====", {"failed": 1, "passed": 1, "subtests passed": 2}),
                                ("1 passed, 1 error in 0.01s", {"passed": 1, "error": 1}), ("3 passed, 2 warnings in 1.00s", {"passed": 3}),
                                ("no tests ran in 0.00s", {}), ("Ran 3 tests in 0.1s", None), ("2 passed", None)):
            with self.subTest(zeile=zeile):
                self.assertEqual(prueflauf.pytest_summenzeile(zeile), erwartet)
        for zeile, erwartet in (("SUBXFAIL[a - b] (i=1) tests/x.py::test_y - weil", {"knoten": "tests/x.py::test_y", "ergebnis": "xfail", "teiltest": "[a - b] (i=1)"}),
                                ("SUBFAILED(<subtest>) tests/x.py::K::test_y", {"knoten": "tests/x.py::K::test_y", "ergebnis": "failed", "teiltest": "(<subtest>)"}),
                                ("SKIPPED tests/x.py::test_y - ohne Netz", {"knoten": "tests/x.py::test_y", "ergebnis": "skipped"}),
                                ("XFAIL at setup of tests/x.py::test_y - weil", {"knoten": "tests/x.py::test_y", "ergebnis": "xfail"}),
                                ("FAILED tests/x.py::test_p[x - y] - assert 0", {"knoten": "tests/x.py::test_p[x - y]", "ergebnis": "failed"}),
                                ("ERROR tests/unit/test_bad.py", {"knoten": "tests/unit/test_bad.py", "ergebnis": "error"}), ("irgendwas", None)):
            with self.subTest(zeile=zeile):
                self.assertEqual(prueflauf._pytest_knoten(zeile, None), erwartet)

    def test_auswahl_ohne_symlink(self):
        """Prüfung zu Patch 0.16.3, Teil 2, Befund 4: Ein symbolischer Link im Commit ist ein blob, aber keine Testdatei; die Auswahl verweigert ihn."""
        repo = self.produkt({"tests/test_x.py": "def test_x():\n    pass\n"})
        (repo / "tests" / "test_link.py").symlink_to("../README.md")
        self.git(repo, "add", "-A")
        self.git(repo, *GIT_ICH, "commit", "--quiet", "-m", "Link")
        commit = self.git(repo, "rev-parse", "HEAD")
        prueflauf.auswahl_dateien_pruefen(PRODUKT, commit, ["tests/test_probe.py", "tests/test_x.py::test_x"])
        with self.assertRaises(kern.Verweigert) as fehler:
            prueflauf.auswahl_dateien_pruefen(PRODUKT, commit, ["tests/test_x.py", "tests/test_link.py"])
        self.assertEqual((fehler.exception.grund, fehler.exception.daten),
                         ("auswahl_datei_fehlt", {"datei": "tests/test_link.py", "produkt": PRODUKT, "commit": commit, "ursache": "symlink"}))

    def test_auswahl_pruefen_und_testordner(self):
        """Patch 0.16.3, Teil 2: Die Auswahl ist fest (ohne Doppelte, sortiert); der Testordner kommt aus dem Befehl der Suite."""
        suite = {"id": "py", "art": "test", "befehl": ["python3", "-m", "pytest", "tests/unit", "-q"], "zeitlimit_s": 60}
        self.assertEqual(prueflauf.testordner(suite), "tests")
        self.assertEqual(prueflauf.testordner({**suite, "befehl": ["python3", "-m", "pytest", "-q"]}), "")
        self.assertEqual(prueflauf.testordner({**suite, "befehl": ["python3", "-m", "pytest", "tests", "pruefungen/x", "-q"]}), "")
        self.assertEqual(prueflauf.auswahl_pruefen(["tests/b.py", "tests/a.py::T::t_1", "tests/b.py"], suite), ["tests/a.py::T::t_1", "tests/b.py"])
        for leer in (None, []):
            self.assertEqual(prueflauf.auswahl_pruefen(leer, {"befehl": ["python3", "-m", "unittest"]}), [])
        with self.assertRaises(kern.Verweigert) as fehler:
            prueflauf.auswahl_pruefen(["tests/a.py"], {**suite, "befehl": ["python3", "-m", "pytest", "-q"]})
        self.assertEqual((fehler.exception.grund, fehler.exception.daten), ("auswahl_ausserhalb", {"eintrag": "tests/a.py", "testordner": ""}))
        with self.assertRaises(kern.Verweigert) as fehler:
            prueflauf.auswahl_pruefen(["tests/a.py"], {"id": "unittest", "befehl": ["python3", "-m", "unittest"]})
        self.assertEqual((fehler.exception.grund, fehler.exception.daten), ("auswahl_nicht_moeglich", {"pruefung": "unittest"}))
        for wert in ("tests/unit/tést.py", "\uff0dk", "tests/unit/test_x.py::test_\u0430", "tests/unit/test_x.py\u2028"):  # Prüfung zu Teil 2, Befund 12
            with self.subTest(wert=wert), self.assertRaises(kern.Verweigert) as fehler:
                prueflauf.auswahl_pruefen([wert], suite)
            self.assertEqual(fehler.exception.grund, "auswahl_zeichen")

    def test_commit_pruefen_mit_auswahl_fail_closed(self):
        """Patch 0.16.3, Teil 2: `commit_pruefen` prüft die Auswahl noch einmal. Ein Verstoß endet als `fehler` mit dem Code, ohne Lauf; ohne Auswahl bleibt
        der Befehl der Suite."""
        repo = self.produkt()
        commit = self.git(repo, "rev-parse", "HEAD")
        self.modell_mit({"id": "py", "art": "test", "befehl": ["python3", "-m", "pytest", "tests", "-q"], "zeitlimit_s": 60},
                        {"id": "ohne-discover", "art": "test", "befehl": ["python3", "-m", "unittest", "tests.test_probe"], "zeitlimit_s": 60})
        m = kern.modell()
        aufrufe = []

        def laufen(art, argv, baum, platz, zeitlimit, lesbar=()):
            aufrufe.append(argv[1:])
            (platz.parent / f"{platz.name}.ausgabe").write_text("=== short test summary info ===\nPASSED tests/test_probe.py::Probe::test_probe_liegt_im_repo\n"
                                                                 "1 passed in 0.01s\n", encoding="utf-8")
            return "gruen", "", ""

        a, b, c = self.sandbox(laufen)
        with a, b, c:
            for auswahl, grund in ((["-k", "x"], "auswahl_option"), (["/etc/passwd"], "auswahl_pfad"), (["tests/x.py;id"], "auswahl_zeichen"),
                                   (["README.md"], "auswahl_ausserhalb")):
                with self.subTest(auswahl=auswahl):
                    self.assertEqual(prueflauf.commit_pruefen("py", PRODUKT, commit, m, auswahl=auswahl),
                                     {"ergebnis": "fehler", "grund": grund, "ausgabe": "", "dauer_ms": 0, "befund": {}})
            self.assertEqual(prueflauf.commit_pruefen("ohne-discover", PRODUKT, commit, m, auswahl=["tests/test_probe.py"])["grund"], "auswahl_nicht_moeglich")
            self.assertEqual(aufrufe, [], "kein Lauf")
            lauf = prueflauf.commit_pruefen("py", PRODUKT, commit, m, auswahl=["tests/test_probe.py::Probe::test_probe_liegt_im_repo"])
            prueflauf.commit_pruefen("py", PRODUKT, commit, m)
        self.assertEqual(aufrufe, [["-m", "pytest", "tests/test_probe.py::Probe::test_probe_liegt_im_repo", "-q", "-rA"], ["-m", "pytest", "tests", "-q"]])
        self.assertEqual((lauf["ergebnis"], lauf["befund"]["tests"], lauf["befund"]["knoten"]),
                         ("gruen", 1, [{"knoten": "tests/test_probe.py::Probe::test_probe_liegt_im_repo", "ergebnis": "passed"}]))

    def test_suite_infra_fuer_zustimmung_und_messlauf(self):
        import zustimmung
        self.assertIs(zustimmung.TESTLAUF_INFRA, prueflauf.SUITE_INFRA)
        self.assertLessEqual(prueflauf.INFRA | {"lauf_abgebrochen", "lauf_ohne_wirkung"}, prueflauf.SUITE_INFRA)


# S-431: eine Testdatei mit gutem, rotem und übersprungenem Fall; sie importiert ihren Nachbarn aus dem Startordner wie unter `discover`.
UNITTEST_DATEI = """import unittest

import nachbar


class Gruppe(unittest.TestCase):
    def setUp(self):
        self.wert = nachbar.WERT

    def test_gut(self):
        self.assertEqual(self.wert, 1)

    def test_rot(self):
        self.fail("rot")


class Rest(unittest.TestCase):
    def test_auch_gut(self):
        pass

    @unittest.skip("später")
    def test_spaeter(self):
        pass
"""
UNITTEST_SUITE = {"id": "ut", "art": "test", "befehl": ["python3", "-m", "unittest", "discover", "-s", "tests", "-p", "test_[a-m]*.py"], "zeitlimit_s": 60}


class AuswahlUnittest(PrueflaufTest):
    """S-431 (G-64, T-100): Auswahl einzelner Testknoten auch für unittest."""

    def stand(self):
        repo = self.produkt({"tests/test_auswahl.py": UNITTEST_DATEI, "tests/nachbar.py": "WERT = 1\n"})
        self.modell_mit(UNITTEST_SUITE)
        return repo, self.git(repo, "rev-parse", "HEAD")

    def test_unittest_auswahl_wird_deterministisch_geprueft(self):
        """Negativtest: Was `discover` der Suite nicht lädt, was keine Testmethode ist und jede andere Form des Befehls wird verweigert."""
        self.assertEqual(prueflauf.auswahl_pruefen(["tests/test_b.py::K::test_x", "tests/test_a.py::K", "tests/test_a.py::K"], UNITTEST_SUITE),
                         ["tests/test_a.py::K", "tests/test_b.py::K::test_x"])
        for wert, grund in (("tests/test_z.py", "auswahl_ausserhalb"),  # passt nicht zum Muster der Suite
                            ("tests/unter/test_a.py", "auswahl_ausserhalb"), ("anders/test_a.py", "auswahl_ausserhalb"),
                            ("tests/test_a-b.py", "auswahl_ausserhalb"), ("tests/test_a.txt", "auswahl_ausserhalb"),
                            ("tests/test_a.py::K::setUp", "auswahl_knoten"), ("tests/test_a.py::K::tearDown", "auswahl_knoten"),
                            ("tests/test_a.py::test_p[1]", "auswahl_knoten"), ("tests/test_a.py::K-1", "auswahl_knoten"),
                            ("-k", "auswahl_option"), ("tests/../test_a.py", "auswahl_pfad"), ("tests/test_a.py;id", "auswahl_zeichen")):
            with self.subTest(wert=wert), self.assertRaises(kern.Verweigert) as fehler:
                prueflauf.auswahl_pruefen([wert], UNITTEST_SUITE)
            self.assertEqual(fehler.exception.grund, grund)
        for befehl in (["python3", "-m", "unittest"], ["python3", "-m", "unittest", "tests.test_a"], ["python3", "-m", "unittest", "discover"],
                       ["python3", "-m", "unittest", "discover", "-s", "tests", "-k", "x"], ["python3", "-m", "unittest", "discover", "-s", "a", "-t", "."],
                       ["npm", "test"]):
            with self.subTest(befehl=befehl), self.assertRaises(kern.Verweigert) as fehler:
                prueflauf.auswahl_pruefen(["tests/test_a.py"], {**UNITTEST_SUITE, "befehl": befehl})
            self.assertEqual(fehler.exception.grund, "auswahl_nicht_moeglich")

    def test_unittest_namen_ohne_doppelte(self):
        self.assertEqual(prueflauf.unittest_namen(["tests/test_a.py::K::test_x", "tests/test_a.py::K", "tests/test_a.py::Kx", "tests/test_b.py",
                                                   "tests/test_b.py::K::test_y"]), ["test_a.K", "test_a.Kx", "test_b"])

    @mit_sandbox
    def test_unittest_knoten_laufen_in_der_sandbox(self):
        """Echter Lauf: Nur die gewählten Knoten laufen; rot, übersprungen und ein Knoten, den es nicht gibt, sind nie grün."""
        _, commit = self.stand()
        for auswahl, ergebnis, tests, grund in (
                (["tests/test_auswahl.py::Gruppe::test_gut"], "gruen", 1, ""),
                (["tests/test_auswahl.py::Gruppe::test_gut", "tests/test_auswahl.py::Rest::test_auch_gut"], "gruen", 2, ""),
                (["tests/test_auswahl.py::Gruppe"], "rot", 2, "exit 1"),
                (["tests/test_auswahl.py::Rest"], "rot", 2, "tests_uebersprungen"),
                (["tests/test_auswahl.py"], "rot", 4, "exit 1"),
                (["tests/test_auswahl.py::Gruppe::test_fehlt"], "rot", 1, "exit 1"),
                (["tests/test_auswahl.py::Fehlt"], "rot", 1, "exit 1")):
            with self.subTest(auswahl=auswahl):
                lauf = prueflauf.commit_pruefen("ut", PRODUKT, commit, kern.modell(), auswahl=auswahl)
                self.assertEqual((lauf["ergebnis"], lauf["grund"], lauf["befund"].get("tests")), (ergebnis, grund, tests), lauf["ausgabe"])
        lauf = prueflauf.commit_pruefen("ut", PRODUKT, commit, kern.modell(), auswahl=["tests/test_auswahl.py::Gruppe"])
        self.assertEqual((lauf["befund"]["fehlschlaege"], lauf["befund"]["fehler"], len(lauf["befund"]["namen"])), (1, 0, 1))
        self.assertIn("test_rot", lauf["befund"]["namen"][0])

    @mit_sandbox
    def test_unittest_teilmessung_nimmt_neue_testdateien_mit(self):
        """A-k24 Teil 4 auch bei unittest: Eine neue Datei der Suite läuft mit, ein roter macht rot; eine außerhalb des Musters gehört nicht dazu."""
        repo, _ = self.stand()
        self.git(repo, "checkout", "--quiet", "-b", "neu")
        rot = "import unittest\n\n\nclass N(unittest.TestCase):\n    def test_neu(self):\n        self.fail('neu')\n"
        for name in ("test_dazu.py", "test_zzz.py"):
            (repo / "tests" / name).write_text(rot, encoding="utf-8")
        self.git(repo, "add", "-A")
        self.git(repo, *GIT_ICH, "commit", "--quiet", "-m", "neu")
        commit = self.git(repo, "rev-parse", "HEAD")
        self.git(repo, "checkout", "--quiet", "main")
        lauf = prueflauf.commit_pruefen("ut", PRODUKT, commit, kern.modell(), auswahl=["tests/test_auswahl.py::Gruppe::test_gut"], neue_faelle=True)
        self.assertEqual((lauf["ergebnis"], lauf["befund"]["tests"], lauf["befund"]["neu_in_umsetzung_dateien"], lauf["befund"]["neu_mitgelaufen"]),
                         ("rot", 2, ["tests/test_dazu.py"], 1), lauf["ausgabe"])
        self.assertNotIn("neu", lauf["befund"], "neue Testfälle sammelt die Plattform nur bei pytest")

    def test_unittest_teilmessung_mit_testdatei_im_unterordner_laeuft_nicht(self):
        """Fail-closed: Eine neue Testdatei im Unterordner lässt sich nicht auswählen, also läuft nichts."""
        repo, _ = self.stand()
        self.git(repo, "checkout", "--quiet", "-b", "neu")
        (repo / "tests" / "unter").mkdir()
        (repo / "tests" / "unter" / "test_dazu.py").write_text("", encoding="utf-8")
        self.git(repo, "add", "-A")
        self.git(repo, *GIT_ICH, "commit", "--quiet", "-m", "neu")
        commit = self.git(repo, "rev-parse", "HEAD")
        self.git(repo, "checkout", "--quiet", "main")
        lauf = prueflauf.commit_pruefen("ut", PRODUKT, commit, kern.modell(), auswahl=["tests/test_auswahl.py"], neue_faelle=True)
        self.assertEqual((lauf["ergebnis"], lauf["grund"], lauf["befund"]), ("fehler", "neu_unbestimmt", {"neu_hinweis": "testdatei_im_unterordner"}))


# Patch 0.16.5: wörtliche Ausgaben von pytest 9.2.0 mit `--collect-only --verbosity=-1` (Python 3.14), einmal mit `addopts = -q -m "not slow"`.
PYTEST_9_SAMMELN = ("tests/unit/test_a.py::test_a\n"
                    "tests/unit/test_a.py::test_p[1]\n"
                    "tests/unit/test_a.py::test_p[a b]\n"
                    "tests/unit/test_a.py::test_p[c - d]\n"
                    "tests/unit/test_a.py::TestK::test_k\n"
                    "tests/unit/test_a.py::test_s\n"
                    "tests/unit/test_a.py::test_x\n"
                    "\n"
                    "7/8 tests collected (1 deselected) in 0.00s\n")
PYTEST_9_SAMMELN_FEHLER = ("tests/unit/test_a.py::test_a\n"
                           "\n"
                           "==================================== ERRORS ====================================\n"
                           "__________________ ERROR collecting tests/unit/test_kaputt.py __________________\n"
                           "E   SyntaxError: invalid syntax\n"
                           "=========================== short test summary info ============================\n"
                           "ERROR tests/unit/test_kaputt.py\n"
                           "!!!!!!!!!!!!!!!!!!!! Interrupted: 1 error during collection !!!!!!!!!!!!!!!!!!!!\n"
                           "1 test collected, 1 error in 0.15s\n")
PYTEST_9_SAMMELN_QQ = "tests/unit/test_a.py: 7\n\n"  # `-q` aus addopts und ein zweites `-q`: ohne Knoten und ohne Summe
# Nachtrag (blinde Prüfung, M1): pytest 9.2.0 mit `--continue-on-collection-errors` (Exit 1), wörtlich bis auf den Traceback (gekürzt) und den Pfad
# (`<repo>`); einmal mit sammelbaren Dateien davor, einmal ohne (dann beginnt die Ausgabe mit einer Leerzeile vor ERRORS).
PYTEST_9_SAMMELN_WEITER = ("tests/unit/test_ok.py::test_a\n"
                           "tests/unit/test_ok.py::test_b\n"
                           "\n"
                           "==================================== ERRORS ====================================\n"
                           "__________________ ERROR collecting tests/unit/test_kaputt.py __________________\n"
                           "ImportError while importing test module '<repo>/tests/unit/test_kaputt.py'.\n"
                           "tests/unit/test_kaputt.py:1: in <module>\n"
                           "    import nichtda\n"
                           "E   ModuleNotFoundError: No module named 'nichtda'\n"
                           "_____________________ ERROR collecting tests/unit/hilfe.py _____________________\n"
                           "tests/unit/hilfe.py:1: in <module>\n"
                           "=========================== short test summary info ============================\n"
                           "ERROR tests/unit/test_kaputt.py\n"
                           "ERROR tests/unit/hilfe.py\n"
                           "2 tests collected, 2 errors in 0.07s\n")
# Nachgebaut nach der Form oben (nicht wörtlich): eine Zeile im Traceback, die wie ein Knoten aussieht, und die Kurzübersicht mit ` - <meldung>`.
PYTEST_9_SAMMELN_NUR_FEHLER = ("\n"
                               "==================================== ERRORS ====================================\n"
                               "__________________ ERROR collecting tests/unit/test_kaputt.py __________________\n"
                               "tests/unit/test_kaputt.py::nicht_ein_knoten\n"  # eine Zeile im Traceback, die wie ein Knoten aussieht
                               "E   ModuleNotFoundError: No module named 'nichtda'\n"
                               "=========================== short test summary info ============================\n"
                               "ERROR tests/unit/test_kaputt.py - ModuleNotFoundError: No module named 'nichtda'\n"
                               "no tests collected, 1 error in 0.02s\n")


class NeueFaelle(unittest.TestCase):
    """Patch 0.16.5 (OPL-53, Teil 3): Lesen des Sammelns und Einordnen der neuen Testfälle, ohne Lauf. Der Weg durch Messlauf und Takt steht in
    `test_messlauf.NeueFaelle`."""

    def setUp(self):
        self.ordner = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.ordner, True)

    def datei(self, text):
        pfad = self.ordner / "sammeln-x.ausgabe"
        pfad.write_text(text, encoding="utf-8")
        return pfad

    def test_sammel_befund(self):
        knoten, abgewaehlt, kaputt = prueflauf.sammel_befund(self.datei(PYTEST_9_SAMMELN))
        self.assertEqual((len(knoten), knoten[2], knoten[3], abgewaehlt, kaputt),
                         (7, "tests/unit/test_a.py::test_p[a b]", "tests/unit/test_a.py::test_p[c - d]", 1, []))
        self.assertEqual(prueflauf.sammel_befund(self.datei("\nno tests collected in 0.00s\n")), ([], 0, []))
        self.assertEqual(prueflauf.sammel_befund(self.datei("tests/x.py::test_y\n\n1 test collected in 0.01s\n")), (["tests/x.py::test_y"], 0, []))
        self.assertEqual(prueflauf.sammel_befund(self.datei(PYTEST_9_SAMMELN_FEHLER)),
                         (["tests/unit/test_a.py::test_a"], 0, ["tests/unit/test_kaputt.py"]), "den Exit prüft `_sammeln`")
        # Nachtrag (blinde Prüfung, M1): Exit 1 mit `--continue-on-collection-errors`, nicht sammelbare Dateien je Datei, ohne Meldung
        self.assertEqual(prueflauf.sammel_befund(self.datei(PYTEST_9_SAMMELN_WEITER)),
                         (["tests/unit/test_ok.py::test_a", "tests/unit/test_ok.py::test_b"], 0, ["tests/unit/test_kaputt.py", "tests/unit/hilfe.py"]))
        self.assertEqual(prueflauf.sammel_befund(self.datei(PYTEST_9_SAMMELN_NUR_FEHLER)), ([], 0, ["tests/unit/test_kaputt.py"]),
                         "keine Knoten aus dem Abschnitt ERRORS")
        for text in (PYTEST_9_SAMMELN_QQ, "", "tests/x.py::test_y\n\n2 tests collected in 0.01s\n"):
            with self.subTest(text=text), self.assertRaises(prueflauf._Fehler) as fehler:
                prueflauf.sammel_befund(self.datei(text))
            self.assertEqual(fehler.exception.grund, "sammeln_unlesbar", "nie neu 0 aus einer unlesbaren Ausgabe")
        with mock.patch.object(prueflauf, "SAMMELN_KNOTEN_MAX", 3), self.assertRaises(prueflauf._Fehler) as fehler:
            prueflauf.sammel_befund(self.datei(PYTEST_9_SAMMELN))
        self.assertEqual(fehler.exception.grund, "sammeln_zu_viele")

    def test_in_auswahl(self):
        auswahl = ["tests/unit/test_a.py::test_p", "tests/unit/test_b.py", "tests/unit/test_c.py::K"]
        for knoten, erwartet in (("tests/unit/test_a.py::test_p[1]", True), ("tests/unit/test_a.py::test_p", True), ("tests/unit/test_a.py::test_pp", False),
                                 ("tests/unit/test_b.py::X::test_y", True), ("tests/unit/test_bb.py::test_y", False), ("tests/unit/test_c.py::K::test_k", True),
                                 ("tests/unit/test_c.py::KK::test_k", False)):
            with self.subTest(knoten=knoten):
                self.assertIs(prueflauf.in_auswahl(knoten, auswahl), erwartet)

    def test_einordnen(self):
        datei = "tests/unit/test_n.py"
        neu = [f"{datei}::test_{n}" for n in ("a", "b", "c", "d", "e")] + ["tests/contract/test_v.py::test_v"]
        pflicht = set(neu[:4]) | {"tests/unit/test_alt.py::test_alt"}  # test_e wählt die Pflichtsuite ab, test_v sammelt sie nicht
        befund = {"tests": 3, "uebersprungen": 1, "xfail": 1, "xpass": 0, "abgewaehlt": 0,
                  "knoten": [{"knoten": f"{datei}::test_a", "ergebnis": "failed"}, {"knoten": f"{datei}::test_b", "ergebnis": "xfail"},
                             {"knoten": f"{datei}:9", "ergebnis": "skipped", "anzahl": 1}]}
        ergebnis = prueflauf.neue_einordnen(neu, pflicht, 1, [], befund, True)
        self.assertEqual(ergebnis["neu_befund"], [{"knoten": f"{datei}::test_b", "grund": "xfail"}, {"knoten": f"{datei}::test_c", "grund": "uebersprungen"},
                                                  {"knoten": f"{datei}::test_d", "grund": "uebersprungen"}, {"knoten": f"{datei}::test_e", "grund": "abgewaehlt"},
                                                  {"knoten": "tests/contract/test_v.py::test_v", "grund": "nicht_gesammelt"}])
        self.assertEqual((ergebnis["neu"], ergebnis["neu_aufgenommen"]), (6, 1), "rot läuft: aufgenommen, das Rot zeigt der Lauf")
        ohne_skip = {**befund, "knoten": befund["knoten"][:2]}
        self.assertEqual([b["grund"] for b in prueflauf.neue_einordnen(neu[2:3], pflicht, 0, [], ohne_skip, True)["neu_befund"]], ["nicht_gelaufen"])
        self.assertEqual([b["grund"] for b in prueflauf.neue_einordnen(neu[2:3], pflicht, 0, [], {**ohne_skip, "abgewaehlt": 2}, True)["neu_befund"]],
                         ["abgewaehlt"])
        gekappt = prueflauf.neue_einordnen(neu[2:3], pflicht, 0, [], {**ohne_skip, "knoten_gesamt": 900}, True)
        self.assertEqual((gekappt["neu_nicht_gemessen"], gekappt["neu_befund"]), ([f"{datei}::test_c"], []))
        suite = {"tests": 5, "fehlschlaege": 0, "uebersprungen": 0, "xfail": 0, "xpass": 0, "abgewaehlt": 0, "knoten": []}  # Suitenlauf, `-q`
        self.assertEqual(prueflauf.neue_einordnen(neu[2:3], pflicht, 0, [], suite, False)["neu_aufgenommen"], 1, "5 Ergebnisse, 5 Knoten: alle liefen")
        frueh = prueflauf.neue_einordnen(neu[2:3], pflicht, 0, [], {**suite, "tests": 2, "fehlschlaege": 1}, False)  # etwa `--maxfail=1` aus addopts
        self.assertEqual((frueh["neu_aufgenommen"], frueh["neu_nicht_gemessen"]), (0, [f"{datei}::test_c"]), "früh beendet: nie aufgenommen")
        ohne_summe = prueflauf.neue_einordnen(neu[:1], pflicht, 0, [], {}, False)
        self.assertEqual(ohne_summe["neu_befund"], [{"knoten": f"{datei}::test_a", "grund": "nicht_gelaufen"}])
        self.assertEqual(prueflauf.neue_einordnen([], set(), 0, [], {}, True),
                         {"neu": 0, "neu_aufgenommen": 0, "neu_gruende": {}, "neu_befund": [], "neu_nicht_gemessen": [], "neu_auswahl": []})
        # Nachtrag (blinde Prüfung, M1): nicht sammelbare Dateien zählen je Datei und stehen vorn im Befund, auch ohne neuen Fall
        kaputt = prueflauf.neue_einordnen(neu[:1], pflicht, 0, [], befund, True, ["tests/unit/test_k.py"])
        self.assertEqual((kaputt["neu"], kaputt["neu_aufgenommen"], kaputt["neu_gruende"], kaputt["neu_befund"]),
                         (1, 1, {"nicht_sammelbar": 1}, [{"knoten": "tests/unit/test_k.py", "grund": "nicht_sammelbar"}]))
        self.assertEqual(prueflauf.neue_einordnen([], set(), 0, [], {}, True, ["tests/unit/test_k.py"])["neu_gruende"], {"nicht_sammelbar": 1})
        with mock.patch.object(prueflauf, "NEU_LISTE_MAX", 2):
            viele = prueflauf.neue_einordnen(neu, set(), 0, [], befund, True)
        self.assertEqual((len(viele["neu_befund"]), viele["neu_gruende"]), (2, {"nicht_gesammelt": 6}), "die Zählung bleibt vollständig")


class S1347AuswahlLinux(unittest.TestCase):
    """S-1347 (b, c, d): Eine Auswahl unter Linux lässt genau das weg, was org-linux-voll weglässt, aus derselben Liste des Firmenstands."""

    SUITE = "org-plattform"
    METHODE = "test_firma_in_anderer_schreibung"
    PROBE = ("import unittest\n\n\nclass Menschen(unittest.TestCase):\n"
             "    @unittest.skip('nur macOS')\n    def test_firma_in_anderer_schreibung(self):\n        pass\n\n"
             "    def test_bleibt(self):\n        pass\n")
    ANDERER = "\n    @unittest.skip('nicht genannt')\n    def test_anderer(self):\n        pass\n"

    def modell(self):
        wurzel = PLATTFORMEN_ORDNER.parent / "model"
        befehl = ["python3", "-m", "unittest", "discover", "-s", "plattformen/tests", "-t", "plattformen/tests", "-p", "test_[a-j]*.py"]
        return {"platforms": {"pruefungen": [{"id": self.SUITE, "art": "test", "befehl": befehl, "zeitlimit_s": 60}],
                              "produkt_pruefungen": [{"produkt": "organisation", "vor_zustimmung": [self.SUITE]}],
                              "macos_tests": modell_abschnitte.abschnitt(wurzel, "macos_tests")}}

    def lauf(self, auswahl, quelltext, art="linux"):
        """Der Weg eines Auswahl-Laufs ohne Sandbox: `_einstufung`, `_seriell_vorbereiten`, dann der Prozessstart im Baum."""
        m = self.modell()
        ordner = tempfile.TemporaryDirectory()
        self.addCleanup(ordner.cleanup)

        def exportieren(_ordner, _commit, ziel):
            (ziel / "plattformen" / "tests").mkdir(parents=True)
            (ziel / "plattformen" / "tests" / "test_aussen.py").write_text(quelltext, encoding="utf-8")

        baum = {"produkt": "organisation", "ordner": Path(ordner.name), "commit": "a" * 40, "grund": ""}
        with mock.patch.object(prueflauf.kern, "betriebsart", return_value=art), mock.patch.object(prueflauf.kern, "modell", return_value=m), \
                mock.patch.object(prueflauf, "_sammler_im_commit", return_value=True), mock.patch.object(prueflauf, "_export", exportieren):
            kopie = prueflauf._einstufung(m, self.SUITE, baum, auswahl)
            argumente, platz = prueflauf._seriell_vorbereiten(prueflauf.pruefungen(kopie)[self.SUITE], sys.executable, baum, Path(ordner.name),
                                                              auswahl, False)
        umfang = platz / prueflauf.EINSTUFUNG_DATEI
        umfang = json.loads(umfang.read_text(encoding="utf-8")) if umfang.exists() else None
        fertig = subprocess.run(argumente, cwd=platz / "baum", capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=60)
        return fertig.returncode, fertig.stdout + fertig.stderr, umfang

    def test_s1347_auswahl_mit_test_aussen_ohne_uebersprung(self):
        code, ausgabe, _ = self.lauf(["plattformen/tests/test_aussen.py"], self.PROBE)
        self.assertEqual((code, prueflauf.unittest_summe(ausgabe)), (0, ""), ausgabe)
        self.assertIn("Ran 1 test", ausgabe)
        self.assertIn("test_bleibt", ausgabe)
        self.assertNotIn("skipped", ausgabe)

    def test_s1347_genau_die_namen_des_vollaufs_aus_derselben_liste(self):
        _, _, umfang = self.lauf(["plattformen/tests/test_aussen.py"], self.PROBE)
        voll = prueflauf._firmensammler()
        dateien, tests = voll.ausschluss(self.modell()["platforms"]["macos_tests"])
        self.assertEqual(umfang["tests"], sorted(tests))
        self.assertEqual(umfang["dateien"], sorted(os.path.relpath(d, os.path.realpath(voll.WURZEL)) for d in dateien))
        self.assertIn("test_aussen.Menschen." + self.METHODE, umfang["tests"])

    def test_s1347_anderer_uebersprung_bleibt_rot(self):
        _, ausgabe, _ = self.lauf(["plattformen/tests/test_aussen.py"], self.PROBE + self.ANDERER)
        self.assertEqual(prueflauf.unittest_summe(ausgabe), "tests_uebersprungen", ausgabe)

    def test_s1347_nur_weggelassene_tests_sind_rot(self):
        code, ausgabe, _ = self.lauf(["plattformen/tests/test_aussen.py::Menschen::" + self.METHODE], self.PROBE)
        self.assertNotEqual(code, 0, ausgabe)
        self.assertIn("die Auswahl liefert keinen Test", ausgabe)

    def test_s1347_auf_dem_mac_unveraendert(self):
        _, ausgabe, umfang = self.lauf(["plattformen/tests/test_aussen.py"], self.PROBE, art="macos")
        self.assertIsNone(umfang)
        self.assertEqual(prueflauf.unittest_summe(ausgabe), "tests_uebersprungen", ausgabe)


class U17iProbeDerTests(unittest.TestCase):
    """U17i (k2, Befund Main 13.12., S-801 ML-3079: org-plattform-2 unter der Hülle `OK (skipped=29)`, 33 Tests mit „keine Sandbox oder kein python3 auf dem
    festen PATH“). `_sandbox_da` ruft keine Kopie, sondern `prueflauf.sandbox_pruefen`; die Probe lief aber beim Import ohne COASE_HOME, und unter bwrap
    verweigerte die STOP-Prüfung im Nachlauf der Probe (`_nachlauf_probe` → `_laufen` → `kern.stop_aktiv`) `kein_coase_home`. Hier steht an der Stelle der
    Probe ein Ersatz, der genau diese Prüfung macht (`kern.stop_aktiv`) und festhält, mit welchem COASE_HOME er lief; die echten Sandbox-Tests laufen weiter
    mit der echten Probe (`SANDBOX`)."""

    def probe(self, gesehen, ergebnis=True):
        def lauf(art, temp):
            heim = os.environ.get("COASE_HOME")
            gesehen.update(art=art, temp=Path(temp), heim=heim, heim_da=bool(heim) and Path(heim).is_dir())
            gesehen["stop"] = kern.stop_aktiv()  # wie `_laufen` im Nachlauf der Probe; ohne COASE_HOME `kein_coase_home`
            gesehen["temp_da"] = Path(temp).is_dir()
            return ergebnis
        return lauf

    def test_s2_probe_der_tests_ohne_coase_home_laeuft_mit_eigenem(self):
        """Am alten Stand rot: Ohne COASE_HOME in der Umgebung verweigerte `kern.stop_aktiv` in der Probe `kein_coase_home` (U17b: Probe rot, alle Tests mit
        `mit_sandbox` übersprungen). Jetzt läuft dieselbe Probe (`sandbox_pruefen` mit `sandbox_art()`) mit einem eigenen, leeren COASE_HOME ohne STOP, das
        danach weg ist, und die Umgebung ist wieder die von vorher."""
        gesehen = {}
        with mock.patch.dict(os.environ):
            os.environ.pop("COASE_HOME", None)
            with mock.patch.object(prueflauf, "sandbox_pruefen", side_effect=self.probe(gesehen)) as pruefen, \
                    mock.patch.object(prueflauf, "sandbox_art", return_value="bwrap"):
                self.assertIs(_sandbox_da(), shutil.which("python3", path=prueflauf.PFAD) is not None)
            self.assertNotIn("COASE_HOME", os.environ, "danach wieder ohne COASE_HOME")
        pruefen.assert_called_once()
        self.assertEqual(gesehen["art"], "bwrap", "die Art aus `sandbox_art`, keine Attrappe der Probe in den echten Tests")
        self.assertTrue(gesehen["heim_da"], "die Probe hatte ein COASE_HOME")
        self.assertIs(gesehen["stop"], False)
        self.assertTrue(gesehen["temp_da"])
        self.assertFalse(Path(gesehen["heim"]).exists(), "das eigene COASE_HOME ist aufgeräumt")
        self.assertFalse(gesehen["temp"].exists(), "das Temp der Probe ist aufgeräumt")
        self.assertFalse(Path(gesehen["heim"]).is_relative_to(gesehen["temp"]) or gesehen["temp"].is_relative_to(Path(gesehen["heim"])),
                         "Temp der Probe und COASE_HOME getrennt: Das Temp liegt nie in der Lesesperre")

    def test_s2_negativ_probe_nutzt_nie_das_coase_home_einer_firma(self):
        """Am alten Stand rot: Die Probe erbte ein gesetztes COASE_HOME, hier eine Firma mit STOP; `kern.stop_aktiv` war wahr (unter bwrap hätte die Probe
        `stop` geworfen, beim Import also den ganzen Testlauf abgebrochen). Jetzt sieht sie ihr eigenes COASE_HOME ohne STOP, die Firma bleibt unberührt, und
        danach gilt wieder das COASE_HOME der Firma. Eine rote Probe bleibt rot."""
        firma = Path(tempfile.mkdtemp(prefix="coase-firma-")).resolve()
        self.addCleanup(shutil.rmtree, firma, True)
        (firma / "laufzeit").mkdir()
        (firma / "laufzeit" / "STOP").write_text("", encoding="utf-8")
        vorher = sorted(p.name for p in firma.rglob("*"))
        for ergebnis in (True, False):
            gesehen = {}
            with self.subTest(probe=ergebnis), mock.patch.dict(os.environ, {"COASE_HOME": str(firma)}):
                with mock.patch.object(prueflauf, "sandbox_pruefen", side_effect=self.probe(gesehen, ergebnis)):
                    da = _sandbox_da()
                self.assertEqual(os.environ["COASE_HOME"], str(firma), "danach wieder das COASE_HOME der Firma")
                self.assertNotEqual(Path(gesehen["heim"]).resolve(), firma)
                self.assertIs(gesehen["stop"], False, "STOP der Firma gilt nicht für die Probe der Tests")
                if not ergebnis:
                    self.assertFalse(da, "eine rote Probe bleibt rot")
        self.assertEqual(sorted(p.name for p in firma.rglob("*")), vorher, "die Firma bleibt unberührt")
