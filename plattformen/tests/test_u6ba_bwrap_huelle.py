"""U6ba (Umzug WSL, Gutachten v2 Abschnitt 4, Story U6, Teil b, erster Schnitt): Ein Prüflauf in einer bwrap-Hülle ist `sandbox_fehlt`.

Läuft die Plattform unter `linux` oder `wsl` schon in einem bwrap (PID 1 des eigenen Namensraums heißt `bwrap`, `_in_bwrap_huelle`), startet sie kein zweites:
`in_sandbox("bwrap", …)` wirft `sandbox_fehlt`, die Probe ist rot, `_laufen` startet nichts (Entscheidung Gruender 10.12., bis verschachteltes bwrap gemessen ist).
Dazu der PTY-Weg unter bwrap als Argumentliste (eigenes `/dev`, neue Session, kein Terminal an stdin). Kein Test startet ein echtes bwrap oder liest das
echte `/proc`: `prueflauf.PROC` ist ein falscher Baum in einem Temp-Ordner, `Popen` und `subprocess.run` sind ersetzt (Muster `Spion` und `probe_lauf` aus
tests/test_u5a_bwrap_wsl.py, hier kopiert). `kern.betriebsart` setzt jeder Test selbst. Die echten Linux-Fälle folgen in U6bb (OFFEN.md, U6b)."""
import errno
import inspect
import os
import shutil
import stat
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
ECHT_MKDTEMP = tempfile.mkdtemp
BEFEHL = ["python3", "-m", "unittest"]
CWD = Path("/w/lauf/baum")
SCHREIBEN = [Path("/w/lauf")]
VERBOTEN = [Path("/w/heim")]
MARKE = Path("/w/lauf.marke")
ALLE_MARKEN = ("unix_ja", "inet_gesperrt", "inet6_gesperrt", "vsock_gesperrt", "fertig")


def befehl_von(argv):
    return argv[argv.index("--") + 1:]


def lesen_bis_eof(fd):
    teile = []
    while True:
        stueck = os.read(fd, 4096)
        if not stueck:
            return b"".join(teile)
        teile.append(stueck)


class Spion:
    """Ersatz für `subprocess.Popen` (Muster aus test_u5a_bwrap_wsl.py): hält Argumente, Schlüsselwörter und je durchgereichtem fd Kennung und Inhalt fest,
    dazu, ob stdout eine gewöhnliche Datei und kein Terminal ist (beim Start gelesen, danach ist die Datei zu). Startet dann ein harmloses echtes Kind mit
    denselben Schlüsselwörtern."""

    def __init__(self, kind="pass"):
        self.kind, self.aufrufe = kind, []

    def __call__(self, argv, **kwargs):
        fds = []
        for fd in kwargs.get("pass_fds", ()):
            st = os.fstat(fd)
            fds.append({"fd": fd, "kennung": (st.st_dev, st.st_ino), "fifo": stat.S_ISFIFO(st.st_mode), "inhalt": lesen_bis_eof(fd)})
        ausgabe = kwargs.get("stdout")
        nummer = ausgabe.fileno() if hasattr(ausgabe, "fileno") else None
        self.aufrufe.append({"argv": list(argv), "kwargs": dict(kwargs), "fds": fds,
                             "stdout_datei": nummer is not None and stat.S_ISREG(os.fstat(nummer).st_mode),
                             "stdout_tty": nummer is not None and os.isatty(nummer)})
        return ECHT_POPEN([sys.executable, "-c", self.kind], **kwargs)


def probe_lauf(marken, code=0, gesehen=None):
    """Ersatz für `subprocess.run` in der Probe (Muster aus test_u5a_bwrap_wsl.py): Die sh-Probe besteht, der Netzfall schreibt `marken` und endet mit `code`."""
    def lauf(argv, **kwargs):
        for fd in kwargs.get("pass_fds", ()):
            lesen_bis_eof(fd)
        befehl = befehl_von(argv)
        if gesehen is not None:
            gesehen.append(list(argv))
        if befehl[0] == "/bin/sh":
            frei = Path(befehl[4])
            (frei / "frei").write_text("ja\n", encoding="utf-8")
            (frei / "signal_gesperrt").write_text("ja\n", encoding="utf-8")
            return subprocess.CompletedProcess(argv, 0, b"", b"")
        frei = Path(befehl[6])
        for name in marken:
            (frei / name).write_text("ja\n", encoding="utf-8")
        return subprocess.CompletedProcess(argv, code, b"", b"")
    return lauf


