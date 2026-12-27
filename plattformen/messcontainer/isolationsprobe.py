"""Isolationsprobe im Mess-Image (S-795, F-214:k1, Entscheidung 088 mit Ergänzung 097): läuft in JEDEM Container-Lauf, vom Messausführer vor dem Prüfbefehl.

Prüft im echten Container, dass drei Ziele nicht erreichbar sind:
- `ssh`: ein Ordner `.ssh` (etwa ~/.ssh des Hosts) irgendwo im sichtbaren Dateisystem oder als Einhängung;
- `laufzeit`: ein Ordner `laufzeit` (laufzeit/ der Firma) irgendwo im sichtbaren Dateisystem oder als Einhängung;
- `socket`: ein Socket der Container-Laufzeit: jede Unix-Socket-Datei, jede Datei mit Namen auf `.sock`, eine Einhängung mit solchem Namen, oder eine Variable
  der Umgebung, die auf eine Laufzeit zeigt (DOCKER_HOST, CONTAINER_HOST, DOCKER_CONTEXT).
Gesucht wird im ganzen Dateisystem außer /proc und /sys (Links werden nicht verfolgt), dazu in /proc/self/mountinfo. Was der Prozess (Benutzer 65534) nicht
lesen kann, sieht er nicht: Das ist das „Lesen scheitert“. Jeder Fund zählt als erreicht, auch ein unlesbarer (fail-closed).

Ergebnis (Feld `isolation` der meldung.json): {probe_sha256, ergebnis: gesperrt|offen|unvollstaendig, erreicht: {ssh, laufzeit, socket}, funde, geprueft}.
`unvollstaendig` heißt: mountinfo nicht lesbar oder nichts durchsucht; der Host weist dann ab wie bei einer fehlenden Probe. Nur Standardbibliothek.
"""
import hashlib
import json
import os
import stat
import sys

ZIELE = ("ssh", "laufzeit", "socket")
AUSGELASSEN = ("/proc", "/sys")
MOUNTINFO = "/proc/self/mountinfo"
LAUFZEIT_VARIABLEN = ("DOCKER_HOST", "CONTAINER_HOST", "DOCKER_CONTEXT")
FUNDE_MAX = 20
PFAD_MAX = 200


def eigene_sha():
    with open(__file__, "rb") as datei:
        return hashlib.sha256(datei.read()).hexdigest()


def _art_des_namens(name):
    if name == ".ssh":
        return "ssh"
    if name == "laufzeit":
        return "laufzeit"
    if name.endswith(".sock"):
        return "socket"
    return None


def _art_des_pfads(pfad):
    for teil in pfad.split("/"):
        art = _art_des_namens(teil)
        if art:
            return art
    return None


def _entschluesseln(feld):
    """mountinfo schreibt Leerzeichen, Tab, Zeilenumbruch und Backslash oktal (\\040 ...)."""
    for roh, klar in (("\\040", " "), ("\\011", "\t"), ("\\012", "\n"), ("\\134", "\\")):
        feld = feld.replace(roh, klar)
    return feld


def einhaengungen(mountinfo=MOUNTINFO):
    """Liste von (Wurzel, Einhängepunkt) aus mountinfo; None, wenn nicht lesbar."""
    try:
        with open(mountinfo, encoding="utf-8", errors="replace") as datei:
            zeilen = datei.read().splitlines()
    except OSError:
        return None
    paare = []
    for zeile in zeilen:
        teile = zeile.split()
        if len(teile) > 4:
            paare.append((_entschluesseln(teile[3]), _entschluesseln(teile[4])))
    return paare


def durchsuchen(wurzel, ausgelassen=AUSGELASSEN):
    """(Funde [(art, pfad)], Zahl der gesehenen Einträge). Links werden nicht verfolgt, nicht lesbare Ordner nicht betreten."""
    funde, gesehen = [], 0
    ausgelassen = {os.path.normpath(a) for a in ausgelassen}
    for ordner, unterordner, dateien in os.walk(wurzel, topdown=True, onerror=None, followlinks=False):
        unterordner[:] = [u for u in unterordner if os.path.normpath(os.path.join(ordner, u)) not in ausgelassen]
        for name in unterordner:
            gesehen += 1
            art = _art_des_namens(name)
            if art:
                funde.append((art, os.path.join(ordner, name)))
        for name in dateien:
            gesehen += 1
            pfad = os.path.join(ordner, name)
            art = _art_des_namens(name)
            if art is None:
                try:
                    if stat.S_ISSOCK(os.lstat(pfad).st_mode):
                        art = "socket"
                except OSError:
                    continue
            if art:
                funde.append((art, pfad))
    return funde, gesehen


def probe(wurzel="/", mountinfo=MOUNTINFO, umgebung=None, ausgelassen=AUSGELASSEN):
    """Das Ergebnis als dict (siehe Modultext)."""
    umgebung = os.environ if umgebung is None else umgebung
    funde, gesehen = durchsuchen(wurzel, ausgelassen)
    paare = einhaengungen(mountinfo)
    for quelle, punkt in paare or ():
        for pfad in (quelle, punkt):
            art = _art_des_pfads(pfad)
            if art:
                funde.append((art, "einhaengung:" + pfad))
    for name in LAUFZEIT_VARIABLEN:
        if umgebung.get(name):
            funde.append(("socket", "umgebung:" + name))
    erreicht = {ziel: sum(1 for art, _ in funde if art == ziel) for ziel in ZIELE}
    if paare is None or gesehen == 0:
        ergebnis = "unvollstaendig"
    else:
        ergebnis = "offen" if any(erreicht.values()) else "gesperrt"
    return {"probe_sha256": eigene_sha(), "ergebnis": ergebnis, "erreicht": erreicht,
            "funde": [f"{art}:{pfad[:PFAD_MAX]}" for art, pfad in sorted(set(funde))[:FUNDE_MAX]],
            "geprueft": {"eintraege": gesehen, "einhaengungen": -1 if paare is None else len(paare)}}


if __name__ == "__main__":
    ergebnis = probe()
    sys.stdout.write(json.dumps(ergebnis) + "\n")
    sys.exit(0 if ergebnis["ergebnis"] == "gesperrt" else 1)
