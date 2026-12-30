"""S-1788: Der Dauerlauf übersteht eine gesperrte Datenbank, ohne Messungen zu verlieren, und räumt die Messordner abgebrochener eigener Läufe.

Der Dateiname liegt in test_[k-z]*.py (Suite org-plattform-2).
"""
import contextlib
import io
import json
import re
import shutil
import sqlite3
import subprocess
import tempfile
import threading
import time
import types
from pathlib import Path
from unittest import mock

from hilfe import FirmaTest
from test_messlauf import GRUEN, MessTest
from test_messlauf_takt import AnforderungenHilfe

import kern
import messlauf
import prueflauf
import takt


class SperrHilfe:
    """Eine echte Schreibsperre einer zweiten Verbindung; die Wartezeit der Plattform ist für den Test kurz."""

    def kurze_wartezeit(self):
        echt = kern.verbinden

        def verbinden():
            db = echt()
            db.execute("PRAGMA busy_timeout=20")
            return db

        patcher = mock.patch.object(kern, "verbinden", verbinden)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.sperrend = None
        self.addCleanup(self.entsperren)

    def sperren_db(self):
        self.sperrend = sqlite3.connect(kern.db_pfad(), isolation_level=None, check_same_thread=False)
        self.sperrend.execute("BEGIN IMMEDIATE")

    def entsperren(self):
        if self.sperrend is not None:
            self.sperrend.execute("ROLLBACK")
            self.sperrend.close()
            self.sperrend = None


class Dauerlauf(SperrHilfe, FirmaTest):
    def setUp(self):
        super().setUp()
        with kern.lesen():  # Datenbank anlegen
            pass
        self.kurze_wartezeit()

    def laufen(self, durchgaenge, nach_durchgang=None):
        """`nach_durchgang(n)` läuft in der n-ten Pause. Liefert (Antwort, Protokollzeilen)."""
        pausen, ausgabe = [], io.StringIO()

        def schlafen(_):
            pausen.append(1)
            if nach_durchgang:
                nach_durchgang(len(pausen))

        uhr = types.SimpleNamespace(sleep=schlafen, monotonic=time.monotonic)
        with mock.patch.object(takt, "time", uhr), contextlib.redirect_stdout(ausgabe), contextlib.redirect_stderr(io.StringIO()):
            antwort = takt.dauer(pause_s=0, durchgaenge=durchgaenge)
        return antwort, [z for z in ausgabe.getvalue().splitlines() if re.search(r" takt( \d+)?: ", z) and "die Sperre des Durchgangs" not in z]

    def test_sperre_beim_start_kostet_nur_wartezeit(self):
        self.sperren_db()
        antwort, zeilen = self.laufen(4, lambda n: n == 2 and self.entsperren())
        self.ok(antwort)
        self.assertEqual(["Datenbank gesperrt" in z for z in zeilen], [True, True, False, False], zeilen)
        self.assertIn("gestartet", zeilen[2])

    def test_sperre_zwischen_den_durchgaengen(self):
        antwort, zeilen = self.laufen(5, lambda n: self.sperren_db() if n == 1 else n == 3 and self.entsperren())
        self.ok(antwort)
        self.assertEqual(["Datenbank gesperrt" in z for z in zeilen], [False, True, True, False, False], zeilen)
        self.assertIn("gestartet", zeilen[-1])

    def test_sperre_mitten_im_durchgang_und_die_taktsperre_bleibt_nicht_haengen(self):
        aufrufe = []

        def waehrenddessen(m):
            aufrufe.append(1)
            if len(aufrufe) == 1:
                self.sperren_db()
            return []

        with mock.patch.object(takt, "_vormerkungen_ausfuehren", waehrenddessen):
            antwort, zeilen = self.laufen(3, lambda n: n == 1 and self.entsperren())
        self.ok(antwort)
        self.assertIn("Datenbank gesperrt", zeilen[0])
        self.assertIn("gestartet", zeilen[1], "nach der Sperre nicht `takt_laeuft_schon`")
        self.assertEqual(takt.TAKT_SPERRE_UNGELOEST, set())

    def test_stop_wirkt_waehrend_des_wartens(self):
        def pause(n):
            if n == 1:
                self.sperren_db()
                kern.stop_pfad().write_text("STOP\n", encoding="utf-8")

        with mock.patch.object(takt, "einmal", wraps=takt.einmal) as einmal:
            antwort, zeilen = self.laufen(3, pause)
        self.ok(antwort)
        self.assertEqual(einmal.call_count, 1, "nach STOP kein Durchgang mehr")
        self.assertTrue(all("STOP" in z for z in zeilen[1:]), zeilen)

    def test_stop_wirkt_auch_beim_gesperrten_start(self):
        self.sperren_db()
        kern.stop_pfad().write_text("STOP\n", encoding="utf-8")
        with mock.patch.object(takt, "einmal") as einmal:
            antwort, zeilen = self.laufen(2)
        self.ok(antwort)
        einmal.assert_not_called()
        self.assertEqual([z.endswith("Datenbank gesperrt, wartet, STOP") for z in zeilen], [True, True], zeilen)

    def test_gegenfall_anderer_operationalerror_mitten_im_durchgang(self):
        with mock.patch.object(takt, "_vormerkungen_ausfuehren", side_effect=sqlite3.OperationalError("no such table: fehlt")):
            antwort, zeilen = self.laufen(3)
        self.nein(antwort, "interner_fehler:OperationalError")
        self.assertFalse(any("Datenbank gesperrt" in z for z in zeilen), zeilen)

    def test_gegenfall_anderer_operationalerror_beim_start(self):
        with mock.patch.object(kern, "json_schreiben", side_effect=sqlite3.OperationalError("disk I/O error")):
            antwort, zeilen = self.laufen(3)
        self.nein(antwort, "interner_fehler:OperationalError")
        self.assertEqual(len(zeilen), 1, zeilen)

    def test_nur_eine_sperre_gilt_als_sperre(self):
        self.sperren_db()
        with self.assertRaises(sqlite3.OperationalError) as gesperrt:
            with kern.transaktion():
                pass
        self.assertTrue(messlauf.datenbank_gesperrt(gesperrt.exception))
        with self.assertRaises(sqlite3.OperationalError) as anderer:
            sqlite3.connect(":memory:").execute("SELECT * FROM fehlt")
        self.assertFalse(messlauf.datenbank_gesperrt(anderer.exception))
        self.assertFalse(messlauf.datenbank_gesperrt(ValueError("database is locked")))