class U6baTest(FirmaTest):
    def setUp(self):
        super().setUp()
        self.temp = self.home / "probe-temp"
        self.temp.mkdir()
        self.nummer = 0
        # Nie das echte /proc: Bis ein Test es selbst setzt, zeigt PROC auf einen Ort, den es nicht gibt.
        self.patch(prueflauf, "PROC", self.temp / "kein-proc")

    def patch(self, ziel, name, wert=None, **kwargs):
        patcher = mock.patch.object(ziel, name, wert, **kwargs) if wert is not None else mock.patch.object(ziel, name, **kwargs)
        ergebnis = patcher.start()
        self.addCleanup(patcher.stop)
        return ergebnis

    def betrieb(self, wert):
        self.patch(kern, "betriebsart", return_value=wert)

    def falsches_proc(self, comm):
        """Ein falscher `/proc`-Baum mit `1/comm` = `comm` (Bytes). Liefert den Ordner `proc`."""
        proc = Path(ECHT_MKDTEMP(dir=self.temp)).resolve() / "proc"
        (proc / "1").mkdir(parents=True)
        (proc / "1" / "comm").write_bytes(comm)
        return proc

    def proc_setzen(self, comm):
        """`prueflauf.PROC` auf einen falschen Baum: `comm` Bytes, oder None für einen Ort ohne `/proc`."""
        proc = self.falsches_proc(comm) if comm is not None else Path(ECHT_MKDTEMP(dir=self.temp)).resolve() / "proc"
        self.patch(prueflauf, "PROC", proc)
        return proc

    def mkdtemp_ausweich(self):
        """Unter einer äußeren Sandbox ist /tmp nicht beschreibbar: Dann weicht nur der Ort aus, die Probe fragt weiter dir="/tmp" an."""
        def mkdtemp(*args, **kwargs):
            if kwargs.get("dir") == "/tmp":
                try:
                    return ECHT_MKDTEMP(*args, **kwargs)
                except OSError:
                    return ECHT_MKDTEMP(*args, **{**kwargs, "dir": str(self.temp)})
            return ECHT_MKDTEMP(*args, **kwargs)
        self.patch(prueflauf.tempfile, "mkdtemp", side_effect=mkdtemp)

    def python_da(self):
        echt = shutil.which

        def which(name, *args, **kwargs):
            if name == "python3":
                return "/usr/bin/python3"
            if name == "bwrap":
                return None
            return echt(name, *args, **kwargs)
        self.patch(prueflauf.shutil, "which", side_effect=which)

    def laufen(self, art, spion, zeitlimit=30):
        """`_laufen` mit eigenem `platz` je Aufruf. U6c (k3): `platz` liegt, wo der Prüflauf sein Temp anlegt (`prueflauf._temp_ort`), also nie unter /dev,
        auch wenn das Temp dieses Tests dort liegt (Lauf im RAM, TMPDIR in /dev/shm)."""
        self.nummer += 1
        wurzel = Path(ECHT_MKDTEMP(prefix="coase-prueflauf-", **prueflauf._temp_ort())).resolve()
        self.addCleanup(shutil.rmtree, wurzel, ignore_errors=True)
        platz = wurzel / "lauf" / f"p{self.nummer}"
        platz.mkdir(parents=True)
        baum = self.home / f"baum{self.nummer}"
        baum.mkdir()
        with mock.patch.object(prueflauf.subprocess, "Popen", side_effect=spion):
            return prueflauf._laufen(art, BEFEHL, baum, platz, zeitlimit)

    def huelle_spion(self):
        """`_in_bwrap_huelle` mit `wraps`: Die echte Erkennung läuft, die Aufrufe werden gezählt."""
        return self.patch(prueflauf, "_in_bwrap_huelle", wraps=prueflauf._in_bwrap_huelle)

    def ordner_fest(self):
        self.patch(prueflauf, "_socket_ordner", return_value=[Path("/run"), Path("/tmp")])
        self.patch(prueflauf, "_wsl_ordner", return_value=[Path("/mnt"), Path("/usr/lib/wsl")])


# --- k1: Erkennung ------------------------------------------------------------

