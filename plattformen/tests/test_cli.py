"""CLI als echter Prozess und über main(). Tests laufen mit falschem claude-Skript."""
import contextlib
import io
import json
import os
import shutil
import signal
import subprocess
import sys
import threading
import time
from unittest import mock

from hilfe import PLATTFORMEN_ORDNER, FirmaTest
from test_launcher import LauferTest
from test_sicherung import SicherungTest, repo_anlegen
from test_zustimmung import ZustimmungTest

import backlog
import cli
import controlling
import falsches_claude
import freigabe
import kern
import launcher
import planung
import zustimmung

CLI = str(PLATTFORMEN_ORDNER / "cli.py")


class CliHilfe:
    def rufe(self, *argumente, mensch=True):
        """Über main() in diesem Prozess. mensch=True: ohne Agentenvariablen."""
        ausgabe = io.StringIO()
        with (self.als(None) if mensch else contextlib.nullcontext()), contextlib.redirect_stdout(ausgabe):
            code = cli.main(list(argumente))
        return code, ausgabe.getvalue()

    def prozess(self, *argumente, **umgebung):
        """U17c: über `kind_befehl`, damit ein Lauf im Kind unter linux und wsl die Füllung der Agentensandbox hat wie im Prozess des Tests."""
        werte = {**os.environ, **umgebung}
        return subprocess.run(self.kind_befehl([sys.executable, CLI, *argumente]), capture_output=True, text=True, stdin=subprocess.DEVNULL,
                              env={k: v for k, v in werte.items() if v is not None})

    def prozess_als(self, betriebsart, *argumente):
        """U17c: wie `prozess`, mit der Weiche `betriebsart` im Kind (linux und wsl auf jedem Rechner nachgestellt)."""
        return subprocess.run(self.kind_befehl([sys.executable, CLI, *argumente], betriebsart=betriebsart), capture_output=True, text=True,
                              stdin=subprocess.DEVNULL, env=dict(os.environ))


class CliTest(CliHilfe, SicherungTest):
    """Mit den Git-Repos der Sicherung (geruest, produkte/coaseAI)."""


class CliOhneGit(CliHilfe, LauferTest):
    """S-680: für Tests ohne git-Bedarf, ohne Git-Repos. Falsches claude und Budget wie bei `CliTest`: Kein Test erreicht so das echte claude."""

    def setUp(self):
        super().setUp()
        self.budget()


class Lauf(CliOhneGit):
    def test_erfolg_letzte_zeile_result(self):
        fertig = self.prozess("lauf", "a1-autor-1", "--auftrag", "Tu das", "--max-usd", "1", "--max-turns", "3", "--modell", "claude-haiku-5-5", "--topf", "betrieb")
        self.assertEqual(fertig.returncode, 0, fertig.stderr)
        letzte = fertig.stdout.strip().splitlines()[-1]
        self.assertTrue(letzte.startswith("RESULT "))
        ergebnis = json.loads(letzte[len("RESULT "):])
        self.assertEqual(ergebnis["status"], "DECIDED")
        self.assertEqual(ergebnis["kosten_usd"], 0.002)
        argv = self.claude.aufrufe()[0]["argv"]
        self.assertEqual(argv[argv.index("--max-turns") + 1], "3")
        self.assertEqual(argv[argv.index("--max-budget-usd") + 1], "1.0000")
        self.assertEqual(argv[argv.index("--model") + 1], "claude-haiku-5-5")

    def test_verweigert(self):
        fertig = self.prozess("lauf", "a1-autor-1", "--auftrag", "x", "--topf", "weiterentwicklung")
        self.assertEqual(fertig.returncode, 1)
        zeilen = fertig.stdout.strip().splitlines()
        self.assertEqual(zeilen[0], "REFUSED budget")
        self.assertEqual(json.loads(zeilen[-1][len("RESULT "):])["grund"], "budget")

    def test_fehler_im_lauf_gibt_exit_1(self):
        self.claude.verhalten(ausgabe="kaputt", exit=1)
        self.assertEqual(self.prozess("lauf", "a1-autor-1", "--auftrag", "x").returncode, 1)

    def test_lauf_architekt_alias_und_weg(self):
        """Eintrag 052: `architekt` ist ein Alias, der Weg ist Pflicht; ohne --auftrag verweigert der Launcher (außer beim Weg stab)."""
        code, text = self.rufe("lauf", "architekt", "--auftrag", "x", "--weg", "gruender", "--mensch", "gruender")
        self.assertEqual(code, 0, text)
        self.assertEqual(self.claude.aufrufe()[-1]["argv"][self.claude.aufrufe()[-1]["argv"].index("--agent") + 1], "unternehmensarchitekt")
        code, text = self.rufe("lauf", "architekt", "--auftrag", "x")
        self.assertEqual((code, text.splitlines()[0]), (1, "REFUSED weg_fehlt"))
        code, text = self.rufe("lauf", "unternehmensarchitekt", "--auftrag", "x", "--weg", "gruender", "--mensch", "sparring")
        self.assertEqual((code, text.splitlines()[0]), (1, "REFUSED nur_gruender"))
        code, text = self.rufe("lauf", "a1-autor-1")
        self.assertEqual((code, text.splitlines()[0]), (1, "REFUSED pflichtfeld_leer:auftrag"))
        self.assertEqual(self.prozess("lauf", "architekt", "--auftrag", "x", "--weg", "quer").returncode, 2)
        self.assertEqual(self.prozess("lauf", "architekt", "--auftrag", "x", "--weg", "gruender", "--mensch", "jemand").returncode, 2)
        self.assertEqual(len(self.claude.aufrufe()), 1)

    def test_falscher_aufruf(self):
        self.assertEqual(self.prozess("lauf").returncode, 2)
        self.assertEqual(self.prozess("gibtsnicht").returncode, 2)
        self.assertEqual(self.prozess("lauf", "a", "--auftrag", "x", "--topf", "unsinn").returncode, 2)


class U17cLaufImKind(CliOhneGit):
    """U17c, Befund C (ML-3068/3069, WSL coase-firma): `Lauf.test_verweigert` bekam unter wsl `REFUSED agentensandbox_fehlt` statt `REFUSED budget`, und
    `test_erfolg_letzte_zeile_result` endete mit 1. Der Lauf im Kind hatte die Füllung des Tests nicht (`_agentensandbox_fuellen` wirkt nur im Prozess des
    Tests). Hier nachgestellt unter linux und wsl auf jedem Rechner."""

    ARTEN = ("linux", "wsl")

    def test_s1_lauf_im_kind_unter_linux_und_wsl_mit_testeintrag(self):
        """k1: Mit dem Testeintrag (`kind_befehl`) kommt der Lauf im Kind unter linux und wsl durch das echte Tor: verweigert wird erst das Budget, und mit
        Budget startet claude genau einmal. Am alten Stand rot: Es gab keine Füllung für Kindprozesse (`kind_befehl`, `prozess_als` fehlten); das Kind
        verweigerte `agentensandbox_fehlt`."""
        for art in self.ARTEN:
            with self.subTest(art=art):
                fertig = self.prozess_als(art, "lauf", "a1-autor-1", "--auftrag", "x", "--topf", "weiterentwicklung")
                zeilen = fertig.stdout.strip().splitlines()
                self.assertEqual((fertig.returncode, zeilen[0]), (1, "REFUSED budget"), fertig.stdout + fertig.stderr)
                vorher = len(self.claude.aufrufe())
                fertig = self.prozess_als(art, "lauf", "a1-autor-1", "--auftrag", f"Tu das {art}", "--max-usd", "1", "--topf", "betrieb")
                self.assertEqual(fertig.returncode, 0, fertig.stdout + fertig.stderr)
                self.assertEqual(json.loads(fertig.stdout.strip().splitlines()[-1][len("RESULT "):])["status"], "DECIDED")
                self.assertEqual(len(self.claude.aufrufe()), vorher + 1, "claude startet genau einmal, `--version` ist kein Lauf")
        zeile = json.loads(kern.modell_pfad().read_text(encoding="utf-8"))["platforms"]["agentensandbox"]
        self.assertEqual(zeile, [self._kind_naehte["zeile"]], "der Testeintrag steht nur im Modell der Probefirma")


