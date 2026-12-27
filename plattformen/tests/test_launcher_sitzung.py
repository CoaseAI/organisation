# Herkunft: test_nachpruefung_0140_r4.py (S-685: nach Version benannte Datei aufgelöst, Klassen und Methoden übernommen).
# Einzige Rumpfänderung (Eintrag 077): PseudoTerminalImPrueflauf.test_in_der_sandbox_kein_pseudo_terminal_und_kein_fremdes_terminal gibt der Sandbox mit `lesbar=`
# das Python des Laufs (sys.prefix, sys.base_prefix) nur zum Lesen frei, wenn es im Home liegt, wie `prueflauf._programm`; Prüfungen unverändert.
# Geprüfte Module: launcher (Sitzungsmarken, Prozesse), sicherung (UpdateMitOffenerSitzung), takt und sitzung (StartVonHand),
# prueflauf und terminal (PseudoTerminalImPrueflauf).
"""Nachprüfung zu 0.14.0, Bericht R4 (Betrieb): je Befund mit Code ein Test, der am Stand 0a2e071 rot war.

B1: `./firma update` verweigert `update_offene_sitzung`, solange eine Sitzung `./firma stab`/`./firma architekt` offen ist oder ein Takt außerhalb des Updates
läuft; sonst schriebe ein Prozess mit altem Code im Speicher hinter der Grenze weiter. B2: Im Prüflauf (Seatbelt) gibt es kein Pseudo-Terminal, die Testhilfe
nimmt dann die Naht (Entscheidung des Architekten: Die Sandbox bleibt zu). B4: Wer
`./firma takt` oder `./firma sitzung` startet, steht in der Kette. B5: Eine abgerissene Sitzungsmarke sperrt nichts und wird mit Eintrag aufgeräumt.
"""
import contextlib
import contextvars
import io
import json
import os
import re
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from hilfe import PLATTFORMEN_ORDNER
from test_launcher import LauferTest
import terminal
from terminal import im_terminal

import test_sicherung  # nur der Aufbau von Update; als Name hier liefen ihre Tests doppelt

import bus
import cli
import dauerauftrag
import kern
import launcher
import prueflauf
import sicherung
import takt

CLI = str(PLATTFORMEN_ORDNER / "cli.py")
TAKT_DIENST = "de.coaseai.firma.takt"  # Label des LaunchAgents (bootstrap/vorlagen/de.coaseai.firma.takt.plist); Annahme, nicht gemessen: launchd setzt XPC_SERVICE_NAME darauf (OFFEN.md, r4-4)


def ohne_agenten(**dazu):
    return {**{k: v for k, v in os.environ.items() if not k.startswith(("COASE_", "CLAUDE")) or k == "COASE_HOME"}, **dazu}


class Prozesse:
    """Echte Prozesse für Marken: einer, der lebt, und die PID von einem, der schon beendet ist."""

    def lebender(self):
        kind = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"], stdin=subprocess.DEVNULL)
        self.addCleanup(kind.wait)
        self.addCleanup(kind.kill)
        return kind.pid

    def toter(self):
        kind = subprocess.Popen([sys.executable, "-c", "pass"], stdin=subprocess.DEVNULL)
        kind.wait()
        return kind.pid

    def marke(self, sitzung, pid, startzeit=True, agent="stabs-agent", **dazu):
        """Eine Marke wie von `launcher.interaktiv`; `startzeit=False` wie vor der Nachprüfung (ohne Startzeit des Launchers)."""
        daten = {"agent": agent, "sitzung": sitzung, "launcher_pid": pid, "start": kern.jetzt_iso()}
        if startzeit:
            daten["launcher_start"], daten["launcher_start_genau"] = launcher.startzeit(pid)
        daten.update(dazu)
        pfad = kern.laufzeit() / "sitzungen_aktiv" / f"{sitzung}.json"
        kern.json_schreiben(pfad, daten)
        return pfad


