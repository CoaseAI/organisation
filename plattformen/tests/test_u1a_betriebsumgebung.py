"""U1a (Umzug WSL, Gutachten v2 Abschnitt 4, Story U1, Teil a): Plattformweiche `kern.betriebsart()` und Umgebungsprüfung `./firma umgebung pruefen`.

Jede Linux- und WSL-Aussage läuft über Attrappen (`betriebsumgebung.Rechner` mit Dateien unter tempfile, `which` und `lauf` zeichnen ihre Aufrufe auf).
Die Tests laufen auf dem Mac und im Linux-Container gleich; keiner wird übersprungen. Keine Sperre im Takt (U1b)."""
import contextlib
import importlib.util
import io
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from hilfe import FirmaTest, dateistand  # setzt sys.path auf plattformen/

import aufrufe
import betriebsumgebung
import cli
import kern
import prueflauf
import pruefumgebung

PLATTFORMEN = Path(__file__).resolve().parent.parent
WSL_KERNEL = "5.15.167.4-microsoft-standard-WSL2\n"
LINUX_KERNEL = "6.8.0-49-generic\n"
WURZEL = "22 1 8:32 / / rw,relatime - ext4 /dev/sdc rw"
WSL_CONF = "[automount]\nenabled = false\n\n[interop]\nenabled = false\nappendWindowsPath = false\n"
GEHEIM = "MARKE-u1a-geheim"
CONF_MARKE = "MARKE-u1a-conf"
PYTHON = "/usr/local/bin/python3"


def zeile(nummer, punkt, typ):
    """Eine Zeile von /proc/self/mountinfo; ein Leerzeichen im Einhängepunkt steht wie im Kernel als \\040."""
    return f"{nummer} 22 0:{nummer} / {punkt.replace(' ', chr(92) + '040')} rw,relatime - {typ} quelle{nummer} rw"


class Attrappe:
    """Ein nachgestellter Linux-Rechner unter tempfile. Grün wie in der Story (`gruen_wsl`); `kernel=LINUX_KERNEL` ergibt `gruen_linux`."""

    def __init__(self, test, kernel=WSL_KERNEL):
        temp = tempfile.TemporaryDirectory()
        test.addCleanup(temp.cleanup)
        self.ordner = Path(temp.name).resolve()
        self.home = self.ordner / "home"
        self.home.mkdir()
        self.coase = self.ordner / "firma"
        (self.coase / "laufzeit").mkdir(parents=True)
        (self.coase / "geruest").mkdir()
        self.osrelease = self.ordner / "osrelease"
        self.osrelease.write_text(kernel, encoding="utf-8")
        self.comm = self.ordner / "comm"
        self.comm.write_text("systemd\n", encoding="utf-8")
        self.mountinfo = self.ordner / "mountinfo"
        self.wurzel_typ = "ext4"
        self.weitere = []
        self.mounts_schreiben()
        self.binfmt = self.ordner / "binfmt_misc"
        self.binfmt.mkdir()
        (self.binfmt / "status").write_text("enabled\n", encoding="utf-8")
        (self.binfmt / "register").write_text("", encoding="utf-8")
        self.wsl_conf = self.ordner / "wsl.conf"
        self.wsl_conf.write_text(WSL_CONF, encoding="utf-8")
        self.sockets = (self.ordner / "var-run-docker.sock", self.ordner / "run-docker.sock")
        self.umgebung = {"HOME": str(self.home), "COASE_HOME": str(self.coase), "PATH": "/usr/bin:/bin"}
        self.programme = {"bwrap": "/usr/bin/bwrap", "python3": PYTHON}
        self.antwort = (0, "3.14\nvenv ok\n")
        self.realpath = os.path.realpath
        self.which_aufrufe, self.lauf_aufrufe = [], []

    def mounts_schreiben(self):
        zeilen = [WURZEL.replace(" ext4 ", f" {self.wurzel_typ} ")] + [zeile(30 + i, p, t) for i, (p, t) in enumerate(self.weitere)]
        self.mountinfo.write_text("\n".join(zeilen) + "\n", encoding="utf-8")

    def einhaengen(self, punkt, typ="ext4"):
        self.weitere.append((punkt, typ))
        self.mounts_schreiben()

    def which(self, name, path=None):
        self.which_aufrufe.append((name, path))
        return self.programme.get(name)

    def lauf(self, argv, env):
        self.lauf_aufrufe.append((list(argv), dict(env)))
        return self.antwort

    def rechner(self, plattform="linux"):
        return betriebsumgebung.Rechner(plattform=plattform, osrelease=str(self.osrelease), mountinfo=str(self.mountinfo), pid1_comm=str(self.comm),
                                        binfmt=str(self.binfmt), wsl_conf=str(self.wsl_conf), docker_sockets=tuple(str(s) for s in self.sockets),
                                        umgebung=self.umgebung, which=self.which, lauf=self.lauf, realpath=lambda p: self.realpath(p))

    def pruefen(self, plattform="linux"):
        return betriebsumgebung.pruefen(self.rechner(plattform))

    @property
    def basis(self):
        return os.path.realpath(self.coase)