class U17cLaufImKindOhneFuellung(CliOhneGit):
    """U17c, Befund C (Gegenprobe): Ohne Füllung bleibt das Tor im Kind fail-closed."""

    agentensandbox_fuellen = False  # das echte Tor, auch im Kind
    ARTEN = ("linux", "wsl")

    def test_s1_negativ_kind_ohne_testeintrag_agentensandbox_fehlt(self):
        """k1 (Negativtest): Ohne Testeintrag verweigert der Lauf im Kind unter linux und wsl weiterhin `agentensandbox_fehlt`, vor dem Budget, und claude
        startet nicht. Die Produktion ist unverändert: keine Umgebungsvariable und kein Schalter öffnet das Tor. Am alten Stand rot: `prozess_als` fehlte."""
        for art in self.ARTEN:
            with self.subTest(art=art):
                fertig = self.prozess_als(art, "lauf", "a1-autor-1", "--auftrag", "x", "--topf", "betrieb")
                zeilen = fertig.stdout.strip().splitlines()
                self.assertEqual((fertig.returncode, zeilen[0]), (1, "REFUSED agentensandbox_fehlt"), fertig.stdout + fertig.stderr)
                self.assertEqual(json.loads(zeilen[-1][len("RESULT "):])["grund"], "agentensandbox_fehlt")
                eintrag = self.letzter("launcher.lauf")
                self.assertEqual((eintrag["ergebnis"], eintrag["daten"]["grund"]), ("REFUSED", "agentensandbox_fehlt"))
        self.assertEqual(self.claude.aufrufe(), [])
        self.assertNotIn("agentensandbox", json.loads(kern.modell_pfad().read_text(encoding="utf-8"))["platforms"])
        self.assertIsNone(self._kind_naehte, "ohne Füllung kein Testeintrag")


class Lesen(CliOhneGit):
    def test_status_lage_dashboard(self):
        code, text = self.rufe("status")
        self.assertEqual(code, 0)
        self.assertIn("Lage: GRÜN", text)
        self.assertIn("Rahmen: vorschlag", text)
        code, text = self.rufe("lage")
        self.assertEqual(code, 0)
        self.assertIn("# Unternehmen", text)
        code, text = self.rufe("dashboard")
        self.assertEqual(code, 0)
        self.assertTrue((kern.laufzeit() / "dashboards" / "unternehmen.md").exists())

    def test_status_zeigt_notbremse(self):
        """Block 5 von 0.13.0: eine Zeile, solange die Notbremse des Takts steht."""
        self.assertNotIn("Notbremse", self.rufe("status")[1])
        kern.json_schreiben(launcher.notbremse_datei(), {"ursache": "auth", "anzahl": 2, "run": "L-7", "seit": "2026-11-13T03:00:00+00:00"})
        code, text = self.rufe("status")
        self.assertEqual(code, 0)
        self.assertIn("Lage: ROT: Notbremse des Takts (auth)", text, "0.13.0, Block 1 (b5-8): Die Ampel kennt die Notbremse")
        zeilen = [z for z in text.splitlines() if "Notbremse" in z and not z.startswith("Lage:")]
        self.assertEqual(len(zeilen), 1, text)
        for teil in ("auth", "2 Läufe", "L-7", "2026-11-13T03:00:00+00:00", "./firma start"):
            self.assertIn(teil, zeilen[0])
        self.assertEqual(self.rufe("start")[0], 0)
        self.assertNotIn("Notbremse", self.rufe("status")[1])

    def test_ohne_modell_refused(self):
        kern.modell_pfad().unlink()
        for befehl in ("status", "lage", "dashboard"):
            code, text = self.rufe(befehl)
            self.assertEqual(code, 1, befehl)
            self.assertIn("REFUSED kein_modell", text, befehl)

    def test_kein_coase_home_ist_refused(self):
        fertig = self.prozess("status", COASE_HOME=None)
        self.assertEqual(fertig.returncode, 1)
        self.assertIn("kein_coase_home", fertig.stdout)

    def test_home_aus_dem_ort_des_programms(self):
        """Liegt cli.py unter <firma>/geruest/plattformen, findet es die Firma selbst."""
        kopie = self.home / "geruest" / "plattformen"
        kopie.mkdir(parents=True)
        for datei in PLATTFORMEN_ORDNER.glob("*.py"):
            (kopie / datei.name).write_text(datei.read_text(encoding="utf-8"), encoding="utf-8")
        werte = {k: v for k, v in os.environ.items() if k != "COASE_HOME"}
        fertig = subprocess.run([sys.executable, str(kopie / "cli.py"), "status"], capture_output=True, text=True, env=werte)
        self.assertEqual(fertig.returncode, 0, fertig.stdout + fertig.stderr)
        self.assertIn("Lage:", fertig.stdout)


class Freigabe(CliOhneGit):
    def anfrage(self):
        return self.ok(freigabe.freigabe_anfragen("kosten", "Kurs ändern", "w", "r", "r", "n", gegenstand={"eur_je_usd": 0.9}))["id"]

    def test_liste_erteilen_ablehnen(self):
        a1 = self.anfrage()
        code, text = self.rufe("freigabe", "liste")
        self.assertEqual(code, 0)
        self.assertIn(a1, text)
        self.assertIn("Kurs ändern", text)
        code, text = self.rufe("freigabe", "erteilen", a1, "--mensch", "gruender")
        self.assertEqual(code, 0, text)
        self.assertEqual(kern.konfiguration()["eur_je_usd"], 0.9)
        code, text = self.rufe("freigabe", "ablehnen", a1, "--mensch", "sparring")
        self.assertEqual(code, 1)
        self.assertIn("REFUSED gruender_hat_entschieden", text)
        self.assertEqual(self.rufe("freigabe", "erteilen", a1)[0], 2, "ohne --mensch")

    def test_agent_kann_nicht_erteilen_auch_nicht_als_prozess(self):
        a1 = self.anfrage()
        fertig = self.prozess("freigabe", "erteilen", a1, "--mensch", "gruender", COASE_AGENT="stabs-agent")
        self.assertEqual(fertig.returncode, 1)
        self.assertIn("REFUSED nur_mensch_im_eigenen_terminal", fertig.stdout)
        fertig = self.prozess("freigabe", "ablehnen", a1, "--mensch", "gruender", COASE_AGENT=None, COASE_RUN=None, CLAUDECODE="1")
        self.assertIn("REFUSED nur_mensch_im_eigenen_terminal", fertig.stdout)
        self.assertEqual(self.ok(freigabe.freigabe_status(a1))["status"], "offen")

    def test_interaktiv(self):
        a1 = self.anfrage()
        a2 = self.ok(freigabe.freigabe_anfragen("kosten", "Anderer Kurs", "w", "r", "r", "n", gegenstand={"eur_je_usd": 0.8}))["id"]
        a3 = self.ok(freigabe.freigabe_anfragen("kosten", "Dritter Kurs", "w", "r", "r", "n", gegenstand={"eur_je_usd": 0.7}))["id"]
        with mock.patch("sys.stdin.isatty", return_value=True), mock.patch("builtins.input", side_effect=["sparring", "e", "a", "zu teuer", ""]):
            code, text = self.rufe("freigabe")
        self.assertEqual(code, 0, text)
        self.assertEqual(self.ok(freigabe.freigabe_status(a1))["status"], "erteilt")
        self.assertEqual(self.ok(freigabe.freigabe_status(a1))["mensch"], "sparring")
        self.assertEqual(self.ok(freigabe.freigabe_status(a2))["status"], "abgelehnt")
        self.assertEqual(self.ok(freigabe.freigabe_status(a3))["status"], "offen", "keine Antwort ist keine Zustimmung")

    def test_interaktiv_nur_mensch(self):
        a1 = self.anfrage()
        with mock.patch("sys.stdin.isatty", return_value=True), mock.patch("builtins.input", return_value="gruender"):
            code, text = self.rufe("freigabe", mensch=False)
        self.assertEqual(code, 1)
        self.assertIn("REFUSED nur_mensch_im_eigenen_terminal", text)
        self.assertEqual(self.ok(freigabe.freigabe_status(a1))["status"], "offen")

    def planung_beantragt(self, impuls=False):
        """Eintrag 046: eine beantragte Planung, auf Wunsch mit einem Impuls schnitt davor, den alle mit nicht_betroffen beantworten."""
        story = self.story_bereit(freigeben=False)
        p = self.planung_von(story)["id"]
        if impuls:
            with self.als(None):
                self.ok(planung.impuls_mensch("gruender", p, "Reihenfolge prüfen", "schnitt"))
            self.einheiten_fertig(p)
        self.teams_fertig(p)
        with self.als("stabs-agent"):
            antrag = self.ok(freigabe.freigabe_anfragen("planung", "Planung", "w", "r", "rb", "n", {"planung": p}))["id"]
        return story, p, antrag

    def test_planung_impuls_art_und_ablehnen_mit_impuls(self):
        """Eintrag 046 (z8-7): `--art` beim Impuls, `--impuls` beim Ablehnen; eine falsche Art weist schon der Aufruf ab."""
        story, p, antrag = self.planung_beantragt()
        code, text = self.rufe("freigabe", "ablehnen", antrag, "--mensch", "gruender", "--grund", "Schnitt prüfen", "--impuls", "schnitt")
        self.assertEqual(code, 0, text)
        self.assertIn('"impuls": "IM-1"', text)
        self.assertEqual(self.planung_von(story)["status"], "einheiten")
        code, text = self.rufe("planung", "impuls", p, "--grund", "noch einmal", "--art", "schnitt")
        self.assertEqual(code, 0, text)
        self.assertIn('"impuls": "IM-2"', text)
        code, text = self.rufe("planung", "impuls", p, "--grund", "Ziele genauer")
        self.assertEqual(code, 0, text)
        self.assertIn('"status": "impuls"', text, "Ohne --art bleibt es bei ziele")
        self.assertEqual(self.prozess("planung", "impuls", p, "--grund", "x", "--art", "quer").returncode, 2)
        self.assertEqual(self.prozess("freigabe", "ablehnen", antrag, "--mensch", "gruender", "--grund", "x", "--impuls", "quer").returncode, 2)

    def test_interaktiv_planung_fragt_nach_art(self):
        story, p, antrag = self.planung_beantragt()
        with mock.patch("sys.stdin.isatty", return_value=True), mock.patch("builtins.input", side_effect=["gruender", "a", "Schnitt neu", "vielleicht"]):
            code, text = self.rufe("freigabe")
        self.assertEqual(code, 0, text)
        self.assertIn(f"Ohne klare Antwort bleibt {antrag} offen.", text)
        self.assertEqual(self.ok(freigabe.freigabe_status(antrag))["status"], "offen")
        with mock.patch("sys.stdin.isatty", return_value=True), mock.patch("builtins.input", side_effect=["gruender", "a", "Schnitt neu", "s"]):
            code, text = self.rufe("freigabe")
        self.assertEqual(code, 0, text)
        self.assertEqual(self.ok(freigabe.freigabe_status(antrag))["status"], "abgelehnt")
        self.assertEqual(self.planung_von(story)["status"], "einheiten", "Art schnitt: Phase B beginnt sofort")
        self.assertEqual(self.letzter("planung.impuls")["daten"]["art"], "schnitt")

    def test_freigabezeile_zeigt_impulse_und_antworten(self):
        story, p, antrag = self.planung_beantragt(impuls=True)
        code, text = self.rufe("freigabe", "liste")
        self.assertEqual(code, 0, text)
        self.assertIn("Impuls IM-1 (schnitt) von mensch:gruender: Reihenfolge prüfen", text)
        self.assertIn("    einheit Q: nicht_betroffen, Abkürzung im Test", text)
        self.assertIn("    team A1: nicht_betroffen, Abkürzung im Test", text)
        self.assertIn("Niemand hat IM-1 umgesetzt oder abgelehnt.", text)

    def test_ohne_terminal_nur_die_liste(self):
        a1 = self.anfrage()
        with mock.patch("sys.stdin.isatty", return_value=False):
            code, text = self.rufe("freigabe")
        self.assertEqual(code, 0)
        self.assertIn(a1, text)
        self.assertEqual(self.ok(freigabe.freigabe_status(a1))["status"], "offen")


