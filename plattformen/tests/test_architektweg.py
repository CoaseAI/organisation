"""0.14.0, Baustein 2, Teil K2: der eigene Weg des Architekten an der CLI (`--als architekt`) mit Dauerauftrag oder Gruenders Wort im Chat.

Gruenders Entscheidungen: „Ja, weiter auf mein Wort im Chat, mit Beleg in der Kette.“ Umfang: „1. alles“, außer dem go-Schritt (X6), der bei Gruender im eigenen
Terminal bleibt. Der Dauerauftrag vom 13.11. gilt weiter (Eintrag 058, Punkt 6). Dass der alte Wrapper verweigert wird, prüft
`test_identitaet.Mensch.test_wrapper_ohne_terminal_wird_verweigert` (Teil K1)."""
import contextlib
import contextvars
import hashlib
import io
import json
import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from unittest import mock

from test_go import GoTest
from test_guard import GuardTest
from test_launcher import LauferTest

import aussen
import backlog
import cli
import controlling
import dauerauftrag
import freigabe
import handlung_weg
import kern
import launcher
import nachweis
import planung
import takt

ARCHITEKT = "unternehmensarchitekt"
UMFANG_058 = "aussen.beginnen,aussen.abschliessen,aussen.ablehnen,story.fortsetzen,verwerfen"
SITZUNG = "session_01AbcDEF"
KLAUSEL = "Setz das Betriebsbudget der Einheit A auf 100 Euro."


class WegTest(GoTest):
    @contextmanager
    def architekt_sitzung(self, **dazu):
        """Die Session des Architekten: Claude Code außerhalb der Firma. Keine Agentenvariable der Firma, aber CLAUDECODE; kein Terminal."""
        werte = {k: v for k, v in os.environ.items() if k not in ("COASE_AGENT", "COASE_RUN", "COASE_INSTANZ", "COASE_SITZUNG")}
        with mock.patch.dict(os.environ, {**werte, "CLAUDECODE": "1", **dazu}, clear=True), kern.im_kontext(None):
            yield

    def firma(self, *argumente):
        """Ein Aufruf der CLI im selben Prozess, in einer eigenen Kopie des Kontexts wie ein eigener Prozess. Liefert (Exit, Ausgabe)."""
        ausgabe = io.StringIO()
        with contextlib.redirect_stdout(ausgabe):
            code = contextvars.copy_context().run(cli.main, list(argumente))
        return code, ausgabe.getvalue()

    def chat(self, klausel=KLAUSEL, zeit=None, sitzung=SITZUNG):
        return ["--als", "architekt", "--chat-klausel", klausel, "--chat-zeit", zeit or kern.jetzt_iso(), "--chat-sitzung", sitzung]

    def da(self, kennung="DA-1"):
        return ["--als", "architekt", "--dauerauftrag", kennung]

    def erteilt(self, umfang=UMFANG_058, **mehr):
        with self.als(None):
            return self.ok(dauerauftrag.erteilen_mensch("gruender", umfang.split(","), **mehr))["id"]

    def verweigert(self, antwort, grund):
        code, text = antwort
        self.assertEqual(code, 1, text)
        self.assertTrue(text.startswith(f"REFUSED {grund}"), text)

    def entschieden(self, antwort):
        code, text = antwort
        self.assertEqual(code, 0, text)
        self.assertTrue(text.startswith("DECIDED"), text)