class LaufendeMessung(SperrHilfe, AnforderungenHilfe, MessTest):
    def setUp(self):
        super().setUp()
        for ziel, name, wert in ((messlauf, "modell_des_commits", lambda produkt, commit, m: m), (messlauf, "GESPERRT_PAUSE_S", 0.02)):
            patcher = mock.patch.object(ziel, name, wert)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.story, _, _ = self.mit_baum()
        self.anforderungen(1, self.story)
        self.kennung = self.zeilen("messlaeufe")[-1]["id"]
        self.kurze_wartezeit()

    def warten_auf(self, bedingung):
        for _ in range(400):
            if bedingung():
                return True
            time.sleep(0.05)
        return bedingung()

    def enden(self):
        return [z for z in (kern.laufzeit() / "nachweis.jsonl").read_text(encoding="utf-8").splitlines() if "messlauf.ende" in z]

    def test_messung_ueberlebt_die_sperre_und_bucht_genau_einmal(self):
        laeuft, frei, fehlerausgabe = threading.Event(), threading.Event(), io.StringIO()

        def rechnen(*args, **kwargs):
            laeuft.set()
            frei.wait(30)
            return GRUEN

        with mock.patch.object(prueflauf, "commit_pruefen", side_effect=rechnen), contextlib.redirect_stderr(fehlerausgabe):
            self.ok(takt.einmal(abgekoppelt=True))
            self.assertTrue(laeuft.wait(20))
            self.sperren_db()
            self.nein(takt.einmal(abgekoppelt=True), "datenbank_gesperrt")
            self.assertEqual(self.zeile(self.kennung)["zustand"], "laeuft")
            frei.set()  # die Messung endet während der Sperre
            self.assertTrue(self.warten_auf(lambda: f"messlauf {self.kennung}: Datenbank gesperrt" in fehlerausgabe.getvalue()))
            self.assertEqual(self.zeile(self.kennung)["zustand"], "laeuft")
            self.entsperren()
            self.assertTrue(self.warten_auf(lambda: not messlauf.LAUFEND and not takt.LAEUFT))
            self.ok(takt.einmal(abgekoppelt=True))
        zeile = self.zeile(self.kennung)
        self.assertEqual((zeile["zustand"], zeile["grund"]), ("gruen", ""))
        self.assertEqual(len(self.enden()), 1)

    def test_gegenfall_takt_prozess_ist_wirklich_weg(self):
        with kern.transaktion() as db:
            db.execute("UPDATE messlaeufe SET zustand = 'laeuft', begonnen = ? WHERE id = ?", (kern.jetzt_iso(), self.kennung))
        self.ok(takt.einmal(abgekoppelt=True))
        zeile = self.zeile(self.kennung)
        self.assertEqual((zeile["zustand"], zeile["grund"]), ("fehler", "lauf_abgebrochen"))