class Erkennung(U6baTest):
    def test_u6ba_init_bwrap_ist_huelle(self):
        """Am alten Stand rot: `_in_bwrap_huelle` fehlte."""
        self.betrieb("linux")
        for comm in (b"bwrap\n", b"bwrap"):
            with self.subTest(comm=comm):
                proc = self.falsches_proc(comm)
                self.assertIs(prueflauf._in_bwrap_huelle(proc), True)
                with mock.patch.object(prueflauf, "PROC", proc):
                    self.assertIs(prueflauf._in_bwrap_huelle(), True)

    def test_u6ba_anderer_init_keine_huelle(self):
        """Am alten Stand rot: `_in_bwrap_huelle` fehlte. Genau `bwrap`, nur ein abschließender Umbruch zählt nicht."""
        self.betrieb("linux")
        for comm in (b"systemd\n", b"init\n", b"python3\n", b"docker-init\n", b"bwrapx\n", b" bwrap\n", b"BWRAP\n", b""):
            with self.subTest(comm=comm):
                self.assertIs(prueflauf._in_bwrap_huelle(self.falsches_proc(comm)), False)

    def test_u6ba_ohne_proc_keine_huelle(self):
        """Am alten Stand rot: `_in_bwrap_huelle` fehlte. Ohne `/proc` (etwa macOS) gibt es keine bwrap-Hülle."""
        self.betrieb("linux")
        wurzel = Path(ECHT_MKDTEMP(dir=self.temp)).resolve()
        ohne_proc = wurzel / "proc"
        ohne_eins = wurzel / "leer" / "proc"
        ohne_eins.mkdir(parents=True)
        ohne_comm = wurzel / "ohne-comm" / "proc"
        (ohne_comm / "1").mkdir(parents=True)
        for name, proc in (("proc fehlt", ohne_proc), ("1 fehlt", ohne_eins), ("comm fehlt", ohne_comm)):
            with self.subTest(fall=name):
                self.assertIs(prueflauf._in_bwrap_huelle(proc), False)

    def test_u6ba_unlesbar_ist_huelle(self):
        """Am alten Stand rot: `_in_bwrap_huelle` fehlte. Jeder andere Lesefehler zählt als Hülle (fail-closed)."""
        self.betrieb("linux")
        ordner = Path(ECHT_MKDTEMP(dir=self.temp)).resolve() / "proc"
        (ordner / "1" / "comm").mkdir(parents=True)
        with self.subTest(fall="comm ist ein Ordner"):
            self.assertIs(prueflauf._in_bwrap_huelle(ordner), True)
        for name, fehler in (("PermissionError", PermissionError(errno.EACCES, "verweigert")), ("OSError EIO", OSError(errno.EIO, "eio"))):
            with self.subTest(fall=name):
                proc = self.falsches_proc(b"systemd\n")
                with mock.patch.object(prueflauf.Path, "read_bytes", side_effect=fehler):
                    self.assertIs(prueflauf._in_bwrap_huelle(proc), True)

    def test_u6ba_proc_zur_laufzeit(self):
        """Am alten Stand rot: `_in_bwrap_huelle` fehlte. PROC wird beim Aufruf gelesen, und es gibt keinen Cache."""
        self.betrieb("linux")
        proc = self.proc_setzen(b"systemd\n")
        self.assertIs(prueflauf._in_bwrap_huelle(), False)
        (proc / "1" / "comm").write_bytes(b"bwrap\n")
        self.assertIs(prueflauf._in_bwrap_huelle(), True, "kein Cache")
        anders = self.falsches_proc(b"systemd\n")
        with mock.patch.object(prueflauf, "PROC", anders):
            self.assertIs(prueflauf._in_bwrap_huelle(), False, "PROC nach dem Import ersetzt wirkt")


# --- k2/k4: in_sandbox ---------------------------------------------------------

class InSandbox(U6baTest):
    def test_u6ba_linux_und_wsl_in_der_huelle_sandbox_fehlt(self):
        """Am alten Stand rot: Mit seccomp-fd lieferte `in_sandbox` eine Liste für ein verschachteltes bwrap."""
        self.ordner_fest()
        self.proc_setzen(b"bwrap\n")
        for betrieb in ("linux", "wsl"):
            for fd in (None, 7):
                for marke in (None, MARKE):
                    with self.subTest(betrieb=betrieb, seccomp_fd=fd, marke=marke), mock.patch.object(kern, "betriebsart", return_value=betrieb):
                        with self.assertRaises(prueflauf._Fehler) as fehler:
                            prueflauf.in_sandbox("bwrap", BEFEHL, CWD, SCHREIBEN, VERBOTEN, marke, seccomp_fd=fd)
                        self.assertEqual(fehler.exception.grund, "sandbox_fehlt")

    def test_u6ba_ausserhalb_der_huelle_wie_vorher(self):
        """Am alten Stand rot: Die Erkennung fehlte. Außerhalb einer Hülle ist die Liste Zeichen für Zeichen dieselbe wie ohne `/proc`."""
        self.ordner_fest()
        systemd = self.falsches_proc(b"systemd\n")
        ohne = Path(ECHT_MKDTEMP(dir=self.temp)).resolve() / "proc"
        spion = self.huelle_spion()
        for betrieb in ("linux", "wsl"):
            for marke in (None, MARKE):
                with self.subTest(betrieb=betrieb, marke=marke), mock.patch.object(kern, "betriebsart", return_value=betrieb):
                    spion.reset_mock()
                    with mock.patch.object(prueflauf, "PROC", systemd):
                        mit = prueflauf.in_sandbox("bwrap", BEFEHL, CWD, SCHREIBEN, VERBOTEN, marke, seccomp_fd=7)
                    with mock.patch.object(prueflauf, "PROC", ohne):
                        vorher = prueflauf.in_sandbox("bwrap", BEFEHL, CWD, SCHREIBEN, VERBOTEN, marke, seccomp_fd=7)
                    self.assertEqual(mit, vorher)
                    self.assertEqual(befehl_von(mit), BEFEHL)
                    self.assertEqual(spion.call_count, 2, "die Erkennung wird gefragt")

    def test_u6ba_macos_seatbelt_und_unbekannt_fragen_nicht(self):
        """Am alten Stand rot: `_in_bwrap_huelle` fehlte. Unter macOS, bei Seatbelt und bei unbekannter Betriebsart wird nie gefragt."""
        self.ordner_fest()
        bwrap = self.falsches_proc(b"bwrap\n")
        ohne = Path(ECHT_MKDTEMP(dir=self.temp)).resolve() / "proc"
        spion = self.huelle_spion()
        with mock.patch.object(kern, "betriebsart", return_value="macos"):
            with mock.patch.object(prueflauf, "PROC", bwrap):
                mit = prueflauf.in_sandbox("bwrap", BEFEHL, CWD, SCHREIBEN, VERBOTEN, MARKE)
            with mock.patch.object(prueflauf, "PROC", ohne):
                vorher = prueflauf.in_sandbox("bwrap", BEFEHL, CWD, SCHREIBEN, VERBOTEN, MARKE)
        self.assertEqual(mit, vorher, "macos: Liste wie ohne /proc")
        with mock.patch.object(prueflauf, "PROC", bwrap):
            mit = prueflauf.in_sandbox("seatbelt", BEFEHL, CWD, SCHREIBEN, VERBOTEN)
        with mock.patch.object(prueflauf, "PROC", ohne):
            vorher = prueflauf.in_sandbox("seatbelt", BEFEHL, CWD, SCHREIBEN, VERBOTEN)
        self.assertEqual(mit, vorher, "Seatbelt: Liste wie ohne /proc")
        self.assertEqual(mit[:2], [prueflauf.SANDBOX_EXEC, "-p"])
        with mock.patch.object(kern, "betriebsart", side_effect=kern.Verweigert("betriebsart_unbekannt")), \
                mock.patch.object(prueflauf, "PROC", bwrap):
            for fd in (None, 7):
                with self.subTest(seccomp_fd=fd), self.assertRaises(prueflauf._Fehler) as fehler:
                    prueflauf.in_sandbox("bwrap", BEFEHL, CWD, SCHREIBEN, VERBOTEN, seccomp_fd=fd)
                self.assertEqual(fehler.exception.grund, "sandbox_fehlt")
        spion.assert_not_called()


