"""S-732 (D-426, N-6080): Eine Meldung nennt, wer gehandelt hat und auf welcher Grundlage. Unter Dauerauftrag, Vollmacht oder Gruenders Wort im Chat ist das der
Architekt für Gruender; nur wenn der Gründer selbst handelt, bleibt es bei „von Gruender“. Absender und Kette bleiben, wie sie waren."""
import contextvars

from test_architektweg import SITZUNG, WegTest as ArchitektTest
import test_vollmacht_zeilen  # als Modul: Seine Testklassen laufen so nicht ein zweites Mal

import backlog
import cli
import dauerauftrag
import kern
import planung
import takt

DA = "vom Architekten für Gruender, Grundlage Dauerauftrag DA-1"
VOLLMACHT = f"vom Architekten für Gruender, Grundlage Vollmacht (Fassung {test_vollmacht_zeilen.BLOCK['fassung'][:12]})"


def nachrichten(vorgang):
    with kern.lesen() as db:
        return [dict(z) for z in db.execute("SELECT von, an, inhalt FROM nachrichten WHERE vorgang = ? ORDER BY rowid", (vorgang,))]


class Meldungen:
    def meldungstexte(self, vorgang, enthaelt):
        """Die Nachrichten zum Vorgang, deren Text `enthaelt` trägt. Mindestens eine."""
        treffer = [n for n in nachrichten(vorgang) if enthaelt in (n["inhalt"] or "")]
        self.assertTrue(treffer, nachrichten(vorgang))
        return treffer

    def pruefen(self, vorgang, anfang, erwartet):
        """Jede Meldung beginnt wie erwartet; ihr Absender ist weiter `mensch:gruender`."""
        for nachricht in self.meldungstexte(vorgang, anfang):
            self.assertIn(erwartet, nachricht["inhalt"])
            self.assertEqual(nachricht["von"], "mensch:gruender")
            if erwartet.startswith("vom Architekten"):
                self.assertNotIn("von Gruender", nachricht["inhalt"])


