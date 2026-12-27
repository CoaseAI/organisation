#!/usr/bin/env python3
"""S-1463: prüft die Voraussetzungen für eine Firma, ohne Modell und ohne Netz.

Aufruf: python3 bootstrap/pruefe_voraussetzungen.py [--firma ORDNER]
Je Voraussetzung eine Zeile „erfüllt“ oder „fehlt“ mit dem, was zu tun ist. Exit 0: alles erfüllt, Exit 1: etwas fehlt.
Das Skript installiert nichts, ändert nichts und ruft nie sudo auf. Nur Standardbibliothek.
"""
import argparse
import os
import re
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

WURZEL = Path(__file__).resolve().parent.parent
PROFIL = WURZEL / "paket" / "coaseai-bwrap.apparmor"
PROFIL_ZIEL = "/etc/apparmor.d/coaseai-bwrap"
PFAD_PRUEFUMGEBUNG = "/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin"  # wie plattformen/pruefumgebung.PFAD (ein Test hält beide gleich)
BWRAP = "/usr/bin/bwrap"  # wie plattformen/launcher.BWRAP_FREIGEGEBEN (ein Test hält beide gleich)
PYTHON_VERSIONEN = ("3.12", "3.14")  # für Firmen aus dem Paket (Antwort des Architekten, N-21375)
NAMENSRAUM_GESPERRT = re.compile(r"RTM_NEWADDR|setting up uid map|Creating new namespace failed|No permissions to (create|creat)|unprivileged user namespaces"
                                 r"|Operation not permitted|Permission denied", re.I)


class System:
    """Alles, was die Prüfung vom Rechner liest. Tests ersetzen einzelne Teile."""

    plattform = sys.platform
    python = tuple(sys.version_info[:3])
    osrelease = "/proc/sys/kernel/osrelease"
    apparmor = "/proc/sys/kernel/apparmor_restrict_unprivileged_userns"

    def suchen(self, name, pfad=None):
        return shutil.which(name, path=pfad)

    def echt(self, pfad):
        return os.path.realpath(pfad)

    def lesen(self, pfad):
        try:
            return Path(pfad).read_text(encoding="utf-8", errors="replace")
        except OSError:
            return ""

    def starten(self, befehl):
        """(Exit-Code, Ausgabe); Exit-Code None, wenn der Befehl nicht startet oder hängt."""
        try:
            fertig = subprocess.run(befehl, stdin=subprocess.DEVNULL, capture_output=True, text=True, errors="replace", timeout=30)
        except (OSError, subprocess.SubprocessError) as fehler:
            return None, str(fehler)
        return fertig.returncode, fertig.stdout + fertig.stderr

    def venv_da(self):
        try:
            import ensurepip  # noqa: F401  (unter Ubuntu Teil von python3-venv)
            import venv  # noqa: F401
        except ImportError:
            return False
        return True


def betriebssystem(system):
    """`macos`, `linux`, `wsl` oder None."""
    if system.plattform == "darwin":
        return "macos"
    if system.plattform.startswith("linux"):
        return "wsl" if "microsoft" in system.lesen(system.osrelease).lower() else "linux"
    return None


def _version(system, befehl):
    code, ausgabe = system.starten([befehl, "--version"])
    treffer = re.search(r"[0-9]+\.[0-9]+(\.[0-9]+)?", ausgabe) if code == 0 else None
    return treffer[0] if treffer else None


def _zeile(name, ok, text, schritte=()):
    return {"name": name, "ok": ok, "text": text, "schritte": list(schritte)}


def _python(system, art):
    name = "Python"
    hat = ".".join(map(str, system.python))
    erlaubt = " oder ".join(PYTHON_VERSIONEN)
    if "%d.%d" % system.python[:2] not in PYTHON_VERSIONEN:
        return _zeile(name, False, f"{hat} geht nicht. Installiere Python {erlaubt}.")
    if not system.venv_da():
        return _zeile(name, False, "das Modul venv fehlt. Installiere es, unter Ubuntu: sudo apt install python3-venv")
    programm = system.suchen("python3", PFAD_PRUEFUMGEBUNG)  # das nimmt `./firma pruefumgebung bauen`
    gefunden = _version(system, programm) if programm else None
    if ".".join((gefunden or "").split(".")[:2]) not in PYTHON_VERSIONEN:
        return _zeile(name, False, f"die Prüfumgebung braucht Python {erlaubt} als python3 unter /usr/local/bin oder /usr/bin, "
                                   f"dort ist {gefunden or 'keines'}. Installiere Python {erlaubt} dorthin.")
    return _zeile(name, True, hat)


