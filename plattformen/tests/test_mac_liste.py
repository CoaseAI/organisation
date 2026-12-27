"""S-738 (F-213:k1, k3): Liste der macOS-gebundenen Tests im Modell und der Mac-Rest-Lauf org-mac-rest.

k1: Die Liste `macos_tests` in model/abschnitte/macos_tests.yaml nennt mindestens die zehn Tests der Story, je Test genau eine Behandlung; jede genannte Datei liegt in einer der
vier Suiten aus vor_zustimmung (org-modell zählt nur operator/uebergabe/linter). k3: org-mac-rest sammelt genau die Tests mit bleibt_auf_dem_mac, hat ein eigenes
zeitlimit_s, und das zeitlimit_s jeder anderen Prüfung ist nicht gelockert. Ohne PyYAML ist der Test rot, nicht übersprungen."""
import ast
import fnmatch
import importlib.util
import subprocess
import sys
import tempfile
import unittest
from contextlib import contextmanager
from pathlib import Path, PurePosixPath
from unittest import mock

import yaml  # noqa: F401  (ohne PyYAML ist der Test rot)

from hilfe import PLATTFORMEN_ORDNER

import container_lauf
import modell_abschnitte

REPO = PLATTFORMEN_ORDNER.parent
MODELL = REPO / "model"
PFLICHT = ["test_prueflauf", "test_lauffaehigkeit", "test_notweg", "test_einspielen", "test_launcher", "test_launcher_sitzung", "test_cli",
           "test_zustimmung_ausserhalb", "test_nachweis_detaildaten", "test_spawn"]
BEHANDLUNGEN = ("laeuft_gleich", "linux_variante", "bleibt_auf_dem_mac", "bleibt_auf_linux")
# zeitlimit_s je Prüfung am Stand von Commit 8ff06ab; keine Prüfung ist gelockert, org-mac-rest ist neu und steht in MAC_REST_S.
STAND_8FF06AB = {"unittest": 600, "pytest": 600, "ruff": 300, "coaseai-ruff": 300, "coaseai-pytest": 600, "coaseai-pytest-3.14": 600, "org-modell": 300,
                 "org-plattform": 3600, "org-plattform-2": 3600, "org-plattform-pytest": 3600, "org-bootstrap": 3600}
STAND_8FF06AB_NEU = {"mdoffice-pytest": 3600}  # S-1027: neue Prüfung, wie org-plattform-pytest
MAC_REST_S = 3600  # Entscheidungseintrag 088
LINUX_VOLL_S = 3600  # U14c: wie org-plattform (Antwort des Architekten 11.12., 1)
LINUX_REST_S = 3600  # U3bb: org-linux wie org-mac-rest (linux_pruefort.ZEITLIMIT_MAX_S, Eintrag 112)
LINUX_SYSTEMD_S = 3600  # S-858: org-linux-systemd ist neu (Eintrag 120), wie org-linux; misst nur als Außenschritt probe
SUITEN = (("plattformen/tests", "test_[a-j]*.py", "org-plattform"), ("plattformen/tests", "test_[k-z]*.py", "org-plattform-2"), ("bootstrap/tests", "test*.py", "org-bootstrap"))


def laden():
    return modell_abschnitte.laden(MODELL)  # S-780: platforms.yaml und model/abschnitte


def suite_von(datei):
    ordner, _, name = datei.rpartition("/")
    return [s for o, muster, s in SUITEN if o == ordner and fnmatch.fnmatchcase(name, muster)]


def entscheidung_befunde(eintraege):
    """Je Element ohne gültigen Entscheidungseintrag ein Befund. Gültig: Datei unter decisions/, die Test und Behandlung in einer Tabellenzeile nennt."""
    befunde = []
    for e in eintraege:
        verweis = str(e.get("entscheidung") or "").strip()
        if not verweis:
            befunde.append(f"{e['id']}: Feld entscheidung fehlt")
            continue
        datei = (REPO / verweis).resolve()
        if not datei.is_relative_to((REPO / "decisions").resolve()) or not datei.is_file():
            befunde.append(f"{e['id']}: {verweis} ist keine vorhandene Datei unter decisions/")
        elif f"| {e['id']} | {e['behandlung']} |" not in datei.read_text(encoding="utf-8"):
            befunde.append(f"{e['id']}: {verweis} nennt Test und Behandlung nicht")
    return befunde


class Liste(unittest.TestCase):
    def pruefe_jede_aufnahme_hat_einen_entscheidungseintrag(self):  # privat: internes Dokument, so jede Methode pruefe_…
        self.assertEqual(entscheidung_befunde(laden()["macos_tests"]), [])

    def pruefe_gegenprobe_fehlender_oder_leerer_verweis_wird_rot(self):
        echt = laden()["macos_tests"][0]
        ohne = {k: v for k, v in echt.items() if k != "entscheidung"}
        faelle = {
            "fehlt": (ohne, "Feld entscheidung fehlt"),
            "leer": ({**ohne, "entscheidung": " "}, "Feld entscheidung fehlt"),
            "ins Leere": ({**ohne, "entscheidung": "decisions/gibt-es-nicht.md"}, "keine vorhandene Datei"),
            "Ordner": ({**ohne, "entscheidung": "decisions"}, "keine vorhandene Datei"),
            "außerhalb": ({**ohne, "entscheidung": "decisions/../model/platforms.yaml"}, "keine vorhandene Datei"),
            "neue Aufnahme": ({**echt, "id": "test_neu"}, "nennt Test und Behandlung nicht"),
            "andere Behandlung": ({**echt, "behandlung": "linux_variante"}, "nennt Test und Behandlung nicht"),
        }
        for fall, (element, grund) in faelle.items():
            with self.subTest(fall):
                befunde = entscheidung_befunde([element])
                self.assertEqual(len(befunde), 1, befunde)
                self.assertIn(grund, befunde[0])

    def test_pflichttests_je_genau_eine_behandlung(self):
        eintraege = laden()["macos_tests"]
        ids = [e["id"] for e in eintraege]
        self.assertEqual(len(ids), len(set(ids)), "Kennung doppelt")
        self.assertEqual(sorted(set(PFLICHT) - set(ids)), [])
        for e in eintraege:
            self.assertIn(e["behandlung"], BEHANDLUNGEN, e["id"])

    def test_jeder_test_liegt_in_genau_einer_der_vier_suiten(self):
        for e in laden()["macos_tests"]:
            datei = e["datei"]
            if e["behandlung"] == "bleibt_auf_linux":  # U2: ein Linux-Eintrag liegt in keiner Suite, er läuft nur in org-linux (U3)
                self.assertTrue((REPO / datei).is_file(), f"{e['id']}: {datei} fehlt")
                self.assertEqual(datei.rpartition("/")[2][:-3], e["id"])
                self.assertEqual(suite_von(datei), [], f"{e['id']}: {datei} liegt in einer Suite {suite_von(datei)}")
                continue
            self.assertTrue((REPO / datei).is_file(), f"{e['id']}: {datei} fehlt")
            self.assertEqual(datei.rpartition("/")[2][:-3], e["id"])
            self.assertEqual(len(suite_von(datei)), 1, f"{e['id']}: {datei} liegt nicht in genau einer Suite {suite_von(datei)}")


class MacRest(unittest.TestCase):
    def test_pruefung_gueltig_und_nur_vor_zustimmung(self):
        eintrag = next(p for p in laden()["pruefungen"] if p["id"] == "org-mac-rest")
        self.assertEqual((eintrag["art"], eintrag["zeitlimit_s"], eintrag["nur_vor_zustimmung"]), ("test", MAC_REST_S, True))
        self.assertNotIn("org-mac-rest", next(z for z in laden()["produkt_pruefungen"] if z["produkt"] == "organisation")["vor_zustimmung"])

    def test_sammelt_genau_die_listentests(self):
        sys.path.insert(0, str(PLATTFORMEN_ORDNER.parent / "plattformen" / "mac_rest"))
        try:
            import mac_rest_lauf
        finally:
            sys.path.pop(0)
        eintraege = [e for e in laden()["macos_tests"] if e["behandlung"] == "bleibt_auf_dem_mac"]
        soll = sorted(e["datei"] for e in eintraege)
        self.assertTrue(soll)
        self.assertEqual(sorted(mac_rest_lauf.mac_dateien()), soll)
        # Nichts von dieser Liste ist leer: jede Datei liefert Tests (Unittest-Sammlung ohne Ausführung).
        for datei in soll:
            ordner = (REPO / datei).parent
            with mock.patch.object(sys, "path", [str(ordner), *sys.path]):
                geladen = unittest.TestLoader().discover(str(ordner), pattern=datei.rpartition("/")[2], top_level_dir=str(ordner))
            self.assertGreater(geladen.countTestCases(), 0, datei)

    def pruefe_einzeln_genannte_tests_gibt_es_und_der_eintrag_nennt_sie(self):
        """S-773: Jeder Name aus `tests` ist genau ein Testfall seiner Datei und steht im Entscheidungseintrag."""
        eintraege = [e for e in laden()["macos_tests"] if "tests" in e]
        self.assertTrue(eintraege)
        for e in eintraege:
            self.assertTrue(e["tests"], e["id"])
            self.assertEqual(len(e["tests"]), len(set(e["tests"])), e["id"])
            self.assertEqual(e["behandlung"], "bleibt_auf_dem_mac", e["id"])
            entscheidung = (REPO / e["entscheidung"]).read_text(encoding="utf-8")
            ordner = str((REPO / e["datei"]).parent)
            with mock.patch.object(sys, "path", [ordner, *sys.path]):
                for name in e["tests"]:
                    voll = f"{e['id']}.{name}"
                    lader = unittest.TestLoader()
                    geladen = list(lader.loadTestsFromName(voll))
                    self.assertEqual((lader.errors, [t.id() for t in geladen]), ([], [voll]))
                    self.assertIn(name, entscheidung, voll)


class Zeitlimits(unittest.TestCase):
    def test_keine_pruefung_gelockert(self):
        """U14c: org-linux-voll ist neu (wie org-plattform 3600 s, Antwort des Architekten 11.12., 1); jede Prüfung vom Stand 8ff06ab bleibt, wie sie war.
        U14ba: ausgenommen ist die Prüfung des Sammlers (`linux_voll_lauf.PRUEFUNG`); ihren Wert prüft LinuxEinstufung.test_u14ba_pruefung_org_linux_voll.
        U3bb: org-linux ist neu (Eintrag 112) und hat seinen eigenen Wert; die übrigen bleiben, wie sie waren."""
        ist = {p["id"]: p["zeitlimit_s"] for p in laden()["pruefungen"] if p["id"] != "org-mac-rest"}
        self.assertEqual(ist.pop(linux_voll_lauf.PRUEFUNG), LINUX_VOLL_S)
        self.assertEqual(ist.pop(linux_rest_lauf.PRUEFUNG), LINUX_REST_S)  # U3bb: org-linux ist neu, wie org-mac-rest
        self.assertEqual(ist.pop("org-linux-systemd"), LINUX_SYSTEMD_S)  # S-858: neu (Eintrag 120), nicht gelockert
        self.assertEqual(ist.pop("mdoffice-pytest"), STAND_8FF06AB_NEU["mdoffice-pytest"])  # S-1027: neu, nicht gelockert
        self.assertEqual(ist, STAND_8FF06AB)


def lauf_modul(ordner, name):
    """U2: ein Lauf-Skript der Plattform (plattformen/<ordner>/<name>.py) als eigenes Modulobjekt, ohne Eintrag in sys.modules und ohne bleibende Änderung an sys.path."""
    angabe = importlib.util.spec_from_file_location(name, PLATTFORMEN_ORDNER / ordner / f"{name}.py")
    modul = importlib.util.module_from_spec(angabe)
    with mock.patch.object(sys, "path", list(sys.path)):
        angabe.loader.exec_module(modul)
    return modul


linux_rest_lauf = lauf_modul("linux_rest", "linux_rest_lauf")

# U3 legt org-linux mit genau diesem Befehl an (Folgehinweis U3).
ORG_LINUX_BEFEHL = ["python3", "-m", "unittest", "discover", "-s", "plattformen/linux_rest", "-t", "plattformen/linux_rest", "-p", "linux_rest_lauf.py"]
LINUX_DATEI = "plattformen/linux_tests/test_nur_linux.py"
LINUX = {"id": "test_nur_linux", "datei": LINUX_DATEI, "behandlung": "bleibt_auf_linux"}
TEST = "import unittest\n\n\nclass {name}(unittest.TestCase):\n    def test_{name}(self):\n        print('LIEF {name}')\n"
TEST_LINUX = TEST.format(name="nur_linux")
IMPORTIERT = "raise RuntimeError('importiert')\n"


def flach(teil):
    for t in teil:
        if isinstance(t, unittest.TestSuite):
            yield from flach(t)
        else:
            yield t


def startordner(befehl):
    """Der Startordner einer Prüfung: bei `unittest discover` der Wert nach `-s`, bei `pytest` das erste Argument danach ohne `-`; sonst None."""
    befehl = [str(t) for t in befehl]
    if "discover" in befehl:
        rest = befehl[befehl.index("discover") + 1:]
        return rest[rest.index("-s") + 1] if "-s" in rest[:-1] else None
    if "pytest" in befehl:
        return next((t for t in befehl[befehl.index("pytest") + 1:] if not t.startswith("-")), None)
    return None


