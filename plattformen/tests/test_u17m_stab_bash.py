"""U17m (Wort des Gründers 14.12., per Klick: „Bitte deine Empfehlung (1) plus jegliche Bash-Kommandos im Auto Mode (2).“; über Main: „Bash im Auto Mode“;
bewusst nicht entschieden: Ausführung außerhalb der Sandbox, sie bleibt verboten): Stab-Sitzung führt Bash in der Sandbox und `./firma` ohne Rückfrage aus,
auch `freigabe erteilen|ablehnen … --mensch gruender --klausel`; Rückmeldepflicht passt zum Bus; Lagebild-Auftakt ohne Bash.

k1: Ist `stab_lauf_ohne_rueckfrage` an und steht die Sandbox der Firma, trägt das Overlay `Bash(./firma:*)` und eine Kopie des Abschnitts `sandbox` mit
`autoAllowBashIfSandboxed` an und `allowUnsandboxedCommands` aus (`profile.stab_sitzung_bash`, `launcher._stab_overlay`, `launcher._firmen_sandbox`); der
Guard sperrt `dangerouslyDisableSandbox` (`ohne_sandbox`); `deny` gilt weiter; Schalter aus und jeder Lauf: nichts davon. Nachtrag U17m an Eintrag 117.
k2: kein festes `Bash(./firma freigabe)` mehr unter `deny`; die Sitzung erteilt und lehnt ab, Lauf und andere Sitzungen bleiben gesperrt, die Plattform
verlangt die Klausel. k3: `nur_gruender_terminal` bleibt in der Sitzung REFUSED, auch mit Bash frei. k4: Rückmeldung über `brief_an_grundstruktur`, wenn der
Bus mit `vorgang_unbekannt` (L-n, I-n) oder `duplikat` verweigert. k5: Auftakt nennt Read und Grep statt Bash, `inline_code` bleibt. k6: weitergereichtes
Wort ist keine Klausel (Profil und Mandat).
Alter Stand: `profile.stab_sitzung_bash`, `profile.STAB_BASH_FIRMA` und `launcher._firmen_sandbox` fehlen, `deny` nennt `Bash(./firma freigabe)`, der Guard
lässt `dangerouslyDisableSandbox` durch, Regeln, Mandat, Auftakt und Eintrag 117 haben keinen Teil U17m; jeder Test hier ist dort rot."""
import inspect
import json
import os
import stat
import sys
from pathlib import Path
from unittest import mock

from hilfe import PLATTFORMEN_ORDNER, FirmaTest, kleines_modell
import test_guard  # als Modul: Seine Testklassen laufen so nicht ein zweites Mal
import test_stab_sitzung
import test_u17f_stab_sitzung

import backlog
import bus
import freigabe
import guard
import handlung_weg
import kern
import launcher
import profile

REPO = Path(PLATTFORMEN_ORDNER).parent
ARCHITEKT = "unternehmensarchitekt"
FIRMA = "Bash(./firma:*)"
EINTRAG = REPO / "decisions" / "2026-12-13-117-u17f-stab-sitzung-nachrichten-und-lauf.md"
MANDAT = REPO / "mandates" / "stabs-agent.md"
KLAUSEL = "Ja, erteile A-1."


def schalten(test, *namen):
    """Der Gründer schaltet im eigenen Terminal ein (k9, Weg aus U17h)."""
    with test.als(None):
        test_u17f_stab_sitzung.schalten(True, *namen)


def einstellungen(home):
    """Die Einstellungen der Firma, wie `bootstrap/erzeugen.einstellungen` sie schreibt, als `internes Dokument` unter `home`; liefert sie."""
    werte = test_u17f_stab_sitzung.erzeugen_modul().einstellungen(sys.executable, home)
    datei = Path(home) / ".claude" / "settings.json"
    datei.parent.mkdir(parents=True, exist_ok=True)
    datei.write_text(json.dumps(werte, ensure_ascii=False), encoding="utf-8")
    return werte


def regel(anfang):
    treffer = [r for r in profile.PROFILE["stab"]["regeln"] if r.startswith(anfang)]
    if len(treffer) != 1:
        raise AssertionError(f"Regel {anfang!r} {len(treffer)}-mal im Profil stab")
    return treffer[0]


