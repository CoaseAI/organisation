"""S-864 (Z-44, P2-Weckweg): Die Zeile `p2_beitrag` steht in Weck-Tabelle und weckregeln. Mit P2 und Schalter `beitraege` an weckt der Takt je fehlendem
Beitrag genau den Beitragenden; ist einer der beiden aus, ändert sich nichts; `weckregel_ohne_zeile` für `p2_beitrag` kommt nie vor.
Stand: neu committet, damit die Vollmessung nach dem Infrastruktur-Flake ML-4161 am neuen Commit wiederholt werden kann."""
import test_s564_rechte as basis

import kern
import p2_werkzeuge
import takt
import weckregeln


class Z44P2Weckweg(basis.S564Test):
    def uebersprungen(self):
        with self.liste():
            return [u for u in takt.faellige_arbeit()[1] if u.get("regel") == p2_werkzeuge.ART]

    def takt_arbeit(self):
        with self.liste():
            return {a["gegenstand"]: a for a in takt.faellige_arbeit()[0] if a["art"] == p2_werkzeuge.ART}

    def test_zeile_und_regel_stehen(self):
        self.assertIsNone(weckregeln.hindernis(kern.modell(), p2_werkzeuge.ART))
        self.assertEqual(weckregeln.zeile(kern.modell(), p2_werkzeuge.ART)["wer"], "beitragender")

    def test_beides_an_weckt_genau_die_beitragenden(self):
        feature, p = self.planung_mit_feature()
        self.ein("beitraege")
        soll = {agent for _, agent in self.pflicht(feature)}
        self.assertTrue(soll)
        self.assertEqual(set(self.takt_arbeit()), {f"{p}:{agent}" for agent in soll})
        self.assertEqual({a["agent"] for a in self.takt_arbeit().values()}, soll)
        self.assertEqual(self.uebersprungen(), [], "weckregel_ohne_zeile kommt 0-mal vor")

    def test_ein_gegebener_beitrag_weckt_den_beitragenden_nicht_mehr(self):
        feature, p = self.planung_mit_feature()
        self.ein("beitraege")
        vorher = set(self.geweckt())
        agent = sorted(vorher)[0]
        with self.liste():
            self.ok(self.beitrag(agent, p, feature))
        self.assertEqual(set(self.geweckt()), vorher - {agent})
        self.assertEqual(self.uebersprungen(), [])

    def test_schalter_aus_aendert_nichts(self):
        feature, p = self.planung_mit_feature()
        self.assertEqual(self.takt_arbeit(), {})
        self.assertEqual(self.uebersprungen(), [])

    def test_ohne_positivliste_keine_arbeit_und_kein_uebersprung(self):
        """BF-471: Schalter an, P2 an, aber ohne Zeile p2_beitrag_abgeben weckt der Takt niemanden (fail-closed wie das Werkzeug).

        Gegenprobe im selben Test: mit der Positivliste (self.liste()) wird geweckt."""
        feature, p = self.planung_mit_feature()
        self.ein("beitraege")
        self.assertTrue(self.takt_arbeit(), "Gegenprobe: mit Positivliste wird geweckt")
        arbeit, aus = takt.faellige_arbeit()
        self.assertEqual([a for a in arbeit if a["art"] == p2_werkzeuge.ART], [])
        self.assertEqual([u for u in aus if u.get("regel") == p2_werkzeuge.ART], [])

    def test_p2_aus_aendert_nichts(self):
        feature, p = self.planung_mit_feature()
        self.ein("beitraege")
        self.schalten("aus")
        self.assertEqual(self.takt_arbeit(), {})
        self.assertEqual(self.uebersprungen(), [])