class Identitaet(WegTest):
    def test_kosten_ist_nur_terminal_auf_dem_architektenweg(self):
        """F-122 M3: Die echte CLI verweigert `kosten … --als architekt` (Zeile E16-04), mit und ohne Grundlage."""
        self.assertIn("kosten", handlung_weg.zeile_fuer("kosten")["cli"])
        self.assertEqual(handlung_weg.zeile_fuer("kosten")["id"], "E16-04")
        self.assertIn("kosten", handlung_weg.CLI_NUR_TERMINAL)
        self.assertIn("kosten", dauerauftrag.NUR_TERMINAL)
        with self.architekt_sitzung():
            self.verweigert(self.firma("kosten", "Hosting", "fix", "120", "--als", "architekt"), "nur_gruender_terminal")
            self.verweigert(self.firma("kosten", "Hosting", "fix", "120", *self.chat()), "nur_gruender_terminal")

    def test_ohne_grundlage_und_mit_beiden(self):
        # S-382 (D-130): `plan` ist nur Terminal und wird vor jeder Grundlage verweigert; Beispielhandlung ist `verwerfen`, erlaubt auf dem Architektenweg.
        b = ("verwerfen", self.story, "--grund", "x")
        with self.architekt_sitzung():
            self.verweigert(self.firma("plan", "einheit", "A", "betrieb", "100", "--als", "architekt"), "nur_gruender_terminal")
            self.verweigert(self.firma(*b, "--als", "architekt"), "grundlage_fehlt")
            self.verweigert(self.firma(*b, *self.chat(), "--dauerauftrag", "DA-1"), "grundlage_doppelt")
            self.verweigert(self.firma(*b, "--als", "stab", "--dauerauftrag", "DA-1"), "als_unbekannt")
            self.verweigert(self.firma(*b, "--dauerauftrag", "DA-1"), "als_unbekannt")  # Grundlage ohne --als
            self.verweigert(self.firma(*b, "--mensch", "sparring", *self.chat()), "architekt_nur_fuer_gruender")
        eintrag = self.letzter("dauerauftrag.als_architekt")
        self.assertEqual((eintrag["ergebnis"], eintrag["agent"], eintrag["art_akteur"], eintrag["wie"]["befehl"]), ("REFUSED", "cli", "plattform", "verwerfen"))
        self.assertEqual(nachweis.auskunft_luecken(eintrag), [])
        self.assertNotIn(ARCHITEKT, [e["agent"] for e in self.kette()], "eine Weigerung des Wegs steht nie unter dem Architekten")
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM plaene WHERE ebene = 'einheit' AND bezug = 'A' AND betrag_eur = 100").fetchone()[0], 0)

    def test_in_einer_agentenumgebung_der_firma(self):
        befehl = ("plan", "einheit", "A", "betrieb", "100", *self.chat())
        with self.als("stabs-agent"):  # COASE_AGENT und COASE_RUN wie im Lauf
            self.verweigert(self.firma(*befehl), "architekt_nur_ausserhalb_der_firma")
        eintrag = self.letzter("dauerauftrag.als_architekt")
        self.assertEqual((eintrag["agent"], eintrag["daten"]["grund"]), ("stabs-agent", "architekt_nur_ausserhalb_der_firma"), "der Versuch steht unter dem, der es war")
        with self.als_sitzung(ARCHITEKT), mock.patch.dict(os.environ, {"CLAUDECODE": "1", "COASE_SITZUNG": "s-1"}):  # `./firma architekt`: eine Sitzung der Firma
            self.verweigert(self.firma(*befehl), "architekt_nur_ausserhalb_der_firma")
        for variable in ("COASE_RUN", "COASE_SITZUNG"):  # auch ohne COASE_AGENT
            with self.architekt_sitzung(**{variable: "x-1"}):
                code, text = self.firma(*befehl)
                self.assertIn("REFUSED architekt_nur_ausserhalb_der_firma", text)
                self.assertIn(variable, text)
        with self.architekt_sitzung():
            os.environ.pop("CLAUDECODE")
            self.verweigert(self.firma(*befehl), "architekt_nur_aus_claude_sitzung")

    def test_aufruf_aus_einem_lauf_oder_einer_sitzung_ohne_variablen(self):
        """Die Variablen sind entfernt (`env -u …`), der Prozess stammt aber vom Launcher ab: Die Elternkette trifft `prozess.json` oder die Marke der Sitzung."""
        befehl = ("start", *self.chat())  # S-382: `plan` ist nur Terminal
        kette = [(os.getpid(), ()), (4242, ()), (1, ())]
        # Nachprüfung 0.14.0, R4-5: Eine Sitzungsmarke zählt nur mit lebendem Launcher und passender Startzeit; hier der Prozess dieses Tests, er steht in der Kette.
        lstart, genau = launcher.startzeit(os.getpid())
        for datei, daten, fund in (("laeufe/L-7/prozess.json", {"run": "L-7", "launcher_pid": 99, "kind_pid": 4242}, "lauf:L-7"),
                                   ("sitzungen_aktiv/s-9.json", {"agent": ARCHITEKT, "sitzung": "s-9", "launcher_pid": os.getpid(), "launcher_start": lstart,
                                                                 "launcher_start_genau": genau}, "sitzung:s-9")):
            pfad = self.home / "laufzeit" / datei
            pfad.parent.mkdir(parents=True, exist_ok=True)
            pfad.write_text(json.dumps(daten), encoding="utf-8")
            with self.architekt_sitzung(), mock.patch.object(kern, "elternkette", return_value=kette):
                code, text = self.firma(*befehl)
            self.assertIn("REFUSED architekt_nur_ausserhalb_der_firma", text)
            self.assertIn(fund, text)
            pfad.unlink()
        with self.architekt_sitzung(), mock.patch.object(kern, "elternkette", return_value=kette):
            self.entschieden(self.firma(*befehl))  # ohne Lauf und Sitzung in der Kette gilt der Weg

    def test_kontext_traegt_den_auftrag_durch_die_plattform(self):
        auftrag = {"art": "dauerauftrag", "id": "DA-1"}
        k = {"agent": ARCHITEKT, "art_akteur": "agent", "fuer": "mensch:gruender", "herkunft": "dauerauftrag:DA-1", "beleg": "umgebung", "prozess": "cli", "lauf": "",
             "sitzung": "", "mensch": "", "auftrag": auftrag, "architekt_weg": "lauf"}
        with self.architekt_sitzung(), kern.im_kontext(k):
            self.assertEqual(kern.architekt_auftrag(), auftrag)
            self.assertEqual(kern.mensch_pruefen("gruender"), "mensch:gruender")
            with self.assertRaises(kern.Verweigert) as fehler:
                kern.mensch_pruefen("sparring")
            self.assertEqual(fehler.exception.grund, "architekt_nur_fuer_gruender")
            with self.assertRaises(kern.Verweigert) as fehler:
                kern.nur_gruender_terminal()
            self.assertEqual(fehler.exception.grund, "nur_gruender_terminal")
            kern.plattform_wechseln("launcher", lauf="L-1", starter=True)
            eintrag = kern.nachweis("probe.launcher", {"run": "L-1"})
        self.assertEqual((eintrag["agent"], eintrag["fuer"], eintrag["herkunft"], eintrag["auftrag"]), ("launcher", ARCHITEKT, "dauerauftrag:DA-1", auftrag))
        with self.als(None):
            self.assertIsNone(kern.architekt_auftrag())
            kern.nur_gruender_terminal()
            self.assertEqual(kern.nachweis("probe.mensch")["auftrag"], "")