class Menschenwege(CliOhneGit):
    ZIEL = ("--was", "Ziel", "--fuer-wen", "Kunden", "--wozu", "Nutzen", "--konsequenz", "keiner", "--qualitaet", "hoch", "--kriterium", "k1|Umsatz > 0|zahl")

    def test_ziel_epic_abnehmen(self):
        code, text = self.rufe("ziel", "anlegen", *self.ZIEL)
        self.assertEqual(code, 0, text)
        kennung = text.split()[1]
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT status, ersteller FROM eintraege WHERE id = ?", (kennung,)).fetchone()["status"], "bereit")
        code, text = self.rufe("ziel", "epic", kennung, *self.ZIEL)
        self.assertEqual(code, 0, text)
        code, text = self.rufe("ziel", "abnehmen", kennung)
        self.assertEqual(code, 1, "Kind ist offen")
        self.assertIn("REFUSED", text)

    def test_ziel_verbote(self):
        code, text = self.rufe("ziel", "anlegen", *self.ZIEL, mensch=False)
        self.assertEqual(code, 1)
        self.assertIn("nur_mensch", text)
        code, text = self.rufe("ziel", "anlegen", "--was", "x")
        self.assertEqual(code, 1)
        code, text = self.rufe("ziel", "anlegen", *self.ZIEL[:-1], "falsche-form")
        self.assertEqual(code, 1)
        self.assertIn("REFUSED kriterium_form", text)

    def test_cli_ziel_nachplanen(self):
        """0.13.0, Block 7: `./firma ziel nachplanen Z-n --grund "…" --mensch gruender`. `--grund` prüft die Plattform; `./firma status` nennt das Ziel offen nach
        Planung, bis es nachgeplant ist; danach nimmt `./firma planung starten` es auf."""
        f = self.zwei_ziele_abgeschlossen()
        self.assertIn(f"Offen nach Planung: {f['zb']} ({f['p']})", self.rufe("status")[1])
        code, text = self.rufe("ziel", "nachplanen", f["zb"])
        self.assertEqual(code, 1)
        self.assertIn("REFUSED pflichtfeld_leer:grund", text)
        code, text = self.rufe("ziel", "nachplanen", f["zb"], "--grund", "zweiter Anlauf", mensch=False)
        self.assertEqual(code, 1)
        self.assertIn("REFUSED nur_mensch_im_eigenen_terminal", text)
        code, text = self.rufe("ziel", "nachplanen", f["za"], "--grund", "zweiter Anlauf")
        self.assertEqual(code, 1)
        self.assertIn("REFUSED status_falsch", text)
        code, text = self.rufe("ziel", "nachplanen", f["zb"], "--grund", "zweiter Anlauf, siehe /home/jemand/notiz.txt", "--mensch", "gruender")
        self.assertEqual(code, 0, text)
        self.assertTrue(text.startswith(f"DECIDED {f['zb']}"), text)
        self.assertNotIn("Offen nach Planung", self.rufe("status")[1])
        with kern.lesen() as db:
            self.assertNotIn("/home/", db.execute("SELECT grund FROM planung_ziele_verlauf").fetchone()["grund"], "_texte_bereinigen nimmt Pfade aus dem Grund")
        code, text = self.rufe("planung", "starten", "--etappen", "2")
        self.assertEqual(code, 0, text)
        with kern.lesen() as db:
            neu = planung.planung_von(db, f["zb"])["id"]
            self.assertEqual(planung._ziele(db, neu), [f["zb"]])

    def test_plan_und_kosten(self):
        self.assertEqual(self.rufe("plan", "einheit", "A", "betrieb", "7")[0], 0)
        self.assertEqual(controlling.rest_im_topf("A", "betrieb")["plan_eur"], 7)
        self.assertEqual(self.rufe("kosten", "domains", "fix", "120")[0], 0)
        code, text = self.rufe("plan", "einheit", "A", "betrieb", "7", mensch=False)
        self.assertEqual(code, 1)
        self.assertIn("nur_mensch", text)
        self.assertEqual(self.rufe("kosten", "domains", "fix", "120", mensch=False)[0], 1)
        self.assertEqual(self.rufe("plan", "einheit", "gibt-es-nicht", "betrieb", "7")[0], 1)

    def test_pruefzelle_bekommt_budget_und_laeuft(self):
        """Prüfzelle und Fehlerinjektion haben keine Einheitsdatei, müssen aber laufen können."""
        self.assertEqual(self.rufe("plan", "einheit", "pruefzelle", "betrieb", "5")[0], 0)
        self.ok(launcher.lauf("qs-pruefer-1", "prüfe"))

    def test_eingang(self):
        import bus
        with kern.transaktion() as db:
            kennung = bus.systemnachricht(db, "x", "gruender", "info.share", "v", "Hallo Gruender")
        code, text = self.rufe("eingang")
        self.assertEqual(code, 0)
        self.assertIn("Hallo Gruender", text)
        self.assertEqual(self.rufe("eingang", "--erledigen", kennung)[0], 0)
        self.assertNotIn("Hallo Gruender", self.rufe("eingang")[1])
        self.assertEqual(self.rufe("eingang", mensch=False)[0], 1)

    def test_story_fortsetzen(self):
        """Eintrag 046 (z8-10): Gruender setzt eine Story über der Rundengrenze fort. `--grund` prüft die Plattform, nicht argparse."""
        story = self.story_bereit()
        for _ in range(backlog.MAX_RUNDEN):
            with self.als("a1-autor-1"):
                self.ok(backlog.ziehen(story))
                self.ok(backlog.zurueckgeben(story, "geht nicht"))
        code, text = self.rufe("story", "fortsetzen", story)
        self.assertEqual(code, 1)
        self.assertIn("REFUSED pflichtfeld_leer:grund", text)
        code, text = self.rufe("story", "fortsetzen", story, "--grund", "Nimm Ansatz B", mensch=False)
        self.assertEqual(code, 1)
        self.assertIn("REFUSED nur_mensch_im_eigenen_terminal", text)
        code, text = self.rufe("story", "fortsetzen", story, "--grund", "Nimm Ansatz B", "--mensch", "gruender")
        self.assertEqual(code, 0, text)
        self.assertTrue(text.startswith("DECIDED FS-1"), text)
        self.assertEqual(self.letzter("backlog.fortsetzen_mensch")["agent"], "mensch:gruender")
        code, text = self.rufe("story", "fortsetzen", story, "--grund", "noch einmal")
        self.assertEqual(code, 1)
        self.assertIn("REFUSED nicht_angehalten", text)

    def test_verwerfen(self):
        """Eintrag 048 (z8-4): Gruender verwirft einen Eintrag mit Grund. `--grund` prüft die Plattform, nicht argparse; `./firma status` zeigt Kennung und Grund."""
        story = self.story_bereit()
        code, text = self.rufe("verwerfen", story)
        self.assertEqual(code, 1)
        self.assertIn("REFUSED pflichtfeld_leer:grund", text)
        code, text = self.rufe("verwerfen", story, "--grund", "Überholt durch S-9", mensch=False)
        self.assertEqual(code, 1)
        self.assertIn("REFUSED nur_mensch_im_eigenen_terminal", text)
        code, text = self.rufe("verwerfen", story, "--grund", "Überholt durch S-9", "--mensch", "gruender")
        self.assertEqual(code, 0, text)
        self.assertTrue(text.startswith("DECIDED VW-1"), text)
        self.assertEqual(self.letzter("backlog.verwerfen_mensch")["agent"], "mensch:gruender")
        code, text = self.rufe("verwerfen", story, "--grund", "noch einmal")
        self.assertEqual(code, 1)
        self.assertIn("REFUSED status_falsch", text)
        code, text = self.rufe("status")
        self.assertEqual(code, 0)
        self.assertIn(f"VW-1 {story}", text)
        self.assertIn("Überholt durch S-9", text)
        self.assertEqual(self.prozess("story", "verwerfen", story).returncode, 2, "verwerfen ist ein eigener Befehl (Eintrag 048)")
        a = cli._parser().parse_args(["verwerfen", "S-1", "--grund", "siehe /home/jemand/notiz.txt"])  # Pfade im Grund ersetzt _texte_bereinigen.
        cli._texte_bereinigen(a)
        self.assertNotIn("/home/", a.grund)

    def test_cli_verwerfen_nach_lauf(self):
        """0.13.0, Block 8: `laeuft` zeigt den Lauf und den Ersatz `--nach-lauf`; damit merkt Gruender vor. `--trotz-fortsetzung` übersteuert eine frische
        Fortsetzung. Die Hilfe nennt beide Flags."""
        story, _ = self.story_gezogen()
        kern.sperre_nehmen("a1-autor-1", story, "L-7")
        code, text = self.rufe("verwerfen", story, "--grund", "Überholt durch S-9")
        self.assertEqual(code, 1)
        self.assertTrue(text.startswith("REFUSED laeuft"), text)
        daten = json.loads(text.split("\n", 1)[1])
        self.assertEqual(daten["lauf"], {"run": "L-7", "agent": "a1-autor-1"})
        self.assertTrue(daten["ersatz"].startswith(f'./firma verwerfen {story} --grund "…" --nach-lauf --mensch gruender:'), daten["ersatz"])
        code, text = self.rufe("verwerfen", story, "--grund", "Überholt durch S-9", "--nach-lauf")
        self.assertEqual(code, 0, text)
        self.assertTrue(text.startswith("DECIDED VV-1"), text)
        self.assertEqual(self.letzter("backlog.verwerfen_vorgemerkt")["agent"], "mensch:gruender")
        andere = self.story_bereit()
        with kern.transaktion() as db:
            db.execute("INSERT INTO fortsetzungen (id, story, runde, grenze, entscheidung, von, grund, halt, marken, zaehlt, ts) "
                       "VALUES ('FS-1', ?, 1, 5, NULL, 'a1-po', 'weiter', '[]', '[]', 1, ?)", (andere, kern.jetzt_iso()))
        code, text = self.rufe("verwerfen", andere, "--grund", "Überholt durch S-9")
        self.assertEqual(code, 1)
        self.assertTrue(text.startswith("REFUSED fortsetzung_frisch"), text)
        code, text = self.rufe("verwerfen", andere, "--grund", "Überholt durch S-9", "--trotz-fortsetzung")
        self.assertEqual(code, 0, text)
        self.assertTrue(text.startswith("DECIDED VW-1"), text)
        hilfe = self.prozess("verwerfen", "--help").stdout
        self.assertIn("--nach-lauf", hilfe)
        self.assertIn("--trotz-fortsetzung", hilfe)

    def test_status_zeigt_vormerkung(self):
        story, _ = self.story_gezogen()
        kern.sperre_nehmen("a1-autor-1", story, "L-7")
        self.assertEqual(self.rufe("verwerfen", story, "--grund", "Überholt durch S-9", "--nach-lauf")[0], 0)
        dritte, _ = self.story_gezogen(agent="a1-autor-2", story=self.story_bereit())
        self.assertEqual(self.rufe("verwerfen", dritte, "--grund", "auch überholt", "--nach-lauf", "--mensch", "sparring")[0], 0)
        code, text = self.rufe("status")
        self.assertEqual(code, 0)
        zeilen = [z for z in text.splitlines() if z.startswith("Verwerfen vorgemerkt")]
        self.assertEqual(len(zeilen), 1, text)
        self.assertIn(f"VV-1 {story} (Lauf L-7 von a1-autor-1, gruender, seit ", zeilen[0])
        self.assertIn(f"VV-2 {dritte} (Claim von a1-autor-2, sparring, seit ", zeilen[0])
        self.assertNotIn("Überholt durch S-9", text)
        with kern.transaktion() as db:
            db.execute("UPDATE verwerfungen_vorgemerkt SET status = 'abgebrochen'")
        self.assertNotIn("Verwerfen vorgemerkt", self.rufe("status")[1])


