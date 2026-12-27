#!/usr/bin/env python3
"""U3a (Gutachten „Plattform organisation auf Linux (WSL2)“, Fassung 2, Abschnitt 4, Story U3; Blocker 4 und 8): festes Skript des Linux-Prüforts, genau ein
Unterbefehl `linux_pruefen`. Es läuft nur in der eigenen Linux-Testinstanz auf Main (eigene WSL-Distribution, Gruender 10.12., Frage 8), nie auf einem
Messrechner; kein Messrechner nimmt `linux_pruefen` an (plattformen/messrechner/messrechner.py bleibt unverändert). Ohne Image, ohne Container, kein Aufruf
von docker (Gruender 08.12., Frage 4).

`linux_pruefen` liest von der Standardeingabe eine Kopfzeile (KOPF_FELDER: nur Zeitlimit und Länge des Archivs) und das Archiv des Commits (`git archive`,
der Commit steht als Kommentar im Archivkopf). Der Prüfbefehl steht fest in diesem Skript (PRUEFBEFEHL, der Linux-Rest-Lauf aus U2), nicht in der Kopfzeile.
Er läuft im ausgepackten Commit mit fester Umgebung (PFAD, HOME und TMPDIR im Laufordner, keine Variable der Sitzung wie WSL_INTEROP, WSLENV oder SSH_*), mit
Zeitlimit und in eigener Prozessgruppe, die danach immer beendet wird. Gemeldet werden Commit, Empfang, Exit, Zeitlimit, Ende der Ausgabe, Kernel, Pfad des
gefundenen `python3` und Aufräumen; das Urteil (grün, rot, keine_tests, tests_uebersprungen) fällt Main (`fern_lauf.linux_pruefen`).

Nur Standardbibliothek und kein Import aus der Plattform: Auf die Instanz geht allein diese Datei. Arbeitsordner und Marke stehen fest und unterscheiden sich
von denen des Messrechners. Hinter `command=` läuft `linux_pruefort.py ssh`; der gewünschte Befehl steht dann nur in SSH_ORIGINAL_COMMAND und zählt allein,
wenn er wörtlich `linux_pruefen` ist; keine Shell liest ihn. Nach jedem Lauf (auch bei Abweisung, Ausnahme oder Signal) ist `lauf/` entfernt, im Arbeitsordner
bleibt nur dieses Skript. Die Ausgabe ist ein JSON-Objekt mit der Kennung der Instanz und der Prüfsumme des Skripts. Rückgabewert 0 grün, 1 rot, 2 abgewiesen.

Benannte Schwäche (U3ba, für den gemeinsamen Entscheidungseintrag in U3bb): Getrennt sind SSH-Konto (`SSH_KONTO`) und Laufkonto (`LAUFKONTO`). Hinter
`command=` läuft dieses Skript als SSH-Konto, prüft nur den Wunsch und wechselt mit `sudo` (genau `WECHSEL`, sudo-Regel `SUDO_REGEL`) ins Laufkonto. Das Skript
liegt im Ordner `INSTALLATION` und gehört samt Ordner und Ordnern darüber nicht dem Laufkonto; jeder Lauf prüft das vor der Sperre und vor jedem Lesen der Sendung
(fail-closed, `Rechner.betrieb`). Der Lauf liegt im eigenen Laufordner des Laufkontos (`LAUFORDNER`), HOME und TMPDIR darin. Vor und nach jedem Lauf endet jeder
Prozess des Laufkontos (`alle_beenden`), auch einer mit eigener Session. Weiter nicht getrennt sind Netz, das übrige Home des Laufkontos (kein Lauf liest es,
HOME liegt im Laufordner), Aufträge über cron oder at (Installation: Laufkonto in cron.deny und at.deny), der gemeinsame WSL-Kernel und /mnt/wsl. Kein Lauf
läuft in einer Sandbox, denn die Linux-Tests starten selbst bwrap (verschachteltes bwrap erst U6). Dateien, die der Code eines Commits unlöschbar macht, halten
jeden weiteren Lauf als `lauf_fehler` an (Fehler ohne Urteil). Ausgeliefert ist der Weg aus: Ohne Eintrag `linux_pruefort` im Modell baut Main keine
Verbindung auf.
Checked by: plattformen/tests/test_fern_lauf.py."""
import datetime
import fcntl
import hashlib
import json
import os
import pwd
import re
import shutil
import signal
import socket
import stat
import subprocess
import sys
import tarfile
import threading
from pathlib import Path

