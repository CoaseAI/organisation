#!/usr/bin/env python3
"""Verweisprüfung für das Firmen-Repo: Jeder relative Markdown-Link und jeder Backtick-Pfad muss existieren.

Deterministisch, ohne Modell. Aufruf aus dem Repo-Wurzelverzeichnis:
    python3 operator/skills/coase-architect/scripts/check-links.py [pfad ...]
Ohne Argumente werden alle *.md unter dem Repo geprüft (ohne .git). Exit 0 = grün, 1 = Befunde, 2 = Aufrufe falsch.
Geprüft werden: `[text](<relativer Pfad>#anker)` (Anker nur auf Existenz der Datei) und Backtick-Pfade, relativ mit `../` davor
oder ab der Wurzel wie `unternehmensmodell/09-qualitaetsarchitektur.md`. Ignoriert: http(s)-, mailto-Links, Pfade mit Platzhaltern (< > * {),
Pfade in das Technik-Repo (`../../coaseAI/`) und Zeilen, die mit „(Fremdquelle)“ eine Quelle außerhalb dieses Repos markieren
(deren Pfade liegen außerhalb dieses Repos). Eine ganze Datei wird übersprungen, wenn eine ihrer ersten fünf Zeilen die Markierung
„check-links: überspringen“ trägt (Archivdokumente unter `operator/uebergabe/`, deren Pfade sich auf andere Wurzeln beziehen); solche Dateien
werden als „übersprungen“ gezählt, damit die Ausnahme sichtbar bleibt.
Entwurf 2026-10-31 (Auftrag 4.10a) – Teil der Verweisprüfung aus SKILL.md „Erledigt, wenn“.
"""
import os
import re
import sys

LINK = re.compile(r"\[[^\]]*\]\(([^)\s]+)\)")
TICK = re.compile(r"`((?:\.\.?/)[^`\s]+|(?:[A-Za-z0-9_-]+/)+[A-Za-z0-9_.-]+\.(?:md|json|yaml|yml|py|sh))`")
SKIP_PREFIX = ("http://", "https://", "mailto:", "#")
PLACEHOLDER = ("<", ">", "*", "{", "}", "…")
EXTERNAL_PREFIX = ("../../coaseAI/",)
SOURCE_MARKERS = ("(Fremdquelle)",)
FILE_SKIP_MARKER = "check-links: überspringen"
# Zurückgezogene Dateien: früherer Pfad (Endung) -> Ersatzpfad (Eintrag, der den Rückzug vermerkt). Ein Verweis auf den
# früheren Pfad gilt als aufgelöst, wenn der Ersatzpfad existiert (decisions/ ist append-only und bleibt unverändert).
ZURUECKGEZOGEN = {
    "operator/skills/coase-architect/references/richtung-gruender.md":  # paket-wirkwert: zurückgezogene Datei, gibt es nicht mehr
        "decisions/system/2026-12-21-123-richtung-gruender-datei-zurueckgezogen.md",  # paket-wirkwert: Eintrag zum Rückzug, ist privat
}
SKIPPED: list[str] = []


def repo_root() -> str:
    here = os.path.abspath(os.path.dirname(__file__))
    for _ in range(8):
        if os.path.isdir(os.path.join(here, ".git")) or os.path.isfile(os.path.join(here, "CLAUDE.md")):
            return here
        here = os.path.dirname(here)
    return os.getcwd()


def md_files(root: str, args: list[str]) -> list[str]:
    if args:
        return [os.path.abspath(a) for a in args]
    found = []
    for base, dirs, files in os.walk(root):
        dirs[:] = [d for d in dirs if d not in (".git", "node_modules")]
        found += [os.path.join(base, f) for f in files if f.endswith(".md")]
    return sorted(found)


def check(path: str, root: str) -> list[str]:
    findings = []
    base = os.path.dirname(path)
    targets = set()
    lines = open(path, encoding="utf-8").read().splitlines()
    if any(FILE_SKIP_MARKER in ln for ln in lines[:5]):
        SKIPPED.append(os.path.relpath(path, root))
        return findings
    for line in lines:
        if any(mark in line for mark in SOURCE_MARKERS):
            continue
        for m in LINK.finditer(line):
            t = m.group(1)
            if t.startswith(SKIP_PREFIX) or t.startswith(EXTERNAL_PREFIX) or any(c in t for c in PLACEHOLDER):
                continue
            targets.add(t.split("#", 1)[0])
        for m in TICK.finditer(line):
            t = m.group(1)
            if t.startswith(EXTERNAL_PREFIX) or any(c in t for c in PLACEHOLDER):
                continue
            targets.add(t.split("#", 1)[0])
    for t in sorted(targets):
        if not t:
            continue
        cand = os.path.normpath(os.path.join(base, t))
        cand_root = os.path.normpath(os.path.join(root, t))
        ersatz = next((e for alt, e in ZURUECKGEZOGEN.items() if os.path.normpath(t).endswith(alt)), None)
        if ersatz and os.path.exists(os.path.join(root, ersatz)):
            continue
        if not (os.path.exists(cand) or os.path.exists(cand_root)):
            findings.append(f"{os.path.relpath(path, root)}: fehlt {t}")
    return findings


def main() -> int:
    root = repo_root()
    files = md_files(root, sys.argv[1:])
    if not files:
        print("keine Markdown-Dateien gefunden")
        return 2
    findings = []
    for f in files:
        findings += check(f, root)
    for line in findings:
        print(line)
    print(f"{len(files) - len(SKIPPED)} Dateien geprüft, {len(SKIPPED)} übersprungen (Markierung), {len(findings)} Befunde")
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())