MAC_ERGEBNIS = {"betriebsart": "macos", "geprueft": False, "ok": True, "gruende": [], "befunde": {}, "warnungen": []}


class Weiche(unittest.TestCase):
    """k1: kern.betriebsart liefert macos, linux oder wsl; unlesbare Kennung gilt als wsl, jede andere Plattform verweigert."""

    def datei(self, text):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        pfad = Path(temp.name) / "osrelease"
        pfad.write_text(text, encoding="utf-8")
        return str(pfad)

    def fehlt(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        return str(Path(temp.name) / "gibt-es-nicht")

    def test_u1a_darwin_bleibt_macos(self):
        self.assertEqual(kern.betriebsart("darwin", self.datei(WSL_KERNEL)), "macos")
        self.assertEqual(kern.betriebsart("darwin", self.fehlt()), "macos")

    def test_u1a_wsl_an_osrelease(self):
        self.assertEqual(kern.betriebsart("linux", self.datei("5.15.167.4-microsoft-standard-WSL2\n")), "wsl")
        self.assertEqual(kern.betriebsart("linux", self.datei("4.4.0-19041-Microsoft\n")), "wsl")

    def test_u1a_linux_ohne_wsl(self):
        self.assertEqual(kern.betriebsart("linux", self.datei(LINUX_KERNEL)), "linux")

    def test_u1a_osrelease_unlesbar_gilt_als_wsl(self):
        self.assertEqual(kern.betriebsart("linux", self.fehlt()), "wsl")

    def test_u1a_andere_plattform_verweigert(self):
        for plattform in ("win32", "freebsd14"):
            with self.subTest(plattform=plattform):
                with self.assertRaises(kern.Verweigert) as fehler:
                    kern.betriebsart(plattform, self.datei(LINUX_KERNEL))
                self.assertEqual(fehler.exception.grund, "betriebsart_unbekannt")

    def test_u1a_ohne_argumente_drei_werte(self):
        self.assertIn(kern.betriebsart(), {"macos", "linux", "wsl"})
        self.assertEqual(kern.betriebsart(), kern.betriebsart(sys.platform, kern.OSRELEASE))


def _realpath_mnt(a):
    """COASE_HOME → /mnt/c/firma, COASE_HOME/geruest → /mnt/c/firma/geruest; sonst der echte Pfad."""
    innen = str(a.coase)

    def abbilden(pfad):
        if pfad == innen or pfad.startswith(innen + "/"):
            return "/mnt/c/firma" + pfad[len(innen):]
        return os.path.realpath(pfad)
    return abbilden


def _antwort(code, text):
    def setzen(a):
        a.antwort = (code, text)
    return setzen


def _datei(name, inhalt=""):
    def setzen(a):
        (a.binfmt / name).write_text(inhalt, encoding="utf-8")
    return setzen


def _conf(text):
    def setzen(a):
        a.wsl_conf.write_text(text, encoding="utf-8")
    return setzen


def _umgebung(name, wert):
    def setzen(a):
        a.umgebung[name] = wert
    return setzen


def _xdg_mit_socket(a):
    ordner = a.ordner / "xdg"
    ordner.mkdir()
    (ordner / "docker.sock").write_text("", encoding="utf-8")
    a.umgebung["XDG_RUNTIME_DIR"] = str(ordner)


def _wurzel(typ):
    def setzen(a):
        a.wurzel_typ = typ
        a.mounts_schreiben()
    return setzen


def _mount(punkt, typ="9p"):
    def setzen(a):
        a.einhaengen(punkt, typ)
    return setzen


FAELLE = [
    ("comm init", lambda a: a.comm.write_text("init\n", encoding="utf-8"), ["systemd_fehlt"]),
    ("comm fehlt", lambda a: a.comm.unlink(), ["systemd_fehlt"]),
    ("HOME leer", _umgebung("HOME", ""), ["home_fehlt"]),
    ("HOME /", _umgebung("HOME", "/"), ["home_fehlt"]),
    ("COASE_HOME leer", _umgebung("COASE_HOME", ""), ["coase_home_fehlt"]),
    ("COASE_HOME ohne laufzeit", lambda a: (a.coase / "laufzeit").rmdir(), ["coase_home_fehlt"]),
    ("Wurzel 9p", _wurzel("9p"), ["firma_nicht_auf_ext4"]),
    ("Pfad unter /mnt/c", lambda a: setattr(a, "realpath", _realpath_mnt(a)), ["firma_nicht_auf_ext4"]),
    ("mountinfo nicht lesbar", lambda a: a.mountinfo.unlink(), ["firma_nicht_auf_ext4", "windows_laufwerk_eingehaengt"]),
    ("Einhängepunkt in der Firma", lambda a: a.einhaengen(a.basis + "/uebergabe", "ext4"), ["einhaengepunkt_in_firma"]),
    ("ohne bwrap", lambda a: a.programme.pop("bwrap"), ["bwrap_fehlt"]),
    ("python 3.12", _antwort(0, "3.12\nvenv ok\n"), ["python_version_falsch"]),
    ("python 3.9", _antwort(0, "3.9\nvenv ok\n"), ["python_version_falsch"]),
    ("python abc", _antwort(0, "abc\nvenv ok\n"), ["python_version_falsch"]),
    ("python leere Zeile 1", _antwort(0, "\nvenv ok\n"), ["python_version_falsch"]),
    ("python ohne venv", _antwort(0, "3.14\n"), ["python_venv_fehlt"]),
    ("python Exit 127", _antwort(127, ""), ["python_venv_fehlt", "python_version_falsch"]),
    ("Docker-Socket vorhanden", lambda a: a.sockets[0].write_text("", encoding="utf-8"), ["docker_socket_erreichbar"]),
    ("XDG_RUNTIME_DIR mit docker.sock", _xdg_mit_socket, ["docker_socket_erreichbar"]),
    ("DOCKER_HOST gesetzt", _umgebung("DOCKER_HOST", "unix:///var/run/fremd.sock"), ["docker_socket_erreichbar"]),
    ("binfmt WSLInterop", _datei("WSLInterop", "enabled\n"), ["interop_an"]),
    ("binfmt WSLInterop-late", _datei("WSLInterop-late", "enabled\n"), ["interop_an"]),
    ("binfmt ohne status", lambda a: (a.binfmt / "status").unlink(), ["interop_an"]),
    ("binfmt fehlt", lambda a: shutil.rmtree(a.binfmt), ["interop_an"]),
    ("Einhängepunkt /mnt/c", _mount("/mnt/c"), ["windows_laufwerk_eingehaengt"]),
    ("Einhängepunkt /mnt/c/x", _mount("/mnt/c/x"), ["windows_laufwerk_eingehaengt"]),
    ("Einhängepunkt /mnt/D/x", _mount("/mnt/D/x"), ["windows_laufwerk_eingehaengt"]),
    ("Einhängepunkt /mnt/wslg", _mount("/mnt/wslg", "tmpfs"), ["windows_laufwerk_eingehaengt"]),
    ("Einhängepunkt /usr/lib/wsl", _mount("/usr/lib/wsl", "overlay"), ["windows_laufwerk_eingehaengt"]),
    ("Einhängepunkt /usr/lib/wsl/lib", _mount("/usr/lib/wsl/lib", "overlay"), ["windows_laufwerk_eingehaengt"]),
    ("wsl.conf fehlt", lambda a: a.wsl_conf.unlink(), ["wsl_conf_unvollstaendig"]),
    ("interop true", _conf("[automount]\nenabled = false\n[interop]\nenabled = true\n"), ["wsl_conf_unvollstaendig"]),
    ("automount true", _conf("[automount]\nenabled = true\n[interop]\nenabled = false\n"), ["wsl_conf_unvollstaendig"]),
    ("automount fehlt", _conf("[interop]\nenabled = false\n"), ["wsl_conf_unvollstaendig"]),
    ("Kommentar in der Zeile", _conf("[automount]\nenabled = false\n[interop]\nenabled = false # x\n"), ["wsl_conf_unvollstaendig"]),
]


class Pruefung(unittest.TestCase):
    """k2: Grüne Attrappe ist grün; je Grund ein Fall mit genau diesem Grund und nicht leerem Beleg."""

    def test_u1a_gruene_attrappe_ist_gruen(self):
        for kernel, art in ((WSL_KERNEL, "wsl"), (LINUX_KERNEL, "linux")):
            with self.subTest(art=art):
                a = Attrappe(self, kernel)
                ergebnis = a.pruefen()
                self.assertEqual((ergebnis["betriebsart"], ergebnis["geprueft"], ergebnis["ok"], ergebnis["gruende"]), (art, True, True, []), ergebnis)
                self.assertEqual((ergebnis["befunde"], ergebnis["warnungen"]), ({}, []))
                self.assertEqual(len(a.lauf_aufrufe), 1)
                argv, env = a.lauf_aufrufe[0]
                self.assertEqual(argv[:3], [PYTHON, "-I", "-c"])
                self.assertEqual(argv[3], betriebsumgebung.SKRIPT)
                self.assertEqual(env, {"PATH": betriebsumgebung.PFAD, "LANG": "C.UTF-8"})
                self.assertEqual(sorted(a.which_aufrufe), [("bwrap", betriebsumgebung.PFAD), ("python3", betriebsumgebung.PFAD)])

    def test_u1a_je_grund_ein_fall(self):
        for name, aendern, erwartet in FAELLE:
            with self.subTest(fall=name):
                a = Attrappe(self)
                aendern(a)
                ergebnis = a.pruefen()
                self.assertEqual(ergebnis["gruende"], sorted(erwartet), ergebnis)
                self.assertFalse(ergebnis["ok"])
                self.assertEqual(sorted(ergebnis["befunde"]), sorted(erwartet))
                for grund in erwartet:
                    self.assertTrue(isinstance(ergebnis["befunde"][grund], str) and ergebnis["befunde"][grund].strip(), (grund, ergebnis))

    def test_u1a_ohne_python3_kein_lauf(self):
        a = Attrappe(self)
        a.programme.pop("python3")
        ergebnis = a.pruefen()
        self.assertEqual(ergebnis["gruende"], ["python_venv_fehlt", "python_version_falsch"])
        self.assertEqual(a.lauf_aufrufe, [])

    def test_u1a_versionsvergleich_als_tupel(self):
        """Negativfälle des Lesers: `3.9` ist kleiner als `3.14` (als Zeichenkette wäre es größer), `abc` und leer sind nicht lesbar."""
        self.assertGreater("3.9", "3.14")
        self.assertLess(betriebsumgebung._version("3.9"), betriebsumgebung.PYTHON_MIN)
        self.assertEqual(betriebsumgebung._version(" 3.14 "), (3, 14))
        for falsch in ("abc", "", "3", "3.14.1", "3.x", "v3.14"):
            with self.subTest(text=falsch):
                self.assertIsNone(betriebsumgebung._version(falsch))


GRENZEN_GRUEN = [
    ("python 3.15", _antwort(0, "3.15\nvenv ok\n")),
    ("python 4.0", _antwort(0, "4.0\nvenv ok\n")),
    ("Einhängepunkt /mnt/cd", _mount("/mnt/cd")),
    ("Einhängepunkt /mnt/c1", _mount("/mnt/c1")),
    ("Einhängepunkt /mnt/data", _mount("/mnt/data")),
    ("Einhängepunkt /usr/lib/wslx", _mount("/usr/lib/wslx", "overlay")),
    ("COASE_HOME eigener ext4-Punkt", lambda a: a.einhaengen(a.basis, "ext4")),
    ("Punkt mit gleichem Präfix ohne /", lambda a: a.einhaengen(a.basis + "x", "ext4")),
    ("wsl.conf mit Leerraum und Großschreibung", _conf("[automount]\nenabled = False \n[interop]\nenabled = False \n")),
]


class Grenzen(unittest.TestCase):
    """k2b: Präfixgrenzen, Versionen über dem Minimum, XDG_RUNTIME_DIR nur absolut, Belege ohne Werte."""

    def test_u1a_grenzen_gruen(self):
        for name, aendern in GRENZEN_GRUEN:
            with self.subTest(fall=name):
                a = Attrappe(self)
                aendern(a)
                ergebnis = a.pruefen()
                self.assertEqual((ergebnis["ok"], ergebnis["gruende"], ergebnis["warnungen"]), (True, [], []), ergebnis)
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        arbeitsordner = Path(temp.name)
        (arbeitsordner / "docker.sock").write_text("", encoding="utf-8")
        (arbeitsordner / "rel").mkdir()
        (arbeitsordner / "rel" / "docker.sock").write_text("", encoding="utf-8")
        alt = os.getcwd()
        os.chdir(arbeitsordner)
        self.addCleanup(os.chdir, alt)
        for name, wert in (("XDG_RUNTIME_DIR ungesetzt", None), ("XDG_RUNTIME_DIR leer", ""), ("XDG_RUNTIME_DIR relativ", "rel")):
            with self.subTest(fall=name):
                a = Attrappe(self)
                if wert is not None:
                    a.umgebung["XDG_RUNTIME_DIR"] = wert
                ergebnis = a.pruefen()
                self.assertEqual((ergebnis["ok"], ergebnis["gruende"], ergebnis["warnungen"]), (True, [], []), ergebnis)

    def test_u1a_belege_ohne_werte(self):
        a = Attrappe(self)
        a.umgebung["DOCKER_HOST"] = f"tcp://nutzer:{GEHEIM}@host:2375"
        a.wsl_conf.write_text(f"[automount]\nenabled = false\n[interop]\nenabled = {CONF_MARKE}\n", encoding="utf-8")
        ergebnis = a.pruefen()
        self.assertEqual(ergebnis["gruende"], ["docker_socket_erreichbar", "wsl_conf_unvollstaendig"])
        text = json.dumps(ergebnis)
        self.assertNotIn(GEHEIM, text)
        self.assertNotIn(CONF_MARKE, text)
        self.assertIn("DOCKER_HOST", ergebnis["befunde"]["docker_socket_erreichbar"])


class Geltung(unittest.TestCase):
    """k3: WSL-Gründe nur unter wsl; /mnt/wsl ist nur eine Warnung, /mnt/wslg bleibt ein Grund."""

    def test_u1a_wsl_gruende_nicht_unter_linux(self):
        a = Attrappe(self, LINUX_KERNEL)
        (a.binfmt / "WSLInterop").write_text("enabled\n", encoding="utf-8")
        a.einhaengen("/mnt/c", "9p")
        a.wsl_conf.unlink()
        ergebnis = a.pruefen()
        self.assertEqual((ergebnis["betriebsart"], ergebnis["ok"], ergebnis["gruende"], ergebnis["warnungen"]), ("linux", True, [], []), ergebnis)

    def test_u1a_mnt_wsl_nur_warnung(self):
        for punkt in ("/mnt/wsl", "/mnt/wsl/docker-desktop"):
            with self.subTest(punkt=punkt):
                a = Attrappe(self)
                a.einhaengen(punkt, "tmpfs")
                ergebnis = a.pruefen()
                self.assertEqual((ergebnis["ok"], ergebnis["gruende"], ergebnis["warnungen"]), (True, [], ["mnt_wsl_eingehaengt"]), ergebnis)
        a = Attrappe(self)
        a.einhaengen("/mnt/wslg", "tmpfs")
        ergebnis = a.pruefen()
        self.assertEqual((ergebnis["gruende"], ergebnis["warnungen"]), (["windows_laufwerk_eingehaengt"], []), ergebnis)


def _rot_ueberall(a):
    a.comm.write_text("init\n", encoding="utf-8")
    a.programme.pop("bwrap")
    (a.binfmt / "WSLInterop").write_text("enabled\n", encoding="utf-8")
    a.einhaengen("/mnt/c", "9p")
    a.sockets[0].write_text("", encoding="utf-8")


class Mac(unittest.TestCase):
    """k4 und k5: macOS prüft nichts und ruft nichts auf; eine unbekannte Plattform ist rot."""

    def test_u1a_mac_ohne_pruefung_unveraendert(self):
        a = Attrappe(self)
        _rot_ueberall(a)
        self.assertEqual(a.pruefen("darwin"), MAC_ERGEBNIS)
        self.assertEqual((a.which_aufrufe, a.lauf_aufrufe), ([], []))

    def test_u1a_unbekannte_plattform_ist_rot(self):
        a = Attrappe(self)
        ergebnis = a.pruefen("win32")
        self.assertEqual((ergebnis["ok"], ergebnis["gruende"], ergebnis["geprueft"], ergebnis["betriebsart"]), (False, ["betriebsart_unbekannt"], False, None))
        self.assertTrue(ergebnis["befunde"]["betriebsart_unbekannt"])
        self.assertEqual((a.which_aufrufe, a.lauf_aufrufe), ([], []))


class Cli(FirmaTest):
    """k6: `./firma umgebung pruefen` ist lesend, gibt DECIDED mit JSON aus, Exit 0 grün und 1 rot, ohne Eintrag in der Kette und ohne Datei unter COASE_HOME."""

    def aufruf(self, a):
        ausgabe = io.StringIO()
        with mock.patch.object(betriebsumgebung, "rechner", return_value=a.rechner()), self.als(None), contextlib.redirect_stdout(ausgabe):
            code = cli.main(["umgebung", "pruefen"])
        return code, ausgabe.getvalue()

    def stand(self):
        kette = self.home / "laufzeit" / "nachweis.jsonl"
        dateien = {k: v for k, v in dateistand(self.home).items() if not Path(k).name.startswith("firma.sqlite")}
        return len(self.kette()), (kette.read_bytes() if kette.exists() else None), dateien

    def pruefen_ohne_spur(self, a):
        vorher = self.stand()
        code, text = self.aufruf(a)
        self.assertEqual(self.stand(), vorher, "Die Umgebungsprüfung schreibt nichts")
        zeilen = text.splitlines()
        self.assertEqual(zeilen[0], "DECIDED", text)
        return code, text, json.loads(zeilen[1])

    def test_u1a_cli_gruen_exit_0(self):
        code, _, daten = self.pruefen_ohne_spur(Attrappe(self))
        self.assertEqual(code, 0)
        self.assertTrue(daten["ok"])

    def test_u1a_cli_rot_exit_1_ohne_eintrag(self):
        a = Attrappe(self)
        a.programme.pop("bwrap")
        a.umgebung["DOCKER_HOST"] = f"tcp://nutzer:{GEHEIM}@host:2375"
        code, text, daten = self.pruefen_ohne_spur(a)
        self.assertEqual(code, 1)
        self.assertIn("bwrap_fehlt", text)
        self.assertIn("docker_socket_erreichbar", text)
        self.assertNotIn(GEHEIM, text)
        self.assertFalse(daten["ok"])
        self.assertEqual(daten["gruende"], ["bwrap_fehlt", "docker_socket_erreichbar"])

    def test_u1a_cli_ist_lesend(self):
        self.assertIn("umgebung.pruefen", cli.LESEND)
        self.assertNotIn("umgebung.pruefen", cli.OHNE_MENSCH)
        self.assertIn("umgebung.pruefen", aufrufe.AUFRUFE)


def _messrechner():
    spec = importlib.util.spec_from_file_location("messrechner_skript_u1a", PLATTFORMEN / "messrechner" / "messrechner.py")
    modul = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modul)
    return modul


