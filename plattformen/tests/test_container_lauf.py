"""S-739 (F-213:k2, Entscheidung 088): Mess-Image im Modell und Container-Lauf; angenommen wird nur ein Lauf mit allen festen Eigenschaften.

Der echte Container läuft hier nicht (kein Docker in der Prüfumgebung); `runner` ist die Naht, der Fake schreibt die Meldung wie der Messausführer. Ohne PyYAML ist der
Test rot, nicht übersprungen."""
import contextlib
import importlib.util
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import yaml

from hilfe import PLATTFORMEN_ORDNER  # setzt sys.path auf plattformen/; muss vor container_lauf stehen
import kern

import container_lauf

REPO = PLATTFORMEN_ORDNER.parent
DIGEST = "sha256:" + "ab" * 32
BEFEHL = ["python3", "-m", "unittest", "discover", "-s", "tests"]


def gesperrt(**erreicht):
    """S-795: das Feld `isolation` einer Probe, die nichts erreicht hat (oder mit `erreicht` die genannten Ziele)."""
    zahlen = {"ssh": 0, "laufzeit": 0, "socket": 0, **erreicht}
    return {"probe_sha256": container_lauf.isolationsprobe_sha256(), "ergebnis": "offen" if any(zahlen.values()) else "gesperrt", "erreicht": zahlen,
            "funde": [], "geprueft": {"eintraege": 1, "einhaengungen": 1}}


def modell(digest=DIGEST):
    return {"messimage": {"name": "coase-messimage", "kontext": "colima", "digests": {"arm64": digest}}}


class Fake:
    """Docker-Naht: `run` schreibt meldung.json in das eingehängte Ergebnisverzeichnis, `image inspect` nennt die Image-ID. Die Fragen nach der Architektur
    (S-774, `version` und `{{.Architecture}}`) beantwortet er aus `maschine` und `image_arch` und führt sie getrennt in `fragen`."""

    def __init__(self, image_id=DIGEST, maschine="arm64", image_arch="arm64", **abweichung):
        self.image_id, self.abweichung, self.aufrufe = image_id, abweichung, []
        self.maschine, self.image_arch, self.fragen = maschine, image_arch, []

    def __call__(self, argv, **kw):
        if "version" in argv or "{{.Architecture}}" in argv:
            self.fragen.append(list(argv))
            antwort = self.maschine if "version" in argv else self.image_arch
            return SimpleNamespace(returncode=0 if antwort else 1, stdout=antwort + "\n", stderr="")
        self.aufrufe.append(list(argv))
        if "inspect" in argv:
            return SimpleNamespace(returncode=0, stdout=self.image_id + "\n", stderr="")
        if "kill" in argv:
            return SimpleNamespace(returncode=0, stdout="", stderr="")
        ergebnis = next(a.split(":/ergebnis")[0] for a in argv if a.endswith(":/ergebnis:rw"))
        meldung = {"ausfuehrer_sha256": container_lauf.ausfuehrer_sha256(), "netz": False, "schreibbar_ausserhalb": False, "uebersprungen": 0, "exit": 0,
                   "ausgabe_ende": "OK", "isolation": gesperrt()}
        meldung.update(self.abweichung)
        if meldung.pop("_ohne_isolation", False):
            meldung.pop("isolation")
        if meldung.get("_ohne"):
            meldung = {}
        (Path(ergebnis) / "meldung.json").write_text(json.dumps(meldung), encoding="utf-8")
        return SimpleNamespace(returncode=0, stdout="", stderr="")


class Raum(unittest.TestCase):
    def setUp(self):
        # U12a: Docker-Weg nur unter macos; im Linux-Container sonst `kein_docker_auf_diesem_rechner`
        p = mock.patch.object(kern, "betriebsart", return_value="macos"); p.start(); self.addCleanup(p.stop)
        wurzel = tempfile.TemporaryDirectory()
        self.addCleanup(wurzel.cleanup)
        self.raum = Path(wurzel.name) / "coase-messraum"
        self.quelle = self.raum / "quelle"
        self.quelle.mkdir(parents=True)

    def lauf(self, fake, m=None):
        return container_lauf.ausfuehren(m if m is not None else modell(), self.quelle, BEFEHL, 600, runner=fake, ergebnis_ordner=self.raum)


class ModellEintrag(unittest.TestCase):
    def test_messimage_im_modell(self):
        eintrag = yaml.safe_load((REPO / "model" / "abschnitte" / "messimage.yaml").read_text(encoding="utf-8"))["messimage"]
        self.assertEqual((eintrag["name"], eintrag["kontext"], eintrag["python"]), ("coase-messimage", "colima", "3.14"))
        self.assertTrue((REPO / eintrag["pruefumgebung"]).is_file())
        self.assertTrue((REPO / eintrag["messausfuehrer"]).is_file())
        self.assertNotIn("digest", eintrag, "S-774: nur Pins je Architektur")
        self.assertEqual(sorted(eintrag["digests"]), sorted(container_lauf.ARCHITEKTUREN))
        for architektur, digest in eintrag["digests"].items():
            self.assertTrue(container_lauf.DIGEST.fullmatch(digest), f"{architektur}: sha256:<64 hex>, nie leer und nie ein Tag")
        self.assertNotEqual(eintrag["digests"]["arm64"], eintrag["digests"]["amd64"])

    def test_dockerfile_nimmt_nur_digest_basis_und_gehashte_pakete(self):
        text = (REPO / "plattformen" / "messcontainer" / "Dockerfile").read_text(encoding="utf-8")
        for teil in ("--require-hashes", "--no-deps", "--only-binary=:all:", "messausfuehrer.py", "COPY isolationsprobe.py /opt/isolationsprobe.py"):
            self.assertIn(teil, text)
        basen = [z.split()[1] for z in text.splitlines() if z.startswith("FROM ")]
        self.assertEqual(len(basen), 2)
        self.assertEqual(len(set(basen)), 1, "beide Stufen aus derselben Basis")
        self.assertRegex(basen[0], r"^python:3\.14-slim@sha256:[0-9a-f]{64}$")

    def test_dockerfile_baut_git_aus_festem_quellstand(self):
        """S-788 (U2): git 2.53.0 aus dem Quellarchiv, geprüft gegen eine SHA-256 im Dockerfile, bevor etwas entpackt wird."""
        text = (REPO / "plattformen" / "messcontainer" / "Dockerfile").read_text(encoding="utf-8")
        self.assertRegex(text, r"(?m)^ARG GIT_SHA256=[0-9a-f]{64}$")
        self.assertIn("/git-2.53.0.tar.xz", text)
        self.assertLess(text.index("sha256sum -c -"), text.index("tar -xJf"))
        self.assertIn('"git version 2.53.0"', text)


