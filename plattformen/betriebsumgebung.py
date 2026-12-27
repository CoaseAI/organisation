"""U1a (Umzug WSL, Gutachten v2 Abschnitt 4, Story U1, Teil a): Umgebungsprüfung `./firma umgebung pruefen`. Nur lesend und fail-closed.

Unter macOS wird nichts geprüft (`geprueft: False`, `ok: True`), keine Datei gelesen und kein Programm gestartet. Unter `linux` und `wsl` (`kern.betriebsart`)
meldet `pruefen` je Abweichung einen benannten Grund mit einem kurzen Beleg; unter `wsl` gelten zusätzlich Interop, eingehängte Windows-Laufwerke und
/etc/wsl.conf (Entscheidung Gruender 10.12., Frage 10). Ein erreichbarer Docker-Socket ist ein Grund, keine Warnung (Entscheidung Gruender 08.12., Frage 4).
Belege nennen bei Umgebungsvariablen nur den Namen und bei wsl.conf nur Abschnitt und Schlüssel, nie den Wert.

Das Modul schreibt nichts, auch keinen Nachweis. Der Takt sperrt in U1a nicht (das ist U1b). Alles, was gelesen oder aufgerufen wird, steht als Feld in
`Rechner`, damit Tests es ersetzen können; `rechner()` ist die einzige Naht der CLI-Tests. `dateisystem` ist eine Kopie aus plattformen/messrechner/messrechner.py
(dort ohne Import aus der Plattform); die Plattform importiert das Skript nicht.
Checked by: plattformen/tests/test_u1a_betriebsumgebung.py.
"""
import configparser
import os
import re
import shutil
import subprocess
import sys

import kern
import pruefumgebung

PFAD = pruefumgebung.PFAD  # derselbe Weg wie im Prüflauf (`prueflauf.PFAD`), sonst prüfte die Umgebungsprüfung ein anderes Programm
PYTHON_MIN = (3, 14)  # Entscheidung Gruender 10.12., Frage 12
BEFEHL_ZEITLIMIT_S = 30
# Zeile 1: <major>.<minor>; Zeile 2 `venv ok`, wenn venv und ensurepip importierbar sind (ohne python3-venv fehlt unter Ubuntu ensurepip, Annahme).
SKRIPT = ("import sys\n"
          "print('%d.%d' % sys.version_info[:2])\n"
          "try:\n"
          "    import venv, ensurepip\n"
          "except Exception:\n"
          "    pass\n"
          "else:\n"
          "    print('venv ok')\n")
VERSION = re.compile(r"[0-9]+\.[0-9]+")
WINDOWS_LAUFWERK = re.compile(r"/mnt/[A-Za-z](?:/|$)")
WINDOWS_PRAEFIXE = ("/mnt/wslg", "/usr/lib/wsl")
MNT_WSL = "/mnt/wsl"  # unter WSL2 immer eingehängt und von allen Distributionen geteilt (Annahme): nur Warnung; die Sperre in der Sandbox ist U5


def ausfuehren(argv, env):
    """(Rückgabewert, Standardausgabe), wie messrechner.ausfuehren. Fehlt das Programm oder hängt es: (127, "")."""
    try:
        lauf = subprocess.run(argv, capture_output=True, text=True, errors="replace", timeout=BEFEHL_ZEITLIMIT_S, stdin=subprocess.DEVNULL, env=env)
    except (OSError, subprocess.TimeoutExpired):
        return 127, ""
    return lauf.returncode, lauf.stdout


class Rechner:
    """Alles, was die Umgebungsprüfung liest oder aufruft. Die Standardwerte bindet Python beim Import; Tests ersetzen Felder, nie die Konstanten."""

    def __init__(self, plattform=sys.platform, osrelease=kern.OSRELEASE, mountinfo="/proc/self/mountinfo", pid1_comm="/proc/1/comm",
                 binfmt="/proc/sys/fs/binfmt_misc", wsl_conf="/etc/wsl.conf", docker_sockets=("/var/run/docker.sock", "/run/docker.sock"),
                 umgebung=os.environ, which=shutil.which, lauf=ausfuehren, realpath=os.path.realpath):
        self.plattform = plattform
        self.osrelease = osrelease
        self.mountinfo = mountinfo
        self.pid1_comm = pid1_comm
        self.binfmt = binfmt
        self.wsl_conf = wsl_conf
        self.docker_sockets = tuple(docker_sockets)
        self.umgebung = umgebung
        self.which = which
        self.lauf = lauf
        self.realpath = realpath  # Naht für die Pfadregel `/mnt/` (Grund 4)


def rechner():
    return Rechner()


def _lesen(pfad):
    """Text der Datei oder None, wenn sie nicht lesbar ist."""
    try:
        with open(pfad, encoding="utf-8", errors="replace") as datei:
            return datei.read()
    except (OSError, ValueError):
        return None


