"""U5a (Umzug WSL, Gutachten v2 Abschnitt 4, Story U5, Teil a): bwrap unter Linux und WSL gehärtet.

Unter `wsl` sind `/mnt`, `/mnt/wsl`, `/mnt/wslg` und `/usr/lib/wsl` leer überdeckt, jede tmpfs hat `--size`, ein seccomp-Filter lässt nur `AF_UNIX` zu (kein
`AF_VSOCK`, kein io_uring), die Probe prüft die echte Lesesperre und hat einen Netzfall. Jede Linux- und WSL-Aussage läuft über Nähte und Attrappen: Kein
Test startet ein echtes bwrap, `kern.betriebsart` setzt jeder Test selbst. Ein ersetztes `Popen` startet ein harmloses echtes Kind mit denselben
Schlüsselwörtern, damit `_laufen` mit `os.killpg` nur die eigene Gruppe trifft. Die Tests laufen auf dem Mac und im Linux-Container gleich.
U6c (k2): Am Ende die Klassen `U6cListe` (Ordner in einer Lesesperre nur durchquerbar, tmpfs nur lesend) und `U6cSocketOrdner` (Netzfall verlangt leere
Socket-Ordner)."""
import json
import os
import platform
import shutil
import stat
import struct
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from hilfe import FirmaTest  # setzt sys.path auf plattformen/

import kern
import prueflauf

ECHT_POPEN = subprocess.Popen
ECHT_RUN = subprocess.run
ECHT_MKDTEMP = tempfile.mkdtemp
BEFEHL = ["python3", "-m", "unittest"]
CWD = Path("/w/lauf/baum")
SCHREIBEN = [Path("/w/lauf")]
VERBOTEN = [Path("/w/heim")]
# Ergebnisse des Filters, als Linux-Zahlen ausgeschrieben
ALLOW, KILL = 0x7FFF0000, 0x80000000
EAFNOSUPPORT, ENOSYS = 0x00050000 | 97, 0x00050000 | 38
# Maschine: (Arch, socket, socketpair, io_uring_setup, read, write, execve)
MASCHINEN = {"x86_64": (0xC000003E, 41, 53, 425, 0, 1, 59), "aarch64": (0xC00000B7, 198, 199, 425, 63, 64, 221)}
LAUF_UMGEBUNG = {"PATH", "HOME", "TMPDIR", "LANG", "PYTHONDONTWRITEBYTECODE", "PYTHONUNBUFFERED"}
PROBE_UMGEBUNG = {"PATH", "HOME", "TMPDIR"}
ALLE_MARKEN = ("unix_ja", "inet_gesperrt", "inet6_gesperrt", "vsock_gesperrt", "fertig")


def paare(argv):
    return [(argv[i], argv[i + 1]) for i in range(len(argv) - 1) if argv[i] in ("--ro-bind", "--tmpfs", "--bind")]


def ohne_size(argv):
    rest, i = [], 0
    while i < len(argv):
        if argv[i] == "--size":
            i += 2
            continue
        rest.append(argv[i])
        i += 1
    return rest


def bpf(programm, nr, arch, arg0=0):
    """Kleiner Interpreter für klassisches BPF auf `struct seccomp_data`, nur die vier erlaubten Befehle."""
    daten = struct.pack("<IIQ6Q", nr, arch, 0, arg0, 0, 0, 0, 0, 0)
    anweisungen = [struct.unpack("<HBBI", programm[i:i + 8]) for i in range(0, len(programm), 8)]
    a, pc = 0, 0
    for _ in range(len(anweisungen) + 1):
        code, jt, jf, k = anweisungen[pc]
        if code == 0x20:
            a = struct.unpack_from("<I", daten, k)[0]
            pc += 1
        elif code == 0x15:
            pc += 1 + (jt if a == k else jf)
        elif code == 0x35:
            pc += 1 + (jt if a >= k else jf)
        elif code == 0x06:
            return k
        else:
            raise AssertionError(f"Befehl nicht erlaubt: {code:#x}")
    raise AssertionError("Programm endet nicht")


def lesen_bis_eof(fd):
    teile = []
    while True:
        stueck = os.read(fd, 4096)
        if not stueck:
            return b"".join(teile)
        teile.append(stueck)


def zu(fd, kennung):
    """Geschlossen: fstat scheitert, oder die Nummer gehört inzwischen zu einer anderen Datei."""
    try:
        st = os.fstat(fd)
    except OSError:
        return True
    return (st.st_dev, st.st_ino) != kennung


class Spion:
    """Ersatz für `subprocess.Popen`: hält Argumente, Schlüsselwörter und je durchgereichtem fd Kennung, Art und Inhalt fest, startet dann ein harmloses
    echtes Kind mit denselben Schlüsselwörtern."""

    def __init__(self, kind="pass", fehler=None):
        self.kind, self.fehler, self.aufrufe = kind, fehler, []

    def __call__(self, argv, **kwargs):
        fds = []
        for fd in kwargs.get("pass_fds", ()):
            st = os.fstat(fd)
            fds.append({"fd": fd, "kennung": (st.st_dev, st.st_ino), "fifo": stat.S_ISFIFO(st.st_mode), "inhalt": lesen_bis_eof(fd)})
        self.aufrufe.append({"argv": list(argv), "kwargs": dict(kwargs), "fds": fds})
        if self.fehler is not None:
            raise self.fehler
        return ECHT_POPEN([sys.executable, "-c", self.kind], **kwargs)


class U5aTest(FirmaTest):
    def setUp(self):
        super().setUp()
        self.temp = self.home / "probe-temp"
        self.temp.mkdir()
        self.lauf_wurzel = Path(ECHT_MKDTEMP(prefix="coase-prueflauf-", **prueflauf._temp_ort())).resolve()
        self.addCleanup(shutil.rmtree, self.lauf_wurzel, ignore_errors=True)
        # U6ba: `_in_bwrap_huelle` False, damit die Attrappen nicht davon abhängen, ob der Testprozess selbst in einem bwrap läuft.
        for name, wert in (("_nachlauf", None), ("_nachlauf_probe", True), ("_in_bwrap_huelle", False)):  # U6a: Verhalten vor U6a (kein Wächter, kein Trampolin, Probe ohne Nachlauf)
            patcher = mock.patch.object(prueflauf, name, return_value=wert)
            patcher.start()
            self.addCleanup(patcher.stop)

    def betrieb(self, wert):
        patcher = mock.patch.object(kern, "betriebsart", return_value=wert)
        patcher.start()
        self.addCleanup(patcher.stop)

    def mkdtemp_ausweich(self):
        """Unter einer äußeren Sandbox ist /tmp nicht beschreibbar: Dann weicht nur der Ort aus, die Probe fragt weiter dir="/tmp" an."""
        def mkdtemp(*args, **kwargs):
            if kwargs.get("dir") == "/tmp":
                try:
                    return ECHT_MKDTEMP(*args, **kwargs)
                except OSError:
                    return ECHT_MKDTEMP(*args, **{**kwargs, "dir": str(self.temp)})
            return ECHT_MKDTEMP(*args, **kwargs)
        patcher = mock.patch.object(prueflauf.tempfile, "mkdtemp", side_effect=mkdtemp)
        patcher.start()
        self.addCleanup(patcher.stop)

    def python_da(self, da=True):
        echt = shutil.which

        def which(name, *args, **kwargs):
            if name == "python3":
                return "/usr/bin/python3" if da else None
            if name == "bwrap":
                return None
            return echt(name, *args, **kwargs)
        patcher = mock.patch.object(prueflauf.shutil, "which", side_effect=which)
        patcher.start()
        self.addCleanup(patcher.stop)

    def laufen(self, art, spion, zeitlimit=30):
        # U6c (k3): `platz` liegt, wo der Prüflauf sein Temp anlegt (`prueflauf._temp_ort`), nie unter /dev; dort verweigert `in_sandbox` (Lauf im RAM).
        platz = self.lauf_wurzel / "lauf" / "p"
        platz.mkdir(parents=True)
        baum = self.home / "baum"
        baum.mkdir()
        with mock.patch.object(prueflauf.subprocess, "Popen", side_effect=spion):
            return prueflauf._laufen(art, BEFEHL, baum, platz, zeitlimit)