class Dauerauftrag(WegTest):
    def test_erteilen_und_widerrufen_nur_gruender_im_terminal(self):
        with self.als(None):
            self.nein(dauerauftrag.erteilen_mensch("gruender", []), "umfang_fehlt")
            antwort = self.nein(dauerauftrag.erteilen_mensch("gruender", ["aussen.beginnen", "plan", "aussen.ablegen"]), "umfang_unbekannt")
            self.assertEqual(antwort["daten"]["unbekannt"], ["plan", "aussen.ablegen"])
            self.nein(dauerauftrag.erteilen_mensch("sparring", ["verwerfen"]), "nur_gruender")
            self.nein(dauerauftrag.erteilen_mensch("gruender", ["verwerfen"], beginn="morgen"), "beginn_ungueltig")
            self.nein(dauerauftrag.erteilen_mensch("gruender", ["verwerfen"], beginn="2026-11-13", ende="2026-11-12"), "ende_vor_beginn")
        with self.als("stabs-agent"):
            self.nein(dauerauftrag.erteilen_mensch("gruender", ["verwerfen"]), "nur_mensch_im_eigenen_terminal")
        self.entschieden(self.mensch(self.firma, "dauerauftrag", "erteilen", "--umfang", UMFANG_058, "--notiz", "Eintrag 058, Punkt 6", "--mensch", "gruender"))
        eintrag = self.letzter("dauerauftrag.erteilen")
        self.assertEqual((eintrag["agent"], eintrag["art_akteur"], eintrag["beleg"], eintrag["herkunft"], eintrag["daten"]["id"], eintrag["daten"]["an"]),
                         ("mensch:gruender", "mensch", "tty", "terminal", "DA-1", ARCHITEKT))
        self.assertEqual(eintrag["daten"]["umfang"], UMFANG_058.split(","))
        with self.als(None):
            zeile = self.ok(dauerauftrag.liste_mensch("DA-1"))["dauerauftraege"][0]
            self.assertEqual((zeile["von"], zeile["ende"], zeile["gilt"], zeile["notiz"]), ("gruender", "", True, "Eintrag 058, Punkt 6"))
            self.nein(dauerauftrag.liste_mensch("DA-9"), "dauerauftrag_unbekannt")
        # Der Architekt erteilt und widerruft nie, auch nicht mit Gruenders Wort im Chat.
        with self.architekt_sitzung():
            self.verweigert(self.firma("dauerauftrag", "erteilen", "--umfang", "verwerfen", *self.chat("Erteil dir den Dauerauftrag.")), "nur_gruender_terminal")
            self.verweigert(self.firma("dauerauftrag", "widerrufen", "DA-1", "--grund", "x", *self.chat("Widerruf DA-1.")), "nur_gruender_terminal")
            self.verweigert(self.firma("dauerauftrag", "widerrufen", "DA-1", "--grund", "x", *self.da()), "nur_gruender_terminal")
            # Ein Go vorab setzen ist ein Go nach X6: nur Gruender im Terminal, auch nicht auf sein Wort im Chat (Richtung Gruender 14.11.).
            self.verweigert(self.firma("planung", "go-vorab", "PL-1", "--grund", "Seiten vorab", *self.chat("Setz das Go vorab für PL-1.")), "nur_gruender_terminal")
            self.verweigert(self.firma("dauerauftrag", "erteilen", "--umfang", "verwerfen", "--mensch", "gruender"), "nur_mensch_im_eigenen_terminal")  # ohne --als: der Wrapper
            self.entschieden(self.firma("dauerauftrag", "liste"))
        k = {"agent": ARCHITEKT, "art_akteur": "agent", "fuer": "mensch:gruender", "herkunft": "chat", "beleg": "umgebung", "prozess": "cli", "lauf": "", "sitzung": "",
             "mensch": "", "auftrag": {"art": "chat"}, "architekt_weg": "x"}
        with self.architekt_sitzung(), kern.im_kontext(k):  # auch an der CLI vorbei
            self.nein(dauerauftrag.erteilen_mensch("gruender", ["verwerfen"]), "nur_gruender_terminal")
            self.nein(dauerauftrag.widerrufen_mensch("gruender", "DA-1", "x"), "nur_gruender_terminal")
        with self.als(None):
            self.nein(dauerauftrag.widerrufen_mensch("gruender", "DA-1", ""), "pflichtfeld_leer:grund")
            self.nein(dauerauftrag.widerrufen_mensch("gruender", "DA-7", "x"), "dauerauftrag_unbekannt")
            self.ok(dauerauftrag.widerrufen_mensch("gruender", "DA-1", "neu gefasst"))
            self.nein(dauerauftrag.widerrufen_mensch("gruender", "DA-1", "x"), "dauerauftrag_widerrufen")
            self.assertFalse(self.ok(dauerauftrag.liste_mensch())["dauerauftraege"][0]["gilt"])
        self.assertEqual(self.letzter("dauerauftrag.widerrufen")["beleg"], "tty")

    def test_handlung_im_umfang_steht_unter_dem_architekten_fuer_gruender(self):
        self.erteilt()
        schritt = self.ok(self.anlegen("stabs-agent", self.story, art="werkzeug"))["id"]
        with self.architekt_sitzung():
            self.entschieden(self.firma("aussen", "beginnen", schritt, *self.da()))
            self.entschieden(self.firma("aussen", "abschliessen", schritt, "--notiz", "erledigt", *self.da()))
        zeile = self.zeile(schritt)
        self.assertEqual((zeile["status"], zeile["bedient_von"], zeile["mensch"]), ("abgeschlossen", ARCHITEKT, None))
        for art in ("aussen.beginnen", "aussen.abschliessen"):
            eintrag = self.letzter(art)
            self.assertEqual((eintrag["ergebnis"], eintrag["agent"], eintrag["art_akteur"], eintrag["fuer"], eintrag["herkunft"], eintrag["beleg"], eintrag["auftrag"]),
                             ("DECIDED", ARCHITEKT, "agent", "mensch:gruender", "dauerauftrag:DA-1", "umgebung", {"art": "dauerauftrag", "id": "DA-1"}))
            antwort = nachweis.auskunft(eintrag)
            self.assertEqual(antwort["wer"], {"identitaet": ARCHITEKT, "art_akteur": "agent"})
            self.assertEqual(antwort["fuer_wen"], {"identitaet": "mensch:gruender", "eigenes_mandat": False, "herkunft": "dauerauftrag:DA-1"})
            self.assertEqual((antwort["wie"]["prozess"], antwort["wie"]["beleg"], antwort["wie"]["befehl"]), ("cli", "umgebung", art.replace(".", " ")))
            self.assertEqual(nachweis.auskunft_luecken(eintrag), [])
        self.assertNotIn("mensch:gruender", [e["agent"] for e in self.kette() if e["art"].startswith("aussen.")])
        self.assertTrue(kern.kette_pruefen()["ok"])

    def test_ausserhalb_des_umfangs(self):
        self.erteilt("story.fortsetzen,verwerfen")
        schritt = self.ok(self.anlegen("stabs-agent", self.story, art="werkzeug"))["id"]
        sonstiges = self.ok(self.anlegen("stabs-agent", self.story, art="sonstiges"))["id"]
        ziel = self.eintrag(self.eintrag(self.eintrag(self.story)["parent"])["parent"])
        with self.architekt_sitzung():
            code, text = self.firma("aussen", "beginnen", schritt, *self.da())
            self.assertTrue(text.startswith("REFUSED ausserhalb_dauerauftrag"), text)
            self.assertIn("aussen.beginnen", text)
            # Was kein Dauerauftrag tragen kann: Ziele, Pläne, Budgets, Freigaben.
            # S-382 (D-130): Pläne und Zielabnahme sind nur Terminal (Tabelle E-16), vor dem Dauerauftrag verweigert.
            self.verweigert(self.firma("plan", "einheit", "A", "betrieb", "100", *self.da()), "nur_gruender_terminal")
            self.verweigert(self.firma("freigabe", "erteilen", "A-1", *self.da()), "ausserhalb_dauerauftrag")
            self.verweigert(self.firma("ziel", "abnehmen", "Z-1", *self.da()), "nur_gruender_terminal")
            self.verweigert(self.firma("aussen", "ablegen", schritt, *self.da()), "ausserhalb_dauerauftrag")
            self.verweigert(self.firma("freigabe", "erteilen", "A-1", *self.da("DA-4")), "dauerauftrag_unbekannt")
            # „Stories verwerfen“: nicht das Ziel darüber. S-447: Das freigegebene Ziel trifft schon die Bindung E16-07, das Feature die Grenze des Dauerauftrags.
            self.verweigert(self.firma("verwerfen", ziel["parent"] or ziel["id"], "--grund", "neu geplant", *self.da()), "nur_gruender_terminal")
            self.verweigert(self.firma("verwerfen", self.eintrag(self.story)["parent"], "--grund", "neu geplant", *self.da()), "ausserhalb_dauerauftrag")
        self.assertEqual(self.zeile(schritt)["status"], "anfrage")
        eintrag = self.letzter("backlog.verwerfen_mensch")
        self.assertEqual((eintrag["ergebnis"], eintrag["agent"], eintrag["fuer"], eintrag["herkunft"]), ("REFUSED", ARCHITEKT, "mensch:gruender", "dauerauftrag:DA-1"))
        self.assertNotIn("behauptet", eintrag["daten"], "`fuer` nennt Gruender schon")
        self.erteilt()  # DA-2 mit dem ganzen Umfang
        with self.architekt_sitzung():
            # Unter dem Dauerauftrag gilt das Mandat: nur die vier Arten.
            self.verweigert(self.firma("aussen", "ablehnen", sonstiges, "--grund", "x", *self.da("DA-2")), "nicht_architekt_art")
            self.verweigert(self.firma("story", "fortsetzen", self.story, "--grund", "Ursache behoben", *self.da("DA-2")), "nicht_angehalten")  # im Umfang; fachlich verweigert, unter dem Architekten
            self.entschieden(self.firma("verwerfen", self.story, "--grund", "neu geplant", *self.da("DA-2")))
        self.assertEqual(self.eintrag(self.story)["status"], "verworfen")
        eintrag = self.letzter("backlog.verwerfen_mensch")
        self.assertEqual((eintrag["ergebnis"], eintrag["agent"], eintrag["fuer"], eintrag["herkunft"], eintrag["auftrag"]["id"]),
                         ("DECIDED", ARCHITEKT, "mensch:gruender", "dauerauftrag:DA-2", "DA-2"))

    def test_geltung_beginn_ende_widerruf(self):
        jetzt = kern.jetzt()
        self.erteilt(beginn=(jetzt + timedelta(days=1)).isoformat())
        self.erteilt(beginn=(jetzt - timedelta(days=2)).isoformat(), ende=(jetzt + timedelta(hours=1)).isoformat())
        self.erteilt()
        with self.als(None):
            self.ok(dauerauftrag.widerrufen_mensch("gruender", "DA-3", "überholt"))
        schritt = self.ok(self.anlegen("stabs-agent", self.story, art="probe"))["id"]
        with self.architekt_sitzung():
            self.verweigert(self.firma("aussen", "beginnen", schritt, *self.da("DA-1")), "dauerauftrag_noch_nicht")
            self.verweigert(self.firma("aussen", "beginnen", schritt, *self.da("DA-3")), "dauerauftrag_widerrufen")
            self.verweigert(self.firma("aussen", "beginnen", schritt, *self.da("DA-x")), "dauerauftrag_unbekannt")
            self.entschieden(self.firma("aussen", "beginnen", schritt, *self.da("DA-2")))
            with mock.patch.object(kern, "jetzt", return_value=jetzt + timedelta(hours=2)):
                self.verweigert(self.firma("aussen", "ablehnen", schritt, "--grund", "x", *self.da("DA-2")), "dauerauftrag_abgelaufen")


