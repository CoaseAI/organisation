"""S-822 (F-229:k1): Eine Eskalation endet, sobald ihr Gegenstand abgenommen oder verworfen ist (`eskalation.gegenstand_beendet`), auch die der Staffel.
Ausgang `gegenstand_beendet`, Akteur Plattform, Nachweis in der Kette; an offenem Gegenstand bleibt sie offen; Altfälle beendet derselbe Durchgang einmalig.

Vier Testfälle: abgenommen, verworfen, Staffel, offen bleibt offen. Stub-Ebene wie test_eskalation_ende (Staffel mit Story S-1)."""
import unittest

from test_eskalation_ende import Staffel

import bus
import eskalation
import kern


class GegenstandBeendet(Staffel):
    def setzen(self, status, kennung="S-1"):
        with kern.transaktion() as db:
            db.execute("UPDATE eintraege SET status = ? WHERE id = ?", (status, kennung))

    def beenden(self):
        with kern.im_kontext(kern.plattform_kontext("takt")):
            return eskalation.gegenstand_beendet()

    def zeilen(self):
        with kern.lesen() as db:
            return [dict(z) for z in db.execute("SELECT id, gegenstand, ende, ausgang, nachricht FROM eskalationen ORDER BY rowid")]

    def nachweise(self):
        with kern.lesen() as db:
            return db.execute("SELECT COUNT(*) FROM eskalationen e JOIN eintraege t ON t.id = e.gegenstand WHERE e.ende = '' AND t.status IN "
                              "('abgenommen', 'verworfen')").fetchone()[0]

    def einfache(self):
        with kern.transaktion() as db:
            return eskalation.aufnehmen(db, "S-1", "retro_frist", "")[0]

    def pruefen_beendet(self, kennung):
        (zeile,) = self.zeilen()
        self.assertEqual((zeile["id"], zeile["ausgang"], bool(zeile["ende"])), (kennung, "gegenstand_beendet", True))
        self.assertEqual(self.nachweise(), 0, "keine offene Eskalation an einem beendeten Gegenstand")
        eintrag = self.letzter("eskalation.gegenstand_beendet")
        self.assertIsNotNone(eintrag, "der Nachweis steht in der Kette")
        daten = eintrag["daten"]
        self.assertEqual((daten["id"], daten["ausgang"], daten["akteur"]), (kennung, "gegenstand_beendet", eskalation.PLATTFORM))

    def test_s822_abgenommen_beendet(self):
        kennung = self.einfache()
        self.assertEqual(self.beenden(), [], "am offenen Gegenstand geschieht nichts")
        self.setzen("abgenommen")
        self.assertEqual(self.beenden(), [kennung])
        self.pruefen_beendet(kennung)
        self.assertEqual(self.beenden(), [], "einmalig: der zweite Durchgang findet nichts")

    def test_s822_verworfen_beendet(self):
        kennung = self.einfache()
        self.setzen("verworfen")
        self.assertEqual(self.beenden(), [kennung])
        self.pruefen_beendet(kennung)

    def test_s822_staffel_beendet(self):
        kennung = self.eskalieren()
        with kern.lesen() as db:
            nachricht = eskalation.offen(db, "S-1")["nachricht"]
            self.assertTrue(nachricht, "Eskalation der Staffel mit Nachricht")
        self.setzen("abgenommen")
        self.assertEqual(self.beenden(), [kennung])
        self.pruefen_beendet(kennung)
        with kern.lesen() as db:
            n = db.execute("SELECT status, erledigt_code FROM nachrichten WHERE id = ?", (nachricht,)).fetchone()
        self.assertEqual((n["status"], n["erledigt_code"]), ("erledigt", bus.MITWISSEN))

    def test_s847_altfall_nachricht_ohne_zeile_wird_geschlossen(self):
        """S-847: auch in dieser Suite beobachtet (Abdeckung der Nachweisstelle): offene escalation.raise ohne Eskalationszeile an abgenommenem Vorgang."""
        with kern.transaktion() as db:
            k = bus.systemnachricht(db, "takt", "gruender", "escalation.raise", "S-1", "alt", decke="ask")
        self.setzen("abgenommen")
        self.assertEqual(self.beenden(), [k])
        with kern.lesen() as db:
            n = db.execute("SELECT status, erledigt_code FROM nachrichten WHERE id = ?", (k,)).fetchone()
        self.assertEqual((n["status"], n["erledigt_code"]), ("erledigt", bus.MITWISSEN))
        self.assertEqual(self.letzter("eskalation.gegenstand_beendet")["daten"]["id"], k)

    def test_s822_offen_bleibt_offen(self):
        kennung = self.eskalieren()
        for status in ("in_arbeit", "bereit", "onhold"):
            self.setzen(status)
            self.assertEqual(self.beenden(), [])
        (zeile,) = self.zeilen()
        self.assertEqual((zeile["id"], zeile["ende"], zeile["ausgang"]), (kennung, "", ""))


if __name__ == "__main__":
    unittest.main()
