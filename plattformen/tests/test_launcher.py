"""P10 Launcher, mit falschem claude-Skript auf dem PATH."""
import errno
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

import falsches_claude
from hilfe import PLATTFORMEN_ORDNER, FirmaTest

import controlling
import is_alive
import kern
import lastschreiber
import launcher
import profile
import rahmen


class LauferTest(FirmaTest):
    def setUp(self):
        super().setUp()
        self.claude = falsches_claude.FalschesClaude()
        self.addCleanup(self.claude.schliessen)
        patcher = mock.patch.dict(os.environ, {"PATH": self.claude.path})
        patcher.start()
        self.addCleanup(patcher.stop)
        m = kern.modell()
        kern.agenten_ordner().mkdir(parents=True)
        for kennung in m["agents"]:
            (kern.agenten_ordner() / f"{kennung}.md").write_text("---\nname: x\n---\n", encoding="utf-8")

    def budget(self, betrag=10, einheit="A", topf="betrieb"):
        with self.als(None):
            self.ok(controlling.plan_setzen_mensch("gruender", "einheit", einheit, topf, betrag))

    def sperren(self):
        with kern.lesen() as db:
            return [dict(z) for z in db.execute("SELECT * FROM sperren")]

    def buchungen(self):
        with kern.lesen() as db:
            return [dict(z) for z in db.execute("SELECT * FROM buchungen ORDER BY id")]


class Lauf(LauferTest):
    def test_erfolg_aufruf_und_umgebung(self):
        self.budget()
        with mock.patch.dict(os.environ, {"ANTHROPIC_API_KEY": "geheim", "ANTHROPIC_AUTH_TOKEN": "geheim", "CLAUDECODE": "1", "CLAUDE_CODE_ENTRYPOINT": "cli", "ANDERES": "x"}):
            daten = self.ok(launcher.lauf("a1-autor-1", "Tu etwas"))
        aufruf = self.claude.aufrufe()[0]
        umgebung = aufruf["umgebung"]
        self.assertEqual({k for k in umgebung if k.startswith("COASE_")}, {"COASE_HOME", "COASE_AGENT", "COASE_RUN", "COASE_INSTANZ", "COASE_TIEFE", "COASE_MODELL"})
        self.assertEqual(umgebung["COASE_AGENT"], "a1-autor-1")
        self.assertEqual(umgebung["COASE_RUN"], daten["run"])
        self.assertEqual(umgebung["COASE_INSTANZ"], daten["instanz"])
        self.assertEqual(umgebung["COASE_TIEFE"], "1")
        self.assertEqual(umgebung["COASE_HOME"], str(self.home))
        for name in umgebung:
            self.assertFalse(name.startswith("ANTHROPIC") or name.startswith("CLAUDE"), name)
        self.assertNotIn("ANDERES", umgebung)
        # macOS trägt __CF_USER_TEXT_ENCODING in jeden Prozess ein, das ist nicht vom Launcher. U7bb: DISABLE_AUTOUPDATER mit Absicht (Gruender 12.12.).
        erlaubt = {"HOME", "PATH", "USER", "LANG", "TMPDIR", "__CF_USER_TEXT_ENCODING", "LC_CTYPE", "DISABLE_AUTOUPDATER"}
        self.assertEqual({k for k in umgebung if not k.startswith("COASE_")} - erlaubt, set())
        self.assertEqual(umgebung["DISABLE_AUTOUPDATER"], "1")
        argv = aufruf["argv"]
        self.assertEqual(argv[0], "-p")
        self.assertTrue(argv[1].startswith("Lauf "))
        self.assertIn("Tu etwas", argv[1])
        for option, wert in (("--agent", "a1-autor-1"), ("--model", "claude-sonnet-5-6"), ("--output-format", "json"), ("--permission-mode", "dontAsk"),
                             ("--setting-sources", "project"), ("--max-turns", "40"), ("--max-budget-usd", "2.0000")):
            self.assertEqual(argv[argv.index(option) + 1], wert, option)
        self.assertIn("--strict-mcp-config", argv)
        self.assertIn("--no-session-persistence", argv)
        erlaubte = argv[argv.index("--allowedTools") + 1].split(",")
        self.assertIn("mcp__backlog", erlaubte)
        self.assertNotIn("mcp__pruefung", erlaubte)
        self.assertEqual(Path(aufruf["cwd"]).resolve(), self.home)
        self.assertEqual(aufruf["stdin"], "")
        self.assertFalse(aufruf["stdin_tty"])

    def test_mcp_je_lauf_mit_identitaet_und_nur_plattformen_des_profils(self):
        self.budget()
        daten = self.ok(launcher.lauf("a1-autor-1", "x"))
        mcp = self.claude.aufrufe()[0]["mcp"]
        self.assertEqual(sorted(mcp["mcpServers"]), sorted(profile.plattformen("umsetzung_text")))
        umgebung = mcp["mcpServers"]["backlog"]["env"]
        self.assertEqual(umgebung, {"COASE_HOME": str(self.home), "COASE_AGENT": "a1-autor-1", "COASE_RUN": daten["run"], "COASE_INSTANZ": daten["instanz"]})
        self.assertFalse((kern.laufzeit() / "laeufe" / daten["run"] / "mcp.json").exists(), "mcp.json trägt Pfade dieser Maschine und bleibt nicht liegen")

    def test_dauer_ist_die_wandzeit(self):
        """Das falsche claude meldet duration_ms 10, schläft aber 0,2 s. Ohne die Wandzeit (launcher, max()) stünde 10 im Record."""
        self.budget()
        self.claude.verhalten(schlafen=0.2)
        self.ok(launcher.lauf("a1-autor-1", "Der Auftrag"))
        self.assertGreaterEqual(self.letzter("launcher.lauf")["daten"]["dauer_ms"], 200)

    def test_run_ordner_kette_und_buchung(self):
        self.budget()
        daten = self.ok(launcher.lauf("a1-autor-1", "Der Auftrag"))
        ordner = kern.laufzeit() / "laeufe" / daten["run"]
        self.assertEqual((ordner / "auftrag.md").read_text(encoding="utf-8"), "Der Auftrag")
        self.assertEqual(json.loads((ordner / "ergebnis.json").read_text(encoding="utf-8"))["total_cost_usd"], 0.002)
        self.assertFalse((ordner / "prozess.json").exists())
        record = self.letzter("launcher.lauf")
        self.assertEqual(record["ergebnis"], "DECIDED")
        self.assertEqual(record["agent"], "a1-autor-1")
        d = record["daten"]
        self.assertEqual(d["agent"], "a1-autor-1")
        self.assertEqual(d["instanz"], daten["instanz"])
        self.assertEqual(d["modell"], "claude-sonnet-5-6")
        self.assertEqual(d["org_version"], "0.3.0")
        self.assertGreaterEqual(d["dauer_ms"], 10, "Wandzeit des Laufs: `ScheduleWakeup` hält ihn am Leben, `duration_ms` nennt nur den letzten Abschnitt.")
        self.assertEqual(d["turns"], 1)
        self.assertEqual(d["total_cost_usd"], 0.002)
        self.assertIn("claude-haiku-5-5", d["modelUsage"])
        self.assertIs(d["is_error"], False)
        self.assertEqual(d["permission_denials"], [])
        zeilen = self.buchungen()
        self.assertEqual(len(zeilen), 1)
        self.assertEqual((zeilen[0]["run"], zeilen[0]["modell"], zeilen[0]["einheit"], zeilen[0]["topf"]), (daten["run"], "claude-haiku-5-5", "A", "betrieb"))
        self.assertTrue(kern.kette_pruefen()["ok"])
        self.assertEqual(self.sperren(), [])

    def test_buchung_je_modell(self):
        self.budget()
        ergebnis = dict(falsches_claude.ERFOLG, total_cost_usd=0.3, modelUsage={"claude-haiku-5-5": {"costUSD": 0.1}, "claude-opus-5-6": {"costUSD": 0.2}})
        self.claude.verhalten(json=ergebnis)
        self.ok(launcher.lauf("a1-autor-1", "x"))
        self.assertEqual(sorted(z["modell"] for z in self.buchungen()), ["claude-haiku-5-5", "claude-opus-5-6"])

    def test_auftrag_kann_nicht_als_option_gelesen_werden(self):
        self.budget()
        self.ok(launcher.lauf("a1-autor-1", "--dangerously-skip-permissions"))
        argv = self.claude.aufrufe()[0]["argv"]
        self.assertNotIn("--dangerously-skip-permissions", argv)
        self.assertIn("--dangerously-skip-permissions", argv[1])

    def test_werkstatt_nur_fuer_umsetzung(self):
        self.budget()
        self.ok(launcher.lauf("a1-autor-1", "x"))
        argv = self.claude.aufrufe()[0]["argv"]
        pfad = Path(argv[argv.index("--add-dir") + 1])
        self.assertTrue(pfad.is_dir())
        self.assertEqual(pfad.parent, self.home / "werkstatt")
        self.ok(launcher.lauf("a1-po", "y"))
        self.assertNotIn("--add-dir", self.claude.aufrufe()[-1]["argv"])

    def test_ergebnis_ohne_pfade_dieses_rechners(self):
        self.budget()
        fremd = "/Users/" + "jemand/x.txt"
        ergebnis = dict(falsches_claude.ERFOLG, result=f"Datei {self.home}/werkstatt/a.txt und {fremd}",
                        permission_denials=[{"tool_name": "Write", "tool_input": {"file_path": str(self.home / "geruest" / "x"), "content": "INHALT"}}])
        self.claude.verhalten(json=ergebnis)
        daten = self.ok(launcher.lauf("a1-autor-1", f"Auftrag mit {self.home}/x"))
        self.assertEqual(daten["permission_denials"], ["Write"])
        for datei in (kern.laufzeit() / "laeufe" / daten["run"]).iterdir():
            text = datei.read_text(encoding="utf-8")
            self.assertNotIn(str(self.home), text, datei.name)
            self.assertNotIn(fremd, text, datei.name)
        kette = kern.nachweis_pfad().read_text(encoding="utf-8")
        self.assertNotIn(str(self.home), kette)
        self.assertNotIn("INHALT", kette)
        self.assertEqual(self.letzter("launcher.lauf")["daten"]["permission_denials"], ["Write"])
        with kern.lesen() as db:
            self.assertEqual(json.loads(db.execute("SELECT permission_denials FROM laeufe").fetchone()[0]), ["Write"])

    def test_fehler_von_claude_steht_in_kette_und_loest_die_sperre(self):
        self.budget()
        self.claude.verhalten(json=dict(falsches_claude.ERFOLG, is_error=True), exit=1, stderr="kaputt")
        daten = self.ok(launcher.lauf("a1-autor-1", "x", story=""))
        self.assertTrue(daten["is_error"])
        self.assertTrue(self.letzter("launcher.lauf")["daten"]["is_error"])
        self.assertEqual(self.sperren(), [])
        self.assertEqual(len(self.buchungen()), 1)

    def test_unlesbare_ausgabe_gilt_als_fehler_und_kostet_nichts(self):  # Name bleibt (Testzeiten); seit Q-5 bucht er den Deckel
        # Q-5 (D-1831): unbekannte Kosten buchen den Deckel, nicht 0
        self.budget()
        self.claude.verhalten(ausgabe="kein json")
        daten = self.ok(launcher.lauf("a1-autor-1", "x"))
        self.assertTrue(daten["is_error"])
        self.assertEqual(daten["kosten_usd"], 2.0)
        self.assertEqual(self.sperren(), [])

    def test_falsche_kosten_werden_nicht_geglaubt(self):
        self.budget()
        self.claude.verhalten(json=dict(falsches_claude.ERFOLG, total_cost_usd=-5, modelUsage="kaputt"))
        daten = self.ok(launcher.lauf("a1-autor-1", "x"))
        self.assertEqual(daten["kosten_usd"], 2.0)  # Q-5 (D-1831): Deckel statt 0
        self.assertTrue(daten["gebucht"])

    def test_unbrauchbare_einzelwerte_kommen_trotzdem_aufs_budget(self):
        self.budget()
        self.claude.verhalten(json=dict(falsches_claude.ERFOLG, total_cost_usd=0.7, modelUsage={"m": {"costUSD": "viel", "inputTokens": "x"}}))
        daten = self.ok(launcher.lauf("a1-autor-1", "x"))
        self.assertTrue(daten["gebucht"])
        self.assertEqual(self.buchungen()[0]["kosten_usd"], 0.7)

    def test_claude_fehlt(self):
        self.budget()
        with mock.patch.dict(os.environ, {"PATH": "/gibt/es/nicht"}), mock.patch.object(launcher, "prozess_start", return_value="x"):
            self.nein(launcher.lauf("a1-autor-1", "x"), "claude_nicht_gefunden")
        self.assertEqual(self.sperren(), [])


