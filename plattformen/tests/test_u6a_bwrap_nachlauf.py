"""U6a (Umzug WSL, Gutachten v2 Abschnitt 4, Story U6, Teil a): Nachlauf unter bwrap außerhalb des Namensraums.

Unter bwrap läuft der Befehl in einem Trampolin, das nach seinem Ende `platz/nachlauf` anlegt und auf `marke/weiter` wartet. Die Plattform entscheidet von außen
über `/proc` (`_nachlauf_bwrap`): Gruppe still beenden, ein Überlebender mit eigener Session macht den Lauf `fehler`/`prozess_ueberlebt`, ein Aufbau, der
nicht passt, `sandbox_fehlt`; ohne Freigabe ist kein Lauf grün. Kein Test startet ein echtes bwrap: `/proc` ist ein falscher Baum in einem Temp-Ordner
(gleicher Namensraum = harte Verknüpfung auf dieselbe Datei), `_toeten` ersetzt der Test, `Popen` ein Spion, der ein harmloses oder das echte Trampolin
ohne Sandbox startet. `kern.betriebsart` setzt jeder Test selbst. Was echtes bwrap und `/proc` braucht, misst der Architekt (OFFEN.md, U6a)."""
import contextlib
import errno
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from hilfe import FirmaTest  # setzt sys.path auf plattformen/

import kern
import prueflauf

ECHT_POPEN = subprocess.Popen
ECHT_MKDTEMP = tempfile.mkdtemp
ECHT_STAT = os.stat
BEFEHL = ["python3", "-m", "unittest"]
CWD = Path("/w/lauf/baum")
SCHREIBEN = [Path("/w/lauf")]
VERBOTEN = [Path("/w/heim")]
MARKE = Path("/w/lauf.marke")
LAUF_UMGEBUNG = {"PATH", "HOME", "TMPDIR", "LANG", "PYTHONDONTWRITEBYTECODE", "PYTHONUNBUFFERED"}
ALLE_MARKEN = ("unix_ja", "inet_gesperrt", "inet6_gesperrt", "vsock_gesperrt", "fertig")
BWRAP, K, T = 4000, 4001, 4002  # äußeres bwrap, Init des Namensraums (innen 1), Trampolin (innen 2)
LAUF_1 = ["/bin/sh", "-c", "setsid /bin/sh -c ': > session; exec /bin/sleep 10' </dev/null >/dev/null 2>&1 & s=$!; "
          "/bin/sleep 10 </dev/null >/dev/null 2>&1 & n=0; "
          "while [ ! -e session ]; do [ $n -lt 100 ] || { kill -9 $s; wait $s; exit 4; }; n=$((n+1)); /bin/sleep 0.05; done; exit 3"]
LAUF_2 = ["/bin/sh", "-c", "/bin/sleep 10 </dev/null >/dev/null 2>&1 & exit 3"]


def befehl_von(argv):
    return argv[argv.index("--") + 1:]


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
    """Ersatz für `subprocess.Popen`: hält Argumente, Schlüsselwörter und je durchgereichtem fd die Kennung fest und startet dann mit denselben
    Schlüsselwörtern ein echtes Kind ohne Sandbox: mit `kind` ein harmloses Python, mit `trampolin` genau den Befehl nach `--` (das echte Trampolin samt
    Befehl), mit `eigen` einen eigenen Befehl. `warten`: das Kind ist schon zu Ende, wenn `_laufen` es bekommt."""

    def __init__(self, kind="pass", trampolin=False, eigen=None, warten=False):
        self.kind, self.trampolin, self.eigen, self.warten = kind, trampolin, eigen, warten
        self.aufrufe, self.kinder = [], []

    def __call__(self, argv, **kwargs):
        fds = []
        for fd in kwargs.get("pass_fds", ()):
            st = os.fstat(fd)
            fds.append({"fd": fd, "kennung": (st.st_dev, st.st_ino), "fifo": stat.S_ISFIFO(st.st_mode), "inhalt": lesen_bis_eof(fd)})
        self.aufrufe.append({"argv": list(argv), "kwargs": dict(kwargs), "fds": fds})
        if self.eigen is not None:
            start = list(self.eigen)
        elif self.trampolin:
            start = befehl_von(argv)
        else:
            start = [sys.executable, "-c", self.kind]
        kind = ECHT_POPEN(start, **kwargs)
        self.kinder.append(kind)
        if self.warten:
            kind.wait(timeout=30)
        return kind


class FalschesProc:
    """Ein falscher `/proc`-Baum: je Prozess `stat`, `status` und `ns/pid`; gleicher Namensraum heißt eine harte Verknüpfung auf dieselbe Datei. `self` ist
    ein eigener Eintrag. `toeten` ersetzt `_toeten` und entfernt, was der Kernel entfernen würde: den Prozess, beim Init K den ganzen Namensraum."""

    def __init__(self, wurzel):
        self.wurzel = wurzel
        wurzel.mkdir(parents=True)
        self.raeume, self.getoetet, self.wirkung, self.nach_toeten = {}, [], True, {}

    def raum(self, name):
        if name not in self.raeume:
            datei = self.wurzel.parent / f"pidns-{name}"
            datei.write_text(name, encoding="utf-8")
            self.raeume[name] = datei
        return self.raeume[name]

    def eintrag(self, name, raum, stat_text, status_text):
        ordner = self.wurzel / name
        (ordner / "ns").mkdir(parents=True)
        if stat_text is not None:
            (ordner / "stat").write_text(stat_text, encoding="utf-8")
        if status_text is not None:
            (ordner / "status").write_text(status_text, encoding="utf-8")
        os.link(self.raum(raum), ordner / "ns" / "pid")
        return ordner

    def prozess(self, pid, ppid, pgrp, nspid, raum, name="sh", stat_text="", status_text=""):
        if stat_text == "":
            stat_text = f"{pid} ({name}) S {ppid} {pgrp} {pgrp} 0 -1 4194304 0 0 0 0\n"
        if status_text == "":
            status_text = f"Name:\t{name}\nPid:\t{pid}\nPPid:\t{ppid}\nNSpid:\t" + "\t".join(str(n) for n in nspid) + "\n"
        return self.eintrag(str(pid), raum, stat_text, status_text)

    def selbst(self, raum="eigen"):
        return self.eintrag("self", raum, "1 (python3) S 0 1 1 0\n", "Name:\tpython3\nNSpid:\t1\n")

    def umhaengen(self, pid, raum):
        datei = self.wurzel / str(pid) / "ns" / "pid"
        datei.unlink()
        os.link(self.raum(raum), datei)

    def raum_von(self, pid):
        try:
            return ECHT_STAT(self.wurzel / str(pid) / "ns" / "pid").st_ino
        except OSError:
            return None

    def toeten(self, pid):
        self.getoetet.append(pid)
        for folge in self.nach_toeten.get(pid, ()):
            folge()
        if not self.wirkung:
            return
        if pid == K:
            ino = self.raum_von(K)
            weg = [o for o in self.wurzel.iterdir() if o.name.isdigit() and ino is not None and self.raum_von(o.name) == ino]
        else:
            weg = [self.wurzel / str(pid)]
        for ordner in weg:
            shutil.rmtree(ordner, ignore_errors=True)


def standard(proc, ohne=()):
    """self, äußeres bwrap, K (innen 1) und T (innen 2, eigene Session, Name mit Klammer: gelesen wird hinter der letzten `)`)."""
    if "self" not in ohne:
        proc.selbst()
    proc.prozess(100, 1, 100, [100], "eigen", name="takt")
    proc.prozess(BWRAP, 100, BWRAP, [BWRAP], "eigen", name="bwrap")
    if "K" not in ohne:
        proc.prozess(K, BWRAP, BWRAP, [K, 1], "sandbox", name="bwrap")
    if "T" not in ohne:
        proc.prozess(T, K, T, [T, 2], "sandbox", name="a) b")


def probe_lauf(marken, code=0, gesehen=None):
    """Ersatz für `subprocess.run` in der Probe: Die sh-Probe besteht, der Netzfall schreibt `marken` und endet mit `code`."""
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


def schlaefer_zehn():
    """S-831: PIDs aller laufenden `/bin/sleep 10` des Benutzers (die Kinder von LAUF_1 und LAUF_2; `setsid` löst sie von der Gruppe des Tests)."""
    pids = set()
    if Path("/proc/self/stat").is_file():
        # Linux (auch der Messcontainer, dort gibt es kein `ps`): cmdline aus /proc, nur eigene Prozesse
        for name in os.listdir("/proc"):
            if not name.isdigit():
                continue
            try:
                if os.stat(f"/proc/{name}").st_uid != os.getuid():
                    continue
                roh = Path("/proc", name, "cmdline").read_bytes()
                stat_roh = Path("/proc", name, "stat").read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            zustand = stat_roh.rpartition(")")[2].split()[:1]
            if zustand == ["Z"]:
                continue
            if roh.rstrip(b"\0").split(b"\0") == [b"/bin/sleep", b"10"]:
                pids.add(int(name))
        return pids
    aus = subprocess.run(["ps", "-u", str(os.getuid()), "-o", "pid=,args="], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, check=False).stdout
    for zeile in aus.decode("utf-8", "replace").splitlines():
        teile = zeile.split(None, 1)
        if len(teile) == 2 and teile[0].isdigit() and teile[1].split() == ["/bin/sleep", "10"]:
            pids.add(int(teile[0]))
    return pids


def schlaefer_aufraeumen(vorher, frist=5.0):
    """S-831: Beendet die `sleep 10`, die seit `vorher` neu dazukamen (je ein SIGKILL an Prozess und, wenn er Session-Führer ist, seine Gruppe), und wartet
    bis zu `frist` Sekunden, bis sie weg sind. Fremde Prozesse (auch anderer Befehle) bleiben. Liefert die Überlebenden."""
    neu = schlaefer_zehn() - vorher
    for pid in neu:
        with contextlib.suppress(OSError):
            if os.getsid(pid) == pid:
                os.killpg(pid, 9)
            os.kill(pid, 9)
    ende = time.monotonic() + frist
    rest = neu & schlaefer_zehn()
    while rest and time.monotonic() < ende:
        time.sleep(0.05)
        rest = rest & schlaefer_zehn()
    return rest


class U6aTest(FirmaTest):
    def setUp(self):
        super().setUp()
        # S-831: Echte Aufrufe von LAUF_1 und LAUF_2 lassen `sleep 10` zurück (eines mit setsid); sie sind am Ende des Tests weg, sonst meldet die
        # Messung des ganzen Laufs `prozess_ueberlebt`.
        vorher = schlaefer_zehn()
        self.addCleanup(lambda: self.assertEqual(schlaefer_aufraeumen(vorher), set(), "übrig gebliebene Prozesse"))
        self.temp = self.home / "probe-temp"
        self.temp.mkdir()
        # U6c (k3): `platz` der Läufe liegt, wo der Prüflauf sein Temp anlegt (`prueflauf._temp_ort`), nie unter /dev; dort verweigert `in_sandbox`.
        self.lauf_wurzel = Path(ECHT_MKDTEMP(prefix="coase-prueflauf-", **prueflauf._temp_ort())).resolve()
        self.addCleanup(shutil.rmtree, self.lauf_wurzel, ignore_errors=True)
        self.nummer = 0
        patcher = mock.patch.object(prueflauf, "_in_bwrap_huelle", return_value=False)  # U6ba: unabhängig davon, ob der Testprozess selbst in einem bwrap läuft
        patcher.start()
        self.addCleanup(patcher.stop)
        # U6h: jede Freigabe sichtbar, ohne sie zu ändern (der echte Weg läuft weiter)
        patcher = mock.patch.object(prueflauf, "_freigeben", wraps=prueflauf._freigeben)
        self.freigaben = patcher.start()
        self.addCleanup(patcher.stop)

    def keine_freigabe(self, marke):
        """U6h: Nach einem Lauf unter bwrap steht `weiter` als FIFO des Wächters (nur lesbar) in der Marke, und niemand hat für diese Marke freigegeben.
        Bis U6g hieß „keine Freigabe“: `weiter` fehlt."""
        st = os.lstat(marke / prueflauf.NACHLAUF_WEITER)
        self.assertTrue(stat.S_ISFIFO(st.st_mode), "die FIFO des Wächters, keine Datei")
        self.assertEqual(stat.S_IMODE(st.st_mode), prueflauf.NACHLAUF_FIFO_RECHTE)
        self.assertNotIn(marke, [aufruf.args[0] for aufruf in self.freigaben.call_args_list], "keine Freigabe")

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

    def python_da(self):
        echt = shutil.which

        def which(name, *args, **kwargs):
            if name == "python3":
                return "/usr/bin/python3"
            if name == "bwrap":
                return None
            return echt(name, *args, **kwargs)
        patcher = mock.patch.object(prueflauf.shutil, "which", side_effect=which)
        patcher.start()
        self.addCleanup(patcher.stop)

    def laufen(self, art, spion, befehl=BEFEHL, zeitlimit=30):
        """`_laufen` mit eigenem `platz` je Aufruf; liefert (Ergebnis, platz, marke)."""
        self.nummer += 1
        platz = self.lauf_wurzel / "lauf" / f"p{self.nummer}"
        platz.mkdir(parents=True)
        baum = self.home / f"baum{self.nummer}"
        baum.mkdir()
        with mock.patch.object(prueflauf.subprocess, "Popen", side_effect=spion):
            ergebnis = prueflauf._laufen(art, befehl, baum, platz, zeitlimit)
        return ergebnis, platz, platz.parent / f"{platz.name}.marke"

    def proc(self):
        proc = FalschesProc(Path(tempfile.mkdtemp(dir=self.temp)).resolve() / "proc")
        marke = proc.wurzel.parent / "lauf.marke"
        marke.mkdir()
        patcher = mock.patch.object(prueflauf, "_toeten", side_effect=proc.toeten)
        patcher.start()
        self.addCleanup(patcher.stop)
        return proc, marke

    def suchen(self, proc, marke, gnade=0.05):
        with mock.patch.object(prueflauf, "NACHLAUF_MAX_S", 0.2):
            return prueflauf._nachlauf_bwrap(BWRAP, marke, proc=proc.wurzel, gnade=gnade)


