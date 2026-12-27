"""U17t (Rest von U17r; Worte des Gründers 14.12.: „vollwertige Session … wie als würde ich es direkt im Terminal starten … Das endet jetzt, dieser
eingeschränkte Kram für den Stab“, Klick „Voll, Sandbox+Guard (Empf.)“; Antwort des Architekten auf U17r-1: hinter einem neuen k9-Schalter des Gründers,
ausgeliefert aus, abtrennbar). Regel „Sitzung voll, Lauf eingeschränkt“.

k1: k9-Schalter `stab_sitzung_voll` (`backlog.STAB_SITZUNG_VOLL_SCHALTER`), ausgeliefert aus; einschalten nur `backlog.k9_einschalten_mensch` im eigenen
Terminal des Gründers. Negativtest (OPL-152): kein Agent, kein Lauf und keine Stab-Sitzung schaltet ihn, `stab_lauf_ohne_rueckfrage` oder
`stab_nachrichten` ein. k2: Mit Schalter und gültigem Beleg hat die Variante für `--agents` weder `tools` noch `disallowedTools`, die Einstellungen der
Sitzung (`--settings`, ohne die Quelle `project`) sperren mit `deny` kein Werkzeug; Läufe unverändert. k3: Auto-Modus, außer Gruender nennt einen anderen.
k4: Guard in der Sitzung nur die harten Sperren, Sandbox, Tore über `./firma` und Dauerwort unverändert, Läufe unverändert. k5: Eintrag, OFFEN, Mandat,
Agententext; die Tests zu Positivliste und VERBOTEN prüfen beide Zustände.
Alter Stand (U17s): `backlog.STAB_SITZUNG_VOLL_SCHALTER`, `profile.stab_sitzung_voll_agent`, `profile.stab_sitzung_voll_einstellungen`,
`profile.STAB_SITZUNG_MODI`, `launcher._stab_voll`, `launcher._stab_voll_an`, `guard.Pruefung.sitzung_voll` und `--permission-mode` an `./firma stab`
fehlen, Eintrag 117, OFFEN, Mandat und Agententext haben keinen Teil U17t; jeder Test hier ist dort rot."""
import ast
import inspect
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
from pathlib import Path
from unittest import mock

from hilfe import PLATTFORMEN_ORDNER, FirmaTest, kleines_modell, vereinbarungen_anlegen
from test_launcher import LauferTest
import test_guard  # als Modul: Seine Testklassen laufen so nicht ein zweites Mal
import test_stab_sitzung
import test_u17f_stab_sitzung
import test_u17l_stab_werkzeuge
import test_u17m_stab_bash

import backlog
import cli
import freigabe
import guard
import kern
import launcher
import profile

REPO = Path(PLATTFORMEN_ORDNER).parent
ARCHITEKT = "unternehmensarchitekt"
GRUND = "Gruender 14.12.: Voll, Sandbox+Guard (Probe U17t)"
EINTRAG = REPO / "decisions" / "2026-12-13-117-u17f-stab-sitzung-nachrichten-und-lauf.md"
MANDAT = REPO / "mandates" / "stabs-agent.md"
NIE = ("RemoteTrigger", "PushNotification", "Monitor", "Workflow", "NotebookEdit")


def voll():
    return backlog.STAB_SITZUNG_VOLL_SCHALTER


def schalten(test, *namen):
    """Der Gründer schaltet im eigenen Terminal ein (k9, Weg aus U17h)."""
    with test.als(None):
        test_u17f_stab_sitzung.schalten(True, *namen)


def regel(anfang):
    return test_u17m_stab_bash.regel(anfang)


# --- k1 ---------------------------------------------------------------------

class K1Schalter(test_guard.GuardTest, test_stab_sitzung.SitzungTest):
    """k1: Register, ausgeliefert aus, Weg des Gründers; Negativtest für jeden Agentenweg, jeden Lauf und die Stab-Sitzung."""

    def test_s1_schalter_ist_k9_schalter_ausgeliefert_aus(self):
        self.assertEqual(voll(), "stab_sitzung_voll")
        self.assertIn(voll(), backlog.K9_SCHALTER)
        self.assertNotIn(voll(), kern.KONFIG_STANDARD)
        self.assertFalse(backlog.schalter_an(voll()), "ausgeliefert aus")
        self.assertFalse(launcher._stab_voll_an())
        self.assertFalse(guard.Pruefung._stab_voll_an())
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM k9_schalter WHERE schalter = ?", (voll(),)).fetchone()[0], 0)
        kern.konfiguration_setzen(**{voll(): True})
        self.assertFalse(backlog.schalter_an(voll()), "laufzeit/konfiguration.json zählt nicht")
        self.assertFalse(launcher._stab_voll_an())

    def test_s1_einschalten_nur_gruender_mit_grund_und_nachweis(self):
        with self.als(None):
            for grund in ("", "   "):
                with self.subTest(grund=grund):
                    self.nein(backlog.k9_einschalten_mensch("gruender", voll(), grund), "pflichtfeld_leer:grund")
            self.assertFalse(backlog.schalter_an(voll()))
            antwort = self.ok(backlog.k9_einschalten_mensch("gruender", voll(), GRUND))
        self.assertEqual((antwort["schalter"], antwort["stand"]), (voll(), backlog.K9_AN))
        self.assertTrue(backlog.schalter_an(voll()))
        self.assertTrue(launcher._stab_voll_an())
        self.assertTrue(guard.Pruefung._stab_voll_an())
        e = self.letzter("stab_sitzung_voll.einschalten")
        self.assertEqual((e["agent"], e["ergebnis"], e["daten"]["schalter"]), ("mensch:gruender", "DECIDED", voll()))
        with self.als(None):
            self.ok(backlog.k9_ausschalten_mensch("gruender", voll(), GRUND))
        self.assertFalse(backlog.schalter_an(voll()), "jüngste Zeile gilt, abtrennbar")

    def test_s1_negativ_kein_agentenweg_kein_lauf_keine_sitzung_schaltet_ein(self):
        """OPL-152: auch für `stab_lauf_ohne_rueckfrage` (und `stab_nachrichten`). Geprüft auch in der vollen Stab-Sitzung, wenn Gruender sie eingeschaltet hat."""
        namen = (voll(), backlog.STAB_LAUF_SCHALTER, backlog.STAB_NACHRICHTEN_SCHALTER)
        stab, architekt = self._sitzung(kern.STAB_AGENT), self._sitzung(ARCHITEKT)

        def alle_wege():
            for name in namen:
                for weg in (backlog.k9_einschalten_mensch, backlog.k9_ausschalten_mensch):
                    with self.subTest(schalter=name, weg=weg.__name__):
                        for agent in (kern.STAB_AGENT, ARCHITEKT, "a1-po", "a1-autor-1"):  # jeder Lauf
                            with self.als(agent):
                                self.nein(weg("gruender", name, GRUND), "nur_gruender_terminal")
                        with self.drin(kern.STAB_AGENT, stab):  # die Stab-Sitzung
                            self.nein(weg("gruender", name, GRUND), "nur_gruender_terminal")
                        with self.drin(kern.STAB_AGENT, stab, run="run-1"):  # ein Lauf aus der Sitzung
                            self.nein(weg("gruender", name, GRUND), "nur_gruender_terminal")
                        with self.drin(ARCHITEKT, architekt):
                            self.nein(weg("gruender", name, GRUND), "nur_gruender_terminal")
                        with self.als(None):
                            self.nein(weg("sparring", name, GRUND), "nur_gruender_terminal")

        alle_wege()
        for name in namen:
            self.assertFalse(backlog.schalter_an(name), name)
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM k9_schalter").fetchone()[0], 0)
        schalten(self, voll())
        with self.drin(kern.STAB_AGENT, stab):
            self.assertTrue(guard.Pruefung(kern.ich(kern.modell()), kern.modell(), str(self.home)).sitzung_voll(), "die Sitzung ist voll")
        alle_wege()
        self.assertTrue(backlog.schalter_an(voll()), "auch die volle Sitzung schaltet nicht aus")
        self.assertFalse(backlog.schalter_an(backlog.STAB_LAUF_SCHALTER))
        self.assertFalse(backlog.schalter_an(backlog.STAB_NACHRICHTEN_SCHALTER))
        with kern.lesen() as db:
            self.assertEqual([z["schalter"] for z in db.execute("SELECT schalter FROM k9_schalter")], [voll()])
        with self.drin(kern.STAB_AGENT, stab):  # der Schreibweg der Tabelle ist auch in der vollen Sitzung gesperrt
            self.gesperrt(self.werkzeug("Write", file_path=str(kern.laufzeit() / "firma.db"), content="x"), "schreiben_laufzeit")
            self.gesperrt(self.werkzeug("Edit", file_path=str(kern.laufzeit() / "konfiguration.json"), old_string="{", new_string="{"), "schreiben_laufzeit")

    def test_s1_negativ_kein_code_kein_werkzeug_setzt_den_schalter(self):
        """Wie U17f test_s7 für den neuen Schalter: Nur `backlog.py` nennt ihn als Text, die Konstante lesen nur backlog, guard und launcher; Guard und
        Launcher schreiben keinen Schalter; kein MCP-Werkzeug der Positivliste ist ein Schalterweg."""
        endungen = {".json", ".yaml", ".yml", ".sh", ".cmd", ".toml", ".plist", ".service", ".timer"}
        register = REPO / "plattformen" / "backlog.py"
        leser = {REPO / "plattformen" / name for name in ("backlog.py", "guard.py", "launcher.py")}
        funde = []
        for wurzel in ("plattformen", "bootstrap", "paket", "operator", "model", "umzug"):
            for datei in sorted((REPO / wurzel).rglob("*")):
                teile = datei.relative_to(REPO).parts
                if not datei.is_file() or "tests" in teile or "k11-widerruf.d" in teile:
                    continue
                text = datei.read_text(encoding="utf-8", errors="replace")
                if datei.suffix in endungen and voll() in text:
                    funde.append(f"{datei.relative_to(REPO)}:{voll()}")
                if datei.suffix != ".py":
                    continue
                for knoten in ast.walk(ast.parse(text)):
                    if isinstance(knoten, ast.Constant) and knoten.value == voll() and datei != register:
                        funde.append(f"{datei.relative_to(REPO)}:{knoten.lineno}:text")
                    elif isinstance(knoten, ast.keyword) and knoten.arg == voll():
                        funde.append(f"{datei.relative_to(REPO)}:{knoten.value.lineno}:argument")
                    elif isinstance(knoten, ast.Attribute) and knoten.attr == "STAB_SITZUNG_VOLL_SCHALTER" and datei not in leser:
                        funde.append(f"{datei.relative_to(REPO)}:{knoten.lineno}:konstante")
        self.assertEqual(funde, [])
        for name in ("guard.py", "launcher.py"):
            quelle = (REPO / "plattformen" / name).read_text(encoding="utf-8")
            for schreiber in ("konfiguration_setzen", "k9_einschalten_mensch", "k9_ausschalten_mensch", "_k9_schalten", "INSERT INTO k9_schalter"):
                with self.subTest(leser=name, schreiber=schreiber):
                    self.assertNotIn(schreiber, quelle)
        namen = [n for liste in profile.werkzeug_positivliste().values() for n in liste]
        self.assertEqual([n for n in namen if "k9" in n or "schalter" in n], [])


# --- k2, k3: Start der Sitzung ----------------------------------------------

class Sitzung(LauferTest):
    """Startet `launcher.interaktiv` mit ersetztem claude und liest argv, Einstellungen und Rechte der Datei."""

    def setUp(self):
        super().setUp()
        vereinbarungen_anlegen(self.home)  # S-1627

    def starten(self, agent=kern.STAB_AGENT, modus=None):
        gesehen = {}

        def claude(argv, **_):
            gesehen["argv"] = list(argv)
            if "--settings" in argv:
                pfad = Path(argv[argv.index("--settings") + 1])
                gesehen["pfad"] = pfad
                gesehen["einstellungen"] = json.loads(pfad.read_text(encoding="utf-8"))
                gesehen["rechte"] = stat.S_IMODE(pfad.stat().st_mode)
            return subprocess.CompletedProcess(argv, 0)

        with self.als(None), mock.patch.object(launcher.subprocess, "run", side_effect=claude):
            self.ok(launcher.interaktiv(agent, "gruender", modus) if modus is not None else launcher.interaktiv(agent))
        return gesehen

    @staticmethod
    def wert(argv, option):
        return argv[argv.index(option) + 1]

    def firma(self):
        return test_u17m_stab_bash.einstellungen(self.home)


