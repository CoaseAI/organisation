"""Z-39 B-k13 (N-7): Release-Pflicht je Etappe, Regel B-k13 des Plan-Linters, je Fall rot und grün, dazu die Planfreigabe über die echten Wege.
S-561 Teil 1: genau eine Release-Story je Etappe mit Stories, jede andere Story der Etappe ist ihre Vorgängerin.
S-562 Teil 2: Ab der zweiten Etappe mit Stories wartet jede Eingangsstory auf die Release-Story der Vor-Etappe; eine leere Reserve-Etappe ist ausgenommen.
Schalter und Schwere sind Testwerte, keine Werte der Firma."""
import unittest
from unittest import mock

import hilfe  # noqa: F401  zuerst: erst hilfe legt plattformen/ in den Suchpfad, auch wenn diese Datei ihren Prozess eröffnet

import ablaufgraph
import backlog
import freigabe
import kern
import planlinter
import planung
import test_b_k4_planlinter as linter

REGEL = "B-k13"
GRAPH = planlinter._graph  # vor der Ersetzung aus `TorFall.mit`


def eingeschaltet():
    """Nur die Zeile B-k13, eingeschaltet; für `TorFall.mit`, das nur ihre Prüffunktion lädt."""
    daten = linter.testdaten(REGEL)
    daten["schalter"][REGEL] = "an"
    return daten


def z(etappe, *kanten, release=False):
    return {"erzeugt": "keine", "etappe": etappe, "release": release, "kanten": list(kanten)}


class RegelFall(unittest.TestCase):
    def funde(self, daten=None, ablauf=(), **stories):
        """Stories als Schlüsselwörter: S1 steht für S-1. `ablauf`: Kanten (von, nach) des Ablaufgraphen."""
        lieferungen = {f"S-{n[1:]}": {**w, "kanten": [f"S-{k[1:]}" for k in w["kanten"]]} for n, w in stories.items()}
        p = linter.plan(lieferungen=lieferungen, **({"graph": {"knoten": sorted({k for paar in ablauf for k in paar}), "kanten": list(ablauf)}} if ablauf else {}))
        return [(e["kennung"], e["code"]) for e in planlinter.einwaende(p, daten or linter.eingeschaltet(REGEL)) if e["regel"] == REGEL]


