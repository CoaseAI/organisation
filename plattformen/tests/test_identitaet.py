"""Abnahme zu Baustein 2 von 0.14.0, Teile 1 bis 5: Die Kette sagt je Zeile, wer was wann wie für wen gemacht hat.

Gruenders Vorgabe (14.11.2026): „Wir müssen immer zu jederzeit wissen, wer was wann wie gemacht hat.“ Variante A: Der Beleg für einen Menschen ist das Terminal.

1. Wege-Matrix: jeder Einstiegspunkt einmal, die Wege des Takts als echter Kindprozess ohne Agenten in der Umgebung und ohne Testnaht (`WegeMatrix`).
2. Abdeckung aller Aufrufstellen von `kern.nachweis`: `test_zz_abdeckung_k.py` (läuft als Letztes).
3. Statisch: kein Rückfall auf den Stab, eine Lesestelle für `COASE_AGENT`, die Testnaht nur im Prozess (`Statisch`).
4. Ohne Identität: jeder Einstiegspunkt mit leerer Umgebung verweigert `identitaet_fehlt` oder handelt unter seiner eigenen Plattform-Identität (`OhneIdentitaet`).
5. Mensch und Wrapper: Der Wrapper ohne Terminal wird verweigert, der Versuch steht unter dem echten Kontext mit `daten.behauptet` (`Mensch`).

Nicht hier (später): Subagent `teil`, Detaildaten und Löschung, der Weg des Architekten mit Dauerauftrag, die abgeleitete Sicht für den Altbestand.
"""
import ast
import contextlib
import io
import json
import os
import re
import subprocess
import sys
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest import mock
from zoneinfo import ZoneInfo

from hilfe import PLATTFORMEN_ORDNER, FirmaTest, aufruf_anmelden
from test_launcher import LauferTest
from terminal import im_terminal

import backlog
import bus
import freigabe
import guard
import kern
import launcher
import mcp_stdio
import nachweis
import profile
import sicherung
import sitzung
import tagesblatt
import takt
import test_sicherung

CLI = str(PLATTFORMEN_ORDNER / "cli.py")
REPO = PLATTFORMEN_ORDNER.parent
NIE = ("identitaet_fehlt", "unbekannte_identitaet", "start_nicht_erlaubt")
FELDER_2 = {"v", "art_akteur", "teil", "fuer", "herkunft", "wie", "beleg", "auftrag", "detail"}
FELDER_1 = {"seq", "ts", "agent", "run", "instanz", "art", "ergebnis", "daten", "vorher", "hash"}


def alte_zeile(db, art="alt.eintrag", agent="stabs-agent"):
    """Schreibt eine Zeile der Fassung 1, so wie 0.13.0 sie schrieb."""
    letzter = kern._letzter_eintrag()
    eintrag = {"seq": letzter["seq"] + 1 if letzter else 1, "ts": kern.jetzt_iso(), "agent": agent, "run": "", "instanz": "", "art": art, "ergebnis": "DECIDED",
               "daten": {}, "vorher": letzter["hash"] if letzter else kern.GENESIS}
    eintrag["hash"] = kern._hash_von(eintrag)
    kern._eintrag_schreiben(db, eintrag)
    return eintrag


def ohne_agenten(**dazu):
    """Umgebung ohne jede Spur eines Agenten oder einer Claude-Session, wie nach dem Wrapper `env -u …`."""
    return {**{k: v for k, v in os.environ.items() if not k.startswith(("COASE_", "CLAUDE")) or k == "COASE_HOME"}, **dazu}


class Fassung2(FirmaTest):
    def test_jede_neue_zeile_traegt_fassung_2_und_die_alten_felder(self):
        eintrag = kern.nachweis("probe.eintrag", {"id": "X-1"})
        self.assertEqual(set(eintrag), FELDER_1 | FELDER_2)
        self.assertEqual((eintrag["v"], eintrag["agent"], eintrag["art_akteur"], eintrag["fuer"], eintrag["herkunft"], eintrag["beleg"]),
                         (2, "stabs-agent", "agent", "", "lauf:run-test", "umgebung"))
        self.assertEqual((eintrag["teil"], eintrag["auftrag"], eintrag["detail"]), ("", "", ""), "kommen später: Subagent, Auftrag des Architekten, Detaildaten")
        # O175r (k2): Jede Zeile aus einer Transaktion von `kern.transaktion` trägt die Kennung ihres Schreibvorgangs in `wie.transaktion`.
        self.assertEqual(set(eintrag["wie"]), {"prozess", "befehl", "lauf", "sitzung", "aufruf", "pid", "weg", "transaktion"})
        self.assertRegex(eintrag["wie"]["transaktion"], r"^[0-9a-f]{16}$")
        self.assertEqual((eintrag["wie"]["lauf"], eintrag["wie"]["pid"], eintrag["run"]), ("run-test", os.getpid(), "run-test"))
        self.assertIn(eintrag["art_akteur"], kern.ARTEN_AKTEUR)
        self.assertIn(eintrag["beleg"], kern.BELEGE)
        self.assertTrue(kern.kette_pruefen()["ok"])
        self.assertEqual(self.kette()[-1], eintrag)

    def test_frische_kette_beginnt_mit_fassung_2_ohne_grenzeintrag(self):
        self.assertIsNone(kern.grenze())
        kern.nachweis("probe.eintrag")
        self.assertEqual((kern.grenze(), [e["art"] for e in self.kette()]), (0, ["probe.eintrag"]))
        self.assertEqual(nachweis.unbekannt_ab_grenze(), [])

    def test_alte_zeilen_bleiben_und_der_grenzeintrag_kommt_genau_einmal(self):
        with kern.transaktion() as db:
            alte_zeile(db)
            alte_zeile(db, "kern.sperre_nehmen")
        vorher = (self.home / "laufzeit" / "nachweis.jsonl").read_bytes()
        self.assertTrue(kern.kette_pruefen()["ok"], "alte Zeilen prüfen mit dem neuen Code")
        self.assertEqual((self.home / "laufzeit" / "nachweis.jsonl").read_bytes(), vorher, "Lesen und Prüfen schreibt nie (Archiv, Einspielen)")
        self.assertIsNone(kern.grenze())
        self.assertIsNone(nachweis.unbekannt_ab_grenze())
        kern.nachweis("probe.eins")
        kern.nachweis("probe.zwei")
        jetzt = (self.home / "laufzeit" / "nachweis.jsonl").read_bytes()
        self.assertTrue(jetzt.startswith(vorher), "alte Zeilen Byte für Byte unverändert")
        kette = self.kette()
        self.assertEqual([(e["seq"], e["art"], e.get("v")) for e in kette],
                         [(1, "alt.eintrag", None), (2, "kern.sperre_nehmen", None), (3, kern.GRENZE_ART, 2), (4, "probe.eins", 2), (5, "probe.zwei", 2)])
        grenze = kette[2]
        self.assertEqual((grenze["agent"], grenze["art_akteur"], grenze["daten"]["fassung"], grenze["herkunft"]), ("kern", "plattform", 2, "migration"))
        self.assertEqual(kern.grenze(), 3)
        self.assertTrue(kern.kette_pruefen()["ok"])
        self.assertEqual(nachweis.unbekannt_ab_grenze(), [], "null unbekannt ab dem Grenzeintrag")
        # Teil K4: Eine Zeile vor der Grenze antwortet aus der abgeleiteten Sicht, nie `unbekannt` ohne Grund (vorher: sieben Lücken). Abnahme: test_altbestand_k4.
        alt = nachweis.auskunft(kette[0])
        self.assertEqual((alt["quelle"], alt["regel"], nachweis.auskunft_luecken(kette[0])), ("nicht_belegbar", "rueckfall_stab", []))

    def test_merker_verloren_die_kette_entscheidet(self):
        """Idempotent: Fehlt der Merker in der Datenbank (anderer Stand eingespielt, neuer Prozess), findet der Kern den Grenzeintrag in der Kette und schreibt keinen zweiten."""
        with kern.transaktion() as db:
            alte_zeile(db)
        kern.nachweis("probe.eins")
        with kern.transaktion() as db:
            db.execute("DELETE FROM zaehler WHERE name = ?", (kern.GRENZE_ART,))
        kern._GRENZE_BEKANNT.clear()
        kern.nachweis("probe.zwei")
        self.assertEqual([e["art"] for e in self.kette()], ["alt.eintrag", kern.GRENZE_ART, "probe.eins", "probe.zwei"])
        self.assertEqual(kern.grenze(), 2)

    def test_update_schiebt_die_grenze_hinter_die_letzte_alte_zeile(self):
        """Beim Update von 0.13.0 schreibt `erzeugen` (neuer Code) vor `sicherung.update` (alter Prozess, Fassung 1). Die Grenze kommt danach."""
        with kern.transaktion() as db:
            alte_zeile(db)
        with kern.im_kontext(kern.plattform_kontext("bootstrap")):
            kern.nachweis("bootstrap.erzeugen", {"anlass": "update"}, akteur="bootstrap", grenze_schreiben=False)
        self.assertIsNone(kern.grenze())
        with kern.transaktion() as db:
            alte_zeile(db, "sicherung.update", "mensch:gruender")
        kern.nachweis("probe.danach")
        self.assertEqual([(e["art"], e.get("v")) for e in self.kette()],
                         [("alt.eintrag", None), ("bootstrap.erzeugen", 2), ("sicherung.update", None), (kern.GRENZE_ART, 2), ("probe.danach", 2)])
        self.assertEqual((kern.grenze(), nachweis.unbekannt_ab_grenze()), (4, []))


