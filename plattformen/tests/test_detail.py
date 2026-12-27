"""Abnahme zu Baustein 2 von 0.14.0, Teil K3: Subagent mit Teil-Identität (Teil 6 des Inventars), MCP-Aufruf zugeordnet (Probe P2), Detaildaten mit
Tageseintrag, Löschung nach der Frist und Sicherung ohne sie (Teil 7).

Die Eingaben der Hooks haben die Form, die am echten Claude Code 2.1.323 gesehen wurde (Proben P1 bis P3): `agent_id` nur im Subagenten, `agent_type` beim
Hauptagenten mit `--agent`, `session_id` und `tool_use_id` immer.
"""
import contextlib
import contextvars
import hashlib
import io
import json
import os
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from unittest import mock

from hilfe import PLATTFORMEN_ORDNER, FirmaTest, aufruf_anmelden
from test_sicherung import SicherungTest

import buchung
import cli
import detail
import freigabe
import guard
import hook_ereignis
import kern
import mcp_stdio
import nachweis
import sicherung
import subagent_start
import takt

SUB = {"agent_type": "Explore", "agent_id": "a2dcf00a51a249fec", "session_id": "a586d5d9-e476-4068-9d3c-000000000001"}
TEIL = "Explore:a2dcf00a51a249fec"
FREMDER_PFAD = "/Users/" + "jemand/geheim/datei.txt"
SECRET_BEISPIEL = "ghp_" + "a1B2c3D4e5" * 3
ANTRAG = {"art": "aktion", "was": "Etwas tun", "warum": "Warum", "risiko": "R1", "rollback": "Zurück", "nachweis": "Beleg"}


class DetailTest(FirmaTest):
    def saetze(self, tag=None):
        datei = detail.tagesdatei(tag or kern.jetzt().date().isoformat())
        return [json.loads(z) for z in datei.read_text(encoding="utf-8").split("\n") if z] if datei.exists() else []

    def hook(self, werkzeug, eingabe, kennung, **felder):
        """PreToolUse wie von Claude Code: liefert den Exit-Code des Guards."""
        return guard.ausfuehren(json.dumps({"hook_event_name": "PreToolUse", "tool_name": werkzeug, "tool_input": eingabe, "tool_use_id": kennung, "cwd": str(self.home),
                                            "session_id": SUB["session_id"], **felder}))[0]

    def ereignis(self, name, eingabe):
        with mock.patch.object(sys, "stdin", io.StringIO(json.dumps(eingabe))), contextlib.redirect_stdout(io.StringIO()) as ausgabe, contextlib.redirect_stderr(io.StringIO()) as fehler:
            code = hook_ereignis.main([name])
        self.assertEqual((code, ausgabe.getvalue()), (0, ""), "der Hook sperrt nie und schreibt nichts auf stdout")
        return fehler.getvalue()

    def mcp(self, name, argumente, meta=None, nummer=5):
        werkzeuge = {f.werkzeug["name"]: f for f in freigabe.WERKZEUGE}
        parameter = {"name": name, "arguments": argumente, **({"_meta": meta} if meta is not None else {})}
        kern.einstieg("mcp", "freigabe")
        return mcp_stdio.verarbeiten("freigabe", werkzeuge, {"jsonrpc": "2.0", "id": nummer, "method": "tools/call", "params": parameter})

    def text(self, antwort):
        return antwort["result"]["content"][0]["text"]

    def spaeter(self, **zeit):
        return mock.patch.object(kern, "jetzt", return_value=self.beginn + timedelta(**zeit))

    def pflegen(self):
        """Ein Durchgang, die Kette so weit wie die Uhr: Im Betrieb schreibt der Takt je Durchgang, und `detail.pflegen` rechnet mit dem kleineren Wert aus Uhr
        und Zeit des jüngsten Ketteneintrags (Nachprüfung 0.14.0, R2-7; die verstellte Uhr allein prüft test_nachweis_detaildaten.Uhr)."""
        with kern.im_kontext(kern.plattform_kontext("takt", herkunft="takt:test")):
            return detail.pflegen(kern.jetzt())