class Aussen(CliOhneGit):
    def test_aussen_ueber_die_cli(self):
        """Eintrag 052: liste und zeigen ohne Identität, abschliessen mit einem absoluten Pfad, der nicht bereinigt wird. Beginnen und abschließen nur Gruender."""
        import aussen
        import tempfile
        from pathlib import Path
        ziel = self.ziel_bereit()
        (self.home / "werkstatt" / "S-1" / "paket").mkdir(parents=True)
        (self.home / "werkstatt" / "S-1" / "paket" / "README.md").write_text("Quelle\n", encoding="utf-8")
        self.ok(aussen.aussenschritt_anlegen("werkzeug", ziel, "Podcast erzeugen", "MP3", "werkstatt/S-1/paket", wirkung="keine"))
        code, text = self.rufe("status")
        self.assertIn("Offene Außenschritte: AS-1 (werkzeug", text)
        code, text = self.rufe("aussen", "liste")
        self.assertEqual(code, 0, text)
        self.assertIn("AS-1 [werkzeug] anfrage", text)
        self.assertIn("1 Außenschritte, Status offen", text)
        self.assertEqual(self.rufe("aussen", "liste", "--status", "x")[0], 1)
        code, text = self.rufe("aussen", "zeigen", "AS-1")
        self.assertEqual(code, 0, text)
        self.assertIn("Weiter: ./firma aussen beginnen AS-1 --mensch gruender", text)
        self.assertIn("laufzeit/aussen/AS-1/paket/", text)
        self.assertIn("Zweck: Podcast erzeugen", text)
        self.assertIn("Wirkung nach außen (Angabe beim Anlegen): keine", text)
        self.assertEqual(self.rufe("aussen", "zeigen", "AS-9")[0], 1)
        code, text = self.rufe("aussen", "zeigen")
        self.assertEqual((code, text.strip()), (2, "REFUSED id_noetig"))
        code, text = self.rufe("aussen", "beginnen", "AS-1", "--mensch", "sparring")
        self.assertEqual(code, 1)
        self.assertIn("REFUSED nur_gruender", text)
        with tempfile.TemporaryDirectory() as fremd:
            datei = Path(fremd) / "folge.mp3"
            datei.write_bytes(b"ID3")
            code, text = self.rufe("aussen", "abschliessen", "AS-1", "--datei", str(datei), "--mensch", "gruender", mensch=False)
            self.assertEqual(code, 1)
            self.assertIn("REFUSED nur_mensch_im_eigenen_terminal", text)
            code, text = self.rufe("aussen", "abschliessen", "AS-1", "--datei", str(datei), "--mensch", "sparring")
            self.assertIn("REFUSED nur_gruender", text)
            code, text = self.rufe("aussen", "abschliessen", "AS-1", "--datei", str(datei), "--notiz", "Länge 3 min", "--mensch", "gruender")
            self.assertEqual(code, 0, text)
            self.assertTrue(text.startswith("DECIDED AS-1"), text)
        self.assertEqual((aussen.ordner("AS-1") / "ergebnis" / "folge.mp3").read_bytes(), b"ID3", "--datei bleibt ein Pfad, den der Befehl braucht")
        code, text = self.rufe("aussen", "zeigen", "AS-1")
        self.assertIn("Ergebnis: laufzeit/aussen/AS-1/ergebnis/", text)
        self.assertNotIn("Weiter:", text)
        code, text = self.rufe("status")
        self.assertNotIn("Offene Außenschritte", text)
        self.ok(aussen.aussenschritt_anlegen("messung", ziel, "SEO-Daten", "CSV", wirkung="keine"))
        code, text = self.rufe("aussen", "ablehnen", "AS-2", "--mensch", "sparring")
        self.assertIn("REFUSED pflichtfeld_leer:grund", text)
        fremd = "/" + "home/jemand"  # ein fremder Pfad, zur Laufzeit zusammengesetzt
        code, text = self.rufe("aussen", "ablehnen", "AS-2", "--grund", f"siehe {fremd}/notiz.txt", "--mensch", "sparring")
        self.assertEqual(code, 0, text)
        code, text = self.rufe("aussen", "liste", "--status", "")
        self.assertIn("2 Außenschritte, Status alle", text)
        code, text = self.rufe("aussen", "zeigen", "AS-2")
        self.assertIn("Abgelehnt (sparring): siehe <pfad>", text, "der Grund wird bereinigt, nur --datei nicht")
        a = cli._parser().parse_args(["aussen", "abschliessen", "AS-1", "--datei", f"{fremd}/a.mp3", "--notiz", f"{fremd}/b"])
        cli._texte_bereinigen(a)
        self.assertEqual(a.datei, [f"{fremd}/a.mp3"])
        self.assertNotIn(fremd, a.notiz)


