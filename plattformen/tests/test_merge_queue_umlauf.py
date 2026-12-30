"""S-1723 (OPL-515, D-8133): Die Merge-Queue läuft nicht im Kreis. Den Hauptzweig bekommt und behält nur, wer damit zusammenführen kann. Echte temporäre
git-Repos, injizierte Uhr (`test_merge_queue.QueueTest`). `a` und `c` ändern dieselbe Datei wie der Hauptzweig (nicht einarbeitbar), `b` nicht."""
import subprocess
import unittest
from unittest import mock

import test_merge_queue  # als Modul, damit dessen Testklassen hier nicht noch einmal laufen
from test_prueflauf import PRODUKT

import backlog
import integration
import kern
import mergequeue


class Umlauf(test_merge_queue.QueueTest):
    def platz(self, story):
        with kern.lesen() as db:
            return db.execute("SELECT seit FROM merge_warteschlange WHERE story = ?", (story,)).fetchone()["seit"]

    def einarbeiten(self, story):
        befunde = integration.objekte_vorab([PRODUKT], "takt")
        with kern.transaktion() as db:
            return integration.einarbeiten(db, self.eintrag(story), [], befunde)

    def zurueck_automatisch(self, story):
        with kern.transaktion() as db:
            eintrag = db.execute("SELECT * FROM eintraege WHERE id = ?", (story,)).fetchone()
            integration.zurueckgeben(db, eintrag, "Hauptzweig ist weiter", codes=["hauptzweig"])

    def wieder_berichtet(self, story):
        """Die zurückgegebene Story steht wieder als berichtet in der neuen Runde, so wie `bericht_abgeben` sie einreiht."""
        with kern.transaktion() as db:
            runde = db.execute("SELECT runde FROM eintraege WHERE id = ?", (story,)).fetchone()["runde"]
            db.execute("UPDATE eintraege SET status = 'in_arbeit', bericht_fertig = 1 WHERE id = ?", (story,))
            db.execute("INSERT INTO berichtsstaende (story, runde, produkt, commit_hash, bericht, ts) VALUES (?, ?, ?, 'c', 'R', 't')", (story, runde, PRODUKT))
            mergequeue.einreihen(db, story, runde)
            mergequeue.fortschreiben(db, kern.modell())

    def test_k1_nicht_einarbeitbare_halterin_weicht_und_geht_zurueck(self):
        a, b, _, _ = self.beide_berichtet()
        self.assertEqual(self.halter(), {PRODUKT: a})
        self.main_weiter({"a.txt": "main\n"})
        self.fortschreiben()
        self.assertEqual(self.halter(), {PRODUKT: b})
        self.assertEqual((self.geplant(a), self.geplant(b)), (["einarbeiten"], ["einarbeiten"]))
        self.assertEqual(self.einarbeiten(a)["status"], "zurueck")
        self.fortschreiben()
        self.assertEqual((self.halter(), self.eintrag(a)["status"]), ({PRODUKT: b}, "zurueck"))

    def test_k1_gegenfall_ohne_zusammenfuehrbare_wartende_wie_bisher(self):
        a, b, _, _ = self.beide_berichtet()
        self.main_weiter({"a.txt": "main\n", "b.txt": "main\n"})
        self.fortschreiben()
        self.assertEqual(self.halter(), {PRODUKT: a})
        self.assertEqual((self.geplant(a), self.geplant(b)), (["einarbeiten"], []))

    def test_k1_wer_weicht_wird_nie_an_der_reservierung_vorbei_eingearbeitet(self):
        a, b, baum_a, _ = self.beide_berichtet()
        self.main_weiter({"weiter.txt": "weiter\n"})
        kopf = self.kopf(baum_a)
        self.sql("UPDATE merge_reservierungen SET story = ?", b)
        self.flicken(mock.patch.object(mergequeue, "weicht", return_value=True))
        self.flicken(mock.patch.object(mergequeue, "sperre", return_value={}))
        with self.assertRaises(kern.Verweigert) as fehler:
            self.einarbeiten(a)
        self.assertEqual((fehler.exception.grund, self.kopf(baum_a)), ("hauptzweig_reserviert", kopf))

    def zurueckstellen(self, story):
        self.sql("INSERT INTO verben VALUES ('V-901', 'defer', ?, 'k', 'L-1', 'A', 'g', '{}', 'stab', 'stab', 'offen', ?)", story, kern.jetzt_iso())

    def test_k1_halterin_hinter_der_wartenden_geht_auch_zurueck(self):
        a, b, _, _ = self.beide_berichtet()
        self.main_weiter({"b.txt": "main\n"})
        self.sql("UPDATE merge_reservierungen SET story = ?", b)
        for _ in range(2):  # auch wenn der Takt nach `fortschreiben` neu rechnet und b nichts mehr hält
            self.fortschreiben()
            self.assertEqual((self.halter(), self.geplant(b)), ({PRODUKT: a}, ["einarbeiten"]))
        self.assertEqual(self.einarbeiten(b)["status"], "zurueck")

    def test_k6_zurueckgestellte_fertige_story_reserviert_nicht_und_niemand_weicht_vor_ihr(self):
        a, b, _, _ = self.beide_berichtet()
        seit = self.platz(b)
        self.zurueckstellen(b)
        self.main_weiter({"a.txt": "main\n"})
        self.fortschreiben()
        self.assertEqual((self.halter(), self.geplant(a)), ({PRODUKT: a}, ["einarbeiten"]), "a weicht nicht vor einer zurückgestellten")
        self.sql("UPDATE eintraege SET status = 'abgenommen' WHERE id = ?", a)
        self.fortschreiben()
        self.assertEqual(self.halter(), {})
        self.sql("UPDATE verben SET status = 'erledigt' WHERE id = 'V-901'")
        self.fortschreiben()
        self.assertEqual((self.halter(), self.platz(b)), ({PRODUKT: b}, seit))

    def test_k6_zurueckgestellte_halterin_gibt_den_hauptzweig_frei(self):
        a, b, _, _ = self.beide_berichtet()
        self.zurueckstellen(a)
        self.fortschreiben()
        self.assertEqual(self.halter(), {PRODUKT: b})

    def test_k1_git_ohne_antwort_laesst_die_reihenfolge_wie_sie_ist(self):
        a, b, _, _ = self.beide_berichtet()
        self.main_weiter({"a.txt": "main\n"})
        self.flicken(mock.patch.object(integration, "einarbeitbar", side_effect=subprocess.TimeoutExpired("git", 120)))
        self.fortschreiben()
        self.assertEqual(self.halter(), {PRODUKT: a})

    def test_k2_zurueckgegebene_release_story_weicht_wie_jede_andere(self):
        a, b, _, _ = self.beide_berichtet()
        self.zurueck_automatisch(a)
        self.sql("INSERT INTO release_kennzeichen (eintrag, von, ts) VALUES (?, 'mensch:gruender', ?)", a, kern.jetzt_iso())
        self.fortschreiben()
        self.assertEqual(self.halter(), {PRODUKT: b})

    def test_k2_nicht_gezogene_kurze_reservierung_sperrt_keine_wartende(self):
        a, b, _, _ = self.beide_berichtet()
        self.zurueck_automatisch(a)
        self.fortschreiben()
        self.assertEqual(self.halter(), {PRODUKT: b})

    def test_k2_gegenfall_gezogen_haelt_die_kurze_wie_bisher(self):
        a, b, _, _ = self.beide_berichtet()
        self.zurueck_automatisch(a)
        with self.als("a1-autor-1"):
            self.ok(backlog.ziehen(a))
        self.fortschreiben()
        self.assertEqual(self.halter(), {PRODUKT: a})
        self.spaeter(3600)
        self.fortschreiben()
        self.assertEqual(self.halter(), {PRODUKT: b})

    def test_k2_gegenfall_ohne_wartende_bleibt_die_kurze(self):
        a = self.story_bereit(pruefung="unittest")
        self.berichten(a, {"a.txt": "A\n"})
        self.zurueck_automatisch(a)
        self.fortschreiben()
        self.assertEqual(self.halter(), {PRODUKT: a})

    def test_k3_k6_platz_bleibt_und_keine_neue_reservierung_solange_zurueckgestellt(self):
        a, b, _, _ = self.beide_berichtet()
        seit = self.platz(a)
        self.main_weiter({"a.txt": "main\n"})
        self.fortschreiben()
        self.einarbeiten(a)
        for _ in range(3):
            self.spaeter(60)
            self.fortschreiben()
            self.assertEqual((self.halter(), self.platz(a)), ({PRODUKT: b}, seit))
        c = self.story_bereit(self.eintrag(a)["parent"], pruefung="unittest")
        self.berichten(c, {"c.txt": "C\n"})
        self.spaeter(5)
        self.wieder_berichtet(a)
        self.assertEqual((self.halter(), self.platz(a)), ({PRODUKT: b}, seit), "b wird nicht verdrängt")
        self.sql("UPDATE eintraege SET status = 'abgenommen' WHERE id = ?", b)
        self.fortschreiben()
        self.assertEqual(self.halter(), {PRODUKT: a}, "a kommt vor der später gekommenen c dran")

    def test_k3_gegenfall_andere_rueckgabe_stellt_hinten_an(self):
        a, b, _, _ = self.beide_berichtet()
        seit = self.platz(a)
        with kern.transaktion() as db:
            eintrag = db.execute("SELECT * FROM eintraege WHERE id = ?", (a,)).fetchone()
            integration.zurueckgeben(db, eintrag, "rot", art="prueflauf", codes=["hauptzweig"])
        self.spaeter(5)
        self.wieder_berichtet(a)
        self.assertGreater(self.platz(a), seit)

    def test_k4_folge_s1673_bis_s1199_keine_haelt_ohne_zusammenfuehrung(self):
        """Nachweiskette 27./28.12.: Stories hielten nacheinander den Hauptzweig und verloren ihn ohne Zusammenführung. Hier zwei solche vor einer dritten,
        die zusammenführen kann: Sie hat ihn sofort und behält ihn, bis sie eingearbeitet ist."""
        a, b = self.zwei_stories()
        c = self.story_bereit(self.eintrag(a)["parent"], pruefung="unittest")
        for story, datei, agent in ((a, "a.txt", "a1-autor-1"), (c, "c.txt", "a1-autor-1"), (b, "b.txt", "a1-autor-2")):
            self.berichten(story, {datei: "Story\n"}, agent=agent)
            self.spaeter(5)
        self.main_weiter({"a.txt": "main\n", "c.txt": "main\n"})
        self.fortschreiben()
        for story in (a, c):
            self.assertEqual(self.halter(), {PRODUKT: b})
            self.assertEqual(self.einarbeiten(story)["status"], "zurueck")
            self.fortschreiben()
        self.assertEqual(self.halter(), {PRODUKT: b})
        self.assertEqual(self.einarbeiten(b)["status"], "eingearbeitet")
        self.assertEqual(self.halter(), {PRODUKT: b})


if __name__ == "__main__":
    unittest.main()