class K2Werkzeuge(Sitzung):
    """k2: alle eingebauten Werkzeuge in der vollen Sitzung, `deny` sperrt dort kein Werkzeug; aus: wie heute."""

    def test_s2_variante_ohne_tools_und_disallowedtools(self):
        agent, blueprint, m = test_u17l_stab_werkzeuge.stab_teile()
        variante = profile.stab_sitzung_voll_agent(agent, blueprint, m, True)
        self.assertEqual(list(variante), [kern.STAB_AGENT])
        eintrag = variante[kern.STAB_AGENT]
        self.assertEqual(set(eintrag), {"description", "prompt", "model"}, "kein tools, kein disallowedTools: alle eingebauten Werkzeuge")
        eng = profile.stab_sitzung_agent(agent, blueprint, m, True)[kern.STAB_AGENT]
        self.assertEqual({k: eintrag[k] for k in eintrag}, {k: eng[k] for k in ("description", "prompt", "model")}, "derselbe Text, dasselbe Modell")

    def test_s2_negativ_variante_nur_mit_schalter_und_nur_fuer_den_stab(self):
        agent, blueprint, m = test_u17l_stab_werkzeuge.stab_teile()
        for wert in (False, None, "true", 1, [], {"ein": True}):
            with self.subTest(wert=wert):
                self.assertIsNone(profile.stab_sitzung_voll_agent(agent, blueprint, m, wert))
        self.assertIsNone(profile.stab_sitzung_voll_agent(agent, blueprint, m))
        for kennung in (ARCHITEKT, "a1-autor-1", "a1-po"):
            daten = kern.agent(kennung, m)
            with self.subTest(agent=kennung):
                self.assertIsNone(profile.stab_sitzung_voll_agent(daten, kern.blueprint_von(daten, m), m, True))

    def test_s2_volle_sitzung_argv_und_einstellungen(self):
        firma = self.firma()
        schalten(self, voll())
        gesehen = self.starten()
        argv = gesehen["argv"]
        self.assertEqual(argv[1:5], ["--agent", kern.STAB_AGENT, "--session-id", argv[4]])
        self.assertEqual(self.wert(argv, "--setting-sources"), launcher.VOLL_QUELLEN)
        self.assertNotIn("project", self.wert(argv, "--setting-sources").split(","), "deny des Projekts lädt die Sitzung nicht")
        self.assertEqual(argv.count("--settings"), 1)
        self.assertEqual(argv.count("--agents"), 1)
        variante = json.loads(self.wert(argv, "--agents"))[kern.STAB_AGENT]
        self.assertNotIn("tools", variante)
        self.assertNotIn("disallowedTools", variante)
        einstellungen = gesehen["einstellungen"]
        self.assertEqual(gesehen["rechte"], 0o600)
        self.assertEqual(einstellungen["permissions"]["deny"], profile.STAB_SITZUNG_VOLL_DENY)
        self.assertTrue(all("(" in regel for regel in einstellungen["permissions"]["deny"]), "kein Werkzeugname unter deny")
        for werkzeug in NIE + ("SendMessage", "ListAgents", "WebFetch", "WebSearch", "CronCreate", "ScheduleWakeup", "Agent"):
            with self.subTest(werkzeug=werkzeug):
                self.assertNotIn(werkzeug, einstellungen["permissions"]["deny"])
        self.assertEqual(einstellungen["hooks"], firma["hooks"], "der Guard bleibt Hook")
        self.assertEqual(einstellungen["sandbox"], firma["sandbox"], "die Sandbox bleibt")
        self.assertEqual(einstellungen["env"], firma["env"])
        self.assertEqual(einstellungen["permissions"]["allow"], firma["permissions"]["allow"])
        self.assertEqual(argv[-1], profile.STAB_AUFTAKT)
        self.assertFalse(gesehen["pfad"].exists(), "am Ende gelöscht")

    def test_s2_volle_sitzung_mit_den_anderen_schaltern(self):
        self.firma()
        schalten(self, voll(), backlog.STAB_NACHRICHTEN_SCHALTER, backlog.STAB_LAUF_SCHALTER)
        gesehen = self.starten()
        einstellungen = gesehen["einstellungen"]
        for erlaubt in (*profile.STAB_NACHRICHTEN_WERKZEUGE, *profile.STAB_LAUF_BASH, *profile.STAB_BASH_FIRMA):
            with self.subTest(erlaubt=erlaubt):
                self.assertIn(erlaubt, einstellungen["permissions"]["allow"])
        self.assertIs(einstellungen["sandbox"]["autoAllowBashIfSandboxed"], True)
        self.assertIs(einstellungen["sandbox"]["allowUnsandboxedCommands"], False)
        self.assertEqual(gesehen["argv"].count("--settings"), 1)
        self.assertNotIn("tools", json.loads(self.wert(gesehen["argv"], "--agents"))[kern.STAB_AGENT])

    def test_s2_negativ_schalter_aus_wie_heute(self):
        self.firma()
        self.assertFalse(backlog.schalter_an(voll()), "der Schalter steht und ist aus")
        self.assertFalse(launcher._stab_voll_an())
        argv = self.starten()["argv"]
        for option in ("--setting-sources", "--permission-mode", "--agents", "--settings"):
            with self.subTest(option=option):
                self.assertNotIn(option, argv)
        schalten(self, backlog.STAB_NACHRICHTEN_SCHALTER)
        gesehen = self.starten()
        self.assertNotIn("--setting-sources", gesehen["argv"])
        self.assertNotIn("--permission-mode", gesehen["argv"])
        variante = json.loads(self.wert(gesehen["argv"], "--agents"))[kern.STAB_AGENT]
        self.assertEqual(variante["tools"], profile.frontmatter_tools("stab") + ["ToolSearch", *profile.STAB_NACHRICHTEN_WERKZEUGE], "U17l unverändert")
        self.assertEqual(gesehen["einstellungen"], {"permissions": {"allow": list(profile.STAB_NACHRICHTEN_WERKZEUGE)}})

    def test_s2_negativ_ohne_stehende_einstellungen_wie_heute(self):
        """fail-closed: Fehlen die Einstellungen der Firma, steht die Sandbox nicht oder fehlt der Guard als Hook, startet die Sitzung wie ohne Schalter."""
        schalten(self, voll())
        self.assertNotIn("--setting-sources", self.starten()["argv"], "ohne .claude/settings.json")
        gut = self.firma()
        datei = self.home / ".claude" / "settings.json"
        kaputt = (
            {**gut, "sandbox": {**gut["sandbox"], "enabled": False}},
            {**gut, "sandbox": {**gut["sandbox"], "allowUnsandboxedCommands": True}},
            {k: v for k, v in gut.items() if k != "hooks"},
            {**gut, "hooks": {**gut["hooks"], "PreToolUse": []}},
            {**gut, "hooks": {**gut["hooks"], "PreToolUse": [{"matcher": "*", "hooks": [{"type": "command", "command": "python3 guard.py"}]}]}},
            {**gut, "hooks": {**gut["hooks"], "PreToolUse": [{"matcher": "Bash", "hooks": gut["hooks"]["PreToolUse"][0]["hooks"]}]}},
            [],
        )
        for inhalt in kaputt:
            with self.subTest(inhalt=str(inhalt)[:80]):
                self.assertIsNone(profile.stab_sitzung_voll_einstellungen(inhalt))
                datei.write_text(json.dumps(inhalt), encoding="utf-8")
                argv = self.starten()["argv"]
                self.assertNotIn("--setting-sources", argv)
                self.assertNotIn("--permission-mode", argv)
                self.assertEqual(argv[-1], profile.STAB_AUFTAKT)
        datei.write_text("{kaputt", encoding="utf-8")
        self.assertNotIn("--setting-sources", self.starten()["argv"])
        self.assertIsNotNone(profile.stab_sitzung_voll_einstellungen(gut), "Gegenprobe")
        with mock.patch.object(launcher, "AGENTS_ARGUMENT_HOECHSTENS", 10):
            datei.write_text(json.dumps(gut), encoding="utf-8")
            self.assertNotIn("--setting-sources", self.starten()["argv"], "zu lang: wie ohne Schalter")

    def test_s2_negativ_architekt_und_lauf_unveraendert(self):
        self.firma()
        vorher = launcher._befehl("claude", kern.STAB_AGENT, "m", "mcp.json", "stab", 40, 1.0, "Lauf L-1.", None)
        architekt_vorher = self.starten(ARCHITEKT)["argv"]
        schalten(self, voll(), backlog.STAB_NACHRICHTEN_SCHALTER, backlog.STAB_LAUF_SCHALTER)
        pfad = kern.laufzeit() / "sitzungen_aktiv" / "s-u17t.settings.json"
        pfad.parent.mkdir(parents=True, exist_ok=True)
        self.assertTrue(launcher._stab_voll(kern.STAB_AGENT, pfad, (True, True), "auto"), "die Sitzung bekäme es")
        pfad.unlink()
        self.assertEqual(launcher._befehl("claude", kern.STAB_AGENT, "m", "mcp.json", "stab", 40, 1.0, "Lauf L-1.", None), vorher)
        architekt = self.starten(ARCHITEKT)["argv"]
        self.assertEqual(architekt[:4] + architekt[5:], architekt_vorher[:4] + architekt_vorher[5:], "nur die Kennung der Sitzung ist neu")
        for option in ("--agents", "--setting-sources", "--permission-mode", "--settings"):
            with self.subTest(sitzung=ARCHITEKT, option=option):
                self.assertNotIn(option, architekt)
        with mock.patch.object(launcher, "budget_rest", return_value=(10.0, False)):
            self.ok(launcher.lauf(kern.STAB_AGENT, "Lauf U17t"))
        argv = self.claude.aufrufe()[-1]["argv"]
        self.assertEqual(self.wert(argv, "--setting-sources"), "project")
        self.assertEqual(self.wert(argv, "--permission-mode"), "dontAsk")
        self.assertNotIn("--agents", argv)
        verboten = self.wert(argv, "--disallowedTools").split(",")
        for werkzeug in profile.VERBOTEN:
            with self.subTest(lauf=werkzeug):
                self.assertIn(werkzeug, verboten)
        quelle = "".join(inspect.getsource(f) for f in (launcher.lauf, launcher._befehl, launcher.modellprobe))
        for name in ("_stab_voll", "stab_sitzung_voll_agent", "stab_sitzung_voll_einstellungen", "VOLL_QUELLEN"):
            with self.subTest(quelle=name):
                self.assertNotIn(name, quelle)


class K3Modus(Sitzung):
    """k3: Auto-Modus, außer Gruender nennt beim Start ausdrücklich einen anderen."""

    def test_s3_auto_ohne_angabe(self):
        self.firma()
        schalten(self, voll())
        gesehen = self.starten()
        self.assertEqual(profile.STAB_SITZUNG_MODUS, "auto")
        self.assertEqual(self.wert(gesehen["argv"], "--permission-mode"), "auto")
        self.assertEqual(gesehen["einstellungen"]["permissions"]["defaultMode"], "auto")

    def test_s3_ausdruecklicher_modus(self):
        self.firma()
        schalten(self, voll())
        for modus in profile.STAB_SITZUNG_MODI:  # U17u (k5): jeder Modus, auch `auto` und `dontAsk` ausdrücklich
            with self.subTest(modus=modus):
                gesehen = self.starten(modus=modus)
                self.assertEqual(gesehen["argv"].count("--permission-mode"), 1)
                self.assertEqual(self.wert(gesehen["argv"], "--permission-mode"), modus)
                self.assertEqual(gesehen["einstellungen"]["permissions"]["defaultMode"], modus)

    def test_s3_negativ_modus_ohne_schalter_unbekannt_oder_architekt(self):
        self.firma()

        def nie(*_, **__):
            raise AssertionError("claude darf nicht starten")

        ab = len(self.kette())
        with self.als(None), mock.patch.object(launcher.subprocess, "run", side_effect=nie):
            self.nein(launcher.interaktiv(kern.STAB_AGENT, "gruender", "auto"), "modus_ohne_volle_sitzung")
            schalten(self, voll())
            for modus in ("bypassPermissions", "", "AUTO", "auto "):
                with self.subTest(modus=modus):
                    self.nein(launcher.interaktiv(kern.STAB_AGENT, "gruender", modus), "modus_unbekannt")
            self.nein(launcher.interaktiv(ARCHITEKT, "gruender", "auto"), "modus_ohne_volle_sitzung")
        self.assertEqual([e for e in self.kette()[ab:] if e["art"] == "launcher.interaktiv" and e["ergebnis"] == "DECIDED"], [], "keine Sitzung begonnen")
        self.assertNotIn("bypassPermissions", profile.STAB_SITZUNG_MODI)

    def test_s3_cli_reicht_den_modus_durch(self):
        p = cli._parser()
        self.assertEqual(p.parse_args(["stab"]).modus, None)
        with mock.patch.object(launcher, "interaktiv", return_value={"status": "DECIDED"}) as start, mock.patch.object(cli, "_ausgeben", return_value=0):
            a = p.parse_args(["stab", "--permission-mode", "plan"])
            self.assertEqual(a.funktion(a), 0)
            start.assert_called_once_with(kern.STAB_AGENT, "gruender", "plan")
            start.reset_mock()
            a = p.parse_args(["stab"])
            a.funktion(a)
            start.assert_called_once_with(kern.STAB_AGENT, "gruender")
        with mock.patch("sys.stderr"), self.assertRaises(SystemExit):
            p.parse_args(["stab", "--permission-mode", "bypassPermissions"])


# --- k4: Guard ----------------------------------------------------------------

