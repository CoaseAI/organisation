"""S-1339 (ADR 148): Die Datenbank-Vorlage der Testhilfe gleicht einer frisch angelegten Datenbank; Migrations- und Altbestandstests gehen den echten Weg."""
import os
import tempfile
import unittest
from unittest import mock

import hilfe
import kern

FEST = "2000-01-01T00:00:00+00:00"


def abbild(db):
    """Alles, worin sich zwei Datenbanken unterscheiden können: Schema, Stempel, Journalmodus und jede Zeile mit allen Spalten."""
    schema = [tuple(z) for z in db.execute("SELECT type, name, tbl_name, sql FROM sqlite_master ORDER BY type, name")]
    zeilen = {}
    for art, name, _, _ in schema:
        if art != "table":
            continue
        zeilen[name] = sorted((tuple(z) for z in db.execute(f'SELECT * FROM "{name}"')), key=repr)
    return {"schema": schema, "zeilen": zeilen, "stempel": db.execute("PRAGMA user_version").fetchone()[0],
            "journal": db.execute("PRAGMA journal_mode").fetchone()[0]}


def frisch():
    """Abbild einer über den echten Weg angelegten Datenbank in einem eigenen Ordner."""
    with tempfile.TemporaryDirectory() as ordner, mock.patch.dict(os.environ, {"COASE_HOME": ordner}):
        db = hilfe._VERBINDEN()
        try:
            return abbild(db)
        finally:
            db.close()


class Vorlage(hilfe.FirmaTest):
    def aus_vorlage(self):
        vorher = hilfe.DB_VORLAGE_KOPIEN[0]
        db = kern.verbinden()
        self.addCleanup(db.close)
        self.assertEqual(hilfe.DB_VORLAGE_KOPIEN[0], vorher + 1, "die Datenbank kam nicht aus der Vorlage")
        return db

    def test_schema_und_zeilen_wie_frisch(self):
        # Feste Uhr erst nach dem Bau der Vorlage: Jede Zeit, die die Kopie vom Bau behält, weicht so sicher ab, nicht nur beim Wechsel der Sekunde.
        with mock.patch.object(kern, "jetzt_iso", return_value=FEST):
            kopie, neu = abbild(self.aus_vorlage()), frisch()
        for teil in neu:
            with self.subTest(teil=teil):
                self.assertEqual(kopie[teil], neu[teil])
        self.assertTrue(neu["schema"])
        self.assertEqual(len(neu["zeilen"]["migrationen"]), len(kern.MIGRATIONEN))

    def test_abweichung_im_schema_faellt_auf(self):
        db = self.aus_vorlage()
        db.execute("ALTER TABLE eintraege ADD COLUMN s1339_abweichung TEXT")
        self.assertNotEqual(abbild(db)["schema"], frisch()["schema"])

    def test_zeit_der_schritte_ist_die_der_kopie(self):
        with mock.patch.object(kern, "jetzt_iso", return_value=FEST):
            db = self.aus_vorlage()
        for tabelle in ("migrationen", "bus_zaehlbeginn"):
            with self.subTest(tabelle=tabelle):
                self.assertEqual({z["ts"] for z in db.execute(f"SELECT ts FROM {tabelle}")}, {FEST})

    def test_vorhandene_datenbank_bleibt(self):
        db = self.aus_vorlage()
        db.execute("DELETE FROM migrationen WHERE name = '014_tabellen_nachziehen'")
        db.execute("CREATE TABLE s1339_marke (x)")
        vorher = hilfe.DB_VORLAGE_KOPIEN[0]
        with kern.lesen() as neu:
            self.assertIsNotNone(neu.execute("SELECT 1 FROM sqlite_master WHERE name = 's1339_marke'").fetchone())
            self.assertIsNotNone(neu.execute("SELECT 1 FROM migrationen WHERE name = '014_tabellen_nachziehen'").fetchone())
        self.assertEqual(hilfe.DB_VORLAGE_KOPIEN[0], vorher)

    def test_rest_eines_wal_verhindert_die_kopie(self):
        rest = kern.db_pfad().with_name("firma.sqlite-wal")
        rest.write_bytes(b"")
        self.assertFalse(hilfe._db_aus_vorlage())
        self.assertFalse(kern.db_pfad().exists())

    def test_probe_legt_nichts_an(self):
        with kern.probe(), self.assertRaises(kern.Verweigert) as fehler:
            kern.verbinden()
        self.assertEqual(fehler.exception.args[0], "probe_schreibt")
        self.assertFalse(kern.db_pfad().exists())

    def test_ersetzte_schritte_gehen_den_echten_weg(self):
        gelaufen = []
        schritte = (*kern.MIGRATIONEN, ("999_s1339", lambda db, neu: gelaufen.append(1)))
        vorher = hilfe.DB_VORLAGE_KOPIEN[0]
        with mock.patch.object(kern, "MIGRATIONEN", schritte):
            kern.verbinden().close()
        self.assertEqual((gelaufen, hilfe.DB_VORLAGE_KOPIEN[0]), ([1], vorher))


class EchterWegMigration(hilfe.FirmaTest):
    """Der Klassenname nennt Migration: Die Datenbank entsteht Schritt für Schritt."""

    def echt(self):
        vorher = hilfe.DB_VORLAGE_KOPIEN[0]
        self.assertIs(kern.verbinden, hilfe._VERBINDEN)
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM migrationen").fetchone()[0], len(kern.MIGRATIONEN))
        self.assertEqual(hilfe.DB_VORLAGE_KOPIEN[0], vorher)

    def test_frisch(self):
        self.echt()


class EchterWegName(hilfe.FirmaTest):
    def test_altbestand(self):
        self.assertIs(kern.verbinden, hilfe._VERBINDEN)

    def test_bestanden_nimmt_die_vorlage(self):
        self.assertIsNot(kern.verbinden, hilfe._VERBINDEN)


class EchterWegAbgewaehlt(hilfe.FirmaTest):
    db_vorlage = False

    def test_ohne_vorlage(self):
        self.assertIs(kern.verbinden, hilfe._VERBINDEN)


if __name__ == "__main__":
    unittest.main()