class UpdateMitOffenerSitzung(Prozesse, test_sicherung.SicherungTest):
    """B1 (Medium): Ein Prozess mit dem Code von vorher schreibt nach dem Update weiter, bei 0.13.0 auf 0.14.0 Zeilen der Fassung 1 hinter der Grenze."""

    erzeugen_anlegen = test_sicherung.Update.erzeugen_anlegen

    def setUp(self):
        super().setUp()
        self.commit = self.erzeugen_anlegen("import sys, pathlib\npathlib.Path(sys.argv[1], 'erzeugt.txt').write_text('ja')\n")

    def update(self):
        with self.als(None):
            return sicherung.update()

    def test_offene_sitzung_verweigert_vor_dem_safe_state(self):
        """U14c k5: Die Erwartung an den Weg folgt der Betriebsart dieses Rechners (`kern.betriebsart`, wie `sicherung.update`): unter linux und wsl
        systemctl --user, sonst (macos, unbekannt) launchctl. Vorher erwartete der Test auch unter Linux launchctl und war dort rot."""
        pid = self.lebender()
        self.marke("s-1", pid)
        antwort = self.nein(self.update(), "update_offene_sitzung")
        self.assertEqual(antwort["daten"]["sitzungen"], [{"sitzung": "s-1", "agent": "stabs-agent"}])
        self.assertEqual(antwort["daten"]["takt"], {})
        weg = antwort["daten"]["ersatz"]
        try:
            linux = kern.betriebsart() in ("linux", "wsl")
        except kern.Verweigert:
            linux = False
        if linux:
            teile = ("Sitzung beenden", "systemctl --user stop coaseai-takt.service", "./firma update", "systemctl --user start coaseai-takt.service")
            self.assertEqual(weg, sicherung.UPDATE_WEG_SYSTEMD)
            self.assertNotIn("launchctl", weg)
        else:
            teile = ("Sitzung beenden", "launchctl bootout gui/$(id -u)/de.coaseai.firma.takt", "./firma update", "launchctl bootstrap gui/$(id -u)")
            self.assertEqual(weg, sicherung.UPDATE_WEG)
        for teil in teile:
            self.assertIn(teil, weg)
        stellen = [weg.index(teil) for teil in teile]
        self.assertEqual(stellen, sorted(stellen), "Sitzung beenden, Takt anhalten, update, Takt starten: in dieser Reihenfolge")
        self.assertFalse(kern.stop_aktiv(), "verweigert, bevor STOP gesetzt ist: kein Warten auf kein_safe_state")
        self.assertFalse((self.home / "erzeugt.txt").exists())
        self.assertEqual((self.letzter("sicherung.update")["ergebnis"], self.letzter("sicherung.update")["agent"]), ("REFUSED", "mensch:gruender"))

    def test_u14c_offene_sitzung_erwartung_je_betriebsart(self):
        """U14c k5: Derselbe Test wie `test_offene_sitzung_verweigert_vor_dem_safe_state` unter jeder Betriebsart, auf jedem Rechner. Mit der alten Erwartung
        (nur launchctl) ist er unter linux und wsl rot."""
        for name, art in (("linux", {"return_value": "linux"}), ("wsl", {"return_value": "wsl"}), ("macos", {"return_value": "macos"}),
                          ("unbekannt", {"side_effect": kern.Verweigert("betriebsart_unbekannt", plattform="x")})):
            with self.subTest(betriebsart=name), mock.patch.object(kern, "betriebsart", **art):
                self.test_offene_sitzung_verweigert_vor_dem_safe_state()

    def test_u11a_update_weg_nennt_systemctl(self):
        """U11a (Umzug WSL): Unter linux und wsl nennt die Weigerung den Weg über systemctl --user, unter macos und bei unbekannter Betriebsart wie bisher
        launchctl. Der Patch auf kern.betriebsart umfasst nur den Aufruf von sicherung.update()."""
        self.marke("s-1", self.lebender())
        for wert in ("linux", "wsl"):
            with self.subTest(betriebsart=wert):
                with mock.patch.object(kern, "betriebsart", return_value=wert):
                    antwort = self.update()
                weg = self.nein(antwort, "update_offene_sitzung")["daten"]["ersatz"]
                self.assertEqual(weg, sicherung.UPDATE_WEG_SYSTEMD)
                stellen = [weg.index(teil) for teil in ("Sitzung beenden", "systemctl --user stop coaseai-takt.service", "./firma update",
                                                        "systemctl --user start coaseai-takt.service")]
                self.assertEqual(stellen, sorted(stellen), "in dieser Reihenfolge")
                self.assertNotIn("launchctl", weg)
        for name, art in (("macos", {"return_value": "macos"}), ("unbekannt", {"side_effect": kern.Verweigert("betriebsart_unbekannt", plattform="x")})):
            with self.subTest(betriebsart=name):
                with mock.patch.object(kern, "betriebsart", **art):
                    antwort = self.update()
                self.assertEqual(self.nein(antwort, "update_offene_sitzung")["daten"]["ersatz"], sicherung.UPDATE_WEG)
        self.assertFalse(kern.stop_aktiv())
        self.assertFalse((self.home / "erzeugt.txt").exists())

    def test_abgerissene_marken_halten_nicht_auf_und_werden_geraeumt(self):
        """B5: Die PID lebt nicht mehr, die Startzeit passt nicht (wiedervergebene PID) oder die Marke trägt keine Startzeit."""
        self.marke("tot", self.toter())
        self.marke("fremd", os.getpid(), launcher_start_genau="ein anderer Prozess")
        self.marke("alt", self.lebender(), startzeit=False)
        self.assertEqual(self.ok(self.update())["neu"], self.commit)
        self.assertEqual(list((kern.laufzeit() / "sitzungen_aktiv").glob("*.json")), [])
        geraeumt = sorted(e["daten"]["sitzung"] for e in self.kette() if e["art"] == "launcher.sitzung_abgerissen")
        self.assertEqual(geraeumt, ["alt", "fremd", "tot"])

    def test_laufender_takt_dauer_als_kindprozess(self):
        """Der Takt wie unter launchd (Umgebung der plist, stdin /dev/null), als echter Prozess: Seine Sperre `takt-dauer` mit PID und frischem Herzschlag
        ist das Merkmal. Nach SIGTERM (`launchctl bootout`) geht das Update durch."""
        plist = {"PATH": os.environ["PATH"], "PYTHONUNBUFFERED": "1", "COASE_HOME": str(self.home), "XPC_SERVICE_NAME": TAKT_DIENST,
                 "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_SYSTEM": os.devnull}
        # Pause 5 s: SIGTERM soll zwischen zwei Durchgängen kommen wie unter launchd (Pause 60 s). Trifft es doch einen Durchgang, löst er die Sperre (OFFEN r4-6).
        dienst = subprocess.Popen([sys.executable, CLI, "takt", "--dauer", "--pause", "5"], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                  env=plist, text=True)
        self.addCleanup(lambda: dienst.poll() is None and (dienst.kill(), dienst.wait()))
        ende = time.monotonic() + 60
        while not (takt._dauer_lesen() or {}).get("pid") and time.monotonic() < ende:
            time.sleep(0.05)
        self.assertEqual((takt._dauer_lesen() or {}).get("pid"), dienst.pid)
        antwort = self.nein(self.update(), "update_offene_sitzung")
        self.assertEqual((antwort["daten"]["sitzungen"], antwort["daten"]["takt"]["pid"]), ([], dienst.pid))
        self.assertFalse(kern.stop_aktiv())
        ende = time.monotonic() + 60
        while time.monotonic() < ende:  # erst senden, wenn der Durchgang fertig ist und die Taktsperre frei
            with kern.lesen() as db:
                if not db.execute("SELECT 1 FROM sperren WHERE agent = ? AND gegenstand = ?", (takt.TAKT_SPERRE, takt.TAKT_SPERRE)).fetchone():
                    break
            time.sleep(0.05)
        dienst.send_signal(signal.SIGTERM)
        ausgabe, _ = dienst.communicate(timeout=60)
        self.assertEqual(dienst.returncode, 0, ausgabe)
        self.assertEqual(self.ok(self.update())["neu"], self.commit)

    def test_takt_sperre_ohne_lebenden_fremden_halter_haelt_nicht_auf(self):
        jetzt = kern.jetzt_iso()
        for halter, herzschlag in ((self.toter(), jetzt), (os.getpid(), jetzt), (self.lebender(), "2026-01-01T00:00:00Z")):
            with self.subTest(halter=halter, herzschlag=herzschlag):
                kern.json_schreiben(takt._dauer_datei(), {"kennung": "k", "pid": halter, "herzschlag": herzschlag})
                self.ok(self.update())