class K4Guard(test_guard.GuardTest, test_stab_sitzung.SitzungTest):
    """k4: In der vollen Stab-Sitzung nur die harten Sperren; Sandbox, Tore und Dauerwort wie bisher; Lauf und andere Sitzungen wie bisher."""

    def setUp(self):
        super().setUp()
        datei = self.home / "firma"  # die Startdatei der Firma (`guard.Pruefung._firma_datei`)
        datei.write_text("#!/bin/sh\n", encoding="utf-8")
        datei.chmod(0o755)

    def pfad(self, *teile):
        return str(self.home.joinpath(*teile))

    def aufruf(self, name, eingabe):
        """Wie `werkzeug`, aber mit der Eingabe als dict (Workflow hat selbst ein Feld `name`)."""
        return guard.ausfuehren(json.dumps({"tool_name": name, "tool_input": eingabe, "cwd": str(self.home)}))

    def als_subagent(self, name, **eingabe):
        return guard.ausfuehren(json.dumps({"tool_name": name, "tool_input": eingabe, "cwd": str(self.home), "agent_type": "general-purpose",
                                            "agent_id": "a1b2c3"}))

    def offen(self):
        """Was in der vollen Sitzung durchgeht und sonst gesperrt ist (Werkzeug, Eingabe). U17u (geänderte Erwartung): Write auf CLAUDE.md, Read und
        `cat` auf `.env`, Code im Befehl (`python3 -c`, awk mit `>`), `rm -rf` außerhalb von werkstatt/ und schreibendes git in werkstatt/ stehen jetzt
        in `bleibt`: Das sind Schutzregeln, keine Werkzeug-Verbote (Entscheidung des Architekten 14.12.)."""
        return (
            ("WebFetch", {"url": "https://example.com", "prompt": "x"}), ("WebSearch", {"query": "x"}),
            ("Agent", {"description": "x", "prompt": "x", "subagent_type": "general-purpose"}), ("CronCreate", {"cron": "*/10 * * * *", "prompt": "x"}),
            ("ScheduleWakeup", {"delaySeconds": 600, "prompt": "x"}), ("Monitor", {"command": "ls"}), ("Workflow", {"name": "x"}),
            ("NotebookEdit", {"notebook_path": self.pfad("werkstatt", "w", "n.ipynb"), "new_source": "x"}),
            ("Write", {"file_path": self.pfad("werkstatt", "w", "a.py"), "content": "x"}), ("mcp__fremd__x", {}),
            ("Bash", {"command": "curl https://example.com"}),
        )

    def bleibt(self):
        """U17u: was auch in der vollen Sitzung gesperrt bleibt (Werkzeug, Eingabe, Regel); bis U17t stand es in `offen`."""
        return (
            ("Write", {"file_path": self.pfad("CLAUDE.md"), "content": "x"}, "schreiben_claude.md"),
            ("Read", {"file_path": self.pfad(".env")}, "lesen_geheim"),
            ("Bash", {"command": "python3 -c 'print(1)'"}, "inline_code"),
            ("Bash", {"command": "awk 'NR>1 {print}' x | head -n 3"}, "inline_code"),
            ("Bash", {"command": "rm -rf /tmp/u17t"}, "rm_rf_ausserhalb_werkstatt"),
            ("Bash", {"command": "git -C werkstatt/w commit -am x"}, "git_schreiben_ueber_werkzeug"),
            ("Bash", {"command": "cat .env"}, "lesen_geheim"),
        )

    def test_s4_volle_sitzung_offen_bis_auf_die_harten_sperren(self):
        schalten(self, voll())
        sid = self._sitzung(kern.STAB_AGENT)
        ablage = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, ablage, True)
        kern.konfiguration_setzen(ablage_go=ablage)
        with self.drin(kern.STAB_AGENT, sid):
            for name, eingabe in self.offen():
                with self.subTest(offen=name, eingabe=eingabe):
                    self.erlaubt(self.aufruf(name, eingabe))
            for name, eingabe, sperre in self.bleibt():  # U17u
                with self.subTest(bleibt=name, eingabe=eingabe):
                    self.gesperrt(self.aufruf(name, eingabe), sperre)
            self.erlaubt(self.werkzeug("SendMessage", to=ARCHITEKT, message="Probe U17t"), "auch ohne stab_nachrichten")
            schreiben = (
                (self.pfad(".claude", "settings.json"), "schreiben_claude"), (os.path.join(os.path.expanduser("~"), ".claude", "settings.json"), "schreiben_claude"),
                (self.pfad("geruest", "plattformen", "guard.py"), "schreiben_geruest"), (self.pfad("laufzeit", "konfiguration.json"), "schreiben_laufzeit"),
                (self.pfad(".venv", "lib", "sitecustomize.py"), "schreiben_venv"), (self.pfad(".mcp.json"), "schreiben_mcp.json"),
                (self.pfad("firma"), "schreiben_firma"), (self.pfad("werkstatt", "w", ".git", "hooks", "pre-commit"), "schreiben_git"),
                (os.path.join(ablage, "paket.html"), "schreiben_ablage_go"),
            )
            for ziel, sperre in schreiben:
                for name, feld in (("Write", "file_path"), ("Edit", "file_path"), ("MultiEdit", "file_path"), ("NotebookEdit", "notebook_path")):
                    with self.subTest(werkzeug=name, ziel=ziel):
                        self.gesperrt(self.werkzeug(name, **{feld: ziel, "content": "x"}), sperre)
            bash = (
                ("git push", "git_push"), ("git push origin main", "git_push"), ("ls && git push", "git_push"), ("git -C werkstatt/w push", "git_push"),
                ("git subtree push --prefix x origin main", "git_push"), ("git-push", "git_push"), ("git -c alias.p=push p", "git_konfiguration"),
                ("echo x; gh pr create", "verboten_gh"), ("ssh host", "verboten_ssh"), ("sudo ls", "verboten_sudo"), ("/usr/bin/sudo ls", "verboten_sudo"),
                ("ls | sudo tee x", "verboten_sudo"), ("bash -c 'sudo ls'", "verboten_sudo"), ("env sudo ls", "verboten_sudo"),
                ("echo $(ssh host)", "verboten_ssh"), ("find . -exec sudo rm {} \\;", "verboten_sudo"), ("eval 'gh repo list'", "verboten_gh"),
                ("$X ls", "befehl_unklar"),
            )
            for befehl, sperre in bash:
                with self.subTest(bash=befehl):
                    self.gesperrt(self.bash(befehl), sperre)
            self.gesperrt(guard.ausfuehren(json.dumps({"tool_name": "Bash", "tool_input": {"command": "ls", "dangerouslyDisableSandbox": True},
                                                       "cwd": str(self.home)})), "ohne_sandbox")
            for befehl, sperre in (("sudo ls", "verboten_sudo"), ("ls && git push", "git_push")):  # Monitor führt einen Befehl aus wie Bash
                with self.subTest(monitor=befehl):
                    self.gesperrt(self.aufruf("Monitor", {"command": befehl}), sperre)
        self.assertEqual(len([e for e in self.kette() if e["art"] == "guard.nachricht"]), 1, "jede SendMessage mit Nachweis")

    def test_s4_tore_ueber_firma_und_dauerwort_unveraendert(self):
        schalten(self, voll())
        sid = self._sitzung(kern.STAB_AGENT)
        with self.drin(kern.STAB_AGENT, sid):
            self.gesperrt(self.bash("./firma freigabe erteilen A-1 --mensch gruender"), "freigabe_nur_mensch")
            self.gesperrt(self.bash("./firma freigabe"), "freigabe_nur_mensch")
            self.gesperrt(self.bash("firma status"), "firma_pfad")
            self.gesperrt(self.bash("python3 -m cli freigabe erteilen A-1 --mensch gruender"), "freigabe_nur_mensch")
            self.gesperrt(self.bash("./firma lauf architekt --auftrag x --als architekt"), "firma_als_architekt")
            self.erlaubt(self.bash('./firma freigabe erteilen A-1 --mensch gruender --klausel "Ja, erteile A-1."'), "wie bisher in der Stab-Sitzung")
            self.erlaubt(self.bash("./firma status"))
        kennung = self._antrag("U17t Dauerwort")
        with self.drin(kern.STAB_AGENT, sid, klausel=f"{kern.DAUERWORT_PRAEFIX} Probe U17t"):
            self.nein(freigabe.erteilen(kennung, "gruender"), "dauerwort_ausserhalb_8_4")
        with self.drin(kern.STAB_AGENT, sid, klausel=""):
            self.nein(freigabe.erteilen(kennung, "gruender"), test_stab_sitzung.GRUND)

    def test_s4_subagent_der_sitzung_mit_denselben_grenzen(self):
        schalten(self, voll())
        sid = self._sitzung(kern.STAB_AGENT)
        with self.drin(kern.STAB_AGENT, sid):
            self.erlaubt(self.als_subagent("WebFetch", url="https://example.com", prompt="x"))
            self.gesperrt(self.als_subagent("Bash", command="python3 -c 'print(1)'"), "inline_code")  # U17u (geänderte Erwartung, k3)
            self.erlaubt(self.als_subagent("Bash", command="python3 -m unittest discover"))
            self.gesperrt(self.als_subagent("Bash", command="git push"), "git_push")
            self.gesperrt(self.als_subagent("Write", file_path=self.pfad(".claude", "x"), content="x"), "schreiben_claude")
            self.gesperrt(self.als_subagent("Bash", command="ls", dangerouslyDisableSandbox=True), "ohne_sandbox")

    def ergebnisse(self, kontext):
        """(Werkzeug, Exit, Regel) je Aufruf aus `offen`, im Kontext `kontext`."""
        zeilen = []
        with kontext():
            for name, eingabe in (*self.offen(), *((n, e) for n, e, _ in self.bleibt())):  # U17u: auch was in der vollen Sitzung gesperrt bleibt
                code, _, fehler = self.aufruf(name, eingabe)
                zeilen.append((name, json.dumps(eingabe, sort_keys=True), code, fehler.split(":", 1)[0]))
        return zeilen

    def test_s4_negativ_lauf_und_andere_sitzungen_wie_bisher(self):
        """Mit und ohne Schalter dasselbe: im Lauf, im Lauf aus der Sitzung, in der Sitzung des Architekten, ohne Beleg, ohne COASE_SITZUNG; in der
        Stab-Sitzung mit Schalter aus. Was in der vollen Sitzung offen ist, bleibt dort gesperrt (außer dem, was der Architekt oder die Sitzung schon
        heute darf)."""
        stab, architekt, ohne = self._sitzung(kern.STAB_AGENT), self._sitzung(ARCHITEKT), self._sitzung(kern.STAB_AGENT, marke=False)
        kontexte = {
            "lauf": lambda: self.als(kern.STAB_AGENT),
            "lauf_aus_sitzung": lambda: self.drin(kern.STAB_AGENT, stab, run="run-1"),
            "architekt": lambda: self.drin(ARCHITEKT, architekt),
            "ohne_marke": lambda: self.drin(kern.STAB_AGENT, ohne),
            "ohne_sitzung": lambda: self.als_sitzung(kern.STAB_AGENT),
            "stab_aus": lambda: self.drin(kern.STAB_AGENT, stab),
        }
        vorher = {name: self.ergebnisse(k) for name, k in kontexte.items()}
        schalten(self, voll())
        for name, k in kontexte.items():
            if name == "stab_aus":
                continue
            with self.subTest(kontext=name):
                self.assertEqual(self.ergebnisse(k), vorher[name])
        for name in ("lauf", "lauf_aus_sitzung", "ohne_marke", "ohne_sitzung"):
            with self.subTest(kontext=name):
                self.assertEqual({z[0] for z in vorher[name] if z[2] == 0} & {"WebFetch", "WebSearch", "Agent", "mcp__fremd__x"}, set())
        gesperrt_aus = [z for z in vorher["stab_aus"] if z[2] == 2]
        self.assertTrue({"WebFetch", "WebSearch", "Agent", "Read", "mcp__fremd__x", "Bash"} <= {z[0] for z in gesperrt_aus}, "ohne Schalter wie heute")
        with self.als(kern.STAB_AGENT):
            self.gesperrt(self.werkzeug("SendMessage", to=ARCHITEKT, message="x"), "nachricht_im_lauf")
            self.gesperrt(self.bash("curl https://example.com"), "verboten_curl")
        with self.drin(ARCHITEKT, architekt):
            self.gesperrt(self.werkzeug("WebFetch", url="https://example.com", prompt="x"), "werkzeug_gesperrt_WebFetch")

    def test_s4_negativ_schalter_unlesbar_heisst_eng(self):
        schalten(self, voll())
        sid = self._sitzung(kern.STAB_AGENT)
        with self.drin(kern.STAB_AGENT, sid):
            self.erlaubt(self.werkzeug("WebFetch", url="https://example.com", prompt="x"))
            with mock.patch.object(backlog, "schalter_an", side_effect=RuntimeError("kaputt")):
                self.assertFalse(guard.Pruefung._stab_voll_an())
                self.gesperrt(self.werkzeug("WebFetch", url="https://example.com", prompt="x"), "werkzeug_gesperrt_WebFetch")
            with mock.patch.object(kern, "stab_sitzung_beleg", side_effect=RuntimeError("kaputt")):
                self.assertFalse(guard.Pruefung(kern.ich(kern.modell()), kern.modell(), str(self.home)).sitzung_voll())


# --- k5: Doku und beide Zustände ---------------------------------------------

class K5BeideZustaende(Sitzung):
    """k5: Die Festlegungen zu Positivliste und VERBOTEN gelten für beide Stände des Schalters: Lauf und Einstellungen der Firma gleich, die Sitzung
    eng (aus) oder voll (an)."""

    def test_s5_positivliste_und_verboten_in_beiden_zustaenden(self):
        firma = self.firma()
        agent, blueprint, m = test_u17l_stab_werkzeuge.stab_teile()
        zustaende = {}
        for an in (False, True):
            if an:
                schalten(self, voll())
            befehl = launcher._befehl("claude", kern.STAB_AGENT, "m", "mcp.json", "stab", 40, 1.0, "Lauf L-1.", None)
            erlaubt = befehl[befehl.index("--allowedTools") + 1].split(",")
            verboten = befehl[befehl.index("--disallowedTools") + 1].split(",")
            with self.subTest(an=an):
                for werkzeug in profile.VERBOTEN:
                    self.assertIn(werkzeug, verboten)
                    self.assertNotIn(werkzeug, erlaubt)
                self.assertEqual(json.loads((self.home / ".claude" / "settings.json").read_text(encoding="utf-8")), firma, "Einstellungen der Firma unverändert")
                self.assertEqual(profile.frontmatter_tools("stab"), [w for w in profile.frontmatter_tools("stab") if w not in profile.VERBOTEN])
                self.assertEqual(profile.stab_sitzung_agent(agent, blueprint, m, True)[kern.STAB_AGENT]["tools"],
                                 profile.frontmatter_tools("stab") + ["ToolSearch", *profile.STAB_NACHRICHTEN_WERKZEUGE], "Variante U17l unverändert")
            zustaende[an] = (befehl, self.starten()["argv"])
        self.assertEqual(zustaende[False][0], zustaende[True][0], "der Lauf ist in beiden Zuständen gleich")
        self.assertNotIn("--agents", zustaende[False][1])
        self.assertNotIn("tools", json.loads(self.wert(zustaende[True][1], "--agents"))[kern.STAB_AGENT])


