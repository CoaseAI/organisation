"""S-488 (Z-38 A-k7; R-18, A-12, MP-c-R18): Ein Planantrag erfasst seine zurückgestellten Kriterien mit Begründung. Sie gehören zum Plan-Hash, zählen in der
Prüfung genau dieses Antrags und werden mit der Erteilung wirksam. Ohne Begründung wird verweigert."""
import hashlib
import json
import unittest
from unittest import mock

from test_zielkette import Kette  # setzt über hilfe den Suchpfad, darum vor freigabe, kern und planung

import backlog
import freigabe
import kern
import planung

GRUND = "trägt erst die Folgeplanung"


class Zurueckstellungen(Kette):
    def setUp(self):
        super().setUp()
        self.z, self.p, self.f, self.s = self.bis_vorlage()
        self.k1 = f"{self.z}:k1"

    def stellen(self, liste):
        with self.als("stabs-agent"):
            return freigabe.freigabe_anfragen("planung", f"Planung {self.p}", "Probe", "keines", "ablehnen", "Vorlage",
                                              {"planung": self.p, "zurueckstellungen": liste})

    def eintrag(self, grund=GRUND, **mehr):
        return {"kriterium": self.k1, "grund": grund, **mehr}

    def ohne_traeger(self):
        with kern.transaktion() as db:
            db.execute("DELETE FROM kriterium_traeger WHERE eintrag = ?", (self.f,))

    def zeilen(self):
        with kern.lesen() as db:
            return kern.zeilen(db.execute("SELECT kriterium, grund, mensch FROM kriterium_zurueckgestellt WHERE planung = ?", (self.p,)))

    def plan(self):
        with kern.lesen() as db:
            return planung.planinhalt(db, self.p), planung.plan_hash(db, self.p)["sha256"], dict(planung._planung(db, self.p))

    def gegenstand(self, antrag):
        with kern.lesen() as db:
            return json.loads(db.execute("SELECT gegenstand FROM freigaben WHERE id = ?", (antrag,)).fetchone()["gegenstand"])