class Overlay(FirmaTest):
    """Liest das Overlay, das `launcher._stab_overlay` für die Sitzung schreibt."""

    def overlay(self, schalter=None):
        pfad = kern.laufzeit() / "sitzungen_aktiv" / "s-u17m.settings.json"
        pfad.parent.mkdir(parents=True, exist_ok=True)
        argv = launcher._stab_overlay(pfad, schalter)
        if not argv:
            return None
        self.assertEqual(argv, ["--settings", str(pfad)])
        self.assertEqual(stat.S_IMODE(pfad.stat().st_mode), 0o600)
        return json.loads(pfad.read_text(encoding="utf-8"))


class K1Overlay(Overlay):
    """k1: Bash ohne Rückfrage nur in der Sandbox, hinter dem vorhandenen Schalter, nur bei stehender Sandbox der Firma."""

    def test_s1_mit_schalter_bash_in_der_sandbox_und_firma_ohne_rueckfrage(self):
        werte = einstellungen(self.home)
        schalten(self, backlog.STAB_LAUF_SCHALTER)
        inhalt = self.overlay()
        self.assertEqual(inhalt["permissions"], {"allow": [*profile.STAB_LAUF_BASH, FIRMA]})
        self.assertEqual(profile.STAB_BASH_FIRMA, [FIRMA])
        sandbox = inhalt["sandbox"]
        self.assertIs(sandbox["autoAllowBashIfSandboxed"], True, "jedes Bash-Kommando in der Sandbox ohne Rückfrage")
        self.assertIs(sandbox["allowUnsandboxedCommands"], False, "außerhalb der Sandbox nie")
        self.assertIs(sandbox["enabled"], True)
        self.assertIs(werte["sandbox"]["autoAllowBashIfSandboxed"], False, "die Einstellungen der Firma bleiben ohne")
        self.assertEqual({k: v for k, v in sandbox.items() if k != "autoAllowBashIfSandboxed"},
                         {k: v for k, v in werte["sandbox"].items() if k != "autoAllowBashIfSandboxed"},
                         "Netz, Dateisperren und Ausnahme wie in der Sandbox der Firma")
        self.assertEqual(sandbox["excludedCommands"], list(profile.SANDBOX_AUSNAHMEN))
        self.assertNotIn("deny", inhalt["permissions"], "das Overlay nimmt nichts aus `deny`")

    def test_s1_beide_schalter_nachrichten_lauf_und_bash(self):
        einstellungen(self.home)
        schalten(self, backlog.STAB_NACHRICHTEN_SCHALTER, backlog.STAB_LAUF_SCHALTER)
        inhalt = self.overlay()
        self.assertEqual(inhalt["permissions"]["allow"], [*profile.STAB_NACHRICHTEN_WERKZEUGE, *profile.STAB_LAUF_BASH, FIRMA])
        self.assertIs(inhalt["sandbox"]["autoAllowBashIfSandboxed"], True)

    def test_s1_negativ_schalter_aus_kein_bash(self):
        werte = einstellungen(self.home)
        self.assertIsNotNone(profile.stab_sitzung_bash(werte["sandbox"]), "die Sandbox steht, es fehlt nur der Schalter")
        self.assertIsNone(self.overlay(), "kein Schalter: kein Overlay")
        schalten(self, backlog.STAB_NACHRICHTEN_SCHALTER)
        inhalt = self.overlay()
        self.assertEqual(inhalt, {"permissions": {"allow": list(profile.STAB_NACHRICHTEN_WERKZEUGE)}}, "nur `stab_nachrichten`: kein Bash, keine Sandbox")
        for wert in ("true", 1, None, False):
            with self.subTest(wert=wert):
                inhalt = self.overlay((True, wert))
                self.assertNotIn("sandbox", inhalt)
                self.assertNotIn(FIRMA, inhalt["permissions"]["allow"])

    def test_s1_negativ_ohne_stehende_sandbox_kein_bash(self):
        schalten(self, backlog.STAB_LAUF_SCHALTER)
        alt = {"permissions": {"allow": list(profile.STAB_LAUF_BASH)}}
        self.assertEqual(self.overlay(), alt, "ohne `.claude/settings.json` wie vor U17m")
        gut = einstellungen(self.home)["sandbox"]
        kaputt = (
            {**gut, "enabled": False}, {**gut, "enabled": "true"}, {**gut, "allowUnsandboxedCommands": True},
            {**gut, "excludedCommands": [*profile.SANDBOX_AUSNAHMEN, "git:*"]}, {k: v for k, v in gut.items() if k != "excludedCommands"},
            {**gut, "network": {"allowedDomains": ["*.example.com"]}}, {k: v for k, v in gut.items() if k != "network"},
            {**gut, "filesystem": {"denyWrite": [], "denyRead": ["~/.ssh"]}}, {k: v for k, v in gut.items() if k != "filesystem"}, [], "sandbox", None,
        )
        for sandbox in kaputt:
            with self.subTest(sandbox=sandbox):
                self.assertIsNone(profile.stab_sitzung_bash(sandbox))
                datei = self.home / ".claude" / "settings.json"
                datei.write_text(json.dumps({"sandbox": sandbox}), encoding="utf-8")
                self.assertEqual(self.overlay(), alt)
        (self.home / ".claude" / "settings.json").write_text("{kaputt", encoding="utf-8")
        self.assertIsNone(launcher._firmen_sandbox())
        self.assertEqual(self.overlay(), alt)
        self.assertIsNotNone(profile.stab_sitzung_bash(gut), "Gegenprobe: die Sandbox aus `erzeugen` steht")

    def test_s1_negativ_lauf_bekommt_es_nie(self):
        einstellungen(self.home)
        vorher = launcher._befehl("claude", kern.STAB_AGENT, "m", "mcp.json", "stab", 40, 1.0, "Lauf L-1.", None)
        schalten(self, backlog.STAB_NACHRICHTEN_SCHALTER, backlog.STAB_LAUF_SCHALTER)
        self.assertIsNotNone(profile.stab_sitzung_bash(launcher._firmen_sandbox()), "die Sitzung bekäme es")
        befehl = launcher._befehl("claude", kern.STAB_AGENT, "m", "mcp.json", "stab", 40, 1.0, "Lauf L-1.", None)
        self.assertEqual(befehl, vorher)
        self.assertNotIn(FIRMA, befehl[befehl.index("--allowedTools") + 1].split(","))
        self.assertNotIn('"autoAllowBashIfSandboxed": true', " ".join(befehl))
        for name in profile.PROFILE:
            with self.subTest(profil=name):
                self.assertNotIn(FIRMA, profile.allowed_tools(name))
        for funktion in (launcher.lauf, launcher._befehl, launcher.modellprobe):
            with self.subTest(funktion=funktion.__name__):
                quelle = inspect.getsource(funktion)
                for name in ("stab_sitzung_bash", "_firmen_sandbox", "_stab_overlay"):
                    self.assertNotIn(name, quelle)

    def test_s1_deny_gilt_weiter(self):
        """deny schlägt allow: Die Einstellungen der Firma sperren weiter, das Overlay erlaubt nichts davon, und der Guard sperrt in der Sitzung wie bisher."""
        deny = einstellungen(self.home)["permissions"]["deny"]
        for muster in ("Bash(curl:*)", "Bash(wget:*)", "Bash(ssh:*)", "Bash(scp:*)", "Bash(sudo:*)", "Bash(gh:*)", "RemoteTrigger"):
            with self.subTest(muster=muster):
                self.assertIn(muster, profile.EINSTELLUNGEN_VERBOTEN)
                self.assertIn(muster, deny)
        self.assertIn("Bash(git push:*)", profile.EINSTELLUNGEN_VERBOTEN, "git push sperrt der Guard jedem Agenten (S-690)")
        schalten(self, backlog.STAB_NACHRICHTEN_SCHALTER, backlog.STAB_LAUF_SCHALTER)
        erlaubt = self.overlay()["permissions"]["allow"]
        self.assertIn(FIRMA, erlaubt, "mit Bash frei")
        self.assertEqual(set(erlaubt) & set(profile.EINSTELLUNGEN_VERBOTEN), set())
        self.assertEqual(set(erlaubt) - {*profile.STAB_NACHRICHTEN_WERKZEUGE, *profile.STAB_LAUF_BASH, FIRMA}, set())