def befehl_von(argv):
    return argv[argv.index("--") + 1:]


def probe_lauf(marken, code=0, ausnahme=None, gesehen=None):
    """Ersatz für `subprocess.run` in der Probe: Die sh-Probe besteht, der Netzfall schreibt `marken`, endet mit `code` oder wirft `ausnahme`."""
    def lauf(argv, **kwargs):
        befehl = befehl_von(argv)
        eintrag = {"argv": list(argv), "kwargs": dict(kwargs), "fds": []}
        for fd in kwargs.get("pass_fds", ()):
            st = os.fstat(fd)
            eintrag["fds"].append({"fd": fd, "kennung": (st.st_dev, st.st_ino), "fifo": stat.S_ISFIFO(st.st_mode), "inhalt": lesen_bis_eof(fd)})
        if gesehen is not None:
            gesehen.append(eintrag)
        if befehl[0] == "/bin/sh":
            frei = Path(befehl[4])
            (frei / "frei").write_text("ja\n", encoding="utf-8")
            (frei / "signal_gesperrt").write_text("ja\n", encoding="utf-8")
            return subprocess.CompletedProcess(argv, 0, b"", b"")
        if ausnahme is not None:
            raise ausnahme
        frei = Path(befehl[6])
        for name in marken:
            (frei / name).write_text("ja\n", encoding="utf-8")
        return subprocess.CompletedProcess(argv, code, b"", b"")
    return lauf


# --- Teil 1 ----------------------------------------------------------------

class WslOrdner(U5aTest):
    def test_u5a_wsl_ordner_nur_vorhandene_ohne_unterordner(self):
        wurzel = Path(tempfile.mkdtemp(dir=self.temp)).resolve()
        (wurzel / "mnt" / "wsl").mkdir(parents=True)
        (wurzel / "lib_wsl").mkdir()
        (wurzel / "link").symlink_to(wurzel / "mnt")
        (wurzel / "datei").write_text("x", encoding="utf-8")
        kandidaten = (str(wurzel / "mnt"), str(wurzel / "mnt" / "wsl"), str(wurzel / "link"), str(wurzel / "fehlt"), str(wurzel / "datei"), "/",
                      str(wurzel / "lib_wsl"), str(wurzel / "lib_wsl"))
        self.assertEqual(prueflauf._wsl_ordner(kandidaten), [wurzel / "mnt", wurzel / "lib_wsl"])
        # Der Unterordner zuerst: Der obere ersetzt ihn.
        self.assertEqual(prueflauf._wsl_ordner((str(wurzel / "mnt" / "wsl"), str(wurzel / "mnt"))), [wurzel / "mnt"])
        self.assertEqual(prueflauf.WSL_ORDNER, ("/mnt", "/mnt/wsl", "/mnt/wslg", "/usr/lib/wsl"))

    def test_u5a_wsl_sperrt_positivliste(self):
        self.betrieb("wsl")
        with mock.patch.object(prueflauf, "_wsl_ordner", return_value=[Path("/mnt"), Path("/usr/lib/wsl")]), \
                mock.patch.object(prueflauf, "_socket_ordner", return_value=[Path("/run"), Path("/tmp")]):
            argv = prueflauf.in_sandbox("bwrap", BEFEHL, CWD, SCHREIBEN, VERBOTEN, seccomp_fd=7)
        self.assertEqual(paare(argv), [("--ro-bind", "/"), ("--tmpfs", "/run"), ("--tmpfs", "/tmp"), ("--tmpfs", "/mnt"), ("--tmpfs", "/usr/lib/wsl"),
                                       ("--tmpfs", "/w/heim"), ("--bind", "/w/lauf")])

    def test_u5a_linux_ohne_wsl_ordner(self):
        self.betrieb("linux")
        with mock.patch.object(prueflauf, "_wsl_ordner", return_value=[Path("/mnt"), Path("/usr/lib/wsl")]), \
                mock.patch.object(prueflauf, "_socket_ordner", return_value=[Path("/run")]):
            argv = prueflauf.in_sandbox("bwrap", BEFEHL, CWD, SCHREIBEN, VERBOTEN, seccomp_fd=7)
        self.assertNotIn("/mnt", argv)
        self.assertNotIn("/usr/lib/wsl", argv)
        self.assertEqual(paare(argv), [("--ro-bind", "/"), ("--tmpfs", "/run"), ("--tmpfs", "/w/heim"), ("--bind", "/w/lauf")])


class Groesse(U5aTest):
    def test_u5a_jedes_tmpfs_mit_groesse(self):
        self.assertEqual(prueflauf.TMPFS_MAX, 64 * 1024 * 1024)
        for wert in ("wsl", "linux"):
            with self.subTest(betriebsart=wert), mock.patch.object(kern, "betriebsart", return_value=wert), \
                    mock.patch.object(prueflauf, "_wsl_ordner", return_value=[Path("/mnt")]), \
                    mock.patch.object(prueflauf, "_socket_ordner", return_value=[Path("/run"), Path("/tmp")]):
                argv = prueflauf.in_sandbox("bwrap", BEFEHL, CWD, SCHREIBEN, VERBOTEN, seccomp_fd=7)
                stellen = [i for i, wort in enumerate(argv) if wort == "--tmpfs"]
                self.assertTrue(stellen)
                for i in stellen:
                    self.assertEqual(argv[i - 2:i], ["--size", str(prueflauf.TMPFS_MAX)])
                self.assertEqual(argv.count("--size"), len(stellen))


