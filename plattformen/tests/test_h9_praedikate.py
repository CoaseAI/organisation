"""S-625 (H-9, A-k21): die 7 Prädikate als Daten. Je Zeile ein Test und ein Negativtest; die Fälle stehen hier von Hand, nicht aus den Daten abgeleitet."""
import unittest

from hilfe import PLATTFORMEN_ORDNER  # noqa: F401  (setzt sys.path)

import aussen
import freigabe
import h9_praedikate as h9
import kern
import praedikate

SCHEITERT = {"runde": 4, "runde_gescheitert": True}
# Zeile mit Rechenregel -> (Fakten, bei denen sie gilt, Fakten, bei denen sie nicht gilt)
REGELN = {
    "nicht_umsetzbar_kreis": ([{"abhaengigkeit_kreise": 1}, {"abhaengigkeit_kreise": 2}], [{"abhaengigkeit_kreise": 0}]),
    "nicht_umsetzbar_richtwert": ([{"richtwert": 11, "budget_b": 10}], [{"richtwert": 10, "budget_b": 10}, {"richtwert": 9, "budget_b": 10}]),
    "nicht_umsetzbar_k10_luecke": ([{"k10_luecken_ohne_ausweg": 1}], [{"k10_luecken_ohne_ausweg": 0}]),
    "gruender_freigabeart": ([{"freigabeart": a} for a in ("architekt", "organisation", "kriterium")],
                             [{"freigabeart": a} for a in ("ziel", "planung", "budget", "")]),
    "gruender_wirkung_aussen": ([{"wirkung": w} for w in ("veroeffentlichung", "kundenkontakt", "zahlung", "merge")], [{"wirkung": "keine"}]),
    "betrifft_feature": ([{"feature_felder_geaendert": 1}], [{"feature_felder_geaendert": 0}]),
    "betrifft_andere_einheit": ([{"kanten_ueber_einheitsgrenze": 1}], [{"kanten_ueber_einheitsgrenze": 0}]),
    "scheitert_runde_4": ([SCHEITERT, dict(SCHEITERT, runde=5)], [dict(SCHEITERT, runde=3), dict(SCHEITERT, runde_gescheitert=False)]),
    "impulsgeber_eingebunden": ([{"schritte_ohne_impulsgeber": 0}], [{"schritte_ohne_impulsgeber": 1}]),
    "verschieben_erlaubt": ([{"verschiebungen": 0}], [{"verschiebungen": 1}, {"verschiebungen": 2}]),
}
# Zeile mit Wahl -> (Rolle, Code)
WAHLEN = {
    "konkurrierendes_ziel": ("Stab", "h9.konkurrierendes_ziel"),
    "konflikt_zwischen_teams": ("E-PO", "h9.teamkonflikt"),
    "erste_passende_rolle": ("T-PO", "h9.rolle_gewaehlt"),
}


def _zeile(daten, kennung):
    return next(z for z in daten["praedikate"] if z["id"] == kennung)


class Basis(unittest.TestCase):
    def _grund(self, funktion, *args):
        with self.assertRaises(kern.Verweigert) as r:
            funktion(*args)
        return r.exception.grund

    def _verweigert(self, daten, fehler):
        self.assertIn(fehler, h9.tabellenfehler(daten))
        self.assertEqual(self._grund(h9.pruefen, daten), "h9_ungueltig")


def _regel_positiv(name):
    def test(self):
        for fakten in REGELN[name][0]:
            self.assertIs(h9.gilt(name, fakten), True, fakten)
    test.__doc__ = f"{name} gilt."
    return test


def _regel_negativ(name):
    def test(self):
        for fakten in REGELN[name][1]:
            self.assertIs(h9.gilt(name, fakten), False, fakten)
    test.__doc__ = f"{name} gilt nicht."
    return test


def _wahl_positiv(name):
    def test(self):
        rolle, code = WAHLEN[name]
        self.assertEqual(h9.wahl_pruefen(name, rolle, code)["id"], name)
        self.assertEqual(self._grund(h9.gilt, name, {}), "wahl_nicht_berechenbar")
    test.__doc__ = f"{name}: Die benannte Rolle wählt mit ihrem Code, berechnet wird nichts."
    return test


def _wahl_negativ(name):
    def test(self):
        rolle, code = WAHLEN[name]
        fremd = next(r for r in h9.ROLLEN if r != rolle)
        self.assertEqual(self._grund(h9.wahl_pruefen, name, fremd, code), "rolle_falsch")
        self.assertEqual(self._grund(h9.wahl_pruefen, name, rolle, "h9.gibt_es_nicht"), "code_falsch")
        for feld in ("rolle", "code"):
            daten = h9.laden()
            del _zeile(daten, name)["wahl"][feld]
            self._verweigert(daten, f"{name}: wahl_ungueltig")
    test.__doc__ = f"{name}: Eine fremde Rolle, ein fremder Code und eine Wahl ohne Rolle oder Code werden verweigert."
    return test