class LinuxListe(unittest.TestCase):
    """U2 (Gutachten Fassung 2, Abschnitt 4; Blocker 8): Behandlung bleibt_auf_linux. Linux-Tests liegen als ganze Dateien unter plattformen/linux_tests/, außerhalb
    jedes Startordners; Mac-Rest, Container und die vollen Mac-Suiten sammeln sie nie, der Linux-Rest-Sammler genau sie und ist auf einem anderen System rot.
    Die Weiche wird nur im Prozess über sys.platform geprüft (der Test läuft auf dem Mac und im Linux-Container)."""

    def baum_anlegen(self, linux_text=TEST_LINUX, linux_eintraege=None):
        """Kleiner Baum mit eigenem Modell (Muster test_messlauf_herkunft.VereinigungGleichMacVollauf): zwei Dateien laeuft_gleich, eine bleibt_auf_dem_mac und,
        mit `linux_text`, die Datei test_nur_linux.py unter linux_tests. `linux_eintraege` ersetzt die Linux-Einträge (Standard: einer, wenn es die Datei gibt)."""
        ordner = tempfile.TemporaryDirectory()
        self.addCleanup(ordner.cleanup)
        baum = Path(ordner.name)
        for teil in ("plattformen/tests", "plattformen/mac_rest", "plattformen/linux_rest", "model/abschnitte"):
            (baum / teil).mkdir(parents=True, exist_ok=True)
        for name in ("gleich_a", "gleich_b", "nur_mac"):
            (baum / "plattformen" / "tests" / f"test_{name}.py").write_text(TEST.format(name=name), encoding="utf-8")
        if linux_text is not None:
            (baum / LINUX_DATEI).parent.mkdir(parents=True, exist_ok=True)
            (baum / LINUX_DATEI).write_text(linux_text, encoding="utf-8")
        if linux_eintraege is None:
            linux_eintraege = [dict(LINUX)] if linux_text is not None else []
        liste = [{"id": "test_nur_mac", "datei": "plattformen/tests/test_nur_mac.py", "behandlung": "bleibt_auf_dem_mac"},
                 {"id": "test_gleich_a", "datei": "plattformen/tests/test_gleich_a.py", "behandlung": "laeuft_gleich"},
                 {"id": "test_gleich_b", "datei": "plattformen/tests/test_gleich_b.py", "behandlung": "laeuft_gleich"}, *linux_eintraege]
        (baum / "model" / "abschnitte" / "macos_tests.yaml").write_text(yaml.safe_dump({"macos_tests": liste}, allow_unicode=True), encoding="utf-8")
        for datei in ("modell_abschnitte.py", "mac_rest/mac_rest_lauf.py", "linux_rest/linux_rest_lauf.py"):
            (baum / "plattformen" / datei).write_text((PLATTFORMEN_ORDNER / datei).read_text(encoding="utf-8"), encoding="utf-8")
        return baum

    def lauf(self, baum, befehl):
        fertig = subprocess.run(befehl, cwd=baum, capture_output=True, text=True, timeout=120, stdin=subprocess.DEVNULL)
        return fertig.returncode, sorted(z.split()[1] for z in fertig.stdout.splitlines() if z.startswith("LIEF ")), fertig.stderr

    @contextmanager
    def im_baum(self, baum, plattform="linux"):
        """linux_rest_lauf im Prozess: auf `baum` umgelenkt, mit `sys.platform` = `plattform`; sys.path und sys.modules danach wie vorher."""
        with mock.patch.object(sys, "path", list(sys.path)), mock.patch.dict(sys.modules), mock.patch.object(sys, "platform", plattform), \
                mock.patch.object(linux_rest_lauf, "WURZEL", baum):
            yield

    # k1
    def test_u2_mac_rest_sammelt_sie_nicht(self):
        befehl = [sys.executable, "-m", "unittest", "discover", "-s", "plattformen/mac_rest", "-t", "plattformen/mac_rest", "-p", "mac_rest_lauf.py"]
        mac_rest_lauf = lauf_modul("mac_rest", "mac_rest_lauf")
        for mit_linux in (False, True):
            with self.subTest(mit_linux=mit_linux):
                baum = self.baum_anlegen(TEST_LINUX if mit_linux else None)
                self.assertEqual((baum / LINUX_DATEI).is_file(), mit_linux)
                code, liefen, fehler = self.lauf(baum, befehl)
                self.assertEqual((code, liefen), (0, ["nur_mac"]), fehler)
                self.assertIn("Ran 1 test", fehler)
                with mock.patch.object(mac_rest_lauf, "WURZEL", baum):
                    dateien = mac_rest_lauf.mac_dateien()
                self.assertEqual(dateien, ["plattformen/tests/test_nur_mac.py"])
                self.assertFalse([d for d in dateien if d.startswith("plattformen/linux_tests/")])

    # k2
    def test_u2_container_sammelt_sie_nicht(self):
        voll = [sys.executable, "-m", "unittest", "discover", "-s", "plattformen/tests", "-t", "plattformen/tests"]
        for mit_linux in (False, True):
            for parallel in (1, 2):
                with self.subTest(mit_linux=mit_linux, parallel=parallel):
                    baum = self.baum_anlegen(TEST_LINUX if mit_linux else None)
                    code, liefen, fehler = self.lauf(baum, container_lauf.container_befehl(voll, parallel))
                    self.assertEqual(code, 0, fehler)
                    self.assertIn("Ran 2 tests", fehler)
                    self.assertEqual([z for z in fehler.splitlines() if z.startswith("uebersprungen:")], [], fehler)
                    self.assertEqual(container_lauf.prozesszahl(fehler), parallel, fehler)
                    if parallel == 1:  # bei 2 gehen die Ausgaben der Kinder in Dateien, es zählt nur die gemeinsame Summe
                        self.assertEqual(liefen, ["gleich_a", "gleich_b"], fehler)
        # Gegenprobe: die Linux-Datei unter plattformen/tests wird abgewiesen, bevor ein Sammler sie sieht.
        baum = self.baum_anlegen(None, [{**LINUX, "datei": "plattformen/tests/test_nur_linux.py"}])
        (baum / "plattformen" / "tests" / "test_nur_linux.py").write_text(TEST_LINUX, encoding="utf-8")
        with self.im_baum(baum):
            gefunden = linux_rest_lauf.befunde(linux_rest_lauf.linux_eintraege())
        self.assertEqual(gefunden, ["test_nur_linux: datei nicht unter plattformen/linux_tests"])

    # k3
    def test_u2_linux_sammler_genau_sie(self):
        baum = self.baum_anlegen(TEST_LINUX)
        linux, tests = str(baum / "plattformen/linux_tests"), str(baum / "plattformen/tests")
        with self.im_baum(baum):
            sys.path.append(tests)
            suite = linux_rest_lauf.load_tests(unittest.TestLoader(), None, None)
            pfad = list(sys.path)
        self.assertEqual([t.id() for t in flach(suite)], ["test_nur_linux.nur_linux.test_nur_linux"])
        self.assertEqual(pfad[:2], [linux, tests])
        self.assertEqual((pfad.count(linux), pfad.count(tests)), (1, 1))

    def test_u2_linux_sammler_auf_anderem_system_rot(self):
        baum = self.baum_anlegen(IMPORTIERT)
        for plattform in ("darwin", "win32"):
            with self.subTest(plattform=plattform), self.im_baum(baum, plattform):
                with self.assertRaises(AssertionError) as fehler:
                    linux_rest_lauf.load_tests(unittest.TestLoader(), None, None)
                self.assertIn("nur unter Linux", str(fehler.exception))
                self.assertIn(f"sys.platform={plattform}", str(fehler.exception))
                self.assertNotIn("test_nur_linux", sys.modules)

    def test_u2_linux_sammler_ohne_eintrag_leer(self):
        baum = self.baum_anlegen(None)
        with self.im_baum(baum):
            suite = linux_rest_lauf.load_tests(unittest.TestLoader(), None, None)
        self.assertEqual(suite.countTestCases(), 0)

    def test_u2_linux_sammler_ungueltiger_eintrag_rot(self):
        baum = self.baum_anlegen(IMPORTIERT, [{**LINUX, "datei": "plattformen/tests/test_nur_linux.py"}])
        with self.im_baum(baum):
            with self.assertRaises(AssertionError) as fehler:
                linux_rest_lauf.load_tests(unittest.TestLoader(), None, None)
            self.assertNotIn("test_nur_linux", sys.modules)
        self.assertIn("test_nur_linux: datei nicht unter plattformen/linux_tests", str(fehler.exception))
        self.assertIn(f"{LINUX_DATEI}: nicht genau ein Eintrag", str(fehler.exception))

    def test_u2_linux_sammler_datei_ohne_test_rot(self):
        baum = self.baum_anlegen("X = 1\n")
        with self.im_baum(baum):
            with self.assertRaises(AssertionError) as fehler:
                linux_rest_lauf.load_tests(unittest.TestLoader(), None, None)
        self.assertEqual(str(fehler.exception), "Linux-Rest: plattformen/linux_tests/test_nur_linux.py liefert keinen Test")

    # k4
    def pruefe_u2_eintrag_ohne_entscheidung_rot(self):
        self.assertIn("bleibt_auf_linux", BEHANDLUNGEN)
        eintrag = "decisions/2026-12-07-091-aufnahmen-in-macos-tests.md"
        self.assertNotIn("| test_nur_linux | bleibt_auf_linux |", (REPO / eintrag).read_text(encoding="utf-8"))
        faelle = {
            "fehlt": (dict(LINUX), "Feld entscheidung fehlt"),
            "leer": ({**LINUX, "entscheidung": ""}, "Feld entscheidung fehlt"),
            "Datei fehlt": ({**LINUX, "entscheidung": "decisions/gibt-es-nicht-u2.md"}, "keine vorhandene Datei"),
            "ohne Zeile": ({**LINUX, "entscheidung": eintrag}, "nennt Test und Behandlung nicht"),
        }
        for fall, (element, grund) in faelle.items():
            with self.subTest(fall):
                befunde = entscheidung_befunde([element])
                self.assertEqual(len(befunde), 1, befunde)
                self.assertIn(grund, befunde[0])

    # k5
    def test_u2_form_der_linux_eintraege(self):
        baum = self.baum_anlegen(TEST_LINUX)
        andere = {"id": "test_nur_mac", "datei": "plattformen/tests/test_nur_mac.py", "behandlung": "bleibt_auf_dem_mac", "tests": ["X.test_x"]}
        with self.im_baum(baum):
            self.assertEqual(linux_rest_lauf.befunde([andere, dict(LINUX)]), [], "andere Behandlungen zählen nicht")

        def verschoben(b):
            (b / LINUX_DATEI).rename(b / "plattformen" / "tests" / "test_nur_linux.py")

        def extra(b):
            (b / "plattformen" / "linux_tests" / "test_extra.py").write_text(TEST.format(name="extra"), encoding="utf-8")

        def gleicher_name(ordner):
            def anlegen(b):
                (b / ordner).mkdir(parents=True, exist_ok=True)
                (b / ordner / "test_nur_linux.py").write_text(TEST_LINUX, encoding="utf-8")
            return anlegen

        faelle = {
            "1": (verschoben, [{**LINUX, "datei": "plattformen/tests/test_nur_linux.py"}], "test_nur_linux: datei nicht unter plattformen/linux_tests"),
            "2": (None, [{**LINUX, "id": "test_anders"}], "test_anders: id ungleich Dateiname"),
            "3": (None, [{**LINUX, "tests": ["X.test_x"]}], "test_nur_linux: tests nicht erlaubt"),
            "4": (None, [dict(LINUX), {"id": "test_fehlt", "datei": "plattformen/linux_tests/test_fehlt.py", "behandlung": "bleibt_auf_linux"}],
                  "test_fehlt: datei fehlt"),
            "5": (extra, [dict(LINUX)], "plattformen/linux_tests/test_extra.py: nicht genau ein Eintrag"),
            "6": (gleicher_name("plattformen/tests"), [dict(LINUX)], "test_nur_linux: Name schon in plattformen/tests oder bootstrap/tests"),
            "6 bootstrap": (gleicher_name("bootstrap/tests"), [dict(LINUX)], "test_nur_linux: Name schon in plattformen/tests oder bootstrap/tests"),
        }
        for fall, (vorbereiten, eintraege, erwartet) in faelle.items():
            with self.subTest(fall):
                baum = self.baum_anlegen(TEST_LINUX)
                if vorbereiten:
                    vorbereiten(baum)
                with self.im_baum(baum):
                    gefunden = linux_rest_lauf.befunde(eintraege)
                self.assertEqual(len(gefunden), 1, gefunden)
                self.assertEqual(gefunden, [erwartet])

    def test_u2_linux_ordner_in_keinem_startordner(self):
        daten = laden()
        org = next(z for z in daten["produkt_pruefungen"] if z["produkt"] == "organisation")
        kennungen = [*org["vor_zustimmung"], "org-plattform-pytest", "org-mac-rest", linux_voll_lauf.PRUEFUNG, linux_rest_lauf.PRUEFUNG]  # U3bb: org-linux
        self.assertTrue(org["vor_zustimmung"])
        pruefungen = {p["id"]: p for p in daten["pruefungen"]}
        linux = PurePosixPath(linux_rest_lauf.ORDNER)
        self.assertEqual(str(linux), "plattformen/linux_tests")
        for kennung in kennungen:
            with self.subTest(kennung):
                start = startordner(pruefungen[kennung]["befehl"])
                self.assertIsNotNone(start, f"{kennung}: Startordner nicht feststellbar")
                ort = PurePosixPath(start)
                self.assertFalse(ort == linux or ort in linux.parents, f"{kennung}: Startordner {start} sammelte {linux}")
        # U14ba: Der Startordner des Linux-Vollaufs ist genau plattformen/linux_voll, weder plattformen/linux_tests noch darüber.
        self.assertEqual(startordner(pruefungen[linux_voll_lauf.PRUEFUNG]["befehl"]), "plattformen/linux_voll")

    def test_u2_echte_liste_ohne_linux_eintrag_solange_org_linux_fehlt(self):
        """U3bb (angepasst, Eintrag 112): org-linux steht im Modell, also gibt es Linux-Einträge, und die Liste ist gültig. Der Fall „ohne org-linux kein
        Linux-Eintrag“ bleibt als Regel: Fehlte org-linux, liefen diese Tests in keiner Messung."""
        daten = laden()
        self.assertEqual((linux_rest_lauf.BEHANDLUNG, linux_rest_lauf.PRUEFUNG), ("bleibt_auf_linux", "org-linux"))
        eintraege = [e for e in daten["macos_tests"] if e["behandlung"] == linux_rest_lauf.BEHANDLUNG]
        org_linux = [p for p in daten["pruefungen"] if p["id"] == linux_rest_lauf.PRUEFUNG]
        if not org_linux:
            self.assertEqual(eintraege, [], "Linux-Eintrag ohne org-linux: diese Tests liefen in keiner Messung")
        self.assertEqual(len(org_linux), 1, "U3bb: org-linux genau einmal im Modell")
        self.assertTrue(eintraege, "U3bb: mit org-linux mindestens ein Eintrag bleibt_auf_linux")
        p = org_linux[0]
        self.assertEqual((p.get("art"), p.get("nur_vor_zustimmung"), [str(t) for t in p.get("befehl", [])]), ("test", True, ORG_LINUX_BEFEHL))
        self.assertEqual(linux_rest_lauf.befunde(daten["macos_tests"]), [])

    # k6
    def test_u2_mac_eintraege_unveraendert(self):
        mac_rest_lauf = lauf_modul("mac_rest", "mac_rest_lauf")
        soll = {e["datei"] for e in laden()["macos_tests"] if e["behandlung"] == "bleibt_auf_dem_mac"}
        self.assertTrue(soll)
        self.assertEqual(set(mac_rest_lauf.mac_dateien()), soll)
        self.assertIn('mac = [e for e in liste if e["behandlung"] == "bleibt_auf_dem_mac"]', container_lauf.SAMMLER)

    # U3a k6 (Festlegung (b)): pytest aus der Wurzel sammelt keine Linux-Testdatei.
    def test_u3a_pytest_sammelt_linux_tests_nicht(self):
        conftest = PLATTFORMEN_ORDNER / "linux_tests" / "conftest.py"
        conftest_text = conftest.read_text(encoding="utf-8")
        x_datei = "plattformen/linux_tests/x_test.py"

        def baum_mit(linux_text, mit_conftest):
            baum = self.baum_anlegen(linux_text)
            (baum / x_datei).write_text("raise RuntimeError('importiert_x')\n", encoding="utf-8")
            if mit_conftest:
                (baum / "plattformen" / "linux_tests" / "conftest.py").write_text(conftest_text, encoding="utf-8")
            return baum

        def sammeln(baum, *argumente):
            befehl = [sys.executable, "-m", "pytest", "-q", "--collect-only", "-p", "no:cacheprovider", *argumente]
            fertig = subprocess.run(befehl, cwd=baum, capture_output=True, text=True, timeout=120, stdin=subprocess.DEVNULL)
            return fertig.returncode, fertig.stdout + fertig.stderr

        # (a) aus der Wurzel, (b) mit dem Startordner plattformen/tests
        baum = baum_mit(IMPORTIERT, True)
        code, ausgabe = sammeln(baum)
        self.assertEqual(code, 0, ausgabe)
        self.assertIn("plattformen/tests/test_gleich_a.py", ausgabe)
        self.assertNotIn("linux_tests", ausgabe)
        self.assertNotIn("importiert", ausgabe)
        code, ausgabe = sammeln(baum, "plattformen/tests")
        self.assertEqual(code, 0, ausgabe)
        self.assertIn("plattformen/tests/test_gleich_a.py", ausgabe)
        self.assertNotIn("linux_tests", ausgabe)

        # (c) Gegenprobe ohne conftest.py: beide Standardmuster werden gesammelt und scheitern beim Import.
        ohne = baum_mit(IMPORTIERT, False)
        code, ausgabe = sammeln(ohne)
        self.assertNotEqual(code, 0, ausgabe)
        self.assertRegex(ausgabe, r"importiert(?!_x)")
        self.assertIn("importiert_x", ausgabe)

        # (d) Der Linux-Rest-Sammler lädt die conftest.py nie.
        harmlos = baum_mit(TEST_LINUX, True)
        ziel = (harmlos / "plattformen" / "linux_tests" / "conftest.py").resolve()
        with self.im_baum(harmlos):
            vorher = sys.modules.get("conftest")
            sys.path.append(str(harmlos / "plattformen/tests"))
            suite = linux_rest_lauf.load_tests(unittest.TestLoader(), None, None)
            self.assertEqual([t.id() for t in flach(suite)], ["test_nur_linux.nur_linux.test_nur_linux"])
            self.assertIs(sys.modules.get("conftest"), vorher)
            geladen = [name for name, modul in list(sys.modules.items())
                       if isinstance(getattr(modul, "__file__", None), str) and Path(modul.__file__).resolve() == ziel]
            self.assertEqual(geladen, [])
            self.assertEqual(linux_rest_lauf.befunde(linux_rest_lauf.linux_eintraege()), [])

        # (e) Die echte conftest.py: genau ein Docstring und genau eine Zuweisung collect_ignore_glob = ["*.py"].
        koerper = ast.parse(conftest_text).body
        self.assertEqual(len(koerper), 2)
        self.assertIsInstance(koerper[0], ast.Expr)
        self.assertIsInstance(koerper[0].value, ast.Constant)
        self.assertIsInstance(koerper[0].value.value, str)
        zuweisung = koerper[1]
        self.assertIsInstance(zuweisung, ast.Assign)
        self.assertEqual([ast.dump(z) for z in zuweisung.targets], [ast.dump(ast.Name(id="collect_ignore_glob", ctx=ast.Store()))])
        self.assertEqual(ast.literal_eval(zuweisung.value), ["*.py"])
        self.assertIsInstance(zuweisung.value, ast.List)

        # (f) Unter plattformen/linux_tests/ liegen genau die Testdateien der Einträge mit bleibt_auf_linux (U3bb, vorher: keine, sie kamen erst mit U3b).
        echt = PLATTFORMEN_ORDNER / "linux_tests"
        gefunden = sorted(p.name for p in echt.iterdir() if fnmatch.fnmatchcase(p.name, "test_*.py") or fnmatch.fnmatchcase(p.name, "*_test.py"))
        soll = sorted(e["datei"].rpartition("/")[2] for e in laden()["macos_tests"] if e["behandlung"] == linux_rest_lauf.BEHANDLUNG)
        self.assertTrue(soll, "U3bb: die ersten Linux-Testdateien")
        self.assertEqual(gefunden, soll)

        # (g) Der Sammler selbst passt auf keines der beiden Standardmuster von pytest.
        for muster in ("test_*.py", "*_test.py"):
            self.assertFalse(fnmatch.fnmatchcase("linux_rest_lauf.py", muster), muster)