class K5Doku(FirmaTest):
    """k5: Entscheidungseintrag, OFFEN, Mandat, Agententext, CHANGELOG, SCHNITTSTELLEN."""

    def pruefe_s5_nachtrag_u17t_an_eintrag_117(self):
        text = EINTRAG.read_text(encoding="utf-8")
        self.assertIn("## Nachtrag U17t", text)
        nachtrag = text.split("## Nachtrag U17t", 1)[1]
        for teil in ("„vollwertige Session", "„Voll, Sandbox+Guard (Empf.)“", "U17r-1", "`stab_sitzung_voll`", "`backlog.STAB_SITZUNG_VOLL_SCHALTER`",
                     "Sitzung voll, Lauf eingeschränkt", "ausgeliefert aus", "abtrennbar", "nur der Gründer im eigenen Terminal",
                     "backlog.k9_einschalten_mensch('gruender', 'stab_sitzung_voll',", "backlog.k9_ausschalten_mensch('gruender', 'stab_sitzung_voll',",
                     "`--permission-mode auto`", "`git push`", "`gh`", "`ssh`", "`sudo`", "`.claude/`", "`geruest/`", "`laufzeit/`", "Läufe unverändert",
                     "OFFEN U17t-M1", "Lockert: ja"):
            with self.subTest(teil=teil):
                self.assertIn(teil, nachtrag)
        zeilen = [z for z in nachtrag.splitlines() if "k9_einschalten_mensch('gruender', 'stab_sitzung_voll'" in z and z.strip().startswith("`")]
        self.assertTrue(zeilen, "der Befehl zum Einschalten als eine Zeile")
        self.assertIn("COASE_HOME", zeilen[0])

    def pruefe_s5_offen_u17t(self):
        text = (PLATTFORMEN_ORDNER / "OFFEN.md").read_text(encoding="utf-8")
        self.assertIn("## U17t ", text)
        zeile = next(z for z in text.splitlines() if z.startswith("- U17t-M1,"))
        for teil in ("echten Stab-Sitzung auf Main", "Farben", "/loop 10m", "Auto-Modus", "harten Sperren", "Lauf unverändert", "Wer handelt:"):
            with self.subTest(teil=teil):
                self.assertIn(teil, zeile)

    def test_s5_mandat_und_agententext(self):
        mandat = MANDAT.read_text(encoding="utf-8")
        self.assertIn("Sitzung voll, Lauf eingeschränkt (U17t", mandat)
        absatz = mandat.split("Sitzung voll, Lauf eingeschränkt (U17t", 1)[1].split("\n\n", 1)[0]
        for teil in ("`stab_sitzung_voll`", "ausgeliefert aus", "Auto-Modus", "`git push`", "`sudo`", "Sandbox", "Im Lauf"):
            with self.subTest(mandat=teil):
                self.assertIn(teil, absatz)
        text = regel("Stab-Sitzung des Gründers (VZ-1b, A-177)")
        for teil in ("Sitzung voll, Lauf eingeschränkt (U17t)", "`stab_sitzung_voll`", "alle eingebauten Werkzeuge", "Auto-Modus", "harten Sperren",
                     "Im Lauf bleibt alles eingeschränkt"):
            with self.subTest(regel=teil):
                self.assertIn(teil, text)
        m = kleines_modell()
        agent = next(a for a in m["agents"] if a["id"] == kern.STAB_AGENT)
        blueprint = next(b for b in m["blueprints"] if b["id"] == "stabs-agent")
        self.assertIn(f"- {text}\n", profile.agentendatei(agent, blueprint, m))
        self.assertLess(len(profile.agentendatei(agent, blueprint, m).splitlines()), 60, "erzeugen.MAX_ZEILEN_AGENT")
        mit = sorted(name for name, p in profile.PROFILE.items() if any("Sitzung voll, Lauf eingeschränkt" in r for r in p["regeln"]))
        self.assertEqual(mit, ["stab"])

    def pruefe_s5_changelog_und_schnittstellen(self):
        """U17u (geänderte Erwartung, Muster U17o): Der Eintrag von U17t steht seit U17u nicht mehr ganz oben (neuer Eintrag oben, Rahmen); er steht
        genau einmal und über allen Einträgen vom 13.12."""
        zeilen = (PLATTFORMEN_ORDNER / "CHANGELOG.md").read_text(encoding="utf-8").splitlines()
        eintraege = [i for i, z in enumerate(zeilen) if z.startswith("- 2026-12-14 U17t")]
        self.assertEqual(len(eintraege), 1, "genau ein Eintrag U17t")
        self.assertLess(eintraege[0], next(i for i, z in enumerate(zeilen) if z.startswith("- 2026-12-13 ")), "über den Einträgen vom 13.12.")
        erste = zeilen[eintraege[0]]
        self.assertIn("org-v0.19.18", erste)
        paket = (REPO / "CHANGELOG.md").read_text(encoding="utf-8")
        self.assertIn("U17t", paket.split("## org-v0.19.18", 1)[1].split("\n## ", 1)[0])
        schnitt = (PLATTFORMEN_ORDNER / "SCHNITTSTELLEN.md").read_text(encoding="utf-8")
        self.assertIn("## U17t ", schnitt)
        abschnitt = schnitt.split("## U17t ", 1)[1].split("\n## ", 1)[0]
        for teil in ("`backlog.STAB_SITZUNG_VOLL_SCHALTER`", "`profile.stab_sitzung_voll_agent", "`profile.stab_sitzung_voll_einstellungen",
                     "`launcher._stab_voll", "`launcher.VOLL_QUELLEN`", "`--permission-mode`", "`modus_unbekannt`", "`modus_ohne_volle_sitzung`",
                     "`guard.Pruefung.voll_werkzeug`", "`schreiben_venv`"):
            with self.subTest(teil=teil):
                self.assertIn(teil, abschnitt)


# --- U17u: volle Stab-Sitzung ohne Sicherheitslücken -----------------------------------------------------------------------------------------------
# Nachbesserung U17t nach blinder Prüfung (PRUEFUNG.json zu U17t); Entscheidung des Architekten 14.12.: „Freigegeben werden die Werkzeuge. Alle
# Schutzregeln für Geheimnisse, Gründer-Dateien und Tore bleiben.“ Gruenders Wahl ist die Obergrenze. Alter Stand (U17t): `lesen`, `schreiben` und `suche`
# kehrten in der vollen Sitzung sofort zurück, `VOLL_SCHREIBSCHUTZ` nannte weniger Pfade, Interpreter mit Code oder Skript gingen durch
# (`_voll_interpreter`), `guard.GEHEIM_PFADE` fehlte; jeder Test der Klassen U17u* ist dort rot.

EINTRAG_U17U = "## Nachtrag U17u"


class U17uGuard(test_guard.GuardTest, test_stab_sitzung.SitzungTest):
    """Volle Stab-Sitzung mit Startdatei der Firma; `vergleich` liefert je Aufruf (Exit, Regel) mit Schalter aus und an."""

    def setUp(self):
        super().setUp()
        datei = self.home / "firma"
        datei.write_text("#!/bin/sh\n", encoding="utf-8")
        datei.chmod(0o755)

    def pfad(self, *teile):
        return str(self.home.joinpath(*teile))

    @staticmethod
    def heim(*teile):
        return os.path.join(os.path.expanduser("~"), *teile)

    def aufruf(self, name, eingabe):
        return guard.ausfuehren(json.dumps({"tool_name": name, "tool_input": eingabe, "cwd": str(self.home)}))

    def als_subagent(self, name, **eingabe):
        return guard.ausfuehren(json.dumps({"tool_name": name, "tool_input": eingabe, "cwd": str(self.home), "agent_type": "general-purpose",
                                            "agent_id": "a1b2c3"}))

    def voll_an(self):
        """Schaltet ein und liefert die Kennung einer gültigen Stab-Sitzung."""
        sid = self._sitzung(kern.STAB_AGENT)
        schalten(self, voll())
        return sid

    def vergleich(self, aufrufe):
        """{(Werkzeug, Eingabe): (Exit, Regel)} in der Stab-Sitzung ohne und mit Schalter; prüft, dass die Sitzung mit Schalter voll ist."""
        sid = self._sitzung(kern.STAB_AGENT)

        def lesen():
            ergebnis = {}
            with self.drin(kern.STAB_AGENT, sid):
                for name, eingabe in aufrufe:
                    code, _, fehler = self.aufruf(name, eingabe)
                    ergebnis[(name, json.dumps(eingabe, sort_keys=True))] = (code, fehler.split(":", 1)[0])
            return ergebnis

        aus = lesen()
        schalten(self, voll())
        with self.drin(kern.STAB_AGENT, sid):
            self.assertTrue(guard.Pruefung(kern.ich(kern.modell()), kern.modell(), str(self.home)).sitzung_voll())
        return aus, lesen()


class U17uK1Geheim(U17uGuard):
    """k1 (high): Read, Grep, Glob, LS und NotebookRead prüfen mit Schalter wie ohne: GEHEIM (mit `~/.config/gh`), Verdecktes und `~/.claude`."""

    def lesende(self):
        return (
            ("Read", {"file_path": self.heim(".ssh", "id_ed25519")}, "lesen_geheim"),
            ("Read", {"file_path": self.heim(".ssh", "id_rsa")}, "lesen_geheim"),
            ("Read", {"file_path": self.pfad(".env")}, "lesen_geheim"),
            ("Read", {"file_path": self.pfad("werkstatt", "w", ".env.lokal")}, "lesen_geheim"),
            ("Read", {"file_path": self.pfad("x.key")}, "lesen_geheim"),
            ("Read", {"file_path": self.heim(".aws", "credentials")}, "lesen_geheim"),
            ("Read", {"file_path": self.heim(".git-credentials")}, "lesen_geheim"),
            ("Read", {"file_path": self.pfad(".coase-arbeitsplatz", "schluessel")}, "lesen_geheim"),
            ("Read", {"file_path": self.heim(".config", "gh", "hosts.yml")}, "lesen_geheim"),
            ("Read", {"file_path": self.heim(".claude", "projects", "sitzung.jsonl")}, "lesen_claude_ordner"),
            ("Read", {"file_path": self.pfad("laufzeit", "pruefung", "anker", "a.json")}, "anker_verdeckt"),
            ("Read", {"file_path": self.pfad("sicherung", "umzug", "archiv.tgz")}, "umzug_verdeckt"),
            ("NotebookRead", {"notebook_path": self.heim(".ssh", "n.ipynb")}, "lesen_geheim"),
            ("Grep", {"pattern": "token", "path": self.heim(".config", "gh")}, "lesen_geheim"),
            ("Grep", {"pattern": "token", "path": self.heim(".config"), "glob": "gh/*"}, "suche_umfasst_geheim"),
            ("Grep", {"pattern": "x", "path": self.heim(".claude")}, "lesen_claude_ordner"),
            ("Glob", {"pattern": "**/hosts.yml", "path": self.heim(".config")}, "suche_umfasst_geheim"),
            ("Glob", {"pattern": "*", "path": self.heim(".ssh")}, "lesen_geheim"),
            ("LS", {"path": self.heim(".aws")}, "lesen_geheim"),
            ("LS", {"path": self.heim(".config", "gh")}, "lesen_geheim"),
        )

    def test_s1_config_gh_in_geheim_und_in_der_sandbox(self):
        """Geprüft: `~/.config/gh` stand in `denyRead` der Sandbox, aber nicht in GEHEIM (ein Teil je Muster). Ergänzt als GEHEIM_PFADE."""
        self.assertIn((".config", "gh"), guard.GEHEIM_PFADE)
        sandbox = test_u17f_stab_sitzung.erzeugen_modul().sandbox()
        self.assertIn("~/.config/gh", sandbox["filesystem"]["denyRead"])
        with self.als(kern.STAB_AGENT):  # gilt für jeden Agenten, auch im Lauf
            self.gesperrt(self.werkzeug("Read", file_path=self.heim(".config", "gh", "hosts.yml")), "lesen_geheim")
            self.gesperrt(self.bash(f"cat {self.heim('.config', 'gh', 'hosts.yml')}"), "lesen_geheim")
            self.gesperrt(self.bash("cat ~/.config/gh/hosts.yml"), "lesen_geheim")
            self.gesperrt(self.bash("cat ~/.config/*/hosts.yml"), "lesen_geheim")
            self.gesperrt(self.bash("grep -r oauth ~/.config/gh"), "lesen_geheim")
            # U17v (k1, geänderte Erwartung): `~/.config` als Suchort enthält `~/.config/gh` und ist gesperrt; bis U17u erlaubt (OFFEN U17u-5).
            self.gesperrt(self.werkzeug("Grep", pattern="x", path=self.heim(".config")), "suche_umfasst_geheim")
            self.erlaubt(self.werkzeug("Read", file_path=self.pfad("werkstatt", "w", "gh", "a.md")), "gh allein ist kein Geheimnis")
            self.erlaubt(self.werkzeug("Read", file_path=self.pfad("werkstatt", "w", "config", "gh")), "ohne Punkt kein ~/.config")

    def test_s1_lesende_werkzeuge_in_voller_sitzung_verweigert(self):
        sid = self.voll_an()
        with self.drin(kern.STAB_AGENT, sid):
            for name, eingabe, regel in self.lesende():
                with self.subTest(werkzeug=name, eingabe=eingabe):
                    self.gesperrt(self.aufruf(name, eingabe), regel)
            for befehl in ("cat .env", "cat ~/.ssh/beispiel4_ed25519", "head ~/.config/gh/hosts.yml", "cat sicherung/umzug/archiv.tgz"):
                with self.subTest(bash=befehl):
                    self.gesperrt(self.bash(befehl))
            self.erlaubt(self.werkzeug("Read", file_path=self.pfad("werkstatt", "w", "a.md")), "Gegenprobe")

    def test_s1_mit_schalter_wie_ohne(self):
        aus, an = self.vergleich([(n, e) for n, e, _ in self.lesende()])
        self.assertEqual(an, aus)
        self.assertEqual({k for k, (code, _) in an.items() if code != 2}, set())

    def test_s1_subagent_der_sitzung_liest_nichts_geheimes(self):
        sid = self.voll_an()
        with self.drin(kern.STAB_AGENT, sid):
            self.gesperrt(self.als_subagent("Read", file_path=self.pfad(".env")), "lesen_geheim")
            self.gesperrt(self.als_subagent("Read", file_path=self.heim(".claude", "projects", "x.jsonl")), "lesen_claude_ordner")