class Kontingent(LauferTest):
    GRENZE = dict(falsches_claude.ERFOLG, is_error=True, result="You've hit your usage limit. Resets at 3pm.", total_cost_usd=0, modelUsage={})

    def test_limit_pausiert_und_ist_im_nachweis(self):
        self.budget()
        self.claude.verhalten(json=self.GRENZE, exit=1)
        daten = launcher.lauf("a1-autor-1", "Tu etwas")["daten"]
        self.assertTrue(daten["is_error"])
        self.assertTrue(daten["kontingent_bis"])
        self.assertEqual(launcher.kontingent_pause(), daten["kontingent_bis"])
        self.assertEqual(self.letzter("launcher.kontingent")["ergebnis"], "REFUSED")
        aufrufe = len(self.claude.aufrufe())
        self.nein(launcher.lauf("a1-autor-1", "Noch mal"), "kontingent_erschoepft")
        self.assertEqual(len(self.claude.aufrufe()), aufrufe, "Während der Pause startet nichts")

    def test_429_zaehlt_auch_ohne_text(self):
        self.budget()
        self.claude.verhalten(json=dict(falsches_claude.ERFOLG, is_error=True, result="Fehler", api_error_status=429), exit=1)
        launcher.lauf("a1-autor-1", "Tu etwas")
        self.assertTrue(launcher.kontingent_pause())

    def test_andere_fehler_pausieren_nicht(self):
        self.budget()
        for text in ("API Error: 500", "Reached max turns", "Tool result: the speed limit is 50", "Der Client bricht ab, weil sein rate limit im Test falsch gesetzt ist.", "usage limit " + "x" * 300):
            self.claude.verhalten(json=dict(falsches_claude.ERFOLG, is_error=True, result=text), exit=1)
            launcher.lauf("a1-autor-1", "Tu etwas " + text)
            self.assertIsNone(launcher.kontingent_pause(), text)
        self.claude.verhalten(json=dict(falsches_claude.ERFOLG, result="Mein Bericht erwähnt das usage limit."))
        launcher.lauf("a1-autor-1", "Tu noch etwas")
        self.assertIsNone(launcher.kontingent_pause())

    def test_pause_endet_oder_mensch_hebt_sie_auf(self):
        self.budget()
        self.claude.verhalten(json=self.GRENZE, exit=1)
        launcher.lauf("a1-autor-1", "Tu etwas")
        spaeter = kern.jetzt() + __import__("datetime").timedelta(minutes=31)
        with mock.patch.object(kern, "jetzt", lambda: spaeter):
            self.assertIsNone(launcher.kontingent_pause())
        self.assertTrue(launcher.kontingent_pause())
        with self.als(None):
            self.ok(launcher.oeffnen("gruender"))
        self.assertIsNone(launcher.kontingent_pause())

    def test_unlesbarer_stand_blockiert_nicht(self):
        (kern.laufzeit() / "kontingent.json").write_text("kaputt", encoding="utf-8")
        self.assertIsNone(launcher.kontingent_pause())


class Ursachen(LauferTest):
    """Block 5 von 0.13.0 (Lücke g): Ursache eines Fehllaufs, ohne Pfade und ohne Freitext."""
    KOERPER = json.dumps({"type": "error", "error": {"type": "authentication_error", "message": "OAuth token has expired. Please obtain a new token or refresh your existing token."},
                          "request_id": "req_" + "x" * 24})

    def fehler(self, **werte):
        return {"is_error": True, "subtype": "success", "result": "", **werte}

    def test_ursache_auth_403(self):
        self.assertEqual(launcher._ursache(self.fehler(api_error_status=403)), "auth")
        self.assertEqual(launcher._ursache(self.fehler(api_error_status=401, result="irgendwas")), "auth")
        self.assertEqual(launcher._ursache(self.fehler(result="API Error: 403 " + self.KOERPER)), "auth")
        lang = "Failed to authenticate. API Error: 401 " + self.KOERPER
        self.assertGreater(len(lang), 200, "Der JSON-Körper der API-Antwort zählt nicht zur Kurzprüfung")
        self.assertEqual(launcher._ursache(self.fehler(result=lang)), "auth")
        self.assertIsNone(launcher._ursache(dict(falsches_claude.ERFOLG, api_error_status=403)), "Ohne is_error gibt es keine Ursache")
        self.budget()
        self.claude.verhalten(json=dict(falsches_claude.ERFOLG, is_error=True, result="API Error: 403 " + self.KOERPER, total_cost_usd=0, modelUsage={}), exit=1)
        daten = self.ok(launcher.lauf("a1-autor-1", "x"))
        self.assertEqual(daten["ursache"], "auth")
        eintrag = self.letzter("launcher.lauf")["daten"]
        self.assertEqual(eintrag["ursache"], "auth")
        self.assertNotIn("OAuth", json.dumps(eintrag), "Kein Freitext im Nachweis")
        self.assertIsNone(launcher.kontingent_pause(), "Anmeldung ist kein Kontingent")

    def test_langer_freitext_mit_403_ist_keine_ursache(self):
        for text in ("Der Client behandelt jetzt API Error: 403 sauber. " + "x" * 300, "API Error: 403 " + "Begründung, warum der Test rot ist. " * 10,
                     "Bericht: Failed to authenticate tritt im Test auf.", "Der Server antwortet mit API Error: 500, das fange ich ab."):
            with self.subTest(text=text[:30]):
                self.assertEqual(launcher._ursache(self.fehler(result=text)), "sonst:success")
        self.budget()
        self.claude.verhalten(json=dict(falsches_claude.ERFOLG, is_error=True, result="Ich habe API Error: 403 im Client behandelt. " + "y" * 300), exit=1)
        self.assertEqual(self.ok(launcher.lauf("a1-autor-1", "x"))["ursache"], "sonst:success")

    def test_ursachen_je_klasse(self):
        faelle = [
            (self.fehler(api_error_status=429), "kontingent"), (self.fehler(result="You've hit your usage limit."), "kontingent"),
            (self.fehler(api_error_status=529), "api_5xx"), (self.fehler(result="API Error: 500 " + self.KOERPER), "api_5xx"), (self.fehler(api_error_status=True), "sonst:success"),
            (self.fehler(subtype="ergebnis_unlesbar"), "unlesbar"), (self.fehler(subtype="abgebrochen"), "abgebrochen"), (self.fehler(exit_code=143), "abgebrochen"),
            (self.fehler(subtype="error_max_turns"), "sonst:error_max_turns"), (self.fehler(subtype="Pfad /x/y und Text"), "sonst:unbekannt"), (self.fehler(subtype=None), "sonst:unbekannt"),
        ]
        for ergebnis, ursache in faelle:
            with self.subTest(ergebnis=ergebnis):
                self.assertEqual(launcher._ursache(ergebnis), ursache)
        self.assertEqual(set(launcher.URSACHEN_INFRA), {"auth", "kontingent", "api_5xx", "unlesbar", "abgebrochen", "start"})

    def test_lauf_traegt_die_ursache(self):
        self.budget()
        self.assertEqual(self.ok(launcher.lauf("a1-autor-1", "ok"))["ursache"], "")
        self.assertEqual(self.letzter("launcher.lauf")["daten"]["ursache"], "")
        self.claude.verhalten(ausgabe="kein json")
        self.assertEqual(self.ok(launcher.lauf("a1-autor-1", "kaputt"))["ursache"], "unlesbar")
        self.claude.verhalten(ausgabe="", exit=137)
        self.assertEqual(self.ok(launcher.lauf("a1-autor-1", "abgebrochen"))["ursache"], "abgebrochen")
        with mock.patch.dict(os.environ, {"PATH": "/gibt/es/nicht"}), mock.patch.object(launcher, "prozess_start", return_value="x"):
            antwort = launcher.lauf("a1-autor-1", "x")
        self.nein(antwort, "claude_nicht_gefunden")
        self.assertEqual(antwort["daten"]["ursache"], "start")


