"""S-635 (Z-39 B-k4, Planprüfung P-7): Ein offener Kriterienantrag an einer Story sperrt ihre Abnahme mit `kriterium_antrag_offen`. Das ist Plattform, kein Linter."""
from hilfe import FirmaTest

import backlog
import freigabe
import kern
import takt


class AntragOffen(FirmaTest):
    def antrag(self, story, messbar="Test grün, auch unter Last"):
        with self.als("a1-po"):
            return self.ok(backlog.kriterium_aendern_beantragen(story, "s1", messbar, "urteil", "Die Last fehlte"))["id"]

    def ablehnen(self, antrag, agent="a1-po"):
        with self.als(agent):
            self.ok(backlog.kriterium_ablehnen(antrag, "Grund"))

    def bis_aussen(self, story):
        self.story_berichtet(story=story)
        with self.als("a1-teamcoach"):
            self.ok(backlog.team_pruefung(story))
        with self.als("qs-pruefer-1"):
            self.ok(backlog.aussen_pruefung(story))

    def abnehmen(self, story):
        with self.als("a1-po"):
            return backlog.abnehmen(story, messungen=self.abnahme_messungen(story))

    def status(self, story):
        with kern.lesen() as db:
            return db.execute("SELECT status FROM eintraege WHERE id = ?", (story,)).fetchone()["status"]

    def test_p7_antrag_offen_sperrt_abnahme(self):
        story = self.story_bereit()
        antrag = self.antrag(story)
        self.bis_aussen(story)
        antwort = self.abnehmen(story)
        self.nein(antwort, "kriterium_antrag_offen")
        self.assertEqual(antwort["daten"]["antraege"], [antrag])
        self.assertNotIn("freigaben", antwort["daten"])
        self.assertEqual(self.status(story), "geprueft_aussen")

    def test_p7_antrag_bei_gruender_sperrt_abnahme_bis_er_ablehnt(self):
        story = self.story_bereit()
        antrag = self.antrag(story, "Ladezeit unter 2 s")
        with self.als("einheit-a-po"):
            kennung = self.ok(backlog.kriterium_zustimmen(antrag))["freigabe"]
        self.bis_aussen(story)
        antwort = self.abnehmen(story)
        self.nein(antwort, "kriterium_antrag_offen")
        self.assertEqual((antwort["daten"]["antraege"], antwort["daten"]["freigaben"]), ([antrag], [kennung]))
        with self.als(None):
            self.ok(freigabe.ablehnen(kennung, "gruender", "bleibt"))
        self.ok(self.abnehmen(story))

    def takt_an(self, story):
        arbeit, uebersprungen = takt.faellige_arbeit()
        return [a for a in arbeit if a["gegenstand"] == story], [u for u in uebersprungen if u["gegenstand"] == story]

    def test_p7_takt_nennt_dem_t_po_den_offenen_antrag(self):
        story = self.story_bereit()
        antrag = self.antrag(story)
        self.bis_aussen(story)
        (arbeit,), _ = self.takt_an(story)
        self.assertEqual((arbeit["art"], arbeit["agent"]), ("abnahme", "a1-po"))
        self.assertIn(antrag, arbeit["auftrag"])
        self.assertTrue(arbeit["zustand"].endswith(f"|antrag|{antrag}"))
        self.ablehnen(antrag)
        (danach,), _ = self.takt_an(story)
        self.assertEqual(danach["art"], "abnahme")
        self.assertNotIn("|antrag|", danach["zustand"])  # anderer Zustand, also neuer Zähler
        self.assertNotIn(antrag, danach["auftrag"])

    def test_p7_takt_weckt_nicht_solange_der_antrag_bei_gruender_liegt(self):
        story = self.story_bereit()
        antrag = self.antrag(story, "Ladezeit unter 2 s")
        with self.als("einheit-a-po"):
            kennung = self.ok(backlog.kriterium_zustimmen(antrag))["freigabe"]
        self.bis_aussen(story)
        arbeit, uebersprungen = self.takt_an(story)
        self.assertEqual(arbeit, [])
        self.assertEqual(uebersprungen, [{"gegenstand": story, "grund": "kriterium_antrag_offen", "antraege": [antrag]}])
        with self.als(None):
            self.ok(freigabe.ablehnen(kennung, "gruender", "bleibt"))
        (arbeit,), _ = self.takt_an(story)
        self.assertEqual((arbeit["art"], arbeit["agent"]), ("abnahme", "a1-po"))

    def test_p7_ohne_offenen_antrag_keine_sperre_negativ(self):
        story = self.story_bereit()
        self.bis_aussen(story)
        self.ok(self.abnehmen(story))
        self.assertEqual(self.status(story), "abgenommen")

    def test_p7_zurueckgezogener_antrag_sperrt_nicht_mehr(self):
        story = self.story_bereit()
        antrag = self.antrag(story)
        self.bis_aussen(story)
        self.nein(self.abnehmen(story), "kriterium_antrag_offen")
        self.ablehnen(antrag)
        self.ok(self.abnehmen(story))

    def test_p7_angenommener_antrag_sperrt_nicht(self):
        story = self.story_bereit()
        antrag = self.antrag(story)
        self.bis_aussen(story)
        with kern.transaktion() as db:  # Wer angenommen hat, ist hier nicht die Frage; die Regel liest nur den Status
            db.execute("UPDATE kriterium_antraege SET status = 'angenommen' WHERE id = ?", (antrag,))
        self.ok(self.abnehmen(story))

    def test_p7_antrag_an_anderer_story_sperrt_nicht(self):
        feature = self.feature_bereit()
        eine, andere = self.story_bereit(feature), self.story_bereit(feature)
        self.antrag(andere)
        self.bis_aussen(eine)
        self.ok(self.abnehmen(eine))