# U3bb (Umzug WSL, Eintrag 112): org-linux und die ersten Linux-Testdateien im Modell.
EINTRAG_112 = "decisions/2026-12-12-112-u3bb-linux-pruefort-bleibt-auf-linux.md"
ORG_LINUX = {"id": "org-linux", "art": "test", "befehl": ORG_LINUX_BEFEHL, "zeitlimit_s": LINUX_REST_S, "umgebung": "pruefumgebung", "nur_vor_zustimmung": True}
U3BB_LINUX_TESTS = ["test_linux_sandbox_bwrap", "test_linux_betriebsumgebung"]
# U11b (Nachtrag U11b an Eintrag 112): die dritte Linux-Testdatei, nach den beiden aus U3bb in Modellreihenfolge.
U11B_LINUX_TESTS = ["test_linux_takt_systemd"]
LINUX_TESTS = U3BB_LINUX_TESTS  # S-858: test_linux_takt_systemd steht nicht mehr in org-linux (Prüfung org-linux-systemd)
U11B_DATEI = "plattformen/linux_systemd_tests/linux_takt_systemd_faelle.py"  # S-858: kein Name nach pytest-Muster (ML-3713)


class U3bbLinuxRest(unittest.TestCase):
    """U3bb k2 bis k4: die Prüfung org-linux in der Form der U2-Tests, der gemeinsame Entscheidungseintrag für bleibt_auf_linux, der Kopfkommentar der Liste und
    die ersten Linux-Testdateien, die auf dem Mac keine Prüfung sammelt."""

    def linux(self):
        return [e for e in laden()["macos_tests"] if e["behandlung"] == linux_rest_lauf.BEHANDLUNG]

    # k2
    def test_s2_org_linux_im_modell(self):
        """Am alten Stand rot: org-linux fehlte im Modell."""
        daten = laden()
        treffer = [p for p in daten["pruefungen"] if p["id"] == linux_rest_lauf.PRUEFUNG]
        self.assertEqual([{**p, "befehl": [str(t) for t in p["befehl"]]} for p in treffer], [ORG_LINUX])
        voll = next(p for p in daten["pruefungen"] if p["id"] == linux_voll_lauf.PRUEFUNG)
        self.assertEqual(treffer[0]["umgebung"], voll["umgebung"])
        for zeile in daten["produkt_pruefungen"]:
            for schluessel in ("vor_zustimmung", "pruefungen", "messlauf_nur_mit_auswahl"):
                with self.subTest(produkt=zeile["produkt"], schluessel=schluessel):
                    self.assertNotIn(linux_rest_lauf.PRUEFUNG, zeile.get(schluessel, []), "nicht in vor_zustimmung, keine Anbindung (U3bc)")
        self.assertEqual(startordner(treffer[0]["befehl"]), "plattformen/linux_rest")
        self.assertLessEqual(treffer[0]["zeitlimit_s"], lauf_modul("linux_pruefort", "linux_pruefort").ZEITLIMIT_MAX_S)

    # k3
    def pruefe_s3_eintrag_112_traegt_die_linux_tests(self):
        """Am alten Stand rot: Es gab weder den Eintrag noch einen Eintrag bleibt_auf_linux. U11b: Die Liste ist um die Zeile aus dem Nachtrag U11b länger
        (LINUX_TESTS), die Gegenprobe bleibt an der ersten Zeile aus U3bb."""
        eintraege = self.linux()
        self.assertEqual([e["id"] for e in eintraege], LINUX_TESTS)
        self.assertEqual({e["entscheidung"] for e in eintraege}, {EINTRAG_112})
        self.assertEqual(entscheidung_befunde(eintraege), [])
        text = (REPO / EINTRAG_112).read_text(encoding="utf-8")
        zeilen = [z for z in text.splitlines() if z.startswith("| test_") and "| bleibt_auf_linux |" in z]
        # S-858: Eintrag 112 ist append-only und behält die Zeile aus dem Nachtrag U11b; der Test steht nicht mehr in der Liste (Eintrag 120).
        self.assertEqual([z.split("|")[1].strip() for z in zeilen], LINUX_TESTS + U11B_LINUX_TESTS, "genau eine Zeile je früherem Eintrag, in Modellreihenfolge")
        regel = lauf_modul("linux_pruefort", "linux_pruefort").SUDO_REGEL
        self.assertIn(" ".join(regel.split()), " ".join(text.replace("`", "").split()), "die sudo-Regel wörtlich")
        self.assertIn("Lockert: nein.", text)
        for wort in ("Eintrag 107", "/usr/bin/bwrap", "Netz-Namensraum", "U16a-M1", "localhost:2201", "DHCP", "192.0.2.1", "cron", "/mnt/wsl",
                     "WSL-Kernel", "U3ba-F4"):
            with self.subTest(wort=wort):
                self.assertIn(wort, text)
        # Gegenprobe: ohne die Zeile zu einem Test ein Befund.
        ordner = tempfile.TemporaryDirectory()
        self.addCleanup(ordner.cleanup)
        wurzel = Path(ordner.name)
        (wurzel / "decisions").mkdir()
        (wurzel / EINTRAG_112).write_text(text.replace(zeilen[0] + "\n", ""), encoding="utf-8")
        with mock.patch(f"{__name__}.REPO", wurzel):
            befunde = entscheidung_befunde(eintraege)
        self.assertEqual(befunde, [f"{U3BB_LINUX_TESTS[0]}: {EINTRAG_112} nennt Test und Behandlung nicht"])

    def test_s3_kopfkommentar_nennt_bleibt_auf_linux(self):
        """Am alten Stand rot: Der Kopfkommentar nannte bleibt_auf_linux nicht."""
        zeilen = (MODELL / "abschnitte" / "macos_tests.yaml").read_text(encoding="utf-8").splitlines()
        kopf = zeilen[:zeilen.index("macos_tests:")]
        self.assertTrue(kopf and all(z.startswith("#") for z in kopf), kopf)
        text = "\n".join(kopf)
        for wort in ("bleibt_auf_linux", "plattformen/linux_tests/", "org-linux", "linux_pruefort", "Eintrag 112"):
            with self.subTest(wort=wort):
                self.assertIn(wort, text)

    # k4
    def test_s4_linux_testdateien_da_und_auf_dem_mac_nicht_gesammelt(self):
        """Am alten Stand rot: Es gab keine Linux-Testdatei. U11b: auch die dritte Datei (LINUX_TESTS)."""
        eintraege = self.linux()
        self.assertEqual([e["datei"] for e in eintraege], [f"plattformen/linux_tests/{i}.py" for i in LINUX_TESTS])
        mac_rest_lauf = lauf_modul("mac_rest", "mac_rest_lauf")
        for e in eintraege:
            with self.subTest(e["id"]):
                self.assertTrue((REPO / e["datei"]).is_file())
                self.assertEqual(suite_von(e["datei"]), [])
                self.assertNotIn(e["datei"], mac_rest_lauf.mac_dateien())
                # Die Datei liefert Tests (Sammlung ohne Ausführung, wie der Linux-Rest-Lauf mit seinem Ordner vorn in sys.path).
                ordner = str((REPO / e["datei"]).parent)
                with mock.patch.object(sys, "path", [ordner, *sys.path]), mock.patch.dict(sys.modules):
                    geladen = unittest.TestLoader().discover(ordner, pattern=e["datei"].rpartition("/")[2], top_level_dir=ordner)
                self.assertGreater(geladen.countTestCases(), 0)
        self.assertEqual(linux_voll_lauf.befunde(laden()["macos_tests"]), [])
        # pytest sammelt im echten Repo unter plattformen/linux_tests/ nichts (conftest.py), auch mit dem Ordner als Argument.
        befehl = [sys.executable, "-m", "pytest", "-q", "--collect-only", "-p", "no:cacheprovider", "plattformen/linux_tests"]
        fertig = subprocess.run(befehl, cwd=REPO, capture_output=True, text=True, timeout=120, stdin=subprocess.DEVNULL)
        ausgabe = fertig.stdout + fertig.stderr
        self.assertEqual(fertig.returncode, 5, ausgabe)  # keine Tests gesammelt
        for kennung in LINUX_TESTS:
            self.assertNotIn(kennung, ausgabe)


def takt_systemd_modul():
    """U11b: die Linux-Testdatei als eigenes Modulobjekt (ohne Eintrag in sys.modules), um ihre Hilfen auf dem Mac zu prüfen; kein Test darin läuft."""
    angabe = importlib.util.spec_from_file_location("test_linux_takt_systemd_hilfen", REPO / U11B_DATEI)
    modul = importlib.util.module_from_spec(angabe)
    angabe.loader.exec_module(modul)
    return modul


