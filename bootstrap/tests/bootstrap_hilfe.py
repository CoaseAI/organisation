"""Testhilfe: ein Gerüst-Repo und ein Produkt-Repo im Temp-Ordner, ein falsches claude auf dem PATH, keine Spuren einer umgebenden Session. Kein Netz."""
import hashlib
import io
import itertools
import json
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "plattformen" / "tests"))
from terminal import im_terminal  # 0.14.0: Ein Mensch handelt nur am Terminal; der Test gibt dem Kindprozess eines (Grenze von Variante A, siehe dort)
SPAWN = REPO / "bootstrap" / "spawn.py"
BEOBACHTEN = REPO / "operator" / "beobachten.py"
NAME, EMAIL = "Test Person", "firma@example.invalid"
# Je Pfadmuster des Fachreviews `security` (Produkt coaseAI, model/platforms.yaml) eine Datei im Testprodukt.
SECURITY_DATEIEN = ("src/core/receipts/a.py", "src/core/mandates/b.py", "src/core/a2a/tief/c.py", "src/adapters/aws/signer_kms.py")

CLI_ATTRAPPE = """import json, os, sys
from pathlib import Path
home = Path(os.environ["COASE_HOME"])
print(json.dumps({"home": str(home), "argumente": sys.argv[1:]}))
sys.exit(3 if (home / "geruest" / "CLI_ROT").exists() else 0)
"""
# Patch 0.16.7, W2: Die Tests schalten die Git-Autowartung für ihre Kindprozesse selbst ab. Ohne das lief nach einem Commit oder Fetch im Testrepo eine
# Auto-Wartung im Hintergrund (maintenance.autoDetach), während `git clone` aus demselben Repo die Objekte kopierte; sporadisch rot mit
# „fatal: failed to copy file … .git/objects“. Die Paare kommen an das Ende von GIT_CONFIG_COUNT, dort gewinnen sie; die Plattform setzt dieselben
# Werte für ihr eigenes git ohnehin (`sicherung.GIT_OHNE_NETZ`). Sie stehen in os.environ, weil jede Umgebung der Tests davon abgeleitet ist (Werkbank,
# test_ende_zu_ende_lauf, test_erzeugen).
GIT_OHNE_WARTUNG = (("maintenance.auto", "false"), ("gc.auto", "0"))


def git_wartung_abschalten(umgebung):
    """Hängt GIT_OHNE_WARTUNG an die GIT_CONFIG_*-Paare in `umgebung` an (ein Dict, wird geändert), ohne vorhandene zu überschreiben. Ein zweiter Aufruf
    ändert nichts."""
    try:
        zahl = int(umgebung.get("GIT_CONFIG_COUNT") or 0)
    except ValueError:
        zahl = 0
    da = {(umgebung.get(f"GIT_CONFIG_KEY_{n}"), umgebung.get(f"GIT_CONFIG_VALUE_{n}")) for n in range(zahl)}
    for schluessel, wert in GIT_OHNE_WARTUNG:
        if (schluessel, wert) in da:
            continue
        umgebung[f"GIT_CONFIG_KEY_{zahl}"], umgebung[f"GIT_CONFIG_VALUE_{zahl}"] = schluessel, wert
        zahl += 1
    umgebung["GIT_CONFIG_COUNT"] = str(zahl)
    return umgebung


git_wartung_abschalten(os.environ)
# U6e (Festlegung 3): Dieselben Werte und dazu `core.fsmonitor=false` lokal in jedem Repo, das die Werkbank selbst anlegt. Die Paare in der Umgebung erreichen
# nur Kindprozesse, die die Umgebung der Tests erben; ein Kindprozess mit eigener Umgebung (etwa git aus Code, den ein Test startet) liest dann die
# Konfiguration des Repos. Keine Wartung im Hintergrund und kein fsmonitor-Dienst, der das Ende eines Tests überlebt.
GIT_LOKAL_OHNE_WARTUNG = (*GIT_OHNE_WARTUNG, ("core.fsmonitor", "false"))


