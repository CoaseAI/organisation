"""spawn.py neu: Erfolg und Verbote."""
import importlib.util
import json
import shutil
import stat
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

from bootstrap_hilfe import EMAIL, NAME, REPO, SPAWN, BootstrapTest, _git, mcp_gespraech


def _laden_spawn():
    spec = importlib.util.spec_from_file_location("spawn_modul", SPAWN)
    modul = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modul)
    return modul


class Neu(BootstrapTest):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.firma = cls.bank.neues_ziel()
        cls.ergebnis = cls.bank.spawn(cls.firma)

    def test_spawn_gelingt_und_ruft_kein_claude(self):
        self.assertEqual(self.ergebnis.returncode, 0, self.ergebnis.stdout + self.ergebnis.stderr)
        self.assertIn("DECIDED", self.ergebnis.stdout)
        self.assertFalse(self.bank.claude_spur.exists())

    def test_schlusszeile_verweist_auf_start_schritt_4(self):
        """S-1623:k2: nach der Gründung gilt derselbe Weg wie in START.md."""
        zeilen = [z for z in self.ergebnis.stdout.splitlines() if z.startswith("DECIDED Firma steht")]
        self.assertEqual(len(zeilen), 1, self.ergebnis.stdout + self.ergebnis.stderr)
        self.assertIn("START.md bei Schritt 4", zeilen[0])
        self.assertIn("Es läuft noch kein Agent.", zeilen[0])
        for alt in ("lauf stabs-agent", "/initialisierung"):
            self.assertNotIn(alt, self.ergebnis.stdout)

    def test_layout(self):
        for pfad in ("firma", "firma.cmd", "CLAUDE.md", ".mcp.json", ".claude/settings.json", "geruest/.git", "produkte/coaseAI/.git", "werkstatt",
                     "laufzeit/firma.sqlite", "laufzeit/nachweis.jsonl", "laufzeit/modell.json", "laufzeit/rahmen.json", "laufzeit/konfiguration.json",
                     "laufzeit/laeufe", "laufzeit/sitzungen", "laufzeit/dashboards", "laufzeit/overlay", "laufzeit/mcp",
                     "postfach/an-grundstruktur", "postfach/von-grundstruktur", "sicherung"):
            self.assertTrue((self.firma / pfad).exists(), pfad)
        self.assertTrue((self.firma / "firma").stat().st_mode & stat.S_IXUSR)

    def test_git_identitaet_nur_lokal(self):
        for repo in (self.firma / "geruest", self.firma / "produkte" / "coaseAI"):
            self.assertEqual(_git("-C", str(repo), "config", "--local", "user.name", env=self.bank.umgebung), NAME)
            self.assertEqual(_git("-C", str(repo), "config", "--local", "user.email", env=self.bank.umgebung), EMAIL)
        self.assertEqual(self.bank.global_git.read_text(), "")
        self.assertNotIn("--global", SPAWN.read_text(encoding="utf-8"))

    def test_konfiguration_haelt_identitaet(self):
        werte = json.loads((self.firma / "laufzeit" / "konfiguration.json").read_text(encoding="utf-8"))
        self.assertEqual(werte, {"git_name": NAME, "git_email": EMAIL, "messlauf_slots": 12})

    def test_kette_hat_eintrag_und_ist_heil(self):
        kette = json.loads(self.bank.erzeuger(self.firma, "--kette").stdout)
        self.assertTrue(kette["ok"], kette)
        arten = [json.loads(z)["art"] for z in (self.firma / "laufzeit" / "nachweis.jsonl").read_text(encoding="utf-8").splitlines()]
        self.assertIn("bootstrap.erzeugen", arten)
        self.assertIn("bootstrap.pruefen", arten)

    def test_wrapper_findet_cli_aus_jedem_ordner(self):
        fertig = subprocess.run([str(self.firma / "firma"), "status", "--kurz"], cwd=self.bank.wurzel, capture_output=True, text=True, env=self.bank.umgebung)
        self.assertEqual(fertig.returncode, 0, fertig.stderr)
        antwort = json.loads(fertig.stdout)
        self.assertEqual(antwort["home"], str(self.firma))
        self.assertEqual(antwort["argumente"], ["status", "--kurz"])

    def test_wrapper_und_vorlagen_ohne_feste_pfade(self):
        for name in ("firma", "firma.cmd", "CLAUDE.md"):
            text = (self.firma / name).read_text(encoding="utf-8")
            for fremd in (str(self.firma), str(self.bank.wurzel), "/Users/", "/home/"):
                self.assertNotIn(fremd, text, name)
        self.assertIn(b"\r\n", (self.firma / "firma.cmd").read_bytes())
        self.assertNotIn(b"\n@", (self.firma / "firma.cmd").read_bytes().replace(b"\r\n@", b""))

    def test_rahmen_vorschlag_und_verb_verweigert_ueber_mcp(self):
        server = json.loads((self.firma / ".mcp.json").read_text(encoding="utf-8"))["mcpServers"]["rahmen"]
        antworten = mcp_gespraech(server, [
            {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "rahmen_lesen", "arguments": {}}},
            {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "verb", "arguments": {"verb": "inform", "gegenstand": "x", "grund": "y"}}},
        ], self.bank.umgebung, agent="stabs-agent")  # 0.14.0: wie in `./firma stab`; ohne Session-Identität gibt es keinen Rückfall auf den Stab mehr
        ohne = mcp_gespraech(server, [{"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "rahmen_lesen", "arguments": {}}}], self.bank.umgebung)
        self.assertTrue(ohne[1]["result"]["content"][0]["text"].startswith("REFUSED identitaet_fehlt"), ohne)
        lesen, verb = antworten[1]["result"], antworten[2]["result"]
        self.assertTrue(lesen["content"][0]["text"].startswith("DECIDED"), lesen)
        self.assertIn("vorschlag", lesen["content"][0]["text"])
        self.assertTrue(verb["isError"])
        self.assertTrue(verb["content"][0]["text"].startswith("REFUSED"), verb)


class Quellen(BootstrapTest):
    def test_standardquellen_liegen_neben_dem_repo(self):
        skript = self.bank.geruest / "bootstrap" / "spawn.py"
        ziel = self.bank.neues_ziel()
        fertig = self.bank.spawn(ziel, geruest=False, produkt=False, skript=skript)
        self.assertEqual(fertig.returncode, 0, fertig.stderr)
        self.assertTrue((ziel / "produkte" / "coaseAI" / "README.md").exists())

    def test_tag_legt_den_stand_fest(self):
        repo = self.bank.geruest
        _git("tag", "org-v-test", cwd=repo, env=self.bank.umgebung)
        erwartet = _git("rev-parse", "HEAD", cwd=repo, env=self.bank.umgebung)
        (repo / "spaeter.txt").write_text("später\n")
        self.bank._einchecken(repo, "spaeter", init=False)
        ziel = self.bank.neues_ziel()
        fertig = self.bank.spawn(ziel, "--ref", "org-v-test")
        self.assertEqual(fertig.returncode, 0, fertig.stderr)
        self.assertEqual(_git("rev-parse", "HEAD", cwd=ziel / "geruest", env=self.bank.umgebung), erwartet)
        self.assertFalse((ziel / "geruest" / "spaeter.txt").exists())

    def test_unfertiger_zweig_der_quelle_kommt_nicht_in_die_firma(self):
        """Ein lokales Repo kann auf einem offenen Pull Request stehen. Die Firma startet auf main."""
        repo = self.bank.produkt
        zweig = _git("rev-parse", "--abbrev-ref", "HEAD", cwd=repo, env=self.bank.umgebung)
        if zweig != "main":
            self.skipTest("Quelle ohne main")
        _git("checkout", "-q", "-b", "offen", cwd=repo, env=self.bank.umgebung)
        (repo / "unfertig.txt").write_text("offen\n")
        self.bank._einchecken(repo, "offen", init=False)
        self.addCleanup(lambda: (_git("checkout", "-q", "main", cwd=repo, env=self.bank.umgebung), _git("branch", "-q", "-D", "offen", cwd=repo, env=self.bank.umgebung)))
        ziel = self.bank.neues_ziel()
        fertig = self.bank.spawn(ziel)
        self.assertEqual(fertig.returncode, 0, fertig.stderr)
        self.assertEqual(_git("rev-parse", "--abbrev-ref", "HEAD", cwd=ziel / "produkte" / "coaseAI", env=self.bank.umgebung), "main")
        self.assertFalse((ziel / "produkte" / "coaseAI" / "unfertig.txt").exists())

    def test_oberes_remote_der_quelle_wird_uebernommen(self):
        repo = self.bank.produkt
        _git("remote", "add", "origin", "https://example.invalid/produkt.git", cwd=repo, env=self.bank.umgebung)
        self.addCleanup(lambda: _git("remote", "remove", "origin", cwd=repo, env=self.bank.umgebung))
        ziel = self.bank.neues_ziel()
        self.assertEqual(self.bank.spawn(ziel).returncode, 0)
        self.assertEqual(_git("remote", "get-url", "origin", cwd=ziel / "produkte" / "coaseAI", env=self.bank.umgebung), "https://example.invalid/produkt.git")

    def test_venv_weg_installiert_nur_pyyaml_in_die_venv(self):
        spawn = _laden_spawn()
        ziel = self.bank.wurzel / "venv-probe"
        with mock.patch.object(spawn.subprocess, "run", return_value=subprocess.CompletedProcess([], 0, "", "")) as lauf:
            python = spawn._interpreter(ziel, ohne_venv=False)
        befehle = [aufruf.args[0] for aufruf in lauf.call_args_list]
        self.assertEqual(befehle[0], [sys.executable, "-m", "venv", str(ziel / ".venv")])
        self.assertEqual(befehle[1][:3], [str(ziel / ".venv" / "bin" / "python3"), "-m", "pip"])
        self.assertIn(spawn.PYYAML, befehle[1])
        self.assertEqual(python, ziel / ".venv" / "bin" / "python3")

    def test_venv_ohne_netz_wird_verweigert(self):
        spawn = _laden_spawn()
        antworten = [subprocess.CompletedProcess([], 0, "", ""), subprocess.CompletedProcess([], 1, "", "kein netz")]
        with mock.patch.object(spawn.subprocess, "run", side_effect=antworten), mock.patch("sys.stderr"):
            with self.assertRaises(spawn.Verweigert) as fehler:
                spawn._interpreter(self.bank.wurzel / "venv-probe-2", ohne_venv=False)
        self.assertEqual(str(fehler.exception), "pyyaml_nicht_installierbar")


class Verbote(BootstrapTest):
    def test_voller_zielordner_bleibt_unberuehrt(self):
        ziel = self.bank.neues_ziel()
        ziel.mkdir()
        (ziel / "wichtig.txt").write_text("bleibt")
        self.verweigert(self.bank.spawn(ziel), "ziel_nicht_leer")
        self.assertEqual([p.name for p in ziel.iterdir()], ["wichtig.txt"])

    def test_ziel_ist_eine_datei(self):
        ziel = self.bank.neues_ziel()
        ziel.write_text("x")
        self.verweigert(self.bank.spawn(ziel), "ziel_nicht_leer")

    def test_leerer_ordner_ist_erlaubt(self):
        ziel = self.bank.neues_ziel()
        ziel.mkdir()
        self.assertEqual(self.bank.spawn(ziel).returncode, 0)

    def test_ohne_identitaet_kein_spawn(self):
        ziel = self.bank.neues_ziel()
        fertig = self.bank.spawn(ziel, identitaet=False)
        self.assertEqual(fertig.returncode, 2)
        self.assertIn("--git-name", fertig.stderr)
        self.assertFalse(ziel.exists())

    def test_ungueltige_adresse(self):
        ziel = self.bank.neues_ziel()
        self.verweigert(self.bank.spawn(ziel, "--git-email", "keine adresse"), "git_identitaet_ungueltig")
        self.assertFalse(ziel.exists())

    def test_ziel_im_geruest_wird_verweigert(self):
        ziel = self.bank.geruest / "firma-drin"
        self.verweigert(self.bank.spawn(ziel), "ziel_im_geruest")
        self.assertFalse(ziel.exists())

    def test_produktname_darf_nicht_ausbrechen(self):
        ziel = self.bank.neues_ziel()
        fertig = self.bank.spawn(ziel, "--produkt", f"../raus={self.bank.produkt}", produkt=False)
        self.verweigert(fertig, "produkt_ungueltig")
        self.assertFalse((ziel.parent / "raus").exists())

    def test_standardprodukt_fehlt(self):
        spawn = _laden_spawn()
        args = spawn.argparse.Namespace(geruest=str(self.bank.geruest), ref=None, produkt=None, git_name=NAME, git_email=EMAIL, ohne_venv=True)
        ziel = self.bank.neues_ziel()
        with mock.patch.object(spawn, "REPO", Path(self.bank.wurzel / "gibt" / "es" / "nicht")):
            with self.assertRaises(spawn.Verweigert) as fehler:
                spawn.neu(ziel, args)
        self.assertEqual(str(fehler.exception), "produkt_fehlt_angabe_produkt")
        self.assertFalse(ziel.exists())

    def test_quelle_gibt_es_nicht(self):
        ziel = self.bank.neues_ziel()
        fertig = self.bank.spawn(ziel, "--geruest", str(self.bank.wurzel / "fehlt"), geruest=False)
        self.verweigert(fertig, "klonen_fehlgeschlagen")

    def test_ohne_git_repo_keine_stillschweigende_quelle(self):
        spawn = _laden_spawn()
        args = spawn.argparse.Namespace(geruest=None, ref=None, produkt=None, git_name=NAME, git_email=EMAIL, ohne_venv=True)
        with mock.patch.object(spawn, "REPO", self.bank.wurzel / "kein-repo"):
            with self.assertRaises(spawn.Verweigert) as fehler:
                spawn.neu(self.bank.neues_ziel(), args)
        self.assertEqual(str(fehler.exception), "kein_git_repo_angabe_geruest")

    def test_rote_cli_pruefung_meldet_exit_1(self):
        repo = self.bank.geruest
        _git("checkout", "--quiet", "-b", "rot", cwd=repo, env=self.bank.umgebung)
        (repo / "CLI_ROT").write_text("x")
        self.bank._einchecken(repo, "rot", init=False)
        _git("checkout", "--quiet", "main", cwd=repo, env=self.bank.umgebung)
        self.verweigert(self.bank.spawn(self.bank.neues_ziel(), "--ref", "rot"), "pruefung_rot", code=1)


class Start(unittest.TestCase):
    def test_start_erklaert_alles_was_die_bauanleitung_verlangt(self):
        text = (REPO / "bootstrap" / "START.md").read_text(encoding="utf-8")
        for wort in ("spawn.py", "/initialisierung", "./firma freigabe erteilen", "--mensch gruender", "zweiten Terminal", "./firma stop", "./firma sichern", "--aus-sicherung", "beobachten.py", "/impuls", "postfach/von-grundstruktur/",
                     "./firma team anlegen", "./firma produkt anlegen", "--aus-geruest",  # Einträge 049, 052
                     "./firma produkt abgleichen", "./firma zustimmungen"):  # Eintrag 054
            self.assertIn(wort, text)
        self.assertLess(len(text.splitlines()), 130)

    def test_start_md_nennt_launchd(self):
        """Block 5 von 0.13.0 (Lücke k): der Takt als LaunchAgent, mit Anhalten, Starten, Log, Umgebung und Notbremse."""
        text = (REPO / "bootstrap" / "START.md").read_text(encoding="utf-8")
        for wort in ("de.coaseai.firma.takt", "LaunchAgent", "KeepAlive", "SuccessfulExit", "~/Library/Logs/coaseai/takt.log", "mkdir -p ~/Library/Logs/coaseai",
                     "EnvironmentVariables", "PYTHONUNBUFFERED=1", "{{CLAUDE_BIN_DIR}}", "launchctl bootout gui/$(id -u)/de.coaseai.firma.takt",
                     "launchctl bootstrap gui/$(id -u)", "bootstrap/vorlagen/de.coaseai.firma.takt.plist", "takt_dauer_laeuft", "Notbremse", "./firma start"):
            self.assertIn(wort, text)
        self.assertRegex(text, r"kein `\./firma takt --dauer`")
        for fremd in ("/Users/", "/private/", "/home/"):
            self.assertNotIn(fremd, text)

    def test_plist_vorlage_ohne_rechnerpfade(self):
        import plistlib
        datei = REPO / "bootstrap" / "vorlagen" / "de.coaseai.firma.takt.plist"
        text = datei.read_text(encoding="utf-8")
        for fremd in ("/Users/", "/private/", "/home/", "/opt/homebrew", "/usr/local/bin"):
            self.assertNotIn(fremd, text)
        for platzhalter in ("{{FIRMA}}", "{{CLAUDE_BIN_DIR}}", "{{HOME}}"):
            self.assertIn(platzhalter, text)
        plist = plistlib.loads(text.replace("{{FIRMA}}", "/F").replace("{{CLAUDE_BIN_DIR}}", "/C").replace("{{HOME}}", "/H").encode("utf-8"))
        self.assertEqual(plist["Label"], "de.coaseai.firma.takt")
        self.assertEqual(plist["ProgramArguments"], ["/F/firma", "takt", "--dauer"])
        self.assertEqual(plist["KeepAlive"], {"SuccessfulExit": False})
        self.assertEqual(plist["EnvironmentVariables"]["PYTHONUNBUFFERED"], "1")
        self.assertTrue(plist["EnvironmentVariables"]["PATH"].startswith("/C:"))
        self.assertEqual(plist["StandardOutPath"], "/H/Library/Logs/coaseai/takt.log")
        werte = [w for w in plist.values() if isinstance(w, str)] + plist["ProgramArguments"] + list(plist["EnvironmentVariables"].values())
        self.assertFalse([w for w in werte if "~" in w or "$" in w], "launchd setzt weder ~ noch Variablen ein")


class EchteCli(BootstrapTest):
    """Die Attrappe beweist nur den Wrapper. Hier läuft die echte CLI in der frisch erzeugten Firma."""

    def test_pruefen_und_status_laufen(self):
        firma = self.bank.neues_ziel("echte-cli")
        self.assertEqual(self.bank.spawn(firma).returncode, 0)
        shutil.copyfile(REPO / "plattformen" / "cli.py", firma / "geruest" / "plattformen" / "cli.py")
        for befehl in (["pruefen"], ["status"]):
            with self.subTest(befehl=befehl):
                fertig = subprocess.run([str(firma / "firma"), *befehl], capture_output=True, text=True, stdin=subprocess.DEVNULL, env=self.bank.umgebung, timeout=120)
                self.assertEqual(fertig.returncode, 0, fertig.stdout + fertig.stderr)
        self.assertFalse(self.bank.claude_spur.exists())