class U11bTaktSystemd(unittest.TestCase):
    """U11b (Umzug WSL): Festlegungen 1 bis 3 für test_linux_takt_systemd.py (linux_tests), auf dem Mac prüfbar. Die Tests darin laufen nur in
    org-linux; hier stehen der Eintrag im Modell und im Nachtrag U11b an Eintrag 112, das Register, das Überspringen mit Grund ohne Benutzer-Manager und
    das Aufräumen mit eindeutigen Namen."""

    def pruefe_s1_eintrag_im_modell_nachtrag_112_und_register(self):
        """S-858 (k1, k2): Der Test steht nicht mehr in der Mac-Liste und nicht mehr in org-linux (linux_tests und Liste ohne ihn), die Datei liegt unter
        plattformen/linux_systemd_tests/ und steht genau einmal in paket/manifest.txt; die Zeile im Nachtrag U11b von Eintrag 112 bleibt (append-only)."""
        self.assertEqual([e for e in laden()["macos_tests"] if e["id"] == U11B_LINUX_TESTS[0]], [])
        self.assertEqual([e for e in laden()["macos_tests"] if e["datei"] == U11B_DATEI], [])
        self.assertEqual(linux_rest_lauf.befunde(laden()["macos_tests"]), [])
        self.assertTrue((REPO / U11B_DATEI).is_file())
        self.assertFalse((REPO / "plattformen" / "linux_tests" / "test_linux_takt_systemd.py").exists(), "nicht mehr unter org-linux")
        text = (REPO / EINTRAG_112).read_text(encoding="utf-8")
        nachtrag = text.index("Nachtrag U11b")
        self.assertLess(text.index("Nachtrag U6d"), nachtrag, "angehängt nach dem letzten Nachtrag")
        self.assertGreater(text.index(f"| {U11B_LINUX_TESTS[0]} | bleibt_auf_linux |"), nachtrag, "die Zeile steht im Nachtrag, nicht in der Tabelle von U3bb")
        manifest = (REPO / "paket" / "manifest.txt").read_text(encoding="utf-8").splitlines()
        self.assertEqual(manifest.count(U11B_DATEI), 1)
        self.assertEqual(manifest.count("plattformen/linux_tests/test_linux_takt_systemd.py"), 0)
        self.assertEqual(manifest.count("plattformen/linux_systemd_tests/test_linux_takt_systemd.py"), 0)
        self.assertFalse((REPO / "plattformen" / "linux_systemd_tests" / "test_linux_takt_systemd.py").exists(), "kein Name nach pytest-Muster")

    def test_s2_ueberspringt_mit_grund_ohne_benutzer_manager(self):
        """Am alten Stand rot: Es gab die Datei nicht. Festlegung 2: Ohne systemctl, mit Exit ungleich 0, ohne Wert oder mit Fehler beim Aufruf nennt
        `manager_fehlt` einen Grund; mit Version leer. Jede Klasse mit Tests erbt von `TaktSystemdTest` und überspringt dann in setUpClass mit „U11b: <Grund>“,
        nie still grün."""
        modul = takt_systemd_modul()
        with mock.patch.object(modul.shutil, "which", return_value=None):
            self.assertEqual(modul.manager_fehlt(), "kein systemctl auf dem PATH")
        faelle = {
            "ohne Bus": (subprocess.CompletedProcess([], 1, "", "Failed to connect to bus: No medium found\n"), "Exit 1, Failed to connect to bus"),
            "ohne Wert": (subprocess.CompletedProcess([], 0, "Version=\n", ""), "Exit 0"),
            "fremde Form": (subprocess.CompletedProcess([], 0, "ActiveState=active\n", ""), "Exit 0"),
            "Zeitlimit": (subprocess.TimeoutExpired("systemctl", 60), "TimeoutExpired"),
            "OSError": (OSError("weg"), "OSError"),
        }
        for fall, (antwort, teil) in faelle.items():
            with self.subTest(fall), mock.patch.object(modul.shutil, "which", return_value="/usr/bin/systemctl"), \
                    mock.patch.object(modul, "_systemctl", side_effect=[antwort]) as aufruf:
                grund = modul.manager_fehlt()
            self.assertTrue(grund, fall)
            self.assertIn(teil, grund)
            self.assertEqual(aufruf.call_args.args, ("show", "-p", "Version"))
        with mock.patch.object(modul.shutil, "which", return_value="/usr/bin/systemctl"), \
                mock.patch.object(modul, "_systemctl", return_value=subprocess.CompletedProcess([], 0, "Version=255.4-1ubuntu8\n", "")):
            self.assertEqual(modul.manager_fehlt(), "")
        klassen = [k for k in vars(modul).values() if isinstance(k, type) and issubclass(k, unittest.TestCase)
                   and unittest.TestLoader().getTestCaseNames(k)]
        self.assertEqual(sorted(k.__name__ for k in klassen), ["DaemonReload", "Einspielen", "Fragment", "ZustandUndUnit"])
        for klasse in klassen:
            with self.subTest(klasse=klasse.__name__):
                self.assertTrue(issubclass(klasse, modul.TaktSystemdTest))
                with mock.patch.object(modul, "manager_fehlt", return_value="kein Bus"), self.assertRaises(unittest.SkipTest) as fall:
                    klasse.setUpClass()
                self.assertEqual(str(fall.exception), "U11b: kein Bus")
                with mock.patch.object(modul, "manager_fehlt", return_value=""):
                    klasse.setUpClass()  # mit Manager kein Übersprung
                klasse.doClassCleanups()

    def test_s3_eindeutige_namen_und_aufraeumen_auch_bei_fehler(self):
        """Am alten Stand rot: Es gab die Datei nicht. Festlegung 3: Namen je Aufruf neu, nie `coaseai-takt.service`; `abraeumen` ruft für jede verknüpfte
        Unit stop, disable, reset-failed (jüngste zuerst), danach einmal daemon-reload, auch wenn ein Schritt scheitert, und beendet übrige Prozesse mit der
        Marke; ohne verknüpfte Unit und ohne Marke ruft es nichts."""
        modul = takt_systemd_modul()
        self.assertEqual(modul.ECHTE_UNIT, "coaseai-takt.service")
        namen = {modul.eindeutiger_name(art, endung) for art, endung in (("takt", ".service"), ("waechter", ".timer")) for _ in range(100)}
        self.assertEqual(len(namen), 200)
        for name in namen:
            self.assertRegex(name, modul.NAME)
            self.assertNotEqual(name, modul.ECHTE_UNIT)
        self.assertIsNone(modul.NAME.fullmatch(modul.ECHTE_UNIT))
        aufrufe, getoetet = [], []

        def systemctl(*argumente):
            aufrufe.append(argumente)
            if argumente == ("stop", "b.service"):
                raise subprocess.TimeoutExpired("systemctl", 60)
            return subprocess.CompletedProcess([], 1, "", "")

        with mock.patch.object(modul, "_systemctl", systemctl), mock.patch.object(modul.einspielen, "_proc_pids", return_value={4711}), \
                mock.patch.object(modul.os, "kill", lambda pid, sig: getoetet.append((pid, sig))):
            fehler = modul.abraeumen(["a.service", "b.service"], "marke")
        self.assertEqual(aufrufe, [("stop", "b.service"), ("disable", "b.service"), ("reset-failed", "b.service"), ("stop", "a.service"),
                                   ("disable", "a.service"), ("reset-failed", "a.service"), ("daemon-reload",)])
        self.assertEqual(fehler, ["stop b.service: TimeoutExpired"])
        self.assertEqual(getoetet, [(4711, modul.signal.SIGKILL)])
        aufrufe.clear()
        with mock.patch.object(modul, "_systemctl", systemctl), mock.patch.object(modul.einspielen, "_proc_pids", side_effect=AssertionError("nie")):
            self.assertEqual(modul.abraeumen([], ""), [])
        self.assertEqual(aufrufe, [])


# U14a (Umzug WSL, Gutachten Fassung 2, Abschnitt 4, Story U14, Teil a): Linux-Einstufung der Mac-Liste und Sammler des Linux-Vollaufs.
linux_voll_lauf = lauf_modul("linux_voll", "linux_voll_lauf")
VOLL_FELDER = ("linux_lauf", "linux_ohne", "linux_entscheidung")
VOLL_ENTSCHEIDUNG = "decisions/2026-12-10-u14a-probe.md"
TEST_TEIL = ("import unittest\n\n\nclass Eins(unittest.TestCase):\n    def test_eins(self):\n        print('LIEF eins')\n\n\n"
             "class Zwei(unittest.TestCase):\n    def test_zwei(self):\n        print('LIEF zwei')\n")
TEST_DARWIN = ("import sys\nimport unittest\n\n\nclass Fall(unittest.TestCase):\n    @unittest.skipUnless(sys.platform == 'darwin', 'nur macOS')\n"
               "    def test_nur_darwin(self):\n        pass\n\n    def test_normal(self):\n        pass\n")


def discover_befehl(*rest):
    return ["python3", "-m", "unittest", "discover", *rest]


VOLL_PRUEFUNGEN = [
    {"id": "org-a", "art": "test", "befehl": discover_befehl("-s", "plattformen/tests", "-t", "plattformen/tests", "-p", "test_[a-l]*.py")},
    {"id": "org-b", "art": "test", "befehl": discover_befehl("-s", "plattformen/tests", "-t", "plattformen/tests", "-p", "test_[m-z]*.py")},
    {"id": "org-c", "art": "test", "befehl": discover_befehl("-s", "plattformen/tests", "-p", "keins_*.py")},
]
VOLL_REIHENFOLGE = ["org-b", "org-a"]  # bewusst nicht alphabetisch: es gilt die Reihenfolge des Modells
VOLL_DATEIEN = {
    "plattformen/tests/test_gleich_a.py": TEST.format(name="gleich_a"),
    "plattformen/tests/test_gleich_b.py": TEST.format(name="gleich_b"),
    "plattformen/tests/test_mac_mit.py": TEST.format(name="mac_mit"),
    "plattformen/tests/test_mac_ohne.py": IMPORTIERT,
    "plattformen/tests/test_mac_teil.py": TEST_TEIL,
}
VOLL_GESAMMELT = ["test_mac_mit.mac_mit.test_mac_mit", "test_mac_teil.Zwei.test_zwei", "test_gleich_a.gleich_a.test_gleich_a",
                  "test_gleich_b.gleich_b.test_gleich_b"]


def voll_eintraege():
    """Die Einträge des kleinen Baums: zwei laeuft_gleich, je einer mit `mit`, `ohne` ohne `tests` und `ohne` mit `tests` (zwei Klassen)."""
    mac = {"behandlung": "bleibt_auf_dem_mac", "linux_entscheidung": VOLL_ENTSCHEIDUNG}
    return [{"id": "test_gleich_a", "datei": "plattformen/tests/test_gleich_a.py", "behandlung": "laeuft_gleich"},
            {"id": "test_gleich_b", "datei": "plattformen/tests/test_gleich_b.py", "behandlung": "laeuft_gleich"},
            {"id": "test_mac_mit", "datei": "plattformen/tests/test_mac_mit.py", **mac, "linux_lauf": "mit"},
            {"id": "test_mac_ohne", "datei": "plattformen/tests/test_mac_ohne.py", **mac, "linux_lauf": "ohne"},
            {"id": "test_mac_teil", "datei": "plattformen/tests/test_mac_teil.py", **mac, "linux_lauf": "ohne", "tests": ["Eins.test_eins"]}]


def voll_baum(fall, eintraege=None, dateien=None, pruefungen=None, vor_zustimmung=None):
    """U14a: kleiner Baum mit eigenem Modell (Muster LinuxListe.baum_anlegen): Testdateien, `model/abschnitte/macos_tests.yaml`, ein kleines
    `model/platforms.yaml` mit `pruefungen` und `produkt_pruefungen` (Produkt organisation) und Kopien von modell_abschnitte und den drei Lauf-Skripten.
    `fall` ist der TestCase, der den Ordner aufräumt. None heißt jeweils der Standard dieses Moduls."""
    ordner = tempfile.TemporaryDirectory()
    fall.addCleanup(ordner.cleanup)
    baum = Path(ordner.name)
    for teil in ("plattformen/tests", "plattformen/mac_rest", "plattformen/linux_rest", "plattformen/linux_voll", "bootstrap/tests", "model/abschnitte",
                 "decisions"):
        (baum / teil).mkdir(parents=True, exist_ok=True)
    for pfad, text in (VOLL_DATEIEN if dateien is None else dateien).items():
        (baum / pfad).parent.mkdir(parents=True, exist_ok=True)
        (baum / pfad).write_text(text, encoding="utf-8")
    liste = voll_eintraege() if eintraege is None else eintraege
    (baum / "model" / "abschnitte" / "macos_tests.yaml").write_text(yaml.safe_dump({"macos_tests": liste}, allow_unicode=True), encoding="utf-8")
    platforms = {"pruefungen": VOLL_PRUEFUNGEN if pruefungen is None else pruefungen,
                 "produkt_pruefungen": [{"produkt": "organisation", "vor_zustimmung": list(VOLL_REIHENFOLGE if vor_zustimmung is None else vor_zustimmung)}]}
    (baum / "model" / "platforms.yaml").write_text(yaml.safe_dump(platforms, allow_unicode=True), encoding="utf-8")
    for datei in ("modell_abschnitte.py", "mac_rest/mac_rest_lauf.py", "linux_rest/linux_rest_lauf.py", "linux_voll/linux_voll_lauf.py"):
        (baum / "plattformen" / datei).write_text((PLATTFORMEN_ORDNER / datei).read_text(encoding="utf-8"), encoding="utf-8")
    return baum


@contextmanager
def voll_im_baum(baum, plattform="linux"):
    """linux_voll_lauf im Prozess: auf `baum` umgelenkt, mit `sys.platform` = `plattform`; sys.path und sys.modules danach wie vorher."""
    with mock.patch.object(sys, "path", list(sys.path)), mock.patch.dict(sys.modules), mock.patch.object(sys, "platform", plattform), \
            mock.patch.object(linux_voll_lauf, "WURZEL", baum):
        yield


def kennungen_von(suite):
    return [t.id() for t in flach(suite)]


def linux_entscheidung_befunde(eintraege, wurzel=REPO):
    """U14a (Festlegung 2): Je Eintrag mit `linux_lauf` ohne gültigen Entscheidungseintrag ein Befund. Gültig: `linux_entscheidung` nennt eine Datei unter
    decisions/ mit einer Tabellenzeile, die mit genau `| <id> | linux_lauf: <wert> | lockert: <ja|nein> |` beginnt, und jeder Name aus `linux_ohne` steht in
    derselben Datei. U14ba (Festlegung 3, Gruender 10.12.: kein Weg zurück, nach der Transitionsphase ist der Mac raus): „lockert“ beurteilt den Endstand ohne Mac,
    `lockert: nein` genau bei `mit` ohne `linux_ohne`, sonst `lockert: ja` (Grund mit Messbeleg und U13b); das prüft `lockert_befunde`, hier nur ja|nein.
    Dieselbe Form verwendet der Entscheidungseintrag von U14ba (Eintrag 111)."""
    wurzel = Path(wurzel)
    befunde = []
    for e in eintraege:
        if "linux_lauf" not in e:
            continue
        kennung = e.get("id")
        verweis = str(e.get("linux_entscheidung") or "").strip()
        if not verweis:
            befunde.append(f"{kennung}: Feld linux_entscheidung fehlt")
            continue
        datei = (wurzel / verweis).resolve()
        if not datei.is_relative_to((wurzel / "decisions").resolve()) or not datei.is_file():
            befunde.append(f"{kennung}: {verweis} ist keine vorhandene Datei unter decisions/")
            continue
        text = datei.read_text(encoding="utf-8")
        anfang = f"| {kennung} | linux_lauf: {e['linux_lauf']} |"
        zeilen = [z for z in text.splitlines() if z.startswith(anfang)]
        if not zeilen:
            befunde.append(f"{kennung}: {verweis} nennt Test und linux_lauf nicht")
        elif not any(z.startswith(f"{anfang} lockert: {wert} |") for z in zeilen for wert in ("ja", "nein")):
            befunde.append(f"{kennung}: {verweis} nennt lockert nicht als ja oder nein")
        namen = e.get("linux_ohne")
        for name in namen if isinstance(namen, list) else ():
            if str(name) not in text:
                befunde.append(f"{kennung}: {verweis} nennt {name} aus linux_ohne nicht")
    return befunde


