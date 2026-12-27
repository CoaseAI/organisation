"""VZ-2 (S-374): Jede Entscheidung über eine Freigabe speichert ihren Weg."""
from hilfe import FirmaTest

import backlog
import freigabe
import freigabe_wege
import kern

TEXTE = dict(was="Was", warum="Warum", risiko="R1", rollback="Zurück", nachweis="Beleg")
ARCHITEKT_CHAT = {"agent": "unternehmensarchitekt", "art_akteur": "agent", "fuer": "mensch:gruender", "herkunft": "chat", "beleg": "umgebung", "prozess": "cli",
                  "lauf": "", "sitzung": "", "mensch": "", "auftrag": {"art": "chat"}, "architekt_weg": "x"}


class FreigabeWeg(FirmaTest):
    def _antrag(self, **zusatz):
        with self.als("stabs-agent"):
            return self.ok(freigabe.freigabe_anfragen("aktion", **{**TEXTE, **zusatz}))["id"]

    def _weg(self, kennung):
        with kern.lesen() as db:
            return db.execute("SELECT weg FROM freigaben WHERE id = ?", (kennung,)).fetchone()["weg"]

    def test_spalte_additiv_und_leer_bis_entschieden(self):
        with kern.lesen() as db:
            spalten = {z["name"] for z in db.execute("PRAGMA table_info(freigaben)")}
        self.assertIn("weg", spalten)
        kennung = self._antrag()
        self.assertEqual(self._weg(kennung), "")

    def _bestands_db(self):
        """F-122 M1: Bestands-DB, in der 001 bis 005 vermerkt sind und `freigaben.weg` fehlt."""
        with kern.transaktion() as db:
            db.execute("ALTER TABLE freigaben DROP COLUMN weg")
            db.execute("DELETE FROM migrationen WHERE name >= '006'")
            fertig = {z["name"] for z in db.execute("SELECT name FROM migrationen")}
        self.assertEqual(fertig, {"001_tabellen", "002_spalten", "003_zielbudgets_umziehen", "004_stufe_nachtragen", "005_abdeckung_uebergang"})

    def test_migration_006_legt_weg_in_bestands_db_an(self):
        erteilt, abgelehnt = self._antrag(was="Bestand 1"), self._antrag(was="Bestand 2")
        self._bestands_db()
        with kern.lesen() as db:
            self.assertIn("weg", {z["name"] for z in db.execute("PRAGMA table_info(freigaben)")})
            self.assertIn("006_freigaben_weg", {z["name"] for z in db.execute("SELECT name FROM migrationen")})
        with self.als(None):
            self.ok(freigabe.erteilen(erteilt, "gruender"))
            self.ok(freigabe.ablehnen(abgelehnt, "gruender", "nein"))
        self.assertEqual((self._weg(erteilt), self._weg(abgelehnt)), ("terminal", "terminal"))

    def test_migration_006_idempotent_bei_vorhandener_spalte(self):
        with kern.transaktion() as db:
            db.execute("DELETE FROM migrationen WHERE name = '006_freigaben_weg'")
            kern._migrieren(db)  # Spalte existiert schon: kein Fehler
            self.assertEqual([z["name"] for z in db.execute("PRAGMA table_info(freigaben)")].count("weg"), 1)

    def test_erteilen_terminal(self):
        kennung = self._antrag()
        with self.als(None):
            self.ok(freigabe.erteilen(kennung, "gruender"))
        self.assertEqual(self._weg(kennung), "terminal")

    def test_ablehnen_terminal(self):
        kennung = self._antrag(was="Anderes")
        with self.als(None):
            self.ok(freigabe.ablehnen(kennung, "gruender", "nein"))
        self.assertEqual(self._weg(kennung), "terminal")

    def test_erteilen_chat_und_dauerauftrag(self):
        for art, erwartet in (("chat", "chat"), ("dauerauftrag", "dauerauftrag")):
            self.assertEqual(self._wegfunktion({**ARCHITEKT_CHAT, "auftrag": {"art": art}}), erwartet)
        kennung = self._antrag(was="Per Chat")
        with kern.im_kontext(ARCHITEKT_CHAT):
            self.ok(freigabe.erteilen(kennung, "gruender"))
        self.assertEqual(self._weg(kennung), "chat")

    def test_stab_sitzung(self):
        k = kern.plattform_kontext("cli", herkunft="sitzung:S-1")
        self.assertEqual(self._wegfunktion(k), "stab_sitzung")

    def _wegfunktion(self, kontext):
        with kern.im_kontext(kontext):
            return kern.entscheidungsweg()

    def test_verwerfen_setzt_weg(self):
        kennung, story = self._antrag(was="Mit Antrag"), self.story_entwurf()
        with kern.transaktion() as db:
            db.execute("INSERT INTO kriterium_antraege (id, eintrag, schluessel, version_alt, messbar, pruefart, grund, art, von, freigabe, status, ts) "
                       "VALUES ('KA-T', ?, 'k1', 1, 'm', 'urteil', 'g', 'ersetzen', 'x', ?, 'offen', ?)", (story, kennung, kern.jetzt_iso()))
            with self.als(None):
                _antraege, freigaben = backlog._antraege_bei_verwerfen(db, [story], "mensch:gruender", "VW-1")
        self.assertEqual(freigaben, [kennung])
        self.assertEqual(self._weg(kennung), "terminal")

    def test_lese_skript(self):
        a, b = self._antrag(was="A"), self._antrag(was="B")
        with self.als(None):
            self.ok(freigabe.erteilen(a, "gruender"))
            self.ok(freigabe.ablehnen(b, "gruender", "nein"))
        with kern.lesen() as db:
            ergebnis = freigabe_wege.auswerten(db)
        self.assertEqual(ergebnis["aktion"]["anzahl"], 2)
        self.assertEqual(ergebnis["aktion"]["wege"], {"terminal": 2})
        self.assertIsNotNone(ergebnis["aktion"]["wartezeit_mittel_s"])