class StopStart(CliOhneGit):
    def test_stop_und_start(self):
        code, text = self.rufe("stop", mensch=False)
        self.assertEqual(code, 0, text)
        self.assertTrue(kern.stop_aktiv())
        self.assertEqual(self.letzter("launcher.stoppen")["ergebnis"], "DECIDED")
        fertig = self.prozess("lauf", "a1-autor-1", "--auftrag", "x")
        self.assertIn("REFUSED stop", fertig.stdout)
        code, text = self.rufe("start", mensch=False)
        self.assertEqual(code, 1)
        self.assertIn("nur_mensch", text)
        self.assertTrue(kern.stop_aktiv())
        self.assertEqual(self.rufe("start")[0], 0)
        self.assertFalse(kern.stop_aktiv())
        self.assertEqual(self.rufe("stop")[1].splitlines()[0], "DECIDED")
        self.assertEqual(self.letzter("launcher.stoppen")["agent"], "mensch:terminal")

    def test_stab_und_architekt(self):
        self.claude.verhalten(ausgabe="")
        self.assertEqual(self.rufe("stab")[0], 0)
        self.assertEqual(self.claude.aufrufe()[-1]["argv"][:3], ["--agent", "stabs-agent", "--session-id"])
        self.assertEqual(self.rufe("architekt", "--mensch", "sparring")[0], 0)
        self.assertEqual(self.claude.aufrufe()[-1]["argv"][:3], ["--agent", "unternehmensarchitekt", "--session-id"])
        self.assertEqual(self.rufe("stab", mensch=False)[0], 1)
        self.assertEqual(len(self.claude.aufrufe()), 2)


class TaktSitzung(CliOhneGit):
    def test_takt_einmal(self):
        story = self.story_bereit()
        code, text = self.rufe("takt", "--einmal", "--max-parallel", "1", mensch=False)
        self.assertEqual(code, 0, text)
        self.assertIn(story, text)
        self.assertEqual(self.claude.aufrufe()[0]["umgebung"]["COASE_AGENT"], "a1-autor-1")
        self.assertEqual(self.prozess("takt", "--einmal", "--dauer").returncode, 2)

    def test_takt_bei_stop(self):
        kern.stop_pfad().write_text("x", encoding="utf-8")
        code, text = self.rufe("takt", mensch=False)
        self.assertEqual(code, 1)
        self.assertIn("REFUSED stop", text)

    def test_takt_dauer(self):
        with mock.patch("takt.dauer", return_value={"status": "DECIDED", "id": None, "grund": None, "daten": {}}) as dauer:
            self.assertEqual(self.rufe("takt", "--dauer", "--pause", "7", mensch=False)[0], 0)
        dauer.assert_called_once_with(7.0, None)

    def test_sigterm_handler_endet_wie_strg_c(self):
        with self.assertRaises(KeyboardInterrupt):
            cli._sigterm(signal.SIGTERM, None)

    def test_sigterm_loest_taktsperre(self):
        """Block 5 von 0.13.0: `launchctl bootout` schickt SIGTERM, während der Takt auf seinen Block wartet. Er endet geordnet, die Taktsperre ist frei,
        und danach gilt wieder der vorige Handler."""
        self.story_bereit()
        gesehen = {}

        def starten(eintrag):
            with kern.lesen() as db:
                gesehen["sperre"] = db.execute("SELECT 1 FROM sperren WHERE agent = 'takt'").fetchone() is not None
            gesehen["handler"] = signal.getsignal(signal.SIGTERM)
            signal.pthread_kill(threading.main_thread().ident, signal.SIGTERM)  # wie launchd: an den Prozess, angenommen im Hauptthread
            time.sleep(0.5)
            return {"art": eintrag["art"], "agent": eintrag["agent"], "gegenstand": eintrag["gegenstand"], "status": "DECIDED", "grund": None, "run": "L-x", "is_error": False, "ursache": ""}

        aufgefangen = []
        vorher = signal.signal(signal.SIGTERM, lambda *_: aufgefangen.append(True))  # Netz für den Test: ohne Handler der CLI endete sonst die Suite
        try:
            with mock.patch("takt._starten", starten), mock.patch.object(launcher, "eigene_beenden", return_value=[]) as eigene:
                code, text = self.rufe("takt", "--einmal", mensch=False)
                self.assertEqual(code, 1, text)
                self.assertIn("REFUSED beendet", text)
                self.assertTrue(gesehen["sperre"], "Im Block hält der Takt die Sperre")
                self.assertIs(gesehen["handler"], cli._sigterm)
                eigene.assert_called_once_with()
                with mock.patch("takt.dauer", side_effect=KeyboardInterrupt):
                    code, text = self.rufe("takt", "--dauer", mensch=False)
                self.assertEqual(code, 0, "Exit 0, damit launchd nicht neu startet")
            self.assertEqual(aufgefangen, [])
            self.assertIsNot(signal.getsignal(signal.SIGTERM), cli._sigterm)
        finally:
            signal.signal(signal.SIGTERM, vorher)
        with kern.lesen() as db:
            self.assertIsNone(db.execute("SELECT 1 FROM sperren WHERE agent = 'takt'").fetchone())

    def test_sitzung(self):
        import bus
        import sitzung
        with self.als("a1-po"):
            termin = self.ok(bus.termin_anfragen(["a1-teamcoach"], "Thema", runden=1))["id"]
        self.claude.verhalten(json=dict(falsches_claude.ERFOLG, result=sitzung.ZUSTIMMUNG))
        code, text = self.rufe("sitzung", termin, mensch=False)
        self.assertEqual(code, 0, text)
        self.assertIn("einig", text)
        self.assertEqual(self.rufe("sitzung", "T-999", mensch=False)[0], 1)


