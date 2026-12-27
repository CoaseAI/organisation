"""S-412 (H-9, A-k21): Prädikate als Daten. Je Prädikat ein Test und ein Negativtest; die Fälle stehen hier von Hand, nicht aus den Daten abgeleitet."""
import copy
import unittest
from unittest import mock

from hilfe import PLATTFORMEN_ORDNER  # noqa: F401  (setzt sys.path)

import kern
import praedikate
import uebergaenge
import uebergaenge_warten

JETZT = "2026-11-26T10:00:00+00:00"
FRUEHER = "2026-11-26T09:59:59+00:00"
SPAETER = "2026-11-26T10:00:01+00:00"
CLAIM = {"status": "gezogen", "bericht_fertig": False, "claim_ablauf": FRUEHER, "jetzt": JETZT}
ZIEHBAR = {"planung_status": "freigegeben", "vorgaenger_offen": 0, "abhaengigkeit_offen": 0, "aussenschritt_offen": False, "team_eingeschraenkt": False,
           "angehalten": False}
EINHEITEN = {"ziele_nicht_am_ende": 1, "einheiten_ohne_fertig": 0, "ziele_ohne_feature": 0, "p2_offen": 0, "abdeckung_rueckhalt": False}
TEAMS = {"teams_planend": 1, "teams_ohne_fertig": 0, "p2_offen": 0}
ZWEITE = {"rote_iterationen": 2, "impuls_gegeben": False}
DRITTE = {"rote_iterationen": 3, "impuls_gegeben": True, "wechsel_moeglich": True}


def _status(*werte):
    return [{"status": w} for w in werte]


def _je_abweichung(basis, **abweichungen):
    """Je Abweichung ein Fall, der sich in genau diesem Fakt von der Basis unterscheidet."""
    return [dict(basis, **{k: v}) for k, v in abweichungen.items()]


# Name -> (Fakten, bei denen das Prädikat gilt, Fakten, bei denen es nicht gilt)
FAELLE = {
    "story_am_ende": (_status("abgenommen", "verworfen", "onhold"), _status("entwurf", "bereit", "gezogen", "in_arbeit", "geprueft_team", "geprueft_aussen", "zurueck")),
    "story_in_arbeit_beim_claim": (_status("gezogen", "in_arbeit"), _status("bereit", "zurueck", "geprueft_team", "abgenommen")),
    "ziel_am_ende": (_status("abgenommen", "verworfen", "onhold"), _status("entwurf", "bereit")),
    "ziel_ohne_laufende_planung": ([{"laufende_planungen": 0}], [{"laufende_planungen": 1}]),
    "planung_am_ende": (_status("abgeschlossen", "verworfen", "onhold"), _status("impuls", "einheiten", "teams", "vorlage", "beantragt", "freigegeben")),
    "aussenschritt_wartet": (_status("anfrage", "in_arbeit"), _status("abgeschlossen", "abgelehnt")),
    "freigabe_wartet": (_status("offen"), _status("erteilt", "abgelehnt")),
    "termin_wartet": (_status("angefragt", "laeuft"), _status("beendet")),
    "claim_abgelaufen": ([CLAIM, dict(CLAIM, status="in_arbeit"), dict(CLAIM, claim_ablauf=JETZT)],
                         _je_abweichung(CLAIM, status="bereit", bericht_fertig=True, claim_ablauf=SPAETER)),
    "story_ziehbar": ([ZIEHBAR], _je_abweichung(ZIEHBAR, planung_status="vorlage", vorgaenger_offen=1, abhaengigkeit_offen=1, aussenschritt_offen=True,
                                                team_eingeschraenkt=True, angehalten=True) + [dict(ZIEHBAR, planung_status="")]),
    "ohne_offenen_einwand": ([{"einwaende_offen": 0}], [{"einwaende_offen": 1}]),
    "einheiten_vollstaendig": ([EINHEITEN], _je_abweichung(EINHEITEN, ziele_nicht_am_ende=0, einheiten_ohne_fertig=1, ziele_ohne_feature=1,
                                                           p2_offen=1, abdeckung_rueckhalt=True)),
    "teams_vollstaendig": ([TEAMS], _je_abweichung(TEAMS, teams_planend=0, teams_ohne_fertig=1, p2_offen=1)),
    "naechste_etappe_faellig": ([{"aktive_etappe_gehalten": False, "weitere_etappen": 1}],
                                [{"aktive_etappe_gehalten": True, "weitere_etappen": 1}, {"aktive_etappe_gehalten": False, "weitere_etappen": 0}]),
    "letzte_etappe_beendet": ([{"aktive_etappe_gehalten": False, "weitere_etappen": 0}],
                              [{"aktive_etappe_gehalten": True, "weitere_etappen": 0}, {"aktive_etappe_gehalten": False, "weitere_etappen": 1}]),
    "alle_ziele_am_ende": ([{"ziele": 2, "ziele_nicht_am_ende": 0}], [{"ziele": 0, "ziele_nicht_am_ende": 0}, {"ziele": 2, "ziele_nicht_am_ende": 1}]),
    "offene_ziele_wieder_bereit": ([{"ziele_nicht_am_ende": 1, "ziele_weder_bereit_noch_am_ende": 0}],
                                   [{"ziele_nicht_am_ende": 0, "ziele_weder_bereit_noch_am_ende": 0}, {"ziele_nicht_am_ende": 2, "ziele_weder_bereit_noch_am_ende": 1}]),
    "ohne_ziele": ([{"ziele": 0}], [{"ziele": 1}]),
    "ohne_gezogene_story": ([{"gezogene_stories": 0}], [{"gezogene_stories": 1}]),
    "erste_iteration_rot": ([{"rote_iterationen": 1}], [{"rote_iterationen": 0}, {"rote_iterationen": 2}]),
    "zweite_iteration_rot_ohne_impuls": ([ZWEITE], _je_abweichung(ZWEITE, rote_iterationen=1, impuls_gegeben=True)),
    "zweite_iteration_rot_mit_impuls": ([dict(ZWEITE, impuls_gegeben=True)],
                                        [ZWEITE, dict(ZWEITE, impuls_gegeben=True, rote_iterationen=3)]),
    "dritte_iteration_rot_wechsel_moeglich": ([DRITTE, dict(DRITTE, rote_iterationen=4)],
                                              _je_abweichung(DRITTE, rote_iterationen=2, impuls_gegeben=False, wechsel_moeglich=False)),
    "dritte_iteration_rot_ohne_wechsel": ([dict(DRITTE, wechsel_moeglich=False)],
                                          _je_abweichung(dict(DRITTE, wechsel_moeglich=False), rote_iterationen=2, impuls_gegeben=False, wechsel_moeglich=True)),
    "gruender_ueberstimmt_sparring": ([{"entschieden_durch": "sparring", "entscheider": "gruender"}],
                                  [{"entschieden_durch": "gruender", "entscheider": "gruender"}, {"entschieden_durch": "sparring", "entscheider": "sparring"},
                                   {"entschieden_durch": "gruender", "entscheider": "sparring"}, {"entschieden_durch": "", "entscheider": "gruender"}]),
}


