"""S-847 (F-229:k1): gegenstand_beendet schließt auch offene `escalation.raise`-Nachrichten ohne Eskalationszeile an abgenommenem oder verworfenem Vorgang
(Altfälle, auch an Gruender); offene Vorgänge bleiben unberührt; je Schließung ein Nachweis."""
import unittest

from test_s822_eskalation_ende import GegenstandBeendet

import bus
import eskalation
import kern


class NachrichtenEnde(GegenstandBeendet):
    def raise_an(self, vorgang, an="gruender"):
        with kern.transaktion() as db:
            return bus.systemnachricht(db, "takt", an, "escalation.raise", vorgang, "alt", decke="ask")

    def nachricht(self, kennung):
        with kern.lesen() as db:
            return dict(db.execute("SELECT status, erledigt_code FROM nachrichten WHERE id = ?", (kennung,)).fetchone())

    def pruefen(self, status):
        k = self.raise_an("S-1")
        self.assertEqual(self.zeilen(), [], "keine Eskalationszeile")
        self.setzen(status)
        self.assertEqual(self.beenden(), [k])
        self.assertEqual(self.nachricht(k), {"status": "erledigt", "erledigt_code": bus.MITWISSEN})
        daten = self.letzter("eskalation.gegenstand_beendet")["daten"]
        self.assertEqual((daten["id"], daten["gegenstand"], daten["akteur"]), (k, "S-1", eskalation.PLATTFORM))
        self.assertEqual(self.beenden(), [], "einmalig")

    def test_f229_nachricht_abgenommen(self):
        self.pruefen("abgenommen")

    def test_f229_nachricht_verworfen(self):
        self.pruefen("verworfen")

    def test_f229_nachricht_offener_vorgang_bleibt_offen(self):
        k = self.raise_an("S-1")
        for status in ("in_arbeit", "bereit", "onhold"):
            self.setzen(status)
            self.assertEqual(self.beenden(), [])
        self.assertEqual(self.nachricht(k)["status"], "offen")

    def test_f229_nachweis_je_schliessung(self):
        a, b = self.raise_an("S-1"), self.raise_an("S-1", "stabs-agent")
        self.setzen("abgenommen")
        self.assertEqual(sorted(self.beenden()), sorted([a, b]))
        ids = sorted(e["daten"]["id"] for e in self.kette() if e["art"] == "eskalation.gegenstand_beendet")
        self.assertEqual(ids, sorted([a, b]))


if __name__ == "__main__":
    unittest.main()
