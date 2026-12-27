"""S-1494 (F-328 k1): Tickets der Art Anfrage auf dem vorhandenen Ticketsystem. Status-Kette bis geschlossen und archiviert, eigener Code je übersprungenem und
unbekanntem Status, Schalter ausgeliefert aus, der Ticket-Takt lässt sie unberührt.

Checked by: S-1494:k1."""
import json
import unittest
from datetime import timedelta
from unittest import mock

from hilfe import FirmaTest

import kern
import tickets

KETTE = ["neu", "triagiert", "in_bearbeitung", "beantwortet", "geschlossen", "archiviert"]


class AnfrageTest(FirmaTest):
    def schalten(self, funktion, recht="anfrage"):
        with self.als(None):
            self.ok(funktion("gruender", recht, "Fixture"))

    def tun(self, funktion, *argumente):
        with kern.transaktion() as db:
            return funktion(db, *argumente)

    def weigert(self, grund, funktion, *argumente):
        with self.assertRaises(kern.Verweigert) as fehler:
            self.tun(funktion, *argumente)
        self.assertEqual(fehler.exception.grund, grund, fehler.exception.daten)
        return fehler.exception.daten

    def anlegen(self, kanal="email", bezug="msg-1"):
        return self.tun(tickets.anfrage_anlegen, kanal, bezug)

    def bis(self, kennung, ziel):
        for status in KETTE[1:KETTE.index(ziel) + 1]:
            self.tun(tickets.anfrage_weiter, kennung, status)

    def lesen(self, kennung):
        return self.tun(tickets.anfrage_lesen, kennung)

    def bestand(self):
        with kern.lesen() as db:
            return {t: [tuple(z) for z in db.execute(f"SELECT * FROM {t} ORDER BY rowid")] for t in ("anfrage_tickets", "ticket_verlauf")}


class Schalter(AnfrageTest):
    def test_ausgeliefert_aus_und_nichts_entsteht(self):
        self.weigert("anfrage_schalter_aus", tickets.anfrage_anlegen, "email", "msg-1")
        self.assertEqual(self.bestand(), {"anfrage_tickets": [], "ticket_verlauf": []})

    def test_ausschalten_haelt_den_status_an(self):
        self.schalten(tickets.einschalten_mensch)
        kennung = self.anlegen()
        self.schalten(tickets.ausschalten_mensch)
        self.weigert("anfrage_schalter_aus", tickets.anfrage_weiter, kennung, "triagiert")
        self.assertEqual(self.lesen(kennung)["status"], "neu")

    def test_kein_ticketrecht_schaltet_die_anfragen_ein_und_umgekehrt(self):
        for recht in tickets.RECHTE:
            self.schalten(tickets.einschalten_mensch, recht)
        self.weigert("anfrage_schalter_aus", tickets.anfrage_anlegen, "email", "msg-1")
        for recht in tickets.RECHTE:
            self.schalten(tickets.ausschalten_mensch, recht)
        self.schalten(tickets.einschalten_mensch)
        with kern.lesen() as db:
            self.assertEqual([r for r in tickets.RECHTE if tickets.recht_an(db, r)], [])

    def test_kein_agent_schaltet_ein(self):
        for agent in (kern.STAB_AGENT, "unternehmensarchitekt"):
            with self.als(agent):
                self.nein(tickets.einschalten_mensch("gruender", "anfrage", "g"), "nur_gruender_terminal")
        self.weigert("anfrage_schalter_aus", tickets.anfrage_anlegen, "email", "msg-1")


