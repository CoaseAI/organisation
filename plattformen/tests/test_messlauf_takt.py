"""S-653 (Messzeit senken, Teil c): aus `test_messlauf.py` unverändert hierher verschoben, damit keine Testdatei die Dauer der Suite bestimmt:
Messläufe im Takt, Arbeiter und Warten. Basisklasse und Hilfen bleiben in `test_messlauf.py`.

Der Dateiname liegt in test_[k-z]*.py (Suite org-plattform-2), wie `test_messlauf.py`.
"""
import json
import sqlite3
import subprocess
import threading
import time
from datetime import timedelta
from unittest import mock

from hilfe import FirmaTest
from test_messlauf import BEFUND, DREI, GRUEN, MessTest, ROT
from test_messpacht import AUSGABE, FernAufbau, fern_test

import backlog
import bus
import festpruefung
import kern
import kernbudget
import messlauf
import planung
import prueflauf
import takt
import werkstatt
import zustimmung

WARTEN_BERICHT = "Der Messlauf läuft noch. Beende den Lauf, die Plattform weckt dich; berichte nach seinem Ende (`messlaeufe`)."
WARTEN_PRUEFUNG = "Der Messlauf läuft noch. Beende den Lauf, die Plattform weckt dich; prüfe nach seinem Ende (`messlaeufe`)."
WARTEN_ABNAHME = "Der Messlauf läuft noch. Beende den Lauf, die Plattform weckt dich; nimm nach seinem Ende ab (`messlaeufe`)."