class Kontext(FirmaTest):
    def test_ohne_kontext_kein_eintrag_und_die_weigerung_steht_unter_dem_prozess(self):
        with mock.patch.dict(os.environ, ohne_agenten(), clear=True), kern.im_kontext(None):
            with self.assertRaises(kern.Verweigert) as fehler:
                kern.nachweis("probe.eintrag")
            self.assertEqual(fehler.exception.grund, "identitaet_fehlt")
            self.assertEqual(self.kette(), [])
            self.nein(freigabe.freigabe_status("A-1"), "identitaet_fehlt")
        eintrag = self.kette()[-1]
        self.assertEqual((eintrag["art"], eintrag["ergebnis"], eintrag["agent"], eintrag["art_akteur"], eintrag["beleg"], eintrag["herkunft"]),
                         ("freigabe.freigabe_status", "REFUSED", "kern", "plattform", "keiner", "ohne_identitaet"))
        self.assertEqual((eintrag["wie"]["werkzeug"], eintrag["wie"]["pid"]), ("freigabe_status", os.getpid()))
        self.assertEqual(nachweis.auskunft_luecken(eintrag), [], "gerade dieser Eintrag ist nicht „unbekannt“")

    def test_fester_plattformname_agent_im_namen_und_ungepruefter_mensch(self):
        with self.als(None):
            fest = kern.nachweis("probe.fest", akteur="sicherung")
            self.assertEqual((fest["agent"], fest["art_akteur"], fest["fuer"], fest["wie"]["prozess"]), ("sicherung", "plattform", "", "cli"))
            with kern.im_kontext(kern.plattform_kontext("takt", herkunft="takt:t-1")):
                im_namen = kern.nachweis("probe.lauf", akteur="a1-autor-1")
                self.assertEqual((im_namen["agent"], im_namen["art_akteur"], im_namen["fuer"], im_namen["beleg"], im_namen["herkunft"]),
                                 ("a1-autor-1", "agent", "takt", "launcher", "takt:t-1"))
                vorgemerkt = kern.nachweis("probe.vormerkung", akteur="mensch:gruender")
                self.assertEqual((vorgemerkt["agent"], vorgemerkt["art_akteur"], vorgemerkt["fuer"], vorgemerkt["beleg"]), ("takt", "plattform", "mensch:gruender", "umgebung"),
                                 "Takt für Gruender: Ein Mensch, den dieser Kontext nicht geprüft hat, wird nie Akteur")
            self.assertEqual(kern.mensch_pruefen("gruender"), "mensch:gruender")
            geprueft = kern.nachweis("probe.mensch", akteur="mensch:gruender")
            self.assertEqual((geprueft["agent"], geprueft["art_akteur"], geprueft["fuer"], geprueft["beleg"], geprueft["herkunft"]), ("mensch:gruender", "mensch", "", "tty", "terminal"))
            anderer = kern.nachweis("probe.anderer", akteur="mensch:sparring")
            self.assertEqual((anderer["agent"], anderer["fuer"]), ("mensch:gruender", "mensch:sparring"))

    def test_wechsel_endet_mit_dem_aufruf(self):
        @kern.antwortet
        def als_mensch():
            kern.mensch_pruefen("gruender")
            return {"wer": kern.kontext()["agent"]}

        with self.als(None):
            self.assertEqual(self.ok(als_mensch())["wer"], "mensch:gruender")
            self.assertEqual(kern.kontext()["agent"], "cli", "der Mensch gilt nur für den Aufruf, der ihn geprüft hat")

    def test_threads_bekommen_den_kontext_als_wert(self):
        with mock.patch.dict(os.environ, ohne_agenten(), clear=True), kern.im_kontext(kern.plattform_kontext("takt", herkunft="takt:t-1")):
            def wer(_):
                return kern.kontext()["agent"], kern.kontext()["herkunft"], threading.current_thread() is not threading.main_thread()

            def nackt(_):
                try:
                    return kern.kontext()["agent"]
                except kern.Verweigert as fehler:
                    return fehler.grund

            with ThreadPoolExecutor(max_workers=3) as pool:
                self.assertEqual(list(pool.map(kern.kontext_tragen(wer), range(3))), [("takt", "takt:t-1", True)] * 3)
            with ThreadPoolExecutor(max_workers=1) as pool:
                self.assertEqual(list(pool.map(nackt, range(1))), ["identitaet_fehlt"], "ohne die Hülle hat ein neuer Thread keinen Kontext")

    def test_beleg_launcher_nur_wenn_der_launcher_den_lauf_fuehrt(self):
        with self.als("a1-autor-1"), mock.patch.dict(os.environ, {"COASE_RUN": "L-5"}):
            self.assertEqual((kern.kontext()["beleg"], kern.kontext()["herkunft"]), ("umgebung", "lauf:L-5"))
            kern.json_schreiben(kern.laufzeit() / "laeufe" / "L-5" / "prozess.json", {"run": "L-5", "agent": "a1-po"})
            self.assertEqual(kern.kontext()["beleg"], "umgebung", "der Lauf gehört einem anderen Agenten")
            kern.json_schreiben(kern.laufzeit() / "laeufe" / "L-5" / "prozess.json", {"run": "L-5", "agent": "a1-autor-1"})
            self.assertEqual(kern.kontext()["beleg"], "umgebung", "die Datei allein reicht nicht (Nachprüfung 0.14.0, R1-2)")
            kern.json_schreiben(kern.laufzeit() / "laeufe" / "L-5" / "prozess.json", {"run": "L-5", "agent": "a1-autor-1", "launcher_pid": os.getpid()})
            self.assertEqual(kern.kontext()["beleg"], "umgebung", "die PID ohne ihre Startzeit reicht nicht (U17d)")
            kern.json_schreiben(kern.laufzeit() / "laeufe" / "L-5" / "prozess.json", {"run": "L-5", "agent": "a1-autor-1", "launcher_pid": os.getpid(),
                                                                                       "launcher_start_genau": launcher.prozess_start(os.getpid())})
            self.assertEqual(kern.kontext()["beleg"], "launcher")
        with self.als("a1-autor-1"), mock.patch.dict(os.environ, {"COASE_RUN": "../../x"}):
            self.assertEqual((kern.kontext()["lauf"], kern.kontext()["herkunft"]), ("", "umgebung"), "eine Kennung in fremder Form kommt nie in Pfad oder Kette")

    def test_plattformidentitaeten_sind_reserviert(self):
        for name in ("takt", "launcher", "cli", "sitzung", "sicherung", "bootstrap", "mcp", "hook", "kern", "pruefen", "dashboard", "austausch", "planung", "integration"):
            with self.subTest(name=name):
                self.assertIn(name, kern.PLATTFORM_IDENTITAETEN)
                self.assertTrue(profile.name_reserviert(name))
                self.assertNotIn(name, kern.modell()["agents"])
        self.assertFalse(profile.name_reserviert("a1-autor-1"))


