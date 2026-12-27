"""S-1569: Gleichstand der FAQ. Liest die Repo-Liste (internes Dokument) und die FAQ-Quelle (FAQ.md), beide pflegt Q7, und
vergleicht je Zeile der Liste die Fassung des Repos mit der Quelle, Byte für Byte. Nur lesend; wo beide liegen, steht unten.

Aufruf: python3 plattformen/faq_gleich.py [--repo NAME=ORDNER ...]
Das Produkt organisation ist sein eigener Ordner; jedes andere Repo der Liste braucht `--repo`, sonst zählt seine Fassung als fehlend.
Ende 0: alle gleich. Ende 1: je Befund eine Zeile, die das Repo nennt."""
import argparse
import sys
from pathlib import Path

WURZEL = Path(__file__).resolve().parents[1]
LISTE = WURZEL / "oeffentlich" / "faq_repos.txt"
QUELLE = WURZEL / "oeffentlich" / "ersatz" / "FAQ.md"
EIGENES_REPO = "organisation"


def eintraege(text):
    """(Einträge (repo, team, pfad), Befunde). '#' ist Kommentar, sonst Repo, Tabulator, Team, Tabulator, Pfad."""
    gelesen, befunde, repos = [], [], set()
    for nummer, zeile in enumerate(text.splitlines(), 1):
        if not zeile.strip() or zeile.startswith("#"):
            continue
        teile = zeile.split("\t")
        if len(teile) != 3 or not all(t.strip() for t in teile):
            befunde.append(f"Liste Zeile {nummer} unlesbar: {zeile!r}")
        elif teile[0] in repos:
            befunde.append(f"{teile[0]}: doppelt in der Liste")
        else:
            repos.add(teile[0])
            gelesen.append(tuple(teile))
    if not gelesen and not befunde:
        befunde.append("Liste nennt kein Repo")  # sonst wäre ein leerer Vergleich grün
    return gelesen, befunde


def vergleiche(liste, quelle, ordner):
    """Die Befunde; leer heißt gleich. `ordner`: Repo -> Ordner des Repos."""
    try:
        gelesen, befunde = eintraege(Path(liste).read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError):
        return [f"Liste fehlt oder ist unlesbar: {liste}"]
    try:
        soll = Path(quelle).read_bytes()
    except OSError:
        return befunde + [f"Quelle fehlt: {quelle}"]
    if not soll.strip():
        return befunde + [f"Quelle ist leer: {quelle}"]
    for repo, team, pfad in gelesen:
        wo = f"{repo} ({team}, {pfad})"
        if repo not in ordner:
            befunde.append(f"{wo}: Fassung fehlt, kein Ordner zum Repo angegeben")
            continue
        wurzel = Path(ordner[repo]).resolve()
        datei = (wurzel / pfad).resolve()
        if not datei.is_relative_to(wurzel):
            befunde.append(f"{wo}: Pfad führt aus dem Repo")
        elif not datei.is_file():
            befunde.append(f"{wo}: Fassung fehlt")
        elif datei.read_bytes() != soll:
            befunde.append(f"{wo}: Fassung weicht von der Quelle ab")
    return befunde


def main(argv=None):
    parser = argparse.ArgumentParser(description="Gleichstand der FAQ prüfen")
    parser.add_argument("--repo", action="append", default=[], metavar="NAME=ORDNER")
    ordner = {EIGENES_REPO: WURZEL}
    for angabe in parser.parse_args(argv).repo:
        name, trenner, pfad = angabe.partition("=")
        if not (name and trenner and pfad):
            parser.error(f"--repo erwartet NAME=ORDNER: {angabe}")
        ordner[name] = pfad
    befunde = vergleiche(LISTE, QUELLE, ordner)
    for befund in befunde:
        print(befund)
    if not befunde:
        print("FAQ gleich")
    return 1 if befunde else 0


if __name__ == "__main__":
    sys.exit(main())