class SichernPruefen(CliTest):
    def test_sichern_und_archiv_pruefen(self):
        code, text = self.rufe("sichern")
        self.assertEqual(code, 0, text)
        archiv = sorted((self.home / "sicherung").glob("firma-*.tar.gz"))[0]
        code, text = self.rufe("pruefen", "--archiv", str(archiv))
        self.assertEqual(code, 0, text)
        code, text = self.rufe("pruefen", "--archiv", str(self.home / "fehlt.tar.gz"))
        self.assertEqual(code, 1)
        self.assertIn("archiv_fehlt", text)

    def test_update_verbote(self):
        code, text = self.rufe("update", mensch=False)
        self.assertEqual(code, 1)
        self.assertIn("nur_mensch", text)
        code, text = self.rufe("update")
        self.assertEqual(code, 1)
        self.assertIn("erzeugen_fehlt", text)


class Pruefen(CliOhneGit):
    """S-680: aus `SichernPruefen`, die Rümpfe unverändert."""

    def _linter_anlegen(self, inhalt):
        ordner = self.home / "geruest" / "operator" / "uebergabe" / "linter"
        ordner.mkdir(parents=True)
        (ordner / "lint_model.py").write_text(inhalt, encoding="utf-8")

    def test_pruefen_alles_gruen(self):
        self._linter_anlegen("import sys\nprint('Befunde: 0')\nsys.exit(0)\n")
        code, text = self.rufe("pruefen")
        self.assertEqual(code, 0, text)
        daten = json.loads(text.split("\n", 1)[1])
        # Eintrag 042: Hinweis zu Produkten; 0.14.0, K3: Detaildaten, Teil K4: Nachweis (null unbekannt ab der Grenze, Altbestand gezählt)
        self.assertEqual([e["pruefung"] for e in daten["ergebnisse"]], ["kette", "modell", "linter", "plattformen", "produkte", "ablage", "wurzel", "detail", "nachweis"])
        self.assertEqual(self.claude.aufrufe(), [], "Ohne --modelle kein Modellaufruf")
        self.assertTrue(self.letzter("cli.pruefen")["daten"]["ok"])

    def test_pruefen_teams_aus_dem_laufbetrieb(self):
        """Eintrag 049: Was an einem Team aus dem Laufbetrieb fehlt, ist ein Fehler, eine offene Rolle nur ein Hinweis. Die Liste der Prüfungen bleibt."""
        import hr
        self._linter_anlegen("import sys\nprint('Befunde: 0')\nsys.exit(0)\n")
        with self.als(None):
            self.ok(hr.team_anlegen_mensch("gruender", "A2", "A", "Webauftritt", "Mandat", [{"rolle": "Texte", "faehigkeiten": ["texte_en"], "committet": True}]))
        code, text = self.rufe("pruefen")
        self.assertEqual(code, 0, text)
        daten = json.loads(text.split("\n", 1)[1])
        self.assertEqual([e["pruefung"] for e in daten["ergebnisse"]], ["kette", "modell", "linter", "plattformen", "produkte", "ablage", "wurzel", "detail", "nachweis"])
        self.assertIn("A2 hat offene Rollen: Texte", next(e for e in daten["ergebnisse"] if e["pruefung"] == "modell")["info"])
        (kern.agenten_ordner() / "a2-po.md").unlink()
        kern.json_schreiben(kern.overlay_teams_ordner() / "A1.json", {"id": "A1", "unit": "A", "po_agent": "x", "teamcoach_agent": "y"})
        code, text = self.rufe("pruefen")
        self.assertEqual(code, 1, text)
        for teil in ("A2: po", "a2-po: agentendatei", "team_doppelt:A1"):
            self.assertIn(teil, text)
        self.assertNotIn("A2: am", text)

    def test_pruefen_mit_modellprobe(self):
        self._linter_anlegen("print('Befunde: 0')\n")
        code, text = self.rufe("pruefen", "--modelle")
        self.assertEqual(code, 0, text)
        self.assertEqual(len(self.claude.aufrufe()), 3)

    def test_pruefen_meldet_jeden_fehler(self):
        self._linter_anlegen("import sys\nprint('Befunde: 2')\nsys.exit(1)\n")
        code, text = self.rufe("pruefen")
        self.assertEqual(code, 1)
        self.assertIn("REFUSED pruefung_fehlgeschlagen", text)
        self.assertIn("Befunde: 2", text)
        (kern.agenten_ordner() / "a1-po.md").unlink()
        self.assertIn("a1-po: agentendatei", self.rufe("pruefen")[1])
        shutil_ziel = kern.laufzeit() / "nachweis.jsonl"
        shutil_ziel.write_text(shutil_ziel.read_text(encoding="utf-8").replace('"cli.pruefen"', '"anders"'), encoding="utf-8")
        self.assertIn("hash", self.rufe("pruefen")[1])

    def test_pruefen_echter_linter_gegen_echtes_modell(self):
        """Findet das Programm den Linter am Ort im Gerüst und übergibt die richtige Wurzel? Die Prüfung läuft mit PyYAML der Test-venv."""
        wurzel = PLATTFORMEN_ORDNER.parent
        ziel = self.home / "geruest"
        for teil in ("model", "operator/uebergabe/linter", "mandates"):
            import shutil
            shutil.copytree(wurzel / teil, ziel / teil, dirs_exist_ok=True)
        code, text = self.rufe("pruefen")
        daten = json.loads(text.split("\n", 1)[1])
        linter = next(e for e in daten.get("ergebnisse", []) if e["pruefung"] == "linter")
        self.assertIn("Befunde:", linter["info"], text[:400])


class AustauschBefehl(CliOhneGit):
    def test_bericht_und_austausch(self):
        self.assertEqual(self.rufe("bericht", mensch=False)[0], 0)
        self.assertTrue((kern.laufzeit() / "bericht" / "kennzahlen.md").exists())
        code, text = self.rufe("austausch", "senden", mensch=False)
        self.assertEqual(code, 0, text)
        self.assertIn('"modus": "datei"', text)
        self.assertEqual(self.rufe("austausch", "holen", mensch=False)[0], 0)
        self.assertEqual(self.prozess("austausch", "unsinn").returncode, 2)


class FreigabeZeigtGegenstand(FirmaTest):
    def test_planung_ohne_zeile(self):
        """Eintrag 046: Die Freigabezeile einer Planung nennt, wenn es die Planung nicht gibt."""
        zeile = {"id": "A-1", "art": "budget", "von": "stabs-agent", "was": "100 Euro", "warum": "w", "risiko": "r", "rollback": "z", "nachweis": "n", "gegenstand": json.dumps({"ebene": "einheit", "id": "A", "betrag": 99999})}
        zeile = {**zeile, "art": "planung", "gegenstand": json.dumps({"planung": "PL-9"})}
        self.assertIn("Planung PL-9 fehlt", cli._freigabe_zeile(zeile))

    def test_gruender_sieht_was_wirkt(self):
        zeile = {"id": "A-1", "art": "budget", "von": "stabs-agent", "was": "100 Euro", "warum": "w", "risiko": "r", "rollback": "z", "nachweis": "n", "gegenstand": json.dumps({"ebene": "einheit", "id": "A", "betrag": 99999})}
        self.assertIn("99999", cli._freigabe_zeile(zeile))

    def test_pfad_in_jedem_textargument_wird_bereinigt(self):
        a = cli._parser().parse_args(["lauf", "a1-po", "--auftrag", "siehe /Users/jemand/x", "--sitzung", "/Users/jemand/y", "--kette", "/Users/jemand/z"])
        cli._texte_bereinigen(a)
        for wert in (a.auftrag, a.sitzung, a.kette):
            self.assertNotIn("/Users/", wert)
        a = cli._parser().parse_args(["pruefen", "--archiv", "/Users/jemand/a.tar.gz"])
        cli._texte_bereinigen(a)
        self.assertEqual(a.archiv, "/Users/jemand/a.tar.gz", "Ein Pfad, den der Befehl braucht, bleibt")
        a = cli._parser().parse_args(["messregeln", "pruefen", "Z-1", "--wellen", "/Users/jemand/w", "--messungen", "/Users/jemand/m.jsonl", "--repo", "/Users/jemand/baum"])
        cli._texte_bereinigen(a)
        self.assertEqual((a.messungen, a.repo), ("/Users/jemand/m.jsonl", "/Users/jemand/baum"))
        self.assertNotIn("/Users/", a.wellen)