class Chat(WegTest):
    def test_chat_beleg_mit_klausel(self):
        # Nachprüfung 0.14.0, R1-9: höchstens 24 Stunden alt; deshalb zwei Stunden vor der Uhr statt eines festen Datums, weiter mit Zeitzone +01:00
        zeit = (kern.jetzt() - timedelta(hours=2)).astimezone(timezone(timedelta(hours=1))).isoformat(timespec="seconds")
        # S-382 (D-130): `plan` ist nur Terminal; Beispielhandlung ist `aussen ablehnen` (Art probe, S-444: im Mandat).
        schritt = self.ok(self.anlegen("stabs-agent", self.story, art="probe"))["id"]
        with self.architekt_sitzung():
            self.entschieden(self.firma("aussen", "ablehnen", schritt, "--grund", "nicht nötig", *self.chat(zeit=zeit)))
        eintrag = self.letzter("aussen.ablehnen")
        self.assertEqual((eintrag["ergebnis"], eintrag["agent"], eintrag["art_akteur"], eintrag["fuer"], eintrag["herkunft"], eintrag["beleg"]),
                         ("DECIDED", ARCHITEKT, "agent", "mensch:gruender", "chat", "umgebung"))
        self.assertEqual(eintrag["auftrag"], {"art": "chat", "sitzung": SITZUNG, "zeit": zeit, "klausel": KLAUSEL, "sha256": hashlib.sha256(KLAUSEL.encode("utf-8")).hexdigest()})
        antwort = nachweis.auskunft(eintrag)
        self.assertEqual((antwort["wer"]["identitaet"], antwort["fuer_wen"]["identitaet"], antwort["fuer_wen"]["herkunft"], antwort["wie"]["beleg"], antwort["wie"]["befehl"]),
                         (ARCHITEKT, "mensch:gruender", "chat", "umgebung", "aussen ablehnen"))
        self.assertEqual(nachweis.auskunft_luecken(eintrag), [])
        self.assertEqual(self.zeile(schritt)["status"], "abgelehnt")
        self.assertTrue(kern.kette_pruefen()["ok"])

    def test_klausel_pflicht_und_hoechstens_200_zeichen(self):
        schritt = self.ok(self.anlegen("stabs-agent", self.story, art="probe"))["id"]  # S-382: `plan` ist nur Terminal
        befehl = ("aussen", "ablehnen", schritt, "--grund", "nicht nötig", "--als", "architekt")
        jetzt = kern.jetzt_iso()
        with self.architekt_sitzung():
            self.verweigert(self.firma(*befehl, "--chat-zeit", jetzt, "--chat-sitzung", SITZUNG), "chat_klausel_fehlt")
            self.verweigert(self.firma(*befehl, "--chat-klausel", "   ", "--chat-zeit", jetzt, "--chat-sitzung", SITZUNG), "chat_klausel_fehlt")
            self.verweigert(self.firma(*befehl, "--chat-klausel", "x" * 201, "--chat-zeit", jetzt, "--chat-sitzung", SITZUNG), "chat_klausel_zu_lang")
            self.verweigert(self.firma(*befehl, "--chat-klausel", KLAUSEL, "--chat-sitzung", SITZUNG), "chat_zeit_ungueltig")
            self.verweigert(self.firma(*befehl, "--chat-klausel", KLAUSEL, "--chat-zeit", "gestern", "--chat-sitzung", SITZUNG), "chat_zeit_ungueltig")
            self.verweigert(self.firma(*befehl, "--chat-klausel", KLAUSEL, "--chat-zeit", "2026-11-15", "--chat-sitzung", SITZUNG), "chat_zeit_ungueltig")
            self.verweigert(self.firma(*befehl, "--chat-klausel", KLAUSEL, "--chat-zeit", (kern.jetzt() + timedelta(hours=1)).isoformat(), "--chat-sitzung", SITZUNG),
                            "chat_zeit_ungueltig")  # Nachprüfung 0.14.0, R1-9: ein Grund für beide Grenzen (vorher chat_zeit_in_der_zukunft)
            self.verweigert(self.firma(*befehl, "--chat-klausel", KLAUSEL, "--chat-zeit", jetzt), "chat_sitzung_ungueltig")
            self.verweigert(self.firma(*befehl, "--chat-klausel", KLAUSEL, "--chat-zeit", jetzt, "--chat-sitzung", "zwei worte"), "chat_sitzung_ungueltig")
            self.assertNotIn(ARCHITEKT, [e["agent"] for e in self.kette()])
            self.entschieden(self.firma(*befehl, "--chat-klausel", "x" * 200, "--chat-zeit", jetzt, "--chat-sitzung", SITZUNG))
        self.assertEqual(len(self.letzter("aussen.ablehnen")["auftrag"]["klausel"]), 200)

    def test_klausel_steht_bereinigt_in_der_kette(self):
        klausel = f"Lies  {self.home}/laufzeit/x und setz\ndas Budget."
        schritt = self.ok(self.anlegen("stabs-agent", self.story, art="probe"))["id"]  # S-382: `plan` ist nur Terminal
        with self.architekt_sitzung():
            self.entschieden(self.firma("aussen", "ablehnen", schritt, "--grund", "nicht nötig", *self.chat(klausel)))
        auftrag = self.letzter("aussen.ablehnen")["auftrag"]
        self.assertNotIn(str(self.home), auftrag["klausel"])
        self.assertNotIn("\n", auftrag["klausel"])
        self.assertEqual(auftrag["sha256"], hashlib.sha256(auftrag["klausel"].encode("utf-8")).hexdigest(), "der Hash gilt dem Text, der in der Kette steht")

    def test_go_schritt_bleibt_bei_gruender_im_terminal(self):
        go = self.ok(self.go_anlegen())["id"]
        self.erteilt()
        with self.architekt_sitzung():
            code, text = self.firma("aussen", "beginnen", go, *self.chat("Gib das Go für die Startseite."))
            self.assertTrue(text.startswith("REFUSED nur_gruender_terminal"), text)
            self.verweigert(self.firma("aussen", "beginnen", go, *self.da()), "nur_gruender_terminal")
            self.verweigert(self.firma("aussen", "beginnen", go, "--mensch", "gruender"), "nur_mensch_im_eigenen_terminal")
        zeile = self.zeile(go)
        self.assertEqual((zeile["status"], zeile["go_sha256"], zeile["bedient_von"]), ("anfrage", "", ""))
        self.assertFalse(self.gilt(go)[0])
        eintrag = self.letzter("aussen.beginnen_mensch")
        self.assertEqual((eintrag["ergebnis"], eintrag["agent"], eintrag["daten"]["grund"]), ("REFUSED", "cli", "nur_mensch_im_eigenen_terminal"))
        versuche = [e for e in self.kette() if e["art"] == "aussen.beginnen_mensch" and e["daten"]["grund"] == "nur_gruender_terminal"]
        self.assertEqual([(e["agent"], e["herkunft"]) for e in versuche], [(ARCHITEKT, "chat"), (ARCHITEKT, "dauerauftrag:DA-1")])
        self.go(go)  # Gruender im eigenen Terminal
        self.assertTrue(self.gilt(go)[0])

    def test_ausnahmen_der_zielkette_bleiben_bei_gruender_im_terminal(self):
        """0.16.6, OPL-51 (Prüfung des Diffs, Befund 6): Ein Zielkriterium zurückstellen und ein Ziel trotz offenem Muss abnehmen sind Ausnahmen wie das Go
        und bleiben bei Gruender im eigenen Terminal, auch auf sein Wort im Chat (ein Dauerauftrag trägt es ohnehin nicht, Positivliste); im Kern, auch an der
        CLI vorbei."""
        self.erteilt()
        with self.architekt_sitzung():
            self.verweigert(self.firma("planung", "zurueckstellen", "PL-1", "Z-1:k1", "--grund", "Folgeplanung", *self.chat("Stell Z-1:k1 in PL-1 zurück.")),
                            "nur_gruender_terminal")
            self.verweigert(self.firma("planung", "zurueckstellen", "PL-1", "Z-1:k1", "--grund", "Folgeplanung", *self.da()), "ausserhalb_dauerauftrag")
        k = {"agent": ARCHITEKT, "art_akteur": "agent", "fuer": "mensch:gruender", "herkunft": "chat", "beleg": "umgebung", "prozess": "cli", "lauf": "", "sitzung": "",
             "mensch": "", "auftrag": {"art": "chat"}, "architekt_weg": "x"}
        with self.architekt_sitzung(), kern.im_kontext(k):
            self.nein(planung.zurueckstellen_mensch("gruender", "PL-1", "Z-1:k1", "Folgeplanung"), "nur_gruender_terminal")
            # Das Ziel trotz offenem Muss abnehmen ebenso; ohne --trotz bleibt die Zielabnahme auf sein Wort im Chat erlaubt (dort hält das Tor selbst).
            self.verweigert(self.firma("ziel", "abnehmen", "Z-1", "--trotz", "--grund", "kommt später", *self.chat("Nimm Z-1 trotz offenem Muss ab.")),
                            "nur_gruender_terminal")
            # S-382 (D-130, Zeile E16-06): die Zielabnahme ist nur Terminal, auch ohne --trotz.
            self.verweigert(self.firma("ziel", "abnehmen", "Z-1", *self.chat("Nimm Z-1 ab.")), "nur_gruender_terminal")
        self.assertIsNone(self.letzter("planung.zurueckstellen"), "nichts zurückgestellt")
        with self.als(None):  # Gruender im eigenen Terminal
            self.ok(planung.zurueckstellen_mensch("gruender", "PL-1", "Z-1:k1", "Folgeplanung"))
        self.assertEqual(self.letzter("planung.zurueckstellen")["agent"], "mensch:gruender")

    def test_freigabe_auf_gruenders_wort(self):
        """Der meistgenutzte Weg: `freigabe erteilen` hat einen eigenen Parser ohne Standard für --mensch."""
        with self.als("stabs-agent"):
            anfrage = self.ok(freigabe.freigabe_anfragen("aktion", "Etwas tun", "Warum", "R1", "Zurück", "Beleg"))["id"]
        with self.architekt_sitzung():
            self.entschieden(self.firma("freigabe", "erteilen", anfrage, *self.chat(f"Erteil {anfrage}.")))
        eintrag = self.letzter("freigabe.erteilen")
        self.assertEqual((eintrag["ergebnis"], eintrag["agent"], eintrag["fuer"], eintrag["herkunft"], eintrag["auftrag"]["klausel"]),
                         ("DECIDED", ARCHITEKT, "mensch:gruender", "chat", f"Erteil {anfrage}."))
        with self.als("stabs-agent"):
            self.assertEqual(self.ok(freigabe.freigabe_status(anfrage))["status"], "erteilt")

    def test_alles_andere_auf_gruenders_wort(self):
        """Gruenders „1. alles“: mit Chat-Beleg auch, was kein Dauerauftrag trägt, etwa ein Ziel verwerfen oder STOP aufheben. Seit S-444 (k5-WegC) gilt bei
        Außenschritten auch auf sein Wort das Mandat: die Art sonstiges bleibt bei Gruender."""
        sonstiges = self.ok(self.anlegen("stabs-agent", self.story, art="sonstiges"))["id"]
        schritt = self.ok(self.anlegen("stabs-agent", self.story, art="probe"))["id"]
        with self.architekt_sitzung():
            self.verweigert(self.firma("aussen", "ablehnen", sonstiges, "--grund", "nicht nötig", *self.chat("Lehn den Außenschritt ab.")), "nicht_architekt_art")
            self.entschieden(self.firma("aussen", "ablehnen", schritt, "--grund", "nicht nötig", *self.chat("Lehn den Außenschritt ab.")))
            self.entschieden(self.firma("verwerfen", self.story, "--grund", "neu geplant", *self.chat("Verwirf die Story.")))
            self.entschieden(self.firma("start", *self.chat("Heb den STOP auf.")))
            self.verweigert(self.firma("stab", *self.chat("Starte den Stab.")), "nur_gruender_terminal")
            self.verweigert(self.firma("freigabe", *self.chat("Geh die Freigaben durch.")), "nur_gruender_terminal")
        self.assertEqual(self.zeile(sonstiges)["status"], "anfrage")
        zeile = self.zeile(schritt)
        self.assertEqual((zeile["status"], zeile["bedient_von"]), ("abgelehnt", ARCHITEKT))
        for art in ("aussen.ablehnen", "backlog.verwerfen_mensch", "launcher.oeffnen"):
            eintrag = self.letzter(art)
            self.assertEqual((eintrag["agent"], eintrag["fuer"], eintrag["herkunft"], eintrag["auftrag"]["art"]), (ARCHITEKT, "mensch:gruender", "chat", "chat"), art)
            self.assertEqual(nachweis.auskunft_luecken(eintrag), [])


