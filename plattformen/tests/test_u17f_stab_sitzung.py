"""U17f (Entscheidungen Gruender 13.12.: „Eng lockern“ und „Sandbox bleibt“): Stab-Sitzung auf Main hinter Schaltern des Gründers.

k1: Schalter `stab_nachrichten` (laufzeit/konfiguration.json, ausgeliefert aus): `launcher.interaktiv` startet die Stab-Sitzung zusätzlich mit
`--settings <Overlay>`; das Overlay liegt unter laufzeit/sitzungen_aktiv/<sitzung>.settings.json (0600, am Ende gelöscht) und erlaubt SendMessage und
ListAgents. Weil `deny` nach der Doku von Claude Code gegen jedes `allow` gewinnt, stehen beide nicht mehr in `profile.EINSTELLUNGEN_VERBOTEN`; der Guard
lässt sie nur mit gültigem Beleg der Stab-Sitzung und eingeschaltetem Schalter durch. k2: Nachweis `guard.nachricht` je durchgelassener SendMessage.
k3: Schalter `stab_lauf_ohne_rueckfrage`: dasselbe Overlay erlaubt `./firma lauf` und `./firma story fortsetzen`. k4: Lagebild-Auftakt als erste Eingabe.
k5: Regel des Profils stab zu Aufträgen an Teams. k6: Entscheidungseintrag 117, OFFEN U17e-1 bis -4 erledigt.
Alter Stand: Es gibt weder Schalter noch Overlay, Auftakt, Regel, Nachweis oder Eintrag; jeder Test ist rot (AttributeError oder falsche Erwartung).
U17h: Die Schalter sind k9-Schalter (`backlog.STAB_NACHRICHTEN_SCHALTER`, `backlog.STAB_LAUF_SCHALTER`, Tabelle `k9_schalter`); die Tests schalten über den
Weg des Gründers (`backlog.k9_einschalten_mensch`), nicht mehr über laufzeit/konfiguration.json. Die neuen Tests zu U17h stehen in
`test_u17h_stab_schalter.py`."""
import importlib.util
import json
import os
import stat
import subprocess
import sys
from pathlib import Path
from unittest import mock

from hilfe import PLATTFORMEN_ORDNER, FirmaTest, kleines_modell, vereinbarungen_anlegen
from test_launcher import LauferTest
import test_guard  # als Modul: Seine Testklassen laufen so nicht ein zweites Mal
import test_stab_sitzung

import backlog
import guard
import kern
import launcher
import profile

REPO = Path(PLATTFORMEN_ORDNER).parent
NACHRICHT = "SendMessage"
LISTE = "ListAgents"
NIE = ("RemoteTrigger", "PushNotification", "Monitor", "Workflow")
STAB_NACHRICHTEN = backlog.STAB_NACHRICHTEN_SCHALTER
STAB_LAUF = backlog.STAB_LAUF_SCHALTER
STAB_SCHALTER = (STAB_NACHRICHTEN, STAB_LAUF)


def schalten(stand, *namen):
    """U17h: Der Gründer schaltet im eigenen Terminal (Weg von S-459); der Test muss dafür außerhalb eines Agenten laufen (`als(None)`)."""
    weg = backlog.k9_einschalten_mensch if stand else backlog.k9_ausschalten_mensch
    for name in namen:
        antwort = weg("gruender", name, "Probe U17f")
        if antwort["status"] != "DECIDED":
            raise AssertionError(antwort)


def erzeugen_modul():
    """`bootstrap/erzeugen.py` als Modul, ohne es zu starten."""
    spec = importlib.util.spec_from_file_location("erzeugen_u17f", REPO / "bootstrap" / "erzeugen.py")
    modul = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modul)
    return modul


class U17fSchalter(FirmaTest):
    """k1, k3: die Schalter, ausgeliefert aus. U17h: k9-Schalter in der Tabelle `k9_schalter`, an nur mit dem Stand an in der jüngsten Zeile."""

    def test_s1_schalter_ausgeliefert_aus(self):
        self.assertEqual(STAB_SCHALTER, ("stab_nachrichten", "stab_lauf_ohne_rueckfrage"))
        for name in STAB_SCHALTER:
            with self.subTest(schalter=name):
                self.assertIn(name, backlog.K9_SCHALTER)
                self.assertNotIn(name, kern.KONFIG_STANDARD)
                self.assertFalse(backlog.schalter_an(name))
        self.assertEqual(launcher._stab_schalter(), (False, False))
        self.assertIsNone(profile.stab_sitzung_overlay(*launcher._stab_schalter()))

    def test_s1_negativ_nur_genau_true_ist_an(self):
        for wert in ("true", 1, "ja", [], {"ein": True}, None, False):
            with self.subTest(wert=wert):
                self.assertIsNone(profile.stab_sitzung_overlay(wert, wert))
        self.assertEqual(profile.stab_sitzung_overlay(True), {"permissions": {"allow": [NACHRICHT, LISTE]}})
        self.assertFalse(backlog.schalter_an("stab_unbekannt"), "nur die Schalter aus K9_SCHALTER")
        kern.konfiguration_setzen(**{STAB_NACHRICHTEN: True, STAB_LAUF: True})
        self.assertFalse(backlog.schalter_an(STAB_NACHRICHTEN), "laufzeit/konfiguration.json zählt nicht (U17h)")
        with self.als(None):
            schalten(True, STAB_NACHRICHTEN)
            self.assertTrue(backlog.schalter_an(STAB_NACHRICHTEN))
            schalten(False, STAB_NACHRICHTEN)
        self.assertFalse(backlog.schalter_an(STAB_NACHRICHTEN), "es gilt die jüngste Zeile")

    def test_s7_negativ_kein_code_setzt_einen_schalter(self):
        """Schalter nur vom Gründer setzbar: Kein Python-Modul der Plattform, des Bootstraps, des Pakets oder der Werkzeuge außer `backlog.py` (Register
        K9_SCHALTER) nennt einen Schalter als Text (Schlüssel), keines als Argument; die Konstanten lesen nur `backlog.py` (Definition, `_k9_schalten`),
        `guard.py` und `launcher.py` (Leser). Keine Datei des Modells, des Bootstraps (Vorlagen) oder des Umzugs nennt die Namen. So gibt es keinen Befehl,
        kein Werkzeug und keine Vorlage, die sie schreiben; der einzige Weg ist `backlog._k9_schalten` des Gründers (U17h)."""
        import ast
        endungen = {".json", ".yaml", ".yml", ".sh", ".cmd", ".toml", ".plist", ".service", ".timer"}
        konstanten = {"STAB_NACHRICHTEN_SCHALTER", "STAB_LAUF_SCHALTER"}
        register = REPO / "plattformen" / "backlog.py"
        leser = {REPO / "plattformen" / name for name in ("backlog.py", "guard.py", "launcher.py")}
        funde = []
        for wurzel in ("plattformen", "bootstrap", "paket", "operator", "model", "umzug"):
            for datei in sorted((REPO / wurzel).rglob("*")):
                teile = datei.relative_to(REPO).parts
                if not datei.is_file() or "tests" in teile or "k11-widerruf.d" in teile:  # das Register beschreibt nur, wie der Gründer widerruft
                    continue
                text = datei.read_text(encoding="utf-8", errors="replace")
                if datei.suffix in endungen:
                    funde += [f"{datei.relative_to(REPO)}:{name}" for name in STAB_SCHALTER if name in text]
                if datei.suffix != ".py":
                    continue
                for knoten in ast.walk(ast.parse(text)):
                    if isinstance(knoten, ast.Constant) and knoten.value in STAB_SCHALTER and datei != register:
                        funde.append(f"{datei.relative_to(REPO)}:{knoten.lineno}:text")
                    elif isinstance(knoten, ast.keyword) and knoten.arg in STAB_SCHALTER:
                        funde.append(f"{datei.relative_to(REPO)}:{knoten.value.lineno}:argument")
                    elif isinstance(knoten, ast.Attribute) and knoten.attr in konstanten and datei not in leser:
                        funde.append(f"{datei.relative_to(REPO)}:{knoten.lineno}:{knoten.attr}")
        self.assertEqual(funde, [])
        for name in ("guard.py", "launcher.py"):
            quelle = (REPO / "plattformen" / name).read_text(encoding="utf-8")
            with self.subTest(leser=name):
                for schreiber in ("konfiguration_setzen", "k9_einschalten_mensch", "k9_ausschalten_mensch", "_k9_schalten", "INSERT INTO k9_schalter"):
                    self.assertNotIn(schreiber, quelle)


