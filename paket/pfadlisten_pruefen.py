#!/usr/bin/env python3
"""Prüft die beiden Pfadlisten des Pakets (S-271).

Liste (a) paket/manifest.txt: ein Pfad je Zeile, '#' beginnt einen Kommentar.
Liste (b) paket/verpackungspfade.txt: je Zeile '<rolle> <pfad>'.

Befunde (jeder zählt, Soll 0):
  verboten          Pfade der Liste (b) unter plattformen/, mandates/, model/, policies/
  nicht_im_manifest Pfade der Liste (b), die im Manifest (a) fehlen
  rolle_fehlt       geforderte Artefaktrollen ohne Pfad in (b)
  doppelt           doppelte Pfade in (a) oder (b)
  unsicher          absolute Pfade oder '..' in einer Liste
  fehlt_im_baum     Pfade aus (a) oder (b), die unter der Wurzel keine Datei sind (nur mit Wurzel; Aufruf aus main immer)
Aufruf: python3 paket/pfadlisten_pruefen.py [Wurzel]   (Exit 0 nur bei 0 Befunden)
"""
import sys
from pathlib import Path

VERBOTENE_WURZELN = ("plattformen/", "mandates/", "model/", "policies/")
# S-1483: Im Quellrepo gelten beide Listen vollständig. Private Dateien gehen nicht hinaus; darum schreibt internes Dokument beide Listen in
# seiner Ausgabe auf das um, was dort liegt. Form beibehalten: `NAME = (` allein auf der Zeile, schließende Klammer allein auf der Zeile.
ERFORDERLICHE_ROLLEN = (
    "zugriffsprotokoll",
    "changelog",
)
# Dateien, die das Manifest ausdrücklich nennt (F-122 M2, prüft bootstrap/tests/test_paket_pfadlisten.py).
AUSDRUECKLICHE_DATEIEN = (
    "plattformen/freigabe_wege.py",
    "plattformen/tests/test_freigabe_weg.py",
    "plattformen/tests/test_notweg.py",
    "plattformen/tests/test_selbsterteilung.py",
)


def _zeilen(datei):
    for roh in Path(datei).read_text(encoding="utf-8").splitlines():
        zeile = roh.strip()
        if zeile and not zeile.startswith("#"):
            yield zeile


def manifest_lesen(datei):
    return list(_zeilen(datei))


def verpackung_lesen(datei):
    """Gibt [(rolle, pfad)] zurück."""
    ergebnis = []
    for zeile in _zeilen(datei):
        teile = zeile.split(None, 1)
        ergebnis.append((teile[0], teile[1].strip()) if len(teile) == 2 else ("", teile[0]))
    return ergebnis


def _unsicher(pfad):
    return pfad.startswith("/") or ".." in Path(pfad).parts


def pruefen(manifest, verpackung, wurzel=None):
    """Gibt {befund: [einträge]} zurück; alle Listen leer heißt 0 Befunde.
    Mit wurzel prüft sie zusätzlich, dass jeder Pfad aus (a) und (b) dort eine Datei ist (fehlt_im_baum)."""
    pfade_b = [p for _, p in verpackung]
    menge_a = set(manifest)
    fehlt = []
    if wurzel is not None:
        fehlt = sorted(p for p in menge_a | set(pfade_b) if not _unsicher(p) and not (Path(wurzel) / p).is_file())
    return {
        "fehlt_im_baum": fehlt,
        "verboten": [p for p in pfade_b if p.startswith(VERBOTENE_WURZELN)],
        "nicht_im_manifest": [p for p in pfade_b if p not in menge_a],
        "rolle_fehlt": [r for r in ERFORDERLICHE_ROLLEN if not any(rolle == r for rolle, _ in verpackung)],
        "doppelt": sorted({p for p in manifest if manifest.count(p) > 1} | {p for p in pfade_b if pfade_b.count(p) > 1}),
        "unsicher": [p for p in manifest + pfade_b if _unsicher(p)],
    }


def main(argv):
    wurzel = Path(argv[1]) if len(argv) > 1 else Path(__file__).resolve().parent.parent
    befunde = pruefen(manifest_lesen(wurzel / "paket" / "manifest.txt"), verpackung_lesen(wurzel / "paket" / "verpackungspfade.txt"), wurzel)
    summe = 0
    for name, eintraege in befunde.items():
        summe += len(eintraege)
        print(f"{name}: {len(eintraege)}" + "".join(f"\n  {e}" for e in eintraege))
    print(f"Treffer gesamt: {summe}")
    return 0 if summe == 0 else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
