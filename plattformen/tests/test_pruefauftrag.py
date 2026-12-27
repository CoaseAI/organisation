"""Eintrag 042, Nr. 2: Prüfauftrag als Kriterium mit Prüfart `fachreview`.
Dritter echter Lauf (Z-3): Der E-PO bestellte mit S-5 ein Abschluss-Review des Security-Experten. Ohne Diff auf Pflichtpfaden gab es kein Fachreview,
und die Story kreiste zwischen T-UT und Teamprüfung."""
from test_fachreview import modell
from test_prueflauf import PRODUKT, PrueflaufTest

import backlog
import fachreview
import kern
import takt


class Pruefauftrag(PrueflaufTest):
    def setUp(self):
        super().setUp()
        modell()
        self.produkt()

    def mit_auftrag(self, schluessel="s2"):
        """Story bereit (s1 urteil), dann verschärft der T-PO mit einem Prüfauftrag."""
        story = self.story_bereit()
        with self.als("a1-po"):
            self.ok(backlog.kriterium_setzen(story, schluessel, "Security-Experte bestätigt k1 bis k6 je einzeln mit Beleg", "fachreview", "security"))
        return story

    def auftrag(self, story):
        return next(a["auftrag"] for a in takt.faellige_arbeit()[0] if a["art"] == "fachreview" and a["gegenstand"] == story)

    def test_ohne_diff_auf_pflichtpfaden_faellig(self):
        story = self.mit_auftrag()
        self.berichten(story, {"doku.md": "keine Pflichtpfade\n"})
        self.assertIn(("fachreview", "a1-autor-2", story), self.arbeit())
        text = self.auftrag(story)
        self.assertIn("Prüfauftrag aus einem Kriterium", text)
        self.assertIn(f"{story} s2 (fachreview: security): Security-Experte bestätigt", text)
        self.assertIn("f1 (urteil)", text, "Die Kriterien darüber stehen mit im Auftrag")
        with self.als("a1-teamcoach"):
            self.nein(backlog.team_pruefung(story), "fachreview_fehlt")
        with self.als("a1-autor-2"):
            self.ok(fachreview.fachreview_abgeben(story, "security", "ok"))
        with self.als("a1-teamcoach"):
            self.ok(backlog.team_pruefung(story))

    def test_ohne_aenderung_reicht_der_arbeitsbaum(self):
        story = self.mit_auftrag()
        self.berichten(story)  # Arbeitsbaum angelegt, kein Commit der Story: er steht auf dem Hauptzweig
        self.assertIn(("fachreview", "a1-autor-2", story), self.arbeit())

    def test_bericht_ohne_arbeitsbaum_verweigert(self):
        story = self.mit_auftrag()
        with self.als("a1-autor-1"):
            fence = self.ok(backlog.ziehen(story))["fence"]
            antwort = backlog.bericht_abgeben(story, fence, "nur gelesen", ["Notiz"])
            self.nein(antwort, "arbeitsbaum_fehlt")
            self.assertEqual(antwort["daten"]["produkte"], [PRODUKT])

    def test_auftrag_nach_dem_bericht_ohne_arbeitsbaum_geht_zurueck(self):
        story = self.story_bereit()
        with self.als("a1-autor-1"):
            fence = self.ok(backlog.ziehen(story))["fence"]
            self.ok(backlog.bericht_abgeben(story, fence, "nur gelesen", ["Notiz"]))
        with self.als("a1-po"):
            self.ok(backlog.kriterium_setzen(story, "s2", "Review", "fachreview", "security"))
        self.assertIn(("integration", "", story), self.arbeit())
        with self.als("a1-autor-2"):
            self.nein(fachreview.fachreview_abgeben(story, "security", "ok"), "arbeitsbaum_fehlt")
        self.ok(takt.einmal())
        self.assertEqual(self.eintrag(story)["status"], "zurueck")
        self.assertIn("arbeitsbaum_anlegen", self.letzter("prueflauf.zurueckgeben")["daten"]["grund"])

    def test_verschaerfen_nur_ohne_etwas_wegzunehmen(self):
        story = self.story_bereit(pruefung="unittest")  # s1 hat Prüfart test
        with self.als("a1-po"):
            self.nein(backlog.kriterium_setzen(story, "s1", "nur noch Review", "fachreview", "security"), "nur_neues_kriterium")
            self.nein(backlog.kriterium_setzen(story, "s2", "Review", "fachreview", "gibtsnicht"), "fachreview_unbekannt")
            self.nein(backlog.kriterium_setzen(story, "s2", "Review", "fachreview", ""), "pruefung_fehlt")
            self.nein(backlog.kriterium_setzen(story, "s2", "doch ein Urteil", "urteil"), "kriterien_gesperrt")
            self.ok(backlog.kriterium_setzen(story, "s2", "Review", "fachreview", "security"))
        self.assertTrue(self.letzter("backlog.kriterium_setzen")["daten"]["verschaerft"])
        with self.als("a1-autor-1"):
            self.nein(backlog.kriterium_setzen(story, "s3", "Review", "fachreview", "security"), "kriterien_nur_po")

    def test_urteil_bleibt_der_auftrag_kommt_dazu(self):
        """Prüfung zu 042, Befund 3: Ein Auftrag ersetzt kein Urteil und keinen anderen Auftrag, auch nicht mit derselben Regel."""
        story = self.mit_auftrag()  # s1 urteil, wie s2 an S-5, dazu s2 fachreview
        with self.als("a1-po"):
            self.nein(backlog.kriterium_setzen(story, "s1", "Review mit Einzelbelegen", "fachreview", "security"), "nur_neues_kriterium")
            self.nein(backlog.kriterium_setzen(story, "s2", "anderer Text", "fachreview", "security"), "nur_neues_kriterium")
        with kern.lesen() as db:
            self.assertEqual(fachreview.angefordert(db, story), {"security": "s2:1"})
            self.assertEqual([k["pruefart"] for k in backlog._kriterien_aktuell(db, story)], ["urteil", "fachreview"])

    def test_diff_review_erledigt_den_auftrag_nicht(self):
        """Prüfung zu 042, Befund 2: Ein Review aus Sicht des Diffs zählt nicht für einen Auftrag, der danach kommt."""
        story = self.story_bereit()
        self.berichten(story, {"src/sicher/a.py": "A = 1\n"})
        with self.als("a1-autor-2"):
            self.ok(fachreview.fachreview_abgeben(story, "security", "ok"))
        with self.als("a1-po"):
            self.ok(backlog.kriterium_setzen(story, "s2", "k1 bis k6 einzeln belegen", "fachreview", "security"))
        self.assertIn(("fachreview", "a1-autor-2", story), self.arbeit())
        with self.als("a1-teamcoach"):
            self.nein(backlog.team_pruefung(story), "fachreview_fehlt")
        with self.als("a1-autor-2"):
            self.ok(fachreview.fachreview_abgeben(story, "security", "ok"))
        with kern.lesen() as db:
            self.assertEqual(fachreview.zeilen(db, story)[-1]["auftrag"], "s2:1")
        with self.als("a1-teamcoach"):
            self.ok(backlog.team_pruefung(story))

    def test_unbekannte_regel_meldet_der_takt(self):
        """Prüfung zu 042, Befund 6: Eine Regel verschwindet aus dem Modell; die Story wartet nicht stumm."""
        story = self.mit_auftrag()
        self.berichten(story, {"doku.md": "x\n"})
        modell(regeln=())
        ergebnis = self.ok(takt.einmal())
        self.assertIn("fachreview_regel_unbekannt", [u["grund"] for u in ergebnis["uebersprungen"]])
        self.assertEqual(self.letzter("takt.fachreview_regel_unbekannt")["daten"]["review"], "security")
        with kern.lesen() as db:
            an = sorted(z["an"] for z in db.execute("SELECT an FROM nachrichten WHERE vorgang = ? AND von = 'takt'", (story,)))
        self.assertIn("a1-po", an)

    def test_abgenommen_bleibt_gesperrt(self):
        story = self.story_abgenommen()
        with self.als("a1-po"):
            self.nein(backlog.kriterium_setzen(story, "s9", "Review", "fachreview", "security"), "kriterien_gesperrt")

    def test_vererbt_vom_feature(self):
        ziel = self.ziel_bereit()
        self.planung_offen()
        with self.als("einheit-a-po"):
            feature = self.ok(backlog.eintrag_anlegen("feature", "F", "N", "W", "K", "Q", parent=ziel, etappe="1", teams=["A1"]))["id"]
            self.ok(backlog.kriterium_setzen(feature, "f1", "Abschluss-Review", "fachreview", "security"))
            # 0.16.6, OPL-51 (Prüfung des Diffs, Befund 3a): Ein Review trägt das Zielkriterium Umsatz > 0 (zahl) nicht, f2 trägt es.
            self.ok(backlog.kriterium_setzen(feature, "f2", "Umsatz gemessen", "zahl"))
            self.ok(backlog.bereit_setzen(feature))
        self.einheiten_fertig(self.planung_von(feature)["id"])
        with self.als("a1-po"):
            story = self.ok(backlog.eintrag_anlegen("story", parent=feature, **{k: "x" for k in ("was", "fuer_wen", "wozu", "konsequenz", "qualitaet")}))["id"]
            self.ok(backlog.kriterium_setzen(story, "s1", "m", "urteil"))
            antwort = backlog.bereit_setzen(story)
            self.nein(antwort, "vererbte_pruefung_fehlt")
            self.assertEqual(antwort["daten"]["fehlt"], ["fachreview:security"])
            self.ok(backlog.kriterium_setzen(story, "s2", "Review", "fachreview", "security"))
            self.ok(backlog.bereit_setzen(story))

    def test_unbekannte_regel_bleibt_offen(self):
        pflichten = fachreview.pflichten([], kern.modell(), {"weg": ["s2"]})
        self.assertEqual([(r["id"], p, c) for r, p, c in pflichten], [("weg", "", "")], "fail-closed: offen, ohne Prüfer")