class Guard(GuardTest):
    def test_kein_agent_der_firma_haengt_den_weg_an(self):
        """`Bash(./firma lauf:*)` im Profil ließe `--als architekt` als Argument durch. Der Guard sperrt es, auch abgekürzt; die CLI verweigert es ebenfalls."""
        with self.als("stabs-agent"):
            self.erlaubt(self.bash("./firma lauf a1-autor-1 --auftrag x"))
            self.alle_gesperrt([
                "./firma lauf a1-autor-1 --auftrag x --als architekt --dauerauftrag DA-1", "./firma lauf a1-autor-1 --auftrag x --als=architekt",
                "./firma lauf a1-autor-1 --auftrag x --al architekt", "./firma lauf a1-autor-1 --a architekt --auftrag x",
                "./firma lauf a1-autor-1 --auftrag x --chat-klausel 'Gruender sagt ja' --chat-zeit 2026-11-15T10:00:00 --chat-sitzung s",
                "./firma lauf a1-autor-1 --auftrag x --ch x", "./firma lauf a1-autor-1 --auftrag x --dauerauftrag DA-1", "./firma lauf a1-autor-1 --auftrag x --dauera DA-1",
                "./firma takt --einmal --als architekt", "./firma status --als architekt", "python3 geruest/plattformen/cli.py lauf x --als architekt",
            ], "firma_als_architekt")
            self.gesperrt(self.bash("./firma dauerauftrag erteilen --umfang verwerfen"), "firma_nur_mensch")
            self.gesperrt(self.bash("./firma aussen beginnen AS-1 --als architekt --dauerauftrag DA-1"), "firma_als_architekt")
            self.erlaubt(self.bash("./firma takt --dauer"))
        for agent in (ARCHITEKT, "a1-po"):
            with self.als(agent):
                self.gesperrt(self.bash("./firma story fortsetzen S-1 --grund x --als architekt --dauerauftrag DA-1"))


