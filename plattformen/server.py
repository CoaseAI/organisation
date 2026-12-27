"""MCP-Server einer Plattform. Aufruf: <python> server.py <plattform>."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import importlib

import mcp_stdio
import profile
from profile import PLATTFORMEN


def main(argumente):
    if len(argumente) != 1 or argumente[0] not in PLATTFORMEN:
        print(f"Aufruf: server.py <{'|'.join(PLATTFORMEN)}>", file=sys.stderr)
        return 2
    plattform = argumente[0]
    import kern
    kern.einstieg("mcp", plattform)  # 0.14.0: Der Server hat keine eigene Identität. Ohne Agenten in der Umgebung verweigert jedes Werkzeug `identitaet_fehlt`.
    modul = importlib.import_module(plattform)
    try:
        werkzeuge = profile.werkzeuge_zugelassen(plattform, modul.WERKZEUGE)  # S-721: nur Werkzeuge der Positivliste
    except kern.Verweigert as fehler:
        print(f"REFUSED {fehler.grund}", file=sys.stderr)
        return 2
    if plattform == "backlog":  # S-564, Rechte-Teil: nur bei Schalter an, P2 an und Zeile der Positivliste (`p2_werkzeuge.angebot`), ausgeliefert keins
        import p2_halt
        import p2_werkzeuge
        werkzeuge = [*werkzeuge, *p2_werkzeuge.angebot(), *p2_halt.angebot()]  # S-568: Halt melden und beenden nur bei P2 an und Zeile der Positivliste; bei P2 aus nur beenden, solange ein Halt anhält
    mcp_stdio.bedienen(plattform, werkzeuge)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