class Verbote(LauferTest):
    def test_unbekannt_und_archiviert(self):
        self.budget()
        self.nein(launcher.lauf("gibt-es-nicht", "x"), "unbekannte_identitaet")
        schreibe = {"id": "a1-autor-2", "status": "archiviert"}
        kern.overlay_ordner().mkdir()
        (kern.overlay_ordner() / "a1-autor-2.json").write_text(json.dumps(schreibe), encoding="utf-8")
        self.nein(launcher.lauf("a1-autor-2", "x"), "identitaet_archiviert")
        self.assertEqual(self.claude.aufrufe(), [])

    def test_status_ausser_draft_und_aktiv(self):
        self.budget()
        kern.overlay_ordner().mkdir()
        (kern.overlay_ordner() / "a1-autor-2.json").write_text(json.dumps({"id": "a1-autor-2", "status": "pausiert"}), encoding="utf-8")
        self.nein(launcher.lauf("a1-autor-2", "x"), "status_nicht_aktiv")

    def test_aufrufer_ohne_startrecht(self):
        self.budget()
        with self.als("a1-autor-1"):
            self.nein(launcher.lauf("a1-autor-2", "x"), "start_nicht_erlaubt")
        with self.als("a1-po"):
            self.ok(launcher.lauf("a1-autor-2", "x"))

    def test_stop_datei(self):
        self.budget()
        kern.stop_pfad().write_text("x", encoding="utf-8")
        self.nein(launcher.lauf("a1-autor-1", "x"), "stop")
        self.assertEqual(self.claude.aufrufe(), [])
        self.assertEqual(self.sperren(), [])
        self.assertEqual(self.letzter("launcher.lauf")["ergebnis"], "REFUSED")

    def test_tiefe(self):
        self.budget()
        with mock.patch.dict(os.environ, {"COASE_TIEFE": "2"}):
            self.ok(launcher.lauf("a1-autor-1", "x"))
        self.assertEqual(self.claude.aufrufe()[-1]["umgebung"]["COASE_TIEFE"], "3")
        with mock.patch.dict(os.environ, {"COASE_TIEFE": "3"}):
            self.nein(launcher.lauf("a1-autor-1", "x"), "tiefe")
        with mock.patch.dict(os.environ, {"COASE_TIEFE": "viele"}):
            self.nein(launcher.lauf("a1-autor-1", "x"), "tiefe_ungueltig")
        self.assertEqual(len(self.claude.aufrufe()), 1)

    def test_kein_budget_ohne_plan(self):
        self.nein(launcher.lauf("a1-autor-1", "x"), "budget")
        self.assertEqual(self.claude.aufrufe(), [])
        self.assertEqual(self.sperren(), [])
        self.assertEqual(self.letzter("launcher.lauf")["daten"]["grund"], "budget")

    def test_budget_aufgebraucht(self):
        self.budget(0.92)
        self.claude.verhalten(json=dict(falsches_claude.ERFOLG, total_cost_usd=1.0, modelUsage={"claude-haiku-5-5": {"costUSD": 1.0}}))
        self.ok(launcher.lauf("a1-autor-1", "x"))
        self.nein(launcher.lauf("a1-autor-2", "y"), "budget")
        self.assertEqual(len(self.claude.aufrufe()), 1)

    def test_budget_deckel_ist_kleinster_wert(self):
        self.budget(0.46)  # Rest 0,50 USD bei 0,92 EUR je USD
        self.ok(launcher.lauf("a1-autor-1", "a"))
        argv = self.claude.aufrufe()[-1]["argv"]
        self.assertAlmostEqual(float(argv[argv.index("--max-budget-usd") + 1]), 0.498, places=2)
        self.ok(launcher.lauf("a1-autor-1", "b", max_usd=0.1))
        argv = self.claude.aufrufe()[-1]["argv"]
        self.assertEqual(argv[argv.index("--max-budget-usd") + 1], "0.1000")
        self.budget(1000)
        self.ok(launcher.lauf("a1-autor-1", "c", max_usd=500))
        argv = self.claude.aufrufe()[-1]["argv"]
        self.assertEqual(argv[argv.index("--max-budget-usd") + 1], "2.0000", "--max-usd hebt den Laufdeckel nicht an")
        self.nein(launcher.lauf("a1-autor-1", "d", max_usd=0), "max_usd_ungueltig")
        self.nein(launcher.lauf("a1-autor-1", "e", max_turns=0), "max_turns_ungueltig")

    def test_parallele_laeufe_ueberziehen_den_rest_nicht(self):
        """Der erste Lauf reserviert seinen Deckel. Der zweite bekommt nur, was übrig bleibt, der dritte nichts."""
        self.budget(2.76)  # 3 USD
        andere = {"run": "L-99", "agent": "a1-autor-2", "instanz": "I-99", "modell": "m", "gegenstand": "g", "story": "", "kette": "", "topf": "betrieb", "einheit": "A", "org_version": "",
                  "start": kern.jetzt_iso(), "launcher_pid": os.getpid(), "launcher_start": launcher.prozess_start(os.getpid()), "max_usd": 2.0}
        kern.json_schreiben(kern.laufzeit() / "laeufe" / "L-99" / "prozess.json", andere)
        self.ok(launcher.lauf("a1-autor-1", "a"))
        argv = self.claude.aufrufe()[-1]["argv"]
        self.assertAlmostEqual(float(argv[argv.index("--max-budget-usd") + 1]), 1.0, places=3)
        andere["max_usd"] = 3.0
        kern.json_schreiben(kern.laufzeit() / "laeufe" / "L-99" / "prozess.json", andere)
        self.nein(launcher.lauf("a1-autor-1", "b"), "budget")

    def test_warnung_ueber_80_prozent_auf_dem_bus(self):
        self.budget(1.0)
        self.claude.verhalten(json=dict(falsches_claude.ERFOLG, total_cost_usd=0.9, modelUsage={"claude-haiku-5-5": {"costUSD": 0.9}}))
        self.ok(launcher.lauf("a1-autor-1", "a"))  # 0,83 EUR von 1 EUR: 83 %
        def warnungen():
            with kern.lesen() as db:
                return db.execute("SELECT * FROM nachrichten WHERE an = 'unternehmensarchitekt' AND code = 'info.system.notice'").fetchall()
        self.assertEqual(warnungen(), [])
        self.claude.verhalten(json=dict(falsches_claude.ERFOLG, total_cost_usd=0.01, modelUsage={"claude-haiku-5-5": {"costUSD": 0.01}}))
        self.ok(launcher.lauf("a1-autor-1", "b"))
        self.assertEqual(len(warnungen()), 1)
        self.ok(launcher.lauf("a1-autor-1", "c"))
        self.assertEqual(len(warnungen()), 1, "eine offene Warnung reicht")
        self.assertIsNotNone(self.letzter("launcher.budget_warnung"))

    def _t47_uhr(self, start):
        """S-673: stellt `kern.jetzt` fest, damit T-47 nicht von der Uhrzeit des Testlaufs abhängt. `uhr[0]` ist die Zeit und lässt sich weiterstellen."""
        uhr = [start]
        patcher = mock.patch.object(kern, "jetzt", lambda: uhr[0])
        patcher.start()
        self.addCleanup(patcher.stop)
        return uhr

    def _t47_kosten(self, usd):
        self.claude.verhalten(json=dict(falsches_claude.ERFOLG, total_cost_usd=usd, modelUsage={"claude-haiku-5-5": {"costUSD": usd}}))

    def _t47_warnungen(self):
        # E1 (S-456): Vorwarnung und Eskalation gehen in den Eingang des Architekten; 80 % als info.system.notice, 100 % als escalation.raise. Die Einmal-Regel
        # (VZ-5) bleibt: je Schwelle und UTC-Tag eine, bei 100 % eine weitere. Über den Vorgang gezählt, damit beide Codes zählen.
        with kern.lesen() as db:
            return [z["vorgang"] for z in db.execute("SELECT vorgang FROM nachrichten WHERE an = 'unternehmensarchitekt' AND vorgang LIKE 'budget:%'").fetchall()]

    def _t47_warnungen_lesen(self):
        with kern.transaktion() as db:
            db.execute("UPDATE nachrichten SET status = 'erledigt' WHERE an = 'unternehmensarchitekt'")

    def test_t47_eine_warnung_je_schwelle_und_tag(self):
        """T-47 (VZ-5): 50 Laufstarts über 80 % ergeben genau 1 Warnung; das Überschreiten von 100 % genau 1 weitere."""
        self._t47_uhr(datetime(2026, 3, 10, 12, 0, tzinfo=timezone.utc))
        self.budget(1.0)
        self._t47_kosten(0.9)
        self.ok(launcher.lauf("a1-autor-1", "a"))  # 83 %
        warnungen = self._t47_warnungen
        self._t47_kosten(0.001)
        for n in range(50):
            self.ok(launcher.lauf("a1-autor-1", f"s{n}"))
            if n == 10:  # die Warnung wird gelesen: eine erledigte Nachricht weckt nicht erneut
                self._t47_warnungen_lesen()
        self.assertEqual(len(warnungen()), 1)
        self.assertTrue(warnungen()[0].endswith(f":80:{kern.jetzt().date().isoformat()}"))
        self._t47_kosten(0.2)
        self.ok(launcher.lauf("a1-autor-1", "ueber"))  # über 100 %
        for n in range(3):
            launcher.lauf("a1-autor-1", f"t{n}")  # verweigert oder nicht: keine weitere Warnung
        self.assertEqual(len(warnungen()), 2)
        self.assertTrue(any(":100:" in v for v in warnungen()))

    def test_t47_tageswechsel_waehrend_der_laufstarts(self):
        """T-47 (S-673): Geht der UTC-Tag während der Laufstarts zu Ende, gibt es je Schwelle und UTC-Tag genau eine Warnung, auch bei verweigerten Starts."""
        uhr = self._t47_uhr(datetime(2026, 3, 10, 23, 59, 59, tzinfo=timezone.utc))
        def je_schwelle_und_tag():
            return sorted(v.removeprefix("budget:A:betrieb:") for v in self._t47_warnungen())
        self.budget(1.0)
        self._t47_kosten(0.9)
        self.ok(launcher.lauf("a1-autor-1", "a"))  # 83 %
        self._t47_kosten(0.001)
        for n in range(50):
            if n == 25:
                self.assertEqual(je_schwelle_und_tag(), ["80:2026-03-10"])
                uhr[0] = datetime(2026, 3, 11, 0, 0, tzinfo=timezone.utc)
            self.ok(launcher.lauf("a1-autor-1", f"s{n}"))
            if n in (10, 35):  # gelesene Warnungen zählen weiter: am selben Tag keine zweite
                self._t47_warnungen_lesen()
        self.assertEqual(je_schwelle_und_tag(), ["80:2026-03-10", "80:2026-03-11"])
        self._t47_kosten(0.2)
        self.ok(launcher.lauf("a1-autor-1", "ueber"))  # über 100 %
        for n in range(3):
            self.nein(launcher.lauf("a1-autor-1", f"t{n}"), "budget")
        self.assertEqual(je_schwelle_und_tag(), ["100:2026-03-11", "80:2026-03-10", "80:2026-03-11"])
        uhr[0] = datetime(2026, 3, 12, 0, 0, tzinfo=timezone.utc)
        for n in range(3):
            self.nein(launcher.lauf("a1-autor-1", f"u{n}"), "budget")
        self.assertEqual(je_schwelle_und_tag(), ["100:2026-03-11", "100:2026-03-12", "80:2026-03-10", "80:2026-03-11", "80:2026-03-12"])

    def test_steuerung_nur_stab_und_architekt_und_deckel_je_tag(self):
        self.nein(launcher.lauf("a1-autor-1", "x", topf="steuerung"), "steuerung_nur_stab_und_architekt")
        self.ok(launcher.lauf("stabs-agent", "x"))
        self.assertEqual(self.letzter("launcher.lauf")["daten"]["topf"], "steuerung")
        with self.als(None):  # Eintrag 052: Der Architekt läuft nur auf einem Weg, hier Gruender im eigenen Terminal
            self.ok(launcher.lauf("unternehmensarchitekt", "x", weg="gruender", mensch="gruender"))
        self.assertEqual(self.letzter("launcher.lauf")["daten"]["topf"], "steuerung")
        self.claude.verhalten(json=dict(falsches_claude.ERFOLG, total_cost_usd=6, modelUsage={"claude-haiku-5-5": {"costUSD": 6}}))
        self.ok(launcher.lauf("stabs-agent", "groß"))
        self.nein(launcher.lauf("stabs-agent", "y"), "budget")
        self.nein(launcher.lauf("stabs-agent", "y", topf="unsinn"), "topf_ungueltig")

    def test_stab_mit_topf_ohne_plan_wird_verweigert(self):
        self.nein(launcher.lauf("stabs-agent", "x", topf="betrieb"), "budget")

    def test_modell_nur_gepinnt_ersatz_und_wunsch(self):
        self.budget()
        self.nein(launcher.lauf("a1-autor-1", "x", modell="fremdes-modell"), "modell_nicht_gepinnt")
        self.ok(launcher.lauf("a1-autor-1", "x", modell="claude-opus-5-6"))
        argv = self.claude.aufrufe()[-1]["argv"]
        self.assertEqual(argv[argv.index("--model") + 1], "claude-opus-5-6")
        with mock.patch.dict(os.environ, {"COASE_MODELL_ERSATZ": "claude-haiku-5-5"}):
            self.ok(launcher.lauf("a1-autor-1", "y", modell="claude-opus-5-6"))
        aufruf = self.claude.aufrufe()[-1]
        self.assertEqual(aufruf["argv"][aufruf["argv"].index("--model") + 1], "claude-haiku-5-5")
        self.assertEqual(aufruf["umgebung"]["COASE_MODELL_ERSATZ"], "claude-haiku-5-5")
        with mock.patch.dict(os.environ, {"COASE_MODELL_ERSATZ": "fremd"}):
            self.nein(launcher.lauf("a1-autor-1", "z"), "modell_nicht_gepinnt")

    def test_eingeschraenktes_team(self):
        self.budget()
        rahmen.festlegen("mensch:gruender")
        self.ok(rahmen.verb("restrict", "A1", "Grund"))
        self.nein(launcher.lauf("a1-autor-1", "x"), "eingeschraenkt")
        self.assertEqual(self.claude.aufrufe(), [])

    def test_agentendatei_fehlt(self):
        self.budget()
        (kern.agenten_ordner() / "a1-autor-1.md").unlink()
        self.nein(launcher.lauf("a1-autor-1", "x"), "keine_agentendatei")

    def test_story_unbekannt(self):
        self.budget()
        self.nein(launcher.lauf("a1-autor-1", "x", story="S-999"), "story_unbekannt")


class Sperren(LauferTest):
    def test_gleiche_identitaet_gleicher_gegenstand_sperrt(self):
        self.budget()
        story = self.story_bereit()
        self.assertTrue(kern.sperre_nehmen("a1-autor-1", story, "anderer-lauf"))
        self.nein(launcher.lauf("a1-autor-1", "x", story=story), "gesperrt")
        self.assertEqual(self.claude.aufrufe(), [])
        self.assertEqual(len(self.sperren()), 1, "fremde Sperre bleibt")

    def test_abgelaufene_sperre_ist_frei(self):
        self.budget()
        story = self.story_bereit()
        self.assertTrue(kern.sperre_nehmen("a1-autor-1", story, "alt", minuten=-1))
        self.ok(launcher.lauf("a1-autor-1", "x", story=story))

    def test_gleicher_auftragstext_ohne_story_sperrt_auch(self):
        self.budget()
        text = "Derselbe Auftrag"
        gegenstand = launcher._gegenstand("", "", text)
        kern.sperre_nehmen("a1-autor-1", gegenstand, "r")
        self.nein(launcher.lauf("a1-autor-1", text), "gesperrt")
        self.ok(launcher.lauf("a1-autor-1", "Ein anderer Auftrag"))

    def test_sitzung_als_gegenstand(self):
        self.budget()
        kern.sperre_nehmen("a1-autor-1", "sitzung:T-1", "r")
        self.nein(launcher.lauf("a1-autor-1", "x", sitzung="T-1"), "gesperrt")
        self.ok(launcher.lauf("a1-autor-2", "x", sitzung="T-1"))

    def test_zwei_instanzen_derselben_identitaet_auf_verschiedenen_gegenstaenden(self):
        """Echt parallel: Zwei Prozesse laufen gleichzeitig, eigene Instanz, eigene Sperre, und derselbe Gegenstand wird verweigert."""
        self.budget()
        self.claude.verhalten(schlafen=1.0)
        s1, s2 = self.story_bereit(), self.story_bereit()
        umgebung = dict(os.environ)  # 0.14.0 (Baustein 2): COASE_AGENT bleibt, der Stab startet; bis 0.13.0 lief das über den Rückfall
        umgebung.pop("COASE_RUN")
        umgebung.pop("COASE_INSTANZ")
        def starten(story):  # U17c: über `kind_befehl`, mit der Füllung der Agentensandbox auch im Kind
            return subprocess.Popen(self.kind_befehl([sys.executable, "-c", (
                "import sys,json; sys.path.insert(0, sys.argv[1]); import launcher;"
                "print(json.dumps(launcher.lauf('a1-autor-1', 'x', story=sys.argv[2])))"), str(PLATTFORMEN_ORDNER), story]),
                env=umgebung, stdout=subprocess.PIPE, text=True)
        p1, p2 = starten(s1), starten(s2)
        ende = time.monotonic() + 15
        while len(self.claude.aufrufe()) < 2 and time.monotonic() < ende:
            time.sleep(0.05)
        self.assertEqual(len(self.claude.aufrufe()), 2)
        with kern.lesen() as db:
            self.assertEqual(sorted(z["gegenstand"] for z in db.execute("SELECT gegenstand FROM sperren WHERE agent = 'a1-autor-1'")), sorted([s1, s2]))
        self.nein(launcher.lauf("a1-autor-1", "x", story=s1), "gesperrt")
        a1, a2 = json.loads(p1.communicate()[0]), json.loads(p2.communicate()[0])
        self.assertEqual((a1["status"], a2["status"]), ("DECIDED", "DECIDED"))
        self.assertNotEqual(a1["daten"]["instanz"], a2["daten"]["instanz"])
        self.assertNotEqual(a1["daten"]["run"], a2["daten"]["run"])
        self.assertEqual(self.sperren(), [])
        self.assertTrue(kern.kette_pruefen()["ok"])