def git_lokal_ohne_wartung(repo, env=None):
    """Setzt GIT_LOKAL_OHNE_WARTUNG mit `git config --local` in `repo`."""
    for schluessel, wert in GIT_LOKAL_OHNE_WARTUNG:
        _git("-C", str(repo), "config", "--local", schluessel, wert, env=env)


def _git(*argumente, cwd=None, env=None):
    return subprocess.run(["git", *argumente], cwd=cwd, env=env, check=True, capture_output=True, text=True).stdout.strip()


class Werkbank:
    """Temp-Ordner mit Quellen. Die CLI ist immer die Attrappe, Teil B prüft die echte selbst."""

    def __init__(self):
        self.temp = tempfile.TemporaryDirectory(prefix="firma-test-")
        self.wurzel = Path(self.temp.name).resolve()
        self.bin = self.wurzel / "bin"
        self.bin.mkdir()
        self.claude_spur = self.wurzel / "claude-wurde-gerufen"
        falsch = self.bin / "claude"
        falsch.write_text(f"#!/bin/sh\ntouch '{self.claude_spur}'\nexit 1\n")
        falsch.chmod(0o755)
        self.global_git = self.wurzel / "gitconfig-global"
        self.global_git.write_text("")
        umgebung = {k: v for k, v in os.environ.items() if not k.startswith(("COASE_", "CLAUDE_CODE_", "ANTHROPIC_")) and k != "CLAUDECODE"}
        # Ohne .venv nimmt der Befehl `firma` das python3 vom PATH. Das muss dieser Interpreter mit PyYAML sein (`--ohne-venv`).
        pfad = os.pathsep.join((str(self.bin), str(Path(sys.executable).parent), os.environ["PATH"]))
        umgebung.update(PATH=pfad, HOME=str(self.wurzel / "home"), GIT_CONFIG_GLOBAL=str(self.global_git), GIT_CONFIG_NOSYSTEM="1")
        (self.wurzel / "home").mkdir()
        self.umgebung = umgebung
        self.geruest = self.wurzel / "organisation"
        shutil.copytree(REPO, self.geruest, ignore=shutil.ignore_patterns("_lokal", "organisation-lokal", "input", "__pycache__", ".git", ".DS_Store"))
        (self.geruest / "plattformen" / "cli.py").write_text(CLI_ATTRAPPE)
        self._einchecken(self.geruest)
        self.produkt = self.wurzel / "coaseAI"
        self.produkt.mkdir()
        (self.produkt / "README.md").write_text("Produkt\n")
        # S-514: `./firma pruefen` prüft die Pfadmuster des Fachreviews `security` (model/platforms.yaml) gegen das Repo coaseAI unter produkte/; ein Muster
        # ohne Datei ist ein Befund LR24. Das Testprodukt trägt deshalb je Muster eine Datei (wie SECURITY_DATEIEN in plattformen/tests/test_b_k6_invarianten.py).
        for pfad in SECURITY_DATEIEN:
            (self.produkt / pfad).parent.mkdir(parents=True, exist_ok=True)
            (self.produkt / pfad).write_text("", encoding="utf-8")
        self._einchecken(self.produkt)
        self.zaehler = 0

    def _einchecken(self, repo, nachricht="start", init=True):
        if init:
            _git("init", "--quiet", "-b", "main", cwd=repo, env=self.umgebung)
            git_lokal_ohne_wartung(repo, env=self.umgebung)  # U6e (Festlegung 3)
        _git("add", "-A", cwd=repo, env=self.umgebung)
        _git("-c", "user.name=Quelle", "-c", "user.email=quelle@example.invalid", "commit", "--quiet", "--allow-empty", "-m", nachricht, cwd=repo, env=self.umgebung)

    def aufraeumen(self):
        self.temp.cleanup()

    def neues_ziel(self, name="firma"):
        self.zaehler += 1
        return self.wurzel / f"{name}-{self.zaehler}"

    def spawn(self, ziel, *weitere, identitaet=True, geruest=True, produkt=True, skript=SPAWN):
        befehl = [sys.executable, str(skript), str(ziel), "--ohne-venv"]
        if identitaet:
            befehl += ["--git-name", NAME, "--git-email", EMAIL]
        if geruest:
            befehl += ["--geruest", str(self.geruest)]
        if produkt:
            befehl += ["--produkt", f"coaseAI={self.produkt}"]
        return subprocess.run(befehl + list(weitere), capture_output=True, text=True, stdin=subprocess.DEVNULL, env=self.umgebung, timeout=180)

    def plattform_aufruf(self, firma, code):
        """Führt Python gegen die Plattformen der Firma aus, wie ein Mensch im eigenen Terminal an der CLI: mit Terminal an stdin (0.14.0) und dem Einstieg `cli`,
        ohne den kein Aufruf eine Identität hat."""
        umgebung = {**self.umgebung, "COASE_HOME": str(firma), "PYTHONPATH": str(firma / "geruest" / "plattformen")}
        return im_terminal([sys.executable, "-c", "import kern\nkern.einstieg('cli', 'test')\n" + code], env=umgebung, timeout=120)

    def erzeuger(self, firma, *weitere):
        return subprocess.run(
            [sys.executable, str(firma / "geruest" / "bootstrap" / "erzeugen.py"), str(firma), *weitere],
            capture_output=True, text=True, stdin=subprocess.DEVNULL, env=self.umgebung, timeout=120)

    def archiv(self, firma, name="sicherung.tar.gz", vor_summen=None, nach_summen=None, extra=None):
        """Baut ein Archiv so, wie es die Bauanleitung für `firma sichern` beschreibt."""
        pfad = self.wurzel / f"{self.neues_ziel('archiv').name}-{name}"
        with tempfile.TemporaryDirectory(prefix="stufe-", dir=self.wurzel) as temp:
            stufe = Path(temp)
            shutil.copytree(firma / "laufzeit", stufe / "laufzeit", ignore=shutil.ignore_patterns("mcp", "modell.json"))
            shutil.copytree(firma / "postfach", stufe / "postfach")
            _git("-C", str(firma / "geruest"), "bundle", "create", str(stufe / "geruest.bundle"), "--all", env=self.umgebung)
            (stufe / "produkte").mkdir()
            for repo in (firma / "produkte").iterdir():
                _git("-C", str(repo), "bundle", "create", str(stufe / "produkte" / f"{repo.name}.bundle"), "--all", env=self.umgebung)
            kette = json.loads(self.erzeuger(firma, "--kette").stdout)
            if vor_summen:
                vor_summen(stufe)
            manifest = {
                "version": "0.3.0", "commit": _git("-C", str(firma / "geruest"), "rev-parse", "HEAD", env=self.umgebung), "hash_kopf": kette["kopf"], "eintraege": kette["eintraege"],
                "pruefsummen": {p.relative_to(stufe).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in stufe.rglob("*") if p.is_file()},
            }
            if nach_summen:
                nach_summen(stufe, manifest)
            (stufe / "manifest.json").write_text(json.dumps(manifest))
            with tarfile.open(pfad, "w:gz") as tar:
                for teil in sorted(stufe.iterdir()):
                    tar.add(teil, arcname=teil.name)
                for arcname, inhalt in (extra or {}).items():
                    kopf = tarfile.TarInfo(arcname)  # roh, tar.add würde einen führenden Schrägstrich entfernen
                    kopf.size = len(inhalt)
                    tar.addfile(kopf, io.BytesIO(inhalt))
        return pfad


