"""S-738 (F-213:k3): Mac-Rest-Lauf, die Prüfung org-mac-rest in model/platforms.yaml.

Er sammelt genau die Testdateien aus `macos_tests` mit der Behandlung bleibt_auf_dem_mac und nichts sonst; nennt ein Eintrag `tests`, nur diese (S-773).
Die Liste steht nur im Modell, hier steht keine zweite.
Ein Test ohne Datei ist ein Fehlschlag des Laufs, nie still übersprungen. Läuft über `python3 -m unittest discover -s plattformen/mac_rest -t plattformen/mac_rest`.
U14c: `module_liste` und `teile_laden` sind die Schnittstelle zu plattformen/parallel_suite.py (Zeile `SAMMLER`). Auf dem Mac hat org-mac-rest keinen Festwert
`prozesse` und läuft weiter seriell (Antwort des Architekten 11.12., 3).
Checked by: plattformen/tests/test_mac_liste.py."""
import sys
import unittest
from pathlib import Path

WURZEL = Path(__file__).resolve().parents[2]
SAMMLER = "module"  # U14c: Kennzeichen für plattformen/parallel_suite.py (`module_liste`, `teile_laden`); gelesen wird nur diese Zeile
BEHANDLUNG = "bleibt_auf_dem_mac"


sys.path.append(str(Path(__file__).resolve().parents[1]))
import modell_abschnitte  # noqa: E402  (S-780; ohne Importe der Plattform)


def mac_eintraege():
    """Die Einträge mit bleibt_auf_dem_mac, in der Reihenfolge des Modells. Ohne PyYAML oder ohne die Datei ist der Lauf rot, nicht übersprungen."""
    return [e for e in modell_abschnitte.abschnitt(WURZEL / "model", "macos_tests") if e["behandlung"] == BEHANDLUNG]


def mac_dateien():
    """Die Dateien (relativ zur Wurzel) dieser Einträge."""
    return [e["datei"] for e in mac_eintraege()]


def _laden(loader, eintrag):
    """Die Tests eines Eintrags; der Ordner der Datei vorn in sys.path. Rot, wenn er keinen Test liefert."""
    datei = eintrag["datei"]
    pfad = WURZEL / datei
    ordner = str(pfad.parent)
    if ordner not in sys.path:
        sys.path.insert(0, ordner)
    if "tests" in eintrag:  # S-773: nur die genannten Tests; ein Name ohne Test wird beim Laden zum Fehlschlag
        geladen = loader.loadTestsFromNames([f"{eintrag['id']}.{name}" for name in eintrag["tests"]])
    else:
        geladen = loader.discover(ordner, pattern=pfad.name, top_level_dir=ordner)
    if geladen.countTestCases() == 0:
        raise AssertionError(f"Mac-Rest: {datei} liefert keinen Test")
    return geladen


def load_tests(loader, standard_tests, pattern):
    suite = unittest.TestSuite()
    for eintrag in mac_eintraege():
        suite.addTests(_laden(loader, eintrag))
    return suite


def module_liste(loader):
    """U14c (Schnittstelle zu plattformen/parallel_suite.py): die Dateien der Einträge relativ zur Wurzel, in der Reihenfolge des Modells, nach dem ganzen
    seriellen Aufbau (`load_tests`; ein Eintrag ohne Test ist rot)."""
    load_tests(loader, None, None)
    return list(dict.fromkeys(mac_dateien()))


def teile_laden(loader, dateien):
    """U14c: nur die Einträge zu `dateien` als [(Datei, TestSuite)] in der Reihenfolge des Modells, geladen wie in `load_tests`. Rot bei einer doppelt
    genannten Datei und bei einer, die kein Eintrag nennt."""
    eintraege = mac_eintraege()
    gewuenscht = list(dateien)
    fremd = [d for d in gewuenscht if d not in {e["datei"] for e in eintraege}]
    if len(set(gewuenscht)) != len(gewuenscht) or fremd:
        raise AssertionError("Mac-Rest: Testdateien doppelt oder ohne Eintrag: " + ", ".join(fremd or gewuenscht))
    teile = {}
    for eintrag in eintraege:
        if eintrag["datei"] in gewuenscht:
            teile.setdefault(eintrag["datei"], unittest.TestSuite()).addTests(_laden(loader, eintrag))
    return list(teile.items())


if __name__ == "__main__":
    unittest.main()