class U17fSchalterGuard(test_guard.GuardTest):
    """Schalter nur vom Gründer setzbar: Kein Agent schreibt laufzeit/konfiguration.json, weder mit Write noch über Bash (Guard; die Sandbox sperrt
    `./laufzeit` zusätzlich)."""

    def test_s7_negativ_agent_schreibt_die_konfiguration_nicht(self):
        ziel = str(self.home / "laufzeit" / "konfiguration.json")
        for agent in ("stabs-agent", "unternehmensarchitekt", "a1-autor-1"):
            with self.subTest(agent=agent), self.als(agent):
                self.gesperrt(self.werkzeug("Write", file_path=ziel, content='{"stab_nachrichten": true}'))
                self.gesperrt(self.werkzeug("Edit", file_path=ziel, old_string="{", new_string='{"stab_nachrichten": true,'))
                self.gesperrt(self.bash("echo '{\"stab_nachrichten\": true}' > laufzeit/konfiguration.json"))
        self.assertFalse(backlog.schalter_an(STAB_NACHRICHTEN))


class U17fEinstellungen(FirmaTest):
    """k1: Welcher Weg gewählt ist. `deny` der gemeinsamen Einstellungen ohne SendMessage und ListAgents (sonst gewänne es gegen das Overlay), der Rest
    unverändert; RemoteTrigger, PushNotification, Monitor und Workflow bleiben überall verboten."""

    def test_s1_deny_ohne_nachrichten_nach_dem_muster_der_freigaben(self):
        for werkzeug in profile.STAB_NACHRICHTEN_WERKZEUGE:
            with self.subTest(werkzeug=werkzeug):
                self.assertIn(werkzeug, profile.VERBOTEN)
                self.assertNotIn(werkzeug, profile.EINSTELLUNGEN_VERBOTEN)
        self.assertEqual(profile.EINSTELLUNGEN_VERBOTEN,
                         [v for v in profile.VERBOTEN if v not in profile.STAB_SITZUNG_FREIGEGEBEN + profile.STAB_NACHRICHTEN_WERKZEUGE])
        einstellungen = erzeugen_modul().einstellungen(sys.executable, self.home)
        deny, allow = einstellungen["permissions"]["deny"], einstellungen["permissions"]["allow"]
        self.assertNotIn(NACHRICHT, deny)
        self.assertNotIn(LISTE, deny)
        for werkzeug in (NACHRICHT, LISTE, *profile.STAB_LAUF_BASH):
            self.assertNotIn(werkzeug, allow, "die gemeinsame Datei erlaubt nichts davon")

    def test_s1_negativ_nie_erlaubt_bleibt_ueberall_verboten(self):
        einstellungen = erzeugen_modul().einstellungen(sys.executable, self.home)
        for werkzeug in NIE:
            with self.subTest(werkzeug=werkzeug):
                self.assertIn(werkzeug, profile.VERBOTEN)
                self.assertIn(werkzeug, profile.EINSTELLUNGEN_VERBOTEN)
                self.assertIn(werkzeug, einstellungen["permissions"]["deny"])
                self.assertIn(werkzeug, profile.disallowed_tools("stab"))
                self.assertNotIn(werkzeug, profile.stab_sitzung_overlay(True, True)["permissions"]["allow"])

    def test_s3_laeufe_unveraendert(self):
        """Für `./firma architekt` und alle Läufe ändert sich nichts: Werkzeuge der Profile und der Befehl eines Laufs sind mit und ohne Schalter gleich."""
        vorher = {name: (profile.allowed_tools(name), profile.disallowed_tools(name)) for name in profile.PROFILE}
        befehl_vorher = launcher._befehl("claude", "stabs-agent", "m", "mcp.json", "stab", 40, 1.0, "Lauf L-1.", None)
        with self.als(None):
            schalten(True, STAB_NACHRICHTEN, STAB_LAUF)
        self.assertEqual({name: (profile.allowed_tools(name), profile.disallowed_tools(name)) for name in profile.PROFILE}, vorher)
        self.assertEqual(launcher._befehl("claude", "stabs-agent", "m", "mcp.json", "stab", 40, 1.0, "Lauf L-1.", None), befehl_vorher)
        self.assertNotIn("Bash(./firma story fortsetzen:*)", profile.allowed_tools("stab"))
        self.assertIn(NACHRICHT, profile.disallowed_tools("stab"))


