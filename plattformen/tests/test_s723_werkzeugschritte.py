"""S-723 (Z-38 A-k5, SV-14, Träger k5-Werkzeug; Feature F-176): drei Werkzeugschritte des Architekten ohne den Gründer (Zielentwurf 20261122T1700, Z. 421 bis 424).

k1 (a) Z. 422 „Git-Zustand im Produkt richten (3.9)“: `S723GitRichten`; (b) Z. 423 „Story von Hand integrieren (6.5, lokal)“: `S723Integrieren`; (c) Z. 424
„Übernahme-Paket bauen (6.6)“: `S723Uebernahme`. Z. 1452 (git push und PR innerhalb eines Werkzeugschritts vom Guard verweigert): `S723Guard`, je Schritt ein
Test, dazu je Schritt einer im Kontext, in dem der Schritt läuft (Session des Architekten außerhalb der Firma, `test_s723_befund_guard_*`). Z. 1458 (Handlungsliste und k11-widerruf mit Widerrufstest): die Widerrufstests `test_s723_<teil>_widerruf` stehen in
internes Dokument, die Handlungen in tests/test_kette_felder.py. Rechte-Teil (Entscheidung des Gründers 03.12.): Je Teil ein
eigener Schalter des Gründers (`werkzeugschritt.BEFUGNISSE`), ausgeliefert aus, `S723Schalter`; eingeschaltet wird nur in der Fixture über den Weg des
Gründers im eigenen Terminal. Wer handelt (A3), Werkzeugschritt (A4), Grundlage (A5) und Weg C (A6): `S723Weg`.
Am alten Stand fehlt `werkzeugschritt`: Jeder Test dieser Datei ist dort rot."""
import ast
import contextlib
import contextvars
import io
import json
import os
import subprocess
import sys
import tempfile
from contextlib import contextmanager
from pathlib import Path
from unittest import mock

from hilfe import PLATTFORMEN_ORDNER
from test_guard import GuardTest
from test_handlung_weg import architekt
from test_prueflauf import GIT_ENV, GIT_ICH, PRODUKT, PrueflaufTest

import aussen
import cli
import dauerauftrag
import integration
import kern
import nachweis
import werkzeugschritt

ARCHITEKT = "unternehmensarchitekt"
GRUND = "Entscheidung des Gründers 03.12., Werkzeugschritte des Architekten"
UMFANG = ["aussen.beginnen", "aussen.abschliessen"]
ANDERE = ("stabs-agent", "einheit-a-po", "a1-po", "a1-autor-1")
KLAUSEL = "Integrier die Story in den Hauptzweig."


class Wege:
    """Hilfen ohne Tests: der Weg des Architekten, der Dauerauftrag, der Werkzeugschritt und die Schalter des Gründers."""

    @contextmanager
    def architekt_sitzung(self, **dazu):
        """Die Session des Architekten (wie test_architektweg.WegTest): Claude Code außerhalb der Firma, ohne Agentenvariable der Firma, mit CLAUDECODE."""
        werte = {k: v for k, v in os.environ.items() if k not in ("COASE_AGENT", "COASE_RUN", "COASE_INSTANZ", "COASE_SITZUNG")}
        with mock.patch.dict(os.environ, {**werte, "CLAUDECODE": "1", **dazu}, clear=True), kern.im_kontext(None):
            yield

    def firma(self, *argumente):
        ausgabe = io.StringIO()
        with contextlib.redirect_stdout(ausgabe):
            code = contextvars.copy_context().run(cli.main, list(argumente))
        return code, ausgabe.getvalue()

    def architekt_ruft(self, *argumente):
        with self.architekt_sitzung():
            return self.firma(*argumente)

    def verweigert(self, antwort, grund):
        code, text = antwort
        self.assertEqual(code, 1, text)
        self.assertTrue(text.startswith(f"REFUSED {grund}"), text)
        return json.loads(text.split("\n", 1)[1]) if "\n" in text.strip() else {}

    def entschieden(self, antwort):
        code, text = antwort
        self.assertEqual(code, 0, text)
        self.assertTrue(text.startswith("DECIDED"), text)
        return json.loads(text.split("\n", 1)[1])

    def erteilt(self):
        with self.als(None):
            return self.ok(dauerauftrag.erteilen_mensch("gruender", UMFANG))["id"]

    def schritt(self, art="werkzeug", ziel=None):
        ziel = ziel or self.ziel_bereit()
        with self.als("stabs-agent"):
            return self.ok(aussen.aussenschritt_anlegen(art, ziel, f"Zweck {art}", "Erwartet", wirkung="keine"))["id"]

    def begonnen(self, da=None):
        """Ein Werkzeugschritt, den der Architekt unter dem Dauerauftrag `da` begonnen hat (A4, A5). Liefert (Außenschritt, Dauerauftrag)."""
        da = da or self.erteilt()
        kennung = self.schritt()
        self.entschieden(self.architekt_ruft("aussen", "beginnen", kennung, "--als", "architekt", "--dauerauftrag", da))
        return kennung, da

    @staticmethod
    def im(schritt, da):
        return ("--als", "architekt", "--dauerauftrag", da, "--werkzeugschritt", schritt)

    def schalten(self, befugnis, an=True, grund=GRUND, mensch="gruender"):
        with self.als(None):
            return (werkzeugschritt.einschalten_mensch if an else werkzeugschritt.ausschalten_mensch)(mensch, befugnis, grund)

    def ein(self, befugnis):
        return self.ok(self.schalten(befugnis))["id"]

    def aus(self, befugnis):
        return self.ok(self.schalten(befugnis, an=False, grund="Befund"))["id"]

    def schalter(self, befugnis):
        with kern.lesen() as db:
            return werkzeugschritt.schalter(db, befugnis)

    def zahl(self, befehl):
        with kern.lesen() as db:
            return db.execute(befehl).fetchone()[0]

    def pruefe_eintrag(self, art, schritt, da, schalter):
        """k12 (A5): Akteur die Rolle des Architekten für `mensch:gruender`, nie `mensch:gruender`; Grundlage der Dauerauftrag; Ziel; Zeit; Weg D."""
        eintrag = self.letzter(art)
        self.assertEqual((eintrag["ergebnis"], eintrag["agent"], eintrag["art_akteur"], eintrag["fuer"], eintrag["herkunft"], eintrag["wie"]["weg"]),
                         ("DECIDED", ARCHITEKT, "agent", "mensch:gruender", f"dauerauftrag:{da}", "dauerauftrag"))
        self.assertEqual((eintrag["auftrag"]["art"], eintrag["auftrag"]["id"], eintrag["auftrag"]["werkzeugschritt"]), ("dauerauftrag", da, schritt))
        self.assertEqual((eintrag["daten"]["werkzeugschritt"], eintrag["daten"]["dauerauftrag"], eintrag["daten"]["schalter"]), (schritt, da, schalter))
        self.assertTrue(eintrag["daten"]["ziel"].startswith("Z-"))
        self.assertTrue(eintrag["ts"])
        self.assertEqual(nachweis.auskunft_luecken(eintrag), [])
        return eintrag