class ProbeDraussen(U5aTest):
    def probe(self, art="bwrap"):
        gesehen = []

        def lauf(argv, **kwargs):
            gesehen.append(list(argv))
            return subprocess.CompletedProcess(argv, 0, b"", b"")
        self.mkdtemp_ausweich()
        with mock.patch.object(prueflauf.subprocess, "run", side_effect=lauf):
            ergebnis = prueflauf.sandbox_pruefen(art, self.temp)
        return ergebnis, gesehen

    def test_u5a_probe_draussen_unter_coase_home(self):
        self.betrieb("linux")
        ergebnis, gesehen = self.probe()
        self.assertFalse(ergebnis)
        argv = gesehen[0]
        draussen = Path(befehl_von(argv)[5])
        self.assertTrue(draussen.name.startswith("coase-probe-"))
        self.assertEqual(draussen.parent, self.home, "oben in COASE_HOME, nicht unter laufzeit/")
        self.assertIn(("--tmpfs", str(self.home)), paare(argv))
        self.assertNotIn(("--tmpfs", str(draussen)), paare(argv), "draussen steht nicht selbst in der Lesesperre")
        self.assertFalse(draussen.exists(), "aufgeräumt")

    def test_u5a_probe_ohne_coase_home_unter_home(self):
        self.betrieb("linux")
        heim = Path(tempfile.mkdtemp(dir=self.temp)).resolve()
        os.environ.pop("COASE_HOME")
        with mock.patch.object(prueflauf.Path, "home", return_value=heim):
            ergebnis, gesehen = self.probe()
        self.assertFalse(ergebnis)
        draussen = Path(befehl_von(gesehen[0])[5])
        self.assertEqual(draussen.parent, heim)
        self.assertIn(("--tmpfs", str(heim)), paare(gesehen[0]))
        self.assertNotIn(("--tmpfs", str(draussen)), paare(gesehen[0]))

    def test_u5a_probe_draussen_ohne_sperre_rot(self):
        self.betrieb("linux")
        self.mkdtemp_ausweich()
        with mock.patch.object(prueflauf, "_gesperrt_lesen", return_value=[Path("/gibt/es/nicht")]), \
                mock.patch.object(prueflauf.subprocess, "run") as lauf:
            self.assertFalse(prueflauf.sandbox_pruefen("bwrap", self.temp))
        lauf.assert_not_called()
        self.assertEqual([p.name for p in self.home.iterdir() if p.name.startswith("coase-probe-")], [], "aufgeräumt")

    def test_u5a_seatbelt_probe_unveraendert(self):
        """Regression, am alten Stand grün: Bei Seatbelt kommt draussen aus dem Standard-Temp und steht selbst in der Lesesperre."""
        aufrufe, sandbox = [], []

        def mkdtemp(*args, **kwargs):
            aufrufe.append(kwargs)
            return ECHT_MKDTEMP(*args, **kwargs)

        def spion(art, befehl, cwd, schreiben, lesen_verboten, *rest, **kwargs):
            sandbox.append({"art": art, "befehl": befehl, "lesen_verboten": list(lesen_verboten), "rest": rest, "kwargs": kwargs})
            return ["/usr/bin/true"]

        with mock.patch.object(prueflauf, "huelle_marke", return_value=None), mock.patch.object(prueflauf, "in_sandbox", side_effect=spion), \
                mock.patch.object(prueflauf.tempfile, "mkdtemp", side_effect=mkdtemp), mock.patch.object(prueflauf, "_kehren", return_value=""), \
                mock.patch.object(prueflauf, "_sandbox_prozesse", return_value=set()), \
                mock.patch.object(prueflauf.subprocess, "run", return_value=subprocess.CompletedProcess([], 0, b"", b"")) as lauf:
            self.assertFalse(prueflauf.sandbox_pruefen("seatbelt", self.temp))
        probe = [k for k in aufrufe if k.get("prefix") == "coase-probe-"]
        self.assertEqual(len(probe), 1)
        self.assertNotIn("dir", probe[0])
        self.assertEqual(len(sandbox), 1)
        draussen = Path(sandbox[0]["befehl"][5])
        self.assertIn(draussen, sandbox[0]["lesen_verboten"])
        self.assertEqual(sandbox[0]["kwargs"], {})
        self.assertNotIn("pass_fds", lauf.call_args.kwargs)


class Umgebung(U5aTest):
    def test_u5a_kein_wsl_interop_im_lauf(self):
        """Regression, am alten Stand grün: Die festen Umgebungen übernehmen nichts aus os.environ."""
        os.environ.update({"WSL_INTEROP": "/run/WSL/1_interop", "WSLENV": "X/p", "WSL_DISTRO_NAME": "Ubuntu"})
        self.betrieb("linux")
        self.mkdtemp_ausweich()
        umgebungen = []

        def lauf(argv, **kwargs):
            umgebungen.append(kwargs["env"])
            return subprocess.CompletedProcess(argv, 0, b"", b"")
        with mock.patch.object(prueflauf.subprocess, "run", side_effect=lauf):
            prueflauf.sandbox_pruefen("bwrap", self.temp)
        self.assertTrue(umgebungen)
        for env in umgebungen:
            self.assertEqual(set(env), PROBE_UMGEBUNG)
        spion = Spion()
        self.assertEqual(self.laufen("bwrap", spion)[0], "gruen")
        self.assertEqual(set(spion.aufrufe[0]["kwargs"]["env"]), LAUF_UMGEBUNG)
        self.assertFalse(any(k.startswith("WSL") for k in spion.aufrufe[0]["kwargs"]["env"]))


class MacGleich(U5aTest):
    def test_u5a_seatbelt_unveraendert(self):
        """Regression, am alten Stand grün."""
        self.assertEqual(prueflauf.in_sandbox("seatbelt", BEFEHL, CWD, SCHREIBEN, VERBOTEN),
                         [prueflauf.SANDBOX_EXEC, "-p", prueflauf.profil(SCHREIBEN, VERBOTEN), *BEFEHL])
        spion = Spion()
        with mock.patch.object(prueflauf, "huelle_marke", return_value=None), mock.patch.object(prueflauf, "_kehren", return_value=""):
            self.assertEqual(self.laufen("seatbelt", spion)[0], "gruen")
        self.assertEqual(set(spion.aufrufe[0]["kwargs"]), {"cwd", "env", "stdin", "stdout", "stderr", "start_new_session"})
        self.assertEqual(spion.aufrufe[0]["argv"][:2], [prueflauf.SANDBOX_EXEC, "-p"])

    def test_u5a_bwrap_unter_macos_wie_vorher(self):
        """Regression, am alten Stand grün: Unter macos (nur in Tests) ohne seccomp_fd dieselbe Liste wie vorher, bis auf die --size-Paare."""
        self.betrieb("macos")
        with mock.patch.object(prueflauf, "_socket_ordner", return_value=[Path("/run"), Path("/tmp")]), \
                mock.patch.object(prueflauf.shutil, "which", return_value=None):
            argv = prueflauf.in_sandbox("bwrap", BEFEHL, CWD, SCHREIBEN, VERBOTEN, None, [Path("/w/lesbar")])
        self.assertEqual(ohne_size(argv), ["bwrap", "--unshare-all", "--die-with-parent", "--new-session", "--ro-bind", "/", "/", "--dev", "/dev", "--proc", "/proc",
                                           "--tmpfs", "/run", "--tmpfs", "/tmp", "--tmpfs", "/w/heim", "--ro-bind", "/w/lesbar", "/w/lesbar",
                                           "--bind", "/w/lauf", "/w/lauf", "--chdir", "/w/lauf/baum", "--", "python3", "-m", "unittest"])
        self.assertNotIn("--seccomp", argv)


# --- Teil 2 ----------------------------------------------------------------