class U17fSitzung(LauferTest):
    """k1, k3, k4: Overlay und Auftakt in `launcher.interaktiv`, nur für den Stab."""

    def setUp(self):
        super().setUp()
        vereinbarungen_anlegen(self.home)  # S-1627

    def starten(self, agent="stabs-agent", fehler=None):
        """Startet die Sitzung mit einer Attrappe für claude; liefert (argv, Overlay-Inhalt und Rechte während der Sitzung, Antwort)."""
        gesehen = {}

        def claude(argv, **_):
            gesehen["argv"] = list(argv)
            if "--settings" in argv:
                pfad = Path(argv[argv.index("--settings") + 1])
                gesehen["pfad"] = pfad
                gesehen["inhalt"] = json.loads(pfad.read_text(encoding="utf-8"))
                gesehen["rechte"] = stat.S_IMODE(pfad.stat().st_mode)
                gesehen["offen"] = launcher.offene_sitzungen()
                launcher.sitzungen_aufraeumen()
                gesehen["nach_aufraeumen"] = pfad.exists()
            if fehler:
                raise fehler
            return subprocess.CompletedProcess(argv, 0)

        with self.als(None), mock.patch.object(launcher.subprocess, "run", side_effect=claude):
            antwort = launcher.interaktiv(agent)
        return gesehen, antwort

    def sitzung_von(self, argv):
        return argv[argv.index("--session-id") + 1]

    def an(self, *namen):
        """U17h: Der Gründer schaltet im eigenen Terminal ein (k9)."""
        with self.als(None):
            schalten(True, *namen)

    def test_s4_ohne_schalter_kein_overlay_aber_auftakt(self):
        gesehen, antwort = self.starten()
        self.ok(antwort)
        argv = gesehen["argv"]
        self.assertEqual(argv[1:], ["--agent", "stabs-agent", "--session-id", self.sitzung_von(argv), profile.STAB_AUFTAKT])
        self.assertNotIn("--settings", argv)
        self.assertEqual(list((kern.laufzeit() / "sitzungen_aktiv").glob("*.settings.json")), [])

    def test_s1_mit_schalter_nachrichten_overlay_0600_und_danach_geloescht(self):
        self.an(STAB_NACHRICHTEN)
        gesehen, antwort = self.starten()
        self.ok(antwort)
        sitzung = self.sitzung_von(gesehen["argv"])
        self.assertEqual(gesehen["pfad"], kern.laufzeit() / "sitzungen_aktiv" / f"{sitzung}.settings.json")
        self.assertEqual(gesehen["rechte"], 0o600)
        self.assertEqual(gesehen["inhalt"], {"permissions": {"allow": [NACHRICHT, LISTE]}})
        self.assertEqual(gesehen["argv"][-1], profile.STAB_AUFTAKT, "der Auftakt bleibt das letzte Argument")
        self.assertFalse(gesehen["pfad"].exists(), "nach dem Ende gelöscht")

    def test_s3_lauf_ohne_rueckfrage_bringt_die_muster_ins_overlay(self):
        self.an(STAB_LAUF)
        gesehen, _ = self.starten()
        self.assertEqual(gesehen["inhalt"], {"permissions": {"allow": ["Bash(./firma lauf:*)", "Bash(./firma story fortsetzen:*)"]}})
        self.an(STAB_NACHRICHTEN)
        gesehen, _ = self.starten()
        self.assertEqual(gesehen["inhalt"]["permissions"]["allow"], [NACHRICHT, LISTE, "Bash(./firma lauf:*)", "Bash(./firma story fortsetzen:*)"])

    def test_s1_negativ_architekt_ohne_overlay_und_ohne_auftakt(self):
        self.an(STAB_NACHRICHTEN, STAB_LAUF)
        gesehen, antwort = self.starten("unternehmensarchitekt")
        self.ok(antwort)
        argv = gesehen["argv"]
        self.assertEqual(argv[1:], ["--agent", "unternehmensarchitekt", "--session-id", self.sitzung_von(argv)])
        self.assertNotIn("pfad", gesehen)

    def test_s1_negativ_schalter_nicht_true_kein_overlay(self):
        """U17h: nur der Stand an in der jüngsten Zeile von `k9_schalter`; ein anderer Stand und laufzeit/konfiguration.json zählen nicht."""
        with kern.transaktion() as db:
            for name, stand in ((STAB_NACHRICHTEN, "true"), (STAB_LAUF, "1")):
                db.execute("INSERT INTO k9_schalter (id, schalter, stand, grund, mensch, ts) VALUES (?, ?, ?, ?, ?, ?)",
                           (kern.neue_id(db, "SK9"), name, stand, "Probe", "gruender", kern.jetzt_iso()))
        kern.konfiguration_setzen(**{STAB_NACHRICHTEN: True, STAB_LAUF: True})
        gesehen, _ = self.starten()
        self.assertNotIn("--settings", gesehen["argv"])

    def test_s1_overlay_ist_keine_marke_und_bleibt_waehrend_der_sitzung(self):
        self.an(STAB_NACHRICHTEN)
        gesehen, _ = self.starten()
        sitzung = self.sitzung_von(gesehen["argv"])
        self.assertEqual(gesehen["offen"], [{"sitzung": sitzung, "agent": "stabs-agent"}])
        self.assertTrue(gesehen["nach_aufraeumen"], "das Aufräumen während der Sitzung lässt das Overlay stehen")
        self.assertEqual([e for e in self.kette() if e["art"] == "launcher.sitzung_abgerissen"], [])

    def test_s1_overlay_geloescht_auch_wenn_claude_scheitert(self):
        self.an(STAB_NACHRICHTEN)
        gesehen, antwort = self.starten(fehler=OSError("claude kaputt"))
        self.assertEqual(antwort["status"], "REFUSED")
        self.assertFalse(gesehen["pfad"].exists())
        self.assertEqual(list((kern.laufzeit() / "sitzungen_aktiv").glob("*.json")), [])

    def test_s1_aufraeumen_entfernt_das_overlay_einer_abgerissenen_sitzung(self):
        ordner = kern.laufzeit() / "sitzungen_aktiv"
        tot = subprocess.Popen([sys.executable, "-c", "pass"], stdin=subprocess.DEVNULL)
        tot.wait()
        kern.json_schreiben(ordner / "s-tot.json", {"agent": "stabs-agent", "sitzung": "s-tot", "launcher_pid": tot.pid})
        kern.json_schreiben(ordner / "s-tot.settings.json", {"permissions": {"allow": [NACHRICHT]}})
        kern.json_schreiben(ordner / "s-ohne.settings.json", {"permissions": {"allow": [NACHRICHT]}})
        with self.als(None):
            self.assertEqual(launcher.sitzungen_aufraeumen(), ["s-tot"])
        self.assertEqual(list(ordner.glob("*.json")), [])

    def test_s1_gemeinsame_einstellungen_unveraendert(self):
        datei = self.home / ".claude" / "settings.json"
        datei.parent.mkdir(parents=True, exist_ok=True)
        datei.write_text('{"permissions": {"deny": ["RemoteTrigger"]}}\n', encoding="utf-8")
        vorher = datei.read_bytes()
        self.an(STAB_NACHRICHTEN, STAB_LAUF)
        gesehen, _ = self.starten()
        self.assertNotEqual(gesehen["pfad"], datei)
        self.assertEqual(datei.read_bytes(), vorher)


class U17fAuftakt(FirmaTest):
    """k4: fester Text in profile.py, kein Freitext von außen."""

    def test_s4_auftakt_nennt_jeden_schritt(self):
        text = profile.STAB_AUFTAKT
        self.assertFalse(text.startswith("-"), "nie als Option von claude lesbar")
        for teil in ("(1) Lies postfach/von-grundstruktur/vereinbarungen-arbeitsweise.md",
                     "(2) Lies postfach/von-grundstruktur/architekt-logbuch.md ab deiner letzten eigenen Quittung, ohne Quittung die letzten 40 Zeilen",
                     "(3) Führe `./firma lage` und `./firma status` aus. Jeder Aufruf von ./firma steht allein in der Zeile",
                     "(4) Fasse Gruender in höchstens 8 Zeilen zusammen, was offen ist und was als Nächstes kommt",
                     # U17p (geänderte Erwartung, k2): Punkt 5 startet den Loop selbst, statt ihn Gruender vorzuschlagen (Abschnitt 1a der Vereinbarungen)
                     "(5) Starte selbst `/loop 10m` mit dem Auftrag aus Abschnitt 1a der Vereinbarungen"):
            with self.subTest(teil=teil):
                self.assertIn(teil, text)
        stellen = [text.index(f"({n})") for n in range(1, 6)]
        self.assertEqual(stellen, sorted(stellen))
        self.assertNotIn("|", text)

    def test_s4_negativ_auftakt_ist_konstant(self):
        """Der Launcher nimmt den Text nur aus `profile.STAB_AUFTAKT`, nie aus Umgebung, Konfiguration oder Auftrag."""
        quelle = (PLATTFORMEN_ORDNER / "launcher.py").read_text(encoding="utf-8")
        self.assertEqual(quelle.count("STAB_AUFTAKT"), quelle.count("profile.STAB_AUFTAKT"), "nur der Wert aus profile, keine eigene Fassung")
        self.assertEqual(quelle.count("befehl.append(profile.STAB_AUFTAKT)"), 1)


