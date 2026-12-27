"""U17l (Befund Main 14.12. 05:21, Stab-Sitzung 147f8e94): Die Stab-Sitzung bekommt SendMessage, ListAgents und ToolSearch wirklich, wenn `stab_nachrichten`
an ist.

Befund: Das Overlay aus U17f erlaubt SendMessage und ListAgents, aber die Sitzung läuft mit `claude --agent stabs-agent`, und `tools` im Frontmatter von
Die Agentendatei `stabs-agent.md` ist eine Positivliste; `allow` fügt kein Werkzeug hinzu. Weg: `launcher.interaktiv` gibt der Stab-Sitzung mit eingeschaltetem
Schalter `--agents` mit einer Variante von `stabs-agent` nur für diese Sitzung (`profile.stab_sitzung_agent`, `launcher._stab_agent_option`): derselbe Text,
dasselbe Modell, die Werkzeuge der Agentendatei plus ToolSearch, SendMessage und ListAgents, RemoteTrigger und die übrigen Werkzeugnamen aus
`profile.VERBOTEN` unter `disallowedTools`. Die gemeinsame Agentendatei für Läufe bleibt unverändert.
k1: die Variante und das argv der Sitzung; k2: Läufe bekommen beides nie; k3: RemoteTrigger bleibt überall gesperrt; k5: Nachtrag U17l an Eintrag 117.
Alter Stand: `profile.stab_sitzung_agent`, `profile.STAB_SITZUNG_HILFSWERKZEUGE`, `profile.STAB_SITZUNG_NIE`, `launcher._stab_agent_option` und
`launcher.AGENTS_ARGUMENT_HOECHSTENS` fehlen, die Sitzung hat kein `--agents`, Eintrag 117 und OFFEN.md haben keinen Abschnitt U17l; jeder Test hier ist rot."""
import inspect
import json
import stat
import subprocess
import sys
from pathlib import Path
from unittest import mock

from hilfe import PLATTFORMEN_ORDNER, FirmaTest, vereinbarungen_anlegen
from test_launcher import LauferTest
import test_guard  # als Modul: Seine Testklassen laufen so nicht ein zweites Mal
import test_stab_sitzung
import test_u17f_stab_sitzung

import backlog
import kern
import launcher
import profile

REPO = Path(PLATTFORMEN_ORDNER).parent
NACHRICHT, LISTE, SUCHE = "SendMessage", "ListAgents", "ToolSearch"
SITZUNG_WERKZEUGE = (NACHRICHT, LISTE, SUCHE)
NIE = ("RemoteTrigger", "PushNotification", "Monitor", "Workflow")
EINTRAG = REPO / "decisions" / "2026-12-13-117-u17f-stab-sitzung-nachrichten-und-lauf.md"


def schalten(test, *namen):
    """Der Gründer schaltet im eigenen Terminal ein (k9, Weg aus U17h)."""
    with test.als(None):
        test_u17f_stab_sitzung.schalten(True, *namen)


def stab_teile(m=None):
    """(Agent, Blueprint, Modell) des Stabs, wie Erzeugung und Launcher sie lesen."""
    m = m or kern.modell()
    daten = kern.agent(kern.STAB_AGENT, m)
    return daten, kern.blueprint_von(daten, m), m


def frontmatter(text):
    """{Schlüssel: Wert} aus dem Frontmatter einer Agentendatei und der Text danach."""
    _, kopf, koerper = text.split("---\n", 2)
    felder = dict(zeile.split(": ", 1) for zeile in kopf.splitlines() if zeile)
    return felder, koerper


