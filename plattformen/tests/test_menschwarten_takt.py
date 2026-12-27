"""S-694 (Z-38 A-k6, C-09): Der Takt führt die Warteschlange „wartet auf Mensch“; jeder offene Eintrag nennt sein Alter. Was nicht auf einen Menschen wartet,
steht nicht darin. Die Zeilen entstehen direkt in der Testdatenbank, der Status wartet_mensch hat keinen Schreibweg."""
import json
from datetime import timedelta
from unittest import mock

from hilfe import FirmaTest
from test_go import GoTest

import kern
import menschwarten
import takt


def vor(minuten):
    return (kern.jetzt() - timedelta(minutes=minuten)).isoformat(timespec="seconds")


class Grundlage(FirmaTest):
    def sql(self, text, werte):
        with kern.transaktion() as db:
            db.execute(text, werte)

    def eintrag(self, kennung, status="in_arbeit", ebene="story", alt=0):
        self.sql("INSERT INTO eintraege (id, ebene, fuer_wen, was, wozu, konsequenz, qualitaet, status, team, ersteller, erstellt, geaendert) "
                 "VALUES (?, ?, 'f', 'w', 'z', 'k', 'q', ?, 'A1', 'a1-po', ?, ?)", (kennung, ebene, status, vor(alt), vor(alt)))

    def aussenschritt(self, kennung="AS-1", bezug="S-1", alt=0, status="anfrage", von="a1-po", bediener="gruender", art="probe"):
        self.sql("INSERT INTO aussenschritte (id, art, bezug, zweck, erwartet, bediener, paket, paket_dateien, paket_sha256, status, von, erstellt) "
                 "VALUES (?, ?, ?, 'z', 'e', ?, '', '[]', '', ?, ?, ?)", (kennung, art, bezug, bediener, status, von, vor(alt)))

    def freigabe(self, kennung="A-1", gegenstand=None, alt=0, status="offen"):
        self.sql("INSERT INTO freigaben (id, art, gegenstand, was, warum, risiko, rollback, nachweis, von, status, erstellt) "
                 "VALUES (?, 'aktion', ?, 'w', 'w', 'r', 'r', 'n', 'a1-po', ?, ?)", (kennung, json.dumps(gegenstand or {}), status, vor(alt)))

    def termin(self, kennung="T-1", teilnehmer=("a1-po", "gruender"), alt=0, status="angefragt"):
        self.sql("INSERT INTO termine (id, thema, story, runden, teilnehmer, zeitpunkt, verschiebungen, status, von, erstellt) "
                 "VALUES (?, 't', 'S-1', 6, ?, ?, 0, ?, 'a1-po', ?)", (kennung, json.dumps(list(teilnehmer)), vor(alt), status, vor(alt)))

    def schlange(self):
        return [(e["art"], e["kennung"], e["an"], e["alter_min"]) for e in takt.warteschlange_mensch()]


class Warteschlange(Grundlage):
    def test_jede_quelle_mit_alter_die_aeltesten_zuerst(self):
        self.eintrag("S-1")
        self.eintrag("S-2", menschwarten.STATUS, alt=40)
        self.aussenschritt(alt=10)
        self.freigabe(gegenstand={"planung": "PL-1"}, alt=30)
        self.termin(alt=20)
        self.assertEqual(self.schlange(), [("story", "S-2", "gruender", 40), ("freigabe", "A-1", "gruender", 30), ("termin", "T-1", "gruender", 20),
                                           ("aussenschritt", "AS-1", "gruender", 10)])

    def test_jeder_eintrag_hat_alle_felder(self):
        self.eintrag("S-1")
        self.eintrag("S-2", menschwarten.STATUS)
        self.aussenschritt()
        self.freigabe(gegenstand={"planung": "PL-1"})
        self.termin()
        for e in takt.warteschlange_mensch():
            self.assertEqual(set(e), {"art", "kennung", "bezug", "an", "seit", "alter_min", "frist_min", "grund"})
        self.assertEqual({e["kennung"]: (e["bezug"], e["grund"], e["frist_min"]) for e in takt.warteschlange_mensch()},
                         {"AS-1": ("S-1", "wartet auf Außenschritt", 1440), "A-1": ("PL-1", "wartet auf Freigabe", 700),
                          "T-1": ("S-1", "wartet auf Termin", 60), "S-2": ("S-2", "wartet auf Mensch", 1440)})  # S-734: Frist aus uebergaenge.json (Annahme)

    def test_alter_waechst_mit_der_uhr(self):
        self.eintrag("S-1")
        self.aussenschritt(alt=5)
        spaeter = kern.jetzt() + timedelta(minutes=55)
        with mock.patch.object(kern, "jetzt", return_value=spaeter):
            self.assertEqual(self.schlange(), [("aussenschritt", "AS-1", "gruender", 60)])

    def test_unlesbare_zeit_steht_vorn_ohne_alter(self):
        self.eintrag("S-1")
        self.aussenschritt(alt=100)
        self.freigabe()
        self.sql("UPDATE freigaben SET erstellt = 'kaputt' WHERE id = ?", ("A-1",))
        self.assertEqual(self.schlange(), [("freigabe", "A-1", "gruender", None), ("aussenschritt", "AS-1", "gruender", 100)])

    def test_der_takt_fuehrt_sie_in_jedem_durchgang(self):
        self.aussenschritt(bezug="Z-1", alt=30)
        daten = self.ok(takt.einmal(max_parallel=1))
        self.assertEqual([(e["kennung"], e["alter_min"]) for e in daten["wartet_auf_mensch"]], [("AS-1", 30)])
        self.assertIn(", wartet auf Mensch 1: AS-1 30 min", takt._zeile({"status": "DECIDED", "daten": daten}))
        self.sql("UPDATE aussenschritte SET status = 'abgeschlossen' WHERE id = ?", ("AS-1",))
        self.assertNotIn("wartet_auf_mensch", self.ok(takt.einmal(max_parallel=1)), "erledigt, im nächsten Durchgang weg")