class Teil1(RegelFall):
    def test_vollstaendig(self):
        self.assertEqual(self.funde(S1=z(1), S2=z(1), S3=z(1, "S1", "S2", release=True)), [])
        self.assertEqual(self.funde(S3=z(1, release=True)), [])

    def test_etappe_ohne_release_story(self):
        self.assertEqual(self.funde(S1=z(1), S2=z(1, "S1")), [("PL-1", "release_story_fehlt")])

    def test_release_story_einer_anderen_etappe_zaehlt_nicht(self):
        self.assertEqual(self.funde(S1=z(1, release=True), S2=z(2, "S1")), [("PL-1", "release_story_fehlt")])

    def test_zwei_release_stories(self):
        self.assertEqual(self.funde(S1=z(1, release=True), S2=z(1, "S1", release=True)), [("PL-1", "release_story_mehrfach")])

    def test_story_ohne_kante_auf_ihre_release_story(self):
        self.assertEqual(self.funde(S1=z(1), S2=z(1), S3=z(1, "S2", release=True)), [("S-1", "release_kante_fehlt")])

    def test_weg_ueber_eine_andere_story_genuegt_nicht(self):
        self.assertEqual(self.funde(S1=z(1), S2=z(1, "S1"), S3=z(1, "S2", release=True)), [("S-1", "release_kante_fehlt")])

    def test_kante_in_der_falschen_richtung_genuegt_nicht(self):
        self.assertEqual(self.funde(S1=z(1, "S2"), S2=z(1, release=True)), [("S-1", "release_kante_fehlt")])

    def test_ohne_lesbare_etappe_und_ohne_gelesene_lieferungen_kein_durchlass(self):
        self.assertIn(("PL-1", "release_story_fehlt"), self.funde(S1=z(0), S2=z(1, release=True)))
        self.assertEqual(self.funde(), [("PL-1", "release_story_fehlt")])

    def test_kante_im_ablaufgraphen_zaehlt_nur_story_vor_story(self):
        def plan(*ablauf):
            return self.funde(ablauf=ablauf, S1=z(1), S3=z(1, release=True))

        self.assertEqual(plan(("story:S-1", "story:S-3")), [])
        for ablauf in (("story:S-3", "story:S-1"), ("story:S-1", "feature:F-1"), ("aussenschritt:AS-1", "story:S-3")):
            with self.subTest(ablauf=ablauf):
                self.assertEqual(plan(ablauf), [("S-1", "release_kante_fehlt")])
        self.assertEqual(plan(("story:S-1", "story:S-2"), ("story:S-2", "story:S-3")), [("S-1", "release_kante_fehlt")])

    def test_ohne_graph_kein_durchlass(self):
        p = linter.plan(lieferungen={"S-1": z(1), "S-3": z(1, release=True)}, graph=None)
        self.assertIn(("S-1", "release_kante_fehlt"),
                      [(e["kennung"], e["code"]) for e in planlinter.einwaende(p, linter.eingeschaltet(REGEL)) if e["regel"] == REGEL])

    def test_fehlende_kante_nennt_den_ausweg(self):
        p = linter.plan(lieferungen={"S-1": z(1), "S-3": z(1, release=True)})
        (fund,) = [e for e in planlinter.einwaende(p, linter.eingeschaltet(REGEL)) if e["regel"] == REGEL]
        self.assertIn(planlinter.AUSWEG_STORY, fund["text"])

    def test_ausgeschaltet_prueft_die_regel_nicht(self):
        self.assertEqual(self.funde(linter.testdaten(), S1=z(1)), [])

    def test_jeder_einwand_traegt_regel_id_und_schwere(self):
        (fund,) = [e for e in planlinter.einwaende(linter.plan(), linter.eingeschaltet(REGEL)) if e["regel"] == REGEL]
        self.assertEqual((fund["regel"], fund["version"], fund["schwere"]), (REGEL, 1, linter.SCHWERE))


class Teil2(RegelFall):
    E1 = {"S1": z(1), "S2": z(1, "S1", release=True)}

    def test_eingangsstory_mit_release_vorgaengerin(self):
        self.assertEqual(self.funde(**self.E1, S3=z(2, "S2"), S4=z(2, "S3"), S5=z(2, "S3", "S4", release=True)), [])

    def test_eingangsstory_ohne_release_vorgaengerin(self):
        self.assertEqual(self.funde(**self.E1, S3=z(2), S5=z(2, "S3", release=True)), [("S-3", "release_vorgaengerin_fehlt")])

    def test_jede_eingangsstory_einzeln(self):
        self.assertEqual(self.funde(**self.E1, S3=z(2, "S2"), S4=z(2), S5=z(2, "S3", "S4", release=True)), [("S-4", "release_vorgaengerin_fehlt")])

    def test_kante_auf_eine_andere_story_der_vor_etappe_genuegt_nicht(self):
        self.assertEqual(self.funde(**self.E1, S3=z(2, "S1"), S5=z(2, "S3", release=True)), [("S-3", "release_vorgaengerin_fehlt")])

    def test_kante_im_ablaufgraphen_zaehlt(self):
        e2 = {"S3": z(2), "S5": z(2, "S3", release=True)}
        self.assertEqual(self.funde(ablauf=[("story:S-2", "story:S-3")], **self.E1, **e2), [])
        self.assertEqual(self.funde(ablauf=[("story:S-1", "story:S-3")], **self.E1, **e2), [("S-3", "release_vorgaengerin_fehlt")])
        innen = {"S3": z(2, "S2"), "S4": z(2), "S5": z(2, "S3", "S4", release=True)}
        self.assertEqual(self.funde(ablauf=[("story:S-3", "story:S-4")], **self.E1, **innen), [])

    def test_kante_auf_sich_selbst_ist_keine_vorgaengerin(self):
        self.assertEqual(self.funde(**self.E1, S3=z(2, "S3"), S5=z(2, "S3", release=True)), [("S-3", "release_vorgaengerin_fehlt")])

    def test_die_release_story_allein_in_ihrer_etappe_ist_eingangsstory(self):
        self.assertEqual(self.funde(**self.E1, S5=z(2, release=True)), [("S-5", "release_vorgaengerin_fehlt")])
        self.assertEqual(self.funde(**self.E1, S5=z(2, "S2", release=True)), [])

    def test_erste_etappe_mit_stories_braucht_keine(self):
        self.assertEqual(self.funde(S1=z(2), S2=z(2, "S1", release=True)), [])

    def test_vor_etappe_ist_die_letzte_mit_stories(self):
        self.assertEqual(self.funde(**self.E1, S5=z(3, "S2", release=True)), [])
        self.assertEqual(self.funde(**self.E1, S3=z(2, "S2", release=True), S5=z(3, "S2", release=True)), [("S-5", "release_vorgaengerin_fehlt")])

    def test_vor_etappe_ohne_release_story_ist_kein_durchlass(self):
        self.assertEqual(self.funde(S1=z(1), S5=z(2, "S1", release=True)), [("S-5", "release_vorgaengerin_fehlt"), ("PL-1", "release_story_fehlt")])