class ImTakt(MessTest):
    def test_takt_misst_und_schreibt_ergebnis_befund_und_nachweis(self):
        story, _, commit = self.mit_baum()
        self.ok(self.anfordern("a1-autor-1", story, "org-plattform"))
        with mock.patch.object(prueflauf, "commit_pruefen", return_value=ROT) as pruefen:
            self.assertEqual(self.gestartet(), [("messlauf:ML-1", "DECIDED", None)])
        pruefen.assert_called_once()
        self.assertEqual(pruefen.call_args.args[:3], ("org-plattform", "organisation", commit))
        zeile = self.zeile("ML-1")
        self.assertEqual((zeile["zustand"], zeile["grund"], zeile["dauer_ms"], json.loads(zeile["befund"])), ("rot", "exit 1", 7, BEFUND))
        self.assertTrue(zeile["begonnen"] and zeile["beendet"])
        nachweis = self.letzter("messlauf.ende")["daten"]
        self.assertEqual((nachweis["id"], nachweis["commit"], nachweis["ergebnis"], nachweis["fehlschlaege"], nachweis["fehler"], nachweis["angefordert_von"]),
                         ("ML-1", commit, "rot", 1, 1, "a1-autor-1"))
        self.assertIsNone(nachweis["nachricht"], "der Claim-Inhaber bekommt keine Nachricht")
        text = json.dumps(nachweis)
        self.assertNotIn("test_a", text)
        self.assertNotIn("FAILED", text)
        self.assertNotIn("ausgabe\"", text.replace("ausgabe_sha256", ""))
        with mock.patch.object(prueflauf, "commit_pruefen") as pruefen:
            self.assertEqual(self.gestartet(), [], "nichts mehr angefordert")
        pruefen.assert_not_called()

    def test_zustimmungslauf_geht_vor_und_je_durchgang_ein_suitenlauf(self):
        story, _, _ = self.mit_baum()
        self.ok(self.anfordern("a1-autor-1", story, "unittest"))
        self.ok(self.anfordern("a1-autor-1", story, "org-plattform"))
        self.suiten(self.start, "angefordert", ["unittest"])
        arbeit, _ = takt.faellige_arbeit()
        self.assertEqual([a["art"] for a in arbeit if a["art"] in ("zustimmungslauf", "messlauf")], ["zustimmungslauf"])
        with mock.patch.object(prueflauf, "commit_pruefen", return_value=GRUEN) as pruefen:
            erster = self.ok(takt.einmal())["gestartet"]
            self.assertEqual([g["art"] for g in erster if g["art"] in ("zustimmungslauf", "messlauf")], ["zustimmungslauf"])
            self.assertEqual(self.gestartet(), [("messlauf:ML-1", "DECIDED", None)], "ohne Zustimmungslauf die älteste Anforderung")
            self.assertEqual(self.gestartet(), [("messlauf:ML-2", "DECIDED", None)])
        self.assertEqual(pruefen.call_count, 3, "je Durchgang höchstens ein Suitenlauf")

    def test_stop_zaehlt_nicht_verweigerung_zaehlt(self):
        story, _, _ = self.mit_baum()
        self.ok(self.anfordern("a1-autor-1", story, "unittest"))
        self.ok(self.anfordern("a1-autor-1", story, "org-plattform"))
        with mock.patch.object(prueflauf, "commit_pruefen", side_effect=kern.Verweigert("stop")):
            for _ in range(takt.MAX_VERSUCHE + 1):
                self.assertEqual(self.gestartet(), [("messlauf:ML-1", "REFUSED", "stop")])
        self.assertEqual(self.laeufe()[0], ("ML-1", "unittest", "angefordert", ""), "STOP setzt zurück")
        with mock.patch.object(prueflauf, "commit_pruefen", side_effect=kern.Verweigert("kaputt")):
            for _ in range(takt.MAX_VERSUCHE):
                self.assertEqual(self.gestartet(), [("messlauf:ML-1", "REFUSED", "kaputt")])
            uebersprungen = self.ok(takt.einmal())["uebersprungen"]
        self.assertIn({"gegenstand": "messlauf:ML-1", "agent": "", "grund": "ohne_wirkung"}, uebersprungen)
        self.assertEqual(self.laeufe()[0], ("ML-1", "unittest", "fehler", "lauf_ohne_wirkung"))
        with mock.patch.object(prueflauf, "commit_pruefen", return_value=GRUEN):
            self.assertEqual(self.gestartet(), [("messlauf:ML-2", "DECIDED", None)], "die nächste Anforderung läuft")
        self.assertEqual(self.ok(self.anfordern("a1-autor-1", story, "unittest"))["angefordert"][0]["id"], "ML-3", "Infrastruktur: neu anfordern erlaubt")

    def test_abgebrochen_absturz_und_verspaetet(self):
        story, _, _ = self.mit_baum()
        self.ok(self.anfordern("a1-autor-1", story))
        self.setzen("ML-1", zustand="laeuft")
        with mock.patch.object(prueflauf, "commit_pruefen", side_effect=kern.Verweigert("stop")):
            self.ok(takt.einmal())  # schließt ML-1 unter der Sperre als abgebrochen
        self.assertEqual(self.laeufe()[0], ("ML-1", "unittest", "fehler", "lauf_abgebrochen"))
        with mock.patch.object(prueflauf, "commit_pruefen", side_effect=RuntimeError("kaputt")), mock.patch("sys.stderr"):
            self.nein(messlauf.ausfuehren("ML-2"))
        self.assertEqual(self.laeufe()[1], ("ML-2", "org-plattform", "fehler", "lauf_abgebrochen"))

        def zweiter_takt(*args, **kwargs):
            self.assertEqual(messlauf.abgebrochene_schliessen(), ["ML-3"])
            return GRUEN

        with mock.patch.object(prueflauf, "commit_pruefen", side_effect=zweiter_takt):
            self.assertTrue(self.ok(messlauf.ausfuehren("ML-3"))["verspaetet"])
        self.assertEqual(self.laeufe()[2], ("ML-3", "org-bootstrap", "fehler", "lauf_abgebrochen"), "ein spätes Ende überschreibt nichts")
        spaet = self.letzter("messlauf.verspaetet")["daten"]
        self.assertEqual((spaet["id"], spaet["ergebnis"], spaet["zustand"], spaet["zustand_grund"]), ("ML-3", "gruen", "fehler", "lauf_abgebrochen"))
        self.nein(messlauf.ausfuehren("ML-3"), "status_falsch")
        self.nein(messlauf.ausfuehren("ML-99"), "messlauf_unbekannt")
        kern.stop_pfad().write_text("STOP\n", encoding="utf-8")
        self.nein(messlauf.ausfuehren("ML-3"), "stop")

    def schreibsperre_frei(self):
        db = sqlite3.connect(kern.db_pfad(), timeout=0, isolation_level=None)
        try:
            db.execute("BEGIN IMMEDIATE")
            db.execute("ROLLBACK")
        finally:
            db.close()

    def abbrechen(self, weg, kennung):
        """Die drei Wege, auf denen die Plattform einen Lauf abbricht."""
        if weg == "takt_abgebrochen":
            self.setzen(kennung, zustand="laeuft")
            self.assertEqual(messlauf.abgebrochene_schliessen(), [kennung])
        elif weg == "ohne_wirkung":
            self.assertTrue(messlauf.aufgeben(kennung))
        else:
            with mock.patch.object(prueflauf, "commit_pruefen", side_effect=RuntimeError("kaputt")), mock.patch("sys.stderr"):
                self.nein(messlauf.ausfuehren(kennung))

    def test_s1733_abbruch_haelt_die_definition_des_commits_ausserhalb_der_schreibtransaktion_fest(self):
        story, _, _ = self.mit_baum()
        laufend = prueflauf.definition_sha(prueflauf.pruefungen(kern.modell())["unittest"])

        def vom_commit(produkt, commit, m):
            self.schreibsperre_frei()  # sonst sqlite3.OperationalError und damit kein Wert
            return m

        for weg in ("takt_abgebrochen", "ohne_wirkung", "absturz"):
            with self.subTest(weg):
                kennung = self.ok(self.anfordern("a1-autor-1", story, "unittest"))["angefordert"][0]["id"]
                with mock.patch.object(messlauf, "modell_des_commits", side_effect=vom_commit):
                    self.abbrechen(weg, kennung)
                zeile = self.zeile(kennung)
                self.assertEqual((zeile["zustand"], zeile["definition"]), ("fehler", laufend))

    def test_s1733_zeitablauf_beim_festhalten_laesst_den_abbruch_nicht_scheitern(self):
        story, _, _ = self.mit_baum()
        fehler = {"takt_abgebrochen": subprocess.TimeoutExpired("git", 120), "ohne_wirkung": subprocess.TimeoutExpired("yaml", 60),
                  "absturz": OSError("kaputt")}
        for weg, ausnahme in fehler.items():
            with self.subTest(weg):
                kennung = self.ok(self.anfordern("a1-autor-1", story, "unittest"))["angefordert"][0]["id"]
                with mock.patch.object(messlauf, "modell_des_commits", side_effect=ausnahme) as git:
                    self.abbrechen(weg, kennung)
                git.assert_called()
                zeile = self.zeile(kennung)
                self.assertEqual((zeile["zustand"], zeile["definition"] or ""), ("fehler", ""))

    def test_abgenommene_story_laeuft_trotzdem(self):
        """Spezifikation, Abschnitt 8 (F7 für abgenommen offen, OFFEN.md e054-10): Eine Anforderung an einer Story, die vor dem Lauf abgenommen wurde, läuft
        trotzdem; der T-PO bekommt seine Nachricht wie sonst. Für verworfen gilt seit Entscheidung 087 `test_verworfene_story_schliesst_ohne_sandbox`."""
        story, _, _ = self.mit_baum()
        self.ok(self.anfordern("a1-po", story, "unittest"))
        with kern.transaktion() as db:
            db.execute("UPDATE eintraege SET status = 'abgenommen' WHERE id = ?", (story,))
        with mock.patch.object(prueflauf, "commit_pruefen", return_value=ROT) as pruefen:
            daten = self.ok(messlauf.ausfuehren("ML-1"))
        pruefen.assert_called_once()
        self.assertEqual((daten["ergebnis"], daten["grund"]), ("rot", "exit 1"))
        self.assertEqual(self.zeile("ML-1")["zustand"], "rot")
        self.assertIsNotNone(self.letzter("messlauf.ende")["daten"]["nachricht"])
        with kern.lesen() as db:
            self.assertEqual(len(db.execute("SELECT 1 FROM nachrichten WHERE an = 'a1-po' AND vorgang = ?", (story,)).fetchall()), 1)

    def test_verworfene_story_schliesst_ohne_sandbox(self):
        """Entscheidung 087 (Notfallpatch 0.19.0-2, Gruender 06.12.): Eine Anforderung an einer verworfenen Story endet in derselben Transaktion als fehler
        `story_verworfen`, ohne Sandbox, ohne `messlauf.ende` und ohne Nachricht; der Takt nimmt danach die nächste Anforderung. Am Stand vor 087 lief sie."""
        story, _, commit = self.mit_baum()
        self.ok(self.anfordern("a1-po", story, "unittest"))
        self.ok(self.anfordern("a1-po", story, "org-plattform"))
        with kern.transaktion() as db:
            db.execute("UPDATE eintraege SET status = 'verworfen' WHERE id = ?", (story,))
        with mock.patch.object(prueflauf, "commit_pruefen", return_value=ROT) as pruefen:
            daten = self.ok(messlauf.ausfuehren("ML-1"))
        pruefen.assert_not_called()
        self.assertEqual((daten["id"], daten["zustand"], daten["grund"]), ("ML-1", "fehler", messlauf.STORY_VERWORFEN))
        zeile = self.zeile("ML-1")
        self.assertEqual((zeile["zustand"], zeile["grund"], zeile["begonnen"]), ("fehler", "story_verworfen", None))
        self.assertTrue(zeile["beendet"])
        nachweis = self.letzter("messlauf.story_verworfen")["daten"]
        self.assertEqual((nachweis["id"], nachweis["story"], nachweis["commit"]), ("ML-1", story, commit))
        self.assertEqual([e for e in self.kette() if e["art"] == "messlauf.ende"], [], "kein Ende eines Laufs, keine Nachricht")
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM nachrichten WHERE vorgang = ?", (story,)).fetchone()[0], 0)
            self.assertIsNone(messlauf._schon(db, "organisation", commit, "unittest"), "kein Ergebnis über den Commit")
            self.assertEqual(messlauf.naechster(db)["id"], "ML-2", "der Takt nimmt die nächste Anforderung")
        with mock.patch.object(prueflauf, "commit_pruefen") as pruefen:
            self.assertEqual(self.gestartet(), [("messlauf:ML-2", "DECIDED", None)])
        pruefen.assert_not_called()
        self.assertEqual(self.zeile("ML-2")["grund"], "story_verworfen")
        with kern.lesen() as db:
            self.assertIsNone(messlauf.naechster(db))
        self.nein(messlauf.ausfuehren("ML-1"), "status_falsch")

    def test_verworfen_negativ_aktive_story_und_lauf_des_takts_laufen(self):
        """Entscheidung 087, nur verworfen: Eine aktive Story misst wie bisher; ein Lauf des Takts (Etappenlauf, Zielmessung) mit einer verworfenen Trägerin
        als Story ebenso, er misst den Hauptzweig."""
        story, _, _ = self.mit_baum()
        self.ok(self.anfordern("a1-po", story, "unittest"))
        self.ok(self.anfordern("a1-po", story, "org-plattform"))
        with mock.patch.object(prueflauf, "commit_pruefen", return_value=GRUEN) as pruefen:
            self.assertEqual(self.ok(messlauf.ausfuehren("ML-1"))["ergebnis"], "gruen")
        pruefen.assert_called_once()
        with kern.transaktion() as db:
            db.execute("UPDATE messlaeufe SET angefordert_von = 'takt' WHERE id = 'ML-2'")
            db.execute("UPDATE eintraege SET status = 'verworfen' WHERE id = ?", (story,))
        with mock.patch.object(prueflauf, "commit_pruefen", return_value=GRUEN) as pruefen:
            self.assertEqual(self.ok(messlauf.ausfuehren("ML-2"))["ergebnis"], "gruen")
        pruefen.assert_called_once()
        self.assertEqual([e for e in self.kette() if e["art"] == "messlauf.story_verworfen"], [])


