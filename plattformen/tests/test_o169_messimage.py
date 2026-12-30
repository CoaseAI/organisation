"""O169 (OPL-169, Eintrag 119): Mess-Image mit procps und Zeit-Test S-655 (d) nur am Referenzort.

k1/k4 (a): Die Endstufe von plattformen/messcontainer/Dockerfile installiert procps mit fester Version, ohne empfohlene Pakete, löscht die apt-Listen und prüft
beim Bau `test -x /usr/bin/ps`; jede fehlende Eigenschaft ist ein Befund (`dockerfile_befunde`). k5: Die Pins in model/abschnitte/messimage.yaml bleiben, ein
Kommentar sagt, dass neu gebaut und gepinnt werden muss. k3/k4 (b): Der Eintrag `nur_referenzort` der Mac-Liste schließt den Zeit-Test im Sammler des
Mess-Containers aus (Container und Fernlauf), auf Main (Linux-Einstufung, kein Docker) zählt er. Ohne PyYAML ist der Test rot, nicht übersprungen."""
import importlib.util
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import yaml  # noqa: F401  (ohne PyYAML ist der Test rot)

from hilfe import PLATTFORMEN_ORDNER

import container_lauf
import kern
import messlauf
import modell_abschnitte
import prueflauf

REPO = PLATTFORMEN_ORDNER.parent
DOCKERFILE = PLATTFORMEN_ORDNER / "messcontainer" / "Dockerfile"
EINTRAG = "decisions/2026-12-15-119-o169-zeittest-nur-am-referenzort.md"
FSCK_DATEI = "plattformen/tests/test_arbeitsbaum_fsck.py"
FSCK_NAME = "Fsck.test_d_150_arbeitsbaeume_hoechstens_anderthalbfache_laufzeit"
FSCK_ID = f"test_arbeitsbaum_fsck.{FSCK_NAME}"
# Die Pins nach O169 (AS-470, S-854): gebaut mit der Bauvorschrift 79497f36 auf MR2 (arm64) und MR1 (amd64).
PINS = {"arm64": "sha256:4c7425155fed682b0be2ec45808355e5b001bcb81015ab1c538583639d3f6dae",
        "amd64": "sha256:e4c2099d765ffaa7385a688f815d4a636d2d3f09594ec8879b4f4d7e15669ff1"}
INSTALL = ("RUN apt-get update \\\n && apt-get install -y --no-install-recommends procps=2:4.0.4-9 \\\n && rm -rf /var/lib/apt/lists/*\n")
PROCPS = re.compile(r"(?<![\w.+-])procps(=\S*)?(?![\w.+-])")
DEBIAN_VERSION = re.compile(r"=[0-9]+:[0-9][A-Za-z0-9.+~-]*")  # Debian-Version mit Epoche: <epoche>:<upstream>-<revision>


def anweisungen(text):
    """Die Anweisungen eines Dockerfiles als je eine Zeile: Fortsetzungen (`\\`) zusammengezogen, Leerraum vereinheitlicht, Kommentare und Leerzeilen weg."""
    logisch, teil = [], ""
    for zeile in text.splitlines():
        roh = zeile.strip()
        if not teil and (not roh or roh.startswith("#")):
            continue
        if roh.endswith("\\"):
            teil += roh[:-1] + " "
            continue
        logisch.append(" ".join((teil + roh).split()))
        teil = ""
    if teil:
        logisch.append(" ".join(teil.split()))
    return logisch


def endstufe(text):
    """Die Anweisungen ab dem letzten FROM (die Stufe, aus der das Image entsteht)."""
    liste = anweisungen(text)
    stufen = [i for i, a in enumerate(liste) if a.upper().startswith("FROM ")]
    return liste[stufen[-1]:] if stufen else []


def dockerfile_befunde(text):
    """Befunde zur Endstufe, leer heißt gültig: `procps_fehlt` (kein RUN mit apt-get install und procps in der Endstufe), `procps_ohne_version` (nicht
    `procps=<epoche>:<version>`), `apt_ohne_update`, `ohne_no_install_recommends`, `apt_listen_bleiben` (dasselbe RUN löscht /var/lib/apt/lists/* nicht),
    `ps_pruefung_fehlt` (kein `RUN test -x /usr/bin/ps` nach der Installation)."""
    stufe = endstufe(text)
    installiert = [i for i, a in enumerate(stufe) if a.startswith("RUN ") and "apt-get install" in a and PROCPS.search(a)]
    if not installiert:
        return ["procps_fehlt"]
    stelle = installiert[0]
    lauf = stufe[stelle] + " "
    befunde = []
    version = PROCPS.search(lauf).group(1)
    if not version or not DEBIAN_VERSION.fullmatch(version):
        befunde.append("procps_ohne_version")
    if "apt-get update" not in lauf:
        befunde.append("apt_ohne_update")
    if "apt-get install -y --no-install-recommends " not in lauf:
        befunde.append("ohne_no_install_recommends")
    if "rm -rf /var/lib/apt/lists/* " not in lauf:
        befunde.append("apt_listen_bleiben")
    if "RUN test -x /usr/bin/ps" not in stufe[stelle + 1:]:
        befunde.append("ps_pruefung_fehlt")
    return befunde


def laden():
    return modell_abschnitte.laden(REPO / "model")


