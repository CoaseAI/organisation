"""S-653 (Messzeit senken, Teil c): aus `test_takt.py` unverändert hierher verschoben, damit keine Testdatei die Dauer der Suite bestimmt:
Notbremse, Dauerlauf, Wecken und Runden, leeres Feature und zweite Prüfzelle. Basisklasse und Hilfen bleiben in `test_takt.py`.

Der Dateiname liegt in test_[k-z]*.py (Suite org-plattform-2), wie `test_takt.py`.
"""
import contextlib
import io
import json
import threading
import time
from datetime import timedelta
from unittest import mock

from test_launcher import LauferTest
from test_takt import haelt

from nachweis import entscheidung_buchen

import aussen
from test_backlog import fortsetzungen_verbrauchen  # noqa: E402
import backlog
import bus
import dashboard
import falsches_claude
import kern
import launcher
import planung
import prueflauf
import rahmen
import takt


class Notbremse(LauferTest):
    """Block 5 von 0.13.0 (Lücken g und k): Fehlläufe in Folge mit derselben Ursache halten den Takt an, bis Gruender `./firma start` sagt."""
    AUTH = dict(falsches_claude.ERFOLG, is_error=True, total_cost_usd=0, modelUsage={},
                result="Failed to authenticate. API Error: 401 " + json.dumps({"type": "error", "error": {"type": "authentication_error", "message": "OAuth token has expired."}}))
    KONTINGENT = dict(falsches_claude.ERFOLG, is_error=True, result="You've hit your usage limit.", total_cost_usd=0, modelUsage={})
    MAX_TURNS = dict(falsches_claude.ERFOLG, is_error=True, subtype="error_max_turns", result="", total_cost_usd=0.01)

    def setUp(self):
        super().setUp()
        self.budget(betrag=1000)

    def eingang(self, *an):
        with kern.transaktion() as db:
            for kennung in an:
                bus.systemnachricht(db, "x", kennung, "auftrag_an", "v", "Hallo")

    def zaehler(self):
        with kern.lesen() as db:
            zeile = db.execute("SELECT zustand, anzahl, gemeldet FROM takt_versuche WHERE schluessel = ?", (takt.NOTBREMSE_MARKE,)).fetchone()
        return (zeile["zustand"], zeile["anzahl"]) if zeile else None

    def meldungen(self):
        with kern.lesen() as db:
            return [z["an"] for z in db.execute("SELECT an FROM nachrichten WHERE von = 'takt' AND vorgang = 'notbremse' ORDER BY id")]

    def einmal_mit(self, verhalten, **werte):
        self.claude.verhalten(json=verhalten, exit=1 if verhalten.get("is_error") else 0)
        return self.ok(takt.einmal(**werte))

    def ziehen(self):
        self.eingang("a1-po")
        self.einmal_mit(self.AUTH)
        return self.einmal_mit(self.AUTH)

    def test_notbremse_nach_n_gleichen_fehlern(self):
        self.eingang("a1-po")
        erster = self.einmal_mit(self.AUTH)
        self.assertEqual([(g["agent"], g["is_error"], g["ursache"]) for g in erster["gestartet"]], [("a1-po", True, "auth")])
        self.assertEqual(self.zaehler(), ("auth", 1))
        self.assertIsNone(launcher.notbremse())
        self.assertNotIn("notbremse", erster)
        zweiter = self.einmal_mit(self.AUTH)
        self.assertEqual(zweiter["notbremse"]["ursache"], "auth")
        bremse = launcher.notbremse()
        self.assertEqual({k: bremse[k] for k in ("ursache", "anzahl", "run")}, {"ursache": "auth", "anzahl": takt.NOTBREMSE["auth"], "run": zweiter["gestartet"][0]["run"]})
        self.assertTrue(kern.zeit_lesen(bremse["seit"]))
        self.assertEqual(sorted(self.meldungen()), ["gruender", "stabs-agent"])
        nachweis = self.letzter("takt.notbremse")
        self.assertEqual(sorted(nachweis["daten"]), ["anzahl", "freigabe_art", "handlung", "run", "seit", "ursache"])
        text = launcher.notbremse_datei().read_text(encoding="utf-8") + json.dumps(nachweis)
        self.assertNotIn(str(self.home), text)
        self.assertNotIn("OAuth", text, "Kein Freitext aus dem Ergebnis")
        aufrufe = len(self.claude.aufrufe())
        haelt(self, takt.einmal(), "notbremse")
        haelt(self, takt.einmal(), "notbremse")
        self.assertEqual(len(self.claude.aufrufe()), aufrufe)
        self.assertEqual(len(self.meldungen()), 2, "Genau eine Nachricht je Empfänger")
        self.assertEqual(takt.ohne_wirkung(), [])

    def test_notbremse_kontingent_drei(self):
        """Eine fällige Arbeit, die nach jeder Pause wieder am Kontingent scheitert: Die Pausen setzen den Zähler nicht zurück."""
        self.eingang("a1-po")
        for runde in range(1, takt.NOTBREMSE["kontingent"] + 1):
            daten = self.einmal_mit(self.KONTINGENT)
            self.assertEqual([g["ursache"] for g in daten["gestartet"]], ["kontingent"])
            if runde < takt.NOTBREMSE["kontingent"]:
                self.assertEqual(self.zaehler(), ("kontingent", runde))
                self.assertIsNone(launcher.notbremse())
                haelt(self, takt.einmal(), "kontingent_erschoepft")  # in der Pause startet nichts und es zählt nichts
                kern.json_schreiben(kern.laufzeit() / "kontingent.json", {"bis": "2000-01-01T00:00:00+00:00", "run": "", "agent": ""})  # Pause vorbei
        self.assertEqual(launcher.notbremse()["ursache"], "kontingent")
        self.assertEqual(launcher.notbremse()["anzahl"], 3)
        self.assertEqual(takt.ohne_wirkung(), [], "Kontingent zählt nicht als Weckversuch")

    def test_notbremse_andere_ursache_setzt_zurueck(self):
        self.eingang("a1-po")
        self.einmal_mit(self.AUTH)
        self.assertEqual(self.zaehler(), ("auth", 1))
        self.einmal_mit(self.MAX_TURNS)
        self.assertIsNone(self.zaehler(), "Eine Ursache ohne Schwelle setzt zurück")
        self.einmal_mit(self.AUTH)
        self.assertEqual(self.zaehler(), ("auth", 1))
        server = dict(self.AUTH, result="API Error: 529 " + json.dumps({"type": "error", "error": {"type": "overloaded_error"}}))
        self.einmal_mit(server)
        self.assertEqual(self.zaehler(), ("api_5xx", 1))
        self.einmal_mit(self.AUTH)
        self.assertEqual(self.zaehler(), ("auth", 1))
        self.assertIsNone(launcher.notbremse())

    def test_notbremse_neutral_zaehlt_und_setzt_nicht(self):
        """Eine andere Weigerung des Launchers ist weder Fehllauf noch Erfolg."""
        self.eingang("a1-po")
        self.einmal_mit(self.AUTH)
        echt = launcher.lauf
        with mock.patch.object(launcher, "lauf", lambda *a, **k: {"status": "REFUSED", "id": None, "grund": "gesperrt", "daten": {}}):
            daten = self.ok(takt.einmal())
        self.assertEqual([(g["is_error"], g["ursache"]) for g in daten["gestartet"]], [(None, "")])
        self.assertIs(launcher.lauf, echt)
        self.assertEqual(self.zaehler(), ("auth", 1))
        self.einmal_mit(self.AUTH)
        self.assertEqual(launcher.notbremse()["ursache"], "auth")

    def test_notbremse_erfolg_setzt_zurueck(self):
        self.eingang("a1-po")
        self.einmal_mit(self.AUTH)
        daten = self.einmal_mit(falsches_claude.ERFOLG)
        self.assertEqual([(g["is_error"], g["ursache"]) for g in daten["gestartet"]], [(False, "")])
        self.assertIsNone(self.zaehler())
        self.einmal_mit(self.AUTH)
        self.assertEqual(self.zaehler(), ("auth", 1))
        self.assertIsNone(launcher.notbremse())

    def test_notbremse_haelt_naechsten_block_an(self):
        self.eingang("a1-po", "a1-autor-1", "a1-autor-2")
        daten = self.einmal_mit(self.AUTH, max_parallel=1)
        self.assertEqual(len(daten["gestartet"]), takt.NOTBREMSE["auth"])
        self.assertEqual(len(self.claude.aufrufe()), takt.NOTBREMSE["auth"])
        gebremst = [u for u in daten["uebersprungen"] if u["grund"] == "notbremse"]
        self.assertEqual(len(gebremst), 1)
        self.assertNotIn(gebremst[0]["agent"], [g["agent"] for g in daten["gestartet"]])
        self.assertEqual(daten["notbremse"]["anzahl"], 2)
        self.assertEqual(self.letzter("takt.einmal")["daten"]["notbremse"], "auth")

    def test_notbremse_im_selben_block(self):
        """Parallele Fehlläufe eines Blocks zählen einzeln, in Startreihenfolge."""
        self.eingang("a1-po", "a1-autor-1", "a1-autor-2")
        daten = self.einmal_mit(self.AUTH, max_parallel=3)
        self.assertEqual(len(daten["gestartet"]), 3)
        self.assertEqual(daten["notbremse"]["run"], daten["gestartet"][1]["run"], "Ausgelöst hat der zweite Fehllauf")
        self.assertEqual(self.meldungen().count("gruender"), 1)

    SECHS = ("einheit-a-po", "einheit-a-teamcoach", "einheit-a-repair", "a1-po", "a1-autor-1", "a1-autor-2")

    def signal_nach(self, anzahl):
        """Gibt das Signal erst, wenn `anzahl` Läufe zugleich gestartet sind; so trifft jeder das Kontingent, bevor einer die Pause setzt."""
        self.claude.verhalten(json=self.KONTINGENT, exit=1, signal_frist=120)

        def geben():
            ende = time.monotonic() + 90
            while len(self.claude.aufrufe()) < anzahl and time.monotonic() < ende:
                time.sleep(0.05)
            self.claude.signal_geben()

        faden = threading.Thread(target=geben, daemon=True)
        faden.start()
        return faden

    def nichts_startet_mehr(self):
        self.eingang("a1-teamcoach")
        aufrufe = len(self.claude.aufrufe())
        self.claude.verhalten(json=falsches_claude.ERFOLG)
        for abgekoppelt in (True, False):
            haelt(self, takt.einmal(abgekoppelt=abgekoppelt), "notbremse")
        self.assertEqual(len(self.claude.aufrufe()), aufrufe)

    def test_s1294_sechs_treffer_abgekoppelt_eine_meldung_je_empfaenger(self):
        """S-1294 (k2): Die Treffer 4 bis 6 kommen nach dem Ziehen an und melden nicht erneut."""
        self.eingang(*self.SECHS)
        faden = self.signal_nach(6)
        daten = self.ok(takt.einmal(abgekoppelt=True))
        self.assertEqual(len(daten["gestartet"]), 6, "Standard ohne Angabe: sechs zugleich")
        faden.join(100)
        ende = time.monotonic() + 100
        while takt.LAEUFT and time.monotonic() < ende:
            time.sleep(0.05)
        self.assertFalse(takt.LAEUFT)
        self.assertEqual(self.claude.ausgeblieben(), [])
        self.assertEqual(len(self.claude.aufrufe()), 6)
        self.assertEqual(launcher.notbremse()["ursache"], "kontingent")
        self.assertEqual(launcher.notbremse()["anzahl"], takt.NOTBREMSE["kontingent"], "die stehende Bremse bleibt unverändert")
        self.assertEqual(self.zaehler(), ("kontingent", 6), "die Zählregel ist unverändert")
        self.assertEqual(sorted(self.meldungen()), ["gruender", "stabs-agent"])
        self.assertEqual(sum(e["art"] == "takt.notbremse" for e in self.kette()), 1, "ein Nachweis")
        self.nichts_startet_mehr()
        self.assertEqual(len(self.meldungen()), 2)

    def test_s1294_sechs_treffer_in_bloecken_eine_meldung_je_empfaenger(self):
        self.eingang(*self.SECHS, "a1-teamcoach")
        faden = self.signal_nach(6)
        daten = self.ok(takt.einmal(abgekoppelt=False))
        faden.join(100)
        self.assertEqual(self.claude.ausgeblieben(), [])
        self.assertEqual(len(daten["gestartet"]), 6)
        self.assertEqual(len(self.claude.aufrufe()), 6, "der siebte startet nicht")
        self.assertEqual([u["grund"] for u in daten["uebersprungen"] if u["grund"] == "notbremse"], ["notbremse"])
        self.assertEqual(daten["notbremse"]["ursache"], "kontingent")
        self.assertEqual(sorted(self.meldungen()), ["gruender", "stabs-agent"])
        self.nichts_startet_mehr()
        self.assertEqual(len(self.meldungen()), 2)

    def test_dauer_laeuft_bei_notbremse_leer(self):
        self.ziehen()
        aufrufe = len(self.claude.aufrufe())
        verweigert = len([e for e in self.kette() if e["ergebnis"] == "REFUSED"])
        ausgabe = io.StringIO()
        with mock.patch("time.sleep"), contextlib.redirect_stdout(ausgabe):
            antwort = takt.dauer(0, durchgaenge=3)
        self.assertEqual(self.ok(antwort)["durchgaenge"], 3)
        self.assertEqual(len(self.claude.aufrufe()), aufrufe)
        self.assertEqual(len([e for e in self.kette() if e["ergebnis"] == "REFUSED"]), verweigert, "Leerlauf ohne Weigerung je Minute in der Kette")
        zeilen = ausgabe.getvalue().splitlines()
        self.assertEqual(len(zeilen), 6, "Je Durchgang ein Hinweis auf die Notbremse und die Zeile des Durchgangs")
        self.assertEqual(sum("Notbremse" in z for z in zeilen), 3, zeilen)
        self.assertNotIn(str(self.home), ausgabe.getvalue())
        with mock.patch.object(takt, "einmal", return_value={"status": "REFUSED", "grund": "notbremse", "id": None, "daten": {}}), mock.patch.object(launcher, "notbremse", return_value=None), \
                mock.patch("time.sleep"), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(self.ok(takt.dauer(0, durchgaenge=2))["durchgaenge"], 2, "Die Weigerung notbremse beendet dauer nicht")

    def test_start_hebt_notbremse_auf(self):
        self.ziehen()
        self.assertTrue(launcher.notbremse())
        with self.als(None):
            self.ok(launcher.oeffnen("gruender"))
        self.assertIsNone(launcher.notbremse())
        self.assertFalse(launcher.notbremse_datei().exists())
        self.assertIsNone(self.zaehler())
        self.assertEqual(self.letzter("launcher.oeffnen")["daten"], {"notbremse": "auth"})
        daten = self.einmal_mit(falsches_claude.ERFOLG)
        self.assertEqual([g["agent"] for g in daten["gestartet"]], ["a1-po"], "S-419 (R-5): Die Meldung der Notbremse ist info.* und weckt den Stab nicht")
        with self.als("stabs-agent"):
            eingang = self.ok(bus.eingang())["nachrichten"]
        self.assertEqual([(n["code"], n["vorgang"]) for n in eingang if n["vorgang"] == "notbremse"], [("info.system.notice", "notbremse")], "Sie bleibt in seinem Eingang")

    def test_unlesbare_notbremse_gilt(self):
        launcher.notbremse_datei().write_text("kaputt", encoding="utf-8")
        self.assertEqual(launcher.notbremse()["ursache"], "unbekannt")
        haelt(self, takt.einmal(), "notbremse")

    def test_infrafehler_zaehlt_nicht_als_versuch(self):
        """Ein abgebrochener Lauf kostet den Deckel, zählt aber nicht gegen MAX_VERSUCHE; ebenso ein Serverfehler mit Kosten."""
        self.eingang("a1-po")
        self.claude.verhalten(ausgabe="", exit=137)
        for _ in range(takt.MAX_VERSUCHE + 2):
            daten = self.ok(takt.einmal())
            self.assertEqual([(g["agent"], g["ursache"]) for g in daten["gestartet"]], [("a1-po", "abgebrochen")])
        server = dict(self.AUTH, result="API Error: 500", total_cost_usd=0.05)
        for _ in range(takt.NOTBREMSE["api_5xx"] - 1):
            self.assertEqual([g["ursache"] for g in self.einmal_mit(server)["gestartet"]], ["api_5xx"])
        self.assertEqual(takt.ohne_wirkung(), [])
        self.assertIsNone(launcher.notbremse())
        with kern.lesen() as db:
            self.assertIsNone(db.execute("SELECT 1 FROM takt_versuche WHERE schluessel LIKE 'eingang:%'").fetchone())

    def test_max_turns_zaehlt_weiter(self):
        self.eingang("a1-po")
        for _ in range(takt.MAX_VERSUCHE):
            self.assertEqual([g["ursache"] for g in self.einmal_mit(self.MAX_TURNS)["gestartet"]], ["sonst:error_max_turns"])
        vierter = self.einmal_mit(self.MAX_TURNS)
        self.assertEqual(vierter["gestartet"], [])
        self.assertIn("ohne_wirkung", [u["grund"] for u in vierter["uebersprungen"]])
        self.assertEqual(takt.ohne_wirkung(), ["eingang:a1-po:eingang:a1-po"])
        self.assertIsNone(launcher.notbremse())

    def test_alte_versuche_behalten_notbremse(self):
        self.eingang("a1-po")
        self.einmal_mit(self.AUTH)
        self.assertEqual(self.zaehler(), ("auth", 1))
        with kern.transaktion() as db:
            db.execute("UPDATE nachrichten SET status = 'erledigt' WHERE an = 'a1-po'")
        self.assertEqual(self.ok(takt.einmal())["gestartet"], [], "Nichts mehr fällig")
        self.assertEqual(self.zaehler(), ("auth", 1), "Die Marke hängt an keiner einzelnen Arbeit")
        takt._alte_versuche_entfernen([])
        self.assertEqual(self.zaehler(), ("auth", 1))
        self.assertIn(takt.NOTBREMSE_MARKE, takt.BLEIBEN)
        with kern.transaktion() as db:
            db.execute("UPDATE takt_versuche SET gemeldet = 1 WHERE schluessel = ?", (takt.NOTBREMSE_MARKE,))
        self.assertEqual(takt.ohne_wirkung(), [])