class AnforderungenHilfe:
    """Legt offene Mess- und Zustimmungsläufe nur in der Tabelle an."""

    def abgekoppelte_abwarten(self):
        """S-1789: Ein abgekoppelter Durchgang wartet nicht auf seine Läufe. Schreibt einer noch, während die Testfirma gelöscht wird, scheitert das Aufräumen
        (`Directory not empty`, ML-12864)."""
        ende = time.monotonic() + 30
        while takt.LAEUFT and time.monotonic() < ende:
            time.sleep(0.05)
        self.assertFalse(takt.LAEUFT, "abgekoppelte Läufe enden vor dem Aufräumen")

    def anforderungen(self, anzahl, story):
        self.addCleanup(self.abgekoppelte_abwarten)  # nach dem Anlegen der Testfirma eingetragen, also vor ihrem Löschen ausgeführt
        with kern.transaktion() as db:
            for n in range(anzahl):
                kennung = kern.neue_id(db, "ML")
                db.execute("INSERT INTO messlaeufe (id, produkt, story, runde, team, commit_hash, pruefung, zustand, grund, angefordert_von, angefordert) "
                           "VALUES (?, 'organisation', ?, 1, 'A1', ?, 'unittest', 'angefordert', '', 'a1-autor-1', ?)",
                           (kennung, story, f"{n:040d}", kern.jetzt_iso()))

    def zustimmungsanforderungen(self, anzahl):
        with kern.transaktion() as db:
            for n in range(anzahl):
                kennung = kern.neue_id(db, "ZL")
                db.execute("INSERT INTO zustimmungslaeufe (id, produkt, commit_hash, pruefung, zustand, grund, angefordert_von, angefordert) "
                           "VALUES (?, 'organisation', ?, 'unittest', 'angefordert', '', 'unternehmensarchitekt', ?)", (kennung, f"{n + 1:040d}", kern.jetzt_iso()))


class ArbeiterOhneGit(AnforderungenHilfe, FirmaTest):
    """S-680: aus `Arbeiter`, die Rümpfe unverändert. Hier startet kein Arbeiter, es geht nur um Slots und Auswahl."""

    def test_freie_slots_zaehlt_vor_dem_start_belegte_arbeiter(self):
        """BF-109: Ein Arbeiter, der in LAUFEND steht, aber noch nicht 'laeuft' ist, belegt seinen Slot; zwei Durchgänge hintereinander überbelegen nicht."""
        kern.konfiguration_setzen(messlauf_slots=2)
        self.anforderungen(1, "S-900")
        messlauf.arbeiter_beginnt("ML-X1")
        try:
            with kern.transaktion() as db:
                self.assertEqual(messlauf.freie_slots(db), 1)
            messlauf.arbeiter_beginnt("ML-X2")
            with kern.transaktion() as db:
                self.assertEqual(messlauf.freie_slots(db), 0)
                self.assertEqual(messlauf.naechste(db, messlauf.freie_slots(db)), [])
        finally:
            messlauf.arbeiter_endet("ML-X1")
            messlauf.arbeiter_endet("ML-X2")

    def test_slots_standard_cpu_kerne_und_konfigurierbar(self):
        with mock.patch("os.cpu_count", return_value=7):
            self.assertEqual(messlauf.slots(), 7)
        with mock.patch("os.cpu_count", return_value=None):
            self.assertEqual(messlauf.slots(), 1)
        kern.konfiguration_setzen(messlauf_slots=5)
        self.assertEqual(messlauf.slots(), 5)
        kern.konfiguration_setzen(messlauf_slots=0)
        with mock.patch("os.cpu_count", return_value=3):
            self.assertEqual(messlauf.slots(), 3, "ungültiger Wert: Standard")

    def test_testlaeufe_naechste_liest_nur_angeforderte(self):
        """S-227: Das Tor `_tests_vor_zustimmung` bleibt unverändert (test_zustimmung.TestsVorZustimmung); hier nur die Auswahl für die Arbeiter."""
        self.zustimmungsanforderungen(1)
        with kern.lesen() as db:
            self.assertEqual(len(zustimmung.testlaeufe_naechste(db, 5)), 1)
            self.assertEqual(zustimmung.testlaeufe_naechste(db, 0), [])