class Bauen(unittest.TestCase):
    """S-774, Befund AS-410: Mit --platform baut nur BuildKit die verlangte Architektur; ohne --platform bleibt der Aufruf wie bisher."""

    def bau_umgebung(self, *argumente, architektur):
        spec = importlib.util.spec_from_file_location("messimage_bauen", PLATTFORMEN_ORDNER / "messcontainer" / "bauen.py")
        bauen = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(bauen)
        aufrufe = []

        def run(befehl, **mehr):
            aufrufe.append((befehl, mehr))
            return SimpleNamespace(returncode=0, stdout=f"{DIGEST} {architektur}\n")

        with mock.patch.object(bauen.subprocess, "run", run), mock.patch.dict(os.environ), contextlib.redirect_stdout(io.StringIO()):
            os.environ.pop("DOCKER_BUILDKIT", None)  # patch.dict stellt die Umgebung danach wieder her
            text = (PLATTFORMEN_ORDNER / "messcontainer" / "Dockerfile").read_text(encoding="utf-8")
            basis = next(z.split()[1] for z in text.splitlines() if z.startswith("FROM "))
            with contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(bauen.main(["bauen.py", "python:3.14-slim@" + DIGEST, *argumente]), 2, "fremde Basis wird verweigert")
            self.assertEqual(aufrufe, [], "ohne Bau")
            self.assertEqual(bauen.main(["bauen.py", basis, *argumente]), 0)
        return next(mehr.get("env") for befehl, mehr in aufrufe if "build" in befehl)

    def test_mit_platform_baut_buildkit(self):
        self.assertEqual(self.bau_umgebung("--platform", "linux/amd64", architektur="amd64")["DOCKER_BUILDKIT"], "1")

    def test_ohne_platform_unveraendert(self):
        self.assertIsNone(self.bau_umgebung(architektur="arm64"))


class Angenommen(Raum):
    def test_lauf_mit_allen_eigenschaften_wird_angenommen(self):
        fake = Fake()
        ergebnis = self.lauf(fake)
        self.assertEqual((ergebnis["ergebnis"], ergebnis["grund"]), ("gruen", ""))
        argv = fake.aufrufe[0]
        self.assertEqual(argv[:4], ["docker", "--context", "colima", "run"])
        for teil in ("--network", "none", "--read-only", "--rm", "--init"):  # --init: S-788 (U1)
            self.assertIn(teil, argv)
        self.assertIn(f"{self.quelle}:/src:ro", argv)
        self.assertIn(DIGEST, argv)

    def test_roter_lauf_bleibt_rot_nicht_abgewiesen(self):
        ergebnis = self.lauf(Fake(exit=1, ausgabe_ende="FAILED"))
        self.assertEqual((ergebnis["ergebnis"], ergebnis["grund"]), ("rot", "exit 1"))


class Abgewiesen(Raum):
    def abgewiesen(self, fake, grund, m=None):
        ergebnis = self.lauf(fake, m)
        self.assertEqual((ergebnis["ergebnis"], ergebnis["grund"]), ("abgewiesen", grund))

    def test_falscher_digest(self):
        self.abgewiesen(Fake(image_id="sha256:" + "cd" * 32), "digest_abweichend")

    def test_kein_digest_im_modell_oder_nur_ein_tag(self):
        self.abgewiesen(Fake(), "messimage_ohne_digest", modell(""))
        self.abgewiesen(Fake(), "messimage_ohne_digest", modell("coase-messimage:3.14"))

    def test_falsche_skript_pruefsumme(self):
        self.abgewiesen(Fake(ausfuehrer_sha256="0" * 64), "skript_pruefsumme_falsch")

    def test_gemeldetes_netz(self):
        self.abgewiesen(Fake(netz=True), "netz_gemeldet")

    def test_beschreibbares_dateisystem(self):
        self.abgewiesen(Fake(schreibbar_ausserhalb=True), "dateisystem_beschreibbar")

    def test_gruener_lauf_reicht_die_zahl_der_meldung_weiter(self):
        """S-1728: Daraus belegt `messlauf.uebersprungen_belegt` 0 Übersprünge."""
        ergebnis = self.lauf(Fake())
        self.assertEqual((ergebnis["ergebnis"], ergebnis["uebersprungen"]), ("gruen", 0))

    def test_uebersprungene_tests(self):
        self.abgewiesen(Fake(uebersprungen=1), "uebersprungene_tests")

    def test_fehlende_meldung(self):
        self.abgewiesen(Fake(_ohne=True), "meldung_unvollstaendig")


class AufrufPruefen(Raum):
    def argv(self):
        return container_lauf.aufruf(container_lauf.messimage(modell()), self.quelle, self.raum / "e", BEFEHL, 600)

    def test_eigener_aufruf_ist_zulaessig(self):
        container_lauf.aufruf_pruefen(self.argv())

    def test_aufruf_mit_netz_oder_ohne_read_only_wird_abgewiesen(self):
        a = self.argv()
        mit_netz = [("bridge" if t == "none" else t) for t in a]
        ohne_ro = [t for t in a if t != "--read-only"]
        for schlecht in (mit_netz, ohne_ro):
            with self.assertRaises(container_lauf.Abgewiesen):
                container_lauf.aufruf_pruefen(schlecht)

    def test_privileged_socket_home_seccomp_abgewiesen(self):
        a = self.argv()
        for zusatz in (["--privileged"], ["--security-opt", "seccomp=unconfined"], ["-v", "/var/run/docker.sock:/var/run/docker.sock"], ["-v", "/Users/x/.ssh:/h:ro"]):
            with self.assertRaises(container_lauf.Abgewiesen):
                container_lauf.aufruf_pruefen(a[:4] + zusatz + a[4:])

    def test_ordner_ausserhalb_des_messraums_abgewiesen(self):
        with self.assertRaises(container_lauf.Abgewiesen):
            container_lauf.aufruf(container_lauf.messimage(modell()), Path("/Users/x"), self.raum, BEFEHL, 600)


AMD = "sha256:" + "64" * 32


def zwei_pins(**pins):
    return {"messimage": {"name": "coase-messimage", "kontext": "colima", "digests": {"arm64": DIGEST, "amd64": AMD, **pins}}}