class Negativ(Grundlage):
    def test_was_nicht_auf_einen_menschen_wartet_steht_nicht_darin(self):
        self.eintrag("S-1")
        self.eintrag("S-2", "bereit")
        self.eintrag("S-3", "geprueft_team")
        self.eintrag("S-4", "onhold")
        self.aussenschritt("AS-1", status="abgeschlossen")
        self.aussenschritt("AS-2", status="abgelehnt")
        self.freigabe("A-1", status="erteilt")
        self.freigabe("A-2", status="abgelehnt")
        self.termin("T-1", teilnehmer=("a1-po", "a1-autor-1"))
        self.termin("T-2", status="beendet")
        self.termin("T-3", alt=-60)  # erst in einer Stunde
        self.assertEqual(self.schlange(), [])

    def test_verworfener_bezug_wartet_nicht(self):
        self.eintrag("S-1", "verworfen")
        self.aussenschritt()
        self.assertEqual(self.schlange(), [])

    def test_messung_der_plattform_erst_ab_messbar(self):
        self.eintrag("F-1", "bereit", "feature")
        self.eintrag("S-1")
        self.sql("UPDATE eintraege SET parent = 'F-1' WHERE id = ?", ("S-1",))
        self.aussenschritt(bezug="F-1", von="planung", art="messung", alt=500)
        self.assertEqual(self.schlange(), [], "der Stand ist unfertig, es gibt nichts zu messen")
        self.sql("UPDATE eintraege SET status = 'abgenommen' WHERE id = ?", ("S-1",))
        self.assertEqual(self.schlange(), [("aussenschritt", "AS-1", "gruender", 0)])
        self.sql("INSERT INTO takt_versuche (schluessel, zustand, anzahl, gemeldet) VALUES ('aussen_messbar:AS-1', ?, 0, 0)", (vor(15),))
        self.assertEqual(self.schlange(), [("aussenschritt", "AS-1", "gruender", 15)])

    def test_kaputter_gegenstand_haelt_den_takt_nicht_an(self):
        self.freigabe(alt=3)
        self.sql("UPDATE freigaben SET gegenstand = 'kein json' WHERE id = ?", ("A-1",))
        self.assertEqual([(e["kennung"], e["bezug"]) for e in takt.warteschlange_mensch()], [("A-1", "")])

    def test_lesen_schreibt_nichts(self):
        self.eintrag("S-1")
        self.aussenschritt()

        def stand():
            with kern.lesen() as db:
                return len(self.kette()), db.execute("SELECT COUNT(*) FROM takt_versuche").fetchone()[0], db.execute("SELECT COUNT(*) FROM nachrichten").fetchone()[0]

        vorher = stand()
        takt.warteschlange_mensch()
        self.assertEqual(stand(), vorher)

    def test_ohne_eintrag_keine_angabe_in_der_zeile(self):
        self.assertEqual(self.schlange(), [])
        self.assertNotIn("wartet auf Mensch", takt._zeile({"status": "DECIDED", "daten": {"gestartet": [], "uebersprungen": []}}))


class GoVorab(GoTest):
    """Unter einem Go vorab wartet der go-Schritt auf den Stab, also einen Agenten; ohne es, nach einem Einwand oder mit geändertem Paket auf Gruender."""

    def kennungen(self):
        return [e["kennung"] for e in takt.warteschlange_mensch() if e["art"] == "aussenschritt"]

    def test_negativ_wartet_auf_die_pruefung_des_stabs(self):
        kennung = self.ok(self.go_anlegen())["id"]
        self.assertEqual(self.kennungen(), [kennung], "ohne Go vorab gibt Gruender das Go")
        self.ok(self.go_vorab())
        self.assertEqual(self.kennungen(), [])

    def test_nach_dem_einwand_wartet_er_auf_gruender(self):
        self.ok(self.go_vorab())
        kennung = self.ok(self.go_anlegen())["id"]
        self.ok(self.vermerk(kennung, ergebnis="einwand", notiz="Beleg fehlt"))
        self.assertEqual(self.kennungen(), [kennung])

    def test_mit_geaendertem_paket_wartet_er_auf_gruender(self):
        self.ok(self.go_vorab())
        kennung = self.ok(self.go_anlegen())["id"]
        self.go_paket("<h1>Anders</h1>\n")
        self.assertEqual(self.kennungen(), [kennung])