class LinuxVariante(unittest.TestCase):
    """U14a: Datenform der Linux-Einstufung je Eintrag der Mac-Liste (`linux_lauf`, `linux_ohne`, `linux_entscheidung`) und ihre Entscheidungsbindung.
    U14c (mit U14b): Die Einstufung steht im Modell, gebunden an Eintrag 108. U14ba: neu eingestuft nach Messung M2, gebunden an Eintrag 111."""

    def entscheidung_anlegen(self, text, name="u14a.md"):
        ordner = tempfile.TemporaryDirectory()
        self.addCleanup(ordner.cleanup)
        wurzel = Path(ordner.name)
        (wurzel / "decisions").mkdir()
        (wurzel / "decisions" / name).write_text(text, encoding="utf-8")
        return wurzel, f"decisions/{name}"

    def pruefe_u14a_jede_variante_hat_entscheidung(self):
        wurzel, verweis = self.entscheidung_anlegen("| test_mac_mit | linux_lauf: mit | lockert: nein |\n\nAusgenommen: Fall.test_nur_darwin\n")
        ohne_zeile = "decisions/ohne-zeile.md"
        (wurzel / ohne_zeile).write_text("Nur Text, keine Zeile zu test_mac_mit; Fall.test_nur_darwin steht hier.\n", encoding="utf-8")
        gueltig = {"id": "test_mac_mit", "datei": "plattformen/tests/test_mac_mit.py", "behandlung": "bleibt_auf_dem_mac", "linux_lauf": "mit",
                   "linux_ohne": ["Fall.test_nur_darwin"], "linux_entscheidung": verweis}
        self.assertEqual(linux_entscheidung_befunde([gueltig], wurzel), [])
        ohne = {k: v for k, v in gueltig.items() if k != "linux_entscheidung"}
        faelle = {
            "Feld fehlt": (ohne, wurzel, "Feld linux_entscheidung fehlt"),
            "leer": ({**ohne, "linux_entscheidung": " "}, wurzel, "Feld linux_entscheidung fehlt"),
            "Datei fehlt": ({**ohne, "linux_entscheidung": "decisions/gibt-es-nicht-u14a.md"}, wurzel, "keine vorhandene Datei unter decisions/"),
            "außerhalb": ({**ohne, "linux_entscheidung": "decisions/../model/platforms.yaml"}, REPO, "keine vorhandene Datei unter decisions/"),
            "Ordner": ({**ohne, "linux_entscheidung": "decisions"}, wurzel, "keine vorhandene Datei unter decisions/"),
            "ohne Zeile": ({**ohne, "linux_entscheidung": ohne_zeile, "linux_ohne": ["Fall.test_nur_darwin"]}, wurzel, "nennt Test und linux_lauf nicht"),
            "anderer Wert": ({**{k: v for k, v in gueltig.items() if k != "linux_ohne"}, "linux_lauf": "ohne"}, wurzel, "nennt Test und linux_lauf nicht"),
            "Name fehlt": ({**gueltig, "linux_ohne": ["Fall.test_anders"]}, wurzel, "nennt Fall.test_anders aus linux_ohne nicht"),
        }
        for fall, (eintrag, ort, grund) in faelle.items():
            with self.subTest(fall):
                befunde = linux_entscheidung_befunde([eintrag], ort)
                self.assertEqual(len(befunde), 1, befunde)
                self.assertIn(grund, befunde[0])
                self.assertTrue(befunde[0].startswith("test_mac_mit: "), befunde)
        # Ohne Einstufung gibt es nichts zu binden. Die echte Liste ist seit U14c eingestuft, seit U14ba an Eintrag 111 gebunden.
        self.assertEqual(linux_entscheidung_befunde([{k: v for k, v in ohne.items() if k != "linux_lauf"}, {"id": "test_x", "behandlung": "laeuft_gleich"}]), [])
        self.assertEqual(linux_entscheidung_befunde(laden()["macos_tests"]), [])

    def test_u14a_lockert_ist_angegeben(self):
        eintrag = {"id": "test_mac_mit", "datei": "plattformen/tests/test_mac_mit.py", "behandlung": "bleibt_auf_dem_mac", "linux_lauf": "mit"}
        faelle = {
            "ohne dritte Zelle": ("| test_mac_mit | linux_lauf: mit |\n", 1),
            "vielleicht": ("| test_mac_mit | linux_lauf: mit | lockert: vielleicht |\n", 1),
            "leer": ("| test_mac_mit | linux_lauf: mit | lockert: |\n", 1),
            "ohne Trenner": ("| test_mac_mit | linux_lauf: mit | lockert: ja\n", 1),
            "ja": ("| test_mac_mit | linux_lauf: mit | lockert: ja |\n", 0),
            "nein": ("| test_mac_mit | linux_lauf: mit | lockert: nein | org-mac-rest am selben Commit |\n", 0),
        }
        for fall, (text, zahl) in faelle.items():
            with self.subTest(fall):
                wurzel, verweis = self.entscheidung_anlegen(text)
                befunde = linux_entscheidung_befunde([{**eintrag, "linux_entscheidung": verweis}], wurzel)
                self.assertEqual(len(befunde), zahl, befunde)
                for befund in befunde:
                    self.assertIn("lockert", befund)

    def test_u14a_darwin_only_nicht_im_linux_lauf(self):
        datei = "plattformen/tests/test_mac_darwin.py"
        eintrag = {"id": "test_mac_darwin", "datei": datei, "behandlung": "bleibt_auf_dem_mac", "linux_lauf": "mit",
                   "linux_ohne": ["Fall.test_nur_darwin"], "linux_entscheidung": VOLL_ENTSCHEIDUNG}
        baum = voll_baum(self, [eintrag], {datei: TEST_DARWIN}, vor_zustimmung=["org-b"])
        with voll_im_baum(baum):
            suite = linux_voll_lauf.load_tests(unittest.TestLoader(), None, None)
        self.assertEqual(kennungen_von(suite), ["test_mac_darwin.Fall.test_normal"])
        # Gegenprobe ohne linux_ohne: der Darwin-Test ist gesammelt und unter linux übersprungen, der Lauf wäre also rot (Blocker 8).
        import io
        baum = voll_baum(self, [{k: v for k, v in eintrag.items() if k != "linux_ohne"}], {datei: TEST_DARWIN}, vor_zustimmung=["org-b"])
        with voll_im_baum(baum):
            suite = linux_voll_lauf.load_tests(unittest.TestLoader(), None, None)
            self.assertEqual(kennungen_von(suite), ["test_mac_darwin.Fall.test_normal", "test_mac_darwin.Fall.test_nur_darwin"])
            ergebnis = unittest.TextTestRunner(stream=io.StringIO(), verbosity=0).run(suite)
        self.assertEqual((ergebnis.testsRun, len(ergebnis.skipped), len(ergebnis.failures), len(ergebnis.errors)), (2, 1, 0, 0))
        self.assertEqual(ergebnis.skipped[0][0].id(), "test_mac_darwin.Fall.test_nur_darwin")

    def test_u14a_form_der_einstufung(self):
        mit = {"id": "test_m", "datei": "plattformen/tests/test_m.py", "behandlung": "bleibt_auf_dem_mac", "linux_lauf": "mit",
               "linux_entscheidung": VOLL_ENTSCHEIDUNG}
        ohne = {**mit, "id": "test_o", "datei": "plattformen/tests/test_o.py", "linux_lauf": "ohne"}
        befunde = linux_voll_lauf.befunde
        self.assertEqual(befunde([mit, ohne]), [])
        self.assertEqual(befunde([{**mit, "tests": ["A.test_a", "B.test_b"], "linux_ohne": ["B.test_b"]}, {**ohne, "tests": ["A.test_a"]},
                                  {**mit, "linux_ohne": ["A.test_a", "A.test_b"]}]), [])
        andere = [{"id": f"test_{b}", "datei": "x", "behandlung": b} for b in ("laeuft_gleich", "linux_variante", "bleibt_auf_linux")]
        self.assertEqual(befunde(andere), [], "andere Behandlung ohne Felder")
        faelle = {
            "1 linux_lauf": ({"id": "test_g", "behandlung": "laeuft_gleich", "linux_lauf": "mit"}, "test_g: linux_lauf nur bei bleibt_auf_dem_mac"),
            "1 linux_ohne": ({"id": "test_v", "behandlung": "linux_variante", "linux_ohne": ["A.test_a"]}, "test_v: linux_lauf nur bei bleibt_auf_dem_mac"),
            "1 linux_entscheidung": ({"id": "test_l", "behandlung": "bleibt_auf_linux", "linux_entscheidung": VOLL_ENTSCHEIDUNG},
                                     "test_l: linux_lauf nur bei bleibt_auf_dem_mac"),
            "2": ({k: v for k, v in mit.items() if k != "linux_lauf"}, "test_m: linux_lauf fehlt"),
            "2 nur dieser": ({**{k: v for k, v in mit.items() if k not in ("linux_lauf", "linux_entscheidung")}, "linux_ohne": "kaputt"}, "test_m: linux_lauf fehlt"),
            "3": ({**mit, "linux_lauf": "vielleicht"}, "test_m: linux_lauf ungültig"),
            "3 bool": ({**mit, "linux_lauf": True}, "test_m: linux_lauf ungültig"),
            "3 Liste": ({**mit, "linux_lauf": ["mit"]}, "test_m: linux_lauf ungültig"),
            "4 fehlt": ({k: v for k, v in mit.items() if k != "linux_entscheidung"}, "test_m: linux_entscheidung fehlt"),
            "4 leer": ({**mit, "linux_entscheidung": "  "}, "test_m: linux_entscheidung fehlt"),
            "4 kein Text": ({**mit, "linux_entscheidung": 5}, "test_m: linux_entscheidung fehlt"),
            "5": ({**ohne, "linux_ohne": ["A.test_a"]}, "test_o: linux_ohne nur bei linux_lauf mit"),
            "6 leer": ({**mit, "linux_ohne": []}, "test_m: linux_ohne ungültig"),
            "6 Text": ({**mit, "linux_ohne": "A.test_a"}, "test_m: linux_ohne ungültig"),
            "6 doppelt": ({**mit, "linux_ohne": ["A.test_a", "A.test_a"]}, "test_m: linux_ohne ungültig"),
            "6 ohne Klasse": ({**mit, "linux_ohne": ["test_a"]}, "test_m: linux_ohne ungültig"),
            "6 kein test": ({**mit, "linux_ohne": ["A.pruefe"]}, "test_m: linux_ohne ungültig"),
            "6 Zahl": ({**mit, "linux_ohne": [5]}, "test_m: linux_ohne ungültig"),
            "7": ({**mit, "tests": ["A.test_a"], "linux_ohne": ["B.test_b"]}, "test_m: linux_ohne nicht in tests"),
        }
        for fall, (eintrag, erwartet) in faelle.items():
            with self.subTest(fall):
                self.assertEqual(befunde([eintrag]), [erwartet])
        # Alle Befunde gesammelt, in der Reihenfolge des Modells.
        self.assertEqual(befunde([{**mit, "linux_lauf": "x", "linux_entscheidung": ""}, {"id": "test_g", "behandlung": "laeuft_gleich", "linux_lauf": "mit"}]),
                         ["test_m: linux_lauf ungültig", "test_m: linux_entscheidung fehlt", "test_g: linux_lauf nur bei bleibt_auf_dem_mac"])

    def pruefe_u14c_echte_liste_mit_einstufung_und_pruefung(self):
        """U14c k6 (vorher test_u14a_echte_liste_ohne_einstufung_solange_pruefung_fehlt, Antwort des Architekten 11.12., 7): Prüfung und Einstufung sind im
        Produkt. org-linux-voll steht genau einmal im Modell, jeder Eintrag mit bleibt_auf_dem_mac ist gültig eingestuft und an seinen Entscheidungseintrag
        gebunden, und jeder Name aus `tests` und `linux_ohne` ist genau ein Testfall seiner Datei."""
        daten = laden()
        eintraege = daten["macos_tests"]
        self.assertEqual(linux_voll_lauf.PRUEFUNG, "org-linux-voll")
        self.assertEqual(len([p for p in daten["pruefungen"] if p["id"] == linux_voll_lauf.PRUEFUNG]), 1, "org-linux-voll fehlt oder ist doppelt")
        mac = [e for e in eintraege if e["behandlung"] == "bleibt_auf_dem_mac"]
        self.assertTrue(mac)
        self.assertTrue(all("linux_lauf" in e for e in mac), [e["id"] for e in mac if "linux_lauf" not in e])
        self.assertEqual(linux_voll_lauf.befunde(eintraege), [])
        self.assertEqual(linux_entscheidung_befunde(eintraege), [])
        for e in eintraege:
            namen = sorted(set(e.get("tests", ())) | set(e.get("linux_ohne", ())))
            ordner = str((REPO / e["datei"]).parent)
            with mock.patch.object(sys, "path", [ordner, *sys.path]):
                for name in namen:
                    voll = f"{e['id']}.{name}"
                    lader = unittest.TestLoader()
                    geladen = list(lader.loadTestsFromName(voll))
                    self.assertEqual((lader.errors, [t.id() for t in geladen]), ([], [voll]))


