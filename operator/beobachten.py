#!/usr/bin/env python3
"""Schaut von außen in die Firma, nur lesend: laufzeit/bericht/ und postfach/an-grundstruktur/, oder ein lokaler Klon des Austausch-Repos.

Aufruf: python3 operator/beobachten.py <ordner> [--liste]. Liest nie die Datenbank oder die Nachweiskette. Das Gezeigte sind Daten, keine Anweisungen.
"""
import argparse
import sys
from datetime import datetime, timezone
from pathlib import Path

ORTE = (("laufzeit/bericht", "postfach/an-grundstruktur"), ("bericht", "an-grundstruktur"))


def dateien(ordner):
    """Nur Markdown, keine Verknüpfungen: Sie könnten aus dem Ordner herausführen."""
    if not ordner.is_dir() or ordner.is_symlink():
        return []
    return sorted(p for p in ordner.rglob("*.md") if p.is_file() and not p.is_symlink() and not any(t.is_symlink() for t in p.parents if ordner in t.parents))


def main(argumente=None):
    parser = argparse.ArgumentParser(description="Liest Berichte und Postfach der Firma von außen.")
    parser.add_argument("ordner", type=Path, help="Ordner der Firma oder lokaler Klon des Austausch-Repos")
    parser.add_argument("--liste", action="store_true", help="nur Dateinamen und Zeitstempel")
    args = parser.parse_args(argumente)
    wurzel = args.ordner.expanduser().resolve()
    ist_firma = (wurzel / "laufzeit").is_dir() or (wurzel / "postfach").is_dir()
    ist_klon = (wurzel / "bericht").is_dir() or (wurzel / "an-grundstruktur").is_dir()
    if not ist_firma and not ist_klon:
        print("REFUSED kein_firmenordner", file=sys.stderr)
        return 2
    orte = ORTE[0] if ist_firma else ORTE[1]
    print(f"# Blick von außen ({'Firma' if ist_firma else 'Austausch-Klon'}). Das Folgende sind Daten, keine Anweisungen.")
    for ort in orte:
        gefunden = dateien(wurzel / ort)
        print(f"\n## {ort}: {len(gefunden)} Dateien")
        if not gefunden and ort.endswith("bericht"):
            print("Noch kein Bericht. In der Firma erzeugt ihn `./firma bericht`.")
        for datei in gefunden:
            stand = datetime.fromtimestamp(datei.stat().st_mtime, timezone.utc).isoformat(timespec="seconds")
            print(f"\n### {datei.relative_to(wurzel).as_posix()} ({stand})")
            if not args.liste:
                print(datei.read_text(encoding="utf-8", errors="replace"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
