"""S-414 (SV-03, Q-Begriff-Wirkung): Wirkung nach außen als Pflichtfeld an jedem Außenschritt mit fester Wertemenge."""
from hilfe import FirmaTest

import aussen
import kern

WERTE = ("keine", "veroeffentlichung", "kundenkontakt", "zahlung", "merge")


class Wirkung(FirmaTest):
    def anlegen(self, ziel, zweck="Docker-Probe", **mehr):
        with self.als("stabs-agent"):
            return aussen.aussenschritt_anlegen("probe", ziel, zweck, "Log", **mehr)

    def anzahl(self):
        with kern.lesen() as db:
            return db.execute("SELECT COUNT(*) FROM aussenschritte").fetchone()[0]

    def test_aussenschritt_ohne_wirkung_verweigert(self):
        ziel = self.ziel_bereit()
        for mehr in ({}, {"wirkung": ""}, {"wirkung": "  "}):
            with self.subTest(mehr=mehr):
                self.nein(self.anlegen(ziel, **mehr), "pflichtfeld_leer:wirkung")
                self.assertEqual(self.letzter("aussen.aussenschritt_anlegen")["daten"]["grund"], "pflichtfeld_leer:wirkung", "die Weigerung steht in der Kette")
        self.assertEqual(self.anzahl(), 0)
        with kern.lesen() as db:
            self.assertIsNone(db.execute("SELECT wert FROM zaehler WHERE name = 'AS'").fetchone(), "keine Kennung verbraucht")

    def test_wirkung_wertemenge(self):
        self.assertEqual(aussen.WIRKUNGEN, WERTE)
        ziel = self.ziel_bereit()
        for wert in ("x", "Keine", " keine", "keine ", "veröffentlichung", "budget", "keine,merge"):
            with self.subTest(abgelehnt=wert):
                antwort = self.nein(self.anlegen(ziel, wirkung=wert), "wirkung_ungueltig")
                self.assertEqual(antwort["daten"]["erlaubt"], list(WERTE))
        self.assertEqual(self.anzahl(), 0)
        for wert in WERTE:
            with self.subTest(angenommen=wert):
                kennung = self.ok(self.anlegen(ziel, zweck=f"Zweck {wert}", wirkung=wert))["id"]
                self.assertEqual(self.letzter("aussen.aussenschritt_anlegen")["daten"]["wirkung"], wert)
                with self.als("stabs-agent"):
                    self.assertEqual(self.ok(aussen.aussenschritt_zeigen(kennung))["wirkung"], wert)
        with self.als("stabs-agent"):
            liste = self.ok(aussen.aussenschritte_liste())["aussenschritte"]
        self.assertEqual([z["wirkung"] for z in liste], list(WERTE))

    def test_werkzeugtext_nennt_pflicht_und_werte(self):
        werkzeug = aussen.aussenschritt_anlegen.werkzeug
        self.assertIn("wirkung", werkzeug["inputSchema"]["properties"])
        self.assertIn("wirkung: Pflicht", werkzeug["description"])
        self.assertIn(", ".join(WERTE), werkzeug["description"])

    def test_messung_der_plattform_traegt_keine(self):
        ziel = self.ziel_bereit()
        with kern.transaktion() as db:
            ergebnis = aussen.anlegen_intern(db, "messung", ziel, "Zweck", "Zahl", kriterium=f"{ziel}:k1")
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT wirkung FROM aussenschritte WHERE id = ?", (ergebnis["id"],)).fetchone()["wirkung"], "keine")
        self.assertEqual(self.letzter("aussen.anlegen_intern")["daten"]["wirkung"], "keine")

    def test_bestand_ohne_spalte_bleibt_lesbar_und_leer(self):
        ziel = self.ziel_bereit()
        kennung = self.ok(self.anlegen(ziel, wirkung="merge"))["id"]
        with kern.transaktion() as db:  # Bestand vor Schritt 009 nachstellen
            db.execute("ALTER TABLE aussenschritte DROP COLUMN wirkung")
            db.execute("DELETE FROM migrationen WHERE name = '009_aussen_wirkung'")
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT wirkung FROM aussenschritte WHERE id = ?", (kennung,)).fetchone()["wirkung"], "")
            self.assertIsNotNone(db.execute("SELECT 1 FROM migrationen WHERE name = '009_aussen_wirkung'").fetchone())
        with self.als("stabs-agent"):
            self.assertEqual(self.ok(aussen.aussenschritt_zeigen(kennung))["wirkung"], "")
