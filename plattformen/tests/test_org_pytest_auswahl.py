"""S-378 (ka v3, BF-193): Die pytest-Prüfung org-plattform-pytest macht für organisation einen Messlauf mit Auswahl möglich.

Der Dateiname liegt in test_[k-z]*.py (Suite org-plattform-2). Ohne PyYAML ist der Test rot, nicht übersprungen (PyYAML steht in model/pruefumgebung.txt).
"""
import copy
import unittest

import yaml

from hilfe import PLATTFORMEN_ORDNER

import kern
import prueflauf

MODELL = PLATTFORMEN_ORDNER.parent / "model" / "platforms.yaml"
NAME = "org-plattform-pytest"
BEFEHL = ["python3", "-m", "pytest", "plattformen/tests", "-q"]


def laden():
    return {"platforms": yaml.safe_load(MODELL.read_text(encoding="utf-8"))}


def pruefen(modell):
    """Fehler der Prüfung org-plattform-pytest im Modell (leer = in Ordnung)."""
    fehler = []
    eintrag = prueflauf.pruefungen(modell).get(NAME)
    if eintrag is None:
        return [f"{NAME} ist keine gültige Prüfung in pruefungen()"]
    if eintrag["befehl"] != BEFEHL or eintrag["umgebung"] != "pruefumgebung" or eintrag["zeitlimit_s"] != 3600 or not prueflauf.nur_vor_zustimmung(eintrag):
        fehler.append("Befehl, Umgebung, Zeitlimit oder nur_vor_zustimmung weichen ab")
    if not prueflauf.ist_pytest(eintrag):
        fehler.append("kein pytest-Befehl")
    if NAME in prueflauf.vor_zustimmung(modell).get("organisation", []):  # S-676: keine Pflicht-Suite mehr
        fehler.append(f"{NAME} steht in vor_zustimmung von organisation")
    if prueflauf.messlauf_nur_mit_auswahl(modell).get("organisation", []).count(NAME) != 1:
        fehler.append(f"{NAME} steht nicht genau einmal in messlauf_nur_mit_auswahl von organisation")
    try:
        if prueflauf.auswahl_pruefen(["plattformen/tests/test_kern.py"], eintrag) != ["plattformen/tests/test_kern.py"]:
            fehler.append("Auswahl test_kern.py nicht angenommen")
    except kern.Verweigert as v:
        fehler.append(f"Auswahl test_kern.py verweigert: {v}")
    return fehler


class OrgPytestAuswahl(unittest.TestCase):
    def test_pruefung_gueltig_und_auswahl_moeglich(self):
        self.assertEqual(pruefen(laden()), [])

    def test_auswahl_nur_unter_dem_testordner(self):
        eintrag = prueflauf.pruefungen(laden())[NAME]
        self.assertEqual(prueflauf.testordner(eintrag), "plattformen")
        self.assertEqual(prueflauf.auswahl_pruefen(["plattformen/tests/test_kern.py::Klasse::test_x"], eintrag), ["plattformen/tests/test_kern.py::Klasse::test_x"])
        with self.assertRaises(kern.Verweigert):
            prueflauf.auswahl_pruefen(["bootstrap/tests/test_x.py"], eintrag)
        with self.assertRaises(kern.Verweigert):
            prueflauf.auswahl_pruefen(["-k", "x"], eintrag)

    def test_unittest_suite_laesst_keine_auswahl_zu(self):
        eintrag = prueflauf.pruefungen(laden())["org-plattform"]
        with self.assertRaises(kern.Verweigert):
            prueflauf.auswahl_pruefen(["plattformen/tests/test_kern.py"], eintrag)

    def test_eingebauter_fehler_wird_rot(self):
        """Eingebauter Fehler: Mit unittest statt pytest, ohne Eintrag in messlauf_nur_mit_auswahl, als Pflicht-Suite in vor_zustimmung oder mit ungültigem
        Zeitlimit findet die Prüfung einen Fehler."""
        ohne_pytest = laden()
        for e in ohne_pytest["platforms"]["pruefungen"]:
            if e["id"] == NAME:
                e["befehl"] = ["python3", "-m", "unittest", "discover", "-s", "plattformen/tests"]
        self.assertNotEqual(pruefen(ohne_pytest), [])
        ohne_liste = copy.deepcopy(laden())
        for z in ohne_liste["platforms"]["produkt_pruefungen"]:
            if z["produkt"] == "organisation":
                z["messlauf_nur_mit_auswahl"] = [i for i in z["messlauf_nur_mit_auswahl"] if i != NAME]
        self.assertNotEqual(pruefen(ohne_liste), [])
        als_pflicht = laden()
        for z in als_pflicht["platforms"]["produkt_pruefungen"]:
            if z["produkt"] == "organisation":
                z["vor_zustimmung"].append(NAME)
        self.assertNotEqual(pruefen(als_pflicht), [])
        zeit = laden()
        for e in zeit["platforms"]["pruefungen"]:
            if e["id"] == NAME:
                e["zeitlimit_s"] = 0
        self.assertNotEqual(pruefen(zeit), [])


if __name__ == "__main__":
    unittest.main()
