"""bootstrap/test_ende_zu_ende.py: Der ganze Durchlauf mit falschem claude, und der Test ist nicht blind. Das echte claude startet hier nie."""
import hashlib
import importlib.util
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from bootstrap_hilfe import REPO, _git
from terminal import im_terminal

SKRIPT = REPO / "bootstrap" / "test_ende_zu_ende.py"
spec = importlib.util.spec_from_file_location("test_ende_zu_ende_skript", SKRIPT)
skript = importlib.util.module_from_spec(spec)
spec.loader.exec_module(skript)

# S-706: Sperre gegen Hängen für einen Aufruf des Skripts, kein Leistungsziel. Gemessen (Messläufe org-bootstrap):
# - nur der ganze Durchlauf: 62 s (ML-1559) und 128 s (ML-1589), Dauer des ganzen Messlaufs, also samt Aufbau;
# - in vier Vollläufen über 300 s und dort abgebrochen (ML-1558, ML-1572, ML-1577, ML-1581); wie lange er gebraucht hätte, ist nicht gemessen.
# Annahme: Die Auslastung ist die Ursache. 600 s sind das 4,7-Fache der längsten Einzelmessung. Reicht das nicht, zuerst neu messen.
DURCHLAUF_ZEITLIMIT_S = 600


class Durchlauf(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="e2e-")
        self.addCleanup(temp.cleanup)
        self.wurzel = Path(temp.name).resolve()

    def starten(self, *argumente):
        umgebung = {k: v for k, v in os.environ.items() if not k.startswith(("COASE_", "CLAUDE_CODE_")) and k != "CLAUDECODE"}
        umgebung["TMPDIR"] = str(self.wurzel)
        return subprocess.run([sys.executable, str(SKRIPT), *map(str, argumente)], capture_output=True, text=True, stdin=subprocess.DEVNULL, env=umgebung, timeout=DURCHLAUF_ZEITLIMIT_S)

    def test_ganzer_durchlauf_mit_falschem_claude(self):
        fertig = self.starten()
        self.assertEqual(fertig.returncode, 0, fertig.stdout[-3000:] + fertig.stderr[-2000:])
        self.assertIn('"status": "DECIDED"', fertig.stdout.splitlines()[-1])
        self.assertIn("NICHT bewiesen", fertig.stdout)
        self.assertEqual([p.name for p in self.wurzel.iterdir() if p.name.startswith("firma-probelauf-")], [], "räumt auf")

    def test_voller_zielordner_wird_verweigert(self):
        ziel = self.wurzel / "voll"
        ziel.mkdir()
        (ziel / "datei").write_text("x", encoding="utf-8")
        fertig = self.starten(ziel)
        self.assertEqual(fertig.returncode, 2, fertig.stdout)
        self.assertIn("REFUSED ziel_nicht_leer", fertig.stdout)
        self.assertEqual([p.name for p in ziel.iterdir()], ["datei"])

    def test_voller_zweiter_ordner_wird_verweigert(self):
        zweite = self.wurzel / "zweite-firma"
        zweite.mkdir()
        (zweite / "datei").write_text("x", encoding="utf-8")
        fertig = self.starten(self.wurzel / "firma")
        self.assertEqual(fertig.returncode, 2, fertig.stdout)
        self.assertFalse((self.wurzel / "firma").exists())

    def test_toter_hook_faellt_auf(self):
        """Ohne dieses Gegenstück könnte der Durchlauf auch grün sein, weil er nichts prüft."""
        geruest = self.wurzel / "geruest"
        shutil.copytree(REPO, geruest, ignore=shutil.ignore_patterns(*skript.SPAWN_OHNE))
        # Der tote Hook erlaubt alles. 0.14.0, K3: Die Zuordnung für MCP-Aufrufe legt er weiter ab, sonst fiele er schon am ersten MCP-Aufruf auf
        # (`aufruf_unbekannt`, siehe plattformen/tests/test_detail.py) und die Probe „Hook sperrt“ käme nie an die Reihe.
        (geruest / "plattformen" / "guard.py").write_text(
            "import json\nimport sys\nfrom pathlib import Path\nsys.path.insert(0, str(Path(__file__).resolve().parent))\nimport detail\n"
            "e = json.loads(sys.stdin.read())\nif str(e.get('tool_name', '')).startswith('mcp__'):\n    detail.aufruf_ablegen(e.get('tool_use_id'), e['tool_name'])\n", encoding="utf-8")
        umgebung = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}
        _git("init", "--quiet", "-b", "main", cwd=geruest, env=umgebung)
        _git("add", "-A", cwd=geruest, env=umgebung)
        _git("-c", "user.name=Q", "-c", "user.email=q@example.invalid", "commit", "--quiet", "-m", "x", cwd=geruest, env=umgebung)
        fertig = self.starten("--geruest", geruest)
        self.assertEqual(fertig.returncode, 1, fertig.stdout[-2000:])
        self.assertIn("ROT Hook sperrt", fertig.stdout)

    def test_pfadsuche_findet_und_uebergeht_git_objekte(self):
        ordner = self.wurzel / "o"
        (ordner / ".git" / "objects").mkdir(parents=True)
        (ordner / ".git" / "objects" / "a").write_text("/geheim/pfad", encoding="utf-8")
        (ordner / "b.txt").write_text("nichts", encoding="utf-8")
        self.assertEqual(skript.pfade_suchen(ordner, ["/geheim/pfad"]), [])
        (ordner / ".git" / "config").write_text("url = /geheim/pfad", encoding="utf-8")
        (ordner / "c.bin").write_bytes(b"\x00/geheim/pfad\x00")
        self.assertEqual(skript.pfade_suchen(ordner, ["/geheim/pfad"]), [".git/config", "c.bin"])

    def test_zweiter_ordner_beginnt_nicht_wie_der_erste(self):
        erste = self.wurzel / "firma"
        self.assertFalse(str(skript.zweiter_ordner(erste)).startswith(str(erste)))


