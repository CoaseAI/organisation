"""S-538 (Z-39 B-k11; A-k23 Teil 5, T-94): Kanten aus Kriterien. Regel B-k11 des Plan-Linters, je Fall rot und grün, dazu T-94 über Antrag und Freigabe.
Schwere und Grenzwert sind Testwerte, keine Werte der Firma."""
import unittest
from unittest import mock

import hilfe  # noqa: F401  zuerst: erst hilfe legt plattformen/ in den Suchpfad, auch wenn diese Datei ihren Prozess eröffnet

import aussen
import backlog
import freigabe
import kern
import planlinter
import planung
import test_b_k4_planlinter as linter

ECHTER_GRAPH = planlinter._graph  # TorFall ersetzt ihn durch einen leeren
story, kriterium, plan = linter.story, linter.kriterium, linter.plan


class Regel(linter.Regelfall):
    def zwei(self, text, **anders):
        """S-1 trägt das Kriterium, S-2 ist die andere Story."""
        return plan([story("S-1", **anders), story("S-2")], [kriterium(messbar=text)])

    def test_kriterium_nennt_andere_story_ohne_kante(self):
        funde = self.rot("B-k11", "ergebnis_ohne_kante", self.zwei("misst das Ergebnis von S-2"))
        self.assertEqual([e["kennung"] for e in funde], ["S-1:k1"])

    def test_kante_oder_abhaengigkeit_genuegt(self):
        for anders in (dict(kanten=["S-2"]), dict(wartet_auf=["S-2"])):
            with self.subTest(anders=anders):
                self.gruen("B-k11", self.zwei("misst das Ergebnis von S-2", **anders))

    def test_kante_im_ablaufgraphen_genuegt(self):
        p = self.zwei("misst das Ergebnis von S-2")
        p["graph"] = {"knoten": ["story:S-1", "story:S-2"], "kanten": [("story:S-2", "story:S-1")]}
        self.gruen("B-k11", p)

    def test_kante_in_der_falschen_richtung_genuegt_nicht(self):
        p = plan([story("S-1"), story("S-2", kanten=["S-1"])], [kriterium(messbar="misst das Ergebnis von S-2")])
        self.rot("B-k11", "ergebnis_ohne_kante", p)
        p = self.zwei("misst das Ergebnis von S-2")
        p["graph"] = {"knoten": ["story:S-1", "story:S-2"], "kanten": [("story:S-1", "story:S-2")]}
        self.rot("B-k11", "ergebnis_ohne_kante", p)

    def test_eigene_story_und_aehnliche_kennungen(self):
        for text in ("S-1 ist grün", "XS-2 und S-2-alt", "Test grün"):
            with self.subTest(text=text):
                self.gruen("B-k11", self.zwei(text))

    def test_unbekannte_und_beendete_story_sind_kein_durchlass(self):
        p = plan([story()], [kriterium(messbar="misst S-9")])
        self.rot("B-k11", "ergebnis_ohne_kante", p)
        self.rot("B-k11", "ergebnis_ohne_kante", {**p, "eltern": {"S-9": "F-1"}})
        self.gruen("B-k11", plan([story(kanten=["S-9"])], [kriterium(messbar="misst S-9")]))

    def test_zurueckgestellt_ist_keine_kante(self):
        self.rot("B-k11", "ergebnis_ohne_kante", {**self.zwei("misst S-2"), "zurueckgestellt": ["S-1:k1"]})

    def test_kriterium_am_feature(self):
        def p(text, kanten=()):
            return plan([story(), story("S-2", parent="F-2")], [kriterium("F-1", messbar=text, ebene="feature")],
                        features=[{"id": "F-1", "kanten": list(kanten)}, {"id": "F-2", "kanten": []}],
                        etappe={"F-1": 1, "F-2": 1, "S-1": 1, "S-2": 1})
        self.gruen("B-k11", p("S-1 ist abgenommen"))
        self.rot("B-k11", "ergebnis_ohne_kante", p("misst S-2"))
        self.gruen("B-k11", p("misst S-2", ["F-2"]))
        self.gruen("B-k11", {**p("misst S-8"), "eltern": {"S-8": "F-1"}})

    def test_aussenschritt_vor_oder_nach_der_story(self):
        s, a = "story:S-1", "aussenschritt:AS-7"
        for kanten in ([(a, s)], [(s, a)], [(a, "kriterium:S-1:k1"), ("kriterium:S-1:k1", s)]):
            with self.subTest(kanten=kanten):
                self.gruen("B-k11", plan(kriterien=[kriterium(messbar="nach AS-7")], graph={"knoten": sorted({k for p in kanten for k in p}), "kanten": kanten}))
        for graph in ({"knoten": [s], "kanten": []}, {"knoten": [a, "feature:F-1", s], "kanten": [(a, "feature:F-1"), (s, "feature:F-1")]}, None):
            with self.subTest(graph=graph):
                self.rot("B-k11", "aussenschritt_ohne_kante", plan(kriterien=[kriterium(messbar="nach AS-7")], graph=graph))

    def test_aussenschritt_ohne_jede_kante(self):
        funde = self.rot("B-k11", "aussenschritt_ohne_kante", plan(graph={"knoten": ["aussenschritt:AS-7", "story:S-1"], "kanten": []}))
        self.assertEqual([e["kennung"] for e in funde], ["AS-7"])

    def test_aussenschritt_nur_am_feature_oder_ziel(self):
        a, f, s = "aussenschritt:AS-7", "feature:F-1", "story:S-1"
        nur_feature = {"knoten": [a, f, s], "kanten": [(a, f), (s, f)]}
        funde = self.rot("B-k11", "aussenschritt_ohne_kante", plan(graph=nur_feature))
        self.assertEqual([e["kennung"] for e in funde], ["AS-7"])
        self.assertIn("Ausweg", funde[0]["text"])
        self.rot("B-k11", "aussenschritt_ohne_kante", plan(graph={"knoten": [a, f, s, "ziel:Z-1"], "kanten": [(a, "ziel:Z-1"), (s, f), (f, "ziel:Z-1")]}))
        self.gruen("B-k11", {**plan(graph=nur_feature), "aussen_ende": ["AS-7"]})
        self.gruen("B-k11", plan(graph={"knoten": [a, f, s], "kanten": [(a, f), (f, s)]}))  # über eine Abhängigkeit vor einer Story
        self.gruen("B-k11", plan(graph={"knoten": [a, f, s], "kanten": [(s, a), (a, f), (s, f)]}))
        self.gruen("B-k11", plan(graph={"knoten": [a, f, "review:F-1", s], "kanten": [(a, "review:F-1"), (s, "review:F-1"), ("review:F-1", f)]}))
        self.rot("B-k11", "aussenschritt_ohne_kante", plan(graph={"knoten": [a, f, "review:F-1", s], "kanten": [(a, "review:F-1"), ("review:F-1", f), (s, f)]}))

    def test_messvorschrift_zaehlt_wie_der_satz(self):
        k = kriterium(messbar="Zahl der Fehler", pruefart="zahl", messung='{"quelle":"organisation:berichte/S-2.txt","regel":"dateien_vorhanden"}')
        self.rot("B-k11", "ergebnis_ohne_kante", plan([story("S-1"), story("S-2")], [k]))
        self.gruen("B-k11", plan([story("S-1", kanten=["S-2"]), story("S-2")], [k]))
        self.rot("B-k11", "aussenschritt_ohne_kante", plan(kriterien=[{**k, "messung": "AS-7"}]))

    def test_aussenschritt_im_kriterium_des_features(self):
        a, f, s = "aussenschritt:AS-7", "feature:F-1", "story:S-1"
        k = kriterium("F-1", messbar="nach AS-7", ebene="feature")
        for graph in ({"knoten": [f, s], "kanten": [(s, f)]}, {"knoten": [a, f, s], "kanten": [(a, "story:S-9"), (s, f)]}, None):
            with self.subTest(graph=graph):
                funde = self.rot("B-k11", "aussenschritt_ohne_kante", plan(kriterien=[k], graph=graph))
                self.assertEqual([e["kennung"] for e in funde], ["F-1:k1"])
        for kanten in ([(a, s), (s, f)], [(s, a), (s, f)], [(s, a), (a, "kriterium:F-1:k1"), ("kriterium:F-1:k1", f)]):
            with self.subTest(kanten=kanten):
                self.gruen("B-k11", plan(kriterien=[k], graph={"knoten": sorted({e for p in kanten for e in p}), "kanten": kanten}))

    def test_einwand_nennt_den_ausweg(self):
        (fund,) = self.rot("B-k11", "ergebnis_ohne_kante", self.zwei("misst S-2"))
        for wort in ("story_vorgaenger_setzen", "abhaengigkeit_anfragen", "escalate.gruender"):
            self.assertIn(wort, fund["text"])

    def test_vorgaengerin_in_spaeterer_etappe(self):
        etappe = {"F-1": 1, "S-1": 1, "S-2": 2}
        for anders in (dict(kanten=["S-2"]), dict(wartet_auf=["S-2"])):
            p = {**self.zwei("misst S-2", **anders), "etappe": etappe}
            self.assertEqual([e["kennung"] for e in self.rot("B-k11", "vorgaengerin_spaeter", p)], ["S-1"])
        p = {**self.zwei("misst S-2"), "etappe": etappe}
        p["graph"] = {"knoten": ["story:S-1", "story:S-2"], "kanten": [("story:S-2", "story:S-1")]}
        self.rot("B-k11", "vorgaengerin_spaeter", p)

    def test_vorgaengerin_in_gleicher_oder_frueherer_etappe(self):
        for etappen in ((1, 1), (2, 1)):
            self.gruen("B-k11", {**self.zwei("misst S-2", kanten=["S-2"]), "etappe": {"F-1": 1, "S-1": etappen[0], "S-2": etappen[1]}})