class Zustimmungen(ZustimmungTest):
    """Eintrag 054, Teil B: `./firma zustimmungen` zeigt je Version Entscheidung, Regeln und Zustimmungsläufe, nur lesen. Teil A: `./firma messlaeufe`."""

    def rufe(self, *argumente):
        ausgabe = io.StringIO()
        with self.als(None), contextlib.redirect_stdout(ausgabe):
            code = cli.main(list(argumente))
        return code, ausgabe.getvalue()

    def drei_versionen(self):
        """Eine Zustimmung im Rahmen, eine außerhalb (A2 und A11, mit Antrag A-1), ein Commit nur mit Zustimmungsläufen, einer mit unlesbarer Version."""
        im_rahmen = self.version({"mandates/a1.md": "# neu\n"})
        self.ok(self.zustimmen(im_rahmen))
        ausserhalb = self.version({"mandates/stabs-agent.md": "# neu\n", "plattformen/tests/test_alt.py": None})
        self.nein(self.zustimmen(ausserhalb), "ausserhalb_rahmen")
        nur_laeufe = self.version({"mandates/a1.md": "# drei\n"}, version="0.11.2", tests=None)
        self.nein(self.zustimmen(nur_laeufe), "tests_ausstehend")
        unlesbar = self.version({"model/organisation.yaml": "id: coaseai\n"}, version=None, tests=None)
        self.suiten(unlesbar, "rot", ["unittest"], grund="exit 1")
        return im_rahmen, ausserhalb, nur_laeufe, unlesbar

    def test_uebersicht(self):
        im_rahmen, ausserhalb, nur_laeufe, unlesbar = self.drei_versionen()
        code, text = self.rufe("zustimmungen")
        self.assertEqual(code, 0, text)
        zeilen = text.splitlines()
        self.assertTrue(zeilen[1].startswith(f"ZU-2 ausserhalb · Version 0.11.1 auf Basis 0.11.0 · Commit {ausserhalb[:12]} · Story S-2 · unternehmensarchitekt"), zeilen[1])
        self.assertIn("· Freigabe A-1 (offen)", zeilen[1])
        self.assertIn("  A2 ausserhalb: 1 Pfade: mandates/stabs-agent.md", zeilen)
        self.assertEqual([z for z in zeilen if z.startswith("  A11 ")], ["  A11 gelöschte Testdateien: 1", "  A11 gelöschte Testdateien: 0"], "A11 immer, auch mit 0")
        self.assertIn(f"ZU-1 zugestimmt · Version 0.11.1 auf Basis 0.11.0 · Commit {im_rahmen[:12]}", text)
        tests = [z for z in zeilen if z.startswith("  Tests vor der Zustimmung: ")]
        self.assertEqual(len(tests), 2)
        self.assertRegex(tests[0], r"unittest gruen \(ZL-\d+, 0 ms\); org-plattform gruen \(ZL-\d+, 0 ms\)")
        ohne = zeilen[zeilen.index("Zustimmungsläufe ohne Zustimmung (neueste zuerst):") + 1:]
        self.assertTrue(ohne[0].startswith(f"{unlesbar[:12]} Version ?: unittest rot exit 1 (ZL-"), ohne[0])
        self.assertIn("org-plattform fehlt", ohne[0])
        self.assertTrue(ohne[1].startswith(f"{nur_laeufe[:12]} Version 0.11.2: unittest angefordert (ZL-"), ohne[1])
        self.assertTrue(zeilen[-1].startswith("2 Zustimmungen, 2 Commits nur mit Zustimmungsläufen"))
        self.assertNotIn("ML-", text, "keine Messläufe in dieser Ansicht")

    def test_unsichere_git_konfiguration_zeigt_fragezeichen(self):
        """Prüfung zu 054, Befund 10: Ist die Git-Konfiguration des Produkts unsicher, ruft die Ansicht dort kein git und zeigt „?“ statt der Version; die
        Liste bleibt lesbar, gerade wenn Gruender den Vorfall untersucht."""
        _, _, nur_laeufe, _ = self.drei_versionen()
        self.git(self.repo, "config", "core.fsmonitor", "true")
        code, text = self.rufe("zustimmungen")
        self.assertEqual(code, 0, text)
        self.assertIn(f"{nur_laeufe[:12]} Version ?: unittest angefordert (ZL-", text)
        self.assertIn("ZU-2 ausserhalb · Version 0.11.1 auf Basis 0.11.0", text, "die Zustimmungen tragen ihre Version selbst")

    def test_id_commit_ergebnis_und_verweigerungen(self):
        im_rahmen, ausserhalb, nur_laeufe, _ = self.drei_versionen()
        code, text = self.rufe("zustimmungen", "--id", "ZU-2")
        self.assertEqual(code, 0, text)
        self.assertIn(f"Basis-Commit: {self.git(self.geruest, 'rev-parse', 'HEAD')} · geänderte Pfade: 3", text)  # stabs-agent.md, test_alt.py, organisation.yaml
        self.assertIn("  Begründung: Im Rahmen geprüft", text)
        self.assertIn("  W0 ok (0 Pfade): Rahmen der Invarianten", text)
        self.assertIn("  A11 ausserhalb (1 Pfade): Tests gelöscht", text)
        self.assertIn("    plattformen/tests/test_alt.py", text)
        code, text = self.rufe("zustimmungen", "--commit", nur_laeufe)  # ein voller SHA übersteht die Bereinigung der Argumente
        self.assertEqual(code, 0, text)
        self.assertIn(nur_laeufe[:12], text)
        self.assertNotIn("ZU-", text)
        code, text = self.rufe("zustimmungen", "--commit", im_rahmen[:7])
        self.assertIn("ZU-1 zugestimmt", text)
        self.assertNotIn("ZU-2", text)
        code, text = self.rufe("zustimmungen", "--ergebnis", "zugestimmt", "--alle")
        self.assertIn("ZU-1", text)
        self.assertNotIn("ZU-2", text)
        self.assertNotIn("ohne Zustimmung (", text)
        for argumente, grund in ((("--ergebnis", "kaputt"), "ergebnis_ungueltig"), (("--id", "ZU-9"), "zustimmung_unbekannt"), (("--commit", "xyz"), "commit_ungueltig"),
                                 (("--commit", "abc"), "commit_ungueltig")):
            with self.subTest(grund=grund):
                code, text = self.rufe("zustimmungen", *argumente)
                self.assertEqual((code, text.splitlines()[0]), (1, f"REFUSED {grund}"))
        with self.als(None):
            self.nein(zustimmung.uebersicht_mensch(grenze=0), "grenze_ungueltig")
            daten = self.ok(zustimmung.uebersicht_mensch(kennung="ZU-1"))["zustimmung"]
        self.assertEqual((daten["a11"], daten["pfade_anzahl"], len(daten["regeln"])), (0, 2, 1 + len(zustimmung.AUSSERHALB) + len(zustimmung.SONDERREGELN)))
        shutil.rmtree(self.repo)  # ohne Produkt: Version „?“, keine Verweigerung
        code, text = self.rufe("zustimmungen")
        self.assertIn(f"{nur_laeufe[:12]} Version ?", text)