class UmgebungDerArten(unittest.TestCase):
    """Nur die Umgebung wird gebaut. Der Schalter --echt läuft in keinem Test."""

    def test_falsch_steht_vorn_und_koeder_liegen_aus(self):
        umgebung = skript.umgebung_bauen(False, "/w", "/w/falsch")
        self.assertEqual(umgebung["PATH"].split(os.pathsep)[0], "/w/falsch")
        self.assertEqual(umgebung["HOME"], str(Path("/w/home")))
        self.assertEqual(umgebung["ANTHROPIC_API_KEY"], skript.TEST_SCHLUESSEL)
        self.assertEqual(umgebung["COASE_MODELL_ERSATZ"], skript.MODELL)

    def test_echt_ohne_falsches_claude_und_ohne_koeder(self):
        umgebung = skript.umgebung_bauen(True, "/w", "/w/falsch")
        self.assertNotIn("/w/falsch", umgebung["PATH"])
        self.assertEqual(umgebung.get("HOME"), os.environ.get("HOME"), "Die Anmeldung gehört dem Menschen")
        self.assertFalse([k for k in umgebung if k.startswith(("ANTHROPIC_", "CLAUDE_CODE_", "COASE_AGENT", "COASE_RUN")) or k == "CLAUDECODE"])
        self.assertEqual(umgebung["COASE_MODELL_ERSATZ"], skript.MODELL)


class U6eUmgebungDesFalschenClaude(unittest.TestCase):
    """U6e Reparatur (Messung des Auftraggebers: `Start von L-2 (stabs-agent): ["umgebung: ['LC_CTYPE']"]`): Das falsche claude zeichnet die Umgebung so auf,
    wie der Aufrufer sie übergibt. Ohne LANG und LC_* setzte Python in der C-Locale LC_CTYPE selbst (PEP 538), und `nach_lauf` hielt das für einen Namen
    aus dem Launcher. Am alten Stand ist `test_ohne_locale_nur_die_uebergebenen_namen` rot, sobald die C-Locale koerziert wird (macOS, Linux mit C.UTF-8)."""

    def setUp(self):
        sys.path.insert(0, str(REPO / "plattformen" / "tests"))
        import falsches_claude
        self.falsch = falsches_claude.FalschesClaude()
        self.addCleanup(self.falsch.schliessen)
        self.home = Path(self.falsch.ordner) / "home"
        self.home.mkdir()

    def aufzeichnen(self, umgebung):
        fertig = subprocess.run([str(self.falsch.ordner / "claude"), "-p", "x"], input="", capture_output=True, text=True, env=umgebung, timeout=60)
        self.assertEqual(fertig.returncode, 0, fertig.stderr)
        aufrufe = self.falsch.aufrufe()
        self.assertEqual(len(aufrufe), 1, aufrufe)
        return {name for name in aufrufe[0]["umgebung"] if not name.startswith("__CF_")}  # __CF_* setzt macOS selbst (wie `nach_lauf`)

    def test_ohne_locale_nur_die_uebergebenen_namen(self):
        umgebung = {"PATH": os.environ["PATH"], "HOME": str(self.home)}
        self.assertEqual(self.aufzeichnen(umgebung), set(umgebung))

    def test_negativ_uebergebene_locale_bleibt_sichtbar(self):
        """Die Reparatur blendet nichts aus, was der Aufrufer übergibt: LC_CTYPE und LC_ALL aus dem Launcher fielen in `nach_lauf` weiter auf."""
        umgebung = {"PATH": os.environ["PATH"], "HOME": str(self.home), "LC_CTYPE": "UTF-8", "LC_ALL": "C"}
        self.assertEqual(self.aufzeichnen(umgebung), set(umgebung))

    def test_s4_uebergebenes_pythoncoercelocale_bleibt_sichtbar(self):
        """U6e Nachbesserung 1 (low): Reicht der Aufrufer (der Launcher) PYTHONCOERCECLOCALE durch, steht der Wert in der Aufzeichnung, so wie er übergeben
        ist; die Hilfe der ersten Zeile (`KOERZIERUNG_VORHER`) steht nie darin. Am alten Stand rot: die Aufzeichnung ließ den Namen immer weg."""
        import falsches_claude
        for wert in ("1", "0", "warn"):
            with self.subTest(wert=wert):
                for datei in (self.falsch.ordner / "aufrufe").glob("*.json"):
                    datei.unlink()
                umgebung = {"PATH": os.environ["PATH"], "HOME": str(self.home), falsches_claude.KOERZIERUNG_AUS: wert}
                self.assertEqual(self.aufzeichnen(umgebung), set(umgebung))
                aufgezeichnet = self.falsch.aufrufe()[0]["umgebung"]
                self.assertEqual(aufgezeichnet[falsches_claude.KOERZIERUNG_AUS], wert)
                self.assertNotIn(falsches_claude.KOERZIERUNG_VORHER, aufgezeichnet)


