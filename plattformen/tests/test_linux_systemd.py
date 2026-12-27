"""S-858 (F-231, Z-43:k7): Die Tests von einspielen.DienstSystemd liegen in der Prüfung org-linux-systemd, nicht mehr in org-linux. Prüfbar auf jedem System:
Modell, Ordner, Sammler (rot, nie übersprungen), keine Kopplung an org-linux, kein Durchreichen des Benutzerbusses, Entscheidungseintrag 120."""
import ast
import importlib.util
import sys
import unittest
from pathlib import Path, PurePosixPath
from unittest import mock

import yaml

from hilfe import PLATTFORMEN_ORDNER

import messlauf

REPO = PLATTFORMEN_ORDNER.parent
PRUEFUNG = "org-linux-systemd"
DATEI = "plattformen/linux_systemd_tests/linux_takt_systemd_faelle.py"
EINTRAG_120 = REPO / "decisions" / "2026-12-17-120-s858-linux-systemd-eigene-pruefung.md"


def modell():
    return yaml.safe_load((REPO / "model" / "platforms.yaml").read_text(encoding="utf-8"))


def sammler():
    pfad = REPO / "plattformen" / "linux_systemd" / "linux_systemd_lauf.py"
    angabe = importlib.util.spec_from_file_location("linux_systemd_lauf_s858", pfad)
    modul = importlib.util.module_from_spec(angabe)
    angabe.loader.exec_module(modul)
    return modul