class Seccomp(U5aTest):
    def test_u5a_seccomp_semantik(self):
        for maschine, (arch, nr_socket, nr_paar, nr_ring, nr_read, nr_write, nr_execve) in MASCHINEN.items():
            programm = prueflauf.seccomp_programm(maschine)
            faelle = [("socket(AF_UNIX)", nr_socket, arch, 1, ALLOW), ("socketpair(AF_UNIX)", nr_paar, arch, 1, ALLOW),
                      ("socket(AF_INET)", nr_socket, arch, 2, EAFNOSUPPORT), ("socket(AF_INET6)", nr_socket, arch, 10, EAFNOSUPPORT),
                      ("socket(AF_VSOCK)", nr_socket, arch, 40, EAFNOSUPPORT), ("socket(AF_NETLINK)", nr_socket, arch, 16, EAFNOSUPPORT),
                      ("socketpair(AF_INET)", nr_paar, arch, 2, EAFNOSUPPORT),
                      ("io_uring_setup", nr_ring, arch, 0, ENOSYS), ("fremde Arch", nr_read, 0x40000003, 0, KILL),
                      ("fremde Arch socket", nr_socket, 0xC0000028, 1, KILL),
                      ("read", nr_read, arch, 0, ALLOW), ("write", nr_write, arch, 0, ALLOW), ("execve", nr_execve, arch, 0, ALLOW),
                      # Nur das untere Wort von args[0] entscheidet (der Kernel liest die Familie als int).
                      ("socket(AF_UNIX) oberes Wort gesetzt", nr_socket, arch, (1 << 32) | 1, ALLOW),
                      ("socket(AF_INET) oberes Wort gesetzt", nr_socket, arch, (1 << 32) | 2, EAFNOSUPPORT)]
            if maschine == "x86_64":
                faelle += [("x32 socket", 0x40000000 | 41, arch, 1, KILL), ("x32 read", 0x40000000, arch, 0, KILL)]
            for name, nr, a, arg0, erwartet in faelle:
                with self.subTest(maschine=maschine, fall=name):
                    self.assertEqual(bpf(programm, nr, a, arg0), erwartet)

    def test_u5a_seccomp_form(self):
        for maschine in ("x86_64", "aarch64"):
            with self.subTest(maschine=maschine):
                programm = prueflauf.seccomp_programm(maschine)
                self.assertIsInstance(programm, bytes)
                self.assertEqual(len(programm) % 8, 0)
                anweisungen = [struct.unpack("<HBBI", programm[i:i + 8]) for i in range(0, len(programm), 8)]
                self.assertLessEqual(len(anweisungen), 64)
                for pc, (code, jt, jf, _) in enumerate(anweisungen):
                    self.assertIn(code, (0x20, 0x15, 0x35, 0x06))
                    if code in (0x15, 0x35):
                        self.assertLess(pc + 1 + jt, len(anweisungen))
                        self.assertLess(pc + 1 + jf, len(anweisungen))
                self.assertEqual(anweisungen[-1][0], 0x06)
        self.assertEqual(prueflauf.seccomp_programm("amd64"), prueflauf.seccomp_programm("x86_64"))
        self.assertEqual(prueflauf.seccomp_programm("arm64"), prueflauf.seccomp_programm("aarch64"))
        self.assertNotEqual(prueflauf.seccomp_programm("x86_64"), prueflauf.seccomp_programm("aarch64"))

    def test_u5a_seccomp_unbekannte_maschine_sandbox_fehlt(self):
        for maschine in ("riscv64", "i686", ""):
            with self.subTest(maschine=maschine), self.assertRaises(prueflauf._Fehler) as fehler:
                prueflauf.seccomp_programm(maschine)
            self.assertEqual(fehler.exception.grund, "sandbox_fehlt")
        with mock.patch.object(prueflauf.platform, "machine", return_value="riscv64"), self.assertRaises(prueflauf._Fehler) as fehler:
            with prueflauf._seccomp_fd():
                pass
        self.assertEqual(fehler.exception.grund, "sandbox_fehlt")

    def test_u5a_linux_werte_fest(self):
        self.assertEqual((prueflauf.LINUX_EAFNOSUPPORT, prueflauf.LINUX_ENOSYS, prueflauf.LINUX_AF_UNIX, prueflauf.LINUX_AF_INET, prueflauf.LINUX_AF_INET6,
                          prueflauf.LINUX_AF_VSOCK), (97, 38, 1, 2, 10, 40))
        for teil in ("socket.socket(1,", "socket.socket(2,", "socket.socket(10,", "socket.socket(40,", "fehler.errno == 97"):
            self.assertIn(teil, prueflauf.NETZ_PROBE)


class FdDurchreichen(U5aTest):
    def test_u5a_ohne_seccomp_unter_linux_sandbox_fehlt(self):
        for wert in ("linux", "wsl"):
            with self.subTest(betriebsart=wert), mock.patch.object(kern, "betriebsart", return_value=wert), \
                    mock.patch.object(prueflauf, "_wsl_ordner", return_value=[]):
                with self.assertRaises(prueflauf._Fehler) as fehler:
                    prueflauf.in_sandbox("bwrap", BEFEHL, CWD, SCHREIBEN, VERBOTEN)
                self.assertEqual(fehler.exception.grund, "sandbox_fehlt")
                argv = prueflauf.in_sandbox("bwrap", BEFEHL, CWD, SCHREIBEN, VERBOTEN, seccomp_fd=9)
                stelle = argv.index("--chdir")
                self.assertEqual(argv[stelle - 2:stelle], ["--seccomp", "9"])

    def test_u5a_wsl_mit_seccomp_beides(self):
        self.betrieb("wsl")
        with mock.patch.object(prueflauf, "_wsl_ordner", return_value=[Path("/mnt"), Path("/usr/lib/wsl")]):
            argv = prueflauf.in_sandbox("bwrap", BEFEHL, CWD, SCHREIBEN, VERBOTEN, seccomp_fd=11)
        self.assertIn(("--tmpfs", "/mnt"), paare(argv))
        self.assertIn(("--tmpfs", "/usr/lib/wsl"), paare(argv))
        stelle = argv.index("--chdir")
        self.assertEqual(argv[stelle - 2:stelle], ["--seccomp", "11"])

    def test_u5a_betriebsart_verweigert_sandbox_fehlt(self):
        with mock.patch.object(kern, "betriebsart", side_effect=kern.Verweigert("betriebsart_unbekannt")):
            for fd in (None, 9):
                with self.subTest(seccomp_fd=fd), self.assertRaises(prueflauf._Fehler) as fehler:
                    prueflauf.in_sandbox("bwrap", BEFEHL, CWD, SCHREIBEN, VERBOTEN, seccomp_fd=fd)
                self.assertEqual(fehler.exception.grund, "sandbox_fehlt")
            self.mkdtemp_ausweich()
            with mock.patch.object(prueflauf.subprocess, "run") as lauf:
                self.assertFalse(prueflauf.sandbox_pruefen("bwrap", self.temp))
            lauf.assert_not_called()

    def pruefe_fd(self, aufruf):
        self.assertEqual(len(aufruf["fds"]), 1)
        eintrag = aufruf["fds"][0]
        self.assertTrue(eintrag["fifo"])
        self.assertEqual(eintrag["inhalt"], prueflauf.seccomp_programm(platform.machine()))
        stelle = aufruf["argv"].index("--chdir")
        self.assertEqual(aufruf["argv"][stelle - 2:stelle], ["--seccomp", str(eintrag["fd"])])
        self.assertEqual(aufruf["kwargs"]["pass_fds"], (eintrag["fd"],))
        return eintrag

    def test_u5a_laufen_reicht_seccomp_durch(self):
        self.betrieb("wsl")
        with mock.patch.object(prueflauf, "_wsl_ordner", return_value=[]):
            spion = Spion()
            self.assertEqual(self.laufen("bwrap", spion)[0], "gruen")
            eintrag = self.pruefe_fd(spion.aufrufe[0])
            self.assertTrue(zu(eintrag["fd"], eintrag["kennung"]), "nach dem Lauf geschlossen")
            # Wirft das Starten, ist der fd trotzdem zu.
            shutil.rmtree(self.lauf_wurzel / "lauf")
            shutil.rmtree(self.home / "baum")
            spion = Spion(fehler=OSError("start"))
            with self.assertRaises(OSError):
                self.laufen("bwrap", spion)
            eintrag = self.pruefe_fd(spion.aufrufe[0])
            self.assertTrue(zu(eintrag["fd"], eintrag["kennung"]), "nach der Ausnahme geschlossen")

    def test_u5a_laufen_fd_zu_bei_stop_und_zeitlimit(self):
        self.betrieb("linux")
        schlafen = "import time; time.sleep(5)"
        spion = Spion(kind=schlafen)
        with mock.patch.object(kern, "stop_aktiv", return_value=True), self.assertRaises(kern.Verweigert) as fehler:
            self.laufen("bwrap", spion)
        self.assertEqual(fehler.exception.grund, "stop")
        eintrag = self.pruefe_fd(spion.aufrufe[0])
        self.assertTrue(zu(eintrag["fd"], eintrag["kennung"]), "nach STOP geschlossen")
        shutil.rmtree(self.lauf_wurzel / "lauf")
        shutil.rmtree(self.home / "baum")
        spion = Spion(kind=schlafen)
        ergebnis = self.laufen("bwrap", spion, zeitlimit=0)
        self.assertEqual(ergebnis[:2], ("fehler", "zeitlimit"))
        eintrag = self.pruefe_fd(spion.aufrufe[0])
        self.assertTrue(zu(eintrag["fd"], eintrag["kennung"]), "nach dem Zeitlimit geschlossen")

    def test_u5a_probe_je_lauf_eigener_fd(self):
        self.betrieb("linux")
        self.mkdtemp_ausweich()
        self.python_da()
        gesehen = []
        # U17c: Eine Pipe-Kennung (st_dev, st_ino) wird nach dem Schließen frei (macOS leitet st_ino aus der Kernadresse ab). Damit zwei
        # nacheinander erzeugte Pipes sicher unterscheidbar sind, hält der Test von jedem durchgereichten fd ein Duplikat bis zum Vergleich.
        # Eine wiederverwendete Pipe hätte dann dieselbe Kennung, eine neue zwingend eine andere.
        gehalten = []

        def halten(fd):
            gehalten.append(os.dup(fd))

        def schliessen():
            for fd in gehalten:
                os.close(fd)
        self.addCleanup(schliessen)
        innen = probe_lauf(ALLE_MARKEN, gesehen=gesehen)

        def lauf(argv, **kwargs):
            for fd in kwargs.get("pass_fds", ()):
                halten(fd)
            return innen(argv, **kwargs)
        with mock.patch.object(prueflauf.subprocess, "run", side_effect=lauf):
            self.assertTrue(prueflauf.sandbox_pruefen("bwrap", self.temp))
        self.assertEqual(len(gesehen), 2)
        self.assertEqual(len(gehalten), 2)
        eintraege = [self.pruefe_fd(aufruf) for aufruf in gesehen]
        for eintrag in eintraege:
            self.assertTrue(zu(eintrag["fd"], eintrag["kennung"]))
        self.assertNotEqual(eintraege[0]["kennung"], eintraege[1]["kennung"], "je Lauf eine eigene Pipe")