class Subagent(DetailTest):
    """Teil 6: Sperre und Detailsatz eines Subagenten tragen `teil`; Start, Aufrufe und Ende lassen sich über `teil` verbinden."""

    def test_start_aufrufe_und_ende_sind_ueber_teil_verbunden(self):
        ab = len(self.kette())
        with self.als("a1-autor-1"):
            with mock.patch.object(sys, "stdin", io.StringIO(json.dumps({**SUB, "hook_event_name": "SubagentStart"}))), contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(contextvars.copy_context().run(subagent_start.main), 0)  # eigener Prozess im echten Lauf
            self.assertEqual(self.hook("Read", {"file_path": str(self.home / "CLAUDE.md")}, "toolu_01lesen", **SUB), 0)
            self.assertEqual(self.hook("Bash", {"command": "./firma freigabe erteilen A-1 --mensch gruender"}, "toolu_02sperre", **SUB), 2)
            self.assertEqual(self.hook("mcp__freigabe__freigabe_anfragen", ANTRAG, "toolu_03mcp", **SUB), 0)
            antwort = self.mcp("freigabe_anfragen", ANTRAG, {detail.META_SCHLUESSEL: "toolu_03mcp", "progressToken": 3})
            self.assertTrue(self.text(antwort).startswith("DECIDED"), antwort)
            self.ereignis("PostToolUse", {**SUB, "hook_event_name": "PostToolUse", "tool_name": "mcp__freigabe__freigabe_anfragen", "tool_use_id": "toolu_03mcp",
                                          "tool_response": [{"type": "text", "text": "DECIDED A-1"}], "duration_ms": 12})
            self.ereignis("SubagentStop", {**SUB, "hook_event_name": "SubagentStop", "last_assistant_message": f"fertig, siehe {FREMDER_PFAD}",
                                           "agent_transcript_path": FREMDER_PFAD, "transcript_path": FREMDER_PFAD, "stop_hook_active": False})
            # Der Hauptagent danach: `agent_type` mit `--agent`, aber nie `agent_id` (Probe P1)
            self.assertEqual(self.hook("Bash", {"command": "./firma freigabe erteilen A-1 --mensch gruender"}, "toolu_04haupt", agent_type="a1-autor-1"), 2)
        neu = self.kette()[ab:]
        des_teils = [e for e in neu if e["teil"] == TEIL]
        self.assertEqual([e["art"] for e in des_teils], ["guard.subagent_start", "guard.sperre", "freigabe.freigabe_anfragen", "guard.subagent_stop"])
        for eintrag in des_teils:
            self.assertEqual((eintrag["agent"], eintrag["art_akteur"]), ("a1-autor-1", "subagent"), "der Auftraggeber aus der Umgebung, der Teil aus stdin")
            self.assertEqual(nachweis.auskunft(eintrag)["wer"], {"identitaet": "a1-autor-1", "art_akteur": "subagent", "teil": TEIL})
            self.assertEqual(nachweis.auskunft_luecken(eintrag), [])
        start, sperre, anfrage, ende = des_teils
        self.assertEqual((sperre["wie"]["aufruf"], sperre["detail"]), ("toolu_02sperre", f"{kern.jetzt().date().isoformat()}#toolu_02sperre"))
        self.assertEqual((anfrage["wie"]["aufruf"], anfrage["wie"]["werkzeug"], anfrage["wie"]["prozess"]), ("toolu_03mcp", "freigabe_anfragen", "mcp"))
        self.assertEqual(anfrage["detail"], f"{kern.jetzt().date().isoformat()}#toolu_03mcp", "der Eintrag des Servers verweist auf den Satz des Hooks")
        nachricht = f"fertig, siehe {FREMDER_PFAD}".encode("utf-8")
        self.assertEqual(ende["daten"], {"typ": "Explore", "subagent": SUB["agent_id"], "ausgabe": {"bytes": len(nachricht), "sha256": hashlib.sha256(nachricht).hexdigest()}})
        haupt = neu[-1]
        self.assertEqual((haupt["art"], haupt["teil"], haupt["art_akteur"], haupt["wie"]["aufruf"]), ("guard.sperre", "", "agent", "toolu_04haupt"))
        saetze = self.saetze()
        self.assertEqual([(s["phase"], s["werkzeug"], s["status"], s["tool_use_id"]) for s in saetze if s["teil"] == TEIL], [
            ("pre", "Read", "erlaubt", "toolu_01lesen"), ("pre", "Bash", f"gesperrt:{sperre['daten']['regel']}", "toolu_02sperre"),
            ("pre", "mcp__freigabe__freigabe_anfragen", "erlaubt", "toolu_03mcp"), ("mcp", "mcp__freigabe__freigabe_anfragen", "DECIDED", "toolu_03mcp"),
            ("post", "mcp__freigabe__freigabe_anfragen", "beendet", "toolu_03mcp"), ("ende", "SubagentStop", "beendet", "")])
        for satz in saetze:
            self.assertEqual((satz["agent"], satz["run"]), ("a1-autor-1", "run-test"))
            self.assertEqual(satz.get("session_id", SUB["session_id"]), SUB["session_id"], "der Satz des Servers kennt die Sitzung von Claude Code nicht")
        self.assertEqual(saetze[-1]["teil"], "", "der Hauptagent hat keinen Teil")
        self.assertEqual(saetze[4]["dauer_ms"], 12)
        for ort in (kern.nachweis_pfad(), detail.tagesdatei(kern.jetzt().date().isoformat())):
            self.assertNotIn("/Users/", ort.read_text(encoding="utf-8"), "weder die letzte Nachricht noch ein Pfad eines Transkripts")
        self.assertTrue(kern.kette_pruefen()["ok"])

    def test_ende_im_firmenlauf_ohne_zeile_wird_refused_vermerkt(self):
        """S-420 (R-30): Nur in einem Lauf des Launchers; mit Zeile in `subagent_laeufe` wird nur das Ende gesetzt."""
        lauf = "L-7"
        (kern.laufzeit() / "laeufe" / lauf).mkdir(parents=True)
        with self.als("a1-autor-1"), mock.patch.dict(os.environ, {"COASE_RUN": lauf}):
            buchung.subagent_beginnen(lauf, SUB["agent_id"], SUB["agent_type"], "a1-autor-1")
            ab = len(self.kette())
            self.ereignis("SubagentStop", {**SUB, "hook_event_name": "SubagentStop"})
            self.assertEqual([e["art"] for e in self.kette()[ab:]], ["guard.subagent_stop"])
            ab = len(self.kette())
            self.ereignis("SubagentStop", {**SUB, "agent_id": "ohne-zeile", "hook_event_name": "SubagentStop"})
        neu = self.kette()[ab:]
        self.assertEqual([e["art"] for e in neu], ["guard.subagent_stop", "guard.subagent_ohne_lauf"])
        self.assertEqual(neu[-1]["daten"], {"typ": SUB["agent_type"], "subagent": "ohne-zeile", "lauf": lauf, "handlung": "guard.subagent_ohne_lauf", "freigabe_art": ""})
        self.assertEqual(nachweis.auskunft_luecken(neu[-1]), [])
        with kern.lesen() as db:
            self.assertTrue(db.execute("SELECT ende FROM subagent_laeufe WHERE lauf = ? AND subagent = ?", (lauf, SUB["agent_id"])).fetchone()[0])

    def test_teil_nur_mit_agent_id_und_nur_in_sicherer_form(self):
        self.assertEqual(detail.teil_aus({"agent_type": "probe"}), "", "mit --agent trägt der Hauptagent agent_type, aber nie agent_id")
        self.assertEqual(detail.teil_aus({"agent_type": "general-purpose", "agent_id": "a07b08fd5966f6047"}), "general-purpose:a07b08fd5966f6047")
        self.assertEqual(detail.teil_aus({"agent_type": "../x y", "agent_id": "a/b\n" + "c" * 80}), ".._x_y:a_b_" + "c" * 19)
        self.assertEqual(detail.teil_aus({"agent_id": 7}), "ungueltig:ungueltig", "eine agent_id in fremder Form ist nie der Hauptagent")
        self.assertEqual((detail.kennung("toolu_01AbC-9"), detail.kennung("../x"), detail.kennung(None), detail.kennung("a" * 129)), ("toolu_01AbC-9", "", "", ""))

    def test_hook_ereignis_als_prozess_sperrt_nie(self):
        skript = str(PLATTFORMEN_ORDNER / "hook_ereignis.py")
        umgebung = {**os.environ, "COASE_AGENT": "a1-autor-1"}
        ohne = {k: v for k, v in os.environ.items() if k not in ("COASE_AGENT", "COASE_RUN", "COASE_INSTANZ")}
        ab = len(self.kette())
        faelle = [(["SubagentStop"], json.dumps({**SUB, "last_assistant_message": "fertig."}), umgebung), (["SubagentStop"], "{kein json", umgebung), (["Unbekannt"], "{}", umgebung),
                  ([], "{}", umgebung), (["SubagentStop"], json.dumps(SUB), ohne), (["PostToolUse"], json.dumps({"tool_name": "Bash", "tool_use_id": "toolu_x1", "tool_response": {"interrupted": True}}), umgebung)]
        for argumente, eingabe, env in faelle:
            fertig = subprocess.run([sys.executable, skript, *argumente], input=eingabe, capture_output=True, text=True, encoding="utf-8", env=env)
            self.assertEqual((fertig.returncode, fertig.stdout), (0, ""), fertig.stderr)
        neu = self.kette()[ab:]
        self.assertEqual([(e["art"], e["teil"], e["wie"]["prozess"], e["wie"]["befehl"]) for e in neu], [("guard.subagent_stop", TEIL, "hook", "SubagentStop")], "nur der gültige Aufruf mit Identität")
        self.assertEqual([(s["phase"], s["status"]) for s in self.saetze()], [("ende", "beendet"), ("post", "abgebrochen")])