class U17pAuftakt(FirmaTest):
    """U17p (Wort des Gründers 14.12., Stehender Auftrag des Stabs, Punkt 1 „Eingang und Loop“): Der Auftakt startet den Loop selbst und verweist auf den
    Abschnitt „Stehender Auftrag des Stabs“. Alter Stand: Punkt 5 lautet „Schlage Gruender `/loop 10m` … vor“, (2a) fehlt; jeder Test hier ist dort rot."""

    PUNKT_2A = "(2a) Lies in den Vereinbarungen den Abschnitt ‚Stehender Auftrag des Stabs‘ und handle danach."
    AUFTRAG_1A = ("Nachrichten des Architekten", "postfach/an-grundstruktur", "Logbuch ab der letzten Quittung", "Eskalationen", "offene Außenschritte",
                  "prüfen, abarbeiten, quittieren")

    def punkt_5(self):
        return profile.STAB_AUFTAKT.split("(5)", 1)[1]

    def test_s1_punkt_5_startet_den_loop_selbst(self):
        fuenf = self.punkt_5()
        self.assertTrue(fuenf.startswith(" Starte selbst `/loop 10m` mit dem Auftrag aus Abschnitt 1a der Vereinbarungen ("), fuenf)
        for teil in self.AUFTRAG_1A:
            with self.subTest(teil=teil):
                self.assertIn(teil, fuenf)
        self.assertTrue(fuenf.endswith("Frag nicht vorher."), "ohne Rückfrage, als letzter Satz des Auftakts")

    def test_s1_punkt_2a_verweist_auf_den_stehenden_auftrag(self):
        text = profile.STAB_AUFTAKT
        self.assertEqual(text.count(self.PUNKT_2A), 1)
        self.assertLess(text.index("(2)"), text.index("(2a)"))
        self.assertLess(text.index("(2a)"), text.index("(3)"), "nach dem Lesen, vor Lage und Status")

    def test_s2_negativ_vorschlagen_nicht_mehr_fuer_den_loop(self):
        """Weder „vorschlagen“ noch das getrennte „schlage … vor“: Der Stab fragt Gruender nicht, ob er den Loop starten soll."""
        text = profile.STAB_AUFTAKT.casefold()
        for wort in ("vorschlag", "schlage", "schlägst"):
            with self.subTest(wort=wort):
                self.assertNotIn(wort, text)
        fuenf = self.punkt_5().casefold()
        self.assertNotIn("schlag", fuenf)
        self.assertNotIn("frag gruender", fuenf)
        self.assertIn("/loop 10m", fuenf)

    def test_s3_fester_text_ohne_freitext_und_nie_mit_minus(self):
        """k3 (Regel aus U17f k4): Der Auftakt mit den neuen Punkten ist ein fester Text in profile.py (ein Literal, keine Formatierung, keine Variable),
        beginnt nie mit „-“ und hat keine Pipe."""
        import ast
        baum = ast.parse((PLATTFORMEN_ORDNER / "profile.py").read_text(encoding="utf-8"))
        werte = [k.value for k in baum.body if isinstance(k, ast.Assign) and any(isinstance(z, ast.Name) and z.id == "STAB_AUFTAKT" for z in k.targets)]
        self.assertEqual(len(werte), 1)
        self.assertIsInstance(werte[0], ast.Constant, "nur Literale, kein f-String, kein Verweis")
        self.assertEqual(werte[0].value, profile.STAB_AUFTAKT)
        text = profile.STAB_AUFTAKT
        self.assertIn(self.PUNKT_2A, text)
        self.assertIn("Starte selbst `/loop 10m`", text)
        self.assertFalse(text.startswith("-"))
        self.assertFalse(text.lstrip().startswith("-"))
        self.assertNotIn("|", text)
        self.assertNotIn("{", text)

    def pruefe_s4_offen_u17p_m1_und_changelog(self):
        """U17q (geänderte Erwartung): Der Eintrag von U17p steht seit U17q nicht mehr ganz oben (neuer Eintrag oben, Rahmen; Muster U17o für U17m); er steht
        genau einmal und über allen Einträgen vom 13.12."""
        text = (PLATTFORMEN_ORDNER / "OFFEN.md").read_text(encoding="utf-8")
        self.assertIn("## U17p ", text)
        zeile = next(z for z in text.splitlines() if z.startswith("- U17p-M1,"))
        for teil in ("echten Stab-Sitzung auf Main", "`/loop 10m`", "ohne Rückfrage", "Wer handelt:"):
            with self.subTest(teil=teil):
                self.assertIn(teil, zeile)
        zeilen = (PLATTFORMEN_ORDNER / "CHANGELOG.md").read_text(encoding="utf-8").splitlines()
        eintraege = [i for i, z in enumerate(zeilen) if z.startswith("- 2026-12-14 U17p")]
        self.assertEqual(len(eintraege), 1)
        self.assertIn("org-v0.19.18", zeilen[eintraege[0]])
        self.assertLess(eintraege[0], next(i for i, z in enumerate(zeilen) if z.startswith("- 2026-12-13 ")), "über den Einträgen vom 13.12.")


class U17pSitzung(LauferTest):
    """U17p, k3: Der Launcher gibt genau den neuen Auftakt als erste Eingabe, ohne und mit Schaltern (Overlay davor). Nutzt `starten` und `an` aus
    U17fSitzung als Funktionen, damit deren Tests nicht ein zweites Mal laufen."""

    def setUp(self):
        super().setUp()
        vereinbarungen_anlegen(self.home)  # S-1627

    def test_s3_sitzung_bekommt_den_neuen_auftakt_als_letztes_argument(self):
        self.assertIn("Starte selbst `/loop 10m`", profile.STAB_AUFTAKT)
        for schalter in ((), (STAB_NACHRICHTEN, STAB_LAUF)):
            with self.subTest(schalter=schalter):
                if schalter:
                    U17fSitzung.an(self, *schalter)
                gesehen, antwort = U17fSitzung.starten(self)
                self.ok(antwort)
                letztes = gesehen["argv"][-1]
                self.assertEqual(letztes, profile.STAB_AUFTAKT)
                self.assertIn(U17pAuftakt.PUNKT_2A, letztes)
                self.assertIn("Frag nicht vorher.", letztes)
                self.assertFalse(letztes.startswith("-"))


class S1627Auftakt(LauferTest):
    """S-1627: Der Launcher wählt den Auftakt fest im Code an der Überschrift „Stehender Auftrag des Stabs“ in den Vereinbarungen. Alter Stand: immer
    `STAB_AUFTAKT`; die Fälle ohne Überschrift und ohne Datei sind dort rot."""

    VEREINBARUNGEN = ("postfach", "von-grundstruktur", "vereinbarungen-arbeitsweise.md")

    def letztes(self):
        gesehen, antwort = U17fSitzung.starten(self)
        self.ok(antwort)
        return gesehen["argv"][-1]

    def test_s1_ueberschrift_da_auftakt_wortgleich(self):
        for zeile in ("## 8. Stehender Auftrag des Stabs (Gruender 14.12.)", "# Stehender Auftrag des Stabs"):
            with self.subTest(zeile=zeile):
                vereinbarungen_anlegen(self.home, f"# Vereinbarungen\n\nText.\n\n{zeile}\n\nMehr.\n")
                self.assertEqual(self.letztes(), profile.STAB_AUFTAKT)

    def test_s2_ueberschrift_fehlt_kurzer_auftakt(self):
        aus_dem_paket = "# Vereinbarungen zur Arbeitsweise\n\nNoch keine Vereinbarungen, kein stehender Auftrag, kein Dauerwort.\n"
        for text in (aus_dem_paket, aus_dem_paket + "Lies den Abschnitt ‚Stehender Auftrag des Stabs‘.\n", "#Stehender Auftrag des Stabs\n",
                     "#\nStehender Auftrag des Stabs\n"):
            with self.subTest(text=text):
                vereinbarungen_anlegen(self.home, text)
                self.assertEqual(self.letztes(), profile.STAB_AUFTAKT_KURZ)

    def test_s3_datei_fehlt_oder_unlesbar_kurzer_auftakt(self):
        datei = self.home.joinpath(*self.VEREINBARUNGEN)
        self.assertFalse(datei.exists())
        self.assertEqual(self.letztes(), profile.STAB_AUFTAKT_KURZ)
        datei.parent.mkdir(parents=True, exist_ok=True)
        datei.write_bytes(b"## Stehender Auftrag des Stabs\n\xff\n")
        self.assertEqual(self.letztes(), profile.STAB_AUFTAKT_KURZ)
        datei.unlink()
        datei.mkdir()
        self.assertEqual(self.letztes(), profile.STAB_AUFTAKT_KURZ)

    def test_s4_negativ_kurzer_auftakt_ohne_schleife_vereinbarungen_und_namen(self):
        text = profile.STAB_AUFTAKT_KURZ
        self.assertFalse(text.startswith("-"))
        for wort in ("/loop", "schleife", "vereinbarung", "gruender", "gruender "):
            with self.subTest(wort=wort):
                self.assertNotIn(wort, text.casefold())
        for teil in ("`./firma status`", "geruest/START.md", "warte"):
            with self.subTest(teil=teil):
                self.assertIn(teil, text)