class K1Guard(test_guard.GuardTest, test_stab_sitzung.SitzungTest):
    """k1: Außerhalb der Sandbox nie, auch nicht in der Stab-Sitzung mit eingeschaltetem Schalter; die Sperren des Guards gelten weiter."""

    def ohne_sandbox(self, befehl, wert=True):
        return guard.ausfuehren(json.dumps({"tool_name": "Bash", "tool_input": {"command": befehl, "dangerouslyDisableSandbox": wert}, "cwd": str(self.home)}))

    def test_s1_negativ_ohne_sandbox_gesperrt(self):
        einstellungen(self.home)
        schalten(self, backlog.STAB_LAUF_SCHALTER)
        sid = self._sitzung(kern.STAB_AGENT)
        with self.drin(kern.STAB_AGENT, sid):
            for wert in (True, "true", 1):
                with self.subTest(wert=wert):
                    self.gesperrt(self.ohne_sandbox("ls werkstatt", wert), "ohne_sandbox")
            self.erlaubt(self.ohne_sandbox("ls werkstatt", False), "ausdrücklich in der Sandbox")
            self.erlaubt(self.bash("ls werkstatt"))
        self.assertEqual(self.letzter("guard.sperre")["daten"]["regel"], "ohne_sandbox")
        for agent in (kern.STAB_AGENT, ARCHITEKT):
            with self.subTest(agent=agent), self.als(agent):
                self.gesperrt(self.ohne_sandbox("ls werkstatt"), "ohne_sandbox")

    def test_s1_negativ_sperren_bleiben_mit_bash_frei(self):
        self.assertIsNotNone(profile.stab_sitzung_bash(einstellungen(self.home)["sandbox"]), "Bash ist frei")
        schalten(self, backlog.STAB_LAUF_SCHALTER)
        sid = self._sitzung(kern.STAB_AGENT)
        with self.drin(kern.STAB_AGENT, sid):
            for befehl, sperre in (("curl https://example.com", "verboten_curl"), ("ssh host", "verboten_ssh"), ("sudo ls", "verboten_sudo"),
                                   ("gh pr create", "verboten_gh"), ("git push origin main", "git_push")):
                with self.subTest(befehl=befehl):
                    self.gesperrt(self.bash(befehl), sperre)