class Messordner(FirmaTest):
    def ordner(self, tot=True):
        """Ein angemeldeter Messordner; `tot`: Der anmeldende Prozess ist ein anderer, der nicht mehr lebt."""
        pfad = Path(tempfile.mkdtemp(prefix=prueflauf.MESSORDNER_PRAEFIX)).resolve()
        self.addCleanup(shutil.rmtree, pfad, ignore_errors=True)
        (pfad / "datei").write_text("x", encoding="utf-8")
        eintrag = prueflauf.messordner_anmelden(pfad)
        self.assertIsNotNone(eintrag)
        if tot:
            self.aendern(eintrag, start=-1)
        return pfad, eintrag

    def aendern(self, eintrag, **werte):
        kern.json_schreiben(eintrag, {**json.loads(eintrag.read_text(encoding="utf-8")), **werte})

    def raeumen(self):
        fehler = io.StringIO()
        with contextlib.redirect_stderr(fehler):
            prueflauf.messordner_raeumen()
        return fehler.getvalue()

    def aussen(self):
        pfad = Path(tempfile.mkdtemp(prefix="coase-fremd-")).resolve()
        self.addCleanup(shutil.rmtree, pfad, ignore_errors=True)
        (pfad / "bleibt").write_text("x", encoding="utf-8")
        return pfad

    def test_ungenutzter_ordner_eines_abgebrochenen_laufs_geht(self):
        pfad, eintrag = self.ordner()
        self.raeumen()
        self.assertFalse(pfad.exists())
        self.assertFalse(eintrag.exists())

    def test_gegenfall_der_lauf_lebt(self):
        pfad, eintrag = self.ordner(tot=False)
        self.raeumen()
        self.assertTrue((pfad / "datei").exists())
        self.assertTrue(eintrag.exists())

    def test_gegenfall_ein_prozess_arbeitet_darin(self):
        pfad, _ = self.ordner()
        prozess = subprocess.Popen(["sleep", "30"], cwd=pfad)
        self.addCleanup(prozess.wait)
        self.addCleanup(prozess.kill)
        self.raeumen()
        self.assertTrue((pfad / "datei").exists())

    def test_gegenfall_eine_datei_darin_ist_offen(self):
        pfad, _ = self.ordner()
        with open(pfad / "datei", encoding="utf-8"):
            self.raeumen()
            self.assertTrue((pfad / "datei").exists())

    def test_gegenfall_fremder_ordner_mit_aehnlichem_namen(self):
        fremd = Path(tempfile.mkdtemp(prefix=prueflauf.MESSORDNER_PRAEFIX))
        self.addCleanup(shutil.rmtree, fremd, ignore_errors=True)
        self.ordner()
        self.raeumen()
        self.assertTrue(fremd.exists())

    def test_gegenfall_herkunft_oder_nutzung_unsicher(self):
        anderer_inhalt, eintrag = self.ordner()
        self.aendern(eintrag, ino=-1)
        anderer_raum, eintrag = self.ordner()
        self.aendern(eintrag, pidns="pid:[0]")
        falscher_name = self.aussen()
        eintrag = prueflauf.messordner_anmelden(falscher_name)
        self.aendern(eintrag, start=-1)
        self.raeumen()
        unklar, _ = self.ordner()
        with mock.patch.object(prueflauf, "_in_benutzung", return_value=None):
            self.raeumen()
        for pfad in (anderer_inhalt, anderer_raum, falscher_name, unklar):
            self.assertTrue(pfad.exists(), pfad)

    def test_symlinks_loeschen_nie_ausserhalb(self):
        ziel = self.aussen()
        innen, _ = self.ordner()
        (innen / "weg").symlink_to(ziel)
        ersetzt, _ = self.ordner()
        shutil.rmtree(ersetzt)
        ersetzt.symlink_to(ziel)
        self.addCleanup(ersetzt.unlink, missing_ok=True)
        self.raeumen()
        self.assertFalse(innen.exists())
        self.assertTrue(ersetzt.is_symlink())
        self.assertTrue((ziel / "bleibt").exists())

    def test_ein_fehler_haelt_das_raeumen_nicht_auf_und_steht_im_protokoll(self):
        erster, zweiter = sorted((self.ordner()[0], self.ordner()[0]))
        echt = shutil.rmtree

        def kaputt(pfad, *args, **kwargs):
            if str(pfad) == str(erster):
                raise PermissionError("nein")
            return echt(pfad, *args, **kwargs)

        with mock.patch.object(shutil, "rmtree", kaputt):
            protokoll = self.raeumen()
        self.assertIn(f"{erster.name} bleibt (PermissionError)", protokoll)
        self.assertTrue(erster.exists())
        self.assertFalse(zweiter.exists())

    def test_der_dauerlauf_raeumt_beim_start(self):
        pfad, _ = self.ordner()
        with contextlib.redirect_stdout(io.StringIO()):
            self.ok(takt.dauer(pause_s=0, durchgaenge=1))
        self.assertFalse(pfad.exists())


class Anmeldung(MessTest):
    def test_jeder_messlauf_meldet_seinen_ordner_an_und_wieder_ab(self):
        _, _, commit = self.mit_baum()
        eintraege, echt = [], prueflauf.messordner_anmelden

        def merken(temp):
            eintraege.append(echt(temp))
            return eintraege[-1]

        with mock.patch.object(prueflauf, "messordner_anmelden", merken):
            prueflauf.commit_pruefen("unittest", "organisation", commit, kern.modell())
        self.assertEqual(len(eintraege), 1)
        self.assertEqual(eintraege[0].parent, kern.laufzeit() / prueflauf.MESSORDNER_REGISTER)
        self.assertFalse(eintraege[0].exists(), "ein weggeräumter Ordner ist abgemeldet")
