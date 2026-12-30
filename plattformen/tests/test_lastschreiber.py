"""S-742 (F-214:k4, k5): Lastschreiber LS-n und feste Auswertung der Wartezeiten."""
import contextlib
import io
import json
import sqlite3
import threading
from datetime import datetime, timedelta, timezone
from unittest import mock

from hilfe import FirmaTest

import kern
import lastschreiber
import takt


class Lastschreiber(FirmaTest):
    def test_einmal_legt_eintrag_mit_kennung_und_feldern_ab(self):
        erste = lastschreiber.einmal(last1=1.5)
        zweite = lastschreiber.einmal(last1=2.0)
        self.assertEqual((erste, zweite), ("LS-1", "LS-2"))
        zeile = lastschreiber.eintraege()[0]
        self.assertEqual((zeile["id"], zeile["last1"], zeile["belegt"], zeile["wartend"], zeile["agenten"], zeile["zustimmung"], zeile["suiten"]),
                         ("LS-1", 1.5, 0, 0, 0, 0, 0))

    def test_plaetze_aus_kernbudget_stand_db(self):
        ordner = kern.laufzeit() / "kernbudget"
        ordner.mkdir(parents=True)
        db = sqlite3.connect(ordner / "stand.db")
        db.execute("CREATE TABLE laeufe (nummer INTEGER PRIMARY KEY AUTOINCREMENT, rang TEXT NOT NULL, prozesse INTEGER NOT NULL, laeuft INTEGER NOT NULL DEFAULT 0)")
        db.executemany("INSERT INTO laeufe (rang, prozesse, laeuft) VALUES (?, ?, ?)", [("1", 4, 1), ("2", 2, 1), ("3", 4, 0)])
        db.commit()
        db.close()
        self.assertEqual(lastschreiber.plaetze(), (6, 1))
        lastschreiber.einmal(last1=0.1)
        zeile = lastschreiber.eintraege()[0]
        self.assertEqual((zeile["belegt"], zeile["wartend"]), (6, 1))

    def test_wem_mitten_im_lauf_plaetze_fehlen_der_wartet(self):
        """S-1718"""
        ordner = kern.laufzeit() / "kernbudget"
        ordner.mkdir(parents=True)
        db = sqlite3.connect(ordner / "stand.db")
        db.execute("CREATE TABLE laeufe (nummer INTEGER PRIMARY KEY AUTOINCREMENT, rang TEXT NOT NULL, prozesse INTEGER NOT NULL, laeuft INTEGER NOT NULL DEFAULT 0, "
                   "offen INTEGER NOT NULL DEFAULT 0)")
        db.executemany("INSERT INTO laeufe (rang, prozesse, laeuft, offen) VALUES (?, ?, ?, ?)", [("1", 4, 1, 0), ("2", 2, 1, 3), ("3", 1, 0, 0)])
        db.commit()
        db.close()
        self.assertEqual(lastschreiber.plaetze(), (6, 2))

    def test_laufende_zaehlt_messlaeufe_im_zustand_laeuft(self):
        db = kern.verbinden()
        for i, zustand in enumerate(("laeuft", "gruen", "laeuft")):
            db.execute("INSERT INTO messlaeufe (id, produkt, story, runde, team, commit_hash, pruefung, zustand, angefordert_von, angefordert) "
                       "VALUES (?, 'organisation', 'S-1', 1, 'O1', ?, 'org-modell', ?, 'x', '2026-12-07T08:00:00+00:00')", (f"ML-{i}", "a" * 40, zustand))
        db.close()
        self.assertEqual(lastschreiber.laufende(), (0, 0, 2))

    def test_laufende_zaehlt_agentenlaeufe_mit_lebendem_kind(self):
        import launcher
        laeufe = [{"kind_pid": 1, "id": "L-1"}, {"kind_pid": 2, "id": "L-2"}, {"id": "L-3"}]
        with mock.patch.object(launcher, "aktive_laeufe", return_value=laeufe), \
                mock.patch.object(launcher, "_kind_lebt", side_effect=lambda lauf: lauf["kind_pid"] == 1):
            self.assertEqual(lastschreiber.laufende(), (1, 0, 0))
            lastschreiber.einmal(last1=0.1)
        self.assertEqual(lastschreiber.eintraege()[0]["agenten"], 1)

    def test_bei_stop_kein_eintrag(self):
        kern.stop_pfad().write_text("STOP")
        self.assertIsNone(lastschreiber.einmal(last1=1.0))
        self.assertEqual(lastschreiber.eintraege(), [])

    def test_fehlende_minuten_und_spanne(self):
        zeiten = [f"2026-12-07T08:{m:02d}:05+00:00" for m in (0, 1, 2, 5, 6)]
        self.assertEqual(lastschreiber.fehlende_minuten(zeiten), 2)
        zeilen = [{"id": f"LS-{i + 1}", "ts": t} for i, t in enumerate(zeiten)]
        spanne = lastschreiber.spanne_pruefen(zeilen)
        self.assertEqual((spanne["erster"], spanne["letzter"], spanne["minuten"], spanne["fehlend"], spanne["erfuellt"]), ("LS-1", "LS-5", 7, 2, False))
        self.assertEqual(lastschreiber.spanne_pruefen([])["erfuellt"], False)

    @staticmethod
    def _spanne(minuten, ohne=()):
        beginn = datetime(2026, 12, 7, 8, 0, 5, tzinfo=timezone.utc)
        return [{"id": f"LS-{m + 1}", "ts": (beginn + timedelta(minutes=m)).isoformat()} for m in range(minuten) if m not in ohne]

    def test_spanne_zu_kurz_ist_nicht_erfuellt(self):
        kurz = lastschreiber.spanne_pruefen(self._spanne(1439))
        self.assertEqual((kurz["minuten"], kurz["fehlend"], kurz["erfuellt"]), (1439, 0, False))
        voll = lastschreiber.spanne_pruefen(self._spanne(1440))
        self.assertEqual((voll["minuten"], voll["fehlend"], voll["erfuellt"]), (1440, 0, True))
        self.assertTrue(lastschreiber.spanne_pruefen(self._spanne(1440, ohne=range(100, 105)))["erfuellt"])  # 5 fehlende Minuten
        self.assertFalse(lastschreiber.spanne_pruefen(self._spanne(1440, ohne=range(100, 106)))["erfuellt"])  # 6 fehlende Minuten