class Sitzungsmarken(Prozesse, LauferTest):
    """B5 (Low): Schließt Gruender das Fenster einer `./firma stab`, endet die CLI ohne `finally`, und die Marke blieb für immer liegen. Bekam später ein Vorfahr
    der Session des Architekten dieselbe PID, verweigerte jedes `--als architekt` mit `architekt_nur_ausserhalb_der_firma`."""

    def test_marke_traegt_die_startzeit_und_der_start_raeumt_abgerissene(self):
        self.marke("tot", self.toter())
        gesehen = {}

        def claude(argv, **_):
            sitzung = argv[argv.index("--session-id") + 1]
            gesehen["marke"] = json.loads((kern.laufzeit() / "sitzungen_aktiv" / f"{sitzung}.json").read_text(encoding="utf-8"))
            gesehen["offen"] = launcher.offene_sitzungen()
            gesehen["sitzung"] = sitzung
            gesehen["dateien"] = sorted(p.stem for p in (kern.laufzeit() / "sitzungen_aktiv").glob("*.json"))
            return subprocess.CompletedProcess(argv, 0)

        with self.als(None), mock.patch.object(launcher.subprocess, "run", side_effect=claude):
            self.ok(launcher.interaktiv("stabs-agent"))
        self.assertEqual((gesehen["marke"]["launcher_pid"], gesehen["marke"]["launcher_start_genau"]), (os.getpid(), launcher.prozess_start(os.getpid())))
        self.assertEqual(gesehen["offen"], [{"sitzung": gesehen["sitzung"], "agent": "stabs-agent"}])
        self.assertEqual(gesehen["dateien"], [gesehen["sitzung"]], "die abgerissene Marke ist vor dem Start geräumt")
        eintrag = self.letzter("launcher.sitzung_abgerissen")
        self.assertEqual((eintrag["daten"]["sitzung"], eintrag["agent"], eintrag["art_akteur"], eintrag["fuer"]), ("tot", "launcher", "plattform", "mensch:gruender"))

    def test_der_takt_raeumt_abgerissene_und_laesst_lebende(self):
        self.marke("tot", self.toter())
        self.marke("ohne-start", self.lebender(), startzeit=False)
        lebend = self.marke("lebt", self.lebender())
        with mock.patch.dict(os.environ, {k: v for k, v in os.environ.items() if k not in ("COASE_AGENT", "COASE_RUN", "COASE_INSTANZ")}, clear=True), \
                kern.im_kontext(kern.plattform_kontext("cli")):
            self.ok(takt.einmal())
        self.assertEqual(sorted(p.name for p in lebend.parent.glob("*.json")), ["lebt.json"])
        geraeumt = {e["daten"]["sitzung"]: (e["agent"], e["fuer"], e["herkunft"].startswith("takt:")) for e in self.kette() if e["art"] == "launcher.sitzung_abgerissen"}
        self.assertEqual(geraeumt, {"tot": ("launcher", "takt", True), "ohne-start": ("launcher", "takt", True)})

    def test_abgerissene_marke_sperrt_den_weg_des_architekten_nicht(self):
        kette = [(os.getpid(), ()), (1, ())]
        self.marke("s-9", os.getpid(), agent="unternehmensarchitekt", launcher_start_genau="vor der Wiedervergabe")
        with mock.patch.object(kern, "elternkette", return_value=kette):
            self.assertEqual(dauerauftrag._firma_prozess(), "")
        self.marke("s-9", os.getpid(), agent="unternehmensarchitekt")
        with mock.patch.object(kern, "elternkette", return_value=kette):
            self.assertEqual(dauerauftrag._firma_prozess(), "sitzung:s-9", "eine lebende Sitzung sperrt weiter")