class LinuxVollauf(unittest.TestCase):
    """U14a: Sammler des Linux-Vollaufs (plattformen/linux_voll/linux_voll_lauf.py). Container-Umfang plus die Mac-Tests mit `mit`, minus `linux_ohne`;
    rot unter einem anderen System als Linux, ohne vollständige Einstufung, bei ungültigen Suiten und bei einer Suite ohne Test. Geprüft im Prozess über
    sys.platform (der Test läuft auf dem Mac und im Linux-Container), ohne bwrap, docker oder ssh."""

    def test_u14a_auf_anderem_system_rot(self):
        baum = voll_baum(self, dateien={**VOLL_DATEIEN, "plattformen/tests/test_importiert.py": IMPORTIERT})
        for plattform in ("darwin", "win32"):
            for laden_ in (lambda: linux_voll_lauf.load_tests(unittest.TestLoader(), None, None),
                           lambda: linux_voll_lauf.suite_laden(unittest.TestLoader(), ["org-a"])):
                with self.subTest(plattform=plattform), voll_im_baum(baum, plattform):
                    with self.assertRaises(AssertionError) as fehler:
                        laden_()
                    self.assertIn("nur unter Linux", str(fehler.exception))
                    self.assertIn(f"sys.platform={plattform}", str(fehler.exception))
                    self.assertNotIn("test_importiert", sys.modules)
                    self.assertNotIn("test_gleich_a", sys.modules)

    def test_u14a_ohne_einstufung_rot(self):
        eintraege = voll_eintraege()
        del eintraege[2]["linux_lauf"]
        baum = voll_baum(self, eintraege, {**VOLL_DATEIEN, "plattformen/tests/test_mac_mit.py": IMPORTIERT})
        with voll_im_baum(baum):
            with self.assertRaises(AssertionError) as fehler:
                linux_voll_lauf.load_tests(unittest.TestLoader(), None, None)
            for name in ("test_mac_mit", "test_gleich_a", "test_mac_teil"):
                self.assertNotIn(name, sys.modules)
        self.assertEqual(str(fehler.exception), "Linux-Vollauf: ungültige Einstufung: test_mac_mit: linux_lauf fehlt")

    def test_u14a_sammelt_container_umfang_und_mit(self):
        import os
        baum = voll_baum(self)
        with voll_im_baum(baum):
            suite = linux_voll_lauf.load_tests(unittest.TestLoader(), None, None)
            self.assertNotIn("test_mac_ohne", sys.modules)
            dateien, tests = linux_voll_lauf.ausschluss(voll_eintraege())
        self.assertEqual(kennungen_von(suite), VOLL_GESAMMELT)
        self.assertEqual((dateien, tests), ({os.path.realpath(baum / "plattformen/tests/test_mac_ohne.py")}, {"test_mac_teil.Eins.test_eins"}))
        # `mit` mit linux_ohne zieht genau diese Namen ab, der Rest der Datei läuft.
        eintraege = voll_eintraege()
        eintraege[4] = {**eintraege[4], "linux_lauf": "mit", "linux_ohne": ["Eins.test_eins"]}
        with voll_im_baum(voll_baum(self, eintraege)):
            suite = linux_voll_lauf.load_tests(unittest.TestLoader(), None, None)
        self.assertEqual(kennungen_von(suite), VOLL_GESAMMELT)

    def test_u14a_suiten_aus_dem_modell(self):
        liste, gefunden = linux_voll_lauf.suiten(laden())
        self.assertEqual(gefunden, [])
        self.assertEqual(liste, [
            {"id": "org-modell", "start": "operator/uebergabe/linter", "top": "operator/uebergabe/linter", "muster": "test_*.py"},
            {"id": "org-plattform", "start": "plattformen/tests", "top": "plattformen/tests", "muster": "test_[a-j]*.py"},
            {"id": "org-plattform-2", "start": "plattformen/tests", "top": "plattformen/tests", "muster": "test_[k-z]*.py"},
            {"id": "org-bootstrap", "start": "bootstrap/tests", "top": "bootstrap/tests", "muster": "test*.py"}])

        def modell(befehl, vor=("org-a",), produkt="organisation"):
            return {"pruefungen": [{"id": "org-a", "art": "test", "befehl": befehl}],
                    "produkt_pruefungen": [{"produkt": produkt, "vor_zustimmung": list(vor)}]}

        faelle = {
            "pytest": (modell(["python3", "-m", "pytest", "plattformen/tests"]), ["org-a: befehl nicht unittest discover"]),
            "unbekannte Option": (modell(discover_befehl("-s", "x", "-k", "y")), ["org-a: befehl nicht unittest discover"]),
            "doppeltes -s": (modell(discover_befehl("-s", "x", "-s", "y")), ["org-a: befehl nicht unittest discover"]),
            "fehlendes -s": (modell(discover_befehl("-t", "x", "-p", "test*.py")), ["org-a: befehl nicht unittest discover"]),
            "Option ohne Wert": (modell(discover_befehl("-s", "x", "-p")), ["org-a: befehl nicht unittest discover"]),
            "Kennung ohne Prüfung": (modell(discover_befehl("-s", "x"), ("org-x",)), ["org-x: pruefung fehlt"]),
            "leere vor_zustimmung": (modell(discover_befehl("-s", "x"), ()), ["keine_suiten"]),
            "Produkt fehlt": (modell(discover_befehl("-s", "x"), produkt="coaseAI"), ["keine_suiten"]),
        }
        for fall, (platforms, erwartet) in faelle.items():
            with self.subTest(fall):
                self.assertEqual(linux_voll_lauf.suiten(platforms), ([], erwartet))
        self.assertEqual(linux_voll_lauf.suiten(modell(discover_befehl("-s", "x"))), ([{"id": "org-a", "start": "x", "top": "x", "muster": "test*.py"}], []))
        # Ein solcher Baum ist rot, bevor eine Testdatei importiert ist.
        baum = voll_baum(self, pruefungen=[{"id": "org-a", "art": "test", "befehl": ["python3", "-m", "pytest", "plattformen/tests"]}], vor_zustimmung=["org-a"])
        with voll_im_baum(baum):
            with self.assertRaises(AssertionError) as fehler:
                linux_voll_lauf.load_tests(unittest.TestLoader(), None, None)
            self.assertNotIn("test_gleich_a", sys.modules)
        self.assertEqual(str(fehler.exception), "Linux-Vollauf: ungültige Suiten: org-a: befehl nicht unittest discover")
        # Auswahl je Kennung (Frage F3): nur diese Suite; eine Kennung außerhalb vor_zustimmung ist rot.
        baum = voll_baum(self)
        with voll_im_baum(baum):
            suite = linux_voll_lauf.suite_laden(unittest.TestLoader(), ["org-a"])
            self.assertNotIn("test_mac_mit", sys.modules)
        self.assertEqual(kennungen_von(suite), VOLL_GESAMMELT[2:])
        for auswahl in (["org-x"], ["org-c"], ["org-a", "org-x"]):
            with self.subTest(auswahl=auswahl), voll_im_baum(baum):
                with self.assertRaises(AssertionError) as fehler:
                    linux_voll_lauf.suite_laden(unittest.TestLoader(), auswahl)
                self.assertNotIn("test_gleich_a", sys.modules)
                self.assertIn(f"{auswahl[-1]}: nicht in vor_zustimmung", str(fehler.exception))

    def test_u14a_linux_tests_nicht_gesammelt(self):
        baum = voll_baum(self, [*voll_eintraege(), dict(LINUX)], {**VOLL_DATEIEN, LINUX_DATEI: IMPORTIERT})
        self.assertTrue((baum / LINUX_DATEI).is_file())
        with voll_im_baum(baum):
            self.assertEqual(linux_voll_lauf.befunde(linux_voll_lauf.modell_abschnitte.abschnitt(baum / "model", "macos_tests")), [])
            suite = linux_voll_lauf.load_tests(unittest.TestLoader(), None, None)
            self.assertNotIn("test_nur_linux", sys.modules)
        self.assertEqual(kennungen_von(suite), VOLL_GESAMMELT)
        self.assertFalse([k for k in kennungen_von(suite) if k.startswith("test_nur_linux")])

    def test_u14a_suite_ohne_test_rot(self):
        baum = voll_baum(self, vor_zustimmung=["org-a", "org-c"])
        with voll_im_baum(baum):
            with self.assertRaises(AssertionError) as fehler:
                linux_voll_lauf.load_tests(unittest.TestLoader(), None, None)
        self.assertEqual(str(fehler.exception), "Linux-Vollauf: org-c liefert keinen Test")
        # Auch eine Suite, deren Tests alle ausgeschlossen sind, liefert keinen Test.
        eintraege = voll_eintraege()
        eintraege[2] = {**eintraege[2], "linux_lauf": "ohne"}
        eintraege[4] = {**eintraege[4], "tests": ["Eins.test_eins", "Zwei.test_zwei"]}
        with voll_im_baum(voll_baum(self, eintraege, vor_zustimmung=["org-b"])):
            with self.assertRaises(AssertionError) as fehler:
                linux_voll_lauf.suite_laden(unittest.TestLoader(), None)
        self.assertEqual(str(fehler.exception), "Linux-Vollauf: org-b liefert keinen Test")

    def test_u14a_mac_und_container_unveraendert(self):
        mac_rest_lauf = lauf_modul("mac_rest", "mac_rest_lauf")
        voll = [sys.executable, "-m", "unittest", "discover", "-s", "plattformen/tests", "-t", "plattformen/tests"]
        ergebnisse = {}
        for mit_feldern in (False, True):
            eintraege = voll_eintraege() if mit_feldern else [{k: v for k, v in e.items() if k not in VOLL_FELDER} for e in voll_eintraege()]
            self.assertEqual(any(f in e for e in eintraege for f in VOLL_FELDER), mit_feldern)
            baum = voll_baum(self, eintraege)
            with mock.patch.object(mac_rest_lauf, "WURZEL", baum):
                dateien = mac_rest_lauf.mac_dateien()
            fertig = subprocess.run(container_lauf.container_befehl(voll, 1), cwd=baum, capture_output=True, text=True, timeout=120, stdin=subprocess.DEVNULL)
            ergebnisse[mit_feldern] = (fertig.returncode, dateien, sorted(z.split()[1] for z in fertig.stdout.splitlines() if z.startswith("LIEF ")),
                                       [z.split()[1] for z in fertig.stderr.splitlines() if z.startswith("Ran ")],
                                       [z for z in fertig.stderr.splitlines() if z.startswith("uebersprungen:")])
        self.assertEqual(ergebnisse[True], ergebnisse[False])
        self.assertEqual(ergebnisse[True], (0, ["plattformen/tests/test_mac_mit.py", "plattformen/tests/test_mac_ohne.py", "plattformen/tests/test_mac_teil.py"],
                                            ["gleich_a", "gleich_b", "zwei"], ["3"], []))
        self.assertIn('mac = [e for e in liste if e["behandlung"] == "bleibt_auf_dem_mac"]', container_lauf.SAMMLER)
        self.assertIn('auf_dem_mac = {os.path.realpath(e["datei"]) for e in mac if "tests" not in e}', container_lauf.SAMMLER)

    def test_u14a_modul_ohne_plattform_importe(self):
        pfad = PLATTFORMEN_ORDNER / "linux_voll" / "linux_voll_lauf.py"
        namen = set()
        for knoten in ast.walk(ast.parse(pfad.read_text(encoding="utf-8"))):
            if isinstance(knoten, ast.Import):
                namen.update(a.name.split(".")[0] for a in knoten.names)
            elif isinstance(knoten, ast.ImportFrom):
                self.assertEqual(knoten.level, 0)
                namen.add(knoten.module.split(".")[0])
        self.assertIn("modell_abschnitte", namen)
        self.assertEqual(sorted(n for n in namen if n not in sys.stdlib_module_names and n != "modell_abschnitte"), [])
        self.assertEqual(linux_voll_lauf.PRUEFUNG, "org-linux-voll")
        self.assertNotEqual(linux_voll_lauf.PRUEFUNG, linux_rest_lauf.PRUEFUNG)
        for muster in ("test_*.py", "*_test.py"):
            self.assertFalse(fnmatch.fnmatchcase(pfad.name, muster), muster)
        daten = laden()
        org = next(z for z in daten["produkt_pruefungen"] if z["produkt"] == "organisation")
        pruefungen = {p["id"]: p for p in daten["pruefungen"]}
        voll = PurePosixPath("plattformen/linux_voll")
        for kennung in [*org["vor_zustimmung"], "org-plattform-pytest", "org-mac-rest"]:
            with self.subTest(kennung):
                start = startordner(pruefungen[kennung]["befehl"])
                self.assertIsNotNone(start, f"{kennung}: Startordner nicht feststellbar")
                ort = PurePosixPath(start)
                self.assertFalse(ort == voll or ort in voll.parents, f"{kennung}: Startordner {start} sammelte {voll}")


# U14ba (Umzug WSL): Einstufung der Mac-Liste nach Messung M2 (Eintrag 111), „lockert“ nach dem Endstand ohne Mac (Gruender 10.12.: kein Weg zurück).
EINTRAG_U14BA = "decisions/2026-12-11-111-u14ba-linux-einstufung.md"
LINUX_VOLL_BEFEHL = ["python3", "-m", "unittest", "discover", "-s", "plattformen/linux_voll", "-t", "plattformen/linux_voll", "-p", "linux_voll_lauf.py"]
DARWIN_METHODE = "test_prozess_eines_anderen_benutzers_gilt_als_wiederverwendet"  # test_launcher.py, skipUnless(sys.platform == "darwin")
# Messung M3 des Architekten an d85d8594 (OFFEN.md, U14a-M3) und die Schwelle der Frage F1 (Form (a) nur bei Wanduhrzeit ≤ 1200 s, also 3 × Wanduhrzeit
# ≤ Zeitlimit 3600 s, Auftrag U14ba und platforms.yaml). Runde 3: M3_PROZESSE ist die Prozesszahl der Messung; KERNE_MIN die kleinste Kernzahl der
# Testinstanz, bei der die ausgelieferte Prüfung nach `f1_abschaetzung` unter der Schwelle bleibt (OFFEN.md U14ba-9, Eintrag 111).
M3_SERIELL_S, M3_PARALLEL_S, F1_SCHWELLE_S = 4423, 375, 1200
M3_PROZESSE, KERNE_MIN = 12, 6


def f1_abschaetzung(prozesse):
    """U14ba Runde 3: obere Abschätzung der Wanduhrzeit von org-linux-voll mit `prozesse` Prozessen aus M3. Mit T(n) = S + P/n (S, P ≥ 0) gilt für
    n ≤ M3_PROZESSE: T(n) ≤ T(M3_PROZESSE) · M3_PROZESSE / n; mehr Prozesse machen den Lauf nicht langsamer (höchstens M3_PARALLEL_S), einer ist seriell."""
    if prozesse <= 1:
        return M3_SERIELL_S
    return min(M3_SERIELL_S, M3_PARALLEL_S * max(1.0, M3_PROZESSE / prozesse))


def ausgeschlossen(eintrag, name):
    """U14ba: Läuft der Test `name` (Klasse.methode) des Eintrags im Linux-Vollauf nicht? Wahr, wenn er in `linux_ohne` steht oder der Eintrag `ohne` ist und
    keine `tests` hat (die ganze Datei) oder `name` in `tests` steht (nur diese)."""
    if name in (eintrag.get("linux_ohne") or ()):
        return True
    return eintrag.get("linux_lauf") == "ohne" and ("tests" not in eintrag or name in eintrag["tests"])


def lockert_soll(eintrag):
    """U14ba (Festlegung 3): `nein` genau bei `mit` ohne `linux_ohne`, sonst `ja` (jeder Ausschluss lockert nach dem Endstand ohne Mac)."""
    return "nein" if eintrag.get("linux_lauf") == "mit" and not eintrag.get("linux_ohne") else "ja"


def lockert_befunde(eintraege, wurzel=REPO):
    """U14ba (Festlegung 3): Je Eintrag mit `linux_lauf`, dessen Zeile im Entscheidungseintrag nicht genau einmal mit `lockert: <lockert_soll>` steht oder bei
    `ja` U13b nicht nennt, ein Befund."""
    befunde = []
    for e in eintraege:
        if "linux_lauf" not in e:
            continue
        datei = Path(wurzel) / str(e.get("linux_entscheidung") or "")
        text = datei.read_text(encoding="utf-8") if datei.is_file() else ""
        anfang = f"| {e['id']} | linux_lauf: {e['linux_lauf']} |"
        zeilen = [z for z in text.splitlines() if z.startswith(anfang)]
        soll = lockert_soll(e)
        if len(zeilen) != 1:
            befunde.append(f"{e['id']}: Zeile nicht genau einmal")
        elif not zeilen[0].startswith(f"{anfang} lockert: {soll} |"):
            befunde.append(f"{e['id']}: lockert nicht {soll}")
        elif soll == "ja" and "U13b" not in zeilen[0]:
            befunde.append(f"{e['id']}: lockert ja ohne U13b")
    return befunde