class Arbeiter(AnforderungenHilfe, MessTest):
    """S-225 (S-O4.2): Messläufe als eigene Arbeiter, Sandbox-Slots = Zahl der CPU-Kerne (konfigurierbar), ohne Rangfolge."""

    def setUp(self):
        super().setUp()
        # `anforderungen` erfindet Commits; hier geht es nur um Slots. Das Lesen der Prüfungen aus dem Commit (`PruefungenDesCommits`) endete bei ihnen
        # sofort mit `commit_git_fehler`, und der Arbeiter erreichte das blockierende `commit_pruefen` nie.
        ohne_commit = mock.patch.object(messlauf, "modell_des_commits", side_effect=lambda produkt, commit, m: m)
        ohne_commit.start()
        self.addCleanup(ohne_commit.stop)

    def warten_auf(self, bedingung, sekunden=10):
        for _ in range(int(sekunden * 20)):
            if bedingung():
                return True
            time.sleep(0.05)
        return bedingung()

    def test_fuenf_laufende_messlaeufe_halten_umsetzung_und_stop_nicht_auf(self):
        story, _, _ = self.mit_baum()
        kern.konfiguration_setzen(messlauf_slots=5)
        self.anforderungen(6, story)
        frei, fertig = threading.Event(), []

        def blockieren(*args, **kwargs):
            frei.wait(30)
            return GRUEN

        with mock.patch.object(prueflauf, "commit_pruefen", side_effect=blockieren):
            erster = self.ok(takt.einmal(abgekoppelt=True))
            self.assertEqual([g["art"] for g in erster["gestartet"]], ["messlauf"] * 5, "ein Arbeiter je freiem Slot")
            self.assertTrue(self.warten_auf(lambda: sum(z["zustand"] == "laeuft" for z in self.zeilen("messlaeufe")) == 5))
            with kern.transaktion() as db:
                bus.systemnachricht(db, "x", "a1-po", "auftrag_an", "v", "Hallo")
            self.claude.verhalten(schlafen=0.2)
            beginn = time.monotonic()
            zweiter = self.ok(takt.einmal(abgekoppelt=True))
            self.assertLessEqual(time.monotonic() - beginn, 10)
            self.assertEqual([g["art"] for g in zweiter["gestartet"] if g["art"] == "messlauf"], [], "alle Slots belegt")
            self.assertEqual(len([g for g in zweiter["gestartet"] if g["agent"] == "a1-po"]), 1, "die fällige Umsetzung startet")
            self.assertEqual(sum(z["zustand"] == "laeuft" for z in self.zeilen("messlaeufe")), 5, "laufende Arbeiter gelten nicht als abgebrochen")
            kern.stop_pfad().write_text("STOP\n", encoding="utf-8")
            self.nein(takt.einmal(abgekoppelt=True), "stop")
            self.nein(messlauf.ausfuehren("ML-6"), "stop")
            self.assertEqual(self.zeile("ML-6")["zustand"], "angefordert", "nach STOP startet kein Arbeiter")
            frei.set()
            self.assertTrue(self.warten_auf(lambda: not messlauf.LAUFEND and not takt.LAEUFT))
        self.assertEqual(sum(z["zustand"] == "gruen" for z in self.zeilen("messlaeufe")), 5)

    def test_drei_laufende_zustimmungslaeufe_halten_umsetzung_und_tor_nicht_auf(self):
        """S-227 (S-O4.3): Zustimmungsläufe laufen als abgekoppelte Arbeiter; ein Durchgang mit 3 laufenden startet die fällige Umsetzung in höchstens 10 s."""
        story, _, _ = self.mit_baum()
        kern.konfiguration_setzen(messlauf_slots=5)
        self.zustimmungsanforderungen(3)
        self.anforderungen(3, story)
        frei = threading.Event()

        def blockieren(*args, **kwargs):
            frei.wait(30)
            return GRUEN

        with mock.patch.object(prueflauf, "commit_pruefen", side_effect=blockieren):
            erster = self.ok(takt.einmal(abgekoppelt=True))
            arten = sorted(g["art"] for g in erster["gestartet"])
            self.assertEqual(arten, ["messlauf"] * 2 + ["zustimmungslauf"] * 3, "Zustimmungsläufe zuerst, gemeinsame Slots")
            self.assertTrue(self.warten_auf(lambda: sum(z["zustand"] == "laeuft" for z in self.zeilen("zustimmungslaeufe")) == 3))
            with kern.transaktion() as db:
                bus.systemnachricht(db, "x", "a1-po", "auftrag_an", "v", "Hallo")
            self.claude.verhalten(schlafen=0.2)
            beginn = time.monotonic()
            zweiter = self.ok(takt.einmal(abgekoppelt=True))
            self.assertLessEqual(time.monotonic() - beginn, 10)
            self.assertEqual([g["art"] for g in zweiter["gestartet"] if g["art"] in ("zustimmungslauf", "messlauf")], [], "alle Slots belegt")
            self.assertEqual(len([g for g in zweiter["gestartet"] if g["agent"] == "a1-po"]), 1, "die fällige Umsetzung startet")
            self.assertEqual(sum(z["zustand"] == "laeuft" for z in self.zeilen("zustimmungslaeufe")), 3, "laufende Arbeiter gelten nicht als abgebrochen")
            frei.set()
            self.assertTrue(self.warten_auf(lambda: not zustimmung.LAUFEND and not messlauf.LAUFEND and not takt.LAEUFT))
        self.assertEqual(sum(z["zustand"] == "gruen" for z in self.zeilen("zustimmungslaeufe")), 3)
        self.assertEqual(sorted(self.zeile_zl(k)["zustand"] for k in ("ZL-1", "ZL-2", "ZL-3")), ["gruen"] * 3)

    def zeile_zl(self, kennung):
        return next(z for z in self.zeilen("zustimmungslaeufe") if z["id"] == kennung)

    def test_ohne_abgekoppelt_bleibt_es_bei_einem_je_durchgang(self):
        story, _, _ = self.mit_baum()
        self.anforderungen(3, story)
        arbeit, _ = takt.faellige_arbeit()
        self.assertEqual(len([a for a in arbeit if a["art"] == "messlauf"]), 1)