class PinJeArchitektur(Raum):
    """S-774 (d): Jede Architektur hat ihren Pin; der Firmen-Mac (arm64) nimmt nur den für arm64. Rechner 1 (amd64): test_fern_lauf."""

    def test_firmen_mac_nimmt_den_pin_arm64(self):
        self.assertEqual(container_lauf.DOCKER_ARCHITEKTUR, "arm64")
        fake = Fake()
        ergebnis = self.lauf(fake, zwei_pins())
        self.assertEqual((ergebnis["ergebnis"], ergebnis["grund"], ergebnis["image_digest"]), ("gruen", "", DIGEST))
        self.assertIn(DIGEST, fake.aufrufe[0])
        self.assertNotIn(AMD, fake.aufrufe[0])

    def test_pin_nach_architektur(self):
        for architektur, digest in (("arm64", DIGEST), ("amd64", AMD)):
            eintrag = container_lauf.messimage(zwei_pins(), architektur)
            self.assertEqual((eintrag["digest"], eintrag["architektur"]), (digest, architektur))


class ArchitekturPasstNicht(Raum):
    """S-774 (c), der Negativtest: Ohne passenden Pin oder mit unpassendem Image startet kein Container, und der Lauf zählt nie als Ergebnis."""

    def abgewiesen(self, grund, fake=None, m=None):
        fake = fake or Fake()
        ergebnis = self.lauf(fake, m or zwei_pins())
        self.assertEqual((ergebnis["ergebnis"], ergebnis["grund"]), ("abgewiesen", grund))
        self.assertEqual(fake.aufrufe, [], "kein Container")
        self.assertIn(grund, container_lauf.ABGEWIESEN)

    def test_kein_pin_fuer_die_architektur_des_rechners(self):
        self.abgewiesen("architektur_ohne_pin", m=zwei_pins(arm64=""))  # der Pin amd64 gilt nicht ersatzweise
        for architektur in ("riscv64", "x86_64", "", None, ["arm64"]):
            with self.assertRaises(container_lauf.Abgewiesen) as fehler:
                container_lauf.messimage(zwei_pins(), architektur)
            self.assertEqual(fehler.exception.grund, "architektur_ohne_pin")

    def test_laufzeit_hat_eine_andere_architektur(self):
        self.abgewiesen("architektur_abweichend", Fake(maschine="amd64"))
        self.abgewiesen("architektur_abweichend", Fake(maschine="riscv64"))

    def test_image_passt_nicht_zur_architektur(self):
        self.abgewiesen("architektur_abweichend", Fake(image_arch="amd64"))

    def test_architektur_nicht_feststellbar(self):
        self.abgewiesen("image_nicht_bereit", Fake(maschine=""))
        self.abgewiesen("image_nicht_bereit", Fake(image_arch=""))


def ausfuehrer_modul():
    import importlib.util
    spec = importlib.util.spec_from_file_location("messausfuehrer", container_lauf.AUSFUEHRER)
    modul = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modul)
    return modul


class AbgewiesenBehaeltDieAusgabe(Raum):
    """S-773 (d): Ein abgewiesener Lauf behält seine Ausgabe und zählt trotzdem nie."""

    AUSGABE = "OK (skipped=2)\nuebersprungen: test_b.K.test_zwei: kein x\nuebersprungen: test_a.K.test_eins: kein y\n"

    def test_uebersprungene_tests_mit_ausgabe_und_namen(self):
        ergebnis = self.lauf(Fake(uebersprungen=2, ausgabe_ende=self.AUSGABE))
        self.assertEqual((ergebnis["ergebnis"], ergebnis["grund"], ergebnis["ausgabe"]), ("abgewiesen", "uebersprungene_tests", self.AUSGABE))
        self.assertEqual(ergebnis["uebersprungene"], ["test_a.K.test_eins", "test_b.K.test_zwei"])

    def test_andere_abweisung_mit_ausgabe_ohne_namen(self):
        ergebnis = self.lauf(Fake(netz=True, ausgabe_ende=self.AUSGABE))
        self.assertEqual((ergebnis["ergebnis"], ergebnis["grund"], ergebnis["ausgabe"]), ("abgewiesen", "netz_gemeldet", self.AUSGABE))
        self.assertNotIn("uebersprungene", ergebnis)


class Sammler(unittest.TestCase):
    """S-773 (b, c): Der Sammler lässt genau die genannten Tests aus; jeder andere Übersprung wird namentlich genannt und weist den Lauf ab."""

    PROBE = ("import unittest\n\n\nclass A(unittest.TestCase):\n    @unittest.skip('genannt')\n    def test_auf_dem_mac(self):\n        pass\n\n"
             "    def test_im_container(self):\n        pass\n")
    ANDERER = "\n\nclass B(unittest.TestCase):\n    @unittest.skip('nicht genannt')\n    def test_anderer(self):\n        pass\n"

    def sammeln(self, quelltext):
        import subprocess
        import sys
        ordner = tempfile.TemporaryDirectory()
        self.addCleanup(ordner.cleanup)
        wurzel = Path(ordner.name)
        (wurzel / "model" / "abschnitte").mkdir(parents=True)
        (wurzel / "tests").mkdir()
        eintrag = {"id": "test_x", "datei": "tests/test_x.py", "behandlung": "bleibt_auf_dem_mac", "tests": ["A.test_auf_dem_mac"]}
        (wurzel / "model" / "abschnitte" / "macos_tests.yaml").write_text(yaml.safe_dump({"macos_tests": [eintrag]}), encoding="utf-8")
        (wurzel / "tests" / "test_x.py").write_text(quelltext, encoding="utf-8")
        befehl = container_lauf.container_befehl([sys.executable, "-m", "unittest", "discover", "-s", "tests", "-t", "tests"])
        return subprocess.run(befehl, cwd=wurzel, capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=60)

    UMGEBUNG = ("import os, tempfile, unittest\n\nBEIM_IMPORT = (os.environ['HOME'], os.environ['TMPDIR'], tempfile.gettempdir())\n\n\n"
                "class A(unittest.TestCase):\n    def test_auf_dem_mac(self):\n        pass\n\n"
                "    def test_eigene_ordner(self):\n"
                "        heim, tmp, gemerkt = BEIM_IMPORT\n"
                "        self.assertNotEqual(heim, '/tmp')\n"
                "        self.assertNotEqual(tmp, '/tmp')\n"
                "        self.assertNotEqual(heim, tmp)\n"
                "        self.assertEqual(gemerkt, tmp)\n"
                "        self.assertEqual((os.listdir(heim), os.listdir(tmp)), ([], []))\n"
                "        self.assertEqual(os.path.expanduser('~'), heim)\n")

    def test_s1347_serieller_lauf_hat_eigenes_home_und_tmpdir(self):
        """S-1347 (a): schon beim Import einer Testdatei ein eigenes, leeres HOME und TMPDIR; HOME ist nicht /tmp."""
        with mock.patch.dict(os.environ, {"HOME": "/tmp", "TMPDIR": "/tmp"}):
            fertig = self.sammeln(self.UMGEBUNG)
        self.assertEqual(fertig.returncode, 0, fertig.stderr)
        self.assertIn("Ran 1 test", fertig.stderr)

    def test_genannter_test_laeuft_nicht_der_rest_der_datei_schon(self):
        fertig = self.sammeln(self.PROBE)
        self.assertEqual(fertig.returncode, 0, fertig.stderr)
        self.assertIn("Ran 1 test", fertig.stderr)
        self.assertEqual(ausfuehrer_modul().uebersprungen(fertig.stdout + fertig.stderr), 0)

    def test_jeder_andere_uebersprung_weist_den_lauf_ab(self):
        fertig = self.sammeln(self.PROBE + self.ANDERER)
        ausgabe = fertig.stdout + fertig.stderr
        zahl = ausfuehrer_modul().uebersprungen(ausgabe)
        self.assertEqual(zahl, 1, ausgabe)
        self.assertEqual(container_lauf.uebersprungene(ausgabe), ["test_x.B.test_anderer"])
        meldung = {"ausfuehrer_sha256": container_lauf.ausfuehrer_sha256(), "netz": False, "schreibbar_ausserhalb": False, "uebersprungen": zahl, "exit": 0,
                   "isolation": gesperrt()}
        self.assertEqual(container_lauf.meldung_pruefen(meldung, {"digest": DIGEST}, DIGEST), "uebersprungene_tests")