class K1Variante(FirmaTest):
    """k1: Inhalt der Variante für `claude --agents`."""

    def test_s1_variante_traegt_toolsearch_sendmessage_und_listagents(self):
        agent, blueprint, m = stab_teile()
        variante = profile.stab_sitzung_agent(agent, blueprint, m, True)
        self.assertEqual(list(variante), [kern.STAB_AGENT], "dieselbe Kennung wie `--agent`, sonst wählt die Sitzung die Agentendatei")
        eintrag = variante[kern.STAB_AGENT]
        self.assertEqual(set(eintrag), {"description", "prompt", "model", "tools", "disallowedTools"})
        for werkzeug in SITZUNG_WERKZEUGE:
            with self.subTest(werkzeug=werkzeug):
                self.assertIn(werkzeug, eintrag["tools"])
                self.assertNotIn(werkzeug, eintrag["disallowedTools"])
        self.assertEqual(eintrag["tools"], profile.frontmatter_tools("stab") + [SUCHE, NACHRICHT, LISTE], "sonst alles wie in der Agentendatei")

    def test_s1_variante_gleicht_sonst_der_agentendatei(self):
        agent, blueprint, m = stab_teile()
        eintrag = profile.stab_sitzung_agent(agent, blueprint, m, True)[kern.STAB_AGENT]
        felder, koerper = frontmatter(profile.agentendatei(agent, blueprint, m))
        self.assertEqual(eintrag["prompt"], koerper, "derselbe Text, der den System-Prompt ersetzt")
        self.assertEqual(eintrag["model"], felder["model"])
        self.assertEqual(json.dumps(eintrag["description"], ensure_ascii=False), felder["description"])
        self.assertEqual(eintrag["tools"][:len(felder["tools"].split(", "))], felder["tools"].split(", "))
        self.assertEqual(eintrag["disallowedTools"][:2], felder["disallowedTools"].split(", "))

    def test_s1_negativ_ohne_schalter_keine_variante(self):
        agent, blueprint, m = stab_teile()
        for wert in (False, None, "true", 1, [], {"ein": True}):
            with self.subTest(wert=wert):
                self.assertIsNone(profile.stab_sitzung_agent(agent, blueprint, m, wert))
        self.assertIsNone(profile.stab_sitzung_agent(agent, blueprint, m))
        self.assertEqual(launcher._stab_agent_option(kern.STAB_AGENT, False), [])
        self.assertEqual(launcher._stab_agent_option(kern.STAB_AGENT, "true"), [])

    def test_s1_negativ_nur_das_profil_stab(self):
        m = kern.modell()
        for kennung in ("unternehmensarchitekt", "a1-autor-1", "a1-po"):
            daten = kern.agent(kennung, m)
            with self.subTest(agent=kennung):
                self.assertIsNone(profile.stab_sitzung_agent(daten, kern.blueprint_von(daten, m), m, True))
                self.assertEqual(launcher._stab_agent_option(kennung, True), [])

    def test_s1_gemeinsame_agentendatei_ohne_die_werkzeuge(self):
        """Die Datei unter `.claude/agents/` (Spawn, Update, HR) und das Frontmatter des Profils bleiben ohne die drei Werkzeuge."""
        agent, blueprint, m = stab_teile()
        felder, _ = frontmatter(profile.agentendatei(agent, blueprint, m))
        for werkzeug in profile.STAB_SITZUNG_HILFSWERKZEUGE + profile.STAB_NACHRICHTEN_WERKZEUGE:
            with self.subTest(werkzeug=werkzeug):
                self.assertNotIn(werkzeug, felder["tools"].split(", "))
                self.assertNotIn(werkzeug, profile.frontmatter_tools("stab"))
                self.assertNotIn(werkzeug, profile.allowed_tools("stab"))