class LinuxEinstufung(unittest.TestCase):
    """U14ba: Jeder Eintrag mit bleibt_auf_dem_mac ist nach Messung M2 eingestuft, alle an genau einen Entscheidungseintrag (111) gebunden, „lockert“ nach dem
    Endstand ohne Mac, die drei bekannten Darwin-Fälle ausgeschlossen, die Prüfung org-linux-voll im Modell, der Kopfkommentar der Mac-Liste nennt die Felder.
    Ohne bwrap, docker oder ssh; auf dem Mac und im Container kein neues Verhalten."""

    def mac(self):
        return [e for e in laden()["macos_tests"] if e["behandlung"] == "bleibt_auf_dem_mac"]

    def kopie(self, ersetzen):
        """Temp-Baum mit decisions/ und dem Eintrag 111, durch `ersetzen(text)` geändert; die Wurzel."""
        ordner = tempfile.TemporaryDirectory()
        self.addCleanup(ordner.cleanup)
        wurzel = Path(ordner.name)
        ziel = wurzel / EINTRAG_U14BA
        ziel.parent.mkdir(parents=True)
        ziel.write_text(ersetzen((REPO / EINTRAG_U14BA).read_text(encoding="utf-8")), encoding="utf-8")
        return wurzel

    def pruefe_u14ba_jeder_mac_eintrag_eingestuft(self):
        eintraege = laden()["macos_tests"]
        mac = self.mac()
        self.assertEqual(len(mac), 16)
        for e in eintraege:
            with self.subTest(e["id"]):
                if e["behandlung"] == "bleibt_auf_dem_mac":
                    self.assertIn(e.get("linux_lauf"), linux_voll_lauf.WERTE)
                else:
                    self.assertEqual([f for f in VOLL_FELDER if f in e], [], "Linux-Felder nur bei bleibt_auf_dem_mac")
        self.assertEqual(linux_voll_lauf.befunde(eintraege), [])
        self.assertEqual({e["linux_entscheidung"] for e in mac}, {EINTRAG_U14BA}, "alle an denselben Eintrag gebunden")
        datei = (REPO / EINTRAG_U14BA).resolve()
        self.assertTrue(datei.is_relative_to((REPO / "decisions").resolve()) and datei.is_file(), EINTRAG_U14BA)

    def pruefe_u14ba_ein_eintrag_traegt_alle_zeilen(self):
        eintraege = laden()["macos_tests"]
        self.assertEqual(linux_entscheidung_befunde(eintraege), [])
        mac = [e["id"] for e in self.mac()]
        text = (REPO / EINTRAG_U14BA).read_text(encoding="utf-8")
        zeilen = [z for z in text.splitlines() if z.startswith("| test_") and "| linux_lauf: " in z]
        self.assertEqual([z.split("|")[1].strip() for z in zeilen], mac, "genau eine Zeile je Eintrag, in Modellreihenfolge")
        # Gegenprobe: eine Zeile entfernt (Temp-Kopie) gibt genau einen Befund.
        weg = next(z for z in zeilen if z.startswith("| test_cli |"))
        wurzel = self.kopie(lambda t: t.replace(weg + "\n", ""))
        befunde = linux_entscheidung_befunde(eintraege, wurzel)
        self.assertEqual(befunde, [f"test_cli: {EINTRAG_U14BA} nennt Test und linux_lauf nicht"])

    def pruefe_u14ba_lockert_nach_endstand(self):
        mac = self.mac()
        self.assertEqual(lockert_befunde(mac), [])
        text = (REPO / EINTRAG_U14BA).read_text(encoding="utf-8")
        for e in mac:
            with self.subTest(e["id"]):
                zeile = next(z for z in text.splitlines() if z.startswith(f"| {e['id']} | linux_lauf: {e['linux_lauf']} |"))
                ohne_ausschluss = e["linux_lauf"] == "mit" and not e.get("linux_ohne")
                self.assertIn("| lockert: nein |" if ohne_ausschluss else "| lockert: ja |", zeile)
                if not ohne_ausschluss:
                    self.assertIn("U13b", zeile)
        # Gegenproben im Temp-Baum: `ohne` mit lockert: nein, `mit` mit linux_ohne und lockert: nein, ja ohne U13b, ein „ja“ ohne Ausschluss.
        eintrag = {"id": "test_probe", "behandlung": "bleibt_auf_dem_mac", "linux_entscheidung": EINTRAG_U14BA}
        faelle = {
            "ohne mit nein": ({**eintrag, "linux_lauf": "ohne"}, "| test_probe | linux_lauf: ohne | lockert: nein | M2 |", "test_probe: lockert nicht ja"),
            "linux_ohne mit nein": ({**eintrag, "linux_lauf": "mit", "linux_ohne": ["A.test_a"]}, "| test_probe | linux_lauf: mit | lockert: nein | M2 A.test_a |",
                                    "test_probe: lockert nicht ja"),
            "ja ohne U13b": ({**eintrag, "linux_lauf": "ohne"}, "| test_probe | linux_lauf: ohne | lockert: ja | M2 |", "test_probe: lockert ja ohne U13b"),
            "ja ohne Ausschluss": ({**eintrag, "linux_lauf": "mit"}, "| test_probe | linux_lauf: mit | lockert: ja | M2, U13b |", "test_probe: lockert nicht nein"),
            "doppelt": ({**eintrag, "linux_lauf": "mit"}, "| test_probe | linux_lauf: mit | lockert: nein | M2 |\n" * 2, "test_probe: Zeile nicht genau einmal"),
        }
        for fall, (probe, zeile, erwartet) in faelle.items():
            with self.subTest(fall):
                wurzel = self.kopie(lambda t, z=zeile: t + "\n" + z + "\n")
                self.assertEqual(lockert_befunde([probe], wurzel), [erwartet])
        wurzel = self.kopie(lambda t: t + "\n| test_probe | linux_lauf: ohne | lockert: ja | M2, Mac-only-Fall ausgeschlossen (Gruender 10.12. nachmittags, U13b) |\n")
        self.assertEqual(lockert_befunde([{**eintrag, "linux_lauf": "ohne"}], wurzel), [], "Gegenprobe: so ist es gültig")

    def pruefe_u14ba_stilles_ende_nicht_als_messergebnis(self):
        """Runde 2 (medium): M2 kann eine stille Rückgabe nicht zeigen (im unittest-Lauf grün). Keine Zeile des Eintrags 111 gibt „ohne stilles Ende“ als
        Messergebnis aus, jede Zeile mit „lockert: nein“ verweist auf die benannte Schwäche (e), und die Schwäche steht im Eintrag."""
        text = (REPO / EINTRAG_U14BA).read_text(encoding="utf-8")
        for e in self.mac():
            with self.subTest(e["id"]):
                zeile = next(z for z in text.splitlines() if z.startswith(f"| {e['id']} | linux_lauf: {e['linux_lauf']} |"))
                self.assertNotIn("stilles Ende", zeile)
                self.assertNotIn("stille Rückgabe", zeile.replace("Stille Rückgaben zeigt M2 nicht", ""), "nur als Grenze von M2, nie als Befund")
                if lockert_soll(e) == "nein":
                    self.assertIn("Schwäche (e)", zeile)
        self.assertIn("- (e) Stille Rückgaben:", text)

    def test_u14ba_bekannte_darwin_faelle_ausgeschlossen(self):
        baum = ast.parse((PLATTFORMEN_ORDNER / "tests" / "test_launcher.py").read_text(encoding="utf-8"))
        klassen = [k.name for k in baum.body if isinstance(k, ast.ClassDef)
                   and any(isinstance(f, (ast.FunctionDef, ast.AsyncFunctionDef)) and f.name == DARWIN_METHODE for f in k.body)]
        self.assertEqual(len(klassen), 1, klassen)
        eintraege = {e["id"]: e for e in laden()["macos_tests"]}
        for kennung, name in (("test_aussen", "Menschen.test_firma_in_anderer_schreibung"),
                              ("test_launcher_sitzung", "PseudoTerminalImPrueflauf.test_in_der_sandbox_kein_pseudo_terminal_und_kein_fremdes_terminal"),
                              ("test_launcher", f"{klassen[0]}.{DARWIN_METHODE}")):
            with self.subTest(kennung):
                self.assertTrue(ausgeschlossen(eintraege[kennung], name), f"{kennung}: {name}")
        # Gegenproben: `mit` ohne linux_ohne schließt nichts aus, auch nicht die Namen aus `tests`; `ohne` ohne tests die ganze Datei, mit tests nur diese.
        self.assertFalse(ausgeschlossen({"id": "test_x", "linux_lauf": "mit"}, "A.test_a"))
        self.assertFalse(ausgeschlossen({"id": "test_x", "linux_lauf": "mit", "tests": ["A.test_a"]}, "A.test_a"))
        self.assertTrue(ausgeschlossen({"id": "test_x", "linux_lauf": "ohne"}, "A.test_a"))
        self.assertTrue(ausgeschlossen({"id": "test_x", "linux_lauf": "ohne", "tests": ["A.test_a"]}, "A.test_a"))
        self.assertFalse(ausgeschlossen({"id": "test_x", "linux_lauf": "ohne", "tests": ["A.test_a"]}, "B.test_b"))

    def pruefe_u14ba_pruefung_org_linux_voll(self):
        daten = laden()
        treffer = [p for p in daten["pruefungen"] if p["id"] == linux_voll_lauf.PRUEFUNG]
        self.assertEqual(len(treffer), 1, "genau eine Prüfung org-linux-voll")
        p = treffer[0]
        self.assertEqual((p.get("art"), [str(t) for t in p.get("befehl", [])], p.get("zeitlimit_s"), p.get("nur_vor_zustimmung")),
                         ("test", LINUX_VOLL_BEFEHL, LINUX_VOLL_S, True))
        self.assertNotIn("prozesse", p, "kein Festwert: unter linux und wsl gilt der Standard von U14c (parallel), unter macos seriell")
        # Runde 2 (F1-Regel, Eintrag 111): seriell ist die Prüfung über dem Zeitlimit (M3), also muss sie unter Linux parallel laufen und die Schwelle
        # 3 × Wanduhrzeit ≤ Zeitlimit gilt für die parallele Messung, nicht für die serielle.
        import parallel_suite
        modell = {"platforms": daten}
        for betriebsart in ("linux", "wsl"):
            with self.subTest(betriebsart):
                self.assertGreater(parallel_suite.prozesse(p, modell, betriebsart, 12), 1, "unter Linux parallel, nicht seriell")
        self.assertEqual(parallel_suite.prozesse(p, modell, "macos", 12), 1)
        # Runde 3 (medium): Die Schwelle ist 3 × Wanduhrzeit ≤ Zeitlimit (Runde 2 verglich 3 × M3 fälschlich mit 1200 s).
        self.assertLessEqual(3 * M3_PARALLEL_S, LINUX_VOLL_S)
        self.assertLessEqual(F1_SCHWELLE_S, LINUX_VOLL_S)
        self.assertGreater(M3_SERIELL_S, LINUX_VOLL_S, "seriell läge der Lauf über dem Zeitlimit")
        # Runde 3 (medium und low): die Schwelle aus dem Modell, die Prozesszahl so, wie das Modell sie unter Linux ergibt (Kerne bis `prozesse_max` und
        # Kern-Budget, sonst Kerne minus 2), nicht die 12 Prozesse der Messung. Unter der Schwelle genau ab KERNE_MIN Kernen.
        schwelle = p["zeitlimit_s"] / 3
        self.assertEqual(schwelle, F1_SCHWELLE_S)
        self.assertGreater(M3_SERIELL_S, p["zeitlimit_s"])
        for betriebsart in ("linux", "wsl"):
            for kerne in range(1, 65):
                with self.subTest(betriebsart=betriebsart, kerne=kerne):
                    zahl = parallel_suite.prozesse(p, modell, betriebsart, kerne)
                    self.assertEqual(f1_abschaetzung(zahl) <= schwelle, kerne >= KERNE_MIN, f"{kerne} Kerne, {zahl} Prozesse")
        self.assertEqual(parallel_suite.prozesse(p, modell, "linux", 12), 8, "12 Kerne: Kern-Budget 10 minus 2 (S-1323), nicht 12 wie in M3")
        self.assertLessEqual(f1_abschaetzung(8), schwelle)
        # Gegenproben: Ein Kern-Budget von 3, ein `prozesse_max` von 3 oder ein Festwert 1 machen die Prüfung auch mit 12 Kernen zu langsam.
        for fall, platforms, pruefung in (("kern_budget", {**daten, "kern_budget": 3}, p), ("prozesse_max", {**daten, "prozesse_max": 3}, p),
                                          ("Festwert", daten, {**p, "prozesse": 1})):
            with self.subTest(gegenprobe=fall):
                self.assertGreater(f1_abschaetzung(parallel_suite.prozesse(pruefung, {"platforms": platforms}, "linux", 12)), schwelle)
        # Die Messwerte stehen so in OFFEN.md (U14a-M3), die Mindestzahl der Kerne in OFFEN.md und in Eintrag 111.
        offen = (PLATTFORMEN_ORDNER / "OFFEN.md").read_text(encoding="utf-8")
        m3 = [z for z in offen.splitlines() if z.startswith("- U14a-M3,")]
        self.assertEqual(len(m3), 1)
        self.assertIn(f"seriell {M3_SERIELL_S} s", m3[0])
        self.assertIn(f"parallel mit {M3_PROZESSE} Prozessen {M3_PARALLEL_S} s", m3[0])
        for text in (offen, (REPO / EINTRAG_U14BA).read_text(encoding="utf-8")):
            self.assertIn(f"mindestens {KERNE_MIN} Kerne", text)
        org = next(z for z in daten["produkt_pruefungen"] if z["produkt"] == "organisation")
        self.assertNotIn(linux_voll_lauf.PRUEFUNG, org["vor_zustimmung"])
        self.assertNotIn(linux_voll_lauf.PRUEFUNG, org.get("messlauf_nur_mit_auswahl", []))
        org_linux = [q for q in daten["pruefungen"] if q["id"] == linux_rest_lauf.PRUEFUNG]
        if org_linux:  # U3bb: dieselbe Umgebung wie org-linux
            self.assertEqual(p.get("umgebung"), org_linux[0].get("umgebung"))
        # Die Kommentarzeilen direkt darüber nennen U14ba, den Eintrag 111 und die Testinstanz ohne äußere Sandbox.
        zeilen = (MODELL / "platforms.yaml").read_text(encoding="utf-8").splitlines()
        stelle = [i for i, z in enumerate(zeilen) if z == f"  - id: {linux_voll_lauf.PRUEFUNG}"]
        self.assertEqual(len(stelle), 1)
        kommentar, i = [], stelle[0] - 1
        while i >= 0 and zeilen[i].startswith("  #"):
            kommentar.append(zeilen[i])
            i -= 1
        self.assertTrue([z for z in kommentar if "U14ba" in z and "Eintrag 111" in z and "Testinstanz" in z and "Sandbox" in z], kommentar)

    def test_u14ba_kopfkommentar_nennt_die_felder(self):
        zeilen = (MODELL / "abschnitte" / "macos_tests.yaml").read_text(encoding="utf-8").splitlines()
        kopf = zeilen[:zeilen.index("macos_tests:")]
        self.assertTrue(kopf and all(z.startswith("#") for z in kopf), kopf)
        text = "\n".join(kopf)
        # S-1460: Am gebauten Stand (ohne Zuordnungstabelle) steht in Kommentaren der feste Ersatztext statt des privaten Eintrags.
        eintrag = EINTRAG_U14BA if (REPO / "oeffentlich" / "zuordnung.tsv").is_file() else "internes Dokument"
        for wort in ("linux_lauf", "linux_ohne", "linux_entscheidung", "org-linux-voll", eintrag):
            with self.subTest(wort):
                self.assertIn(wort, text)