class Ausfuehrer(unittest.TestCase):
    def test_uebersprungen_zaehlt_unittest_und_pytest(self):
        modul = ausfuehrer_modul()
        self.assertEqual(modul.uebersprungen("Ran 3 tests\n\nOK (skipped=2)"), 2)
        self.assertEqual(modul.uebersprungen("== 5 passed, 1 skipped in 1s =="), 1)
        self.assertEqual(modul.uebersprungen("Ran 3 tests\n\nOK"), 0)


def netzprobe_modul():
    import importlib.util
    spec = importlib.util.spec_from_file_location("netzprobe", PLATTFORMEN_ORDNER / "messcontainer" / "netzprobe.py")
    modul = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modul)
    return modul


class ContainerNetz(Raum):
    """S-739 k1: der benannte Container-Netz-Testfall. Hier mit Docker-Naht und Verbindungs-Naht; der echte Lauf im Mess-Image ist ein Probelauf (Außenschritt)."""

    def test_container_netz_probe_laeuft_mit_dem_aufruf_aus_container_lauf(self):
        fake = Fake()
        ergebnis = container_lauf.netzprobe(modell(), self.quelle, runner=fake, ergebnis_ordner=self.raum)
        self.assertEqual((ergebnis["ergebnis"], ergebnis["grund"]), ("gruen", ""))
        argv = fake.aufrufe[0]
        erwartet = container_lauf.aufruf(container_lauf.messimage(modell()), self.quelle, argv[argv.index("-v") + 3].split(":/ergebnis")[0],
                                         container_lauf.NETZPROBE, container_lauf.NETZPROBE_ZEITLIMIT_S)
        self.assertEqual(argv, erwartet)
        self.assertEqual(json.loads(argv[-2]), ["python3", "plattformen/messcontainer/netzprobe.py"])
        self.assertTrue((PLATTFORMEN_ORDNER / "messcontainer" / "netzprobe.py").is_file())

    def test_container_netz_probe_mit_netz_schreibbar_oder_uebersprungen_abgewiesen(self):
        for abweichung, grund in (({"netz": True}, "netz_gemeldet"), ({"schreibbar_ausserhalb": True}, "dateisystem_beschreibbar"),
                                  ({"uebersprungen": 1}, "uebersprungene_tests")):
            ergebnis = container_lauf.netzprobe(modell(), self.quelle, runner=Fake(**abweichung), ergebnis_ordner=self.raum)
            self.assertEqual((ergebnis["ergebnis"], ergebnis["grund"]), ("abgewiesen", grund))

    def test_container_netz_probe_rot_wenn_eine_verbindung_gelingt(self):
        ergebnis = container_lauf.netzprobe(modell(), self.quelle, runner=Fake(exit=1), ergebnis_ordner=self.raum)
        self.assertEqual((ergebnis["ergebnis"], ergebnis["grund"]), ("rot", "exit 1"))


class Netzprobe(unittest.TestCase):
    """S-739 k1: die Probe selbst; Verbindung nach außen und zum Host müssen scheitern, eine Abweisung durch die Gegenseite zählt als erreicht."""

    def setUp(self):
        self.modul = netzprobe_modul()
        routen = tempfile.NamedTemporaryFile("w", delete=False, suffix=".route")
        routen.write("Iface\tDestination\tGateway\tFlags\n")
        routen.close()
        self.addCleanup(Path(routen.name).unlink)
        self.routen = routen.name

    def laufen(self, verbinden, aufloeser=lambda name: []):
        import io
        aus = io.StringIO()
        code = self.modul.probe(verbinden=verbinden, aufloeser=aufloeser, routen=self.routen, aus=aus)
        zeilen = [json.loads(z) for z in aus.getvalue().splitlines()]
        return code, zeilen

    def test_netzprobe_alles_gescheitert_ist_gesperrt(self):
        def unerreichbar(adresse, port):
            raise OSError(101, "Network is unreachable")
        code, zeilen = self.laufen(unerreichbar)
        self.assertEqual(code, 0)
        self.assertEqual(zeilen[-1]["netzprobe"], "gesperrt")
        self.assertGreater(zeilen[-1]["versucht"]["aussen"], 0)
        self.assertGreater(zeilen[-1]["versucht"]["host"], 0)
        self.assertNotIn("skipped", json.dumps(zeilen))

    def test_netzprobe_verbindung_nach_aussen_gelingt_ist_rot(self):
        def nur_aussen(adresse, port):
            if adresse != "1.1.1.1":
                raise OSError(101, "Network is unreachable")
        code, zeilen = self.laufen(nur_aussen)
        self.assertEqual((code, zeilen[-1]["netzprobe"], zeilen[-1]["erreicht"]["aussen"]), (1, "offen", 1))

    def test_netzprobe_host_weist_ab_zaehlt_als_erreicht(self):
        def host_weist_ab(adresse, port):
            if adresse == "192.0.2.4":
                raise ConnectionRefusedError(111, "Connection refused")
            raise OSError(101, "Network is unreachable")
        code, zeilen = self.laufen(host_weist_ab)
        self.assertEqual((code, zeilen[-1]["erreicht"]["host"]), (1, len(self.modul.HOST_PORTS)))

    def test_netzprobe_nimmt_aufgeloeste_hostnamen_und_gateway_dazu(self):
        Path(self.routen).write_text("Iface\tDestination\tGateway\tFlags\neth0\t00000000\t0105A8C0\t0003\n", encoding="ascii")
        ziele = self.modul.ziele(aufloeser=lambda name: ["192.0.2.7"] if name == "host.lima.internal" else [], routen=self.routen)
        adressen = {a for art, a, p in ziele if art == "host"}
        self.assertIn("192.0.2.7", adressen)
        self.assertIn("192.0.2.5", adressen)