class NichtImLaufWarten(MessTest):
    """S-1332 (OPL-352 Nr. 6a, k1 b und c): Seit kein Lauf mehr zum Warten aufgefordert ist, endet er bei offenem Messlauf. Der Takt muss denselben
    Claim-Halter mit dem Ergebnis wecken, und wiederholte Runden mit neuem Commit dürfen nicht am Deckel „ohne Wirkung“ enden. Die Stab-Sitzung mit
    `/loop` ist kein Lauf und kommt hier nicht vor."""

    def k9_ein(self, schalter):
        with self.als(None):
            self.ok(backlog.k9_einschalten_mensch("gruender", schalter, "Probe in der Fixture"))

    def umsetzungen(self, story, antwort):
        return [(g["agent"], g["gegenstand"]) for g in antwort["gestartet"] if g["art"] == "umsetzung" and g["gegenstand"] == story]

    def faellig(self, story):
        arbeit, uebersprungen = takt.faellige_arbeit()
        return [a for a in arbeit if a["gegenstand"] == story], uebersprungen

    def messen(self, story, agent):
        """Der Lauf hat angefordert und ist zu Ende (keine Sperre): Solange der Messlauf offen ist, weckt niemand; dann misst der Takt. Liefert ML-n."""
        self.ok(self.anfordern(agent, story, "org-plattform"))
        kennung = self.zeilen("messlaeufe")[-1]["id"]
        arbeit, uebersprungen = self.faellig(story)
        self.assertEqual(arbeit, [], "bei offenem Messlauf weckt der Takt nicht")
        self.assertIn({"gegenstand": story, "grund": "messlauf", "messlauf": kennung}, uebersprungen)
        with mock.patch.object(prueflauf, "commit_pruefen", return_value=ROT):
            self.assertEqual(self.umsetzungen(story, self.ok(takt.einmal())), [], "der Durchgang, der misst, weckt noch nicht")
        self.assertEqual(self.zeile(kennung)["zustand"], "rot")
        return kennung

    def genau_einmal_wecken(self, story, agent, kennung):
        arbeit, _ = self.faellig(story)
        self.assertEqual([(a["art"], a["agent"]) for a in arbeit], [("umsetzung", agent)])
        self.assertIn(f"{kennung} org-plattform", arbeit[0]["auftrag"])
        self.assertIn("rot", arbeit[0]["auftrag"])
        self.assertIn("1 Fehlschläge", arbeit[0]["auftrag"])
        self.assertEqual(self.umsetzungen(story, self.ok(takt.einmal())), [(agent, story)])

    def laeufe_der_story(self, story):
        with kern.lesen() as db:
            return [z["agent"] for z in db.execute("SELECT agent FROM laeufe WHERE story = ?", (story,))]

    def zaehler(self, story):
        return [z["anzahl"] for z in self.zeilen("takt_versuche") if z["schluessel"] == f"umsetzung::{story}"]

    def test_s1332_nach_dem_messlauf_weckt_der_takt_den_bauenden_einmal(self):
        self.k9_ein(backlog.BESETZEN_SCHALTER)
        story = self.story_bereit()
        with kern.transaktion() as db:
            db.execute("UPDATE eintraege SET bauend = 'a1-autor-1' WHERE id = ?", (story,))
        self.mit_baum("a1-autor-1", story)
        kennung = self.messen(story, "a1-autor-1")
        self.genau_einmal_wecken(story, "a1-autor-1", kennung)
        self.assertEqual(self.laeufe_der_story(story), ["a1-autor-1"])

    def test_s1332_nach_fortsetzen_an_weckt_der_takt_den_neuen_halter(self):
        self.k9_ein(backlog.BESETZEN_SCHALTER)
        self.k9_ein(backlog.FORTSETZEN_SCHALTER)
        story = self.story_bereit()
        with kern.transaktion() as db:
            db.execute("UPDATE eintraege SET bauend = 'a1-autor-1' WHERE id = ?", (story,))
        for _ in range(backlog.MAX_RUNDEN):
            with self.als("a1-autor-1"):
                self.ok(backlog.ziehen(story))
                self.ok(backlog.zurueckgeben(story, "geht nicht", ursache="bau"))
        with self.als(None):
            self.ok(backlog.fortsetzen_mensch("gruender", story, "weiter", an="a1-autor-2"))
        self.assertEqual(self.eintrag(story)["bauend"], "a1-autor-2")
        self.mit_baum("a1-autor-2", story)
        kennung = self.messen(story, "a1-autor-2")
        self.genau_einmal_wecken(story, "a1-autor-2", kennung)
        self.assertEqual(self.laeufe_der_story(story), ["a1-autor-2"], "der bisherige bauend bekommt keinen Lauf")

    def commit_im_lauf(self, story, ordner, runde):
        """Der Commit eines echten Laufs: `commit_erstellen` löst die Weckbremse (S-461), rohes git nicht. Die festen Prüfungen sind ersetzt, die Fixture ist
        kein ganzes Gerüst."""
        self.schreiben(ordner, {"mandates/a1.md": f"# Mandat A1, Runde {runde}\n"})
        with self.als("a1-autor-1"), mock.patch.object(festpruefung, "pruefen", return_value=[]):
            self.ok(werkstatt.commit_erstellen(story, self.eintrag(story)["fence"], "organisation", f"Runde {runde}"))

    def halt(self, story):
        """Ein Durchgang, in dem die Umsetzung nicht startet: die Gründe, mit denen die Story übersprungen wurde."""
        antwort = self.ok(takt.einmal())
        self.assertEqual(self.umsetzungen(story, antwort), [])
        return [u["grund"] for u in antwort["uebersprungen"] if u["gegenstand"] == story]

    def test_s1332_drei_runden_mit_neuem_commit_ohne_deckel(self):
        story, ordner, _ = self.mit_baum()
        for runde in range(1, takt.MAX_VERSUCHE + 1):
            with self.subTest(runde=runde):
                self.commit_im_lauf(story, ordner, runde)
                kennung = self.messen(story, "a1-autor-1")
                self.genau_einmal_wecken(story, "a1-autor-1", kennung)
                self.assertEqual(self.zaehler(story), [1], "der Lauf zählt, aber jede Runde beginnt neu")
        self.commit_im_lauf(story, ordner, takt.MAX_VERSUCHE + 1)
        kennung = self.messen(story, "a1-autor-1")
        self.genau_einmal_wecken(story, "a1-autor-1", kennung)
        # Gegenprobe: Ohne neuen Commit greift der Deckel weiter, er ist unverändert. Der Grund trennt ihn von der Weckbremse.
        for _ in range(takt.MAX_VERSUCHE - 1):
            self.assertEqual(self.umsetzungen(story, self.ok(takt.einmal())), [("a1-autor-1", story)])
        self.assertEqual(self.zaehler(story), [takt.MAX_VERSUCHE])
        self.assertEqual(self.halt(story), ["ohne_wirkung"])

    def test_s1332_ohne_commit_erstellen_und_bericht_haelt_die_weckbremse(self):
        """Gewollt (Entscheidung des Architekten zu S-1332): Wer weder mit `commit_erstellen` committet noch berichtet, wird nach drei Weckrufen im Fenster
        gebremst, auch wenn jede Runde einen neuen Messlauf hat. Es hält die Bremse, nicht der Deckel „ohne Wirkung“."""
        story, ordner, _ = self.mit_baum()
        for runde in range(1, 4):
            self.committen(ordner, {"mandates/a1.md": f"# Mandat A1, Runde {runde}\n"})  # rohes git, löst die Bremse nicht
            self.genau_einmal_wecken(story, "a1-autor-1", self.messen(story, "a1-autor-1"))
        self.committen(ordner, {"mandates/a1.md": "# Mandat A1, Runde 4\n"})
        self.messen(story, "a1-autor-1")
        self.assertEqual(self.halt(story), ["weckbremse"])
        self.assertNotIn(takt.MAX_VERSUCHE, self.zaehler(story), "der Deckel ist nicht erreicht")


