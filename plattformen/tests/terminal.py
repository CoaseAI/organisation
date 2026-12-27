"""Testhilfe: ein Befehl wie am eigenen Terminal eines Menschen. Nur für Tests, als Funktion, nie als Befehl der Firma.

Seit 0.14.0 verlangt `kern.mensch_pruefen` ein Terminal an stdin, ein steuerndes Terminal und kein claude in der Elternkette. Tests im selben Prozess bekommen
das über die Naht `kern._TESTNAHT` (`hilfe.FirmaTest.als(None)`). Tests, die die Firma als echten Kindprozess starten (`./firma …`), haben keine Naht: Sie
bekommen hier ein Pseudo-Terminal und einen Elternprozess, der nicht mehr an der Session hängt.

Das ist genau die bekannte Grenze von Variante A (OFFEN.md, k0140-1): Wer sich ein Pseudo-Terminal öffnet und vom Elternprozess löst, gilt als `tty`.
Der Beleg heißt deshalb `tty` und nicht „Mensch“. Der Guard sperrt das nicht eigens; die stärkere Prüfung (Anwesenheit) ist Variante B.

Nur stdin und das steuernde Terminal gehen über das Pseudo-Terminal. stdout und stderr bleiben Pipes, damit Ausgaben nicht vermischt und Zeilenenden nicht
umgeschrieben werden.

Nachprüfung 0.14.0, R4-2 (Entscheidung des Architekten: Die Sandbox des Prüflaufs bleibt zu): Lässt sich kein Pseudo-Terminal öffnen (`pty.openpty` wirft
OSError, so in der Sandbox des Prüflaufs), läuft der Befehl stattdessen mit der Naht. Ein ebenso losgelöster Kindprozess setzt `kern._TESTNAHT` mit Terminal in
sich selbst und führt dann die CLI oder den Python-Code des Befehls im eigenen Prozess aus. Entscheidend ist allein, ob das Öffnen gelingt
(`pseudo_terminal_moeglich`); keine Umgebungsvariable und kein Schalter. Dann übt der Test die echte Terminalprüfung (`kern._terminal_probe`) nicht; das tut
der Lauf außerhalb der Sandbox (OFFEN.md, r4-2). Checked by: tests/test_launcher_sitzung.py (PseudoTerminalImPrueflauf).
"""
import os
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

# Der Treiber läuft als eigener Prozess: Er teilt sich, der Elternteil endet sofort, das Kind hängt danach am Init-Prozess. Dann eine neue Sitzung, darin das
# Pseudo-Terminal als steuerndes Terminal, und der Befehl als Kindprozess. Der Exit-Code des Befehls geht über eine eigene Pipe zurück.
_TREIBER = r"""
import fcntl, os, pty, subprocess, sys, termios, time
code_fd, befehl = int(sys.argv[1]), sys.argv[2:]
erster = os.getpid()
if os.fork() != 0:
    os._exit(0)
while os.getppid() == erster:
    time.sleep(0.005)
os.setsid()
os.write(code_fd, ("%d " % os.getpid()).encode())
haupt, neben = pty.openpty()
fcntl.ioctl(neben, termios.TIOCSCTTY, 0)
os.dup2(neben, 0)
code = 97
try:
    code = subprocess.run(befehl, pass_fds=()).returncode
finally:
    os.write(code_fd, str(code).encode())
    os._exit(0)
"""

# Ohne Pseudo-Terminal: gleich losgelöst, neue Sitzung ohne Terminal, stdin bleibt /dev/null. Statt eines Kindprozesses läuft der Befehl in diesem Prozess, nach
# `kern._TESTNAHT.set({"terminal": True})`: ein Skript (`python cli.py …`) wie mit `python` aufgerufen, Code (`python -c …`) wie mit `-c`.
_TREIBER_NAHT = r"""
import os, runpy, sys, time, traceback
code_fd, art, befehl = int(sys.argv[1]), sys.argv[2], sys.argv[3:]
erster = os.getpid()
if os.fork() != 0:
    os._exit(0)
while os.getppid() == erster:
    time.sleep(0.005)
os.setsid()
os.write(code_fd, ("%d " % os.getpid()).encode())
code = 97
try:
    if art == "skript":
        sys.path[0] = os.path.dirname(os.path.abspath(befehl[0]))
    else:  # U7bb: Code (`python -c …`, etwa aus `hilfe.FirmaTest.probe_befehl`) findet `kern` im Ordner der Plattform wie ein Skript dort
        sys.path.insert(0, @PLATTFORMEN@)
    import kern
    kern._TESTNAHT.set({"terminal": True})
    try:
        if art == "skript":
            sys.argv = list(befehl)
            runpy.run_path(befehl[0], run_name="__main__")
        else:
            sys.argv = ["-c"]
            exec(compile(befehl[0], "<string>", "exec"), {"__name__": "__main__"})
        code = 0
    except SystemExit as ende:
        if ende.code is None or isinstance(ende.code, int):
            code = ende.code or 0
        else:
            print(ende.code, file=sys.stderr)
            code = 1
    except BaseException:
        traceback.print_exc()
        code = 1
finally:
    sys.stdout.flush()
    sys.stderr.flush()
    os.write(code_fd, str(code).encode())
""".replace("@PLATTFORMEN@", repr(str(Path(__file__).resolve().parent.parent)))


def pseudo_terminal_moeglich():
    """Lässt sich in diesem Prozess ein Pseudo-Terminal öffnen? Das allein entscheidet über den Weg."""
    try:
        import pty
        haupt, neben = pty.openpty()
    except (OSError, ImportError):
        return False
    os.close(haupt)
    os.close(neben)
    return True