class WegDauerauftragUndGruender(Meldungen, ArchitektTest):
    def runden_voll(self):
        with kern.transaktion() as db:
            db.execute("UPDATE eintraege SET runde = ? WHERE id = ?", (takt.MAX_RUNDEN + 1, self.story))

    def fortsetzung(self):
        with kern.lesen() as db:
            return dict(db.execute("SELECT * FROM fortsetzungen ORDER BY rowid DESC LIMIT 1").fetchone())

    def status_ausgabe(self):
        with self.als(None):
            code, text = self.firma("status")
        self.assertEqual(code, 0, text)
        return text

    def test_verwerfen_unter_dauerauftrag_nennt_architekt_und_dauerauftrag(self):
        self.erteilt()
        with self.architekt_sitzung():
            self.entschieden(self.firma("verwerfen", self.story, "--grund", "neu geplant", *self.da()))
        self.pruefen(self.story, "ist verworfen", f"{self.story} ist verworfen, {DA} (VW-1).")
        self.assertIn(f"1 Einträge, {DA}, ", self.status_ausgabe())
        zeile = self.letzter("backlog.verwerfen_mensch")
        self.assertEqual((zeile["agent"], zeile["fuer"]), ("unternehmensarchitekt", "mensch:gruender"))

    def test_verwerfen_durch_den_gruender_bleibt_von_gruender(self):
        with self.als(None):
            self.ok(backlog.verwerfen_mensch("gruender", self.story, "neu geplant"))
        self.pruefen(self.story, "ist verworfen", f"{self.story} ist verworfen, von Gruender (VW-1).")
        self.assertNotIn("Architekt", self.status_ausgabe())
        self.assertEqual(self.letzter("backlog.verwerfen_mensch")["agent"], "mensch:gruender")

    def test_verwerfen_mit_wort_im_chat_nennt_sitzung_ohne_klausel(self):
        with self.architekt_sitzung():
            self.entschieden(self.firma("verwerfen", self.story, "--grund", "neu geplant", *self.chat("Verwirf die Story bitte.")))
        text = self.meldungstexte(self.story, "ist verworfen")[0]["inhalt"]
        self.assertIn(f"vom Architekten für Gruender, Grundlage Gruenders Wort im Chat (Sitzung {SITZUNG}, ", text)
        self.assertNotIn("Verwirf die Story bitte.", text)

    def test_fortsetzen_unter_dauerauftrag_nennt_architekt_und_dauerauftrag(self):
        self.erteilt()
        self.runden_voll()
        with self.architekt_sitzung():
            self.entschieden(self.firma("story", "fortsetzen", self.story, "--grund", "Ursache behoben", *self.da()))
        self.pruefen(self.story, "ist fortgesetzt", f"Story {self.story} ist fortgesetzt, {DA} (FS-1, ")
        self.assertIn(f"(FS-1, Hinweis {DA})", takt._auftrag_ut(self.story, self.fortsetzung()))

    def test_fortsetzen_durch_den_gruender_bleibt_von_gruender(self):
        self.runden_voll()
        with self.als(None):
            self.ok(backlog.fortsetzen_mensch("gruender", self.story, "Ursache behoben"))
        self.pruefen(self.story, "ist fortgesetzt", f"Story {self.story} ist fortgesetzt, von Gruender (FS-1, ")
        self.assertIn("(FS-1, Hinweis von Gruender)", takt._auftrag_ut(self.story, self.fortsetzung()))

    def vormerken(self, verwerfen):
        kern.sperre_nehmen("a1-autor-1", self.story, "L-7")
        verwerfen()
        self.assertIn("VV-1", self.status_ausgabe())
        kern.sperre_loesen("a1-autor-1", self.story)

    def ausfuehren(self):
        def lauf():
            with kern.im_kontext(kern.plattform_kontext("takt")):
                return takt._vormerkungen_ausfuehren(kern.modell())
        return contextvars.copy_context().run(lauf)

    def vormerken_unter_dauerauftrag(self):
        self.erteilt()

        def verwerfen():
            with self.architekt_sitzung():
                self.entschieden(self.firma("verwerfen", self.story, "--grund", "neu geplant", "--nach-lauf", *self.da()))
        self.vormerken(verwerfen)

    def test_vorgemerkt_unter_dauerauftrag_nennt_der_takt_die_grundlage(self):
        self.vormerken_unter_dauerauftrag()
        self.assertEqual(self.ausfuehren()[0]["status"], "ausgefuehrt")
        self.pruefen(self.story, "ist verworfen", f"{self.story} ist verworfen, {DA} (VW-1).")
        self.assertIn(f"1 Einträge, {DA}, ", self.status_ausgabe())

    def test_vorgemerkt_durch_den_gruender_bleibt_von_gruender(self):
        def verwerfen():
            with self.als(None):
                self.ok(backlog.verwerfen_mensch("gruender", self.story, "neu geplant", nach_lauf=True))
        self.vormerken(verwerfen)
        self.assertEqual(self.ausfuehren()[0]["status"], "ausgefuehrt")
        self.pruefen(self.story, "ist verworfen", f"{self.story} ist verworfen, von Gruender (VW-1).")

    def test_abgebrochene_vormerkung_unter_dauerauftrag_nennt_die_grundlage(self):
        self.vormerken_unter_dauerauftrag()
        self.assertIn(f"von a1-autor-1, {DA}, seit ", self.vorgemerkt_zeile())
        with kern.transaktion() as db:
            db.execute("UPDATE eintraege SET status = 'abgenommen' WHERE id = ?", (self.story,))
        self.assertEqual(self.ausfuehren()[0]["status"], "abgebrochen")
        for nachricht in self.meldungstexte(self.story, "Vorgemerktes Verwerfen"):
            self.assertIn(f"von {self.story} ({DA}, seit ", nachricht["inhalt"])
            self.assertEqual(nachricht["von"], "takt")

    def vorgemerkt_zeile(self):
        """Die Zeile von `status` zu den offenen Vormerkungen."""
        return next(z for z in self.status_ausgabe().splitlines() if z.startswith("Verwerfen vorgemerkt"))