class U17qStehenderAuftrag(FirmaTest):
    """U17q (Wort des Gründers 14.12., Vereinbarungen Abschnitt 8 „Stehender Auftrag des Stabs“, alle vier Punkte): Mandat, Agententext und Auftakt tragen den
    stehenden Auftrag, die Grenzen aus 8.4 und die feste Klausel; kein neues Recht im Code. Alter Stand: Mandat, Regel und Auftakt nennen weder Abschnitt 8
    noch das Dauerwort; jeder Test hier ist dort rot."""

    MANDAT = REPO / "mandates" / "stabs-agent.md"
    KOPF = "Stehender Auftrag (Vereinbarungen Abschnitt 8, Gruender 14.12.)"
    KLAUSEL = "„Dauerwort Gruender 14.12. (Vereinbarungen Abschnitt 8.4): <Fall in einem Satz>“"
    # Gruenders Wortlaut der vier Punkte (Vereinbarungen Abschnitt 8, per Klick 14.12.)
    PUNKTE = (
        "(1) Eingang und Loop: „Nach jedem Start startet er selbst `/loop 10m` und arbeitet ab: Nachrichten vom Architekten, Postfach, Logbuch, Eskalationen, "
        "offene Außenschritte. Er quittiert und meldet dir nur, was nur du tun kannst.“",
        "(2) Eskalationen klären: „Eskalationen der Organisation klärt er selbst mit E-PO, T-PO und dem Architekten (retry, reroute, reprioritize, defer, "
        "accept.until, resolve.evidence). Zu dir kommen nur Ziel, Budget, Go, Veröffentlichung und echte Sperren.“",
        "(3) Teams anstoßen: „Auf eigenen Befund stößt er die E-POs mit `./firma lauf <einheit>-po` an, gibt Hinweise an T-UTs weiter und meldet das dem "
        "Architekten. Einen T-UT startet er nie direkt.“",
        "(4) Tore mit Dauerwort: „Dein stehendes Wort in den Vereinbarungen gilt als Klausel für: Kriterien-Freigaben an Stories nach Zustimmung des E-PO und "
        "Entscheidung des Architekten, `story fortsetzen` und Verwerfungen als Folge. Nie für Ziel, Budget, Go, Einspielen oder Schalter.“",
    )
    NIE_8_4 = "Nie mit Dauerwort: Ziel, Budget, Go und Veröffentlichung, Einspielen, Schalter, Vollmacht, Daueraufträge, Mandate"

    def absatz(self):
        """Der Abschnitt im Mandat, Zeilenumbrüche und Einzug zu einem Leerzeichen zusammengefasst."""
        text = self.MANDAT.read_text(encoding="utf-8")
        self.assertEqual(text.count(f"\n{self.KOPF}:"), 1, "genau ein Abschnitt, als eigener Absatz")
        roh = text.split(f"\n{self.KOPF}:", 1)[1].split("\nKill-Switch:", 1)[0]
        return " ".join(roh.split())

    def regeln_mit(self, profilname="stab"):
        return [r for r in profile.PROFILE[profilname]["regeln"] if self.KOPF in r]

    def teil(self):
        """Der Absatz „Stehender Auftrag“ in der Regel des Profils stab, bis zum Ende der Regel."""
        regeln = self.regeln_mit()
        self.assertEqual(len(regeln), 1, "genau eine Regel trägt den Absatz")
        self.assertTrue(regeln[0].startswith("Stab-Sitzung des Gründers (VZ-1b, A-177)"), "Absatz in einer bestehenden Regel (Zeilengrenze)")
        return regeln[0].split(self.KOPF, 1)[1]

    def stab(self):
        m = kleines_modell()
        agent = next(a for a in m["agents"] if a["id"] == kern.STAB_AGENT)
        blueprint = next(b for b in m["blueprints"] if b["id"] == "stabs-agent")
        return agent, blueprint, m

    # k1: Mandat
    def test_s1_mandat_hat_den_abschnitt_mit_den_vier_punkten(self):
        absatz = self.absatz()
        for punkt in self.PUNKTE:
            with self.subTest(punkt=punkt[:30]):
                self.assertIn(punkt, absatz)
        stellen = [absatz.index(f"({n})") for n in range(1, 5)]
        self.assertEqual(stellen, sorted(stellen))

    def test_s1_mandat_nennt_die_grenzen_aus_8_4(self):
        absatz = self.absatz()
        for teil in ("Grenzen (8.4)", self.NIE_8_4, "umgeht kein REFUSED", "keine Rückfrage der Plattform", "„ohne Sandbox“", "„immer erlauben“",
                     "(nur Terminal), bleibt bei Gruender", "Kriterien an Ziel oder Feature bleiben bei Gruender", "Emulationsregel",
                     "nur für Features ohne Story und Eskalationen dazu", "das erste Verwerfen einer Story, eines Epics oder eines Ziels bleibt bei Gruender",
                     "Rückmeldepflicht U17e", "zurücknehmen"):
            with self.subTest(teil=teil):
                self.assertIn(teil, absatz)

    def test_s1_mandat_traegt_die_feste_klausel_woertlich(self):
        absatz = self.absatz()
        self.assertIn(f"Die Klausel lautet fest {self.KLAUSEL}", absatz)
        self.assertIn("schreibt nie etwas anderes hinein", absatz)

    def test_s1_mandat_abschnitt_8_geht_dem_satz_aus_entscheidungsfreiheiten_vor(self):
        absatz = self.absatz()
        self.assertIn("Abschnitt 8 geht dem Satz „Stab-Sitzung: Dort trifft der Stab keine eigene Entscheidung“ (entscheidungsfreiheiten.md, Abschnitt 1) vor",
                      absatz)
        self.assertIn("Kein neues Recht im Code", absatz)

    def test_s1_negativ_mandat_fassung_und_weitergereichtes_wort_bleiben(self):
        """Die Fassung des Mandats bleibt 0.5, das weitergereichte Wort bleibt die Regel; das Dauerwort ist nur für die Fälle aus 8.4 die Ausnahme."""
        text = self.MANDAT.read_text(encoding="utf-8")
        self.assertIn("Version: 0.5", text.splitlines()[0])
        self.assertIn("Klausel ist nur Gruenders eigener Satz in der Stab-Sitzung", text)
        self.assertLess(text.index("\nWeitergereichtes Wort (U17m"), text.index(f"\n{self.KOPF}:"))
        self.assertIn("Für genau diese Fälle ist das Dauerwort die Ausnahme zum weitergereichten Wort", self.absatz())

    # k2: Agententext
    def test_s2_regel_stehender_auftrag_mit_den_vier_punkten(self):
        teil = self.teil()
        for stueck in ("(1) Eingang und Loop", "selbst `/loop 10m`", "Nachrichten vom Architekten, Postfach, Logbuch, Eskalationen, offene Außenschritte",
                       "du fragst dafür nicht", "(2) Eskalationen klären", "(retry, reroute, reprioritize, defer, accept.until, resolve.evidence)",
                       "Zu Gruender kommen nur Ziel, Budget, Go, Veröffentlichung und echte Sperren", "(3) Teams anstoßen", "`./firma lauf <einheit>-po`",
                       "Einen T-UT startest du nie direkt", "(4) Tore mit Dauerwort", "nach Zustimmung des E-PO und Entscheidung des Architekten",
                       "`story fortsetzen` nur mit Ursache und geändertem Zustand", "Verwerfungen als Folge",
                       "per Bus an `unternehmensarchitekt` (Rückmeldepflicht)"):
            with self.subTest(stueck=stueck):
                self.assertIn(stueck, teil)
        stellen = [teil.index(f"({n})") for n in range(1, 5)]
        self.assertEqual(stellen, sorted(stellen))

    def test_s2_agentendatei_und_subagent_tragen_die_regel_in_der_zeilengrenze(self):
        agent, blueprint, m = self.stab()
        regel = self.regeln_mit()[0]
        text = profile.agentendatei(agent, blueprint, m)
        self.assertIn(f"- {regel}\n", text)
        self.assertLessEqual(len(text.splitlines()), erzeugen_modul().MAX_ZEILEN_AGENT, "agentendatei_zu_lang")
        self.assertIn(regel, profile.subagent_regeln(agent, blueprint, m))
        variante = profile.stab_sitzung_agent(agent, blueprint, m, True)
        self.assertIn(self.KOPF, variante[kern.STAB_AGENT]["prompt"], "auch die Variante der Stab-Sitzung (U17l)")

    def test_s2_negativ_nur_im_profil_stab(self):
        mit = sorted(name for name, p in profile.PROFILE.items() if any(self.KOPF in r or "Dauerwort" in r for r in p["regeln"]))
        self.assertEqual(mit, ["stab"])
        self.assertEqual(len(self.regeln_mit()), 1)

    def test_s2_negativ_kein_neues_recht_im_code(self):
        """Kein neues Recht im Code. U17s (geänderte Erwartung, Grund in Ergebnisdatei der Umsetzung): Seit U17s liest der Code das Dauerwort, aber nur, um zu verweigern
        und zu kennzeichnen (Entscheidung des Architekten 14.12.: „kein neues Recht, nur Durchsetzung und Kennzeichnung“). Es nennen es genau kern.py (Präfix,
        Prüfung der Aufrufstelle, Kennzeichnung), freigabe.py (Kriterium an der Story), backlog.py (Verwerfen als Folge), cli.py (Prüfung vor dem Befehl) und
        profile.py (Text der Regel und des Auftakts). Profil, Sperren der Einstellungen und Muster der Stab-Sitzung tragen kein neues Muster."""
        nennen = sorted(p.name for p in PLATTFORMEN_ORDNER.glob("*.py") if "Dauerwort" in p.read_text(encoding="utf-8")
                        or "Abschnitt 8.4" in p.read_text(encoding="utf-8"))
        self.assertEqual(nennen, ["backlog.py", "cli.py", "freigabe.py", "kern.py", "profile.py"])
        self.assertIn(self.KOPF, " ".join(profile.PROFILE["stab"]["regeln"]))
        self.assertNotIn("Bash(./firma story fortsetzen:*)", profile.PROFILE["stab"]["bash"])
        self.assertNotIn("Bash(./firma story fortsetzen:*)", profile.STAB_SITZUNG_BASH, "nur über das Overlay hinter dem Schalter (U17f)")
        for muster in ("Bash(./firma freigabe erteilen:*)", "Bash(./firma freigabe ablehnen:*)"):
            with self.subTest(muster=muster):
                self.assertIn(muster, profile.disallowed_tools("stab"), "im Lauf weiter gesperrt")
        self.assertEqual(profile.stab_sitzung_overlay(), None, "ohne Schalter kein Overlay")

    # k3: Auftakt
    def test_s3_auftakt_leitet_ohne_rueckfrage_in_die_arbeit_ueber(self):
        fuenf = U17pAuftakt.punkt_5(self)
        danach = fuenf.split("quittieren).", 1)[1]
        for teil in ("ohne Rückfrage nach dem stehenden Auftrag (Vereinbarungen Abschnitt 8)", "Beginne sofort mit den Punkten 1 bis 3",
                     "(Eingang und Loop, Eskalationen klären, Teams anstoßen)", "Gruender legst du nur vor, was nach 8.2 bei ihm liegt",
                     "Ziel, Budget, Go, Veröffentlichung, echte Sperren und was nur sein Terminal darf"):
            with self.subTest(teil=teil):
                self.assertIn(teil, danach)
        self.assertLess(fuenf.index("/loop 10m"), fuenf.index("Punkten 1 bis 3"), "erst der Loop, dann die Arbeit")
        self.assertTrue(fuenf.endswith("Frag nicht vorher."))

    def test_s3_negativ_auftakt_fragt_gruender_nicht_und_bleibt_fest(self):
        text = profile.STAB_AUFTAKT
        fuenf = U17pAuftakt.punkt_5(self).casefold()
        self.assertIn("ohne rückfrage", fuenf, "der Übergang in die Arbeit ist ausdrücklich ohne Rückfrage")
        for wort in ("frag gruender", "soll ich", "möchtest du", "vorschlag", "schlag"):
            with self.subTest(wort=wort):
                self.assertNotIn(wort, fuenf)
        self.assertFalse(text.startswith("-"))
        self.assertNotIn("|", text)
        self.assertNotIn("{", text)
        self.assertEqual(text.count(U17pAuftakt.PUNKT_2A), 1)

    # k4: Verweise, Grenzen, Klausel
    def test_s4_agententext_und_auftakt_verweisen_auf_abschnitt_8(self):
        self.assertIn("Vereinbarungen Abschnitt 8", self.regeln_mit()[0])
        self.assertIn("Vereinbarungen Abschnitt 8)", profile.STAB_AUFTAKT)
        agent, blueprint, m = self.stab()
        self.assertIn("Vereinbarungen Abschnitt 8", profile.agentendatei(agent, blueprint, m))

    def test_s4_agententext_enthaelt_die_grenzen(self):
        teil = self.teil()
        nie = teil.split("Nie mit Dauerwort:", 1)[1].split(";", 1)[0]
        for wort in ("Ziel", "Budget", "Go", "Einspielen", "Schalter", "Veröffentlichung", "Vollmacht", "Daueraufträge", "Mandate"):
            with self.subTest(wort=wort):
                self.assertIn(wort, nie)
        for stueck in ("Kriterien an Ziel oder Feature", "das erste Verwerfen einer Story, eines Epics oder eines Ziels", "Du umgehst kein REFUSED",
                       "keine Rückfrage der Plattform", "„ohne Sandbox“", "„immer erlauben“", "was nur Gruenders Terminal darf, bleibt bei ihm",
                       "Abschnitt 8 geht dem Satz „Stab-Sitzung: keine eigene Entscheidung“ (entscheidungsfreiheiten.md) vor"):
            with self.subTest(stueck=stueck):
                self.assertIn(stueck, teil)

    def test_s4_feste_klausel_steht_woertlich_drin(self):
        teil = self.teil()
        self.assertEqual(teil.count(self.KLAUSEL), 1)
        self.assertIn(f"Die Klausel lautet dann genau {self.KLAUSEL}, nie etwas anderes", teil)
        self.assertIn(self.KLAUSEL, self.absatz(), "dieselbe Klausel im Mandat")

    # Doku
    def pruefe_s5_offen_u17q_m1_und_changelog(self):
        """U17r (geänderte Erwartung): Der Eintrag von U17q steht seit U17r nicht mehr ganz oben (neuer Eintrag oben, Rahmen); er steht genau einmal und
        über allen Einträgen vom 13.12. (Muster U17l, U17p)."""
        text = (PLATTFORMEN_ORDNER / "OFFEN.md").read_text(encoding="utf-8")
        self.assertIn("## U17q ", text)
        zeile = next(z for z in text.splitlines() if z.startswith("- U17q-M1,"))
        for teil in ("echten Stab-Sitzung auf Main", "ohne Rückfrage", "`/loop 10m`", "Wer handelt:"):
            with self.subTest(teil=teil):
                self.assertIn(teil, zeile)
        zeilen = (PLATTFORMEN_ORDNER / "CHANGELOG.md").read_text(encoding="utf-8").splitlines()
        eintraege = [i for i, z in enumerate(zeilen) if z.startswith("- 2026-12-14 U17q")]
        self.assertEqual(len(eintraege), 1)
        self.assertIn("org-v0.19.18", zeilen[eintraege[0]])
        self.assertLess(eintraege[0], next(i for i, z in enumerate(zeilen) if z.startswith("- 2026-12-13 ")), "über den Einträgen vom 13.12.")
        paket = (REPO / "CHANGELOG.md").read_text(encoding="utf-8")
        self.assertIn("**U17q:**", paket.split("## org-v0.19.18", 1)[1].split("\n## ", 1)[0])

