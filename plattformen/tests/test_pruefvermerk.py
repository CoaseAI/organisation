"""S-666 (E7-f2): Prüfvermerk des Stabs als Nachweis der Art `pruefvermerk` (`./firma pruefvermerk buchen`). Verlangt wird er noch nirgends.

Je Teilaussage von k1: (a) `Buchen`, (b) `Pflichtfelder`, (c) `NurStab` und `Guard`, (d) `EndeZuEnde`."""
import json
import os
import shutil
import stat
import sys
from contextlib import contextmanager
from unittest import mock

from hilfe import PLATTFORMEN_ORDNER, FirmaTest
from test_architektweg import WegTest
from test_launcher import LauferTest

import kern
import launcher
import nachweis

VERMERK = {"handlung": "einspielen", "gegenstand": "A-12", "urteil": "einverstanden", "grund": "Stand geprüft, Prüfläufe grün."}
ARGUMENTE = ["pruefvermerk", "buchen", "--handlung", VERMERK["handlung"], "--gegenstand", VERMERK["gegenstand"], "--urteil", VERMERK["urteil"],
             "--grund", VERMERK["grund"]]


class VermerkTest(FirmaTest):
    @contextmanager
    def im_lauf(self, agent="stabs-agent", run="L-77"):
        """Ein Lauf, wie der Launcher ihn führt: `prozess.json` für den Agenten mit einer PID aus der Elternkette (der Testprozess selbst) und, seit U17d,
        ihrer Startzeit (`launcher_start_genau`, wie `launcher.lauf` sie schreibt)."""
        kern._VOM_LAUNCHER.clear()
        datei = kern.laufzeit() / "laeufe" / run / "prozess.json"
        datei.parent.mkdir(parents=True, exist_ok=True)
        kern.json_schreiben(datei, {"run": run, "agent": agent, "launcher_pid": os.getpid(), "launcher_start_genau": launcher.prozess_start(os.getpid())})
        try:
            with mock.patch.dict(os.environ, {"COASE_AGENT": agent, "COASE_RUN": run}), kern.im_kontext(None):
                yield
        finally:
            datei.unlink()
            kern._VOM_LAUNCHER.clear()

    def buchen(self, **anders):
        return nachweis.pruefvermerk_buchen(**{**VERMERK, **anders})

    def vermerke(self):
        return [e for e in self.kette() if e["art"] == "pruefvermerk"]


class Buchen(VermerkTest):
    def pruefe_nachweis(self, antwort, herkunft):
        daten = self.ok(antwort)
        self.assertRegex(daten["id"], r"^PV-\d+$")
        self.assertEqual(antwort["id"], daten["id"])
        [eintrag] = self.vermerke()
        self.assertEqual(eintrag["daten"], {"id": daten["id"], **VERMERK})
        self.assertEqual((eintrag["ergebnis"], eintrag["agent"], eintrag["art_akteur"], eintrag["beleg"], eintrag["herkunft"]),
                         ("DECIDED", "stabs-agent", "agent", "launcher", herkunft))
        self.assertEqual(nachweis.auskunft_luecken(eintrag), [])
        self.assertTrue(kern.kette_pruefen())

    def test_stab_im_lauf_bucht_nachweis_mit_vier_feldern(self):
        with self.im_lauf():
            self.pruefe_nachweis(self.buchen(), "lauf:L-77")

    def test_stab_in_der_sitzung_bucht(self):
        datei = kern.laufzeit() / "sitzungen_aktiv" / "s-1.json"
        datei.parent.mkdir(parents=True, exist_ok=True)
        kern.json_schreiben(datei, {"agent": "stabs-agent", "sitzung": "s-1", "launcher_pid": os.getpid(), "launcher_start_genau": launcher.prozess_start(os.getpid())})
        with self.als_sitzung("stabs-agent"), mock.patch.dict(os.environ, {"COASE_SITZUNG": "s-1"}), kern.im_kontext(None):
            self.pruefe_nachweis(self.buchen(), "sitzung:s-1")

    def test_urteil_einwand_und_eigene_kennung_je_vermerk(self):
        with self.im_lauf():
            erste = self.ok(self.buchen())["id"]
            zweite = self.ok(self.buchen(urteil="einwand"))["id"]
        self.assertNotEqual(erste, zweite)
        self.assertEqual([e["daten"]["urteil"] for e in self.vermerke()], ["einverstanden", "einwand"])