class McpZuordnung(DetailTest):
    """Probe P2: Der Server ordnet über `_meta["claudecode/toolUseId"]` zu und scheitert ohne Zuordnung geschlossen."""

    def test_ohne_zuordnung_refused_unter_mcp(self):
        with self.als("a1-autor-1"), mock.patch.object(detail, "WARTEN_S", 0):
            ab = len(self.kette())
            for meta, ursache in ((None, "kennung_fehlt"), ({"progressToken": 2}, "kennung_fehlt"), ({detail.META_SCHLUESSEL: "../../x"}, "kennung_fehlt"),
                                  ({detail.META_SCHLUESSEL: "toolu_nie_gesehen"}, "keine_zuordnung")):
                antwort = self.mcp("freigabe_anfragen", ANTRAG, meta)
                self.assertTrue(antwort["result"]["isError"])
                self.assertEqual(self.text(antwort), f'REFUSED aufruf_unbekannt\n{{"ursache": "{ursache}"}}')
            neu = self.kette()[ab:]
            self.assertEqual(len(neu), 4)
            for eintrag in neu:
                self.assertEqual((eintrag["art"], eintrag["ergebnis"], eintrag["agent"], eintrag["art_akteur"], eintrag["fuer"], eintrag["wie"]["werkzeug"], eintrag["daten"]["grund"]),
                                 ("mcp.aufruf", "REFUSED", "mcp", "plattform", "a1-autor-1", "freigabe_anfragen", "aufruf_unbekannt"))
                self.assertEqual(nachweis.auskunft_luecken(eintrag), [])
            with kern.lesen() as db:
                self.assertEqual(db.execute("SELECT COUNT(*) AS n FROM freigaben").fetchone()["n"], 0, "nichts ausgeführt")
            self.assertEqual([(s["phase"], s["status"]) for s in self.saetze()], [("mcp", "REFUSED aufruf_unbekannt")] * 4, "auch die Weigerung hat einen Detailsatz")

    def test_zuordnung_gilt_einmal_und_nur_fuer_agent_und_werkzeug(self):
        with mock.patch.object(detail, "WARTEN_S", 0):
            with self.als("a1-autor-2"):
                fremd = aufruf_anmelden("freigabe", "freigabe_anfragen")
            with self.als("a1-autor-1"):
                self.assertIn('"fremder_kontext"', self.text(self.mcp("freigabe_anfragen", ANTRAG, fremd)))
                anderes = aufruf_anmelden("freigabe", "freigaben_liste")
                self.assertIn('"anderes_werkzeug"', self.text(self.mcp("freigabe_anfragen", ANTRAG, anderes)))
                meta = aufruf_anmelden("freigabe", "freigabe_anfragen")
                self.assertTrue(self.text(self.mcp("freigabe_anfragen", ANTRAG, meta)).startswith("DECIDED"))
                self.assertIn('"keine_zuordnung"', self.text(self.mcp("freigabe_anfragen", ANTRAG, meta)), "dieselbe Kennung ein zweites Mal")
            with self.als("a1-autor-2"):
                text = self.text(self.mcp("freigabe_anfragen", {**ANTRAG, "was": "Etwas anderes tun"}, fremd))
                self.assertTrue(text.startswith("DECIDED"), text + "die fremde Zuordnung bleibt für ihren Agenten liegen")

    def test_zuordnung_in_fremder_form_kommt_nicht_in_die_kette(self):
        """Eine gefälschte Zuordnung mit freiem Text in `teil` oder `detail` (etwa einem Pfad) wird verweigert, nicht übernommen."""
        with self.als("a1-autor-1"), mock.patch.object(detail, "WARTEN_S", 0):
            for feld, wert in (("teil", FREMDER_PFAD), ("detail", FREMDER_PFAD), ("teil", 7), ("detail", "2026-11-14#../x")):
                meta = aufruf_anmelden("freigabe", "freigaben_liste")
                datei = detail.aufrufe_ordner() / f"{meta[detail.META_SCHLUESSEL]}.json"
                datei.write_text(json.dumps({**json.loads(datei.read_text(encoding="utf-8")), feld: wert}), encoding="utf-8")
                self.assertEqual(self.text(self.mcp("freigaben_liste", {}, meta)), 'REFUSED aufruf_unbekannt\n{"ursache": "zuordnung_form"}', (feld, wert))
        self.assertNotIn("/Users/", kern.nachweis_pfad().read_text(encoding="utf-8"))

    def test_lesend_parameterfehler_und_unbekanntes_werkzeug_haben_einen_satz(self):
        with self.als("a1-autor-1"):
            anzahl = len(self.kette())
            lesend = self.mcp("freigaben_liste", {}, aufruf_anmelden("freigabe", "freigaben_liste"))
            self.assertTrue(self.text(lesend).startswith("DECIDED"))
            falsch = self.mcp("freigabe_anfragen", {"art": 1, "pfad": FREMDER_PFAD}, aufruf_anmelden("freigabe", "freigabe_anfragen"))
            self.assertTrue(self.text(falsch).startswith("REFUSED parameter_"))
            self.assertEqual(self.mcp("gibt_es_nicht", {}, {detail.META_SCHLUESSEL: "toolu_x"})["error"]["code"], -32602)
            self.assertEqual(len(self.kette()), anzahl, "in der Kette steht davon nichts")
        saetze = self.saetze()
        self.assertEqual([(s["werkzeug"], s["status"].split(":")[0], s["agent"]) for s in saetze], [
            ("mcp__freigabe__freigaben_liste", "DECIDED", "a1-autor-1"), ("mcp__freigabe__freigabe_anfragen", "REFUSED parameter_fehlt", "a1-autor-1"),
            ("mcp__freigabe__gibt_es_nicht", "werkzeug_unbekannt", "a1-autor-1")])
        text = self.text(lesend).encode("utf-8")
        self.assertEqual(saetze[0]["ausgabe"], {"bytes": len(text), "sha256": hashlib.sha256(text).hexdigest()}, "die Ausgabe nur als Größe und Hash")
        self.assertEqual(saetze[1]["eingabe"], {"art": 1, "pfad": "<pfad>"})

    def test_hook_legt_zuordnung_nur_fuer_mcp_ab_und_takt_raeumt_reste(self):
        with self.als("a1-autor-1"):
            self.assertEqual(self.hook("Read", {"file_path": str(self.home / "CLAUDE.md")}, "toolu_lesen"), 0)
            self.assertEqual(self.hook("mcp__freigabe__freigaben_liste", {}, "toolu_liste"), 0)
            self.assertEqual(self.hook("mcp__freigabe__freigaben_liste", {}, "../ungueltig"), 0, "ohne brauchbare Kennung keine Zuordnung; der Server verweigert dann")
        self.assertEqual(sorted(d.name for d in detail.aufrufe_ordner().iterdir()), ["toolu_liste.json"])
        zuordnung = json.loads((detail.aufrufe_ordner() / "toolu_liste.json").read_text(encoding="utf-8"))
        self.assertEqual((zuordnung["agent"], zuordnung["lauf"], zuordnung["werkzeug"], zuordnung["teil"]), ("a1-autor-1", "run-test", "mcp__freigabe__freigaben_liste", ""))
        self.beginn = kern.jetzt()
        with self.spaeter(hours=23):
            self.assertEqual(self.pflegen()["zuordnungen"], 0)
        with self.spaeter(hours=25):
            self.assertEqual(self.pflegen()["zuordnungen"], 1)
        self.assertEqual(list(detail.aufrufe_ordner().iterdir()), [])