class Quellen(unittest.TestCase):
    """k7: derselbe Pfad wie Prüfumgebung und Prüflauf, dasselbe Dateisystem wie das Skript des Messrechners."""

    def test_u1a_pfad_wie_prueflauf(self):
        self.assertEqual(betriebsumgebung.PFAD, pruefumgebung.PFAD)
        self.assertEqual(pruefumgebung.PFAD, prueflauf.PFAD)

    def test_u1a_dateisystem_wie_messrechner(self):
        skript = _messrechner()
        texte = {
            "geschachtelt": WURZEL + "\n" + zeile(30, "/home", "xfs") + "\n" + zeile(31, "[entfernt]/firma", "btrfs") + "\n",
            "gleich lang": WURZEL + "\n" + zeile(30, "/data", "xfs") + "\n" + zeile(31, "/data", "ext4") + "\n",
            "leerzeichen": WURZEL + "\n" + zeile(30, "/mnt/mit leer", "9p") + "\n",
            "kaputt": "kaputt\n22 1 8:32 / / rw - \n1 2 3\n" + zeile(30, "/home", "xfs") + "\n- ext4\n",
            "leer": "",
        }
        pfade = ("/", "/home", "[entfernt]", "[entfernt]/firma", "[entfernt]/firmax", "/data", "/data/x", "/mnt/mit leer/a", "/mnt/mit", "/x")
        for name, text in texte.items():
            for pfad in pfade:
                with self.subTest(text=name, pfad=pfad):
                    self.assertEqual(betriebsumgebung.dateisystem(pfad, text), skript.dateisystem(pfad, text))
        self.assertEqual(betriebsumgebung.dateisystem("[entfernt]/firma/x", texte["geschachtelt"]), "btrfs")
        self.assertEqual(betriebsumgebung.dateisystem("/mnt/mit leer/a", texte["leerzeichen"]), "9p")
        self.assertEqual(betriebsumgebung.dateisystem("/x", ""), "")