class K1Doku(FirmaTest):
    """k1: Nachtrag U17m an Eintrag 117 mit Gruenders Wort als Quelle."""

    def pruefe_s1_nachtrag_u17m_an_eintrag_117(self):
        text = EINTRAG.read_text(encoding="utf-8")
        self.assertIn("## Nachtrag U17m", text)
        nachtrag = text.split("## Nachtrag U17m", 1)[1]
        for teil in ("„Bitte deine Empfehlung (1) plus jegliche Bash-Kommandos im Auto Mode (2).“", "„Bash im Auto Mode“", "„Sandbox bleibt“",
                     "`stab_lauf_ohne_rueckfrage`", "kein neuer Schalter", "`autoAllowBashIfSandboxed`", "`allowUnsandboxedCommands` false", "`ohne_sandbox`",
                     "`Bash(./firma:*)`", "`profile.EINSTELLUNGEN_VERBOTEN`", "`nur_gruender_terminal`", "Läufe bekommen nichts davon", "2.1.346",
                     "OFFEN U17m-M1", "Lockert: ja"):
            with self.subTest(teil=teil):
                self.assertIn(teil, nachtrag)


class K2Freigabe(test_guard.GuardTest, test_stab_sitzung.SitzungTest):
    """k2: erteilen und ablehnen in der Stab-Sitzung ohne Sperre; Lauf und andere Sitzungen gesperrt; die Plattform verlangt die Klausel."""

    def setUp(self):
        super().setUp()
        datei = self.home / "firma"  # die Startdatei der Firma, wie `erzeugen` sie anlegt (`guard.Pruefung._firma_datei`)
        datei.write_text("#!/bin/sh\n", encoding="utf-8")
        datei.chmod(0o755)

    BEFEHLE = (f'./firma freigabe erteilen A-1 --mensch gruender --klausel "{KLAUSEL}"', f'./firma freigabe ablehnen A-1 --mensch gruender --klausel "{KLAUSEL}"')

    def test_s2_deny_ohne_festes_firma_freigabe(self):
        deny = einstellungen(self.home)["permissions"]["deny"]
        self.assertNotIn("Bash(./firma freigabe)", deny)
        self.assertEqual([r for r in deny if "firma freigabe" in r], [])
        for muster in profile.STAB_SITZUNG_FREIGEGEBEN:
            with self.subTest(muster=muster):
                self.assertIn(muster, profile.VERBOTEN)
                self.assertIn(muster, profile.disallowed_tools("stab"), "im Lauf gesperrt")

    def test_s2_erteilen_und_ablehnen_in_der_stab_sitzung(self):
        einstellungen(self.home)
        schalten(self, backlog.STAB_LAUF_SCHALTER)
        pfad = kern.laufzeit() / "sitzungen_aktiv" / "s-u17m.settings.json"
        pfad.parent.mkdir(parents=True, exist_ok=True)
        launcher._stab_overlay(pfad)
        self.assertIn(FIRMA, json.loads(pfad.read_text(encoding="utf-8"))["permissions"]["allow"], "ohne Rückfrage")
        sid = self._sitzung(kern.STAB_AGENT)
        with self.drin(kern.STAB_AGENT, sid):
            self.erlaubt(self.bash("./firma status"))
            for befehl in self.BEFEHLE:
                with self.subTest(befehl=befehl):
                    self.erlaubt(self.bash(befehl), "ohne Sperre")
        kennung = self._antrag("U17m erteilen")
        with self.drin(kern.STAB_AGENT, sid):
            self.ok(freigabe.erteilen(kennung, "gruender"))
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT weg FROM freigaben WHERE id = ?", (kennung,)).fetchone()["weg"], "stab_sitzung")

    def test_s2_negativ_plattform_verlangt_die_klausel(self):
        self.assertNotIn("Bash(./firma freigabe)", einstellungen(self.home)["permissions"]["deny"], "ohne feste Sperre hält die Plattform")
        sid = self._sitzung(kern.STAB_AGENT)
        kennung = self._antrag("U17m ohne Klausel")
        for klausel in ("", "   "):
            with self.subTest(klausel=klausel), self.drin(kern.STAB_AGENT, sid, klausel=klausel):
                self.nein(freigabe.erteilen(kennung, "gruender"), test_stab_sitzung.GRUND)
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT status FROM freigaben WHERE id = ?", (kennung,)).fetchone()["status"], "offen")
        with self.drin(kern.STAB_AGENT, sid):
            self.gesperrt(self.bash("./firma freigabe erteilen A-1 --mensch gruender"), "freigabe_nur_mensch")

    def test_s2_negativ_lauf_und_andere_sitzungen_gesperrt(self):
        self.assertNotIn("Bash(./firma freigabe)", einstellungen(self.home)["permissions"]["deny"], "ohne feste Sperre hält der Guard")
        schalten(self, backlog.STAB_LAUF_SCHALTER)
        sid = self._sitzung(kern.STAB_AGENT)
        for befehl in (*self.BEFEHLE, "./firma freigabe"):
            with self.subTest(befehl=befehl, wo="lauf"), self.als(kern.STAB_AGENT):
                self.gesperrt(self.bash(befehl), "freigabe_nur_mensch")
            with self.subTest(befehl=befehl, wo="lauf_mit_sitzung"), self.drin(kern.STAB_AGENT, sid, run="run-1"):
                self.gesperrt(self.bash(befehl), "freigabe_nur_mensch")
            with self.subTest(befehl=befehl, wo="sitzung_ohne_beleg"), self.als_sitzung(kern.STAB_AGENT):
                self.gesperrt(self.bash(befehl), "freigabe_nur_mensch")
            with self.subTest(befehl=befehl, wo="fuehrung"), self.als("a1-po"):
                self.gesperrt(self.bash(befehl), "freigabe_nur_mensch")
        kennung = self._antrag("U17m im Lauf")
        with self.als(kern.STAB_AGENT):
            self.nein(freigabe.erteilen(kennung, "gruender"), test_stab_sitzung.GRUND)