class FirmaVorlage:
    """S-682: Eine fertig erzeugte Firma, die je Testklasse nur einmal entsteht. Der Ordner `firma` wird als Vorlage beiseitegelegt; `frisch()` stellt ihn am
    selben Pfad Byte für Byte wieder her (Dateien, Rechte, Zeitstempel, Verknüpfungen). Der Pfad bleibt gleich, weil die erzeugten Dateien ihn absolut
    nennen (.mcp.json, Hooks, Wrapper). `spawn` schreibt nur in den Zielordner, deshalb ist die Kopie der ganze Zustand. Jeder Test beginnt so mit dem Stand
    direkt nach `spawn`, gleich in welcher Reihenfolge und gleich, was der Test davor zerstört hat (Checked by: test_firma_vorlage.py)."""

    def __init__(self, firma):
        self.firma = Path(firma)
        self.vorlage = self.firma.with_name(self.firma.name + "-vorlage")
        os.rename(self.firma, self.vorlage)

    def frisch(self):
        if self.firma.is_symlink() or self.firma.is_file():
            self.firma.unlink()
        elif self.firma.exists():
            shutil.rmtree(self.firma)
        shutil.copytree(self.vorlage, self.firma, symlinks=True)
        return self.firma


class BootstrapTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.bank = Werkbank()
        cls.addClassCleanup(cls.bank.aufraeumen)

    @classmethod
    def firma_vorlage(cls, name="firma"):
        """S-682: ein `spawn` mit den Standardquellen der Werkbank, einmal je Klasse (in setUpClass rufen). Liefert die FirmaVorlage; Tests, die die Firma
        ändern, holen sich in setUp mit `frisch()` den Stand nach dem Erzeugen zurück."""
        firma = cls.bank.neues_ziel(name)
        fertig = cls.bank.spawn(firma)
        assert fertig.returncode == 0, fertig.stdout + fertig.stderr
        return FirmaVorlage(firma)

    def verweigert(self, fertig, grund, code=2):
        self.assertEqual(fertig.returncode, code, fertig.stdout + fertig.stderr)
        self.assertIn(f"REFUSED {grund}", fertig.stderr)