class Netzfall(U5aTest):
    def netz(self, marken, betrieb="linux", code=0, ausnahme=None, wsl=(), python=True):
        self.betrieb(betrieb)
        self.mkdtemp_ausweich()
        self.python_da(python)
        gesehen = []
        with mock.patch.object(prueflauf, "_wsl_ordner", return_value=[Path(p) for p in wsl]), \
                mock.patch.object(prueflauf.subprocess, "run", side_effect=probe_lauf(marken, code, ausnahme, gesehen)):
            ergebnis = prueflauf.sandbox_pruefen("bwrap", self.temp)
        return ergebnis, gesehen

    def test_u5a_netzfall_mit_wirkung_gruen(self):
        ergebnis, gesehen = self.netz(ALLE_MARKEN)
        self.assertTrue(ergebnis)
        self.assertEqual(len(gesehen), 2)
        self.assertEqual(befehl_von(gesehen[0]["argv"])[0], "/bin/sh", "die sh-Probe bleibt der erste Lauf")
        befehl = befehl_von(gesehen[1]["argv"])
        self.assertEqual(befehl[:6], ["/usr/bin/python3", *prueflauf.ISOLIERT, "-c", prueflauf.NETZ_PROBE])
        self.assertEqual(paare(gesehen[0]["argv"]), paare(gesehen[1]["argv"]), "dieselbe Sandbox")
        self.assertEqual(gesehen[0]["kwargs"]["env"], gesehen[1]["kwargs"]["env"])
        self.assertEqual(gesehen[0]["kwargs"]["timeout"], gesehen[1]["kwargs"]["timeout"])

    def test_u5a_netzfall_ohne_seccomp_rot(self):
        self.assertFalse(self.netz(("unix_ja", "inet6_gesperrt", "vsock_gesperrt", "fertig"))[0])

    def test_u5a_netzfall_ohne_unix_rot(self):
        self.assertFalse(self.netz(("inet_gesperrt", "inet6_gesperrt", "vsock_gesperrt", "fertig"))[0])

    def test_u5a_netzfall_vsock_offen_rot(self):
        ergebnis, gesehen = self.netz(("unix_ja", "inet_gesperrt", "inet6_gesperrt", "fertig"))
        self.assertFalse(ergebnis)
        self.assertEqual(len(gesehen), 2)

    def test_u5a_netzfall_wsl_sichtbar_rot(self):
        ergebnis, gesehen = self.netz((*ALLE_MARKEN, "wsl_sichtbar"), betrieb="wsl", wsl=("/mnt", "/usr/lib/wsl"))
        self.assertFalse(ergebnis)
        self.assertEqual(befehl_von(gesehen[1]["argv"])[-2:], ["/mnt", "/usr/lib/wsl"])
        self.assertIn(("--tmpfs", "/mnt"), paare(gesehen[1]["argv"]))
        # Gegenprobe: dieselben Ordner, leer, grün.
        self.assertTrue(self.netz(ALLE_MARKEN, betrieb="wsl", wsl=("/mnt", "/usr/lib/wsl"))[0])

    def test_u5a_netzfall_ohne_python_rot(self):
        ergebnis, gesehen = self.netz(ALLE_MARKEN, python=False)
        self.assertFalse(ergebnis)
        self.assertEqual(len(gesehen), 1)

    def test_u5a_netzfall_ohne_fertig_rot(self):
        self.assertFalse(self.netz(("unix_ja", "inet_gesperrt", "inet6_gesperrt", "vsock_gesperrt"))[0])

    def test_u5a_netzfall_lauf_scheitert_rot(self):
        ergebnis, gesehen = self.netz(ALLE_MARKEN, ausnahme=subprocess.TimeoutExpired(["python3"], 30))
        self.assertFalse(ergebnis)
        self.assertEqual(len(gesehen), 2)
        ergebnis, gesehen = self.netz(ALLE_MARKEN, code=1)
        self.assertFalse(ergebnis)
        self.assertEqual(len(gesehen), 2)


class NetzSkript(U5aTest):
    def skript(self, *wsl, vorspann=""):
        """`vorspann` (U17c): Code vor der Probe im selben Kind, etwa `FILTER_ATTRAPPE`."""
        frei = Path(tempfile.mkdtemp(dir=self.temp)).resolve()
        fertig = ECHT_RUN([sys.executable, *prueflauf.ISOLIERT, "-c", vorspann + prueflauf.NETZ_PROBE, str(frei), *wsl], capture_output=True, timeout=60,
                          stdin=subprocess.DEVNULL)
        self.assertEqual(fertig.returncode, 0, fertig.stderr)
        return {p.name for p in frei.iterdir()}

    def test_u5a_netz_probe_skript_wsl_fehler_sichtbar(self):
        leer = Path(tempfile.mkdtemp(dir=self.temp)).resolve()
        marken = self.skript(str(leer))
        self.assertIn("fertig", marken)
        self.assertNotIn("wsl_sichtbar", marken)
        marken = self.skript(str(self.temp / "fehlt"))
        self.assertIn("wsl_sichtbar", marken, "ein Fehler zählt als sichtbar")
        self.assertIn("fertig", marken, "kein Abbruch")
        voll = Path(tempfile.mkdtemp(dir=self.temp)).resolve()
        (voll / "C").mkdir()
        marken = self.skript(str(leer), str(voll))
        self.assertIn("wsl_sichtbar", marken)
        self.assertIn("fertig", marken)

    def test_u5a_netz_probe_skript_echt(self):
        """Ohne Filter ist die Probe rot: `socket(AF_INET)` gelingt (Linux) oder scheitert mit einem anderen errno als 97 (macOS, auch unter Seatbelt).
        U17c (Befund E, ML-3068/3069): Läuft die Suite selbst schon unter dem seccomp-Filter des Prüflaufs (Messlauf unter Linux und WSL, bwrap mit
        `seccomp_programm`), erbt das Kind ihn; dann muss die Probe genau die Wirkung des Filters zeigen (`ALLE_MARKEN`), `inet_gesperrt` ist dort das gewollte
        Ergebnis. Welcher Fall gilt, misst `aeusserer_filter` in diesem Prozess, nicht die Probe."""
        netz_probe_pruefen(self, self.skript(), aeusserer_filter())

    def test_s2_netz_probe_unter_filter_attrappe_zeigt_den_filter(self):
        """k2: Unter einem Filter wie dem des Prüflaufs (Attrappe: jede Familie außer `AF_UNIX` mit errno 97) schreibt die Probe genau `ALLE_MARKEN`, wie in
        ML-3068/3069 unter WSL gemessen; die Erwartung für diesen Fall nimmt das an, die ohne Filter weist es ab. Am alten Stand rot: Der Test kannte den
        äußeren Filter nicht (`vorspann`, `netz_probe_pruefen` fehlten) und erwartete immer `inet_gesperrt` nicht."""
        marken = self.skript(vorspann=FILTER_ATTRAPPE)
        self.assertEqual(marken, set(ALLE_MARKEN))
        netz_probe_pruefen(self, marken, True)
        with self.assertRaises(AssertionError):
            netz_probe_pruefen(self, marken, False)

    def test_s2_negativ_erwartung_bleibt_streng(self):
        """k2 (Negativtests): Keine Lockerung. Ohne äußeren Filter bleibt `inet_gesperrt` rot; unter dem Filter ist jede fehlende Marke rot (also auch eine
        Probe, die den Filter nicht sieht), ebenso eine fremde Marke oder ein fehlendes `fertig`. `aeusserer_filter` gilt nur unter Linux und nur bei errno 97."""
        faelle = ((set(ALLE_MARKEN), False), ({"unix_ja", "fertig"}, True), ({"unix_ja", "inet6_gesperrt", "vsock_gesperrt", "fertig"}, True),
                  ({*ALLE_MARKEN, "wsl_sichtbar"}, True), ({"unix_ja", "inet_gesperrt", "inet6_gesperrt", "vsock_gesperrt"}, True),
                  ({"unix_ja", "fertig", "fremd"}, False))
        for marken, gefiltert in faelle:
            with self.subTest(marken=sorted(marken), gefiltert=gefiltert), self.assertRaises(AssertionError):
                netz_probe_pruefen(self, marken, gefiltert)
        netz_probe_pruefen(self, {"unix_ja", "fertig"}, False)
        for plattform, fehler, erwartet in (("linux", OSError(97, "Address family not supported by protocol"), True), ("linux", OSError(1, "nein"), False),
                                            ("linux", None, False), ("darwin", OSError(97, "x"), False)):
            with self.subTest(plattform=plattform, fehler=repr(fehler)), mock.patch.object(sys, "platform", plattform), \
                    mock.patch.object(socket_modul(), "socket", side_effect=fehler, return_value=mock.MagicMock()):
                self.assertIs(aeusserer_filter(), erwartet)