class Mensch(FirmaTest):
    def test_claude_in_der_elternkette_gemessen(self):
        """Merkmale wie gemessen (Claude Code 2.1.323 unter macOS): Name, Pfad des Programms, die ersten zwei Argumente."""
        heim = "/" + "Users/x"  # zusammengesetzt: kein absoluter Pfad eines Rechners in den Quellen
        for merkmale in (["claude", "/opt/homebrew/Caskroom/claude-code@latest/2.1.323/claude", "claude", "--resume"],
                         ["2.1.316", heim + "/.local/share/claude/versions/2.1.316", "claude"],
                         ["node", "/usr/local/bin/node", "node", "/usr/local/lib/node_modules/@anthropic-ai/claude-code/cli.js"],
                         ["claude.exe"], ["Claude"]):
            self.assertTrue(kern.ist_claude(merkmale), merkmale)
        for merkmale in (["zsh", "/bin/zsh", "-zsh"], ["login", "/usr/bin/login"], ["Terminal", "/System/Applications/Utilities/Terminal.app/Contents/MacOS/Terminal"],
                         ["Python", "/tmp/claude-501/x/venv/bin/python", "python", "-c"], ["zsh", "/bin/zsh", "/bin/zsh", "-c"],
                         ["python3", heim + "/.claude-kopie/bin/python3"], ["launchd", "/sbin/launchd"]):
            self.assertFalse(kern.ist_claude(merkmale), merkmale)
        kette = kern.elternkette()
        self.assertEqual(kette[0][0], os.getpid())
        self.assertGreater(len(kette), 1, "der eigene Elternprozess ist lesbar")
        self.assertEqual(kette[1][0], os.getppid())

    def test_terminalprobe_drei_bedingungen_und_wirft_nie(self):
        class Tty:
            def isatty(self):
                return True

        with mock.patch.object(sys, "stdin", io.StringIO("")):
            self.assertEqual(kern._terminal_probe(), "stdin_kein_terminal")
        with mock.patch.object(sys, "stdin", None):
            self.assertEqual(kern._terminal_probe(), "stdin_kein_terminal")
        with mock.patch.object(sys, "stdin", Tty()):
            with mock.patch.object(kern, "_steuerndes_terminal", return_value=False):
                self.assertEqual(kern._terminal_probe(), "kein_steuerndes_terminal")
            with mock.patch.object(kern, "_steuerndes_terminal", return_value=True):
                with mock.patch.object(kern, "elternkette", return_value=[(1, ["zsh"]), (2, ["claude", "/x/claude"])]):
                    self.assertEqual(kern._terminal_probe(), "claude_in_elternkette")
                with mock.patch.object(kern, "elternkette", return_value=[(1, ["zsh"]), (2, ["login"])]):
                    self.assertEqual(kern._terminal_probe(), "")
                with mock.patch.object(kern, "elternkette", side_effect=PermissionError("nicht lesbar")):
                    self.assertEqual(kern._terminal_probe(), "", "ein nicht lesbarer Vorfahr sperrt den Menschen nicht aus")

    def test_mensch_pruefen_verlangt_das_terminal(self):
        with self.als(None):
            self.assertEqual(kern.mensch_pruefen("gruender"), "mensch:gruender")
            self.assertEqual((kern.kontext()["agent"], kern.kontext()["art_akteur"], kern.kontext()["beleg"], kern.kontext()["herkunft"]), ("mensch:gruender", "mensch", "tty", "terminal"))
        with self.als(None):
            marke = kern._TESTNAHT.set({"terminal": False})
            try:
                with self.assertRaises(kern.Verweigert) as fehler:
                    kern.mensch_pruefen("gruender")
            finally:
                kern._TESTNAHT.reset(marke)
            self.assertEqual((fehler.exception.grund, fehler.exception.daten), ("nur_mensch_im_eigenen_terminal", {"fehlt": "testnaht"}))
            self.assertEqual(kern.kontext()["agent"], "cli")
            for variable in ("COASE_AGENT", "COASE_RUN", "CLAUDECODE"):
                with mock.patch.dict(os.environ, {variable: "x1"}), self.assertRaises(kern.Verweigert) as fehler:
                    kern.mensch_pruefen("gruender")
                self.assertEqual(fehler.exception.grund, "nur_mensch_im_eigenen_terminal", variable)
        with mock.patch.dict(os.environ, ohne_agenten(), clear=True), kern.im_kontext(kern.plattform_kontext("cli")):
            marke = kern._TESTNAHT.set(None)  # ohne Naht entscheidet die echte Probe: Der Testlauf hat kein Terminal an stdin oder läuft unter claude
            try:
                with mock.patch.object(sys, "stdin", io.StringIO("")), self.assertRaises(kern.Verweigert) as fehler:
                    kern.mensch_pruefen("gruender")
            finally:
                kern._TESTNAHT.reset(marke)
            self.assertEqual(fehler.exception.daten, {"fehlt": "stdin_kein_terminal"})

    def test_behaupteter_mensch_steht_nur_in_den_daten(self):
        """REFUSED-Hülle: Der Akteur kommt aus dem Kontext. Bis 0.13.0 stand der Versuch eines Agenten unter `mensch:gruender`."""
        self.nein(freigabe.erteilen("A-1", "gruender"), "nur_mensch_im_eigenen_terminal")
        eintrag = self.letzter("freigabe.erteilen")
        self.assertEqual((eintrag["ergebnis"], eintrag["agent"], eintrag["art_akteur"], eintrag["daten"]), ("REFUSED", "stabs-agent", "agent", {"grund": "nur_mensch_im_eigenen_terminal", "behauptet": "gruender", "handlung": "freigabe.erteilen", "freigabe_art": ""}))
        with self.als(None):
            self.nein(freigabe.erteilen("A-404", "gruender"))
        eintrag = self.letzter("freigabe.erteilen")
        self.assertEqual((eintrag["agent"], eintrag["beleg"]), ("mensch:gruender", "tty"), "geprüft und danach fachlich verweigert: Der Mensch ist der Akteur")
        self.assertNotIn("behauptet", eintrag["daten"])

    def _wrapper(self, *argumente):
        """Der Wrapper, mit dem der Architekt bis 0.13.0 als Gruender gehandelt hat. `./firma` setzt danach nur COASE_HOME."""
        return ["env", "-u", "CLAUDECODE", "-u", "COASE_AGENT", "-u", "COASE_RUN", "-u", "COASE_INSTANZ", "-u", "COASE_HOME", f"COASE_HOME={self.home}", sys.executable, CLI, *argumente]

    def test_wrapper_ohne_terminal_wird_verweigert(self):
        with self.als("stabs-agent"):
            anfrage = self.ok(freigabe.freigabe_anfragen("aktion", "Etwas tun", "Warum", "R1", "Zurück", "Beleg"))["id"]
        umgebung = {**os.environ, "CLAUDECODE": "1", "COASE_AGENT": "unternehmensarchitekt"}
        fertig = subprocess.run(self._wrapper("freigabe", "erteilen", anfrage, "--mensch", "gruender"), capture_output=True, text=True, stdin=subprocess.DEVNULL, env=umgebung)
        self.assertEqual(fertig.returncode, 1, fertig.stdout + fertig.stderr)
        self.assertIn("REFUSED nur_mensch_im_eigenen_terminal", fertig.stdout)
        with self.als("stabs-agent"):
            self.assertEqual(self.ok(freigabe.freigabe_status(anfrage))["status"], "offen")
        eintrag = self.letzter("freigabe.erteilen")
        self.assertEqual((eintrag["ergebnis"], eintrag["agent"], eintrag["art_akteur"], eintrag["beleg"], eintrag["daten"]["behauptet"]), ("REFUSED", "cli", "plattform", "umgebung", "gruender"))
        self.assertEqual((eintrag["wie"]["prozess"], eintrag["wie"]["befehl"]), ("cli", "freigabe erteilen"))
        self.assertEqual(nachweis.auskunft_luecken(eintrag), [])
        self.assertNotIn("mensch:gruender", [e["agent"] for e in self.kette()])

    @unittest.skipIf(os.name == "nt", "Pseudo-Terminal nur unter POSIX")
    def test_derselbe_befehl_am_terminal_gilt_mit_beleg_tty(self):
        """Gegenprobe, und zugleich die bekannte Grenze von Variante A: Ein Pseudo-Terminal, losgelöst vom Elternprozess, gilt als `tty` (OFFEN.md, k0140-1)."""
        with self.als("stabs-agent"):
            anfrage = self.ok(freigabe.freigabe_anfragen("aktion", "Etwas tun", "Warum", "R1", "Zurück", "Beleg"))["id"]
        fertig = im_terminal([sys.executable, CLI, "freigabe", "erteilen", anfrage, "--mensch", "gruender"], env=ohne_agenten())
        self.assertEqual(fertig.returncode, 0, fertig.stdout + fertig.stderr)
        eintrag = self.letzter("freigabe.erteilen")
        self.assertEqual((eintrag["ergebnis"], eintrag["agent"], eintrag["art_akteur"], eintrag["beleg"], eintrag["herkunft"], eintrag["fuer"]),
                         ("DECIDED", "mensch:gruender", "mensch", "tty", "terminal", ""))
        self.assertEqual((eintrag["wie"]["prozess"], eintrag["wie"]["befehl"]), ("cli", "freigabe erteilen"))
        fertig = im_terminal([sys.executable, CLI, "freigabe", "erteilen", anfrage, "--mensch", "gruender"], env=ohne_agenten(CLAUDECODE="1"))
        self.assertIn("REFUSED nur_mensch_im_eigenen_terminal", fertig.stdout, "die Umgebung einer Claude-Session sperrt auch am Terminal")