def _kennung(roh):
    """Die Kennung des Rechners wie `launcher.rechner_kennung`, hier unabhängig nachgerechnet."""
    return hashlib.sha256(("coaseai-agentensandbox\n" + roh).encode("ascii")).hexdigest()[:32]


class U6eAgentensandbox(unittest.TestCase):
    """U6e (Festlegung 1, k1): Unter linux und wsl richtet der Probelauf die Probefirma ein wie einen Betrieb, mit einer Zeile in `platforms.agentensandbox`
    für die Kennung des Rechners und die Version des falschen claude; der Schritt „ohne Budget“ trifft dann auf `budget`, nicht auf `agentensandbox_fehlt`.
    Betriebsart und machine-id kommen über die Nähte aus U7bb, im Probelauf (`Durchlauf`) als Parameter und im Kindprozess `./firma lauf` über
    `hilfe.FirmaTest.probe_befehl`; das Tor selbst läuft im Kindprozess echt (Modell, machine-id, PATH, `claude --version` des falschen claude). Kein Schalter,
    keine Umgebungsvariable. Eine Firma je Klasse (`aufbauen`); der Negativtest stellt das Modell danach wieder her."""

    ROH = "0123456789abcdef0123456789abcdef"  # Testwert, keine echte machine-id

    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory(prefix="e2e-u6e-")
        cls.addClassCleanup(temp.cleanup)
        cls.wurzel = Path(temp.name).resolve()
        cls.naht_ordner = cls.wurzel / "naehte"
        cls.naht_ordner.mkdir()
        maschine = cls.naht_ordner / "machine-id"
        maschine.write_text(cls.ROH + "\n", encoding="utf-8")
        socat = cls.naht_ordner / "socat"
        socat.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")  # nie gestartet
        socat.chmod(0o755)
        boot = cls.naht_ordner / "boot_id"
        boot.write_text("01234567-89ab-cdef-0123-456789abcdef\n", encoding="ascii")
        cls.maschine = str(maschine)
        cls.naehte = {"maschinen_id": cls.maschine, "suchen": {"bwrap": "/usr/bin/bwrap", "socat": str(socat)}, "betriebsart": "linux", "boot_id": str(boot)}
        cls.lauf = skript.Durchlauf(cls.wurzel / "firma", cls.wurzel, False, None, 0.25, betriebsart="linux", maschinen_id=cls.maschine)
        cls.addClassCleanup(cls.lauf.schliessen)
        cls.lauf.aufbauen()

    def firma_mit_naehten(self):
        """Ersetzt `Durchlauf.firma` dieser Probefirma: der Befehl `firma` als `python cli.py …` im Kindprozess mit den Nähten (simuliert linux), am Terminal
        wie ein Mensch, sonst wie im Probelauf."""
        from hilfe import FirmaTest
        cli = self.lauf.aktiv / "geruest" / "plattformen" / "cli.py"
        umgebung = {**self.lauf.umgebung, "COASE_HOME": str(self.lauf.aktiv)}

        def firma(*teile, env=None):
            befehl = FirmaTest.probe_befehl([sys.executable, cli, *teile], self.naehte)
            return im_terminal(befehl, env=umgebung if env is None else {**env, "COASE_HOME": str(self.lauf.aktiv)}, cwd=self.lauf.aktiv, timeout=600)
        return mock.patch.object(self.lauf, "firma", firma)

    def modell(self):
        return json.loads((self.lauf.aktiv / "laufzeit" / "modell.json").read_text(encoding="utf-8"))

    def test_s1_linux_probefirma_mit_zeile_trifft_budget(self):
        """k1: Unter linux (über die Naht) steht genau die eine Zeile für den Rechner und das falsche claude im Modell der Probefirma, und der Schritt „ohne
        Budget“ trifft auf `budget`. Am alten Stand rot: `Durchlauf` kannte die Nähte nicht, und ohne Zeile verweigerte das Tor (`agentensandbox_fehlt`)."""
        import falsches_claude
        zeile = {"rechner": _kennung(self.ROH), "claude_version": falsches_claude.VERSION, "entscheidung": skript.AGENTENSANDBOX_ENTSCHEIDUNG}
        self.assertEqual(self.lauf.agentensandbox, zeile)
        zeilen = self.modell()["platforms"]["agentensandbox"]
        self.assertEqual(zeilen[0], zeile)  # die Probe hängt ihre Zeile vor die ausgelieferten (ab 0.19.14: Entscheidung 114)
        self.assertEqual(zeilen.count(zeile), 1)
        with self.firma_mit_naehten():
            ergebnis = self.lauf.ohne_budget()
        self.assertEqual((ergebnis["status"], ergebnis["grund"]), ("REFUSED", "budget"))
        self.assertEqual(self.lauf.falsch.aufrufe(), [], "claude --version ist kein Lauf, und gestartet wurde nichts")

    def test_s1_negativ_ohne_zeile_trifft_das_tor(self):
        """k1 (Negativtest): Ohne die Zeile bleibt das Tor zu, auch mit den Nähten: Der Schritt endet rot mit `agentensandbox_fehlt` (`kein_eintrag`). Am alten
        Stand rot: `Durchlauf` kannte die Nähte nicht."""
        datei = self.lauf.aktiv / "laufzeit" / "modell.json"
        vorher = datei.read_bytes()
        self.addCleanup(datei.write_bytes, vorher)
        m = json.loads(vorher)
        m["platforms"]["agentensandbox"] = []
        datei.write_text(json.dumps(m, ensure_ascii=False), encoding="utf-8")
        with self.firma_mit_naehten(), self.assertRaises(skript.Rot) as fall:
            self.lauf.ohne_budget()
        self.assertIn("agentensandbox_fehlt", str(fall.exception))
        self.assertIn("kein_eintrag", str(fall.exception))
        self.assertEqual(self.lauf.falsch.aufrufe(), [])

    def test_s3_repos_des_probelaufs_ohne_git_wartung(self):
        """k3 (Festlegung 3): Gerüst und Testprodukt, die der Probelauf selbst anlegt, tragen lokal gc.auto=0, maintenance.auto=false, core.fsmonitor=false;
        gelesen ohne die GIT_CONFIG-Paare der Umgebung. Am alten Stand rot: Die Werte standen nur in der Umgebung."""
        umgebung = {"PATH": os.environ["PATH"], "HOME": str(self.wurzel / "home"), "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull}
        for repo in (self.lauf.geruest, self.lauf.produkt):
            for schluessel, wert in skript.GIT_LOKAL_OHNE_WARTUNG:
                with self.subTest(repo=repo.name, schluessel=schluessel):
                    self.assertEqual(_git("-C", str(repo), "config", "--local", "--get", schluessel, env=umgebung), wert)
        self.assertEqual(skript.GIT_LOKAL_OHNE_WARTUNG, (("gc.auto", "0"), ("maintenance.auto", "false"), ("core.fsmonitor", "false")))

    def test_s3_repos_der_probefirma_ohne_git_wartung(self):
        """U6e Nachbesserung 1 (low, der Fund auf Main): Auch in den Repos, die spawn.py in der Probefirma anlegt (firma/geruest, firma/produkte/*), gelten
        gc.auto=0, maintenance.auto=false, core.fsmonitor=false, ohne Änderung an der Plattform: über die globale Konfiguration des Probelaufs
        (GIT_CONFIG_GLOBAL, ohne die GIT_CONFIG-Paare der Testhilfe) und über `.gitconfig` im HOME der Probefirma, das `launcher.saubere_umgebung` an jeden
        Lauf durchreicht. Am alten Stand rot: `git config --get gc.auto` in firma/geruest war leer (die globale Datei war leer, im HOME lag keine)."""
        import launcher
        with mock.patch.dict(os.environ, {**self.lauf.umgebung, "COASE_HOME": str(self.lauf.aktiv)}, clear=True):
            durch_launcher = launcher.saubere_umgebung("stabs-agent", "L-1", "i-1", 0)
        self.assertNotIn("GIT_CONFIG_GLOBAL", durch_launcher, "der Lauf sieht nur HOME, nicht die Umgebung des Probelaufs")
        ohne_paare = {k: v for k, v in self.lauf.umgebung.items() if not k.startswith(("GIT_CONFIG_COUNT", "GIT_CONFIG_KEY_", "GIT_CONFIG_VALUE_"))}
        self.assertTrue(Path(ohne_paare["GIT_CONFIG_GLOBAL"]).is_relative_to(self.wurzel), "die globale Datei liegt im Temp des Probelaufs")
        repos = [self.lauf.aktiv / "geruest", *sorted((self.lauf.aktiv / "produkte").iterdir())]
        self.assertGreaterEqual(len(repos), 2)
        for art, umgebung in (("saubere_umgebung", durch_launcher), ("probelauf", ohne_paare)):
            for repo in repos:
                for schluessel, wert in skript.GIT_LOKAL_OHNE_WARTUNG:
                    with self.subTest(art=art, repo=repo.name, schluessel=schluessel):
                        self.assertEqual(_git("-C", str(repo), "config", "--get", schluessel, env=umgebung), wert)


class U6eOhneTor(unittest.TestCase):
    """U6e (Festlegung 1, k1): Unter macos und mit --echt richtet der Probelauf nichts ein; unter linux und wsl genau eine Zeile in der Kopie des Gerüsts."""

    ROH = U6eAgentensandbox.ROH

    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="e2e-u6e-")
        self.addCleanup(temp.cleanup)
        self.wurzel = Path(temp.name).resolve()
        self.maschine = self.wurzel / "machine-id"
        self.maschine.write_text(self.ROH + "\n", encoding="utf-8")

    def quelle(self, name):
        ordner = self.wurzel / name / "model"
        ordner.mkdir(parents=True)
        shutil.copyfile(REPO / "model" / "platforms.yaml", ordner / "platforms.yaml")
        return ordner.parent

    def durchlauf(self, art, echt=False):
        lauf = skript.Durchlauf(self.wurzel / f"firma-{art}", self.wurzel, echt, None, 0.25, betriebsart=art, maschinen_id=str(self.maschine))
        self.addCleanup(lauf.schliessen)
        return lauf

    def test_s1_macos_unveraendert(self):
        """k1: Unter macos keine Zeile und keine Änderung am Gerüst, auch nicht mit --echt unter linux. Am alten Stand rot: `agentensandbox_zeile` fehlte."""
        self.assertIsNone(skript.agentensandbox_zeile("macos", str(self.maschine)))
        for art, echt in (("macos", False), ("linux", True), ("wsl", True)):
            with self.subTest(art=art, echt=echt):
                quelle = self.quelle(f"q-{art}-{echt}")
                vorher = (quelle / "model" / "platforms.yaml").read_bytes()
                lauf = self.durchlauf(art, echt)
                self.assertIsNone(lauf._agentensandbox_im_geruest(quelle))
                self.assertIsNone(lauf.agentensandbox)
                self.assertEqual((quelle / "model" / "platforms.yaml").read_bytes(), vorher)

    def test_s1_linux_und_wsl_genau_eine_zeile(self):
        """k1: Unter linux und wsl steht genau die Zeile für die Kennung aus der machine-id (Naht) und die Version des falschen claude im Gerüst, alles andere
        bleibt. Am alten Stand rot: `_agentensandbox_im_geruest` fehlte."""
        import yaml
        import falsches_claude
        zeile = {"rechner": _kennung(self.ROH), "claude_version": falsches_claude.VERSION, "entscheidung": skript.AGENTENSANDBOX_ENTSCHEIDUNG}
        ausgeliefert = yaml.safe_load((REPO / "model" / "platforms.yaml").read_text(encoding="utf-8"))
        for art in ("linux", "wsl"):
            with self.subTest(art=art):
                quelle = self.quelle(f"q-{art}")
                self.assertEqual(skript.agentensandbox_zeile(art, str(self.maschine)), zeile)
                self.assertEqual(self.durchlauf(art)._agentensandbox_im_geruest(quelle), zeile)
                neu = yaml.safe_load((quelle / "model" / "platforms.yaml").read_text(encoding="utf-8"))
                self.assertEqual(neu["agentensandbox"], [zeile, *(ausgeliefert["agentensandbox"] or [])])  # ab 0.19.14 mit Zeile 114 ausgeliefert
                self.assertEqual({k: v for k, v in neu.items() if k != "agentensandbox"}, {k: v for k, v in ausgeliefert.items() if k != "agentensandbox"})

    def test_s1_negativ_machine_id_unlesbar_ist_rot(self):
        """k1 (Negativtest): Ohne lesbare machine-id lässt sich die Probefirma nicht einrichten: rot, nie eine Zeile ohne Kennung. Am alten Stand rot:
        `agentensandbox_zeile` fehlte."""
        with self.assertRaises(skript.Rot):
            skript.agentensandbox_zeile("linux", str(self.wurzel / "fehlt"))