def _mit_naht(befehl, env, cwd):
    """(Python, Art, Rest, Umgebung) für den Treiber mit Naht. Drei Formen kommen in den Tests vor: `python <skript> …`, `python -c <code>` und der Befehl
    `firma` der Firma (`bootstrap/vorlagen/firma`: COASE_HOME auf seinen Ordner, dann `exec` von Python mit `geruest/plattformen/cli.py`), hier nachgebaut."""
    befehl = [str(teil) for teil in befehl]
    if Path(befehl[0]).name == "firma":
        firma = (Path(cwd or os.getcwd()) / befehl[0]).resolve().parent
        python = firma / ".venv" / "bin" / "python3"
        python = str(python) if os.access(python, os.X_OK) else shutil.which("python3", path=(env or os.environ).get("PATH")) or "python3"
        return python, "skript", [str(firma / "geruest" / "plattformen" / "cli.py"), *befehl[1:]], {**(env or os.environ), "COASE_HOME": str(firma)}
    python = Path(befehl[0]).name.startswith("python")
    if python and len(befehl) >= 3 and befehl[1] == "-c":
        return befehl[0], "code", [befehl[2]], env
    if python and len(befehl) >= 2 and befehl[1].endswith(".py"):
        return befehl[0], "skript", befehl[1:], env
    raise RuntimeError(f"Ohne Pseudo-Terminal kennt die Naht diesen Befehl nicht: {befehl[:2]}")


def im_terminal(befehl, env=None, cwd=None, timeout=180):
    """Führt `befehl` mit einem Terminal an stdin und als steuerndem Terminal aus, losgelöst von der Elternkette des Tests. Liefert `subprocess.CompletedProcess`
    mit Exit-Code, stdout und stderr des Befehls. Ohne Pseudo-Terminal mit der Naht (siehe oben). Nur POSIX."""
    if pseudo_terminal_moeglich():
        argv, umgebung = [sys.executable, "-I", "-c", _TREIBER, None, *[str(teil) for teil in befehl]], env
    else:
        python, art, rest, umgebung = _mit_naht(befehl, env, cwd)
        argv = [python, "-c", _TREIBER_NAHT, None, art, *rest]
    lesen, schreiben = os.pipe()
    argv[argv.index(None)] = str(schreiben)
    try:
        treiber = subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace",
                                   env=umgebung, cwd=cwd, pass_fds=(schreiben,))
    finally:
        os.close(schreiben)
    roh = b""
    try:
        try:
            ausgabe, fehler = treiber.communicate(timeout=timeout)  # endet, wenn der Befehl und alle seine Kinder die Pipes geschlossen haben
        finally:
            # U6e Nachbesserung 1: immer, auch nach normalem Ende. Ein Enkel mit umgeleiteten Pipes hält `communicate` nicht auf und lebte sonst in der
            # Sitzung des Treibers weiter; nach dem Zeitlimit beendet das den Treiber samt Befehl (Festlegung 3).
            roh = _kennung_lesen(lesen)
            _sitzung_beenden(roh)
    finally:
        os.close(lesen)
        if treiber.poll() is None:
            treiber.kill()
        treiber.wait()  # U6e: kein Zombie des ersten Prozesses
        for strom in (treiber.stdout, treiber.stderr):  # nach dem Zeitlimit noch offen
            if strom is not None and not strom.closed:
                strom.close()
    teile = roh.decode(errors="replace").split()
    return subprocess.CompletedProcess(list(befehl), int(teile[1]) if len(teile) == 2 and teile[1].lstrip("-").isdigit() else 98, ausgabe, fehler)


def _kennung_lesen(lesen):
    """U6e Nachbesserung 1: was der Treiber bis jetzt in die Pipe geschrieben hat (`<Sitzung> <Exit-Code>`, nach dem Zeitlimit oft nur die Sitzung), ohne
    zu warten. Nach normalem Ende hat das Kind die Pipe schon geschlossen, der Inhalt ist vollständig."""
    os.set_blocking(lesen, False)
    roh = b""
    while len(roh) < 256:
        try:
            stueck = os.read(lesen, 64)
        except (BlockingIOError, OSError):
            break
        if not stueck:
            break
        roh += stueck
    return roh


def _sitzung_beenden(roh):
    """U6e (Festlegung 3, Nachbesserung 1): Der Treiber teilt sich, und das Kind beginnt eine eigene Sitzung (`os.setsid`); seine Kennung schreibt es zuerst
    in die Pipe (`roh`, aus `_kennung_lesen`). Nach dem Zeitlimit und nach normalem Ende beendet das die Prozessgruppe der Sitzung (Treiber, Befehl und
    jedes Kind, das keine eigene Gruppe oder Sitzung beginnt) mit SIGKILL, danach wird bis zu 5 s gewartet. Ist die Gruppe schon leer („schon weg“) oder
    fehlt die Kennung, geschieht nichts."""
    teile = roh.decode(errors="replace").split()
    if not teile or not teile[0].isdigit() or int(teile[0]) <= 1:
        return
    sitzung = int(teile[0])
    try:
        os.killpg(sitzung, signal.SIGKILL)
    except (ProcessLookupError, PermissionError):
        return
    ende = time.monotonic() + 5
    while time.monotonic() < ende:
        try:
            os.killpg(sitzung, 0)
        except (ProcessLookupError, PermissionError):
            return
        time.sleep(0.02)