def lauf_modul(ordner, name):
    """Ein Lauf-Skript der Plattform als eigenes Modulobjekt (wie test_mac_liste.lauf_modul)."""
    angabe = importlib.util.spec_from_file_location(f"{name}_o169", PLATTFORMEN_ORDNER / ordner / f"{name}.py")
    modul = importlib.util.module_from_spec(angabe)
    with mock.patch.object(sys, "path", list(sys.path)):
        angabe.loader.exec_module(modul)
    return modul


linux_voll_lauf = lauf_modul("linux_voll", "linux_voll_lauf")


class Dockerfile(unittest.TestCase):
    def test_s1_endstufe_mit_procps_fester_version_und_bauprobe(self):
        """k1, k4 (a). Am alten Stand rot: Die Endstufe installierte kein procps und prüfte ps nicht."""
        text = DOCKERFILE.read_text(encoding="utf-8")
        self.assertEqual(dockerfile_befunde(text), [])
        stufe = endstufe(text)
        lauf = next(a for a in stufe if a.startswith("RUN ") and PROCPS.search(a))
        self.assertEqual(PROCPS.search(lauf).group(1), "=2:4.0.4-9")
        self.assertLess(stufe.index(lauf), stufe.index("RUN test -x /usr/bin/ps"))
        self.assertEqual(stufe[-1].split()[0], "ENTRYPOINT", "procps in der Stufe, aus der das Image entsteht")
        self.assertFalse([a for a in anweisungen(text)[:anweisungen(text).index(stufe[0])] if PROCPS.search(a)], "nicht nur in der Baustufe")
        # Version begründet, mit Quelle im Kommentar: Debian-Basis des Python-Images und das Paketarchiv
        self.assertIn("packages.debian.org/trixie/procps", text)
        self.assertIn("python:3.14-slim", text)
        self.assertIn("trixie", text)

    def test_s1_negativ_jede_fehlende_eigenschaft_ist_ein_befund(self):
        """k4 (a), Negativfälle: ohne procps, ohne Version, nur in der Baustufe, ohne --no-install-recommends, ohne Löschen der Listen, ohne `test -x`."""
        echt = DOCKERFILE.read_text(encoding="utf-8")
        self.assertIn(INSTALL, echt)
        nur_baustufe = echt.replace(INSTALL, "").replace("zlib1g-dev", "zlib1g-dev procps=2:4.0.4-9", 1)
        faelle = {
            "ohne procps": (echt.replace(" procps=2:4.0.4-9 \\", " \\"), ["procps_fehlt"]),
            "ohne Version": (echt.replace("procps=2:4.0.4-9", "procps"), ["procps_ohne_version"]),
            "Version ohne Epoche": (echt.replace("procps=2:4.0.4-9", "procps=latest"), ["procps_ohne_version"]),
            "leere Version": (echt.replace("procps=2:4.0.4-9", "procps="), ["procps_ohne_version"]),
            "nur in der Baustufe": (nur_baustufe, ["procps_fehlt"]),
            "ohne update": (echt.replace("RUN apt-get update \\\n && apt-get install", "RUN apt-get install"), ["apt_ohne_update"]),
            "ohne --no-install-recommends": (echt.replace(" --no-install-recommends procps", " procps"), ["ohne_no_install_recommends"]),
            "ohne Löschen der Listen": (echt.replace(" \\\n && rm -rf /var/lib/apt/lists/*", ""), ["apt_listen_bleiben"]),
            "ohne test -x": (echt.replace("RUN test -x /usr/bin/ps\n", ""), ["ps_pruefung_fehlt"]),
            "test -x vor der Installation": (echt.replace("RUN test -x /usr/bin/ps\n", "").replace(INSTALL, "RUN test -x /usr/bin/ps\n" + INSTALL),
                                             ["ps_pruefung_fehlt"]),
            "anderes Paket": (echt.replace("procps=2:4.0.4-9", "libprocps8=2:3.3.17-7"), ["procps_fehlt"]),
        }
        for fall, (text, erwartet) in faelle.items():
            with self.subTest(fall):
                self.assertNotEqual(text, echt)
                self.assertEqual(dockerfile_befunde(text), erwartet)

    def test_s5_pins_aus_dem_bau_nach_o169(self):
        """S-854: Die Pins stammen aus dem Bau nach O169 (AS-470, Bauvorschrift 79497f36); je Pin steht die AS-n als Kommentar."""
        eintrag = modell_abschnitte.abschnitt(REPO / "model", "messimage")
        self.assertEqual(eintrag["digests"], PINS)
        zeilen = (REPO / "model" / "abschnitte" / "messimage.yaml").read_text(encoding="utf-8").splitlines()
        for pin in PINS.values():
            treffer = [z for z in zeilen if pin in z]
            self.assertEqual(len(treffer), 1, pin)
            self.assertIn("# AS-470", treffer[0])
        kommentar = " ".join(z for z in zeilen if z.lstrip().startswith("#") and ("O169" in z or "AS-470" in z))
        for wort in ("procps", "79497f36", "MR1", "MR2"):
            self.assertIn(wort, kommentar)


TEST_ZEIT = ("import unittest\n\n\nclass Zeit(unittest.TestCase):\n    def test_grenze(self):\n        print('LIEF grenze')\n\n\n"
             "class Rest(unittest.TestCase):\n    def test_rest(self):\n        print('LIEF rest')\n")