class K1Sitzung(LauferTest):
    """k1: argv von `launcher.interaktiv` für den Stab."""

    def setUp(self):
        super().setUp()
        vereinbarungen_anlegen(self.home)  # S-1627

    def starten(self, agent=kern.STAB_AGENT):
        gesehen = {}

        def claude(argv, **_):
            gesehen["argv"] = list(argv)
            if "--settings" in argv:
                pfad = Path(argv[argv.index("--settings") + 1])
                gesehen["overlay"] = json.loads(pfad.read_text(encoding="utf-8"))
                gesehen["rechte"] = stat.S_IMODE(pfad.stat().st_mode)
            return subprocess.CompletedProcess(argv, 0)

        with self.als(None), mock.patch.object(launcher.subprocess, "run", side_effect=claude):
            antwort = launcher.interaktiv(agent)
        self.ok(antwort)
        return gesehen

    @staticmethod
    def variante(argv):
        return json.loads(argv[argv.index("--agents") + 1])

    def test_s1_mit_schalter_agents_mit_der_variante(self):
        schalten(self, backlog.STAB_NACHRICHTEN_SCHALTER)
        argv = self.starten()["argv"]
        self.assertEqual(argv[1:3], ["--agent", kern.STAB_AGENT], "die Sitzung wählt weiter den Stab")
        self.assertEqual(argv.count("--agents"), 1)
        self.assertEqual(self.variante(argv), profile.stab_sitzung_agent(*stab_teile(), True))
        werkzeuge = self.variante(argv)[kern.STAB_AGENT]["tools"]
        for werkzeug in SITZUNG_WERKZEUGE:
            with self.subTest(werkzeug=werkzeug):
                self.assertIn(werkzeug, werkzeuge)
        self.assertIn("--settings", argv, "das Overlay aus U17f bleibt")
        self.assertEqual(argv[-1], profile.STAB_AUFTAKT, "der Auftakt bleibt das letzte Argument")
        self.assertLess(len(argv[argv.index("--agents") + 1].encode("utf-8")), launcher.AGENTS_ARGUMENT_HOECHSTENS)

    def test_s1_beide_schalter_overlay_und_variante(self):
        schalten(self, backlog.STAB_NACHRICHTEN_SCHALTER, backlog.STAB_LAUF_SCHALTER)
        gesehen = self.starten()
        self.assertEqual(gesehen["overlay"]["permissions"]["allow"], [NACHRICHT, LISTE, *profile.STAB_LAUF_BASH])
        self.assertEqual(gesehen["rechte"], 0o600)
        self.assertIn(NACHRICHT, self.variante(gesehen["argv"])[kern.STAB_AGENT]["tools"])

    def test_s1_negativ_ohne_nachrichten_kein_agents(self):
        argv = self.starten()["argv"]
        self.assertNotIn("--agents", argv)
        self.assertEqual(launcher._stab_agent_option(kern.STAB_AGENT, launcher._stab_schalter()[0]), [])
        schalten(self, backlog.STAB_LAUF_SCHALTER)
        gesehen = self.starten()
        self.assertNotIn("--agents", gesehen["argv"], "nur `stab_nachrichten` bringt die Werkzeuge")
        self.assertEqual(gesehen["overlay"]["permissions"]["allow"], list(profile.STAB_LAUF_BASH))

    def test_s1_negativ_architekt_ohne_agents(self):
        schalten(self, backlog.STAB_NACHRICHTEN_SCHALTER, backlog.STAB_LAUF_SCHALTER)
        argv = self.starten("unternehmensarchitekt")["argv"]
        self.assertNotIn("--agents", argv)
        self.assertEqual(argv[1:3], ["--agent", "unternehmensarchitekt"])
        self.assertEqual(launcher._stab_agent_option("unternehmensarchitekt", True), [], "auch direkt gerufen keine Variante für den Architekten")

    def test_s1_negativ_ohne_variante_startet_die_sitzung_wie_bisher(self):
        """fail-closed: Ist die Variante nicht zu bilden oder zu lang, startet die Sitzung ohne `--agents`, mit Overlay und Auftakt."""
        schalten(self, backlog.STAB_NACHRICHTEN_SCHALTER)
        for name, ersatz in (("kaputt", mock.patch.object(profile, "stab_sitzung_agent", side_effect=ValueError("kaputt"))),
                             ("zu_lang", mock.patch.object(profile, "stab_sitzung_agent",
                                                           return_value={kern.STAB_AGENT: {"prompt": "x" * launcher.AGENTS_ARGUMENT_HOECHSTENS}}))):
            with self.subTest(fall=name), ersatz:
                argv = self.starten()["argv"]
                self.assertNotIn("--agents", argv)
                self.assertIn("--settings", argv)
                self.assertEqual(argv[-1], profile.STAB_AUFTAKT)

    def test_s1_schalter_einmal_gelesen(self):
        """Overlay und Variante folgen denselben Ständen: `_stab_schalter` läuft je Sitzung genau einmal."""
        schalten(self, backlog.STAB_NACHRICHTEN_SCHALTER)
        echt, aufrufe = launcher._stab_schalter, []

        def spion():
            aufrufe.append(1)
            return echt()

        with mock.patch.object(launcher, "_stab_schalter", side_effect=spion):
            argv = self.starten()["argv"]
        self.assertEqual(len(aufrufe), 1)
        self.assertIn("--agents", argv)


