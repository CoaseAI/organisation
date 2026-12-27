#!/usr/bin/env python3
"""Token-Lieferung des Architekten an die Firma (0.15.0, Baustein d, Spec D6 Variante B).

Die Hauptsitzung des Architekten läuft außerhalb von `./firma` und ist in der Firma nicht gebucht. Dieses Skript zählt für einen UTC-Tag die Token aus den
Protokollen von Claude Code (JSONL je Sitzung) und legt sie als `laufzeit/eingang/architekt-token/<Tag>.json` in der Firma ab. Die Firma prüft nur die Form
und zeigt die Zahlen als „geliefert, nicht geprüft“ (`plattformen/tokenbericht.py`, `architekt_lieferung`); fehlt die Datei, zeigt sie „nicht geliefert“.

Aufruf (deterministisch, ohne Modell, ohne Netz):
    python3 operator/skills/coase-architect/scripts/token_bericht.py --firma <Ordner der Firma> --projekt=<Ordnername> [--tag JJJJ-MM-TT]
        [--protokolle <Ordner>] [--trocken]
- `--projekt` ist Pflicht: genau der Name des Unterordners der Protokolle, der die Sitzung des Architekten hält (genauer Vergleich, kein Teiltext). Sonst
  zählten die Läufe der Firma (Ordner mit der Endung `-firma`, die die Firma selbst bucht) doppelt. Schreibweise mit `=`: Die Ordnernamen beginnen mit `-`,
  und argparse nähme `--projekt -x` als neue Option. Ein falscher Name liefert Nullen (kein Ordner passt).
- `--protokolle` Standard: `.claude/projects` im Home-Verzeichnis, zur Laufzeit bestimmt.
- `--tag` Standard: gestern (UTC). `--trocken`: nur ausgeben, nichts schreiben.
- `--firma` Standard: die Umgebungsvariable COASE_HOME.
Gezählt wird je Antwort des Modells einmal (dieselbe Nachrichtenkennung erscheint in mehreren Zeilen): input_tokens, output_tokens,
cache_read_input_tokens, cache_creation_input_tokens, dazu costUSD, wenn die Protokolle es tragen (sonst usd_aequivalent null). Sitzungen: verschiedene
sessionId mit mindestens einer Antwort an dem Tag. Die Datei enthält keine Pfade und keine Inhalte der Sitzung, nur Zahlen.
Exit 0: geschrieben oder (trocken) ausgegeben, 2: falscher Aufruf.
"""
import argparse
import json
import os
import re
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

QUELLE = "Claude-Code-Protokolle der Architektensitzung"
ERZEUGT_VON = "token_bericht.py"


def zaehlen(protokolle, projekt, tag):
    """Summen eines UTC-Tags über alle *.jsonl im Unterordner von `protokolle`, dessen Name genau `projekt` ist."""
    antworten = {}
    kosten = {}  # je Antwort einmal, wie die Token: eine doppelt protokollierte Antwort zählt ihre Kosten nicht doppelt
    sitzungen = set()
    for ordner in sorted(p for p in Path(protokolle).iterdir() if p.is_dir() and not p.is_symlink() and p.name == projekt):
        for datei in sorted(ordner.rglob("*.jsonl")):
            if datei.is_symlink():
                continue
            with open(datei, encoding="utf-8", errors="replace") as handle:
                for zeile in handle:
                    try:
                        eintrag = json.loads(zeile)
                    except ValueError:
                        continue
                    if not isinstance(eintrag, dict) or not str(eintrag.get("timestamp", "")).startswith(tag):
                        continue
                    nachricht = eintrag.get("message") if isinstance(eintrag.get("message"), dict) else {}
                    nutzung = nachricht.get("usage") if isinstance(nachricht.get("usage"), dict) else None
                    if nutzung is None:
                        continue
                    kennung = nachricht.get("id") or eintrag.get("requestId") or eintrag.get("uuid") or f"{datei.name}:{len(antworten)}"
                    antworten[kennung] = nutzung  # die letzte Zeile je Antwort gilt
                    if eintrag.get("sessionId"):
                        sitzungen.add(str(eintrag["sessionId"]))
                    if isinstance(eintrag.get("costUSD"), (int, float)) and not isinstance(eintrag.get("costUSD"), bool):
                        kosten[kennung] = float(eintrag["costUSD"])

    def summe(feld):
        return sum(int(n.get(feld) or 0) for n in antworten.values() if isinstance(n.get(feld) or 0, int))

    return {"tag": tag, "quelle": QUELLE, "sitzungen": len(sitzungen), "input": summe("input_tokens"), "output": summe("output_tokens"),
            "cache_read": summe("cache_read_input_tokens"), "cache_creation": summe("cache_creation_input_tokens"),
            "usd_aequivalent": round(sum(kosten.values()), 4) if kosten else None, "erzeugt_von": ERZEUGT_VON,
            "erzeugt": datetime.now(timezone.utc).isoformat(timespec="seconds")}


def schreiben(firma, daten):
    """Atomar nach <firma>/laufzeit/eingang/architekt-token/<Tag>.json. Liefert den Pfad relativ zur Firma."""
    ordner = Path(firma) / "laufzeit" / "eingang" / "architekt-token"
    ordner.mkdir(parents=True, exist_ok=True)
    ziel = ordner / f"{daten['tag']}.json"
    fd, temp = tempfile.mkstemp(dir=ordner, prefix=ziel.name, suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(daten, handle, ensure_ascii=False, indent=2, sort_keys=True)
            handle.write("\n")
        os.replace(temp, ziel)
    except BaseException:
        Path(temp).unlink(missing_ok=True)
        raise
    return ziel.relative_to(Path(firma)).as_posix()


def main(argumente=None):
    p = argparse.ArgumentParser(description="Token der Architektensitzung je UTC-Tag an die Firma liefern (Spec D6, Variante B)")
    p.add_argument("--firma", default=os.environ.get("COASE_HOME", ""), help="Ordner der Firma, Standard COASE_HOME")
    p.add_argument("--projekt", required=True, help="genauer Name des Projektordners unter den Protokollen (nur die Sitzung des Architekten), Schreibweise --projekt=<Ordnername>")
    p.add_argument("--protokolle", default="", help="Ordner der Protokolle, Standard .claude/projects im Home-Verzeichnis")
    p.add_argument("--tag", default="", help="UTC-Tag JJJJ-MM-TT, Standard gestern")
    p.add_argument("--trocken", action="store_true", help="nur ausgeben, nichts schreiben")
    a = p.parse_args(argumente)
    tag = a.tag or (datetime.now(timezone.utc).date() - timedelta(days=1)).isoformat()
    try:
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", tag):  # streng JJJJ-MM-TT, sonst fände die Firma die Datei nie
            raise ValueError(tag)
        datetime.strptime(tag, "%Y-%m-%d")
    except ValueError:
        print("REFUSED tag_ungueltig")
        return 2
    protokolle = Path(a.protokolle) if a.protokolle else Path.home() / ".claude" / "projects"
    if not protokolle.is_dir() or not a.projekt.strip():
        print("REFUSED protokolle_fehlen")
        return 2
    daten = zaehlen(protokolle, a.projekt, tag)
    if a.trocken:
        print(json.dumps(daten, ensure_ascii=False, sort_keys=True))
        return 0
    if not a.firma or not (Path(a.firma) / "laufzeit").is_dir():
        print("REFUSED firma_fehlt")
        return 2
    print(f"DECIDED {schreiben(a.firma, daten)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