TEST_ANDERS = "import unittest\n\n\nclass Anders(unittest.TestCase):\n    def test_anders(self):\n        print('LIEF anders')\n"
TEST_FSCK = ("import unittest\n\n\nclass Fsck(unittest.TestCase):\n    def test_d_150_arbeitsbaeume_hoechstens_anderthalbfache_laufzeit(self):\n"
             "        print('LIEF d150')\n\n    def test_kaputter_index_eines_arbeitsbaums_wird_nicht_gelesen(self):\n        print('LIEF index')\n")
VOLL = [sys.executable, "-m", "unittest", "discover", "-s", "plattformen/tests", "-t", "plattformen/tests"]


def zeit_eintrag(**mehr):
    return {"id": "test_zeit", "datei": "plattformen/tests/test_zeit.py", "behandlung": "laeuft_gleich", "entscheidung": EINTRAG, **mehr}


def stellvertreter(liste):
    """S-1491: je Eintrag mit `nur_referenzort` eine Datei mit genau den genannten Methoden, damit der Sammler die echte Liste in einem kleinen Baum annimmt.
    Die Methoden sind rot, wenn sie doch laufen."""
    dateien = {}
    for e in (e for e in liste if "nur_referenzort" in e):
        klassen = {}
        for name in e["nur_referenzort"]:
            klasse, _, methode = name.partition(".")
            klassen.setdefault(klasse, []).append(f"    def {methode}(self):\n        self.fail('nur am Referenzort')\n")
        dateien[e["datei"]] = "import unittest\n" + "".join(f"\n\nclass {k}(unittest.TestCase):\n" + "".join(m) for k, m in klassen.items())
    return dateien


