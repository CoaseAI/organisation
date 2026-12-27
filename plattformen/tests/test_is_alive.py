"""S-403 (G-59): Is-alive leitet je Story aus lebt, bewegt sich und erwartet die Zustände laeuft, wartet, haengt und steht ab. Je Zustand eine eingebaute Lage:
echte Zeilen in der Datenbank, eine `prozess.json` mit dem Prozess des Tests und ein echter Satz im Detailprotokoll."""
import os
from datetime import timedelta
from unittest import mock

from hilfe import FirmaTest

import bus
import detail
import is_alive
import kern
import launcher
import rahmen
import takt
import uebergaenge


def vor(minuten):
    return (kern.jetzt() - timedelta(minutes=minuten)).isoformat(timespec="seconds")


class IsAlive(FirmaTest):
    def story(self, status="in_arbeit", alt=60, kennung="S-1", bericht_fertig=0):
        with kern.transaktion() as db:
            db.execute("INSERT INTO eintraege (id, ebene, fuer_wen, was, wozu, konsequenz, qualitaet, status, ersteller, erstellt, geaendert, bericht_fertig) "
                       "VALUES (?, 'story', 'f', 'w', 'z', 'k', 'q', ?, 'a1-po', ?, ?, ?)", (kennung, status, vor(alt), vor(alt), bericht_fertig))
        return kennung

    def lauf(self, story="S-1", alt=60, lebend=True, run="run-alive"):
        """Eine `prozess.json` wie vom Launcher. `lebend=False`: dieselbe PID mit anderer Startzeit, also verwaist."""
        start, genau = launcher.startzeit(os.getpid())
        if not lebend:
            start, genau = "Thu Jan  1 00:00:00 1970", "bsd:1.0"
        kern.json_schreiben(kern.laufzeit() / "laeufe" / run / "prozess.json",
                            {"run": run, "story": story, "start": vor(alt), "launcher_pid": os.getpid(), "launcher_start": start, "launcher_start_genau": genau})
        return run

    def werkzeugaufruf(self, run="run-alive"):
        detail.satz_schreiben("Read", "pre", "ok", kontext={"agent": "a1-autor-1", "lauf": run})

    def aussenschritt(self, alt, story="S-1"):
        with kern.transaktion() as db:
            db.execute("INSERT INTO aussenschritte (id, art, bezug, zweck, erwartet, bediener, paket, paket_dateien, paket_sha256, status, von, erstellt) "
                       "VALUES ('AS-1', 'werkzeug', ?, 'z', 'e', 'gruender', '', '[]', '', 'anfrage', 'a1-po', ?)", (story, vor(alt)))

    def pruefen(self, kennung="S-1", spaeter=0, daten=None):
        with kern.lesen() as db:
            story = db.execute("SELECT * FROM eintraege WHERE id = ?", (kennung,)).fetchone()
            return is_alive.pruefen(db, story, jetzt=kern.jetzt() + timedelta(minutes=spaeter), daten=daten)

    # --- je Zustand eine Lage --------------------------------------------------

    def test_laeuft_prozess_lebt_und_werkzeugaufruf_ist_frisch(self):
        self.story("gezogen")
        self.lauf()
        self.werkzeugaufruf()
        befund = self.pruefen()
        self.assertEqual((befund["zustand"], befund["lebt"], befund["bewegt"]), ("laeuft", True, True))
        self.assertEqual(befund["laeufe"], ["run-alive"])
        self.assertEqual(befund["erwartet"], {"ereignis": "bericht_abgeben", "akteur": "T-UT"})
        self.assertIsNone(befund["begruendung"])

    def test_wartet_mit_begruendung_als_daten(self):
        self.story()
        self.aussenschritt(alt=30)
        befund = self.pruefen()
        self.assertEqual((befund["zustand"], befund["lebt"], befund["bewegt"]), ("wartet", False, False))
        grund = befund["begruendung"]
        self.assertEqual((grund["grund"], grund["auf"], grund["frist_min"]), ("aussenschritt", "AS-1", 700))

    def test_haengt_prozess_lebt_ohne_bewegung(self):
        self.story()
        self.lauf()
        befund = self.pruefen()
        self.assertEqual((befund["zustand"], befund["lebt"], befund["bewegt"]), ("haengt", True, False))
        self.assertIsNone(befund["begruendung"])

    def test_steht_ohne_prozess_und_ohne_begruendung(self):
        self.story("geprueft_team")
        befund = self.pruefen()
        self.assertEqual((befund["zustand"], befund["lebt"], befund["bewegt"]), ("steht", False, False))
        self.assertEqual(befund["erwartet"], {"ereignis": "aussen_pruefung", "akteur": "Prüfzelle"})
        self.assertEqual([a["grund"] for a in befund["abgelaufen"]], ["uebergabe"])

    # --- S-1318 (OPL-331): zurueckgestellt, Kriterium k1 (b) und (e) -------------

    def defer(self, story="S-1"):
        with kern.transaktion() as db:
            db.execute("INSERT INTO verben (id, ts, verb, agent, instanz, lauf, gegenstand, einheit, kette, grund, daten, status) "
                       "VALUES ('V-1', ?, 'defer', 'stabs-agent', '', '', ?, '', 'K-1', 'warten', '{}', 'offen')", (vor(1), story))

    def test_offenes_defer_ist_wartegrund_zurueckgestellt_ohne_frist(self):
        self.assertEqual(is_alive.laden()["gruende"]["zurueckgestellt"], {"frist_min": None, "fakt": True})
        self.story("geprueft_team", alt=10000)
        self.assertEqual(self.pruefen()["zustand"], "steht")
        self.defer()
        befund = self.pruefen(spaeter=10000)
        self.assertEqual((befund["zustand"], befund["begruendung"]["grund"], befund["begruendung"]["frist_min"]), ("wartet", "zurueckgestellt", None))

    def test_is_alive_folgt_der_gemeinsamen_funktion(self):
        self.story("geprueft_team")
        with mock.patch.object(rahmen, "zurueckgestellt", return_value={"S-1"}):
            self.assertEqual(self.pruefen()["begruendung"]["grund"], "zurueckgestellt")
            with kern.lesen() as db:
                self.assertEqual(takt._zurueckgestellt(db), {"S-1"})
        self.defer()
        with mock.patch.object(rahmen, "zurueckgestellt", return_value=set()):
            self.assertEqual(self.pruefen()["zustand"], "steht")

    # --- Begründungen und Fristen ----------------------------------------------

    def test_uebergabe_ist_nur_bis_zur_frist_begruendet(self):
        self.story("geprueft_team", alt=1)
        self.assertEqual(self.pruefen()["begruendung"]["grund"], "uebergabe")
        self.assertEqual(self.pruefen(spaeter=15)["zustand"], "steht")

    def test_abgelaufener_aussenschritt_rechtfertigt_kein_warten(self):
        self.story(alt=900)
        self.aussenschritt(alt=800)
        befund = self.pruefen()
        self.assertEqual(befund["zustand"], "steht")
        self.assertIn("aussenschritt", [a["grund"] for a in befund["abgelaufen"]])

    def test_ohne_planung_wartet_auf_den_fakt_ohne_frist(self):
        self.story("bereit", alt=10000)
        befund = self.pruefen()
        self.assertEqual((befund["zustand"], befund["begruendung"]["grund"], befund["begruendung"]["frist_min"]), ("wartet", "ohne_planung", None))

    def test_negativ_grund_ohne_datenzeile_rechtfertigt_kein_warten(self):
        self.story()
        self.aussenschritt(alt=30)
        daten = is_alive.laden()
        del daten["gruende"]["aussenschritt"]
        self.assertEqual(self.pruefen(daten=daten)["zustand"], "steht")

    def test_lebender_prozess_wartet_nicht_durch_uebergabe(self):
        self.story(alt=60)
        self.lauf(alt=60)
        self.assertEqual(self.pruefen()["zustand"], "haengt")

    # --- Signale ---------------------------------------------------------------

    def test_negativ_verwaiste_prozessdatei_lebt_nicht(self):
        self.story()
        self.lauf(lebend=False)
        befund = self.pruefen()
        self.assertEqual((befund["lebt"], befund["zustand"]), (False, "steht"))

    def test_negativ_lauf_einer_anderen_story_zaehlt_nicht(self):
        self.story()
        self.lauf(story="S-2")
        self.assertFalse(self.pruefen()["lebt"])

    def test_negativ_weckruf_der_plattform_ist_keine_bewegung(self):
        self.story()
        with kern.transaktion() as db:
            bus.systemnachricht(db, "plattform", "a1-po", "info.share", "S-1")
        self.assertFalse(self.pruefen()["bewegt"])

    def test_schwelle_steht_als_daten(self):
        self.story()
        self.lauf(alt=60)
        daten = is_alive.laden()
        daten["schwellen"]["stillstand_min"] = 120
        self.assertEqual(self.pruefen(daten=daten)["zustand"], "laeuft")

    # --- Übergangstabelle ------------------------------------------------------

    def test_erwartet_deckt_jeden_offenen_zustand_der_uebergangstabelle(self):
        daten = is_alive.laden()
        offen = set(uebergaenge.zustaende("story")) - set(uebergaenge.laden()["story"]["ende"]) - set(daten["nicht_geprueft"])
        self.assertEqual(set(daten["erwartet"]), offen)
        for status in sorted(offen):
            for berichtet in (0, 1):
                with self.subTest(status=status, berichtet=berichtet):
                    self.assertTrue(is_alive.erwartet({"status": status, "bericht_fertig": berichtet}, daten)["akteur"])

    def test_nach_fertigem_bericht_ist_der_am_dran(self):
        self.story(bericht_fertig=1)
        self.assertEqual(self.pruefen()["erwartet"], {"ereignis": "team_pruefung", "akteur": "T-AM"})

    def test_negativ_ereignis_ausserhalb_der_tabelle_wird_verweigert(self):
        daten = is_alive.laden()
        daten["erwartet"]["bereit"] = {"ereignis": "abnehmen", "akteur": "T-PO"}
        with self.assertRaises(kern.Verweigert) as r:
            is_alive.erwartet({"status": "bereit", "bericht_fertig": 0}, daten)
        self.assertEqual(r.exception.grund, "uebergang_nicht_erlaubt")

    def test_pruefen_alle_nennt_nur_offene_stories(self):
        for kennung, status in (("S-1", "geprueft_team"), ("S-2", "abgenommen"), ("S-3", "entwurf"), ("S-4", "verworfen")):
            self.story(status, kennung=kennung)
        with kern.lesen() as db:
            self.assertEqual([(e["story"], e["zustand"]) for e in is_alive.pruefen_alle(db)], [("S-1", "steht")])