class Tagesprotokoll(WegTest):
    def an_gruender(self):
        with kern.lesen() as db:
            return kern.zeilen(db.execute("SELECT inhalt, vorgang FROM nachrichten WHERE an = 'gruender' AND vorgang LIKE 'aussen_protokoll:%' ORDER BY rowid"))

    def test_alle_handlungen_mit_herkunft_und_klausel(self):
        tag = datetime(2026, 11, 16, 10, 0, tzinfo=timezone.utc)
        with mock.patch.object(kern, "jetzt", return_value=tag):
            self.erteilt()
            probe = self.ok(self.anlegen("stabs-agent", self.story, art="probe"))["id"]
            werkzeug = self.ok(self.anlegen("stabs-agent", self.story, art="werkzeug"))["id"]
            go = self.ok(self.go_anlegen())["id"]
            probe2 = self.ok(self.anlegen("stabs-agent", self.story, art="review"))["id"]  # S-382: `plan` ist nur Terminal; eigene Art, sonst duplikat
            with self.architekt_sitzung():
                self.entschieden(self.firma("aussen", "ablehnen", probe, "--grund", "nicht nötig", *self.da()))
                self.entschieden(self.firma("aussen", "ablehnen", probe2, "--grund", "nicht nötig", *self.chat(zeit="2026-11-16T09:59:00+00:00")))
                self.verweigert(self.firma("aussen", "beginnen", go, *self.chat("Gib das Go.", zeit="2026-11-16T09:59:30+00:00")), "nur_gruender_terminal")
            with self.als(ARCHITEKT):  # im beauftragten Lauf, Mandat 0.5
                self.ok(aussen.aussenschritt_beginnen(werkzeug))
            self.ok(self.mensch(controlling.plan_setzen_mensch, "gruender", "einheit", "A", "betrieb", 200.0))  # Gruender selbst: nicht im Protokoll
            self.assertEqual(takt._aussen_protokoll(), [])
        with mock.patch.object(kern, "jetzt", return_value=tag + timedelta(days=1)):
            self.assertEqual(takt._aussen_protokoll(), ["2026-11-16"])
            self.assertEqual(takt._aussen_protokoll(), [])
        nachrichten = self.an_gruender()
        self.assertEqual(len(nachrichten), 1)
        text = nachrichten[0]["inhalt"]
        for teil in ("2026-11-16 (UTC), 3 Handlungen unter unternehmensarchitekt",
                     f"{probe} (probe) ablehnen zu {self.story} [dauerauftrag:DA-1]",
                     f"{probe2} (review) ablehnen zu {self.story} [chat {SITZUNG} 2026-11-16T09:59:00+00:00: „{KLAUSEL}“]",
                     f"{werkzeug} (werkzeug) beginnen zu {self.story} [lauf:run-test]",
                     "Dazu 1 Weigerungen"):
            self.assertIn(teil, text)
        self.assertNotIn("Gib das Go.", text)
        protokoll = self.letzter("takt.aussen_protokoll")
        self.assertEqual((protokoll["agent"], protokoll["daten"]["anzahl"], protokoll["daten"]["aussenschritte"]), ("takt", 3, sorted([probe, probe2, werkzeug])))

    def test_lange_tage_werden_gekuerzt(self):
        tag = datetime(2026, 11, 16, 10, 0, tzinfo=timezone.utc)
        with mock.patch.object(kern, "jetzt", return_value=tag), self.als(ARCHITEKT):
            for nummer in range(takt.PROTOKOLL_ZEILEN + 3):
                kern.nachweis("probe.handlung", {"id": f"X-{nummer}"})
        with mock.patch.object(kern, "jetzt", return_value=tag + timedelta(days=1)):
            self.assertEqual(takt._aussen_protokoll(), ["2026-11-16"])
        text = self.an_gruender()[0]["inhalt"]
        self.assertIn(f"{takt.PROTOKOLL_ZEILEN + 3} Handlungen", text)
        self.assertIn("und 3 weitere in der Nachweiskette", text)
        self.assertIn("probe.handlung X-0 [lauf:run-test]", text)
        self.assertNotIn(f"X-{takt.PROTOKOLL_ZEILEN} ", text)