def _programm(system, art, name, befehl, tun):
    pfad = system.suchen(befehl)
    if pfad is None:
        return _zeile(name, False, tun)
    # In WSL liegen unter /mnt/ die Programme der Windows-Seite: Sie zählen nicht und werden nicht gestartet.
    if art == "wsl" and any(str(p).startswith("/mnt/") for p in (pfad, system.echt(pfad))):
        return _zeile(name, False, f"{pfad} liegt auf der Windows-Seite (/mnt/) und zählt nicht. In Ubuntu fehlt es: {tun}")
    version = _version(system, pfad)
    if version is None:
        return _zeile(name, False, f"{pfad} lässt sich nicht starten. {tun}")
    return _zeile(name, True, version)


def _bwrap(system, art):
    """Sucht bwrap und startet es einmal wirklich, mit eigenem Benutzer- und Netzraum wie die Sandbox."""
    pfad = system.suchen("bwrap")
    if pfad is None:
        return _zeile("bwrap", False, "Installiere es: sudo apt install bubblewrap")
    if system.echt(pfad) != BWRAP:
        return _zeile("bwrap", False, f"gefunden unter {pfad}, die Firma nimmt nur {BWRAP}. Installiere es mit: sudo apt install bubblewrap")
    code, ausgabe = system.starten([pfad, "--ro-bind", "/", "/", "--unshare-user", "--unshare-net", "/bin/true"])
    if code == 0:
        return _zeile("bwrap", True, "startet")
    meldung = next((z.strip() for z in reversed(ausgabe.splitlines()) if z.strip()), "ohne Meldung")[:200]
    if not NAMENSRAUM_GESPERRT.search(ausgabe):
        return _zeile("bwrap", False, f"startet nicht: {meldung}. Hör hier auf und melde diesen Wortlaut.")
    if system.lesen(system.apparmor).strip() != "1":
        return _zeile("bwrap", False, f"Benutzer-Namensräume sind gesperrt, aber nicht durch AppArmor: {meldung}. Hör hier auf und melde diesen Wortlaut.")
    return _zeile("bwrap", False, "AppArmor sperrt Benutzer-Namensräume. Zwei Schritte, die nur du selbst in deinem Terminal ausführst. "
                                  "Sie erlauben allein /usr/bin/bwrap diese Räume, der Schalter für das ganze System bleibt, wie er ist:",
                  [f"sudo cp {shlex.quote(str(PROFIL))} {PROFIL_ZIEL}", f"sudo apparmor_parser -r {PROFIL_ZIEL}"])


def _ordner(system, firma):
    pfad = system.echt(Path(firma).expanduser().absolute())  # wie `pwd -P` in `./firma`: Verweise aufgelöst
    if re.search(r"\s", pfad):
        return _zeile("Ordner der Firma", False, f"der Pfad enthält ein Leerzeichen: {pfad}. Wähle einen Ordner, dessen ganzer Pfad keines enthält.")
    return _zeile("Ordner der Firma", True, pfad)


def pruefen(firma, system=None):
    system = system or System()
    art = betriebssystem(system)
    if art is None:
        ergebnisse = [_zeile("Betriebssystem", False, f"{system.plattform} geht nicht. Nimm Linux, macOS oder unter Windows WSL2 mit Ubuntu.")]
    else:
        ergebnisse = [_zeile("Betriebssystem", True, {"macos": "macOS", "linux": "Linux", "wsl": "WSL"}[art])]
    ergebnisse += [
        _python(system, art),
        _programm(system, art, "Git", "git", "Installiere Git, unter Ubuntu: sudo apt install git"),
        _programm(system, art, "Claude Code", "claude", "Installiere Claude Code und melde dich darin an (die Anmeldung prüft dieses Skript nicht)."),
    ]
    if art in ("linux", "wsl"):
        ergebnisse.append(_bwrap(system, art))
        ergebnisse.append(_zeile("socat", True, "vorhanden") if system.suchen("socat") else _zeile("socat", False, "Installiere es: sudo apt install socat"))
    ergebnisse.append(_ordner(system, firma))
    return ergebnisse


def main(argv=None, system=None):
    p = argparse.ArgumentParser(description="Prüft die Voraussetzungen für eine Firma, ohne Modell und ohne Netz.")
    p.add_argument("--firma", default=".", help="Ordner, in dem die Firma liegt oder entstehen soll (Standard: der aktuelle Ordner)")
    args = p.parse_args(argv)
    ergebnisse = pruefen(args.firma, system)
    for e in ergebnisse:
        print(f"{'erfüllt' if e['ok'] else 'fehlt  '}  {e['name']}: {e['text']}")
        for nummer, schritt in enumerate(e["schritte"], 1):
            print(f"           {nummer}. {schritt}")
    fehlt = sum(not e["ok"] for e in ergebnisse)
    print(f"Es fehlt: {fehlt}. Danach noch einmal prüfen." if fehlt else "Alles erfüllt.")
    return 1 if fehlt else 0


if __name__ == "__main__":
    sys.exit(main())