class TorFall(linter.TorFall):
    """Drei Etappen, die dritte leer. A und R1 in Etappe 1, B und R2 in Etappe 2; alle Kanten stehen: A vor R1, R1 vor B, B vor R2."""

    def setUp(self):
        super().setUp()
        self.mit(REGEL)
        patch = mock.patch.object(planlinter, "laden", return_value=eingeschaltet())  # vor dem Start der Planung, sonst gälte die Regel für sie nicht
        patch.start()
        self.addCleanup(patch.stop)
        z1, z2 = self.ziele()
        f1, f2 = self.feature_bereit(z1, etappe="1", etappen=3), self.feature_bereit(z2, etappe="2")
        self.p = self.phase_teams(f1)
        self.a, self.r1 = (self.story_eingeplant(self.p, f1, 1) for _ in range(2))
        self.b, self.r2 = (self.story_eingeplant(self.p, f2, 2) for _ in range(2))
        for release in (self.r1, self.r2):
            self.kennzeichnen(release)
        with self.als("a1-po"):
            for story, vorgaengerin in ((self.r1, self.a), (self.b, self.r1), (self.r2, self.b)):
                self.ok(planung.story_vorgaenger_setzen(story, vorgaengerin))

    def ziele(self):
        """Die Ziele der beiden Features, hier dasselbe."""
        return (self.ziel_bereit(),) * 2

    def einwaende(self):
        with kern.lesen() as db:
            return planlinter.pruefen(db, self.p)

    def kennzeichnen(self, story, release=True):
        with self.als("a1-po"):
            self.ok(backlog.release_kennzeichnen(story, release))

    def kante_weg(self, story, vorgaengerin):
        """An den Verben vorbei: In der Vorlage ändert niemand mehr eine Kante."""
        with kern.transaktion() as db:
            db.execute("DELETE FROM story_vorgaenger WHERE story = ? AND vorgaengerin = ?", (story, vorgaengerin))

    def status(self):
        with kern.lesen() as db:
            return planung._planung(db, self.p)["status"]

    def verweigert(self, antwort, *erwartet):
        daten = self.nein(antwort, "planlinter_verstoss")["daten"]
        self.assertEqual((daten["regel"], daten["schwere"]), (REGEL, linter.SCHWERE))
        self.assertEqual([(e["regel"], e["code"], e["kennung"]) for e in daten["einwaende"]], [(REGEL, *e) for e in erwartet])


