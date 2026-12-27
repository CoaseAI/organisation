"""U2 (Gutachten „Plattform organisation auf Linux (WSL2)“, Fassung 2, Abschnitt 4; Blocker 8): Linux-Rest-Lauf, die künftige Prüfung org-linux.

Er sammelt genau die Testdateien aus `macos_tests` mit der Behandlung bleibt_auf_linux und nichts sonst. Sie liegen als ganze Dateien unter
plattformen/linux_tests/ (kein Unterordner, kein `__init__.py`), außerhalb jedes Startordners der Prüfungen auf dem Mac und im Container; Mac-Rest, Container
und die vollen Mac-Suiten sammeln sie deshalb nie. Die Liste steht nur im Modell, hier steht keine zweite.
Auf einem anderen System als Linux ist der Lauf rot, nie übersprungen; ein ungültiger Eintrag und eine Datei ohne Test ebenso. Ohne Eintrag ist die Suite leer
(der Prüflauf meldet `keine_tests`, nicht Grün). Läuft über `python3 -m unittest discover -s plattformen/linux_rest -t plattformen/linux_rest -p linux_rest_lauf.py`.
Die Prüfung org-linux in model/platforms.yaml kommt erst mit U3; bis dahin hat die Liste keinen Eintrag mit bleibt_auf_linux.
U14c: `module_liste` und `teile_laden` sind die Schnittstelle zu plattformen/parallel_suite.py (Zeile `SAMMLER`): verteilt wird je Linux-Testdatei.
Checked by: plattformen/tests/test_mac_liste.py."""
import re
import sys
import unittest
from pathlib import Path

WURZEL = Path(__file__).resolve().parents[2]
SAMMLER = "module"  # U14c: Kennzeichen für plattformen/parallel_suite.py (`module_liste`, `teile_laden`); gelesen wird nur diese Zeile
BEHANDLUNG = "bleibt_auf_linux"
ORDNER = "plattformen/linux_tests"
PRUEFUNG = "org-linux"  # der Name, den U3 anlegt
TESTS_ORDNER = "plattformen/tests"  # für `hilfe` der Tests an Stelle 1 in sys.path
NAMENSORDNER = ("plattformen/tests", "bootstrap/tests")  # ein gleicher Dateiname dort kollidierte als Modulname in sys.path
DATEI = re.compile(r"plattformen/linux_tests/test_[a-z0-9_]+\.py")


sys.path.append(str(Path(__file__).resolve().parents[1]))
import modell_abschnitte  # noqa: E402  (wie mac_rest_lauf.py; ohne Importe der Plattform)


def linux_eintraege():
    """Die Einträge mit bleibt_auf_linux, in der Reihenfolge des Modells. Ohne PyYAML oder ohne die Datei ist der Lauf rot, nicht übersprungen."""
    return [e for e in modell_abschnitte.abschnitt(WURZEL / "model", "macos_tests") if e["behandlung"] == BEHANDLUNG]


def linux_dateien():
    """Die Dateien (relativ zur Wurzel) dieser Einträge."""
    return [e["datei"] for e in linux_eintraege()]