class ParalleleBudgets(LauferTest):
    def test_zwei_prozesse_zugleich_reservieren_zusammen_hoechstens_den_rest(self):
        self.budget(2.76)  # 3 USD, Laufdeckel 2 USD
        self.claude.verhalten(schlafen=1.0)
        # 0.14.0 (Baustein 2): Der Starter ist ausdrücklich der Stab. Bis 0.13.0 startete der Prozess ohne COASE_AGENT über den Rückfall.
        umgebung = {k: v for k, v in os.environ.items() if k not in ("COASE_RUN", "COASE_INSTANZ")}
        prozesse = [subprocess.Popen(self.kind_befehl([sys.executable, "-c", (  # U17c: mit der Füllung der Agentensandbox auch im Kind
            "import sys,json; sys.path.insert(0, sys.argv[1]); import launcher;"
            "print(json.dumps(launcher.lauf(sys.argv[2], 'x')))"), str(PLATTFORMEN_ORDNER), agent]), env=umgebung, stdout=subprocess.PIPE, text=True) for agent in ("a1-autor-1", "a1-autor-2")]
        antworten = [json.loads(p.communicate(timeout=30)[0]) for p in prozesse]
        self.assertEqual([a["status"] for a in antworten], ["DECIDED", "DECIDED"])
        self.assertEqual(sorted(a["daten"]["max_budget_usd"] for a in antworten), [1.0, 2.0])

    SECHS = ("einheit-a-po", "einheit-a-teamcoach", "einheit-a-repair", "a1-po", "a1-autor-1", "a1-autor-2")

    def sechs_zugleich(self, story=""):
        """S-1294 (k4): sechs Launcher in eigenen Prozessen. Kein Lauf endet, bevor alle sechs reserviert haben oder verweigert sind."""
        self.claude.verhalten(signal_frist=120)
        umgebung = {k: v for k, v in os.environ.items() if k not in ("COASE_RUN", "COASE_INSTANZ")}
        prozesse = [subprocess.Popen(self.kind_befehl([sys.executable, "-c", (
            "import sys,json; sys.path.insert(0, sys.argv[1]); import launcher;"
            "print(json.dumps(launcher.lauf(sys.argv[2], 'x', story=sys.argv[3])))"), str(PLATTFORMEN_ORDNER), agent, story]), env=umgebung,
            stdout=subprocess.PIPE, text=True) for agent in self.SECHS]
        try:
            ende = time.monotonic() + 90
            while len(self.claude.aufrufe()) + sum(p.poll() is not None for p in prozesse) < len(self.SECHS) and time.monotonic() < ende:
                time.sleep(0.05)
        finally:
            self.claude.signal_geben()
        antworten = [json.loads(p.communicate(timeout=60)[0]) for p in prozesse]
        self.assertEqual(self.claude.ausgeblieben(), [])
        return antworten

    def pruefen(self, antworten, grund):
        """Rest 7 USD bei Laufdeckel 2 USD: genau 2 + 2 + 2 + 1, die beiden übrigen werden verweigert."""
        deckel = sorted(a["daten"]["max_budget_usd"] for a in antworten if a["status"] == "DECIDED")
        self.assertEqual(deckel, [1.0, 2.0, 2.0, 2.0])
        self.assertLessEqual(sum(deckel), 7.0)
        verweigert = [a for a in antworten if a["status"] != "DECIDED"]
        self.assertEqual([a["grund"] for a in verweigert], [grund, grund])
        self.assertEqual(len(self.claude.aufrufe()), 4, "Verweigerte starten kein Modell")
        return verweigert

    def test_s1294_sechs_starts_topf_der_einheit(self):
        self.budget(6.44)  # 7 USD
        self.pruefen(self.sechs_zugleich(), "budget")

    def test_s1294_sechs_starts_wochenbudget(self):
        self.budget(1000)
        with self.als(None):
            self.ok(controlling.wochenbudget_setzen_mensch("gruender", "A", 7))
        self.pruefen(self.sechs_zugleich(), "wochenbudget")

    def test_s1294_sechs_starts_zielmittel(self):
        self.budget(1000)
        story = self.story_bereit()
        with kern.lesen() as db:
            ziel = db.execute("SELECT parent FROM eintraege WHERE id = (SELECT parent FROM eintraege WHERE id = ?)", (story,)).fetchone()["parent"]
        with self.als(None):
            self.ok(controlling.plan_setzen_mensch("gruender", "ziel", ziel, "betrieb", 6.44))  # 7 USD
        for antwort in self.pruefen(self.sechs_zugleich(story), "budget"):
            self.assertEqual(antwort["daten"]["ebene"], "ziel")


KIND_LAUF = ("import sys,json; sys.path.insert(0, sys.argv[1]); import launcher;"
             "print(json.dumps(launcher.lauf('a1-autor-1', sys.argv[2])))")


class U17cKind(LauferTest):
    """U17c, Befund C (ML-3068/3069, WSL coase-firma): `Sperren.test_zwei_instanzen…`, `ParalleleBudgets.test_zwei_prozesse…` und
    `Stop.test_stop_beendet…` starten `launcher.lauf` mit `python -c` in einem Kind, das die Füllung des Tests nicht hatte; unter wsl verweigerte es
    `agentensandbox_fehlt`. Hier nachgestellt unter linux und wsl auf jedem Rechner."""

    ARTEN = ("linux", "wsl")

    def kind(self, art, auftrag):
        umgebung = {k: v for k, v in os.environ.items() if k not in ("COASE_RUN", "COASE_INSTANZ")}
        fertig = subprocess.run(self.kind_befehl([sys.executable, "-c", KIND_LAUF, str(PLATTFORMEN_ORDNER), auftrag], betriebsart=art), env=umgebung,
                                capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=60)
        self.assertEqual(fertig.returncode, 0, fertig.stderr)
        return json.loads(fertig.stdout)

    def test_s1_lauf_mit_python_c_im_kind_unter_linux_und_wsl(self):
        """k1: Der Code eines `python -c` legt `kind_befehl` als Skript ab, mit denselben Argumenten; mit dem Testeintrag ist der Lauf unter linux und wsl
        DECIDED und claude startet genau einmal. Am alten Stand rot: `kind_befehl` fehlte, das Kind verweigerte `agentensandbox_fehlt`."""
        self.budget()
        for art in self.ARTEN:
            with self.subTest(art=art):
                vorher = len(self.claude.aufrufe())
                antwort = self.kind(art, f"Auftrag {art}")
                self.assertEqual(antwort["status"], "DECIDED", antwort)
                self.assertFalse(antwort["daten"]["is_error"])
                self.assertEqual(len(self.claude.aufrufe()), vorher + 1)
                self.assertIn(f"Auftrag {art}", self.claude.aufrufe()[-1]["argv"][1], "die Argumente nach dem Code kommen an")


class U17cKindOhneFuellung(U17cKind):
    """U17c, Befund C (Gegenprobe zu `U17cKind`): ohne Füllung das echte Tor, auch im Kind."""

    agentensandbox_fuellen = False

    def test_s1_lauf_mit_python_c_im_kind_unter_linux_und_wsl(self):
        """k1 (Negativtest): Ohne Testeintrag verweigert der Lauf mit `python -c` im Kind unter linux und wsl `agentensandbox_fehlt`, vor dem Budget, und
        claude startet nicht. Am alten Stand rot: `kind_befehl` fehlte."""
        self.budget()
        for art in self.ARTEN:
            with self.subTest(art=art):
                antwort = self.kind(art, "x")
                self.assertEqual((antwort["status"], antwort["grund"]), ("REFUSED", "agentensandbox_fehlt"), antwort)
                self.assertEqual(antwort["daten"]["probe"], "kein_eintrag")
        self.assertEqual(self.claude.aufrufe(), [])


def fremder_prozess(proc=Path("/proc"), uid=None):
    """U17i (k3): die kleinste PID unter `proc`, deren Zeile `Uid:` in `<proc>/<pid>/status` (real, effektiv, gespeichert, Dateisystem) `uid` (Standard
    dieser Benutzer) keinmal nennt, sonst None. Ein Prozess mit dem eigenen Benutzer in einem der vier Felder (etwa ein setuid-Programm) zählt nicht als
    fremd. Nicht lesbare, beendete oder unzerlegbare Einträge fehlen; ohne `proc` None."""
    eigen = str(os.getuid() if uid is None else uid)
    try:
        pids = sorted(int(name) for name in os.listdir(proc) if name.isdigit())
    except OSError:
        return None
    for pid in pids:
        try:
            zeilen = (Path(proc) / str(pid) / "status").read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            continue
        felder = next((z.split()[1:] for z in zeilen if z.startswith("Uid:")), [])
        if len(felder) == 4 and all(f.isdigit() for f in felder) and eigen not in felder:
            return pid
    return None


class U17iFremderProzess(unittest.TestCase):
    """U17i (k3): die Suche nach einem Prozess eines anderen Benutzers für den Linux-Zweig von
    `Stop.test_prozess_eines_anderen_benutzers_gilt_als_wiederverwendet`, an einem falschen /proc-Baum, also auf jeder Plattform."""

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.proc = Path(temp.name) / "proc"
        self.proc.mkdir()

    def prozess(self, pid, uid_zeile):
        ordner = self.proc / str(pid)
        ordner.mkdir()
        if uid_zeile is not None:
            (ordner / "status").write_text(f"Name:\tx\nState:\tS (sleeping)\n{uid_zeile}\nGid:\t0\t0\t0\t0\n", encoding="utf-8")

    def test_s3_fremder_prozess_aus_proc_status(self):
        """Am alten Stand rot: `fremder_prozess` fehlte, der Test lief unter Linux nicht. Die UID kommt aus der Zeile `Uid:` von /proc/<pid>/status; die
        kleinste PID mit fremdem Benutzer in allen vier Feldern."""
        self.prozess(7, "Uid:\t1000\t1000\t1000\t1000")
        self.prozess(3, "Uid:\t0\t0\t0\t0")
        self.prozess(2, None)  # ohne status: beendet oder nicht lesbar
        (self.proc / "self").mkdir()
        self.assertEqual(fremder_prozess(self.proc, uid=1000), 3)
        self.assertEqual(fremder_prozess(self.proc, uid=0), 7)

    def test_s3_negativ_ohne_fremden_prozess_none(self):
        """Am alten Stand rot: `fremder_prozess` fehlte. Nur eigene Prozesse (wie im PID-Namensraum einer bwrap-Hülle), ein setuid-Programm mit dem eigenen
        Benutzer in einem Feld, eine unzerlegbare Zeile oder kein /proc: None."""
        self.prozess(1, "Uid:\t1000\t1000\t1000\t1000")
        self.prozess(4, "Uid:\t1000\t0\t0\t0")
        self.prozess(5, "Uid:\tx\t0\t0\t0")
        self.prozess(6, "Uid:\t0\t0")
        self.assertIsNone(fremder_prozess(self.proc, uid=1000))
        self.assertIsNone(fremder_prozess(self.proc / "fehlt", uid=1000))