class U17uK2Schreibschutz(U17uGuard):
    """k2 (medium): Write, Edit, MultiEdit und NotebookEdit mit dem ganzen SCHREIBSCHUTZ, auch CLAUDE.md, postfach/von-grundstruktur, sicherung/, produkte/."""

    ZIELE = ((("CLAUDE.md",), "schreiben_claude.md"), (("postfach", "von-grundstruktur", "architekt-logbuch.md"), "schreiben_postfach"),
             (("sicherung", "firma.tgz"), "schreiben_sicherung"), (("produkte", "organisation", "README.md"), "schreiben_produkte"),
             (("geruest", "plattformen", "guard.py"), "schreiben_geruest"), (("laufzeit", "konfiguration.json"), "schreiben_laufzeit"),
             ((".claude", "settings.json"), "schreiben_claude"), ((".venv", "x.py"), "schreiben_venv"), ((".mcp.json",), "schreiben_mcp.json"),
             (("firma",), "schreiben_firma"), (("firma.cmd",), "schreiben_firma.cmd"))
    WERKZEUGE = (("Write", "file_path"), ("Edit", "file_path"), ("MultiEdit", "file_path"), ("NotebookEdit", "notebook_path"))

    def aufrufe(self):
        return [(name, {feld: self.pfad(*teile), "content": "x"}) for teile, _ in self.ZIELE for name, feld in self.WERKZEUGE]

    def test_s2_jeder_pfad_des_schreibschutzes_verweigert(self):
        sid = self.voll_an()
        with self.drin(kern.STAB_AGENT, sid):
            for teile, regel in self.ZIELE:
                for name, feld in self.WERKZEUGE:
                    with self.subTest(werkzeug=name, ziel="/".join(teile)):
                        self.gesperrt(self.werkzeug(name, **{feld: self.pfad(*teile), "content": "x"}), regel)
            for befehl, regel in (("echo x > CLAUDE.md", "schreiben_claude.md"), ("cp a sicherung/b", "schreiben_sicherung"),
                                  ("touch produkte/organisation/x", "schreiben_produkte"), ("echo x >> postfach/von-grundstruktur/x.md", "schreiben_postfach")):
                with self.subTest(bash=befehl):
                    self.gesperrt(self.bash(befehl), regel)

    def test_s2_kein_eigener_voll_schreibschutz(self):
        self.assertFalse(hasattr(guard, "VOLL_SCHREIBSCHUTZ"), "kein zweiter Schreibschutz mit weniger Pfaden")
        self.assertIn(("postfach", "von-grundstruktur"), guard.SCHREIBSCHUTZ)
        self.assertIn(("produkte",), guard.SCHREIBSCHUTZ)
        sid = self.voll_an()
        (self.home / "werkstatt" / "S-1" / "organisation").mkdir(parents=True)
        with self.drin(kern.STAB_AGENT, sid):  # Gegenprobe: werkstatt/ bleibt schreibbar, wie heute
            for ziel in (("werkstatt", "w", "a.py"), ("werkstatt", "S-1", "organisation", "README.md")):
                with self.subTest(ziel=ziel):
                    self.erlaubt(self.werkzeug("Write", file_path=self.pfad(*ziel), content="x"))

    def test_s2_mit_schalter_wie_ohne(self):
        aus, an = self.vergleich(self.aufrufe())
        self.assertEqual(an, aus)
        self.assertEqual({k for k, (code, _) in an.items() if code != 2}, set())


class U17uK3Interpreter(U17uGuard):
    """k3 (medium): Interpreter-Code, Skripte, Umgebung und `cli.py` bleiben geprüft; die vier harten Sperren auch verkettet."""

    def datei(self, name, text, ausfuehrbar=False):
        pfad = self.home / "werkstatt" / "w" / name
        pfad.write_text(text, encoding="utf-8")
        if ausfuehrbar:
            pfad.chmod(0o755)
        return f"werkstatt/w/{name}"

    def test_s3_interpreter_code_und_umgebung(self):
        sid = self.voll_an()
        with self.drin(kern.STAB_AGENT, sid):
            for befehl in ("python3 -c \"import subprocess; subprocess.run(['git','push'])\"", "python3 -c 'print(1)'", "perl -e 'system(1)'",
                           "node -e 'x'", "python3 -", "python3 <<EOF\nprint(1)\nEOF", "awk 'BEGIN{system(\"git push\")}'"):
                with self.subTest(befehl=befehl):
                    self.gesperrt(self.bash(befehl))
            self.gesperrt(self.bash("python3 -c \"import subprocess; subprocess.run(['git','push'])\""), "inline_code")
            for befehl, regel in (("env -i python3 werkstatt/w/x.py", "agent_umgebung"), ("unset CLAUDECODE", "agent_umgebung"),
                                  ("env -u COASE_AGENT ls", "coase_zuweisung"), ("COASE_AGENT=x ls", "coase_zuweisung"), ("export CLAUDECODE=", "agent_umgebung"),
                                  ("GIT_DIR=x git status", "git_umgebung")):
                with self.subTest(umgebung=befehl):
                    self.gesperrt(self.bash(befehl), regel)

    def test_s3_skript_mit_git_push_verweigert(self):
        push_sh = self.datei("push.sh", "#!/bin/sh\nls\ngit push origin main\n", ausfuehrbar=True)
        push_py = self.datei("push.py", "import subprocess\nsubprocess.run([\"git\", \"push\", \"origin\", \"main\"])\n")
        sudo_py = self.datei("sudo.py", "import subprocess\nsubprocess.run([\"sudo\", \"ls\"])\n")
        start_py = self.datei("start.py", "#!/usr/bin/env python3\nimport os\nos.system('gh pr create --fill')\n", ausfuehrbar=True)
        ok_py, ok_sh = self.datei("ok.py", "print(1)\n"), self.datei("ok.sh", "ls -l\necho fertig\n")
        sid = self.voll_an()
        with self.drin(kern.STAB_AGENT, sid):
            for befehl, regel in ((f"bash {push_sh}", "git_push"), (f"sh {push_sh}", "git_push"), (f"./{push_sh}", "git_push"),
                                  (f"ls && ./{push_sh}", "git_push"), (f"nohup bash {push_sh}", "git_push"),
                                  (f"python3 {push_py}", "skript_git_push"), (f"timeout 5 python3 {push_py}", "skript_git_push"),
                                  (f"python3 -u {push_py}", "skript_git_push"), (f"python3 {sudo_py}", "skript_verboten_sudo"),
                                  (f"./{start_py}", "skript_verboten_gh"), ("python3 werkstatt/w/fehlt.py", "skript_unklar"),
                                  ("bash werkstatt/w/fehlt.sh", "skript_unklar"), ("./werkstatt/w/.env", "lesen_geheim"),
                                  ("./werkstatt/w/fehlt.sh", "skript_unklar")):
                with self.subTest(befehl=befehl):
                    self.gesperrt(self.bash(befehl), regel)
            for befehl in (f"python3 {ok_py}", f"bash {ok_sh}", f"python3 {ok_py} {push_py}", "python3 -m unittest discover"):
                with self.subTest(gegenprobe=befehl):
                    self.erlaubt(self.bash(befehl))
        self.assertEqual(self.letzter("guard.sperre")["daten"]["regel"], "skript_unklar")

    def test_s3_negativ_ohne_schalter_liest_der_guard_kein_skript(self):
        """Die Prüfung des Skripts gibt es nur in der vollen Sitzung; ohne Schalter bleibt der Guard, wie er war (test_guard: `bash werkstatt/w/x.sh`)."""
        push_py = self.datei("push.py", "import subprocess\nsubprocess.run([\"git\", \"push\"])\n")
        sid = self._sitzung(kern.STAB_AGENT)
        with self.drin(kern.STAB_AGENT, sid):
            self.erlaubt(self.bash(f"python3 {push_py}"))
            self.erlaubt(self.bash("python3 werkstatt/w/fehlt.py"))
        schalten(self, voll())
        with self.drin(kern.STAB_AGENT, sid):
            self.gesperrt(self.bash(f"python3 {push_py}"), "skript_git_push")

    def test_s3_cli_py_als_tor(self):
        sid = self.voll_an()
        with self.drin(kern.STAB_AGENT, sid):
            for befehl, regel in (("python3 geruest/plattformen/cli.py freigabe erteilen A-1 --mensch gruender", "freigabe_nur_mensch"),
                                  (f"python3 {self.pfad('geruest', 'plattformen', 'cli.py')} freigabe ablehnen A-1 --mensch gruender", "freigabe_nur_mensch"),
                                  ("python3 geruest/plattformen/cli.py verwerfen S-1 --grund x", "firma_nur_mensch"),
                                  ("python3 -m cli freigabe erteilen A-1 --mensch gruender", "freigabe_nur_mensch"),
                                  ("python3 -m runpy cli freigabe erteilen A-1", "freigabe_nur_mensch"),
                                  ("env python3 geruest/plattformen/cli.py lauf architekt --als architekt", "firma_als_architekt")):
                with self.subTest(befehl=befehl):
                    self.gesperrt(self.bash(befehl), regel)
            self.erlaubt(self.bash("python3 geruest/plattformen/cli.py status"), "lesend wie ./firma status")

    def test_s3_schalterweg_ueber_code_verweigert(self):
        sid = self.voll_an()
        with self.drin(kern.STAB_AGENT, sid):
            befehl = f"python3 -c \"import backlog; backlog.k9_einschalten_mensch('gruender', '{voll()}', 'x')\""
            self.gesperrt(self.bash(befehl), "inline_code")
            self.gesperrt(self.bash(f"env -i {befehl}"), "agent_umgebung")
            self.nein(backlog.k9_ausschalten_mensch("gruender", voll(), GRUND), "nur_gruender_terminal")
        self.assertTrue(backlog.schalter_an(voll()))

    def test_s3_harte_sperren_auch_verkettet(self):
        sid = self.voll_an()
        with self.drin(kern.STAB_AGENT, sid):
            for befehl, regel in (("ls; git push", "git_push"), ("true && git -C werkstatt/w push origin main", "git_push"), ("git-send-email x", "git_push"),
                                  ("echo $(gh repo list)", "verboten_gh"), ("ls | ssh host", "verboten_ssh"), ("(sudo ls)", "verboten_sudo"),
                                  ("su -", "verboten_su"), ("doas ls", "verboten_doas"), ("scp a host:b", "verboten_scp"), ("sftp host", "verboten_sftp"),
                                  ("pwsh -c x", "verboten_pwsh"), ("xargs sudo ls", "verboten_sudo")):
                with self.subTest(befehl=befehl):
                    self.gesperrt(self.bash(befehl), regel)
            self.erlaubt(self.bash("curl https://example.com"), "Netzprogramme regelt die Sandbox")


class U17uK4Werkzeuge(U17uGuard):
    """k4: Die Werkzeuge bleiben offen; PowerShell (führt Befehle am Guard vorbei aus) bleibt gesperrt."""

    def test_s4_werkzeuge_offen_powershell_gesperrt(self):
        sid = self.voll_an()
        with self.drin(kern.STAB_AGENT, sid):
            for name, eingabe in (("CronCreate", {"cron": "*/10 * * * *", "prompt": "x"}), ("ScheduleWakeup", {"delaySeconds": 600, "prompt": "x"}),
                                  ("Monitor", {"command": "ls"}), ("Workflow", {"name": "x"}),
                                  ("Agent", {"description": "x", "prompt": "x", "subagent_type": "general-purpose"}), ("WebSearch", {"query": "x"}),
                                  ("WebFetch", {"url": "https://example.com", "prompt": "x"}),
                                  ("NotebookEdit", {"notebook_path": self.pfad("werkstatt", "w", "n.ipynb"), "new_source": "x"}),
                                  ("SendMessage", {"to": ARCHITEKT, "message": "U17u"}), ("ListAgents", {}), ("mcp__fremd__werkzeug", {})):
                with self.subTest(werkzeug=name):
                    self.erlaubt(self.aufruf(name, eingabe))
            self.gesperrt(self.aufruf("PowerShell", {"command": "Get-ChildItem"}), "werkzeug_gesperrt_PowerShell")
            self.gesperrt(self.aufruf("Monitor", {"command": "cat .env"}), "lesen_geheim")


class U17uK5Subagent(U17uGuard):
    """k5: Ein Subagent der vollen Sitzung darf SendMessage nutzen (mit Nachweis), mit denselben Schutzregeln wie die Sitzung."""

    def test_s5_subagent_sendmessage_mit_nachweis_und_schutzregeln(self):
        sid = self.voll_an()
        with self.drin(kern.STAB_AGENT, sid):
            self.erlaubt(self.als_subagent("SendMessage", to=ARCHITEKT, message="vom Subagenten"))
            self.gesperrt(self.als_subagent("Write", file_path=self.pfad("CLAUDE.md"), content="x"), "schreiben_claude.md")
            self.gesperrt(self.als_subagent("Bash", command="python3 -c 'x'"), "inline_code")
        nachweise = [e for e in self.kette() if e["art"] == "guard.nachricht"]
        self.assertEqual([e["daten"]["an"] for e in nachweise], [ARCHITEKT])
        self.assertEqual(nachweise[0]["daten"]["auszug"], "vom Subagenten")