def frei_geben(pid, marke):
    """Ersatz für `_nachlauf_bwrap`: Freigabe wie die echte Suche ohne Rest. U6h: über den echten Weg der Freigabe (`_freigeben`, FIFO nur lesbar); bis U6g
    legte die Hilfe die Datei `weiter` an."""
    prueflauf._freigeben(marke)
    return ""


# --- k1: Trampolin und Marke ------------------------------------------------

class Trampolin(U6aTest):
    def test_u6a_befehl_im_trampolin(self):
        """Am alten Stand rot: Der Befehl stand direkt nach `--`."""
        self.betrieb("linux")
        spion = Spion()
        with mock.patch.object(prueflauf, "_nachlauf_bwrap") as suche:
            (ergebnis, grund, _), platz, marke = self.laufen("bwrap", spion)
        aufruf = spion.aufrufe[0]
        self.assertEqual(befehl_von(aufruf["argv"]), ["/bin/sh", "-c", prueflauf.TRAMPOLIN, "nachlauf", str(platz), str(marke), *BEFEHL])
        # U6h: Das Trampolin wartet blockierend in `read` auf der FIFO, ohne Kindprozess; bis U6g stand hier die Schleife mit `/bin/sleep 0.05`.
        self.assertEqual(prueflauf.TRAMPOLIN, 'p=$1; m=$2; shift 2; "$@"; c=$?; : > "$p/nachlauf"; read _ < "$m/weiter"; exit "$c"')
        self.assertEqual((prueflauf.NACHLAUF_DATEI, prueflauf.NACHLAUF_WEITER, prueflauf.PROC), ("nachlauf", "weiter", Path("/proc")))
        self.assertEqual(len(aufruf["fds"]), 1)
        self.assertEqual(aufruf["kwargs"]["pass_fds"], (aufruf["fds"][0]["fd"],))
        stelle = aufruf["argv"].index("--chdir")
        self.assertEqual(aufruf["argv"][stelle - 2:stelle], ["--seccomp", str(aufruf["fds"][0]["fd"])])
        self.assertEqual(set(aufruf["kwargs"]["env"]), LAUF_UMGEBUNG)
        self.assertEqual(set(aufruf["kwargs"]), {"cwd", "env", "stdin", "stdout", "stderr", "start_new_session", "pass_fds"})
        # Das Kind endete ohne `nachlauf` und ohne Freigabe: kein Grün.
        self.assertEqual((ergebnis, grund), ("fehler", "prozess_ueberlebt"))
        suche.assert_not_called()

    def test_u6a_marke_nur_lesend(self):
        """Am alten Stand rot: Die Marke stand nicht in der Liste."""
        self.betrieb("linux")
        with mock.patch.object(prueflauf, "_socket_ordner", return_value=[Path("/run"), Path("/tmp")]):
            mit = prueflauf.in_sandbox("bwrap", BEFEHL, CWD, SCHREIBEN, VERBOTEN, MARKE, seccomp_fd=7)
            ohne = prueflauf.in_sandbox("bwrap", BEFEHL, CWD, SCHREIBEN, VERBOTEN, None, seccomp_fd=7)
        stelle = mit.index("--chdir")
        self.assertEqual(mit[stelle - 2:stelle], ["--seccomp", "7"])
        self.assertEqual(mit[stelle - 8:stelle - 2], ["--bind", "/w/lauf", "/w/lauf", "--ro-bind", str(MARKE), str(MARKE)])
        self.assertEqual(mit.count(str(MARKE)), 2)
        self.assertNotIn(str(MARKE), ohne)
        self.assertEqual(mit[:stelle - 5] + mit[stelle - 2:], ohne, "ohne Marke Zeichen für Zeichen wie vorher")

    def test_u6a_trampolin_skript_echt(self):
        """Am alten Stand rot: TRAMPOLIN fehlte. Echtes /bin/sh ohne Sandbox. U6h: Die FIFO legt der Wächter vor dem Start an, die Freigabe geht über
        `_freigeben` (bis U6g legte der Test die Datei `weiter` an)."""
        platz = Path(tempfile.mkdtemp(dir=self.temp)).resolve()
        marke = Path(tempfile.mkdtemp(dir=self.temp)).resolve()
        prueflauf._Nachlauf(platz, marke).anlegen()
        self.addCleanup(prueflauf._freigabe_schliessen, marke)
        kind = ECHT_POPEN(["/bin/sh", "-c", prueflauf.TRAMPOLIN, "nachlauf", str(platz), str(marke), "/bin/sh", "-c", "exit 3"],
                          stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        try:
            ende = time.monotonic() + 10
            while not (platz / "nachlauf").exists() and time.monotonic() < ende:
                time.sleep(0.02)
            self.assertTrue((platz / "nachlauf").is_file(), "nach dem Befehl angelegt")
            time.sleep(0.5)
            self.assertIsNone(kind.poll(), "wartet auf die Freigabe")
            prueflauf._freigeben(marke)
            self.assertEqual(kind.wait(timeout=10), 3, "der Code des Befehls kommt an")
        finally:
            if kind.poll() is None:
                kind.kill()
                kind.wait()


# --- k2: Suche außerhalb des Namensraums -----------------------------------

class Suche(U6aTest):
    def test_u6a_ohne_rest_gibt_frei(self):
        proc, marke = self.proc()
        standard(proc)
        self.assertEqual(self.suchen(proc, marke), "")
        self.assertTrue((marke / "weiter").is_file())
        self.assertEqual(proc.getoetet, [])

    def test_u6a_gruppe_still_beendet(self):
        proc, marke = self.proc()
        standard(proc)
        proc.prozess(4003, T, T, [4003, 3], "sandbox")
        self.assertEqual(self.suchen(proc, marke), "")
        self.assertEqual(proc.getoetet, [4003], "still beendet, K nicht")
        self.assertTrue((marke / "weiter").is_file())

    def test_u6a_eigene_session_ist_ueberlebt(self):
        proc, marke = self.proc()
        standard(proc)
        proc.prozess(4004, T, 4004, [4004, 3], "sandbox")
        self.assertEqual(self.suchen(proc, marke), "prozess_ueberlebt")
        self.assertIn(K, proc.getoetet)
        self.assertFalse((marke / "weiter").exists(), "keine Freigabe")
        self.assertEqual([o.name for o in proc.wurzel.iterdir() if o.name in (str(K), str(T), "4004")], [])

    def test_u6a_fremder_namensraum_zaehlt_nicht(self):
        proc, marke = self.proc()
        standard(proc)
        proc.prozess(500, 100, T, [500], "eigen")
        proc.prozess(600, 100, T, [600, 3], "dritt")
        proc.prozess(601, 100, 601, [601, 2], "dritt")
        self.assertEqual(self.suchen(proc, marke), "")
        self.assertEqual(proc.getoetet, [])
        self.assertTrue((marke / "weiter").is_file())

    def test_u6a_verschwundene_und_fremde_prozesse(self):
        proc, marke = self.proc()
        standard(proc)
        proc.prozess(700, T, T, [700, 3], "sandbox", stat_text=None)  # mitten in der Suche beendet: `stat` fehlt schon
        fremd = proc.prozess(800, 1, 800, [800], "fremd")
        (fremd / "ns").chmod(0)  # fremder Benutzer: `ns/pid` nicht lesbar
        self.addCleanup((fremd / "ns").chmod, 0o755)
        with self.assertRaises(PermissionError):
            os.stat(fremd / "ns" / "pid")
        self.assertEqual(self.suchen(proc, marke), "")
        self.assertEqual(proc.getoetet, [])
        self.assertTrue((marke / "weiter").is_file())

    def test_u6a_unerwarteter_aufbau_sandbox_fehlt(self):
        def eio(proc):
            ziel = proc.wurzel / str(K) / "ns" / "pid"

            def stat_(pfad, *args, **kwargs):
                if Path(pfad) == ziel:
                    raise OSError(errno.EIO, "eio")
                return ECHT_STAT(pfad, *args, **kwargs)
            return mock.patch.object(prueflauf.os, "stat", side_effect=stat_)

        faelle = {
            "kein Kind": lambda p: standard(p, ohne=("K", "T")),
            "zwei Kinder": lambda p: (standard(p), p.prozess(4010, BWRAP, BWRAP, [4010, 1], "zweit")),
            "K im eigenen Namensraum": lambda p: (standard(p, ohne=("K",)), p.prozess(K, BWRAP, BWRAP, [K], "eigen")),
            "K innen nicht 1": lambda p: (standard(p, ohne=("K",)), p.prozess(K, BWRAP, BWRAP, [K, 5], "sandbox")),
            "kein T": lambda p: (standard(p, ohne=("T",)), p.prozess(T, K, T, [T, 3], "sandbox")),
            "T nicht Kind von K": lambda p: (standard(p, ohne=("T",)), p.prozess(T, 4030, T, [T, 2], "sandbox")),
            "stat nicht zerlegbar": lambda p: (standard(p), p.prozess(4003, T, T, [4003, 3], "sandbox", stat_text="4003 kaputt\n")),
            "status ohne NSpid": lambda p: (standard(p, ohne=("K",)), p.prozess(K, BWRAP, BWRAP, [K, 1], "sandbox", status_text="Name:\tbwrap\n")),
            "OSError EIO an ns/pid": standard,
            "self fehlt": lambda p: standard(p, ohne=("self",)),
        }
        for name, bauen in faelle.items():
            with self.subTest(fall=name):
                proc, marke = self.proc()
                bauen(proc)
                if name == "OSError EIO an ns/pid":
                    with eio(proc):
                        ergebnis = self.suchen(proc, marke)
                else:
                    ergebnis = self.suchen(proc, marke)
                self.assertEqual(ergebnis, "sandbox_fehlt")
                self.assertFalse((marke / "weiter").exists(), "keine Freigabe")
                self.assertEqual(proc.getoetet, [])

    def test_u6a_ueberlebender_bleibt_fehler(self):
        proc, marke = self.proc()
        standard(proc)
        proc.prozess(4004, T, 4004, [4004, 3], "sandbox")
        proc.wirkung = False  # wer gefunden wird, lebt weiter
        beginn = time.monotonic()
        self.assertEqual(self.suchen(proc, marke, gnade=0.05), "prozess_ueberlebt")
        self.assertGreaterEqual(time.monotonic() - beginn, 0.2, "erst nach der Frist")
        self.assertEqual(proc.getoetet, [K])
        self.assertFalse((marke / "weiter").exists())

    def test_u6a_vor_dem_kill_neu_geprueft(self):
        proc, marke = self.proc()
        standard(proc)
        proc.prozess(4003, T, T, [4003, 3], "sandbox")
        proc.prozess(4004, T, 4004, [4004, 3], "sandbox")
        proc.nach_toeten[4003] = [lambda: proc.umhaengen(K, "dritt")]  # die Nummer von K gehört jetzt einem Prozess in einem anderen Namensraum
        self.assertEqual(self.suchen(proc, marke), "prozess_ueberlebt")
        self.assertEqual(proc.getoetet, [4003], "K wird nicht beendet")
        self.assertFalse((marke / "weiter").exists())


# --- k3: Wächter in `_laufen` ----------------------------------------------

class Laufen(U6aTest):
    def setUp(self):
        super().setUp()
        self.betrieb("linux")

    def test_u6a_hintergrundprozess_macht_lauf_fehler(self):
        """Am alten Stand rot: `_kehren` gab bei bwrap '' zurück, der Lauf war grün."""
        spion = Spion(trampolin=True)
        with mock.patch.object(prueflauf, "_nachlauf_bwrap", return_value="prozess_ueberlebt") as suche:
            (ergebnis, grund, _), platz, marke = self.laufen("bwrap", spion, ["/bin/sh", "-c", "exit 0"])
        self.assertEqual((ergebnis, grund), ("fehler", "prozess_ueberlebt"))
        kind = spion.kinder[0]
        suche.assert_called_once_with(kind.pid, marke)
        self.assertTrue((platz / "nachlauf").is_file())
        self.assertLess(kind.returncode, 0, "die Gruppe ist beendet")
        self.keine_freigabe(marke)  # U6h: bis U6g `assertFalse((marke / "weiter").exists())`

    def test_u6a_ohne_rest_kein_befund(self):
        """Am alten Stand rot: Es gab weder Trampolin noch Freigabe; `_nachlauf_bwrap` fehlte."""
        for code, erwartet in ((0, ("gruen", "")), (3, ("rot", "exit 3"))):
            with self.subTest(code=code):
                spion = Spion(trampolin=True)
                with mock.patch.object(prueflauf, "_nachlauf_bwrap", side_effect=frei_geben) as suche:
                    (ergebnis, grund, _), platz, marke = self.laufen("bwrap", spion, ["/bin/sh", "-c", f"exit {code}"])
                self.assertEqual((ergebnis, grund), erwartet)
                suche.assert_called_once_with(spion.kinder[0].pid, marke)
                self.assertEqual(spion.kinder[0].returncode, code)

    def test_u6a_befund_nicht_aus_dem_namensraum(self):
        """Am alten Stand rot: Exit 0 war grün, ohne Freigabe."""
        schreiben = 'printf frei > "$0/nachlauf"; '
        # Das Kind schreibt „frei“ und endet, bevor der Wächter fragt: ohne Freigabe kein Grün, der Code kommt an.
        for code, erwartet in ((0, ("fehler", "prozess_ueberlebt")), (3, ("rot", "exit 3"))):
            with self.subTest(code=code):
                self.nummer += 1
                platz = self.lauf_wurzel / "lauf" / f"p{self.nummer}"
                spion = Spion(eigen=["/bin/sh", "-c", schreiben + f"exit {code}", str(platz)], warten=True)
                self.nummer -= 1
                with mock.patch.object(prueflauf, "_nachlauf_bwrap") as suche:
                    (ergebnis, grund, _), platz_lauf, _ = self.laufen("bwrap", spion)
                self.assertEqual(platz_lauf, platz)
                self.assertEqual((platz / "nachlauf").read_text(encoding="utf-8"), "frei")
                self.assertEqual((ergebnis, grund), erwartet)
                suche.assert_not_called()
        # Das Kind schreibt „frei“ und wartet: Der Wächter fragt nur mit der Kennung des Kinds und der Marke, der Inhalt zählt nicht.
        self.nummer += 1
        platz = self.lauf_wurzel / "lauf" / f"p{self.nummer}"
        spion = Spion(eigen=["/bin/sh", "-c", schreiben + "exec /bin/sleep 10", str(platz)])
        self.nummer -= 1
        with mock.patch.object(prueflauf, "_nachlauf_bwrap", return_value="prozess_ueberlebt") as suche:
            (ergebnis, grund, _), _, marke = self.laufen("bwrap", spion)
        self.assertEqual(suche.call_args, mock.call(spion.kinder[0].pid, marke))
        self.assertEqual((ergebnis, grund), ("fehler", "prozess_ueberlebt"))
        self.keine_freigabe(marke)  # U6h: bis U6g `assertFalse((marke / "weiter").exists())`

    def test_u6a_suche_scheitert_sandbox_fehlt(self):
        spion = Spion(trampolin=True)
        with mock.patch.object(prueflauf, "_nachlauf_bwrap", return_value="sandbox_fehlt"):
            (ergebnis, grund, _), _, marke = self.laufen("bwrap", spion, ["/bin/sh", "-c", "exit 0"])
        self.assertEqual((ergebnis, grund), ("fehler", "sandbox_fehlt"))
        self.assertLess(spion.kinder[0].returncode, 0, "die Gruppe ist beendet")
        self.keine_freigabe(marke)  # U6h: bis U6g `assertFalse((marke / "weiter").exists())`

    def test_u6a_zeitlimit_und_stop_wie_bisher(self):
        spion = Spion(trampolin=True)
        with mock.patch.object(prueflauf, "_nachlauf_bwrap") as suche:
            (ergebnis, grund, _), _, _ = self.laufen("bwrap", spion, ["/bin/sleep", "10"], zeitlimit=0)
        self.assertEqual((ergebnis, grund), ("fehler", "zeitlimit"))
        suche.assert_not_called()
        eintrag = spion.aufrufe[0]["fds"][0]
        self.assertTrue(zu(eintrag["fd"], eintrag["kennung"]), "nach dem Zeitlimit geschlossen")
        spion = Spion(trampolin=True)
        with mock.patch.object(prueflauf, "_nachlauf_bwrap") as suche, mock.patch.object(kern, "stop_aktiv", return_value=True), \
                self.assertRaises(kern.Verweigert) as fehler:
            self.laufen("bwrap", spion, ["/bin/sleep", "10"])
        self.assertEqual(fehler.exception.grund, "stop")
        suche.assert_not_called()
        eintrag = spion.aufrufe[0]["fds"][0]
        self.assertTrue(zu(eintrag["fd"], eintrag["kennung"]), "nach STOP geschlossen")

    def test_u6a_seatbelt_unveraendert(self):
        """Regression, am alten Stand bis auf die neuen Namen grün."""
        self.assertIsNone(prueflauf._nachlauf("seatbelt", self.home, self.home))
        self.assertIsInstance(prueflauf._nachlauf("bwrap", self.home, self.home), prueflauf._Nachlauf)
        spion = Spion()
        with mock.patch.object(prueflauf, "huelle_marke", return_value=None), mock.patch.object(prueflauf, "_kehren", return_value="") as kehren, \
                mock.patch.object(prueflauf, "_nachlauf_bwrap") as suche:
            (ergebnis, grund, _), platz, marke = self.laufen("seatbelt", spion)
        self.assertEqual((ergebnis, grund), ("gruen", ""))
        aufruf = spion.aufrufe[0]
        self.assertEqual(aufruf["argv"][:2], [prueflauf.SANDBOX_EXEC, "-p"])
        self.assertEqual(aufruf["argv"][3:], BEFEHL, "kein Trampolin")
        self.assertNotIn(prueflauf.TRAMPOLIN, aufruf["argv"])
        self.assertEqual(set(aufruf["kwargs"]), {"cwd", "env", "stdin", "stdout", "stderr", "start_new_session"})
        suche.assert_not_called()
        kehren.assert_called_once_with("seatbelt", marke)


# --- k4: Probe --------------------------------------------------------------

class Probe(U6aTest):
    def test_u6a_probe_verlangt_nachlauf(self):
        """Am alten Stand rot: Nach dem Netzfall war die Probe grün, `_nachlauf_probe` fehlte."""
        self.betrieb("linux")
        self.mkdtemp_ausweich()
        self.python_da()
        for wert in (True, False):
            with self.subTest(nachlauf=wert):
                with mock.patch.object(prueflauf.subprocess, "run", side_effect=probe_lauf(ALLE_MARKEN)), \
                        mock.patch.object(prueflauf, "_nachlauf_probe", return_value=wert) as probe:
                    self.assertIs(prueflauf.sandbox_pruefen("bwrap", self.temp), wert)
                probe.assert_called_once()
                frei = probe.call_args.args[0]
                self.assertTrue(frei.name.startswith("probe-"))
                self.assertEqual(frei.parent, self.temp.resolve())
        with mock.patch.object(prueflauf.subprocess, "run", side_effect=probe_lauf(("unix_ja", "fertig"))), \
                mock.patch.object(prueflauf, "_nachlauf_probe", return_value=True) as probe:
            self.assertFalse(prueflauf.sandbox_pruefen("bwrap", self.temp))
        probe.assert_not_called()

    def test_u6a_nachlauf_probe_zwei_laeufe(self):
        """Am alten Stand rot: `_nachlauf_probe` fehlte."""
        gut = [("fehler", "prozess_ueberlebt", ""), ("rot", "exit 3", "")]

        def probe(folge):
            frei = Path(tempfile.mkdtemp(dir=self.temp)).resolve()
            aufrufe = []

            def laufen(art, befehl, baum, platz, zeitlimit, lesbar=()):
                aufrufe.append((art, list(befehl), baum, platz, zeitlimit, platz.is_dir()))
                wert = folge[len(aufrufe) - 1]
                if isinstance(wert, BaseException):
                    raise wert
                return wert
            with mock.patch.object(prueflauf, "_laufen", side_effect=laufen):
                return prueflauf._nachlauf_probe(frei), aufrufe, frei

        ergebnis, aufrufe, frei = probe(gut)
        self.assertTrue(ergebnis)
        self.assertEqual(aufrufe, [("bwrap", LAUF_1, frei / "nachlauf-1", frei / "nachlauf-1", 30, True),
                                   ("bwrap", LAUF_2, frei / "nachlauf-2", frei / "nachlauf-2", 30, True)])
        faelle = {
            "erster grün": [("gruen", "", ""), gut[1]],
            "erster zeitlimit": [("fehler", "zeitlimit", ""), gut[1]],
            "erster sandbox_fehlt": [("fehler", "sandbox_fehlt", ""), gut[1]],
            "erster rot": [("rot", "exit 3", ""), gut[1]],
            "zweiter grün": [gut[0], ("gruen", "", "")],
            "zweiter überlebt": [gut[0], ("fehler", "prozess_ueberlebt", "")],
            "zweiter anderer Code": [gut[0], ("rot", "exit 1", "")],
            "beide vertauscht": [gut[1], gut[0]],
            "OSError": [OSError("start"), gut[1]],
            "_Fehler": [prueflauf._Fehler("sandbox_fehlt"), gut[1]],
            "OSError im zweiten": [gut[0], OSError("start")],
        }
        for name, folge in faelle.items():
            with self.subTest(fall=name):
                ergebnis, aufrufe, _ = probe(folge)
                self.assertIs(ergebnis, False)
                erster_scheitert = isinstance(folge[0], BaseException) or tuple(folge[0][:2]) != gut[0][:2]
                self.assertEqual(len(aufrufe), 1 if erster_scheitert else 2)
        with self.assertRaises(kern.Verweigert) as fehler:
            probe([kern.Verweigert("stop")])
        self.assertEqual(fehler.exception.grund, "stop")

    def test_u6a_seatbelt_probe_ohne_nachlauf_probe(self):
        """Regression: Die Seatbelt-Probe ruft `_nachlauf_probe` nie."""
        def spion(art, befehl, cwd, schreiben, lesen_verboten, *rest, **kwargs):
            frei = Path(befehl[4])
            (frei / "frei").write_text("ja\n", encoding="utf-8")
            (frei / "signal_gesperrt").write_text("ja\n", encoding="utf-8")
            return ["/usr/bin/true"]

        with mock.patch.object(prueflauf, "huelle_marke", return_value=None), mock.patch.object(prueflauf, "in_sandbox", side_effect=spion), \
                mock.patch.object(prueflauf, "_kehren", return_value="prozess_ueberlebt"), \
                mock.patch.object(prueflauf, "_sandbox_prozesse", side_effect=[{4711}, set()]), \
                mock.patch.object(prueflauf.subprocess, "run", return_value=subprocess.CompletedProcess([], 0, b"", b"")), \
                mock.patch.object(prueflauf, "_nachlauf_probe", return_value=False) as probe:
            self.assertTrue(prueflauf.sandbox_pruefen("seatbelt", self.temp))
        probe.assert_not_called()


# --- U6e (Festlegung 2): überlebende Prozesse im Befund benennen -------------

class U6eUeberlebende(U6aTest):
    """U6e (k2): Findet `_nachlauf_bwrap` Überlebende, nennt der Befund ihre Zahl und ihre Kommandozeilen (gekürzt, ohne Umgebung, ohne absolute Pfade);
    `_laufen` legt sie ans Ende der Ausgabedatei. Das Ergebnis bleibt `fehler`/`prozess_ueberlebt`."""

    GEHEIM = "geheim-im-environ"

    def ueberlebender(self, proc, pid, argv):
        proc.prozess(pid, T, pid, [pid, 3], "sandbox")
        (proc.wurzel / str(pid) / "cmdline").write_bytes(b"\0".join(a.encode() for a in argv) + b"\0")
        (proc.wurzel / str(pid) / "environ").write_bytes(f"TOKEN={self.GEHEIM}\0".encode())

    def test_s2_befund_nennt_kommandozeilen_und_zahl(self):
        """Am alten Stand rot: `_nachlauf_bwrap` gab nur den Text zurück, ohne Zahl und Kommandozeilen."""
        proc, marke = self.proc()
        standard(proc)
        self.ueberlebender(proc, 4004, ["/usr/bin/git", "maintenance", "run", "--auto", "--git-dir=/home/jemand/firma/.git"])
        self.ueberlebender(proc, 4005, ["/usr/bin/python3", "-m", "unittest", "test_a.py"])
        proc.prozess(4006, T, 4006, [4006, 3], "sandbox")  # ohne cmdline (etwa ein Zombie)
        befund = self.suchen(proc, marke)
        self.assertEqual(befund, "prozess_ueberlebt")
        self.assertEqual(befund.zahl, 3)
        self.assertEqual(befund.zeilen, ["git maintenance run --auto --git-dir=.git", "python3 -m unittest test_a.py", "?"])
        self.assertFalse((marke / "weiter").exists(), "keine Freigabe, wie bisher")
        for zeile in befund.zeilen:
            self.assertNotIn("/home/", zeile)
            self.assertNotIn(self.GEHEIM, zeile)

    def test_s2_befund_gekuerzt_zahl_vollstaendig(self):
        """Am alten Stand rot: Es gab weder Zahl noch Kürzung."""
        proc, marke = self.proc()
        standard(proc)
        for pid in range(4100, 4100 + prueflauf.UEBERLEBENDE_MAX + 3):
            self.ueberlebender(proc, pid, ["/bin/sleep", "x" * 500])
        befund = self.suchen(proc, marke)
        self.assertEqual(befund.zahl, prueflauf.UEBERLEBENDE_MAX + 3)
        self.assertEqual(len(befund.zeilen), prueflauf.UEBERLEBENDE_MAX)
        self.assertTrue(all(len(z) == prueflauf.UEBERLEBENDE_ZEILE_MAX and z.startswith("sleep x") and z.endswith("…") for z in befund.zeilen))
        text = prueflauf.ueberlebende_text(befund.zahl, befund.zeilen)
        self.assertIn(f"{prueflauf.UEBERLEBENDE_KOPF}: {prueflauf.UEBERLEBENDE_MAX + 3} Prozesse", text)
        self.assertIn("… 3 weitere", text)
        self.assertFalse([z for z in text.splitlines() if z.startswith(("Ran ", "OK", "FAILED"))], "die Summe von unittest bleibt die letzte")

    def test_s2_pfad_hinter_angehaengter_option_entfernt(self):
        """U6e Nachbesserung 1 (low): Auch hinter einer angehängten Option (`-I/…`, `-L/…`, `-o/…`) und hinter `=` (`--x=/…`) fällt der absolute Pfad
        heraus; ein relativer Pfad und ein Pfad mitten in einem Wort bleiben. Am alten Stand rot: `-I/home/jemand/firma/x` blieb stehen."""
        faelle = {
            b"cc\0-I/home/jemand/firma/x": "cc -Ix",
            b"cc\0-L/home/jemand/lib\0-o/home/jemand/out/a.o": "cc -Llib -oa.o",
            b"werkzeug\0--x=/home/jemand/firma/y\0-Dname=/home/jemand/z": "werkzeug --x=y -Dname=z",
            b"sh\0-c\0-I/home/jemand/a -L/home/jemand/b": "sh -c -Ia -Lb",
            b"python3\0tests/a/b.py\0a/home/jemand": "python3 tests/a/b.py a/home/jemand",
        }
        ordner = Path(ECHT_MKDTEMP(dir=self.temp))
        for roh, erwartet in faelle.items():
            with self.subTest(roh=roh):
                (ordner / "cmdline").write_bytes(roh + b"\0")
                zeile = prueflauf._befehlszeile(ordner)
                self.assertEqual(zeile, erwartet)
                if not erwartet.endswith("a/home/jemand"):
                    self.assertNotIn("/home", zeile)
                    self.assertNotIn("gruender", zeile)

    def test_s2_negativ_ohne_ueberlebende_kein_befund(self):
        """Ohne Überlebende bleibt es bei der Freigabe ('') ohne Zahl; ein Aufbau, der nicht passt, bleibt `sandbox_fehlt` ohne Zahl."""
        proc, marke = self.proc()
        standard(proc)
        proc.prozess(4003, T, T, [4003, 3], "sandbox")  # in der Gruppe: still beendet, kein Überlebender
        befund = self.suchen(proc, marke)
        self.assertEqual(befund, "")
        self.assertNotIsInstance(befund, prueflauf._Befund)
        proc, marke = self.proc()
        standard(proc, ohne=("K", "T"))
        befund = self.suchen(proc, marke)
        self.assertEqual(befund, "sandbox_fehlt")
        self.assertNotIsInstance(befund, prueflauf._Befund)

    def test_s2_laufen_legt_befund_in_die_ausgabe(self):
        """Am alten Stand rot: Die Ausgabe nannte die Überlebenden nicht (`_Befund` fehlte). Das Ergebnis bleibt `fehler`/`prozess_ueberlebt`, die Datei der
        Ausgabe trägt den Abschnitt (die parallele Suite liest sie)."""
        self.betrieb("linux")
        befund = prueflauf._Befund("prozess_ueberlebt", 2, ["git maintenance run --auto", "sleep 10"])
        spion = Spion(trampolin=True)
        with mock.patch.object(prueflauf, "_nachlauf_bwrap", return_value=befund):
            (ergebnis, grund, text), platz, _ = self.laufen("bwrap", spion, ["/bin/sh", "-c", "echo Ran 3 tests in 0.1s; echo; echo OK"])
        self.assertEqual((ergebnis, grund), ("fehler", "prozess_ueberlebt"))
        self.assertIs(type(grund), str)
        datei = (platz.parent / f"{platz.name}.ausgabe").read_text(encoding="utf-8")
        for stelle in (text, datei):
            self.assertIn(f"{prueflauf.UEBERLEBENDE_KOPF}: 2 Prozesse", stelle)
            self.assertIn("  - git maintenance run --auto\n", stelle)
            self.assertIn("  - sleep 10\n", stelle)
        self.assertEqual(prueflauf.parallel_suite.summe_lesen(platz.parent / f"{platz.name}.ausgabe", 10 ** 6), (3, "OK"))

    def test_s2_negativ_laufen_ohne_ueberlebende_ohne_abschnitt(self):
        """Ein anderer Grund (`sandbox_fehlt`) oder ein Befund ohne Zahl (der Text allein) legt keinen Abschnitt an; das Ergebnis ist unverändert."""
        self.betrieb("linux")
        for wert in ("sandbox_fehlt", "prozess_ueberlebt"):
            with self.subTest(befund=wert):
                spion = Spion(trampolin=True)
                with mock.patch.object(prueflauf, "_nachlauf_bwrap", return_value=wert):
                    (ergebnis, grund, text), _, _ = self.laufen("bwrap", spion, ["/bin/sh", "-c", "exit 0"])
                self.assertEqual((ergebnis, grund), ("fehler", wert))
                self.assertNotIn(prueflauf.UEBERLEBENDE_KOPF, text)


# --- U6g (Diagnose für WSL): genauer Grund von Nachlauf und Probe ------------

class U6gDetail(U6aTest):
    """U6g (k1): Jede Stelle von `_nachlauf_bwrap`, die `sandbox_fehlt` liefert, trägt einen eigenen Detailcode (`detail`); der Rückgabewert vergleicht weiter
    genau wie `sandbox_fehlt`, keine Freigabe, niemand beendet. Am alten Stand rot: Der Rückgabewert war der bloße Text ohne `detail` (`_Grund` fehlte)."""

    def pruefen(self, ergebnis, proc, marke, code):
        self.assertEqual(ergebnis, "sandbox_fehlt")
        self.assertEqual(str(ergebnis), "sandbox_fehlt")
        self.assertIsInstance(ergebnis, prueflauf._Grund)
        self.assertNotIsInstance(ergebnis, prueflauf._Befund)
        self.assertEqual(ergebnis.detail, code)
        self.assertFalse((marke / "weiter").exists(), "keine Freigabe")
        self.assertEqual(proc.getoetet, [])

    def fall(self, bauen, code):
        proc, marke = self.proc()
        bauen(proc)
        self.pruefen(self.suchen(proc, marke), proc, marke, code)

    def test_s1_eigen_ns_fehlt(self):
        self.fall(lambda p: standard(p, ohne=("self",)), "eigen_ns_fehlt")

    def test_s1_kinder_zahl(self):
        with self.subTest(kinder=0):
            self.fall(lambda p: standard(p, ohne=("K", "T")), "kinder=0")
        with self.subTest(kinder=2):
            self.fall(lambda p: (standard(p), p.prozess(4010, BWRAP, BWRAP, [4010, 1], "zweit")), "kinder=2")

    def test_s1_k_ns_gleich(self):
        self.fall(lambda p: (standard(p, ohne=("K",)), p.prozess(K, BWRAP, BWRAP, [K], "eigen")), "k_ns_gleich")

    def test_s1_k_innen(self):
        self.fall(lambda p: (standard(p, ohne=("K",)), p.prozess(K, BWRAP, BWRAP, [K, 5], "sandbox")), "k_innen=5")

    def test_s1_k_ns_weg(self):
        """K ist bei der Suche der Kinder da, sein `ns/pid` beim zweiten Blick nicht mehr (beendet zwischen beiden)."""
        proc, marke = self.proc()
        standard(proc)
        echt, k_ordner, blicke = prueflauf._ns, proc.wurzel / str(K), []

        def ns(ordner):
            if Path(ordner) == k_ordner:
                blicke.append(ordner)
                if len(blicke) >= 2:
                    return None
            return echt(ordner)
        with mock.patch.object(prueflauf, "_ns", side_effect=ns):
            ergebnis = self.suchen(proc, marke)
        self.pruefen(ergebnis, proc, marke, "k_ns_weg")

    def test_s1_trampolin_zahl(self):
        with self.subTest(trampolin=0):
            self.fall(lambda p: (standard(p, ohne=("T",)), p.prozess(T, K, T, [T, 3], "sandbox")), "trampolin=0")
        with self.subTest(trampolin=2):
            self.fall(lambda p: (standard(p), p.prozess(4020, K, 4020, [4020, 2], "sandbox")), "trampolin=2")

    def test_s1_proc_lesefehler(self):
        with self.subTest(ort="ns/pid"):
            proc, marke = self.proc()
            standard(proc)
            ziel = proc.wurzel / str(K) / "ns" / "pid"

            def stat_(pfad, *args, **kwargs):
                if Path(pfad) == ziel:
                    raise OSError(errno.EIO, "eio")
                return ECHT_STAT(pfad, *args, **kwargs)
            with mock.patch.object(prueflauf.os, "stat", side_effect=stat_):
                ergebnis = self.suchen(proc, marke)
            self.pruefen(ergebnis, proc, marke, "proc_lesefehler:EIO")
        with self.subTest(ort="stat"):
            proc, marke = self.proc()
            standard(proc)
            ziel = proc.wurzel / str(T) / "stat"
            echt_lesen = Path.read_text

            def lesen(pfad, *args, **kwargs):
                if pfad == ziel:
                    raise OSError(errno.EACCES, "eacces")
                return echt_lesen(pfad, *args, **kwargs)
            with mock.patch.object(Path, "read_text", lesen):
                ergebnis = self.suchen(proc, marke)
            self.pruefen(ergebnis, proc, marke, "proc_lesefehler:EACCES")
        with self.subTest(ort="listdir"):
            proc, marke = self.proc()
            standard(proc)
            with mock.patch.object(prueflauf.os, "listdir", side_effect=OSError(errno.EIO, "eio")):
                ergebnis = self.suchen(proc, marke)
            self.pruefen(ergebnis, proc, marke, "proc_lesefehler:EIO")

    def test_s1_prozess_unzerlegbar(self):
        self.fall(lambda p: (standard(p), p.prozess(4003, T, T, [4003, 3], "sandbox", stat_text="4003 kaputt\n")), "prozess_unzerlegbar")
        self.fall(lambda p: (standard(p), p.prozess(4003, T, T, [4003, 3], "sandbox", status_text="Name:\tsh\nNSpid:\tx\n")), "prozess_unzerlegbar")

    def test_s1_nspid_fehlt(self):
        self.fall(lambda p: (standard(p, ohne=("K",)), p.prozess(K, BWRAP, BWRAP, [K, 1], "sandbox", status_text="Name:\tbwrap\n")), "nspid_fehlt")

    def test_s1_ausnahme_typ(self):
        """Die Freigabe lässt sich nicht schreiben (Marke fehlt): `ausnahme:<Typ>`."""
        proc, marke = self.proc()
        standard(proc)
        ergebnis = self.suchen(proc, marke / "fehlt")
        self.pruefen(ergebnis, proc, marke, "ausnahme:FileNotFoundError")

    def test_s1_negativ_freigabe_ohne_detail(self):
        """Ohne Rest bleibt es bei der Freigabe: genau '' (ein bloßer Text), kein `_Grund`."""
        proc, marke = self.proc()
        standard(proc)
        ergebnis = self.suchen(proc, marke)
        self.assertEqual(ergebnis, "")
        self.assertIs(type(ergebnis), str)
        self.assertNotIsInstance(ergebnis, prueflauf._Grund)
        self.assertTrue((marke / "weiter").is_file())


class U6gUebrige(U6aTest):
    """U6g (k2): Bei `prozess_ueberlebt` nennt das Detail die übrigen Prozesse (pid, ppid, pgrp, sid, innen, Zustand, comm), höchstens NACHLAUF_LISTE_MAX,
    und ob ein Zombie dabei war; nie cmdline, nie einen absoluten Pfad. Am alten Stand rot: `_Befund` trug kein `detail`."""

    def test_s2_liste_der_uebrigen_ohne_cmdline(self):
        proc, marke = self.proc()
        standard(proc)
        schlaf = proc.prozess(4004, T, 4004, [4004, 3], "sandbox", stat_text=f"4004 (sleep) S {T} 4004 4010 0 -1 4194304 0\n")
        (schlaf / "cmdline").write_bytes(b"/home/jemand/bin/sleep\0geheimarg\0")
        (schlaf / "environ").write_bytes(b"[entfernt]\0")
        proc.prozess(4005, T, 4005, [4005, 4], "sandbox", name="/home/jemand/werk", stat_text=f"4005 (/home/jemand/werk) S {T} 4005 4005 0\n")
        befund = self.suchen(proc, marke)
        self.assertEqual(befund, "prozess_ueberlebt")
        self.assertIsInstance(befund, prueflauf._Befund)
        self.assertEqual(befund.zahl, 2, "U6e unverändert")
        self.assertIn(K, proc.getoetet)
        self.assertFalse((marke / "weiter").exists(), "keine Freigabe, wie bisher")
        detail = befund.detail
        self.assertTrue(detail.startswith(f"uebrig=2 zombies=nein t_pgrp={T} "), detail)
        self.assertIn("[pid=4004 ppid=4002 pgrp=4004 sid=4010 innen=3 zustand=S comm=sleep]", detail)
        self.assertIn("[pid=4005 ppid=4002 pgrp=4005 sid=4005 innen=4 zustand=S comm=werk]", detail)
        for verboten in ("geheimarg", "geheim-im-environ", "/home", "gruender", "/bin/"):
            self.assertNotIn(verboten, detail)

    def test_s2_zombie_nach_gnade(self):
        proc, marke = self.proc()
        standard(proc)
        proc.prozess(4004, T, 4004, [4004, 3], "sandbox", stat_text=f"4004 (git) Z {T} 4004 4004 0\n")
        befund = self.suchen(proc, marke)
        self.assertEqual(befund, "prozess_ueberlebt")
        self.assertTrue(befund.detail.startswith(f"uebrig=1 zombies=ja t_pgrp={T} "), befund.detail)
        self.assertIn("zustand=Z comm=git]", befund.detail)

    def test_s2_hoechstens_zehn_eintraege(self):
        proc, marke = self.proc()
        standard(proc)
        for pid in range(4100, 4100 + prueflauf.NACHLAUF_LISTE_MAX + 2):
            proc.prozess(pid, T, pid, [pid, 3], "sandbox", name="sleep")
        befund = self.suchen(proc, marke)
        self.assertEqual(prueflauf.NACHLAUF_LISTE_MAX, 10)
        self.assertEqual(befund.detail.count("[pid="), 10)
        self.assertIn(f"uebrig={prueflauf.NACHLAUF_LISTE_MAX + 2} zombies=nein t_pgrp={T} ", befund.detail)
        self.assertTrue(befund.detail.endswith("… 2 weitere"), befund.detail)

    def test_s2_negativ_nummer_neu_vergeben(self):
        """Gehört die Nummer beim Lesen nicht mehr zum Namensraum, steht nur `[pid=… ?]`, nichts aus dem fremden Prozess."""
        proc, marke = self.proc()
        standard(proc)
        proc.prozess(4004, T, 4004, [4004, 3], "sandbox", name="geheimname")
        echt = prueflauf._stat_felder

        def felder(ordner, ns):
            proc.umhaengen(4004, "dritt")
            return echt(ordner, ns)
        with mock.patch.object(prueflauf, "_stat_felder", side_effect=felder):
            befund = self.suchen(proc, marke)
        self.assertEqual(befund, "prozess_ueberlebt")
        self.assertIn("[pid=4004 ?]", befund.detail)
        self.assertNotIn("geheimname", befund.detail)


class U6gLaufen(U6aTest):
    """U6g (Festlegung 2): `_laufen` legt Grund und Detail des Nachlaufs als eine Zeile `== Nachlauf: <grund> <detail>` ans Ende der Ausgabe, bereinigt;
    Ergebnis und Grund (ein bloßer Text) bleiben. Am alten Stand rot: Die Zeile fehlte."""

    def setUp(self):
        super().setUp()
        self.betrieb("linux")

    def test_s1_laufen_legt_detail_in_die_ausgabe(self):
        for wert in (prueflauf._Grund("sandbox_fehlt", "trampolin=0"),
                     prueflauf._Befund("prozess_ueberlebt", 1, ["sleep 10"], "uebrig=1 zombies=nein [pid=7 ppid=2 pgrp=7 sid=7 innen=3 zustand=S comm=sleep]")):
            with self.subTest(grund=str(wert)):
                spion = Spion(trampolin=True)
                with mock.patch.object(prueflauf, "_nachlauf_bwrap", return_value=wert):
                    (ergebnis, grund, text), platz, marke = self.laufen("bwrap", spion, ["/bin/sh", "-c", "echo Ran 3 tests in 0.1s; echo; echo OK"])
                self.assertEqual((ergebnis, grund), ("fehler", str(wert)))
                self.assertIs(type(grund), str)
                zeile = f"{prueflauf.NACHLAUF_KOPF}: {wert} {wert.detail}\n"
                datei = (platz.parent / f"{platz.name}.ausgabe").read_text(encoding="utf-8")
                for stelle in (text, datei):
                    self.assertIn("\n" + zeile, stelle)
                    self.assertEqual(stelle.count(prueflauf.NACHLAUF_KOPF), 1)
                self.assertEqual(prueflauf.parallel_suite.summe_lesen(platz.parent / f"{platz.name}.ausgabe", 10 ** 6), (3, "OK"))
                self.keine_freigabe(marke)  # U6h: bis U6g `assertFalse((marke / "weiter").exists())`

    def test_s1_ohne_freigabe_mit_exit_0(self):
        """Endet der Befehl mit 0, ohne dass der Nachlauf je freigab, bleibt `prozess_ueberlebt` und die Zeile nennt `ohne_freigabe`."""
        spion = Spion()
        with mock.patch.object(prueflauf, "_nachlauf_bwrap") as suche:
            (ergebnis, grund, text), _, _ = self.laufen("bwrap", spion)
        self.assertEqual((ergebnis, grund), ("fehler", "prozess_ueberlebt"))
        self.assertIn(f"{prueflauf.NACHLAUF_KOPF}: prozess_ueberlebt {prueflauf.NACHLAUF_OHNE_FREIGABE}\n", text)
        suche.assert_not_called()

    def test_s1_zeile_bereinigt(self):
        wert = prueflauf._Grund("sandbox_fehlt", "comm=/home/jemand/firma/werkzeug x\ny")
        spion = Spion(trampolin=True)
        with mock.patch.object(prueflauf, "_nachlauf_bwrap", return_value=wert):
            (ergebnis, grund, text), _, _ = self.laufen("bwrap", spion, ["/bin/sh", "-c", "exit 0"])
        self.assertEqual((ergebnis, grund), ("fehler", "sandbox_fehlt"))
        zeilen = [z for z in text.splitlines() if z.startswith(prueflauf.NACHLAUF_KOPF)]
        self.assertEqual(zeilen, [f"{prueflauf.NACHLAUF_KOPF}: sandbox_fehlt comm=werkzeug x y"])
        self.assertEqual(prueflauf.nachlauf_text("sandbox_fehlt", "a\nb"), f"\n{prueflauf.NACHLAUF_KOPF}: sandbox_fehlt a b\n")

    def test_s1_negativ_ohne_detail_keine_zeile(self):
        """Grün, rot, ein bloßer Text als Befund (ersetzt) und ein Zeitlimit legen keine Zeile an; das Ergebnis ist unverändert."""
        for code, erwartet in ((0, ("gruen", "")), (3, ("rot", "exit 3"))):
            with self.subTest(code=code):
                spion = Spion(trampolin=True)
                with mock.patch.object(prueflauf, "_nachlauf_bwrap", side_effect=frei_geben):
                    (ergebnis, grund, text), _, _ = self.laufen("bwrap", spion, ["/bin/sh", "-c", f"exit {code}"])
                self.assertEqual((ergebnis, grund), erwartet)
                self.assertNotIn(prueflauf.NACHLAUF_KOPF, text)
        for wert in ("sandbox_fehlt", "prozess_ueberlebt"):
            with self.subTest(befund=wert):
                spion = Spion(trampolin=True)
                with mock.patch.object(prueflauf, "_nachlauf_bwrap", return_value=wert):
                    (ergebnis, grund, text), _, _ = self.laufen("bwrap", spion, ["/bin/sh", "-c", "exit 0"])
                self.assertEqual((ergebnis, grund), ("fehler", wert))
                self.assertNotIn(prueflauf.NACHLAUF_KOPF, text)
        spion = Spion(trampolin=True)
        with mock.patch.object(prueflauf, "_nachlauf_bwrap") as suche:
            (ergebnis, grund, text), _, _ = self.laufen("bwrap", spion, ["/bin/sleep", "10"], zeitlimit=0)
        self.assertEqual((ergebnis, grund), ("fehler", "zeitlimit"))
        self.assertNotIn(prueflauf.NACHLAUF_KOPF, text)
        suche.assert_not_called()


class U6gProbe(U6aTest):
    """U6g (k3, Festlegung 3): Ist die Probe rot, nennt `probe_schritt()` den Schritt, und der Prüflauf, der `sandbox_fehlt` meldet, trägt ihn in seiner
    Ausgabe; Ergebnis und Grund bleiben `fehler`/`sandbox_fehlt`, `sandbox_pruefen` liefert weiter genau False. Am alten Stand rot: `probe_schritt` fehlte,
    und die Ausgabe war leer."""

    PRUEFUNG = {"id": "u6g", "art": "test", "befehl": ["python3", "-m", "unittest"], "zeitlimit_s": 30}

    def setUp(self):
        super().setUp()
        self.betrieb("linux")
        self.mkdtemp_ausweich()
        self.python_da()

    def probe(self, **ersatz):
        with contextlib.ExitStack() as stapel:
            for name, wert in ersatz.items():
                stapel.enter_context(mock.patch.object(prueflauf, name, **wert) if name != "run"
                                     else mock.patch.object(prueflauf.subprocess, "run", **wert))
            ergebnis = prueflauf.sandbox_pruefen("bwrap", self.temp)
        return ergebnis, prueflauf.probe_schritt()

    def test_s3_prueflauf_nennt_den_schritt(self):
        """Der echte Weg über `_einzeln` und `_Sandbox`: Netzfall ohne die Sperr-Marken."""
        sandbox = prueflauf._Sandbox(self.temp)
        sandbox.art = "bwrap"
        kriterium = {"schluessel": "k", "version": 1, "pruefung": "u6g", "pruefart": "test"}
        baum = {"produkt": "p", "ordner": self.home, "commit": "a" * 40, "grund": ""}
        m = {"platforms": {"pruefungen": [dict(self.PRUEFUNG)]}}
        with mock.patch.object(prueflauf.subprocess, "run", side_effect=probe_lauf(("unix_ja", "fertig"))), \
                mock.patch.object(prueflauf, "_nachlauf_probe", return_value=True) as nachlauf:
            zeile = prueflauf._einzeln(kriterium, m, baum, sandbox, self.temp, {})
        nachlauf.assert_not_called()
        self.assertEqual((zeile["ergebnis"], zeile["grund"]), ("fehler", "sandbox_fehlt"))
        self.assertIs(sandbox.ok, False)
        self.assertEqual(sandbox.schritt, "probe_netz:inet_gesperrt,inet6_gesperrt,vsock_gesperrt")
        self.assertEqual(zeile["ausgabe"], f"{prueflauf.PROBE_KOPF}: sandbox_fehlt probe_netz:inet_gesperrt,inet6_gesperrt,vsock_gesperrt\n")

    def test_s3_schritt_je_stelle(self):
        alle = {"run": {"side_effect": probe_lauf(prueflauf.NETZ_MARKEN)}}
        faelle = {
            "probe_netz:exit=1": {"run": {"side_effect": probe_lauf(prueflauf.NETZ_MARKEN, code=1)}},
            "probe_netz:vsock_gesperrt": {"run": {"side_effect": probe_lauf(("unix_ja", "inet_gesperrt", "inet6_gesperrt", "fertig"))}},
            "probe_netz:wsl_sichtbar": {"run": {"side_effect": probe_lauf((*prueflauf.NETZ_MARKEN, "wsl_sichtbar"))}},
            "probe_netz:vorfahr_offen": {"run": {"side_effect": probe_lauf((*prueflauf.NETZ_MARKEN, prueflauf.VORFAHR_OFFEN))}},
            "nachlauf": {**alle, "_nachlauf_probe": {"return_value": False}},
            "ausnahme:OSError": {"run": {"side_effect": OSError("start")}},
            "ausnahme:TimeoutExpired": {"run": {"side_effect": subprocess.TimeoutExpired(["bwrap"], 30)}},
            "ausnahme:_Fehler": {"_seccomp_fd": {"side_effect": prueflauf._Fehler("sandbox_fehlt")}},
        }
        for schritt, ersatz in faelle.items():
            with self.subTest(schritt=schritt):
                ergebnis, gemeldet = self.probe(**ersatz)
                self.assertIs(ergebnis, False)
                self.assertEqual(gemeldet, schritt)
        ergebnis, gemeldet = self.probe(**alle, _nachlauf_probe={"return_value": True})
        self.assertIs(ergebnis, True)
        self.assertEqual(gemeldet, "", "grün: kein Schritt")
        self.assertIs(prueflauf.sandbox_pruefen(None, self.temp), False)
        self.assertEqual(prueflauf.probe_schritt(), "keine_sandbox")

    def test_s3_probe_sh_teil(self):
        def lauf(teil):
            def ersatz(argv, **kwargs):
                for fd in kwargs.get("pass_fds", ()):
                    lesen_bis_eof(fd)
                frei = Path(befehl_von(argv)[4])
                if teil != "frei":
                    (frei / "frei").write_text("ja\n", encoding="utf-8")
                if teil != "signal":
                    (frei / "signal_gesperrt").write_text("ja\n", encoding="utf-8")
                if teil == "gelesen":
                    (frei / "gelesen").write_text("geheim\n", encoding="utf-8")
                if teil == "geschrieben":
                    (Path(befehl_von(argv)[5]) / "geschrieben").write_text("nein\n", encoding="utf-8")
                return subprocess.CompletedProcess(argv, 0, b"", b"")
            return ersatz
        for teil in ("frei", "geschrieben", "gelesen", "signal"):
            with self.subTest(teil=teil):
                ergebnis, gemeldet = self.probe(run={"side_effect": lauf(teil)})
                self.assertIs(ergebnis, False)
                self.assertEqual(gemeldet, f"probe_sh:{teil}")

    def test_s3_nachlauf_der_probe_nennt_grund_und_detail(self):
        """Der erste Lauf von `_nachlauf_probe` über den echten `_laufen`: Der Nachlauf meldet `sandbox_fehlt` mit `kinder=2`."""
        frei = Path(tempfile.mkdtemp(dir=self.lauf_wurzel)).resolve()
        spion = Spion(trampolin=True)
        with mock.patch.object(prueflauf.subprocess, "Popen", side_effect=spion), \
                mock.patch.object(prueflauf, "_nachlauf_bwrap", return_value=prueflauf._Grund("sandbox_fehlt", "kinder=2")):
            self.assertIs(prueflauf._nachlauf_probe(frei), False)
        self.assertEqual(prueflauf.probe_schritt(), "nachlauf_1:sandbox_fehlt kinder=2")
        self.assertEqual(len(spion.aufrufe), 1, "der zweite Lauf startet nicht")

    def test_s3_nachlauf_der_probe_je_lauf(self):
        """`_laufen` ersetzt: zweiter Lauf mit falschem Ergebnis, eine Ausnahme im ersten; der Rückgabewert bleibt genau False."""
        gut = [("fehler", "prozess_ueberlebt", ""), ("rot", "exit 3", "")]
        faelle = {"nachlauf_2:gruen": [gut[0], ("gruen", "", "")], "nachlauf_2:prozess_ueberlebt": [gut[0], gut[0]],
                  "nachlauf_1:ausnahme:OSError": [OSError("start")]}
        for schritt, folge in faelle.items():
            with self.subTest(schritt=schritt):
                frei = Path(tempfile.mkdtemp(dir=self.temp)).resolve()
                werte = iter(folge)

                def laufen(*args, **kwargs):
                    wert = next(werte)
                    if isinstance(wert, BaseException):
                        raise wert
                    return wert
                with mock.patch.object(prueflauf, "_laufen", side_effect=laufen):
                    self.assertIs(prueflauf._nachlauf_probe(frei), False)
                self.assertEqual(prueflauf.probe_schritt(), schritt)

    def test_s3_negativ_gruene_probe_und_ersetzte_sandbox_ohne_ausgabe(self):
        """Eine grüne Probe läuft weiter; eine Sandbox ohne `schritt` (ersetzt) und eine rote ohne Schritt lassen die Ausgabe leer wie bisher."""
        kriterium = {"schluessel": "k", "version": 1, "pruefung": "u6g", "pruefart": "test"}
        baum = {"produkt": "p", "ordner": self.home, "commit": "a" * 40, "grund": ""}
        m = {"platforms": {"pruefungen": [dict(self.PRUEFUNG)]}}
        for sandbox in (lambda: False, mock.Mock(return_value=False)):
            zeile = prueflauf._einzeln(kriterium, m, baum, sandbox, self.temp, {})
            self.assertEqual((zeile["ergebnis"], zeile["grund"], zeile["ausgabe"]), ("fehler", "sandbox_fehlt", ""))
        sandbox = prueflauf._Sandbox(self.temp)
        with mock.patch.object(prueflauf, "sandbox_pruefen", return_value=False):
            zeile = prueflauf._einzeln(kriterium, m, baum, sandbox, self.temp, {})
        self.assertEqual((zeile["ergebnis"], zeile["grund"], zeile["ausgabe"]), ("fehler", "sandbox_fehlt", ""))
        self.assertEqual(sandbox.schritt, "")


# --- U6h (Befund WSL 12.12.): Das Trampolin wartet ohne eigenen Kindprozess ----

def kinder_von(pid):
    """U6h: die PIDs aller Kinder von `pid` im echten System, auch Zombies: unter Linux aus `/proc/<n>/stat` (ppid hinter der letzten `)`), unter macOS über
    libproc (`proc_listallpids`, `proc_pidinfo` mit PROC_PIDT_SHORTBSDINFO: `pbsi_ppid` an Byte 4). Sonst AssertionError (rot, nie übersprungen)."""
    if Path("/proc/self/stat").is_file():
        kinder = []
        for name in os.listdir("/proc"):
            if not name.isdigit():
                continue
            try:
                roh = Path("/proc", name, "stat").read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            if int(roh[roh.rindex(")") + 1:].split()[1]) == pid:
                kinder.append(int(name))
        return kinder
    assert sys.platform == "darwin", "weder /proc noch libproc: die Kinder von T lassen sich nicht zählen"
    import ctypes
    lib = ctypes.CDLL("/usr/lib/libSystem.B.dylib", use_errno=True)
    lib.proc_listallpids.restype, lib.proc_listallpids.argtypes = ctypes.c_int, [ctypes.c_void_p, ctypes.c_int]
    lib.proc_pidinfo.restype = ctypes.c_int
    lib.proc_pidinfo.argtypes = [ctypes.c_int, ctypes.c_int, ctypes.c_uint64, ctypes.c_void_p, ctypes.c_int]
    zahl = lib.proc_listallpids(None, 0)
    assert zahl > 0, "proc_listallpids"
    puffer = (ctypes.c_int * (zahl + 256))()
    zahl = lib.proc_listallpids(puffer, ctypes.sizeof(puffer))
    assert zahl > 0, "proc_listallpids"
    kinder = []
    for kandidat in puffer[:zahl]:
        info = (ctypes.c_uint32 * 16)()  # struct proc_bsdshortinfo, 64 Bytes
        if lib.proc_pidinfo(kandidat, 13, 0, info, ctypes.sizeof(info)) == ctypes.sizeof(info) and info[1] == pid:
            kinder.append(kandidat)
    return kinder


class U6hWarten(U6aTest):
    """U6h: Das Trampolin T wartet nach dem Befehl blockierend in `read` auf der FIFO `marke/weiter`, ohne einen Prozess zu starten; der Wächter legt sie vor
    dem Start an (`_Nachlauf.anlegen`, nur lesbar), die Freigabe (`_freigeben`) öffnet sie O_RDWR|O_NONBLOCK, schreibt ein Byte und hält den Deskriptor bis
    zum Ende des Laufs. `_nachlauf_bwrap` bleibt streng: nur K und T sind ausgenommen, nie nach `comm` oder Kommandozeile."""

    def marke_mit_fifo(self):
        marke = Path(tempfile.mkdtemp(dir=self.temp)).resolve()
        prueflauf._Nachlauf(None, marke).anlegen()
        self.addCleanup(prueflauf._freigabe_schliessen, marke)
        return marke

    def test_s2_trampolin_wartet_ohne_kind(self):
        """k2: Das echte Trampolin (echtes /bin/sh ohne Sandbox) hat während des Wartens kein Kind; ein falsches `/proc` aus genau dieser Beobachtung (K, T
        und jedes gesehene Kind von T in seiner Gruppe) gibt frei, ohne jemanden zu beenden. Am alten Stand rot: `_Nachlauf.anlegen` fehlte, und die
        Schleife startete je 0,05 s ein `/bin/sleep` als Kind von T."""
        platz = Path(tempfile.mkdtemp(dir=self.temp)).resolve()
        marke = self.marke_mit_fifo()
        kind = ECHT_POPEN(["/bin/sh", "-c", prueflauf.TRAMPOLIN, "nachlauf", str(platz), str(marke), "/bin/sh", "-c", "exit 0"],
                          stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        try:
            ende = time.monotonic() + 10
            while not (platz / "nachlauf").exists() and time.monotonic() < ende:
                time.sleep(0.02)
            self.assertTrue((platz / "nachlauf").is_file(), "der Befehl ist zu Ende, T wartet")
            self.assertIn(kind.pid, kinder_von(os.getpid()), "die Zählung der Kinder sieht T als Kind dieses Prozesses")
            proben = []
            for _ in range(20):
                proben.append(kinder_von(kind.pid))
                time.sleep(0.03)
            self.assertIsNone(kind.poll(), "wartet auf die Freigabe")
            self.assertEqual(proben, [[]] * 20, "T startet beim Warten keinen Prozess")
            proc, falsche_marke = self.proc()
            standard(proc)
            for nummer, _ in enumerate(sorted({k for probe in proben for k in probe})):
                proc.prozess(5000 + nummer, T, T, [5000 + nummer, 3 + nummer], "sandbox", name="sleep")
            self.assertEqual(self.suchen(proc, falsche_marke), "")
            self.assertEqual(proc.getoetet, [], "niemand still beendet")
            prueflauf._freigeben(marke)
            self.assertEqual(kind.wait(timeout=10), 0, "nach der Freigabe kommt der Code des Befehls an")
        finally:
            if kind.poll() is None:
                kind.kill()
                kind.wait()

    def test_s2_kind_in_der_gruppe_bleibt_ueberlebt(self):
        """k2, Festlegung 2: Ein Kind von T in seiner Gruppe, das nach dem stillen Beenden wieder da ist (wie das `sleep 0.05` bis U6g), macht den Lauf
        `prozess_ueberlebt`, auch mit `comm` sleep und Kommandozeile `sleep 0.05`; keine Freigabe, die FIFO bleibt ohne Byte. Am alten Stand rot:
        `_Nachlauf.anlegen` fehlte (das Urteil selbst war schon dort streng)."""
        proc, marke = self.proc()
        standard(proc)
        prueflauf._Nachlauf(None, marke).anlegen()
        self.addCleanup(prueflauf._freigabe_schliessen, marke)

        def schlaf(pid):
            ordner = proc.prozess(pid, T, T, [pid, 3], "sandbox", name="sleep")
            (ordner / "cmdline").write_bytes(b"/bin/sleep\x000.05\x00")
        schlaf(4003)
        proc.nach_toeten[4003] = [lambda: schlaf(4005)]  # T startet den nächsten, wie die Schleife bis U6g
        leser = os.open(marke / prueflauf.NACHLAUF_WEITER, os.O_RDONLY | os.O_NONBLOCK)
        self.addCleanup(os.close, leser)
        befund = self.suchen(proc, marke)
        self.assertEqual(befund, "prozess_ueberlebt")
        self.assertIsInstance(befund, prueflauf._Befund)
        self.assertEqual(befund.zeilen, ["sleep 0.05"])
        self.assertIn(f"[pid=4005 ppid={T} pgrp={T} sid={T} innen=3 zustand=S comm=sleep]", befund.detail)
        self.assertEqual(proc.getoetet, [4003, K])
        self.assertEqual(os.read(leser, 16), b"", "kein Byte in der FIFO")
        self.keine_freigabe(marke)

    def test_s2_freigabe_ueber_die_fifo(self):
        """k2: Ohne Rest gibt `_nachlauf_bwrap` über die FIFO frei: Ein Leser (wie T) liest genau ein Byte, `weiter` bleibt die FIFO mit Leserecht.
        Am alten Stand rot: `_Nachlauf.anlegen` fehlte, und die Freigabe schrieb nichts in die FIFO (`write_bytes(b"")`)."""
        proc, marke = self.proc()
        standard(proc)
        prueflauf._Nachlauf(None, marke).anlegen()
        self.addCleanup(prueflauf._freigabe_schliessen, marke)
        leser = os.open(marke / prueflauf.NACHLAUF_WEITER, os.O_RDONLY | os.O_NONBLOCK)
        self.addCleanup(os.close, leser)
        self.assertEqual(self.suchen(proc, marke), "")
        self.assertEqual(os.read(leser, 16), prueflauf.NACHLAUF_FREIGABE)
        st = os.lstat(marke / prueflauf.NACHLAUF_WEITER)
        self.assertTrue(stat.S_ISFIFO(st.st_mode))
        self.assertEqual(stat.S_IMODE(st.st_mode), prueflauf.NACHLAUF_FIFO_RECHTE)
        self.assertEqual(proc.getoetet, [])

    def test_s2_freigabe_ohne_rennen(self):
        """k2, Festlegung 1: Die Freigabe kommt auch an, wenn T die FIFO erst danach öffnet (der Deskriptor bleibt offen); erst `_freigabe_schliessen` gibt
        das Ende. Wer im Namensraum läuft (derselbe Benutzer), öffnet die FIFO nicht zum Schreiben. Am alten Stand rot: `_freigeben` fehlte."""
        marke = self.marke_mit_fifo()
        fifo = marke / prueflauf.NACHLAUF_WEITER
        if os.geteuid() != 0:  # root (CAP_DAC_OVERRIDE) übergeht Rechte; der Prüflauf läuft nie als root
            with self.assertRaises(PermissionError):
                os.open(fifo, os.O_WRONLY | os.O_NONBLOCK)
            with self.assertRaises(PermissionError):
                os.open(fifo, os.O_RDWR | os.O_NONBLOCK)
        prueflauf._freigeben(marke)
        self.assertEqual(stat.S_IMODE(os.lstat(fifo).st_mode), prueflauf.NACHLAUF_FIFO_RECHTE, "Schreibrecht sofort zurück")
        leser = os.open(fifo, os.O_RDONLY | os.O_NONBLOCK)
        self.addCleanup(os.close, leser)
        self.assertEqual(os.read(leser, 16), prueflauf.NACHLAUF_FREIGABE)
        prueflauf._freigabe_schliessen(marke)
        self.assertEqual(os.read(leser, 16), b"", "nach dem Schließen das Ende der FIFO")
        self.assertNotIn(str(marke), prueflauf._FREIGABEN)

    def test_s2_haengt_nach_der_freigabe_zeitlimit(self):
        """Festlegung 4: Meldet der Nachlauf frei, kommt aber kein Byte an (FIFO ohne Schreiber), wartet T weiter; es greift das Zeitlimit wie bisher, kein
        Grün. Am alten Stand rot: Es gab keine FIFO in der Marke."""
        self.betrieb("linux")
        spion = Spion(trampolin=True)
        with mock.patch.object(prueflauf, "_nachlauf_bwrap", return_value="") as suche:
            (ergebnis, grund, _), platz, marke = self.laufen("bwrap", spion, ["/bin/sh", "-c", "exit 0"], zeitlimit=1)
        self.assertEqual((ergebnis, grund), ("fehler", "zeitlimit"))
        suche.assert_called_once_with(spion.kinder[0].pid, marke)
        self.assertTrue((platz / "nachlauf").is_file())
        self.assertLess(spion.kinder[0].returncode, 0, "die Gruppe ist beendet")
        self.keine_freigabe(marke)

    def test_s2_negativ_ohne_fifo_kein_start(self):
        """Festlegung 4: Lässt sich die FIFO nicht anlegen, startet nichts, und die Probe ist rot (`nachlauf_1:ausnahme:OSError`). Am alten Stand rot: Der
        Lauf startete ohne FIFO."""
        self.betrieb("linux")
        frei = Path(tempfile.mkdtemp(dir=self.lauf_wurzel)).resolve()
        spion = Spion(trampolin=True)
        with mock.patch.object(prueflauf.subprocess, "Popen", side_effect=spion), \
                mock.patch.object(prueflauf.os, "mkfifo", side_effect=OSError(errno.EIO, "eio")), \
                mock.patch.object(prueflauf, "_nachlauf_bwrap", side_effect=frei_geben):
            self.assertIs(prueflauf._nachlauf_probe(frei), False)
        self.assertEqual(spion.aufrufe, [])
        self.assertEqual(prueflauf.probe_schritt(), "nachlauf_1:ausnahme:OSError")

    def test_s3_probe_erwartet_unveraendert_ueber_die_fifo(self):
        """k3: `_nachlauf_probe` über den echten `_laufen` und das echte Trampolin: Fall 1 `fehler`/`prozess_ueberlebt` (Befund), Fall 2 `rot`/`exit 3`
        (Freigabe über die FIFO, der Code kommt an). Der Deskriptor der Freigabe ist am Ende des Laufs zu. Am alten Stand rot: `_freigeben` fehlte."""
        self.betrieb("linux")
        frei = Path(tempfile.mkdtemp(dir=self.lauf_wurzel)).resolve()
        spion = Spion(trampolin=True)
        antworten = iter([prueflauf._Befund("prozess_ueberlebt", 1, ["sleep 10"], "uebrig=1"), None])

        def suche(pid, marke):
            wert = next(antworten)
            if wert is None:
                prueflauf._freigeben(marke)
                return ""
            return wert
        with mock.patch.object(prueflauf.subprocess, "Popen", side_effect=spion), mock.patch.object(prueflauf, "_nachlauf_bwrap", side_effect=suche):
            self.assertIs(prueflauf._nachlauf_probe(frei), True)
        self.assertEqual([befehl_von(a["argv"])[6:] for a in spion.aufrufe], [LAUF_1, LAUF_2])
        self.assertEqual(spion.kinder[1].returncode, 3)
        zweite = frei / "nachlauf-2.marke"
        self.assertEqual([aufruf.args[0] for aufruf in self.freigaben.call_args_list], [zweite])
        self.assertNotIn(str(zweite), prueflauf._FREIGABEN, "am Ende des Laufs geschlossen")
        self.keine_freigabe(frei / "nachlauf-1.marke")


# --- U17b (Notfallpatch Linux): Nachlaufprobe ohne COASE_HOME ----------------

class U17bOhneCoaseHome(U6aTest):
    """U17b: Ohne COASE_HOME (etwa im Testlauf des gebauten Pakets) verweigert die STOP-Prüfung in `_laufen` (`kern.stop_aktiv`) `kein_coase_home`. Die
    Probe der Sandbox läuft dann nicht mit dieser Ausnahme heraus (ML-3070: ImportError in test_einarbeiten über `test_prueflauf.SANDBOX`), sondern ist
    fail-closed rot mit dem Grund im Schritt. bwrap und `/proc` sind Attrappen (Spion, `_nachlauf_bwrap`), der Test läuft so auf dem Mac wie unter Linux.
    STOP mit COASE_HOME bleibt, wie es war (test_u6a_nachlauf_probe_zwei_laeufe, test_u6a_zeitlimit_und_stop_wie_bisher)."""

    SCHLAEFT = "import time; time.sleep(30)"  # lebt länger als ein Abfragetakt von `_laufen` (0,2 s), also fragt `_laufen` nach STOP

    def ohne_coase_home(self):
        os.environ.pop("COASE_HOME", None)  # `FirmaTest` stellt die Umgebung am Ende wieder her
        with self.assertRaises(kern.Verweigert) as fehler:
            kern.stop_aktiv()
        self.assertEqual(fehler.exception.grund, "kein_coase_home", "Voraussetzung: ohne COASE_HOME verweigert die STOP-Prüfung")

    def test_s1_nachlauf_probe_ohne_coase_home_rot(self):
        """k1, k2: `_nachlauf_probe` über den echten `_laufen` ohne COASE_HOME: keine Ausnahme, Ergebnis False, Schritt `nachlauf_1:kein_coase_home`; nur der
        erste Lauf startet, sein Kind ist beendet, freigegeben wurde nichts. Am alten Stand rot: `kern.Verweigert` lief aus der Probe heraus."""
        self.betrieb("linux")
        frei = Path(tempfile.mkdtemp(dir=self.lauf_wurzel)).resolve()
        self.ohne_coase_home()
        spion = Spion(kind=self.SCHLAEFT)
        with mock.patch.object(prueflauf.subprocess, "Popen", side_effect=spion), \
                mock.patch.object(prueflauf, "_nachlauf_bwrap", return_value="") as suche:
            ergebnis = prueflauf._nachlauf_probe(frei)
        self.assertIs(ergebnis, False)
        self.assertEqual(prueflauf.probe_schritt(), "nachlauf_1:kein_coase_home")
        self.assertEqual(len(spion.aufrufe), 1, "der zweite Lauf startet nicht")
        self.assertLess(spion.kinder[0].wait(timeout=10), 0, "das Kind des ersten Laufs ist beendet")
        suche.assert_not_called()
        self.keine_freigabe(frei / "nachlauf-1.marke")
        eintrag = spion.aufrufe[0]["fds"][0]
        self.assertTrue(zu(eintrag["fd"], eintrag["kennung"]), "der seccomp-fd ist geschlossen")
        self.assertNotIn("COASE_HOME", os.environ, "die Probe setzt kein COASE_HOME")

    def test_s1_sandbox_pruefen_ohne_coase_home_fail_closed(self):
        """k1, k2: die ganze Probe unter bwrap ohne COASE_HOME (sh-Probe und Netzfall grün als Attrappe): keine Ausnahme, Ergebnis False (Sandbox nicht da),
        Schritt `nachlauf_1:kein_coase_home`, der in der Ausgabe eines Prüflaufs als `sandbox_fehlt` steht. Am alten Stand rot: `sandbox_pruefen` fing
        `kern.Verweigert` nicht, die Ausnahme lief bis zum Import von test_prueflauf durch."""
        self.betrieb("linux")
        self.mkdtemp_ausweich()
        self.python_da()
        os.environ["HOME"] = str(self.home)  # `draussen` liegt ohne COASE_HOME im Home, nie im Repo
        self.ohne_coase_home()
        spion = Spion(kind=self.SCHLAEFT)
        with mock.patch.object(prueflauf.subprocess, "run", side_effect=probe_lauf(ALLE_MARKEN)), \
                mock.patch.object(prueflauf.subprocess, "Popen", side_effect=spion), \
                mock.patch.object(prueflauf, "_nachlauf_bwrap", return_value=""):
            ergebnis = prueflauf.sandbox_pruefen("bwrap", self.temp)
        self.assertIs(ergebnis, False)
        self.assertEqual(prueflauf.probe_schritt(), "nachlauf_1:kein_coase_home")
        self.assertEqual(prueflauf.probe_text(prueflauf.probe_schritt()), "== Sandbox-Probe: sandbox_fehlt nachlauf_1:kein_coase_home\n")
        self.assertEqual(len(spion.aufrufe), 1)
        self.assertLess(spion.kinder[0].wait(timeout=10), 0)
        self.assertEqual([p.name for p in self.temp.iterdir() if p.name.startswith("probe-")], [], "die Ordner der Probe sind weg")

    def test_s1_negativ_weigerung_im_zweiten_lauf_rot_stop_geht_durch(self):
        """k1, Negativfälle: Eine Weigerung aus `_laufen` im zweiten Lauf macht die Probe rot mit ihrem Grund (`nachlauf_2:<grund>`), nie grün; STOP
        (`stop`) verweigert weiter den ganzen Prüflauf, auch im zweiten Lauf. Am alten Stand rot: Jede Weigerung lief aus der Probe heraus."""
        gut = ("fehler", "prozess_ueberlebt", "")

        def probe(zweiter):
            frei = Path(tempfile.mkdtemp(dir=self.temp)).resolve()
            folge = [gut, zweiter]

            def laufen(art, befehl, baum, platz, zeitlimit, lesbar=()):
                wert = folge.pop(0)
                if isinstance(wert, BaseException):
                    raise wert
                return wert
            with mock.patch.object(prueflauf, "_laufen", side_effect=laufen):
                return prueflauf._nachlauf_probe(frei)

        for grund in ("kein_coase_home", "sandbox_fehlt"):
            with self.subTest(grund=grund):
                self.assertIs(probe(kern.Verweigert(grund)), False)
                self.assertEqual(prueflauf.probe_schritt(), f"nachlauf_2:{grund}")
        with self.assertRaises(kern.Verweigert) as fehler:
            probe(kern.Verweigert("stop"))
        self.assertEqual(fehler.exception.grund, "stop")


# --- S-831: Test hinterlässt keine Prozesse ----------------------------------

class S831Aufraeumen(unittest.TestCase):
    def test_aufraeumen_beendet_setsid_kind_und_wartet(self):
        vorher = schlaefer_zehn()
        ordner = tempfile.mkdtemp()  # S-1702: LAUF_1 legt `session` im Arbeitsverzeichnis an
        self.addCleanup(shutil.rmtree, ordner, ignore_errors=True)
        kind = ECHT_POPEN(LAUF_1, cwd=ordner, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        self.assertEqual(kind.wait(timeout=10), 3)
        ende = time.monotonic() + 5
        while len(schlaefer_zehn() - vorher) < 2 and time.monotonic() < ende:
            time.sleep(0.05)
        self.assertEqual(len(schlaefer_zehn() - vorher), 2, "beide Kinder leben nach dem Ende der Shell")
        self.assertEqual(schlaefer_aufraeumen(vorher), set())
        self.assertEqual(schlaefer_zehn() - vorher, set())

    def test_negativ_anderer_uebriger_prozess_bleibt_sichtbar(self):
        """Ein absichtlich übrig gelassener Prozess (anderer Befehl) wird nicht weggeräumt: Er bleibt, die Messung bliebe rot."""
        vorher = schlaefer_zehn()
        fremd = ECHT_POPEN(["/bin/sleep", "11"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        self.addCleanup(fremd.wait)
        self.addCleanup(fremd.kill)
        schlaefer_aufraeumen(vorher, frist=0.2)
        self.assertIsNone(fremd.poll(), "unberührt, also weiterhin als Überlebender auffindbar")

    def test_negativ_uebrig_gelassenes_sleep_10_macht_aufraeumen_rot(self):
        """k1-Negativtest: Ein absichtlich übrig gelassener `sleep 10` (Kill wirkungslos) wird als Überlebender gemeldet; das `addCleanup` der Tests
        (assertEqual(..., set())) wäre damit rot, also auch der Lauf."""
        vorher = schlaefer_zehn()
        rest_prozess = ECHT_POPEN(["/bin/sleep", "10"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        self.addCleanup(rest_prozess.wait)
        self.addCleanup(rest_prozess.kill)
        ende = time.monotonic() + 5
        while rest_prozess.pid not in schlaefer_zehn() and time.monotonic() < ende:
            time.sleep(0.05)
        with mock.patch.object(os, "kill"), mock.patch.object(os, "killpg"):
            uebrig = schlaefer_aufraeumen(vorher, frist=0.2)
        self.assertIn(rest_prozess.pid, uebrig)
        with self.assertRaises(AssertionError):
            self.assertEqual(uebrig, set(), "übrig gebliebene Prozesse")


# --- S-1702: Fall 1 der Probe wartet auf die neue Session ---------------------

class S1702Session(U6aTest):
    """S-1702: Endet die Shell in Fall 1, bevor `setsid` gegriffen hat, beendet der Nachlauf den Prozess mit der Gruppe, und die Probe liest `exit 3` statt
    `prozess_ueberlebt`, obwohl der Schutz wirkt. `setsid` ist hier ein Ersatz mit einstellbarer Verzögerung (läuft auch ohne util-linux), der Nachlauf ein
    Ersatz mit derselben Regel wie der echte: Was in der Gruppe des Befehls ist, wird still beendet; wer eine eigene Gruppe hat, ist überlebend."""

    def setUp(self):
        super().setUp()
        self.betrieb("linux")
        self.frei = Path(tempfile.mkdtemp(dir=self.lauf_wurzel)).resolve()
        ordner = Path(tempfile.mkdtemp(dir=self.temp)).resolve()
        self.ersatz, self.pid_datei = ordner / "setsid", ordner / "pid"

    def falsches_setsid(self, verzoegerung):
        """Schreibt zuerst seine PID, wartet `verzoegerung` Sekunden in der Gruppe des Befehls und beginnt erst dann die eigene Session."""
        self.ersatz.write_text(f"#!{sys.executable}\nimport os, sys, time\n"
                               f"with open({str(self.pid_datei) + '.neu'!r}, 'w') as datei:\n    datei.write(str(os.getpid()))\n"
                               f"os.rename({str(self.pid_datei) + '.neu'!r}, {str(self.pid_datei)!r})\n"
                               f"time.sleep({verzoegerung})\nos.setsid()\nos.execv(sys.argv[1], sys.argv[1:])\n", encoding="utf-8")
        self.ersatz.chmod(0o755)
        patcher = mock.patch.object(prueflauf, "PFAD", f"{self.ersatz.parent}:{prueflauf.PFAD}")
        patcher.start()
        self.addCleanup(patcher.stop)

    def nachlauf(self, pid, marke):
        if marke.name == "nachlauf-1.marke":
            ende = time.monotonic() + 10
            while not self.pid_datei.exists() and time.monotonic() < ende:
                time.sleep(0.02)
            kind = int(self.pid_datei.read_text(encoding="utf-8"))
            try:
                gruppe = os.getpgid(kind)
            except ProcessLookupError:
                gruppe = None
            if gruppe == pid:
                os.kill(kind, 9)
            elif gruppe is not None:
                return prueflauf._Befund("prozess_ueberlebt", 1, ["sleep 10"], "uebrig=1")
        return frei_geben(pid, marke)

    def probe(self, suche):
        spion = Spion(trampolin=True)
        prueflauf._DIAGNOSE.probe = ""  # der Schritt eines früheren Tests; sonst setzt ihn nur `sandbox_pruefen` zurück
        with mock.patch.object(prueflauf.subprocess, "Popen", side_effect=spion), mock.patch.object(prueflauf, "_nachlauf_bwrap", side_effect=suche):
            return prueflauf._nachlauf_probe(self.frei), spion

    def test_s1702_verzoegertes_setsid_wird_abgewartet(self):
        """k1. Am Stand vor S-1702 rot: Die Probe war False mit `nachlauf_1:exit 3`."""
        self.falsches_setsid(2)
        ergebnis, spion = self.probe(self.nachlauf)
        self.assertEqual((ergebnis, prueflauf.probe_schritt()), (True, ""))
        self.assertEqual(len(spion.aufrufe), 2)

    def test_s1702_obergrenze_bleibt_rot(self):
        """k2, Obergrenze: Greift `setsid` nie, endet Fall 1 nach der festen Zahl von Blicken mit 4; die Probe ist rot, der zweite Lauf startet nicht, und
        das Kind ist beendet (es kann nicht später noch als überlebend zählen)."""
        self.assertEqual((prueflauf.NACHLAUF_PROBE_SCHRITTE, prueflauf.NACHLAUF_PROBE_PAUSE_S), (100, "0.05"))
        self.falsches_setsid(60)
        with mock.patch.object(prueflauf, "NACHLAUF_PROBE_SCHRITTE", 40):
            beginn = time.monotonic()
            ergebnis, spion = self.probe(self.nachlauf)
        self.assertEqual((ergebnis, prueflauf.probe_schritt()), (False, "nachlauf_1:exit 4"))
        self.assertGreaterEqual(time.monotonic() - beginn, 40 * 0.05, "erst nach der Obergrenze")
        self.assertEqual(len(spion.aufrufe), 1)
        with self.assertRaises(ProcessLookupError):
            os.kill(int(self.pid_datei.read_text(encoding="utf-8")), 0)

    def test_s1702_nachlauf_ohne_erkennung_bleibt_rot(self):
        """k2, Gegenfall: Ein Nachlauf, der den überlebenden Prozess nicht erkennt und freigibt, macht die Probe weiter rot."""
        self.falsches_setsid(0)
        ergebnis, spion = self.probe(frei_geben)
        self.assertEqual((ergebnis, prueflauf.probe_schritt()), (False, "nachlauf_1:exit 3"))
        self.assertEqual(len(spion.aufrufe), 1)


if __name__ == "__main__":
    unittest.main()