class K3NurGruender(Overlay, test_stab_sitzung.SitzungTest):
    """k3: Was `nur_gruender_terminal` ist, bleibt in der Stab-Sitzung REFUSED, auch mit Bash frei."""

    def test_s3_negativ_nur_gruender_terminal_bleibt_mit_bash_frei(self):
        einstellungen(self.home)
        schalten(self, backlog.STAB_LAUF_SCHALTER)
        self.assertIs(self.overlay()["sandbox"]["autoAllowBashIfSandboxed"], True, "Bash ist frei")
        sid = self._sitzung(kern.STAB_AGENT)
        with self.drin(kern.STAB_AGENT, sid):
            self.assertEqual(kern.stab_sitzung_beleg(), "", "gültige Stab-Sitzung")
            for name in (backlog.STAB_NACHRICHTEN_SCHALTER, backlog.STAB_LAUF_SCHALTER):
                with self.subTest(schalter=name):
                    antwort = self.nein(backlog.k9_ausschalten_mensch("gruender", name, "Probe U17m"), "nur_gruender_terminal")
                    self.assertEqual(antwort["daten"]["weg"], "sitzung")
            for handlung in ("einspielen.notfallpatch", "sicherung.wiederherstellen", "messlauf-fernvergabe"):
                with self.subTest(handlung=handlung), self.assertRaises(kern.Verweigert) as fehler:
                    handlung_weg.nur_gruender_terminal("gruender", handlung)
                self.assertEqual((fehler.exception.grund, fehler.exception.daten["weg"]), ("nur_gruender_terminal", "sitzung"))
        self.assertTrue(backlog.schalter_an(backlog.STAB_LAUF_SCHALTER), "nichts ausgeschaltet")