def befunde(eintraege):
    """Befunde zur Form der Linux-Einträge in `eintraege` (andere Behandlungen zählen nicht); leer heißt gültig.
    Je Eintrag zuerst der Ort (1); passt er nicht, nur dieser Befund. Sonst id (2), kein `tests` (3), Datei vorhanden (4), kein gleicher Name unter
    plattformen/tests oder bootstrap/tests (6), alle gesammelt. Danach einmal über den Ordner: jede Datei test_*.py ist `datei` genau eines Eintrags (5)."""
    linux = [e for e in eintraege if e.get("behandlung") == BEHANDLUNG]
    ergebnis = []
    for e in linux:
        kennung, datei = e.get("id"), str(e.get("datei") or "")
        if not DATEI.fullmatch(datei):
            ergebnis.append(f"{kennung}: datei nicht unter plattformen/linux_tests")
            continue
        name = datei.rpartition("/")[2]
        if kennung != name[:-3]:
            ergebnis.append(f"{kennung}: id ungleich Dateiname")
        if "tests" in e:
            ergebnis.append(f"{kennung}: tests nicht erlaubt")
        if not (WURZEL / datei).is_file():
            ergebnis.append(f"{kennung}: datei fehlt")
        if any((WURZEL / ordner / name).exists() for ordner in NAMENSORDNER):
            ergebnis.append(f"{kennung}: Name schon in plattformen/tests oder bootstrap/tests")
    ordner = WURZEL / ORDNER
    if ordner.is_dir():
        for pfad in sorted(ordner.glob("test_*.py"), key=lambda p: p.name):
            if not pfad.is_file():
                continue
            relativ = f"{ORDNER}/{pfad.name}"
            if sum(1 for e in linux if e.get("datei") == relativ) != 1:
                ergebnis.append(f"{relativ}: nicht genau ein Eintrag")
    return ergebnis


def _pruefen():
    """Die Einträge nach den Prüfungen von `load_tests` vor jedem Import einer Linux-Testdatei: System, dann Form der Einträge."""
    if sys.platform != "linux":  # rot, nie übersprungen; vor jedem Import einer Linux-Testdatei
        raise AssertionError(f"Linux-Rest: nur unter Linux, sys.platform={sys.platform}")
    eintraege = linux_eintraege()
    gefunden = befunde(eintraege)
    if gefunden:
        raise AssertionError("Linux-Rest: ungültige Einträge: " + "; ".join(gefunden))
    return eintraege


def _laden(loader, eintrag):
    """Die Tests einer Linux-Testdatei, ihr Ordner und plattformen/tests vorn in sys.path; rot, wenn sie keinen Test liefert."""
    datei = eintrag["datei"]
    pfad = WURZEL / datei
    ordner = str(pfad.parent)
    linux_ordner, tests_ordner = str(WURZEL / ORDNER), str(WURZEL / TESTS_ORDNER)
    sys.path[:] = [p for p in sys.path if p not in (linux_ordner, tests_ordner)]
    sys.path[0:0] = [ordner, tests_ordner]
    geladen = loader.discover(ordner, pattern=pfad.name, top_level_dir=ordner)
    if geladen.countTestCases() == 0:
        raise AssertionError(f"Linux-Rest: {datei} liefert keinen Test")
    return geladen


def load_tests(loader, standard_tests, pattern):
    suite = unittest.TestSuite()
    for eintrag in _pruefen():
        suite.addTests(_laden(loader, eintrag))
    return suite


def module_liste(loader):
    """U14c (Schnittstelle zu plattformen/parallel_suite.py): die Linux-Testdateien relativ zur Wurzel in der Reihenfolge des Modells, nach dem ganzen
    seriellen Aufbau (`load_tests`, mit allen Prüfungen; eine Datei ohne Test ist rot)."""
    load_tests(loader, None, None)
    return linux_dateien()


def teile_laden(loader, dateien):
    """U14c: nur die Linux-Testdateien `dateien` als [(Datei, TestSuite)] in der Reihenfolge des Modells, mit denselben Prüfungen und demselben Importpfad wie
    `load_tests`. Rot bei einer doppelt genannten Datei und bei einer, die kein Eintrag nennt."""
    eintraege = _pruefen()
    gewuenscht = list(dateien)
    fremd = [d for d in gewuenscht if d not in {e["datei"] for e in eintraege}]
    if len(set(gewuenscht)) != len(gewuenscht) or fremd:
        raise AssertionError("Linux-Rest: Testdateien doppelt oder ohne Eintrag: " + ", ".join(fremd or gewuenscht))
    return [(e["datei"], _laden(loader, e)) for e in eintraege if e["datei"] in gewuenscht]


if __name__ == "__main__":
    unittest.main()