class Pflichtfelder(VermerkTest):
    def fehlt(self, feld):
        with self.im_lauf():
            for leer in ("", "   "):
                with self.subTest(leer=leer):
                    antwort = self.nein(self.buchen(**{feld: leer}), f"pflichtfeld_leer:{feld}")
                    self.assertEqual(antwort["grund"], f"pflichtfeld_leer:{feld}")
        self.assertEqual(self.vermerke(), [])

    def test_ohne_handlung(self):
        self.fehlt("handlung")

    def test_ohne_gegenstand(self):
        self.fehlt("gegenstand")

    def test_ohne_urteil(self):
        self.fehlt("urteil")

    def test_ohne_grund(self):
        self.fehlt("grund")

    def test_urteil_unbekannt(self):
        with self.im_lauf():
            for urteil in ("ja", "Einverstanden", "einverstanden ", "ablehnen", "einverstanden|einwand"):
                with self.subTest(urteil=urteil):
                    self.assertEqual(self.nein(self.buchen(urteil=urteil))["grund"], "urteil_unbekannt")
        self.assertEqual(self.vermerke(), [])


class NurStab(VermerkTest, WegTest):
    def test_architektenweg_mit_und_ohne_grundlage(self):
        wege = ([], ["--als", "architekt"], self.chat("Buch den Prüfvermerk."), self.da("DA-1"), ["--dauerauftrag", "DA-1"])
        with self.architekt_sitzung():
            for weg in wege:
                with self.subTest(weg=weg[:2]):
                    self.verweigert(self.firma(*ARGUMENTE, *weg), "nur_stab")
        self.assertEqual(self.vermerke(), [])

    def test_architekt_im_lauf_und_andere_rollen(self):
        for agent in ("unternehmensarchitekt", "einheit-a-po", "a1-po", "a1-autor-1"):
            with self.subTest(agent=agent), self.im_lauf(agent):
                self.verweigert(self.firma(*ARGUMENTE), "nur_stab")
        self.assertEqual(self.vermerke(), [])

    def test_stab_im_lauf_mit_architektenweg(self):
        with self.im_lauf():
            self.verweigert(self.firma(*ARGUMENTE, "--als", "architekt"), "nur_stab")
        self.assertEqual(self.vermerke(), [])

    def test_variable_allein_macht_keinen_stab(self):
        """Aus einer fremden Session COASE_AGENT und COASE_RUN gesetzt, aber kein Launcher in der Elternkette."""
        for umgebung in ({"COASE_RUN": "L-404"}, {"COASE_SITZUNG": "s-404"}, {}):
            with self.subTest(umgebung=umgebung), self.architekt_sitzung(COASE_AGENT="stabs-agent", **umgebung):
                self.verweigert(self.firma(*ARGUMENTE), "nur_stab")
        self.assertEqual(self.vermerke(), [])

    def test_mensch_im_terminal(self):
        with self.als(None):
            self.verweigert(self.firma(*ARGUMENTE), "nur_stab")
        self.assertEqual(self.vermerke(), [])

    def test_cli_des_stabs_im_lauf(self):
        with self.im_lauf():
            self.entschieden(self.firma(*ARGUMENTE))
        self.assertEqual(len(self.vermerke()), 1)


class Guard(FirmaTest):
    BEFEHL = './firma pruefvermerk buchen --handlung einspielen --gegenstand A-12 --urteil einverstanden --grund "geprueft"'

    def guard(self, agent):
        import guard
        with self.als(agent):
            return guard.ausfuehren(json.dumps({"tool_name": "Bash", "tool_input": {"command": self.BEFEHL}, "cwd": str(self.home)}))

    def test_nur_der_stab_kommt_durch(self):
        (self.home / "geruest").mkdir()
        self.assertEqual(self.guard("stabs-agent")[:2], (0, ""))
        for agent in ("unternehmensarchitekt", "einheit-a-po"):
            with self.subTest(agent=agent):
                code, _, fehler = self.guard(agent)
                self.assertEqual(code, 2)
                self.assertIn("firma_pruefvermerk_nur_stab", fehler)