class Referenzort(unittest.TestCase):
    def baum(self, eintraege, dateien=None):
        """Kleiner Baum mit eigener Mac-Liste und Testdateien (Muster test_mac_liste.LinuxListe.baum_anlegen)."""
        ordner = tempfile.TemporaryDirectory()
        self.addCleanup(ordner.cleanup)
        baum = Path(ordner.name)
        for teil in ("plattformen/tests", "model/abschnitte"):
            (baum / teil).mkdir(parents=True, exist_ok=True)
        for pfad, text in (dateien or {"plattformen/tests/test_zeit.py": TEST_ZEIT, "plattformen/tests/test_anders.py": TEST_ANDERS}).items():
            (baum / pfad).write_text(text, encoding="utf-8")
        (baum / "model" / "abschnitte" / "macos_tests.yaml").write_text(yaml.safe_dump({"macos_tests": eintraege}, allow_unicode=True), encoding="utf-8")
        return baum

    def container(self, baum, parallel=1):
        """Der Sammler des Mess-Containers (wie im Container und im Fernlauf: `container_lauf.container_befehl`) im Baum."""
        fertig = subprocess.run(container_lauf.container_befehl(VOLL, parallel), cwd=baum, capture_output=True, text=True, timeout=300,
                                stdin=subprocess.DEVNULL)
        return fertig.returncode, sorted(z.split()[1] for z in fertig.stdout.splitlines() if z.startswith("LIEF ")), fertig.stderr

    def pruefe_s3_eintrag_im_modell_mit_entscheidung(self):
        """k3. Am alten Stand rot: Es gab keinen Eintrag zu test_arbeitsbaum_fsck."""
        treffer = [e for e in laden()["macos_tests"] if "nur_referenzort" in e and e["id"] == "test_arbeitsbaum_fsck"]  # alle Einträge: privater Teil
        self.assertEqual([(e["id"], e["datei"], e["behandlung"], e["nur_referenzort"]) for e in treffer],
                         [("test_arbeitsbaum_fsck", FSCK_DATEI, "laeuft_gleich", [FSCK_NAME])])
        e = treffer[0]
        self.assertEqual(e["entscheidung"], EINTRAG)
        self.assertTrue(str(e.get("grund", "")).strip())
        self.assertEqual([f for f in ("tests", "linux_lauf", "linux_ohne", "linux_entscheidung") if f in e], [], "keine Felder der Mac-Liste")
        text = (REPO / EINTRAG).read_text(encoding="utf-8")
        self.assertIn("| test_arbeitsbaum_fsck | laeuft_gleich |", text)
        self.assertIn(f"| test_arbeitsbaum_fsck | nur_referenzort: {FSCK_NAME} |", text)
        self.assertEqual(linux_voll_lauf.befunde(laden()["macos_tests"]), [])
        # Der Name ist genau ein Testfall seiner Datei (Sammlung ohne Ausführung).
        ordner = str((REPO / FSCK_DATEI).parent)
        with mock.patch.object(sys, "path", [ordner, *sys.path]):
            lader = unittest.TestLoader()
            geladen = list(lader.loadTestsFromName(FSCK_ID))
        self.assertEqual((lader.errors, [t.id() for t in geladen]), ([], [FSCK_ID]))
        # Die Kopfzeilen der Mac-Liste nennen das Feld.
        zeilen = (REPO / "model" / "abschnitte" / "macos_tests.yaml").read_text(encoding="utf-8").splitlines()
        kopf = "\n".join(zeilen[:zeilen.index("macos_tests:")])
        for wort in ("nur_referenzort", "laeuft_gleich", "Eintrag 119"):
            self.assertIn(wort, kopf)

    def test_s4_container_schliesst_aus_ohne_feld_laeuft_er(self):
        """k4 (b): im Container (seriell und verteilt) nicht gesammelt, kein Übersprung, eine Zeile nennt ihn; Gegenprobe ohne das Feld: er läuft.
        Am alten Stand rot: Der Sammler kannte das Feld nicht, der Test lief im Container."""
        for parallel in (1, 2):
            with self.subTest(parallel=parallel):
                code, liefen, fehler = self.container(self.baum([zeit_eintrag(nur_referenzort=["Zeit.test_grenze"])]), parallel)
                self.assertEqual(code, 0, fehler)
                self.assertIn("Ran 2 tests", fehler)
                self.assertEqual([z for z in fehler.splitlines() if z.startswith("uebersprungen:")], [], fehler)
                self.assertIn("Referenzort: 1 Tests nur am Referenzort, hier ausgeschlossen: test_zeit.Zeit.test_grenze", fehler)
                self.assertEqual(container_lauf.prozesszahl(fehler), parallel, fehler)
                if parallel == 1:
                    self.assertEqual(liefen, ["anders", "rest"], fehler)
        for eintraege in ([zeit_eintrag()], []):
            with self.subTest(gegenprobe=bool(eintraege)):
                code, liefen, fehler = self.container(self.baum(eintraege))
                self.assertEqual((code, liefen), (0, ["anders", "grenze", "rest"]), fehler)
                self.assertNotIn("Referenzort:", fehler)

    def test_s4_negativ_ungueltiges_feld_bricht_ab(self):
        """k4 (b), Negativfälle: kein Text in einer Liste, leere Liste, Text statt Liste, an einem Eintrag bleibt_auf_dem_mac: Der Sammler bricht ab
        (`nur_referenzort_ungueltig`), kein Test läuft, nie ein kleinerer Umfang. Am alten Stand rot: Der Sammler übersah das Feld und lief grün."""
        faelle = {
            "Text": zeit_eintrag(nur_referenzort="Zeit.test_grenze"),
            "leer": zeit_eintrag(nur_referenzort=[]),
            "Zahl": zeit_eintrag(nur_referenzort=[5]),
            "leerer Name": zeit_eintrag(nur_referenzort=[""]),
            "bleibt_auf_dem_mac": zeit_eintrag(behandlung="bleibt_auf_dem_mac", nur_referenzort=["Zeit.test_grenze"]),
        }
        for fall, eintrag in faelle.items():
            with self.subTest(fall):
                code, liefen, fehler = self.container(self.baum([eintrag]))
                self.assertNotEqual(code, 0, fehler)
                self.assertIn("nur_referenzort_ungueltig", fehler)
                self.assertEqual(liefen, [])

    def test_s4_echtes_modell_im_container_aus_auf_main_zaehlt(self):
        """k3, k4 (b): Mit der echten Mac-Liste sammelt der Container S-655 (d) nicht, den Rest der Datei schon. Auf Main (wsl und linux: kein Docker,
        Linux-Einstufung des Firmenstands) bleibt er im Umfang von org-plattform und zählt dort mit der Grenze 1,5. Am alten Stand rot: Der Container lief ihn."""
        liste = laden()["macos_tests"]
        baum = self.baum(liste, {**stellvertreter(liste), FSCK_DATEI: TEST_FSCK})
        code, liefen, fehler = self.container(baum)
        self.assertEqual((code, liefen), (0, ["index"]), fehler)
        self.assertIn(f"hier ausgeschlossen: {FSCK_ID}", fehler)
        # S-1717: Die Zeile nennt genau die Tests der Liste, auch die auf mehrere Dateien geteilte Gesamtprüfung.
        namen = sorted(f"{e['id']}.{n}" for e in liste for n in e.get("nur_referenzort", ()))
        zeile = next(z for z in fehler.splitlines() if z.startswith("Referenzort: "))
        self.assertEqual(zeile.split("hier ausgeschlossen: ", 1)[1].split(), namen)
        for betriebsart in ("wsl", "linux"):
            with self.subTest(betriebsart=betriebsart), mock.patch.object(kern, "betriebsart", return_value=betriebsart):
                self.assertFalse(container_lauf.docker_auf_diesem_rechner(), "auf Main kein Container")
                self.assertTrue(prueflauf.einstufung_gilt(), "auf Main die Linux-Einstufung")
                umfang = prueflauf.einstufung_umfang({"id": "org-plattform"}, firma={"platforms": laden()})
                self.assertIsNotNone(umfang)
                self.assertEqual((umfang["kennung"], umfang["start"], umfang["muster"]), ("org-plattform", "plattformen/tests", "test_[a-j]*.py"))
                self.assertNotIn(FSCK_ID, umfang["tests"])
                self.assertNotIn(FSCK_DATEI, umfang["dateien"])
        self.assertEqual(linux_voll_lauf.ausschluss(liste)[1] & {FSCK_ID}, set())
        # Negativfall: Als Ausschluss der Linux-Einstufung (`linux_ohne`) fiele er gerade auf Main weg; `nur_referenzort` schließt dort nichts aus.
        mac = {"id": "test_arbeitsbaum_fsck", "datei": FSCK_DATEI, "behandlung": "bleibt_auf_dem_mac", "entscheidung": EINTRAG, "linux_lauf": "mit",
               "linux_ohne": [FSCK_NAME], "linux_entscheidung": EINTRAG}
        self.assertEqual(linux_voll_lauf.ausschluss([mac])[1], {FSCK_ID})
        self.assertEqual(linux_voll_lauf.ausschluss([{"id": "test_arbeitsbaum_fsck", "datei": FSCK_DATEI, "behandlung": "laeuft_gleich",
                                                       "nur_referenzort": [FSCK_NAME]}]), (set(), set()))

    def test_s3_teilmessung_der_datei_bleibt_am_referenzort(self):
        """k3: Eine Teilmessung, die die Datei nennt, geht nicht in den Container und nicht an einen Messrechner (`messlauf.container_teil` None); eine
        andere Datei schon. Am alten Stand rot: Die Teilmessung ging in den Container, der den Test dort nicht sammelt."""
        daten = laden()
        eigenes = {"platforms": daten}
        self.assertEqual(messlauf._referenzort_dateien(eigenes), {e["datei"] for e in daten["macos_tests"] if "nur_referenzort" in e})
        self.assertIn(FSCK_DATEI, messlauf._referenzort_dateien(eigenes))
        definition = next(p for p in daten["pruefungen"] if p["id"] == "org-plattform")
        with mock.patch.object(prueflauf, "neu_in_umsetzung", return_value=[]):
            self.assertIsNone(messlauf.container_teil(definition, eigenes, [f"{FSCK_DATEI}::Fsck"], REPO, "a" * 40))
            anders = messlauf.container_teil(definition, eigenes, ["plattformen/tests/test_backlog.py::Ziele"], REPO, "a" * 40)
        self.assertEqual((anders or {}).get("auswahl"), ["plattformen/tests/test_backlog.py::Ziele"])
        self.assertEqual(messlauf._referenzort_dateien({"platforms": {"macos_tests": [{"id": "x", "datei": "d", "behandlung": "laeuft_gleich"}]}}), set())

    # O169r (Nachbesserung nach der blinden Prüfung, Nachtrag an Eintrag 119)
    def pruefe_s2_referenzort_ist_main_nicht_der_firmenrechner(self):
        """O169r k2: Referenzort ist Main (Konfiguration `rechner: main`, Linux, nicht im Container); Modell, Sammler und Nachtrag nennen keinen Firmenrechner
        als Referenzort. Negativ: im Container (auch dem Mac-Container eines Firmenrechners) und im Fernlauf (derselbe Sammler) ausgeschlossen.
        Am alten Stand rot: `grund` und Kopfkommentar nannten „Main bzw. Firmenrechner“, der Nachtrag fehlte."""
        e = next(e for e in laden()["macos_tests"] if e["id"] == "test_arbeitsbaum_fsck")
        self.assertIn("Referenzort Main", e["grund"])
        self.assertIn("rechner=main", e["grund"])
        self.assertNotIn("Firmenrechner", e["grund"])
        zeilen = (REPO / "model" / "abschnitte" / "macos_tests.yaml").read_text(encoding="utf-8").splitlines()
        kopf = "\n".join(zeilen[:zeilen.index("macos_tests:")])
        self.assertNotIn("Main bzw. Firmenrechner", kopf)
        for wort in ("`rechner: main`", "nicht im Container", "kein Referenzort"):
            self.assertIn(wort, kopf)
        quelle = (PLATTFORMEN_ORDNER / "container_lauf.py").read_text(encoding="utf-8")
        self.assertNotIn("Main bzw. Firmenrechner", quelle)
        self.assertIn("Referenzort ist Main (Konfiguration `rechner: main`", quelle)
        text = (REPO / EINTRAG).read_text(encoding="utf-8")
        self.assertIn("## Nachtrag O169r", text)
        nachtrag = text.split("## Nachtrag O169r", 1)[1]
        for wort in ("Referenzort ist Main", "`rechner: main`", "kein Referenzort", "Fernlauf", "Lockert: nein"):
            self.assertIn(wort, nachtrag)
        # Negativ: Ein Firmenrechner unter macos misst im Mac-Container; dort fehlt der Test wie auf MR1 und MR2.
        with mock.patch.object(kern, "betriebsart", return_value="macos"):
            self.assertTrue(container_lauf.docker_auf_diesem_rechner())
        liste = laden()["macos_tests"]
        code, liefen, fehler = self.container(self.baum(liste, {**stellvertreter(liste), FSCK_DATEI: TEST_FSCK}))
        self.assertEqual((code, liefen), (0, ["index"]), fehler)
        self.assertIn(f"hier ausgeschlossen: {FSCK_ID}", fehler)
        # Main: rechner main, Linux, kein Container, Linux-Einstufung; dort bleibt der Test im Umfang (test_s4_echtes_modell_im_container_aus_auf_main_zaehlt).
        with mock.patch.object(kern, "konfiguration", return_value={"rechner": "main"}):
            self.assertEqual(container_lauf.rechner_aus_konfiguration(), "main")
        with mock.patch.object(kern, "betriebsart", return_value="linux"):
            self.assertFalse(container_lauf.docker_auf_diesem_rechner())
            self.assertTrue(prueflauf.einstufung_gilt())

    def test_s3_tippfehler_im_namen_bricht_ab(self):
        """O169r k3: Ein Name in `nur_referenzort`, der keine Methode test… einer Klasse der Datei des Eintrags ist, eine fehlende Datei oder eine `id` ungleich
        dem Dateinamen bricht den Sammler vor dem Sammeln ab (`nur_referenzort_unbekannt`, rot), seriell, verteilt und in der Teilmessung; kein Test läuft.
        Am alten Stand rot: Der Sammler schloss dann still nichts aus und lief grün."""
        faelle = {
            "Klasse": zeit_eintrag(nur_referenzort=["Zeitt.test_grenze"]),
            "Methode": zeit_eintrag(nur_referenzort=["Zeit.test_grenz"]),
            "ohne Klasse": zeit_eintrag(nur_referenzort=["test_grenze"]),
            "zu tief": zeit_eintrag(nur_referenzort=["Zeit.test_grenze.x"]),
            "Methode der anderen Klasse": zeit_eintrag(nur_referenzort=["Rest.test_grenze"]),
            "einer von zwei": zeit_eintrag(nur_referenzort=["Zeit.test_grenze", "Rest.test_rset"]),
            "Datei fehlt": {**zeit_eintrag(nur_referenzort=["Zeit.test_grenze"]), "id": "test_fehlt", "datei": "plattformen/tests/test_fehlt.py"},
            "id ungleich Dateiname": {**zeit_eintrag(nur_referenzort=["Zeit.test_grenze"]), "id": "test_anders"},
        }
        for fall, eintrag in faelle.items():
            with self.subTest(fall):
                code, liefen, fehler = self.container(self.baum([eintrag]))
                self.assertNotEqual(code, 0, fehler)
                self.assertIn("nur_referenzort_unbekannt", fehler)
                self.assertEqual(liefen, [])
                self.assertNotIn("Ran ", fehler)
        baum = self.baum([zeit_eintrag(nur_referenzort=["Zeit.test_grenz"])])
        code, _, fehler = self.container(baum, 2)
        self.assertNotEqual(code, 0, fehler)
        self.assertIn("nur_referenzort_unbekannt: test_zeit.Zeit.test_grenz", fehler)
        fertig = subprocess.run(container_lauf.teil_befehl(VOLL, ["test_zeit"]), cwd=baum, capture_output=True, text=True, timeout=300, stdin=subprocess.DEVNULL)
        self.assertNotEqual(fertig.returncode, 0, fertig.stderr)
        self.assertIn("nur_referenzort_unbekannt", fertig.stderr)
        self.assertNotIn("LIEF ", fertig.stdout)
        # Gegenprobe: der richtige Name schließt genau ihn aus (wie test_s4_container_schliesst_aus_ohne_feld_laeuft_er).
        code, liefen, fehler = self.container(self.baum([zeit_eintrag(nur_referenzort=["Zeit.test_grenze"])]))
        self.assertEqual((code, liefen), (0, ["anders", "rest"]), fehler)

    def test_s4_begruendung_statt_linux_einstufung(self):
        """O169r k4: Der Kopfkommentar der Mac-Liste begründet, warum nicht die vorhandene Linux-Einstufung; die Begründung trifft zu: `linux_ohne` schlösse den
        Test auf Main aus, `bleibt_auf_dem_mac` mit `tests` ließe ihn im Mac-Rest laufen; die Zahl der Mac-Einträge bleibt 16. Am alten Stand rot: Die
        Begründung fehlte im Modell."""
        zeilen = (REPO / "model" / "abschnitte" / "macos_tests.yaml").read_text(encoding="utf-8").splitlines()
        kopf = "\n".join(zeilen[:zeilen.index("macos_tests:")])
        for wort in ("O169r (k4)", "linux_ohne", "org-linux-voll", "Mac-Rest", "Eintrag 111", "16 Mac-Einträgen", "passt also nicht"):
            self.assertIn(wort, kopf)
        mit_ohne = {"id": "test_arbeitsbaum_fsck", "datei": FSCK_DATEI, "behandlung": "bleibt_auf_dem_mac", "entscheidung": EINTRAG, "linux_lauf": "mit",
                    "linux_ohne": [FSCK_NAME], "linux_entscheidung": EINTRAG}
        self.assertEqual(linux_voll_lauf.ausschluss([mit_ohne])[1], {FSCK_ID}, "linux_ohne nähme ihn auf Main weg")
        mit_tests = {k: v for k, v in mit_ohne.items() if k != "linux_ohne"} | {"tests": [FSCK_NAME]}
        self.assertEqual(linux_voll_lauf.ausschluss([mit_tests])[1], set())
        mac_rest_lauf = lauf_modul("mac_rest", "mac_rest_lauf")
        with mock.patch.object(mac_rest_lauf, "WURZEL", self.baum([mit_tests], {FSCK_DATEI: TEST_FSCK})):
            self.assertIn(FSCK_DATEI, mac_rest_lauf.mac_dateien(), "der Mac-Rest liefe ihn auf dem Mac")
        eintraege = laden()["macos_tests"]
        self.assertEqual(len([e for e in eintraege if e["behandlung"] == "bleibt_auf_dem_mac"]), 16)
        self.assertEqual(next(e for e in eintraege if e["id"] == "test_arbeitsbaum_fsck")["behandlung"], "laeuft_gleich")