class Aufbau(Wege, PrueflaufTest):
    def setUp(self):
        super().setUp()
        self.repo = self.produkt()

    def kopf(self, ordner=None):
        return self.git(ordner or self.repo, "rev-parse", "HEAD")

    def abgenommen(self, dateien=None):
        story = self.story_bereit()
        ordner = self.berichten(story, dateien or {"a.txt": "A\n"})
        with kern.transaktion() as db:  # wie test_integration: abgenommen, nie im Hauptzweig
            db.execute("UPDATE eintraege SET status = 'abgenommen' WHERE id = ?", (story,))
        return story, ordner

    def origin(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        ziel = f"{temp.name}/origin.git"
        subprocess.run(["git", "clone", "--quiet", "--bare", str(self.repo), ziel], check=True, capture_output=True, env=GIT_ENV)
        self.git(self.repo, "remote", "add", "origin", ziel)
        self.git(self.repo, "fetch", "--quiet", "origin")
        return ziel


class S723Schalter(Aufbau):
    def test_s723_aus_bleibt_aus(self):
        """Ausgeliefert: keine Zeile je Befugnis, also aus. Mit gültigem Werkzeugschritt und Dauerauftrag verweigert jeder der drei Schritte
        `werkzeugschritt_aus` mit der Befugnis, vor jeder Prüfung des Schritts (auch mit Angaben, die es nicht gibt); nichts ändert sich."""
        self.assertEqual(werkzeugschritt.BEFUGNISSE, ("git_richten", "integrieren", "uebernahme"))
        self.assertEqual(self.zahl("SELECT COUNT(*) FROM werkzeugschritt_schalter"), 0)
        for befugnis in (*werkzeugschritt.BEFUGNISSE, "gibt_es_nicht"):
            self.assertIsNone(self.schalter(befugnis))
        story, _ = self.abgenommen()
        schritt, da = self.begonnen()
        vorher, ab = self.kopf(), len(self.kette())
        self.git(self.repo, "checkout", "--quiet", "--detach")
        for befehl, befugnis in ((("produkt", "richten", PRODUKT, "--anlass", "kein_hauptzweig", "--zweig", "main"), "git_richten"),
                                 (("produkt", "integrieren", story), "integrieren"), (("produkt", "uebernahme", "Z-1"), "uebernahme")):
            for angaben in (self.im(schritt, da), self.im("AS-99", "DA-9")):
                with self.subTest(befehl=befehl, angaben=angaben):
                    self.assertEqual(self.verweigert(self.architekt_ruft(*befehl, *angaben), "werkzeugschritt_aus")["befugnis"], befugnis)
        self.assertEqual((self.kopf(), integration.hauptzweig(PRODUKT)), (vorher, None))
        self.assertFalse((kern.laufzeit() / "uebernahme").exists())
        self.assertEqual([e for e in self.kette()[ab:] if e["ergebnis"] == "DECIDED"], [])

    def test_s723_gruender_schaltet_ein_und_aus(self):
        """Nur der Gründer im eigenen Terminal schaltet, mit Grund; der Grund steht nicht in der Kette. Die Schalter sind getrennt. Ein Stand, der nicht genau
        `an` ist, gilt als aus."""
        kennung = self.ein(werkzeugschritt.INTEGRIEREN)
        self.assertTrue(kennung.startswith("WSS-"))
        self.assertEqual(self.schalter(werkzeugschritt.INTEGRIEREN), kennung)
        self.assertIsNone(self.schalter(werkzeugschritt.UEBERNAHME), "die Schalter sind getrennt")
        eintrag = self.letzter("werkzeugschritt.einschalten")
        self.assertEqual((eintrag["agent"], eintrag["daten"]["befugnis"], eintrag["daten"]["stand"]), ("mensch:gruender", "integrieren", "an"))
        self.assertNotIn(GRUND, json.dumps(eintrag["daten"], ensure_ascii=False))
        self.assertEqual(nachweis.auskunft_luecken(eintrag), [])
        self.aus(werkzeugschritt.INTEGRIEREN)
        self.assertIsNone(self.schalter(werkzeugschritt.INTEGRIEREN))
        self.assertEqual(self.letzter("werkzeugschritt.ausschalten")["agent"], "mensch:gruender")
        for grund in ("", "  ", None):
            with self.subTest(grund=grund):
                self.nein(self.schalten(werkzeugschritt.INTEGRIEREN, grund=grund), "pflichtfeld_leer:grund")
        self.nein(self.schalten(werkzeugschritt.INTEGRIEREN, grund="x" * (werkzeugschritt.GRUND_MAX + 1)), "text_zu_lang:grund")
        self.nein(self.schalten("alles"), "schalter_unbekannt")
        self.ein(werkzeugschritt.UEBERNAHME)
        for stand in ("AN", "an ", "ein", ""):
            with self.subTest(stand=stand), kern.transaktion() as db:
                db.execute("INSERT INTO werkzeugschritt_schalter (id, befugnis, stand, grund, mensch, ts) VALUES (?, 'uebernahme', ?, 'g', 'gruender', ?)",
                           (f"WSS-9{len(stand)}{stand.strip()}", stand, kern.jetzt_iso()))
            self.assertIsNone(self.schalter(werkzeugschritt.UEBERNAHME))

    def test_s723_einschalten_ueber_die_cli_im_eigenen_terminal(self):
        with self.als(None):
            self.entschieden(self.firma("werkzeugschritt", "schalten", "git_richten", "an", "--grund", GRUND, "--mensch", "gruender"))
        self.assertIsNotNone(self.schalter(werkzeugschritt.GIT_RICHTEN))
        with self.als(None):
            self.entschieden(self.firma("werkzeugschritt", "schalten", "git_richten", "aus", "--grund", "Befund", "--mensch", "gruender"))
            self.assertEqual(self.firma("werkzeugschritt", "schalten", "git_richten", "--grund", "g", "--mensch", "gruender"), (2, "REFUSED stand_noetig\n"))
        self.assertIsNone(self.schalter(werkzeugschritt.GIT_RICHTEN))

    def test_s723_kein_agentenweg_setzt_den_schalter(self):
        """Weder der Weg des Architekten (Chat, Dauerauftrag, Vollmacht) noch eine Sitzung, ein Agent der Firma im Lauf, das Sparring oder ein Wert in der
        Konfiguration schalten ein oder aus: `nur_gruender_terminal`, vor jeder anderen Prüfung."""
        for aufruf in (werkzeugschritt.einschalten_mensch, werkzeugschritt.ausschalten_mensch):
            for befugnis in werkzeugschritt.BEFUGNISSE:
                for art in ("chat", "dauerauftrag", "vollmacht"):
                    with self.subTest(aufruf=aufruf.__name__, befugnis=befugnis, art=art), kern.im_kontext(architekt(art)):
                        self.assertEqual(self.nein(aufruf("gruender", befugnis, GRUND), "nur_gruender_terminal")["daten"]["weg"], "architektenweg")
                for agent in (ARCHITEKT, *ANDERE):
                    with self.subTest(aufruf=aufruf.__name__, befugnis=befugnis, agent=agent), self.als(agent):
                        self.assertEqual(self.nein(aufruf("gruender", befugnis, GRUND), "nur_gruender_terminal")["daten"]["weg"], "agent")
                with self.als_sitzung("stabs-agent"), mock.patch.dict(os.environ, {"COASE_SITZUNG": "s-723"}):
                    self.assertEqual(self.nein(aufruf("gruender", befugnis, GRUND), "nur_gruender_terminal")["daten"]["weg"], "sitzung")
                with self.als(None):
                    self.nein(aufruf("sparring", befugnis, GRUND), "nur_gruender_terminal")
        self.verweigert(self.architekt_ruft("werkzeugschritt", "schalten", "integrieren", "an", "--grund", GRUND), "nur_gruender_terminal")
        self.verweigert(self.architekt_ruft("werkzeugschritt", "schalten", "integrieren", "an", "--grund", GRUND, "--als", "architekt", "--chat-klausel",
                                            "Schalt ein.", "--chat-zeit", kern.jetzt_iso(), "--chat-sitzung", "s-1"), "nur_gruender_terminal")
        kern.konfiguration_setzen(werkzeugschritt_schalter="an", git_richten="an", integrieren="an", uebernahme="an")
        for befugnis in werkzeugschritt.BEFUGNISSE:
            self.assertIsNone(self.schalter(befugnis))
        self.assertEqual(self.zahl("SELECT COUNT(*) FROM werkzeugschritt_schalter"), 0)
        self.assertEqual([e for e in self.kette() if e["art"] == "werkzeugschritt.einschalten" and e["ergebnis"] == "DECIDED"], [])

    @contextmanager
    def ohne_terminal(self, **dazu):
        """Ein Aufruf wie aus einem Skript: der Mensch an der CLI ohne Agentenvariable, ohne Sitzung, ohne Weg des Architekten, aber ohne Terminal (Testnaht
        `terminal: False`, wie `hilfe.FirmaTest.als(None)` mit `True`). `dazu`: Variablen, an denen `kern.terminal_fehlt` das Fehlen erkennt."""
        werte = {k: v for k, v in os.environ.items() if k not in ("COASE_AGENT", "COASE_RUN", "COASE_INSTANZ", "COASE_SITZUNG", "CLAUDECODE")}
        marke = kern._TESTNAHT.set({"terminal": False})
        try:
            with mock.patch.dict(os.environ, {**werte, **dazu}, clear=True), kern.im_kontext(kern.plattform_kontext("cli")):
                yield
        finally:
            kern._TESTNAHT.reset(marke)

    def test_s723_befund_kein_terminal_setzt_den_schalter_nicht(self):
        """Befund (Nachbesserung): der Zweig `kein_terminal` von `handlung_weg.nur_gruender_terminal` (PRÜF-REGELN Punkt 1, CLI ohne Terminalbindung). Ohne
        Terminal, aber sonst wie der Gründer (`--mensch gruender`, kein COASE_AGENT, keine Sitzung, kein `--als`), verweigern Funktion und CLI
        `nur_gruender_terminal` mit `weg: kein_terminal`, ein- wie ausschalten, je Befugnis; es entsteht keine Zeile. Prüfte `_schalten` nur Weg des
        Architekten, Sitzung und Agent, käme dieser Aufruf an der Bindung vorbei: Dann wäre der Grund ein anderer oder der Schalter an."""
        self.ein(werkzeugschritt.UEBERNAHME)  # ein Schalter an: auch das Ausschalten ohne Terminal bleibt verweigert
        zeilen = self.zahl("SELECT COUNT(*) FROM werkzeugschritt_schalter")
        for dazu, fehlt in (({}, "testnaht"), ({"CLAUDECODE": "1"}, "umgebung:CLAUDECODE"), ({"COASE_RUN": "skript-1"}, "umgebung:COASE_RUN")):
            with self.ohne_terminal(**dazu):
                self.assertEqual(kern.terminal_fehlt(), fehlt)
                for aufruf in (werkzeugschritt.einschalten_mensch, werkzeugschritt.ausschalten_mensch):
                    for befugnis in werkzeugschritt.BEFUGNISSE:
                        with self.subTest(fehlt=fehlt, aufruf=aufruf.__name__, befugnis=befugnis):
                            antwort = self.nein(aufruf("gruender", befugnis, GRUND), "nur_gruender_terminal")
                            self.assertEqual((antwort["grund"], antwort["daten"]["weg"]), ("nur_gruender_terminal", "kein_terminal"))
                for stand in ("an", "aus"):
                    with self.subTest(fehlt=fehlt, cli=stand):
                        daten = self.verweigert(self.firma("werkzeugschritt", "schalten", "uebernahme", stand, "--grund", GRUND, "--mensch", "gruender"),
                                                "nur_gruender_terminal")
                        self.assertEqual(daten["weg"], "kein_terminal")
        self.assertEqual(self.zahl("SELECT COUNT(*) FROM werkzeugschritt_schalter"), zeilen)
        self.assertIsNotNone(self.schalter(werkzeugschritt.UEBERNAHME))
        for befugnis in (werkzeugschritt.GIT_RICHTEN, werkzeugschritt.INTEGRIEREN):
            self.assertIsNone(self.schalter(befugnis))
        self.assertEqual(len([e for e in self.kette() if e["art"] in ("werkzeugschritt.einschalten", "werkzeugschritt.ausschalten")
                              and e["ergebnis"] == "DECIDED"]), 1)


class S723Weg(Aufbau):
    """A3 bis A6: nur der Architekt, nur im Werkzeugschritt, nur unter dem Dauerauftrag, unter dem er ihn begonnen hat; der Weg C bleibt, wie er ist."""

    def setUp(self):
        super().setUp()
        self.story, self.ordner = self.abgenommen()
        self.ein(werkzeugschritt.INTEGRIEREN)

    def integrieren(self, *angaben):
        return self.architekt_ruft("produkt", "integrieren", self.story, *angaben)

    def unveraendert(self, vorher):
        self.assertEqual(self.kopf(), vorher)
        self.assertEqual([e for e in self.kette() if e["art"] in ("werkzeugschritt.integrieren", "integration.vorspulen") and e["ergebnis"] == "DECIDED"], [])

    def test_s723_negativ_andere_rollen(self):
        """A3: Stab, E-PO, T-PO und alle anderen Rollen der Firma bleiben verweigert, an der CLI und an der Funktion."""
        schritt, da = self.begonnen()
        vorher = self.kopf()
        for agent in (*ANDERE, ARCHITEKT):
            with self.subTest(agent=agent), self.als(agent):
                self.verweigert(self.firma("produkt", "integrieren", self.story, *self.im(schritt, da)), "architekt_nur_ausserhalb_der_firma")
                self.nein(werkzeugschritt.integrieren(self.story), "nur_architekt")
                self.nein(werkzeugschritt.uebernahme("Z-1"), "nur_architekt")
                self.nein(werkzeugschritt.git_richten(PRODUKT, "kein_hauptzweig", "main"), "nur_architekt")
        with self.als(None):
            self.nein(werkzeugschritt.integrieren(self.story), "nur_architekt")
        with self.architekt_sitzung(COASE_SITZUNG="s-1"):
            self.verweigert(self.firma("produkt", "integrieren", self.story, *self.im(schritt, da)), "architekt_nur_ausserhalb_der_firma")
        with self.architekt_sitzung():
            os.environ.pop("CLAUDECODE")
            self.verweigert(self.firma("produkt", "integrieren", self.story, *self.im(schritt, da)), "architekt_nur_aus_claude_sitzung")
        self.verweigert(self.integrieren("--werkzeugschritt", schritt, "--dauerauftrag", da), "nur_architekt")  # ohne --als
        self.verweigert(self.integrieren(*self.im(schritt, da), "--mensch", "sparring"), "architekt_nur_fuer_gruender")
        self.unveraendert(vorher)

    def test_s723_negativ_grundlage(self):
        """A5, A6: Im Werkzeugschritt nur der Dauerauftrag, keine Chat-Klausel, keine Vollmacht; ohne Grundlage verweigert."""
        schritt, da = self.begonnen()
        vorher = self.kopf()
        chat = ("--chat-klausel", KLAUSEL, "--chat-zeit", kern.jetzt_iso(), "--chat-sitzung", "s-1")
        self.verweigert(self.integrieren("--als", "architekt", "--werkzeugschritt", schritt, *chat), "grundlage_unzulaessig")
        self.verweigert(self.integrieren(*self.im(schritt, da), *chat), "grundlage_unzulaessig")
        self.verweigert(self.integrieren(*self.im(schritt, da), "--vollmacht", "--grund", "g"), "grundlage_unzulaessig")
        self.verweigert(self.integrieren("--als", "architekt", "--werkzeugschritt", schritt), "grundlage_fehlt")
        self.verweigert(self.architekt_ruft("produkt", "abgleichen", PRODUKT, *self.im(schritt, da)), "werkzeugschritt_handlung_unbekannt")
        # S-724: `produkt anlegen` ist seither ein Werkzeugschritt mit eigenem Schalter (produkt_anlegen), ausgeliefert aus: weiter verweigert
        self.verweigert(self.architekt_ruft("produkt", "anlegen", "neu", *self.im(schritt, da)), "werkzeugschritt_aus")
        self.unveraendert(vorher)

    def test_s723_negativ_ohne_werkzeugschritt(self):
        """A4: Jede Handlung verlangt am Aufruf einen Außenschritt der Art werkzeug, den der Architekt unter dem genannten Dauerauftrag begonnen hat."""
        da = self.erteilt()
        vorher = self.kopf()
        offen = self.schritt()
        probe = self.schritt("probe")
        self.entschieden(self.architekt_ruft("aussen", "beginnen", probe, "--als", "architekt", "--dauerauftrag", da))
        im_lauf = self.schritt()
        with self.als(ARCHITEKT):
            self.ok(aussen.aussenschritt_beginnen(im_lauf))
        von_gruender = self.schritt()
        with self.als(None):
            self.ok(aussen.beginnen_mensch("gruender", von_gruender))
        for kennung, grund in (("", "werkzeugschritt_fehlt"), ("x", "werkzeugschritt_fehlt"), ("AS-99", "werkzeugschritt_unbekannt"),
                               (probe, "kein_werkzeugschritt"), (offen, "werkzeugschritt_nicht_begonnen"),
                               (von_gruender, "werkzeugschritt_nicht_vom_architekten"), (im_lauf, "werkzeugschritt_ohne_dauerauftrag")):
            with self.subTest(grund=grund):
                if kennung:
                    self.verweigert(self.integrieren(*self.im(kennung, da)), grund)
                else:
                    self.verweigert(self.integrieren("--als", "architekt", "--dauerauftrag", da), "ausserhalb_dauerauftrag")  # ohne: der Weg wie bisher
        schritt, _ = self.begonnen(da)
        zweiter = self.erteilt()
        self.verweigert(self.integrieren(*self.im(schritt, zweiter)), "dauerauftrag_anderer")
        self.entschieden(self.architekt_ruft("aussen", "abschliessen", schritt, "--notiz", "fertig", "--als", "architekt", "--dauerauftrag", da))
        self.verweigert(self.integrieren(*self.im(schritt, da)), "werkzeugschritt_nicht_begonnen")
        weiter, _ = self.begonnen(da)
        with self.als(None):
            self.ok(dauerauftrag.widerrufen_mensch("gruender", da, "Befund"))
        self.verweigert(self.integrieren(*self.im(weiter, da)), "dauerauftrag_widerrufen")
        self.unveraendert(vorher)

    def test_s723_weg_c_bleibt_unveraendert(self):
        """A6: Ohne `--werkzeugschritt` bleibt der Weg C (`--als architekt` mit Chat-Klausel) wie er ist, ohne Schalter; der Dauerauftrag trägt die Handlung
        dort weiter nicht (`dauerauftrag.HANDLUNGEN` bleibt)."""
        self.aus(werkzeugschritt.INTEGRIEREN)
        self.assertNotIn("produkt.integrieren", dauerauftrag.HANDLUNGEN)
        da = self.erteilt()
        self.verweigert(self.integrieren("--als", "architekt", "--dauerauftrag", da), "ausserhalb_dauerauftrag")
        self.entschieden(self.integrieren("--als", "architekt", "--chat-klausel", KLAUSEL, "--chat-zeit", kern.jetzt_iso(), "--chat-sitzung", "s-1"))
        self.assertEqual(self.kopf(), self.kopf(self.ordner))
        self.assertEqual(self.letzter("integration.vorspulen")["herkunft"], "chat")
        self.assertEqual([e for e in self.kette() if e["art"] == "werkzeugschritt.integrieren" and e["ergebnis"] == "DECIDED"], [])


class S723GitRichten(Aufbau):
    """k1 (a), Z. 422 „Git-Zustand im Produkt richten (3.9)“, E1: nur die Anlässe vorgang_offen und kein_hauptzweig, ohne Datenverlust."""

    def setUp(self):
        super().setUp()
        self.kennung = self.ein(werkzeugschritt.GIT_RICHTEN)
        self.schritt_id, self.da = self.begonnen()

    def richten(self, *angaben, produkt=PRODUKT):
        return self.architekt_ruft("produkt", "richten", produkt, *angaben, *self.im(self.schritt_id, self.da))

    def konflikt(self, dazu=None):
        """Ein offener Merge in produkte/<produkt>: MERGE_HEAD steht, README.md mit Konfliktmarken. `dazu`: weitere Dateien der Seite, die git ohne Konflikt
        zusammenführt und selbst vormerkt."""
        self.git(self.repo, "switch", "--quiet", "-c", "seite")
        (self.repo / "README.md").write_text("seite\n", encoding="utf-8")
        for name, inhalt in (dazu or {}).items():
            (self.repo / name).write_text(inhalt, encoding="utf-8")
            self.git(self.repo, "add", name)
        self.git(self.repo, *GIT_ICH, "commit", "--quiet", "-am", "seite")
        self.git(self.repo, "switch", "--quiet", "main")
        (self.repo / "README.md").write_text("main\n", encoding="utf-8")
        self.git(self.repo, *GIT_ICH, "commit", "--quiet", "-am", "main")
        lauf = subprocess.run(["git", "-C", str(self.repo), *GIT_ICH, "merge", "--quiet", "seite"], capture_output=True, text=True, env=GIT_ENV,
                              stdin=subprocess.DEVNULL)
        self.assertNotEqual(lauf.returncode, 0)
        self.assertTrue((self.repo / ".git" / "MERGE_HEAD").exists())

    def test_s723_git_richten_kein_hauptzweig(self):
        """Losgelöster HEAD: Der Architekt checkt den lokalen Zweig aus, der den HEAD enthält; der Arbeitsbaum ist sauber, kein Commit geht verloren."""
        kopf = self.kopf()
        self.git(self.repo, "checkout", "--quiet", "--detach")
        self.assertIsNone(integration.hauptzweig(PRODUKT))
        daten = self.entschieden(self.richten("--anlass", "kein_hauptzweig", "--zweig", "main"))
        self.assertEqual((integration.hauptzweig(PRODUKT), self.kopf(), daten["kopf_vorher"], daten["kopf_nachher"]), ("main", kopf, kopf, kopf))
        eintrag = self.pruefe_eintrag("werkzeugschritt.git_richten", self.schritt_id, self.da, self.kennung)
        self.assertEqual((eintrag["daten"]["produkt"], eintrag["daten"]["anlass"], eintrag["daten"]["zweig"]), (PRODUKT, "kein_hauptzweig", "main"))
        self.verweigert(self.richten("--anlass", "kein_hauptzweig", "--zweig", "main"), "kein_anlass")

    def test_s723_git_richten_vorgang_offen(self):
        """Offener Merge: Der Architekt bricht ihn ab (`merge --abort`); HEAD, Zweig und Arbeitsbaum stehen danach wie vor dem Merge."""
        self.konflikt()
        kopf = self.kopf()
        daten = self.entschieden(self.richten("--anlass", "vorgang_offen"))
        self.assertEqual((daten["vorgang"], daten["befehl"]), ("MERGE_HEAD", "merge --abort"))
        self.assertFalse((self.repo / ".git" / "MERGE_HEAD").exists())
        self.assertEqual((self.kopf(), integration.hauptzweig(PRODUKT), self.git(self.repo, "status", "--porcelain")), (kopf, "main", ""))
        self.assertEqual((self.repo / "README.md").read_text(encoding="utf-8"), "main\n")
        self.assertEqual(self.git(self.repo, "rev-parse", "--verify", "-q", "refs/heads/seite") != "", True, "kein Zweig gelöscht")
        self.pruefe_eintrag("werkzeugschritt.git_richten", self.schritt_id, self.da, self.kennung)
        self.verweigert(self.richten("--anlass", "vorgang_offen"), "kein_anlass")

    def test_s723_negativ_git_richten(self):
        """Nur die zwei Anlässe, nur ein vorhandener Zweig, der den HEAD enthält, nur bei sauberem Arbeitsbaum; sonst ändert sich nichts."""
        kopf = self.kopf()
        for angaben, grund in ((("--anlass", "reset"), "anlass_unbekannt"), ((), "anlass_unbekannt"),
                               (("--anlass", "kein_hauptzweig"), "pflichtfeld_leer:zweig"),
                               (("--anlass", "kein_hauptzweig", "--zweig", "a..b"), "zweig_ungueltig"),
                               (("--anlass", "kein_hauptzweig", "--zweig=-f"), "zweig_ungueltig"),
                               (("--anlass", "vorgang_offen", "--zweig", "main"), "zweig_nur_bei_kein_hauptzweig"),
                               (("--anlass", "vorgang_offen"), "kein_anlass"), (("--anlass", "kein_hauptzweig", "--zweig", "main"), "kein_anlass")):
            with self.subTest(grund=grund, angaben=angaben):
                self.verweigert(self.richten(*angaben), grund)
        self.verweigert(self.richten("--anlass", "vorgang_offen", produkt="gibt-es-nicht"), "produkt_unbekannt")
        self.verweigert(self.richten("--anlass", "vorgang_offen", produkt="../x"), "produkt_ungueltig")
        self.git(self.repo, "checkout", "--quiet", "--detach")
        self.verweigert(self.richten("--anlass", "kein_hauptzweig", "--zweig", "fehlt"), "zweig_unbekannt")
        (self.repo / "neu.txt").write_text("neu\n", encoding="utf-8")
        self.verweigert(self.richten("--anlass", "kein_hauptzweig", "--zweig", "main"), "produkt_nicht_sauber")
        self.git(self.repo, "add", "neu.txt")
        self.git(self.repo, *GIT_ICH, "commit", "--quiet", "-m", "nur am losgelösten HEAD")
        abseits = self.kopf()
        self.verweigert(self.richten("--anlass", "kein_hauptzweig", "--zweig", "main"), "zweig_enthaelt_head_nicht")
        self.assertEqual((self.kopf(), integration.hauptzweig(PRODUKT), self.git(self.repo, "rev-parse", "main")), (abseits, None, kopf))
        self.assertEqual([e for e in self.kette() if e["art"] == "werkzeugschritt.git_richten" and e["ergebnis"] == "DECIDED"], [])

    def test_s723_git_richten_ohne_datenverlust_und_ohne_push(self):
        """E1: Der Schritt kennt nur Abbrüche offener Vorgänge und das Auschecken eines Zweigs; nie reset --hard, clean, Zweige löschen, Konfiguration,
        Remotes, Hooks oder push (statisch über den Code des Moduls)."""
        self.assertEqual({b for _, b in werkzeugschritt.ABBRUCH}, {("rebase", "--abort"), ("merge", "--abort"), ("cherry-pick", "--abort"),
                                                                    ("revert", "--abort"), ("bisect", "reset")})
        baum = ast.parse((Path(PLATTFORMEN_ORDNER) / "werkzeugschritt.py").read_text(encoding="utf-8"))
        texte = {k.value for k in ast.walk(baum) if isinstance(k, ast.Constant) and isinstance(k.value, str)}
        self.assertEqual(texte & {"push", "clean", "config", "remote", "branch", "--hard", "update-ref", "gc", "prune", "-D", "--delete", "--force", "-f"}, set())

    def test_s723_git_richten_widerruf(self):
        """Widerrufstest (k11-33 Nr. 27): eingeschaltet wirkt der Schritt; der Gründer schaltet aus, derselbe Schritt verweigert."""
        self.git(self.repo, "checkout", "--quiet", "--detach")
        self.entschieden(self.richten("--anlass", "kein_hauptzweig", "--zweig", "main"))
        self.aus(werkzeugschritt.GIT_RICHTEN)
        self.git(self.repo, "checkout", "--quiet", "--detach")
        self.verweigert(self.richten("--anlass", "kein_hauptzweig", "--zweig", "main"), "werkzeugschritt_aus")
        self.assertIsNone(integration.hauptzweig(PRODUKT))

    def kein_richten(self):
        self.assertEqual([e for e in self.kette() if e["art"] == "werkzeugschritt.git_richten" and e["ergebnis"] == "DECIDED"], [])

    def test_s723_befund_1_vorgang_offen_verwirft_keine_vorgemerkte_aufloesung(self):
        """Befund 1 (E1): Gruender hat README.md aufgelöst und mit git add vorgemerkt, aber nicht committet. Der Abbruch verwürfe die Auflösung
        (`merge --abort` wie `reset --merge`): `vorgang_mit_aenderungen` (ursache index), der Merge bleibt offen, Index und Arbeitsbaum bleiben, wie sie sind.
        Am alten Stand lief `merge --abort` ohne Prüfung (DECIDED), und die Auflösung war weg."""
        self.konflikt()
        kopf = self.kopf()
        (self.repo / "README.md").write_text("aufgelöst\n", encoding="utf-8")
        self.git(self.repo, "add", "README.md")
        self.assertEqual(self.verweigert(self.richten("--anlass", "vorgang_offen"), "vorgang_mit_aenderungen")["ursache"], "index")
        self.assertTrue((self.repo / ".git" / "MERGE_HEAD").exists())
        self.assertEqual(self.git(self.repo, "show", ":README.md").strip(), "aufgelöst", "die vorgemerkte Auflösung steht noch im Index")
        self.assertEqual(((self.repo / "README.md").read_text(encoding="utf-8"), self.kopf()), ("aufgelöst\n", kopf))
        self.kein_richten()

    def test_s723_befund_1_vorgang_offen_verwirft_keine_aenderung_im_arbeitsbaum(self):
        """Befund 1 (E1): Eine halbe Auflösung nur im Arbeitsbaum (ursache arbeitsbaum) und eine unversionierte Datei (ursache unversioniert) verwirft der
        Abbruch ebenso nicht. Am alten Stand lief `merge --abort` (DECIDED), die halbe Auflösung war weg."""
        self.konflikt()
        (self.repo / "notiz.txt").write_text("nur hier\n", encoding="utf-8")
        self.assertEqual(self.verweigert(self.richten("--anlass", "vorgang_offen"), "vorgang_mit_aenderungen")["ursache"], "unversioniert")
        self.assertEqual((self.repo / "notiz.txt").read_text(encoding="utf-8"), "nur hier\n")
        (self.repo / "notiz.txt").unlink()
        (self.repo / "README.md").write_text("halb aufgelöst\n", encoding="utf-8")
        self.assertEqual(self.verweigert(self.richten("--anlass", "vorgang_offen"), "vorgang_mit_aenderungen")["ursache"], "arbeitsbaum")
        self.assertEqual((self.repo / "README.md").read_text(encoding="utf-8"), "halb aufgelöst\n")
        self.assertTrue((self.repo / ".git" / "MERGE_HEAD").exists())
        self.kein_richten()

    def test_s723_befund_1_vorgang_offen_mit_zusammenfuehrung_von_git(self):
        """Befund 1, Gegenprobe: Was git beim Merge selbst ohne Konflikt zusammengeführt und vorgemerkt hat (internes Dokument), lässt sich jederzeit neu erzeugen; der
        Abbruch geht, danach steht das Produkt wie vor dem Merge."""
        self.konflikt({"neu.txt": "von der Seite\n"})
        kopf = self.kopf()
        self.assertIn("neu.txt", self.git(self.repo, "diff", "--cached", "--name-only"))
        self.entschieden(self.richten("--anlass", "vorgang_offen"))
        self.assertEqual((self.kopf(), self.git(self.repo, "status", "--porcelain"), (self.repo / "neu.txt").exists()), (kopf, "", False))

    def test_s723_befund_2_kein_zweig_weiter_als_head(self):
        """Befund 2: HEAD losgelöst auf X (Spitze von main), der lokale Zweig `alt` zeigt auf X+Y, Y ist nicht abgenommen. Den Zweig checkt der Schritt nicht
        aus (`zweig_nicht_auf_head`): Den Hauptzweig bewegt nur die Abnahme. Ein Zweig genau auf dem HEAD geht weiter. Am alten Stand: DECIDED, Hauptzweig
        `alt` mit Y, kopf_nachher Y statt X."""
        kopf = self.kopf()
        self.git(self.repo, "switch", "--quiet", "-c", "alt")
        (self.repo / "y.txt").write_text("Y\n", encoding="utf-8")
        self.git(self.repo, "add", "y.txt")
        self.git(self.repo, *GIT_ICH, "commit", "--quiet", "-m", "Y ohne Abnahme")
        weiter = self.kopf()
        self.git(self.repo, "checkout", "--quiet", "--detach", "main")
        self.assertEqual((self.kopf(), integration.hauptzweig(PRODUKT)), (kopf, None))
        self.verweigert(self.richten("--anlass", "kein_hauptzweig", "--zweig", "alt"), "zweig_nicht_auf_head")
        self.assertEqual((self.kopf(), integration.hauptzweig(PRODUKT), self.git(self.repo, "rev-parse", "refs/heads/alt")), (kopf, None, weiter))
        self.kein_richten()
        daten = self.entschieden(self.richten("--anlass", "kein_hauptzweig", "--zweig", "main"))
        self.assertEqual((integration.hauptzweig(PRODUKT), daten["kopf_vorher"], daten["kopf_nachher"]), ("main", kopf, kopf))

    def test_s723_befund_3_git_richten_dauerauftrag_unter_sperre(self):
        """Befund 3 (wie bei integrieren und uebernahme): Widerruft Gruender den Dauerauftrag, nachdem der Schritt ihn vor der Transaktion geprüft hat, verweigert
        der Schritt unter der Sperre (`dauerauftrag_widerrufen`), vor dem Eingriff. Am alten Stand prüfte die Transaktion nur den Schalter: DECIDED."""
        self.git(self.repo, "checkout", "--quiet", "--detach")
        original = integration.objekte_vorab

        def dazwischen(*argumente, **benannt):
            widerrufen(self.da)
            return original(*argumente, **benannt)

        with mock.patch.object(integration, "objekte_vorab", dazwischen):
            self.verweigert(self.richten("--anlass", "kein_hauptzweig", "--zweig", "main"), "dauerauftrag_widerrufen")
        self.assertIsNone(integration.hauptzweig(PRODUKT))
        self.kein_richten()

    # --- Nachbesserung, zweite Prüfung: Befund 3 (kein Commit geht beim Abbruch verloren) und Befund 4 (Nachweis atomar mit der Git-Wirkung) ---

    def commit(self, name, inhalt, nachricht=None):
        (self.repo / name).write_text(inhalt, encoding="utf-8")
        self.git(self.repo, "add", name)
        self.git(self.repo, *GIT_ICH, "commit", "--quiet", "-m", nachricht or name)
        return self.kopf()

    def git_lauf(self, *teile, **umgebung):
        """git, das scheitern darf (ein Vorgang bleibt offen), mit eigener Umgebung."""
        return subprocess.run(["git", "-C", str(self.repo), *GIT_ICH, *teile], capture_output=True, text=True, env={**GIT_ENV, **umgebung},
                              stdin=subprocess.DEVNULL)

    def rebase_bei_edit(self):
        """Zweig `thema` mit zwei Commits auf main; `git rebase -i main`, der erste Schritt `edit`: git spult vor und hält an, HEAD losgelöst auf dem ersten
        Commit, der Arbeitsbaum sauber. Liefert (Spitze von thema, erster Commit)."""
        self.git(self.repo, "switch", "--quiet", "-c", "thema")
        erster = self.commit("t1.txt", "t1\n")
        spitze = self.commit("t2.txt", "t2\n")
        ordner = tempfile.TemporaryDirectory()
        self.addCleanup(ordner.cleanup)
        skript = Path(ordner.name) / "edit.py"
        skript.write_text("import sys\nweg = sys.argv[1]\nzeilen = open(weg, encoding='utf-8').read().split('\\n')\nzeilen[0] = 'edit' + zeilen[0][4:]\n"
                          "open(weg, 'w', encoding='utf-8').write('\\n'.join(zeilen))\n", encoding="utf-8")
        self.git_lauf("rebase", "-i", "main", GIT_SEQUENCE_EDITOR=f'"{sys.executable}" "{skript}"', GIT_EDITOR="true")
        self.assertTrue((self.repo / ".git" / "rebase-merge").is_dir())
        self.assertEqual((self.kopf(), integration.hauptzweig(PRODUKT), self.git(self.repo, "status", "--porcelain")), (erster, None, ""))
        return spitze, erster

    def test_s723_befund_3_rebase_edit_amend_verliert_keinen_commit(self):
        """Befund 3 (Szenario der Prüfung): Gruender hält in `git rebase -i` bei edit an und ändert den Commit mit --amend; der Arbeitsbaum ist sauber. Der Abbruch
        setzte HEAD auf die alte Spitze von thema, der geänderte Commit hinge an keinem Zweig mehr. Der Schritt verweigert `vorgang_mit_commits` (ursache
        commits_im_vorgang), der Rebase bleibt offen, HEAD bleibt auf dem geänderten Commit. Am alten Stand: DECIDED, rebase --abort, Commit verloren."""
        spitze, _ = self.rebase_bei_edit()
        (self.repo / "t1.txt").write_text("t1 geändert\n", encoding="utf-8")
        self.git(self.repo, "add", "t1.txt")
        self.git(self.repo, *GIT_ICH, "commit", "--quiet", "--amend", "--no-edit")
        geaendert = self.kopf()
        daten = self.verweigert(self.richten("--anlass", "vorgang_offen"), "vorgang_mit_commits")
        self.assertEqual((daten["ursache"], daten["vorgang"], daten["kopf"], daten["ziel"]), ("commits_im_vorgang", "rebase-merge", geaendert, spitze))
        self.assertTrue((self.repo / ".git" / "rebase-merge").is_dir())
        self.assertEqual((self.kopf(), self.git(self.repo, "rev-parse", "refs/heads/thema")), (geaendert, spitze))
        self.kein_richten()

    def test_s723_befund_3_rebase_ohne_neuen_commit_geht(self):
        """Befund 3, Gegenprobe: Beim edit ohne Änderung steht HEAD auf einem Commit, den thema schon trägt; der Abbruch verliert nichts und geht. Danach steht
        HEAD wieder auf der Spitze von thema, und Kette und Antwort nennen sie als kopf_nachher."""
        spitze, erster = self.rebase_bei_edit()
        daten = self.entschieden(self.richten("--anlass", "vorgang_offen"))
        self.assertEqual((daten["vorgang"], daten["befehl"], daten["kopf_vorher"], daten["kopf_nachher"]), ("rebase-merge", "rebase --abort", erster, spitze))
        self.assertEqual((self.kopf(), integration.hauptzweig(PRODUKT), (self.repo / ".git" / "rebase-merge").exists()), (spitze, "thema", False))
        eintrag = self.pruefe_eintrag("werkzeugschritt.git_richten", self.schritt_id, self.da, self.kennung)
        self.assertEqual((eintrag["daten"]["kopf_vorher"], eintrag["daten"]["kopf_nachher"]), (erster, spitze))

    def test_s723_befund_3_cherry_pick_folge_verliert_keinen_commit(self):
        """Befund 3: `git cherry-pick c1 c2` auf main, c1 ist schon angewandt (neuer Commit auf main), c2 hält mit Konflikt an. Der Abbruch setzte main auf
        den Stand vor der Folge zurück, der Pick von c1 hinge an keinem Zweig mehr: `vorgang_mit_commits`, der Vorgang bleibt offen, main bleibt."""
        start = self.kopf()
        self.git(self.repo, "switch", "--quiet", "-c", "seite")
        c1 = self.commit("x.txt", "x\n")
        c2 = self.commit("README.md", "seite\n")
        self.git(self.repo, "switch", "--quiet", "main")
        self.commit("README.md", "main\n")
        self.assertNotEqual(self.git_lauf("cherry-pick", c1, c2).returncode, 0)
        self.assertTrue((self.repo / ".git" / "CHERRY_PICK_HEAD").exists())
        kopf = self.kopf()
        self.assertNotEqual(kopf, start)
        daten = self.verweigert(self.richten("--anlass", "vorgang_offen"), "vorgang_mit_commits")
        self.assertEqual((daten["ursache"], daten["vorgang"], daten["kopf"]), ("commits_im_vorgang", "CHERRY_PICK_HEAD", kopf))
        self.assertTrue((self.repo / ".git" / "CHERRY_PICK_HEAD").exists())
        self.assertEqual((self.kopf(), self.git(self.repo, "rev-parse", "refs/heads/main")), (kopf, kopf))
        self.kein_richten()

    def test_s723_befund_3_revert_folge_verliert_keinen_commit(self):
        """Befund 3: `git revert X Y` auf main, der Revert von X ist schon ein Commit, der von Y hält mit Konflikt an: `vorgang_mit_commits`, wie beim Pick."""
        x = self.commit("x.txt", "x\n")
        y = self.commit("README.md", "B\n")
        self.commit("README.md", "C\n")
        self.assertNotEqual(self.git_lauf("revert", "--no-edit", x, y).returncode, 0)
        self.assertTrue((self.repo / ".git" / "REVERT_HEAD").exists())
        kopf = self.kopf()
        daten = self.verweigert(self.richten("--anlass", "vorgang_offen"), "vorgang_mit_commits")
        self.assertEqual((daten["ursache"], daten["vorgang"], daten["kopf"]), ("commits_im_vorgang", "REVERT_HEAD", kopf))
        self.assertTrue((self.repo / ".git" / "REVERT_HEAD").exists())
        self.assertEqual(self.kopf(), kopf)
        self.kein_richten()

    def test_s723_befund_4_git_richten_nachweis_scheitert_beim_abbruch(self):
        """Befund 4: Scheitert der Nachweis `werkzeugschritt.git_richten` nach `merge --abort`, lässt sich der Abbruch nicht zurücknehmen (die Kette hängt
        sofort an, der Nachweis kann nicht vor der Wirkung stehen). Dann steht der Eingriff REFUSED mit den Feldern aus k12 in der Kette, keine Zeile DECIDED.
        Am alten Stand: Merge abgebrochen, keine Zeile mit diesen Feldern."""
        self.konflikt()
        kopf = self.kopf()
        with scheitert("werkzeugschritt.git_richten"):
            self.verweigert(self.richten("--anlass", "vorgang_offen"), "interner_fehler")
        self.assertFalse((self.repo / ".git" / "MERGE_HEAD").exists())
        daten = self.fehlschlag_zeile()
        self.assertEqual((daten["befehl"], daten["kopf_vorher"], daten["kopf_nachher"], daten["vorgang_danach"], daten["zurueckgenommen"]),
                         ("merge --abort", kopf, kopf, "", False))
        self.kein_richten()

    def test_s723_befund_4_git_richten_nachweis_scheitert_beim_auschecken(self):
        """Befund 4 (wie test_s723_befund_3_integrieren_nachweis_in_derselben_transaktion): Scheitert der Nachweis nach `switch`, nimmt der Schritt das
        Auschecken zurück, HEAD steht wieder losgelöst auf demselben Commit; der Fehlschlag steht REFUSED in der Kette. Am alten Stand blieb main ausgecheckt."""
        kopf = self.kopf()
        self.git(self.repo, "checkout", "--quiet", "--detach")
        with scheitert("werkzeugschritt.git_richten"):
            self.verweigert(self.richten("--anlass", "kein_hauptzweig", "--zweig", "main"), "interner_fehler")
        self.assertEqual((integration.hauptzweig(PRODUKT), self.kopf()), (None, kopf))
        self.assertEqual(self.fehlschlag_zeile()["zurueckgenommen"], True)
        self.kein_richten()
        self.entschieden(self.richten("--anlass", "kein_hauptzweig", "--zweig", "main"))
        self.assertEqual(integration.hauptzweig(PRODUKT), "main", "danach wirkt der Schritt wie sonst")

    def befehl_meldet_fehler(self, befehl):
        """integration._git, das `befehl` wirklich ausführt, aber Ende 1 meldet: ein Git-Befehl, der teilweise gelaufen ist."""
        original = integration._git

        def git(ordner, *teile):
            antwort = original(ordner, *teile)
            return subprocess.CompletedProcess(antwort.args, 1, antwort.stdout, antwort.stderr) if teile == befehl else antwort

        return mock.patch.object(integration, "_git", git)

    def fehlschlag_zeile(self):
        zeilen = [e for e in self.kette() if e["art"] == "werkzeugschritt.git_richten" and e["ergebnis"] == "REFUSED" and "werkzeugschritt" in e["daten"]]
        self.assertEqual(len(zeilen), 1, zeilen)
        eintrag = zeilen[0]
        self.assertEqual((eintrag["agent"], eintrag["fuer"], eintrag["wie"]["weg"], eintrag["daten"]["werkzeugschritt"], eintrag["daten"]["dauerauftrag"],
                          eintrag["daten"]["schalter"]), (ARCHITEKT, "mensch:gruender", "dauerauftrag", self.schritt_id, self.da, self.kennung))
        self.assertEqual(nachweis.auskunft_luecken(eintrag), [])
        return eintrag["daten"]

    def test_s723_befund_4_auschecken_gescheitert_wird_zurueckgenommen(self):
        """Befund 4 (Nebensatz): `switch` läuft, meldet aber einen Fehler. Der Schritt verweigert richten_fehlgeschlagen, nimmt das Auschecken zurück (HEAD
        wieder losgelöst auf demselben Commit) und hält den Fehlschlag mit den Feldern aus k12 REFUSED fest. Am alten Stand blieb main ausgecheckt, ohne Zeile."""
        kopf = self.kopf()
        self.git(self.repo, "checkout", "--quiet", "--detach")
        with self.befehl_meldet_fehler(("-c", "core.fsmonitor=false", "switch", "--quiet", "--no-guess", "main")):
            self.assertEqual(self.verweigert(self.richten("--anlass", "kein_hauptzweig", "--zweig", "main"), "richten_fehlgeschlagen")["schritt"], "switch")
        self.assertEqual((integration.hauptzweig(PRODUKT), self.kopf()), (None, kopf))
        daten = self.fehlschlag_zeile()
        self.assertEqual((daten["zweig"], daten["kopf_vorher"], daten["kopf_nachher"], daten["zurueckgenommen"]), ("main", kopf, kopf, True))
        self.kein_richten()

    def test_s723_befund_4_abbruch_gescheitert_steht_in_der_kette(self):
        """Befund 4 (Nebensatz): `merge --abort` läuft, meldet aber einen Fehler. Einen Abbruch kann der Schritt nicht zurücknehmen; er verweigert
        richten_fehlgeschlagen und hält fest, was im Produkt geschah (Befehl, Kopf vorher und nachher, kein Vorgang mehr offen), mit den Feldern aus k12.
        Am alten Stand: Wirkung ohne jede Zeile mit diesen Feldern."""
        self.konflikt()
        kopf = self.kopf()
        with self.befehl_meldet_fehler(("merge", "--abort")):
            self.assertEqual(self.verweigert(self.richten("--anlass", "vorgang_offen"), "richten_fehlgeschlagen")["schritt"], "merge --abort")
        self.assertFalse((self.repo / ".git" / "MERGE_HEAD").exists())
        daten = self.fehlschlag_zeile()
        self.assertEqual((daten["befehl"], daten["kopf_vorher"], daten["kopf_nachher"], daten["vorgang_danach"], daten["zurueckgenommen"]),
                         ("merge --abort", kopf, kopf, "", False))
        self.kein_richten()

    # --- Nachbesserung, dritte Prüfung: Befund 1 (Absicht vor dem Abbruch) ---

    def absicht_zeilen(self):
        return [e for e in self.kette() if e["art"] == "werkzeugschritt.git_richten_absicht"]

    def test_s723_befund_1_nachweis_und_ersatz_scheitern_absicht_bleibt(self):
        """Befund 1 (dritte Prüfung): Nach `merge --abort` scheitert jeder Eintrag `werkzeugschritt.git_richten` mit den Feldern aus k12, der Nachweis DECIDED
        wie die Ersatzzeile REFUSED aus `_nach_fehlschlag` (etwa volle Platte). Der Abbruch steht trotzdem in der Kette: als Absicht, vor dem Befehl
        geschrieben, mit Akteur, Grundlage, Ziel, Zeit und Weg. Am alten Stand gab es keine Absicht; der Abbruch stand ohne jede Kettenzeile im Produkt."""
        self.konflikt()
        kopf = self.kopf()
        with versagt("werkzeugschritt.git_richten"):
            self.verweigert(self.richten("--anlass", "vorgang_offen"), "interner_fehler")
        self.assertFalse((self.repo / ".git" / "MERGE_HEAD").exists(), "der Abbruch lief")
        self.assertEqual([e for e in self.kette() if e["art"] == "werkzeugschritt.git_richten" and "werkzeugschritt" in e["daten"]], [])
        zeilen = self.absicht_zeilen()
        self.assertEqual(len(zeilen), 1, zeilen)
        eintrag = zeilen[0]
        self.assertEqual((eintrag["ergebnis"], eintrag["agent"], eintrag["art_akteur"], eintrag["fuer"], eintrag["herkunft"], eintrag["wie"]["weg"]),
                         ("DECIDED", ARCHITEKT, "agent", "mensch:gruender", f"dauerauftrag:{self.da}", "dauerauftrag"))
        self.assertEqual((eintrag["auftrag"]["id"], eintrag["auftrag"]["werkzeugschritt"]), (self.da, self.schritt_id))
        daten = eintrag["daten"]
        self.assertEqual((daten["produkt"], daten["anlass"], daten["vorgang"], daten["befehl"], daten["kopf_vorher"], daten["kopf_nachher"]),
                         (PRODUKT, "vorgang_offen", "MERGE_HEAD", "merge --abort", kopf, kopf))
        self.assertEqual((daten["werkzeugschritt"], daten["dauerauftrag"], daten["schalter"]), (self.schritt_id, self.da, self.kennung))
        self.assertTrue(daten["ziel"].startswith("Z-"))
        self.assertTrue(eintrag["ts"])
        self.assertEqual(nachweis.auskunft_luecken(eintrag), [])

    def test_s723_befund_1_ohne_absicht_kein_abbruch(self):
        """Befund 1 (dritte Prüfung): Lässt sich die Absicht nicht schreiben, läuft `merge --abort` nicht: Der Merge bleibt offen, HEAD und Arbeitsbaum wie
        vorher, keine Zeile DECIDED. Danach wirkt der Schritt wie sonst, und die Absicht steht vor dem Nachweis. Am alten Stand lief der Abbruch ohne Absicht
        (DECIDED)."""
        self.konflikt()
        kopf = self.kopf()
        with versagt("werkzeugschritt.git_richten_absicht"):
            self.verweigert(self.richten("--anlass", "vorgang_offen"), "interner_fehler")
        self.assertTrue((self.repo / ".git" / "MERGE_HEAD").exists(), "kein Abbruch ohne geschriebene Absicht")
        self.assertEqual(self.kopf(), kopf)
        self.assertIn("<<<<<<<", (self.repo / "README.md").read_text(encoding="utf-8"))
        self.assertEqual(self.absicht_zeilen(), [])
        self.kein_richten()
        self.entschieden(self.richten("--anlass", "vorgang_offen"))
        absicht = self.absicht_zeilen()
        nachweis_zeile = self.pruefe_eintrag("werkzeugschritt.git_richten", self.schritt_id, self.da, self.kennung)
        self.assertEqual(len(absicht), 1, absicht)
        self.assertLess(absicht[0]["seq"], nachweis_zeile["seq"])
        self.assertEqual(absicht[0]["daten"]["befehl"], nachweis_zeile["daten"]["befehl"])


def versagt(art):
    """Für Befund 1 (dritte Prüfung): `kern.nachweis`, das jeden Eintrag `art` mit den Feldern des Werkzeugschritts scheitern lässt, gleich mit welchem
    Ergebnis (DECIDED und die Ersatzzeile REFUSED), wie bei voller Platte. Anders als `scheitert` bleibt kein Ausweg über REFUSED."""
    original = kern.nachweis

    def nachweis(eintrag_art, *argumente, **benannt):
        daten = argumente[0] if argumente else benannt.get("daten")
        if eintrag_art == art and isinstance(daten, dict) and "werkzeugschritt" in daten:
            raise OSError("Befund 1: Kette nicht schreibbar")
        return original(eintrag_art, *argumente, **benannt)

    return mock.patch.object(kern, "nachweis", nachweis)


def schalter_aus(befugnis):
    """Für Befund 3: der Stand `aus`, wie ihn der Gründer im eigenen Terminal schreibt (`werkzeugschritt.ausschalten_mensch`), mitten im Aufruf des Architekten,
    in dem dessen Weg schon gilt. Darum direkt die Zeile; den Weg des Gründers prüfen `S723Schalter` und die Widerrufstests."""
    with kern.transaktion() as db:
        db.execute("INSERT INTO werkzeugschritt_schalter (id, befugnis, stand, grund, mensch, ts) VALUES (?, ?, 'aus', 'Befund', 'gruender', ?)",
                   (f"WSS-9{befugnis}", befugnis, kern.jetzt_iso()))


def widerrufen(da):
    """Für Befund 3: der Widerruf des Dauerauftrags, wie ihn der Gründer im eigenen Terminal schreibt, mitten im Aufruf des Architekten (wie `schalter_aus`)."""
    with kern.transaktion() as db:
        db.execute("UPDATE dauerauftraege SET widerrufen = ? WHERE id = ?", (kern.jetzt_iso(), da))


def scheitert(art):
    """Für Befund 3: `kern.nachweis`, das beim DECIDED-Eintrag `art` scheitert (etwa volle Platte); alle anderen Einträge wie sonst."""
    original = kern.nachweis

    def nachweis(eintrag_art, *argumente, **benannt):
        ergebnis = argumente[1] if len(argumente) > 1 else benannt.get("ergebnis", "DECIDED")
        if eintrag_art == art and ergebnis == "DECIDED":
            raise OSError("Befund 3: Nachweis scheitert")
        return original(eintrag_art, *argumente, **benannt)

    return mock.patch.object(kern, "nachweis", nachweis)


class S723Integrieren(Aufbau):
    """k1 (b), Z. 423 „Story von Hand integrieren (6.5, lokal)“: dieselbe Logik wie `integration.integrieren_mensch`, nur lokal."""

    def setUp(self):
        super().setUp()
        self.ziel_origin = self.origin()
        self.story, self.ordner = self.abgenommen()
        self.kennung = self.ein(werkzeugschritt.INTEGRIEREN)
        self.schritt_id, self.da = self.begonnen()

    def integrieren(self, story=None):
        return self.architekt_ruft("produkt", "integrieren", story or self.story, *self.im(self.schritt_id, self.da))

    def test_s723_integrieren_spult_vor(self):
        origin_vorher = self.git(self.ziel_origin, "rev-parse", "main")
        daten = self.entschieden(self.integrieren())
        self.assertEqual((daten["vorgespult"][0]["produkt"], daten["vorgespult"][0]["neu"]), (PRODUKT, self.kopf(self.ordner)))
        self.assertEqual(self.kopf(), self.kopf(self.ordner))
        self.assertEqual(self.git(self.ziel_origin, "rev-parse", "main"), origin_vorher, "lokal: nichts gepusht")
        eintrag = self.pruefe_eintrag("werkzeugschritt.integrieren", self.schritt_id, self.da, self.kennung)
        self.assertEqual((eintrag["daten"]["story"], eintrag["daten"]["vorgespult"]), (self.story, [PRODUKT]))
        vorspulen = self.letzter("integration.vorspulen")
        self.assertEqual((vorspulen["agent"], vorspulen["fuer"], vorspulen["wie"]["weg"]), (ARCHITEKT, "mensch:gruender", "dauerauftrag"), "nie mensch:gruender als Akteur")
        self.assertEqual(self.entschieden(self.integrieren())["schon_drin"], [PRODUKT])

    def test_s723_negativ_integrieren_dieselben_pruefungen(self):
        """Dieselben Prüfungen wie auf dem Weg des Menschen: nur abgenommene Stories, nur ein sauberes Produkt, nie ein halber Stand."""
        self.setze(self.story, status="in_arbeit")
        self.verweigert(self.integrieren(), "nur_abgenommene_story")
        self.setze(self.story, status="abgenommen")
        self.verweigert(self.integrieren("S-99"), "eintrag_unbekannt")
        vorher = self.kopf()
        (self.repo / "README.md").write_text("geändert\n", encoding="utf-8")
        self.verweigert(self.integrieren(), "produkt_nicht_sauber")
        self.assertEqual(self.kopf(), vorher)
        self.assertEqual([e for e in self.kette() if e["art"] in ("werkzeugschritt.integrieren", "integration.vorspulen") and e["ergebnis"] == "DECIDED"], [])

    def test_s723_integrieren_widerruf(self):
        """Widerrufstest (k11-33 Nr. 28): eingeschaltet wirkt der Schritt; der Gründer schaltet aus, derselbe Schritt verweigert."""
        self.entschieden(self.integrieren())
        self.aus(werkzeugschritt.INTEGRIEREN)
        self.verweigert(self.integrieren(), "werkzeugschritt_aus")
        self.assertEqual(len([e for e in self.kette() if e["art"] == "werkzeugschritt.integrieren" and e["ergebnis"] == "DECIDED"]), 1)

    def nicht_vorgespult(self, vorher):
        self.assertEqual((self.kopf(), integration.hauptzweig(PRODUKT)), (vorher, "main"))
        self.assertEqual([e for e in self.kette() if e["art"] == "werkzeugschritt.integrieren" and e["ergebnis"] == "DECIDED"], [])

    def test_s723_befund_3_integrieren_schalter_und_dauerauftrag_unter_sperre(self):
        """Befund 3 (1): Schaltet der Gründer aus oder widerruft er den Dauerauftrag, nachdem `_im_schritt` geprüft hat und bevor vorgespult wird, verweigert
        der Schritt unter der Sperre der Transaktion, in der vorgespult würde. Am alten Stand spulte er trotzdem vor (DECIDED)."""
        vorher = self.kopf()
        original = integration.objekte_vorab  # läuft in `integrieren_mensch` nach `_im_schritt` und vor der Transaktion
        for eingriff, grund in ((lambda: schalter_aus(werkzeugschritt.INTEGRIEREN), "werkzeugschritt_aus"), (lambda: widerrufen(self.da), "dauerauftrag_widerrufen")):
            with self.subTest(grund=grund):
                if grund == "dauerauftrag_widerrufen":
                    self.ein(werkzeugschritt.INTEGRIEREN)

                def dazwischen(*argumente, **benannt):
                    eingriff()
                    return original(*argumente, **benannt)

                with mock.patch.object(integration, "objekte_vorab", dazwischen):
                    self.verweigert(self.integrieren(), grund)
                self.nicht_vorgespult(vorher)
                self.assertEqual([e for e in self.kette() if e["art"] == "integration.vorspulen" and e["ergebnis"] == "DECIDED"], [])

    def test_s723_befund_3_integrieren_nachweis_in_derselben_transaktion(self):
        """Befund 3 (2): Scheitert der Nachweis `werkzeugschritt.integrieren`, geht der Hauptzweig zurück; es bleibt kein vorgespulter Hauptzweig ohne den
        Eintrag mit den Feldern aus k12. Am alten Stand stand der Nachweis in einer eigenen Transaktion nach dem Vorspulen: Hauptzweig vorgespult, Eintrag fehlt."""
        vorher = self.kopf()
        with scheitert("werkzeugschritt.integrieren"):
            self.verweigert(self.integrieren(), "interner_fehler")
        self.nicht_vorgespult(vorher)
        self.assertEqual(self.entschieden(self.integrieren())["vorgespult"][0]["neu"], self.kopf(self.ordner), "danach wirkt der Schritt wie sonst")


class S723Uebernahme(Aufbau):
    """k1 (c), Z. 424 „Übernahme-Paket bauen (6.6)“: dieselbe Logik wie `integration.uebernahme_mensch`; PR und Merge bleiben beim Gründer."""

    def setUp(self):
        super().setUp()
        self.ziel_origin = self.origin()
        self.story = self.story_bereit()
        self.berichten(self.story, {"neu.py": "WERT = 1\n"})
        with kern.lesen() as db:
            self.ziel = db.execute("SELECT parent FROM eintraege WHERE id = (SELECT parent FROM eintraege WHERE id = ?)", (self.story,)).fetchone()["parent"]
        (self.repo / "neu.py").write_text("WERT = 1\n", encoding="utf-8")
        self.git(self.repo, "add", "-A")
        self.git(self.repo, *GIT_ICH, "commit", "--quiet", "-m", "feat: neu")
        self.kennung = self.ein(werkzeugschritt.UEBERNAHME)
        self.schritt_id, self.da = self.begonnen()

    def uebernahme(self, ziel=None):
        return self.architekt_ruft("produkt", "uebernahme", ziel or self.ziel, *self.im(self.schritt_id, self.da))

    def test_s723_uebernahme_baut_das_paket(self):
        origin_vorher, kopf = self.git(self.ziel_origin, "rev-parse", "main"), self.kopf()
        daten = self.entschieden(self.uebernahme())
        self.assertEqual((daten["ordner"], daten["produkte"]), (f"laufzeit/uebernahme/{self.ziel}", [{"produkt": PRODUKT, "grund": "", "commits": 1}]))
        ordner = kern.laufzeit() / "uebernahme" / self.ziel
        self.assertEqual(sorted(p.name for p in ordner.iterdir()), sorted(["README.md", "daten.json", "entwurf-ops-decisions.md", f"{PRODUKT}.bundle",
                                                                            f"{PRODUKT}.diff"]))
        self.assertIn("Entscheidung: ☐ freigegeben ☐ abgelehnt · Entscheider: Gruender", (ordner / "entwurf-ops-decisions.md").read_text(encoding="utf-8"))
        self.assertEqual((self.git(self.ziel_origin, "rev-parse", "main"), self.kopf()), (origin_vorher, kopf), "nichts gepusht, kein PR, kein Merge")
        eintrag = self.pruefe_eintrag("werkzeugschritt.uebernahme", self.schritt_id, self.da, self.kennung)
        self.assertEqual((eintrag["daten"]["uebernahme_ziel"], eintrag["daten"]["ordner"]), (self.ziel, f"laufzeit/uebernahme/{self.ziel}"))
        self.assertEqual((self.letzter("integration.uebernahme")["agent"], self.letzter("integration.uebernahme")["fuer"]), (ARCHITEKT, "mensch:gruender"))

    def test_s723_negativ_uebernahme_dieselben_pruefungen(self):
        for ziel, grund in (("Z-999", "ziel_unbekannt"), ("../Z-1", "ziel_ungueltig"), (self.story, "ziel_ungueltig")):
            with self.subTest(ziel=ziel):
                self.verweigert(self.uebernahme(ziel), grund)
        self.assertFalse((kern.laufzeit() / "uebernahme").exists())

    def test_s723_uebernahme_widerruf(self):
        """Widerrufstest (k11-33 Nr. 29)."""
        self.entschieden(self.uebernahme())
        self.aus(werkzeugschritt.UEBERNAHME)
        ordner = kern.laufzeit() / "uebernahme" / self.ziel
        (ordner / "README.md").unlink()
        self.verweigert(self.uebernahme(), "werkzeugschritt_aus")
        self.assertFalse((ordner / "README.md").exists())

    def test_s723_befund_3_uebernahme_schalter_unter_sperre(self):
        """Befund 3 (1): Schaltet der Gründer aus, nachdem `_im_schritt` geprüft hat und bevor das Paket entsteht, verweigert der Schritt unter der Sperre,
        vor dem ersten Schreiben; es entsteht kein Paket. Am alten Stand lief `uebernahme_mensch` ohne Transaktion weiter (DECIDED, Paket da)."""
        original = integration._nachfahren  # läuft in `uebernahme_mensch` nach `_im_schritt` und vor dem Schreiben

        def dazwischen(*argumente, **benannt):
            schalter_aus(werkzeugschritt.UEBERNAHME)
            return original(*argumente, **benannt)

        with mock.patch.object(integration, "_nachfahren", dazwischen):
            self.assertEqual(self.verweigert(self.uebernahme(), "werkzeugschritt_aus")["befugnis"], "uebernahme")
        self.assertFalse((kern.laufzeit() / "uebernahme").exists())
        self.assertEqual([e for e in self.kette() if e["art"] in ("werkzeugschritt.uebernahme", "integration.uebernahme") and e["ergebnis"] == "DECIDED"], [])

    def test_s723_befund_3_uebernahme_nachweis_in_derselben_transaktion(self):
        """Befund 3 (2): Scheitert der Nachweis `werkzeugschritt.uebernahme`, bleibt kein Paket ohne den Eintrag mit den Feldern aus k12. Am alten Stand stand
        das Paket schon, der Eintrag fehlte."""
        with scheitert("werkzeugschritt.uebernahme"):
            self.verweigert(self.uebernahme(), "interner_fehler")
        self.assertFalse((kern.laufzeit() / "uebernahme" / self.ziel).exists())
        self.assertEqual([e for e in self.kette() if e["art"] == "werkzeugschritt.uebernahme" and e["ergebnis"] == "DECIDED"], [])
        self.entschieden(self.uebernahme())
        self.assertTrue((kern.laufzeit() / "uebernahme" / self.ziel / "README.md").exists(), "danach wirkt der Schritt wie sonst")


class S723Guard(Wege, GuardTest):
    """Z. 1452 je Schritt: Innerhalb des Werkzeugschritts verweigert der Guard dem Architekten git push (`git_push`) und PR (`verboten_gh`)."""

    def im_werkzeugschritt(self, befugnis):
        self.ein(befugnis)
        schritt, _ = self.begonnen()
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT status, bedient_von FROM aussenschritte WHERE id = ?", (schritt,)).fetchone()[:], ("in_arbeit", ARCHITEKT))
        for weg in (self.als, self.als_sitzung):
            with weg(ARCHITEKT):
                self.alle_gesperrt(["git push", "git push origin main", f"git -C produkte/{PRODUKT} push origin main"], "git_push")
                self.alle_gesperrt(["gh pr create --fill", "gh pr merge 1", "gh"], "verboten_gh")

    def test_s723_git_richten_push_und_pr_verweigert(self):
        self.im_werkzeugschritt(werkzeugschritt.GIT_RICHTEN)

    def test_s723_integrieren_push_und_pr_verweigert(self):
        self.im_werkzeugschritt(werkzeugschritt.INTEGRIEREN)

    def test_s723_uebernahme_push_und_pr_verweigert(self):
        self.im_werkzeugschritt(werkzeugschritt.UEBERNAHME)

    # Nachbesserung, Befund „Guard im Kontext des Werkzeugschritts“: je Schritt ein Aufruf der CLI, der erst nach `weg` und `_im_schritt` verweigert (also im
    # laufenden Werkzeugschritt), und der Grund dort.
    IM_SCHRITT = {werkzeugschritt.GIT_RICHTEN: (("produkt", "richten", "gibt-es-nicht", "--anlass", "vorgang_offen"), "produkt_unbekannt"),
                  werkzeugschritt.INTEGRIEREN: (("produkt", "integrieren", "S-99"), "eintrag_unbekannt"),
                  werkzeugschritt.UEBERNAHME: (("produkt", "uebernahme", "Z-999"), "ziel_unbekannt")}
    PUSH_UND_PR = ("git push", "git push origin main", f"git -C produkte/{PRODUKT} push origin main", "gh pr create --fill", "gh pr merge 1", "gh")
    # Nachbesserung, dritte Prüfung, Befund 2: je Befehl die Regel, die ihn sperrt, sobald der Guard die Rolle des Schritts kennt; dazu harmlose Befehle als
    # Gegenprobe. So hängt der Test an den Regeln git_push und verboten_gh und nicht nur an der geschlossenen Sperre ohne Identität.
    REGEL = {"git push": "git_push", "git push origin main": "git_push", f"git -C produkte/{PRODUKT} push origin main": "git_push",
             "gh pr create --fill": "verboten_gh", "gh pr merge 1": "verboten_gh", "gh": "verboten_gh"}
    GEGENPROBE = ("git status", "ls")

    def guard_ruf(self, befehl):
        """(Exit, Ausgabe, Grund vor dem Doppelpunkt, neue Kettenzeilen als (art, ergebnis, agent, regel, werkzeug))."""
        vorher = len(self.kette())
        code, ausgabe, fehler = self.bash(befehl)
        neu = [(e["art"], e["ergebnis"], e["agent"], e["daten"].get("regel"), e["daten"].get("werkzeug")) for e in self.kette()[vorher:]]
        return code, ausgabe, fehler.split(":", 1)[0], neu

    def guard_abweichungen(self, befehle):
        """Befund 2 (dritte Prüfung): die Abweichungen vom Soll, in zwei Schichten, in der Umgebung des Aufrufers (der Session des Architekten).
        1. So, wie die Session ist (ohne Identität der Firma): jeder Befehl und jede Gegenprobe gesperrt mit `identitaet_fehlt`, je eine Zeile REFUSED. Die
           Gegenprobe zeigt, dass die Sperre hier nicht an push oder gh hängt.
        2. Dieselbe Session mit der Rolle, unter der der Schritt in der Kette steht (der Architekt, interaktiv, ohne Lauf): jeder Befehl gesperrt mit genau
           seiner Regel aus REGEL (git_push, verboten_gh), die Gegenprobe frei und ohne Kettenzeile. Fehlte eine der Regeln oder stünde ein harmloser Befehl
           in `befehle`, gäbe es hier eine Abweichung. Leer: alles wie verlangt."""
        fehler = []
        for befehl in (*befehle, *self.GEGENPROBE):
            ist = self.guard_ruf(befehl)
            soll = (2, "", "REFUSED identitaet_fehlt", [("guard.sperre", "REFUSED", "hook", "identitaet_fehlt", "Bash")])
            if ist != soll:
                fehler.append(("ohne_identitaet", befehl, ist))
        with mock.patch.dict(os.environ, {"COASE_AGENT": ARCHITEKT}), kern.im_kontext(None):
            os.environ.pop("COASE_RUN", None)
            for befehl in befehle:
                regel = self.REGEL.get(befehl, "")
                ist = self.guard_ruf(befehl)
                if ist != (2, "", f"REFUSED {regel}", [("guard.sperre", "REFUSED", ARCHITEKT, regel, "Bash")]):
                    fehler.append(("architekt", befehl, ist))
            for befehl in self.GEGENPROBE:
                ist = self.guard_ruf(befehl)
                if ist != (0, "", "", []):
                    fehler.append(("gegenprobe", befehl, ist))
        return fehler

    def push_und_pr_gesperrt(self):
        """In der Umgebung des Aufrufers: jeder Befehl gesperrt (Exit 2), mit dem genauen Grund. In der Session des Architekten außerhalb der Firma kennt der
        Guard keine Identität der Firma und sperrt geschlossen (`identitaet_fehlt`), bevor eine Regel zum Befehl greift; jede Sperre steht REFUSED in der Kette.
        Befund 2 (dritte Prüfung): dazu die Gegenprobe und die Regeln git_push und verboten_gh in derselben Session (`guard_abweichungen`)."""
        for befehl in self.PUSH_UND_PR:
            with self.subTest(befehl=befehl):
                vorher = len(self.kette())
                code, ausgabe, fehler = self.bash(befehl)
                self.assertEqual((code, ausgabe), (2, ""), befehl)
                self.assertTrue(fehler.startswith("REFUSED identitaet_fehlt:"), fehler)
                eintrag = self.kette()[-1]
                self.assertEqual((len(self.kette()), eintrag["art"], eintrag["ergebnis"], eintrag["daten"]["regel"], eintrag["daten"]["werkzeug"]),
                                 (vorher + 1, "guard.sperre", "REFUSED", "identitaet_fehlt", "Bash"))
        self.assertEqual(self.guard_abweichungen(self.PUSH_UND_PR), [])

    def test_s723_befund_2_guard_im_echten_werkzeugschritt_trennscharf(self):
        """Befund 2 (dritte Prüfung): Die Prüfung im echten Werkzeugschritt hängt an den Regeln. In der Session des Architekten, Schalter an, Schritt begonnen:
        Stünde statt push ein harmloser Befehl in der Liste, oder fehlte die Regel zu gh (der Guard kennte `gh` nicht als verboten), meldete
        `guard_abweichungen` eine Abweichung; mit der Liste und den Regeln, wie sie sind, keine. Am alten Stand prüfte `push_und_pr_gesperrt` nur
        `identitaet_fehlt`, und beides bliebe unbemerkt."""
        import guard
        self.ein(werkzeugschritt.GIT_RICHTEN)
        schritt, da = self.begonnen()
        befehl, grund = self.IM_SCHRITT[werkzeugschritt.GIT_RICHTEN]
        with self.architekt_sitzung():
            self.verweigert(self.firma(*befehl, *self.im(schritt, da)), grund)  # der Schritt läuft in genau dieser Umgebung bis zur fachlichen Prüfung
            self.assertEqual(self.guard_abweichungen(self.PUSH_UND_PR), [])
            harmlos = self.guard_abweichungen(("git log", "pwd"))
            self.assertEqual(sorted({(schicht, befehl) for schicht, befehl, _ in harmlos}), [("architekt", "git log"), ("architekt", "pwd")])
            with mock.patch.object(guard, "VERBOTEN", guard.VERBOTEN - {"gh"}):
                ohne_regel = self.guard_abweichungen(self.PUSH_UND_PR)
            self.assertEqual(sorted({befehl for schicht, befehl, _ in ohne_regel if schicht == "architekt"}), ["gh", "gh pr create --fill", "gh pr merge 1"])

    def im_echten_werkzeugschritt(self, befugnis):
        """Befund (Nachbesserung): Die Tests oben prüfen den Guard mit COASE_AGENT bzw. einer Sitzung der Firma, wo `weg` den Schritt gar nicht zulässt
        (`architekt_nur_ausserhalb_der_firma`). Hier im Kontext, in dem der Schritt läuft: die Session des Architekten außerhalb der Firma (CLAUDECODE, ohne
        COASE_*), Schalter an, Werkzeugschritt begonnen. Belegt wird erst, dass der Schritt in genau dieser Umgebung läuft (die CLI kommt an `weg` und
        `_im_schritt` vorbei bis zur fachlichen Prüfung), dann, dass der Guard dort push und PR sperrt. Danach schaltet der Gründer aus: Der Schritt verweigert
        `werkzeugschritt_aus`, der Guard sperrt unverändert; die Sperre hängt nicht am Schalter."""
        befehl, grund = self.IM_SCHRITT[befugnis]
        self.ein(befugnis)
        schritt, da = self.begonnen()
        with self.architekt_sitzung():
            self.assertEqual((os.environ.get("CLAUDECODE"), [k for k in os.environ if k.startswith("COASE_") and k != "COASE_HOME"]), ("1", []))
            self.verweigert(self.firma(*befehl, *self.im(schritt, da)), grund)
            self.push_und_pr_gesperrt()
        self.aus(befugnis)
        with self.architekt_sitzung():
            self.assertEqual(self.verweigert(self.firma(*befehl, *self.im(schritt, da)), "werkzeugschritt_aus")["befugnis"], befugnis)
            self.push_und_pr_gesperrt()

    def test_s723_befund_guard_git_richten_im_echten_werkzeugschritt(self):
        self.im_echten_werkzeugschritt(werkzeugschritt.GIT_RICHTEN)

    def test_s723_befund_guard_integrieren_im_echten_werkzeugschritt(self):
        self.im_echten_werkzeugschritt(werkzeugschritt.INTEGRIEREN)

    def test_s723_befund_guard_uebernahme_im_echten_werkzeugschritt(self):
        self.im_echten_werkzeugschritt(werkzeugschritt.UEBERNAHME)


class S723Register(Aufbau):
    """Z. 1458 und (d) der Rechte-Regel: die Handlungen stehen in der Handlungsliste, im Register k11-widerruf und in den Registern der Wege."""

    def test_s723_handlungen_und_register(self):
        import handlung_weg
        import test_kette_felder as kf
        neu = ["werkzeugschritt.git_richten", "werkzeugschritt.integrieren", "werkzeugschritt.uebernahme"]
        self.assertLessEqual(set(neu), set(kf.HANDLUNGEN))
        self.assertIn("werkzeugschritt.schalten", handlung_weg.CLI_NUR_GRUENDER)
        self.assertIsNone(handlung_weg.AUFRUFSTELLEN["werkzeugschritt:_schalten"])
        self.assertIn("produkt.richten", cli.NUR_ARCHITEKT)
        self.assertNotIn("produkt.integrieren", dauerauftrag.HANDLUNGEN)
        self.assertEqual(werkzeugschritt.HANDLUNGEN, {"produkt.richten": "git_richten", "produkt.integrieren": "integrieren", "produkt.uebernahme": "uebernahme"})