def dateisystem(pfad, mountinfo):
    """Typ des Dateisystems, in dem `pfad` liegt, nach /proc/self/mountinfo (der längste Einhängepunkt gewinnt, bei Gleichstand der spätere); leer: unbekannt.
    Kopie von messrechner.dateisystem (test_u1a_betriebsumgebung vergleicht beide)."""
    bester, typ = -1, ""
    for zeile in mountinfo.splitlines():
        vorne, trenner, hinten = zeile.partition(" - ")
        felder, rest = vorne.split(), hinten.split()
        if not trenner or len(felder) < 5 or not rest:
            continue
        punkt = felder[4].replace("\\040", " ")
        if (pfad == punkt or pfad.startswith(punkt.rstrip("/") + "/")) and len(punkt) >= bester:
            bester, typ = len(punkt), rest[0]
    return typ


def einhaengepunkte(mountinfo):
    """Die Einhängepunkte (Feld 5, `\\040` als Leerzeichen) in der Reihenfolge von mountinfo."""
    punkte = []
    for zeile in mountinfo.splitlines():
        felder = zeile.partition(" - ")[0].split()
        if len(felder) >= 5:
            punkte.append(felder[4].replace("\\040", " "))
    return punkte


def _unter(punkt, praefix):
    """Gleich dem Präfix oder darunter (Präfix + `/`); `/mnt/wslg` liegt nicht unter `/mnt/wsl`."""
    return punkt == praefix or punkt.startswith(praefix + "/")


def _version(text):
    """(major, minor) aus Zeile 1 oder None, wenn sie nicht genau `<zahl>.<zahl>` ist. Verglichen wird als Tupel, nie als Zeichenkette."""
    zeile = text.strip()
    if not VERSION.fullmatch(zeile):
        return None
    major, minor = zeile.split(".")
    return int(major), int(minor)


def _linux_pruefen(r, befunde):
    def grund(name, beleg):
        befunde.setdefault(name, []).append(beleg)

    # 1. systemd als PID 1
    comm = _lesen(r.pid1_comm)
    if comm is None:
        grund("systemd_fehlt", f"{r.pid1_comm} nicht lesbar")
    elif comm.strip() != "systemd":
        grund("systemd_fehlt", f"PID 1 ist {comm.strip()[:64] or 'leer'}")

    # 2. HOME
    home = r.umgebung.get("HOME", "")
    if not home:
        grund("home_fehlt", "HOME leer")
    elif r.realpath(home) == "/":
        grund("home_fehlt", f"HOME {home} wird zu / aufgelöst")

    # 3. COASE_HOME mit laufzeit/
    coase = r.umgebung.get("COASE_HOME", "")
    if not coase:
        grund("coase_home_fehlt", "COASE_HOME leer")
    elif not os.path.isdir(coase):
        grund("coase_home_fehlt", f"COASE_HOME {coase} ist kein Ordner")
    elif not os.path.isdir(os.path.join(coase, "laufzeit")):
        grund("coase_home_fehlt", f"COASE_HOME {coase} ohne Ordner laufzeit")

    # 4. Firma auf ext4, kein Einhängepunkt in der Firma
    mounts = None
    if coase and os.path.isdir(coase):
        mounts = _lesen(r.mountinfo)
        basis = r.realpath(coase)
        pfade = [basis]
        if os.path.isdir(os.path.join(coase, "geruest")):
            pfade.append(r.realpath(os.path.join(coase, "geruest")))
        for pfad in pfade:
            typ = dateisystem(pfad, mounts or "")
            if typ != "ext4" or pfad == "/mnt" or pfad.startswith("/mnt/"):
                grund("firma_nicht_auf_ext4", f"{pfad} auf {typ or 'unbekannt'}")
        if mounts is not None:
            innen = basis.rstrip("/") + "/"
            for punkt in einhaengepunkte(mounts):
                if punkt.startswith(innen):
                    grund("einhaengepunkt_in_firma", f"Einhängepunkt {punkt}")

    # 5. bwrap aus dem Weg des Prüflaufs
    if r.which("bwrap", path=PFAD) is None:
        grund("bwrap_fehlt", "bwrap nicht im Pfad des Prüflaufs")

    # 6. python3 aus dem Weg des Prüflaufs: Version und venv
    python = r.which("python3", path=PFAD)
    if python is None:
        grund("python_version_falsch", "python3 nicht im Pfad des Prüflaufs")
        grund("python_venv_fehlt", "python3 nicht im Pfad des Prüflaufs")
    else:
        code, ausgabe = r.lauf([python, "-I", "-c", SKRIPT], {"PATH": PFAD, "LANG": "C.UTF-8"})
        zeilen = (ausgabe or "").splitlines()
        version = _version(zeilen[0]) if zeilen else None
        if code != 0 or version is None or version < PYTHON_MIN:
            gemeldet = f"{version[0]}.{version[1]}" if version else "nicht lesbar"
            grund("python_version_falsch", f"{python} meldet {gemeldet} (Exit {code}), verlangt mindestens {PYTHON_MIN[0]}.{PYTHON_MIN[1]}")
        if code != 0 or len(zeilen) < 2 or zeilen[1].strip() != "venv ok":
            grund("python_venv_fehlt", f"{python}: venv oder ensurepip nicht importierbar")

    # 7. Docker-Socket (Entscheidung Gruender 08.12., Frage 4: kein Docker auf Main)
    for socket in r.docker_sockets:
        if os.path.lexists(socket):
            grund("docker_socket_erreichbar", f"{socket} vorhanden")
    laufzeitordner = r.umgebung.get("XDG_RUNTIME_DIR", "")
    if laufzeitordner and os.path.isabs(laufzeitordner) and os.path.lexists(os.path.join(laufzeitordner, "docker.sock")):
        grund("docker_socket_erreichbar", "XDG_RUNTIME_DIR/docker.sock vorhanden")
    if r.umgebung.get("DOCKER_HOST", ""):
        grund("docker_socket_erreichbar", "DOCKER_HOST gesetzt")
    return mounts