class Kette(AnfrageTest):
    def setUp(self):
        super().setUp()
        self.schalten(tickets.einschalten_mensch)

    def test_jeder_kanal_bis_geschlossen_und_archiviert(self):
        for kanal in ("github_issues", "email", "formular"):
            with self.subTest(kanal=kanal):
                kennung = self.anlegen(kanal, "ref-1")
                self.assertRegex(kennung, r"^TK-\d+$")
                self.bis(kennung, "archiviert")
                ticket = self.lesen(kennung)
                self.assertEqual(ticket["status"], "archiviert")
                self.assertTrue(ticket["geschlossen"] and ticket["archiviert"])
                self.assertEqual([v["nach"] for v in ticket["verlauf"]], KETTE)

    def test_jeder_uebersprungene_status_wird_verweigert(self):
        for i, stand in enumerate(KETTE):
            kennung = self.anlegen(bezug=f"ueber-{i}")
            self.bis(kennung, stand)
            for ziel in KETTE[i + 2:]:
                with self.subTest(von=stand, nach=ziel):
                    daten = self.weigert("status_uebersprungen", tickets.anfrage_weiter, kennung, ziel)
                    self.assertEqual(daten["erwartet"], KETTE[i + 1])
                    self.assertEqual(self.lesen(kennung)["status"], stand)

    def test_jeder_unbekannte_status_wird_verweigert(self):
        kennung = self.anlegen()
        for ziel in ("", "offen", "Triagiert", "triagiert ", None, 3):
            with self.subTest(nach=ziel):
                self.weigert("status_unbekannt", tickets.anfrage_weiter, kennung, ziel)
        with kern.transaktion() as db:
            db.execute("UPDATE anfrage_tickets SET status = 'kaputt' WHERE id = ?", (kennung,))
        self.weigert("status_unbekannt", tickets.anfrage_weiter, kennung, "triagiert")

    def test_zurueck_und_wiederholung_wird_verweigert(self):
        kennung = self.anlegen()
        self.bis(kennung, "archiviert")
        for ziel in KETTE:
            with self.subTest(nach=ziel):
                self.weigert("status_falsch", tickets.anfrage_weiter, kennung, ziel)

    def test_anlegen_ist_idempotent_und_prueft_kanal_und_bezug(self):
        kennung = self.anlegen()
        self.assertEqual(self.anlegen(), kennung)
        self.assertEqual(len(self.bestand()["anfrage_tickets"]), 1)
        self.weigert("kanal_unbekannt", tickets.anfrage_anlegen, "telefon", "msg-2")
        for bezug in ("", "a b", "person@example.org", "x" * 81, "msg-2\n", None):
            with self.subTest(bezug=bezug):
                self.weigert("bezug_ungueltig", tickets.anfrage_anlegen, "email", bezug)
        self.weigert("ticket_unbekannt", tickets.anfrage_weiter, "TK-999", "triagiert")

    def test_nachweis_je_schritt_ohne_bezug(self):
        self.tun(tickets.anfrage_weiter, self.anlegen(bezug="nur-im-ticket"), "triagiert")
        anlage, schritt = self.letzter("tickets.anfrage_anlegen"), self.letzter("tickets.anfrage_schritt")
        self.assertEqual((schritt["daten"]["von"], schritt["daten"]["nach"]), ("neu", "triagiert"))
        self.assertNotIn("nur-im-ticket", json.dumps([anlage["daten"], schritt["daten"]]))


class TicketTaktLaesstAnfragenUnberuehrt(AnfrageTest):
    def test_takt_nach_langer_zeit_aendert_nichts(self):
        self.schalten(tickets.einschalten_mensch)
        for i, stand in enumerate(KETTE):
            self.bis(self.anlegen(bezug=f"takt-{i}"), stand)
        vorher = self.bestand()
        spaeter = kern.jetzt() + timedelta(days=365)
        with mock.patch.object(kern, "jetzt", lambda: spaeter):
            self.assertEqual(tickets.fristen_takt(kern.modell()), [])
            with kern.transaktion() as db:
                self.assertEqual(tickets.nachfuehren(db, kern.modell()), [])
        self.assertEqual(self.bestand(), vorher)

    def test_ticketverben_und_fristuhr_kennen_keine_anfrage(self):
        self.schalten(tickets.einschalten_mensch)
        kennung = self.anlegen()
        with kern.transaktion() as db:
            for funktion in (tickets.lesen, tickets.neu_zuweisen):
                argumente = (db, kennung) if funktion is tickets.lesen else (db, kennung, kern.modell())
                with self.assertRaises(kern.Verweigert) as fehler:
                    funktion(*argumente)
                self.assertEqual(fehler.exception.grund, "ticket_unbekannt")
            self.assertIsNone(tickets.knoten(db, "ticket", kennung))
            self.assertEqual(db.execute("SELECT COUNT(*) FROM tickets").fetchone()[0], 0)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM pausen").fetchone()[0], 0)


class Daten(AnfrageTest):
    def test_kette_ohne_ende_oder_mit_doppelung_ist_ungueltig(self):
        echt = json.loads(tickets.DATEI.read_text(encoding="utf-8"))
        self.assertEqual(echt["anfrage"]["kette"], KETTE)
        datei = tickets.DATEI.parent / "tickets.json"
        for kette in ([], ["neu", "geschlossen"], ["neu", "neu", "geschlossen", "archiviert"], ["neu", "archiviert", "geschlossen"]):
            with self.subTest(kette=kette), mock.patch.object(type(datei), "read_text",
                                                             lambda *a, **k: json.dumps({**echt, "anfrage": {**echt["anfrage"], "kette": kette}})):
                with self.assertRaises(kern.Verweigert) as fehler:
                    tickets.laden()
                self.assertEqual(fehler.exception.grund, "tickets_ungueltig")


if __name__ == "__main__":
    unittest.main()