def socket_modul():
    import socket
    return socket


# U17c (Befund E): Vorspann für die Probe, der den seccomp-Filter des Prüflaufs nachbildet: `socket` mit einer anderen Familie als AF_UNIX (1) scheitert mit
# EAFNOSUPPORT (97), wie `seccomp_programm` es unter Linux erzwingt. Nur im Kind dieses Tests.
FILTER_ATTRAPPE = """\
import socket as _s
_echt = _s.socket
class _Gefiltert(_echt):
    def __init__(self, family=-1, *args, **kwargs):
        if int(family) != 1:
            raise OSError(97, "Address family not supported by protocol")
        super().__init__(family, *args, **kwargs)
_s.socket = _Gefiltert
del _s, _echt, _Gefiltert
"""


def aeusserer_filter():
    """U17c (Befund E): Läuft dieser Prozess schon unter einem Filter wie dem des Prüflaufs? Unter Linux gibt es IPv4 immer; scheitert `socket(AF_INET)` dort
    mit EAFNOSUPPORT (97), weist ein seccomp-Filter die Familie ab (`seccomp_programm`), und jedes Kind erbt ihn. Auf anderen Systemen nie."""
    if not sys.platform.startswith("linux"):
        return False
    socket = socket_modul()
    try:
        socket.socket(prueflauf.LINUX_AF_INET, socket.SOCK_STREAM).close()
    except OSError as fehler:
        return fehler.errno == prueflauf.LINUX_EAFNOSUPPORT
    return False


def netz_probe_pruefen(test, marken, gefiltert):
    """U17c (Befund E): Erwartung an die echte Probe ohne Sandbox. Ohne äußeren Filter wie bisher: `fertig`, nie `inet_gesperrt`. Unter dem Filter des Prüflaufs
    genau dessen Wirkung (`ALLE_MARKEN`). Nie eine andere Marke als die der Probe."""
    test.assertIn("fertig", marken)
    test.assertFalse(marken - {"fertig", "unix_ja", "inet_gesperrt", "inet6_gesperrt", "vsock_gesperrt", "wsl_sichtbar"})
    if gefiltert:
        test.assertEqual(marken, set(ALLE_MARKEN), "unter dem Filter des Prüflaufs zeigt die Probe genau seine Wirkung")
    else:
        test.assertNotIn("inet_gesperrt", marken)


# --- U6c (Umzug WSL, M2 an org-v0.19.10) ------------------------------------
# k2: Unter WSL ließen sich die Ordner auflisten, die bwrap in einer Lesesperre für einen Einhängepunkt anlegt (`liste=offen` in
# test_pruefumgebung.ImPrueflauf), und die Probe prüfte nicht, ob die Socket-Ordner innen leer sind.

HEIM = Path("/w/heim")
FIRMA = HEIM / "firma"
UMGEBUNG = FIRMA / "laufzeit" / "pruefumgebung"
PLATZ = Path("/w/tmp/lauf")
PLATZ_MARKE = Path("/w/tmp/lauf.marke")


def rechte_und_ro(argv):
    """Die Paare (`--chmod <rechte> <pfad>` als (rechte, pfad)) und die Pfade von `--remount-ro`, in der Reihenfolge der Liste."""
    rechte = [(argv[i + 1], argv[i + 2]) for i in range(len(argv) - 2) if argv[i] == "--chmod"]
    ro = [argv[i + 1] for i in range(len(argv) - 1) if argv[i] == "--remount-ro"]
    return rechte, ro


class U6cListe(U5aTest):
    def sandbox(self, betrieb, schreiben, verboten, marke=None, lesbar=(), fd=7):
        self.betrieb(betrieb)
        with mock.patch.object(prueflauf, "_socket_ordner", return_value=[Path("/run"), Path("/tmp")]), \
                mock.patch.object(prueflauf, "_wsl_ordner", return_value=[Path("/mnt")]):
            return prueflauf.in_sandbox("bwrap", BEFEHL, PLATZ / "baum", schreiben, verboten, marke, lesbar, seccomp_fd=fd)

    def test_s2_liste_vorfahren_nur_durchquerbar(self):
        """Am alten Stand rot: Laufzeit, Firma und Home über der Prüfumgebung waren im tmpfs auflistbar und beschreibbar."""
        for betrieb in ("linux", "wsl"):
            with self.subTest(betrieb=betrieb):
                argv = self.sandbox(betrieb, [PLATZ], [HEIM, FIRMA], PLATZ_MARKE, [UMGEBUNG])
                rechte, ro = rechte_und_ro(argv)
                self.assertEqual(rechte, [("0111", str(FIRMA / "laufzeit")), ("0111", str(FIRMA)), ("0111", str(HEIM))])
                self.assertEqual(ro, [str(HEIM), str(FIRMA)])
                self.assertEqual(prueflauf.VORFAHR_RECHTE, "0111", "auch der Eigentümer darf nicht auflisten")
                # Reihenfolge: erst alle Einhängepunkte, dann die Rechte, dann nur lesend, zuletzt Filter und Ordner.
                letzter_bind = max(i for i, wort in enumerate(argv) if wort in ("--bind", "--ro-bind", "--tmpfs"))
                erste_rechte = argv.index("--chmod")
                self.assertLess(letzter_bind, erste_rechte)
                self.assertLess(max(i for i, w in enumerate(argv) if w == "--chmod"), argv.index("--remount-ro"))
                stelle = argv.index("--chdir")
                self.assertEqual(argv[stelle - 2:stelle], ["--seccomp", "7"])
                self.assertEqual(argv[stelle - 4:stelle - 2], ["--remount-ro", str(FIRMA)])

    def test_s2_negativ_eingehaengter_ordner_wird_nie_umgestellt(self):
        """Am alten Stand rot (keine Rechte gesetzt). Ein eingehängter Ordner liegt auf dem Rechner: Seine Rechte und die darin stellt die Sandbox nie um."""
        platz = FIRMA / "lauf"
        argv = self.sandbox("linux", [platz], [HEIM, FIRMA], FIRMA / "lauf.marke", [platz / "umgebung"])
        rechte, ro = rechte_und_ro(argv)
        self.assertEqual(rechte, [("0111", str(FIRMA)), ("0111", str(HEIM))])
        for pfad in (platz, platz / "umgebung", FIRMA / "lauf.marke"):
            self.assertNotIn(str(pfad), [p for _, p in rechte])
            self.assertNotIn(str(pfad), ro)
        self.assertEqual(ro, [str(HEIM), str(FIRMA)], "nur die tmpfs der Lesesperren, nie ein eingehängter Ordner")

    def test_s2_negativ_ohne_verschachtelung_wie_vorher(self):
        """Am alten Stand rot: `_verdeckte_vorfahren` fehlte. Liegt nichts in einer Lesesperre, bleibt die Liste ohne Rechte und ohne `--remount-ro`."""
        self.assertEqual(prueflauf._verdeckte_vorfahren([HEIM], [PLATZ, PLATZ_MARKE]), ([], []))
        self.assertEqual(prueflauf._verdeckte_vorfahren([], [PLATZ]), ([], []))
        argv = self.sandbox("wsl", [PLATZ], [HEIM], PLATZ_MARKE)
        self.assertEqual(rechte_und_ro(argv), ([], []))
        stelle = argv.index("--chdir")
        self.assertEqual(argv[stelle - 5:stelle - 2], ["--ro-bind", str(PLATZ_MARKE), str(PLATZ_MARKE)])

    def test_s2_firma_im_home_ohne_eigenen_einhaengepunkt(self):
        """Am alten Stand rot: Liegt COASE_HOME im Home, zeigte das tmpfs des Homes den Ordner der Firma. Das Home ist nur durchquerbar und nur lesend."""
        self.assertEqual(prueflauf._verdeckte_vorfahren([HEIM, FIRMA], [PLATZ]), ([HEIM], [HEIM]))
        argv = self.sandbox("wsl", [PLATZ], [HEIM, FIRMA])
        self.assertEqual(rechte_und_ro(argv), ([("0111", str(HEIM))], [str(HEIM)]))