ORDNER = "coase-linuxpruefung"  # Arbeitsordner, fest unter dem Home des Kontos der Testinstanz
MARKE = "coase-linuxpruefung"  # Kommentar der Zeile in authorized_keys, die den Schlüssel von Main trägt
SKRIPT = "linux_pruefort.py"  # liegt im Arbeitsordner und ist dort das Einzige, was zwischen zwei Läufen bleibt
UNTERBEFEHL = "linux_pruefen"
UNTERBEFEHLE = (UNTERBEFEHL,)
KOPF_FELDER = ("zeitlimit_s", "archiv_bytes")  # die erste Zeile der Sendung; kein Befehl
KOPF_MAX = 1 << 16
ARCHIV_MAX = 1 << 29
ZEITLIMIT_MAX_S = 3600  # Obergrenze nach LR22
COMMIT = re.compile(r"[0-9a-f]{40}|[0-9a-f]{64}")
# Der feste Prüfbefehl: der Linux-Rest-Lauf aus U2 (plattformen/linux_rest/linux_rest_lauf.py), künftig org-linux.
PRUEFBEFEHL = ("python3", "-m", "unittest", "discover", "-s", "plattformen/linux_rest", "-t", "plattformen/linux_rest", "-p", "linux_rest_lauf.py")
PFAD = "/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin"  # wortgleich mit pruefumgebung.PFAD (ein Test hält beide gleich)
HERZSCHLAG = "coase-herzschlag"  # wie messrechner.HERZSCHLAG: die Zeile eines Lebenszeichens auf der Fehlerausgabe
HERZSCHLAG_TAKT_S = 15  # wie messrechner.HERZSCHLAG_TAKT_S
ZEITPUNKT_SIGNALE = (signal.SIGTERM, signal.SIGHUP, signal.SIGPIPE)
AUSGABE_ENDE_MAX = 1 << 16
LAUF = "lauf"  # im Arbeitsordner, nur während eines Laufs
# U3ba: fester Ort des Skripts und fester Interpreter (Gruender 10.12., Frage 12); beide stehen wörtlich im erzwungenen Befehl und in der sudo-Regel.
INSTALLATION = "/opt/" + ORDNER  # Arbeitsordner im Betrieb: gehört root, Modus 0555, darin nur SKRIPT (root, 0444)
PYTHON = "/usr/local/bin/python3"
BEFEHL = f"{PYTHON} -I {INSTALLATION}/{SKRIPT} ssh"  # absolut, unabhängig vom Home des SSH-Kontos
OPTIONEN = f'command="{BEFEHL}",no-pty,no-agent-forwarding,no-port-forwarding,no-X11-forwarding,no-user-rc'
# U3ba: getrennte Konten. Das SSH-Konto nimmt die Sitzung an und wechselt nur über die eine sudo-Regel ins Laufkonto; der Lauf gehört dem Laufkonto.
SSH_KONTO = "konto-beispiel-1"
LAUFKONTO = "coase-linuxlauf"
LAUFORDNER = "coase-linuxpruefung-lauf"  # im Home des Laufkontos, gehört ihm, Modus 0700, bei der Installation angelegt
SUDO = "/usr/bin/sudo"
WECHSEL = (SUDO, "-n", "-u", LAUFKONTO, "--", PYTHON, "-I", f"{INSTALLATION}/{SKRIPT}", UNTERBEFEHL)
# die einzige Zeile der Datei unter /etc/sudoers.d/, ohne Platzhalter und ohne env_keep
SUDO_REGEL = f"{SSH_KONTO} ALL=({LAUFKONTO}) NOPASSWD: {PYTHON} -I {INSTALLATION}/{SKRIPT} {UNTERBEFEHL}"


class Abgewiesen(Exception):
    pass


def pruefung_ausfuehren(argv, cwd, env, zeitlimit_s, ausgabe):
    """Der Prüfbefehl in eigener Prozessgruppe, Standard- und Fehlerausgabe in die Datei `ausgabe`. Rückgabe: der Exit, None beim Überschreiten des
    Zeitlimits. Startet das Programm nicht, ist das `pruefbefehl_nicht_startbar` (kein Exit 127: den könnte auch der Code des Commits liefern). Nach dem Ende,
    nach dem Zeitlimit und bei jeder Ausnahme während des Wartens (auch SystemExit und KeyboardInterrupt) wird die ganze Gruppe beendet und der Leiter
    eingesammelt."""
    with open(ausgabe, "wb") as datei:
        try:
            prozess = subprocess.Popen(argv, cwd=cwd, env=env, stdin=subprocess.DEVNULL, stdout=datei, stderr=subprocess.STDOUT, start_new_session=True)
        except OSError:
            raise Abgewiesen("pruefbefehl_nicht_startbar") from None
        try:
            return prozess.wait(timeout=zeitlimit_s)
        except subprocess.TimeoutExpired:
            return None
        finally:
            try:
                os.killpg(prozess.pid, signal.SIGKILL)
            except (ProcessLookupError, PermissionError):  # macOS meldet für eine Gruppe aus lauter Zombies EPERM
                pass
            prozess.wait()


