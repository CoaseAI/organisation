"""S-695 (Z-38 A-k6; k6-transitiv, A-k7): Die Zurückstellungsliste im Planantrag gleicht der Menge, die die Plattform aus `traegt` berechnet; ein Antrag mit
abweichender Liste wird verweigert."""
import json
import unittest
from unittest import mock

from test_zielkette import Kette  # setzt über hilfe den Suchpfad, darum vor freigabe, kern und planung

import freigabe
import kern
import planung

GRUND = "trägt erst die Folgeplanung"


class Abgleich(Kette):
    def setUp(self):
        super().setUp()
        self.z = self.ziel([{"schluessel": "k1", "messbar": "Muss: Umsatz > 0", "pruefart": "zahl"},
                            {"schluessel": "k2", "messbar": "Muss: Kunden > 0", "pruefart": "zahl"}])
        self.p = self.planung_offen(2)
        self.f = self.feature(self.z, kriterien=(("f1", "Muss: trägt k1", "zahl", ""), ("f2", "Muss: trägt k2", "zahl", ""),
                                                 ("f3", "Muss: trägt beide", "zahl", "")))
        for unten, oben in (("f1", "k1"), ("f2", "k2"), ("f3", "k1"), ("f3", "k2")):
            self.ok(self.traegt("einheit-a-po", self.f, unten, f"{self.z}:{oben}"))
        self.einheiten_fertig(self.p)
        self.nur, self.beide = self.story(self.f), self.story(self.f)
        for story, oben in ((self.nur, "f2"), (self.beide, "f1"), (self.beide, "f2"), (self.beide, "f3")):
            self.ok(self.traegt("a1-po", story, "s1", f"{self.f}:{oben}"))
        with self.als("a1-po"):
            sprint = self.ok(planung.sprint_anlegen(self.p, 1))["id"]
            for story in (self.nur, self.beide):
                self.ok(planung.story_einplanen(story, sprint))
        self.teams_fertig(self.p)
        self.k1, self.k2 = f"{self.z}:k1", f"{self.z}:k2"
        self.soll = [f"{self.f}:f2", f"{self.nur}:s1"]  # f3 und die zweite Story tragen auch Aktives

    def stellen(self, *liste):
        with self.als("stabs-agent"):
            return freigabe.freigabe_anfragen("planung", f"Planung {self.p}", "Probe", "keines", "ablehnen", "Vorlage",
                                              {"planung": self.p, "zurueckstellungen": list(liste)})

    def eintrag(self, kriterium=None, **mehr):
        return {"kriterium": kriterium or self.k2, "grund": GRUND, **mehr}

    def liste(self, antrag):
        with kern.lesen() as db:
            gegenstand = json.loads(db.execute("SELECT gegenstand FROM freigaben WHERE id = ?", (antrag,)).fetchone()["gegenstand"])
        return {z["kriterium"]: z["traeger"] for z in gegenstand["zurueckstellungen"]}

    def zurueck(self, kriterium):
        with self.als(None):
            self.ok(planung.zurueckstellen_mensch("gruender", self.p, kriterium, GRUND))

    def test_gleiche_liste_wird_angenommen_in_jeder_reihenfolge(self):
        antrag = self.ok(self.stellen(self.eintrag(traeger=list(reversed(sorted(self.soll))))))["id"]
        self.assertEqual(self.liste(antrag), {self.k2: sorted(self.soll)})

    def test_beide_zurueck_nennt_gemeinsame_traeger_bei_beiden(self):
        f, beide = self.f, f"{self.beide}:s1"
        soll = {self.k1: sorted([f"{f}:f1", f"{f}:f3", beide]), self.k2: sorted([f"{f}:f2", f"{f}:f3", f"{self.nur}:s1", beide])}
        antrag = self.ok(self.stellen(*(self.eintrag(k, traeger=t) for k, t in soll.items())))["id"]
        self.assertEqual(self.liste(antrag), soll)

    def test_ohne_liste_traegt_die_plattform_die_berechnete_ein(self):
        self.zurueck(self.k2)
        antrag = self.ok(self.antrag(self.p))["id"]
        self.assertEqual(self.liste(antrag), {self.k2: sorted(self.soll)})
        with kern.lesen() as db:
            transitiv = planung.vorlage(db, self.p)["abdeckung"]["zurueckgestellt_transitiv"]
        self.assertEqual([t["kriterium"] for t in transitiv], sorted(self.soll), "dieselbe Menge wie in der Abdeckung")

    def test_ohne_neue_zurueckstellung_erteilt_auch_das_sparring(self):
        self.zurueck(self.k2)
        antrag = self.ok(self.antrag(self.p))["id"]
        with self.als(None):
            self.ok(freigabe.erteilen(antrag, "sparring"))
        self.assertEqual(self.planung_von(self.z)["status"], "freigegeben")

    def test_negativ_nach_dem_antrag_zurueckgestellt_erteilt_nur_gruender_im_terminal(self):
        self.zurueck(self.k2)
        antrag = self.ok(self.antrag(self.p))["id"]
        self.zurueck(self.k1)  # steht nicht im Antrag und macht f3 und die zweite Story transitiv, also weicht auch k2 ab
        with self.als(None):
            antwort = self.nein(freigabe.erteilen(antrag, "sparring"), "zurueckstellungen_abweichend")
            self.assertEqual(antwort["daten"]["kriterien"], [self.k1, self.k2])
            for weg in ("stab_sitzung", "vollmacht", "dauerauftrag", "chat"):
                with self.subTest(weg=weg), mock.patch.object(kern, "entscheidungsweg", lambda weg=weg: weg):
                    self.nein(freigabe.erteilen(antrag, "gruender"), "zurueckstellungen_abweichend")
            self.assertEqual(self.planung_von(self.z)["status"], "beantragt")
            self.ok(freigabe.erteilen(antrag, "gruender"))
        self.assertEqual(self.planung_von(self.z)["status"], "freigegeben")
        self.assertEqual(self.letzter("freigabe.erteilen")["daten"]["zurueckstellungen_abweichend"], [self.k1, self.k2])

    def test_gleiche_liste_hinterlaesst_keine_abweichung_in_der_kette(self):
        antrag = self.ok(self.stellen(self.eintrag(traeger=self.soll)))["id"]
        with self.als(None):
            self.ok(freigabe.erteilen(antrag, "gruender"))
        self.assertNotIn("zurueckstellungen_abweichend", self.letzter("freigabe.erteilen")["daten"])

    def test_negativ_abweichende_traeger_verweigert(self):
        fremd = f"{self.f}:f1"
        for traeger in ([], self.soll[:1], [*self.soll, fremd], [fremd], [*self.soll, self.soll[0]], "f2", None, [1], [[]]):
            with self.subTest(traeger=traeger):
                antwort = self.nein(self.stellen(self.eintrag(traeger=traeger)), "traeger_abweichend")
                self.assertEqual(antwort["daten"]["soll"], [{"kriterium": self.k2, "traeger": sorted(self.soll)}])
        self.nein(self.stellen(self.eintrag()), "traeger_abweichend")  # ohne Träger, obwohl es welche gibt
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM freigaben WHERE art = 'planung'").fetchone()[0], 0)
        self.assertEqual(self.planung_von(self.z)["status"], "vorlage")

    def test_negativ_eingetragene_zurueckstellung_fehlt_in_der_liste(self):
        self.zurueck(self.k2)
        for liste in ((), (self.eintrag(self.k1, traeger=[]),)):
            with self.subTest(liste=liste):
                antwort = self.nein(self.stellen(*liste), "zurueckstellungen_abweichend")
                self.assertEqual(antwort["daten"]["fehlt"], [self.k2])

    def test_negativ_geaenderte_zuordnung_aendert_die_menge(self):
        with kern.transaktion() as db:
            db.execute("DELETE FROM kriterium_traeger WHERE eintrag = ? AND schluessel = 'f3' AND traeger = ?", (self.f, self.k1))
        self.nein(self.stellen(self.eintrag(traeger=self.soll)), "traeger_abweichend")
        antrag = self.ok(self.stellen(self.eintrag(traeger=[*self.soll, f"{self.f}:f3"])))["id"]
        self.assertEqual(self.liste(antrag), {self.k2: sorted([*self.soll, f"{self.f}:f3"])})