class K4Rueckmeldung(test_stab_sitzung.SitzungTest):
    """k4: Die Rückmeldepflicht ist erfüllbar. Gewählt: der Weg über `brief_an_grundstruktur`, wenn der Bus verweigert; der Bus bleibt unverändert."""

    TEILE = ("Zweiter Weg (U17m)", "`bus.VORGANG_TABELLEN`", "Lauf L-n", "Instanz I-n", "vorgang_unbekannt", "duplikat", "`brief_an_grundstruktur`",
             "„Stab an Architekt: Rückmeldung <Kennung>“", "das erfüllt die Pflicht")

    def melden(self, kennung, text="DECIDED, Lauf ohne Story"):
        return self.ok(nachweis_brief(f"Stab an Architekt: Rückmeldung {kennung}", text))

    def test_s4_regel_nennt_den_zweiten_weg(self):
        text = regel("Rückmeldepflicht (U17e)")
        for teil in self.TEILE:
            with self.subTest(teil=teil):
                self.assertIn(teil, text)
        self.assertIn("über den Bus an `unternehmensarchitekt` (Code info.share)", text, "der Bus bleibt der erste Weg")
        m = kleines_modell()
        agent = next(a for a in m["agents"] if a["id"] == kern.STAB_AGENT)
        blueprint = next(b for b in m["blueprints"] if b["id"] == "stabs-agent")
        self.assertIn(f"- {text}\n", profile.agentendatei(agent, blueprint, m))
        self.assertLess(len(profile.agentendatei(agent, blueprint, m).splitlines()), 60, "erzeugen.MAX_ZEILEN_AGENT")

    def test_s4_lauf_ohne_story_ueber_den_brief(self):
        """Befund 2, Fall 1: Nach einem Lauf ohne Story verweigert der Bus L-9624 und I-9597 (`vorgang_unbekannt`); der Brief geht."""
        self.assertIn("Zweiter Weg (U17m)", regel("Rückmeldepflicht (U17e)"))
        for kennung in ("L-9624", "I-9597"):
            with self.subTest(kennung=kennung), self.als(kern.STAB_AGENT):
                self.nein(bus.code_senden(ARCHITEKT, "info.share", kennung), "vorgang_unbekannt")
        self.assertNotIn("L", bus.VORGANG_TABELLEN, "der Bus bleibt, wie er ist")
        sid = self._sitzung(kern.STAB_AGENT)
        with self.drin(kern.STAB_AGENT, sid):
            daten = self.melden("L-9624", "DECIDED: L-9624 einheit-o-po, 0,46 USD, ohne Story")
        datei = self.home / daten["datei"]
        self.assertTrue(datei.is_file())
        text = datei.read_text(encoding="utf-8")
        self.assertIn("# Stab an Architekt: Rückmeldung L-9624", text)
        self.assertIn(f"Von: {kern.STAB_AGENT}", text)
        self.assertEqual(self.letzter("nachweis.brief_an_grundstruktur")["daten"]["id"], daten["id"])
        with self.als(kern.STAB_AGENT):
            self.assertTrue(self.melden("I-9597")["id"].startswith("BR-"), "auch im Lauf")

    def test_s4_zweite_meldung_zum_vorgang_ueber_den_brief(self):
        """Befund 2, Fall 2: Steht zum Vorgang schon eine offene Meldung (S-801, N-8036), verweigert der Bus die zweite mit `duplikat`; der Brief geht, auch
        wiederholt."""
        self.assertIn("duplikat", regel("Rückmeldepflicht (U17e)").split("Zweiter Weg (U17m)", 1)[1])
        self.vorgaenge()
        with self.als(kern.STAB_AGENT):
            erste = self.ok(bus.code_senden(ARCHITEKT, "info.share", "V-1"))["id"]
            antwort = self.nein(bus.code_senden(ARCHITEKT, "info.share", "V-1"), "duplikat")
            self.assertEqual(antwort["daten"]["nachricht_id"], erste)
            briefe = [self.melden("V-1", f"REFUSED Runde {n}")["id"] for n in (1, 2)]
        self.assertEqual(len(set(briefe)), 2, "jede Meldung ein eigener Brief")
        self.assertEqual(len(list((self.home / "postfach" / "an-grundstruktur").glob("*.md"))), 2)

    def test_s4_mandat_nennt_den_zweiten_weg(self):
        text = MANDAT.read_text(encoding="utf-8")
        absatz = text.split("\nRückmeldepflicht (U17e", 1)[1].split("\nKill-Switch:", 1)[0]
        for teil in ("Zweiter Weg (U17m", "`bus.VORGANG_TABELLEN`", "(L-n)", "(I-n)", "`vorgang_unbekannt`", "`duplikat`", "`brief_an_grundstruktur`",
                     "„Stab an Architekt: Rückmeldung <Kennung>“", "das erfüllt die Pflicht"):
            with self.subTest(teil=teil):
                self.assertIn(teil, absatz)