def isolationsprobe_modul():
    spec = importlib.util.spec_from_file_location("isolationsprobe", container_lauf.ISOLATIONSPROBE)
    modul = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modul)
    return modul


MOUNTINFO_NORMAL = ("1 0 0:1 / / ro,relatime - overlay overlay ro\n"
                    "2 1 0:2 [entfernt]/coase-messraum/coase-quelle-x/baum /src ro,relatime - virtiofs m ro\n"
                    "3 1 0:3 / /tmp rw,nosuid - tmpfs tmpfs rw\n")


class Isolationsprobe(unittest.TestCase):
    """S-795 k1 (a, c): die feste Isolationsprobe des Messausführers. Gesperrt nur, wenn weder ~/.ssh noch laufzeit/ noch ein Socket der Laufzeit zu sehen
    ist, im Dateisystem, in den Einhängungen und in der Umgebung. Der echte Lauf im Mess-Image ist ein Container-Lauf (Außenschritt)."""

    def setUp(self):
        self.modul = isolationsprobe_modul()
        ordner = tempfile.TemporaryDirectory()
        self.addCleanup(ordner.cleanup)
        self.wurzel = Path(ordner.name) / "wurzel"
        (self.wurzel / "src" / "plattformen").mkdir(parents=True)
        (self.wurzel / "src" / "plattformen" / "x.py").write_text("x = 1\n", encoding="utf-8")
        (self.wurzel / "proc").mkdir()
        self.mountinfo = Path(ordner.name) / "mountinfo"
        self.mountinfo.write_text(MOUNTINFO_NORMAL, encoding="utf-8")

    def probe(self, umgebung=None, mountinfo=None):
        return self.modul.probe(wurzel=str(self.wurzel), mountinfo=str(mountinfo or self.mountinfo), umgebung=umgebung or {},
                                ausgelassen=(str(self.wurzel / "proc"),))

    def test_isolationsprobe_gesperrt(self):
        ergebnis = self.probe()
        self.assertEqual((ergebnis["ergebnis"], ergebnis["erreicht"]), ("gesperrt", {"ssh": 0, "laufzeit": 0, "socket": 0}))
        self.assertEqual(ergebnis["probe_sha256"], container_lauf.isolationsprobe_sha256())
        self.assertGreater(ergebnis["geprueft"]["eintraege"], 0)
        self.assertIsNone(container_lauf.isolation_pruefen(ergebnis))

    def test_isolationsprobe_ssh_erreicht(self):
        (self.wurzel / "Users" / "gruender" / ".ssh").mkdir(parents=True)
        ergebnis = self.probe()
        self.assertEqual((ergebnis["ergebnis"], ergebnis["erreicht"]["ssh"]), ("offen", 1))
        self.assertEqual(container_lauf.isolation_pruefen(ergebnis), "isolation_offen")

    def test_isolationsprobe_laufzeit_erreicht(self):
        (self.wurzel / "mnt" / "firma" / "laufzeit").mkdir(parents=True)
        ergebnis = self.probe()
        self.assertEqual((ergebnis["ergebnis"], ergebnis["erreicht"]["laufzeit"]), ("offen", 1))
        self.assertEqual(container_lauf.isolation_pruefen(ergebnis), "isolation_offen")

    def test_isolationsprobe_socket_erreicht(self):
        (self.wurzel / "var" / "run").mkdir(parents=True)
        (self.wurzel / "var" / "run" / "docker.sock").write_text("", encoding="utf-8")
        ergebnis = self.probe()
        self.assertEqual((ergebnis["ergebnis"], ergebnis["erreicht"]["socket"]), ("offen", 1))
        self.assertEqual(container_lauf.isolation_pruefen(ergebnis), "isolation_offen")

    def test_isolationsprobe_laufzeit_in_der_umgebung_erreicht(self):
        ergebnis = self.probe(umgebung={"DOCKER_HOST": "unix:///var/run/docker.sock"})
        self.assertEqual((ergebnis["ergebnis"], ergebnis["erreicht"]["socket"]), ("offen", 1))

    def test_isolationsprobe_einhaengungen_erreicht(self):
        """Eine Einhängung von ~/.ssh, laufzeit/ oder einem Socket zählt, auch wenn der Ordner im Container nicht lesbar wäre."""
        for zeile, ziel in (("4 1 0:4 [entfernt]/.ssh /h ro - virtiofs m ro\n", "ssh"), ("4 1 0:4 [entfernt]/firma/laufzeit /l ro - virtiofs m ro\n", "laufzeit"),
                            ("4 1 0:4 /run/docker.sock /var/run/docker.sock rw - tmpfs t rw\n", "socket")):
            with self.subTest(ziel=ziel):
                self.mountinfo.write_text(MOUNTINFO_NORMAL + zeile, encoding="utf-8")
                ergebnis = self.probe()
                self.assertEqual(ergebnis["ergebnis"], "offen")
                self.assertGreaterEqual(ergebnis["erreicht"][ziel], 1)
                self.assertEqual(container_lauf.isolation_pruefen(ergebnis), "isolation_offen")

    def test_isolationsprobe_ohne_mountinfo_unvollstaendig(self):
        ergebnis = self.probe(mountinfo=self.wurzel / "fehlt")
        self.assertEqual(ergebnis["ergebnis"], "unvollstaendig")
        self.assertEqual(container_lauf.isolation_pruefen(ergebnis), "isolation_fehlt")

    def test_isolationsprobe_laesst_nur_proc_und_sys_aus(self):
        (self.wurzel / "proc" / "1" / ".ssh").mkdir(parents=True)
        self.assertEqual(self.probe()["ergebnis"], "gesperrt")
        self.assertEqual(self.modul.AUSGELASSEN, ("/proc", "/sys"))

    def test_ausfuehrer_meldet_fehlende_probe_als_fehler(self):
        with mock.patch.dict("sys.modules", {"isolationsprobe": None}):
            meldung = ausfuehrer_modul().isolation()
        self.assertEqual(meldung["ergebnis"], "fehler")
        self.assertEqual(container_lauf.isolation_pruefen(meldung), "isolation_fehlt")

    def test_ausfuehrer_fuehrt_die_probe_in_jedem_lauf_vor_dem_befehl_aus(self):
        text = container_lauf.AUSFUEHRER.read_text(encoding="utf-8")
        self.assertIn('"isolation": isolation()', text)
        self.assertLess(text.index('"isolation": isolation()'), text.index("subprocess.run(befehl"))