# --- k2: Lauf und Sandbox der Prüfung -----------------------------------------

class Laufen(U6baTest):
    def test_u6ba_laufen_in_der_huelle_startet_nichts(self):
        """Am alten Stand rot: `_laufen` startete ein verschachteltes bwrap."""
        self.betrieb("linux")
        self.proc_setzen(b"bwrap\n")
        spion = Spion()
        suche = self.patch(prueflauf, "_nachlauf_bwrap", return_value="")
        with self.assertRaises(prueflauf._Fehler) as fehler:
            self.laufen("bwrap", spion)
        self.assertEqual(fehler.exception.grund, "sandbox_fehlt")
        self.assertEqual(spion.aufrufe, [], "Popen nie gerufen")
        suche.assert_not_called()

    def test_u6ba_sandbox_der_pruefung_fehlt(self):
        """Am alten Stand rot: Die Probe startete in der Hülle ein bwrap (`subprocess.run`)."""
        self.betrieb("linux")
        self.proc_setzen(b"bwrap\n")
        self.mkdtemp_ausweich()
        self.patch(prueflauf, "sandbox_art", return_value="bwrap")
        lauf = self.patch(prueflauf.subprocess, "run", side_effect=probe_lauf(ALLE_MARKEN))
        pruefen = self.patch(prueflauf, "sandbox_pruefen", wraps=prueflauf.sandbox_pruefen)
        sandbox = prueflauf._Sandbox(self.temp)
        self.assertEqual(sandbox.art, "bwrap")
        self.assertIs(sandbox(), False)
        self.assertIs(sandbox(), False)
        pruefen.assert_called_once_with("bwrap", self.temp)
        lauf.assert_not_called()


# --- k2: Probe ----------------------------------------------------------------

class Probe(U6baTest):
    def test_u6ba_probe_in_der_huelle_rot(self):
        """Am alten Stand rot: Die Probe startete in der Hülle die sh-Probe in einem neuen bwrap."""
        self.mkdtemp_ausweich()
        self.python_da()
        self.ordner_fest()
        self.proc_setzen(b"bwrap\n")
        for betrieb in ("linux", "wsl"):
            with self.subTest(betrieb=betrieb), mock.patch.object(kern, "betriebsart", return_value=betrieb), \
                    mock.patch.object(prueflauf.subprocess, "run", side_effect=probe_lauf(ALLE_MARKEN)) as lauf, \
                    mock.patch.object(prueflauf, "_nachlauf_probe", return_value=True) as nachlauf:
                self.assertIs(prueflauf.sandbox_pruefen("bwrap", self.temp), False)
                lauf.assert_not_called()
                nachlauf.assert_not_called()
                self.assertEqual([p.name for p in self.temp.iterdir() if p.name.startswith(("probe-", "coase-probe-"))], [], "unter temp aufgeräumt")
                self.assertEqual([p.name for p in self.home.iterdir() if p.name.startswith("coase-probe-")], [], "unter COASE_HOME aufgeräumt")

    def test_u6ba_probe_ausserhalb_wie_vorher(self):
        """Am alten Stand rot: Die Erkennung fehlte. Außerhalb einer Hülle ist die Probe wie in U5a/U6a grün, mit genau zwei Läufen."""
        self.betrieb("linux")
        self.mkdtemp_ausweich()
        self.python_da()
        self.proc_setzen(b"systemd\n")
        spion = self.huelle_spion()
        gesehen = []
        with mock.patch.object(prueflauf.subprocess, "run", side_effect=probe_lauf(ALLE_MARKEN, gesehen=gesehen)), \
                mock.patch.object(prueflauf, "_nachlauf_probe", return_value=True) as nachlauf:
            self.assertIs(prueflauf.sandbox_pruefen("bwrap", self.temp), True)
        self.assertEqual(len(gesehen), 2)
        self.assertEqual(befehl_von(gesehen[0])[0], "/bin/sh", "erst die sh-Probe")
        self.assertEqual(befehl_von(gesehen[1])[0], "/usr/bin/python3", "dann der Netzfall")
        nachlauf.assert_called_once()
        self.assertEqual(spion.call_count, 2, "je Start in der Probe gefragt")