class Altbestand(Kette):
    """Eine eingetragene Zurückstellung, deren Ziel nicht mehr in der Planung ist, sperrt keine Liste und steht in keinem Antrag."""

    def test_entferntes_ziel(self):
        z, weg = self.ziel(), self.ziel()
        p = self.planung_offen(2)
        with self.als(None):
            self.ok(planung.zurueckstellen_mensch("gruender", p, f"{weg}:k1", GRUND))
            self.ok(planung.entfernen_mensch("gruender", p, weg))
        f = self.feature(z)
        self.ok(self.traegt("einheit-a-po", f, "f1", f"{z}:k1"))
        self.einheiten_fertig(p)
        s = self.story(f)
        self.ok(self.traegt("a1-po", s, "s1", f"{f}:f1"))
        with self.als("a1-po"):
            self.ok(planung.story_einplanen(s, self.ok(planung.sprint_anlegen(p, 1))["id"]))
        self.teams_fertig(p)
        with kern.lesen() as db:
            self.assertEqual(planung.antrag_pruefen(db, p), [])
            self.assertEqual(planung.antrag_pruefen(db, p, []), [])
            eintrag = {"kriterium": f"{z}:k1", "grund": GRUND, "traeger": [f"{f}:f1", f"{s}:s1"]}
            self.assertEqual(planung.antrag_pruefen(db, p, [eintrag]), [eintrag])
            with self.assertRaises(kern.Verweigert) as fang:
                planung.antrag_pruefen(db, p, [{"kriterium": f"{weg}:k1", "grund": GRUND}])
        self.assertEqual(fang.exception.grund, "kriterium_nicht_in_planung")
        antrag = self.ok(self.antrag(p))["id"]
        with kern.lesen() as db:
            gegenstand = json.loads(db.execute("SELECT gegenstand FROM freigaben WHERE id = ?", (antrag,)).fetchone()["gegenstand"])
        self.assertNotIn("zurueckstellungen", gegenstand)
        with self.als(None):
            self.ok(freigabe.erteilen(antrag, "sparring"))


if __name__ == "__main__":
    unittest.main()