class Stop(LauferTest):
    def _lauf_starten(self, betriebsart=None):
        umgebung = dict(os.environ)
        for name in ("COASE_RUN", "COASE_INSTANZ"):  # 0.14.0 (Baustein 2): COASE_AGENT bleibt, der Stab startet; es gibt keinen Rückfall mehr
            umgebung.pop(name)
        return subprocess.Popen(self.kind_befehl([sys.executable, "-c", (  # U17c: mit der Füllung der Agentensandbox auch im Kind
            "import sys,json; sys.path.insert(0, sys.argv[1]); import launcher;"
            "print(json.dumps(launcher.lauf('a1-autor-1', 'x')))"), str(PLATTFORMEN_ORDNER)], betriebsart=betriebsart), env=umgebung, stdout=subprocess.PIPE,
            text=True)

    def _warten_auf_lauf(self):
        ende = time.monotonic() + 15
        while time.monotonic() < ende and not (self.claude.aufrufe() and any(a.get("kind_pid") for a in launcher.aktive_laeufe())):
            time.sleep(0.05)
        self.assertTrue(self.claude.aufrufe())

    def test_stop_beendet_laufenden_prozess_bucht_und_loest(self):
        self.budget()
        self.claude.verhalten(schlafen=60)
        prozess = self._lauf_starten()
        self._warten_auf_lauf()
        kind = self.claude.aufrufe()[0]["pid"]
        antwort = self.ok(launcher.stoppen())
        self.assertEqual(len(antwort["beendet"]), 1)
        self.assertEqual(antwort["noch_aktiv"], [])
        self.assertTrue(kern.stop_aktiv())
        ergebnis = json.loads(prozess.communicate(timeout=20)[0])
        self.assertEqual(ergebnis["status"], "DECIDED")
        self.assertTrue(ergebnis["daten"]["is_error"])
        self.assertIsNone(launcher.prozess_start(kind), "Prozess läuft nicht mehr")
        self.assertEqual(ergebnis["daten"]["kosten_usd"], 2.0, "abgebrochen: Der Deckel wird gebucht, die Kosten sind unbekannt")
        self.assertEqual(self.sperren(), [])
        self.assertEqual(launcher.aktive_laeufe(), [])
        self.assertIsNotNone(self.letzter("launcher.stoppen"))
        self.nein(launcher.lauf("a1-autor-2", "neu"), "stop")

    def test_stop_ohne_firma_wird_verweigert(self):
        with mock.patch.dict(os.environ):
            del os.environ["COASE_HOME"]
            self.nein(launcher.stoppen(), "kein_coase_home")

    def test_start_nur_mensch(self):
        self.ok(launcher.stoppen())
        self.nein(launcher.oeffnen("gruender"), "nur_mensch_im_eigenen_terminal")
        self.assertTrue(kern.stop_aktiv())
        with self.als(None):
            self.nein(launcher.oeffnen("niemand"), "kein_mensch")
            self.ok(launcher.oeffnen("sparring"))
        self.assertFalse(kern.stop_aktiv())
        self.assertEqual(self.letzter("launcher.oeffnen")["agent"], "mensch:sparring")

    def test_verwaister_lauf_wird_abgeraeumt_und_mit_deckel_gebucht(self):
        self.budget()
        kern.sperre_nehmen("a1-autor-1", "g", "L-77")
        tot = subprocess.Popen([sys.executable, "-c", "pass"])
        tot.wait()
        eintrag = {"run": "L-77", "agent": "a1-autor-1", "instanz": "I-77", "modell": "claude-haiku-5-5", "gegenstand": "g", "story": "", "kette": "", "topf": "betrieb", "einheit": "A",
                   "org_version": "0.3.0", "start": kern.jetzt_iso(), "launcher_pid": tot.pid, "launcher_start": "alt", "max_usd": 1.5}
        kern.json_schreiben(kern.laufzeit() / "laeufe" / "L-77" / "prozess.json", eintrag)
        self.assertEqual(launcher.aufraeumen(), ["L-77"])
        self.assertEqual(launcher.aktive_laeufe(), [])
        self.assertEqual(self.sperren(), [])
        self.assertEqual(self.buchungen()[0]["kosten_usd"], 1.5)
        self.assertIsNotNone(self.letzter("launcher.lauf_verwaist"))
        self.assertEqual(launcher.aufraeumen(), [])

    def test_wiederverwendete_pid_gilt_nicht_als_lebend(self):
        eintrag = {"launcher_pid": os.getpid(), "launcher_start": "ein anderer Zeitpunkt"}
        self.assertFalse(launcher._launcher_lebt(eintrag))
        eintrag["launcher_start"] = launcher.prozess_start(os.getpid())
        self.assertTrue(launcher._launcher_lebt(eintrag))

    @unittest.skipUnless(sys.platform == "darwin" or sys.platform.startswith("linux"), "Startzeit ohne ps nur auf macOS und Linux")
    def test_startzeit_ohne_ps(self):
        """Eintrag 052 (Gruender: „Behebung von ps noch in 0.11.0 einbauen“): Unter Seatbelt startet kein setuid-Programm. Die Startzeit kommt ohne `ps`."""
        def kein_ps(befehl, *args, **kwargs):
            if befehl and befehl[0] == "ps":
                raise PermissionError(1, "Operation not permitted", "ps")
            return echt(befehl, *args, **kwargs)
        echt = subprocess.run
        with mock.patch.object(launcher.subprocess, "run", side_effect=kein_ps):
            start = launcher.prozess_start(os.getpid())
            self.assertRegex(start, r"^(bsd:\d+\.\d{6}|proc:\d+)$")
            self.assertEqual(launcher.prozess_start(os.getpid()), start, "dieselbe Startzeit bei jedem Aufruf")
            beendet = subprocess.Popen([sys.executable, "-c", "pass"])
            beendet.wait()
            self.assertIsNone(launcher.prozess_start(beendet.pid), "ein beendeter Prozess läuft nicht")
            self.assertTrue(launcher.start_gleich(os.getpid(), start))
            self.assertFalse(launcher.start_gleich(os.getpid(), start + "1"))
            self.assertFalse(launcher.start_gleich(os.getpid(), ""))

    @unittest.skipUnless(sys.platform == "darwin" or sys.platform.startswith("linux"), "Startzeit ohne ps nur auf macOS und Linux")
    def test_eintrag_von_vor_0110_im_format_von_ps(self):
        """Ein Lauf, der über das Update läuft, trägt die Startzeit im Format von `ps -o lstart=`. Er bleibt für Kill-Switch und Sperren erkennbar."""
        umgerechnet = launcher._als_lstart(launcher.prozess_start(os.getpid()))
        self.assertRegex(umgerechnet, r"^[A-Z][a-z]{2} [A-Z][a-z]{2} [ 1-3][0-9] [0-2][0-9]:[0-5][0-9]:[0-6][0-9] [0-9]{4}$")
        alte_tz = os.environ.get("TZ")
        try:  # festes Paar, auch in der Sandbox des Prüflaufs, wo `ps` nicht startet
            os.environ["TZ"] = "UTC"
            time.tzset()
            self.assertEqual(launcher._als_lstart("bsd:1793491200.000000"), "Sun Nov  1 00:00:00 2026")
        finally:
            os.environ.pop("TZ") if alte_tz is None else os.environ.__setitem__("TZ", alte_tz)
            time.tzset()
        try:
            alt = subprocess.run(["ps", "-o", "lstart=", "-p", str(os.getpid())], capture_output=True, text=True, env={**os.environ, "LC_ALL": "C"}).stdout.strip()
            self.assertEqual(umgerechnet, alt, "dasselbe Format wie `ps -o lstart=`")
        except OSError:
            alt = umgerechnet  # In der Sandbox des Prüflaufs startet `ps` nicht; das feste Paar oben gilt dort. Kein Übersprung: Er zählte vor der Zustimmung als rot.
        self.assertTrue(launcher._launcher_lebt({"launcher_pid": os.getpid(), "launcher_start": alt}))
        self.assertFalse(launcher._launcher_lebt({"launcher_pid": os.getpid(), "launcher_start": "Thu Jan  1 00:00:00 1970"}))

    @unittest.skipUnless(sys.platform == "darwin" or sys.platform.startswith("linux"), "Prozess eines anderen Benutzers nur unter macOS und Linux")
    def test_prozess_eines_anderen_benutzers_gilt_als_wiederverwendet(self):
        """U17i (k3): unter Linux nicht mehr übersprungen. macOS unverändert über launchd (PID 1). Linux: ein Prozess, dessen Zeile `Uid:` in
        /proc/<pid>/status keinmal diesen Benutzer nennt (`fremder_prozess`), gilt für `launcher.prozess_start` als nicht laufend (`_start_linux`, U4a). Im
        eigenen PID-Namensraum (bwrap-Hülle eines Prüflaufs) gibt es keinen fremden Prozess; darum läuft dazu immer derselbe Weg mit echtem /proc an einem
        eigenen Kind, dessen Eigentümer die Naht `_proc_eigentuemer` als fremd meldet."""
        if sys.platform == "darwin":
            self.assertIsNone(launcher.prozess_start(1), "launchd gehört root; ein Lauf der Firma ist das nie")
            return
        self.assertIsNotNone(launcher.prozess_start(os.getpid()), "Gegenprobe: der eigene Prozess läuft")
        fremd = fremder_prozess()
        if fremd is not None:
            self.assertIsNone(launcher.prozess_start(fremd), f"PID {fremd} gehört einem anderen Benutzer; ein Lauf der Firma ist das nie")
        kind = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"], stdin=subprocess.DEVNULL)
        self.addCleanup(kind.wait)
        self.addCleanup(kind.kill)
        self.assertIsNotNone(launcher.prozess_start(kind.pid), "Gegenprobe: das eigene Kind läuft")
        with mock.patch.object(launcher, "_proc_eigentuemer", return_value=os.getuid() + 1) as eigentuemer:
            self.assertIsNone(launcher.prozess_start(kind.pid), "gehört /proc/<pid> einem anderen Benutzer, ist die PID wiederverwendet")
        eigentuemer.assert_called_once_with(kind.pid)

    @unittest.skipUnless(sys.platform == "darwin" or sys.platform.startswith("linux"), "Startzeit ohne ps nur auf macOS und Linux")
    def test_zombie_laeuft_noch_bis_er_abgeholt_ist(self):
        """Wie früher `ps` sieht die Abfrage einen Zombie; sonst eskalierte der Kill-Switch nicht mehr zu SIGKILL für die Gruppe."""
        kind = subprocess.Popen([sys.executable, "-c", "pass"])
        start = launcher.prozess_start(kind.pid)
        self.assertIsNotNone(start)
        frist = time.monotonic() + 10
        while time.monotonic() < frist and kind.poll() is None:
            time.sleep(0.01)
        # poll() holt ab; vorher kurz als Zombie prüfen geht nur ohne poll: darum ein zweites Kind, das nicht abgeholt wird
        zombie = subprocess.Popen([sys.executable, "-c", "pass"])
        zombie_start = launcher.prozess_start(zombie.pid)
        if hasattr(os, "waitid") and hasattr(os, "WNOWAIT"):
            os.waitid(os.P_PID, zombie.pid, os.WEXITED | os.WNOWAIT)  # wartet auf das Ende, ohne abzuholen: sicher ein Zombie
        else:
            time.sleep(0.5)
        self.assertEqual(launcher.prozess_start(zombie.pid), zombie_start, "ein Zombie läuft für den Kill-Switch noch")
        zombie.wait()
        self.assertIsNone(launcher.prozess_start(zombie.pid))

    def test_linux_weg_mit_attrappen(self):
        """Der Weg über /proc läuft hier nicht (kein Linux); mit Attrappen auf jeder Plattform: Name mit Klammern und Leerzeichen, alter Eintrag mit ±1 s,
        genaues Feld zählt allein."""
        class Attrappe:
            def __init__(self, pfad):
                self.pfad = str(pfad)

            def read_text(self, **_):
                if self.pfad == "/proc/stat":
                    return "cpu 1\nbtime 1794400000\n"
                if self.pfad == "/proc/4242/stat":
                    return "4242 (a) b (c) S " + " ".join(["1"] * 18) + " 12345 " + " ".join(["9"] * 30)
                raise FileNotFoundError(self.pfad)

            def exists(self):
                return True
        basis = 1794400000 + 12345 // 100
        alt = lambda versatz: time.strftime(launcher.LSTART, time.localtime(basis + versatz))
        with mock.patch.object(launcher, "Path", Attrappe), mock.patch.object(launcher.os, "sysconf", return_value=100), \
                mock.patch.object(launcher.sys, "platform", "linux"), mock.patch.object(launcher, "_proc_eigentuemer", return_value=os.getuid()):
            self.assertEqual(launcher.prozess_start(4242), "proc:12345")
            self.assertIsNone(launcher.prozess_start(4243))
            self.assertEqual(launcher.startzeit(4242), (alt(0), "proc:12345"))
            self.assertEqual([launcher.start_gleich(4242, alt(v)) for v in (-2, -1, 0, 1, 2)], [False, True, True, True, False])
            self.assertTrue(launcher.start_gleich(4242, alt(5), "proc:12345"), "mit genauem Feld zählt nur dieses")
            self.assertFalse(launcher.start_gleich(4242, alt(0), "proc:12346"))

    def test_neuer_eintrag_lesbar_fuer_alten_code(self):
        """Ein Takt mit dem Code von vor 0.11.0 läuft über das Update weiter und vergleicht `launcher_start` mit `ps`. Das Feld bleibt im alten Format,
        verglichen wird neu mit `launcher_start_genau`."""
        alt, genau = launcher.startzeit(os.getpid())
        self.assertEqual(genau, launcher.prozess_start(os.getpid()))
        if genau.startswith(("bsd:", "proc:")):
            self.assertEqual(alt, launcher._als_lstart(genau))
        self.assertTrue(launcher._launcher_lebt({"launcher_pid": os.getpid(), "launcher_start": alt, "launcher_start_genau": genau}))
        self.assertFalse(launcher._launcher_lebt({"launcher_pid": os.getpid(), "launcher_start": alt, "launcher_start_genau": genau + "1"}),
                         "mit genauem Feld zählt nur dieses")