def _positiv(name):
    def test(self):
        for fakten in FAELLE[name][0]:
            self.assertIs(praedikate.gilt(name, fakten), True, fakten)
    test.__doc__ = f"{name} gilt."
    return test


def _negativ(name):
    def test(self):
        for fakten in FAELLE[name][1]:
            self.assertIs(praedikate.gilt(name, fakten), False, fakten)
    test.__doc__ = f"{name} gilt nicht."
    return test


class JePraedikat(unittest.TestCase):
    """Je Prädikat `test_gilt_<name>` und `test_negativ_<name>` (unten erzeugt)."""


for _name in FAELLE:
    setattr(JePraedikat, f"test_gilt_{_name}", _positiv(_name))
    setattr(JePraedikat, f"test_negativ_{_name}", _negativ(_name))


class Abdeckung(unittest.TestCase):
    def test_je_praedikat_ein_test_und_ein_negativtest(self):
        self.assertEqual(set(FAELLE), set(praedikate.laden()["praedikate"]))
        for name, (gut, schlecht) in FAELLE.items():
            self.assertTrue(gut and schlecht, name)

    def test_jeder_fakt_wird_gebraucht(self):
        gebraucht = {k for gut, schlecht in FAELLE.values() for fakten in gut + schlecht for k in fakten}
        self.assertEqual(gebraucht, set(praedikate.laden()["fakten"]))