# --- k3: PTY unter bwrap (Argumentliste) ---------------------------------------

class Pty(U6baTest):
    def test_u6ba_eigenes_dev_und_neue_session(self):
        """Am alten Stand rot: Die Erkennung fehlte (die Liste selbst war schon so). Kein Terminal des Benutzers ist im Lauf erreichbar: eigenes `/dev` nach der
        Wurzel, kein späteres Einbinden nach `/dev`, neue Session, stdin aus /dev/null, Ausgabe in eine Datei."""
        self.betrieb("linux")
        self.proc_setzen(b"systemd\n")
        self.patch(prueflauf, "_nachlauf", return_value=None)
        spion_huelle = self.huelle_spion()
        spion = Spion()
        self.assertEqual(self.laufen("bwrap", spion)[0], "gruen")
        self.assertEqual(spion_huelle.call_count, 1)
        self.assertEqual(len(spion.aufrufe), 1)
        aufruf = spion.aufrufe[0]
        argv = aufruf["argv"]
        vor = argv[:argv.index("--")]
        self.assertEqual(vor.count("--dev"), 1, "genau ein --dev")
        stelle = vor.index("--dev")
        self.assertEqual(vor[stelle + 1], "/dev")
        wurzel = next(i for i in range(len(vor) - 2) if vor[i:i + 3] == ["--ro-bind", "/", "/"])
        self.assertLess(wurzel, stelle, "--dev /dev nach --ro-bind / /")
        self.assertIn("--new-session", vor)
        self.assertIn("--unshare-all", vor)
        self.assertNotIn("--dev-bind", vor)
        self.assertNotIn("--dev-bind-try", vor)
        for i, wort in enumerate(vor):
            if wort in ("--bind", "--ro-bind", "--bind-try", "--ro-bind-try") and i != wurzel:
                ziel = vor[i + 2]
                with self.subTest(einbinden=vor[i:i + 3]):
                    self.assertNotEqual(ziel, "/dev")
                    self.assertFalse(ziel.startswith("/dev/"))
        self.assertIs(aufruf["kwargs"]["stdin"], subprocess.DEVNULL)
        self.assertIs(aufruf["kwargs"]["start_new_session"], True)
        self.assertTrue(aufruf["stdout_datei"], "stdout ist eine Datei")
        self.assertFalse(aufruf["stdout_tty"], "stdout ist kein Terminal")

    def test_s3_negativ_laufen_unter_dev_startet_nichts(self):
        """Am alten Stand rot (auch nach Runde 1): Lag `platz` unter /dev (TMPDIR in /dev/shm), hängte `_laufen` ihn und die Marke nach `--dev /dev` ein.
        Jetzt startet dort nichts (`sandbox_fehlt`), unter jeder Betriebsart. Gemessen am echten Weg: `prueflauf.GERAETE` zeigt auf einen Ordner dieses
        Tests, in dem `platz` liegt; Gegenprobe außerhalb davon wie vorher."""
        self.proc_setzen(b"systemd\n")
        self.patch(prueflauf, "_nachlauf", return_value=None)
        geraete = Path(ECHT_MKDTEMP(prefix="coase-dev-", **prueflauf._temp_ort())).resolve()
        self.addCleanup(shutil.rmtree, geraete, ignore_errors=True)
        for betrieb in ("linux", "wsl", "macos"):
            with self.subTest(betrieb=betrieb), mock.patch.object(kern, "betriebsart", return_value=betrieb):
                self.nummer += 1
                platz = geraete / "shm" / f"p{self.nummer}"
                platz.mkdir(parents=True)
                spion = Spion()
                with mock.patch.object(prueflauf, "GERAETE", geraete), mock.patch.object(prueflauf.subprocess, "Popen", side_effect=spion), \
                        self.assertRaises(prueflauf._Fehler) as fehler:
                    prueflauf._laufen("bwrap", BEFEHL, self.home, platz, 30)
                self.assertEqual(fehler.exception.grund, "sandbox_fehlt")
                self.assertEqual(spion.aufrufe, [], "Popen nie gerufen")
                with mock.patch.object(prueflauf, "GERAETE", geraete):
                    self.assertEqual(self.laufen("bwrap", Spion())[0], "gruen", "außerhalb von GERAETE wie vorher")