class MainHaeltKeinenRechnerLeer(FernAufbau):
    """S-1709 (OPL-511): Ein Lauf, der nur auf Main wartet, hält keinen Messrechner leer. ML-901 ist fernfähig (org-bootstrap, Messrechner MR1 mit einem
    Platz); die Läufe auf Main sind Linux-Läufe (`org-linux`), die nie auf einen Messrechner gehen. Uhr und Schlaf der Vergabe sind ersetzt."""

    def setUp(self):
        super().setUp()
        uhr = [1000.0]
        for name, wert in (("UHR", lambda: uhr[0]), ("SCHLAFEN", lambda s: uhr.__setitem__(0, uhr[0] + s))):
            patch = mock.patch.object(messlauf, name, wert)
            patch.start()
            self.addCleanup(patch.stop)
        for menge in ("ABGEWIESEN", "ENTSCHIEDEN", "NICHT_FERN", "GEWICHEN", "ZUGESAGT", "WARTEND", "LAUFEND"):
            ziel = getattr(messlauf, menge, None)  # am alten Stand gibt es die neuen Register nicht
            if ziel is not None:
                ziel.clear()
                self.addCleanup(ziel.clear)
        self.verifiziert()
        self.lokal = []

        def lokal(pruefung, *a, **k):
            self.lokal.append(pruefung)
            return {"ergebnis": "gruen", "grund": "", "ausgabe": AUSGABE, "dauer_ms": 1}
        patch = mock.patch.object(prueflauf, "commit_pruefen", lokal)
        patch.start()
        self.addCleanup(patch.stop)

    def lauf(self, kennung, pruefung="org-linux", zustand="angefordert", rechner="firmen-mac"):
        with kern.transaktion() as db:
            db.execute("INSERT INTO messlaeufe (id, produkt, story, runde, team, commit_hash, pruefung, zustand, angefordert_von, angefordert, begonnen, rechner) "
                       "VALUES (?, 'organisation', 'S-1', 1, 'O1', ?, ?, ?, 'a1-ut', ?, ?, ?)",
                       (kennung, kennung[3:].rjust(40, "0"), pruefung, zustand, kern.jetzt_iso(), kern.jetzt_iso(), rechner))
        if zustand == "laeuft":
            messlauf.arbeiter_beginnt(kennung)  # sonst schlösse der Takt ihn als abgebrochen

    def zeile(self, kennung):
        return next(z for z in self.zeilen() if z["id"] == kennung)

    def auswahl(self):
        with kern.lesen() as db:
            return [z["id"] for z in messlauf.naechste(db, messlauf.freie_slots(db))]

    def fertig_warten(self, kennung):
        for _ in range(200):
            if kennung not in messlauf.LAUFEND and not takt.LAEUFT:
                return
            time.sleep(0.05)
        self.fail("der Arbeiter endet nicht")

    def main_voll(self):
        """Alle Plätze auf Main mit wartenden Linux-Läufen belegt, ein älterer Linux-Lauf wartet angefordert dahinter."""
        kern.konfiguration_setzen(messlauf_slots=2)
        with kern.transaktion() as db:
            db.execute("DELETE FROM messlaeufe WHERE id = 'ML-901'")
        self.lauf("ML-11", zustand="laeuft")
        self.lauf("ML-12", zustand="laeuft")
        self.lauf("ML-13")
        self.lauf("ML-901", "org-bootstrap")

    def test_s1709_k1_freier_messrechner_nimmt_den_fernfaehigen_lauf_im_naechsten_durchgang(self):
        self.main_voll()
        gestartet = self.ok(takt.einmal(abgekoppelt=True))["gestartet"]
        self.assertEqual([g["gegenstand"] for g in gestartet if g["art"] == "messlauf"], ["messlauf:ML-901"])
        self.fertig_warten("ML-901")
        self.assertEqual(self.fernlaeufe, [("ML-901", fern_test.KENNUNG)])
        self.assertEqual((self.zeile("ML-901")["zustand"], self.zeile("ML-13")["zustand"], self.lokal), ("gruen", "angefordert", []))

    def test_s1709_k2_ohne_freien_rechner_und_ohne_main_bleibt_er_angefordert(self):
        self.lauf("ML-14", "org-bootstrap", zustand="laeuft", rechner=fern_test.KENNUNG)  # MR1 ist voll
        with kernbudget.belegen(kernbudget.budget()):  # Main kann nicht sofort rechnen
            self.ok(messlauf.ausfuehren("ML-901"))
            zeile = self.zeile("ML-901")
            self.assertEqual((zeile["zustand"], zeile["rechner"], zeile["gestartet"], self.lokal), ("angefordert", "firmen-mac", None, []))
            self.assertEqual(self.auswahl(), [], "er belegt keinen Platz und wird nicht vergeblich gestartet")
        with kern.transaktion() as db:
            db.execute("UPDATE messlaeufe SET zustand = 'gruen' WHERE id = 'ML-14'")
        messlauf.arbeiter_endet("ML-14")
        self.assertEqual(self.auswahl(), ["ML-901"], "der zuerst freie Rechner nimmt ihn")
        self.ok(messlauf.ausfuehren("ML-901"))
        self.assertEqual((self.zeile("ML-901")["zustand"], self.zeile("ML-901")["rechner"]), ("gruen", fern_test.KENNUNG))

    def test_s1709_k2_kann_main_sofort_rechnen_laeuft_er_dort(self):
        self.lauf("ML-14", "org-bootstrap", zustand="laeuft", rechner=fern_test.KENNUNG)
        self.ok(messlauf.ausfuehren("ML-901"))
        self.assertEqual((self.zeile("ML-901")["zustand"], self.zeile("ML-901")["rechner"], self.lokal), ("gruen", "firmen-mac", ["org-bootstrap"]))

    def test_s1709_k3_der_aeltere_bekommt_den_freien_rechner_vor_neuen(self):
        kern.konfiguration_setzen(messlauf_slots=1)
        self.lauf("ML-902", "org-bootstrap")
        self.lauf("ML-15", zustand="laeuft")  # Main voll
        self.assertEqual(self.auswahl(), ["ML-901"])

    def test_s1709_k3_laeufe_auf_messrechnern_halten_keinen_linux_lauf_auf(self):
        kern.konfiguration_setzen(messlauf_slots=1)
        with kern.transaktion() as db:
            db.execute("DELETE FROM messlaeufe WHERE id = 'ML-901'")
        for kennung in ("ML-16", "ML-17", "ML-18"):
            self.lauf(kennung, "org-bootstrap", zustand="laeuft", rechner=fern_test.KENNUNG)
        self.lauf("ML-19")
        self.lauf("ML-902", "org-bootstrap")  # neuer fernfähiger Lauf: MR1 voll, er nimmt dem Linux-Lauf den Platz nicht
        self.assertEqual(self.auswahl(), ["ML-19"])

    def test_s1709_k3_ohne_nutzbaren_rechner_zaehlt_das_alter_auf_main(self):
        kern.konfiguration_setzen(messlauf_slots=1)
        messlauf.ABGEWIESEN[fern_test.KENNUNG] = messlauf.UHR() + 60  # MR1 eben abgewiesen: nicht frei, nicht voll
        self.lauf("ML-20")
        with kernbudget.belegen(kernbudget.budget()):
            self.assertEqual(self.auswahl(), ["ML-901"], "der ältere nimmt den Platz und reiht sich in das Kern-Budget ein")

    def test_s1709_k3_ein_zurueckgestellter_weicht_keinem_schwereren_mehr(self):
        messlauf.WARTEND["ML-950"] = 10 ** 9
        messlauf.GEWICHEN.add("ML-901")
        self.ok(messlauf.ausfuehren("ML-901"))
        self.assertEqual(self.fernlaeufe, [("ML-901", fern_test.KENNUNG)])

    def test_s1709_k4_grenze_auf_main_und_zwei_durchgaenge(self):
        kern.konfiguration_setzen(messlauf_slots=2)
        with kern.transaktion() as db:
            db.execute("DELETE FROM messlaeufe WHERE id = 'ML-901'")
        for kennung in ("ML-21", "ML-22", "ML-23"):
            self.lauf(kennung)
        erste = self.auswahl()
        self.assertEqual(erste, ["ML-21", "ML-22"])
        for kennung in erste:  # belegt, aber noch nicht 'laeuft' (BF-109)
            messlauf.arbeiter_beginnt(kennung)
        self.assertEqual(self.auswahl(), [])

    def test_s1709_k4_zwei_durchgaenge_vergeben_den_platz_des_rechners_nur_einmal(self):
        self.main_voll()
        self.lauf("ML-902", "org-bootstrap")
        self.assertEqual(self.auswahl(), ["ML-901"])
        messlauf.arbeiter_beginnt("ML-901")
        self.assertEqual(self.auswahl(), [])

    def test_s1709_k4_gesperrter_rechner_und_probe_ohne_spur(self):
        self.main_voll()
        with kern.transaktion() as db:
            db.execute("INSERT INTO messrechner_sperren (rechner, messlauf, gegen, gesperrt) VALUES (?, 'ML-1', 'ML-2', ?)", (fern_test.KENNUNG, kern.jetzt_iso()))
        self.assertEqual(self.auswahl(), [], "gesperrt heißt kein Platz, und auf Main ist keiner frei")
        self.assertTrue(kernbudget.sofort(1, kern.jetzt_iso()))
        with kernbudget.belegen(kernbudget.budget()):
            self.assertFalse(kernbudget.sofort(1, kern.jetzt_iso()))
        self.assertTrue(kernbudget.sofort(kernbudget.budget(), kern.jetzt_iso()), "die Probe belegt nichts")
        self.assertFalse(kernbudget.sofort(1, kern.jetzt_iso(), zugesagt=[kernbudget.budget()]))