class Dauerlauf(LauferTest):
    """Block 5 von 0.13.0 (Lücke k): höchstens ein Dauerlauf, mit Herzschlag."""

    def dauer(self, durchgaenge=1):
        with mock.patch("time.sleep"), contextlib.redirect_stdout(io.StringIO()):
            return takt.dauer(0, durchgaenge=durchgaenge)

    def test_zweites_dauer_verweigert(self):
        self.assertLessEqual(takt.DAUER_FRIST_S, 600, "Ein abgestürzter Halter blockiert höchstens zehn Minuten")
        self.assertLess(takt.HERZSCHLAG_S * 2, takt.DAUER_FRIST_S)
        self.ok(takt._dauer_nehmen("anderer"))
        antwort = self.dauer()
        self.nein(antwort, "takt_dauer_laeuft")
        self.assertEqual(self.claude.aufrufe(), [])
        self.assertEqual(json.loads(takt._dauer_datei().read_text(encoding="utf-8"))["kennung"], "anderer", "Die fremde Sperre bleibt")
        self.assertEqual(self.letzter("takt._dauer_nehmen")["ergebnis"], "REFUSED")
        import sicherung
        self.assertTrue(sicherung.safe_state_pruefen()["sicher"], "Der Dauerlauf hält keine Sicherung an")
        spaeter = kern.jetzt() + timedelta(seconds=takt.DAUER_FRIST_S + 1)
        with mock.patch.object(kern, "jetzt", return_value=spaeter):
            self.ok(self.dauer())
        self.assertFalse(takt._dauer_datei().exists(), "Wer endet, gibt die Sperre frei")
        self.assertNotIn("takt-herzschlag", [t.name for t in threading.enumerate()])

    def test_herzschlag_haelt_die_sperre_frisch(self):
        self.ok(takt._dauer_nehmen("ich"))
        spaeter = kern.jetzt() + timedelta(seconds=takt.DAUER_FRIST_S - 30)
        with mock.patch.object(kern, "jetzt", return_value=spaeter):
            self.assertTrue(takt._herzschlag_schreiben("ich"))
        with mock.patch.object(kern, "jetzt", return_value=spaeter + timedelta(seconds=60)):
            self.nein(takt._dauer_nehmen("anderer"), "takt_dauer_laeuft")
            self.assertFalse(takt._herzschlag_schreiben("anderer"), "Ein fremder frischer Herzschlag gehört dem anderen")
        takt._dauer_loesen("anderer")
        self.assertTrue(takt._dauer_datei().exists(), "Nur die eigene Sperre wird gelöst")
        takt._dauer_loesen("ich")
        self.assertFalse(takt._dauer_datei().exists())

    def test_verlorene_sperre_endet_mit_weigerung(self):
        """Übernimmt ein anderer Dauerlauf die Sperre (etwa nach einem Herzschlag, der zu lange ausblieb), endet dieser und lässt die fremde stehen."""
        def einmal(max_parallel=None, **_):
            with kern.transaktion():  # wie ein anderer Dauerlauf: unter BEGIN IMMEDIATE, sonst überschriebe ein Herzschlag mitten im Schreiben
                kern.json_schreiben(takt._dauer_datei(), {"kennung": "anderer", "pid": 1, "herzschlag": kern.jetzt_iso()})
            threading.Event().wait(0.5)  # der Herzschlag-Thread bemerkt es; time.sleep ist ersetzt
            return {"status": "DECIDED", "id": None, "grund": None, "daten": {"gestartet": [], "uebersprungen": [], "verben_geschlossen": []}}
        with mock.patch.object(takt, "HERZSCHLAG_S", 0.05), mock.patch.object(takt, "einmal", einmal):
            antwort = self.dauer(durchgaenge=3)
        self.nein(antwort, "takt_dauer_laeuft")
        self.assertEqual(json.loads(takt._dauer_datei().read_text(encoding="utf-8"))["kennung"], "anderer")
        self.assertNotIn("takt-herzschlag", [t.name for t in threading.enumerate()])

    def test_logzeile_je_durchgang_ohne_pfade(self):
        self.budget()
        self.story_bereit()
        ausgabe = io.StringIO()
        with mock.patch("time.sleep"), contextlib.redirect_stdout(ausgabe):
            self.ok(takt.dauer(0, durchgaenge=2, abgekoppelt=False))  # ohne Daemon-Threads, die nach dem Test ins Temp-Verzeichnis schreiben
        zeilen = ausgabe.getvalue().splitlines()
        self.assertEqual(len(zeilen), 2)
        self.assertIn("gestartet 1", zeilen[0])
        self.assertNotIn(str(self.home), ausgabe.getvalue())
        kern.stop_pfad().write_text("x", encoding="utf-8")
        ausgabe = io.StringIO()
        with mock.patch("time.sleep"), contextlib.redirect_stdout(ausgabe):
            self.ok(takt.dauer(0, durchgaenge=1, abgekoppelt=False))
        self.assertIn("STOP", ausgabe.getvalue())

    def test_sigterm_im_block_loest_taktsperre_und_beendet_eigene_laeufe(self):
        """SIGTERM kommt im Hauptthread als KeyboardInterrupt an, während er auf den Block wartet."""
        self.budget()
        self.story_bereit()
        beendet = []

        def starten(eintrag):
            time.sleep(0.3)
            return {"art": eintrag["art"], "agent": eintrag["agent"], "gegenstand": eintrag["gegenstand"], "status": "DECIDED", "grund": None, "run": "L-x", "is_error": False, "ursache": ""}

        echt = takt.ThreadPoolExecutor

        class Pool(echt):
            def map(self, *args, **kwargs):
                ergebnis = super().map(*args, **kwargs)
                raise KeyboardInterrupt  # wie der Handler aus cli, mitten im Warten

        with mock.patch.object(takt, "_starten", starten), mock.patch.object(takt, "ThreadPoolExecutor", Pool), \
                mock.patch.object(launcher, "eigene_beenden", lambda: beendet.append(True) or []):
            with self.assertRaises(KeyboardInterrupt):
                takt.einmal()
        self.assertEqual(beendet, [True])
        with kern.lesen() as db:
            self.assertIsNone(db.execute("SELECT 1 FROM sperren WHERE agent = ?", (takt.TAKT_SPERRE,)).fetchone())