class Tor(linter.TorFall):
    """T-94 über die echten Wege; nur die Regel B-k11 ist geladen und eingeschaltet."""

    def setUp(self):
        super().setUp()
        self.mit("B-k11")

    def zwei(self, etappe="1"):
        """Zwei Stories in Phase C, die zweite unter einem Feature der Etappe `etappe`."""
        erstes = self.feature_bereit()
        zweites = self.feature_bereit(ziel=self.eltern(erstes), etappe=etappe)
        self.p = self.phase_teams(erstes)
        return self.story_eingeplant(self.p, erstes, 1), self.story_eingeplant(self.p, zweites, int(etappe))

    def eltern(self, eintrag):
        with kern.lesen() as db:
            return db.execute("SELECT parent FROM eintraege WHERE id = ?", (eintrag,)).fetchone()[0]

    def eingang(self, sid, andere):
        """S-504: Eine Kennung im Kriterium verlangt `eingang`; eine Kante wird daraus nicht."""
        with self.als("a1-po"):
            self.ok(backlog.eintrag_aendern(sid, eingang=andere))

    def nennen(self, sid, andere):
        with kern.transaktion() as db:
            db.execute("UPDATE kriterien SET messbar = ? WHERE eintrag = ?", (f"misst das Ergebnis von {andere}", sid))

    def kante(self, sid, andere):
        with self.als("a1-po"):
            self.ok(planung.story_vorgaenger_setzen(sid, andere))

    def status(self):
        with kern.lesen() as db:
            return planung._planung(db, self.p)["status"]

    def gruende(self, antwort):
        daten = self.nein(antwort, "planlinter_verstoss")["daten"]
        self.assertEqual((daten["regel"], daten["schwere"]), ("B-k11", linter.SCHWERE))
        return [(e["code"], e["kennung"]) for e in daten["einwaende"]]

    def test_t94_antrag_ohne_kante_wird_verweigert(self):
        a, b = self.zwei()
        self.eingang(a, b)
        self.teams_fertig(self.p)  # ohne die Kennung: das Tor des Linters steht auch an team_fertig
        self.nennen(a, b)
        self.assertEqual(self.gruende(self.antrag(self.p)), [("ergebnis_ohne_kante", f"{a}:s1")])
        self.assertEqual(self.status(), "vorlage")

    def test_t94_kante_vorhanden_planfreigabe_geht(self):
        a, b = self.zwei()
        self.eingang(a, b)
        self.nennen(a, b)
        self.kante(a, b)
        self.teams_fertig(self.p)
        self.planung_freigeben(self.p)
        self.assertEqual(self.status(), "freigegeben")

    def test_t94_wirkung_der_planfreigabe_ohne_kante_wird_verweigert(self):
        a, b = self.zwei()
        self.eingang(a, b)
        self.nennen(a, b)
        self.kante(a, b)
        self.teams_fertig(self.p)
        antrag = self.ok(self.antrag(self.p))["id"]
        with kern.transaktion() as db:
            db.execute("DELETE FROM story_vorgaenger")
        with self.als(None):
            self.assertEqual(self.gruende(freigabe.erteilen(antrag, "gruender")), [("ergebnis_ohne_kante", f"{a}:s1")])
        self.assertEqual(self.status(), "beantragt")

    def test_t94_vorgaengerin_in_spaeterer_etappe_wird_verweigert(self):
        a, b = self.zwei(etappe="2")
        self.teams_fertig(self.p)
        with kern.transaktion() as db:  # an den Verben vorbei: story_vorgaenger_setzen verweigert es selbst (G-5)
            db.execute("INSERT INTO story_vorgaenger (story, vorgaengerin, von, ts) VALUES (?, ?, 'a1-po', 't')", (a, b))
        self.assertEqual(self.gruende(self.antrag(self.p)), [("vorgaengerin_spaeter", a)])