class StartVonHand(LauferTest):
    """B4 (Low): `./firma takt` und `./firma sitzung` aus Gruenders Terminal schrieben `fuer: ""`, als hätte launchd gehandelt. Jetzt steht am Terminal
    `mensch:terminal` mit Beleg `tty`; ohne Terminal der Aufrufer in `herkunft` (launchd oder ohne_terminal). Eine Claude-Session erkennt dieser Weg nicht
    eigens (OFFEN.md, r4-4)."""

    def setUp(self):
        super().setUp()
        self.budget()
        self.plist = {"PATH": os.environ["PATH"], "PYTHONUNBUFFERED": "1", "COASE_HOME": str(self.home)}

    def takt_zeilen(self, ab):
        return [e for e in self.kette()[ab:] if e["agent"] == "takt"]

    def termin(self):
        with self.als("a1-po"):
            termin = self.ok(bus.termin_anfragen(["a1-teamcoach", "a1-autor-1"], "Schnittstelle klären", runden=1))["id"]
        self.claude.verhalten(result_je_agent={"a1-teamcoach": "Ja.\nZUSTIMMUNG", "a1-autor-1": "Ja.\nZUSTIMMUNG"})
        return termin

    @unittest.skipIf(os.name == "nt", "Pseudo-Terminal nur unter POSIX")
    def test_am_terminal_steht_der_mensch_mit_beleg_tty(self):
        ab = len(self.kette())
        fertig = im_terminal([sys.executable, CLI, "takt", "--einmal"], env=ohne_agenten(PATH=os.environ["PATH"]))
        self.assertEqual(fertig.returncode, 0, fertig.stdout + fertig.stderr)
        zeilen = self.takt_zeilen(ab)
        self.assertTrue(zeilen)
        self.assertEqual({(e["fuer"], e["beleg"]) for e in zeilen}, {("mensch:terminal", "tty")})
        self.assertRegex(zeilen[0]["herkunft"], r"^takt:\d{8}T\d{6}Z-\d+$", "am Terminal steht der Mensch in `fuer`, nicht in der Kennung")
        termin = self.termin()
        ab = len(self.kette())
        fertig = im_terminal([sys.executable, CLI, "sitzung", termin], env=ohne_agenten(PATH=os.environ["PATH"]))
        self.assertEqual(fertig.returncode, 0, fertig.stdout + fertig.stderr)
        status = [e for e in self.kette()[ab:] if e["art"] == "sitzung.status"]
        self.assertEqual({(e["agent"], e["fuer"], e["beleg"], e["herkunft"]) for e in status}, {("sitzung", "mensch:terminal", "tty", "terminal")})

    def test_ohne_terminal_steht_der_aufrufer_in_herkunft(self):
        ab = len(self.kette())
        fertig = subprocess.run([sys.executable, CLI, "takt", "--einmal"], capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=300,
                                env={**self.plist, "XPC_SERVICE_NAME": TAKT_DIENST})
        self.assertEqual(fertig.returncode, 0, fertig.stdout + fertig.stderr)
        zeilen = self.takt_zeilen(ab)
        self.assertTrue(zeilen)
        self.assertEqual({(e["fuer"], e["beleg"]) for e in zeilen}, {("", "umgebung")}, "launchd ist kein Auftraggeber: eigenes Mandat")
        self.assertRegex(zeilen[0]["herkunft"], r"^takt:\d{8}T\d{6}Z-\d+:launchd$")
        ab = len(self.kette())
        fertig = subprocess.run([sys.executable, CLI, "takt", "--einmal"], capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=300, env=self.plist)
        self.assertEqual(fertig.returncode, 0, fertig.stdout + fertig.stderr)
        self.assertRegex(self.takt_zeilen(ab)[0]["herkunft"], r"^takt:\d{8}T\d{6}Z-\d+:ohne_terminal$")
        termin = self.termin()
        ab = len(self.kette())
        fertig = subprocess.run([sys.executable, CLI, "sitzung", termin], capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=300, env=self.plist)
        self.assertEqual(fertig.returncode, 0, fertig.stdout + fertig.stderr)
        status = [e for e in self.kette()[ab:] if e["art"] == "sitzung.status"]
        self.assertEqual({(e["agent"], e["fuer"], e["beleg"], e["herkunft"]) for e in status}, {("sitzung", "", "umgebung", "ohne_terminal")})

    def firma(self, *argumente):
        with contextlib.redirect_stdout(io.StringIO()):
            return contextvars.copy_context().run(cli.main, list(argumente))

    def test_im_selben_prozess(self):
        """Derselbe Weg ohne Kindprozess, für die Abdeckung: am Terminal (Testnaht) und als Agent, der selbst Auftraggeber bleibt."""
        ab = len(self.kette())
        with self.als(None):
            self.assertEqual(self.firma("takt", "--einmal"), 0)
        self.assertEqual({(e["fuer"], e["beleg"]) for e in self.takt_zeilen(ab)}, {("mensch:terminal", "tty")})
        ab = len(self.kette())
        with self.als("stabs-agent"):
            self.assertEqual(self.firma("takt", "--einmal"), 0)
        zeilen = self.takt_zeilen(ab)
        self.assertEqual({e["fuer"] for e in zeilen}, {"stabs-agent"})
        self.assertRegex(zeilen[0]["herkunft"], r"^takt:\d{8}T\d{6}Z-\d+$")