class Saetze(DetailTest):
    def test_eingabe_bereinigt_und_gekuerzt(self):
        with self.als("a1-autor-1"):
            befehl = f"ls {self.home}/werkstatt {FREMDER_PFAD} # {SECRET_BEISPIEL}"
            self.assertEqual(self.hook("Read", {"file_path": str(self.home / "CLAUDE.md"), "description": befehl}, "toolu_ls"), 0)
            self.assertEqual(self.hook("Read", {"file_path": str(self.home / "CLAUDE.md"), "notiz": "x" * (detail.MAX_EINGABE + 10)}, "toolu_gross"), 0)
        roh = detail.tagesdatei(kern.jetzt().date().isoformat()).read_text(encoding="utf-8")
        for verboten in (str(self.home), "/Users/", SECRET_BEISPIEL):
            self.assertNotIn(verboten, roh)
        self.assertEqual(sicherung.scan(roh.encode("utf-8")), [])
        klein, gross = self.saetze()
        self.assertEqual(klein["eingabe"]["description"], "ls <firma>/werkstatt <pfad> # <entfernt>")
        self.assertEqual((gross["eingabe"]["gekuerzt"], len(gross["eingabe"]["anfang"])), (True, detail.MAX_EINGABE))
        self.assertGreater(gross["eingabe"]["zeichen"], detail.MAX_EINGABE)

    def test_ohne_detailsatz_sperrt_der_guard(self):
        detail.ordner().parent.mkdir(exist_ok=True)
        detail.ordner().write_text("kein Ordner", encoding="utf-8")
        with self.als("a1-autor-1"):
            code, _, fehler = guard.ausfuehren(json.dumps({"tool_name": "Read", "tool_input": {"file_path": str(self.home / "CLAUDE.md")}, "tool_use_id": "toolu_1", "cwd": str(self.home)}))
        self.assertEqual(code, 2)
        self.assertIn("detail_nicht_geschrieben", fehler)
        self.assertEqual(self.letzter("guard.sperre")["daten"]["regel"][:24], "detail_nicht_geschrieben")

    def test_teil_gilt_nur_fuer_diesen_aufruf(self):
        with self.als("a1-autor-1"):
            self.assertEqual(self.hook("Read", {"file_path": str(self.home / "CLAUDE.md")}, "toolu_1", **SUB), 0)
            self.assertFalse(kern.kontext().get("teil"), "der Guard läuft in einer Kopie des Kontexts")
            self.assertEqual(self.hook("Bash", {"command": "./firma freigabe erteilen A-1 --mensch gruender"}, "toolu_2"), 2)
        self.assertEqual(self.kette()[-1]["teil"], "")

    def test_frist_aus_der_konfiguration_nie_unter_30(self):
        self.assertEqual(detail.frist_tage(), 30)
        for wert, erwartet in ((10, 30), (0, 30), (-5, 30), ("x", 30), (None, 30), (30, 30), (45, 45), ("60", 60)):
            kern.konfiguration_setzen(**{detail.FRIST_SCHLUESSEL: wert})
            self.assertEqual(detail.frist_tage(), erwartet, wert)