_AUFRUF_NUMMER = itertools.count(1)


def hook_vor_aufruf(eintrag, nachricht, env):
    """0.14.0, K3: Wie Claude Code vor jedem `tools/call`: erst der PreToolUse-Hook (der echte Guard neben dem Server) mit der `tool_use_id`, dann der Aufruf mit
    derselben Kennung in `_meta`. Ohne den Hook verweigert der Server `aufruf_unbekannt`. Liefert die Nachricht mit `_meta`."""
    if nachricht.get("method") != "tools/call":
        return nachricht
    kennung = f"toolu_test{os.getpid()}x{next(_AUFRUF_NUMMER)}"
    werkzeug = f"mcp__{eintrag['args'][-1]}__{nachricht['params']['name']}"
    eingabe = {"hook_event_name": "PreToolUse", "tool_name": werkzeug, "tool_input": nachricht["params"].get("arguments") or {}, "tool_use_id": kennung}
    fertig = subprocess.run([eintrag["command"], str(Path(eintrag["args"][0]).parent / "guard.py")], input=json.dumps(eingabe), capture_output=True, text=True, env=env, timeout=30)
    assert fertig.returncode == 0, f"Guard sperrt {werkzeug}: {fertig.stderr}"
    return {**nachricht, "params": {**nachricht["params"], "_meta": {"claudecode/toolUseId": kennung}}}


def mcp_gespraech(eintrag, nachrichten, umgebung, agent=""):
    """Startet einen Server genau wie in .mcp.json beschrieben und ersetzt `${COASE_AGENT}` wie Claude Code durch den Wert der Session (`agent`).
    Seit 0.14.0 gibt es keinen Standardwert: Ohne `agent` bleibt der Text unaufgelöst, und der Server hat keine Identität."""
    env = dict(umgebung)
    for schluessel, wert in eintrag["env"].items():
        if wert == "${COASE_AGENT}" and agent:
            wert = agent
        if wert == "${COASE_SITZUNG:-}":
            wert = ""
        env[schluessel] = wert
    kopf = [{"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "t", "version": "0"}}}, {"jsonrpc": "2.0", "method": "notifications/initialized"}]
    if agent:
        nachrichten = [hook_vor_aufruf(eintrag, n, env) for n in nachrichten]
    fertig = subprocess.run([eintrag["command"], *eintrag["args"]], input="".join(json.dumps(n) + "\n" for n in kopf + nachrichten), capture_output=True, text=True, env=env, timeout=30)
    return [json.loads(z) for z in fertig.stdout.splitlines() if z.strip()]