class K1Guard(test_guard.GuardTest, test_stab_sitzung.SitzungTest):
    """k1: ToolSearch, SendMessage und ListAgents, die die Variante nennt, lässt der Guard in der Stab-Sitzung mit Schalter durch (Guard unverändert)."""

    def test_s1_werkzeuge_der_variante_gehen_durch_den_guard(self):
        schalten(self, backlog.STAB_NACHRICHTEN_SCHALTER)
        werkzeuge = profile.stab_sitzung_agent(*stab_teile(), True)[kern.STAB_AGENT]["tools"]
        sid = self._sitzung(kern.STAB_AGENT)
        with self.drin(kern.STAB_AGENT, sid):
            self.assertIn(SUCHE, werkzeuge)
            self.erlaubt(self.werkzeug(SUCHE, query="select:SendMessage,ListAgents", max_results=2))
            self.erlaubt(self.werkzeug(LISTE))
            self.erlaubt(self.werkzeug(NACHRICHT, to="unternehmensarchitekt", message="Probe U17l"))
        self.assertEqual(len([e for e in self.kette() if e["art"] == "guard.nachricht"]), 1)


class K2Lauf(LauferTest):
    """k2: Läufe bekommen SendMessage und ListAgents nie, auch nicht bei eingeschaltetem Schalter."""

    def test_s2_negativ_lauf_des_stabs_ohne_nachrichten_mit_schalter(self):
        schalten(self, backlog.STAB_NACHRICHTEN_SCHALTER, backlog.STAB_LAUF_SCHALTER)
        self.assertTrue(launcher._stab_agent_option(kern.STAB_AGENT, True), "die Variante gäbe es")
        with mock.patch.object(launcher, "budget_rest", return_value=(10.0, False)):  # Topf steuerung, nur das Budget ist hier nicht Gegenstand
            self.ok(launcher.lauf(kern.STAB_AGENT, "Lauf U17l"))
        argv = self.claude.aufrufe()[-1]["argv"]
        self.assertEqual(argv[argv.index("--agent") + 1], kern.STAB_AGENT)
        self.assertNotIn("--agents", argv)
        erlaubt = argv[argv.index("--allowedTools") + 1].split(",")
        verboten = argv[argv.index("--disallowedTools") + 1].split(",")
        for werkzeug in profile.STAB_NACHRICHTEN_WERKZEUGE:
            with self.subTest(werkzeug=werkzeug):
                self.assertNotIn(werkzeug, erlaubt)
                self.assertIn(werkzeug, verboten)

    def test_s2_negativ_befehl_eines_laufs_ohne_variante(self):
        """`_befehl` (jeder Lauf, `claude -p … --agent`) ist mit und ohne Schalter gleich und nennt nie `--agents`; `lauf` ruft die Variante nicht."""
        vorher = launcher._befehl("claude", kern.STAB_AGENT, "m", "mcp.json", "stab", 40, 1.0, "Lauf L-1.", None)
        schalten(self, backlog.STAB_NACHRICHTEN_SCHALTER, backlog.STAB_LAUF_SCHALTER)
        nachher = launcher._befehl("claude", kern.STAB_AGENT, "m", "mcp.json", "stab", 40, 1.0, "Lauf L-1.", None)
        self.assertEqual(nachher, vorher)
        self.assertNotIn("--agents", nachher)
        for funktion in (launcher.lauf, launcher._befehl, launcher.modellprobe):
            with self.subTest(funktion=funktion.__name__):
                self.assertNotIn("_stab_agent_option", inspect.getsource(funktion))
                self.assertNotIn("stab_sitzung_agent", inspect.getsource(funktion))
        self.assertEqual(inspect.getsource(launcher).count("_stab_agent_option("), 2, "Definition und der eine Aufruf in `interaktiv`")


