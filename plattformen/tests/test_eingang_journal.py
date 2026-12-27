"""S-417 (H-1, G-63 Teil): Der Eingang führt ein Journal der Nachrichten; eine Nachricht ohne Journaleintrag wird verweigert."""
import hashlib
import sqlite3

from hilfe import FirmaTest

import bus
import kern
import takt


class EingangJournal(FirmaTest):
    def journal(self, kennung):
        with kern.lesen() as db:
            return bus.journal_lesen(db, kennung)

    def senden(self, an="a1-po", code="delegate.task.done", vorgang="V-1"):  # S-419: ein Code, für den der Takt weckt
        self.vorgaenge()
        with self.als("a1-autor-1"):
            return self.ok(bus.code_senden(an, code, vorgang))["id"]

    def ohne_journal(self, kennung="N-900", an="a1-po", von="a1-autor-1", vorgang="V-9"):
        """Schreibt eine Nachricht an `bus` vorbei: ohne Journaleintrag, Decke auto, also eine, für die der Takt sonst weckt."""
        with kern.transaktion() as db:
            db.execute("INSERT INTO nachrichten (id, von, an, code, decke, vorgang, frist, fingerprint, status, erstellt) "
                       "VALUES (?, ?, ?, 'info.share', 'auto', ?, '', ?, 'offen', ?)",
                       (kennung, von, an, vorgang, bus._fingerprint(von, an, "info.share", vorgang), kern.jetzt_iso()))
        return kennung

    def geweckt(self, agent):
        return [a["zustand"] for a in takt.faellige_arbeit()[0] if a["art"] == "eingang" and a["agent"] == agent]

    def test_schritt_vermerkt(self):
        with kern.lesen() as db:
            self.assertIn("012_nachrichten_journal", {z["name"] for z in db.execute("SELECT name FROM migrationen")})

    def test_jede_nachricht_hat_einen_eintrag_je_weg(self):
        agent = self.senden()
        with kern.transaktion() as db:
            system = bus.systemnachricht(db, "freigabe", "a1-po", "info.share", "V-2", "Text der Plattform")
            plattform = bus.plattform_senden(db, "takt", "gruender", "info.share", "V-3")
            mitwissen = bus.mitteilung(db, "planung", "a1-po", "info.share", "V-4")
        for kennung, von, an in ((agent, "a1-autor-1", "a1-po"), (system, "freigabe", "a1-po"), (plattform, "takt", "gruender"),
                                 (mitwissen, "planung", "a1-po")):
            with self.subTest(kennung=kennung):
                eintraege = self.journal(kennung)
                self.assertEqual([(e["ereignis"], e["von"], e["an"]) for e in eintraege], [("eingang", von, an)])
        self.assertEqual(self.journal(system)[0]["inhalt_sha256"], hashlib.sha256("Text der Plattform".encode()).hexdigest())
        self.assertEqual(self.journal(agent)[0]["inhalt_sha256"], "")
        with kern.lesen() as db:
            ohne = db.execute(f"SELECT COUNT(*) FROM nachrichten WHERE NOT {bus.MIT_JOURNAL}").fetchone()[0]
        self.assertEqual(ohne, 0)

    def test_freitext_steht_nur_als_pruefsumme_im_journal(self):
        kennung = self.senden()
        with self.als("a1-autor-1"):
            self.ok(bus.inhalt_senden(kennung, "geheimer Freitext"))
        eintraege = self.journal(kennung)
        self.assertEqual([e["ereignis"] for e in eintraege], ["eingang", "inhalt"])
        self.assertEqual(eintraege[1]["inhalt_sha256"], hashlib.sha256("geheimer Freitext".encode()).hexdigest())
        self.assertNotIn("geheimer Freitext", repr(eintraege))

    def test_ohne_journal_wird_nicht_gesendet(self):
        """Schlägt der Journaleintrag fehl, entsteht auch keine Nachricht (eine Transaktion)."""
        with kern.transaktion() as db:
            db.execute("CREATE TRIGGER probe_journal_aus BEFORE INSERT ON nachrichten_journal BEGIN SELECT RAISE(ABORT, 'probe'); END")
        with self.assertRaises(sqlite3.IntegrityError):
            with kern.transaktion() as db:
                bus.systemnachricht(db, "freigabe", "a1-po", "info.share", "V-5")
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM nachrichten").fetchone()[0], 0)

    def test_negativ_eingang_stellt_nachricht_ohne_journal_nicht_zu(self):
        gut = self.senden()
        schlecht = self.ohne_journal()
        with self.als("a1-po"):
            antwort = self.ok(bus.eingang())
        self.assertEqual([n["id"] for n in antwort["nachrichten"]], [gut])
        self.assertEqual(antwort["verweigert"], [{"id": schlecht, "grund": "nachricht_ohne_journal"}])

    def test_ohne_verweigerte_bleibt_die_antwort_wie_bisher(self):
        self.senden()
        with self.als("a1-po"):
            self.assertEqual(set(self.ok(bus.eingang())), {"nachrichten"})

    def test_negativ_erledigen_und_inhalt_verweigert(self):
        schlecht = self.ohne_journal()
        with self.als("a1-po"):
            self.nein(bus.erledigen(schlecht, "delegate.task.done"), "nachricht_ohne_journal")
        with self.als("a1-autor-1"):
            self.nein(bus.inhalt_senden(schlecht, "Text"), "nachricht_ohne_journal")
        with kern.lesen() as db:
            zeile = db.execute("SELECT status, inhalt FROM nachrichten WHERE id = ?", (schlecht,)).fetchone()
        self.assertEqual((zeile["status"], zeile["inhalt"]), ("offen", None))
        self.assertEqual(self.journal(schlecht), [])

    def test_negativ_eingang_des_menschen(self):
        schlecht = self.ohne_journal(an="gruender")
        with self.als(None):
            antwort = self.ok(bus.eingang_mensch("gruender"))
            self.assertEqual(antwort["nachrichten"], [])
            self.assertEqual([v["id"] for v in antwort["verweigert"]], [schlecht])
            self.nein(bus.erledigen_mensch("gruender", schlecht), "nachricht_ohne_journal")

    def test_negativ_eintrag_passt_nicht_zur_nachricht(self):
        """Wird der Empfänger nachträglich geändert, deckt der Eintrag die Nachricht nicht mehr."""
        kennung = self.senden()
        with kern.transaktion() as db:
            db.execute("UPDATE nachrichten SET an = 'a1-teamcoach' WHERE id = ?", (kennung,))
        with self.als("a1-teamcoach"):
            antwort = self.ok(bus.eingang())
            self.assertEqual(antwort["nachrichten"], [])
            self.assertEqual([v["id"] for v in antwort["verweigert"]], [kennung])
            self.nein(bus.erledigen(kennung, "delegate.task.done"), "nachricht_ohne_journal")

    def test_negativ_takt_weckt_nicht_ohne_journal(self):
        self.ohne_journal()
        self.assertEqual(self.geweckt("a1-po"), [])
        gut = self.senden(vorgang="V-6")
        with kern.transaktion() as db:
            db.execute("UPDATE nachrichten SET decke = 'auto' WHERE id = ?", (gut,))
        self.assertEqual(self.geweckt("a1-po"), [gut])

    def test_nachricht_ohne_journal_sperrt_das_erneute_senden_nicht(self):
        self.ohne_journal(vorgang="V-7")
        self.senden(vorgang="V-7")

    def test_journal_nur_anhaengen(self):
        kennung = self.senden()
        for befehl in ("UPDATE nachrichten_journal SET an = 'x' WHERE nachricht = ?", "DELETE FROM nachrichten_journal WHERE nachricht = ?"):
            with self.subTest(befehl=befehl.split()[0]):
                with self.assertRaisesRegex(sqlite3.IntegrityError, "journal_nur_anhaengen"):
                    with kern.transaktion() as db:
                        db.execute(befehl, (kennung,))
        self.assertEqual(len(self.journal(kennung)), 1)

    def test_bestand_wird_nachgetragen_und_bleibt_lesbar(self):
        alt = self.ohne_journal()
        with kern.transaktion() as db:
            db.execute("DELETE FROM migrationen WHERE name = '012_nachrichten_journal'")
        with self.als("a1-po"):
            antwort = self.ok(bus.eingang())
        self.assertEqual([n["id"] for n in antwort["nachrichten"]], [alt])
        self.assertEqual([e["ereignis"] for e in self.journal(alt)], ["bestand"])
        with kern.transaktion() as db:  # zweiter Lauf: kein zweiter Eintrag
            db.execute("DELETE FROM migrationen WHERE name = '012_nachrichten_journal'")
        self.assertEqual(len(self.journal(alt)), 1)