# O169r k1: Fundliste der externen Programme (plattformen/messcontainer/EXTERNE-PROGRAMME.md) und Zusatzpakete des Dockerfiles.
PROGRAMME_MD = PLATTFORMEN_ORDNER / "messcontainer" / "EXTERNE-PROGRAMME.md"
# Die Programme der Beilage fundliste-roh.txt des Auftrags O169r, in ihrer Reihenfolge.
FUNDLISTE = ("bwrap", "setsid", "kill", "timeout", "tar", "unzip", "curl", "ssh", "scp", "rsync", "sqlite3", "flock", "nproc", "stat", "find", "env", "bash",
             "zsh", "sandbox-exec", "ps", "sleep", "sh", "git", "systemctl", "launchctl", "docker", "gh", "shellcheck", "rm", "cat", "true", "false")
# Die bekannten Aufrufer von ps laut Auftrag O169r.
PS_AUFRUFER = ("plattformen/launcher.py", "plattformen/einspielen.py", "bootstrap/tests/test_ende_zu_ende_lauf.py", "plattformen/messrechner/messrechner.py",
               "plattformen/tests/test_launcher.py", "plattformen/tests/test_einspielen.py", "plattformen/tests/test_prueflauf.py")
SPALTEN = ("Programm", "Art", "Aufrufer (laut Scan)", "Suite im Mess-Container", "im Image", "Maßnahme")
PROCPS_ZEILE = "| procps | 2:4.0.4-9 | Endstufe | ps, kill, pgrep, pkill |\n"