# U14c (Pflicht-Suiten parallel, mit U14b): Prüfung org-linux-voll im Modell, Einstufung je Eintrag und die Schnittstelle der Sammler zu parallel_suite.
EINTRAG_108 = "decisions/2026-12-11-108-u14c-linux-einstufung-mac-liste.md"  # U14c; seit U14ba gilt EINTRAG_U14BA (111), 108 bleibt unverändert
# Die Einstufung je Eintrag mit bleibt_auf_dem_mac: (linux_lauf, linux_ohne oder None). U14ba: nach Messung M2 (Eintrag 111), vorher Eintrag 108.
EINSTUFUNG = {
    "test_prueflauf": ("mit", ["Lauf.test_netz_in_der_sandbox_gesperrt", "Lauf.test_signal_nach_draussen_gesperrt_eigene_session_beendet",
                               "Lauf.test_probe_scheitert_ohne_signalsperre_oder_suche", "Lauf.test_schreiben_und_lesen_ausserhalb_gesperrt",
                               "Lauf.test_altes_python_ohne_P_nie_gruen"]),
    "test_lauffaehigkeit": ("mit", None), "test_einspielen": ("mit", None),
    "test_launcher": ("mit", ["Stop.test_prozess_eines_anderen_benutzers_gilt_als_wiederverwendet"]),
    "test_launcher_sitzung": ("mit", ["PseudoTerminalImPrueflauf.test_in_der_sandbox_kein_pseudo_terminal_und_kein_fremdes_terminal"]),
    "test_cli": ("mit", None), "test_zustimmung_ausserhalb": ("mit", None), "test_spawn": ("mit", None),
    "test_aussen": ("mit", ["Menschen.test_firma_in_anderer_schreibung"]),
    "test_parallel_isolation": ("mit", None), "test_parallel_suite": ("mit", None), "test_pruefumgebung": ("mit", None), "test_zaehlbar": ("mit", None),
    "test_produkt_ci": ("mit", None), "test_produkt_firma": ("mit", None), "test_ende_zu_ende_lauf": ("mit", None),
}
ORG_LINUX_VOLL = {"id": "org-linux-voll", "art": "test", "zeitlimit_s": 3600, "umgebung": "pruefumgebung", "nur_vor_zustimmung": True,
                  "befehl": ["python3", "-m", "unittest", "discover", "-s", "plattformen/linux_voll", "-t", "plattformen/linux_voll", "-p", "linux_voll_lauf.py"]}
TEST_ROT = "import unittest\n\n\nclass Rot(unittest.TestCase):\n    def test_rot(self):\n        self.fail('absichtlich')\n\n    def test_gut(self):\n        pass\n"
U14C_DATEIEN = {**VOLL_DATEIEN, "plattformen/tests/test_rot.py": TEST_ROT, "plattformen/tests/test_kaputt.py": IMPORTIERT}
U14C_MODULE = ["plattformen/tests/test_mac_mit.py", "plattformen/tests/test_mac_teil.py", "plattformen/tests/test_rot.py", "plattformen/tests/test_gleich_a.py",
               "plattformen/tests/test_gleich_b.py", "plattformen/tests/test_kaputt.py"]


def laufen_still(suite):
    """(Kennungen der roten Tests als FAIL, als ERROR, Zahl) eines Laufs im Prozess, Ausgabe der Tests verschluckt."""
    import contextlib
    import io
    with contextlib.redirect_stdout(io.StringIO()):
        ergebnis = unittest.TextTestRunner(stream=io.StringIO(), verbosity=0).run(suite)
    return sorted(t.id() for t, _ in ergebnis.failures), sorted(t.id() for t, _ in ergebnis.errors), ergebnis.testsRun


class U14cSammler(unittest.TestCase):
    """U14c k1 bis k3: org-linux-voll im Modell, Einstufung je Eintrag, und die Sammler liefern parallel_suite die Testdateien (`module_liste`) und laden je
    Prozess nur ihren Teil (`teile_laden`), mit denselben Kennungen und denselben FAIL und ERROR wie seriell. Im Prozess über sys.platform geprüft."""

    def test_u14c_org_linux_voll_im_modell_wie_org_plattform(self):
        daten = laden()
        treffer = [p for p in daten["pruefungen"] if p["id"] == "org-linux-voll"]
        self.assertEqual(treffer, [ORG_LINUX_VOLL], "Werte wie org-plattform, ohne Festwert prozesse (Standard unter Linux)")
        for zeile in daten["produkt_pruefungen"]:
            self.assertNotIn("org-linux-voll", zeile.get("vor_zustimmung", []), "der Sammler liest vor_zustimmung selbst")
            self.assertNotIn("org-linux-voll", zeile.get("pruefungen", []))
        import parallel_suite
        self.assertTrue(parallel_suite.konfiguration_gueltig(treffer[0]))
        self.assertEqual(parallel_suite.discover_teile(treffer[0]["befehl"]), ("plattformen/linux_voll", "linux_voll_lauf.py"))
        self.assertEqual(daten["prozesse_max"], 32)

    def pruefe_u14c_einstufung_je_eintrag(self):
        """U14ba (geändert): Die Einstufung je Eintrag ist die aus Eintrag 111 nach Messung M2, nicht mehr 108; „lockert“ nach dem Endstand ohne Mac
        (Festlegung 3): `nein` genau bei `mit` ohne `linux_ohne`, sonst `ja` (vorher: kein `ja` in 108)."""
        eintraege = {e["id"]: e for e in laden()["macos_tests"] if e["behandlung"] == "bleibt_auf_dem_mac"}
        self.assertEqual({k: (e.get("linux_lauf"), e.get("linux_ohne")) for k, e in eintraege.items()}, EINSTUFUNG)
        self.assertEqual({e.get("linux_entscheidung") for e in eintraege.values()}, {EINTRAG_U14BA})
        text = (REPO / EINTRAG_U14BA).read_text(encoding="utf-8")
        for kennung, (wert, ohne) in EINSTUFUNG.items():
            with self.subTest(kennung):
                soll = "nein" if wert == "mit" and not ohne else "ja"
                self.assertIn(f"| {kennung} | linux_lauf: {wert} | lockert: {soll} |", text)

    def test_u14c_sammler_kennzeichen(self):
        import parallel_suite
        for ordner, name in (("linux_voll", "linux_voll_lauf"), ("linux_rest", "linux_rest_lauf"), ("mac_rest", "mac_rest_lauf")):
            with self.subTest(name):
                modul = lauf_modul(ordner, name)
                self.assertEqual(modul.SAMMLER, "module")
                self.assertTrue(callable(modul.module_liste) and callable(modul.teile_laden))
                self.assertTrue(parallel_suite.sammler_erkannt(PLATTFORMEN_ORDNER / ordner / f"{name}.py"))
        self.assertFalse(parallel_suite.sammler_erkannt(Path(__file__)), "eine Testdatei ist kein Sammler")
        ordner = tempfile.TemporaryDirectory()
        self.addCleanup(ordner.cleanup)
        for fall, text in (("anderer Wert", 'SAMMLER = "modul"\n'), ("eingerückt", '  SAMMLER = "module"\n'), ("Kommentar", '# SAMMLER = "module"\n'),
                           ("ohne Anführung", "SAMMLER = module\n")):
            with self.subTest(fall):
                datei = Path(ordner.name) / "s.py"
                datei.write_text(text, encoding="utf-8")
                self.assertFalse(parallel_suite.sammler_erkannt(datei))
        echt = Path(ordner.name) / "echt.py"
        echt.write_text('SAMMLER = "module"  # Grund\n', encoding="utf-8")
        self.assertTrue(parallel_suite.sammler_erkannt(echt))
        link = Path(ordner.name) / "link.py"
        link.symlink_to(echt)
        self.assertFalse(parallel_suite.sammler_erkannt(link), "kein Link")

    def test_u14c_linux_voll_teile_gleich_seriell(self):
        """k3: An einer festen Auswahl (grün, rot, Importfehler, Mac-Einträge mit, ohne und mit `tests`) ergeben die Teile zusammen dieselben Kennungen und
        dieselben FAIL und ERROR wie der serielle Lauf, gleich wie sie auf Prozesse verteilt sind."""
        baum = voll_baum(self, dateien=U14C_DATEIEN)
        with voll_im_baum(baum):
            seriell = linux_voll_lauf.suite_laden(unittest.TestLoader())
            ids_seriell = sorted(kennungen_von(seriell))
            rot_seriell = laufen_still(seriell)
            module = linux_voll_lauf.module_liste(unittest.TestLoader())
            self.assertNotIn("test_mac_ohne", sys.modules, "eine Datei mit ohne wird auch für die Liste nicht importiert")
            self.assertEqual(module, U14C_MODULE)
            for gruppen in ([module], [module[0::2], module[1::2]], [[d] for d in module]):
                with self.subTest(gruppen=len(gruppen)):
                    teile = [t for g in gruppen for t in linux_voll_lauf.teile_laden(unittest.TestLoader(), g)]
                    self.assertEqual(sorted(d for d, _ in teile), sorted(module), "jede Datei genau einmal")
                    self.assertEqual(sorted(k for _, t in teile for k in kennungen_von(t)), ids_seriell)
                    fail, error, zahl = [], [], 0
                    for _, teil in teile:
                        f, e, z = laufen_still(teil)
                        fail, error, zahl = fail + f, error + e, zahl + z
                    self.assertEqual((sorted(fail), sorted(error), zahl), rot_seriell)
        self.assertEqual(rot_seriell[:2], (["test_rot.Rot.test_rot"], ["unittest.loader._FailedTest.test_kaputt"]))

    def test_u14c_linux_voll_teile_weigern(self):
        baum = voll_baum(self, dateien={**VOLL_DATEIEN, "plattformen/tests/test_importiert.py": IMPORTIERT})
        with voll_im_baum(baum, "darwin"):
            for aufruf in (lambda: linux_voll_lauf.module_liste(unittest.TestLoader()),
                           lambda: linux_voll_lauf.teile_laden(unittest.TestLoader(), ["plattformen/tests/test_gleich_a.py"])):
                with self.assertRaises(AssertionError) as fehler:
                    aufruf()
                self.assertIn("nur unter Linux", str(fehler.exception))
            self.assertNotIn("test_gleich_a", sys.modules)
        faelle = {
            "doppelt": (["plattformen/tests/test_gleich_a.py", "plattformen/tests/test_gleich_a.py"], "doppelt genannt"),
            "unbekannt": (["plattformen/tests/hilfe_x.py"], "nicht im Vollauf"),
            "anderer Ordner": (["bootstrap/tests/test_gleich_a.py"], "nicht im Vollauf"),
            "ohne": (["plattformen/tests/test_mac_ohne.py"], "nicht im Vollauf"),
            "kein Modulname": (["plattformen/tests/test-mit-strich.py"], "nicht im Vollauf"),
        }
        for fall, (dateien, grund) in faelle.items():
            with self.subTest(fall), voll_im_baum(baum):
                with self.assertRaises(AssertionError) as fehler:
                    linux_voll_lauf.teile_laden(unittest.TestLoader(), [*dateien, "plattformen/tests/test_importiert.py"] if fall != "doppelt" else dateien)
                self.assertIn(grund, str(fehler.exception))
                self.assertNotIn("test_importiert", sys.modules, "rot vor jedem Import")
                self.assertNotIn("test_gleich_a", sys.modules)

    def test_u14c_linux_voll_liste_rot_wenn_teile_abweichen(self):
        """Fail-closed: Findet nur `discover` Tests (Paket im Startordner) oder tragen zwei Dateien denselben Modulnamen, gibt es keine Liste (dann seriell)."""
        baum = voll_baum(self, dateien={**VOLL_DATEIEN, "plattformen/tests/unter/__init__.py": "",
                                        "plattformen/tests/unter/test_unter.py": TEST.format(name="unter")})
        with voll_im_baum(baum):
            self.assertIn("unter.test_unter.unter.test_unter", kennungen_von(linux_voll_lauf.suite_laden(unittest.TestLoader())))
            with self.assertRaises(AssertionError) as fehler:
                linux_voll_lauf.module_liste(unittest.TestLoader())
        self.assertIn("Teile ungleich dem seriellen Lauf", str(fehler.exception))
        pruefungen = [*VOLL_PRUEFUNGEN, {"id": "org-d", "art": "test", "befehl": discover_befehl("-s", "bootstrap/tests", "-t", "bootstrap/tests")}]
        baum = voll_baum(self, dateien={**VOLL_DATEIEN, "bootstrap/tests/test_gleich_a.py": TEST.format(name="gleich_a")}, pruefungen=pruefungen,
                         vor_zustimmung=["org-b", "org-a", "org-d"])
        with voll_im_baum(baum):
            with self.assertRaises(ImportError) as fehler:  # schon seriell: discover weist den zweiten Import desselben Namens ab
                linux_voll_lauf.module_liste(unittest.TestLoader())
        self.assertIn("test_gleich_a", str(fehler.exception))

    def test_u14c_linux_rest_schnittstelle(self):
        baum = LinuxListe.baum_anlegen(self, TEST_LINUX)
        with LinuxListe.im_baum(self, baum):
            sys.path.append(str(baum / "plattformen/tests"))
            self.assertEqual(linux_rest_lauf.module_liste(unittest.TestLoader()), [LINUX_DATEI])
            teile = linux_rest_lauf.teile_laden(unittest.TestLoader(), [LINUX_DATEI])
            for dateien in ([LINUX_DATEI, LINUX_DATEI], ["plattformen/tests/test_nur_mac.py"]):
                with self.subTest(dateien=dateien), self.assertRaises(AssertionError):
                    linux_rest_lauf.teile_laden(unittest.TestLoader(), dateien)
        self.assertEqual([(d, kennungen_von(t)) for d, t in teile], [(LINUX_DATEI, ["test_nur_linux.nur_linux.test_nur_linux"])])
        with LinuxListe.im_baum(self, LinuxListe.baum_anlegen(self, IMPORTIERT), "darwin"):
            with self.assertRaises(AssertionError) as fehler:
                linux_rest_lauf.teile_laden(unittest.TestLoader(), [LINUX_DATEI])
            self.assertNotIn("test_nur_linux", sys.modules)
        self.assertIn("nur unter Linux", str(fehler.exception))
        with LinuxListe.im_baum(self, LinuxListe.baum_anlegen(self, None)):
            self.assertEqual(linux_rest_lauf.module_liste(unittest.TestLoader()), [], "ohne Eintrag keine Datei, dann seriell mit keine_tests")

    def test_u14c_mac_rest_schnittstelle(self):
        mac_rest_lauf = lauf_modul("mac_rest", "mac_rest_lauf")
        baum = LinuxListe.baum_anlegen(self, None)
        with mock.patch.object(sys, "path", list(sys.path)), mock.patch.dict(sys.modules), mock.patch.object(mac_rest_lauf, "WURZEL", baum):
            self.assertEqual(mac_rest_lauf.module_liste(unittest.TestLoader()), ["plattformen/tests/test_nur_mac.py"])
            teile = mac_rest_lauf.teile_laden(unittest.TestLoader(), ["plattformen/tests/test_nur_mac.py"])
            for dateien in (["plattformen/tests/test_nur_mac.py"] * 2, ["plattformen/tests/test_gleich_a.py"]):
                with self.subTest(dateien=dateien), self.assertRaises(AssertionError):
                    mac_rest_lauf.teile_laden(unittest.TestLoader(), dateien)
        self.assertEqual([(d, kennungen_von(t)) for d, t in teile], [("plattformen/tests/test_nur_mac.py", ["test_nur_mac.nur_mac.test_nur_mac"])])


if __name__ == "__main__":
    unittest.main()