class Positiv(Zurueckstellungen):
    def test_antrag_erfasst_begruendung_und_wirkt_erst_mit_der_erteilung(self):
        self.ohne_traeger()
        vorher = self.plan()[1]
        self.nein(self.antrag(self.p), "abdeckung_fehlt")
        antrag = self.ok(self.stellen([self.eintrag()]))["id"]
        gegenstand = self.gegenstand(antrag)
        self.assertEqual([(z["kriterium"], z["grund"]) for z in gegenstand["zurueckstellungen"]], [(self.k1, GRUND)])
        inhalt, hashwert, _ = self.plan()
        self.assertEqual(inhalt["zurueckstellungsliste"], [{"kriterium": self.k1, "grund": GRUND}])
        self.assertEqual(hashwert, gegenstand["plan_hash"])
        self.assertNotEqual(hashwert, vorher)
        self.assertEqual(self.zeilen(), [], "wirksam erst mit der Erteilung")
        self.assertIn(f"zielkriterium_ohne_traeger:{self.k1}", self.lage(self.p)["sperren"])
        with self.als(None):
            self.ok(freigabe.erteilen(antrag, "gruender"))
        self.assertEqual(self.zeilen(), [{"kriterium": self.k1, "grund": GRUND, "mensch": "gruender"}])
        _, danach, zeile = self.plan()
        self.assertEqual(danach, hashwert, "die Erteilung ändert den Plan-Hash nicht")
        self.assertEqual((zeile["status"], zeile["zurueckstellung_akteur"], zeile["zurueckstellung_herkunft"]), ("freigegeben", "mensch:gruender", "Terminal"))
        sha = hashlib.sha256(GRUND.encode("utf-8")).hexdigest()
        self.assertEqual(self.letzter("planung.zurueckstellen")["daten"],
                         {"planung": self.p, "kriterium": self.k1, "freigabe": antrag, "grund_sha256": sha})
        kette = self.letzter("freigabe.erteilen")["daten"]["gegenstand"]["zurueckstellungen"]
        self.assertEqual([(z["kriterium"], z["grund_sha256"], "grund" in z) for z in kette], [(self.k1, sha, False)])

    def test_ohne_zurueckstellung_bleiben_gegenstand_und_hash(self):
        vorher = self.plan()[1]
        antrag = self.ok(self.antrag(self.p))["id"]
        self.assertEqual(self.gegenstand(antrag), {"planung": self.p, "plan_hash": vorher})

    def test_leere_liste_wie_keine(self):
        vorher = self.plan()[1]
        antrag = self.ok(self.stellen([]))["id"]
        self.assertEqual(self.gegenstand(antrag), {"planung": self.p, "plan_hash": vorher})

    def test_ablehnen_verwirft_die_vormerkung(self):
        self.ohne_traeger()
        antrag = self.ok(self.stellen([self.eintrag()]))["id"]
        with self.als(None):
            self.ok(freigabe.ablehnen(antrag, "gruender", "nicht so", "schnitt"))
        self.assertEqual(self.zeilen(), [])
        self.assertEqual(self.plan()[0]["zurueckstellungsliste"], [])

    def test_zurueckstellen_nach_dem_start_ist_in_der_kette_erkennbar(self):
        self.planung_freigeben(self.p)
        with kern.transaktion() as db:
            db.execute("UPDATE eintraege SET fence = 1 WHERE id = ?", (self.s,))
        with self.als(None):
            self.ok(planung.zurueckstellen_mensch("gruender", self.p, self.k1, GRUND))
        self.assertIs(self.letzter("planung.zurueckstellen")["daten"]["nach_start"], True)

    def abnehmen(self):
        with kern.transaktion() as db:
            db.execute("UPDATE eintraege SET status = 'abgenommen' WHERE id IN (?, ?)", (self.f, self.s))
        with self.als(None):
            return self.ok(backlog.ziel_abnehmen_mensch("gruender", self.z, trotz=True, grund="Folgeziel"))

    def test_zielabnahme_zaehlt_zurueckstellungen_nach_dem_start(self):
        self.planung_freigeben(self.p)
        with kern.transaktion() as db:
            db.execute("UPDATE eintraege SET fence = 1 WHERE id = ?", (self.s,))
        with self.als(None):
            self.ok(planung.zurueckstellen_mensch("gruender", self.p, self.k1, GRUND))
        soll = {"liste": [{"planung": self.p, "kriterium": self.k1, "nach_start": True}], "nach_start": 1}
        self.assertEqual(self.abnehmen()["zurueckstellungen"], soll)
        self.assertEqual(self.letzter("backlog.ziel_abnehmen_mensch")["daten"]["zurueckstellungen"], soll)

    def test_zurueckstellen_vor_dem_start_zaehlt_nicht(self):
        """Gegenprobe: in der Vorlage und nach der Planfreigabe, aber vor der ersten gezogenen Story, gibt es keine Marke."""
        with self.als(None):
            self.ok(planung.zurueckstellen_mensch("gruender", self.p, self.k1, GRUND))
        self.assertNotIn("nach_start", self.letzter("planung.zurueckstellen")["daten"])
        self.planung_freigeben(self.p)
        with kern.transaktion() as db:
            db.execute("DELETE FROM kriterium_zurueckgestellt")
        with self.als(None):
            self.ok(planung.zurueckstellen_mensch("gruender", self.p, self.k1, GRUND))
        self.assertNotIn("nach_start", self.letzter("planung.zurueckstellen")["daten"])
        self.assertEqual(self.abnehmen()["zurueckstellungen"],
                         {"liste": [{"planung": self.p, "kriterium": self.k1, "nach_start": False}], "nach_start": 0})

    def test_s488_befund_3_nach_start_auch_wenn_die_gezogene_story_verworfen_ist(self):
        """Befund 3 (MP-c-R18): Gestartet ist die Planung, sobald je eine Story gezogen wurde. Ist die einzige gezogene Story danach verworfen, bleibt eine
        spätere Zurückstellung eine nach dem Start: Kette mit `nach_start`, Zielabnahme zählt sie."""
        self.planung_freigeben(self.p)
        with kern.transaktion() as db:
            db.execute("UPDATE eintraege SET fence = 1, status = 'verworfen' WHERE id = ?", (self.s,))
        with self.als(None):
            self.ok(planung.zurueckstellen_mensch("gruender", self.p, self.k1, GRUND))
        self.assertIs(self.letzter("planung.zurueckstellen")["daten"].get("nach_start"), True)
        with kern.transaktion() as db:
            db.execute("UPDATE eintraege SET status = 'abgenommen' WHERE id = ?", (self.f,))
        with self.als(None):
            antwort = self.ok(backlog.ziel_abnehmen_mensch("gruender", self.z, trotz=True, grund="Folgeziel"))
        self.assertEqual(antwort["zurueckstellungen"], {"liste": [{"planung": self.p, "kriterium": self.k1, "nach_start": True}], "nach_start": 1})

    def test_zielabnahme_ohne_zurueckstellung_bleibt(self):
        self.planung_freigeben(self.p)
        self.assertNotIn("zurueckstellungen", self.abnehmen())

    def test_vormerkung_wirkt_transitiv_auf_das_feature_kriterium(self):
        """Das Feature-Kriterium trägt nur das vorgemerkte k1 und braucht darum keine Story; ohne Vormerkung fehlt sie."""
        with kern.transaktion() as db:
            db.execute("DELETE FROM kriterium_traeger WHERE eintrag = ?", (self.s,))
        code = f"{self.f}:f1"
        self.assertIn(f"featurekriterium_ohne_traeger:{code}", self.nein(self.antrag(self.p), "abdeckung_fehlt")["daten"]["luecken"])
        self.ok(self.stellen([self.eintrag(traeger=[code])]))