def _zellen(zeile):
    return [t.strip().replace("`", "") for t in zeile.strip().strip("|").split("|")]


def md_tabelle(text, erste_spalte):
    """Die Zeilen der ersten Markdown-Tabelle, deren Kopf mit `erste_spalte` beginnt, als {Spalte: Zelle}; ohne Trennzeile. Keine Tabelle: []."""
    zeilen = [z.strip() for z in text.splitlines()]
    for i, zeile in enumerate(zeilen):
        if not zeile.startswith("|") or _zellen(zeile)[0] != erste_spalte:
            continue
        kopf, daten = _zellen(zeile), []
        for folge in zeilen[i + 1:]:
            if not folge.startswith("|"):
                break
            teile = _zellen(folge)
            if all(set(t) <= set("-: ") for t in teile):
                continue
            daten.append(dict(zip(kopf, teile)))
        return daten
    return []


def dockerfile_pakete(text):
    """{(Stufe, Paket, Version)} aus jedem `apt-get install` eines RUN; Stufe ist der Name nach AS, die letzte Stufe ohne Namen heißt Endstufe, Version „—“ ohne `=`."""
    liste = anweisungen(text)
    stufen = [i for i, a in enumerate(liste) if a.upper().startswith("FROM ")]
    pakete = set()
    for n, beginn in enumerate(stufen):
        teile = liste[beginn].split()
        name = teile[3] if len(teile) >= 4 and teile[2].upper() == "AS" else ("Endstufe" if n == len(stufen) - 1 else f"stufe{n}")
        ende = stufen[n + 1] if n + 1 < len(stufen) else len(liste)
        for a in liste[beginn + 1:ende]:
            woerter = a.split() if a.startswith("RUN ") else []
            for j in range(len(woerter) - 1):
                if woerter[j] == "apt-get" and woerter[j + 1] == "install":
                    for w in woerter[j + 2:]:
                        if w in ("&&", "||", ";"):
                            break
                        if not w.startswith("-"):
                            paket, _, version = w.partition("=")
                            pakete.add((name, paket, version or "—"))
    return pakete


