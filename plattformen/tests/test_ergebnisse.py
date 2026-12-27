"""0.15.0, Vertrag (Schema 14): Ergebnisse je Kriterium und Rückgaben mit Art (`ergebnisse`)."""
from hilfe import FirmaTest

import backlog
import ergebnisse
import kern
import prueflauf


class Rueckgaben(FirmaTest):
    def berichtet(self):
        story = self.story_bereit()
        with self.als("a1-autor-1"):
            fence = self.ok(backlog.ziehen(story))["fence"]
            self.ok(backlog.bericht_abgeben(story, fence, "fertig", ["b"]))
        return story

    def zeilen(self, story):
        with kern.transaktion() as db:
            return [dict(z) for z in db.execute("SELECT * FROM rueckgaben WHERE eintrag = ? ORDER BY rowid", (story,)).fetchall()]

    def test_rueckgabe_schreibt_art_und_kriterium(self):
        story = self.berichtet()
        with self.als("a1-teamcoach"):
            self.ok(backlog.zurueckgeben(story, "s1 nicht erfüllt", art="kriterium_nicht_erfuellt", kriterium="s1"))
        zeile = self.zeilen(story)[0]
        self.assertEqual((zeile["art"], zeile["kriterium"], zeile["automatisch"], zeile["runde"], zeile["von"]),
                         ("kriterium_nicht_erfuellt", "s1", 0, 2, "a1-teamcoach"))
        self.assertEqual(self.letzter("backlog.zurueckgeben")["daten"]["art"], "kriterium_nicht_erfuellt")

    def test_ohne_art_gilt_sonstiges(self):
        story = self.berichtet()
        with self.als("a1-teamcoach"):
            self.ok(backlog.zurueckgeben(story, "passt nicht"))
        self.assertEqual(self.zeilen(story)[0]["art"], "sonstiges")

    def test_unbekannte_art_und_unbekanntes_kriterium_verweigert(self):
        story = self.berichtet()
        with self.als("a1-teamcoach"):
            self.nein(backlog.zurueckgeben(story, "g", art="laune"), "rueckgabe_art_unbekannt")
            self.nein(backlog.zurueckgeben(story, "g", art="einwand", kriterium="gibtsnicht"), "kriterium_unbekannt")
        self.assertEqual(self.zeilen(story), [])

    def test_rueckgabe_des_takts_ist_automatisch(self):
        story = self.berichtet()
        with kern.transaktion() as db:
            eintrag = db.execute("SELECT * FROM eintraege WHERE id = ?", (story,)).fetchone()
            prueflauf._zurueckgeben(db, eintrag, "rot", codes=["exit"])
        zeile = self.zeilen(story)[0]
        self.assertEqual((zeile["art"], zeile["automatisch"], zeile["von"]), ("prueflauf", 1, "takt"))


class Ergebnisse(FirmaTest):
    def test_juengstes_ergebnis_der_aktuellen_fassung(self):
        story = self.story_bereit()
        with kern.transaktion() as db:
            self.assertEqual(ergebnisse.ergebnisse_aktuell(db, story)["s1"]["status"], "offen")
            ergebnisse.ergebnis_schreiben(db, story, "s1", "nicht_erfuellt", "messung", "beleg 1", "architekt")
            ergebnisse.ergebnis_schreiben(db, story, "s1", "erfuellt", "messung", "beleg 2", "architekt", wert="3")
        with kern.transaktion() as db:
            jetzt = ergebnisse.ergebnisse_aktuell(db, story)["s1"]
        self.assertEqual((jetzt["status"], jetzt["beleg"], jetzt["wert"], jetzt["quelle"]), ("erfuellt", "beleg 2", "3", "messung"))

    def test_neue_fassung_macht_ergebnis_ungueltig(self):
        story = self.story_bereit()
        with kern.transaktion() as db:
            ergebnisse.ergebnis_schreiben(db, story, "s1", "erfuellt", "messung", "b", "architekt")
            db.execute("INSERT INTO kriterien (eintrag, schluessel, version, messbar, pruefart, gesetzt_von, ts) "
                       "SELECT eintrag, schluessel, version + 1, messbar, pruefart, gesetzt_von, ts FROM kriterien WHERE eintrag = ? AND schluessel = 's1'", (story,))
            self.assertEqual(ergebnisse.ergebnisse_aktuell(db, story)["s1"]["status"], "offen")

    def test_weigerungen(self):
        story = self.story_bereit()
        for argumente, grund in (((story, "s1", "gut", "messung", "b", "x"), "ergebnis_status_ungueltig"),
                                 ((story, "s1", "erfuellt", "gefuehl", "b", "x"), "ergebnis_quelle_ungueltig"),
                                 ((story, "s1", "erfuellt", "messung", " ", "x"), "beleg_fehlt"),
                                 ((story, "zz", "erfuellt", "messung", "b", "x"), "kriterium_unbekannt")):
            with self.assertRaises(kern.Verweigert) as fehler, kern.transaktion() as db:
                ergebnisse.ergebnis_schreiben(db, *argumente)
            self.assertEqual(fehler.exception.grund, grund)