class PseudoTerminalImPrueflauf(unittest.TestCase):
    """B2 (Medium): Seit 0.14.0 starten Tests die Firma mit Pseudo-Terminal (`tests/terminal.py`). Unter dem Profil des Prüflaufs scheitert `/dev/ptmx`
    (`out of pty devices`), und `org-plattform` und `org-bootstrap` hatten dort eine dritte, nicht dokumentierte Ursache für Rot (e052-43). Entscheidung des
    Architekten: Das Profil bleibt zu, denn der Prüflauf führt Code von Agenten aus, und der könnte sonst in jedes offene Terminal Gruenders schreiben. Die Testhilfe
    nimmt ohne Pseudo-Terminal die Naht im Prozess, ohne Fehler und ohne Übersprung."""

    def test_profil_erlaubt_kein_pseudo_terminal(self):
        profil = prueflauf.profil([Path("/w/lauf")], [Path("/w/heim")], Path("/w/lauf.marke"))
        self.assertNotIn("/dev/ptmx", profil)
        self.assertNotIn("/dev/ttys", profil)
        zeilen = profil.splitlines()
        self.assertIn('(allow file-write* (subpath "/w/lauf") (literal "/dev/null"))', zeilen)
        self.assertEqual([z for z in zeilen if "file-write" in z and z.startswith("(allow")], ['(allow file-write* (subpath "/w/lauf") (literal "/dev/null"))'])

    @unittest.skipIf(os.name == "nt", "Pseudo-Terminal nur unter POSIX")
    def test_in_der_sandbox_kein_pseudo_terminal_und_kein_fremdes_terminal(self):
        """Außerhalb der Sandbox (verschachteln lässt sie sich nicht): dasselbe Profil unter Seatbelt. Kein Pseudo-Terminal, kein Schreiben auf ein
        Terminal des Benutzers, keine Datei außerhalb des eigenen Temp."""
        if prueflauf.sandbox_art() != "seatbelt":
            return
        if subprocess.run([prueflauf.SANDBOX_EXEC, "-p", "(version 1)(allow default)", "/usr/bin/true"], capture_output=True).returncode != 0:
            return  # verschachtelt: Dort prüft `test_hilfe_mit_und_ohne_pseudo_terminal` den Weg ohne
        temp = Path(tempfile.mkdtemp()).resolve()
        draussen = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(lambda: [subprocess.run(["rm", "-rf", str(p)]) for p in (temp, draussen)])
        code = ("import os, pty, sys\n"
                "try:\n    pty.openpty()\n    print('pty ja')\nexcept OSError:\n    print('pty nein')\n"
                "terminals = sorted(n for n in os.listdir('/dev') if n.startswith('ttys') and n[4:].isdigit())\n"
                "try:\n    fd = os.open('/dev/' + terminals[0], os.O_WRONLY | os.O_NOCTTY)\n    os.close(fd)\n    print('terminal ja')\n"
                "except (OSError, IndexError):\n    print('terminal nein')\n"
                "try:\n    open(sys.argv[1], 'w').write('x')\n    print('draussen ja')\nexcept OSError:\n    print('draussen nein')\n")
        heim = Path.home().resolve()
        # Liegt das Python des Laufs im Home (etwa die Prüfumgebung unter `firma/laufzeit/pruefumgebung`), darf die Sandbox es nur lesen, wie im echten
        # Prüflauf (`_programm`: `lesbar`). Sonst scheitert schon der Start (execvp: Operation not permitted), bevor etwas geprüft ist.
        lesbar = tuple(dict.fromkeys(p for p in (Path(sys.prefix).resolve(), Path(sys.base_prefix).resolve()) if p != heim and heim in p.parents))
        argv = prueflauf.in_sandbox("seatbelt", [sys.executable, "-I", "-c", code, str(draussen / "x.txt")], temp, [temp], [heim], lesbar=lesbar)
        fertig = subprocess.run(argv, capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=60)
        self.assertEqual((fertig.returncode, fertig.stdout.split()), (0, ["pty", "nein", "terminal", "nein", "draussen", "nein"]), fertig.stderr[-500:])

    @unittest.skipIf(os.name == "nt", "Pseudo-Terminal nur unter POSIX")
    def test_hilfe_mit_und_ohne_pseudo_terminal(self):
        """Mit echtem Pseudo-Terminal der volle Weg (Terminal an stdin, Terminalprobe der Plattform). Ohne (simuliert: `pty.openpty` wirft wie in der
        Sandbox) die Naht im losgelösten Kindprozess: derselbe Befehl gilt mit Beleg `tty`, ohne Fehler und ohne Übersprung. In der Sandbox selbst läuft nur
        der zweite Teil, dann aber ohne Simulation."""
        sonde = [sys.executable, "-c", "import os, kern\nprint(os.isatty(0), repr(kern.terminal_fehlt()))"]

        def beide(home):
            umgebung = {**ohne_agenten(), "COASE_HOME": str(home), "PYTHONPATH": str(PLATTFORMEN_ORDNER)}
            probe = im_terminal(sonde, env=umgebung)
            start = im_terminal([sys.executable, CLI, "start", "--mensch", "gruender"], env=umgebung)
            return probe, start

        with tempfile.TemporaryDirectory() as ordner:
            home = Path(ordner).resolve()
            (home / "laufzeit").mkdir()
            kern.json_schreiben(home / "laufzeit" / "modell.json", __import__("hilfe").kleines_modell())
            with mock.patch.dict(os.environ, {"COASE_HOME": str(home)}):
                if terminal.pseudo_terminal_moeglich():
                    probe, start = beide(home)
                    self.assertEqual((probe.returncode, probe.stdout.split()), (0, ["True", "''"]), probe.stderr)
                    self.assertEqual(start.returncode, 0, start.stdout + start.stderr)
                    echt = kern.nachweise_lesen()[-1]
                with mock.patch("pty.openpty", side_effect=OSError("out of pty devices")):
                    self.assertFalse(terminal.pseudo_terminal_moeglich())
                    probe, start = beide(home)
                self.assertEqual((probe.returncode, probe.stdout.split()), (0, ["False", "''"]), probe.stderr)
                self.assertEqual(start.returncode, 0, start.stdout + start.stderr)
                naht = kern.nachweise_lesen()[-1]
        for eintrag in ([echt] if "echt" in locals() else []) + [naht]:
            self.assertEqual((eintrag["art"], eintrag["agent"], eintrag["art_akteur"], eintrag["beleg"], eintrag["wie"]["prozess"]),
                             ("launcher.oeffnen", "mensch:gruender", "mensch", "tty", "cli"))
        self.assertNotEqual(naht["wie"]["pid"], os.getpid(), "die Naht gilt im Kindprozess, nicht im Test")
        with self.assertRaises(RuntimeError), mock.patch("pty.openpty", side_effect=OSError):
            im_terminal(["/bin/sh", "-c", "true"])  # ohne Pseudo-Terminal nur, was die Naht ausführen kann


if __name__ == "__main__":
    unittest.main()