class IsolationAbgewiesen(Raum):
    """S-795 k1 (b, c): meldung_pruefen weist einen Lauf ab, dessen Probe etwas erreicht hat oder fehlt; abgewiesen zählt nie als Ergebnis."""

    def abgewiesen(self, fake, grund):
        ergebnis = self.lauf(fake)
        self.assertEqual((ergebnis["ergebnis"], ergebnis["grund"]), ("abgewiesen", grund))
        self.assertIn(grund, container_lauf.ABGEWIESEN)

    def test_isolation_gesperrt_wird_angenommen(self):
        ergebnis = self.lauf(Fake(isolation=gesperrt()))
        self.assertEqual((ergebnis["ergebnis"], ergebnis["grund"]), ("gruen", ""))

    def test_isolation_je_ziel_erreicht_abgewiesen(self):
        for ziel in container_lauf.ISOLATION_ZIELE:
            with self.subTest(ziel=ziel):
                self.abgewiesen(Fake(isolation=gesperrt(**{ziel: 1})), "isolation_offen")

    def test_isolation_offen_ohne_zahl_abgewiesen(self):
        self.abgewiesen(Fake(isolation={**gesperrt(), "ergebnis": "offen"}), "isolation_offen")

    def test_isolation_probe_fehlt_abgewiesen(self):
        self.abgewiesen(Fake(_ohne_isolation=True), "isolation_fehlt")
        for kaputt in (None, "gesperrt", {"ergebnis": "fehler", "fehler": "ImportError"}, {**gesperrt(), "ergebnis": "unvollstaendig"},
                       {**gesperrt(), "erreicht": {"ssh": 0, "laufzeit": 0}}, {**gesperrt(), "erreicht": {"ssh": 0, "laufzeit": 0, "socket": False}}):
            with self.subTest(isolation=kaputt):
                self.abgewiesen(Fake(isolation=kaputt), "isolation_fehlt")

    def test_isolation_fremde_probe_abgewiesen(self):
        self.abgewiesen(Fake(isolation={**gesperrt(), "probe_sha256": "0" * 64}), "skript_pruefsumme_falsch")