def nachweis_brief(betreff, text):
    import nachweis
    return nachweis.brief_an_grundstruktur(betreff, text)


class K5Auftakt(test_guard.GuardTest, test_stab_sitzung.SitzungTest):
    """k5 (Befund 3): Der Auftakt nennt für (1) und (2) Read und Grep, nie Bash; jeder Schritt des Auftakts geht durch den Guard; `inline_code` bleibt."""

    LOGBUCH = "postfach/von-grundstruktur/architekt-logbuch.md"
    VEREINBARUNGEN = "postfach/von-grundstruktur/vereinbarungen-arbeitsweise.md"

    def setUp(self):
        super().setUp()
        datei = self.home / "firma"
        datei.write_text("#!/bin/sh\n", encoding="utf-8")
        datei.chmod(0o755)

    def test_s5_auftakt_liest_mit_read_und_grep(self):
        text = profile.STAB_AUFTAKT
        zwei = text.split("(2)", 1)[1].split("(3)", 1)[0]
        for teil in ("mit dem Werkzeug Grep", "Muster Quittung", "Zeilennummern", "Ausgabe count", "dann Read mit offset und limit", "nie über Bash",
                     "inline_code"):
            with self.subTest(teil=teil):
                self.assertIn(teil, zwei)
        self.assertIn("mit dem Werkzeug Read", text.split("(1)", 1)[1].split("(2)", 1)[0])
        self.assertNotIn("|", text)
        self.assertFalse(text.startswith("-"))

    def test_s5_jeder_schritt_des_auftakts_geht_durch_den_guard(self):
        self.assertIn("nie über Bash", profile.STAB_AUFTAKT)
        sid = self._sitzung(kern.STAB_AGENT)
        with self.drin(kern.STAB_AGENT, sid):
            self.erlaubt(self.werkzeug("Read", file_path=str(self.home / self.VEREINBARUNGEN)))
            self.erlaubt(self.werkzeug("Grep", pattern="Quittung", path=self.LOGBUCH, output_mode="content", **{"-n": True}))
            self.erlaubt(self.werkzeug("Grep", pattern="^", path=self.LOGBUCH, output_mode="count"))
            self.erlaubt(self.werkzeug("Read", file_path=str(self.home / self.LOGBUCH), offset=1200, limit=400))
            self.erlaubt(self.bash("./firma lage"))
            self.erlaubt(self.bash("./firma status"))

    def test_s5_negativ_inline_code_bleibt(self):
        """Die Befehle, zu denen der Stab ohne Vorgabe griff, verweigert der Guard weiter mit `inline_code` (die Regel bleibt)."""
        self.assertIn("inline_code", profile.STAB_AUFTAKT)
        sid = self._sitzung(kern.STAB_AGENT)
        with self.drin(kern.STAB_AGENT, sid):
            for befehl in (f"awk 'NR>=1200' {self.LOGBUCH}", f"awk 'NR > 1160 {{print}}' {self.LOGBUCH}",
                           f"python3 -c \"print(open('{self.LOGBUCH}').read()[-4000:])\"", f"perl -ne 'print if $. > 1200' {self.LOGBUCH}"):
                with self.subTest(befehl=befehl):
                    self.gesperrt(self.bash(befehl), "inline_code")