class Warten(MessTest):
    def test_claim_inhaber_wartet_danach_hinweis(self):
        story, _, _ = self.mit_baum()
        arbeit, _ = takt.faellige_arbeit()
        self.assertEqual([(a["art"], a["agent"]) for a in arbeit if a["gegenstand"] == story], [("umsetzung", "a1-autor-1")])
        self.ok(self.anfordern("a1-autor-1", story, "org-plattform"))
        arbeit, uebersprungen = takt.faellige_arbeit()
        self.assertEqual([a for a in arbeit if a["gegenstand"] == story], [])
        self.assertIn({"gegenstand": story, "grund": "messlauf", "messlauf": "ML-1"}, uebersprungen)
        von_takt = len([n for n in self.zeilen("nachrichten") if n["von"] == "takt" and n["vorgang"] == story])
        with mock.patch.object(prueflauf, "commit_pruefen", side_effect=kern.Verweigert("stop")):
            self.ok(takt.einmal())
        with kern.lesen() as db:
            self.assertIsNotNone(db.execute("SELECT 1 FROM wartezeiten WHERE gegenstand = ? AND grund = 'messlauf'", (story,)).fetchone())
        self.assertEqual(len([n for n in self.zeilen("nachrichten") if n["von"] == "takt" and n["vorgang"] == story]), von_takt,
                         "ein Übersprung messlauf erzeugt keine Meldung")
        self.assertNotIn("messlauf", planung.NICHT_WARTEN)
        with kern.lesen() as db:
            self.assertEqual(messlauf.hinweis(db, story), "", "solange er offen ist")
        with mock.patch.object(prueflauf, "commit_pruefen", return_value=ROT):
            self.assertEqual(self.gestartet(), [("messlauf:ML-1", "DECIDED", None)])
        arbeit, _ = takt.faellige_arbeit()
        auftrag = [a for a in arbeit if a["gegenstand"] == story]
        self.assertEqual([(a["art"], a["agent"]) for a in auftrag], [("umsetzung", "a1-autor-1")])
        self.assertIn("ML-1 org-plattform", auftrag[0]["auftrag"])
        self.assertIn("1 Fehlschläge", auftrag[0]["auftrag"])
        self.assertIn("`messlaeufe`", auftrag[0]["auftrag"])

    def test_ohne_claim_und_nach_dem_bericht_wartet_nichts(self):
        """Kein Tor: Mit fertigem Bericht laufen Prüflauf, Prüfungen und Abnahme weiter. Ohne gültigen Claim wartet nichts."""
        story, _, _ = self.mit_baum()
        self.ok(self.anfordern("a1-po", story, "unittest"))
        ablauf = kern.zeit_lesen(self.eintrag(story)["claim_ablauf"])
        with mock.patch.object(kern, "jetzt", return_value=ablauf + timedelta(minutes=1)):
            arbeit, uebersprungen = takt.faellige_arbeit()
        self.assertNotIn("messlauf", [u["grund"] for u in uebersprungen if u["gegenstand"] == story])
        self.assertEqual([a["art"] for a in arbeit if a["gegenstand"] == story], ["umsetzung"])
        with self.als("a1-autor-1"):  # S-406: bei offenem Messlauf kein fertiger Bericht; nach seinem Ende geht er
            antwort = self.nein(backlog.bericht_abgeben(story, self.eintrag(story)["fence"], "fertig", ["commit"]), "messlauf_offen")
        self.assertEqual(antwort["daten"]["ersatz"], WARTEN_BERICHT)  # S-1334 (b)
        self.setzen("ML-1", zustand="gruen")
        with self.als("a1-autor-1"):  # Nacharbeit zu S-652: auch ohne Testkarte erst die Vollmessung der übrigen Pflicht-Suiten (ML-2, ML-3), dann der Bericht
            self.ok(self.bericht_mit_vollmessung(story, self.eintrag(story)["fence"]))
        self.assertEqual([(z["pruefung"], z["zustand"]) for z in self.zeilen("messlaeufe")], [(pid, "gruen") for pid in DREI])
        arbeit, uebersprungen = takt.faellige_arbeit()
        self.assertNotIn("messlauf", [u["grund"] for u in uebersprungen if u["gegenstand"] == story])
        self.assertEqual([a["art"] for a in arbeit if a["gegenstand"] == story], ["prueflauf"])

    def test_kein_tor_fuer_pruefung_und_abnahme(self):
        """S-406 (A-k23 Teil 1, T-90): Die Sequenz Bau, Bericht, Messung, Prüfung, Abnahme. Bei offenem Messlauf verweigern Bericht und Team-Prüfung
        (`messlauf_offen`); nach seinem Ende gehen Bericht, Team-Prüfung, Prüfung von außen und Abnahme durch."""
        story, _, commit = self.mit_baum()
        self.ok(self.anfordern("a1-po", story, "org-plattform"))
        with self.als("a1-autor-1"):
            self.assertEqual(self.nein(backlog.bericht_abgeben(story, self.eintrag(story)["fence"], "fertig", ["commit"]), "messlauf_offen")["daten"]["id"], "ML-1")
        self.setzen("ML-1", zustand="gruen")
        with self.als("a1-autor-1"):  # Nacharbeit zu S-652: auch ohne Testkarte erst die Vollmessung der übrigen Pflicht-Suiten (ML-2, ML-3), dann der Bericht
            self.ok(self.bericht_mit_vollmessung(story, self.eintrag(story)["fence"]))
        with self.als("a1-po"):  # am Commit ist jede Pflicht-Suite schon voll gemessen
            self.nein(messlauf.messlauf_anfordern(story, "unittest"), "schon_gemessen")
        self.setzen("ML-2", zustand="fehler", grund="lauf_abgebrochen")  # Infrastruktur ist kein Ergebnis: `unittest` lässt sich neu anfordern (ML-4)
        self.ok(self.anfordern("a1-po", story, "unittest"))  # eine Messung nach dem Bericht hält die Team-Prüfung an
        # S-1333 (BF-705): ohne Einarbeitung fordert die Plattform die Partner der Kopplung an; offen halten sie das Tor, unter macos gibt es keine
        partner = messlauf.nachmessungen_nachholen(kern.modell())
        erwartet = sorted(p for p in messlauf.kopplung() if p != messlauf.MAC_REST)
        self.assertEqual(sorted(z["pruefung"] for z in self.zeilen("messlaeufe") if z["id"] in partner), erwartet)
        if partner:
            self.assertEqual(messlauf.nachmessungen_nachholen(kern.modell()), [], "nicht, solange die Läufe offen sind")
            with kern.lesen() as db:
                self.assertIn(messlauf.nachmessung_offen(db, self.eintrag(story)), partner)
        for kennung in partner:
            self.setzen(kennung, zustand="gruen")
        with self.als("a1-teamcoach"):
            daten = self.nein(backlog.team_pruefung(story), "messlauf_offen")["daten"]
            self.assertEqual((daten["id"], daten["ersatz"]), ("ML-4", WARTEN_PRUEFUNG))  # S-1334 (b)
        self.setzen("ML-4", zustand="gruen")
        with kern.transaktion() as db:  # Pflichtprüfung grün für genau diesen Commit, wie sie der Prüflauf schreibt
            db.execute("INSERT INTO prueflaeufe (id, story, runde, kriterium, version, pruefung, produkt, commit_hash, ergebnis, grund, ausgabe, dauer_ms, ts) "
                       "VALUES ('PR-1', ?, 1, 'pflicht:unittest', 0, 'unittest', 'organisation', ?, 'gruen', '', '', 0, ?)", (story, commit, kern.jetzt_iso()))
        arbeit, uebersprungen = takt.faellige_arbeit()
        self.assertNotIn("messlauf", [u["grund"] for u in uebersprungen if u["gegenstand"] == story])
        with self.als("a1-teamcoach"):
            self.ok(backlog.team_pruefung(story))
        offen = self.offener_lauf(story, commit)  # nach der Team-Prüfung offen: hält die Prüfung von außen an
        with self.als("qs-pruefer-1"):
            daten = self.nein(backlog.aussen_pruefung(story), "messlauf_offen")["daten"]
            self.assertEqual((daten["id"], daten["ersatz"]), (offen, WARTEN_PRUEFUNG))  # S-1334 (b)
        self.setzen(offen, zustand="gruen")
        with self.als("qs-pruefer-1"):
            self.ok(backlog.aussen_pruefung(story))
        offen = self.offener_lauf(story, commit)  # nach der Prüfung von außen offen: hält die Abnahme an
        with self.als("a1-po"):
            daten = self.nein(backlog.abnehmen(story, messungen=self.abnahme_messungen(story)), "messlauf_offen")["daten"]
            self.assertEqual((daten["id"], daten["ersatz"]), (offen, WARTEN_ABNAHME))  # S-1334 (b)
        self.setzen(offen, zustand="gruen")
        with self.als("a1-po"):
            self.ok(backlog.abnehmen(story, messungen=self.abnahme_messungen(story)))
        self.assertEqual(self.git(self.repo, "rev-parse", "main"), commit, "die Abnahme spult vor")

    def test_nachricht_nur_an_den_t_po(self):
        story, _, _ = self.mit_baum()
        self.ok(self.anfordern("a1-po", story, "unittest"))
        self.ok(self.anfordern("a1-autor-1", story, "org-plattform"))
        with mock.patch.object(prueflauf, "commit_pruefen", return_value=ROT):
            self.gestartet()
            self.gestartet()
        nachrichten = [(n["an"], n["vorgang"], n["decke"], n["code"]) for n in self.zeilen("nachrichten") if n["von"] == "takt" and n["vorgang"] == story]
        self.assertEqual(nachrichten, [("a1-po", story, "auto", "info.system.notice")])  # S-1314: der T-PO hält den Claim nicht, Kenntnis ohne Weckruf
        text = next(n["inhalt"] for n in self.zeilen("nachrichten") if n["an"] == "a1-po" and n["vorgang"] == story)
        self.assertIn("ML-1", text)
        self.assertIn("`messlaeufe` mit `messlauf_id`", text)


    def test_fertig_berichtet_dann_angefordert_nachricht_an_den_t_ut(self):
        """Prüfung zu 054, Befund 4: Nach dem fertigen Bericht wartet der Takt nicht mehr und weckt den T-UT an dieser Story nicht. Fordert er dann an, sagt
        ihm die Antwort eine Nachricht zu, und die kommt."""
        story, _, commit = self.mit_baum()
        with self.als("a1-autor-1"):  # Nacharbeit zu S-652: auch ohne Testkarte erst die Vollmessung (ML-1 bis ML-3), dann der Bericht
            self.ok(self.bericht_mit_vollmessung(story, self.eintrag(story)["fence"]))
        with kern.transaktion() as db:  # Pflichtprüfung grün: Kein Prüflauf gibt die Story zurück, der Claim des T-UT bleibt bis zum Ende des Messlaufs
            db.execute("INSERT INTO prueflaeufe (id, story, runde, kriterium, version, pruefung, produkt, commit_hash, ergebnis, grund, ausgabe, dauer_ms, ts) "
                       "VALUES ('PR-1', ?, 1, 'pflicht:unittest', 0, 'unittest', 'organisation', ?, 'gruen', '', '', 0, ?)", (story, commit, kern.jetzt_iso()))
        eintrag = self.eintrag(story)
        self.assertEqual((eintrag["status"], eintrag["bericht_fertig"], eintrag["claim_agent"]), ("in_arbeit", 1, "a1-autor-1"))
        self.assertFalse(messlauf.wartet(eintrag, "a1-autor-1"))
        with self.als("a1-autor-1"):  # am Commit ist jede Pflicht-Suite schon voll gemessen
            self.nein(messlauf.messlauf_anfordern(story, "org-plattform"), "schon_gemessen")
        self.setzen("ML-2", zustand="fehler", grund="lauf_abgebrochen")  # Infrastruktur ist kein Ergebnis: org-plattform lässt sich neu anfordern (ML-4)
        daten =self.ok(self.anfordern("a1-autor-1", story, "org-plattform"))
        self.assertIn("Du bekommst eine Nachricht", daten["hinweis"])
        self.assertNotIn("weckt er dich an dieser Story nicht", daten["hinweis"])
        _, uebersprungen = takt.faellige_arbeit()
        self.assertNotIn("messlauf", [u["grund"] for u in uebersprungen if u["gegenstand"] == story], "der Takt wartet nicht")
        with mock.patch.object(prueflauf, "commit_pruefen", return_value=ROT):
            self.assertEqual(self.gestartet(), [("messlauf:ML-4", "DECIDED", None)])
        self.assertEqual(self.eintrag(story)["claim_agent"], "a1-autor-1", "der Claim steht noch, die Nachricht kommt trotzdem")
        nachrichten = [(n["an"], n["decke"], n["code"]) for n in self.zeilen("nachrichten") if n["von"] == "takt" and n["vorgang"] == story]
        self.assertEqual(nachrichten, [("a1-autor-1", "auto", "auftrag_an")])
        self.assertTrue(next(n for n in self.kette() if n["art"] == "messlauf.ende")["daten"]["nachricht"])

    def test_wartet_wie_der_takt(self):
        """Eine Bedingung für das Warten im Takt, die Nachricht und den Hinweis: gezogen oder in_arbeit, kein fertiger Bericht, gültiger Claim dieser Kennung."""
        story, _, _ = self.mit_baum()
        eintrag = self.eintrag(story)
        self.assertTrue(messlauf.wartet(eintrag, "a1-autor-1"))
        self.assertFalse(messlauf.wartet(eintrag, "a1-po"), "nur der Claim-Inhaber wartet")
        self.assertFalse(messlauf.wartet({**eintrag, "claim_ablauf": (kern.jetzt() - timedelta(minutes=1)).isoformat(timespec="seconds")}, "a1-autor-1"))
        self.assertFalse(messlauf.wartet({**eintrag, "status": "geprueft_team"}, "a1-autor-1"))
        self.assertFalse(messlauf.wartet({**eintrag, "bericht_fertig": 1}, "a1-autor-1"))