def _wsl_pruefen(r, befunde, warnungen, mounts):
    def grund(name, beleg):
        befunde.setdefault(name, []).append(beleg)

    # 8. Interop über binfmt_misc. Ohne `status` ist binfmt_misc nicht eingehängt und das Ergebnis nicht feststellbar: rot.
    try:
        namen = sorted(os.listdir(r.binfmt))
    except OSError:
        grund("interop_an", f"{r.binfmt} nicht lesbar")
    else:
        if not os.path.isfile(os.path.join(r.binfmt, "status")):
            grund("interop_an", f"{r.binfmt} ohne status, nicht feststellbar")
        for name in namen:
            if name.startswith("WSLInterop"):
                grund("interop_an", f"binfmt-Eintrag {name}")

    # 9. Windows-Laufwerke (Positivliste); /mnt/wsl nur Warnung
    if mounts is None:
        mounts = _lesen(r.mountinfo)
    if mounts is None:
        grund("windows_laufwerk_eingehaengt", f"{r.mountinfo} nicht lesbar")
    else:
        for punkt in einhaengepunkte(mounts):
            if WINDOWS_LAUFWERK.match(punkt) or any(_unter(punkt, p) for p in WINDOWS_PRAEFIXE):
                grund("windows_laufwerk_eingehaengt", f"Einhängepunkt {punkt}")
            elif _unter(punkt, MNT_WSL):
                warnungen.add("mnt_wsl_eingehaengt")

    # 10. /etc/wsl.conf: [interop] enabled und [automount] enabled sind false. Ohne inline_comment_prefixes gehört ein Kommentar zum Wert (gewollt rot).
    text = _lesen(r.wsl_conf)
    if text is None:
        grund("wsl_conf_unvollstaendig", f"{r.wsl_conf} nicht lesbar")
        return
    leser = configparser.ConfigParser(interpolation=None, strict=False)
    try:
        leser.read_string(text)
    except configparser.Error:
        grund("wsl_conf_unvollstaendig", f"{r.wsl_conf} nicht lesbar (Form)")
        return
    for abschnitt in ("interop", "automount"):
        wert = leser.get(abschnitt, "enabled", fallback=None)
        if wert is None or wert.strip().lower() != "false":
            grund("wsl_conf_unvollstaendig", f"[{abschnitt}] enabled nicht false")


def pruefen(r):
    """{betriebsart, geprueft, ok, gruende, befunde, warnungen}. `gruende` sortiert und ohne Doppel, `befunde` {grund: beleg}, `ok` ist `not gruende`."""
    try:
        art = kern.betriebsart(r.plattform, r.osrelease)  # über das Modul, damit ein Patch wirkt (U8, U10)
    except kern.Verweigert as fehler:
        if fehler.grund != "betriebsart_unbekannt":
            raise
        return {"betriebsart": None, "geprueft": False, "ok": False, "gruende": ["betriebsart_unbekannt"],
                "befunde": {"betriebsart_unbekannt": str(r.plattform)[:64] or "leer"}, "warnungen": []}
    if art == "macos":
        return {"betriebsart": "macos", "geprueft": False, "ok": True, "gruende": [], "befunde": {}, "warnungen": []}
    befunde, warnungen = {}, set()
    mounts = _linux_pruefen(r, befunde)
    if art == "wsl":
        _wsl_pruefen(r, befunde, warnungen, mounts)
    gruende = sorted(befunde)
    return {"betriebsart": art, "geprueft": True, "ok": not gruende, "gruende": gruende,
            "befunde": {g: "; ".join(befunde[g]) for g in gruende}, "warnungen": sorted(warnungen)}


@kern.antwortet
def umgebung_pruefen():
    return pruefen(rechner())