# U4a (Umzug WSL): Inhalt von /proc/<pid>/stat wie in `test_linux_weg_mit_attrappen`, Feld 22 = 12345.
STAT_4242 = "4242 (a) b (c) S " + " ".join(["1"] * 18) + " {start} " + " ".join(["9"] * 30)
BOOT_A = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
BOOT_B = "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb"


class Linux(LauferTest):
    """U4a (Umzug WSL): Prozessidentität unter Linux fail-closed (Eigentümer, Fehlerarten) und Boot-ID in `prozess.json`. Läuft dank Attrappen und Nähten auf
    jeder Plattform; der Fall mit echtem /proc kommt mit U3b (OFFEN umzug-u4-linux)."""

    def setUp(self):
        super().setUp()
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.boot_ordner = Path(temp.name)

    def boot_datei(self, inhalt, name="boot_id"):
        """Eine Boot-ID-Datei wie die echte, also mit Zeilenumbruch am Ende, wenn `inhalt` ihn trägt. `inhalt=None`: Pfad ohne Datei."""
        pfad = self.boot_ordner / name
        if inhalt is not None:
            pfad.write_text(inhalt, encoding="ascii")
        return str(pfad)

    def betriebsart(self, art):
        return mock.patch.object(kern, "betriebsart", return_value=art)

    def boot(self, pfad):
        return mock.patch.object(launcher, "BOOT_ID", pfad)

    @staticmethod
    def attrappe(stat=STAT_4242.format(start=12345), fehler=None):
        """Ersatz für `launcher.Path` wie in `test_linux_weg_mit_attrappen`, zählt die Lesevorgänge. `fehler`: wirft das Lesen von /proc/4242/stat."""
        gelesen = []

        class Attrappe:
            def __init__(self, pfad):
                self.pfad = str(pfad)

            def read_text(self, **_):
                gelesen.append(self.pfad)
                if self.pfad == "/proc/4242/stat":
                    if fehler is not None:
                        raise fehler
                    return stat
                raise FileNotFoundError(self.pfad)

            def exists(self):
                return True
        return Attrappe, gelesen

    def kind_starten(self):
        kind = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"], start_new_session=True)
        self.addCleanup(kind.wait)
        self.addCleanup(kind.kill)
        return kind

    def eintrag(self, run, kind, boot, sperre=True):
        """Eintrag nach dem Muster von `test_verwaister_lauf_wird_abgeraeumt_und_mit_deckel_gebucht`, mit lebendem Launcher (dieser Prozess) und Kind."""
        if sperre:
            self.assertTrue(kern.sperre_nehmen("a1-autor-1", "g", run))
        l_alt, l_genau = launcher.startzeit(os.getpid())
        k_alt, k_genau = launcher.startzeit(kind.pid)
        daten = {"run": run, "agent": "a1-autor-1", "instanz": "I-" + run[2:], "modell": "claude-haiku-5-5", "gegenstand": "g", "story": "", "kette": "",
                 "topf": "betrieb", "einheit": "A", "org_version": "0.3.0", "start": kern.jetzt_iso(), "launcher_pid": os.getpid(), "launcher_start": l_alt,
                 "launcher_start_genau": l_genau, "kind_pid": kind.pid, "kind_start": k_alt, "kind_start_genau": k_genau, "max_usd": 1.5,
                 **({"boot_id": boot} if boot is not None else {})}
        kern.json_schreiben(self.prozess_datei(run), daten)
        return daten

    @staticmethod
    def prozess_datei(run):
        return kern.laufzeit() / "laeufe" / run / "prozess.json"

    def test_u4a_fremder_eigentuemer_gilt_als_wiederverwendet(self):
        """k1: Gehört /proc/<pid> einem anderen Benutzer, ist die PID wiederverwendet: None, und `stat` wird gar nicht gelesen. Nicht mit PID 1: in bwrap gehört
        sie dem eigenen Benutzer. Am alten Stand gab es keine Eigentümerprüfung, das Ergebnis war proc:12345."""
        attrappe, gelesen = self.attrappe()
        with mock.patch.object(launcher, "Path", attrappe), mock.patch.object(launcher.sys, "platform", "linux"):
            with mock.patch.object(launcher, "_proc_eigentuemer", return_value=os.getuid() + 1):
                self.assertIsNone(launcher._start_linux(4242))
                self.assertNotIn("/proc/4242/stat", gelesen)
                self.assertIsNone(launcher.prozess_start(4242))
                self.assertNotIn("/proc/4242/stat", gelesen)
            with mock.patch.object(launcher, "_proc_eigentuemer", return_value=os.getuid()):
                self.assertEqual(launcher._start_linux(4242), "proc:12345")
                self.assertEqual(launcher.prozess_start(4242), "proc:12345")
            self.assertEqual(gelesen.count("/proc/4242/stat"), 2)

    def test_u4a_eacces_bricht_ab(self):
        """k2: Jeder andere Fehler als „gibt es nicht“ bricht ab wie auf dem Mac, auch ein nicht zerlegbarer Inhalt. Am alten Stand: None (fail-open)."""
        eigen = mock.patch.object(launcher, "_proc_eigentuemer", return_value=os.getuid())
        with self.subTest("a: Eigentümer nicht lesbar"):
            attrappe, _ = self.attrappe()
            with mock.patch.object(launcher, "Path", attrappe), \
                    mock.patch.object(launcher, "_proc_eigentuemer", side_effect=PermissionError(errno.EACCES, "verboten", "/proc/4242")):
                with self.assertRaises(PermissionError) as fall:
                    launcher._start_linux(4242)
                self.assertEqual(fall.exception.errno, errno.EACCES)
        with self.subTest("b: stat nicht lesbar (hidepid)"):
            attrappe, _ = self.attrappe(fehler=PermissionError(errno.EACCES, "verboten", "/proc/4242/stat"))
            with mock.patch.object(launcher, "Path", attrappe), eigen:
                with self.assertRaises(PermissionError) as fall:
                    launcher._start_linux(4242)
                self.assertEqual(fall.exception.errno, errno.EACCES)
                with mock.patch.object(launcher.sys, "platform", "linux"), self.assertRaises(PermissionError):
                    launcher._kind_lebt({"kind_pid": 4242, "kind_start": "alt", "kind_start_genau": "proc:12345"})
        with self.subTest("c: EIO"):
            attrappe, _ = self.attrappe(fehler=OSError(errno.EIO, "Ein-/Ausgabefehler", "/proc/4242/stat"))
            with mock.patch.object(launcher, "Path", attrappe), eigen:
                with self.assertRaises(PermissionError) as fall:
                    launcher._start_linux(4242)
                self.assertEqual(fall.exception.errno, errno.EIO)
        with self.subTest("d1: zu wenige Felder"):
            attrappe, _ = self.attrappe(stat="4242 (a) S 1 2")
            with mock.patch.object(launcher, "Path", attrappe), eigen, self.assertRaises(PermissionError):
                launcher._start_linux(4242)
        with self.subTest("d2: Feld 22 keine Ziffernfolge"):
            attrappe, _ = self.attrappe(stat=STAT_4242.format(start="x"))
            with mock.patch.object(launcher, "Path", attrappe), eigen, self.assertRaises(PermissionError):
                launcher._start_linux(4242)

    def test_u4a_enoent_ist_none(self):
        """k3: Nur „gibt es nicht“ ergibt None, nach Typ oder errno, auch ohne errno (so wirft die alte Attrappe). Am alten Stand gab es die Naht
        `_proc_eigentuemer` nicht (AttributeError beim Patch)."""
        eigen = mock.patch.object(launcher, "_proc_eigentuemer", return_value=os.getuid())
        for name, fehler in (("a", FileNotFoundError(errno.ENOENT, "fehlt", "/proc/4242")), ("b", ProcessLookupError(errno.ESRCH, "kein Prozess")),
                             ("c", FileNotFoundError("/proc/4242"))):
            with self.subTest(f"{name}: Eigentümer"):
                attrappe, gelesen = self.attrappe()
                with mock.patch.object(launcher, "Path", attrappe), mock.patch.object(launcher, "_proc_eigentuemer", side_effect=fehler):
                    self.assertIsNone(launcher._start_linux(4242))
                self.assertEqual(gelesen, [])
        for name, fehler in (("d", FileNotFoundError(errno.ENOENT, "fehlt", "/proc/4242/stat")), ("e", ProcessLookupError(errno.ESRCH, "kein Prozess")),
                             ("f", FileNotFoundError("/proc/4242/stat"))):
            with self.subTest(f"{name}: stat"):
                attrappe, _ = self.attrappe(fehler=fehler)
                with mock.patch.object(launcher, "Path", attrappe), eigen:
                    self.assertIsNone(launcher._start_linux(4242))
        self.assertIsNone(FileNotFoundError("/proc/4242").errno, "der Fall ohne errno ist wirklich einer")

    def test_u4a_andere_boot_id_beendet_nichts(self):
        """k4: PID und Startzeit passen, aber der Systemstart ist ein anderer. Weder Is-alive noch `_kind_beenden`, `aufraeumen` oder der Kill-Switch treffen
        das Kind; der Eintrag gilt als verwaist und wird abgeräumt. Am alten Stand war das Feld unbekannt, das Kind galt als lebend und wurde beendet."""
        self.budget()
        kind = self.kind_starten()
        with self.betriebsart("wsl"), self.boot(self.boot_datei(BOOT_B + "\n")):
            daten = self.eintrag("L-81", kind, BOOT_B)
            self.assertTrue(launcher._launcher_lebt(daten))
            self.assertTrue(launcher._kind_lebt(daten))
            self.assertEqual([l["run"] for l in is_alive.lebende_laeufe("")], ["L-81"])
            self.assertEqual(launcher.aufraeumen(), [])
            self.assertTrue(self.prozess_datei("L-81").exists())
            daten = {**daten, "boot_id": BOOT_A}
            kern.json_schreiben(self.prozess_datei("L-81"), daten)

            self.assertEqual(is_alive.lebende_laeufe(""), [])
            launcher._kind_beenden(daten, hart=True)
            self.assertIsNone(kind.poll())
            self.assertEqual(launcher.aufraeumen(), ["L-81"])
            self.assertFalse(self.prozess_datei("L-81").exists())
            self.assertIsNotNone(self.letzter("launcher.lauf_verwaist"))
            self.assertEqual(self.sperren(), [])
            self.assertIsNone(kind.poll())

            self.eintrag("L-82", kind, BOOT_A)
            self.ok(launcher.stoppen(frist_s=1))
            self.assertIsNone(kind.poll(), "der Kill-Switch trifft keinen Prozess eines anderen Systemstarts")
            self.assertEqual(launcher.aktive_laeufe(), [])

    def test_u4a_boot_id_unlesbar_bricht_ab(self):
        """k5: Ist die Boot-ID nicht lesbar, bricht jeder Leser eines Eintrags mit Feld ab, statt „tot“ (abräumen) oder „lebt“ (beenden) zu raten. Nichts wird
        beendet, gebucht oder entsperrt; der Kill-Switch setzt STOP und meldet REFUSED. Am alten Stand gab es keine Boot-ID, alles lief ohne Fehler."""
        self.budget()
        kind = self.kind_starten()
        with self.betriebsart("wsl"):
            self.eintrag("L-85", kind, BOOT_A)
            buchungen = self.buchungen()
            for name, pfad in (("a", self.boot_datei(None, "fehlt")), ("b", self.boot_datei("keine-uuid\n", "falsch")), ("c", self.boot_datei("", "leer"))):
                with self.subTest(name), self.boot(pfad):
                    with self.assertRaises(PermissionError):
                        launcher.boot_id()
                    with self.assertRaises(PermissionError):
                        launcher.aufraeumen()
                    self.assertTrue(self.prozess_datei("L-85").exists())
                    self.assertEqual(self.buchungen(), buchungen)
                    self.assertIsNone(self.letzter("launcher.lauf_verwaist"))
                    self.assertEqual(len(self.sperren()), 1)
                    with self.assertRaises(PermissionError):
                        is_alive.lebende_laeufe("")
                    with self.assertRaises(PermissionError):
                        lastschreiber.agentenlaeufe()
                    if name == "c":
                        self.nein(launcher.stoppen(frist_s=1), "interner_fehler:PermissionError")
                        self.assertTrue(kern.stop_aktiv())
                        self.assertIsNone(kind.poll())
                        self.assertTrue(self.prozess_datei("L-85").exists())

    def test_u4a_betriebsart_unbekannt_geht_durch(self):
        """k5b: Auf einer unbekannten Plattform geht die Weigerung aus `kern.betriebsart` weiter und wird nicht zu `boot_id_unlesbar`. Am alten Stand gab es
        `launcher.boot_id` nicht."""
        self.budget()
        with mock.patch.object(kern, "betriebsart", side_effect=kern.Verweigert("betriebsart_unbekannt")):
            with self.assertRaises(kern.Verweigert) as fall:
                launcher.boot_id()
            self.assertEqual(fall.exception.grund, "betriebsart_unbekannt")
            self.nein(launcher.lauf("a1-autor-1", "x"), "betriebsart_unbekannt")
        self.assertEqual(self.claude.aufrufe(), [])
        self.assertEqual(list((kern.laufzeit() / "laeufe").glob("*/prozess.json")) if (kern.laufzeit() / "laeufe").exists() else [], [])

    def _prozess_schreibvorgaenge(self):
        """Spion auf `kern.json_schreiben`: jede geschriebene prozess.json als Kopie zum Zeitpunkt des Schreibens (der Launcher schreibt zweimal dasselbe dict)."""
        echt = kern.json_schreiben
        geschrieben = []

        def spion(pfad, daten, *args, **kwargs):
            if Path(pfad).name == "prozess.json":
                geschrieben.append(json.loads(json.dumps(daten)))
            return echt(pfad, daten, *args, **kwargs)
        return mock.patch.object(launcher.kern, "json_schreiben", side_effect=spion), geschrieben

    def test_u4a_lauf_schreibt_boot_id(self):
        """k6: Unter WSL trägt prozess.json bei beiden Schreibvorgängen (Reservierung, Start des Kindes) die Boot-ID ohne Zeilenumbruch, auf dem Mac keinen neuen
        Schlüssel, ohne die Datei zu lesen. Am alten Stand fehlte das Feld."""
        self.budget()
        spion, geschrieben = self._prozess_schreibvorgaenge()
        with self.betriebsart("wsl"), self.boot(self.boot_datei(BOOT_B + "\n")), spion:
            self.ok(launcher.lauf("a1-autor-1", "x"))
        self.assertEqual(len(geschrieben), 2)
        self.assertEqual([e.get("boot_id") for e in geschrieben], [BOOT_B, BOOT_B])
        self.assertIn("kind_pid", geschrieben[1])
        spion, geschrieben = self._prozess_schreibvorgaenge()
        with self.betriebsart("macos"), self.boot(self.boot_datei(None, "fehlt")), spion:
            self.ok(launcher.lauf("a1-autor-1", "y"))
        self.assertEqual(len(geschrieben), 2)
        self.assertEqual([e for e in geschrieben if "boot_id" in e], [])

    def test_u4a_boot_id_unlesbar_kein_lauf(self):
        """k6: Ohne lesbare Boot-ID unter WSL entsteht kein Lauf: keine Kennung, kein Nachweis, keine Sperre, kein claude. Am alten Stand lief er ohne Feld."""
        self.budget()
        with self.betriebsart("wsl"), self.boot(self.boot_datei(None, "fehlt")):
            self.nein(launcher.lauf("a1-autor-1", "x"), "boot_id_unlesbar")
        self.assertEqual(self.claude.aufrufe(), [])
        self.assertIsNone(self.letzter("launcher.lauf_angenommen"))
        self.assertEqual(self.sperren(), [])
        self.assertEqual(launcher.aktive_laeufe(), [])
        laeufe = kern.laufzeit() / "laeufe"
        self.assertEqual(list(laeufe.glob("*/prozess.json")) if laeufe.exists() else [], [])

    def test_u4a_mac_unveraendert(self):
        """k7: Auf dem Mac wird für einen Eintrag ohne Feld nie eine Boot-ID gefragt, das Ergebnis bleibt gleich. `boot_id()` liest dort nichts und ist None,
        unter Windows ebenso, ohne `kern.betriebsart` zu fragen. Ein Eintrag mit Feld gilt auf dem Mac als tot. Am alten Stand gab es `boot_id` nicht."""
        kind = self.kind_starten()
        with self.betriebsart("macos"), self.boot(self.boot_datei(None, "fehlt")):
            daten = self.eintrag("L-87", kind, None)
            vorher = (launcher._launcher_lebt(daten), launcher._kind_lebt(daten), launcher.aufraeumen(), [l["run"] for l in is_alive.lebende_laeufe("")])
            self.assertEqual(vorher, (True, True, [], ["L-87"]))
            with mock.patch.object(launcher, "boot_id", side_effect=AssertionError("nicht rufen")) as gerufen:
                nachher = (launcher._launcher_lebt(daten), launcher._kind_lebt(daten), launcher.aufraeumen(), [l["run"] for l in is_alive.lebende_laeufe("")])
            self.assertEqual(nachher, vorher)
            self.assertEqual(gerufen.call_count, 0)
            self.assertIsNone(launcher.boot_id())
            self.assertFalse(launcher._launcher_lebt({**daten, "boot_id": BOOT_A}))
            self.assertFalse(launcher._kind_lebt({**daten, "boot_id": BOOT_A}))
        with mock.patch.object(kern, "betriebsart", side_effect=AssertionError("nicht rufen")) as art, mock.patch.object(launcher.os, "name", "nt"):
            ergebnis = launcher.boot_id()
        self.assertIsNone(ergebnis)
        self.assertEqual(art.call_count, 0)

    def test_u4a_eintrag_ohne_boot_id_wie_bisher(self):
        """k9: Ein Eintrag ohne Feld gilt wie bisher nur über die Startzeit (Abweichung vom Gutachten, Festlegung des Architekten; Restlücke U4b, OFFEN
        `umzug-u4b`), ohne dass die Boot-ID gelesen wird. Mit Feld lebt er nur bei passender Boot-ID und passender Startzeit. Am alten Stand gab es
        `launcher.boot_id` nicht."""
        alt, genau = launcher.startzeit(os.getpid())
        ohne = {"launcher_pid": os.getpid(), "launcher_start": alt, "launcher_start_genau": genau}
        with self.betriebsart("wsl"), self.boot(self.boot_datei(BOOT_B + "\n")):
            with mock.patch.object(launcher, "boot_id", wraps=launcher.boot_id) as spion:
                self.assertTrue(launcher._launcher_lebt(ohne))
                self.assertFalse(launcher._launcher_lebt({**ohne, "launcher_start_genau": genau + "1"}))
            self.assertEqual(spion.call_count, 0)
            mit = {**ohne, "boot_id": BOOT_B}
            self.assertTrue(launcher._launcher_lebt(mit))
            self.assertFalse(launcher._launcher_lebt({**mit, "launcher_start_genau": genau + "1"}))
            kind = {"kind_pid": os.getpid(), "kind_start": alt, "kind_start_genau": genau, "boot_id": BOOT_B}
            self.assertTrue(launcher._kind_lebt(kind))
            self.assertFalse(launcher._kind_lebt({**kind, "kind_start_genau": genau + "1"}))
            self.assertFalse(launcher._kind_lebt({**kind, "boot_id": BOOT_A}))