class JeZeile(Basis):
    """Je Zeile `test_gilt_<id>` und `test_negativ_<id>` (unten erzeugt)."""


for _name in REGELN:
    setattr(JeZeile, f"test_gilt_{_name}", _regel_positiv(_name))
    setattr(JeZeile, f"test_negativ_{_name}", _regel_negativ(_name))
for _name in WAHLEN:
    setattr(JeZeile, f"test_gilt_{_name}", _wahl_positiv(_name))
    setattr(JeZeile, f"test_negativ_{_name}", _wahl_negativ(_name))


class Abdeckung(Basis):
    def test_tabelle_gueltig(self):
        self.assertEqual(h9.tabellenfehler(), [])

    def test_je_zeile_ein_test_und_ein_negativtest(self):
        zeilen = h9.pruefen()
        self.assertEqual({z["id"] for z in zeilen if "regel" in z}, set(REGELN))
        self.assertEqual({z["id"]: (z["wahl"]["rolle"], z["wahl"]["code"]) for z in zeilen if "wahl" in z}, WAHLEN)
        for name, (gut, schlecht) in REGELN.items():
            self.assertTrue(gut and schlecht, name)

    def test_nummern_wie_in_der_vorgabe(self):
        je_nummer = {}
        for z in h9.pruefen():
            je_nummer.setdefault(z["nummer"], set()).add(z["id"])
        self.assertEqual(je_nummer, {
            1: {"nicht_umsetzbar_kreis", "nicht_umsetzbar_richtwert", "nicht_umsetzbar_k10_luecke"},
            2: {"gruender_freigabeart", "gruender_wirkung_aussen"},
            3: {"betrifft_feature", "betrifft_andere_einheit"},
            4: {"konkurrierendes_ziel", "konflikt_zwischen_teams"},
            5: {"erste_passende_rolle"},
            6: {"scheitert_runde_4", "impulsgeber_eingebunden"},
            7: {"verschieben_erlaubt"},
        })

    def test_jeder_fakt_und_code_wird_gebraucht(self):
        daten = h9.laden()
        self.assertEqual({k for gut, schlecht in REGELN.values() for fakten in gut + schlecht for k in fakten}, set(daten["fakten"]))
        self.assertEqual({code for _, code in WAHLEN.values()}, set(daten["codes"]))

    def test_gruender_werte_wie_in_der_plattform(self):
        daten = h9.laden()
        self.assertEqual(_zeile(daten, "gruender_freigabeart")["regel"]["in"], list(freigabe.NUR_GRUENDER_ERTEILT))
        self.assertEqual(_zeile(daten, "gruender_wirkung_aussen")["regel"]["in"], [w for w in aussen.WIRKUNGEN if w != "keine"])


