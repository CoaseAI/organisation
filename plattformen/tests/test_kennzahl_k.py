"""S-1070 (Z45-1): Das lesende Kennzahl-Werkzeug weist K, die Erfolgsquote der Einarbeitung und die roten Nachmessungen getrennt aus und schreibt nichts."""
import json
import sqlite3
import unittest

import hilfe  # noqa: F401  (setzt sys.path auf den Plattformen-Ordner)
import zaehler

SCHEMA = """
CREATE TABLE einarbeitungen (id TEXT, story TEXT, runde INTEGER, produkt TEXT, von_commit TEXT, nach_commit TEXT, main_sha TEXT, zeit TEXT);
CREATE TABLE berichtsstaende (story TEXT, runde INTEGER, produkt TEXT, commit_hash TEXT, bericht TEXT, ts TEXT);
CREATE TABLE rueckgaben (id TEXT, eintrag TEXT, runde INTEGER, art TEXT, automatisch INTEGER, ts TEXT);
CREATE TABLE messlaeufe (id TEXT, produkt TEXT, story TEXT, commit_hash TEXT, zustand TEXT);
"""


def datenbank():
    db = sqlite3.connect(":memory:")
    db.executescript(SCHEMA)
    return db


class KennzahlK(unittest.TestCase):
    def test_leer_ist_k_none_und_alles_null(self):
        e = zaehler.kennzahl_k(datenbank())
        self.assertIsNone(e["kennzahl_k"]["wert"])
        self.assertIsNone(e["einarbeitung"]["erfolgsquote"])
        self.assertEqual(e["nachmessungen"]["rot"], 0)

    def test_k_zaehlt_nur_stand_zurueckgegebener_mit_art_hauptzweig(self):
        db = datenbank()
        db.executemany("INSERT INTO berichtsstaende VALUES (?, 1, 'p', ?, 'B', ?)",
                       [("S-1", "a", "2026-12-15T01"), ("S-1", "b", "2026-12-15T05"), ("S-2", "c", "2026-12-15T02"), ("S-3", "d", "2026-12-15T03")])
        db.executemany("INSERT INTO rueckgaben VALUES (?, ?, 2, ?, 0, ?)",
                       [("R-1", "S-1", "hauptzweig", "2026-12-15T04"), ("R-2", "S-1", "hauptzweig", "2026-12-15T04:30"),
                        ("R-3", "S-2", "hauptzweig", "2026-12-15T06"), ("R-4", "S-3", "einwand", "2026-12-15T06")])
        db.executemany("INSERT INTO einarbeitungen VALUES (?, ?, 1, 'p', ?, ?, ?, '2026-12-15T07')",
                       [("EI-1", "S-1", "a", "b", "m1"), ("EI-2", "S-2", "c", "d", "m1"), ("EI-3", "S-1", "b", "e", "m2")])
        k = zaehler.kennzahl_k(db)["kennzahl_k"]
        # R-1 und R-2 geben denselben Stand a zurück (Stand b kam erst später), R-3 den Stand c; S-3 ist keine Art hauptzweig.
        self.assertEqual((k["staende"], k["vorrueckungen"], k["wert"]), (2, 2, 1.0))

    def test_fenster_gilt_fuer_zaehler_und_nenner(self):
        db = datenbank()
        db.execute("INSERT INTO berichtsstaende VALUES ('S-1', 1, 'p', 'a', 'B', '2026-12-10')")
        db.executemany("INSERT INTO rueckgaben VALUES (?, 'S-1', 2, 'hauptzweig', 0, ?)", [("R-1", "2026-12-11"), ("R-2", "2026-12-16")])
        db.executemany("INSERT INTO einarbeitungen VALUES (?, 'S-1', 1, 'p', 'a', 'b', ?, ?)", [("EI-1", "m1", "2026-12-11"), ("EI-2", "m2", "2026-12-16")])
        e = zaehler.kennzahl_k(db, "2026-12-15", "2026-12-20")
        self.assertEqual((e["kennzahl_k"]["staende"], e["kennzahl_k"]["vorrueckungen"], e["einarbeitung"]["erfolgreich"]), (1, 1, 1))
        self.assertEqual(e["fenster"], {"von": "2026-12-15", "bis": "2026-12-20"})

    def test_erfolgsquote_getrennt_von_nachmessungen(self):
        db = datenbank()
        db.executemany("INSERT INTO einarbeitungen VALUES (?, 'S-1', 1, 'p', 'a', ?, 'm', '2026-12-16')", [("EI-1", "b"), ("EI-2", "c")])
        db.executemany("INSERT INTO rueckgaben VALUES (?, 'S-1', 1, ?, ?, '2026-12-16')",
                       [("R-1", "hauptzweig", 1), ("R-2", "hauptzweig", 0), ("R-3", "einwand", 1)])
        db.executemany("INSERT INTO messlaeufe VALUES (?, 'p', ?, ?, ?)",
                       [("M-1", "S-1", "b", "rot"), ("M-2", "S-1", "c", "gruen"), ("M-3", "S-1", "x", "rot"), ("M-4", "S-1", "b", "fehler")])
        e = zaehler.kennzahl_k(db)
        self.assertEqual(e["einarbeitung"], {"erfolgsquote": 0.67, "erfolgreich": 2, "gescheitert": 1})
        self.assertEqual(e["nachmessungen"], {"rot": 1, "fehler": 1, "gruen": 1, "gemessen": 3, "rot_anteil": 0.33})

    def test_vorrueckungen_aus_nachweisen_der_bewegungen(self):
        eintraege = [
            {"art": "integration.vorspulen", "ergebnis": "DECIDED", "ts": "2026-12-16T01", "daten": {"produkte": [{"produkt": "p", "alt": "a", "neu": "b"}]}},
            {"art": "backlog.abnehmen", "ergebnis": "DECIDED", "ts": "2026-12-17T01", "daten": {"hauptzweig": [{"produkt": "p", "alt": "b", "neu": "c"}]}},
            {"art": "backlog.abnehmen", "ergebnis": "REFUSED", "ts": "2026-12-17T02", "daten": {"hauptzweig": [{"produkt": "p", "alt": "c", "neu": "d"}]}},
            {"art": "integration.vorspulen", "ergebnis": "DECIDED", "ts": "2026-12-10", "daten": {"produkte": [{"produkt": "p", "alt": "x", "neu": "y"}]}},
        ]
        bewegungen = zaehler.bewegungen_aus_nachweisen(eintraege)
        db = datenbank()
        db.execute("INSERT INTO berichtsstaende VALUES ('S-1', 1, 'p', 'a', 'B', '2026-12-10')")
        db.execute("INSERT INTO rueckgaben VALUES ('R-1', 'S-1', 2, 'hauptzweig', 0, '2026-12-16')")
        k = zaehler.kennzahl_k(db, "2026-12-15", "2026-12-20", bewegungen)["kennzahl_k"]
        self.assertEqual((k["staende"], k["vorrueckungen"], k["wert"]), (1, 2, 0.5))

    def test_nenner_aus_git_first_parent_nach_committer_zeit(self):
        """S-1144: Nenner = Commits der first-parent-Linie von main im Fenster (Committer-Zeit), Feature-Commits im Merge zählen nicht."""
        import os
        import subprocess
        import tempfile
        with tempfile.TemporaryDirectory() as ordner:
            env = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t",
                   "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_SYSTEM": os.devnull}

            def git(*a, zeit=None):
                e = dict(env, GIT_COMMITTER_DATE=zeit, GIT_AUTHOR_DATE=zeit) if zeit else env
                return subprocess.run(["git", "-C", ordner, *a], env=e, check=True, capture_output=True, text=True).stdout.strip()

            git("init", "-q", "-b", "main")
            git("commit", "-q", "--allow-empty", "-m", "c0", zeit="2026-12-14T23:30:00+00:00")   # vor dem Fenster
            git("commit", "-q", "--allow-empty", "-m", "c1", zeit="2026-12-15T10:00:00+00:00")   # im Fenster
            git("checkout", "-q", "-b", "story")
            git("commit", "-q", "--allow-empty", "-m", "s1", zeit="2026-12-16T10:00:00+00:00")   # nur im Seitenzweig
            git("commit", "-q", "--allow-empty", "-m", "s2", zeit="2026-12-16T11:00:00+00:00")
            git("checkout", "-q", "main")
            e = dict(env, GIT_COMMITTER_DATE="2026-12-17T12:00:00+02:00")                          # 10:00 UTC, Zone ungleich
            subprocess.run(["git", "-C", ordner, "merge", "-q", "--no-ff", "-m", "merge", "story"], env=e, check=True, capture_output=True)
            git("commit", "-q", "--allow-empty", "-m", "c2", zeit="2026-12-20T00:00:00+00:00")   # bis ausschließlich
            bew = zaehler.bewegungen_aus_git(ordner, "main", "organisation")
            self.assertEqual(len(bew), 4)  # c0, c1, merge, c2; s1 und s2 zählen nicht
            db = datenbank()
            db.execute("INSERT INTO berichtsstaende VALUES ('S-1', 1, 'organisation', 'a', 'B', '2026-12-15T01:00:00')")
            db.execute("INSERT INTO rueckgaben VALUES ('R-1', 'S-1', 2, 'hauptzweig', 0, '2026-12-16T00:00:00+00:00')")
            db.execute("INSERT INTO rueckgaben VALUES ('R-2', 'S-9', 2, 'hauptzweig', 0, '2026-12-16T00:00:00+00:00')")  # ohne Berichtsstand (B6)
            k = zaehler.kennzahl_k(db, "2026-12-15", "2026-12-20", bew, "organisation")["kennzahl_k"]
            self.assertEqual((k["staende"], k["vorrueckungen"], k["wert"], k["ohne_berichtsstand"]), (1, 2, 0.5, 1))
            # B3: anderes Produkt zählt nicht; B5: Zeitpunkt statt Text (Zone +02:00 liegt vor dem Fenster-Ende)
            self.assertEqual(zaehler.kennzahl_k(db, "2026-12-15", "2026-12-20", bew, "anderes")["kennzahl_k"]["vorrueckungen"], 0)
            self.assertEqual(zaehler.kennzahl_k(db, "2026-12-17T09:00:00+00:00", "2026-12-17T11:00:00+00:00", bew, "organisation")["kennzahl_k"]["vorrueckungen"], 1)

    def test_ausgabe_ist_json_und_schreibt_nichts(self):
        db = datenbank()
        antwort = json.loads(json.dumps(zaehler.kennzahl_k(db)))
        self.assertEqual(set(antwort), {"kennzahl_k", "einarbeitung", "nachmessungen", "fenster"})
        self.assertEqual(db.execute("SELECT COUNT(*) FROM einarbeitungen").fetchone()[0], 0)


if __name__ == "__main__":
    unittest.main()