class Rechner:
    """Alles, was das Skript von der Instanz liest. Die Tests ersetzen die Werte; `ausfuehren` und `finden` sind die Nähte für Lauf und Suche.

    U3ba: Die neuen Schlüsselwörter haben Standardwerte, die genau den Aufbau von U3a ergeben (Arbeitsordner `home/ORDNER`, `lauf/` darin, keine Prüfung
    der Trennung, kein Wechsel, kein Beenden). Den Betrieb mit getrennten Konten baut nur `Rechner.betrieb()`. `konto()` nennt das eigene Konto,
    `veraenderbar(pfad)` sagt, ob das eigene Konto den Pfad ändern könnte, `wechsel()` wechselt ins Laufkonto, `alle_beenden()` beendet jeden Prozess des
    Laufkontos."""

    def __init__(self, home=None, umgebung=None, osrelease="/proc/sys/kernel/osrelease", kennung=None, ausfuehren=pruefung_ausfuehren, finden=None,
                 arbeitsordner=None, laufordner=None, getrennt=False, konto=None, veraenderbar=None, wechsel=None, alle_beenden=None):
        self.home = Path(home) if home else Path.home()
        self.umgebung = os.environ if umgebung is None else umgebung
        self.osrelease = Path(osrelease)
        self.kennung = kennung or socket.gethostname()
        self.ausfuehren = ausfuehren
        self.finden = finden or (lambda name: shutil.which(name, path=PFAD))
        self.arbeitsordner = Path(arbeitsordner) if arbeitsordner else self.home / ORDNER
        self.laufordner = Path(laufordner) if laufordner else self.arbeitsordner
        self.getrennt = getrennt
        self.konto = konto or _eigenes_konto
        self.veraenderbar = veraenderbar or _veraenderbar
        self.wechsel = wechsel
        self.alle_beenden = alle_beenden

    @property
    def ordner(self):
        return self.arbeitsordner

    @classmethod
    def betrieb(cls):
        """U3ba: der einzige Weg in den Betrieb. Das Home kommt aus `pwd`, nicht aus HOME (sudo setzt die Umgebung neu). Ist das eigene Konto unbekannt,
        wirft das nicht: `konto()` ist dann "" und jeder Weg endet mit `konten_nicht_getrennt`."""
        try:
            home = Path(pwd.getpwuid(os.geteuid()).pw_dir)
        except KeyError:
            home = Path("/")
        return cls(home=home, arbeitsordner=Path(INSTALLATION), laufordner=home / LAUFORDNER, getrennt=True, wechsel=ins_laufkonto,
                   alle_beenden=alle_beenden)


def _eigenes_konto():
    """Der Name des eigenen Kontos aus `pwd`, "" wenn es dort fehlt."""
    try:
        return pwd.getpwuid(os.geteuid()).pw_name
    except KeyError:
        return ""


def _veraenderbar(pfad):
    """Wahr, wenn das eigene Konto `pfad` besitzt oder hineinschreiben darf; ein nicht lesbarer Stand gilt als veränderbar (fail-closed)."""
    try:
        stand = os.lstat(pfad)
    except OSError:
        return True
    return stand.st_uid == os.geteuid() or os.access(pfad, os.W_OK)


def ins_laufkonto():
    """U3ba: Wechsel ins Laufkonto über die eine sudo-Regel. Standardein- und -ausgabe gehen mit dem exec unverändert an sudo und von dort an den Lauf."""
    os.execv(SUDO, list(WECHSEL))


