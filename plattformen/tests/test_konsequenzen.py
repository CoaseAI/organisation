"""S-413 (E-12, A-k21): Konsequenztabelle als Daten. Je Zeile ein Test; die Fälle stehen hier von Hand, nicht aus den Daten abgeleitet."""
import copy
import itertools
import unittest
from unittest import mock

from hilfe import PLATTFORMEN_ORDNER  # noqa: F401  (setzt sys.path)

import kern
import konsequenzen
import praedikate


def _fakten(rot, impuls, wechsel):
    return {"rote_iterationen": rot, "impuls_gegeben": impuls, "wechsel_moeglich": wechsel}


# id -> (Konsequenz, Fakten, bei denen genau diese Zeile gewählt wird)
FAELLE = {
    "nach_i1": ("iteration", [_fakten(1, False, False), _fakten(1, False, True)]),
    "nach_i2": ("impuls", [_fakten(2, False, False), _fakten(2, False, True)]),
    "nach_impuls": ("iteration", [_fakten(2, True, False), _fakten(2, True, True)]),
    "nach_i3_wechsel": ("wechsel", [_fakten(3, True, True), _fakten(4, True, True)]),
    "nach_i3_onhold": ("onhold", [_fakten(3, True, False), _fakten(4, True, False)]),
}
AUSNAHMEN = ("p5",)


def _zeile(kennung):
    return next(z for z in konsequenzen.laden()["zeilen"] if z["id"] == kennung)


def _regeltest(kennung):
    def test(self):
        konsequenz, faelle = FAELLE[kennung]
        for fakten in faelle:
            zeile = konsequenzen.bestimmen("story", "zurueck", fakten)
            self.assertEqual((zeile["id"], zeile["konsequenz"]), (kennung, konsequenz), fakten)
        self.assertEqual(konsequenzen.zeilenfehler(_zeile(kennung)), [])
    test.__doc__ = f"Zeile {kennung}."
    return test


class JeZeile(unittest.TestCase):
    """Je Regelzeile `test_zeile_<id>` (unten erzeugt), dazu die Ausnahmezeile."""

    def test_zeile_p5(self):
        zeile = _zeile("p5")
        self.assertEqual(zeile["ausnahme"], "P5")
        self.assertNotIn("konsequenz", zeile)
        self.assertEqual(konsequenzen.zeilenfehler(zeile), [])


for _kennung in FAELLE:
    setattr(JeZeile, f"test_zeile_{_kennung}", _regeltest(_kennung))


class Tabelle(unittest.TestCase):
    def test_je_zeile_ein_test(self):
        self.assertEqual(sorted(z["id"] for z in konsequenzen.laden()["zeilen"]), sorted([*FAELLE, *AUSNAHMEN]))
        for kennung in [*FAELLE, *AUSNAHMEN]:
            self.assertTrue(hasattr(JeZeile, f"test_zeile_{kennung}"), kennung)

    def test_tabelle_gueltig(self):
        self.assertEqual(konsequenzen.tabellenfehler(), [])

    def test_genau_eine_ausnahme_p5(self):
        self.assertEqual([z["ausnahme"] for z in konsequenzen.laden()["zeilen"] if "ausnahme" in z], ["P5"])

    def test_je_fakten_hoechstens_eine_zeile(self):
        """Ab der ersten roten Iteration genau eine Zeile; nur ohne roten Lauf oder ohne den fälligen Impuls keine."""
        for rot, impuls, wechsel in itertools.product(range(6), (False, True), (False, True)):
            with self.subTest(rot=rot, impuls=impuls, wechsel=wechsel):
                if rot == 0 or (rot >= 3 and not impuls):
                    self.assertEqual(self._grund("story", "zurueck", _fakten(rot, impuls, wechsel)), "keine_konsequenz")
                else:
                    self.assertIn(konsequenzen.bestimmen("story", "zurueck", _fakten(rot, impuls, wechsel))["id"], FAELLE)

    def test_praedikate_der_tabelle_stehen_in_den_verweisen(self):
        namen = {n for ort, n in praedikate.tabellen_verweise() if ort.startswith("konsequenz:")}
        self.assertEqual(namen, {n for z in konsequenzen.laden()["zeilen"] for n in z.get("wenn", [])})

    def _grund(self, *args):
        with self.assertRaises(kern.Verweigert) as r:
            konsequenzen.bestimmen(*args)
        return r.exception.grund

    def test_negativ_zustand_ohne_zeile(self):
        self.assertEqual(self._grund("story", "bereit", {}), "keine_konsequenz")

    def test_negativ_unbekannter_zustand(self):
        self.assertEqual(self._grund("story", "gibt_es_nicht", {}), "zustand_unbekannt")

    def test_negativ_fehlender_fakt(self):
        self.assertEqual(self._grund("story", "zurueck", {"rote_iterationen": 1}), "fakt_fehlt")

    def test_negativ_zwei_zeilen_passen(self):
        daten = konsequenzen.laden()
        daten["zeilen"].append(dict(_zeile("nach_i1"), id="zweite", wenn=["erste_iteration_rot", "ohne_offenen_einwand"]))
        self.assertEqual(self._grund("story", "zurueck", dict(_fakten(1, False, False), einwaende_offen=0), daten), "konsequenz_mehrdeutig")