class Halt:
    """Ersetzt das `threading.Event` der Schleife: statt zu warten läuft je Runde der nächste Schritt, nach dem letzten ist Schluss."""

    def __init__(self, *schritte):
        self.schritte, self.pausen, self.ende = list(schritte), [], False

    def is_set(self):
        return self.ende

    def wait(self, sekunden):
        self.pausen.append(sekunden)
        if self.schritte:
            self.schritte.pop(0)()
        else:
            self.ende = True


class Betrieb(FirmaTest):
    """S-768: Start durch den Dauerlauf, Wiederanlauf nach STOP, Datenbankfehler, nur ein Schreiber."""

    def test_start_durch_takt_dauer(self):
        geschrieben, faeden = threading.Event(), []
        echt = lastschreiber.einmal

        def einmal():
            faeden.append(threading.current_thread())
            kennung = echt(last1=0.5)
            geschrieben.set()
            return kennung

        with mock.patch.object(lastschreiber, "einmal", einmal), mock.patch.object(takt, "einmal", side_effect=lambda *a, **k: (
                self.assertTrue(geschrieben.wait(30)) or {"status": "REFUSED", "grund": "stop", "id": None, "daten": {}})), \
                contextlib.redirect_stdout(io.StringIO()):
            self.ok(takt.dauer(0, durchgaenge=1))
        self.assertEqual([z["id"] for z in lastschreiber.eintraege()], ["LS-1"])
        self.assertEqual([f.name for f in faeden], ["takt-lastschreiber"])
        self.assertFalse(faeden[0].is_alive(), "mit dem Dauerlauf endet auch der Schreiber")
        self.assertIsNone(lastschreiber.halter())

    def test_wiederanlauf_nach_stop(self):
        staende = []

        def stop():
            staende.append(len(lastschreiber.eintraege()))
            kern.stop_pfad().write_text("STOP")

        def start():
            staende.append(len(lastschreiber.eintraege()))
            kern.stop_pfad().unlink()

        halt = Halt(stop, lambda: None, start)
        lastschreiber.schleife(halt)
        self.assertEqual(staende, [1, 1], "während STOP kein Eintrag")
        self.assertEqual(len(lastschreiber.eintraege()), 2, "nach STOP schreibt dieselbe Schleife weiter")
        self.assertEqual(len(halt.pausen), 4)
        self.assertTrue(all(0 < p <= lastschreiber.TAKT_S + 1 for p in halt.pausen))

    def test_db_fehler_beendet_die_schleife_nicht(self):
        echt, aufrufe, meldungen = lastschreiber.laufende, [], []

        def laufende():
            aufrufe.append(1)
            if len(aufrufe) == 1:
                raise sqlite3.OperationalError("database is locked")
            return echt()

        with mock.patch.object(lastschreiber, "laufende", laufende):
            lastschreiber.schleife(Halt(lambda: None), meldungen.append)
        self.assertEqual(meldungen, ["lastschreiber: Fehler OperationalError"])
        self.assertEqual([z["id"] for z in lastschreiber.eintraege()], ["LS-1"])

    def test_kein_zweiter_schreiber(self):
        self.assertTrue(lastschreiber.halten("erster"))
        self.assertFalse(lastschreiber.halten("zweiter"))
        lastschreiber.schleife(Halt())
        self.assertEqual(lastschreiber.eintraege(), [], "die zweite Schleife schreibt nicht")
        self.assertEqual(lastschreiber.halter(), "erster", "und löst die fremde Sperre nicht")
        with mock.patch.object(lastschreiber, "schleife") as schleife, contextlib.redirect_stderr(io.StringIO()) as fehler:
            self.assertEqual(lastschreiber.main(["x"]), 1)
        schleife.assert_not_called()
        self.assertIn("lastschreiber_laeuft", fehler.getvalue())

    def test_sperre_ohne_zeichen_verfaellt(self):
        self.assertTrue(lastschreiber.halten("erster"))
        spaeter = kern.jetzt() + timedelta(seconds=lastschreiber.SPERRE_FRIST_S + 1)
        with mock.patch.object(kern, "jetzt", return_value=spaeter):
            self.assertIsNone(lastschreiber.halter())
            self.assertTrue(lastschreiber.halten("zweiter"))