class OhneIdentitaet(LauferTest):
    """Teil 4: Jeder Einstiegspunkt als Kindprozess mit leerer Umgebung. Nie `stabs-agent`."""

    def setUp(self):
        super().setUp()
        self.budget()
        self.leer = ohne_agenten()

    def neu(self, ab):
        return self.kette()[ab:]

    def mcp(self, plattform, werkzeug, argumente, umgebung):
        anfragen = "".join(json.dumps(z) + "\n" for z in (
            {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": mcp_stdio.PROTOKOLL}},
            {"jsonrpc": "2.0", "id": 7, "method": "tools/call", "params": {"name": werkzeug, "arguments": argumente}}))
        fertig = subprocess.run([sys.executable, str(PLATTFORMEN_ORDNER / "server.py"), plattform], input=anfragen, capture_output=True, text=True, env=umgebung, timeout=60)
        return json.loads(fertig.stdout.splitlines()[1])["result"]["content"][0]["text"]

    def test_mcp_server_verweigert_jedes_werkzeug(self):
        for umgebung in (self.leer, {**self.leer, "COASE_AGENT": "${COASE_AGENT}"}, {**self.leer, "COASE_AGENT": ""}):
            ab = len(self.kette())
            self.assertTrue(self.mcp("freigabe", "freigaben_liste", {}, umgebung).startswith("REFUSED identitaet_fehlt"), "auch lesend")
            self.assertTrue(self.mcp("backlog", "lesen", {"eintrag_id": "Z-1"}, umgebung).startswith("REFUSED identitaet_fehlt"))
            eintraege = self.neu(ab)
            self.assertEqual([(e["agent"], e["art_akteur"], e["beleg"], e["ergebnis"], e["daten"]["grund"]) for e in eintraege], [("mcp", "plattform", "keiner", "REFUSED", "identitaet_fehlt")] * 2)
            self.assertEqual([(e["wie"]["prozess"], e["wie"]["werkzeug"]) for e in eintraege], [("mcp", "freigaben_liste"), ("mcp", "lesen")])
            self.assertEqual([nachweis.auskunft_luecken(e) for e in eintraege], [[], []])

    def test_guard_sperrt_und_der_eintrag_steht_unter_hook(self):
        eingabe = json.dumps({"tool_name": "Read", "tool_input": {"file_path": "x.md"}, "cwd": str(self.home)})
        fertig = subprocess.run([sys.executable, str(PLATTFORMEN_ORDNER / "guard.py")], input=eingabe, capture_output=True, text=True, env=self.leer)
        self.assertEqual(fertig.returncode, 2, fertig.stderr)
        self.assertIn("REFUSED identitaet_fehlt", fertig.stderr)
        eintrag = self.letzter("guard.sperre")
        self.assertEqual((eintrag["agent"], eintrag["art_akteur"], eintrag["beleg"], eintrag["wie"]["prozess"], eintrag["wie"]["befehl"], eintrag["daten"]["regel"]),
                         ("hook", "plattform", "keiner", "hook", "PreToolUse", "identitaet_fehlt"))

    def test_subagent_start_gibt_keine_regeln_aus(self):
        fertig = subprocess.run([sys.executable, str(PLATTFORMEN_ORDNER / "subagent_start.py")], input=json.dumps({"agent_type": "Explore", "agent_id": "s1"}), capture_output=True,
                                text=True, env=self.leer)
        self.assertEqual((fertig.returncode, fertig.stdout), (1, ""))
        self.assertEqual(self.kette(), [e for e in self.kette() if e["art"] != "guard.subagent_start"])

    def test_cli_handelt_unter_der_eigenen_identitaet_und_startet_nichts(self):
        ab = len(self.kette())
        fertig = subprocess.run([sys.executable, CLI, "lauf", "a1-autor-1", "--auftrag", "x"], capture_output=True, text=True, stdin=subprocess.DEVNULL, env=self.leer)
        self.assertIn("REFUSED start_nicht_erlaubt", fertig.stdout, "ohne Terminal ist die CLI kein Mensch, und Stab ist sie nie mehr")
        self.assertEqual(self.claude.aufrufe(), [])
        fertig = subprocess.run([sys.executable, CLI, "status"], capture_output=True, text=True, stdin=subprocess.DEVNULL, env=self.leer)
        self.assertEqual(fertig.returncode, 0, fertig.stdout + fertig.stderr)
        eintraege = self.neu(ab)
        self.assertEqual([(e["art"], e["agent"], e["art_akteur"], e["beleg"], e["wie"]["befehl"]) for e in eintraege], [("launcher.lauf", "cli", "plattform", "umgebung", "lauf")])
        self.assertEqual(eintraege[0]["daten"], {"grund": "start_nicht_erlaubt", "handlung": "launcher.lauf", "freigabe_art": ""})

    def test_python_ohne_einstieg_hat_keine_identitaet(self):
        code = "import sys; sys.path.insert(0, sys.argv[1]); import launcher; print(launcher.lauf('a1-autor-1', 'x')['grund'])"
        fertig = subprocess.run([sys.executable, "-c", code, str(PLATTFORMEN_ORDNER)], capture_output=True, text=True, stdin=subprocess.DEVNULL, env=self.leer)
        self.assertEqual(fertig.stdout.strip(), "identitaet_fehlt", fertig.stderr)
        eintrag = self.kette()[-1]
        self.assertEqual((eintrag["art"], eintrag["agent"], eintrag["beleg"], eintrag["wie"]["prozess"]), ("launcher.lauf", "kern", "keiner", "kern"))

    def tearDown(self):
        self.assertNotIn("stabs-agent", [e["agent"] for e in self.kette() if e["seq"] > getattr(self, "_ab", 0) and e["art"] not in ("controlling.plan_setzen_mensch",)])
        super().tearDown()


class WegeMatrix(LauferTest):
    """Teil 1: jeder Einstiegspunkt einmal. Danach beantwortet jede geschriebene Zeile die fünf Fragen, und je Weg stimmen Prozess, Akteur, `fuer` und `beleg`.
    Die Wege des Takts laufen als echter Kindprozess mit der Umgebung der plist (nur PATH, dazu COASE_HOME aus dem Befehl `firma`), ohne Terminal, ohne
    Testnaht und ohne Agenten in der Umgebung: Dort stünde der Takt, wenn eine Stelle den Rückfall auf den Stab noch brauchte.
    U7bb (Festlegung 7): Unter linux und wsl verlangt jeder Start von claude die Startprobe der Agentensandbox. Die Probefirma ist dafür wie ein Betrieb
    vorbereitet (`agentensandbox_eintragen`: Zeile für Rechner und Version des falschen claude), und der Kindprozess bekommt nur die Nähte der Probe als
    Parameter (`probe_befehl`: machine-id als Testdatei, bwrap und socat ohne echte Sandbox). Identität, Terminal und Umgebung bleiben ohne Naht; unter
    macos fragt die Probe nichts. `BETRIEBSART` ersetzt im Kindprozess die Weiche (Gegenprobe unter linux, `U7bbWegeUnterLinux`)."""

    BETRIEBSART = None  # None: die echte Weiche des Prüfrechners

    def setUp(self):
        super().setUp()
        self.budget()
        self.budget(einheit="pruefzelle")
        self.budget(einheit="Q")
        self.plist = {"PATH": os.environ["PATH"], "PYTHONUNBUFFERED": "1", "COASE_HOME": str(self.home)}
        self.naehte = self.agentensandbox_eintragen(betriebsart=self.BETRIEBSART)

    def cli(self, *argumente, umgebung=None, terminal=False):
        befehl = self.probe_befehl([sys.executable, CLI, *argumente], self.naehte)
        if terminal:
            return im_terminal(befehl, env=umgebung or ohne_agenten())
        return subprocess.run(befehl, capture_output=True, text=True, stdin=subprocess.DEVNULL, env=umgebung or self.plist, timeout=300)

    def geprueft(self, ab, erlaubt_refused=()):
        """Die Zeilen seit `ab`: keine Lücke in der Auskunft, keine Weigerung wegen fehlender Identität oder fehlendem Startrecht."""
        eintraege = self.kette()[ab:]
        for eintrag in eintraege:
            self.assertEqual(eintrag["v"], 2, eintrag)
            self.assertEqual(nachweis.auskunft_luecken(eintrag), [], eintrag)
            self.assertIn(eintrag["art_akteur"], kern.ARTEN_AKTEUR)
            self.assertIn(eintrag["beleg"], kern.BELEGE)
            grund = str(eintrag["daten"].get("grund") or eintrag["daten"].get("regel") or "")
            self.assertFalse(grund.startswith(NIE), eintrag)
            if eintrag["ergebnis"] == "REFUSED":
                self.assertIn(eintrag["art"], erlaubt_refused, eintrag)
        self.assertTrue(kern.kette_pruefen()["ok"])
        return eintraege

    def je_art(self, eintraege, art):
        return [e for e in eintraege if e["art"] == art]

    def wer(self, eintrag):
        return eintrag["agent"], eintrag["art_akteur"], eintrag["fuer"], eintrag["beleg"], eintrag["wie"]["prozess"]

    @unittest.skipIf(os.name == "nt", "Pseudo-Terminal nur unter POSIX")
    def test_cli_mit_und_ohne_mensch(self):
        ab = len(self.kette())
        fertig = self.cli("stop")
        self.assertEqual(fertig.returncode, 0, fertig.stdout + fertig.stderr)
        fertig = self.cli("start", "--mensch", "gruender", terminal=True)
        self.assertEqual(fertig.returncode, 0, fertig.stdout + fertig.stderr)
        fertig = self.cli("stop", terminal=True)
        self.assertEqual(fertig.returncode, 0, fertig.stdout + fertig.stderr)
        self.cli("start", "--mensch", "gruender", terminal=True)
        eintraege = self.geprueft(ab)
        self.assertEqual([(e["art"], *self.wer(e), e["wie"]["befehl"]) for e in eintraege], [
            ("launcher.stoppen", "cli", "plattform", "", "umgebung", "cli", "stop"),
            ("launcher.oeffnen", "mensch:gruender", "mensch", "", "tty", "cli", "start"),
            ("launcher.stoppen", "mensch:terminal", "mensch", "", "tty", "cli", "stop"),
            ("launcher.oeffnen", "mensch:gruender", "mensch", "", "tty", "cli", "start")])

    @unittest.skipIf(os.name == "nt", "Pseudo-Terminal nur unter POSIX")
    def test_lauf_aus_terminal_und_aus_dem_stab(self):
        ab = len(self.kette())
        fertig = self.cli("lauf", "a1-autor-1", "--auftrag", "Tu das", terminal=True, umgebung=ohne_agenten(PATH=os.environ["PATH"]))
        self.assertEqual(fertig.returncode, 0, fertig.stdout + fertig.stderr)
        eintraege = self.geprueft(ab)
        run = self.je_art(eintraege, "launcher.lauf_angenommen")[0]["daten"]["run"]
        self.assertEqual([(e["art"], *self.wer(e)) for e in eintraege], [
            ("launcher.lauf_angenommen", "launcher", "plattform", "mensch:terminal", "tty", "launcher"),
            ("kern.sperre_nehmen", "launcher", "plattform", "mensch:terminal", "tty", "launcher"),
            ("launcher.lauf", "a1-autor-1", "agent", "mensch:terminal", "launcher", "launcher"),
            ("buchung.lauf_buchen", "launcher", "plattform", "mensch:terminal", "tty", "launcher"),
            ("kern.sperre_loesen", "launcher", "plattform", "mensch:terminal", "tty", "launcher")])
        self.assertEqual({(e["wie"]["lauf"], e["herkunft"], e["wie"]["befehl"]) for e in eintraege}, {(run, "terminal", "lauf")}, "der betroffene Lauf, nicht die Umgebung des Schreibers")
        self.assertEqual({e["run"] for e in eintraege}, {""})
        ab = len(self.kette())
        stab = {**self.plist, "COASE_AGENT": "stabs-agent", "COASE_RUN": "L-900", "COASE_INSTANZ": "I-900"}
        fertig = self.cli("lauf", "a1-autor-1", "--auftrag", "Tu das", umgebung=stab)
        self.assertEqual(fertig.returncode, 0, fertig.stdout + fertig.stderr)
        eintraege = self.geprueft(ab)
        self.assertEqual({(e["fuer"], e["herkunft"]) for e in eintraege}, {("stabs-agent", "lauf:L-900")})
        self.assertEqual(self.wer(self.je_art(eintraege, "launcher.lauf_angenommen")[0]), ("launcher", "plattform", "stabs-agent", "umgebung", "launcher"))
        ab = len(self.kette())
        fertig = self.cli("lauf", "a1-autor-1", "--auftrag", "Tu das", umgebung={**stab, "COASE_AGENT": "a1-autor-2"})
        self.assertIn("REFUSED start_nicht_erlaubt", fertig.stdout, "ein Agent ohne Startrecht startet weiter nichts")
        self.assertEqual([(e["art"], e["agent"], e["daten"]["grund"]) for e in self.kette()[ab:]], [("launcher.lauf", "a1-autor-2", "start_nicht_erlaubt")])
        # Budgetwarnung: über 80 % des Plans verbraucht. Auch sie schreibt der Launcher, für den Starter.
        import falsches_claude
        self.budget(1.0)
        self.claude.verhalten(json=dict(falsches_claude.ERFOLG, total_cost_usd=0.9, modelUsage={"claude-haiku-5-5": {"costUSD": 0.9}}))  # 0,83 EUR von 1 EUR
        self.assertEqual(self.cli("lauf", "a1-autor-1", "--auftrag", "Tu das", umgebung=stab).returncode, 0)
        self.claude.verhalten(json=dict(falsches_claude.ERFOLG, total_cost_usd=0.01, modelUsage={"claude-haiku-5-5": {"costUSD": 0.01}}))
        ab = len(self.kette())
        self.cli("lauf", "a1-autor-1", "--auftrag", "Tu das", umgebung=stab)
        warnung = self.je_art(self.geprueft(ab, erlaubt_refused=("launcher.lauf",)), "launcher.budget_warnung")
        self.assertEqual([self.wer(e) for e in warnung], [("launcher", "plattform", "stabs-agent", "umgebung", "launcher")])

    def _verwaist(self, run="L-77"):
        tot = subprocess.Popen([sys.executable, "-c", "pass"])
        tot.wait()
        kern.json_schreiben(kern.laufzeit() / "laeufe" / run / "prozess.json", {
            "run": run, "agent": "a1-autor-2", "instanz": "I-77", "modell": "claude-haiku-5-5", "gegenstand": "frei", "story": "", "kette": "", "topf": "betrieb", "einheit": "A",
            "org_version": "0.3.0", "start": kern.jetzt_iso(), "launcher_pid": tot.pid, "launcher_start": "alt", "max_usd": 0.5})

    def test_takt_als_kindprozess_wie_unter_launchd(self):
        """Ein Durchgang mit Lauf (Story bereit), Sitzung (Termin), verwaistem Lauf (Aufräumen) und einer Vormerkung. Kein Agent in der Umgebung, kein Terminal."""
        import rahmen
        with self.als(None):
            rahmen.festlegen("mensch:gruender")
        story = self.story_bereit()
        vorgemerkt, _ = self.story_gezogen(agent="a1-autor-2")
        kern.sperre_nehmen("a1-autor-2", vorgemerkt, "L-70")
        with self.als(None):
            self.assertEqual(self.ok(backlog.verwerfen_mensch("gruender", vorgemerkt, "Wird neu geplant, der Zuschnitt passt nicht mehr.", nach_lauf=True))["id"], "VV-1")
        kern.sperre_loesen("a1-autor-2", vorgemerkt)
        self.lauf_buchen("L-70", story=vorgemerkt)
        with self.als("a1-po"):
            termin = self.ok(bus.termin_anfragen(["a1-teamcoach", "a1-autor-1"], "Schnittstelle klären", runden=1))["id"]
        self._verwaist()
        self.claude.verhalten(result_je_agent={"a1-teamcoach": "Einverstanden.\nZUSTIMMUNG", "a1-autor-1": "Passt.\nZUSTIMMUNG"})
        ab = len(self.kette())
        fertig = self.cli("takt", umgebung={**self.plist, "XPC_SERVICE_NAME": "de.coaseai.firma.takt"})  # Nachprüfung 0.14.0, R4-4: wie unter launchd (Annahme: es setzt das Label, OFFEN.md r4-4)
        self.assertEqual(fertig.returncode, 0, fertig.stdout + fertig.stderr)
        daten = json.loads(fertig.stdout.split("\n", 1)[1])
        gestartet = {(g["art"], g["status"]) for g in daten["gestartet"]}
        self.assertIn(("sitzung", "DECIDED"), gestartet, daten)
        self.assertTrue({g["status"] for g in daten["gestartet"]} == {"DECIDED"} and len(daten["gestartet"]) >= 2, daten)
        self.assertEqual([v["status"] for v in daten["vormerkungen"]], ["ausgefuehrt"], daten)
        eintraege = self.geprueft(ab)
        arten = {e["art"] for e in eintraege}
        self.assertLessEqual({"launcher.lauf_verwaist", "backlog.verwerfen_mensch", "launcher.lauf_angenommen", "launcher.lauf", "buchung.lauf_buchen", "kern.sperre_nehmen",
                              "kern.sperre_loesen", "sitzung.status", "sitzung.beitrag", "sitzung.beendet", "takt.einmal"}, arten)
        self.assertNotIn("stabs-agent", {e["agent"] for e in eintraege}, "bis 0.13.0 stand all das unter dem Rückfall")
        self.assertEqual({e["art_akteur"] for e in eintraege if e["agent"] in kern.PLATTFORM_IDENTITAETEN}, {"plattform"})
        durchgang = {e["herkunft"] for e in eintraege}
        self.assertEqual(len(durchgang), 1, durchgang)
        self.assertRegex(durchgang.pop(), r"^takt:\d{8}T\d{6}Z-\d+:launchd$", "R4-4: der Aufrufer ohne Terminal hängt an der Kennung des Durchgangs")
        self.assertEqual(self.wer(self.je_art(eintraege, "launcher.lauf_verwaist")[0]), ("a1-autor-2", "agent", "takt", "launcher", "takt"))
        self.assertEqual(self.wer(self.je_art(eintraege, "backlog.verwerfen_mensch")[0]), ("takt", "plattform", "mensch:gruender", "umgebung", "takt"), "Takt für Gruender, nicht Gruender selbst")
        self.assertEqual(self.wer(self.je_art(eintraege, "takt.einmal")[0]), ("takt", "plattform", "", "umgebung", "takt"))
        angenommen = self.je_art(eintraege, "launcher.lauf_angenommen")
        self.assertEqual({self.wer(e) for e in angenommen}, {("launcher", "plattform", "takt", "umgebung", "launcher"), ("launcher", "plattform", "sitzung", "umgebung", "launcher")})
        self.assertEqual({self.wer(e)[1:] for e in self.je_art(eintraege, "launcher.lauf")}, {("agent", "takt", "launcher", "launcher"), ("agent", "sitzung", "launcher", "launcher")})
        self.assertEqual({self.wer(e) for e in self.je_art(eintraege, "sitzung.status")}, {("sitzung", "plattform", "", "umgebung", "sitzung")})
        self.assertEqual({self.wer(e)[1:] for e in self.je_art(eintraege, "sitzung.beitrag")}, {("agent", "sitzung", "launcher", "sitzung")})
        self.assertEqual({e["wie"]["sitzung"] for e in self.je_art(eintraege, "sitzung.beendet")}, {termin})
        self.assertEqual({e["wie"]["befehl"] for e in eintraege}, {"takt"})
        laeufe = {e["daten"]["run"] for e in angenommen}
        self.assertEqual({e["wie"]["lauf"] for e in eintraege if e["wie"]["prozess"] == "launcher"}, laeufe)
        self.assertIn(story, json.dumps([a["argv"] for a in self.claude.aufrufe()]))
        for aufruf in self.claude.aufrufe():
            self.assertNotEqual(aufruf["umgebung"].get("COASE_AGENT"), "stabs-agent")

    def test_takt_dauer_ohne_terminal(self):
        # S-663: `takt.dauer` ruft je Durchgang `tagesblatt.gruender_tag_melden`; ab 06:00 Europe/Berlin sendet er einmal je Kalendertag `info.gruender.tag`
        # (`bus.plattform_senden`). Dieser Test prüft die Wege des Takts, nicht die Tageszusammenfassung (die prüft tests/test_tageszusammenfassung.py).
        # Damit er nicht von der Uhrzeit abhängt, steht die Zusammenfassung des heutigen Berliner Tages schon vor `ab`: Der Schritt findet sie und sendet nichts.
        # Wechselt der Berliner Tag bis zum Kindprozess, ist es dort vor 06:00, und der Schritt sendet ebenfalls nichts.
        tag = kern.jetzt().astimezone(ZoneInfo(tagesblatt.TAG_ZEITZONE)).date().isoformat()
        with kern.im_kontext(kern.plattform_kontext("takt")), kern.transaktion() as db:
            bus.plattform_senden(db, "plattform", "gruender", bus.TAGESZUSAMMENFASSUNG, tagesblatt.TAG_VORGANG + tag, tagesblatt.TAG_KEINE)
        ab = len(self.kette())
        code = ("import sys; sys.path.insert(0, sys.argv[1]); import kern, takt; kern.einstieg('cli', 'takt'); "
                "print(takt.dauer(pause_s=0, durchgaenge=2)['status'])")
        fertig = subprocess.run([sys.executable, "-c", code, str(PLATTFORMEN_ORDNER)], capture_output=True, text=True, stdin=subprocess.DEVNULL, env=self.plist, timeout=120)
        self.assertEqual(fertig.stdout.strip().splitlines()[-1], "DECIDED", fertig.stdout + fertig.stderr)
        eintraege = self.geprueft(ab)
        self.assertEqual([(e["art"], *self.wer(e)) for e in eintraege],
                         [("takt.dauer_beginn", "takt", "plattform", "", "umgebung", "cli"),
                          *[("kern.sperre_nehmen", "takt", "plattform", "", "umgebung", "takt"), ("kern.sperre_loesen", "takt", "plattform", "", "umgebung", "takt")] * 2,
                          ("takt.dauer_ende", "takt", "plattform", "", "umgebung", "cli")])

    def test_jede_arbeitsart_des_takts_laeuft_im_kontext_takt(self):
        """Der Pool des Takts: Jede Arbeitsart aus `_starten` läuft in einem Thread und hat dort den Kontext des Durchgangs. Ohne Agenten in der Umgebung, ohne Naht."""
        gesehen = {}

        def sonde(name):
            def aufruf(*_, **__):
                k = kern.kontext()
                eintrag = kern.nachweis("probe.takt", {"art": name}, akteur="takt")
                gesehen[name] = (k["agent"], k["art_akteur"], eintrag["herkunft"], eintrag["agent"], threading.current_thread() is threading.main_thread())
                return {"status": "DECIDED", "id": name, "grund": None, "daten": {"is_error": False}}
            return aufruf

        arten = ("sitzung", "prueflauf", "integration", "einarbeiten", "zustimmungslauf", "messlauf", "eingang")
        arbeit = [{"art": art, "agent": "a1-autor-1", "gegenstand": f"G-{i}", "auftrag": "x", "story": "", "kette": "", "lauf": "ZL-1", "messlauf": "ML-1", "zustand": f"z{i}", "team": "A1", "einheit": "A",
                   "verb": "", "runde": 0} for i, art in enumerate(arten)]
        with contextlib.ExitStack() as stapel:
            stapel.enter_context(mock.patch.dict(os.environ, {k: v for k, v in os.environ.items() if k not in ("COASE_AGENT", "COASE_RUN", "COASE_INSTANZ")}, clear=True))
            stapel.enter_context(kern.im_kontext(kern.plattform_kontext("cli")))
            for ziel, name in ((sitzung, "durchfuehren"), (takt.prueflauf, "ausfuehren"), (takt.zustimmung, "testlauf"), (takt.messlauf, "ausfuehren"), (launcher, "lauf")):
                stapel.enter_context(mock.patch.object(ziel, name, sonde(f"{ziel.__name__}.{name}")))
            stapel.enter_context(mock.patch.object(takt, "_integration_zurueck", sonde("takt._integration_zurueck")))
            stapel.enter_context(mock.patch.object(takt, "_einarbeiten", sonde("takt._einarbeiten")))
            stapel.enter_context(mock.patch.object(takt, "faellige_arbeit", return_value=(arbeit, [])))
            stapel.enter_context(mock.patch.object(takt, "_hindernis", return_value=None))
            stapel.enter_context(mock.patch.object(takt, "_wirkung_pruefen", return_value=None))
            stapel.enter_context(mock.patch.object(takt, "_gelaufen", return_value=None))
            daten = self.ok(takt.einmal(max_parallel=3))
        self.assertEqual(len(daten["gestartet"]), len(arten), daten)
        self.assertEqual(set(gesehen), {"sitzung.durchfuehren", "prueflauf.ausfuehren", "zustimmung.testlauf", "messlauf.ausfuehren", "launcher.lauf", "takt._integration_zurueck", "takt._einarbeiten"})
        for name, (agent, art, herkunft, akteur, hauptthread) in gesehen.items():
            self.assertEqual((agent, art, akteur), ("takt", "plattform", "takt"), name)
            self.assertTrue(herkunft.startswith("takt:"), name)
        self.assertFalse(all(g[4] for n, g in gesehen.items() if n != "takt._einarbeiten"), "die Läufe des Pools laufen in eigenen Threads")
        self.assertEqual(len({g[2] for g in gesehen.values()}), 1, "ein Durchgang, eine Kennung")
        self.geprueft(0, erlaubt_refused=())

    def test_sitzung_ueber_die_cli(self):
        with self.als("a1-po"):
            termin = self.ok(bus.termin_anfragen(["a1-teamcoach", "a1-autor-1"], "Schnittstelle klären", runden=1))["id"]
        self.claude.verhalten(result_je_agent={"a1-teamcoach": "Ja.\nZUSTIMMUNG", "a1-autor-1": "Ja.\nZUSTIMMUNG"})
        ab = len(self.kette())
        fertig = self.cli("sitzung", termin)
        self.assertEqual(fertig.returncode, 0, fertig.stdout + fertig.stderr)
        eintraege = self.geprueft(ab)
        self.assertEqual({self.wer(e) for e in self.je_art(eintraege, "launcher.lauf_angenommen")}, {("launcher", "plattform", "sitzung", "umgebung", "launcher")})
        self.assertEqual({e["herkunft"] for e in eintraege}, {"ohne_terminal"}, "R4-4: ohne Terminal und ohne launchd steht der Aufrufer so in `herkunft`")
        ab = len(self.kette())
        with self.als("a1-po"):
            zweiter = self.ok(bus.termin_anfragen(["a1-teamcoach", "a1-autor-1"], "Noch eine", runden=1))["id"]
        fertig = self.cli("sitzung", zweiter, umgebung={**self.plist, "COASE_AGENT": "a1-autor-2", "COASE_RUN": "L-901"})
        self.assertEqual(fertig.returncode, 0, fertig.stdout + fertig.stderr)
        verweigert = [e for e in self.kette()[ab:] if e["art"] == "launcher.lauf"]
        self.assertEqual({(e["ergebnis"], e["daten"]["grund"], e["agent"], e["fuer"]) for e in verweigert}, {("REFUSED", "start_nicht_erlaubt", "sitzung", "a1-autor-2")},
                         "die Sitzung leiht einem Agenten ohne Startrecht keines")

    def test_guard_subagent_und_mcp_im_lauf(self):
        ab = len(self.kette())
        with self.als("a1-autor-1"):
            code, _, fehler = guard.ausfuehren(json.dumps({"tool_name": "Bash", "tool_input": {"command": "./firma freigabe erteilen A-1 --mensch gruender"}, "cwd": str(self.home)}))
            self.assertEqual(code, 2, fehler)
            self.assertEqual(guard.ausfuehren(json.dumps({"tool_name": "Read", "tool_input": {"file_path": str(self.home / "CLAUDE.md")}, "cwd": str(self.home)}))[0], 0)
            sperre = self.kette()[-1]
            self.assertEqual((sperre["art"], *self.wer(sperre), sperre["wie"]["befehl"]), ("guard.sperre", "a1-autor-1", "agent", "", "umgebung", "hook", "PreToolUse"))
            werkzeuge = {f.werkzeug["name"]: f for f in freigabe.WERKZEUGE}
            argumente = {"art": "aktion", "was": "Etwas tun", "warum": "Warum", "risiko": "R1", "rollback": "Zurück", "nachweis": "Beleg"}
            anfrage = {"jsonrpc": "2.0", "id": 41, "method": "tools/call", "params": {"name": "freigabe_anfragen", "arguments": argumente, "_meta": aufruf_anmelden("freigabe", "freigabe_anfragen")}}
            kern.einstieg("mcp", "freigabe")
            antwort = mcp_stdio.verarbeiten("freigabe", werkzeuge, anfrage)["result"]
            self.assertFalse(antwort["isError"], antwort)
            geschrieben = self.kette()[-1]
            self.assertEqual((geschrieben["art"], *self.wer(geschrieben), geschrieben["wie"]["werkzeug"]),
                             ("freigabe.freigabe_anfragen", "a1-autor-1", "agent", "", "umgebung", "mcp", "freigabe_anfragen"))
            self.assertNotIn("befehl", geschrieben["wie"])
            self.assertEqual(geschrieben["wie"]["aufruf"], anfrage["params"]["_meta"]["claudecode/toolUseId"], "K3: die tool_use_id aus dem Hook, nicht mehr Server plus Anfrage")
            anzahl = len(self.kette())
            lesend = {"jsonrpc": "2.0", "id": 42, "method": "tools/call", "params": {"name": "freigaben_liste", "arguments": {}, "_meta": aufruf_anmelden("freigabe", "freigaben_liste")}}
            self.assertFalse(mcp_stdio.verarbeiten("freigabe", werkzeuge, lesend)["result"]["isError"])
            falsch = {"jsonrpc": "2.0", "id": 43, "method": "tools/call", "params": {"name": "freigabe_anfragen", "arguments": {"art": 1}, "_meta": aufruf_anmelden("freigabe", "freigabe_anfragen")}}
            self.assertTrue(mcp_stdio.verarbeiten("freigabe", werkzeuge, falsch)["result"]["isError"])
            self.assertEqual(len(self.kette()), anzahl, "lesend und Parameterfehler ohne Eintrag in der Kette: Das sind Detaildaten (K3, test_detail)")
        self.geprueft(ab, erlaubt_refused=("guard.sperre",))

    def test_subagent_start_im_lauf(self):
        kern.json_schreiben(kern.laufzeit() / "laeufe" / "L-5" / "prozess.json", {"run": "L-5", "agent": "a1-autor-1", "launcher_pid": os.getpid(),
                                                                                   "launcher_start_genau": launcher.prozess_start(os.getpid())})  # R1-2, U17d: der Test ist der Launcher
        ab = len(self.kette())
        fertig = subprocess.run([sys.executable, str(PLATTFORMEN_ORDNER / "subagent_start.py")], input=json.dumps({"agent_type": "Explore", "agent_id": "s1"}), capture_output=True,
                                text=True, encoding="utf-8", env={**self.plist, "COASE_AGENT": "a1-autor-1", "COASE_RUN": "L-5", "COASE_INSTANZ": "I-5"})
        self.assertEqual(fertig.returncode, 0, fertig.stderr)
        eintrag = self.geprueft(ab)[0]
        self.assertEqual((eintrag["art"], *self.wer(eintrag), eintrag["herkunft"], eintrag["wie"]["befehl"], eintrag["wie"]["lauf"], eintrag["teil"]),
                         ("guard.subagent_start", "a1-autor-1", "subagent", "", "launcher", "hook", "lauf:L-5", "SubagentStart", "L-5", "Explore:s1"))  # K3: Teil-Identität

    def test_subagent_start_im_selben_prozess(self):
        """Derselbe Hook ohne Kindprozess, damit die Abdeckung der Aufrufstellen (`test_zz_abdeckung_k`) ihn sieht."""
        import subagent_start
        ab = len(self.kette())
        with self.als("a1-autor-1"), mock.patch.object(sys, "stdin", io.StringIO(json.dumps({"agent_type": "Plan", "agent_id": "s2"}))), \
                contextlib.redirect_stdout(io.StringIO()) as ausgabe:
            self.assertEqual(subagent_start.main(), 0)
        self.assertIn("SubagentStart", ausgabe.getvalue())
        eintrag = self.geprueft(ab)[0]
        self.assertEqual((eintrag["art"], *self.wer(eintrag), eintrag["wie"]["befehl"], eintrag["daten"]), ("guard.subagent_start", "a1-autor-1", "subagent", "", "umgebung", "hook", "SubagentStart", {"typ": "Plan", "subagent": "s2"}))  # K3
        self.assertEqual(eintrag["teil"], "Plan:s2")

    def test_interaktive_sitzung(self):
        self.claude.verhalten(ausgabe="")
        ab = len(self.kette())
        with self.als(None):
            self.ok(launcher.interaktiv("unternehmensarchitekt", "gruender"))
        aufruf = self.claude.aufrufe()[-1]
        sitzung_id = aufruf["argv"][aufruf["argv"].index("--session-id") + 1]
        self.assertEqual((aufruf["umgebung"]["COASE_AGENT"], aufruf["umgebung"]["COASE_SITZUNG"]), ("unternehmensarchitekt", sitzung_id))
        self.assertNotIn("COASE_RUN", aufruf["umgebung"])
        self.assertEqual(list((kern.laufzeit() / "sitzungen_aktiv").glob("*.json")), [], "der Launcher räumt seine Marke ab")
        eintraege = self.geprueft(ab, erlaubt_refused=("launcher.interaktiv_ungebucht",))
        self.assertEqual([(e["art"], *self.wer(e), e["wie"]["sitzung"]) for e in eintraege], [
            ("launcher.interaktiv", "mensch:gruender", "mensch", "", "tty", "cli", sitzung_id),
            ("launcher.interaktiv_ungebucht", "launcher", "plattform", "mensch:gruender", "tty", "launcher", sitzung_id)])
        kern.json_schreiben(kern.laufzeit() / "sitzungen_aktiv" / f"{sitzung_id}.json", {"agent": "unternehmensarchitekt", "sitzung": sitzung_id, "launcher_pid": os.getpid(),
                                                                                         "launcher_start_genau": launcher.prozess_start(os.getpid())})  # R1-2, U17d: der Test ist der Launcher
        with self.als_sitzung("unternehmensarchitekt"), mock.patch.dict(os.environ, {"COASE_SITZUNG": sitzung_id}):
            in_sitzung = kern.nachweis("probe.sitzung")
        self.assertEqual((*self.wer(in_sitzung)[:4], in_sitzung["herkunft"], in_sitzung["wie"]["sitzung"]),
                         ("unternehmensarchitekt", "agent", "", "launcher", f"sitzung:{sitzung_id}", sitzung_id), "jeder Eintrag der Sitzung trägt ihre Kennung")


class U7bbWegeUnterLinux(WegeMatrix):
    """U7bb (Festlegung 7, Befund der Messung an 48d31e46 auf MR1/MR2): die drei Wege von `WegeMatrix`, die claude in einem echten Kindprozess starten,
    noch einmal unter der Betriebsart linux, auf jedem Prüfrechner. Der Kindprozess ersetzt nur die Weiche und die Boot-ID (`BETRIEBSART`); Eintrag,
    machine-id, bwrap, socat und `claude --version` prüft die echte Startprobe wie im Betrieb (`agentensandbox_eintragen`, `probe_befehl`). Die übrigen
    Tests von `WegeMatrix` laufen hier nicht ein zweites Mal. Am alten Stand rot: Im Kindprozess unter linux verweigerte die Probe den Start
    (`agentensandbox_fehlt`, `probe: kein_eintrag`), und `agentensandbox_pruefen` kannte die Nähte `maschinen_id` und `suchen` nicht."""

    BETRIEBSART = "linux"

    def test_s7_lauf_aus_terminal_und_aus_dem_stab_unter_linux(self):
        WegeMatrix.test_lauf_aus_terminal_und_aus_dem_stab(self)
        self.assertGreater(len(self.claude.aufrufe()), 0, "claude startete im Kindprozess unter linux")

    def test_s7_takt_als_kindprozess_unter_linux(self):
        WegeMatrix.test_takt_als_kindprozess_wie_unter_launchd(self)

    def test_s7_sitzung_ueber_die_cli_unter_linux(self):
        WegeMatrix.test_sitzung_ueber_die_cli(self)

    def test_s7_negativ_ohne_eintrag_startet_der_kindprozess_nicht(self):
        """Gegenprobe: Ohne die Zeile im Modell verweigert die echte Probe im Kindprozess unter linux den Start mit `agentensandbox_fehlt` und
        `probe: kein_eintrag`; claude startet nicht. So ist belegt, dass die Probe dort wirklich läuft und nicht abgeschaltet ist."""
        m = json.loads(kern.modell_pfad().read_text(encoding="utf-8"))
        m["platforms"]["agentensandbox"] = []
        kern.modell_pfad().write_text(json.dumps(m), encoding="utf-8")
        stab = {**self.plist, "COASE_AGENT": "stabs-agent", "COASE_RUN": "L-900", "COASE_INSTANZ": "I-900"}
        fertig = self.cli("lauf", "a1-autor-1", "--auftrag", "Tu das", umgebung=stab)
        self.assertNotEqual(fertig.returncode, 0, fertig.stdout + fertig.stderr)
        self.assertIn("REFUSED agentensandbox_fehlt", fertig.stdout, fertig.stdout + fertig.stderr)
        self.assertIn("kein_eintrag", fertig.stdout, fertig.stdout + fertig.stderr)
        self.assertEqual(self.claude.aufrufe(), [], "claude startete nicht")


for _name in [n for n in dir(WegeMatrix) if n.startswith("test_")]:
    setattr(U7bbWegeUnterLinux, _name, None)  # nur die Tests oben; ohne Aufruf zählt der Lader sie nicht
del _name


class WegeSicherung(test_sicherung.SicherungTest):
    """Teil 1, Wege Sicherung und Update. Das Erzeugen selbst prüft `bootstrap/tests/test_erzeugen.py` (eigene Suite)."""

    erzeugen_anlegen = test_sicherung.Update.erzeugen_anlegen

    def test_sichern_pruefen_und_update(self):
        with kern.transaktion() as db:  # eine Kette von vor 0.14.0: ohne die Zeile aus setUp, ohne Merker
            kern.nachweis_pfad().unlink()
            db.execute("DELETE FROM nachweis_kopf")
            db.execute("DELETE FROM zaehler WHERE name = ?", (kern.GRENZE_ART,))
            kern._GRENZE_BEKANNT.clear()
            alte_zeile(db)
            alte_zeile(db, "sicherung.sichern", "sicherung")
        with self.als(None):
            archiv = self.ok(sicherung.sichern())
            self.assertEqual(self.ok(sicherung.archiv_pruefen(str(self.home / archiv["archiv"])))["eintraege"], 2, "ein Archiv nur mit alten Zeilen prüft mit dem neuen Code")
            commit = self.erzeugen_anlegen("import sys, pathlib\npathlib.Path(sys.argv[1], 'erzeugt.txt').write_text('ja')\n")
            self.assertEqual(self.ok(sicherung.update())["neu"], commit)
        kette = self.kette()
        self.assertEqual([(e["art"], e.get("v")) for e in kette], [("alt.eintrag", None), ("sicherung.sichern", None), (kern.GRENZE_ART, 2), ("sicherung.sichern", 2),
                                                               ("sicherung.archiv_pruefen", 2), ("sicherung.update", 2)])
        self.assertEqual([(e["agent"], e["art_akteur"], e["fuer"], e["beleg"], e["wie"]["prozess"]) for e in kette[3:]],
                         [("sicherung", "plattform", "", "umgebung", "cli"), ("sicherung", "plattform", "", "umgebung", "cli"), ("mensch:gruender", "mensch", "", "tty", "cli")])
        self.assertEqual(nachweis.unbekannt_ab_grenze(), [])
        self.assertTrue(kern.kette_pruefen()["ok"])


class Planungsfolgen(FirmaTest):
    """L2 des Inventars: Folgen eines Menschenwegs in der Planung standen bis 0.13.0 unter dem Rückfall, neben `mensch:gruender` in derselben Transaktion."""

    def test_letztes_ziel_im_impuls_entfernt_die_planung_ist_verworfen(self):
        import planung
        self.ziel_bereit()
        kennung = self.planung_offen()
        with self.als(None):
            self.ok(planung.impuls_mensch("gruender", kennung, "Die Ziele passen so nicht mehr zusammen."))
            with kern.lesen() as db:
                ziele = planung._ziele(db, kennung)
            ab = len(self.kette())
            for ziel in ziele:
                self.ok(planung.entfernen_mensch("gruender", kennung, ziel))
        eintraege = self.kette()[ab:]
        self.assertEqual([e["art"] for e in eintraege][-2:], ["planung.verworfen", "planung.entfernen"])
        self.assertEqual({(e["agent"], e["art_akteur"], e["beleg"]) for e in eintraege}, {("mensch:gruender", "mensch", "tty")}, "die Folge steht unter dem, der sie ausgelöst hat")
        self.assertEqual([nachweis.auskunft_luecken(e) for e in eintraege], [[]] * len(eintraege))


class Auskunft(FirmaTest):
    def test_fuenf_fragen(self):
        with self.als(None), kern.im_kontext(kern.plattform_kontext("takt", herkunft="takt:t-1", lauf="L-3")):
            eintrag = kern.nachweis("launcher.lauf", {"run": "L-3", "agent": "a1-autor-1"}, akteur="a1-autor-1")
        antwort = nachweis.auskunft(eintrag)
        self.assertEqual(antwort["wer"], {"identitaet": "a1-autor-1", "art_akteur": "agent"})
        self.assertEqual(antwort["fuer_wen"], {"identitaet": "takt", "eigenes_mandat": False, "herkunft": "takt:t-1"})
        self.assertEqual(antwort["was"], {"art": "launcher.lauf", "ergebnis": "DECIDED", "gegenstand": "L-3"})
        self.assertEqual(antwort["wann"], eintrag["ts"])
        self.assertEqual(antwort["wie"], {"prozess": "takt", "beleg": "launcher", "aufruf": eintrag["wie"]["aufruf"], "befehl": "launcher.lauf", "lauf": "L-3"})
        self.assertEqual((antwort["seq"], antwort["fassung"]), (eintrag["seq"], 2))
        eigen = nachweis.auskunft(kern.nachweis("probe.eigen"))
        self.assertEqual(eigen["fuer_wen"], {"identitaet": "stabs-agent", "eigenes_mandat": True, "herkunft": "lauf:run-test"})
        self.assertEqual(nachweis.auskunft_luecken({**eintrag, "beleg": "", "fuer": ""}), ["wie.beleg"])
        self.assertEqual(nachweis.auskunft_luecken({**eintrag, "wie": {}}), ["wie.prozess", "wie.aufruf", "wie.befehl"])


class Statisch(unittest.TestCase):
    """Teil 3: AST über `plattformen/` und `bootstrap/` (ohne Tests). Der Rückfall auf den Stab kann nicht still wiederkommen."""

    # Empfänger einer Nachricht, kein Akteur: Wer keinen E-PO hat, wendet sich an den Stab.
    EMPFAENGER = {("aussen.py", "_empfaenger"), ("takt.py", "_aussen_erinnern"), ("takt.py", "_melden"),
                  ("werkstatt.py", "_liegen_lassen"),  # S-654: Meldung über einen stehen gebliebenen Arbeitsbaum, wenn das Team keinen T-PO hat
                  ("backlog.py", "_nacharbeit_melden")}  # S-443: Meldung einer Nacharbeit, wenn die Einheit keinen nutzbaren E-PO hat; Absender bleibt, wer den Einwand erhoben hat

    @classmethod
    def setUpClass(cls):
        cls.dateien = sorted(PLATTFORMEN_ORDNER.glob("*.py")) + sorted((REPO / "bootstrap").glob("*.py"))
        cls.baeume = {d: ast.parse(d.read_text(encoding="utf-8")) for d in cls.dateien if not d.name.startswith("test_")}

    def funktionen(self, baum):
        for knoten in ast.walk(baum):
            if isinstance(knoten, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
                yield knoten

    def test_kein_literal_stabs_agent_als_standardwert(self):
        treffer = []
        for datei, baum in self.baeume.items():
            for f in self.funktionen(baum):
                for wert in [*f.args.defaults, *f.args.kw_defaults]:
                    if isinstance(wert, ast.Constant) and wert.value == "stabs-agent":
                        treffer.append(f"{datei.name}:{wert.lineno} Standardwert eines Parameters")
            for knoten in ast.walk(baum):
                if isinstance(knoten, ast.Call) and isinstance(knoten.func, ast.Attribute) and knoten.func.attr in ("get", "setdefault", "pop") and len(knoten.args) == 2 \
                        and isinstance(knoten.args[1], ast.Constant) and knoten.args[1].value == "stabs-agent":
                    treffer.append(f"{datei.name}:{knoten.lineno} Standardwert von {knoten.func.attr}")
                if isinstance(knoten, ast.Dict):
                    for schluessel, wert in zip(knoten.keys, knoten.values):
                        if isinstance(schluessel, ast.Constant) and schluessel.value == "COASE_AGENT" and isinstance(wert, ast.Constant) and "stabs-agent" in str(wert.value):
                            treffer.append(f"{datei.name}:{knoten.lineno} COASE_AGENT fest auf den Stab")
        for datei, baum in self.baeume.items():
            for f in [k for k in ast.walk(baum) if isinstance(k, (ast.FunctionDef, ast.AsyncFunctionDef))]:
                for knoten in ast.walk(f):
                    letzter = knoten.values[-1] if isinstance(knoten, ast.BoolOp) and isinstance(knoten.op, ast.Or) else knoten.orelse if isinstance(knoten, ast.IfExp) else None
                    if isinstance(letzter, ast.Constant) and letzter.value == "stabs-agent" and (datei.name, f.name) not in self.EMPFAENGER:
                        treffer.append(f"{datei.name}:{knoten.lineno} `… or \"stabs-agent\"` in {f.name}")
        self.assertEqual(treffer, [])
        quelle = (PLATTFORMEN_ORDNER / "kern.py").read_text(encoding="utf-8")
        self.assertNotIn("settings.json", quelle, "keine zweite Quelle der Identität")

    def test_coase_agent_wird_nur_an_einer_stelle_gelesen(self):
        """Lesen heißt: `os.environ.get("COASE_AGENT")`, `os.environ["COASE_AGENT"]` oder `os.getenv`. Setzen für einen Kindprozess (ein Dict mit dem Schlüssel) ist kein Lesen.
        Ausnahme mit Grund: `statuszeile.py` zeigt den Namen nur an, läuft ohne Import der Plattform und schreibt nie in die Kette."""
        gelesen = []
        for datei, baum in self.baeume.items():
            for f in [k for k in ast.walk(baum) if isinstance(k, (ast.FunctionDef, ast.AsyncFunctionDef))]:
                for knoten in ast.walk(f):
                    text = ""
                    if isinstance(knoten, ast.Call) and knoten.args and isinstance(knoten.args[0], ast.Constant) and knoten.args[0].value == "COASE_AGENT":
                        text = ast.unparse(knoten.func)
                    if isinstance(knoten, ast.Subscript) and isinstance(knoten.slice, ast.Constant) and knoten.slice.value == "COASE_AGENT" and isinstance(knoten.ctx, ast.Load):
                        text = ast.unparse(knoten.value)
                    if text in ("os.environ.get", "os.getenv", "os.environ", "environ.get", "getenv", "environ"):
                        gelesen.append((datei.name, f.name))
        self.assertEqual(sorted(set(gelesen)), [("kern.py", "agent_umgebung_roh"), ("statuszeile.py", "main")])

    def test_erzeugte_dateien_ohne_standardwert_fuer_die_identitaet(self):
        muster = re.compile(r"\$\{COASE_AGENT:-")
        for datei in [*self.dateien, *sorted((REPO / "bootstrap" / "vorlagen").rglob("*"))]:
            if datei.is_file() and not datei.name.startswith("test_"):
                self.assertIsNone(muster.search(datei.read_text(encoding="utf-8", errors="replace")), datei.name)
        sys.path.insert(0, str(REPO / "bootstrap"))
        try:
            import erzeugen
        except ImportError:
            self.skipTest("PyYAML fehlt")
        finally:
            sys.path.remove(str(REPO / "bootstrap"))
        gesamt = json.dumps(erzeugen.mcp_gesamt("python3", Path("firma")))
        self.assertIsNone(muster.search(gesamt))
        self.assertEqual({s["env"]["COASE_AGENT"] for s in json.loads(gesamt)["mcpServers"].values()}, {"${COASE_AGENT}"})
        self.assertNotIn("COASE_AGENT", erzeugen.einstellungen("python3", Path("firma"))["env"])

    def test_testnaht_nur_im_prozess(self):
        """Die Naht ist eine contextvar in `kern`. Nur `tests/` setzt sie; der Kern liest sie an genau einer Stelle, und dort entscheidet keine Umgebungsvariable und
        kein Schalter über sie."""
        for datei, baum in self.baeume.items():
            namen = [k for k in ast.walk(baum) if (isinstance(k, ast.Name) and k.id == "_TESTNAHT") or (isinstance(k, ast.Attribute) and k.attr == "_TESTNAHT")]
            if datei.name != "kern.py":
                self.assertEqual(namen, [], f"{datei.name} fasst die Testnaht an")
                continue
            self.assertEqual(len(namen), 2, "eine Zuweisung, eine Lesestelle")
            leser = [f for f in ast.walk(baum) if isinstance(f, ast.FunctionDef) and any(isinstance(k, ast.Name) and k.id == "_TESTNAHT" for k in ast.walk(f))]
            self.assertEqual([f.name for f in leser], ["terminal_fehlt"])
            rumpf = ast.unparse(leser[0])
            self.assertIn("_TESTNAHT.get()", rumpf)
            self.assertNotIn("_TESTNAHT.set", ast.unparse(baum))
            zuweisung = [k for k in baum.body if isinstance(k, ast.Assign) and any(isinstance(z, ast.Name) and z.id == "_TESTNAHT" for z in k.targets)]
            self.assertEqual(ast.unparse(zuweisung[0].value), "contextvars.ContextVar('coase_testnaht', default=None)")
        for datei, baum in self.baeume.items():
            for knoten in ast.walk(baum):
                if isinstance(knoten, ast.Constant) and isinstance(knoten.value, str) and re.fullmatch(r"COASE_[A-Z_]*(TEST|NAHT|TERMINAL|TTY|MENSCH)[A-Z_]*", knoten.value):
                    self.fail(f"{datei.name}:{knoten.lineno} Umgebungsvariable {knoten.value}: Die Naht läuft nie über die Umgebung")

    def test_threads_nur_mit_getragenem_kontext(self):
        """Ein neuer Thread hat keinen Kontext. Wer einen Pool füttert, trägt den Kontext mit `kern.kontext_tragen`; der Herzschlag des Dauerlaufs schreibt nie in die Kette."""
        for datei, baum in self.baeume.items():
            for knoten in ast.walk(baum):
                if isinstance(knoten, ast.Call) and isinstance(knoten.func, ast.Attribute) and knoten.func.attr in ("map", "submit") and "pool" in ast.unparse(knoten.func.value):
                    self.assertTrue(ast.unparse(knoten.args[0]).startswith("kern.kontext_tragen("), f"{datei.name}:{knoten.lineno}")
        herzschlag = next(f for f in ast.walk(self.baeume[PLATTFORMEN_ORDNER / "takt.py"]) if isinstance(f, ast.FunctionDef) and f.name == "_herzschlag_schreiben")
        self.assertNotIn("nachweis", ast.unparse(herzschlag))


if __name__ == "__main__":
    unittest.main()