# Name -> (Änderung an der Zeile nach_i1, erwarteter Fehler)
UNGUELTIG = {
    "feld_fehlt": (lambda z: z.pop("quelle"), "felder_ungueltig"),
    "feld_zu_viel": (lambda z: z.update(frist=5), "felder_ungueltig"),
    "id_leer": (lambda z: z.update(id=" "), "id_fehlt"),
    "quelle_leer": (lambda z: z.update(quelle=""), "quelle_fehlt"),
    "zustand_als_text": (lambda z: z.update(zustand="story:zurueck"), "zustand_ungueltig"),
    "zustand_unbekannt": (lambda z: z.update(zustand={"tabelle": "story", "zustand": "gibt_es_nicht"}), "zustand_unbekannt"),
    "zustand_onhold_am_ende": (lambda z: z.update(zustand={"tabelle": "story", "zustand": "onhold"}), "zustand_am_ende"),
    "tabelle_unbekannt": (lambda z: z.update(zustand={"tabelle": "epic", "zustand": "bereit"}), "zustand_unbekannt"),
    "zustand_am_ende": (lambda z: z.update(zustand={"tabelle": "story", "zustand": "abgenommen"}), "zustand_am_ende"),
    "warten_am_ende": (lambda z: z.update(zustand={"tabelle": "termin", "zustand": "beendet"}), "zustand_am_ende"),
    "konsequenz_unbekannt": (lambda z: z.update(konsequenz="loeschen"), "konsequenz_unbekannt"),
    "wenn_leer": (lambda z: z.update(wenn=[]), "wenn_ungueltig"),
    "wenn_als_text": (lambda z: z.update(wenn="erste_iteration_rot"), "wenn_ungueltig"),
    "praedikat_unbekannt": (lambda z: z.update(wenn=["gibt_es_nicht"]), "praedikat_unbekannt:gibt_es_nicht"),
    "praedikat_zustand": (lambda z: z.update(wenn=["story_am_ende"]), "praedikat_keine_bedingung:story_am_ende"),
}


class Ungueltig(unittest.TestCase):
    """Eine ungültige Zeile wird verweigert: von `pruefen` und von `bestimmen`, auch wenn eine andere Zeile passen würde."""

    def _verweigert(self, daten):
        for aufruf in (lambda: konsequenzen.pruefen(daten), lambda: konsequenzen.bestimmen("story", "zurueck", _fakten(2, False, False), daten)):
            with self.assertRaises(kern.Verweigert) as r:
                aufruf()
            self.assertEqual(r.exception.grund, "konsequenztabelle_ungueltig")

    def test_negativ_ungueltige_zeilen(self):
        for name, (aendern, erwartet) in UNGUELTIG.items():
            with self.subTest(name=name):
                daten = konsequenzen.laden()
                aendern(daten["zeilen"][0])
                self.assertIn(erwartet, konsequenzen.zeilenfehler(daten["zeilen"][0]))
                self._verweigert(daten)

    def test_negativ_zeile_kein_objekt(self):
        daten = konsequenzen.laden()
        daten["zeilen"].append("nach_i1")
        self._verweigert(daten)

    def test_negativ_ausnahmezeile(self):
        for aenderung, erwartet in (({"ausnahme": "P4"}, "ausnahme_unbekannt"), ({"offen": ""}, "offen_fehlt"), ({"konsequenz": "onhold"}, "felder_ungueltig"),
                                    ({"zustand": {"tabelle": "story", "zustand": "weg"}}, "zustand_unbekannt")):
            with self.subTest(aenderung=aenderung):
                daten = konsequenzen.laden()
                zeile = next(z for z in daten["zeilen"] if z["id"] == "p5")
                zeile.update(aenderung)
                self.assertIn(erwartet, konsequenzen.zeilenfehler(zeile))
                self._verweigert(daten)

    def test_negativ_keine_oder_zweite_ausnahme(self):
        ohne = konsequenzen.laden()
        ohne["zeilen"] = [z for z in ohne["zeilen"] if "ausnahme" not in z]
        zwei = konsequenzen.laden()
        zwei["zeilen"].append(dict(_zeile("p5"), id="p5_zwei"))
        for daten, erwartet in ((ohne, "tabelle: ausnahme_anzahl:0"), (zwei, "tabelle: ausnahme_anzahl:2")):
            with self.subTest(erwartet=erwartet):
                self.assertIn(erwartet, konsequenzen.tabellenfehler(daten))
                self._verweigert(daten)

    def test_negativ_doppelte_id_und_bedingung(self):
        for aenderung, erwartet in (({"wenn": ["ohne_offenen_einwand"]}, "nach_i1: id_doppelt"), ({"id": "kopie"}, "kopie: bedingung_doppelt")):
            with self.subTest(erwartet=erwartet):
                daten = konsequenzen.laden()
                daten["zeilen"].append(dict(copy.deepcopy(_zeile("nach_i1")), **aenderung))
                self.assertIn(erwartet, konsequenzen.tabellenfehler(daten))
                self._verweigert(daten)

    def test_negativ_ohne_zeilen(self):
        for daten in ({}, {"zeilen": []}, [], {"zeilen": "nach_i1"}):
            with self.subTest(daten=daten):
                self._verweigert(daten)

    def test_negativ_ungueltiges_praedikat(self):
        kaputt = praedikate.laden()
        kaputt["praedikate"]["erste_iteration_rot"]["ausdruck"] = {"alle": []}
        with mock.patch.object(praedikate, "laden", return_value=kaputt):
            self._verweigert(konsequenzen.laden())


if __name__ == "__main__":
    unittest.main()
