"""S-1680: Eine Datenbank mit Bestand stellt nur der Code aus dem installierten Gerüst um (`umstellen_fremder_code`)."""
import os
import shutil
import sqlite3
import subprocess
import sys

from hilfe import PLATTFORMEN_ORDNER, FirmaTest

import kern

GRUND = "umstellen_fremder_code"
SCHRITT, TABELLE = "282_anfrage_klassen", "anfrage_klassen"
OEFFNEN = """import sys
sys.path.insert(0, sys.argv[1])
import kern
try:
    kern.verbinden().close()
except kern.Verweigert as fehler:
    print(fehler.grund)
else:
    print("offen")
"""


class UmstellenHerkunft(FirmaTest):
    def setUp(self):
        super().setUp()
        with kern.lesen():
            pass  # Die Datenbank steht und ist umgestellt.
        self.installiert = kern.geruest() / "plattformen"

    def verweigert(self, grund, aufruf):
        with self.assertRaises(kern.Verweigert) as fehler:
            aufruf()
        self.assertEqual(fehler.exception.grund, grund)

    def _installieren(self, ordner):
        shutil.copytree(PLATTFORMEN_ORDNER, ordner, ignore=shutil.ignore_patterns("tests", "__pycache__"))

    def _schritt_oeffnen(self):
        """Ein Schritt steht aus, seine Tabelle fehlt; an `kern` vorbei, damit nichts umstellt."""
        db = sqlite3.connect(kern.db_pfad(), isolation_level=None)
        try:
            db.execute(f"DROP TABLE {TABELLE}")
            db.execute("DELETE FROM migrationen WHERE name = ?", (SCHRITT,))
        finally:
            db.close()

    def _stand(self):
        db = sqlite3.connect(kern.db_pfad(), isolation_level=None)
        try:
            return (db.execute("SELECT type, name, sql FROM sqlite_master ORDER BY type, name").fetchall(),
                    db.execute("SELECT name, ts FROM migrationen ORDER BY name").fetchall(),
                    db.execute("PRAGMA user_version").fetchone()[0],
                    db.execute("PRAGMA journal_mode").fetchone()[0])
        finally:
            db.close()

    def _mit_code_aus(self, ordner):
        """Öffnet die Datenbank in einem eigenen Prozess mit dem `kern` aus `ordner`; liefert `offen` oder den Grund der Weigerung."""
        fertig = subprocess.run([sys.executable, "-I", "-B", "-c", OEFFNEN, str(ordner)], capture_output=True, text=True, stdin=subprocess.DEVNULL,
                                env=dict(os.environ), timeout=120)
        self.assertEqual(fertig.returncode, 0, fertig.stderr)
        return fertig.stdout.strip()

    def _umgestellt(self):
        stand = self._stand()
        self.assertIn(SCHRITT, {name for name, _ in stand[1]})
        self.assertIn(TABELLE, {name for _, name, _ in stand[0]})

    def test_fremder_code_wird_verweigert_und_aendert_nichts(self):
        self._installieren(self.installiert)
        self._schritt_oeffnen()
        vorher = self._stand()
        self.verweigert(GRUND, kern.verbinden)
        self.assertEqual(self._stand(), vorher)
        fremd = self.home / "werkstatt" / "plattformen"
        self._installieren(fremd)
        self.assertEqual(self._mit_code_aus(fremd), GRUND)
        self.assertEqual(self._stand(), vorher)

    def test_fremder_code_wird_auch_ohne_journalmodus_wal_verweigert_ohne_aenderung(self):
        self._installieren(self.installiert)
        self._schritt_oeffnen()
        db = sqlite3.connect(kern.db_pfad(), isolation_level=None)
        try:
            db.execute("PRAGMA journal_mode=DELETE")
        finally:
            db.close()
        vorher = kern.db_pfad().read_bytes()
        self.verweigert(GRUND, kern.verbinden)
        self.assertEqual(kern.db_pfad().read_bytes(), vorher)

    def test_gegenfall_code_aus_dem_installierten_geruest_stellt_um(self):
        self._installieren(self.installiert)
        self._schritt_oeffnen()
        self.assertEqual(self._mit_code_aus(self.installiert), "offen")
        self._umgestellt()

    def test_verknuepftes_geruest_ist_derselbe_code(self):
        self.installiert.parent.mkdir(parents=True, exist_ok=True)
        self.installiert.symlink_to(PLATTFORMEN_ORDNER, target_is_directory=True)
        self._schritt_oeffnen()
        kern.verbinden().close()
        self._umgestellt()

    def test_ohne_installiertes_geruest_stellt_die_eigene_datenbank_weiter_um(self):
        self.assertFalse((self.installiert / "kern.py").exists())
        self._schritt_oeffnen()
        kern.verbinden().close()
        self._umgestellt()

    def test_umgestellte_datenbank_oeffnet_auch_fremder_code(self):
        self._installieren(self.installiert)
        vorher = self._stand()
        kern.verbinden().close()
        self.assertEqual(self._stand(), vorher)

    def test_leere_datenbank_legt_auch_anderer_code_an(self):
        self._installieren(self.installiert)
        for pfad in kern.laufzeit().glob(kern.db_pfad().name + "*"):
            pfad.unlink()
        kern.verbinden().close()
        self._umgestellt()