def alle_beenden():
    """U3ba: beendet jeden Prozess des Laufkontos außer dem eigenen (`kill(-1, SIGKILL)`), auch einen mit eigener Session. Darf nur als Laufkonto laufen:
    als jedes andere Konto (auch unbekannt) `konten_nicht_getrennt`, ohne `os.kill`. Kein Test ruft diese Funktion ohne ersetztes `os.kill`."""
    if _eigenes_konto() != LAUFKONTO:
        raise Abgewiesen("konten_nicht_getrennt")
    try:
        os.kill(-1, signal.SIGKILL)
    except (ProcessLookupError, PermissionError):  # kein anderer Prozess des Kontos
        pass


def _trennung_pruefen(r):
    """U3ba, vor der Sperre und vor jedem Lesen der Sendung: Laufkonto, Arbeitsordner und Ordner darüber, Skript, Laufordner (fail-closed)."""
    if r.konto() != LAUFKONTO:
        raise Abgewiesen("konten_nicht_getrennt")
    try:
        if not stat.S_ISDIR(os.lstat(r.arbeitsordner).st_mode):
            raise Abgewiesen("arbeitsordner_fehlt")
    except OSError:
        raise Abgewiesen("arbeitsordner_fehlt") from None
    wurzel = Path(os.path.realpath(r.arbeitsordner))
    if any(r.veraenderbar(p) for p in (wurzel, *wurzel.parents)):
        raise Abgewiesen("arbeitsordner_veraenderbar")
    skript = wurzel / SKRIPT
    try:
        if not stat.S_ISREG(os.lstat(skript).st_mode):
            raise Abgewiesen("skript_fehlt")
    except OSError:
        raise Abgewiesen("skript_fehlt") from None
    if r.veraenderbar(skript):
        raise Abgewiesen("skript_veraenderbar")
    try:
        stand = os.lstat(r.laufordner)
    except OSError:
        raise Abgewiesen("laufordner_ungueltig") from None
    if (not stat.S_ISDIR(stand.st_mode) or stand.st_uid != os.geteuid() or stand.st_mode & 0o077
            or Path(os.path.realpath(r.laufordner)).is_relative_to(wurzel)):
        raise Abgewiesen("laufordner_ungueltig")


def _lesen(pfad):
    try:
        return pfad.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def kopf_lesen(ein):
    """Die erste Zeile der Sendung: genau die Felder aus KOPF_FELDER, je eine ganze Zahl (kein bool) in ihren Grenzen."""
    zeile = ein.readline(KOPF_MAX + 1)
    try:
        kopf = json.loads(zeile) if zeile.endswith(b"\n") and len(zeile) <= KOPF_MAX else None
    except ValueError:
        kopf = None

    def zahl(name, hoechstens):
        return type(kopf[name]) is int and 0 < kopf[name] <= hoechstens

    if not (isinstance(kopf, dict) and sorted(kopf) == sorted(KOPF_FELDER) and zahl("zeitlimit_s", ZEITLIMIT_MAX_S) and zahl("archiv_bytes", ARCHIV_MAX)):
        raise Abgewiesen("kopf_ungueltig")
    return kopf


def _empfangen(ein, zahl, ziel):
    """Genau `zahl` Bytes in die Datei `ziel`; Rückgabe ist ihre Prüfsumme."""
    summe = hashlib.sha256()
    with open(ziel, "xb") as datei:
        while zahl:
            stueck = ein.read(min(zahl, 1 << 20))
            if not stueck:
                raise Abgewiesen("uebertragung_unvollstaendig")
            summe.update(stueck)
            datei.write(stueck)
            zahl -= len(stueck)
    return summe.hexdigest()


def _auspacken(archiv, ziel):
    """Der Commit steht im Archiv selbst (`git archive` schreibt ihn als Kommentar in den Kopf). `filter="data"` weist Einträge und Verweise nach außerhalb ab."""
    try:
        with tarfile.open(archiv, mode="r:") as tar:
            commit = tar.pax_headers.get("comment", "")
            if not COMMIT.fullmatch(commit):
                raise Abgewiesen("archiv_ohne_commit")
            tar.extractall(ziel, filter="data")
    except (tarfile.TarError, ValueError):
        raise Abgewiesen("archiv_ungueltig") from None
    return commit