class U17fGuard(test_guard.GuardTest, test_stab_sitzung.SitzungTest):
    """k1, k2: SendMessage und ListAgents im Guard, nur mit gültigem Beleg der Stab-Sitzung und eingeschaltetem Schalter."""

    def an(self, wert=True):
        """U17h: True schaltet `stab_nachrichten` über den Weg des Gründers ein, False aus; jeder andere Wert schreibt eine Zeile mit diesem Stand in
        `k9_schalter` und denselben Wert in laufzeit/konfiguration.json (beides zählt nicht)."""
        if wert is True or wert is False:
            with self.als(None):
                schalten(wert, STAB_NACHRICHTEN)
            return
        with kern.transaktion() as db:
            db.execute("INSERT INTO k9_schalter (id, schalter, stand, grund, mensch, ts) VALUES (?, ?, ?, ?, ?, ?)",
                       (kern.neue_id(db, "SK9"), STAB_NACHRICHTEN, str(wert), "Probe", "gruender", kern.jetzt_iso()))
        kern.konfiguration_setzen(**{STAB_NACHRICHTEN: wert})

    def senden(self, text="Hallo Architekt", an="unternehmensarchitekt", **dazu):
        return self.werkzeug(NACHRICHT, to=an, message=text, **dazu)

    def nachweise(self):
        return [e for e in self.kette() if e["art"] == "guard.nachricht"]

    def test_s2_sendmessage_mit_beleg_und_schalter_erlaubt_mit_nachweis(self):
        self.an()
        sid = self._sitzung("stabs-agent")
        with self.drin("stabs-agent", sid):
            self.erlaubt(self.senden("A" * 250 + "Ende"))
        zeilen = self.nachweise()
        self.assertEqual(len(zeilen), 1)
        e = zeilen[0]
        self.assertEqual((e["agent"], e["ergebnis"]), ("stabs-agent", "DECIDED"))
        self.assertEqual((e["daten"]["sitzung"], e["daten"]["an"], e["daten"]["auszug"]), (sid, "unternehmensarchitekt", "A" * 200))
        self.assertEqual(kern.zeit_lesen(e["daten"]["zeit"]).tzinfo is not None, True)
        self.assertTrue(e["ts"])
        self.assertTrue(kern.kette_pruefen()["ok"])
        import nachweis
        self.assertEqual(list(nachweis.auskunft_luecken(e)), [], "wer, für wen, was, wann, wie")

    def test_s2_listagents_erlaubt_ohne_nachweis(self):
        self.an()
        sid = self._sitzung("stabs-agent")
        with self.drin("stabs-agent", sid):
            self.erlaubt(self.werkzeug(LISTE))
        self.assertEqual(self.nachweise(), [])

    def test_s2_negativ_sendmessage_ohne_empfaenger_gesperrt(self):
        self.an()
        sid = self._sitzung("stabs-agent")
        with self.drin("stabs-agent", sid):
            self.gesperrt(self.werkzeug(NACHRICHT, message="x"), "unlesbar")
            self.gesperrt(self.werkzeug(NACHRICHT, to="  ", message="x"), "unlesbar")
        self.assertEqual(self.nachweise(), [])

    def test_s1_negativ_ohne_schalter_gesperrt(self):
        sid = self._sitzung("stabs-agent")
        for wert in (None, False, "true"):
            if wert is not None:
                self.an(wert)
            with self.subTest(wert=wert), self.drin("stabs-agent", sid):
                self.gesperrt(self.senden(), "nachricht_schalter_aus")
                self.gesperrt(self.werkzeug(LISTE), "nachricht_schalter_aus")
        self.assertEqual(self.nachweise(), [])
        self.assertEqual(self.letzter("guard.sperre")["daten"]["regel"], "nachricht_schalter_aus")

    def test_s1_widerruf_schalter_aus_sperrt_wieder(self):
        """Widerruf (Register k11-widerruf, U17f): Setzt der Gründer `stab_nachrichten` zurück auf aus, sperrt der Guard die nächste SendMessage derselben
        Sitzung wieder, ohne Nachweis."""
        self.an()
        sid = self._sitzung("stabs-agent")
        with self.drin("stabs-agent", sid):
            self.erlaubt(self.senden("vorher"))
        self.an(False)
        with self.drin("stabs-agent", sid):
            self.gesperrt(self.senden("nachher"), "nachricht_schalter_aus")
            self.gesperrt(self.werkzeug(LISTE), "nachricht_schalter_aus")
        self.assertEqual([e["daten"]["auszug"] for e in self.nachweise()], ["vorher"])

    def test_s1_negativ_ohne_beleg_gesperrt(self):
        self.an()
        with self.als_sitzung("stabs-agent"):  # Sitzung ohne COASE_SITZUNG
            self.gesperrt(self.senden(), "nachricht_ohne_stab_sitzung")
        tot = 2 ** 22 + 11  # kopierte Kennung, Launcher nicht in der Elternkette
        sid = self._sitzung("stabs-agent", pid=tot)
        with self.drin("stabs-agent", sid):
            self.gesperrt(self.senden(), "nachricht_ohne_stab_sitzung")
            self.gesperrt(self.werkzeug(LISTE), "nachricht_ohne_stab_sitzung")
        sid = self._sitzung("stabs-agent", kette=False)
        with self.drin("stabs-agent", sid):
            self.gesperrt(self.senden(), "nachricht_ohne_stab_sitzung")
        self.assertEqual(self.nachweise(), [])

    def test_s1_negativ_im_lauf_gesperrt(self):
        self.an()
        sid = self._sitzung("stabs-agent")
        with self.drin("stabs-agent", sid, run="run-1"):
            self.gesperrt(self.senden(), "nachricht_im_lauf")
            self.gesperrt(self.werkzeug(LISTE), "nachricht_im_lauf")
        with self.als("stabs-agent"), mock.patch.dict(os.environ, {"COASE_RUN": "run-9"}):
            self.gesperrt(self.senden(), "nachricht_im_lauf")
        self.assertIn(NACHRICHT, profile.disallowed_tools("stab"), "im Lauf zusätzlich über --disallowedTools")
        self.assertEqual(self.nachweise(), [])

    def test_s1_negativ_nur_der_stab(self):
        self.an()
        sid = self._sitzung("unternehmensarchitekt")
        with self.drin("unternehmensarchitekt", sid):
            self.assertEqual(kern.stab_sitzung_beleg(), "", "die Sitzung des Architekten ist gültig, trotzdem nicht")
            self.gesperrt(self.senden(), "nachricht_nur_stab")
            self.gesperrt(self.werkzeug(LISTE), "nachricht_nur_stab")
        self.assertEqual(self.nachweise(), [])

    def test_s1_negativ_subagent_gesperrt(self):
        self.an()
        sid = self._sitzung("stabs-agent")
        eingabe = {"tool_name": NACHRICHT, "tool_input": {"to": "unternehmensarchitekt", "message": "x"}, "cwd": str(self.home),
                   "agent_type": "general-purpose", "agent_id": "a1b2c3"}
        with self.drin("stabs-agent", sid):
            self.gesperrt(guard.ausfuehren(json.dumps(eingabe)), "nachricht_subagent")
        self.assertEqual(self.nachweise(), [])

    def test_s2_negativ_ohne_nachweis_keine_nachricht(self):
        self.an()
        sid = self._sitzung("stabs-agent")
        echt = kern.nachweis

        def scheitert(art, *args, **kwargs):
            if art == "guard.nachricht":
                raise OSError("Kette nicht schreibbar")
            return echt(art, *args, **kwargs)

        with self.drin("stabs-agent", sid), mock.patch.object(kern, "nachweis", side_effect=scheitert):
            self.gesperrt(self.senden())
        self.assertEqual(self.nachweise(), [])


