"""S-858 (F-231): Sammler der Prüfung org-linux-systemd, die 4 Testklassen aus plattformen/linux_systemd_tests/linux_takt_systemd_faelle.py
(bis S-858 test_linux_takt_systemd.py unter linux_tests).

Sie liefen bis S-858 in org-linux und erreichten über den Benutzerbus den echten Takt-Dienst der Firma; das verträgt sich nicht mit der gehärteten Sandbox
(U5/U6). Darum misst diese Prüfung nur als Außenschritt probe am echten System mit eigenem Beleg: nicht im Prüflauf, nicht in `vor_zustimmung`, nicht an
org-linux gekoppelt (`messlauf.LINUX_PARTNER` nennt sie nicht), und der Benutzerbus wird nirgends in einen Prüflauf durchgereicht.
Auf einem anderen System als Linux ist der Lauf rot, nie übersprungen. Ein Übersprung der Tests (kein Benutzer-Manager) zählt nie als grün; es gibt keine
Lockerung. Eine fehlende Datei oder eine Datei ohne Test ist rot. Die Liste steht nur hier (genau eine Datei) und in model/platforms.yaml.
Läuft über `python3 -m unittest discover -s plattformen/linux_systemd -t plattformen/linux_systemd -p linux_systemd_lauf.py`.
Checked by: plattformen/tests/test_linux_systemd.py."""
import sys
import unittest
from pathlib import Path

WURZEL = Path(__file__).resolve().parents[2]
PRUEFUNG = "org-linux-systemd"
ORDNER = "plattformen/linux_systemd_tests"
DATEI = "plattformen/linux_systemd_tests/linux_takt_systemd_faelle.py"  # kein Name nach pytest-Muster (ML-3713)
TESTS_ORDNER = "plattformen/tests"  # für `hilfe` und `test_einspielen` an Stelle 1 in sys.path


def _pruefen():
    """System und Datei prüfen, rot und nie übersprungen; vor jedem Import der Testdatei."""
    if sys.platform != "linux":
        raise AssertionError(f"Linux-Systemd: nur unter Linux, sys.platform={sys.platform}")
    if not (WURZEL / DATEI).is_file():
        raise AssertionError(f"Linux-Systemd: {DATEI} fehlt")


def load_tests(loader, standard_tests, pattern):
    _pruefen()
    pfad = WURZEL / DATEI
    ordner, tests_ordner = str(pfad.parent), str(WURZEL / TESTS_ORDNER)
    sys.path[:] = [p for p in sys.path if p not in (ordner, tests_ordner)]
    sys.path[0:0] = [ordner, tests_ordner]
    geladen = loader.discover(ordner, pattern=pfad.name, top_level_dir=ordner)
    if geladen.countTestCases() == 0:
        raise AssertionError(f"Linux-Systemd: {DATEI} liefert keinen Test")
    suite = unittest.TestSuite()
    suite.addTests(geladen)
    return suite


if __name__ == "__main__":
    unittest.main()