class Frist(SicherungTest):
    """Teil 7: Tageseintrag passt zum Hash der Datei; mit verstellter Uhr löscht der Takt nach 30 Tagen und nicht früher, schreibt den Löscheintrag,
    `kette_pruefen` bleibt grün, die Sicherung läuft ohne `scan_treffer`."""

    saetze, hook, mcp, text, spaeter, pflegen = DetailTest.saetze, DetailTest.hook, DetailTest.mcp, DetailTest.text, DetailTest.spaeter, DetailTest.pflegen

    def setUp(self):
        super().setUp()
        # Mittag UTC, damit „heute“ im Test nicht über Mitternacht läuft
        self.beginn = datetime(2026, 11, 14, 12, 0, tzinfo=timezone.utc)
        self.tag = "2026-11-14"

    def aufrufe(self):
        """Ein erlaubter Werkzeugaufruf und ein lesender MCP-Aufruf: je ein Satz."""
        with self.als("a1-autor-1"):
            self.assertEqual(self.hook("Read", {"file_path": str(self.home / "CLAUDE.md")}, "toolu_lesen"), 0)
            self.assertEqual(self.hook("mcp__freigabe__freigaben_liste", {}, "toolu_liste"), 0)
            self.assertTrue(self.text(self.mcp("freigaben_liste", {}, {detail.META_SCHLUESSEL: "toolu_liste"})).startswith("DECIDED"))

    def arten(self, art):
        return [e for e in self.kette() if e["art"] == art]

    def test_tageseintrag_loeschung_und_sicherung(self):
        with self.spaeter():
            self.aufrufe()
            self.assertEqual([(s["phase"], s["werkzeug"]) for s in self.saetze(self.tag)],
                             [("pre", "Read"), ("pre", "mcp__freigabe__freigaben_liste"), ("mcp", "mcp__freigabe__freigaben_liste")])
            self.ok(takt.einmal())
            self.assertEqual(self.arten("detail.tag"), [], "der Tag läuft noch")
        with self.spaeter(hours=12, minutes=3):
            self.ok(takt.einmal())
            self.assertEqual(self.arten("detail.tag"), [], "kurz nach Mitternacht noch nicht: Ein Satz von 23:59 könnte noch unterwegs sein")
        datei = detail.tagesdatei(self.tag)
        summe = hashlib.sha256(datei.read_bytes()).hexdigest()
        with self.spaeter(hours=12, minutes=6):
            self.ok(takt.einmal())
            self.ok(takt.einmal())
        eintrag, = self.arten("detail.tag")
        self.assertEqual((eintrag["agent"], eintrag["art_akteur"], eintrag["daten"]), ("takt", "plattform", {"tag": self.tag, "saetze": 3, "bytes": datei.stat().st_size, "sha256": summe}))
        self.assertEqual(nachweis.auskunft_luecken(eintrag), [])
        # Genau 30 Tage nach dem Tag (heute − Tag == 30): Der letzte Satz des Tages könnte erst 29 Tage und Minuten alt sein
        with self.spaeter(days=30), mock.patch.object(detail, "KARENZ", timedelta(0)):
            self.aufrufe()  # ein jüngerer Tag, der bleibt
            self.ok(takt.einmal())
            self.assertTrue(datei.exists(), "nicht früher")
            self.assertEqual(self.arten("detail.geloescht"), [])
        with self.spaeter(days=30, hours=11, minutes=59):
            self.ok(takt.einmal())
            self.assertTrue(datei.exists(), "23:59 am 30. Tag danach")
        with self.spaeter(days=30, hours=12, minutes=6):  # 00:06 am 31. Tag danach
            self.ok(takt.einmal())
            self.ok(takt.einmal())
            self.assertFalse(datei.exists())
            geloescht, = self.arten("detail.geloescht")
            self.assertEqual((geloescht["agent"], geloescht["daten"]), ("takt", {"tag": self.tag, "saetze": 3, "bytes": eintrag["daten"]["bytes"], "sha256": summe, "frist_tage": 30,
                                                                             "unveraendert": True, "absicht": "LO-1"}))  # Nachprüfung 0.14.0, R2-3 und R2-6
            self.assertEqual(nachweis.auskunft_luecken(geloescht), [])
            spaeter_tag = "2026-12-14"
            self.assertTrue(detail.tagesdatei(spaeter_tag).exists(), "der jüngere Tag bleibt")
            self.assertEqual([e["daten"]["tag"] for e in self.arten("detail.tag")], [self.tag, spaeter_tag])
            self.assertTrue(kern.kette_pruefen()["ok"])
            # Unbereinigtes in den Detaildaten und bei den Läufen hält die Sicherung nicht an: Beides steht nicht im Archiv.
            detail.tagesdatei("2026-12-15").write_text(json.dumps({"roh": FREMDER_PFAD, "geheim": SECRET_BEISPIEL}) + "\n", encoding="utf-8")
            (kern.laufzeit() / "laeufe" / "L-77").mkdir(parents=True, exist_ok=True)
            (kern.laufzeit() / "laeufe" / "L-77" / "auftrag.md").write_text(FREMDER_PFAD, encoding="utf-8")
            daten = self.ok(sicherung.sichern())
            namen = self.archiv_namen(daten["id"])
            self.assertEqual([n for n in namen if n.startswith(("laufzeit/detail", "laufzeit/laeufe"))], [])
            self.ok(sicherung.archiv_pruefen(str(self.home / "sicherung" / daten["id"])))
            stand = detail.pruefung()
            self.assertEqual((stand["ok"], stand["tage"]["geloescht"], stand["tage"]["vorhanden"]), (True, [self.tag], [spaeter_tag]))
            self.assertTrue(kern.kette_pruefen()["ok"])

    def test_laengere_frist_aus_der_konfiguration(self):
        kern.konfiguration_setzen(**{detail.FRIST_SCHLUESSEL: 40})
        with self.spaeter():
            self.aufrufe()
        with self.spaeter(days=39):
            self.assertEqual(self.pflegen()["tage"], [self.tag])
            self.assertEqual(self.pflegen()["geloescht"], [])
        with self.spaeter(days=41):
            self.assertEqual(self.pflegen()["geloescht"], [self.tag])
        self.assertEqual(self.arten("detail.geloescht")[0]["daten"]["frist_tage"], 40)

    def test_dateien_der_laeufe_nach_derselben_frist(self):
        ordner = kern.laufzeit() / "laeufe"
        with self.spaeter():
            for run in ("L-alt", "L-jung", "L-aktiv", "L-ungebucht"):
                (ordner / run).mkdir(parents=True)
                (ordner / run / "auftrag.md").write_text(f"Auftrag {run}\n", encoding="utf-8")
                (ordner / run / "ergebnis.json").write_text("{}\n", encoding="utf-8")
            self.lauf_buchen(run="L-alt", ende=self.beginn.isoformat())
            self.lauf_buchen(run="L-aktiv", ende=self.beginn.isoformat())
            self.lauf_buchen(run="L-jung", ende=(self.beginn + timedelta(days=5)).isoformat())
            (ordner / "L-aktiv" / "prozess.json").write_text("{}", encoding="utf-8")
            (ordner / "L-alt" / "notiz.txt").write_text("fremd", encoding="utf-8")
            alt = datetime(2026, 1, 1, tzinfo=timezone.utc).timestamp()
            for datei in (ordner / "L-ungebucht").iterdir():
                os.utime(datei, (alt, alt))
        with self.spaeter(days=29, hours=23):
            self.assertEqual(self.pflegen()["laeufe"], ["L-ungebucht"], "ohne Buchung zählt die Änderungszeit der Dateien")
            self.assertFalse((ordner / "L-ungebucht").exists())
            self.assertTrue((ordner / "L-alt" / "auftrag.md").exists(), "nicht früher")
        summe = hashlib.sha256((ordner / "L-alt" / "auftrag.md").read_bytes()).hexdigest()
        with self.spaeter(days=30, minutes=1):
            self.assertEqual(self.pflegen()["laeufe"], ["L-alt"])
            self.assertEqual(self.pflegen()["laeufe"], [])
        self.assertEqual(sorted(d.name for d in (ordner / "L-alt").iterdir()), ["notiz.txt"], "nur auftrag.md und ergebnis.json")
        self.assertEqual(len(list((ordner / "L-aktiv").iterdir())), 3, "nie ein laufender Lauf")
        self.assertTrue((ordner / "L-jung" / "ergebnis.json").exists())
        erster, zweiter = self.arten("detail.laeufe_geloescht")
        self.assertEqual(zweiter["daten"]["laeufe"], [{"run": "L-alt", "sha256": {"auftrag.md": summe, "ergebnis.json": hashlib.sha256(b"{}\n").hexdigest()}}])
        self.assertEqual((erster["daten"]["anzahl"], zweiter["daten"]["frist_tage"], zweiter["agent"]), (1, 30, "takt"))
        self.assertEqual(nachweis.auskunft_luecken(zweiter), [])
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) AS n FROM laeufe WHERE run = 'L-alt'").fetchone()["n"], 1, "die Kennzahlen bleiben in der Datenbank")
        self.assertTrue(kern.kette_pruefen()["ok"])

    def test_pruefen_nennt_geloescht_und_nicht_gesichert(self):
        with self.spaeter():
            self.aufrufe()
        with self.spaeter(days=1, minutes=10):
            self.aufrufe()
        with self.spaeter(days=2, minutes=10):
            self.aufrufe()
            self.assertEqual(self.pflegen()["tage"], ["2026-11-14", "2026-11-15"])
            self.assertEqual(detail.pruefung()["tage"]["vorhanden"], ["2026-11-14", "2026-11-15"])
            # Nach dem Einspielen einer Sicherung fehlen die Tagesdateien: Die Kette behauptet nur, was an dem Tag da war.
            detail.tagesdatei("2026-11-15").unlink()
            stand = detail.pruefung()
            self.assertEqual((stand["ok"], stand["tage"]["nicht_gesichert"], stand["tage"]["vorhanden"]), (True, ["2026-11-15"], ["2026-11-14"]))
            self.assertIn("1 nicht gesichert (2026-11-15)", stand["info"])
            with open(detail.tagesdatei("2026-11-14"), "a", encoding="utf-8") as datei:
                datei.write("{}\n")
            stand = detail.pruefung()
            self.assertEqual((stand["ok"], stand["tage"]["veraendert"]), (False, ["2026-11-14"]), "eine Tagesdatei ändert sich nach dem Tageseintrag nicht mehr")
        with self.spaeter(days=40):
            self.assertEqual(detail.pruefung()["tage"]["ueberfaellig"], ["2026-11-14", "2026-11-16"])
            self.assertEqual(self.pflegen()["geloescht"], ["2026-11-14", "2026-11-16"])
            stand = detail.pruefung()
            # Nachprüfung 0.14.0, R2-6: Der 14.11. war vor dem Löschen verändert (oben angehängt). Das bleibt rot, bis der Löscheintrag quittiert ist.
            self.assertEqual((stand["ok"], stand["tage"]["geloescht"], stand["tage"]["nicht_gesichert"]), (False, ["2026-11-16"], ["2026-11-15"]))
            self.assertEqual(len(stand["tage"]["veraendert_geloescht"]), 1)
            self.assertIn("1 gelöscht", stand["info"])
            self.assertIn("1 vor dem Löschen verändert, nicht quittiert (2026-11-14 (Zeile ", stand["info"])

    def test_firma_pruefen_zeigt_die_detaildaten(self):
        with mock.patch.object(detail, "pruefung", return_value={"ok": False, "info": "Detaildaten, Frist 30 Tage: 1 verändert (2026-11-14)", "tage": {}}):
            with self.als(None):
                antwort = cli._pruefen(False)
        zeile = [e for e in antwort["daten"]["ergebnisse"] if e["pruefung"] == "detail"]
        self.assertEqual(zeile, [{"pruefung": "detail", "ok": False, "info": "Detaildaten, Frist 30 Tage: 1 verändert (2026-11-14)"}])
        self.assertEqual(antwort["status"], "REFUSED")