class U17fRegel(FirmaTest):
    """k5: Regel des Profils stab, ohne neue Befugnis."""

    TEILE = ("`./firma lauf <einheit>-po --auftrag '…'`", "ohne --weg und ohne --topf", "`./firma story fortsetzen <S> --grund '…'`",
             "startest du nie direkt, auch nicht auf Zuruf")

    def regel(self, regeln):
        treffer = [r for r in regeln if r.startswith("Aufträge an Teams (U17f)")]
        self.assertEqual(len(treffer), 1)
        return treffer[0]

    def test_s5_regel_im_profil_stab_mit_jeder_teilaussage(self):
        regel = self.regel(profile.PROFILE["stab"]["regeln"])
        for teil in self.TEILE:
            with self.subTest(teil=teil):
                self.assertIn(teil, regel)

    def test_s5_agentendatei_und_subagent(self):
        m = kleines_modell()
        agent = next(a for a in m["agents"] if a["id"] == kern.STAB_AGENT)
        blueprint = next(b for b in m["blueprints"] if b["id"] == "stabs-agent")
        text = profile.agentendatei(agent, blueprint, m)
        self.assertIn(f"- {self.regel(profile.PROFILE['stab']['regeln'])}\n", text)
        self.assertIn("ohne --weg und ohne --topf", text)
        self.assertLess(len(text.splitlines()), 60, "erzeugen.MAX_ZEILEN_AGENT")
        self.assertIn(self.regel(profile.PROFILE["stab"]["regeln"]), profile.subagent_regeln(agent, blueprint, m))

    def test_s5_negativ_nur_im_profil_stab_und_ohne_neues_recht(self):
        mit = sorted(name for name, p in profile.PROFILE.items() if any(r.startswith("Aufträge an Teams (U17f)") for r in p["regeln"]))
        self.assertEqual(mit, ["stab"])
        self.assertNotIn("Bash(./firma story fortsetzen:*)", profile.PROFILE["stab"]["bash"])
        self.assertIn("Bash(./firma lauf:*)", profile.PROFILE["stab"]["bash"], "vorher schon im Profil (_FIRMA_STARTEN)")
        self.assertEqual(set(profile.STAB_LAUF_BASH) - set(profile.PROFILE["stab"]["bash"]), {"Bash(./firma story fortsetzen:*)"},
                         "das Muster kommt nur über das Overlay hinter dem Schalter, nie ins Profil")

    def test_s1_regel_der_rueckmeldepflicht_nennt_die_ausnahme(self):
        regel = next(r for r in profile.PROFILE["stab"]["regeln"] if r.startswith("Rückmeldepflicht (U17e)"))
        for teil in ("SendMessage ist gesperrt, der Bus ist der Weg", "Ausnahme U17f", "Schalter `stab_nachrichten`", "im Lauf nie"):
            with self.subTest(teil=teil):
                self.assertIn(teil, regel)