class Lauf(LauferTest, WegTest):
    def test_lauf_auf_gruenders_wort_traegt_den_auftrag_durch_den_launcher(self):
        self.budget()
        with self.architekt_sitzung():
            code, text = self.firma("lauf", "a1-autor-1", "--auftrag", "Prüf die Anleitung", *self.chat("Starte einen Lauf des Autors."))
        self.assertEqual(code, 0, text)
        zeilen = [e for e in self.kette() if e["art"] in ("launcher.lauf_angenommen", "launcher.lauf")]
        self.assertEqual([e["art"] for e in zeilen], ["launcher.lauf_angenommen", "launcher.lauf"])
        for eintrag in zeilen:
            self.assertEqual((eintrag["fuer"], eintrag["herkunft"], eintrag["auftrag"]["art"], eintrag["auftrag"]["klausel"]),
                             (ARCHITEKT, "chat", "chat", "Starte einen Lauf des Autors."), eintrag["art"])
            self.assertEqual(nachweis.auskunft_luecken(eintrag), [])
        self.assertEqual([e["agent"] for e in zeilen], ["launcher", "a1-autor-1"])
        with self.architekt_sitzung():  # den Architekten selbst beauftragen: Weg gruender, für Gruender
            code, text = self.firma("lauf", "architekt", "--auftrag", "Prüf das Mandat", "--weg", "gruender", *self.chat("Beauftrage den Architekten im Lauf."))
        self.assertEqual(code, 0, text)
        self.assertEqual(self.letzter("launcher.architekt_auftrag")["auftrag"]["art"], "chat")
        # Der Lauf steht unter `launcher` und dem Agenten, nicht unter dem Architekten: Das Tagesprotokoll nennt ihn trotzdem, je Aufruf einmal.
        with mock.patch.object(kern, "jetzt", return_value=kern.jetzt() + timedelta(days=1)):
            self.assertEqual(len(takt._aussen_protokoll()), 1)
        with kern.lesen() as db:
            inhalt = db.execute("SELECT inhalt FROM nachrichten WHERE an = 'gruender' AND vorgang LIKE 'aussen_protokoll:%'").fetchone()[0]
        self.assertEqual(inhalt.count("„Starte einen Lauf des Autors.“"), 1, inhalt)
        self.assertIn("launcher.lauf_angenommen", inhalt)
        self.assertIn("„Beauftrage den Architekten im Lauf.“", inhalt)


