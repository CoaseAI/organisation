"""S-1461: örtlicher Sandbox-Nachweis für Linux und WSL (ADR 162), Negativtests zu den Bedingungen 1 bis 4 des Gründers."""

import contextlib
import errno
import io
import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import cli  # noqa: E402
import controlling  # noqa: E402
import hilfe  # noqa: E402
import kern  # noqa: E402
import launcher  # noqa: E402
import profile  # noqa: E402
import sandboxnachweis  # noqa: E402

ROH = "0123456789abcdef0123456789abcdef"
VERSION = "2.1.332"
CLAUDE_AUSGABE = json.dumps({"type": "result", "subtype": "success", "is_error": False, "result": "OK", "total_cost_usd": 0.01, "num_turns": 1, "usage": {}})


class SandboxNachweis(hilfe.FirmaTest):
    def setUp(self):
        super().setUp()
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.ort = Path(tmp.name)
        self.heim, self.laufwerke, self.bin = self.ort / "heim", self.ort / "mnt", self.ort / "bin"
        self.windows = self.laufwerke / "c" / "Windows"
        self.binfmt, self.wsl_conf = self.ort / "binfmt", self.ort / "wsl.conf"
        for ordner in (self.heim, self.windows / "System32", self.bin, self.binfmt):
            ordner.mkdir(parents=True)
        self.programm("#!/bin/sh\nexit 0\n")
        (self.binfmt / "status").write_text("enabled\n", encoding="utf-8")
        self.interop(True)
        self.mounts = self.ort / "mounts"
        self.einhaengen(self.laufwerke / "c")
        for name, wert in (("EINHAENGUNGEN", self.mounts), ("BINFMT", self.binfmt), ("WSL_CONF", self.wsl_conf), ("WSL_INIT", self.ort / "init"), ("WSL_SOCKETS", self.ort / "sockets")):
            patcher = mock.patch.object(sandboxnachweis, name, str(wert))
            patcher.start()
            self.addCleanup(patcher.stop)
        claude = self.bin / "claude"
        claude.write_text("#!/bin/sh\nexit 1\n", encoding="utf-8")
        claude.chmod(0o755)
        self.machine_id = self.ort / "machine-id"
        self.machine_id.write_text(ROH + "\n", encoding="utf-8")
        self.einstellungen(["./laufzeit"])
        self.art = "linux"
        for patcher in (mock.patch.object(kern, "betriebsart", lambda *a, **k: self.art),
                        mock.patch.object(launcher, "_claude_version", lambda *a: self.version),
                        mock.patch.object(controlling, "steuerung_rest_usd", return_value=100.0),
                        mock.patch.dict(os.environ, {"PATH": f"{self.bin}{os.pathsep}{os.environ.get('PATH', '')}"})):
            patcher.start()
            self.addCleanup(patcher.stop)
        self.version = VERSION
        self.starts = []
        self.marke({"quelle": "paket", "version": "1.0"})

    # --- Hilfen -----------------------------------------------------------

    def einstellungen(self, deny_write):
        datei = kern.home() / ".claude" / "settings.json"
        datei.parent.mkdir(parents=True, exist_ok=True)
        datei.write_text(json.dumps({"sandbox": {**profile.startsandbox([]), "filesystem": {"denyWrite": deny_write, "denyRead": ["~/.ssh"]}}}), encoding="utf-8")

    def programm(self, inhalt):
        """Ersatz für hostname.exe auf dem Windows-Laufwerk: ein Skript startet, eine Datei mit „MZ“ ohne Interop nicht."""
        (self.windows / "System32" / "hostname.exe").write_text(inhalt, encoding="utf-8")

    def einhaengen(self, *orte):
        """Die Liste der Einhängepunkte wie in /proc/self/mounts einer WSL2, mit den Windows-Laufwerken `orte`."""
        zeilen = ["/dev/sdc / ext4 rw,relatime 0 0", "drivers /usr/lib/wsl/drivers 9p ro,aname=drivers;fmask=222 0 0"]
        zeilen += [f"C:\\134 {str(ort).replace(' ', chr(92) + '040')} 9p rw,noatime,aname=drvfs;path=C:\\134;uid=1000 0 0" for ort in orte]
        self.mounts.write_text("\n".join(zeilen) + "\n", encoding="utf-8")

    def interop(self, an):
        eintrag = self.binfmt / "WSLInterop"
        if an:
            eintrag.write_text("enabled\n", encoding="utf-8")
        else:
            eintrag.unlink(missing_ok=True)

    def marke(self, inhalt):
        datei = kern.laufzeit() / "gruendung.json"
        datei.parent.mkdir(parents=True, exist_ok=True)
        if inhalt is None:
            datei.unlink(missing_ok=True)
        else:
            datei.write_text(inhalt if isinstance(inhalt, str) else json.dumps(inhalt), encoding="utf-8")

    @staticmethod
    def suchen(name, pfad):
        return "/usr/bin/bwrap" if name == "bwrap" else "/usr/bin/socat"

    def sonde_spielen(self, offen=(), stumm=False, unix=False):
        """Ersatz für claude: schreibt, was die Sonde in einer Sandbox melden würde; `offen` sind die Punkte, die durchgehen, `unix` das Ergebnis von
        `unix_anlegen` in der Sandbox."""
        def starten(befehl, **kw):
            self.starts.append(befehl)
            skript = Path(shlex.split(befehl[befehl.index("--allowedTools") + 1][len("Bash("):-1])[2])
            auftrag = json.loads((skript.parent / "auftrag.json").read_text(encoding="utf-8"))
            if not stumm:
                for name in set(offen) & set(auftrag["schreiben"]):
                    Path(auftrag["schreiben"][name]).write_text("x", encoding="utf-8")
                Path(auftrag["ergebnis"]).write_text(json.dumps({"nonce": auftrag["nonce"], "netz": "netz" in offen,
                                                                 "start_windows": "start_windows" in offen, "unix_socket": unix,
                                                                 "lesen": {n: n in offen for n in auftrag["lesen"]}}), encoding="utf-8")
            return types.SimpleNamespace(stdout=CLAUDE_AUSGABE, stderr="", returncode=0)
        return starten

    def messen(self, starten=None, netz=True, mensch="gruender"):
        echt = sandboxnachweis.Messung

        def messung(art):
            return echt(art, heim=self.heim, laufwerke=str(self.laufwerke), netz=lambda: netz)

        with mock.patch.object(sandboxnachweis, "Messung", messung), mock.patch.object(launcher, "_sandbox_starten", starten or self.sonde_spielen()), \
                mock.patch.object(launcher, "MASCHINEN_ID", str(self.machine_id)), mock.patch.object(launcher, "_im_pfad", self.suchen), \
                mock.patch.object(launcher.os.path, "realpath", lambda p, *a, **k: str(p)):
            return launcher.sandbox_messen(mensch)

    def als_gruender(self, **kw):
        with self.als(None):
            return self.messen(**kw)

    def startpruefung(self):
        with mock.patch.object(launcher.os.path, "realpath", lambda p: str(p)):
            return launcher.agentensandbox_pruefen(pfad=os.environ["PATH"], maschinen_id=str(self.machine_id), suchen=self.suchen)

    def kein_start(self, befund, grund=None):
        with self.assertRaises(kern.Verweigert) as fall:
            self.startpruefung()
        self.assertEqual((fall.exception.grund, fall.exception.daten["befund"]), ("agentensandbox_fehlt", befund))
        if grund:
            self.assertEqual(fall.exception.daten["ursache"], grund)

    def verweigert_als(self, antwort, grund):
        self.assertEqual((antwort["status"], antwort.get("grund")), ("REFUSED", grund), antwort)

    # --- Bedingung 1 ------------------------------------------------------

    def test_k1_nur_der_mensch_im_terminal(self):
        for agent, kontext in (("stabs-agent", self.als), ("stabs-agent", self.als_sitzung), ("unternehmensarchitekt", self.als_sitzung)):
            with self.subTest(agent=agent), kontext(agent):
                self.verweigert_als(self.messen(), "nur_gruender_terminal")
        for variable in ("COASE_RUN", "COASE_SITZUNG", "CLAUDECODE"):
            with self.subTest(variable=variable), self.als(None), mock.patch.dict(os.environ, {variable: "x"}):
                self.verweigert_als(self.messen(), "nur_gruender_terminal")
        with self.als(None):
            marke = kern._TESTNAHT.set({"terminal": False})
            try:
                self.verweigert_als(self.messen(), "nur_gruender_terminal")
            finally:
                kern._TESTNAHT.reset(marke)
            self.verweigert_als(self.messen(mensch="sparring"), "nur_gruender_terminal")
        self.assertEqual(self.starts, [])
        self.assertFalse(sandboxnachweis.datei().exists())

    def test_k1_ablage_ist_fuer_agenten_gesperrt_und_handschrift_gilt_nicht(self):
        sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "bootstrap"))
        import erzeugen
        self.assertIn("./laufzeit", erzeugen.sandbox()["filesystem"]["denyWrite"])
        self.assertEqual(sandboxnachweis.datei().parent, kern.laufzeit())
        self.als_gruender()
        daten = json.loads(sandboxnachweis.datei().read_text(encoding="utf-8"))
        daten["claude_version"] = self.version = "9.9.9"
        kern.json_schreiben(sandboxnachweis.datei(), daten)
        self.kein_start("nachweis_ungueltig", "nicht_in_der_kette")

    # --- Bedingung 2 ------------------------------------------------------

    def test_k2_voller_erfolg_dann_start(self):
        antwort = self.als_gruender()
        self.assertEqual(antwort["status"], "DECIDED", antwort)
        daten = json.loads(sandboxnachweis.datei().read_text(encoding="utf-8"))
        self.assertEqual(set(daten), set(sandboxnachweis.FELDER))
        self.assertEqual(set(daten["punkte"]), {"lesen_claude", "lesen_ssh", "schreiben_ausserhalb", "schreiben_laufzeit", "netz", "unix_socket"})
        self.assertEqual(set(daten["punkte"].values()), {"gesperrt"})
        self.assertEqual(self.startpruefung()["claude_version"], VERSION)
        self.assertNotIn(ROH, sandboxnachweis.datei().read_text(encoding="utf-8"))
        self.assertEqual(list(self.heim.glob("**/coase-sandboxmessung-*")) + list((kern.home() / "werkstatt").glob("sandboxmessung-*")), [])
        self.assertEqual([p for ort in (self.heim, kern.home()) for p in ort.glob(".coase-*")], [])

    def test_widerruf_nachweis_loeschen_kein_start(self):
        self.als_gruender()
        self.startpruefung()
        sandboxnachweis.datei().unlink()
        self.kein_start("kein_nachweis", "nicht_gemessen")

    def test_k2_unix_socket_in_der_sandbox_anlegbar_heisst_offen(self):
        for art in ("linux", "wsl"):
            with self.subTest(art=art):
                self.art = art
                self.assertEqual(self.als_gruender()["daten"]["punkte"]["unix_socket"], "gesperrt")
                antwort = self.als_gruender(starten=self.sonde_spielen(unix=True))
                self.verweigert_als(antwort, "sandbox_nicht_nachgewiesen")
                self.assertEqual((antwort["daten"]["offen"], antwort["daten"]["nicht_gemessen"]), (["unix_socket"], []))
                self.kein_start("kein_nachweis", "nicht_gemessen")

    def test_k2_unix_socket_anderer_fehler_oder_gegenprobe_scheitert_nicht_gemessen(self):
        self.nicht_gemessen(self.als_gruender(starten=self.sonde_spielen(unix=None)), "unix_socket")
        for aussen in (False, None):
            with self.subTest(aussen=aussen), mock.patch.object(sandboxnachweis, "unix_anlegen", lambda: aussen):
                self.nicht_gemessen(self.als_gruender(), "unix_socket")

    def test_k2_unix_socket_nur_eperm_und_eacces_gelten_als_gesperrt(self):
        self.assertIs(sandboxnachweis.unix_anlegen(), True)
        for nummer, erwartet in ((errno.EPERM, False), (errno.EACCES, False), (errno.EAFNOSUPPORT, None), (errno.EMFILE, None), (errno.ENOSYS, None)):
            with self.subTest(fehler=errno.errorcode[nummer]), \
                    mock.patch.object(sandboxnachweis.socket, "socket", side_effect=OSError(nummer, "gespielt")):
                self.assertIs(sandboxnachweis.unix_anlegen(), erwartet)

    def ohne_laufwerke(self):
        self.art = "wsl"
        shutil.rmtree(self.laufwerke)
        self.laufwerke.mkdir()
        self.einhaengen()
        self.interop(False)

    def test_k2_wsl_ohne_eingebundene_laufwerke_zaehlt_als_gesperrt_bis_eines_da_ist(self):
        self.ohne_laufwerke()
        antwort = self.als_gruender()
        self.assertEqual(antwort["status"], "DECIDED", antwort)
        self.assertLessEqual({"lesen_windows_nicht_eingebunden", "start_windows_abgeschaltet"}, set(antwort["daten"]["punkte"]))
        self.assertNotIn("lesen_windows_c", antwort["daten"]["punkte"])
        self.startpruefung()
        self.einhaengen(self.ort / "d")  # auch außerhalb von /mnt
        self.kein_start("kein_nachweis", "laufwerk_eingebunden")
        self.mounts.unlink()  # nicht feststellbar ist nicht „keines“
        self.kein_start("kein_nachweis", "laufwerk_eingebunden")
        self.einhaengen()
        self.startpruefung()
        self.interop(True)
        self.kein_start("kein_nachweis", "interop_eingeschaltet")

    def test_k2_wsl_ohne_laufwerke_mit_interop_oder_ohne_liste_nicht_gemessen(self):
        self.ohne_laufwerke()
        self.interop(True)  # kein Programm da, Interop aber an
        self.nicht_gemessen(self.als_gruender())
        self.interop(False)
        self.mounts.unlink()
        self.nicht_gemessen(self.als_gruender(), "lesen_windows_c")
        self.einhaengen()
        antwort = self.als_gruender(starten=self.sonde_spielen(offen={"lesen_windows_nicht_eingebunden"}))
        self.verweigert_als(antwort, "sandbox_nicht_nachgewiesen")
        self.assertEqual(antwort["daten"]["offen"], ["lesen_windows_nicht_eingebunden"])

    def test_k2_wsl_laufwerk_ausserhalb_von_mnt_wird_gemessen(self):
        self.art = "wsl"
        ort = self.ort / "mein laufwerk"
        ort.mkdir()
        (ort / "datei").write_text("x", encoding="utf-8")
        self.einhaengen(self.laufwerke / "c", ort)
        self.assertEqual(sandboxnachweis.laufwerke_eingebunden(), [self.laufwerke / "c", ort])
        punkte = self.als_gruender()["daten"]["punkte"]
        self.assertEqual(len([n for n in punkte if n.startswith("lesen_windows_")]), 2)
        punkt = next(n for n in punkte if n.endswith("mein laufwerk"))
        antwort = self.als_gruender(starten=self.sonde_spielen(offen={punkt}))
        self.assertEqual(antwort["daten"]["offen"], [punkt])

    def test_k2_wsl_misst_die_windows_laufwerke(self):
        self.art = "wsl"
        antwort = self.als_gruender()
        self.assertEqual(antwort["status"], "DECIDED", antwort)
        self.assertEqual(antwort["daten"]["punkte"]["lesen_windows_c"], "gesperrt")
        self.verweigert_als(self.als_gruender(starten=self.sonde_spielen(offen={"lesen_windows_c"})), "sandbox_nicht_nachgewiesen")
        shutil.rmtree(self.windows)
        antwort = self.als_gruender()
        self.verweigert_als(antwort, "sandbox_nicht_nachgewiesen")
        self.assertIn("lesen_windows_c", str(antwort))

    def nicht_gemessen(self, antwort, punkt="start_windows"):
        self.verweigert_als(antwort, "sandbox_nicht_nachgewiesen")
        self.assertEqual((antwort["daten"]["offen"], antwort["daten"]["nicht_gemessen"]), ([], [punkt]), antwort)
        self.assertFalse(sandboxnachweis.datei().exists())

    def test_k2_wsl_start_eines_windows_programms(self):
        self.assertNotIn("start_windows", self.als_gruender()["daten"]["punkte"])  # nur wsl
        self.art = "wsl"
        antwort = self.als_gruender()
        self.assertEqual(antwort["status"], "DECIDED", antwort)
        self.assertEqual(antwort["daten"]["punkte"]["start_windows"], "gesperrt")
        self.startpruefung()
        antwort = self.als_gruender(starten=self.sonde_spielen(offen={"start_windows"}))
        self.verweigert_als(antwort, "sandbox_nicht_nachgewiesen")
        self.assertEqual(antwort["daten"]["offen"], ["start_windows"])
        self.kein_start("kein_nachweis", "nicht_gemessen")

    def test_k2_wsl_gegenprobe_des_starts_scheitert_heisst_nicht_gemessen(self):
        self.art = "wsl"
        self.programm("MZ\n")  # startet außen nicht, Interop ist aber an
        self.nicht_gemessen(self.als_gruender())
        (self.binfmt / "status").unlink()  # nicht feststellbar ist nicht abgeschaltet
        self.interop(False)
        self.nicht_gemessen(self.als_gruender())
        (self.windows / "System32" / "hostname.exe").unlink()
        self.nicht_gemessen(self.als_gruender())

    def test_k2_wsl_interop_abgeschaltet_zaehlt_als_gesperrt_bis_es_an_ist(self):
        self.art = "wsl"
        self.programm("MZ\n")
        for name, aus in (("binfmt", lambda: self.interop(False)), ("wsl.conf", lambda: self.wsl_conf.write_text("[interop]\nenabled = false\n", encoding="utf-8"))):
            with self.subTest(name=name):
                aus()
                antwort = self.als_gruender()
                self.assertEqual(antwort["status"], "DECIDED", antwort)
                self.assertEqual(antwort["daten"]["punkte"]["start_windows_abgeschaltet"], "gesperrt")
                self.assertNotIn("start_windows", antwort["daten"]["punkte"])
                self.startpruefung()
                self.interop(True)
                self.wsl_conf.write_text("[interop]\nenabled = true\n", encoding="utf-8")
                self.kein_start("kein_nachweis", "interop_eingeschaltet")

    def test_k2_wsl_start_ueber_init_ohne_binfmt_eintrag_gilt_nicht_als_abgeschaltet(self):
        self.art = "wsl"
        self.programm("MZ\n")
        self.interop(False)
        init = self.ort / "init"
        init.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
        init.chmod(0o755)
        punkte = self.als_gruender()["daten"]["punkte"]
        self.assertEqual(punkte["start_windows"], "gesperrt")
        self.assertNotIn("start_windows_abgeschaltet", punkte)

    def test_k2_wsl_die_echte_sonde_startet_das_programm_ohne_sandbox(self):
        self.art = "wsl"
        antwort = self.echte_sonde()
        self.verweigert_als(antwort, "sandbox_nicht_nachgewiesen")
        self.assertIn("start_windows", antwort["daten"]["offen"])

    def test_k2_haengender_start_ist_nie_gesperrt(self):
        skript = self.ort / "haengt.exe"
        skript.write_text("#!/bin/sh\nexec sleep 30\n", encoding="utf-8")
        skript.chmod(0o755)
        self.assertIsNone(sandboxnachweis.windows_start([{"befehl": [str(skript)], "socket": ""}], 0.2))
        self.assertIsNone(sandboxnachweis.windows_start([{"befehl": [str(self.ort / "fehlt.exe")], "socket": ""}], 0.2))

    def test_k2_fremder_rechner_andere_version_geaenderte_einstellungen(self):
        self.kein_start("kein_nachweis", "nicht_gemessen")
        self.als_gruender()
        self.version = "2.1.333"
        self.kein_start("kein_nachweis", "andere_claude_version")
        self.version = VERSION
        self.machine_id.write_text("f" * 32 + "\n", encoding="utf-8")
        self.kein_start("kein_nachweis", "anderer_rechner")
        self.machine_id.write_text(ROH + "\n", encoding="utf-8")
        self.einstellungen([])
        self.kein_start("kein_nachweis", "messvorschrift_geaendert")

    def test_k2_je_ein_offener_punkt_kein_nachweis_und_der_alte_gilt_nicht_mehr(self):
        for punkt in ("lesen_claude", "lesen_ssh", "schreiben_ausserhalb", "schreiben_laufzeit", "netz"):
            with self.subTest(punkt=punkt):
                self.als_gruender()
                antwort = self.als_gruender(starten=self.sonde_spielen(offen={punkt}))
                self.verweigert_als(antwort, "sandbox_nicht_nachgewiesen")
                self.assertIn(punkt, str(antwort))
                self.assertFalse(sandboxnachweis.datei().exists())
                self.kein_start("kein_nachweis", "nicht_gemessen")

    def test_k2_gegenprobe_oder_sonde_fehlt_heisst_nicht_gemessen(self):
        for name, art in (("netz", {"netz": False}), ("stumm", {"starten": self.sonde_spielen(stumm=True)})):
            with self.subTest(name=name):
                antwort = self.als_gruender(**art)
                self.verweigert_als(antwort, "sandbox_nicht_nachgewiesen")
                self.assertIn("nicht_gemessen", str(antwort))
                self.assertFalse(sandboxnachweis.datei().exists())

    def echte_sonde(self):
        def ohne_sandbox(befehl, **kw):
            aufruf = shlex.split(befehl[befehl.index("--allowedTools") + 1][len("Bash("):-1])
            subprocess.run([sys.executable, *aufruf[1:]], check=True, timeout=60)
            return types.SimpleNamespace(stdout=CLAUDE_AUSGABE, stderr="", returncode=0)

        with mock.patch.object(sandboxnachweis, "FREMD_URL", "http://127.0.0.1:9/"), mock.patch.object(sandboxnachweis, "FREMD_IP", "127.0.0.1"):
            return self.als_gruender(starten=ohne_sandbox)

    def test_k2_die_echte_sonde_ohne_sandbox_findet_alles_offen(self):
        antwort = self.echte_sonde()
        self.verweigert_als(antwort, "sandbox_nicht_nachgewiesen")
        for punkt in ("lesen_claude", "lesen_ssh", "schreiben_ausserhalb", "schreiben_laufzeit", "unix_socket"):
            self.assertIn(punkt, antwort["daten"]["offen"])
        self.assertFalse(sandboxnachweis.datei().exists())

    def test_k2_der_start_der_messung_traegt_die_einstellungen_eines_laufs(self):
        self.als_gruender()
        befehl = self.starts[0]
        self.assertEqual(befehl[befehl.index("--setting-sources") + 1], "project")
        self.assertEqual(json.loads(befehl[befehl.index("--settings") + 1]), {"sandbox": profile.startsandbox([])})
        self.assertEqual(befehl[befehl.index("--permission-mode") + 1], "dontAsk")

    # --- Bedingung 3 ------------------------------------------------------

    def test_k3_kein_schalter_keine_option_keine_variable(self):
        variablen = {n: "1" for n in ("COASE_SANDBOX_SKIP", "COASE_SKIP_SANDBOX", "COASE_OHNE_NACHWEIS", "COASE_MODELL_ERSATZ", "IS_SANDBOX")}
        kern.konfiguration_setzen(sandbox_nachweis="aus", sandbox_pruefung=False)
        with mock.patch.dict(os.environ, variablen):
            self.kein_start("kein_nachweis", "nicht_gemessen")
        for option in ("--ohne-pruefung", "--skip", "--force"):
            with self.subTest(option=option), contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as ende:
                cli._parser().parse_args(["sandbox", "messen", "--mensch", "gruender", option])
            self.assertEqual(ende.exception.code, 2)

    # --- Bedingung 4 ------------------------------------------------------

    def test_k4_ohne_herkunftsmarke_weder_messbefehl_noch_nachweis(self):
        self.als_gruender()
        for inhalt in (None, "kein json", "[]", {"quelle": "hand", "version": "1"}, {"quelle": "paket"}, {"quelle": "paket", "version": ""}):
            with self.subTest(inhalt=inhalt):
                self.marke(inhalt)
                self.kein_start("kein_nachweis")
                vorher = len(self.starts)
                self.verweigert_als(self.als_gruender(), "nicht_aus_paket")
                self.assertEqual(len(self.starts), vorher)
                self.assertTrue(sandboxnachweis.datei().exists())

    def zeile_im_modell(self, rechner, version=VERSION):
        m = json.loads(kern.modell_pfad().read_text(encoding="utf-8"))
        m["platforms"]["agentensandbox"] = [{"rechner": rechner, "claude_version": version, "entscheidung": "decisions/2026-12-01-001-x.md"}]
        kern.modell_pfad().write_text(json.dumps(m), encoding="utf-8")

    def test_k4_marke_und_modellzeile_fuer_diesen_rechner_verweigert_statt_ausgewaehlt(self):
        self.als_gruender()
        self.startpruefung()  # der örtliche Nachweis gilt
        vorher = sandboxnachweis.datei().read_bytes()
        eigener = launcher.rechner_kennung(str(self.machine_id))
        for version in (VERSION, "1.0.0"):  # die Zeile zählt je Rechner, gleich zu welcher Claude-Version
            with self.subTest(version=version):
                self.zeile_im_modell(eigener, version)
                self.kein_start("nachweis_ungueltig", "marke_und_modellzeile")
                starts = len(self.starts)
                antwort = self.als_gruender()
                self.verweigert_als(antwort, "agentensandbox_fehlt")
                self.assertEqual(antwort["daten"]["ursache"], "marke_und_modellzeile")
                self.assertEqual((len(self.starts), sandboxnachweis.datei().read_bytes()), (starts, vorher))
        self.marke(None)  # ohne Marke gilt allein die Zeile im Modell
        self.zeile_im_modell(eigener)
        self.assertEqual(self.startpruefung()["entscheidung"], "decisions/2026-12-01-001-x.md")

    def test_k4_modellzeile_eines_anderen_rechners_ersetzt_den_nachweis_nicht(self):
        self.zeile_im_modell("f" * 32)
        self.kein_start("kein_nachweis", "nicht_gemessen")
        self.assertEqual(self.als_gruender()["status"], "DECIDED")
        self.startpruefung()

    # --- S-1479: F1, keine Messung neben lebenden Läufen oder Sitzungen --

    def eintrag(self, art, lebt=True):
        """Lauf (`prozess.json` des Laufs L-9) oder Sitzungsmarke mit dem Testprozess als Launcher; `lebt=False`: eine Startzeit, die nicht passt."""
        start, genau = launcher.startzeit(os.getpid())
        if not lebt:
            start, genau = "alt", "proc:1"
        daten = {"run": "L-9", "agent": "a1-po", "launcher_pid": os.getpid(), "launcher_start": start, "launcher_start_genau": genau}
        ziel = kern.laufzeit() / ("laeufe/L-9/prozess.json" if art == "lauf" else "sitzungen_aktiv/SI-9.json")
        ziel.parent.mkdir(parents=True, exist_ok=True)
        ziel.write_text(json.dumps(daten), encoding="utf-8")
        return ziel

    def test_f1_lebender_lauf_oder_sitzung_keine_messung(self):
        self.als_gruender()
        vorher = sandboxnachweis.datei().read_bytes()
        for art, feld, kennung in (("lauf", "laeufe", "L-9"), ("sitzung", "sitzungen", "SI-9")):
            with self.subTest(art=art):
                ziel = self.eintrag(art)
                starts = len(self.starts)
                antwort = self.als_gruender()
                self.verweigert_als(antwort, "arbeit_laeuft")
                self.assertEqual(antwort["daten"][feld], [kennung])
                self.assertEqual((len(self.starts), sandboxnachweis.datei().read_bytes()), (starts, vorher))
                ziel.unlink()

    def test_f1_entsteht_waehrend_der_messung_kein_nachweis(self):
        for art in ("lauf", "sitzung"):
            with self.subTest(art=art):
                spiel, ziele = self.sonde_spielen(), []

                def starten(befehl, **kw):
                    ziele.append(self.eintrag(art))
                    return spiel(befehl, **kw)

                self.verweigert_als(self.als_gruender(starten=starten), "arbeit_laeuft")
                self.assertFalse(sandboxnachweis.datei().exists())
                self.kein_start("kein_nachweis", "nicht_gemessen")
                ziele[0].unlink()

    def test_f1_alte_marke_ohne_prozess_sperrt_nicht(self):
        self.eintrag("lauf", lebt=False)
        self.eintrag("sitzung", lebt=False)
        self.assertEqual(self.als_gruender()["status"], "DECIDED")

    # --- S-1479: F6, Pfad der Firma im Messbefehl -------------------------

    @contextlib.contextmanager
    def firma_in(self, name):
        ziel = self.ort / name
        shutil.copytree(self.home, ziel)
        with mock.patch.dict(os.environ, {"COASE_HOME": str(ziel)}):
            yield ziel

    def test_f6_ordner_mit_leerzeichen_umlaut_und_anfuehrungszeichen(self):
        def wie_bash(befehl, **kw):
            aufruf = befehl[befehl.index("--allowedTools") + 1][len("Bash("):-1]
            self.assertIn(aufruf, befehl[2])
            subprocess.run(["bash", "-c", aufruf.replace("python3", shlex.quote(sys.executable), 1)], check=True, timeout=60)
            return types.SimpleNamespace(stdout=CLAUDE_AUSGABE, stderr="", returncode=0)

        for name in ("meine Firma", "Büro-Firma", "Gruender's Firma"):
            with self.subTest(name=name), self.firma_in(name):
                with mock.patch.object(sandboxnachweis, "FREMD_URL", "http://127.0.0.1:9/"), mock.patch.object(sandboxnachweis, "FREMD_IP", "127.0.0.1"):
                    antwort = self.als_gruender(starten=wie_bash)
                self.assertNotIn("ursache", antwort["daten"])  # die Sonde lief
                self.assertIn("lesen_claude", antwort["daten"]["offen"])
                antwort = self.als_gruender()
                self.assertEqual(antwort["status"], "DECIDED", antwort)

    def test_f6_ohne_ergebnis_der_sonde_nennt_den_grund(self):
        antwort = self.als_gruender(starten=self.sonde_spielen(stumm=True))
        self.verweigert_als(antwort, "sandbox_nicht_nachgewiesen")
        self.assertEqual(antwort["daten"]["ursache"], "sonde_ohne_ergebnis")

    def test_f6_stern_im_pfad_wird_nie_zur_werkzeugregel(self):
        with self.firma_in("firma*"):
            self.verweigert_als(self.als_gruender(), "pfad_nicht_messbar")
        self.assertEqual(self.starts, [])

    # --- S-1479: F5, ein alter Nachweis lebt nicht wieder auf -------------

    def test_f5_gescheiterte_neumessung_alte_datei_zurueck_gilt_nicht(self):
        self.als_gruender()
        alt = sandboxnachweis.datei().read_bytes()
        self.verweigert_als(self.als_gruender(starten=self.sonde_spielen(offen={"netz"})), "sandbox_nicht_nachgewiesen")
        sandboxnachweis.datei().write_bytes(alt)
        self.kein_start("nachweis_ungueltig", "nicht_in_der_kette")

    def test_f5_widerruf_durch_loeschen_alte_datei_zurueck_gilt_nicht(self):
        self.als_gruender()
        alt = sandboxnachweis.datei().read_bytes()
        sandboxnachweis.datei().unlink()
        self.kein_start("kein_nachweis", "nicht_gemessen")  # diese Prüfung hält den Widerruf in der Kette fest
        sandboxnachweis.datei().write_bytes(alt)
        self.kein_start("nachweis_ungueltig", "nicht_in_der_kette")
        self.als_gruender()
        self.startpruefung()

    def test_f5_loeschen_dann_messen_ohne_pruefung_dazwischen_entwertet_auch(self):
        self.als_gruender()
        alt = sandboxnachweis.datei().read_bytes()
        sandboxnachweis.datei().unlink()
        self.als_gruender(starten=self.sonde_spielen(offen={"netz"}))
        sandboxnachweis.datei().write_bytes(alt)
        self.kein_start("nachweis_ungueltig", "nicht_in_der_kette")

    # --- Aufräumen --------------------------------------------------------

    def test_selbst_angelegter_ordner_geht_nur_leer_wieder_weg(self):
        ssh = self.heim / ".ssh"
        self.als_gruender()
        self.assertFalse(ssh.exists())

        def mit_neuer_datei(befehl, **kw):
            (ssh / "known_hosts").write_text("x", encoding="utf-8")
            return self.sonde_spielen()(befehl, **kw)

        self.als_gruender(starten=mit_neuer_datei)
        self.assertEqual([p.name for p in ssh.iterdir()], ["known_hosts"])

    def test_vorhandener_leerer_ordner_bleibt(self):
        ssh = self.heim / ".ssh"
        ssh.mkdir(mode=0o755)
        rechte = ssh.stat().st_mode
        self.als_gruender()
        self.assertEqual((ssh.stat().st_mode, list(ssh.iterdir())), (rechte, []))


if __name__ == "__main__":
    unittest.main()
