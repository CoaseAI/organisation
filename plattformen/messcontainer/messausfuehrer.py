"""Fester Messausführer im Mess-Image (S-739, Entscheidung 088, F-213:k2).

Läuft IM Container, nur mit der Standardbibliothek. Der Host (plattformen/container_lauf.py) baut den Container-Aufruf; dieses Skript führt den einen Prüfbefehl
aus (Quellstand nur lesbar unter /src, Ergebnis unter /ergebnis, TMP unter /tmp) und schreibt /ergebnis/meldung.json. Die Meldung ist Selbstauskunft des
Rechners (Entscheidung 088, Punkt 3); der Host prüft sie gegen das Modell und weist jeden Lauf ab, dem eine Eigenschaft fehlt.
S-795 (F-214:k1, Eintrag 097): Vor dem Prüfbefehl läuft in jedem Lauf die Isolationsprobe (isolationsprobe.py); ihr Ergebnis steht unter `isolation`.

Aufruf: python3 /opt/messausfuehrer.py '<JSON-Liste: Prüfbefehl>' [Zeitlimit in Sekunden]
"""
import hashlib
import json
import os
import re
import socket
import subprocess
import sys

QUELLE, ERGEBNIS, TMP = "/src", "/ergebnis", "/tmp"
AUSGABE_MAX = 20000
UEBERSPRUNGEN = re.compile(r"skipped=(\d+)|(\d+) skipped|(\d+) (?:xfailed|xpassed)")


def eigene_sha():
    with open(__file__, "rb") as datei:
        return hashlib.sha256(datei.read()).hexdigest()


def netz_gemeldet():
    """True, wenn es eine Schnittstelle außer Loopback gibt oder eine Verbindung nach außen gelingt."""
    try:
        schnittstellen = [n for n in os.listdir("/sys/class/net") if n != "lo"]
    except OSError:
        schnittstellen = []
    if schnittstellen:
        return True
    for ziel in (("192.0.2.1", 9), ("2001:db8::1", 9)):
        familie = socket.AF_INET6 if ":" in ziel[0] else socket.AF_INET
        try:
            with socket.socket(familie, socket.SOCK_STREAM) as verbindung:
                verbindung.settimeout(1)
                verbindung.connect(ziel)
            return True
        except OSError:
            continue
    return False


def schreibbar_ausserhalb():
    """True, wenn irgendwo außer /ergebnis und /tmp geschrieben werden kann (Quellstand, Wurzel, Home, Installation)."""
    for ordner in (QUELLE, "/", "/opt", "/opt/pruefumgebung", "/root", "/home", "/var", "/etc", "/usr"):
        pfad = os.path.join(ordner, ".coase-schreibprobe")
        try:
            with open(pfad, "w", encoding="utf-8") as datei:
                datei.write("x")
        except OSError:
            continue
        try:
            os.unlink(pfad)
        except OSError:
            pass
        return True
    return False


def isolation():
    """S-795 (F-214:k1): die feste Isolationsprobe (isolationsprobe.py neben diesem Skript im Image), vor dem Prüfbefehl. Fehlt sie oder scheitert sie,
    steht `ergebnis: fehler` in der Meldung, und der Host weist den Lauf ab."""
    try:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import isolationsprobe
        return isolationsprobe.probe()
    except Exception as fehler:  # fail-closed: jede Ausnahme ist eine fehlende Probe
        return {"ergebnis": "fehler", "fehler": type(fehler).__name__}


def uebersprungen(ausgabe):
    """Zahl der übersprungenen Tests aus der Ausgabe; keine Summe gefunden: 0 (die Summenprüfung der Plattform bleibt davon unberührt)."""
    return sum(int(g) for treffer in UEBERSPRUNGEN.finditer(ausgabe) for g in treffer.groups() if g)


def main(argv):
    befehl = json.loads(argv[1])
    limit = int(argv[2]) if len(argv) > 2 else 3600
    umgebung = {"PATH": "/opt/pruefumgebung/bin:/usr/local/bin:/usr/bin:/bin", "HOME": TMP, "TMPDIR": TMP, "LANG": "C.UTF-8", "PYTHONDONTWRITEBYTECODE": "1"}
    meldung = {"ausfuehrer_sha256": eigene_sha(), "netz": netz_gemeldet(), "schreibbar_ausserhalb": schreibbar_ausserhalb(),
               "isolation": isolation()}
    try:
        fertig = subprocess.run(befehl, cwd=QUELLE, env=umgebung, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=limit)
        ausgabe = fertig.stdout + fertig.stderr
        meldung.update({"exit": fertig.returncode, "ausgabe_ende": ausgabe[-AUSGABE_MAX:], "uebersprungen": uebersprungen(ausgabe)})
    except subprocess.TimeoutExpired:
        meldung.update({"exit": None, "zeitlimit": True, "ausgabe_ende": "", "uebersprungen": None})
    with open(os.path.join(ERGEBNIS, "meldung.json"), "w", encoding="utf-8") as datei:
        json.dump(meldung, datei, ensure_ascii=False)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