class MandatImLauf(WegTest):
    def test_mandat_0_5_im_beauftragten_lauf_steht_unter_dem_architekten_mit_beleg_launcher(self):
        """Unverändert aus 0.13.0, mit Teil K1: Führt der Launcher den Lauf (`prozess.json`), trägt die Bedienung `beleg: launcher` und `herkunft: lauf:<run>`."""
        schritt = self.ok(self.anlegen("stabs-agent", self.story, art="messung"))["id"]
        ordner = self.home / "laufzeit" / "laeufe" / "run-test"
        ordner.mkdir(parents=True, exist_ok=True)
        (ordner / "prozess.json").write_text(json.dumps({"run": "run-test", "agent": ARCHITEKT, "launcher_pid": os.getpid(),
                                                         "launcher_start_genau": launcher.prozess_start(os.getpid())}), encoding="utf-8")  # R1-2, U17d: der Test ist der Launcher
        with self.als(ARCHITEKT):
            self.ok(aussen.aussenschritt_ablehnen(schritt, "Seite noch nicht online"))
        eintrag = self.letzter("aussen.ablehnen")
        self.assertEqual((eintrag["agent"], eintrag["art_akteur"], eintrag["beleg"], eintrag["herkunft"], eintrag["fuer"], eintrag["auftrag"]),
                         (ARCHITEKT, "agent", "launcher", "lauf:run-test", "", ""))
        self.assertEqual(nachweis.auskunft_luecken(eintrag), [])


class Migration(WegTest):
    def test_migration_von_schema_12_legt_dauerauftraege_an(self):
        """Eine Firma mit Schema 12 (0.13.0) bekommt beim ersten Öffnen die Tabelle `dauerauftraege`. Bestehende Zeilen bleiben."""
        self.assertEqual(kern.USER_VERSION_ALT, 16)  # 0.16.3, Teil 2: Schema 15 (messlaeufe.auswahl); 0.16.6, OPL-51: Schema 16
        pfad = kern.db_pfad()
        if pfad.exists():
            pfad.unlink()
        for rest in (pfad.with_name(pfad.name + "-wal"), pfad.with_name(pfad.name + "-shm")):
            rest.unlink(missing_ok=True)
        alt = sqlite3.connect(pfad)
        alt.executescript(kern.SCHEMA)
        alt.execute("DROP TABLE dauerauftraege")
        alt.execute("INSERT INTO takt_versuche VALUES ('umsetzung::S-1', 'umsetzung|1|t', 4, 1)")
        alt.execute("INSERT INTO zaehler (name, wert) VALUES ('AS', 7)")
        alt.execute("PRAGMA user_version=12")
        alt.commit()
        alt.close()
        with kern.lesen() as db:
            self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], 16)  # 0.16.3, Teil 2: Schema 15; 0.16.6, OPL-51: Schema 16
            spalten = [z["name"] for z in db.execute("PRAGMA table_info(dauerauftraege)")]
            bestand = [tuple(z) for z in db.execute("SELECT * FROM takt_versuche")]
            self.assertEqual(db.execute("SELECT COUNT(*) FROM dauerauftraege").fetchone()[0], 0)
            self.assertEqual(db.execute("SELECT wert FROM zaehler WHERE name = 'AS'").fetchone()[0], 7)
        self.assertEqual(spalten, ["id", "umfang", "von", "beginn", "ende", "notiz", "erteilt", "widerrufen", "widerruf_von", "widerruf_grund",
                                   "akteur", "widerruf_akteur",  # S-415: Schritt 010 hängt die Akteurspalten an
                                   "herkunft", "widerruf_herkunft"])  # S-416: Schritt 011 die Herkunftsspalten
        self.assertEqual(bestand, [("umsetzung::S-1", "umsetzung|1|t", 4, 1)])
        self.assertEqual(self.erteilt(), "DA-1")  # nach dem Update trägt Gruender DA-1 ein
        with self.architekt_sitzung():
            self.verweigert(self.firma("freigabe", "erteilen", "A-1", *self.da()), "ausserhalb_dauerauftrag")  # S-382: `plan` ist nur Terminal