class EinhaengungLaufzeit(Raum):
    """S-795 k2: Die Host-Prüfung des Aufrufs weist jede Einhängung von laufzeit/ der Firma oder eines Pfads darunter ab, auch nur lesbar, in jeder Form;
    die erlaubten Einhängungen /src:ro und /ergebnis:rw bleiben angenommen."""

    def argv(self):
        return container_lauf.aufruf(container_lauf.messimage(modell()), self.quelle, self.raum / "e", BEFEHL, 600)

    def abgewiesen(self, argv):
        with self.assertRaises(container_lauf.Abgewiesen) as fehler:
            container_lauf.aufruf_pruefen(argv)
        self.assertEqual(fehler.exception.grund, "aufruf_unzulaessig")

    def test_erlaubte_einhaengungen_src_ro_und_ergebnis_rw_angenommen(self):
        argv = self.argv()
        container_lauf.aufruf_pruefen(argv)
        einhaengungen = [argv[i + 1] for i, t in enumerate(argv) if t == "-v"]
        self.assertEqual(einhaengungen, [f"{self.quelle}:/src:ro", f"{self.raum / 'e'}:/ergebnis:rw"])

    def test_laufzeit_eingehaengt_abgewiesen_auch_nur_lesbar(self):
        a = self.argv()
        i = a.index("-v")
        for quelle in ("/Users/x/firma/laufzeit", "/Users/x/firma/laufzeit/backlog", "laufzeit", "laufzeit/backlog", f"{self.raum}/../laufzeit"):
            with self.subTest(quelle=quelle):
                self.abgewiesen([*a[:i + 1], f"{quelle}:/src:ro", *a[i + 2:]])
        self.abgewiesen([*a[:i], "-v", "/Users/x/firma/laufzeit:/l:ro", *a[i:]])

    def test_laufzeit_ueber_andere_einhaengeformen_abgewiesen(self):
        a = self.argv()
        i = a.index("-v")
        for zusatz in (["--mount", "type=bind,source=/Users/x/firma/laufzeit,target=/l,readonly"], ["--mount=type=bind,source=laufzeit,target=/l"],
                       ["--volume", "laufzeit:/l:ro"], ["-v=laufzeit:/l:ro"], ["--volumes-from", "anderer"]):
            with self.subTest(zusatz=zusatz):
                self.abgewiesen([*a[:i], *zusatz, *a[i:]])

    def test_laufzeit_ueber_verweis_im_messraum_abgewiesen(self):
        ziel = self.raum.parent / "firma" / "laufzeit"
        ziel.mkdir(parents=True)
        verweis = self.raum / "quelle-verweis"
        verweis.symlink_to(ziel, target_is_directory=True)
        a = self.argv()
        i = a.index("-v")
        self.abgewiesen([*a[:i + 1], f"{verweis}:/src:ro", *a[i + 2:]])

    def test_quelle_doppelt_oder_ergebnis_fehlt_abgewiesen(self):
        a = self.argv()
        i = a.index("-v")
        ohne_ergebnis = a[:i + 2] + a[i + 4:]
        self.abgewiesen(ohne_ergebnis)
        self.abgewiesen([*a[:i], "-v", f"{self.quelle}:/src:ro", *a[i:]])

    def test_laufzeit_ueber_angehaengtes_v_abgewiesen(self):
        """FR-302: `-v<quelle>:<ziel>` in einem Token, wörtlich und über einen Verweis auf laufzeit/."""
        ziel = self.raum.parent / "firma" / "laufzeit"
        ziel.mkdir(parents=True)
        verweis = self.raum.parent / "verweis"
        verweis.symlink_to(ziel, target_is_directory=True)
        a = self.argv()
        i = a.index("-v")
        for zusatz in ("-v/Users/x/firma/laufzeit:/l:ro", f"-v{verweis}:/l:ro"):
            with self.subTest(zusatz=zusatz):
                self.abgewiesen([*a[:i], zusatz, *a[i:]])

    def test_laufzeit_ueber_zusammengezogene_kurzoption_abgewiesen(self):
        """FR-302: kombinierte Kurzoptionen wie `-tv <quelle>:<ziel>`, wörtlich und über einen Verweis."""
        ziel = self.raum.parent / "firma" / "laufzeit"
        ziel.mkdir(parents=True)
        verweis = self.raum.parent / "verweis"
        verweis.symlink_to(ziel, target_is_directory=True)
        a = self.argv()
        i = a.index("-v")
        for zusatz in (["-tv", f"{verweis}:/l:ro"], ["-tv", "/Users/x/firma/laufzeit:/l:ro"], ["-itv", f"{verweis}:/l"]):
            with self.subTest(zusatz=zusatz):
                self.abgewiesen([*a[:i], *zusatz, *a[i:]])

    def test_option_ausserhalb_der_erlaubtliste_abgewiesen(self):
        """FR-302: Erlaubtliste: jede Option, die `aufruf()` nicht setzt, und ein anderer Wert einer festen Option werden abgewiesen."""
        a = self.argv()
        i = a.index("-v")
        for zusatz in (["-t"], ["--env", "X=1"], ["--tmpfs=/tmp"], ["--workdir=/src"], ["--entrypoint", "/bin/sh"]):
            with self.subTest(zusatz=zusatz):
                self.abgewiesen([*a[:i], *zusatz, *a[i:]])
        j = a.index("--user")
        self.abgewiesen([*a[:j + 1], "0:0", *a[j + 2:]])
        self.abgewiesen([a[0], "--context", "default", *a[3:]])

    def test_laufzeit_in_grosser_schreibweise_abgewiesen(self):
        """FR-308 B1: macOS löst LAUFZEIT auf laufzeit/ auf; die Prüfung vergleicht ohne Rücksicht auf die Schreibweise, auch im Messraum und über einen Verweis."""
        ziel = self.raum.parent / "firma" / "laufzeit"
        ziel.mkdir(parents=True)
        verweis = self.raum / "Verweis"
        verweis.symlink_to(self.raum.parent / "firma" / "LAUFZEIT", target_is_directory=True)
        a = self.argv()
        i = a.index("-v")
        for quelle in ("/Users/x/firma/LAUFZEIT", "/Users/x/.SSH", "/var/run/Docker.Sock", f"{self.raum}/LAUFZEIT", f"{self.raum}/Laufzeit/backlog",
                       f"{self.raum}/.Ssh", f"{self.raum}/x.SOCK", str(verweis)):
            with self.subTest(quelle=quelle):
                self.abgewiesen([*a[:i + 1], f"{quelle}:/src:ro", *a[i + 2:]])

    def test_elternordner_von_laufzeit_als_quelle_abgewiesen(self):
        """FR-308 B2: Jede Quelle liegt wörtlich, normalisiert und aufgelöst unter coase-messraum; die Firma, das Home oder ein Verweis darauf fallen ab."""
        firma = self.raum.parent / "firma"
        (firma / "laufzeit").mkdir(parents=True)
        verweis = self.raum / "firma-verweis"
        verweis.symlink_to(firma, target_is_directory=True)
        a = self.argv()
        i = a.index("-v")
        for quelle in (str(firma), "/Users/x", "/", f"{self.raum}/..", f"{self.raum}/../firma", str(verweis)):
            with self.subTest(quelle=quelle):
                self.abgewiesen([*a[:i + 1], f"{quelle}:/src:ro", *a[i + 2:]])
        j = a.index("-v", i + 1)
        self.abgewiesen([*a[:j + 1], f"{firma}:/ergebnis:rw", *a[j + 2:]])


