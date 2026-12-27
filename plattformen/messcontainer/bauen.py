"""Mess-Image bauen und Pin ermitteln (S-739, F-213:k2). Nur ein Mensch im eigenen Terminal (Netz für Basis-Image und PyPI nötig); die Plattform ruft das nie auf.

    python3 plattformen/messcontainer/bauen.py <BASIS mit Digest, etwa python:3.14-slim@sha256:…> [--platform linux/amd64] [--tag coase-messimage:3.14]

Wie bei der Prüfumgebung (plattformen/pruefumgebung.py): Pakete nur aus model/pruefumgebung.txt, mit Prüfsummen. Ausgabe: die Zeilen `digest:`, `architektur:`
und `ausfuehrer_sha256:` für `messimage` in model/abschnitte/messimage.yaml (der digest gehört unter `digests.<architektur>`). Das Eintragen und der Commit laufen über die
Story, nicht über dieses Skript. S-774 (Entscheidung 094): amd64 entsteht aus derselben Bauvorschrift auf einem Rechner mit Docker mit `--platform linux/amd64`; BASIS muss
dafür der Digest des Mehr-Architektur-Index sein. Mit `--platform` baut das Skript mit BuildKit (DOCKER_BUILDKIT=1); dafür braucht der Rechner das Plugin docker-buildx.
Befund AS-410: Der alte Builder baut sonst trotz `--platform` die eigene Architektur.
"""
import hashlib
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HIER = Path(__file__).resolve().parent
MODELL = HIER.parents[1] / "model"
BASIS = re.compile(r"[A-Za-z0-9._/-]+(:[A-Za-z0-9._-]+)?@sha256:[0-9a-f]{64}")
KONTEXT = "colima"
PLATTFORMEN = ("linux/arm64", "linux/amd64")


def main(argv):
    if len(argv) < 2 or not BASIS.fullmatch(argv[1]):
        print("BASIS fehlt oder ohne Digest (name:tag@sha256:…)", file=sys.stderr)
        return 2
    # S-1484: Die Basis steht fest in den FROM-Zeilen; eine andere als Argument würde sonst still nicht verwendet.
    feste = {z.split()[1] for z in (HIER / "Dockerfile").read_text(encoding="utf-8").splitlines() if z.startswith("FROM ")}
    if feste != {argv[1]}:
        print("BASIS weicht von den FROM-Zeilen im Dockerfile ab: " + ", ".join(sorted(feste)), file=sys.stderr)
        return 2
    plattform = None
    if "--platform" in argv:
        plattform = (argv[argv.index("--platform") + 1:] or [""])[0]
        if plattform not in PLATTFORMEN:
            print("--platform: " + " oder ".join(PLATTFORMEN), file=sys.stderr)
            return 2
    # mit --platform ein eigener Tag: Der Bau für eine andere Architektur nimmt dem vorhandenen Image nicht den Namen
    standard = "coase-messimage:3.14" + (f"-{plattform.split('/')[1]}" if plattform else "")
    tag = argv[argv.index("--tag") + 1] if "--tag" in argv else standard
    with tempfile.TemporaryDirectory(prefix="coase-messimage-") as kontext:
        for quelle, ziel in ((HIER / "Dockerfile", "Dockerfile"), (HIER / "messausfuehrer.py", "messausfuehrer.py"),
                              (HIER / "isolationsprobe.py", "isolationsprobe.py"), (MODELL / "pruefumgebung.txt", "pruefumgebung.txt")):
            shutil.copyfile(quelle, Path(kontext) / ziel)
        bau = subprocess.run(["docker", "--context", KONTEXT, "build", *(["--platform", plattform] if plattform else []),
                              "--tag", tag, kontext],
                             env={**os.environ, "DOCKER_BUILDKIT": "1"} if plattform else None)
        if bau.returncode != 0:
            return bau.returncode
    ids = subprocess.run(["docker", "--context", KONTEXT, "image", "inspect", "--format", "{{.Id}} {{.Architecture}}", tag], capture_output=True, text=True)
    if ids.returncode != 0:
        return ids.returncode
    digest, architektur = ids.stdout.split()
    if plattform and plattform != f"linux/{architektur}":
        print(f"gebaut ist {architektur}, verlangt {plattform}: kein Pin", file=sys.stderr)
        return 1
    print(f"digest: {digest}")
    print(f"architektur: {architektur}")
    print(f"ausfuehrer_sha256: {hashlib.sha256((HIER / 'messausfuehrer.py').read_bytes()).hexdigest()}")
    print(f"isolationsprobe_sha256: {hashlib.sha256((HIER / 'isolationsprobe.py').read_bytes()).hexdigest()}")  # S-795
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