class K3RemoteTrigger(FirmaTest):
    """k3: RemoteTrigger (und die übrigen Werkzeuge aus `NIE`) bleiben in jeder Sitzung und jedem Lauf gesperrt."""

    def test_s3_negativ_variante_sperrt_remotetrigger(self):
        eintrag = profile.stab_sitzung_agent(*stab_teile(), True)[kern.STAB_AGENT]
        for werkzeug in NIE:
            with self.subTest(werkzeug=werkzeug):
                self.assertIn(werkzeug, profile.STAB_SITZUNG_NIE)
                self.assertNotIn(werkzeug, eintrag["tools"])
                self.assertIn(werkzeug, eintrag["disallowedTools"])
        self.assertTrue(all("(" not in w for w in eintrag["tools"] + eintrag["disallowedTools"]),
                        "nur Werkzeugnamen: ein Bash-Muster im Frontmatter nähme Bash ganz weg")

    def test_s3_negativ_remotetrigger_in_sitzung_und_lauf_gesperrt(self):
        """Sitzung: weder Overlay noch Variante nennen RemoteTrigger als erlaubt, die Variante sperrt es, `deny` der Einstellungen der Firma auch.
        Lauf: `--disallowedTools`. Der Guard ist dafür nicht die Sperre (U17f); er bleibt unverändert."""
        schalten(self, backlog.STAB_NACHRICHTEN_SCHALTER, backlog.STAB_LAUF_SCHALTER)
        option = launcher._stab_agent_option(kern.STAB_AGENT, True)
        eintrag = json.loads(option[1])[kern.STAB_AGENT]
        deny = test_u17f_stab_sitzung.erzeugen_modul().einstellungen(sys.executable, self.home)["permissions"]["deny"]
        befehl = launcher._befehl("claude", kern.STAB_AGENT, "m", "mcp.json", "stab", 40, 1.0, "Lauf L-1.", None)
        for werkzeug in NIE:
            with self.subTest(werkzeug=werkzeug):
                self.assertNotIn(werkzeug, profile.stab_sitzung_overlay(True, True)["permissions"]["allow"])
                self.assertNotIn(werkzeug, eintrag["tools"])
                self.assertIn(werkzeug, eintrag["disallowedTools"])
                self.assertIn(werkzeug, deny)
                self.assertIn(werkzeug, befehl[befehl.index("--disallowedTools") + 1].split(","))
                self.assertNotIn(werkzeug, befehl[befehl.index("--allowedTools") + 1].split(","))


class K5Doku(FirmaTest):
    """k4, k5: Nachtrag U17l an Eintrag 117, OFFEN U17l-M1, CHANGELOG."""

    def pruefe_s5_nachtrag_u17l_an_eintrag_117(self):
        text = EINTRAG.read_text(encoding="utf-8")
        self.assertIn("## Nachtrag U17l", text)
        nachtrag = text.split("## Nachtrag U17l", 1)[1]
        for teil in ("Befund:", "Weg:", "Grenzen:", "Lockert:", "147f8e94", "`tools`", "Positivliste", "`--agents`", "ToolSearch", "RemoteTrigger",
                     "`.claude/agents/stabs-agent.md`", "13.12."):
            with self.subTest(teil=teil):
                self.assertIn(teil, nachtrag)
        self.assertIn("nur die Wirksamkeit", nachtrag.split("Lockert:", 1)[1])

    def pruefe_s4_offen_u17l_m1(self):
        text = (PLATTFORMEN_ORDNER / "OFFEN.md").read_text(encoding="utf-8")
        self.assertIn("## U17l ", text)
        zeile = next(z for z in text.splitlines() if z.startswith("- U17l-M1,"))
        for teil in ("ToolSearch", "SendMessage", "`guard.nachricht`", "2.1.346", "Wer handelt:"):
            with self.subTest(teil=teil):
                self.assertIn(teil, zeile)

    def pruefe_s5_changelog_u17l(self):
        """U17m (geänderte Erwartung): Der Eintrag von U17l steht seit U17m nicht mehr ganz oben (neuer Eintrag oben, Rahmen); er steht genau einmal und
        über allen Einträgen vom 13.12."""
        zeilen = (PLATTFORMEN_ORDNER / "CHANGELOG.md").read_text(encoding="utf-8").splitlines()
        eintraege = [i for i, z in enumerate(zeilen) if z.startswith("- 2026-12-14 U17l")]
        self.assertEqual(len(eintraege), 1)
        self.assertLess(eintraege[0], next(i for i, z in enumerate(zeilen) if z.startswith("- 2026-12-13 ")), "über den Einträgen vom 13.12.")
        self.assertIn("org-v0.19.18", zeilen[eintraege[0]])
        paket = (REPO / "CHANGELOG.md").read_text(encoding="utf-8")
        self.assertIn("## org-v0.19.18", paket)
        self.assertIn("U17l", paket.split("## org-v0.19.18", 1)[1].split("\n## ", 1)[0])


if __name__ == "__main__":
    import unittest
    unittest.main()
