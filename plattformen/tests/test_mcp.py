"""MCP über echten stdio-Austausch: Der Server läuft als eigener Prozess."""
import json
import os
import subprocess
import sys

from hilfe import PLATTFORMEN_ORDNER, FirmaTest, aufruf_anmelden

import freigabe
import profile
import server

SERVER = str(PLATTFORMEN_ORDNER / "server.py")


class Sitzung:
    def __init__(self, plattform, umgebung):
        self.prozess = subprocess.Popen(
            [sys.executable, SERVER, plattform], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=umgebung)
        self.plattform, self.umgebung = plattform, umgebung
        self.nummer = 0

    def senden(self, nachricht):
        self.prozess.stdin.write((json.dumps(nachricht) + "\n").encode("utf-8"))
        self.prozess.stdin.flush()

    def lesen(self):
        return json.loads(self.prozess.stdout.readline().decode("utf-8"))

    def anfrage(self, methode, parameter=None):
        self.nummer += 1
        if methode == "tools/call" and "_meta" not in (parameter or {}):  # 0.14.0, K3: wie Claude Code, mit der Kennung, die der Hook abgelegt hat
            parameter = {**parameter, "_meta": aufruf_anmelden(self.plattform, parameter.get("name"), self.umgebung)}
        self.senden({"jsonrpc": "2.0", "id": self.nummer, "method": methode, "params": parameter or {}})
        antwort = self.lesen()
        assert antwort["id"] == self.nummer, antwort
        return antwort

    def schliessen(self):
        """Schließt alle Rohre, wartet auf das Ende und liefert stderr. Mehrfach aufrufbar."""
        if self.prozess.stdin.closed:
            return b""
        self.prozess.stdin.close()
        self.prozess.stdout.close()
        fehler = self.prozess.stderr.read()
        self.prozess.stderr.close()
        self.prozess.wait(timeout=20)
        return fehler