class U6cSocketOrdner(U5aTest):
    def netz(self, marken, sockets):
        self.betrieb("linux")
        self.mkdtemp_ausweich()
        self.python_da()
        gesehen = []
        with mock.patch.object(prueflauf, "_socket_ordner", return_value=sockets), mock.patch.object(prueflauf, "_wsl_ordner", return_value=[]), \
                mock.patch.object(prueflauf.subprocess, "run", side_effect=probe_lauf(marken, gesehen=gesehen)):
            ergebnis = prueflauf.sandbox_pruefen("bwrap", self.temp)
        return ergebnis, gesehen

    def test_s2_negativ_socket_unter_run_sichtbar_rot(self):
        """Am alten Stand rot: Der Netzfall prüfte /run nicht; ein sichtbarer Socket dort (D-Bus, WSL-Interop) ließ die Probe grün."""
        ergebnis, gesehen = self.netz((*ALLE_MARKEN, "wsl_sichtbar"), [Path("/run")])
        self.assertFalse(ergebnis)
        self.assertEqual(len(gesehen), 2)
        self.assertEqual(befehl_von(gesehen[1]["argv"])[7:], ["/run"])
        self.assertIn(("--tmpfs", "/run"), paare(gesehen[1]["argv"]))
        # Gegenprobe: /run innen leer, grün.
        ergebnis, gesehen = self.netz(ALLE_MARKEN, [Path("/run")])
        self.assertTrue(ergebnis)
        self.assertEqual(befehl_von(gesehen[1]["argv"])[7:], ["/run"])

    def test_s2_socket_ordner_mit_einhaengepunkt_nicht_geprueft(self):
        """Am alten Stand rot (kein Socket-Ordner im Netzfall). Ein Socket-Ordner, in dem `frei` oder eine Lesesperre liegt, zeigt dort einen
        Einhängepunkt: Er fehlt in der Liste, /run bleibt, und die WSL-Ordner kommen danach."""
        self.betrieb("wsl")
        self.mkdtemp_ausweich()
        self.python_da()
        gesehen = []
        with mock.patch.object(prueflauf, "_socket_ordner", return_value=[Path("/run"), self.home.resolve().parent]), \
                mock.patch.object(prueflauf, "_wsl_ordner", return_value=[Path("/mnt")]), \
                mock.patch.object(prueflauf.subprocess, "run", side_effect=probe_lauf(ALLE_MARKEN, gesehen=gesehen)):
            self.assertTrue(prueflauf.sandbox_pruefen("bwrap", self.temp))
        self.assertEqual(befehl_von(gesehen[1]["argv"])[7:], ["/run", "/mnt"])