class EchterGraph(linter.TorFall):
    """Der Außenschritt am Antrag über den Ablaufgraphen der Datenbank, nicht über einen gebauten."""

    def setUp(self):
        super().setUp()
        self.mit("B-k11")
        patch = mock.patch.object(planlinter, "_graph", ECHTER_GRAPH)
        patch.start()
        self.addCleanup(patch.stop)
        self.feature = self.feature_bereit()
        self.sid = self.story_bereit(self.feature, freigeben=False)
        self.p = self.planung_von(self.sid)["id"]
        self.teams_fertig(self.p)

    def schritt(self, art, bezug):
        with self.als("stabs-agent"):
            return self.ok(aussen.aussenschritt_anlegen(art, bezug, "Probe", "Ergebnis", bediener="gruender", wirkung="keine"))["id"]

    def verweigert(self, schritt):
        daten = self.nein(self.antrag(self.p), "planlinter_verstoss")["daten"]
        self.assertEqual([(e["regel"], e["code"], e["kennung"]) for e in daten["einwaende"]], [("B-k11", "aussenschritt_ohne_kante", schritt)])

    def test_am_feature_weder_vor_noch_nach_einer_story_wird_verweigert(self):
        schritt = self.schritt("probe", self.feature)
        self.verweigert(schritt)
        with kern.transaktion() as db:
            db.execute("UPDATE aussenschritte SET status = 'abgeschlossen' WHERE id = ?", (schritt,))
        self.ok(self.antrag(self.p))

    def test_am_ziel_wird_verweigert(self):
        with kern.lesen() as db:
            ziel = db.execute("SELECT parent FROM eintraege WHERE id = ?", (self.feature,)).fetchone()[0]
        self.verweigert(self.schritt("probe", ziel))

    def test_vor_der_story_nach_der_story_und_review_am_feature_gehen(self):
        for art, bezug in (("probe", self.sid), ("messung", self.feature), ("review", self.feature)):
            self.schritt(art, bezug)
        self.ok(self.antrag(self.p))


class Daten(unittest.TestCase):
    def test_ausgeliefert_ohne_schwere_und_an(self):
        daten = planlinter.laden()
        zeile = next(z for z in daten["regeln"] if z["regel"] == "B-k11")
        self.assertEqual((daten["tor"], zeile["schwere"], zeile["version"]), ("aus", "hoch", 1))  # tor aus: Gruenders Entscheidung 20.12. (AS-598, N-11851, DA-3)

    def test_fehlende_zeile_ist_ungueltig(self):
        daten = linter.testdaten()
        daten["regeln"] = [z for z in daten["regeln"] if z["regel"] != "B-k11"]
        self.assertIn("B-k11: zeile_fehlt", planlinter.strukturfehler(daten))


if __name__ == "__main__":
    unittest.main()