class WeckenUndRunden(LauferTest):
    """0.13.0, Block 1 (Lücken a, b, n): nur echte Sperren in Status und Ampel, Vorgängerinnen, ein Weckruf nach dem Außenschritt, Runden in der Wartezeit,
    Deckel je Runde, Claim beim Warten, Erinnerung an lange Außenschritte."""

    def setUp(self):
        super().setUp()
        self.budget()
        self.budget(einheit="pruefzelle")

    def marke(self, schluessel):
        with kern.lesen() as db:
            zeile = db.execute("SELECT * FROM takt_versuche WHERE schluessel = ?", (schluessel,)).fetchone()
        return dict(zeile) if zeile else None

    def eintrag(self, story):
        with kern.lesen() as db:
            return dict(db.execute("SELECT * FROM eintraege WHERE id = ?", (story,)).fetchone())

    def setze(self, story, **werte):
        with kern.transaktion() as db:
            db.execute(f"UPDATE eintraege SET {', '.join(f'{k} = ?' for k in werte)} WHERE id = ?", (*werte.values(), story))

    def meldungen(self, an, vorgang):
        with kern.lesen() as db:
            return [z["inhalt"] for z in db.execute("SELECT inhalt FROM nachrichten WHERE von = 'takt' AND an = ? AND vorgang = ? ORDER BY rowid", (an, vorgang))]

    def umsetzung(self, antwort):
        return [(g["agent"], g["gegenstand"]) for g in self.ok(antwort)["gestartet"] if g["art"] == "umsetzung"]

    def status(self):
        import cli
        ausgabe = io.StringIO()
        with self.als(None), contextlib.redirect_stdout(ausgabe):
            self.assertEqual(cli.main(["status"]), 0)
        return ausgabe.getvalue()

    def aussenschritt(self, agent, bezug, zweck="Probe von außen"):
        with self.als(agent):
            return self.ok(aussen.aussenschritt_anlegen("probe", bezug, zweck, "Log der Probe", wirkung="keine"))["id"]

    def abschliessen(self, kennung):
        with self.als(None):
            return self.ok(aussen.abschliessen_mensch("gruender", kennung, notiz="fertig"))

    def runden(self, story, n, agent="a1-autor-1"):
        for _ in range(n):
            with self.als(agent):
                self.ok(backlog.ziehen(story))
                self.ok(backlog.zurueckgeben(story, "geht nicht"))

    def fortsetzen(self, story):
        with self.als("a1-po"):
            kennung = self.ok(entscheidung_buchen("team", f"{story} fortsetzen", ["fortsetzen", "anders schneiden"], "fortsetzen", "Begründung", "eine Runde", "2026-12-31", ["lesen"], story))["id"]
            return self.ok(backlog.fortsetzen(story, kennung))

    def abnehmen(self, story):
        with self.als("a1-teamcoach"):
            self.ok(backlog.team_pruefung(story))
        with self.als("qs-pruefer-1"):
            self.ok(backlog.aussen_pruefung(story))
        with self.als("a1-po"):
            self.ok(backlog.abnehmen(story, messungen=self.abnahme_messungen(story)))

    # --- (a) Anzeige und Sperren ---

    def test_meldemarke_faellt_nach_abnahme(self):
        """e046-9: Eine Meldemarke galt bisher für immer (BLEIBEN). Jetzt fällt sie, sobald die Runde wechselt oder die Story am Ende ist."""
        story = self.story_berichtet()
        with self.als("a1-teamcoach"):
            self.ok(backlog.befund(story, "einwand", "x", kriterium="s1", beleg="b"))
        self.ok(takt.einmal())
        self.assertIn(f"einwand:{story}:1", takt.ohne_wirkung())
        self.assertIn(f"Angehalten und gemeldet, der Takt weckt nicht: einwand:{story}:1", self.status())
        with self.als("a1-teamcoach"):
            self.ok(backlog.zurueckgeben(story, "Einwand"))
        self.assertNotIn(f"einwand:{story}:1", takt.ohne_wirkung(), "Die Runde hat gewechselt, auch ohne Durchgang")
        self.ok(takt.einmal())
        self.assertIsNone(self.marke(f"einwand:{story}:1"), "Der Durchgang räumt sie")
        with kern.transaktion() as db:  # wie vom Takt gemeldet, in der laufenden Runde 2
            db.execute("INSERT INTO takt_versuche (schluessel, zustand, anzahl, gemeldet) VALUES (?, '', 0, 1)", (f"fachregel:{story}:2",))
        self.assertIn(f"fachregel:{story}:2", takt.ohne_wirkung())
        self.story_berichtet(story=story)
        self.abnehmen(story)
        self.assertNotIn(f"fachregel:{story}:2", takt.ohne_wirkung(), "Die Story ist am Ende")
        self.assertNotIn("Angehalten und gemeldet", self.status())
        self.ok(takt.einmal())
        self.assertIsNone(self.marke(f"fachregel:{story}:2"))

    def test_status_zeigt_keine_zeile_mit_altem_zustand(self):
        """Halt B ist gemeldet; dann zieht ein T-UT die Story von Hand. Ohne weiteren Durchgang (etwa unter STOP) zeigen Status und Ampel den alten Fall nicht,
        der nächste Durchgang löscht die gemeldete Zeile."""
        story = self.story_bereit()
        for _ in range(takt.MAX_VERSUCHE + 1):
            self.ok(takt.einmal())
        self.assertIn(f"umsetzung::{story}", takt.ohne_wirkung())
        self.assertIn(f"Geweckt ohne Wirkung, der Takt weckt nicht mehr: umsetzung::{story}", self.status())
        self.assertIn("Arbeit steht", dashboard._ampel(dashboard.stand()))
        with self.als("a1-autor-1"):
            self.ok(backlog.ziehen(story))
        self.assertEqual(self.marke(f"umsetzung::{story}")["gemeldet"], 1, "Die Zeile steht noch in der Tabelle")
        self.assertEqual(takt.ohne_wirkung(), [])
        self.assertNotIn("Geweckt ohne Wirkung", self.status())
        self.assertEqual(dashboard._ampel(dashboard.stand()), "GRÜN")
        spaeter = kern.jetzt() + timedelta(minutes=31)  # S-461: Ziehen von Hand ist weder Commit noch Bericht, die Weckbremse endet erst nach ihrem Fenster
        with mock.patch.object(kern, "jetzt", lambda: spaeter):
            self.ok(takt.einmal())
        marke = self.marke(f"umsetzung::{story}")
        self.assertEqual((marke["zustand"], marke["gemeldet"]), (f"weiter|gezogen|1|{self.eintrag(story)['fence']}", 0), "neuer Zustand, neu gezählt")

    def test_melden_nach_zustandswechsel_meldet_neu(self):
        """`_melden` brach bisher bei jeder gemeldeten Zeile ab. Jetzt nur bei gleichem Zustand; ein neuer Zustand meldet einmal neu und steht in der Zeile."""
        story = self.story_bereit()
        self.runden(story, backlog.MAX_RUNDEN)
        self.assertEqual(self.umsetzung(takt.einmal()), [])
        self.assertEqual(len(self.meldungen("a1-po", story)), 1)
        alt = self.marke(f"umsetzung::{story}")["zustand"]
        self.setze(story, geaendert="2026-01-01T00:00:00+00:00")  # ein neuer Zustand ohne Durchgang dazwischen
        self.assertNotIn(f"umsetzung::{story}", takt.ohne_wirkung(), "Die Zeile trägt den alten Zustand")
        self.assertEqual(self.umsetzung(takt.einmal()), [])
        self.assertEqual(len(self.meldungen("a1-po", story)), 2, "neuer Zustand, neue Meldung")
        neu = self.marke(f"umsetzung::{story}")
        self.assertEqual((neu["gemeldet"], neu["zustand"]), (1, backlog.zustand(self.eintrag(story))))
        self.assertNotEqual(neu["zustand"], alt)
        self.assertIn(f"umsetzung::{story}", takt.ohne_wirkung())
        self.ok(takt.einmal())
        self.assertEqual(len(self.meldungen("a1-po", story)), 2, "gleicher Zustand, keine weitere")

    def test_ampel_zeigt_notbremse(self):
        """b5-8: Bei aktiver Notbremse steht die Ampel nicht auf GRÜN, auch in `./firma lage` und im Dashboard."""
        self.assertEqual(dashboard._ampel(dashboard.stand()), "GRÜN")
        kern.json_schreiben(launcher.notbremse_datei(), {"ursache": "kontingent", "anzahl": 3, "run": "L-1", "seit": kern.jetzt_iso()})
        lage = dashboard._ampel(dashboard.stand())
        self.assertEqual(lage, "ROT: Notbremse des Takts (kontingent)")
        self.assertIn("**Lage: ROT: Notbremse des Takts (kontingent)**", dashboard.unternehmen())
        self.assertEqual(self.ok(dashboard.erzeugen())["ampel"], lage)
        with self.als(None):
            self.ok(launcher.oeffnen("gruender"))
        self.assertEqual(dashboard._ampel(dashboard.stand()), "GRÜN")

    # --- (b, n) Außenschritt ---

    def test_nach_aussenschritt_genau_ein_weckruf_trotz_zaehler(self):
        story, fence = self.story_gezogen()
        with self.als("a1-autor-1"):
            self.ok(backlog.bericht_abgeben(story, fence, "halb", [], fertig=False))
        kennung = self.aussenschritt("a1-autor-1", story)
        zustand = f"weiter|in_arbeit|1|{fence}"
        with kern.transaktion() as db:  # aufgebraucht, etwa weil Gruender abschließt, bevor ein Durchgang das Warten sieht
            db.execute("INSERT OR REPLACE INTO takt_versuche (schluessel, zustand, anzahl, gemeldet) VALUES (?, ?, ?, 1)", (f"umsetzung::{story}", zustand, takt.MAX_VERSUCHE))
        self.abschliessen(kennung)
        arbeit = [a for a in takt.faellige_arbeit()[0] if a["gegenstand"] == story]
        self.assertEqual([(a["art"], a["agent"], a["zustand"], a.get("aussen")) for a in arbeit], [("umsetzung", "a1-autor-1", zustand, [kennung])])
        self.assertEqual(self.umsetzung(takt.einmal()), [("a1-autor-1", story)], "genau ein Weckruf trotz Zähler")
        self.assertIsNotNone(self.marke(f"aussen_geweckt:{kennung}"))
        daten = self.ok(takt.einmal())
        self.assertEqual([g for g in daten["gestartet"] if g["gegenstand"] == story], [], "danach gilt MAX_VERSUCHE")
        self.assertIn({"gegenstand": story, "agent": "a1-autor-1", "grund": "ohne_wirkung"}, daten["uebersprungen"])
        self.assertEqual(self.meldungen("a1-po", story), [], "derselbe Fall war gemeldet und wird nicht noch einmal gemeldet")
        with self.als(None):
            self.ok(launcher.oeffnen("gruender"))
        self.assertIsNotNone(self.marke(f"aussen_geweckt:{kennung}"), "`firma start` lässt den verbrauchten Weckruf stehen")

    def test_retry_wartet_auf_aussenschritt(self):
        rahmen.festlegen("mensch:gruender")
        story, _ = self.story_gezogen()
        run = self.ok(launcher.lauf("a1-autor-1", "Erster Auftrag", story=story))["id"]
        an_story = self.ok(rahmen.verb("retry", story, "nochmal", kette="K-1"))["id"]
        am_lauf = self.ok(rahmen.verb("retry", run, "nochmal", kette="K-2"))["id"]
        kennung = self.aussenschritt("a1-autor-1", story)
        self.assertEqual([a for a in takt.faellige_arbeit()[0] if a["art"] == "retry"], [], "an der Story und am Lauf der Story")
        self.assertNotIn("retry", [g["art"] for g in self.ok(takt.einmal())["gestartet"]])
        with kern.lesen() as db:
            self.assertEqual([db.execute("SELECT status FROM verben WHERE id = ?", (v,)).fetchone()[0] for v in (an_story, am_lauf)], ["offen", "offen"], "Die Verben warten mit")
        self.abschliessen(kennung)
        self.assertEqual(sorted(a["verb"] for a in takt.faellige_arbeit()[0] if a["art"] == "retry"), sorted([an_story, am_lauf]))

    def test_claim_ruht_beim_warten(self):
        """Der Claim läuft während des Wartens ab, gilt nach dem Abschluss aber wieder (aussen._claim_nach_warten): Der Claim-Inhaber macht weiter, kein anderer
        T-UT zieht. Ein Claim, der schon vor dem Warten abgelaufen war, lebt nicht wieder auf."""
        story = self.story_bereit()
        with self.als("a1-autor-1"):
            fence = self.ok(backlog.ziehen(story, 10))["fence"]
        kennung = self.aussenschritt("a1-autor-1", story)
        spaeter = kern.jetzt() + timedelta(hours=2)
        with mock.patch.object(kern, "jetzt", return_value=spaeter):
            with self.als("a1-autor-2"):
                self.nein(backlog.ziehen(story), "aussenschritt_offen")
            self.abschliessen(kennung)
            ablauf = self.eintrag(story)["claim_ablauf"]
            self.assertEqual(ablauf, (spaeter + timedelta(minutes=aussen.CLAIM_NACH_WARTEN_MIN)).isoformat(timespec="seconds"))
            self.assertEqual(self.letzter("aussen.abschliessen")["daten"]["claim_ablauf"], ablauf)
            arbeit = [a for a in takt.faellige_arbeit()[0] if a["gegenstand"] == story]
            self.assertEqual([(a["art"], a["agent"]) for a in arbeit], [("umsetzung", "a1-autor-1")])
            self.assertIn(f"fence {fence}", arbeit[0]["auftrag"], "der Claim-Inhaber macht weiter, keine neue Vergabe")
            with self.als("a1-autor-2"):
                self.nein(backlog.ziehen(story), "bereits_gezogen")
            with self.als("a1-autor-1"):
                self.ok(backlog.bericht_abgeben(story, fence, "fertig", ["beleg.txt"]))
        zweite = self.story_bereit()
        with self.als("a1-autor-2"):
            vorher = self.ok(backlog.ziehen(zweite, 10))["ablauf"]
        with mock.patch.object(kern, "jetzt", return_value=kern.jetzt() + timedelta(minutes=20)):
            kennung = self.aussenschritt("a1-po", zweite, zweck="Review von außen")  # der T-PO legt an, der Claim ist schon abgelaufen
            self.abschliessen(kennung)
        self.assertEqual(self.eintrag(zweite)["claim_ablauf"], vorher)
        self.assertNotIn("claim_ablauf", self.letzter("aussen.abschliessen")["daten"])

    def test_erinnerung_24h_bediener_48h_e_po_einmal(self):
        story, _ = self.story_gezogen()
        kennung = self.aussenschritt("a1-autor-1", story)
        start = kern.jetzt()

        def durchgang(stunden):
            with mock.patch.object(kern, "jetzt", return_value=start + timedelta(hours=stunden)):
                self.ok(takt.einmal())

        durchgang(23)
        self.assertEqual(self.meldungen("gruender", kennung), [])
        durchgang(25)
        texte = self.meldungen("gruender", kennung)
        self.assertEqual(len(texte), 1)
        for teil in (kennung, story, "24 Stunden", f"./firma aussen zeigen {kennung}"):
            self.assertIn(teil, texte[0])
        self.assertEqual(self.meldungen("einheit-a-po", kennung), [])
        durchgang(30)
        self.assertEqual(len(self.meldungen("gruender", kennung)), 1, "keine Wiederholung")
        durchgang(49)
        texte = self.meldungen("einheit-a-po", kennung)
        self.assertEqual(len(texte), 1)
        self.assertIn("48 Stunden", texte[0])
        self.assertEqual(self.letzter("takt.aussen_erinnert")["daten"], {"id": kennung, "bezug": story, "an": "einheit-a-po", "stunden": 48,
                                                                          "nachricht": self.letzter("takt.aussen_erinnert")["daten"]["nachricht"]})
        with self.als(None):
            self.ok(launcher.oeffnen("gruender"))
        durchgang(60)
        self.assertEqual((len(self.meldungen("gruender", kennung)), len(self.meldungen("einheit-a-po", kennung))), (1, 1), "auch nicht nach `firma start`")

    # --- Runden in der Wartezeit und Deckel ---

    def test_rueckgabe_im_warten_zaehlt_nicht(self):
        """S-468 (H-37, E1 des Gründers 03.12.): geänderte Testerwartung, der Name bleibt für die Messung. Eine Rückgabe im Wartezustand zählt jetzt als Runde,
        auf einen Außenschritt wie auf eine Vorgängerin, auch der Fachreview-Einwand; das Ereignis heißt weiter `<ereignis>_warten`. `warte_rueckgaben` wächst
        nicht mehr und zählt nur den Bestand (NICHT_GEZAEHLT)."""
        story, _ = self.story_gezogen()
        kennung = self.aussenschritt("a1-autor-1", story)
        with self.als("a1-autor-1"):
            daten = self.ok(backlog.zurueckgeben(story, "brauche das Ergebnis"))
        self.assertEqual((daten["runde"], daten["gezaehlt"], daten["wartet"]), (2, True, {"aussenschritt": kennung}))
        eintrag = self.eintrag(story)
        self.assertEqual((eintrag["runde"], eintrag["warte_rueckgaben"], eintrag["auto_rueckgaben"], backlog.gezaehlte_runden(eintrag)), (2, 0, 0, 2))
        self.assertEqual(self.letzter("backlog.zurueckgeben")["daten"]["ereignis"], "rueckgabe_warten")
        self.abschliessen(kennung)
        vor = self.story_bereit(self.eintrag(story)["parent"])  # im selben Feature und Sprint
        with self.als("a1-po"):
            self.ok(planung.story_vorgaenger_setzen(story, vor))
        with kern.transaktion() as db:  # Ein Fachreview-Einwand bucht genauso, solange eine Vorgängerin offen ist
            ereignis, lage = backlog.rueckgabe_buchen(db, db.execute("SELECT * FROM eintraege WHERE id = ?", (story,)).fetchone(), "einwand", ursache="bau")
        self.assertEqual((ereignis, lage), ("einwand_warten", {"vorgaengerinnen": [vor]}))
        self.assertEqual(backlog.gezaehlte_runden(self.eintrag(story)), 3)
        with self.als("a1-po"):
            self.ok(planung.story_vorgaenger_entfernen(story, vor))
        with self.als("a1-autor-1"):
            self.ok(backlog.ziehen(story))
            daten = self.ok(backlog.zurueckgeben(story, "geht nicht"))
        self.assertTrue(daten["gezaehlt"], "ohne Warten zählt die Rückgabe wie bisher")
        self.assertEqual(backlog.gezaehlte_runden(self.eintrag(story)), 4)
        self.assertEqual(sorted(k for k, r in backlog.EREIGNISSE.items() if not r["runde"]), ["einarbeiten", "infra", "rueckgabe_auto"])
        self.assertEqual(backlog.NICHT_GEZAEHLT, ("auto_rueckgaben", "warte_rueckgaben"))

    def test_rueckgabe_im_warten_ohne_rueckgabemarke(self):
        story, _ = self.story_gezogen()
        kennung = self.aussenschritt("a1-autor-1", story)
        with self.als("a1-autor-1"):
            self.ok(backlog.zurueckgeben(story, "warte auf das Ergebnis"))
        with kern.lesen() as db:
            self.assertEqual(backlog.gaben_zurueck(db, story), set())
        self.abschliessen(kennung)
        self.assertEqual(self.umsetzung(takt.einmal()), [("a1-autor-1", story)], "wer in der Wartezeit zurückgab, bekommt sie wieder")
        with self.als("a1-autor-1"):
            self.ok(backlog.ziehen(story))
            self.ok(backlog.zurueckgeben(story, "geht nicht"))
        with kern.lesen() as db:
            self.assertEqual(backlog.gaben_zurueck(db, story), {"a1-autor-1"}, "ohne Warten setzt die Rückgabe die Marke wie bisher")

    def test_deckel_laeufe_haelt(self):
        story = self.story_bereit()
        for nummer in range(backlog.DECKEL_LAEUFE - 1):
            self.lauf_buchen(f"r-{nummer}", story=story, kosten=0.01)
        self.assertEqual(self.umsetzung(takt.einmal()), [("a1-autor-1", story)], "elf Läufe: unter dem Deckel")
        with kern.lesen() as db:
            self.assertEqual(backlog.deckel_stand(db, self.eintrag(story))["laeufe"], backlog.DECKEL_LAEUFE)
        fortsetzungen_verbrauchen(story)
        self.assertEqual(self.umsetzung(takt.einmal()), [])
        texte = self.meldungen("a1-po", story)
        self.assertEqual(len(texte), 1)
        for teil in ("Deckel je Runde erreicht", f"{backlog.DECKEL_LAEUFE} Läufe", "setzt nicht mehr fort"):
            self.assertIn(teil, texte[0])
        with self.als("a1-autor-2"):
            antwort = self.nein(backlog.ziehen(story), "angehalten")
        self.assertEqual(antwort["daten"]["deckel"]["laeufe"], backlog.DECKEL_LAEUFE)
        with self.als("a1-po"):  # VZ-7: aufgebraucht, der T-PO setzt auch am Deckel nicht fort
            kennung = self.ok(entscheidung_buchen("team", f"{story} fortsetzen", ["fortsetzen", "anders schneiden"], "fortsetzen", "Begründung", "eine Runde", "2026-12-31", ["lesen"], story))["id"]
            self.nein(backlog.fortsetzen(story, kennung), "grenze_fortsetzen")
        with self.als(None):
            daten = self.ok(backlog.fortsetzen_mensch("gruender", story, "weiter"))
        self.assertIn("deckel", daten["halt"])
        self.assertFalse(daten["zaehlt"])
        self.assertEqual(self.umsetzung(takt.einmal()), [("a1-autor-1", story)], "fortsetzen beginnt einen neuen Deckel")

    def test_deckel_usd_haelt(self):
        story, _ = self.story_gezogen()
        seit = self.eintrag(story)["deckel_seit"]
        grenze = backlog.DECKEL_USD
        self.lauf_buchen("r-1", story=story, kosten=grenze - 0.01)
        with kern.lesen() as db:
            self.assertFalse(backlog.deckel_erreicht(db, self.eintrag(story)))
        self.lauf_buchen("r-2", story=story, kosten=0.02)
        with kern.transaktion() as db:  # Rückgabe durch den Takt (Prüflauf rot): keine Runde, der Deckel läuft weiter
            prueflauf._zurueckgeben(db, db.execute("SELECT * FROM eintraege WHERE id = ?", (story,)).fetchone(), "Prüflauf rot", codes=["exit"])
        self.assertEqual(self.eintrag(story)["deckel_seit"], seit)
        arbeit = [a for a in takt.faellige_arbeit()[0] if a["gegenstand"] == story]
        self.assertTrue(arbeit[0]["steht"])
        self.assertIn(f"{grenze + 0.01:.2f} USD", arbeit[0]["meldung"])
        with self.als("a1-autor-1"):
            self.nein(backlog.ziehen(story), "angehalten")
        with self.als(None):
            daten = self.ok(backlog.fortsetzen_mensch("gruender", story, "kleiner schneiden"))
        self.assertEqual(daten["halt"], ["deckel"])
        with self.als("a1-autor-1"):
            self.ok(backlog.ziehen(story))
        self.lauf_buchen("r-3", story=story, kosten=4.5)
        with self.als("a1-autor-1"):
            self.ok(backlog.zurueckgeben(story, "geht nicht"))
        with kern.lesen() as db:
            self.assertFalse(backlog.deckel_erreicht(db, self.eintrag(story)), "Eine gezählte Rückgabe beginnt einen neuen Deckel")

    # --- Wiederholungen der Vorfälle vom 12./13.11. ---

    def test_wiederholung_s133_vier_rueckgaben_im_warten(self):
        """S-133: Die Story wartete auf einen Außenschritt, der T-UT gab sie viermal zurück, danach stand sie an der Rundengrenze (Halt A).
        S-468 (H-37, E1 des Gründers 03.12.): geänderte Testerwartung. Rückgaben in der Wartezeit zählen wieder als Runde; die Story steht nach vier Rückgaben
        an der Rundengrenze (Halt A), wie im Vorfall. Das ist der Preis aus E1. Die Rotation bleibt: keine Marke rueckgabe:."""
        story = self.story_bereit()
        for nummer in range(4):
            with self.als("a1-autor-1"):
                self.ok(backlog.ziehen(story))
            kennung = self.aussenschritt("a1-autor-1", story, zweck=f"Probe {nummer}")
            with self.als("a1-autor-1"):
                self.ok(backlog.zurueckgeben(story, "warte auf den Außenschritt"))
            self.abschliessen(kennung)
        eintrag = self.eintrag(story)
        self.assertEqual((eintrag["runde"], eintrag["warte_rueckgaben"], backlog.gezaehlte_runden(eintrag)), (5, 0, 5))
        with kern.lesen() as db:
            self.assertTrue(backlog.runden_ueber(db, eintrag))
            self.assertEqual(backlog.gaben_zurueck(db, story), set())
        arbeit = [a for a in takt.faellige_arbeit()[0] if a["gegenstand"] == story]
        self.assertEqual([(a["art"], a["agent"], bool(a.get("steht"))) for a in arbeit], [("umsetzung", "", True)])
        with self.als("a1-autor-1"):
            self.nein(backlog.ziehen(story), "angehalten")

    def test_wiederholung_s95_s93_abhaengige_story_im_selben_sprint(self):
        """S-95/S-93: Zwei Stories im selben Sprint, S-95 baut auf S-93 auf. Zwei freie T-UT bekamen beide im selben Durchgang. Mit der Vorgängerin vergibt
        der Takt S-95 erst nach der Abnahme von S-93."""
        feature = self.feature_bereit()
        s93 = self.story_bereit(feature)
        s95 = self.story_bereit(feature)
        self.assertEqual(self.eintrag(s93)["sprint"], self.eintrag(s95)["sprint"])
        with self.als("a1-po"):
            self.ok(planung.story_vorgaenger_setzen(s95, s93))
        arbeit, uebersprungen = takt.faellige_arbeit()
        self.assertEqual([a["gegenstand"] for a in arbeit if a["art"] == "umsetzung"], [s93])
        self.assertIn({"gegenstand": s95, "grund": "vorgaenger_offen"}, uebersprungen)
        self.assertEqual(self.umsetzung(takt.einmal()), [("a1-autor-1", s93)], "der zweite T-UT ist frei und bekommt S-95 trotzdem nicht")
        with kern.lesen() as db:
            self.assertIsNotNone(db.execute("SELECT 1 FROM wartezeiten WHERE gegenstand = ? AND grund = 'vorgaenger_offen'", (s95,)).fetchone())
        self.assertEqual([(z["vorgaengerin"], z["status"]) for z in self.ok(backlog.lesen_voll(s95))["vorgaengerinnen"]], [(s93, "bereit")])
        self.story_berichtet(story=s93)
        self.assertEqual(self.umsetzung(takt.einmal()), [])
        self.abnehmen(s93)
        self.assertEqual([s for _, s in self.umsetzung(takt.einmal())], [s95])