def _ende_lesen(datei):
    """Die letzten AUSGABE_ENDE_MAX Bytes der Ausgabe; ein Verweis oder etwas anderes als eine Datei wird nicht gelesen. U3F: Geöffnet wird ohne zu
    blockieren (O_NONBLOCK), sonst hielte eine FIFO ohne Schreiber, die der Code des Commits an die Stelle der Ausgabe legt, den Lauf samt Sperre an. Der
    fd wird immer geschlossen."""
    try:
        fd = os.open(datei, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except OSError:
        return ""
    try:
        stand = os.fstat(fd)
        if not stat.S_ISREG(stand.st_mode):
            return ""
        os.lseek(fd, max(0, stand.st_size - AUSGABE_ENDE_MAX), os.SEEK_SET)
        teile, rest = [], AUSGABE_ENDE_MAX
        while rest > 0:
            stueck = os.read(fd, rest)
            if not stueck:
                break
            teile.append(stueck)
            rest -= len(stueck)
        return b"".join(teile).decode("utf-8", errors="replace")
    finally:
        os.close(fd)


def _entfernen(pfad):
    if pfad.is_symlink() or pfad.is_file():
        pfad.unlink()
    elif pfad.exists():
        shutil.rmtree(pfad)


def _aufraeumen(lauf):
    fehler = []
    try:
        _entfernen(lauf)
    except OSError as e:
        fehler.append(e.strerror or str(e))
    entfernt = not os.path.lexists(lauf)
    return {"ergebnis": "gruen" if entfernt and not fehler else "rot", "lauf_entfernt": entfernt}


def lauf_mit_aufraeumen(lauf, arbeit):
    """Der Rahmen jedes Laufs (Muster messrechner.lauf_mit_aufraeumen): arbeiten, danach `lauf/` entfernen, auch bei Ausnahme oder Abbruch durch ein Signal.
    Rückgabe: (Ergebnis der Arbeit, Aufräumen danach)."""
    def abbrechen(nummer, _rahmen):
        for s in ZEITPUNKT_SIGNALE:
            signal.signal(s, signal.SIG_IGN)  # ein zweites Signal unterbricht das Aufräumen nicht
        raise SystemExit(128 + nummer)

    vorher = {s: signal.signal(s, abbrechen) for s in ZEITPUNKT_SIGNALE}
    try:
        try:
            ergebnis = arbeit()
        finally:
            danach = _aufraeumen(lauf)
        return ergebnis, danach
    finally:
        for s, handler in vorher.items():
            signal.signal(s, handler)


class Puls:
    """Lebenszeichen über die von Main geöffnete Sitzung, alle HERZSCHLAG_TAKT_S Sekunden eine Zeile auf `aus` (Fehlerausgabe), wie beim Messrechner. Der Takt
    wird bei jedem Start gelesen. Ohne `aus` gibt es keinen Faden."""

    NAME = "coase-linuxpruefung-puls"

    def __init__(self, aus):
        self.aus, self.takt_s = aus, HERZSCHLAG_TAKT_S
        self.ende = threading.Event()
        self.faden = threading.Thread(target=self._laufen, daemon=True, name=self.NAME)

    def schlag(self):
        """False: Die Sitzung ist weg."""
        try:
            self.aus.write((HERZSCHLAG + "\n").encode())
            self.aus.flush()
        except (OSError, ValueError):
            return False
        return True

    def _laufen(self):
        while self.schlag() and not self.ende.wait(self.takt_s):
            pass

    def __enter__(self):
        if self.aus is not None:
            self.faden.start()
        return self

    def __exit__(self, *_):
        self.ende.set()
        if self.faden.is_alive():
            self.faden.join(timeout=5)


def _ein_lauf(r, ein, lauf):
    kopf = kopf_lesen(ein)
    quelle, home, tmp = lauf / "quelle", lauf / "home", lauf / "tmp"
    quelle.mkdir(parents=True)
    archiv = lauf / "archiv.tar"
    empfangen = {"archiv_bytes": kopf["archiv_bytes"], "archiv_sha256": _empfangen(ein, kopf["archiv_bytes"], archiv)}
    if ein.read(1):
        raise Abgewiesen("uebertragung_zu_viel")
    commit = _auspacken(archiv, quelle)
    home.mkdir()
    tmp.mkdir()
    python = r.finden("python3")
    if not isinstance(python, str) or not python:
        raise Abgewiesen("python3_fehlt")
    umgebung = {"PATH": PFAD, "HOME": str(home), "TMPDIR": str(tmp), "LANG": "C.UTF-8", "PYTHONDONTWRITEBYTECODE": "1"}  # nichts aus der Sitzung
    ausgabe = lauf / "ausgabe.txt"
    code = r.ausfuehren(list(PRUEFBEFEHL), cwd=quelle, env=umgebung, zeitlimit_s=kopf["zeitlimit_s"], ausgabe=ausgabe)
    return {"commit": commit, "empfangen": empfangen, "exit": code, "zeitlimit": code is None, "ausgabe_ende": _ende_lesen(ausgabe), "python": python}


def linux_pruefen(r, ein, herz=None):
    """Ein Lauf des festen Prüfbefehls am Commit aus der Sendung. `herz` ist der Strom für die Lebenszeichen (`Puls`), ohne ihn gibt es keine.
    U3ba: Mit `r.getrennt` zuerst die Prüfung der Trennung, nach der Sperre und nach dem Lauf (vor dem Aufräumen von `lauf/`) `r.alle_beenden()`."""
    if r.getrennt:
        _trennung_pruefen(r)
    try:
        sperre = os.open(r.ordner, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    except OSError:
        raise Abgewiesen("arbeitsordner_fehlt") from None
    try:
        try:
            fcntl.flock(sperre, fcntl.LOCK_EX | fcntl.LOCK_NB)  # ein zweiter Lauf räumte dem ersten den Quellstand weg
        except BlockingIOError:
            raise Abgewiesen("lauf_aktiv") from None
        if r.getrennt and r.alle_beenden is not None:
            r.alle_beenden()  # kein Prozess eines früheren Laufs ändert diesen
        lauf = r.laufordner / LAUF

        def arbeit():
            if not r.getrennt:
                return _ein_lauf(r, ein, lauf)
            try:
                return _ein_lauf(r, ein, lauf)
            finally:
                if r.alle_beenden is not None:
                    r.alle_beenden()  # vor dem Aufräumen, auch bei Abweisung, SystemExit und KeyboardInterrupt

        try:
            try:
                _entfernen(lauf)  # ein liegengebliebener Lauf
                with Puls(herz):
                    gemessen, danach = lauf_mit_aufraeumen(lauf, arbeit)
            finally:
                if os.path.lexists(lauf):  # auch bei Abweisung, SystemExit und KeyboardInterrupt
                    _entfernen(lauf)
        except OSError as fehler:
            raise Abgewiesen("lauf_fehler: " + (fehler.strerror or type(fehler).__name__)) from None
    finally:
        os.close(sperre)
    gruen = gemessen["exit"] == 0 and danach["ergebnis"] == "gruen"
    return {"ergebnis": "gruen" if gruen else "rot", **gemessen, "kernel": _lesen(r.osrelease).strip(), "aufraeumen": danach}


def main(argv=None, rechner=None, aus=None, ein=None, herz=None):
    argv = sys.argv[1:] if argv is None else argv
    aus = aus or sys.stdout
    r = rechner or Rechner.betrieb()
    kopf = {"rechner": r.kennung, "zeit": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
            "skript_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest()}
    hinter_ssh = list(argv) == ["ssh"]
    if hinter_ssh:  # hinter command=: der Wunsch der Gegenseite, als ein Stück und ungelesen von jeder Shell
        argv = [r.umgebung.get("SSH_ORIGINAL_COMMAND", "")]
    if len(argv) != 1 or argv[0] not in UNTERBEFEHLE:
        ergebnis, wert = {"ergebnis": "abgewiesen", "grund": "unterbefehl_unbekannt", "erlaubt": list(UNTERBEFEHLE)}, 2
    elif hinter_ssh and r.wechsel is not None:  # U3ba: das SSH-Konto liest nichts und wechselt ins Laufkonto
        if r.konto() != SSH_KONTO:
            ergebnis, wert = {"unterbefehl": argv[0], "ergebnis": "abgewiesen", "grund": "konten_nicht_getrennt"}, 2
        else:
            try:
                return r.wechsel()  # kehrt im Betrieb nie zurück (exec)
            except OSError:
                ergebnis, wert = {"unterbefehl": argv[0], "ergebnis": "abgewiesen", "grund": "laufkonto_nicht_erreichbar"}, 2
    else:
        try:
            ergebnis = linux_pruefen(r, ein or sys.stdin.buffer, herz)
            ergebnis, wert = {"unterbefehl": argv[0], **ergebnis}, 0 if ergebnis["ergebnis"] == "gruen" else 1
        except Abgewiesen as fehler:
            ergebnis, wert = {"unterbefehl": argv[0], "ergebnis": "abgewiesen", "grund": str(fehler)}, 2
    aus.write(json.dumps({**kopf, **ergebnis}, ensure_ascii=False, indent=1) + "\n")
    return wert


if __name__ == "__main__":
    sys.exit(main(herz=sys.stderr.buffer))