class Planfreigabe1(TorFall):
    def test_kanten_vollstaendig_leere_reserve_etappe_planfreigabe_geht(self):
        self.teams_fertig(self.p)
        self.planung_freigeben(self.p)
        self.assertEqual(self.status(), "freigegeben")

    def test_etappe_ohne_release_story(self):
        self.teams_fertig(self.p)
        self.kennzeichnen(self.r2, False)
        self.verweigert(self.antrag(self.p), ("release_story_fehlt", self.p))
        self.assertEqual(self.status(), "vorlage")

    def test_etappe_mit_zwei_release_stories(self):
        self.teams_fertig(self.p)
        self.kennzeichnen(self.b)
        self.verweigert(self.antrag(self.p), ("release_story_mehrfach", self.p))

    def test_story_ohne_kante_auf_ihre_release_story(self):
        self.teams_fertig(self.p)
        self.kante_weg(self.r1, self.a)
        self.verweigert(self.antrag(self.p), ("release_kante_fehlt", self.a))

    def test_ausdrueckliche_kante_des_ablaufgraphen_ist_vorgaengerin(self):
        self.kante_weg(self.r1, self.a)
        with mock.patch.object(planlinter, "_graph", GRAPH):
            self.assertEqual([(e["code"], e["kennung"]) for e in self.einwaende()], [("release_kante_fehlt", self.a)])
            with kern.transaktion() as db:
                ablaufgraph.kante_setzen(db, f"story:{self.a}", f"story:{self.r1}", "test")
            self.assertEqual(self.einwaende(), [])

    def test_wirkung_der_planfreigabe_verweigert(self):
        self.teams_fertig(self.p)
        antrag = self.ok(self.antrag(self.p))["id"]
        self.kante_weg(self.r1, self.a)
        with self.als(None):
            self.verweigert(freigabe.erteilen(antrag, "gruender"), ("release_kante_fehlt", self.a))
        self.assertEqual(self.status(), "beantragt")

    def test_letztes_team_fertig_verweigert(self):
        with self.als("a1-po"):
            self.ok(planung.story_vorgaenger_entfernen(self.r1, self.a))
        termin = self.sitzung_einig(self.p)
        with kern.lesen() as db:
            sprints = [s["id"] for s in planung._sprints(db, self.p, "A1")]
        with self.als("a1-po"):
            for sprint in sprints:
                self.ok(planung.sprint_schaetzen(sprint, 1.0, termin))
            self.verweigert(planung.team_fertig(self.p), ("release_kante_fehlt", self.a))
        self.assertEqual(self.status(), "teams")

    def test_release_story_nur_am_feature_gekennzeichnet_zaehlt_fuer_jede_story_darunter(self):
        self.teams_fertig(self.p)
        with kern.lesen() as db:
            feature = db.execute("SELECT parent FROM eintraege WHERE id = ?", (self.r2,)).fetchone()[0]
        with self.als("einheit-a-po"):
            self.ok(backlog.release_kennzeichnen(feature, True))
        self.verweigert(self.antrag(self.p), ("release_story_mehrfach", self.p))

    def test_nach_der_planfreigabe_prueft_die_regel_nicht(self):
        """Z-39: geprüft nur bei der Planfreigabe; nachgeplante Arbeit und Änderungen danach hält sie nicht auf."""
        self.teams_fertig(self.p)
        self.planung_freigeben(self.p)
        self.kante_weg(self.r1, self.a)
        with kern.transaktion() as db:
            self.assertEqual([e["regel"] for e in planlinter.pruefen(db, self.p)], [REGEL])
            self.assertEqual(planlinter.vor_aenderung(db, self.p), [])
            planlinter.nach_aenderung(db, self.p, [])
            db.execute("UPDATE eintraege SET nachgeplant = 1 WHERE id = ?", (self.a,))
            story = db.execute("SELECT * FROM eintraege WHERE id = ?", (self.a,)).fetchone()
            self.assertEqual(planlinter.nachgeplant_einwaende(db, story), [])
            self.assertIsNone(planlinter.nachgeplant_sperrt(db, story))