class K6WeitergereichtesWort(FirmaTest):
    """k6 (Befund 4): Ein weitergereichtes Wort ist keine Klausel; Profil und Mandat sagen es ausdrücklich."""

    def test_s6_regel_im_profil_stab(self):
        text = regel("Stab-Sitzung des Gründers (VZ-1b, A-177)")
        for teil in ("Weitergereichtes Wort (U17m)", "Main", "der Architekt", "ist keine Klausel", "nur sein eigener Satz in dieser Sitzung",
                     "erklärst du Gruender kurz und fragst ihn selbst"):
            with self.subTest(teil=teil):
                self.assertIn(teil, text)
        m = kleines_modell()
        agent = next(a for a in m["agents"] if a["id"] == kern.STAB_AGENT)
        blueprint = next(b for b in m["blueprints"] if b["id"] == "stabs-agent")
        self.assertIn(text, profile.subagent_regeln(agent, blueprint, m))
        mit = sorted(name for name, p in profile.PROFILE.items() if any("Weitergereichtes Wort (U17m)" in r for r in p["regeln"]))
        self.assertEqual(mit, ["stab"])

    def test_s6_mandat_des_stabs(self):
        text = MANDAT.read_text(encoding="utf-8")
        self.assertIn("\nWeitergereichtes Wort (U17m", text)
        absatz = text.split("\nWeitergereichtes Wort (U17m", 1)[1].split("\nKill-Switch:", 1)[0]
        for teil in ("Main", "der Architekt", "ist keine", "Klausel ist nur Gruenders eigener Satz in der Stab-Sitzung", "erklärt Gruender das kurz"):
            with self.subTest(teil=teil):
                self.assertIn(teil, absatz)

    def test_s1_regel_und_mandat_nennen_bash_in_der_sandbox(self):
        text = regel("Stab-Sitzung des Gründers (VZ-1b, A-177)")
        for teil in ("Bash im Auto-Modus (U17m)", "`stab_lauf_ohne_rueckfrage`", "jeder `./firma`-Befehl", "`freigabe erteilen|ablehnen", "in der Sandbox ohne Rückfrage",
                     "Außerhalb der Sandbox nie (`ohne_sandbox`)", "`nur_gruender_terminal`"):
            with self.subTest(teil=teil):
                self.assertIn(teil, text)
        mandat = MANDAT.read_text(encoding="utf-8")
        self.assertIn("Stab-Sitzung, Bash im Auto-Modus (U17m", mandat)


class K7Doku(FirmaTest):
    """k7: OFFEN U17m-M1, CHANGELOG oben."""

    def pruefe_s7_offen_u17m_m1(self):
        text = (PLATTFORMEN_ORDNER / "OFFEN.md").read_text(encoding="utf-8")
        self.assertIn("## U17m ", text)
        zeile = next(z for z in text.splitlines() if z.startswith("- U17m-M1,"))
        for teil in ("echten Stab-Sitzung auf Main", "autoAllowBashIfSandboxed", "dangerouslyDisableSandbox", "freigabe erteilen", "2.1.346", "Wer handelt:"):
            with self.subTest(teil=teil):
                self.assertIn(teil, zeile)

    def pruefe_s7_changelog_u17m(self):
        """U17o (geänderte Erwartung): Der Eintrag von U17m steht seit U17o nicht mehr ganz oben (neuer Eintrag oben, Rahmen); er steht genau einmal und
        über allen Einträgen vom 13.12."""
        zeilen = (PLATTFORMEN_ORDNER / "CHANGELOG.md").read_text(encoding="utf-8").splitlines()
        eintraege = [i for i, z in enumerate(zeilen) if z.startswith("- 2026-12-14 U17m")]
        self.assertEqual(len(eintraege), 1, "genau ein Eintrag U17m")
        self.assertLess(eintraege[0], next(i for i, z in enumerate(zeilen) if z.startswith("- 2026-12-13 ")), "über den Einträgen vom 13.12.")
        self.assertIn("org-v0.19.18", zeilen[eintraege[0]])
        paket = (REPO / "CHANGELOG.md").read_text(encoding="utf-8")
        self.assertIn("U17m", paket.split("## org-v0.19.18", 1)[1].split("\n## ", 1)[0])


if __name__ == "__main__":
    import unittest
    unittest.main()