class Negativ(Zurueckstellungen):
    def test_ohne_begruendung_verweigert(self):
        for falsch in ({"kriterium": self.k1}, self.eintrag(""), self.eintrag("  \n"), self.eintrag(None), self.eintrag(7)):
            with self.subTest(eintrag=falsch):
                antwort = self.nein(self.stellen([falsch]), "zurueckstellung_ohne_begruendung")
                self.assertEqual(antwort["daten"]["kriterien"], [self.k1])
        self.assertEqual(self.planung_von(self.z)["status"], "vorlage")

    def test_eingetragene_zurueckstellung_ohne_begruendung_verweigert(self):
        with kern.transaktion() as db:
            db.execute("INSERT INTO kriterium_zurueckgestellt (planung, kriterium, grund, mensch, ts) VALUES (?, ?, ' ', 'gruender', ?)",
                       (self.p, self.k1, kern.jetzt_iso()))
        self.nein(self.antrag(self.p), "zurueckstellung_ohne_begruendung")

    def test_form_und_kriterium(self):
        for liste, grund in (("k1", "zurueckstellungen_ungueltig"), ({}, "zurueckstellungen_ungueltig"), (["x"], "zurueckstellungen_ungueltig"),
                             ([self.eintrag(fremd=1)], "zurueckstellungen_ungueltig"),
                             ([{"kriterium": "k1", "grund": GRUND}], "kriterium_ungueltig"),
                             ([{"grund": GRUND}], "kriterium_ungueltig"),
                             ([{"kriterium": f"{self.f}:f1", "grund": GRUND}], "kriterium_nicht_in_planung"),
                             ([{"kriterium": f"{self.z}:k9", "grund": GRUND}], "kriterium_unbekannt"),
                             ([self.eintrag(), self.eintrag()], "zurueckstellung_doppelt"),
                             ([self.eintrag("x" * (planung.GO_TEXT_MAX + 1))], "text_zu_lang:grund")):
            with self.subTest(grund=grund, liste=str(liste)[:60]):
                self.nein(self.stellen(liste), grund)

    def test_anderer_grund_als_eingetragen(self):
        with self.als(None):
            self.ok(planung.zurueckstellen_mensch("gruender", self.p, self.k1, GRUND))
        self.nein(self.stellen([self.eintrag("anderer Grund")]), "zurueckstellung_grund_abweichend")

    def test_nur_gruender_im_terminal_macht_sie_wirksam(self):
        self.ohne_traeger()
        antrag = self.ok(self.stellen([self.eintrag()]))["id"]
        with self.als(None):
            self.nein(freigabe.erteilen(antrag, "sparring"), "nur_gruender")
            for weg in ("stab_sitzung", "vollmacht", "dauerauftrag", "chat"):
                with self.subTest(weg=weg), mock.patch.object(kern, "entscheidungsweg", lambda weg=weg: weg):
                    self.nein(freigabe.erteilen(antrag, "gruender"), "nur_gruender_terminal")
        self.assertEqual((self.zeilen(), self.planung_von(self.z)["status"]), ([], "beantragt"))

    def test_vormerkung_deckt_nur_ihr_kriterium(self):
        with kern.transaktion() as db:
            db.execute("DELETE FROM kriterium_traeger WHERE eintrag = ?", (self.s,))
        self.ohne_traeger()  # f1 trägt nichts mehr, ist nicht transitiv zurückgestellt und braucht weiter eine Story
        self.nein(self.stellen([self.eintrag()]), "abdeckung_fehlt")