class Stdio(FirmaTest):
    def sitzung(self, plattform, agent="stabs-agent"):
        sitzung = Sitzung(plattform, {**os.environ, "COASE_AGENT": agent})
        self.addCleanup(sitzung.schliessen)
        return sitzung

    def test_pfade_und_secrets_kommen_nicht_in_daten_und_kette(self):
        """Der Scan der Sicherung bricht sonst für immer ab: Die Kette lässt sich nicht nachträglich säubern."""
        import sicherung
        self.ziel_bereit()
        s = self.sitzung("freigabe")
        schluessel = "sk-" + "ant-abcdefghijklmnop"
        fremd = "/Users/" + "jemand/projekt/datei.txt"
        antwort = s.anfrage("tools/call", {"name": "freigabe_anfragen", "arguments": {
            "art": "aktion", "was": f"Siehe {self.home}/werkstatt/x.md", "warum": fremd, "risiko": schluessel, "rollback": "keiner", "nachweis": "n", "gegenstand": {"liste": [fremd]}}})
        self.assertFalse(antwort["result"]["isError"], antwort)
        s.schliessen()
        with self.als(None):
            zeile = freigabe.liste_mensch()["daten"]["freigaben"][0]
        self.assertEqual(zeile["was"], "Siehe <firma>/werkstatt/x.md")
        self.assertEqual((zeile["warum"], zeile["gegenstand"]), ("<pfad>", {"liste": ["<pfad>"]}))
        self.assertEqual(zeile["risiko"], "<entfernt>")
        for datei in (self.home / "laufzeit" / "firma.sqlite", self.home / "laufzeit" / "nachweis.jsonl"):
            self.assertEqual(sicherung.scan(datei.read_bytes()), [], datei)

    def test_ohne_pfade_bleibt_der_text_unveraendert(self):
        import mcp_stdio
        eingabe = {"a": "Story S-1, siehe model/agents/a1-po.yaml", "b": ["ok"], "c": 3, "d": True, "e": {"f": None}}
        self.assertEqual(mcp_stdio._saeubern(eingabe), eingabe)

    def test_ablauf_initialize_list_call(self):
        s = self.sitzung("nachweis")
        init = s.anfrage("initialize", {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "test", "version": "1"}})
        self.assertEqual(init["result"]["protocolVersion"], "2025-06-18")
        self.assertIn("tools", init["result"]["capabilities"])
        s.senden({"jsonrpc": "2.0", "method": "notifications/initialized"})
        self.assertEqual(s.anfrage("ping")["result"], {})
        liste = s.anfrage("tools/list")["result"]["tools"]
        namen = {w["name"] for w in liste}
        self.assertEqual(namen, {"eintrag_lesen", "kette_pruefen", "entscheidung_buchen", "entscheidung_pruefen", "brief_an_grundstruktur"})  # entscheidung_pruefen: 0.16.0, Baustein 3
        for werkzeug in liste:
            self.assertEqual(set(werkzeug), {"name", "description", "inputSchema"})
            self.assertEqual(werkzeug["inputSchema"]["type"], "object")
        antwort = s.anfrage("tools/call", {"name": "kette_pruefen", "arguments": {}})["result"]
        self.assertFalse(antwort["isError"])
        text = antwort["content"][0]["text"]
        self.assertTrue(text.startswith("DECIDED"), text)
        self.assertTrue(json.loads(text.split("\n", 1)[1])["ok"])
        self.assertEqual(s.schliessen(), b"")

    def test_notification_bekommt_keine_antwort(self):
        s = self.sitzung("nachweis")
        s.senden({"jsonrpc": "2.0", "method": "notifications/initialized"})
        s.senden({"jsonrpc": "2.0", "method": "notifications/irgendwas"})
        self.assertEqual(s.anfrage("ping")["id"], 1)

    def test_identitaet_nur_aus_umgebung(self):
        s = self.sitzung("nachweis", agent="fremd")
        antwort = s.anfrage("tools/call", {"name": "kette_pruefen", "arguments": {}})["result"]
        self.assertTrue(antwort["isError"])
        self.assertTrue(antwort["content"][0]["text"].startswith("REFUSED unbekannte_identitaet"))
        antwort = s.anfrage("tools/call", {"name": "kette_pruefen", "arguments": {"agent": "stabs-agent"}})["result"]
        self.assertTrue(antwort["content"][0]["text"].startswith("REFUSED parameter_unbekannt:agent"))

    def test_fehler_im_protokoll(self):
        s = self.sitzung("nachweis")
        self.assertEqual(s.anfrage("gibt/es/nicht")["error"]["code"], -32601)
        self.assertEqual(s.anfrage("tools/call", {"name": "gibt_es_nicht"})["error"]["code"], -32602)
        s.prozess.stdin.write(b"{kein json\n")
        s.prozess.stdin.flush()
        self.assertEqual(s.lesen()["error"]["code"], -32700)
        s.senden([1, 2])
        self.assertEqual(s.lesen()["error"]["code"], -32600)
        self.assertEqual(s.anfrage("ping")["result"], {})

    def test_parameter_werden_geprueft(self):
        s = self.sitzung("nachweis")
        def text(argumente):
            return s.anfrage("tools/call", {"name": "eintrag_lesen", "arguments": argumente})["result"]["content"][0]["text"]
        self.assertTrue(text({"seq": "eins"}).startswith("REFUSED parameter_typ:seq"))
        self.assertTrue(text({"seq": True}).startswith("REFUSED parameter_typ:seq"))
        pflicht = s.anfrage("tools/call", {"name": "entscheidung_buchen", "arguments": {}})["result"]["content"][0]["text"]
        self.assertTrue(pflicht.startswith("REFUSED parameter_fehlt:"), pflicht)

    def test_umlaute_und_zeilenumbrueche_im_protokoll(self):
        s = self.sitzung("nachweis")
        antwort = s.anfrage("tools/call", {"name": "entscheidung_buchen", "arguments": {
            "ebene": "unternehmen", "titel": "Prüfung\nzweite Zeile", "optionen": ["ä"], "entscheidung": "ä", "begruendung": "ß", "erwartung": "ö", "stichtag": "2026-12-01", "quellen": ["ü"], "bezug": "S-1"}})
        self.assertFalse(antwort["result"]["isError"])
        self.assertEqual(self.letzter()["daten"]["titel"], "Prüfung\nzweite Zeile")

    def test_jede_plattform_startet_und_listet(self):
        for plattform in profile.PLATTFORMEN:
            with self.subTest(plattform=plattform):
                s = self.sitzung(plattform)
                s.anfrage("initialize", {"protocolVersion": "2025-06-18"})
                werkzeuge = s.anfrage("tools/list")["result"]["tools"]
                self.assertTrue(werkzeuge)
                self.assertEqual(s.schliessen(), b"")

    def test_tool_call_aus_erzeugter_konfiguration(self):
        konfig = profile.mcp_konfig("stab", sys.executable, PLATTFORMEN_ORDNER, {
            "COASE_HOME": os.environ["COASE_HOME"], "COASE_AGENT": "stabs-agent", "COASE_RUN": "r", "COASE_INSTANZ": "1"})
        eintrag = konfig["mcpServers"]["backlog"]
        prozess = subprocess.Popen([eintrag["command"], *eintrag["args"]], stdin=subprocess.PIPE, stdout=subprocess.PIPE, env=eintrag["env"])
        anfrage = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "liste", "arguments": {}, "_meta": aufruf_anmelden("backlog", "liste", eintrag["env"])}}
        ausgabe, _ = prozess.communicate((json.dumps(anfrage) + "\n").encode("utf-8"), timeout=30)
        self.assertTrue(json.loads(ausgabe)["result"]["content"][0]["text"].startswith("DECIDED"))

    def test_server_falscher_aufruf(self):
        ergebnis = subprocess.run([sys.executable, SERVER, "gibt_es_nicht"], capture_output=True)
        self.assertEqual(ergebnis.returncode, 2)
        self.assertEqual(ergebnis.stdout, b"")
        self.assertEqual(server.main(["gibt_es_nicht"]), 2)

    def test_freigabe_hat_keinen_weg_zum_erteilen(self):
        s = self.sitzung("freigabe")
        namen = {w["name"] for w in s.anfrage("tools/list")["result"]["tools"]}
        self.assertEqual(namen, {"freigabe_anfragen", "freigabe_status", "freigaben_liste"})
        self.assertEqual(s.anfrage("tools/call", {"name": "erteilen", "arguments": {"freigabe_id": "A-1", "mensch": "gruender"}})["error"]["code"], -32602)

    def test_kein_werkzeug_zum_verwerfen(self):
        """Eintrag 048: Verwerfen gibt es für Menschen über die CLI. Eintrag 095 (RS-36, Entscheidung Gruender 09.12., F5) löst 048, Punkt 1 für die drei Werkzeuge
        aus S-510 ab: Verwerfen durch Agenten gibt es nur als Antrag mit Bestätigung, nur in backlog und nur bei eingeschaltetem Schalter `story_verwerfen`."""
        verwerf = {}
        for plattform in profile.PLATTFORMEN:
            modul = __import__(plattform)
            for f in modul.WERKZEUGE:
                if "verwerf" in f.werkzeug["name"]:
                    verwerf.setdefault(f.werkzeug["name"], set()).add(plattform)
        self.assertEqual(set(verwerf), {"verwerfen_beantragen", "verwerfen_bestaetigen", "verwerfen_ablehnen"})
        for name, plattformen in verwerf.items():
            with self.subTest(werkzeug=name):
                self.assertEqual(plattformen, {"backlog"})
        s = self.sitzung("backlog")
        namen = {w["name"] for w in s.anfrage("tools/list")["result"]["tools"]}
        self.assertNotIn("verwerfen", namen)
        self.assertNotIn("verwerfen_mensch", namen)
        self.assertEqual(s.anfrage("tools/call", {"name": "verwerfen_mensch", "arguments": {"mensch": "gruender", "eintrag_id": "S-1", "grund": "x"}})["error"]["code"], -32602)

    def test_aussenschritt_nur_anlegen_und_lesen(self):
        """Eintrag 052: Die Plattform backlog führt die Werkzeuge des Außenschritts. Die Wege für Menschen (`*_mensch`) sind kein Werkzeug; beginnen, abschließen und
        ablehnen als Werkzeug gibt es seit 0.13.0, Block 4 nur für den Architekten (Mandat 0.5), test_aussen.Architekt."""
        s = self.sitzung("backlog")
        namen = {w["name"] for w in s.anfrage("tools/list")["result"]["tools"]}
        self.assertLessEqual({"aussenschritt_anlegen", "aussenschritte_liste", "aussenschritt_zeigen"}, namen)
        self.assertFalse({"abschliessen_mensch", "beginnen_mensch", "ablehnen_mensch"} & namen)
        self.assertEqual(s.anfrage("tools/call", {"name": "abschliessen_mensch", "arguments": {"mensch": "gruender", "aussenschritt_id": "AS-1", "notiz": "x"}})["error"]["code"], -32602)

    def test_buchung_hat_keinen_weg_zum_buchen(self):
        s = self.sitzung("buchung")
        namen = {w["name"] for w in s.anfrage("tools/list")["result"]["tools"]}
        self.assertEqual(namen, {"aufwand_je", "kosten_je_ergebnis", "arbeitszeit"})