class FeatureLeer(LauferTest):
    """0.13.0, Block 2 (Lücke e): Ein bereites Feature einer freigegebenen Planung mit Teams, ohne offenes und ohne abgenommenes Kind, bewacht der Takt
    (`feature_wache`). Nach einem Durchgang weckt er einmal die T-PO seiner Teams, nach drei ohne neue Story einmal den E-PO. Ändert Eintrag 048 für Features
    mit Teams; ohne Teams bleibt es dabei, dass niemand geweckt wird."""

    def setUp(self):
        super().setUp()
        self.budget()
        self.budget(einheit="pruefzelle")

    def leer(self):
        feature = self.feature_bereit()
        story = self.story_bereit(feature)
        with self.als(None):
            self.ok(backlog.verwerfen_mensch("gruender", story, "überholt"))
        return feature, story

    def wache(self, feature):
        with kern.lesen() as db:
            zeile = db.execute("SELECT * FROM feature_wache WHERE feature = ?", (feature,)).fetchone()
        return dict(zeile) if zeile else None

    def leer_geweckt(self, antwort):
        return [(g["agent"], g["gegenstand"]) for g in self.ok(antwort)["gestartet"] if g["art"] == "feature_leer"]

    def test_feature_ohne_story_weckt_t_po_nach_einem_durchgang(self):
        """Wiederholung F-33 nach VW-5: Gruender verwarf die Story, das Feature stand ohne offene Story, und niemand wurde geweckt. Jetzt der T-PO."""
        feature, story = self.leer()
        self.assertEqual(self.leer_geweckt(takt.einmal()), [], "im ersten Durchgang nur die Wache")
        self.assertEqual((self.wache(feature)["durchgaenge"], self.wache(feature)["t_po_geweckt"]), (0, ""))
        self.assertEqual(self.leer_geweckt(takt.einmal()), [("a1-po", feature)])
        auftrag = self.claude.aufrufe()[-1]["argv"][1]
        self.assertIn(f"parent {feature}", auftrag)
        self.assertIn(f"verworfen: {story}", auftrag)
        self.assertNotIn("überholt", auftrag, "kein Grund des Verwerfens")
        self.assertNotEqual(self.wache(feature)["t_po_geweckt"], "")
        self.assertEqual(self.leer_geweckt(takt.einmal()), [], "einmal")
        # Der T-PO plant nach: Das Feature ist nicht mehr leer, die Wache fällt.
        with self.als("a1-autor-1"):
            self.ok(backlog.eintrag_anlegen("story", "Neu", "Nutzer", "Nutzen", "Lücke", "hoch", parent=feature))
        takt.einmal()
        self.assertIsNone(self.wache(feature))

    def test_feature_ohne_story_nach_drei_durchgaengen_e_po(self):
        feature, _ = self.leer()
        geweckt = [self.leer_geweckt(takt.einmal()) for _ in range(5)]
        self.assertEqual(geweckt, [[], [("a1-po", feature)], [], [("einheit-a-po", feature)], []])
        self.assertEqual(self.wache(feature)["durchgaenge"], 4)
        self.assertNotEqual(self.wache(feature)["e_po_geweckt"], "")
        self.assertIn("escalate.gruender", self.claude.aufrufe()[-1]["argv"][1])

    def test_frisches_korrektur_feature_bekommt_seine_story_ueber_die_wache(self):
        """Ein Korrektur-Feature (Block 2, Lücke l) ist nach `bereit_setzen` ein leeres Feature: Nach einem Durchgang weckt der Takt den T-PO für die Story."""
        feature = self.feature_bereit()
        story = self.story_bereit(feature)
        ziel = self.ok(backlog.lesen(feature))["parent"]
        # 0.13.0, Block 9: Ein go-Schritt braucht ein Paket (go_ohne_paket). Prüfung zu 0.13.0 (R4-3): aus dem Arbeitsbaum einer Story des Bezugs
        (self.home / "werkstatt" / story / "web").mkdir(parents=True)
        (self.home / "werkstatt" / story / "web" / "seite.html").write_text("<h1>Seite</h1>\n", encoding="utf-8")
        with self.als("einheit-a-po"):
            schritt = self.ok(aussen.aussenschritt_anlegen("go", feature, "Go für den Livegang", "Ja oder Nein mit Befund", f"werkstatt/{story}/web", wirkung="veroeffentlichung"))["id"]
        with self.als(None):
            self.ok(aussen.abschliessen_mensch("gruender", schritt, notiz="Befund: Text fehlt"))
        with self.als("einheit-a-po"):
            kf = self.ok(backlog.eintrag_anlegen("feature", "Korrektur", "Nutzer", "Nutzen", "Befund", "hoch", parent=ziel, teams=["A1"], korrektur_zu=schritt))["id"]
            self.ok(backlog.kriterium_setzen(kf, "f1", "Befund behoben", "urteil"))
            self.ok(backlog.bereit_setzen(kf))
        self.assertEqual(self.leer_geweckt(takt.einmal()), [])
        self.assertEqual(self.leer_geweckt(takt.einmal()), [("a1-po", kf)])

    def test_leeres_feature_ohne_teams_weckt_niemanden(self):
        """Eintrag 048 bleibt für Features ohne Teams (etwa Altbestand): Der Takt weckt an ihnen niemanden und legt keine Wache an."""
        feature, _ = self.leer()
        with kern.transaktion() as db:
            db.execute("DELETE FROM feature_teams WHERE feature = ?", (feature,))
        for _ in range(5):
            self.assertEqual(self.leer_geweckt(takt.einmal()), [])
        self.assertIsNone(self.wache(feature))
        self.assertNotIn(feature, [a["gegenstand"] for a in takt.faellige_arbeit()[0]])