class Vertrag(unittest.TestCase):
    """k10: Vertrag mit U8/U10. `pruefen` ruft `kern.betriebsart` über das Modul, ohne Cache."""

    def test_u1a_betriebsart_patch_wirkt(self):
        a = Attrappe(self)
        a.comm.write_text("init\n", encoding="utf-8")
        (a.binfmt / "WSLInterop").write_text("enabled\n", encoding="utf-8")
        with mock.patch.object(kern, "betriebsart", return_value="macos"):
            self.assertEqual(a.pruefen(), MAC_ERGEBNIS)
        self.assertEqual((a.which_aufrufe, a.lauf_aufrufe), ([], []))

    def test_u1a_kein_cache(self):
        a = Attrappe(self)
        (a.binfmt / "WSLInterop").write_text("enabled\n", encoding="utf-8")
        rechner = a.rechner()
        with mock.patch.object(kern, "betriebsart", return_value="linux"):
            erstes = betriebsumgebung.pruefen(rechner)
        with mock.patch.object(kern, "betriebsart", return_value="wsl"):
            zweites = betriebsumgebung.pruefen(rechner)
        drittes = betriebsumgebung.pruefen(rechner)
        self.assertEqual((erstes["betriebsart"], erstes["ok"], erstes["gruende"]), ("linux", True, []), erstes)
        self.assertEqual(zweites["gruende"], ["interop_an"], zweites)
        self.assertEqual(drittes["gruende"], ["interop_an"], drittes)


if __name__ == "__main__":
    unittest.main()
