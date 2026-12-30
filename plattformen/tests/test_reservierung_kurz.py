"""S-1397 (k1, ADR 161): Nach einer automatischen Rückgabe der Art hauptzweig behält die Story ihre Reservierung höchstens 60 Minuten, höchstens einmal
hintereinander. Echte temporäre git-Repos, injizierte Uhr (`test_merge_queue.QueueTest`)."""
import copy
import re
import unittest
from pathlib import Path
from unittest import mock

import test_merge_queue  # als Modul, damit dessen Testklassen hier nicht noch einmal laufen
from test_prueflauf import PRODUKT

import backlog
import integration
import kern
import mergequeue

WURZEL = Path(__file__).resolve().parents[2]


class Kurz(test_merge_queue.QueueTest):
    def automatisch(self, story, art="hauptzweig", codes=("hauptzweig",), ziehen=False):
        with kern.transaktion() as db:
            eintrag = db.execute("SELECT * FROM eintraege WHERE id = ?", (story,)).fetchone()
            integration.zurueckgeben(db, eintrag, "Hauptzweig ist weiter", art=art, codes=list(codes))
        if ziehen:  # S-1723: Sperrt die kurze Reservierung eine Wartende, gilt sie nur für eine gezogene Story
            with self.als("a1-autor-1"):
                self.ok(backlog.ziehen(story))
        self.fortschreiben()

    def kurze(self, story):
        """Ob `kurz_halten` der Story für ihre heutige Runde eine kurze Reservierung gegeben hat."""
        with kern.lesen() as db:
            return db.execute("SELECT 1 FROM merge_kurz k JOIN eintraege e ON e.id = k.story AND e.runde = k.runde WHERE k.story = ?", (story,)).fetchone() is not None

    def zurueck(self):
        """a hält die Reservierung, b wartet, a geht automatisch wegen des Hauptzweigs zurück und wird gezogen (S-1723)."""
        a, b, _, _ = self.beide_berichtet()
        self.assertEqual(self.halter(), {PRODUKT: a})
        self.automatisch(a, ziehen=True)
        return a, b

    def wieder_berichtet(self, story):
        """Die zurückgegebene Story steht wieder als berichtet in der neuen Runde, so wie `bericht_abgeben` sie einreiht."""
        with kern.transaktion() as db:
            runde = db.execute("SELECT runde FROM eintraege WHERE id = ?", (story,)).fetchone()["runde"]
            db.execute("UPDATE eintraege SET status = 'in_arbeit', bericht_fertig = 1 WHERE id = ?", (story,))
            db.execute("INSERT INTO berichtsstaende (story, runde, produkt, commit_hash, bericht, ts) VALUES (?, ?, ?, 'c', 'R', 't')", (story, runde, PRODUKT))
            mergequeue.einreihen(db, story, runde)
            mergequeue.fortschreiben(db, kern.modell())

    def test_a_reservierung_bleibt_und_die_naechste_kommt_nach_ablauf_sofort(self):
        a, b = self.zurueck()
        self.assertTrue(self.kurze(a))
        self.assertEqual((self.halter(), self.eintrag(a)["status"]), ({PRODUKT: a}, "gezogen"))
        with kern.lesen() as db:
            self.assertEqual(mergequeue.sperre(db, kern.modell(), b, [PRODUKT]), {PRODUKT: a})
        self.spaeter(3599)
        self.fortschreiben()
        self.assertEqual(self.halter(), {PRODUKT: a})
        self.spaeter(1)
        self.fortschreiben()
        self.assertEqual(self.halter(), {PRODUKT: b})

    def test_a_wert_steht_im_modell_neben_der_frist_und_ist_gedeckelt(self):
        text = (WURZEL / "model" / "platforms.yaml").read_text(encoding="utf-8")
        block = text.split("\nmerge_queue:\n", 1)[1]
        self.assertRegex(block, re.compile(r"^  reservierung_frist_s: \d+\n(  #.*\n)*  reservierung_kurz_s: 3600$", re.M))
        m = copy.deepcopy(kern.modell())
        m["platforms"]["merge_queue"]["reservierung_kurz_s"] = 7200
        self.assertEqual(mergequeue.kurz_frist_s(m), 3600)
        del m["platforms"]["merge_queue"]["reservierung_kurz_s"]
        self.assertIsNone(mergequeue.kurz_frist_s(m))

    def test_a_mit_dem_fertigen_bericht_wird_daraus_die_gewoehnliche_reservierung(self):
        a, _ = self.zurueck()
        self.spaeter(1200)
        self.wieder_berichtet(a)
        self.spaeter(3600)
        self.fortschreiben()
        self.assertEqual(self.halter(), {PRODUKT: a})

    def keine_kurze(self, art, codes):
        a, b, _, _ = self.beide_berichtet()
        self.automatisch(a, art, codes)
        self.assertFalse(self.kurze(a), "b hielte seit S-1723 auch trotz kurzer Reservierung")
        self.assertEqual(self.halter(), {PRODUKT: b})

    def test_b_negativ_andere_automatische_rueckgabe_haelt_nichts(self):
        self.keine_kurze("prueflauf", ("hauptzweig",))

    def test_b_negativ_rueckgabe_wegen_unechter_objekte_haelt_nichts(self):
        self.keine_kurze("hauptzweig", (integration.GRUND_OBJEKTE,))

    def test_b_negativ_rueckgabe_hauptzweig_von_hand_haelt_nichts(self):
        story = self.story_bereit()
        fence, _ = self.gezogen_mit_commit(story)
        self.sql("INSERT INTO merge_reservierungen (produkt, story, runde, bis, ts) VALUES (?, ?, 1, ?, ?)",
                 PRODUKT, story, "2999-01-01T00:00:00+00:00", kern.jetzt_iso())
        with self.als("a1-autor-1"):
            self.ok(backlog.zurueckgeben(story, "Hauptzweig", art="hauptzweig", ursache="bau"))
        self.fortschreiben()
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM merge_kurz").fetchone()[0], 0)
        self.assertEqual(self.halter(), {})

    def test_c_endet_bei_rotem_messlauf(self):
        a, b = self.zurueck()
        self.messlauf_legen(a, "c", "rot")
        self.fortschreiben()
        self.assertEqual(self.halter(), {PRODUKT: b})

    def test_c_endet_bei_jeder_anderen_rueckgabe(self):
        a, b = self.zurueck()
        self.automatisch(a, "prueflauf", ("hauptzweig",))
        self.assertEqual(self.halter(), {PRODUKT: b})

    def test_c_endet_bei_offenem_aussenschritt_an_einen_menschen(self):
        a, b = self.zurueck()
        self.flicken(mock.patch.object(mergequeue, "_menschen_warten", return_value=({a: ["AS-1"]}, "")))
        self.fortschreiben()
        self.assertEqual(self.halter(), {PRODUKT: b})

    def test_c_endet_bei_zurueckstellung(self):
        a, b = self.zurueck()
        import rahmen
        self.flicken(mock.patch.object(rahmen, "zurueckgestellt", return_value={a}))
        self.fortschreiben()
        self.assertEqual(self.halter(), {PRODUKT: b})

    def test_d_zweite_rueckgabe_hintereinander_haelt_nichts(self):
        a, b = self.zurueck()
        self.wieder_berichtet(a)
        self.assertEqual(self.halter(), {PRODUKT: a})
        self.automatisch(a)
        self.assertFalse(self.kurze(a), "b hielte seit S-1723 auch trotz kurzer Reservierung")
        self.assertEqual(self.halter(), {PRODUKT: b})

    def test_d_nach_anderer_rueckgabe_haelt_die_naechste_wieder(self):
        a, b = self.zurueck()
        self.wieder_berichtet(a)
        self.automatisch(a, "prueflauf", ("hauptzweig",))
        self.sql("UPDATE eintraege SET status = 'abgenommen' WHERE id = ?", b)
        self.fortschreiben()
        self.wieder_berichtet(a)
        self.assertEqual(self.halter(), {PRODUKT: a})
        self.automatisch(a)
        self.assertEqual(self.halter(), {PRODUKT: a})


if __name__ == "__main__":
    unittest.main()