class U17uDoku(FirmaTest):
    """k4, k5, k6: Eintrag 117 (Nachtrag U17u), OFFEN, SCHNITTSTELLEN, Mandat, Agententext, CHANGELOG."""

    def pruefe_s6_nachtrag_u17u_an_eintrag_117(self):
        text = EINTRAG.read_text(encoding="utf-8")
        self.assertIn(EINTRAG_U17U, text)
        nachtrag = text.split(EINTRAG_U17U, 1)[1]
        for teil in ("„Freigegeben werden die **Werkzeuge**", "Obergrenze", "Offen mit Schalter", "Bleibt mit Schalter", "`~/.config/gh`",
                     "`guard.GEHEIM_PFADE`", "SCHREIBSCHUTZ", "`CLAUDE.md`", "`postfach/von-grundstruktur/`", "`sicherung/`", "`produkte/`", "`inline_code`",
                     "`agent_umgebung`", "`cli.py`", "`skript_unklar`", "`skript_git_push`", "PowerShell", "Begründung (k4)", "Exfiltration", "k1 und k3",
                     "Subagenten der vollen Sitzung dürfen SendMessage", "`--permission-mode`", "sonst `auto`", "Lockert: ja", "OFFEN U17u-M1"):
            with self.subTest(teil=teil):
                self.assertIn(teil, nachtrag)

    def pruefe_s6_offen_u17u(self):
        text = (PLATTFORMEN_ORDNER / "OFFEN.md").read_text(encoding="utf-8")
        self.assertIn("## U17u ", text)
        abschnitt = text.split("## U17u ", 1)[1].split("\n## ", 1)[0]
        zeile = next(z for z in abschnitt.splitlines() if z.startswith("- U17u-M1,"))
        for teil in ("echten Stab-Sitzung auf Main", "`lesen_geheim`", "`skript_git_push`", "Wer handelt:"):
            with self.subTest(teil=teil):
                self.assertIn(teil, zeile)
        self.assertTrue(any(z.startswith("- U17u-2,") and "Wer handelt:" in z for z in abschnitt.splitlines()), "Grenze der Skriptprüfung")

    def test_s6_schnittstellen_u17u(self):
        schnitt = (PLATTFORMEN_ORDNER / "SCHNITTSTELLEN.md").read_text(encoding="utf-8")
        self.assertIn("## U17u ", schnitt)
        abschnitt = schnitt.split("## U17u ", 1)[1].split("\n## ", 1)[0]
        for teil in ("`guard.GEHEIM_PFADE`", "`guard.VOLL_VERBOTEN`", "`guard.VOLL_PUSH`", "`guard.VOLL_WERKZEUG_GESPERRT`", "`guard.SKRIPT_MARKEN`",
                     "`Pruefung._skript`", "`Pruefung._inhalt`", "`suche_umfasst_geheim`", "`skript_unklar`", "`skript_git_push`", "`skript_verboten_<name>`",
                     "`VOLL_SCHREIBSCHUTZ` entfällt"):
            with self.subTest(teil=teil):
                self.assertIn(teil, abschnitt)

    def test_s6_mandat_und_agententext(self):
        absatz = MANDAT.read_text(encoding="utf-8").split("Sitzung voll, Lauf eingeschränkt (U17t", 1)[1].split("\n\n", 1)[0]
        for teil in ("U17u", "Geheimnisse", "`CLAUDE.md`", "Code im Befehl", "Skripte", "`cli.py`"):
            with self.subTest(mandat=teil):
                self.assertIn(teil, absatz)
        text = regel("Stab-Sitzung des Gründers (VZ-1b, A-177)").split("Sitzung voll, Lauf eingeschränkt (U17t)", 1)[1]
        for teil in ("U17u", "Geheimnisse", "`CLAUDE.md`", "`inline_code`", "Skripte", "`cli.py`"):
            with self.subTest(regel=teil):
                self.assertIn(teil, text)
        for alt in ("sperrt hier nur noch die harten Sperren: Write, Edit und NotebookEdit auf `.claude/`, `geruest/`, `laufzeit/`",):
            self.assertNotIn(alt, text)

    def pruefe_s5_changelog_berichtigt(self):
        """U17v (geänderte Erwartung, Muster U17o): Der Eintrag von U17u steht seit U17v nicht mehr ganz oben (neuer Eintrag oben, Rahmen); er steht
        genau einmal und über allen Einträgen vom 13.12."""
        zeilen = (PLATTFORMEN_ORDNER / "CHANGELOG.md").read_text(encoding="utf-8").splitlines()
        eintraege = [i for i, z in enumerate(zeilen) if z.startswith("- 2026-12-14 U17u")]
        self.assertEqual(len(eintraege), 1, "genau ein Eintrag U17u")
        self.assertLess(eintraege[0], next(i for i, z in enumerate(zeilen) if z.startswith("- 2026-12-13 ")), "über den Einträgen vom 13.12.")
        self.assertIn("org-v0.19.18", zeilen[eintraege[0]])
        u17t = next(z for z in zeilen if z.startswith("- 2026-12-14 U17t"))
        self.assertNotIn("Bestehende Tests unverändert.", u17t)
        self.assertIn("Berichtigt mit U17u", u17t)
        paket = (REPO / "CHANGELOG.md").read_text(encoding="utf-8")
        self.assertIn("U17u", paket.split("## org-v0.19.18", 1)[1].split("\n## ", 1)[0])


# --- U17v: letzte Nachbesserung nach blinder Prüfung U17u --------------------------------------------------------------------------------------------
# Grundlage: Gruenders Wahl „Voll, Sandbox+Guard“ und PRUEFUNG.json zu U17u; Entscheidung des Architekten 14.12.: Die Skriptprüfung bleibt eine Hürde nach
# bestem Bemühen, die tragende Schranke gegen push, gh und ssh ist die Sandbox ohne Anmeldedaten; Werkzeuge außerhalb der Sandbox erreichen Geheimnisse nie.
# Alter Stand (U17u): `Pruefung._suchort`, `guard.SUCHE_HOECHSTENS`, `skript_nullbyte`, `skript_in_der_zeile_geschrieben` und `guard.CODE_OPTIONEN` fehlen,
# LS und Grep auf `~/.config` und LS auf HOME gingen durch, ein Skript mit Nullbyte blieb ungelesen, der Hinweis `skript_unklar` empfahl Write;
# jeder Test der Klassen U17v* ist dort rot.

EINTRAG_U17V = "## Nachtrag U17v"


class U17vGuard(U17uGuard):
    """HOME zeigt auf einen eigenen Temp-Ordner mit `~/.ssh`, `~/.config/gh/hosts.yml` und `~/.claude` (wie U7ba), nie auf das echte HOME."""

    def setUp(self):
        super().setUp()
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.heim_ordner = Path(temp.name).resolve()
        heim = mock.patch.dict(os.environ, {"HOME": str(self.heim_ordner)})
        heim.start()
        self.addCleanup(heim.stop)
        for datei in (".ssh/id_ed25519", ".config/gh/hosts.yml", ".config/x.txt", ".claude/settings.json", "notiz.txt"):
            ziel = self.heim_ordner / datei
            ziel.parent.mkdir(parents=True, exist_ok=True)
            ziel.write_text("x", encoding="utf-8")

    def datei(self, name, inhalt, ausfuehrbar=False):
        pfad = self.home / "werkstatt" / "w" / name
        pfad.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(inhalt, bytes):
            pfad.write_bytes(inhalt)
        else:
            pfad.write_text(inhalt, encoding="utf-8")
        if ausfuehrbar:
            pfad.chmod(0o755)
        return f"werkstatt/w/{name}"

    def in_beiden_zustaenden(self, pruefen):
        """`pruefen()` ohne Schalter (im Lauf und in der Stab-Sitzung) und mit Schalter (volle Stab-Sitzung)."""
        sid = self._sitzung(kern.STAB_AGENT)
        for kontext in (lambda: self.als(kern.STAB_AGENT), lambda: self.drin(kern.STAB_AGENT, sid)):
            with self.subTest(schalter="aus"), kontext():
                pruefen()
        schalten(self, voll())
        with self.drin(kern.STAB_AGENT, sid):
            self.assertTrue(guard.Pruefung(kern.ich(kern.modell()), kern.modell(), str(self.home)).sitzung_voll())
            with self.subTest(schalter="an"):
                pruefen()


class U17vK1Suchort(U17vGuard):
    """k1 (Pflicht): Grep, Glob und LS verweigern jeden Suchort, der einen Geheimpfad enthält oder selbst einer ist, mit und ohne Schalter."""

    def test_s1_geheimpfade_umfassen_die_liste_der_story(self):
        """GEHEIM und GEHEIM_PFADE nennen mindestens `~/.ssh`, `~/.aws`, `~/.gnupg`, `~/.config/gh`, `~/.netrc`, `~/.git-credentials`, `.env`, `*.key`;
        `~/.claude` kommt dazu (`_geheim_im_heim`)."""
        for muster in (".ssh", ".aws", ".gnupg", ".netrc", ".git-credentials", ".env", "*.key"):
            with self.subTest(muster=muster):
                self.assertIn(muster, guard.GEHEIM)
        self.assertIn((".config", "gh"), guard.GEHEIM_PFADE)
        pruefung = guard.Pruefung(kern.ich(kern.modell()), kern.modell(), str(self.home))
        heim = pruefung._teile(str(self.heim_ordner))
        geheim = pruefung._geheim_im_heim()
        for teile in ((".ssh",), (".aws",), (".gnupg",), (".config", "gh"), (".netrc",), (".git-credentials",), (".claude",), (".env",)):
            with self.subTest(heim=teile):
                self.assertIn(heim + list(teile), geheim)

    def test_s1_grep_glob_ls_ueber_geheimpfaden_verweigert(self):
        h = str(self.heim_ordner)

        def pruefen():
            for name, eingabe, regel in (
                ("Grep", {"pattern": "oauth", "path": f"{h}/.config", "glob": "hosts.yml"}, "suche_umfasst_geheim"),
                ("Grep", {"pattern": "oauth", "path": h}, None),
                ("Grep", {"pattern": "oauth", "path": "~"}, None),
                ("Grep", {"pattern": "oauth", "path": str(self.heim_ordner.parent)}, None),  # wie `/home` über `/home/<benutzer>`
                ("Grep", {"pattern": "oauth", "path": "/"}, None),
                ("Glob", {"pattern": "**/hosts.yml", "path": h}, None),
                ("Glob", {"pattern": "notiz.txt", "path": h}, "suche_umfasst_geheim"),
                ("Glob", {"pattern": "hosts.yml", "path": f"{h}/.config"}, "suche_umfasst_geheim"),
                ("LS", {"path": f"{h}/.config"}, "suche_umfasst_geheim"),
                ("LS", {"path": h}, "suche_umfasst_geheim"),
                ("LS", {"path": str(self.heim_ordner.parent)}, "suche_umfasst_geheim"),
            ):
                with self.subTest(werkzeug=name, eingabe=eingabe):
                    self.gesperrt(self.aufruf(name, eingabe), regel)
            for name, eingabe in (("Grep", {"pattern": "x", "path": self.pfad("werkstatt", "w")}), ("Glob", {"pattern": "**/*.md", "path": self.pfad("werkstatt", "w")}),
                                  ("LS", {"path": self.pfad("werkstatt", "w")}), ("Read", {"file_path": f"{h}/.config/x.txt"})):
                with self.subTest(gegenprobe=name):
                    self.erlaubt(self.aufruf(name, eingabe), "im Firmenordner ohne Geheimpfade")

        self.datei("a.md", "x")
        self.in_beiden_zustaenden(pruefen)

    def test_s1_geheimpfad_im_suchort_der_firma(self):
        """`.env`, `*.key` und ein Symlink auf `~/.ssh` in einem Ordner der Firma: Grep darüber, Glob mit `**` darüber und LS auf den Ordner verweigert."""
        self.datei("a.md", "x")
        self.datei("unter/.env", "TOKEN=x")
        self.datei("schluessel/a.key", "x")
        (self.home / "werkstatt" / "v").mkdir()
        (self.home / "werkstatt" / "v" / "verweis").symlink_to(self.heim_ordner / ".ssh", target_is_directory=True)

        def pruefen():
            for name, eingabe in (("Grep", {"pattern": "TOKEN", "path": self.pfad("werkstatt", "w")}),
                                  ("Grep", {"pattern": "TOKEN", "path": self.pfad("werkstatt", "w"), "glob": "*.md"}),
                                  ("Glob", {"pattern": "**/*", "path": self.pfad("werkstatt", "w")}),
                                  ("Glob", {"pattern": "*/*", "path": self.pfad("werkstatt", "w")}),
                                  ("LS", {"path": self.pfad("werkstatt", "w", "unter")}),
                                  ("LS", {"path": self.pfad("werkstatt", "w", "schluessel")}),
                                  ("Grep", {"pattern": "x", "path": self.pfad("werkstatt", "v")}),
                                  ("LS", {"path": self.pfad("werkstatt", "v")})):
                with self.subTest(werkzeug=name, eingabe=eingabe):
                    self.gesperrt(self.aufruf(name, eingabe), "suche_umfasst_geheim")
            for name, eingabe in (("Glob", {"pattern": "*.md", "path": self.pfad("werkstatt", "w")}), ("Read", {"file_path": self.pfad("werkstatt", "w", "a.md")})):
                with self.subTest(gegenprobe=name):
                    self.erlaubt(self.aufruf(name, eingabe), "das Muster reicht nicht bis zum Geheimpfad")

        self.in_beiden_zustaenden(pruefen)

    def test_s1_negativ_zu_grosser_suchort_verweigert(self):
        for i in range(5):
            self.datei(f"d{i}.md", "x")
        with mock.patch.object(guard, "SUCHE_HOECHSTENS", 3), self.als(kern.STAB_AGENT):
            self.gesperrt(self.werkzeug("Grep", pattern="x", path=self.pfad("werkstatt", "w")), "suche_zu_gross_nenne_engeren_pfad")
        with self.als(kern.STAB_AGENT):
            self.erlaubt(self.werkzeug("Grep", pattern="x", path=self.pfad("werkstatt", "w")), "Gegenprobe ohne Grenze")
        self.assertIn("suche_zu_gross_nenne_engeren_pfad", guard.HINWEISE)