def fundliste_befunde(dockerfile, md):
    """Befunde zu EXTERNE-PROGRAMME.md, leer heißt gültig: jedes Paket des Dockerfiles genau mit Stufe und Version in der Tabelle „Paket“ und umgekehrt; jedes
    Programm der Fundliste genau einmal in der Tabelle „Programm“ mit allen Spalten; jedes Paket der Endstufe in der Spalte „im Image“ einer Programmzeile; ein
    Programm, das im Image fehlt, läuft in keiner Suite des Containers; die ps-Zeile nennt die bekannten Aufrufer."""
    befunde = []
    liste = {(z.get("Stufe", ""), z.get("Paket", "")): z.get("Version", "") for z in md_tabelle(md, "Paket")}
    echt = dockerfile_pakete(dockerfile)
    for stufe, paket, version in sorted(echt):
        if (stufe, paket) not in liste:
            befunde.append(f"paket_fehlt_in_liste:{stufe}:{paket}")
        elif liste[(stufe, paket)] != version:
            befunde.append(f"version_abweichend:{stufe}:{paket}")
    for stufe, paket in sorted(liste):
        if (stufe, paket) not in {(s, p) for s, p, _ in echt}:
            befunde.append(f"paket_nicht_im_dockerfile:{stufe}:{paket}")
    programme = md_tabelle(md, "Programm")
    namen = [z.get("Programm", "") for z in programme]
    for name in FUNDLISTE:
        if namen.count(name) != 1:
            befunde.append(f"programm_nicht_genau_einmal:{name}")
    for z in programme:
        if not all(z.get(s, "").strip() for s in SPALTEN):
            befunde.append(f"zeile_unvollstaendig:{z.get('Programm', '')}")
        elif z["im Image"].startswith("nein") and not (z["Suite im Mess-Container"].startswith("keine") or "prüft dort nichts" in z["Suite im Mess-Container"]):
            befunde.append(f"fehlt_im_image_aber_in_suite:{z['Programm']}")
    for stufe, paket, _ in sorted(echt):
        if stufe == "Endstufe" and not any(f"Zusatzpaket {paket}" in z.get("im Image", "") for z in programme):
            befunde.append(f"zusatzpaket_ohne_programm:{paket}")
    ps = next((z for z in programme if z.get("Programm") == "ps"), {})
    for datei in PS_AUFRUFER:
        if datei not in ps.get("Aufrufer (laut Scan)", ""):
            befunde.append(f"ps_aufrufer_fehlt:{datei}")
    return befunde