class WegVollmacht(Meldungen, test_vollmacht_zeilen.Basis):
    def im_vollmachtweg(self, funktion):
        return self.im_weg("ziel.anlegen", funktion)

    def test_verwerfen_unter_vollmacht_nennt_architekt_und_vollmacht(self):
        ziel = self.ziel_bereit()
        self.gelingt_unter("verwerfen", ziel, "--mensch", "gruender")
        self.pruefen(ziel, "ist verworfen", f"{ziel} ist verworfen, {VOLLMACHT} (VW-1).")

    def test_planung_ohne_einheit_nennt_unter_vollmacht_den_architekten(self):
        def melden():
            with kern.transaktion() as db:
                return planung._nicht_genannte_melden(db, "PL-9", ["A"], ["Z-9"], kern.modell())
        self.assertTrue(self.im_vollmachtweg(melden))
        for nachricht in self.meldungstexte("PL-9", "läuft ohne deine Einheit"):
            self.assertIn(f"Beim Start, ausgeführt {VOLLMACHT}, sind nur A genannt (Ziele: Z-9)", nachricht["inhalt"])
            self.assertNotIn("Gruender hat beim Start", nachricht["inhalt"])

    def test_planung_ohne_einheit_durch_den_gruender_bleibt_bei_gruender(self):
        with self.als(None), kern.transaktion() as db:
            self.assertTrue(planung._nicht_genannte_melden(db, "PL-9", ["A"], ["Z-9"], kern.modell()))
        self.assertIn("Gruender hat beim Start nur A genannt", self.meldungstexte("PL-9", "läuft ohne deine Einheit")[0]["inhalt"])

    def test_impuls_und_abgelehnte_freigabe_nennen_die_grundlage_aus_der_kette(self):
        def schreiben():
            with kern.transaktion() as db:
                kern.nachweis("planung.impuls", {"planung": "PL-9", "id": "IM-9"}, akteur="mensch:gruender", db=db)
            with kern.transaktion() as db:
                kern.nachweis("freigabe.ablehnen", {"id": "A-9"}, akteur="mensch:gruender", db=db)
        with kern.transaktion() as db:  # S-593: Vorgang der Nachricht ist die Freigabe nur, wenn es sie gibt; sonst das Verb
            for kennung in ("A-8", "A-9"):
                db.execute("INSERT INTO freigaben (id, art, gegenstand, was, warum, risiko, rollback, nachweis, von, status, erstellt) "
                           "VALUES (?, 'aktion', '{}', 'w', 'w', 'r', 'r', 'n', 'stabs-agent', 'offen', ?)", (kennung, kern.jetzt_iso()))
        self.im_vollmachtweg(schreiben)
        self.assertEqual(planung._quelle("mensch:gruender", "IM-9"), VOLLMACHT)
        self.assertEqual(planung._quelle("mensch:gruender", "IM-8"), "Gruender")
        self.assertEqual(planung._quelle("mensch:sparring", "IM-9"), "Sparring")
        for kennung, wer in (("A-9", VOLLMACHT), ("A-8", "gruender")):
            with kern.im_kontext(kern.plattform_kontext("takt")), kern.transaktion() as db:
                takt._defer_melden(db, {"id": "V-1", "agent": "stabs-agent", "gegenstand": kennung}, {},
                                   {"anlass": "freigabe", "freigabe": kennung, "entscheidung": "abgelehnt", "mensch": "gruender"})
            self.assertIn(f"Freigabe {kennung} wurde abgelehnt ({wer}).", self.meldungstexte(kennung, "wurde abgelehnt")[0]["inhalt"])