class U6cProbe(U5aTest):
    """U6c, Nachbesserung Runde 1: Die Probe hat unter bwrap immer einen Einhängepunkt in einer Lesesperre, also `--chmod` und `--remount-ro`, und der
    Netzfall prüft das Auflisten des Ordners darüber (VORFAHR_DATEI, VORFAHR_OFFEN). `frei` und die Marke liegen nie unter /dev."""

    def probe(self, marken=ALLE_MARKEN):
        self.betrieb("linux")
        self.mkdtemp_ausweich()
        self.python_da()
        gesehen, dateien = [], []
        innen = probe_lauf(marken, gesehen=gesehen)

        def lauf(argv, **kwargs):
            befehl = befehl_von(argv)
            if befehl[0] != "/bin/sh":
                pfad = Path(befehl[6]) / prueflauf.VORFAHR_DATEI
                dateien.append(json.loads(pfad.read_text(encoding="utf-8")) if pfad.exists() else None)
            return innen(argv, **kwargs)
        with mock.patch.object(prueflauf, "_socket_ordner", return_value=[]), mock.patch.object(prueflauf, "_wsl_ordner", return_value=[]), \
                mock.patch.object(prueflauf.subprocess, "run", side_effect=lauf):
            ergebnis = prueflauf.sandbox_pruefen("bwrap", self.temp)
        return ergebnis, gesehen, dateien

    def ausweich(self):
        ordner = Path(ECHT_MKDTEMP(prefix="coase-ausweich-", **prueflauf._temp_ort())).resolve()
        self.addCleanup(shutil.rmtree, ordner, ignore_errors=True)
        return ordner

    def test_s2_probe_hat_immer_verschachtelung(self):
        """Am alten Stand rot: Lag COASE_HOME nicht im Home, hatte die Probe keinen Einhängepunkt in einer Lesesperre, also weder `--chmod` noch
        `--remount-ro`; ein bwrap ohne diese Optionen bestand sie."""
        ergebnis, gesehen, dateien = self.probe()
        self.assertTrue(ergebnis)
        self.assertEqual(len(gesehen), 2)
        self.assertEqual(len(dateien), 1)
        self.assertIsNotNone(dateien[0], "der Netzfall bekommt Vorfahr und Ordner darin")
        vorfahr, innen = Path(dateien[0]["vorfahr"]), Path(dateien[0]["innen"])
        self.assertEqual(innen, vorfahr / "innen")
        self.assertTrue(any(vorfahr.is_relative_to(p) and vorfahr != p for p in prueflauf._gesperrt_lesen()), "in einer Lesesperre")
        self.assertFalse(prueflauf._unter_geraeten(vorfahr))
        for eintrag in gesehen:
            argv = eintrag["argv"]
            rechte, ro = rechte_und_ro(argv)
            with self.subTest(lauf=befehl_von(argv)[0]):
                self.assertIn((prueflauf.VORFAHR_RECHTE, str(vorfahr)), rechte)
                self.assertTrue(ro, "die tmpfs der Lesesperre nur lesend")
                self.assertTrue(all(any(Path(r) == p for p in prueflauf._gesperrt_lesen()) for r in ro))
                self.assertIn(("--ro-bind", str(innen)), paare(argv))
                self.assertLess(max(i for i, w in enumerate(argv) if w == "--remount-ro"), argv.index("--seccomp"))
        self.assertFalse(vorfahr.exists(), "aufgeräumt")

    def test_s2_negativ_probe_vorfahr_offen_rot(self):
        """Am alten Stand rot: Der Netzfall prüfte das Auflisten nicht; ein auflistbarer Vorfahr ließ die Probe grün."""
        ergebnis, gesehen, _ = self.probe((*ALLE_MARKEN, prueflauf.VORFAHR_OFFEN))
        self.assertFalse(ergebnis)
        self.assertEqual(len(gesehen), 2)
        self.assertTrue(self.probe()[0], "Gegenprobe: ohne Befund grün")

    def test_s2_netz_probe_skript_vorfahr(self):
        """Am alten Stand rot: Das Skript kannte VORFAHR_DATEI nicht. Ohne Sandbox (hier) ist jeder Vorfahr offen: auflistbar oder seine Rechte änderbar;
        ebenso ein fehlender Ordner darin und eine kaputte Datei. Ohne Datei prüft es nichts davon."""
        self.assertIn(prueflauf.VORFAHR_DATEI, prueflauf.NETZ_PROBE)

        def skript(daten):
            frei = Path(tempfile.mkdtemp(dir=self.temp)).resolve()
            if daten is not None:
                (frei / prueflauf.VORFAHR_DATEI).write_text(daten if isinstance(daten, str) else json.dumps(daten), encoding="utf-8")
            fertig = ECHT_RUN([sys.executable, *prueflauf.ISOLIERT, "-c", prueflauf.NETZ_PROBE, str(frei)], capture_output=True, timeout=60,
                              stdin=subprocess.DEVNULL)
            self.assertEqual(fertig.returncode, 0, fertig.stderr)
            return {p.name for p in frei.iterdir()}

        vorfahr = Path(tempfile.mkdtemp(dir=self.temp)).resolve()
        (vorfahr / "innen").mkdir()
        self.addCleanup(os.chmod, vorfahr, 0o755)
        gesperrt = Path(tempfile.mkdtemp(dir=self.temp)).resolve()
        (gesperrt / "innen").mkdir()
        os.chmod(gesperrt, 0o111)
        self.addCleanup(os.chmod, gesperrt, 0o755)
        faelle = {"auflistbar": {"vorfahr": str(vorfahr), "innen": str(vorfahr / "innen")},
                  "nur durchquerbar, Rechte änderbar": {"vorfahr": str(gesperrt), "innen": str(gesperrt / "innen")},
                  "Ordner darin fehlt": {"vorfahr": str(vorfahr), "innen": str(vorfahr / "fehlt")},
                  "kaputt": "{kein json", "ohne Schlüssel": {"vorfahr": str(vorfahr)}}
        for name, daten in faelle.items():
            with self.subTest(fall=name):
                marken = skript(daten)
                self.assertIn(prueflauf.VORFAHR_OFFEN, marken)
                self.assertIn("fertig", marken, "kein Abbruch")
        marken = skript(None)
        self.assertNotIn(prueflauf.VORFAHR_OFFEN, marken)
        self.assertIn("fertig", marken)

    def test_s3_probe_frei_nie_unter_dev(self):
        """Am alten Stand rot: `frei` und die Marke lagen im übergebenen Temp, auch unter /dev. Gemessen mit `prueflauf.GERAETE` auf dem Temp dieses Tests."""
        aus = self.ausweich()
        with mock.patch.object(prueflauf, "GERAETE", self.temp), mock.patch.object(prueflauf, "TEMP_AUSWEICH", aus):
            ergebnis, gesehen, _ = self.probe()
        self.assertTrue(ergebnis)
        for eintrag in gesehen:
            argv = eintrag["argv"]
            ziele = [argv[i + 2] for i in range(len(argv) - 2) if argv[i] in ("--bind", "--ro-bind") and argv[i + 1:i + 3] != ["/", "/"]]
            with self.subTest(lauf=befehl_von(argv)[0]):
                self.assertTrue(ziele)
                self.assertFalse([z for z in ziele if Path(z).is_relative_to(self.temp)], "nichts aus dem Temp unter GERAETE")
        frei = Path(befehl_von(gesehen[0]["argv"])[4])
        self.assertEqual(frei.parent, aus)
        self.assertEqual(list(self.temp.iterdir()), [])

    def test_s3_negativ_probe_ohne_ort_ausserhalb_dev_rot(self):
        """Am alten Stand rot: Die Probe lief auch, wenn es für `frei` oder den Einhängepunkt keinen Ort außerhalb von /dev gab. Jetzt rot, ohne Lauf."""
        self.betrieb("linux")
        self.mkdtemp_ausweich()
        heim_innen = self.home / "heim"
        heim_innen.mkdir()
        heim_aussen = self.ausweich()
        aus = self.ausweich()
        for name, ausweich, heim in (("kein Ausweich für frei", self.home / "fehlt", heim_aussen),
                                     ("keine Lesesperre außerhalb", aus, heim_innen)):
            with self.subTest(fall=name), mock.patch.object(prueflauf, "GERAETE", self.home), mock.patch.object(prueflauf, "TEMP_AUSWEICH", ausweich), \
                    mock.patch.object(prueflauf.Path, "home", return_value=heim), mock.patch.object(prueflauf.subprocess, "run") as lauf:
                self.assertFalse(prueflauf.sandbox_pruefen("bwrap", self.temp))
                lauf.assert_not_called()
            self.assertEqual([p.name for p in self.home.iterdir() if p.name.startswith("coase-probe-")], [], "aufgeräumt")
            self.assertEqual(list(aus.iterdir()), [], "aufgeräumt")
        # Gegenprobe: Lesesperre außerhalb, dort liegt der Einhängepunkt.
        with mock.patch.object(prueflauf, "GERAETE", self.home), mock.patch.object(prueflauf, "TEMP_AUSWEICH", aus), \
                mock.patch.object(prueflauf.Path, "home", return_value=heim_aussen):
            ergebnis, _, dateien = self.probe()
        self.assertTrue(ergebnis)
        self.assertEqual(Path(dateien[0]["vorfahr"]).parent, heim_aussen)
        self.assertEqual(list(heim_aussen.iterdir()), [], "aufgeräumt")


class U6cEintrag107:  # S-1486: liest private Entscheidung, läuft in internes Dokument
    def test_s4_eintrag_107_wsl_ohne_apparmor(self):
        """Am alten Stand rot: Eintrag 107 nannte nicht, dass AppArmor in WSL nicht aktiv ist. Der Text oben bleibt (nur angehängt)."""
        from hilfe import PLATTFORMEN_ORDNER
        text = (PLATTFORMEN_ORDNER.parent / "decisions" / "2026-12-10-107-apparmor-ausnahme-bwrap.md").read_text(encoding="utf-8")
        kopf, trenner, nachtrag = text.partition("\n## Nachtrag (2026-12-11, U6c): nur angehängt, der Text oben bleibt\n")
        self.assertTrue(trenner, "Nachtrag fehlt")
        self.assertTrue(kopf.startswith("# 2026-12-10-107 · AppArmor-Ausnahme nur für /usr/bin/bwrap (Umzug WSL, Frage 13)\n"))
        self.assertIn("Lockert: ja.", kopf)
        self.assertIn("Entscheider: Gruender · 2026-12-10.", kopf)
        self.assertIn("**In WSL ist AppArmor nicht aktiv.**", nachtrag)
        self.assertIn("Die Ausnahme greift erst bei nativem Linux", nachtrag)
        self.assertNotIn("\nLockert:", nachtrag, "der Nachtrag ändert die Angabe oben nicht")


if __name__ == "__main__":
    unittest.main()