class LinuxSystemdPruefung(unittest.TestCase):

    def test_k2_pruefung_im_modell_nur_aussen(self):
        """Die Prüfung steht genau einmal im Modell, nur vor der Zustimmung, in keiner Liste, die der Prüflauf oder der Messlauf selbst misst."""
        daten = modell()
        treffer = [p for p in daten["pruefungen"] if p["id"] == PRUEFUNG]
        self.assertEqual(len(treffer), 1)
        p = treffer[0]
        self.assertEqual((p["art"], p["nur_vor_zustimmung"], p["umgebung"]), ("test", True, "pruefumgebung"))
        self.assertEqual([str(t) for t in p["befehl"]], ["python3", "-m", "unittest", "discover", "-s", "plattformen/linux_systemd", "-t",
                                                           "plattformen/linux_systemd", "-p", "linux_systemd_lauf.py"])
        for zeile in daten["produkt_pruefungen"]:
            for schluessel in ("vor_zustimmung", "pruefungen", "messlauf_nur_mit_auswahl"):
                with self.subTest(produkt=zeile["produkt"], schluessel=schluessel):
                    self.assertNotIn(PRUEFUNG, zeile.get(schluessel, []))
        self.assertNotIn(PRUEFUNG, messlauf.LINUX_PARTNER, "nicht gekoppelt an org-linux")

    def test_k1_org_linux_ohne_die_tests_und_gehaertet(self):
        """org-linux sammelt die Datei nicht mehr (kein Eintrag, kein Ordner), sein Befehl und seine Umgebung bleiben, wie sie waren."""
        daten = modell()
        org_linux = next(p for p in daten["pruefungen"] if p["id"] == "org-linux")
        self.assertEqual({k: v for k, v in org_linux.items() if k != "befehl"},
                         {"id": "org-linux", "art": "test", "zeitlimit_s": 3600, "umgebung": "pruefumgebung", "nur_vor_zustimmung": True})
        self.assertEqual([str(t) for t in org_linux["befehl"]], ["python3", "-m", "unittest", "discover", "-s", "plattformen/linux_rest", "-t",
                                                                  "plattformen/linux_rest", "-p", "linux_rest_lauf.py"])
        eintraege = yaml.safe_load((REPO / "model" / "abschnitte" / "macos_tests.yaml").read_text(encoding="utf-8"))["macos_tests"]
        self.assertEqual([e["id"] for e in eintraege if e["id"] == "test_linux_takt_systemd" or e["datei"] == DATEI], [])
        self.assertFalse((REPO / "plattformen" / "linux_tests" / "test_linux_takt_systemd.py").exists())
        self.assertTrue((REPO / DATEI).is_file())
        start = PurePosixPath("plattformen/linux_systemd")
        for kennung in ("org-linux", "org-linux-voll", "org-plattform", "org-plattform-2", "org-bootstrap", "org-modell"):
            befehl = [str(t) for t in next(p for p in daten["pruefungen"] if p["id"] == kennung)["befehl"]]
            ort = PurePosixPath(befehl[befehl.index("-s") + 1])
            with self.subTest(kennung):
                ordner = PurePosixPath("plattformen/linux_systemd_tests")
                self.assertFalse(ort == ordner or ort in ordner.parents, f"{kennung}: Startordner {ort} sammelte {ordner}")
                if kennung != PRUEFUNG:
                    self.assertNotEqual(ort, start)

    def test_k1_kein_durchreichen_des_benutzerbusses(self):
        """U5/U6 unverändert: Keine Datei der Sandbox reicht den Benutzerbus in den Prüflauf; prueflauf.py nennt D-Bus nur als zu verbergen."""
        for name in ("prueflauf.py", "profile.py", "guard.py", "werkstatt.py"):
            text = (PLATTFORMEN_ORDNER / name).read_text(encoding="utf-8")
            with self.subTest(name):
                self.assertNotIn("DBUS_SESSION_BUS_ADDRESS", text)
        kopf = (REPO / "model" / "platforms.yaml").read_text(encoding="utf-8")
        self.assertNotIn("DBUS_SESSION_BUS_ADDRESS", kopf)

    def test_k3_sammler_rot_nie_uebersprungen(self):
        """Außerhalb von Linux ist der Sammler rot; ohne die Datei ebenso; er überspringt nie."""
        modul = sammler()
        self.assertEqual((modul.PRUEFUNG, modul.DATEI), (PRUEFUNG, DATEI))
        with mock.patch.object(modul.sys, "platform", "darwin"), self.assertRaises(AssertionError) as fehler:
            modul.load_tests(unittest.TestLoader(), None, None)
        self.assertIn("nur unter Linux", str(fehler.exception))
        with mock.patch.object(modul.sys, "platform", "linux"), mock.patch.object(modul, "WURZEL", Path("/nicht/da")), \
                self.assertRaises(AssertionError) as fehler:
            modul.load_tests(unittest.TestLoader(), None, None)
        self.assertIn("fehlt", str(fehler.exception))
        text = (REPO / "plattformen" / "linux_systemd" / "linux_systemd_lauf.py").read_text(encoding="utf-8")
        self.assertNotIn("skip", text.lower().replace("übersprung", ""), "keine Lockerung im Sammler")

    def test_k3_ein_uebersprung_der_testdatei_bleibt_uebersprung(self):
        """Die Testdatei überspringt mit Grund (Festlegung 2), sie wandelt nichts in Grün und der Sammler fängt SkipTest nicht ab."""
        baum = ast.parse((REPO / DATEI).read_text(encoding="utf-8"))
        aufrufe = [n for n in ast.walk(baum) if isinstance(n, ast.Attribute) and n.attr == "SkipTest"]
        self.assertEqual(len(aufrufe), 1)
        sammler_baum = ast.parse((REPO / "plattformen" / "linux_systemd" / "linux_systemd_lauf.py").read_text(encoding="utf-8"))
        self.assertEqual([n for n in ast.walk(sammler_baum) if isinstance(n, ast.ExceptHandler)], [])

    def test_conftest_sammelt_nichts(self):
        baum = ast.parse((REPO / "plattformen" / "linux_systemd_tests" / "conftest.py").read_text(encoding="utf-8")).body
        self.assertEqual(len(baum), 2)
        self.assertEqual(ast.literal_eval(baum[1].value), ["*.py"])

    def pruefe_eintrag_120_und_manifest(self):
        text = EINTRAG_120.read_text(encoding="utf-8")
        for wort in ("org-linux-systemd", "Außenschritt probe", "U5", "U6", "Lockert: nein", "Übersprungen zählt nicht als grün"):
            with self.subTest(wort=wort):
                self.assertIn(wort, text)
        manifest = (REPO / "paket" / "manifest.txt").read_text(encoding="utf-8").splitlines()
        for pfad in ("plattformen/linux_systemd/linux_systemd_lauf.py", "plattformen/linux_systemd_tests/conftest.py", DATEI):
            self.assertEqual(manifest.count(pfad), 1, pfad)


if __name__ == "__main__":
    unittest.main()