# Das falsche claude dieses Tests handelt wie das Bash-Werkzeug eines Laufs: Es prüft den Befehl gegen die Muster, die der Launcher ihm übergibt
# (das Rollenprofil), dann gegen den Guard, und führt `./firma` mit seiner eigenen Umgebung als Kindprozess aus.
STAB_CLAUDE = """#!{python}
import json, os, subprocess, sys
befehl = {befehl!r}
def muster(option):
    return [m[len("Bash("):-len(":*)")] for m in sys.argv[sys.argv.index(option) + 1].split(",") if m.startswith("Bash(") and m.endswith(":*)")]
erlaubt = any(befehl.startswith(m + " ") for m in muster("--allowedTools")) and not any(befehl.startswith(m + " ") for m in muster("--disallowedTools"))
bericht = dict(agent=sys.argv[sys.argv.index("--agent") + 1], erlaubt=erlaubt, run=os.environ.get("COASE_RUN"))
if erlaubt:
    hook = json.dumps(dict(tool_name="Bash", tool_input=dict(command=befehl), cwd=os.getcwd()))
    guard = subprocess.run([sys.executable, {guard!r}], input=hook, capture_output=True, text=True)
    bericht.update(guard=guard.returncode, guard_text=guard.stderr)
    if guard.returncode == 0:
        lauf = subprocess.run(["/bin/sh", "-c", befehl], capture_output=True, text=True, stdin=subprocess.DEVNULL)
        bericht.update(code=lauf.returncode, ausgabe=lauf.stdout, fehler=lauf.stderr)
open({ziel!r}, "w").write(json.dumps(bericht))
print({ergebnis!r})
"""


class EndeZuEnde(LauferTest):
    architekt_sitzung = WegTest.architekt_sitzung
    firma = WegTest.firma
    chat = WegTest.chat

    def test_architekt_startet_den_stab_und_der_bucht(self):
        """Der Architekt stößt den Lauf mit `firma lauf … --als architekt` an. Seine Grundlage ist heute das Wort im Chat (ein Dauerauftrag trägt `lauf`
        nicht, 0.14.0); sie ist eine Angabe am Befehl des Architekten, kein Schritt des Gründers: Nichts läuft in dessen Terminal oder unter `mensch:*`."""
        wurzel = PLATTFORMEN_ORDNER.parent
        self.assertIn("werkzeuge: stab", (wurzel / "model" / "blueprints" / "stabs-agent.yaml").read_text(encoding="utf-8"))
        # Die Firma des Tests bekommt den echten Befehl `./firma` aus der Vorlage.
        (self.home / "geruest").mkdir(exist_ok=True)
        (self.home / "geruest" / "plattformen").symlink_to(PLATTFORMEN_ORDNER, target_is_directory=True)
        shutil.copy(wurzel / "bootstrap" / "vorlagen" / "firma", self.home / "firma")
        python = self.home / ".venv" / "bin" / "python3"
        python.parent.mkdir(parents=True)
        python.write_text(f'#!/bin/sh\nexec "{sys.executable}" "$@"\n', encoding="utf-8")
        for datei in (self.home / "firma", python):
            datei.chmod(datei.stat().st_mode | stat.S_IEXEC)
        ziel = self.claude.ordner / "bericht.json"
        befehl = "./firma pruefvermerk buchen --handlung einspielen --gegenstand A-12 --urteil einverstanden --grund 'Stand geprüft, Prüfläufe grün.'"
        (self.claude.ordner / "claude").write_text(STAB_CLAUDE.format(
            python=sys.executable, befehl=befehl, guard=str(PLATTFORMEN_ORDNER / "guard.py"), ziel=str(ziel),
            ergebnis=json.dumps(self.claude_ergebnis())), encoding="utf-8")
        ab = len(self.kette())

        with self.architekt_sitzung():
            code, text = self.firma("lauf", "stabs-agent", "--auftrag", "Prüfe A-12 und buche deinen Prüfvermerk.", *self.chat("Starte den Stab zur Prüfung."))

        self.assertEqual(code, 0, text)
        bericht = json.loads(ziel.read_text(encoding="utf-8"))
        self.assertEqual((bericht["agent"], bericht["erlaubt"]), ("stabs-agent", True), bericht)
        self.assertEqual(bericht.get("guard"), 0, bericht)
        self.assertEqual(bericht.get("code"), 0, bericht)
        self.assertTrue(bericht["ausgabe"].startswith("DECIDED PV-"), bericht)
        neu = self.kette()[ab:]
        [vermerk] = [e for e in neu if e["art"] == "pruefvermerk"]
        self.assertEqual({k: vermerk["daten"][k] for k in VERMERK}, VERMERK)
        self.assertEqual((vermerk["agent"], vermerk["beleg"], vermerk["herkunft"]), ("stabs-agent", "launcher", f"lauf:{bericht['run']}"))
        [angenommen] = [e for e in neu if e["art"] == "launcher.lauf_angenommen"]
        self.assertEqual((angenommen["daten"]["run"], angenommen["fuer"]), (bericht["run"], "unternehmensarchitekt"))
        self.assertEqual([e for e in neu if e["art_akteur"] == "mensch" or e["agent"].startswith("mensch:")], [], "kein Schritt des Gründers")

    @staticmethod
    def claude_ergebnis():
        import falsches_claude
        return falsches_claude.ERFOLG