class Interaktiv(LauferTest):
    def test_interaktiv_startet_mit_identitaet_ohne_run(self):
        self.claude.verhalten(ausgabe="")
        with self.als(None), mock.patch.dict(os.environ, {"ANTHROPIC_API_KEY": "x"}):
            self.ok(launcher.interaktiv("unternehmensarchitekt"))
        aufruf = self.claude.aufrufe()[0]
        self.assertEqual(aufruf["argv"][:3], ["--agent", "unternehmensarchitekt", "--session-id"])  # Eintrag 040: feste Kennung für die Buchung
        import statuszeile
        self.assertRegex(aufruf["argv"][3], statuszeile.UUID)
        self.assertEqual(aufruf["umgebung"]["COASE_AGENT"], "unternehmensarchitekt")
        self.assertNotIn("COASE_RUN", aufruf["umgebung"])
        self.assertNotIn("ANTHROPIC_API_KEY", aufruf["umgebung"])

    def test_sitzung_aus_der_statuszeile_gebucht(self):
        """Eintrag 040 (ziel2-8): Das Gespräch zum Ziel Z-2 kostete 5,06 USD und stand in keinem Budget."""
        import io
        import json
        import statuszeile
        sitzung = "0b8f4c3e-1d2a-4b5c-9e6f-7a8b9c0d1e2f"
        daten = {"session_id": sitzung, "model": {"id": "claude-opus-5-6"}, "cost": {"total_cost_usd": 1.25, "total_duration_ms": 60000}}
        ausgabe = io.StringIO()
        with mock.patch.dict(os.environ, {"COASE_AGENT": "stabs-agent"}):
            self.assertEqual(statuszeile.main(io.StringIO(json.dumps(daten)), ausgabe), 0)
        self.assertIn("1.25 USD", ausgabe.getvalue())
        self.assertEqual(statuszeile.main(io.StringIO("kein json"), io.StringIO()), 0)
        self.assertIsNone(statuszeile.ablegen({"session_id": "../x", "cost": {"total_cost_usd": 1}}))
        self.assertIsNone(statuszeile.ablegen({"session_id": sitzung, "cost": {"total_cost_usd": -1}}))
        self.assertIsNone(statuszeile.ablegen({"session_id": sitzung, "cost": {"total_cost_usd": float("nan")}}))  # Prüfung 040, L7
        self.assertEqual(statuszeile.ablegen({"session_id": "22222222-3333-4444-8555-666666666666", "cost": {"total_cost_usd": 1, "total_duration_ms": float("inf")}})["dauer_ms"], 0)
        (statuszeile.ordner() / "11111111-2201-4333-8444-555555555555.json").write_text("[1]", encoding="utf-8")
        self.assertEqual(launcher.interaktiv_buchen("stabs-agent", "11111111-2201-4333-8444-555555555555", kern.jetzt_iso())["grund"], "statuszeile_ungueltig")
        gebucht = launcher.interaktiv_buchen("stabs-agent", sitzung, kern.jetzt_iso())
        self.assertTrue(gebucht["gebucht"])
        with kern.lesen() as db:
            zeile = db.execute("SELECT agent, topf, kosten_usd, modell FROM laeufe WHERE run = ?", (gebucht["run"],)).fetchone()
        self.assertEqual(tuple(zeile), ("stabs-agent", "steuerung", 1.25, "claude-opus-5-6"))
        self.assertFalse((statuszeile.ordner() / f"{sitzung}.json").exists())
        self.assertFalse(launcher.interaktiv_buchen("stabs-agent", sitzung, kern.jetzt_iso())["gebucht"])
        self.assertEqual(self.letzter("launcher.interaktiv_ungebucht")["daten"]["grund"], "statuszeile_fehlt")

    def test_interaktiv_nur_mensch(self):
        self.nein(launcher.interaktiv("stabs-agent"), "nur_mensch_im_eigenen_terminal")
        self.assertEqual(self.claude.aufrufe(), [])