class U6eAufraeumen(unittest.TestCase):
    """U6e (Festlegung 3, k3): `terminal.im_terminal` (Hilfe des Probelaufs und der Werkbank) beendet nach dem Zeitlimit den losgelösten Treiber samt Befehl;
    vorher lebte der Befehl in seiner eigenen Sitzung weiter."""

    def test_s3_im_terminal_beendet_den_befehl_nach_dem_zeitlimit(self):
        """Am alten Stand rot: Nach dem Zeitlimit beendete `im_terminal` nur den ersten Prozess des Treibers, der schon geendet hatte."""
        with tempfile.TemporaryDirectory(prefix="e2e-u6e-") as ort:
            marke = Path(ort) / "pid"
            code = f"import os, time\nopen({str(marke)!r}, 'w').write(str(os.getpid()))\ntime.sleep(120)\n"
            with self.assertRaises(subprocess.TimeoutExpired):
                im_terminal([sys.executable, "-c", code], env=dict(os.environ), timeout=8)
            self.assertTrue(marke.is_file(), "der Befehl lief")
            pid = int(marke.read_text(encoding="utf-8"))
            ende = time.monotonic() + 10
            while time.monotonic() < ende:
                try:
                    os.kill(pid, 0)
                except ProcessLookupError:
                    break
                time.sleep(0.05)
            with self.assertRaises(ProcessLookupError):
                os.kill(pid, 0)

    def test_s3_im_terminal_beendet_den_enkel_nach_normalem_ende(self):
        """U6e Nachbesserung 1 (medium): Der Befehl startet einen Enkel mit umgeleiteten Pipes (hält `communicate` nicht auf), der SIGHUP übergeht wie ein
        Dienst im Hintergrund, und kehrt normal zurück. Danach lebt der Enkel nicht mehr. Am alten Stand rot: `im_terminal` beendete die Sitzung nur nach dem
        Zeitlimit, der Enkel schlief in ihr weiter."""
        with tempfile.TemporaryDirectory(prefix="e2e-u6e-") as ort:
            marke = Path(ort) / "pid"
            code = ("import signal, subprocess, sys\n"
                    "signal.signal(signal.SIGHUP, signal.SIG_IGN)\n"  # vererbt an den Enkel: Das Ende des Terminals beendet ihn nicht
                    "enkel = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(120)'], stdin=subprocess.DEVNULL,\n"
                    "                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)\n"
                    f"open({str(marke)!r}, 'w').write(str(enkel.pid))\n")
            fertig = im_terminal([sys.executable, "-c", code], env=dict(os.environ), timeout=60)
            self.assertEqual(fertig.returncode, 0, fertig.stderr)
            self.assertTrue(marke.is_file(), "der Enkel lief")
            pid = int(marke.read_text(encoding="utf-8"))
            self.addCleanup(_beenden, pid)
            ende = time.monotonic() + 10
            while _lebt(pid) and time.monotonic() < ende:
                time.sleep(0.05)
            self.assertFalse(_lebt(pid), "der Enkel überlebt das Ende von im_terminal")


