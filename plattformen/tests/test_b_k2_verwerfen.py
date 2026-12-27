"""Z-39 B-k2, S-510 (N-6 Teil 1, G-10): Der T-PO verwirft eine eigene, nie gezogene Story mit Grund und Ersatz, der E-PO bestätigt."""
import contextlib
import io

from hilfe import FirmaTest

import ablaufgraph
import aussen
import backlog
import cli
import dashboard
import kern
import planung

GRUND = "Doppelt geschnitten, der Ersatz trägt den Inhalt"


class Verwerfen(FirmaTest):
    def setUp(self):
        super().setUp()
        self.schalter(True)
        self.feature = self.feature_bereit()
        self.a = self.story_bereit(self.feature, freigeben=False)
        self.b = self.story_bereit(self.feature)
        self.p = self.planung_von(self.a)["id"]

    def schalter(self, wert):
        kern.json_schreiben(kern.konfiguration_pfad(), {**kern.konfiguration(), "story_verwerfen": wert})

    def status(self, kennung):
        with kern.lesen() as db:
            return db.execute("SELECT status FROM eintraege WHERE id = ?", (kennung,)).fetchone()["status"]

    def tabelle(self, name):
        with kern.lesen() as db:
            return kern.zeilen(db.execute(f"SELECT * FROM {name} ORDER BY rowid"))

    def stand(self):
        return [self.tabelle(t) for t in ("eintraege", "verwerfungen", "verwerf_antraege", "nachrichten", "aussenschritte", "kriterium_antraege")]

    def beantragen(self, eintrag=None, grund=GRUND, ersatz=None, agent="a1-po"):
        with self.als(agent):
            return backlog.verwerfen_beantragen(eintrag or self.a, grund, self.b if ersatz is None else ersatz)

    def bestaetigen(self, antrag, agent="einheit-a-po"):
        with self.als(agent):
            return backlog.verwerfen_bestaetigen(antrag)

    def ablehnen(self, antrag, grund="Der Ersatz trägt es nicht", agent="einheit-a-po"):
        with self.als(agent):
            return backlog.verwerfen_ablehnen(antrag, grund)

    def test_beantragt_und_bestaetigt(self):
        daten = self.ok(self.beantragen())
        self.assertEqual((daten["status"], daten["e_po"], self.status(self.a)), ("offen", "einheit-a-po", "bereit"))
        meldung = [n for n in self.tabelle("nachrichten") if n["vorgang"] == daten["id"]]
        self.assertEqual([(n["an"], n["code"]) for n in meldung], [("einheit-a-po", "auftrag_an")])
        self.assertIn(GRUND, meldung[0]["inhalt"])
        ergebnis = self.ok(self.bestaetigen(daten["id"]))
        self.assertEqual((self.status(self.a), self.status(self.b)), ("verworfen", "bereit"))
        verwerfung = self.tabelle("verwerfungen")[-1]
        self.assertEqual((verwerfung["id"], verwerfung["eintrag"], verwerfung["grund"], verwerfung["mensch"]), (ergebnis["verwerfung"], self.a, GRUND, "einheit-a-po"))
        antrag = self.tabelle("verwerf_antraege")[-1]
        self.assertEqual((antrag["status"], antrag["ersatz"], antrag["von"], antrag["entschieden_von"]), ("bestaetigt", self.b, "a1-po", "einheit-a-po"))
        zeile = self.letzter("backlog.verwerfen_bestaetigen")
        self.assertEqual((zeile["agent"], zeile["daten"]["antrag"], zeile["daten"]["ersatz"], zeile["daten"]["beantragt_von"]), ("einheit-a-po", antrag["id"], self.b, "a1-po"))
        self.assertIsNone(self.letzter("backlog.verwerfen_mensch"), "nie die Art des Menschen")
        self.assertNotIn(GRUND, kern.nachweis_pfad().read_text(encoding="utf-8"))
        self.assertEqual(self.planung_von(self.b)["status"], "freigegeben")
        self.nein(self.bestaetigen(antrag["id"]), "antrag_entschieden")
        ausgabe = io.StringIO()
        with self.als(None), contextlib.redirect_stdout(ausgabe):
            self.assertEqual(cli.main(["status"]), 0)
        self.assertIn(f"Verworfen: {verwerfung['id']} {self.a} (1 Einträge, einheit-a-po", ausgabe.getvalue())
        self.assertTrue(dashboard.stand()["verworfen"])

    def test_ablehnen_und_zurueckziehen(self):
        antrag = self.ok(self.beantragen())["id"]
        self.nein(self.beantragen(), "antrag_offen")
        self.nein(self.ablehnen(antrag, agent="einheit-q-po"), "nur_beteiligte")
        self.nein(self.ablehnen(antrag, " "), "pflichtfeld_leer:grund")
        self.nein(self.ablehnen("VA-99"), "antrag_unbekannt")
        self.ok(self.ablehnen(antrag))
        self.assertIn(("a1-po", antrag), [(n["an"], n["vorgang"]) for n in self.tabelle("nachrichten")])
        self.nein(self.ablehnen(antrag), "antrag_entschieden")
        zweiter = self.ok(self.beantragen())["id"]
        self.ok(self.ablehnen(zweiter, "überlegt", "a1-po"))
        self.assertTrue(self.letzter("backlog.verwerfen_ablehnen")["daten"]["zurueckgezogen"])
        self.nein(self.bestaetigen(zweiter), "antrag_entschieden")
        self.assertEqual(self.status(self.a), "bereit")

    def test_ausgeschaltet_ohne_genau_true(self):
        antrag = self.ok(self.beantragen())["id"]
        for wert in (None, False, 1, "true"):
            self.schalter(wert)
            vorher = self.stand()
            self.nein(self.beantragen(), "story_verwerfen_aus")
            self.nein(self.bestaetigen(antrag), "story_verwerfen_aus")
            self.nein(self.ablehnen(antrag), "story_verwerfen_aus")
            self.assertEqual(self.stand(), vorher)

    def test_nur_die_eigene_story_und_nur_der_e_po_der_einheit(self):
        vorher = self.stand()
        for agent in ("q1-po", "einheit-a-po", "a1-autor-1", "a1-teamcoach", "stabs-agent"):
            self.nein(self.beantragen(agent=agent), "nur_t_po")
        self.assertEqual(self.stand(), vorher)
        antrag = self.ok(self.beantragen())["id"]
        vorher = self.stand()
        for agent in ("einheit-q-po", "a1-po", "stabs-agent", "a1-autor-1"):
            self.nein(self.bestaetigen(antrag, agent), "nur_e_po_der_einheit")
        self.nein(self.bestaetigen("VA-99"), "antrag_unbekannt")
        self.assertEqual(self.stand(), vorher)

    def test_grund_und_ersatz_sind_pflicht(self):
        vorher = self.stand()
        self.nein(self.beantragen(grund=" "), "pflichtfeld_leer:grund")
        self.nein(self.beantragen(ersatz=" "), "pflichtfeld_leer:ersatz")
        self.nein(self.beantragen(ersatz=self.a), "ersatz_ungueltig")
        self.nein(self.beantragen(ersatz=self.feature), "ersatz_ungueltig")
        self.nein(self.beantragen(ersatz="S-99"), "eintrag_unbekannt")
        self.nein(self.beantragen(eintrag=self.feature), "nur_story")
        self.nein(self.beantragen(eintrag="S-99"), "eintrag_unbekannt")
        self.assertEqual(self.stand(), vorher)

    def test_gezogene_story_nie(self):
        with self.als("a1-autor-1"):
            self.ok(backlog.ziehen(self.a))
        self.nein(self.beantragen(), "schon_gezogen")
        with self.als("a1-autor-1"):
            self.ok(backlog.zurueckgeben(self.a, "frei"))
        self.nein(self.beantragen(), "schon_gezogen")

    def test_zwischendurch_gezogen_wird_nicht_bestaetigt(self):
        antrag = self.ok(self.beantragen())["id"]
        with self.als("a1-autor-1"):
            self.ok(backlog.ziehen(self.a))
        self.nein(self.bestaetigen(antrag), "schon_gezogen")
        self.assertEqual(self.status(self.a), "gezogen")

    def test_ersatz_inzwischen_verworfen(self):
        antrag = self.ok(self.beantragen())["id"]
        with self.als(None):
            self.ok(backlog.verwerfen_mensch("gruender", self.b, "überholt"))
        self.nein(self.bestaetigen(antrag), "ersatz_am_ende")

    def test_mensch_verwirft_zuerst_ueberholt_den_antrag(self):
        antrag = self.ok(self.beantragen())["id"]
        with self.als(None):
            self.ok(backlog.verwerfen_mensch("gruender", self.a, "überholt"))
        self.assertEqual(self.letzter("backlog.verwerfen_mensch")["daten"]["eintrag"], self.a)
        self.assertEqual(self.tabelle("verwerf_antraege")[-1]["status"], "ueberholt")
        self.nein(self.bestaetigen(antrag), "antrag_entschieden")

    def test_nachfolgerin_zuerst_neu_verdrahten(self):
        """VK-18: Sonst gälte das Warten der Nachfolgerin mit dem Verwerfen als erfüllt."""
        with self.als("a1-po"):
            self.ok(planung.story_vorgaenger_setzen(self.b, self.a))
        self.assertEqual(self.nein(self.beantragen(), "nachfolgerin_wartet")["daten"]["stories"], [self.b])
        with self.als("a1-po"):
            self.ok(planung.story_vorgaenger_entfernen(self.b, self.a))
        antrag = self.ok(self.beantragen())["id"]
        with self.als("a1-po"):
            self.ok(planung.story_vorgaenger_setzen(self.b, self.a))
        self.nein(self.bestaetigen(antrag), "nachfolgerin_wartet")
        self.assertEqual(self.status(self.a), "bereit")

    def test_ausdrueckliche_kante_haelt_nur_wartende_auf(self):
        c = self.story_bereit(self.feature)
        von, nach = (ablaufgraph.knoten_id("story", s) for s in (self.a, c))
        with kern.transaktion() as db:
            ablaufgraph.kante_setzen(db, von, nach, "test")
        antwort = self.nein(self.beantragen(), "nachfolgerin_wartet")
        self.assertEqual((antwort["daten"]["stories"], antwort["daten"]["knoten"]), ([], [nach]))
        self.assertNotIn("story_vorgaenger_entfernen", antwort["daten"]["ersatz"])
        with self.als(None):
            self.ok(backlog.verwerfen_mensch("gruender", c, "überholt"))
        self.ok(self.bestaetigen(self.ok(self.beantragen())["id"]))

    def test_unbekannter_knoten_zaehlt_als_wartend(self):
        with kern.transaktion() as db:
            db.execute("INSERT INTO ablauf_kanten (von, nach, gesetzt_von, ts) VALUES (?, 'story:S-99', 'test', ?)",
                       (ablaufgraph.knoten_id("story", self.a), kern.jetzt_iso()))
        self.nein(self.beantragen(), "nachfolgerin_wartet")

    def test_auftraege_nennen_den_weg_nur_eingeschaltet(self):
        def texte():
            with kern.lesen() as db:
                return planung._auftrag_team(db, self.p, "A1"), planung._auftrag_nachplanen(self.p, "A1", [self.a])

        for text in texte():
            self.assertIn("`verwerfen_beantragen`", text)
            self.assertNotIn("verwirft Gruender auf Bitte", text)
        self.schalter(False)
        team, nachplanen = texte()
        self.assertIn("die zu große verwirft Gruender auf Bitte deines E-PO. Jede Story nennt", team)
        self.assertIn("verwerfen kann sie nur Gruender", nachplanen)
        self.assertNotIn("verwerfen_beantragen", team + nachplanen)

    def test_offener_aussenschritt_haelt_auf(self):
        with self.als("a1-po"):
            schritt = self.ok(aussen.aussenschritt_anlegen("werkzeug", self.a, "Werkzeug bedienen", "Ergebnisdatei", "", wirkung="keine"))["id"]
        self.assertEqual(self.nein(self.beantragen(), "aussenschritt_offen")["daten"]["aussenschritte"], [schritt])
        with self.als(None):
            self.ok(aussen.ablehnen_mensch("gruender", schritt, "nicht nötig"))
        self.ok(self.beantragen())

    def test_eingefrorene_planung(self):
        antrag = self.ok(self.beantragen())["id"]
        for status in planung.EINGEFROREN:
            with kern.transaktion() as db:
                db.execute("UPDATE planungen SET status = ? WHERE id = ?", (status, self.p))
            self.nein(self.bestaetigen(antrag), "planung_eingefroren")
        self.assertEqual(self.status(self.a), "bereit")


class GezogenOhneVerworfene(FirmaTest):
    def test_verworfene_zaehlt_nicht_mehr_als_gezogen(self):
        """G-10: War die einzige gezogene Story verworfen, ist die Planung wieder vor dem ersten Ziehen. Eine zweite gezogene hält sie fest."""
        feature = self.feature_bereit()
        a = self.story_bereit(feature, freigeben=False)
        b = self.story_bereit(feature)
        p = self.planung_von(a)["id"]

        def gezogen():
            with kern.lesen() as db:
                return planung._gezogen(db, p)

        self.assertFalse(gezogen())
        with self.als("a1-autor-1"):
            self.ok(backlog.ziehen(a))
        self.assertTrue(gezogen())
        with self.als("a1-autor-1"):
            self.ok(backlog.zurueckgeben(a, "frei"))
        self.assertTrue(gezogen(), "zurückgegeben bleibt gezogen")
        with self.als(None):
            self.ok(backlog.verwerfen_mensch("gruender", a, "überholt"))
        self.assertFalse(gezogen())
        with self.als("a1-autor-2"):
            self.ok(backlog.ziehen(b))
        self.assertTrue(gezogen())


if __name__ == "__main__":
    import unittest
    unittest.main()
