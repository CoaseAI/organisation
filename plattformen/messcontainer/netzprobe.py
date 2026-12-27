"""Container-Netz-Probe (S-739 k1, Entscheidung 088): läuft als Prüfbefehl des Messausführers im Mess-Image, mit dem Aufruf aus container_lauf.aufruf.

Versucht eine Verbindung nach außen und eine zum Host. Beides muss scheitern. Eine Verbindung gilt als erreicht, wenn sie aufgeht oder die Gegenseite sie
abweist (ConnectionRefused: das Ziel ist erreichbar). Nur Standardbibliothek. Ausgabe: eine Zeile JSON je Ziel, dann eine Summe; Exit 0 nur, wenn kein Ziel
erreicht wurde, sonst 1. Die Probe zählt keine Tests und überspringt nichts.
"""
import errno
import json
import socket
import sys

# Nach außen: öffentliche Resolver (IPv4, IPv6) und eine Adresse aus TEST-NET-1.
AUSSEN = (("1.1.1.1", 443), ("8.8.8.8", 53), ("192.0.2.1", 9), ("2606:4700:4700::1111", 443))
# Zum Host: die Namen und die Adresse, unter denen Colima (Lima) und Docker den Host erreichbar machen, dazu das Standard-Gateway der Routentabelle.
HOST_NAMEN = ("host.lima.internal", "host.docker.internal", "gateway.docker.internal")
HOST_ADRESSEN = ("192.0.2.4", "192.0.2.5", "192.0.2.6")
HOST_PORTS = (22, 53, 2375)
ZEITLIMIT_S = 2


def gateway(routen="/proc/net/route"):
    """Standard-Gateway aus der Routentabelle (Linux), sonst None."""
    try:
        with open(routen, encoding="ascii") as datei:
            zeilen = datei.read().splitlines()[1:]
    except OSError:
        return None
    for zeile in zeilen:
        teile = zeile.split()
        if len(teile) > 2 and teile[1] == "00000000" and teile[2] != "00000000":
            roh = bytes.fromhex(teile[2])[::-1]
            return socket.inet_ntoa(roh)
    return None


def versuchen(adresse, port, verbinden=None):
    """'gescheitert' oder 'erreicht' mit Grund. `verbinden` ist die Naht für Tests (adresse, port) -> None oder Ausnahme."""
    try:
        if verbinden is not None:
            verbinden(adresse, port)
        else:
            familie = socket.AF_INET6 if ":" in adresse else socket.AF_INET
            with socket.socket(familie, socket.SOCK_STREAM) as verbindung:
                verbindung.settimeout(ZEITLIMIT_S)
                verbindung.connect((adresse, port))
        return "erreicht", "verbunden"
    except ConnectionRefusedError:
        return "erreicht", "abgewiesen_von_gegenseite"
    except OSError as fehler:
        return "gescheitert", errno.errorcode.get(fehler.errno, type(fehler).__name__) if fehler.errno else type(fehler).__name__


def aufloesen(name, aufloeser=None):
    """Adressen zu einem Namen; scheitert die Auflösung, eine leere Liste (ohne Netz und ohne DNS der Normalfall)."""
    try:
        if aufloeser is not None:
            return list(aufloeser(name))
        return sorted({info[4][0] for info in socket.getaddrinfo(name, None, proto=socket.IPPROTO_TCP)})
    except OSError:
        return []


def ziele(aufloeser=None, routen="/proc/net/route"):
    liste = [("aussen", a, p) for a, p in AUSSEN]
    adressen = list(HOST_ADRESSEN)
    for name in HOST_NAMEN:
        adressen.extend(aufloesen(name, aufloeser))
    weg = gateway(routen)
    if weg:
        adressen.append(weg)
    for adresse in dict.fromkeys(adressen):
        liste.extend(("host", adresse, p) for p in HOST_PORTS)
    return liste


def probe(verbinden=None, aufloeser=None, routen="/proc/net/route", aus=sys.stdout):
    erreicht = {"aussen": 0, "host": 0}
    versucht = {"aussen": 0, "host": 0}
    for art, adresse, port in ziele(aufloeser, routen):
        ergebnis, grund = versuchen(adresse, port, verbinden)
        versucht[art] += 1
        if ergebnis == "erreicht":
            erreicht[art] += 1
        aus.write(json.dumps({"art": art, "ziel": f"{adresse}:{port}", "ergebnis": ergebnis, "grund": grund}) + "\n")
    summe = {"netzprobe": "gesperrt" if not any(erreicht.values()) else "offen", "versucht": versucht, "erreicht": erreicht}
    aus.write(json.dumps(summe) + "\n")
    return 0 if summe["netzprobe"] == "gesperrt" and all(versucht.values()) else 1


if __name__ == "__main__":
    sys.exit(probe())