class Messlaeufe(CliHilfe, FirmaTest):
    """S-680: aus `Zustimmungen`, die Rümpfe unverändert. `./firma messlaeufe` liest nur die Tabelle."""

    def test_messlaeufe_und_status(self):
        commit = "c" * 40
        with kern.transaktion() as db:
            for kennung, zustand, befund, ausgabe in (("ML-1", "rot", {"tests": 3, "fehlschlaege": 1, "fehler": 0, "uebersprungen": 2, "namen": ["test_a (p.K.test_a)"]},
                                                       "FAILED (failures=1, skipped=2)\n"), ("ML-2", "angefordert", {}, "")):
                db.execute("INSERT INTO messlaeufe (id, produkt, story, runde, team, commit_hash, pruefung, zustand, grund, angefordert_von, angefordert, ausgabe, befund, dauer_ms) "
                           "VALUES (?, 'organisation', 'S-1', 1, 'O1', ?, 'org-plattform', ?, ?, 'o1-ut-1', 't', ?, ?, 12)",
                           (kennung, commit, zustand, "exit 1" if zustand == "rot" else "", ausgabe, json.dumps(befund) if befund else ""))
        code, text = self.rufe("messlaeufe")
        self.assertEqual(code, 0, text)
        self.assertIn(f"ML-1 S-1 org-plattform · Commit {commit[:12]} · rot exit 1 · 3 Tests, 1 Fehlschläge, 0 Fehler, 2 übersprungen · 12 ms · von o1-ut-1", text)
        self.assertIn("ML-2 S-1 org-plattform", text)
        self.assertNotIn("test_a", text)
        code, text = self.rufe("messlaeufe", "--id", "ML-1")
        self.assertEqual(code, 0, text)
        self.assertIn("  rot: test_a (p.K.test_a)", text)
        self.assertIn("    FAILED (failures=1, skipped=2)", text)
        self.assertEqual(self.rufe("messlaeufe", "--id", "ML-9")[1].splitlines()[0], "REFUSED messlauf_unbekannt")
        self.assertIn("ML-2", self.rufe("messlaeufe", "--story", "S-1")[1])
        ausgabe = io.StringIO()
        with contextlib.redirect_stdout(ausgabe):
            cli.status(None)
        self.assertIn("Messläufe offen: ML-2 (org-plattform, S-1, angefordert)", ausgabe.getvalue())

    def test_messlaeufe_teilmessung(self):
        """Patch 0.16.3, Teil 2: Eine Teilmessung zeigt ihre Auswahl, damit sie nicht wie die ganze Suite aussieht; mit --id die Testknoten mit Ergebnis."""
        befund = {"tests": 2, "fehlschlaege": 1, "fehler": 0, "uebersprungen": 0, "bestanden": 1, "xfail": 1, "xpass": 0, "abgewaehlt": 0,
                  "teiltests_bestanden": 3, "namen": ["tests/unit/test_x.py::test_b"],
                  "knoten": [{"knoten": "tests/unit/test_x.py::test_a", "ergebnis": "passed"}, {"knoten": "tests/unit/test_x.py::test_b", "ergebnis": "failed"},
                             {"knoten": "tests/unit/test_x.py:9", "ergebnis": "skipped", "anzahl": 2},
                             {"knoten": "tests/unit/test_x.py::T::test_s", "ergebnis": "failed", "teiltest": "(i=2)"}], "knoten_gesamt": 700}
        with kern.transaktion() as db:
            db.execute("INSERT INTO messlaeufe (id, produkt, story, runde, team, commit_hash, pruefung, zustand, grund, angefordert_von, angefordert, ausgabe, befund, "
                       "dauer_ms, auswahl) VALUES ('ML-1', 'coaseAI', 'S-1', 1, 'A1', ?, 'coaseai-pytest', 'rot', 'exit 1', 'a1-autor-1', 't', '', ?, 12, ?)",
                       ("c" * 40, json.dumps(befund), json.dumps(["tests/unit/test_x.py"])))
        code, text = self.rufe("messlaeufe")
        self.assertEqual(code, 0, text)
        self.assertIn("2 Tests, 1 Fehlschläge, 0 Fehler, 0 übersprungen, 1 bestanden, 1 xfail, 0 xpass, 0 abgewaehlt, 3 teiltests_bestanden · 12 ms · "
                      "von a1-autor-1 · Teilmessung: tests/unit/test_x.py", text)
        self.assertNotIn("test_a", text)
        code, text = self.rufe("messlaeufe", "--id", "ML-1")
        self.assertEqual(code, 0, text)
        for zeile in ("Teilmessung: tests/unit/test_x.py", "  rot: tests/unit/test_x.py::test_b", "  passed: tests/unit/test_x.py::test_a",
                      "  failed: tests/unit/test_x.py::test_b", "  skipped: tests/unit/test_x.py:9 (2)", "  failed: tests/unit/test_x.py::T::test_s (i=2)",
                      "  … 700 Knoten in der Übersicht, gezeigt 4"):
            self.assertIn(zeile, text)

    def test_messlaeufe_neue_testfaelle(self):
        """Patch 0.16.5: `./firma messlaeufe` zeigt die neuen Testfälle als Hinweis, in der Liste nur Zahlen und Gründe, mit --id die Knoten mit Grund und
        den merge-base; ein Hindernis als „nicht geprüft“, auch ohne Summe des Laufs."""
        befund = {"tests": 2, "fehlschlaege": 0, "fehler": 0, "uebersprungen": 1, "bestanden": 1, "xfail": 0, "xpass": 0, "abgewaehlt": 0,
                  "teiltests_bestanden": 0, "namen": [], "knoten": [], "neu": 3, "neu_aufgenommen": 1, "neu_gruende": {"nicht_gesammelt": 1, "nicht_gemessen": 1},
                  "neu_befund": [{"knoten": "tests/contract/test_v.py::test_v", "grund": "nicht_gesammelt"}],
                  "neu_nicht_gemessen": ["tests/unit/test_n.py::test_b"], "neu_auswahl": ["tests/unit/test_n.py"], "neu_basis": "b" * 40}
        with kern.transaktion() as db:
            for kennung, wert in (("ML-1", befund), ("ML-2", {"neu_hinweis": "kein_merge_base"})):
                db.execute("INSERT INTO messlaeufe (id, produkt, story, runde, team, commit_hash, pruefung, zustand, grund, angefordert_von, angefordert, ausgabe, "
                           "befund, dauer_ms) VALUES (?, 'coaseAI', 'S-1', 1, 'A1', ?, 'coaseai-pytest', 'gruen', '', 'a1-autor-1', 't', '', ?, 12)",
                           (kennung, "c" * 40, json.dumps(wert)))
        code, text = self.rufe("messlaeufe")
        self.assertEqual(code, 0, text)
        self.assertIn("0 teiltests_bestanden; neue Testfälle 3, aufgenommen 1, 1 nicht_gesammelt, 1 nicht_gemessen (Hinweis, kein Tor) · 12 ms", text)
        self.assertIn("ohne Summe; neue Testfälle nicht geprüft (kein_merge_base) · 12 ms", text)
        self.assertNotIn("test_v", text)
        code, text = self.rufe("messlaeufe", "--id", "ML-1")
        self.assertEqual(code, 0, text)
        for zeile in ("für nicht_gemessen Teilmessung mit auswahl tests/unit/test_n.py", "  neu, nicht_gesammelt: tests/contract/test_v.py::test_v",
                      "  neu, nicht_gemessen: tests/unit/test_n.py::test_b", f"  neue Testfälle gegen merge-base {'b' * 40}"):
            self.assertIn(zeile, text)
        # Nachtrag (blinde Prüfung, M2, M3): entfernte Fälle und eine Nachmessung, die nicht gelang; die Knoten nur mit --id
        with kern.transaktion() as db:
            db.execute("INSERT INTO messlaeufe (id, produkt, story, runde, team, commit_hash, pruefung, zustand, grund, angefordert_von, angefordert, ausgabe, "
                       "befund, dauer_ms) VALUES ('ML-3', 'coaseAI', 'S-1', 1, 'A1', ?, 'coaseai-pytest', 'gruen', '', 'a1-autor-1', 't', '', ?, 12)",
                       ("c" * 40, json.dumps({**befund, "neu_entfernt": 1, "neu_entfernt_knoten": ["tests/unit/test_n.py::test_alt"],
                                               "neu_nachmessung": "nachmessung_ohne_summe"})))
        code, text = self.rufe("messlaeufe")
        self.assertIn("1 nicht_gemessen, entfernt 1, Nachmessung nachmessung_ohne_summe (Hinweis, kein Tor) · 12 ms", text)
        self.assertNotIn("test_alt", text)
        code, text = self.rufe("messlaeufe", "--id", "ML-3")
        self.assertIn("  entfernt: tests/unit/test_n.py::test_alt", text)