class Modellprobe(LauferTest):
    def test_probe_je_modell_gebucht_in_steuerung(self):
        daten = self.ok(launcher.modellprobe())
        self.assertTrue(daten["ok"])
        self.assertEqual([p["modell"] for p in daten["modelle"]], ["claude-opus-5-6", "claude-sonnet-5-6", "claude-haiku-5-5"])
        self.assertEqual({z["topf"] for z in self.buchungen()}, {"steuerung"})
        self.assertNotIn("--agent", self.claude.aufrufe()[0]["argv"])

    def test_probe_bei_stop_und_ohne_budget(self):
        kern.konfiguration_setzen(steuerung_deckel_usd_tag=0)
        self.nein(launcher.modellprobe(), "budget")
        kern.stop_pfad().write_text("x", encoding="utf-8")
        self.nein(launcher.modellprobe(), "stop")
        self.assertEqual(self.claude.aufrufe(), [])

    def test_probe_meldet_fehler(self):
        self.claude.verhalten(ausgabe="kaputt", exit=1)
        self.assertFalse(self.ok(launcher.modellprobe())["ok"])


class ArchitektWege(LauferTest):
    """Eintrag 052 (E2, Mandat des Architekten 0.4): ./firma lauf architekt nur mit Weg gruender (Gruender im eigenen Terminal) oder stab (Freigabe A-n, von Gruender erteilt)."""

    def auftrag(self, text="Prüfe die Version 0.11.1", erteilen="gruender", art="architekt"):
        import freigabe
        with self.als("stabs-agent"):
            kennung = self.ok(freigabe.freigabe_anfragen(art, f"Auftrag {text}", "Richtung Gruender", "keines", "ablehnen", "Mandat 0.4", {"auftrag": text} if art == "architekt" else {}))["id"]
        if erteilen:
            with self.als(None):
                self.ok(freigabe.erteilen(kennung, erteilen))
        return kennung

    def zeilen(self):
        with kern.lesen() as db:
            return [dict(z) for z in db.execute("SELECT * FROM architekt_auftraege ORDER BY rowid")]

    def test_architekt_ohne_weg(self):
        self.nein(launcher.lauf("unternehmensarchitekt", "x"), "weg_fehlt")
        self.nein(launcher.lauf("unternehmensarchitekt", "x", story="", kette="K-1", topf=""), "weg_fehlt")  # so ruft der Takt
        self.nein(launcher.lauf("unternehmensarchitekt", "x", weg="quer"), "weg_fehlt")
        with self.als(None):
            self.nein(launcher.lauf("unternehmensarchitekt", "x", mensch="gruender"), "weg_fehlt")
        self.assertEqual(self.claude.aufrufe(), [])

    def test_architekt_weg_gruender(self):
        with self.als(None):
            daten = self.ok(launcher.lauf("unternehmensarchitekt", "Analysiere das Gesamtsystem", weg="gruender", mensch="gruender"))
        aufruf = self.claude.aufrufe()[0]
        self.assertEqual(aufruf["umgebung"]["COASE_AGENT"], "unternehmensarchitekt")
        self.assertIn(" Weg: gruender.", aufruf["argv"][1])
        auftrag = self.letzter("launcher.architekt_auftrag")
        self.assertEqual({k: auftrag["daten"][k] for k in ("run", "weg", "referenz", "auftraggeber")}, {"run": daten["run"], "weg": "gruender", "referenz": "", "auftraggeber": "mensch:gruender"})
        self.assertEqual(len(auftrag["daten"]["auftrag_sha256"]), 64)
        self.assertEqual([(z["run"], z["weg"], z["referenz"], z["auftraggeber"]) for z in self.zeilen()], [(daten["run"], "gruender", "", "mensch:gruender")])
        self.assertEqual({k: self.letzter("launcher.lauf")["daten"][k] for k in ("weg", "referenz", "topf")}, {"weg": "gruender", "referenz": "", "topf": "steuerung"})
        self.assertEqual(self.letzter("launcher.lauf_angenommen")["daten"]["weg"], "gruender")

    def test_andere_records_ohne_weg(self):
        self.budget()
        self.ok(launcher.lauf("a1-autor-1", "x"))
        self.assertNotIn("weg", self.letzter("launcher.lauf")["daten"])
        self.assertNotIn("weg", self.letzter("launcher.lauf_angenommen")["daten"])
        self.assertNotIn("Weg:", self.claude.aufrufe()[0]["argv"][1])
        self.assertEqual(self.zeilen(), [])

    def test_architekt_weg_gruender_nur_gruender_im_terminal(self):
        with self.als(None):
            self.nein(launcher.lauf("unternehmensarchitekt", "x", weg="gruender", mensch="sparring"), "nur_gruender")
            self.nein(launcher.lauf("unternehmensarchitekt", "x", weg="gruender"), "kein_mensch")
            self.nein(launcher.lauf("unternehmensarchitekt", "x", weg="gruender", mensch="gruender", referenz="A-1"), "referenz_nur_bei_weg_stab")
        self.nein(launcher.lauf("unternehmensarchitekt", "x", weg="gruender", mensch="gruender"), "nur_mensch_im_eigenen_terminal")
        self.assertEqual(self.zeilen(), [])

    def test_architekt_weg_stab(self):
        referenz = self.auftrag()
        for _ in range(launcher.ARCHITEKT_LAEUFE_JE_AUFTRAG):
            daten = self.ok(launcher.lauf("unternehmensarchitekt", "Prüfe die Version 0.11.1", weg="stab", referenz=referenz))
        self.assertIn(f" Weg: stab, Auftrag Gruenders {referenz}.", self.claude.aufrufe()[-1]["argv"][1])
        self.assertEqual([(z["weg"], z["referenz"], z["auftraggeber"]) for z in self.zeilen()], [("stab", referenz, "stabs-agent")] * 3)
        self.assertEqual(self.letzter("launcher.architekt_auftrag")["daten"]["run"], daten["run"])
        self.assertEqual(self.letzter("launcher.lauf")["daten"]["referenz"], referenz)
        antwort = self.nein(launcher.lauf("unternehmensarchitekt", "Prüfe die Version 0.11.1", weg="stab", referenz=referenz), "referenz_verbraucht")
        self.assertEqual(antwort["daten"]["hoechstens"], 3)
        self.assertEqual(len(self.claude.aufrufe()), 3)

    def test_referenz_verbraucht_auch_nach_der_budgetpruefung(self):
        """Die Vorprüfung spart nur run und instanz; verbindlich ist die Zählung in der Transaktion mit dem Einfügen (gleichzeitige Starts)."""
        referenz = self.auftrag()
        with kern.transaktion() as db:
            for i in range(3):
                db.execute("INSERT INTO architekt_auftraege VALUES (?, 'stab', ?, 'stabs-agent', 'x', 't')", (f"L-9{i}", referenz))
        with mock.patch.object(launcher, "_referenz_laeufe", side_effect=[0, 3]):
            self.nein(launcher.lauf("unternehmensarchitekt", "", weg="stab", referenz=referenz), "referenz_verbraucht")
        self.assertEqual(self.claude.aufrufe(), [])
        self.assertEqual(launcher.aktive_laeufe(), [])
        self.assertEqual(self.sperren(), [])

    def test_auftrag_aus_referenz(self):
        """B-K7: Beim Weg stab nimmt der Launcher den Auftrag aus der Freigabe; ein mitgegebener muss gleich sein (Leerraum zählt nicht)."""
        referenz = self.auftrag("Prüfe  die Version\n0.11.1")
        daten = self.ok(launcher.lauf("unternehmensarchitekt", "", weg="stab", referenz=referenz))
        self.assertIn("Prüfe  die Version\n0.11.1", self.claude.aufrufe()[0]["argv"][1])
        self.assertEqual((kern.laufzeit() / "laeufe" / daten["run"] / "auftrag.md").read_text(encoding="utf-8"), "Prüfe  die Version\n0.11.1")
        self.ok(launcher.lauf("unternehmensarchitekt", " Prüfe die Version 0.11.1 ", weg="stab", referenz=referenz))
        self.nein(launcher.lauf("unternehmensarchitekt", "Prüfe die Version 0.12.0", weg="stab", referenz=referenz), "auftrag_weicht_ab")
        self.assertEqual(len({z["auftrag_sha256"] for z in self.zeilen()}), 1)

    def test_architekt_weg_stab_weigerungen(self):
        referenz = self.auftrag()
        with self.als("einheit-a-po"):
            self.nein(launcher.lauf("unternehmensarchitekt", "x", weg="stab", referenz=referenz), "weg_stab_nur_stab")
        with self.als(None):  # Der Rückfall auf stabs-agent ohne COASE_AGENT zählt nicht.
            self.nein(launcher.lauf("unternehmensarchitekt", "x", weg="stab", referenz=referenz), "weg_stab_nur_stab")
        self.nein(launcher.lauf("unternehmensarchitekt", "x", weg="stab"), "referenz_fehlt")
        self.nein(launcher.lauf("unternehmensarchitekt", "x", weg="stab", referenz="A-1 "), "referenz_fehlt")
        self.nein(launcher.lauf("unternehmensarchitekt", "x", weg="stab", referenz="A-999"), "referenz_unbekannt")
        self.nein(launcher.lauf("unternehmensarchitekt", "x", weg="stab", referenz=self.auftrag(art="aktion")), "referenz_falsche_art")
        self.nein(launcher.lauf("unternehmensarchitekt", "", weg="stab", referenz=self.auftrag("offen", erteilen=None)), "referenz_nicht_erteilt")
        abgelehnt = self.auftrag("abgelehnt", erteilen=None)
        with self.als(None):
            import freigabe
            self.ok(freigabe.ablehnen(abgelehnt, "sparring", "nein"))
        self.nein(launcher.lauf("unternehmensarchitekt", "", weg="stab", referenz=abgelehnt), "referenz_nicht_erteilt")
        vom_sparring = self.auftrag("Sparring", erteilen=None)
        with kern.transaktion() as db:  # gibt es über `erteilen` nicht (nur_gruender); die Prüfung im Launcher hält trotzdem
            db.execute("UPDATE freigaben SET status = 'erteilt', mensch = 'sparring' WHERE id = ?", (vom_sparring,))
        self.nein(launcher.lauf("unternehmensarchitekt", "", weg="stab", referenz=vom_sparring), "referenz_nicht_gruender")
        self.nein(launcher.lauf("unternehmensarchitekt", "anderer Text", weg="stab", referenz=referenz), "auftrag_weicht_ab")
        self.nein(launcher.lauf("unternehmensarchitekt", "x", weg="stab", referenz=referenz, mensch="gruender"), "mensch_nur_bei_weg_gruender")
        self.assertEqual((self.zeilen(), self.claude.aufrufe()), ([], []))

    def test_weg_nur_fuer_architekt(self):
        self.budget()
        self.nein(launcher.lauf("a1-autor-1", "x", weg="gruender"), "weg_nur_fuer_architekt")
        self.nein(launcher.lauf("a1-autor-1", "x", referenz="A-1"), "weg_nur_fuer_architekt")
        self.nein(launcher.lauf("a1-autor-1", "x", mensch="gruender"), "weg_nur_fuer_architekt")
        self.nein(launcher.lauf("a1-autor-1", ""), "pflichtfeld_leer:auftrag")
        self.nein(launcher.lauf("a1-autor-1", "", weg="stab"), "pflichtfeld_leer:auftrag")

    def test_architekt_startet_im_lauf_nicht(self):
        self.budget()
        with self.als("unternehmensarchitekt"):  # COASE_RUN aus FirmaTest.setUp: ein Lauf
            self.assertEqual(self.nein(launcher.lauf("a1-autor-1", "x"), "start_nicht_erlaubt")["daten"]["aufrufer"], "unternehmensarchitekt")
            with mock.patch.dict(os.environ):
                os.environ.pop("COASE_RUN")  # die Session mit Gruender
                self.ok(launcher.lauf("a1-autor-1", "x"))