class Planfreigabe2(TorFall):
    def test_positiv_leere_reserve_etappe_planfreigabe_geht(self):
        with kern.lesen() as db:
            self.assertEqual(planung._planung(db, self.p)["etappen"], 3)
            self.assertEqual({w["etappe"] for w in planlinter.plan_lesen(db, self.p)["lieferungen"].values()}, {1, 2})
        self.teams_fertig(self.p)
        self.planung_freigeben(self.p)
        self.assertEqual(self.status(), "freigegeben")

    def test_negativ_eingangsstory_ohne_release_vorgaengerin(self):
        self.teams_fertig(self.p)
        self.kante_weg(self.b, self.r1)
        self.verweigert(self.antrag(self.p), ("release_vorgaengerin_fehlt", self.b))
        self.assertEqual(self.status(), "vorlage")

    def test_negativ_wirkung_der_planfreigabe_verweigert(self):
        self.teams_fertig(self.p)
        antrag = self.ok(self.antrag(self.p))["id"]
        self.kante_weg(self.b, self.r1)
        with self.als(None):
            self.verweigert(freigabe.erteilen(antrag, "gruender"), ("release_vorgaengerin_fehlt", self.b))
        self.assertEqual(self.status(), "beantragt")

    def test_aus_der_etappe_entsteht_keine_kante(self):
        """R-33: Auch mit Release-Story in jeder Etappe stehen nur die gesetzten Kanten im Plan."""
        with kern.lesen() as db:
            kanten = {s: w["kanten"] for s, w in planlinter.plan_lesen(db, self.p)["lieferungen"].items()}
        self.assertEqual(kanten, {self.a: [], self.r1: [self.a], self.b: [self.r1], self.r2: [self.b]})


class ZweiZiele(TorFall):
    """Eine Planung mit zwei Zielen: Etappe 1 gehört zum ersten, Etappe 2 zum zweiten. Die Regel zählt je Etappe über die ganze Planung."""

    def ziele(self):
        return self.ziel_bereit(), self.ziel_bereit()

    def test_ein_team_die_kante_ueber_ziele_geht_und_die_planfreigabe_auch(self):
        with kern.lesen() as db:
            self.assertEqual(len(planung._ziele(db, self.p)), 2)
        self.teams_fertig(self.p)
        self.planung_freigeben(self.p)
        self.assertEqual(self.status(), "freigegeben")

    def test_anderes_team_anderes_ziel_die_kante_wird_verweigert_und_der_einwand_nennt_den_ausweg(self):
        """Offen ist, wie B-k13 hier gemeint ist (OFFEN.md, bk13-quer); bis dahin verweigert die Regel und nennt den Weg an Gruender."""
        self.kante_weg(self.b, self.r1)
        with kern.transaktion() as db:
            db.execute("UPDATE eintraege SET team = 'Q1' WHERE id = ?", (self.r1,))
        with self.als("a1-po"):
            self.nein(planung.story_vorgaenger_setzen(self.b, self.r1), "ausserhalb")
        (fund,) = self.einwaende()
        self.assertEqual((fund["regel"], fund["code"], fund["kennung"]), (REGEL, "release_vorgaengerin_fehlt", self.b))
        self.assertIn("escalate.gruender", fund["text"])


class Schalter(linter.TorFall):
    def test_spaeter_eingeschaltet_trifft_die_laufende_planung_nicht(self):
        self.mit(REGEL)
        sid, p = self.vorlage()
        with mock.patch.object(planlinter, "laden", return_value=eingeschaltet()):
            self.planung_freigeben(p)
        self.assertEqual(self.planung_von(sid)["status"], "freigegeben")

    def test_ausgeliefert_an_und_ohne_schwere(self):
        import json
        from pathlib import Path
        daten = json.loads(Path(planlinter.__file__).with_name("planlinter.json").read_text(encoding="utf-8"))  # S-869: die ausgelieferte Datei
        zeile = next(z for z in daten["regeln"] if z["regel"] == REGEL)
        self.assertEqual((daten["tor"], daten["schalter"][REGEL], zeile["schwere"], zeile["version"]), ("aus", "an", "hoch", 1))  # tor aus: Gruenders Entscheidung 20.12. (AS-598, N-11851, DA-3)

    def test_fehlende_zeile_ist_ungueltig(self):
        daten = linter.testdaten()
        daten["regeln"] = [z for z in daten["regeln"] if z["regel"] != REGEL]
        self.assertIn(f"{REGEL}: zeile_fehlt", planlinter.strukturfehler(daten))


if __name__ == "__main__":
    unittest.main()