class U12aKeinDocker(unittest.TestCase):
    """U12a (Entscheidung Gruender 08.12., Frage 4: kein Docker auf Main): Unter linux, wsl und unbekannter Betriebsart startet `container_lauf` keinen Prozess;
    `messen`, `ausfuehren` und `netzprobe` liefern `abgewiesen`/`kein_docker_auf_diesem_rechner`. Unter macos bleibt alles, wie es war."""

    ERWARTET = {"ergebnis": "abgewiesen", "grund": "kein_docker_auf_diesem_rechner", "ausgabe": ""}

    def setUp(self):
        wurzel = tempfile.TemporaryDirectory()
        self.addCleanup(wurzel.cleanup)
        self.wurzel = Path(wurzel.name)

    def betriebsart(self, **kw):
        return mock.patch.object(kern, "betriebsart", **kw)

    def aufzeichner(self, liste, name, antwort=None):
        def aufzeichnen(*args, **kw):
            liste.append((name, args, kw))
            return antwort
        return aufzeichnen

    def messen(self, fake, raum, gerufen, abbruch=lambda: None):
        @contextlib.contextmanager
        def belegen(n):
            gerufen.append(("belegen", (n,), {}))
            yield 0.0

        def exportieren(ziel):
            gerufen.append(("exportieren", (ziel,), {}))
            ziel.mkdir(parents=True)

        return container_lauf.messen(modell(), "c" * 40, BEFEHL, 600, exportieren, belegen, beginn=self.aufzeichner(gerufen, "beginn"), runner=fake,
                                     raum=raum, abbruch=abbruch, popen=self.aufzeichner(gerufen, "popen"))

    def test_u12a_messen_ohne_docker_unter_linux_und_wsl(self):
        for art in ("linux", "wsl"):
            with self.subTest(betriebsart=art), self.betriebsart(return_value=art):
                fake, gerufen = Fake(), []
                raum = self.wurzel / art / "coase-messraum"
                ergebnis = self.messen(fake, raum, gerufen)
                self.assertEqual(ergebnis, self.ERWARTET)
                self.assertNotIn("rueckmeldung", ergebnis)
                self.assertEqual((fake.aufrufe, fake.fragen), ([], []))
                self.assertEqual(gerufen, [], "kein Export, kein Kern-Budget, kein Beginn, kein Popen")
                self.assertFalse(raum.exists(), "kein Messraum angelegt")

    def test_u12a_ausfuehren_und_netzprobe_ohne_docker(self):
        ordner = self.wurzel / "ergebnis"
        ordner.mkdir()
        quelle = self.wurzel / "quelle"
        with self.betriebsart(return_value="wsl"):
            for mit_abbruch in (False, True):
                with self.subTest(abbruch=mit_abbruch):
                    fake, gerufen = Fake(), []
                    kw = {"abbruch": lambda: None, "popen": self.aufzeichner(gerufen, "popen"), "takt": 0} if mit_abbruch else {}
                    ergebnis = container_lauf.ausfuehren(modell(), quelle, BEFEHL, 600, runner=fake, ergebnis_ordner=ordner, **kw)
                    self.assertEqual(ergebnis, self.ERWARTET)
                    self.assertEqual((fake.aufrufe, fake.fragen, gerufen), ([], [], []))
                    self.assertEqual(list(ordner.iterdir()), [])
            fake = Fake()
            ergebnis = container_lauf.netzprobe(modell(), quelle, runner=fake, ergebnis_ordner=ordner)
            self.assertEqual(ergebnis, self.ERWARTET)
            self.assertEqual((fake.aufrufe, fake.fragen), ([], []))
            self.assertEqual(list(ordner.iterdir()), [])

    def test_u12a_unbekannte_betriebsart_kein_docker(self):
        with self.betriebsart(side_effect=kern.Verweigert("betriebsart_unbekannt", plattform="win32")):
            self.assertIs(container_lauf.docker_auf_diesem_rechner(), False)
            fake, gerufen = Fake(), []
            self.assertEqual(self.messen(fake, self.wurzel / "coase-messraum", gerufen), self.ERWARTET)
            self.assertEqual(container_lauf.ausfuehren(modell(), self.wurzel / "q", BEFEHL, 600, runner=fake, ergebnis_ordner=self.wurzel), self.ERWARTET)
            self.assertEqual((fake.aufrufe, fake.fragen, gerufen), ([], [], []))

    def test_u12a_docker_nur_unter_macos(self):
        for art, erwartet in (("macos", True), ("linux", False), ("wsl", False)):
            with self.subTest(betriebsart=art), self.betriebsart(return_value=art):
                self.assertIs(container_lauf.docker_auf_diesem_rechner(), erwartet)
        with self.betriebsart(return_value="macos") as betriebsart:
            erster = container_lauf.docker_auf_diesem_rechner()
            betriebsart.return_value = "linux"
            zweiter = container_lauf.docker_auf_diesem_rechner()
        self.assertEqual((erster, zweiter), (True, False), "bei jedem Aufruf neu gelesen, ohne Cache")

    def test_u12a_macos_unveraendert(self):
        raum = self.wurzel / "coase-messraum"
        quelle = raum / "quelle"
        quelle.mkdir(parents=True)
        # S-807: ohne Firmenordner gibt es keinen Rechner (fail-closed); hier zählt der Mac-Weg, nicht die Konfiguration
        with self.betriebsart(return_value="macos"), mock.patch.object(container_lauf, "rechner_aus_konfiguration", return_value="firmen-mac"):
            fake = Fake()
            ergebnis = container_lauf.ausfuehren(modell(), quelle, BEFEHL, 600, runner=fake, ergebnis_ordner=raum)
            self.assertEqual((ergebnis["ergebnis"], ergebnis["grund"]), ("gruen", ""))
            self.assertEqual(fake.aufrufe[0][:4], ["docker", "--context", "colima", "run"])
            self.assertNotEqual(fake.fragen, [], "die Architekturfragen laufen wie bisher")
            gerufen = []
            gemessen = self.messen(Fake(), self.wurzel / "messen" / "coase-messraum", gerufen, abbruch=None)
        self.assertEqual((gemessen["ergebnis"], gemessen["rueckmeldung"]["rechner"]), ("gruen", "firmen-mac"))
        self.assertEqual([g[0] for g in gerufen], ["exportieren", "belegen", "beginn"], "der Mac-Weg wie bisher, ohne Popen")

    def test_u12a_grund_ohne_ergebnis(self):
        import messlauf  # spät: braucht die Umgebung der Plattform erst hier
        self.assertEqual(container_lauf.KEIN_DOCKER, "kein_docker_auf_diesem_rechner")
        self.assertIn(container_lauf.KEIN_DOCKER, container_lauf.ABGEWIESEN)
        self.assertEqual(container_lauf.ABGEWIESEN[-1], container_lauf.KEIN_DOCKER)
        self.assertIn(container_lauf.KEIN_DOCKER, messlauf.OHNE_ERGEBNIS)
        self.assertNotIn(container_lauf.KEIN_DOCKER, container_lauf.ABGEWIESEN_RUECKMELDUNG)

    def test_u12a_pins_tragen_unter_linux(self):
        """k7: bildet den Linux-Container auf dem Mac nach. Die Klassen, die den Docker-Weg ohne Ersatz von `messen`/`ausfuehren` prüfen, bleiben grün, weil
        ihr `setUp` die Betriebsart auf macos setzt. Geladen werden Klassen, keine Module, damit dieser Test sich nicht selbst lädt."""
        import test_container_parallel
        import test_messlauf_herkunft
        klassen = [Angenommen, Abgewiesen, AufrufPruefen, PinJeArchitektur, ArchitekturPasstNicht, AbgewiesenBehaeltDieAusgabe, ContainerNetz,
                   test_container_parallel.Meldung, test_messlauf_herkunft.ContainerMessen, test_messlauf_herkunft.ContainerAbbruch]
        lader = unittest.TestLoader()
        suite = unittest.TestSuite(lader.loadTestsFromTestCase(k) for k in klassen)
        ausgabe = io.StringIO()
        with self.betriebsart(return_value="linux"):
            ergebnis = unittest.TextTestRunner(stream=ausgabe).run(suite)
        self.assertGreater(ergebnis.testsRun, 0)
        self.assertTrue(ergebnis.wasSuccessful(), ausgabe.getvalue())


if __name__ == "__main__":
    unittest.main()