class U17vK2Nullbyte(U17vGuard):
    """k2: Ein Skript mit `#!` oder Shell-Endung bleibt mit Nullbyte ein Skript; der Guard startet es nicht (`skript_nullbyte`, mit Grund)."""

    def test_s2_skript_mit_nullbyte_verweigert(self):
        mit_zeile = self.datei("nul.sh", b"#!/bin/sh\n# \0\ngit push origin main\n", ausfuehrbar=True)
        ohne_endung = self.datei("nulskript", b"#!/bin/sh\n# \0\nls\n", ausfuehrbar=True)
        nur_endung = self.datei("nur.sh", b"ls\n# \0\n", ausfuehrbar=True)
        fuer_bash = self.datei("bash.sh", b"# \0\nls\n")
        programm = self.datei("programm", b"\x7fELF\0\0\0\0", ausfuehrbar=True)
        sid = self.voll_an()
        with self.drin(kern.STAB_AGENT, sid):
            for befehl in (f"./{mit_zeile}", f"./{ohne_endung}", f"./{nur_endung}", f"bash {fuer_bash}", f"sh {nur_endung}", f"nohup ./{mit_zeile}",
                           f"ls && ./{ohne_endung}"):
                with self.subTest(befehl=befehl):
                    code, _, fehler = self.bash(befehl)
                    self.assertEqual(code, 2, befehl)
                    self.assertTrue(fehler.startswith("REFUSED skript_nullbyte:"), fehler)
                    self.assertIn("Nullbyte", fehler, "mit Grund")
            self.erlaubt(self.bash(f"./{programm}"), "ein Programm ohne `#!` und ohne Shell-Endung bleibt ungelesen")
        self.assertEqual(self.letzter("guard.sperre")["daten"]["regel"], "skript_nullbyte")


class U17vK3SelbeZeile(U17vGuard):
    """k3 (high): Hinweis ehrlich; ein Skript, auf das dieselbe Zeile schreibt, startet nicht (`skript_in_der_zeile_geschrieben`)."""

    def test_s3_hinweis_empfiehlt_kein_write(self):
        hinweis = guard.HINWEISE["skript_unklar"]
        for alt in ("Write", "zuerst an", "eigenen Aufruf"):
            with self.subTest(alt=alt):
                self.assertNotIn(alt, hinweis)
        for teil in ("nach bestem Bemühen", "Sandbox"):
            with self.subTest(teil=teil):
                self.assertIn(teil, hinweis)
        self.assertIn("skript_in_der_zeile_geschrieben", guard.HINWEISE)

    def test_s3_zeile_schreibt_das_skript_das_sie_startet(self):
        ok = self.datei("ok.sh", "#!/bin/sh\nls -l\n", ausfuehrbar=True)
        py = self.datei("ok.py", "print(1)\n")
        self.datei("vorlage", "ls\n")
        sid = self.voll_an()
        with self.drin(kern.STAB_AGENT, sid):
            for befehl in (f"echo 'git push' > {ok}; ./{ok}", f"echo 'git push' >> {ok} && bash {ok}", f"cp werkstatt/w/vorlage {ok} && ./{ok}",
                           f"mv werkstatt/w/vorlage {ok}; sh {ok}", f"echo x | tee {ok}; ./{ok}", f"sed -i s/ls/x/ {ok} && ./{ok}",
                           f"ln -sf vorlage {ok}; ./{ok}", f"./{ok}; echo 'git push' >> {ok}", f"for i in 1 2; do ./{ok}; cp werkstatt/w/vorlage {ok}; done",
                           f"cd werkstatt/w && echo x > ok.sh && ./ok.sh", f"echo 'x' > {py} && python3 {py}", f"echo x > werkstatt/w/neu.sh; bash werkstatt/w/neu.sh",
                           f"timeout 5 cp werkstatt/w/vorlage {ok}; ./{ok}"):
                with self.subTest(befehl=befehl):
                    self.gesperrt(self.bash(befehl), "skript_in_der_zeile_geschrieben", befehl)
            for befehl in (f"chmod +x {ok} && ./{ok}", f"echo x > werkstatt/w/log.txt; ./{ok}", f"cat {ok}; ./{ok}", f"timeout 5 ./{ok}",
                           f"./{ok} > werkstatt/w/ausgabe.txt", f"python3 {py} werkstatt/w/vorlage"):
                with self.subTest(gegenprobe=befehl):
                    self.erlaubt(self.bash(befehl), befehl)
        self.assertEqual(self.letzter("guard.sperre")["daten"]["regel"], "skript_in_der_zeile_geschrieben")


class U17vK4Interpreter(U17vGuard):
    """k4: RemoteTrigger und PushNotification bleiben mit Schalter frei; Optionen mit Wert verschieben die Skripterkennung nicht."""

    def test_s4_remotetrigger_und_pushnotification_mit_schalter_frei(self):
        sid = self.voll_an()
        with self.drin(kern.STAB_AGENT, sid):
            for name, eingabe in (("RemoteTrigger", {"action": "list"}), ("PushNotification", {"message": "U17v"})):
                with self.subTest(werkzeug=name):
                    self.erlaubt(self.aufruf(name, eingabe))
        for name in ("RemoteTrigger", "PushNotification"):  # ohne Schalter verboten wie bisher (Lauf: `--disallowedTools`, Einstellungen: `deny`)
            with self.subTest(verboten=name):
                self.assertIn(name, profile.VERBOTEN)

    def test_s4_optionen_mit_wert_verschieben_die_skripterkennung_nicht(self):
        boese = self.datei("boese.js", "require('child_process').execSync('git push origin main')\n")
        ok = self.datei("ok.js", "console.log(1)\n")
        vorab = self.datei("vorab.js", "module.exports = 1\n")
        sid = self.voll_an()
        with self.drin(kern.STAB_AGENT, sid):
            for befehl, regel in ((f"node --require ./{vorab} {boese}", "skript_git_push"), (f"node --require=./{boese} {ok}", "skript_git_push"),
                                  (f"node --import ./{boese} {ok}", "skript_git_push"), (f"node --loader ./{vorab} {boese}", "skript_git_push"),
                                  (f"node --title x {boese}", "skript_git_push"), (f"node --stack-size 100 {boese}", "skript_git_push"),
                                  (f"node --title x -e 'require(1)'", "inline_code"), (f"node --title {ok} {boese}", "skript_git_push"),
                                  (f"perl -I werkstatt/w {boese}", "skript_git_push")):
                with self.subTest(befehl=befehl):
                    self.gesperrt(self.bash(befehl), regel, befehl)
            for befehl in (f"node --require ./{vorab} {ok}", f"node {ok}", f"node --stack-size 100 {ok}", f"python3 -W ignore {ok}"):
                with self.subTest(gegenprobe=befehl):
                    self.erlaubt(self.bash(befehl), befehl)


class U17vDoku(FirmaTest):
    """k3, k4, k5: Nachtrag U17v an Eintrag 117, OFFEN (U17u-2 ehrlich, U17v-M1), SCHNITTSTELLEN, CHANGELOG."""

    def pruefe_s5_nachtrag_u17v_an_eintrag_117(self):
        text = EINTRAG.read_text(encoding="utf-8")
        self.assertIn(EINTRAG_U17V, text)
        nachtrag = text.split(EINTRAG_U17V, 1)[1]
        for teil in ("nach bestem Bemühen", "Sandbox ohne Anmeldedaten", "`denyRead`", "`~/.ssh`", "`~/.config/gh`", "`~/.git-credentials`", "`~/.netrc`",
                     "U17t-M1", "`stab_sitzung_voll`", "`suche_umfasst_geheim`", "`skript_nullbyte`", "`skript_in_der_zeile_geschrieben`", "`make`",
                     "`npm run`", "mehrzeilige", "`node --require`", "RemoteTrigger und PushNotification: mit Schalter frei", "mit und ohne Schalter",
                     "OFFEN U17v-M1", "Lockert: nein"):
            with self.subTest(teil=teil):
                self.assertIn(teil, nachtrag)

    def pruefe_s5_offen_u17u_2_ehrlich_und_u17v_m1(self):
        text = (PLATTFORMEN_ORDNER / "OFFEN.md").read_text(encoding="utf-8")
        zeile = next(z for z in text.split("## U17u ", 1)[1].split("\n## ", 1)[0].splitlines() if z.startswith("- U17u-2,"))
        for teil in ("nach bestem Bemühen", "`make`", "`npm run`", "mehrzeilige", "Sandbox ohne Anmeldedaten", "U17t-M1", "`stab_sitzung_voll`", "Wer handelt:"):
            with self.subTest(u17u_2=teil):
                self.assertIn(teil, zeile)
        self.assertIn("## U17v ", text)
        abschnitt = text.split("## U17v ", 1)[1].split("\n## ", 1)[0]
        m1 = next(z for z in abschnitt.splitlines() if z.startswith("- U17v-M1,"))
        for teil in ("Wegwerf-Kopie", "`git push`", "`gh auth status`", "kein Token", "Read und Grep auf `~/.ssh` und `~/.config/gh`", "Wer handelt:"):
            with self.subTest(m1=teil):
                self.assertIn(teil, m1)

    def test_s5_schnittstellen_u17v(self):
        schnitt = (PLATTFORMEN_ORDNER / "SCHNITTSTELLEN.md").read_text(encoding="utf-8")
        self.assertIn("## U17v ", schnitt)
        abschnitt = schnitt.split("## U17v ", 1)[1].split("\n## ", 1)[0]
        for teil in ("`Pruefung._suchort`", "`guard.SUCHE_HOECHSTENS`", "`suche_umfasst_geheim`", "`suche_zu_gross_nenne_engeren_pfad`", "`skript_nullbyte`",
                     "`guard.SKRIPT_ENDUNGEN`", "`skript_in_der_zeile_geschrieben`", "`guard.CODE_OPTIONEN`", "RemoteTrigger", "PushNotification"):
            with self.subTest(teil=teil):
                self.assertIn(teil, abschnitt)

    def pruefe_s5_changelog_u17v(self):
        """U17w (geänderte Erwartung, Muster U17o): Der Eintrag von U17v steht seit U17w nicht mehr ganz oben (neuer Eintrag oben, Rahmen); er steht
        genau einmal und über allen Einträgen vom 13.12."""
        zeilen = (PLATTFORMEN_ORDNER / "CHANGELOG.md").read_text(encoding="utf-8").splitlines()
        eintraege = [i for i, z in enumerate(zeilen) if z.startswith("- 2026-12-14 U17v")]
        self.assertEqual(len(eintraege), 1, "genau ein Eintrag U17v")
        self.assertLess(eintraege[0], next(i for i, z in enumerate(zeilen) if z.startswith("- 2026-12-13 ")), "über den Einträgen vom 13.12.")
        self.assertIn("org-v0.19.18", zeilen[eintraege[0]])
        paket = (REPO / "CHANGELOG.md").read_text(encoding="utf-8")
        self.assertIn("U17v", paket.split("## org-v0.19.18", 1)[1].split("\n## ", 1)[0])


# --- U17w: volle Stab-Sitzung bekommt die Firmenwerkzeuge (MCP), Patch 0.19.19 ------------------------------------------------------------------------
# Grundlage: Auftrag des Architekten auf Main (14.12.), Gruender per Klick „Nur Fix, Schalter bleibt“. Befund: `_stab_voll` startet mit
# `--setting-sources user,local` ohne `--mcp-config`; `.mcp.json` (Projekt-Scope) lädt claude so nicht, unter der vollen Sitzung lief kein MCP-Prozess.
# Alter Stand (U17v): `_stab_voll` schreibt keine MCP-Datei, argv ohne `--strict-mcp-config` und `--mcp-config`, `profile.mcp_server` fehlt, `_marken`
# hält `<sitzung>.mcp.json` für eine Marke; jeder Test der Klassen U17w* ist dort rot (Begründung je Test in Ergebnisdatei der Umsetzung).

MCP = ".mcp.json"


class U17wSitzung(Sitzung):
    """Wie `Sitzung.starten`, liest dazu die MCP-Datei aus `--mcp-config` und den Inhalt von laufzeit/sitzungen_aktiv während claude läuft."""

    def starten(self, agent=kern.STAB_AGENT, modus=None):
        gesehen = {}

        def claude(argv, **_):
            gesehen["argv"] = list(argv)
            ordner = kern.laufzeit() / "sitzungen_aktiv"
            gesehen["dateien"] = sorted(p.name for p in ordner.iterdir()) if ordner.exists() else []
            if "--settings" in argv:
                pfad = Path(argv[argv.index("--settings") + 1])
                gesehen["pfad"] = pfad
                gesehen["einstellungen"] = json.loads(pfad.read_text(encoding="utf-8"))
            if "--mcp-config" in argv:
                pfad = Path(argv[argv.index("--mcp-config") + 1])
                gesehen["mcp_pfad"] = pfad
                gesehen["mcp"] = json.loads(pfad.read_text(encoding="utf-8"))
                gesehen["mcp_rechte"] = stat.S_IMODE(pfad.stat().st_mode)
            return subprocess.CompletedProcess(argv, 0)

        with self.als(None), mock.patch.object(launcher.subprocess, "run", side_effect=claude):
            self.ok(launcher.interaktiv(agent, "gruender", modus) if modus is not None else launcher.interaktiv(agent))
        return gesehen

    def firma_mit(self, **felder):
        """Einstellungen der Firma mit geänderten Feldern (None entfernt das Feld)."""
        werte = self.firma()
        for name, wert in felder.items():
            if wert is None:
                werte.pop(name, None)
            else:
                werte[name] = wert
        (self.home / ".claude" / "settings.json").write_text(json.dumps(werte, ensure_ascii=False), encoding="utf-8")
        return werte

    def eng(self, gesehen):
        """Die Sitzung startete eng (wie ohne Schalter), ohne MCP-Datei und ohne Kopie der Einstellungen."""
        argv = gesehen["argv"]
        for option in ("--setting-sources", "--strict-mcp-config", "--mcp-config", "--permission-mode"):
            self.assertNotIn(option, argv)
        self.assertEqual(argv[-1], profile.STAB_AUFTAKT)
        self.assertEqual([d for d in gesehen["dateien"] if d.endswith(MCP) or d.endswith(".settings.json")], [])