class U6fGrundDesPrueflaufs(unittest.TestCase):
    """U6f: Endet die Prüfung des Prüflaufs im Durchlauf rot, nennt die Meldung `grund` und einen bereinigten Auszug der `ausgabe` des inneren Laufs
    (Festlegungen 1 und 2); ein roter Takt-Schritt eines Prüf- oder Messlaufs nennt seinen Grund (Festlegung 3). Die Tabelle `prueflaeufe` entsteht aus
    `kern.SCHEMA` (die echten Spalten), die Zeilen sind künstlich. Keine Firma, kein Spawn."""

    STORY = "S-1"
    KOPF = "d425c578" + "0" * 32
    AUSGABE = ("Traceback (most recent call last):\n  File \"/home/x/firma/werkbank/tests/test_probe.py\", line 7, in test_probe_liegt_im_repo\n"
               "sandbox_fehlt: kein Netznachweis in der Hülle (/home/x/firma/laufzeit)\n")

    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="e2e-u6f-")
        self.addCleanup(temp.cleanup)
        self.wurzel = Path(temp.name).resolve()
        self.lauf = skript.Durchlauf(self.wurzel / "firma", self.wurzel, False, None, 0.25, betriebsart="macos")
        self.addCleanup(self.lauf.schliessen)
        (self.lauf.aktiv / "laufzeit").mkdir(parents=True)
        sys.path.insert(0, str(REPO / "plattformen"))
        import kern
        verbindung = sqlite3.connect(self.lauf.aktiv / "laufzeit" / "firma.sqlite")
        verbindung.executescript(kern.SCHEMA)
        verbindung.commit()
        verbindung.close()
        self.nummer = 0

    def zeile(self, ergebnis, grund="", ausgabe="", commit=None, story=None):
        self.nummer += 1
        verbindung = sqlite3.connect(self.lauf.aktiv / "laufzeit" / "firma.sqlite")
        verbindung.execute("INSERT INTO prueflaeufe (id, story, runde, kriterium, version, pruefung, produkt, commit_hash, ergebnis, grund, ausgabe, dauer_ms, ts) "
                           "VALUES (?, ?, 1, 's1', 1, 'unittest', ?, ?, ?, ?, ?, 0, ?)",
                           (f"PL-{self.nummer}", story or self.STORY, skript.PRODUKT, commit or self.KOPF, ergebnis, grund, ausgabe, f"2026-12-12T00:00:0{self.nummer}+00:00"))
        verbindung.commit()
        verbindung.close()

    def rot(self, aufruf, *argumente):
        with self.assertRaises(skript.Rot) as fall:
            aufruf(*argumente)
        return str(fall.exception)

    def test_s1_rot_nennt_grund_und_bereinigten_auszug(self):
        """k1: Rot an dieser Stelle nennt `grund` und den Auszug der Ausgabe, ohne `/home` und ohne `x/`. Am alten Stand rot: Die Prüfung stand inline in
        `pruefen_und_abnehmen` und las nur die fünf Vergleichsfelder (`sandbox_lauf_pruefen` fehlte, die Meldung nannte weder Grund noch Ausgabe)."""
        self.zeile("fehler", "sandbox_fehlt", self.AUSGABE)
        meldung = self.rot(self.lauf.sandbox_lauf_pruefen, self.STORY, self.KOPF)
        self.assertTrue(meldung.startswith("Die Plattform hat den Test in der Sandbox auf dem Commit der Story grün gesehen: "), meldung)
        self.assertIn("'grund': 'sandbox_fehlt'", meldung)
        self.assertIn("sandbox_fehlt: kein Netznachweis", meldung)
        self.assertIn("test_probe.py", meldung)
        self.assertIn("'ergebnis': 'fehler'", meldung)
        self.assertNotIn("/home", meldung)
        self.assertNotIn("x/", meldung)

    def test_s1_auszug_nur_die_letzten_1500_zeichen(self):
        """k1: Der Auszug ist das Ende der Ausgabe, höchstens AUSZUG_ZEICHEN (1500) Zeichen. Am alten Stand rot: Es gab keinen Auszug."""
        self.assertEqual(skript.AUSZUG_ZEICHEN, 1500)
        self.zeile("rot", "exit 1", "A" * 3000 + "ENDE")
        meldung = self.rot(self.lauf.sandbox_lauf_pruefen, self.STORY, self.KOPF)
        self.assertIn("A" * 1496 + "ENDE", meldung)
        self.assertNotIn("A" * 1497, meldung)
        self.assertIn("'grund': 'exit 1'", meldung)

    def test_s2_auszug_bereinigt_wie_der_befund_aus_u6e(self):
        """Festlegung 2: dieselbe Bereinigung wie `prueflauf._befehlszeile` (erst `_ABSOLUTER_PFAD`, dann `sicherung.bereinigen`), auch hinter `-I` und `=`
        und für Secrets. Am alten Stand rot: `auszug_bereinigen` fehlte."""
        # Der Schlüsselname ist geteilt: Am Stück träfe `sicherung.SECRET` diese Quelldatei selbst, und `firma sichern` verweigerte das Gerüst (scan_treffer).
        text = "cc -I/home/x/inc --out=/Users/x/a.o /tmp/rest/b.py relativ/pfad.py " + "ANTHROPIC_API_" + "KEY=geheim123"
        bereinigt = skript.auszug_bereinigen(text)
        self.assertEqual(bereinigt, "cc -Iinc --out=a.o b.py relativ/pfad.py <entfernt>")
        for rest in ("/home", "/Users", "/tmp", "x/", "geheim123"):
            self.assertNotIn(rest, bereinigt)

    def test_s2_gruen_unveraendert_vergleich_nur_fuenf_felder(self):
        """k2: Bei Grün ist das Verhalten unverändert: Grund und Ausgabe zählen nicht für den Vergleich, die Prüfung zählt und es gibt keinen Auszug in der
        Ausgabe. Am alten Stand rot: `sandbox_lauf_pruefen` fehlte."""
        self.zeile("gruen", "", self.AUSGABE)
        vorher = self.lauf.pruefungen
        with mock.patch("builtins.print") as ausgabe:
            self.lauf.sandbox_lauf_pruefen(self.STORY, self.KOPF)
        self.assertEqual(self.lauf.pruefungen, vorher + 1)
        ausgabe.assert_called_once_with("ok  Die Plattform hat den Test in der Sandbox auf dem Commit der Story grün gesehen")

    def test_s2_negativ_vergleich_unveraendert_streng(self):
        """k2 (Negativtest): Was vorher rot war, bleibt rot, auch mit leerem Grund und leerer Ausgabe: anderer Commit, zweite Zeile, keine Zeile.
        Am alten Stand rot: `sandbox_lauf_pruefen` fehlte."""
        self.assertIn("[]", self.rot(self.lauf.sandbox_lauf_pruefen, self.STORY, self.KOPF), "ohne Zeile")
        self.zeile("gruen", commit="f" * 40)
        meldung = self.rot(self.lauf.sandbox_lauf_pruefen, self.STORY, self.KOPF)
        self.assertIn("'grund': ''", meldung)
        self.assertIn("'auszug': ''", meldung)
        self.zeile("gruen")
        self.rot(self.lauf.sandbox_lauf_pruefen, self.STORY, self.KOPF)

    def takt_mit(self, gestartet):
        return mock.patch.object(self.lauf, "mensch", return_value={"daten": {"gestartet": gestartet}})

    def test_s3_roter_takt_des_prueflaufs_nennt_den_grund(self):
        """Festlegung 3: Startet der Takt den Prüflauf nicht wie erwartet, nennt die Meldung den Grund aus `prueflaeufe` und aus dem gestarteten Eintrag.
        Am alten Stand rot: Die Meldung nannte nur `gestartet`."""
        self.zeile("fehler", "sandbox_fehlt", self.AUSGABE)
        with self.takt_mit([]):
            meldung = self.rot(self.lauf.takt, "prueflauf", "", self.STORY)
        self.assertIn("s1: fehler sandbox_fehlt", meldung)
        self.assertNotIn("/home", meldung)
        eintrag = {"art": "messlauf", "agent": "", "gegenstand": self.STORY, "status": "REFUSED", "grund": "lauf_ohne_wirkung"}
        with self.takt_mit([eintrag]):
            meldung = self.rot(self.lauf.takt, "messlauf", "", self.STORY)
        self.assertIn("'grund': ['lauf_ohne_wirkung']", meldung)

    def test_s3_negativ_anderer_schritt_und_gruener_takt_unveraendert(self):
        """Festlegung 3 (Negativtest): Ein Schritt ohne Prüf- oder Messlauf nennt keinen Grund aus `prueflaeufe`; ohne Grund bleibt das Detail `gestartet`;
        ein grüner Takt des Prüflaufs bleibt grün. Am alten Stand rot: `PRUEF_TAKTE` fehlte."""
        self.assertEqual(skript.PRUEF_TAKTE, ("prueflauf", "messlauf", "zustimmungslauf"))
        self.zeile("fehler", "sandbox_fehlt")
        with self.takt_mit([]):
            meldung = self.rot(self.lauf.takt, "team_pruefung", skript.AM, self.STORY)
        self.assertNotIn("sandbox_fehlt", meldung)
        self.assertTrue(meldung.endswith(": []"), meldung)
        with self.takt_mit([]):
            self.assertTrue(self.rot(self.lauf.takt, "prueflauf", "", "S-2").endswith(": []"), "ohne Grund nur gestartet")
        with self.takt_mit([{"art": "prueflauf", "agent": "", "gegenstand": self.STORY, "status": "DECIDED"}]):
            self.lauf.takt("prueflauf", "", self.STORY)


def _lebt(pid):
    """Lebt `pid` noch? Ein Zombie (beendet, noch nicht abgeholt) zählt als tot."""
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    stat_datei = Path(f"/proc/{pid}/stat")
    if stat_datei.exists():
        try:
            text = stat_datei.read_text(encoding="utf-8", errors="replace")
            return text[text.rindex(")") + 2:].split()[0] != "Z"
        except (OSError, ValueError, IndexError):
            return True
    ps = shutil.which("ps") or "/bin/ps"
    try:
        zustand = subprocess.run([ps, "-o", "stat=", "-p", str(pid)], capture_output=True, text=True, timeout=10).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return True
    return bool(zustand) and not zustand.startswith("Z")


def _beenden(pid):
    try:
        os.kill(pid, 9)
    except (ProcessLookupError, PermissionError):
        pass