class ZweitePruefzelle(LauferTest):
    """0.13.0, Block 2 (Richtung Gruender 14.11.: „gerne eine zweite Prüfzelle mit aufnehmen“): qs-pruefer-2 mit eigenem Denkstil. Stimmt eine Prüfzelle einer
    Schärfung zu, prüft die andere außen (vier_augen_kriterium, Block 3); der Takt verteilt die Außenprüfung auf beide (erledigt b3-1)."""

    def setUp(self):
        super().setUp()
        self.budget()
        self.budget(einheit="pruefzelle")
        from hilfe import _agent, kleines_modell, schreibe_json
        m = kleines_modell()
        m["agents"].append(_agent("qs-pruefer-2", "pruefer", "K5", unit="pruefzelle"))
        schreibe_json(kern.modell_pfad(), m)
        (kern.agenten_ordner() / "qs-pruefer-2.md").write_text("---\nname: x\n---\n", encoding="utf-8")

    def geprueft_team(self, story=None):
        story = self.story_berichtet(story=story)
        with self.als("a1-teamcoach"):
            self.ok(backlog.team_pruefung(story))
        return story

    def test_zweite_pruefzelle_prueft_nach_zustimmung_der_ersten(self):
        story = self.story_bereit()
        with self.als("a1-po"):
            antrag = self.ok(backlog.kriterium_aendern_beantragen(story, "s1", "Test grün, auch unter Last", "urteil", "Die Last fehlte"))["id"]
        for agent in ("qs-pruefer-1", "einheit-a-po"):
            with self.als(agent):
                self.ok(backlog.kriterium_zustimmen(antrag))
        self.geprueft_team(story)
        self.assertEqual([(g["art"], g["agent"]) for g in self.ok(takt.einmal())["gestartet"] if g["gegenstand"] == story], [("aussen_pruefung", "qs-pruefer-2")])
        with self.als("qs-pruefer-1"):
            self.nein(backlog.aussen_pruefung(story), "vier_augen_kriterium")
        with self.als("qs-pruefer-2"):
            self.ok(backlog.aussen_pruefung(story))
        with self.als("a1-po"):
            self.ok(backlog.abnehmen(story, messungen=self.abnahme_messungen(story)))

    def test_aussenpruefung_verteilt_auf_beide(self):
        feature = self.feature_bereit()
        erste, zweite = self.story_bereit(feature), self.story_bereit(feature)
        self.geprueft_team(erste)
        self.geprueft_team(zweite)
        arbeit = sorted((a["agent"], a["gegenstand"]) for a in takt.faellige_arbeit()[0] if a["art"] == "aussen_pruefung")
        self.assertEqual(arbeit, [("qs-pruefer-1", erste), ("qs-pruefer-2", zweite)])

    def test_echtes_modell_hat_zwei_pruefzellen_mit_eigenem_denkstil(self):
        """Ohne PyYAML hier gelesen wie der Linter: je Datei chain_link K5, eigene Identität und eigener Kill-Switch, Blickwinkel mit vier Feldern, und der
        zweite Prüfer denkt anders als der erste (Denkstil und Erfahrung)."""
        import re
        from hilfe import PLATTFORMEN_ORDNER
        felder = {}
        for kennung in ("qs-pruefer-1", "qs-pruefer-2"):
            text = (PLATTFORMEN_ORDNER.parent / "model" / "agents" / f"{kennung}.yaml").read_text(encoding="utf-8")
            sicht = dict(re.findall(r"(\w+): (\w+)", re.search(r"^perspective: \{([^}]*)\}", text, re.M).group(1)))
            self.assertEqual(set(sicht), {"style", "experience", "orientation", "initiative"}, kennung)
            for zeile in ("chain_link: K5", f"identity: lokal:{kennung}", f"kill_switch: P5:disable({kennung})", "unit: pruefzelle", "mandate: mandates/pruefzelle.md@0.2"):
                self.assertIn(zeile, text, kennung)
            felder[kennung] = sicht
        self.assertNotEqual(felder["qs-pruefer-1"]["style"], felder["qs-pruefer-2"]["style"])
        self.assertNotEqual(felder["qs-pruefer-1"]["experience"], felder["qs-pruefer-2"]["experience"])