class U17fDoku(FirmaTest):
    """k6: Entscheidungseintrag, OFFEN und CHANGELOG."""

    EINTRAG = REPO / "decisions" / "2026-12-13-117-u17f-stab-sitzung-nachrichten-und-lauf.md"

    def pruefe_s6_entscheidungseintrag_117(self):
        text = self.EINTRAG.read_text(encoding="utf-8")
        for teil in ("# 2026-12-13-117", "Regel: U7b", "Ausnahme: Stab-Sitzung hinter den Schaltern", "Warum:", "„Eng lockern“", "„Sandbox bleibt“",
                     "Begrenzt durch:", "Beleg", "`stab_nachrichten`", "`stab_lauf_ohne_rueckfrage`", "Nachweis", "SendMessage", "ListAgents",
                     "`./firma lauf`", "`./firma story fortsetzen`", "Sandbox bleibt", "Ablauf:", "nächsten Retro", "Lockert: ja"):
            with self.subTest(teil=teil):
                self.assertIn(teil, text)
        nummern = sorted(p.name[11:14] for p in (REPO / "decisions").glob("2026-*.md"))
        self.assertEqual(nummern.count("117"), 1)

    def pruefe_s6_offen_u17e_1_bis_4_erledigt(self):
        text = (PLATTFORMEN_ORDNER / "OFFEN.md").read_text(encoding="utf-8")
        for nummer in range(1, 5):
            with self.subTest(befund=f"U17e-{nummer}"):
                zeile = next(z for z in text.splitlines() if z.startswith(f"- U17e-{nummer},"))
                self.assertIn("erledigt mit U17f", zeile)
        self.assertIn("## U17f ", text)

    def pruefe_s6_changelog_u17f(self):
        zeilen = (PLATTFORMEN_ORDNER / "CHANGELOG.md").read_text(encoding="utf-8").splitlines()
        eintrag = next(z for z in zeilen if z.startswith("- 2026-12-13 U17f"))
        self.assertIn("org-v0.19.17", eintrag)


if __name__ == "__main__":
    import unittest
    unittest.main()