class Verweigerungen(Basis):
    def test_negativ_fehlende_nummer(self):
        for nummer in h9.NUMMERN:
            with self.subTest(nummer=nummer):
                daten = h9.laden()
                daten["praedikate"] = [z for z in daten["praedikate"] if z["nummer"] != nummer]
                self._verweigert(daten, f"tabelle: nummer_fehlt:{nummer}")

    def test_negativ_zeile_ohne_regel_und_ohne_wahl(self):
        for kennung in [*REGELN, *WAHLEN]:
            with self.subTest(zeile=kennung):
                daten = h9.laden()
                zeile = _zeile(daten, kennung)
                zeile.pop("regel", None)
                zeile.pop("wahl", None)
                self._verweigert(daten, f"{kennung}: weder_regel_noch_wahl")

    def test_negativ_regel_und_wahl(self):
        daten = h9.laden()
        _zeile(daten, "verschieben_erlaubt")["wahl"] = {"rolle": "T-PO", "code": "h9.rolle_gewaehlt"}
        self._verweigert(daten, "verschieben_erlaubt: regel_und_wahl")

    def test_negativ_ungueltige_wahl(self):
        for wahl, fehler in (({"rolle": "Plattform", "code": "h9.teamkonflikt"}, "rolle_unbekannt"),
                             ({"rolle": "", "code": "h9.teamkonflikt"}, "rolle_unbekannt"),
                             ({"rolle": "E-PO", "code": "h9.gibt_es_nicht"}, "code_unbekannt"),
                             ({"rolle": "E-PO", "code": ""}, "code_unbekannt"),
                             ("E-PO", "wahl_ungueltig"), (None, "wahl_ungueltig")):
            with self.subTest(wahl=wahl):
                daten = h9.laden()
                _zeile(daten, "konflikt_zwischen_teams")["wahl"] = wahl
                self._verweigert(daten, f"konflikt_zwischen_teams: {fehler}")

    def test_negativ_code_doppelt(self):
        daten = h9.laden()
        _zeile(daten, "konflikt_zwischen_teams")["wahl"]["code"] = "h9.konkurrierendes_ziel"
        self._verweigert(daten, "tabelle: code_doppelt:h9.konkurrierendes_ziel")

    def test_negativ_ungueltige_regel(self):
        for regel, fehler in ((None, "ausdruck_kein_objekt"), ({}, "operator_ungueltig"), ({"alle": []}, "alle_leer"),
                              ({"fakt": "unbekannt", "gleich": 0}, "fakt_unbekannt:unbekannt"),
                              ({"praedikat": "betrifft_feature"}, "praedikat_unbekannt:betrifft_feature"),
                              ({"fakt": "richtwert", "ueber": "wirkung"}, "vergleich_passt_nicht:richtwert:ueber"),
                              ({"fakt": "richtwert", "ueber": 10}, "vergleich_passt_nicht:richtwert:ueber"),
                              ({"fakt": "wirkung", "ueber": "budget_b"}, "vergleich_passt_nicht:wirkung:ueber")):
            with self.subTest(regel=regel):
                daten = h9.laden()
                _zeile(daten, "verschieben_erlaubt")["regel"] = regel
                self._verweigert(daten, f"verschieben_erlaubt: {fehler}")

    def test_negativ_felder_der_zeile(self):
        for feld, wert, fehler in (("nummer", 8, "nummer_ungueltig"), ("nummer", True, "nummer_ungueltig"), ("bedeutung", " ", "bedeutung_fehlt"),
                                   ("quelle", "", "quelle_fehlt"), ("extra", 1, "felder_ungueltig")):
            with self.subTest(feld=feld, wert=wert):
                daten = h9.laden()
                _zeile(daten, "betrifft_feature")[feld] = wert
                self._verweigert(daten, f"betrifft_feature: {fehler}")

    def test_negativ_id_doppelt_und_aufbau(self):
        daten = h9.laden()
        daten["praedikate"].append(dict(daten["praedikate"][0]))
        self._verweigert(daten, "nicht_umsetzbar_kreis: id_doppelt")
        daten = h9.laden()
        daten["praedikate"].append("zeile")
        self._verweigert(daten, f"zeile {len(daten['praedikate']) - 1}: zeile_kein_objekt")
        for kaputt in ({}, [], {"fakten": {}, "codes": {}, "praedikate": {}}):
            self._verweigert(kaputt, "tabelle: aufbau_ungueltig")

    def test_negativ_fakt_ohne_herkunft_und_code_ohne_bedeutung(self):
        daten = h9.laden()
        del daten["fakten"]["runde"]["herkunft"]
        self._verweigert(daten, "fakt runde: ungueltig")
        daten = h9.laden()
        daten["codes"]["h9.teamkonflikt"] = ""
        self._verweigert(daten, "code h9.teamkonflikt: bedeutung_fehlt")

    def test_negativ_ungueltige_tabelle_haelt_auch_gueltige_zeilen_an(self):
        daten = h9.laden()
        daten["praedikate"] = [z for z in daten["praedikate"] if z["nummer"] != 7]
        self.assertEqual(self._grund(h9.gilt, "betrifft_feature", {"feature_felder_geaendert": 1}, daten), "h9_ungueltig")
        self.assertEqual(self._grund(h9.wahl_pruefen, "erste_passende_rolle", "T-PO", "h9.rolle_gewaehlt", daten), "h9_ungueltig")

    def test_negativ_aufruf(self):
        self.assertEqual(self._grund(h9.gilt, "gibt_es_nicht", {}), "praedikat_unbekannt")
        self.assertEqual(self._grund(h9.wahl_pruefen, "betrifft_feature", "E-PO", "h9.teamkonflikt"), "keine_wahl")
        self.assertEqual(self._grund(h9.gilt, "nicht_umsetzbar_richtwert", {"richtwert": 11}), "fakt_fehlt")
        self.assertEqual(self._grund(h9.gilt, "nicht_umsetzbar_richtwert", {"richtwert": 11, "budget_b": "10"}), "fakt_typ_falsch")

    def test_negativ_ueber_in_praedikate(self):
        """Der neue Operator gilt auch für `praedikate.definitionsfehler`."""
        daten = praedikate.laden()
        daten["praedikate"]["ohne_ziele"]["ausdruck"] = {"fakt": "ziele", "ueber": "claim_ablauf"}
        self.assertEqual(praedikate.definitionsfehler(daten), ["ohne_ziele: vergleich_passt_nicht:ziele:ueber"])


if __name__ == "__main__":
    unittest.main()