class Tabellen(unittest.TestCase):
    def test_definitionen_gueltig(self):
        self.assertEqual(praedikate.definitionsfehler(), [])

    def test_keine_undefinierten_praedikate(self):
        self.assertEqual(praedikate.undefinierte(), [])

    def test_negativ_undefiniertes_praedikat_wird_gemeldet(self):
        daten = praedikate.laden()
        del daten["praedikate"]["ohne_gezogene_story"]
        with mock.patch.object(praedikate, "laden", return_value=daten):
            self.assertEqual({n for _, n in praedikate.undefinierte()}, {"ohne_gezogene_story"})

    def test_jedes_praedikat_wird_genutzt(self):
        daten = praedikate.laden()["praedikate"]
        genutzt = {n for _, n in praedikate.tabellen_verweise()} | {n for p in daten.values() for n in praedikate._verweise(p["ausdruck"])}
        self.assertEqual(set(daten) - genutzt, set())

    def test_ende_praedikat_stimmt_mit_der_tabelle(self):
        for ebene in uebergaenge.EBENEN:
            tabelle = uebergaenge.laden()[ebene]
            for zustand in tabelle["zustaende"]:
                self.assertEqual(praedikate.gilt(tabelle["ende_praedikat"], {"status": zustand}), zustand in tabelle["ende"], (ebene, zustand))

    def test_warten_praedikat_stimmt_mit_der_tabelle(self):
        for name, tabelle in uebergaenge_warten.laden()["tabellen"].items():
            for zustand, z in tabelle["zustaende"].items():
                self.assertEqual(praedikate.gilt(tabelle["warten_praedikat"], {"status": zustand}), z["warten"], (name, zustand))

    def test_zeilen_mit_bedingung_nennen_sie(self):
        """Jede Zeile, deren Quelle eine Bedingung in Klammern „nur ohne …“ oder „abgelaufen“ nennt, hat ein Feld wenn."""
        for ebene in uebergaenge.EBENEN:
            for z in uebergaenge.zeilen(ebene):
                if "(nur " in z["quelle"] or "(abgelaufen)" in z["quelle"]:
                    self.assertTrue(z.get("wenn"), z)


class Verweigerungen(unittest.TestCase):
    def _grund(self, *args):
        with self.assertRaises(kern.Verweigert) as r:
            praedikate.gilt(*args)
        return r.exception.grund

    def test_negativ_unbekanntes_praedikat(self):
        self.assertEqual(self._grund("gibt_es_nicht", {}), "praedikat_unbekannt")

    def test_negativ_fehlender_fakt(self):
        self.assertEqual(self._grund("ohne_ziele", {}), "fakt_fehlt")

    def test_negativ_fehlender_fakt_hinter_falschem_teil(self):
        self.assertEqual(self._grund("claim_abgelaufen", {"status": "bereit", "bericht_fertig": False, "jetzt": JETZT}), "fakt_fehlt")

    def test_negativ_falscher_typ(self):
        for name, fakten in (("ohne_ziele", {"ziele": False}), ("ohne_ziele", {"ziele": "0"}), ("ohne_ziele", {"ziele": -1}),
                             ("story_am_ende", {"status": None}), ("claim_abgelaufen", dict(CLAIM, bericht_fertig=0)),
                             ("claim_abgelaufen", dict(CLAIM, claim_ablauf=None)), ("claim_abgelaufen", dict(CLAIM, claim_ablauf="bald"))):
            with self.subTest(fakten=fakten):
                self.assertEqual(self._grund(name, fakten), "fakt_typ_falsch")

    def test_negativ_ungueltige_definition(self):
        basis = praedikate.laden()
        for ausdruck in ({"alle": []}, {"fakt": "ziele", "kleiner": 1}, {"fakt": "unbekannt", "gleich": 0}, {"fakt": "ziele", "gleich": False},
                         {"fakt": "status", "in": []}, {"fakt": "claim_ablauf", "spaetestens": "status"}, {"fakt": "ziele", "gleich": 0, "mindestens": 1},
                         {"praedikat": "gibt_es_nicht"}, {"praedikat": "ohne_ziele"}, "ziele == 0"):
            with self.subTest(ausdruck=ausdruck):
                daten = copy.deepcopy(basis)
                daten["praedikate"]["ohne_ziele"]["ausdruck"] = ausdruck
                self.assertTrue(praedikate.definitionsfehler(daten))
                self.assertEqual(self._grund("ohne_ziele", {"ziele": 0}, daten), "praedikat_ungueltig")

    def test_negativ_art_bedeutung_quelle_und_typ(self):
        for feld, wert in (("art", "regel"), ("bedeutung", ""), ("quelle", "")):
            daten = praedikate.laden()
            daten["praedikate"]["ohne_ziele"][feld] = wert
            self.assertTrue(praedikate.definitionsfehler(daten), feld)
        daten = praedikate.laden()
        daten["fakten"]["ziele"]["typ"] = "liste"
        self.assertTrue(praedikate.definitionsfehler(daten))


if __name__ == "__main__":
    unittest.main()