class ExternOhneKante(Zurueckstellungen):
    """Befund 1 (R-18 Teil b, A-12): Ein externes Zielkriterium ohne Kante sperrt über Regel L6 des Plan-Linters (`extern_ohne_kante`). Die Zurückstellung im
    Planantrag deckt es schon in der Prüfung genau dieses Antrags, denn `antrag_pruefen` gibt dem Tor die Liste als vorgemerkt mit; eingetragen ist sie
    erst mit der Erteilung. Geprüft auf dem echten Weg über `freigabe_anfragen`, nur mit L6 und Testwerten für Tor und Schwere (keine Werte der Firma)."""

    def setUp(self):
        super().setUp()
        from test_b_k4_planlinter import nur, ohne_befundregeln, testdaten
        import planlinter
        for patch in (mock.patch.object(planlinter, "laden", return_value=testdaten("L6")), nur("L6"), ohne_befundregeln(),
                      mock.patch.object(planlinter, "_graph", return_value={"knoten": [], "kanten": []})):  # der Graph ist nicht der Gegenstand
            patch.start()
            self.addCleanup(patch.stop)
        with kern.transaktion() as db:
            db.execute("UPDATE planungen SET planlinter = 'pflicht' WHERE id = ?", (self.p,))  # die Planung entstand vor dem Patch, mit Tor aus
            db.execute("UPDATE kriterien SET messbar = 'Umsatz > 0, wie Z-99 zeigt' WHERE eintrag = ? AND schluessel = 'k1'", (self.z,))

    def test_s488_befund_1_extern_ohne_kante_sperrt_den_antrag(self):
        daten = self.nein(self.antrag(self.p), "planlinter_verstoss")["daten"]
        self.assertEqual([(e["regel"], e["code"], e["kennung"]) for e in daten["einwaende"]], [("L6", "extern_ohne_kante", self.k1)])
        self.assertEqual(self.planung_von(self.z)["status"], "vorlage")

    def test_s488_befund_1_zurueckstellung_im_antrag_deckt_extern_ohne_kante(self):
        self.ohne_traeger()
        antrag = self.ok(self.stellen([self.eintrag()]))["id"]
        self.assertEqual(self.zeilen(), [], "gedeckt allein durch die Liste des Antrags, nicht durch eine eingetragene Zurückstellung")
        with self.als(None):
            self.ok(freigabe.erteilen(antrag, "gruender"))  # auch die Wirkung der Freigabe läuft durch das Tor, dann mit der eingetragenen Zeile
        self.assertEqual(self.planung_von(self.z)["status"], "freigegeben")

    def test_s488_befund_1_zurueckstellung_deckt_nur_ihr_kriterium(self):
        """Gegenprobe: Eine Zurückstellung eines anderen Kriteriums lässt extern_ohne_kante an k1 stehen."""
        with kern.transaktion() as db:
            db.execute("UPDATE kriterien SET messbar = 'Umsatz > 0' WHERE eintrag = ? AND schluessel = 'k1'", (self.z,))
            db.execute("UPDATE kriterien SET messbar = 'Story abgenommen, wie Z-99 zeigt' WHERE eintrag = ? AND schluessel = 'f1'", (self.f,))
        self.ohne_traeger()
        daten = self.nein(self.stellen([self.eintrag()]), "planlinter_verstoss")["daten"]
        self.assertEqual([(e["code"], e["kennung"]) for e in daten["einwaende"]], [("extern_ohne_kante", f"{self.f}:f1")])


if __name__ == "__main__":
    unittest.main()
