"""S-448 (Z-38 A-k6, Träger k6-transitiv, R-18): Ein zurückgestelltes Kriterium eines Ziels oder Epics stellt transitiv jedes Kriterium von Feature und
Story zurück, das laut `kriterium_traeger` nur Zurückgestelltes trägt. Regression im Muster Z-30:k2 → F-98:k2: Ohne die Regel verlangt die Abdeckung für
das Feature-Kriterium weiter eine Story, obwohl sein Zielkriterium zurückgestellt ist."""

import unittest

from test_zielkette import Kette, TEXT  # setzt über hilfe den Suchpfad, darum vor backlog und planung

import backlog
import planung

MUSS = [{"schluessel": "k1", "messbar": "Muss: Umsatz > 0", "pruefart": "zahl"}, {"schluessel": "k2", "messbar": "Muss: Kunden > 0", "pruefart": "zahl"}]
FEATURE = (("f1", "Muss: trägt k1", "zahl", ""), ("f2", "Muss: trägt k2", "zahl", ""), ("f3", "Muss: trägt k1 und k2", "zahl", ""),
           ("f4", "Muss: trägt nichts", "zahl", ""))


class Transitiv(Kette):
    def aufbau(self):
        z = self.ziel(MUSS)
        p = self.planung_offen(2)
        f = self.feature(z, kriterien=FEATURE)
        for unten, oben in (("f1", "k1"), ("f2", "k2"), ("f3", "k1"), ("f3", "k2")):
            self.ok(self.traegt("einheit-a-po", f, unten, f"{z}:{oben}"))
        self.einheiten_fertig(p)
        return z, p, f

    def zurueck(self, p, kriterium):
        with self.als(None):
            self.ok(planung.zurueckstellen_mensch("gruender", p, kriterium, "trägt die Folgeplanung"))

    def transitiv(self, p):
        return {t["kriterium"]: t["ueber"] for t in self.lage(p)["zurueckgestellt_transitiv"]}

    def test_ohne_zurueckstellung_ist_nichts_transitiv_zurueckgestellt(self):
        z, p, f = self.aufbau()
        self.assertEqual(self.transitiv(p), {})
        self.assertIn(f"featurekriterium_ohne_traeger:{f}:f2", self.lage(p)["sperren"])

    def test_regression_zielkriterium_stellt_das_feature_kriterium_zurueck(self):
        z, p, f = self.aufbau()
        self.zurueck(p, f"{z}:k2")
        self.assertEqual(self.transitiv(p), {f"{f}:f2": [f"{z}:k2"]})
        sperren = self.lage(p)["sperren"]
        self.assertNotIn(f"featurekriterium_ohne_traeger:{f}:f2", sperren)
        # Negativ: Wer auch Aktives trägt oder nichts trägt, bleibt aktiv und gesperrt.
        for schluessel in ("f1", "f3", "f4"):
            self.assertIn(f"featurekriterium_ohne_traeger:{f}:{schluessel}", sperren)

    def test_ueber_feature_und_story_hinweg(self):
        z, p, f = self.aufbau()
        nur, beide = self.story(f), self.story(f)
        self.ok(self.traegt("a1-po", nur, "s1", f"{f}:f2"))
        self.ok(self.traegt("a1-po", beide, "s1", f"{f}:f2"))
        self.ok(self.traegt("a1-po", beide, "s1", f"{f}:f1"))
        self.zurueck(p, f"{z}:k2")
        self.assertEqual(self.transitiv(p), {f"{f}:f2": [f"{z}:k2"], f"{nur}:s1": [f"{z}:k2"]})

    def test_beide_zielkriterien_zurueck_nennt_beide_wurzeln(self):
        z, p, f = self.aufbau()
        self.zurueck(p, f"{z}:k1")
        self.zurueck(p, f"{z}:k2")
        self.assertEqual(self.transitiv(p), {f"{f}:f1": [f"{z}:k1"], f"{f}:f2": [f"{z}:k2"], f"{f}:f3": sorted([f"{z}:k1", f"{z}:k2"])})

    def test_die_vorlage_zeigt_die_transitiv_zurueckgestellten(self):
        z, p, f = self.aufbau()
        self.zurueck(p, f"{z}:k2")
        with self.als("stabs-agent"):
            abdeckung = self.ok(planung.planung_lesen(p))["abdeckung"]
        self.assertEqual(abdeckung["zurueckgestellt_transitiv"], [{"kriterium": f"{f}:f2", "ueber": [f"{z}:k2"]}])

    def test_epic_kriterium_wirkt_wie_ein_zielkriterium(self):
        z = self.ziel(MUSS)
        with self.als(None):
            epic = self.ok(backlog.epic_anlegen_mensch("gruender", z, kriterien=[{"schluessel": "e1", "messbar": "Muss: Kunden kommen wieder",
                                                                              "pruefart": "zahl"}], **TEXT))["id"]
        p = self.planung_offen(2)
        f = self.feature(epic, kriterien=(("f1", "Muss: trägt e1", "zahl", ""),))
        self.ok(self.traegt("einheit-a-po", f, "f1", f"{epic}:e1"))
        self.zurueck(p, f"{epic}:e1")
        self.assertEqual(self.transitiv(p), {f"{f}:f1": [f"{epic}:e1"]})
        self.assertNotIn(f"featurekriterium_ohne_traeger:{f}:f1", self.lage(p)["sperren"])


if __name__ == "__main__":
    unittest.main()