class Fundliste(unittest.TestCase):
    def test_s1_fundliste_und_dockerfile_gleich(self):
        """O169r k1: EXTERNE-PROGRAMME.md nennt jedes Programm der Fundliste mit Art, Aufrufer, Suite, Image und Maßnahme, und jedes im Dockerfile installierte
        Zusatzpaket steht dort mit Stufe und Version und umgekehrt. Am alten Stand rot: Die Datei fehlte."""
        dockerfile = DOCKERFILE.read_text(encoding="utf-8")
        md = PROGRAMME_MD.read_text(encoding="utf-8")
        self.assertEqual(fundliste_befunde(dockerfile, md), [])
        self.assertIn(("Endstufe", "procps", "2:4.0.4-9"), dockerfile_pakete(dockerfile))
        self.assertEqual({p for s, p, _ in dockerfile_pakete(dockerfile) if s == "Endstufe"}, {"procps"}, "kein weiteres Paket im Image")
        self.assertEqual([z["Programm"] for z in md_tabelle(md, "Programm") if z["Programm"] not in FUNDLISTE], [], "nur Programme der Fundliste")
        ps = next(z for z in md_tabelle(md, "Programm") if z["Programm"] == "ps")
        self.assertIn("ins Image mit fester Version", ps["Maßnahme"])
        manifest = (REPO / "paket" / "manifest.txt").read_text(encoding="utf-8").splitlines()
        self.assertEqual(manifest.count("plattformen/messcontainer/EXTERNE-PROGRAMME.md"), 1)

    def test_s1_negativ_jede_abweichung_ist_ein_befund(self):
        """O169r k1, Negativfälle: Paket fehlt in der Liste, andere Version, Paket nur in der Liste, Paket nur im Dockerfile, Programm fehlt, Aufrufer von ps
        fehlt, Zusatzpaket ohne Programmzeile, fehlendes Programm in einer Suite."""
        dockerfile = DOCKERFILE.read_text(encoding="utf-8")
        md = PROGRAMME_MD.read_text(encoding="utf-8")
        for teil in (PROCPS_ZEILE, "procps=2:4.0.4-9 \\", "ja, Zusatzpaket procps", "| shellcheck |", "org-plattform-2 (prüft dort nichts)"):
            self.assertTrue(teil in md or teil in dockerfile, teil)
        ohne_zsh = "\n".join(z for z in md.splitlines() if not z.startswith("| zsh |")) + "\n"
        faelle = {
            "procps fehlt in der Liste": (dockerfile, md.replace(PROCPS_ZEILE, ""), "paket_fehlt_in_liste:Endstufe:procps"),
            "andere Version": (dockerfile, md.replace("| procps | 2:4.0.4-9 |", "| procps | 2:4.0.4-8 |"), "version_abweichend:Endstufe:procps"),
            "nur in der Liste": (dockerfile, md + "| curl | 8.14.1-2 | Endstufe | curl |\n", "paket_nicht_im_dockerfile:Endstufe:curl"),
            "nur im Dockerfile": (dockerfile.replace("procps=2:4.0.4-9 \\", "procps=2:4.0.4-9 less=590-2 \\"), md, "paket_fehlt_in_liste:Endstufe:less"),
            "Programm fehlt": (dockerfile, ohne_zsh, "programm_nicht_genau_einmal:zsh"),
            "Aufrufer von ps fehlt": (dockerfile, md.replace("plattformen/launcher.py, plattformen/einspielen.py", "plattformen/einspielen.py", 1),
                                      "ps_aufrufer_fehlt:plattformen/launcher.py"),
            "Zusatzpaket ohne Programmzeile": (dockerfile, md.replace("ja, Zusatzpaket procps", "ja, Basis"), "zusatzpaket_ohne_programm:procps"),
            "fehlt im Image, läuft in einer Suite": (dockerfile, md.replace("org-plattform-2 (prüft dort nichts)", "org-plattform-2"),
                                                     "fehlt_im_image_aber_in_suite:shellcheck"),
        }
        for fall, (docker, text, erwartet) in faelle.items():
            with self.subTest(fall):
                self.assertNotEqual((docker, text), (dockerfile, md))
                self.assertIn(erwartet, fundliste_befunde(docker, text))


if __name__ == "__main__":
    unittest.main()