class U17wK1McpDatei(U17wSitzung):
    """k1: Mit Schalter startet die Stab-Sitzung mit `--strict-mcp-config --mcp-config <Datei>`, Datei 0600 neben der Kopie der Einstellungen, mit genau
    den Firmenservern der engen Sitzung und der Umgebung wie im Lauf, und wird am Ende aufgeräumt wie die Kopie."""

    def test_s1_volle_sitzung_mit_mcp_datei_der_firmenserver(self):
        firma = self.firma()
        schalten(self, voll())
        gesehen = self.starten()
        argv = gesehen["argv"]
        sitzung = argv[4]
        self.assertEqual(argv.count("--strict-mcp-config"), 1)
        self.assertEqual(argv.count("--mcp-config"), 1)
        self.assertEqual(argv[argv.index("--strict-mcp-config") + 1], "--mcp-config")
        self.assertEqual(self.wert(argv, "--setting-sources"), launcher.VOLL_QUELLEN, "weiter die volle Sitzung")
        pfad = gesehen["mcp_pfad"]
        self.assertEqual(pfad.parent, gesehen["pfad"].parent, "neben der Kopie der Einstellungen")
        self.assertEqual(pfad.parent, kern.laufzeit() / "sitzungen_aktiv")
        self.assertEqual(pfad.name, f"{sitzung}{MCP}")
        self.assertEqual(gesehen["mcp_rechte"], 0o600)
        server = gesehen["mcp"]["mcpServers"]
        self.assertEqual(sorted(server), sorted(firma["enabledMcpjsonServers"]), "genau die Liste der engen Sitzung")
        self.assertEqual(sorted(server), sorted(profile.PLATTFORMEN))
        self.assertIn("pruefung", server)
        skript = str(Path(launcher.__file__).resolve().parent / "server.py")
        for name, eintrag in server.items():
            with self.subTest(server=name):
                self.assertEqual(eintrag, {"type": "stdio", "command": sys.executable, "args": [skript, name],
                                           "env": {"COASE_HOME": str(kern.home()), "COASE_AGENT": kern.STAB_AGENT, "COASE_SITZUNG": sitzung}})
        self.assertEqual(argv[-1], profile.STAB_AUFTAKT)
        self.assertFalse(pfad.exists(), "am Ende gelöscht wie die Kopie")
        self.assertFalse(gesehen["pfad"].exists())

    def test_s1_aus_derselben_quelle_wie_laeufe(self):
        """Gebaut mit `profile.mcp_server`, dem Baustein von `profile.mcp_konfig`: je Server derselbe Eintrag wie in der Konfiguration eines Laufs, nur
        die Umgebung ist die der Sitzung (COASE_SITZUNG statt COASE_RUN und COASE_INSTANZ)."""
        self.firma()
        schalten(self, voll())
        with mock.patch.object(profile, "mcp_server", wraps=profile.mcp_server) as baustein:
            gesehen = self.starten()
        self.assertEqual(baustein.call_count, 1)
        sitzung = gesehen["argv"][4]
        umgebung = {"COASE_HOME": str(kern.home()), "COASE_AGENT": kern.STAB_AGENT, "COASE_SITZUNG": sitzung}
        ordner = Path(launcher.__file__).resolve().parent
        for name, eintrag in gesehen["mcp"]["mcpServers"].items():
            profilname = next(p for p in profile.PROFILE if name in profile.PROFILE[p]["plattformen"])
            with self.subTest(server=name, profil=profilname):
                self.assertEqual(eintrag, profile.mcp_konfig(profilname, sys.executable, ordner, umgebung)["mcpServers"][name])
        lauf = profile.mcp_konfig("stab", sys.executable, ordner, {"COASE_HOME": "h", "COASE_AGENT": "a", "COASE_RUN": "r", "COASE_INSTANZ": "i"})
        self.assertEqual(lauf, profile.mcp_server(profile.PROFILE["stab"]["plattformen"], sys.executable, ordner,
                                                  {"COASE_HOME": "h", "COASE_AGENT": "a", "COASE_RUN": "r", "COASE_INSTANZ": "i"}), "Läufe unverändert")

    def test_s1_aufraeumen_wie_das_overlay(self):
        """Eine abgerissene Sitzung verliert mit der Marke auch ihre MCP-Datei; eine MCP-Datei ohne Marke wird ohne Eintrag entfernt und ist keine Marke."""
        ordner = kern.laufzeit() / "sitzungen_aktiv"
        ordner.mkdir(parents=True, exist_ok=True)
        tot = {"agent": kern.STAB_AGENT, "sitzung": "s-tot", "launcher_pid": 999999999, "launcher_start": "x", "launcher_start_genau": "bsd:1.000000"}
        (ordner / "s-tot.json").write_text(json.dumps(tot), encoding="utf-8")
        for name in ("s-tot.settings.json", f"s-tot{MCP}", f"s-ohne{MCP}"):
            (ordner / name).write_text("{}", encoding="utf-8")
        self.assertEqual([d.name for d, _ in launcher._marken()], ["s-tot.json"], "eine MCP-Datei ist keine Marke")
        with self.als(None):
            self.assertEqual(launcher.sitzungen_aufraeumen(), ["s-tot"])
        self.assertEqual(sorted(p.name for p in ordner.iterdir()), [])
        self.assertEqual([e["daten"]["sitzung"] for e in self.kette() if e["art"] == "launcher.sitzung_abgerissen"], ["s-tot"])


class U17wK2NurFirma(U17wSitzung):
    """k2: `--strict-mcp-config` gesetzt, die Datei nennt nur Firmenserver; ein fremder Name in der Liste startet die Sitzung eng."""

    def test_s2_strict_und_keine_fremden_namen(self):
        self.firma()
        schalten(self, voll(), backlog.STAB_NACHRICHTEN_SCHALTER, backlog.STAB_LAUF_SCHALTER)
        gesehen = self.starten()
        self.assertIn("--strict-mcp-config", gesehen["argv"])
        namen = set(gesehen["mcp"]["mcpServers"])
        self.assertEqual(namen - set(profile.PLATTFORMEN), set(), "nur Firmenserver")
        self.assertEqual(len(namen), len(profile.PLATTFORMEN))
        self.assertNotIn("mcpServers", gesehen["einstellungen"], "auch die Kopie bringt keinen Server mit")

    def test_s2_negativ_fremder_server_in_der_liste(self):
        schalten(self, voll())
        for liste in (list(profile.PLATTFORMEN) + ["fremd"], ["backlog", "claude_ai_gmail"], ["backlog", "Backlog"]):
            with self.subTest(liste=liste):
                self.firma_mit(enabledMcpjsonServers=liste)
                self.eng(self.starten())


class U17wK3FailClosed(U17wSitzung):
    """k3: Lässt sich die MCP-Datei nicht bilden, startet die Sitzung eng; bei ausgeschaltetem Schalter ändern sich Start und Argumente nicht."""

    def test_s3_negativ_leere_oder_ungueltige_liste(self):
        schalten(self, voll())
        for wert in ([], None, "backlog", [1], {"backlog": True}):
            with self.subTest(wert=wert):
                self.firma_mit(enabledMcpjsonServers=wert)
                self.eng(self.starten())

    def test_s3_negativ_schreibfehler(self):
        self.firma()
        schalten(self, voll())
        schreiben, rechte = kern.json_schreiben, os.chmod

        def kaputt_schreiben(pfad, *a, **k):
            if str(pfad).endswith(MCP):
                Path(pfad).write_text("{halb", encoding="utf-8")
                raise OSError("Platte voll")
            return schreiben(pfad, *a, **k)

        def kaputt_rechte(pfad, *a, **k):
            if str(pfad).endswith(MCP):
                raise PermissionError("chmod")
            return rechte(pfad, *a, **k)

        for name, ersatz in (("json_schreiben", mock.patch.object(kern, "json_schreiben", side_effect=kaputt_schreiben)),
                             ("chmod", mock.patch.object(launcher.os, "chmod", side_effect=kaputt_rechte))):
            with self.subTest(fehler=name), ersatz:
                self.eng(self.starten())
        self.assertEqual([p.name for p in (kern.laufzeit() / "sitzungen_aktiv").iterdir()], [], "keine halbe Datei bleibt")

    def test_s3_negativ_schalter_aus_start_und_argumente_unveraendert(self):
        self.firma()
        self.assertFalse(backlog.schalter_an(voll()))
        with mock.patch.object(launcher, "_stab_voll", side_effect=AssertionError("ohne Schalter nie")):
            gesehen = self.starten()
        argv = gesehen["argv"]
        self.assertEqual(argv[1:4], ["--agent", kern.STAB_AGENT, "--session-id"])
        self.assertEqual(argv[5:], [profile.STAB_AUFTAKT], "nur Agent, Sitzung und Auftakt, wie vor U17w")
        self.assertFalse(launcher._mcp_pfad(argv[4]).exists())
        self.assertEqual(gesehen["dateien"], [f"{argv[4]}.json"], "nur die Marke")
        schalten(self, backlog.STAB_NACHRICHTEN_SCHALTER, backlog.STAB_LAUF_SCHALTER)
        argv = self.starten()["argv"]
        for option in ("--strict-mcp-config", "--mcp-config", "--setting-sources"):
            with self.subTest(option=option):
                self.assertNotIn(option, argv)


class U17wDoku(FirmaTest):
    """k4: Nachtrag U17w an Eintrag 117, OFFEN (U17w-M1), SCHNITTSTELLEN, CHANGELOG beider Ebenen, Version 0.19.19."""

    def pruefe_s4_nachtrag_u17w_an_eintrag_117(self):
        text = EINTRAG.read_text(encoding="utf-8")
        self.assertIn("## Nachtrag U17w", text)
        nachtrag = text.split("## Nachtrag U17w", 1)[1]
        for teil in ("„Nur Fix, Schalter bleibt“", "`--strict-mcp-config`", "`--mcp-config`", "`enabledMcpjsonServers`", "`pruefung`",
                     "`profile.mcp_server`", "fail-closed", "Läufe unverändert", "Lockert: nein", "OFFEN U17w-M1"):
            with self.subTest(teil=teil):
                self.assertIn(teil, nachtrag)

    def pruefe_s4_offen_u17w_m1(self):
        text = (PLATTFORMEN_ORDNER / "OFFEN.md").read_text(encoding="utf-8")
        self.assertIn("## U17w ", text)
        abschnitt = text.split("## U17w ", 1)[1].split("\n## ", 1)[0]
        zeile = next(z for z in abschnitt.splitlines() if z.startswith("- U17w-M1,"))
        for teil in ("echten Stab-Sitzung auf Main", "MCP-Prozesse", "ToolSearch", "`brief_an_grundstruktur`", "Wer handelt:"):
            with self.subTest(teil=teil):
                self.assertIn(teil, zeile)

    def test_s4_schnittstellen_u17w(self):
        schnitt = (PLATTFORMEN_ORDNER / "SCHNITTSTELLEN.md").read_text(encoding="utf-8")
        self.assertIn("## U17w ", schnitt)
        abschnitt = schnitt.split("## U17w ", 1)[1].split("\n## ", 1)[0]
        for teil in ("`profile.mcp_server`", "`launcher._stab_mcp`", "`launcher._mcp_pfad`", "`launcher.MCP_ENDUNG`", "`--strict-mcp-config`"):
            with self.subTest(teil=teil):
                self.assertIn(teil, abschnitt)

    def pruefe_s4_changelog_und_version_0_19_19(self):
        """O166 (geänderte Erwartung, Muster U17o): Der Eintrag von U17w steht seit O166 nicht mehr ganz oben (neuer Eintrag oben, Rahmen); er steht
        genau einmal, über allen anderen Einträgen vom 14.12. und über allen vom 13.12."""
        zeilen = (PLATTFORMEN_ORDNER / "CHANGELOG.md").read_text(encoding="utf-8").splitlines()
        eintraege = [i for i, z in enumerate(zeilen) if z.startswith("- 2026-12-14 U17w")]
        self.assertEqual(len(eintraege), 1, "genau ein Eintrag U17w")
        self.assertEqual(eintraege[0], next(i for i, z in enumerate(zeilen) if z.startswith("- 2026-12-14 ")), "oberster Eintrag vom 14.12.")
        self.assertLess(eintraege[0], next(i for i, z in enumerate(zeilen) if z.startswith("- 2026-12-13 ")), "über den Einträgen vom 13.12.")
        self.assertIn("org-v0.19.19", zeilen[eintraege[0]])
        paket = (REPO / "CHANGELOG.md").read_text(encoding="utf-8")
        self.assertIn("## org-v0.19.19 (Stab-Sitzung MCP, 14.12.2026)", paket)
        self.assertLess(paket.index("## org-v0.19.19"), paket.index("## org-v0.19.18"), "neuer Abschnitt oben")
        self.assertIn("U17w", paket.split("## org-v0.19.19", 1)[1].split("\n## ", 1)[0])
        # S-830: 0.19.20 hebt die Version; der Stempel 0.19.19 gilt als Vorstufe (die aktuelle Version prüft test_s830_release).
        self.assertRegex((REPO / "model" / "organisation.yaml").read_text(encoding="utf-8"), r'(?m)^version: "0\.19\.(19|20|21|22|23|24|25|26|27|28|29|30|31|32)"$')


if __name__ == "__main__":
    import unittest
    unittest.main()