class Auswertung(FirmaTest):
    def _lauf(self, db, kennung, pruefung, angefordert, gestartet, beendet, zustand="gruen", grund="", rechner="", auswahl="", ursprung=""):
        db.execute("INSERT INTO messlaeufe (id, produkt, story, runde, team, commit_hash, pruefung, zustand, grund, angefordert_von, angefordert, gestartet, beendet, "
                   "auswahl, rechner, ursprung) VALUES (?, 'organisation', 'S-1', 1, 'O1', ?, ?, ?, ?, 'x', ?, ?, ?, ?, ?, ?)",
                   (kennung, "a" * 40, pruefung, zustand, grund, angefordert, gestartet, beendet, auswahl, rechner, ursprung))

    def test_p90_nearest_rank(self):
        self.assertIsNone(lastschreiber.p90([]))
        self.assertEqual(lastschreiber.p90([5]), 5)
        self.assertEqual(lastschreiber.p90(list(range(1, 11))), 9)
        self.assertEqual(lastschreiber.p90(list(range(10, 0, -1)) + [100]), 10)  # 11 Werte: Rang ceil(9,9) = 10
        self.assertEqual(lastschreiber.p90(list(range(1, 10)) + [100]), 9)  # 10 Werte: Rang 9

    def test_auswertung_filter_gruppen_und_fehler(self):
        db = kern.verbinden()
        t = "2026-12-07T08:00:00+00:00"
        self._lauf(db, "ML-1", "org-modell", t, "2026-12-07T08:00:10+00:00", "2026-12-07T08:01:00+00:00", rechner="firmen-mac")
        self._lauf(db, "ML-2", "org-plattform", t, "2026-12-07T08:00:30+00:00", "2026-12-07T08:02:00+00:00")  # leerer Rechner gilt als firmen-mac
        self._lauf(db, "ML-3", "org-bootstrap", t, "2026-12-07T08:00:20+00:00", "2026-12-07T08:03:00+00:00", rechner="anderer")
        self._lauf(db, "ML-4", "org-plattform-2", t, None, "2026-12-07T08:00:05+00:00", zustand="fehler", grund="abgeloest")
        self._lauf(db, "ML-5", "org-modell", t, t, t, auswahl="x.py")  # mit Auswahl: raus
        self._lauf(db, "ML-6", "org-modell", t, t, t, ursprung="ML-1")  # übernommen: raus
        self._lauf(db, "ML-7", "org-plattform-pytest", t, t, t)  # keine der vier Suiten: raus
        self._lauf(db, "ML-8", "org-modell", "2026-12-08T08:00:00+00:00", "2026-12-08T08:00:02+00:00", "2026-12-08T08:00:12+00:00")
        db.close()
        aus = lastschreiber.auswerten()
        self.assertEqual(aus["abfrage"], "AW-WARTEZEIT-1")
        self.assertEqual(aus["fehler"], {"abgeloest": 1})
        tage = {(z["tag"], z["rechner"]): z for z in aus["tage"]}
        self.assertEqual(set(tage), {("2026-12-07", "firmen-mac"), ("2026-12-07", "anderer"), ("2026-12-08", "firmen-mac")})
        mac = tage[("2026-12-07", "firmen-mac")]
        self.assertEqual((mac["laeufe"], mac["p90_gesamt_s"], mac["p90_warten_s"]), (3, 120.0, 30.0))
        self.assertEqual((tage[("2026-12-08", "firmen-mac")]["p90_gesamt_s"], tage[("2026-12-08", "firmen-mac")]["p90_warten_s"]), (12.0, 2.0))
        json.dumps(aus)  # ausgebbar

    def test_main_auswerten_gibt_json_aus(self):
        with mock.patch("builtins.print") as ausgabe:
            self.assertEqual(lastschreiber.main(["x", "auswerten"]), 0)
        self.assertEqual(json.loads(ausgabe.call_args[0][0])["abfrage"], "AW-WARTEZEIT-1")