# --- U6d: verschachteltes bwrap mit `--share-net` nur bei nachgewiesen gesperrtem Netz ------------------------------------------------------

def gesperrt(familie):
    """Naht `socket_probe`: jede Familie scheitert mit EAFNOSUPPORT (äußerer Filter)."""
    return True


def nur_lo():
    """Naht `schnittstellen`: im eigenen Netz-Namensraum nur `lo`."""
    return ["lo"]


NET_DEV_KOPF = ("Inter-|   Receive                                                |  Transmit\n"
                " face |bytes    packets errs drop fifo frame compressed multicast|bytes    packets errs drop fifo colls carrier compressed\n")
NET_DEV_LO = "    lo:       0       0    0    0    0     0          0         0        0       0    0    0    0     0       0          0\n"
NET_DEV_ETH = "  eth0: 1234567    8910    0    0    0     0          0         0   123456     789    0    0    0     0       0          0\n"


class U6d(U6baTest):
    """U6d (Probeumzug 12.12., coase-probe, Kernel 6.18 WSL2, bubblewrap 0.9.0; Messungen S1 bis S4): In der Hülle startet das innere bwrap mit
    `--share-net` direkt nach `--unshare-all`, nur wenn der aufrufende Prozess nachweislich kein Netz hat; sonst `sandbox_fehlt`. Ohne Hülle bleibt die
    Liste Zeichen für Zeichen wie vorher. Die Nähte `socket_probe` und `schnittstellen` sind Parameter von `in_sandbox`."""

    def erwartet(self, betrieb, marke, fd=7):
        """Die Liste ohne Hülle, wie sie vor U6d gebaut wurde (mit `ordner_fest`), ausgeschrieben."""
        groesse = str(prueflauf.TMPFS_MAX)
        tmpfs = ["/run", "/tmp", *(["/mnt", "/usr/lib/wsl"] if betrieb == "wsl" else []), "/w/heim"]
        argv = [shutil.which("bwrap", path=prueflauf.PFAD) or "bwrap", "--unshare-all", "--die-with-parent", "--new-session",
                "--ro-bind", "/", "/", "--dev", "/dev", "--proc", "/proc"]
        for ort in tmpfs:
            argv += ["--size", groesse, "--tmpfs", ort]
        argv += ["--bind", "/w/lauf", "/w/lauf"]
        if marke is not None:
            argv += ["--ro-bind", str(marke), str(marke)]
        return argv + ["--seccomp", str(fd), "--chdir", str(CWD), "--", *BEFEHL]

    def naehte(self):
        """Nähte als Attrappen mit Gedächtnis: (socket_probe, schnittstellen)."""
        return mock.Mock(side_effect=gesperrt), mock.Mock(side_effect=nur_lo)

    def net_dev(self, proc, text):
        (proc / "net").mkdir(parents=True, exist_ok=True)
        (proc / "net" / "dev").write_text(text, encoding="ascii")

    def in_der_huelle_fehlt(self, **naehte):
        for betrieb in ("linux", "wsl"):
            with self.subTest(betrieb=betrieb, **{k: getattr(v, "__name__", repr(v)) for k, v in naehte.items()}), \
                    mock.patch.object(kern, "betriebsart", return_value=betrieb):
                with self.assertRaises(prueflauf._Fehler) as fehler:
                    prueflauf.in_sandbox("bwrap", BEFEHL, CWD, SCHREIBEN, VERBOTEN, MARKE, seccomp_fd=7, **naehte)
                self.assertEqual(fehler.exception.grund, "sandbox_fehlt")

    # --- k1 ---

    def test_s1_ohne_huelle_argv_unveraendert(self):
        """Am alten Stand rot: `in_sandbox` kannte `socket_probe` und `schnittstellen` nicht (TypeError). Ohne Hülle ist die Liste Zeichen für Zeichen die von
        vorher, mit und ohne Nähte, und die Nähte werden nicht gefragt."""
        self.ordner_fest()
        self.proc_setzen(b"systemd\n")
        for betrieb in ("linux", "wsl"):
            for marke in (None, MARKE):
                with self.subTest(betrieb=betrieb, marke=marke), mock.patch.object(kern, "betriebsart", return_value=betrieb):
                    probe, liste = self.naehte()
                    mit = prueflauf.in_sandbox("bwrap", BEFEHL, CWD, SCHREIBEN, VERBOTEN, marke, seccomp_fd=7, socket_probe=probe, schnittstellen=liste)
                    ohne = prueflauf.in_sandbox("bwrap", BEFEHL, CWD, SCHREIBEN, VERBOTEN, marke, seccomp_fd=7)
                    self.assertEqual(mit, self.erwartet(betrieb, marke))
                    self.assertEqual(ohne, mit)
                    self.assertNotIn("--share-net", mit)
                    probe.assert_not_called()
                    liste.assert_not_called()

    def test_s1_in_der_huelle_mit_nachweis_share_net_nach_unshare_all(self):
        """Am alten Stand rot: In der Hülle warf `in_sandbox` immer `sandbox_fehlt` (U6ba), Nähte gab es nicht. Mit Nachweis steht `--share-net` genau einmal
        direkt nach `--unshare-all`, `--seccomp` mit dem fd bleibt, und ohne `--share-net` ist die Liste die ohne Hülle."""
        self.ordner_fest()
        self.proc_setzen(b"bwrap\n")
        for betrieb in ("linux", "wsl"):
            for marke in (None, MARKE):
                with self.subTest(betrieb=betrieb, marke=marke), mock.patch.object(kern, "betriebsart", return_value=betrieb):
                    probe, liste = self.naehte()
                    argv = prueflauf.in_sandbox("bwrap", BEFEHL, CWD, SCHREIBEN, VERBOTEN, marke, seccomp_fd=7, socket_probe=probe, schnittstellen=liste)
                    self.assertEqual(argv[1:3], ["--unshare-all", "--share-net"])
                    self.assertEqual(argv.count("--share-net"), 1)
                    vor = argv[:argv.index("--")]
                    self.assertEqual(vor[vor.index("--seccomp") + 1], "7", "Filter innen bleibt")
                    self.assertEqual([w for w in argv if w != "--share-net"], self.erwartet(betrieb, marke), "sonst wie ohne Hülle")
                    self.assertEqual(sorted(c.args[0] for c in probe.call_args_list),
                                     sorted([prueflauf.LINUX_AF_INET, prueflauf.LINUX_AF_INET6]), "AF_INET und AF_INET6 geprüft")
                    liste.assert_called_once_with()

    def test_s1_in_der_huelle_mit_nachweis_aus_net_dev(self):
        """Am alten Stand rot: `_schnittstellen` fehlte. Die Schnittstellen kommen aus `PROC/net/dev`, gelesen beim Aufruf; nur `lo` reicht für den Nachweis."""
        self.ordner_fest()
        proc = self.proc_setzen(b"bwrap\n")
        self.net_dev(proc, NET_DEV_KOPF + NET_DEV_LO)
        self.assertEqual(prueflauf._schnittstellen(), ["lo"])
        self.assertEqual(prueflauf._schnittstellen(proc), ["lo"])
        with mock.patch.object(kern, "betriebsart", return_value="linux"):
            argv = prueflauf.in_sandbox("bwrap", BEFEHL, CWD, SCHREIBEN, VERBOTEN, MARKE, seccomp_fd=7, socket_probe=gesperrt)
        self.assertEqual(argv[1:3], ["--unshare-all", "--share-net"])

    def test_s1_negativ_in_der_huelle_ohne_filter_sandbox_fehlt(self):
        """Am alten Stand rot: Nähte gab es nicht. Auch mit Nachweis startet bwrap in der Hülle nie ohne Filter innen."""
        self.ordner_fest()
        self.proc_setzen(b"bwrap\n")
        for betrieb in ("linux", "wsl"):
            with self.subTest(betrieb=betrieb), mock.patch.object(kern, "betriebsart", return_value=betrieb), \
                    self.assertRaises(prueflauf._Fehler) as fehler:
                prueflauf.in_sandbox("bwrap", BEFEHL, CWD, SCHREIBEN, VERBOTEN, MARKE, socket_probe=gesperrt, schnittstellen=nur_lo)
            self.assertEqual(fehler.exception.grund, "sandbox_fehlt")

    def test_s1_macos_und_seatbelt_unveraendert(self):
        """Am alten Stand rot: Nähte gab es nicht. Unter macos und bei Seatbelt ändert U6d nichts, die Nähte werden nicht gefragt."""
        self.ordner_fest()
        self.proc_setzen(b"bwrap\n")
        probe, liste = self.naehte()
        with mock.patch.object(kern, "betriebsart", return_value="macos"):
            mit = prueflauf.in_sandbox("bwrap", BEFEHL, CWD, SCHREIBEN, VERBOTEN, MARKE, socket_probe=probe, schnittstellen=liste)
            ohne = prueflauf.in_sandbox("bwrap", BEFEHL, CWD, SCHREIBEN, VERBOTEN, MARKE)
            gurt = prueflauf.in_sandbox("seatbelt", BEFEHL, CWD, SCHREIBEN, VERBOTEN, socket_probe=probe, schnittstellen=liste)
        self.assertEqual(mit, ohne)
        self.assertNotIn("--share-net", mit)
        self.assertEqual(gurt, prueflauf.in_sandbox("seatbelt", BEFEHL, CWD, SCHREIBEN, VERBOTEN))
        probe.assert_not_called()
        liste.assert_not_called()

    def test_s1_naehte_sind_parameter(self):
        """Am alten Stand rot: Die Parameter fehlten. Die Nähte stehen als Parameter mit Standard None in `in_sandbox` und `_netz_gesperrt`; kein Schalter."""
        for funktion in (prueflauf.in_sandbox, prueflauf._netz_gesperrt):
            parameter = inspect.signature(funktion).parameters
            with self.subTest(funktion=funktion.__name__):
                self.assertIs(parameter["socket_probe"].default, None)
                self.assertIs(parameter["schnittstellen"].default, None)

    # --- k2: Negativtests ---

    def test_s2_negativ_af_inet_oeffnet_sandbox_fehlt(self):
        """Am alten Stand rot: Nähte gab es nicht (TypeError statt `sandbox_fehlt`). Öffnet AF_INET oder AF_INET6, liefert die Probe etwas anderes als True
        oder wirft sie, ist das Netz nicht nachgewiesen."""
        self.ordner_fest()
        self.proc_setzen(b"bwrap\n")

        def inet_offen(familie):
            return familie != prueflauf.LINUX_AF_INET

        def inet6_offen(familie):
            return familie != prueflauf.LINUX_AF_INET6

        def wahrheitsaehnlich(familie):
            return 1

        def wirft(familie):
            raise OSError(1, "probe")

        for probe in (inet_offen, inet6_offen, wahrheitsaehnlich, wirft):
            self.in_der_huelle_fehlt(socket_probe=probe, schnittstellen=nur_lo)

    def test_s2_negativ_schnittstelle_ausser_lo_sandbox_fehlt(self):
        """Am alten Stand rot: Nähte gab es nicht. Eine Schnittstelle außer `lo` (über die Naht oder in `PROC/net/dev`) heißt `sandbox_fehlt`."""
        self.ordner_fest()
        proc = self.proc_setzen(b"bwrap\n")

        def mit_eth0():
            return ["lo", "eth0"]

        self.in_der_huelle_fehlt(socket_probe=gesperrt, schnittstellen=mit_eth0)
        self.net_dev(proc, NET_DEV_KOPF + NET_DEV_LO + NET_DEV_ETH)
        self.assertEqual(prueflauf._schnittstellen(), ["lo", "eth0"])
        self.in_der_huelle_fehlt(socket_probe=gesperrt)

    def test_s2_negativ_lesefehler_sandbox_fehlt(self):
        """Am alten Stand rot: Nähte gab es nicht. Fehlt `PROC/net/dev`, ist es unlesbar oder hat es eine fremde Form, oder wirft die Naht: `sandbox_fehlt`.
        So auch die gefälschte Hülle (ein Prozess namens bwrap ohne gesperrtes Netz, hier ohne `net/dev`)."""
        self.ordner_fest()
        proc = self.proc_setzen(b"bwrap\n")

        def keine():
            return None

        def wirft():
            raise OSError(5, "eio")

        for liste in (keine, wirft):
            self.in_der_huelle_fehlt(socket_probe=gesperrt, schnittstellen=liste)
        self.assertIsNone(prueflauf._schnittstellen(), "net/dev fehlt")
        self.in_der_huelle_fehlt(socket_probe=gesperrt)
        for text in ("", "kaputt\n", NET_DEV_KOPF + "eth0 ohne Trenner\n", NET_DEV_KOPF + "   : 0 0\n"):
            with self.subTest(text=text):
                self.net_dev(proc, text)
                self.assertIsNone(prueflauf._schnittstellen())
                self.in_der_huelle_fehlt(socket_probe=gesperrt)
        (proc / "net" / "dev").unlink()
        (proc / "net" / "dev").mkdir()
        self.assertIsNone(prueflauf._schnittstellen(), "net/dev ist ein Ordner")
        self.in_der_huelle_fehlt(socket_probe=gesperrt)

    def test_s2_socket_probe_nur_bei_eafnosupport(self):
        """Am alten Stand rot: `_socket_gesperrt` fehlte. Nur EAFNOSUPPORT (Linux 97) zählt als gesperrt; ein offener Socket wird geschlossen und zählt nicht."""
        with mock.patch.object(prueflauf.socket, "socket", side_effect=OSError(prueflauf.LINUX_EAFNOSUPPORT, "af")):
            self.assertIs(prueflauf._socket_gesperrt(prueflauf.LINUX_AF_INET), True)
        for fehler in (OSError(errno.EACCES, "acces"), OSError(None, "ohne"), ValueError("x")):
            with self.subTest(fehler=fehler), mock.patch.object(prueflauf.socket, "socket", side_effect=fehler):
                self.assertIs(prueflauf._socket_gesperrt(prueflauf.LINUX_AF_INET), False)
        offen = mock.Mock()
        with mock.patch.object(prueflauf.socket, "socket", return_value=offen):
            self.assertIs(prueflauf._socket_gesperrt(prueflauf.LINUX_AF_INET6), False)
        offen.close.assert_called_once_with()

    def test_s2_negativ_ohne_naehte_kein_netz_nachweis_ohne_net_dev(self):
        """Am alten Stand rot: `_netz_gesperrt` fehlte. Ohne Nähte gilt der echte Weg: Ohne `PROC/net/dev` ist nie etwas nachgewiesen, gleich was die
        Sockets sagen."""
        self.proc_setzen(b"bwrap\n")
        self.assertIs(prueflauf._netz_gesperrt(socket_probe=gesperrt), False)
        self.assertIs(prueflauf._netz_gesperrt(), False)
        self.assertIs(prueflauf._netz_gesperrt(gesperrt, nur_lo), True)


if __name__ == "__main__":
    unittest.main()
