#!/usr/bin/env python3
"""Baut aus diesem Repo eine lauffähige Firma in einem leeren Ordner, oder stellt sie aus einer Sicherung wieder her.

Aufruf: python3 bootstrap/spawn.py [ziel] --git-name N --git-email E [--geruest Q] [--ref R] [--produkt NAME=QUELLE] [--ohne-venv] [--aus-sicherung ARCHIV
        [--umzug-archiv UMZUGSARCHIV]]
Nur Standardbibliothek. Startet nie einen Agenten. Exit 0 gut, 1 Prüfung rot, 2 verweigert.
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path, PurePosixPath

REPO = Path(__file__).resolve().parent.parent
PYYAML = "PyYAML==6.0.3"
MANIFEST_PFLICHT = ("commit", "hash_kopf", "pruefsummen")
SECRET_TEILE = (".env", ".ssh", ".aws")
SECRET_ENDUNGEN = (".pem", ".key")


class Verweigert(Exception):
    pass


def _umgebung(ziel=None):
    """Ohne Identität einer umgebenden Session. Git fragt nie nach, die Anmeldung gehört dem Menschen."""
    umgebung = {k: v for k, v in os.environ.items() if not k.startswith(("COASE_", "CLAUDE_CODE_")) and k != "CLAUDECODE"}
    umgebung["GIT_TERMINAL_PROMPT"] = "0"
    if ziel:
        umgebung["COASE_HOME"] = str(ziel)
    return umgebung


def _ausfuehren(befehl, ziel=None):
    return subprocess.run([str(t) for t in befehl], capture_output=True, text=True, stdin=subprocess.DEVNULL, env=_umgebung(ziel))


def _gelingt(befehl, ziel=None):
    fertig = _ausfuehren(befehl, ziel)
    if fertig.returncode != 0:
        print(fertig.stdout + fertig.stderr, file=sys.stderr)
    return fertig.returncode == 0


def _lauf(befehl, grund, ziel=None):
    fertig = _ausfuehren(befehl, ziel)
    if fertig.returncode != 0:
        print(fertig.stdout + fertig.stderr, file=sys.stderr)
        raise Verweigert(grund)
    return fertig.stdout.strip()


def _ist_lokal(quelle):
    return Path(quelle).expanduser().is_dir()


def _klonen(quelle, ziel, ref=None, grund="klonen_fehlgeschlagen"):
    _lauf(["git", "clone", "--quiet", *(["--branch", ref] if ref else []), quelle, ziel], grund)
    if _ist_lokal(quelle):
        oben = _ausfuehren(["git", "-C", quelle, "remote", "get-url", "origin"])
        if oben.returncode == 0 and oben.stdout.strip():
            _lauf(["git", "-C", ziel, "remote", "set-url", "origin", oben.stdout.strip()], grund)
        else:
            # Die Quelle hat keinen eigenen origin (etwa ein Temp-Repo des Bootstraps): kein Verweis auf einen Pfad, der gleich verschwindet.
            _lauf(["git", "-C", ziel, "remote", "remove", "origin"], grund)


def _standardzweig(quelle):
    """Ein lokales Repo kann gerade auf einem unfertigen Zweig stehen. Die Firma startet auf `main`, wenn es den gibt und niemand etwas anderes sagt."""
    if _ist_lokal(quelle) and _ausfuehren(["git", "-C", quelle, "rev-parse", "--verify", "-q", "refs/heads/main"]).returncode == 0:
        return "main"
    return None


def _identitaet_setzen(repo, name, email):
    """Immer lokal im Repo, die globale Identität bleibt unberührt."""
    _lauf(["git", "-C", repo, "config", "--local", "user.name", name], "git_identitaet")
    _lauf(["git", "-C", repo, "config", "--local", "user.email", email], "git_identitaet")


def _venv_python(ziel):
    return ziel / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python3")


def _interpreter(ziel, ohne_venv):
    """Ohne venv zählt der Interpreter von außen; er braucht dann PyYAML selbst."""
    if ohne_venv:
        return Path(os.path.abspath(sys.executable))
    _lauf([sys.executable, "-m", "venv", ziel / ".venv"], "venv_fehlgeschlagen")
    python = _venv_python(ziel)
    _lauf([python, "-m", "pip", "install", "--quiet", "--disable-pip-version-check", PYYAML], "pyyaml_nicht_installierbar")
    return python


def _konfiguration_setzen(ziel, name, email, remote=None):
    pfad = ziel / "laufzeit" / "konfiguration.json"
    # S-422 (A-k18): Eine neue Konfiguration beginnt mit der Vorlage des Gerüsts; Werte mit Standard in kern.py stehen dort nicht, auch nicht max_parallel
    # (LR31). Ein älterer Stand ohne Vorlage beginnt leer; eine vorhandene Konfiguration bleibt, wie sie ist.
    vorlage = ziel / "geruest" / "bootstrap" / "vorlagen" / "konfiguration.json"
    quelle = pfad if pfad.exists() else vorlage
    werte = json.loads(quelle.read_text(encoding="utf-8")) if quelle.exists() else {}
    werte.update(git_name=name, git_email=email)
    if remote:
        werte["austausch_remote"] = remote
    pfad.parent.mkdir(parents=True, exist_ok=True)
    pfad.write_text(json.dumps(werte, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def _erzeugen_und_pruefen(ziel, python, anlass):
    erzeuger = ziel / "geruest" / "bootstrap" / "erzeugen.py"
    if not erzeuger.exists():
        raise Verweigert("geruest_ohne_erzeuger")
    _lauf([python, erzeuger, ziel, "--python", python, "--anlass", anlass], "erzeugen_fehlgeschlagen", ziel)
    return _gelingt([python, erzeuger, ziel, "--python", python, "--pruefen"], ziel) and _gelingt([python, ziel / "geruest" / "plattformen" / "cli.py", "pruefen"], ziel)


def _ziel_pruefen(ziel):
    if ziel.exists() and (not ziel.is_dir() or any(ziel.iterdir())):
        raise Verweigert("ziel_nicht_leer")


def _produktname_pruefen(name):
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", str(name)):
        raise Verweigert("produkt_ungueltig")


def _produkte_lesen(angaben):
    produkte = {}
    for angabe in angaben or []:
        name, trenner, quelle = angabe.partition("=")
        _produktname_pruefen(name)
        if not trenner or not quelle:
            raise Verweigert("produkt_ungueltig")
        produkte[name] = quelle
    return produkte


def _identitaet_pruefen(name, email):
    if not name.strip() or "\n" in name or not re.fullmatch(r"[^@\s]+@[^@\s]+", email):
        raise Verweigert("git_identitaet_ungueltig")


# --- Neu ------------------------------------------------------------------

def neu(ziel, args):
    quelle = args.geruest or REPO
    if not args.geruest and not (REPO / ".git").exists():
        raise Verweigert("kein_git_repo_angabe_geruest")
    if _ist_lokal(quelle) and ziel.is_relative_to(Path(quelle).expanduser().resolve()):
        raise Verweigert("ziel_im_geruest")
    produkte = _produkte_lesen(args.produkt)
    if not args.produkt:
        standard = REPO.parent / "coaseAI"
        if not standard.is_dir():
            raise Verweigert("produkt_fehlt_angabe_produkt")
        produkte = {"coaseAI": str(standard)}
    (ziel / "produkte").mkdir(parents=True, exist_ok=True)
    _klonen(quelle, ziel / "geruest", args.ref or _standardzweig(quelle))
    repos = [ziel / "geruest"]
    for name, herkunft in produkte.items():
        _klonen(herkunft, ziel / "produkte" / name, _standardzweig(herkunft))
        repos.append(ziel / "produkte" / name)
    for repo in repos:
        _identitaet_setzen(repo, args.git_name, args.git_email)
    python = _interpreter(ziel, args.ohne_venv)
    _konfiguration_setzen(ziel, args.git_name, args.git_email, args.austausch_remote)
    return _erzeugen_und_pruefen(ziel, python, "neu")


# --- Aus der Sicherung ----------------------------------------------------

def _mitglied_erlaubt(name):
    pfad = PurePosixPath(name)
    if pfad.is_absolute() or ".." in pfad.parts:
        raise Verweigert("archiv_pfad_ungueltig")
    if any(t in SECRET_TEILE or t.endswith(SECRET_ENDUNGEN) for t in pfad.parts):
        raise Verweigert("archiv_secret")
    teile = pfad.parts
    if not teile:
        return
    if teile[0] in ("laufzeit", "postfach") or str(pfad) in ("manifest.json", "geruest.bundle", "produkte"):
        return
    if len(teile) == 2 and teile[0] == "produkte" and teile[1].endswith(".bundle"):
        return
    raise Verweigert("archiv_unerwartet")


def _entpacken(archiv, ziel):
    """Nur der bekannte Inhalt. So kann ein Archiv weder Hook noch Einstellungen oder den Befehl der Firma mitbringen."""
    try:
        with tarfile.open(archiv, "r:gz") as tar:
            mitglieder = tar.getmembers()
            for mitglied in mitglieder:
                _mitglied_erlaubt(mitglied.name)
                if not (mitglied.isfile() or mitglied.isdir()):
                    raise Verweigert("archiv_pfad_ungueltig")
            tar.extractall(ziel, members=mitglieder, **({"filter": "data"} if hasattr(tarfile, "data_filter") else {}))
    except (tarfile.TarError, OSError, EOFError):
        raise Verweigert("archiv_unlesbar") from None


def _sha256(pfad):
    return hashlib.sha256(Path(pfad).read_bytes()).hexdigest()


def _manifest_pruefen(ordner):
    pfad = ordner / "manifest.json"
    try:
        manifest = json.loads(pfad.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise Verweigert("manifest_fehlt") from None
    if any(feld not in manifest for feld in MANIFEST_PFLICHT):
        raise Verweigert("manifest_unvollstaendig")
    summen = manifest["pruefsummen"]
    dateien = {p.relative_to(ordner).as_posix() for p in ordner.rglob("*") if p.is_file()} - {"manifest.json"}
    if dateien != set(summen):
        raise Verweigert("pruefsummen_passen_nicht")
    for name, summe in summen.items():
        if _sha256(ordner / name) != summe:
            raise Verweigert("pruefsumme_falsch")
    return manifest


def _aus_bundle(bundle, repo, commit=None):
    """Das Bundle lag in einem Temp-Ordner, der Remote darf nicht darauf zeigen. Ohne Remote verschwinden seine Referenzen, darum vorher alle Zweige und Tags lokal holen."""
    _lauf(["git", "clone", "--quiet", bundle, repo], "bundle_unlesbar")
    _lauf(["git", "-C", repo, "fetch", "--quiet", "--update-head-ok", bundle, "+refs/heads/*:refs/heads/*", "+refs/tags/*:refs/tags/*"], "bundle_unlesbar")
    _lauf(["git", "-C", repo, "remote", "remove", "origin"], "bundle_unlesbar")
    if commit:
        _lauf(["git", "-C", repo, "checkout", "--quiet", commit], "commit_fehlt")


def _kette_gegen_manifest(ziel, python, manifest):
    erzeuger = ziel / "geruest" / "bootstrap" / "erzeugen.py"
    if not erzeuger.exists():
        raise Verweigert("geruest_ohne_erzeuger")
    kette = json.loads(_lauf([python, erzeuger, ziel, "--kette"], "kette_unlesbar", ziel))
    if not kette["ok"]:
        raise Verweigert("kette_gebrochen")
    if kette["kopf"] != manifest["hash_kopf"] or kette["eintraege"] != manifest.get("eintraege", kette["eintraege"]):
        raise Verweigert("kopf_abweichend")


def aus_sicherung(ziel, args):
    archiv = Path(args.aus_sicherung).expanduser().resolve()
    if not archiv.is_file():
        raise Verweigert("archiv_fehlt")
    umzug = Path(args.umzug_archiv).expanduser().resolve() if getattr(args, "umzug_archiv", None) else None
    if umzug is not None and not umzug.is_file():  # U15b: vor jeder Wirkung
        raise Verweigert("umzug_archiv_fehlt")
    produkte = _produkte_lesen(args.produkt)
    with tempfile.TemporaryDirectory(prefix="firma-einspielen-") as temp:
        ordner = Path(temp)
        _entpacken(archiv, ordner)
        manifest = _manifest_pruefen(ordner)
        (ziel / "produkte").mkdir(parents=True, exist_ok=True)
        if (ordner / "geruest.bundle").exists():
            _aus_bundle(ordner / "geruest.bundle", ziel / "geruest", manifest["commit"])
            if args.geruest:
                _lauf(["git", "-C", ziel / "geruest", "remote", "add", "origin", args.geruest], "klonen_fehlgeschlagen")
        elif args.geruest:
            _klonen(args.geruest, ziel / "geruest")
            _lauf(["git", "-C", ziel / "geruest", "checkout", "--quiet", manifest["commit"]], "commit_fehlt")
        else:
            raise Verweigert("kein_geruest_angabe_geruest")
        repos = [ziel / "geruest"]
        for bundle in sorted((ordner / "produkte").glob("*.bundle")) if (ordner / "produkte").is_dir() else []:
            _produktname_pruefen(bundle.stem)
            _aus_bundle(bundle, ziel / "produkte" / bundle.stem)
            repos.append(ziel / "produkte" / bundle.stem)
        for name in manifest.get("leere_repos", []):
            _produktname_pruefen(name)
            _lauf(["git", "init", "--quiet", ziel / "produkte" / name], "git_identitaet")
            repos.append(ziel / "produkte" / name)
        for name, herkunft in produkte.items():
            if not (ziel / "produkte" / name).exists():
                _klonen(herkunft, ziel / "produkte" / name)
                repos.append(ziel / "produkte" / name)
        for repo in repos:
            _identitaet_setzen(repo, args.git_name, args.git_email)
        for teil in ("laufzeit", "postfach"):
            if (ordner / teil).exists():
                shutil.move(str(ordner / teil), str(ziel / teil))
    python = _interpreter(ziel, args.ohne_venv)
    _kette_gegen_manifest(ziel, python, manifest)
    if umzug is not None:  # U15b: nach der Prüfung der Kette, vor Erzeugen und `pruefen` (dort vergleicht `detail.pruefung` die Tage mit der Kette)
        umzug_einspielen(umzug, ziel)
    _konfiguration_setzen(ziel, args.git_name, args.git_email, args.austausch_remote)
    return _erzeugen_und_pruefen(ziel, python, "sicherung")


# --- Umzug (U15b) ----------------------------------------------------------

UMZUG_TEILE = ("detail", "laeufe")  # wie sicherung.UMZUG_TEILE; spawn importiert die Plattform nicht
UMZUG_ART = "umzug"
UMZUG_NACHWEIS = "sicherung.umzug_sichern"
# U15c (blinde Prüfung von U15b, Befund low): Hinter dem Nachweis des Umzugs darf in der eingespielten Kette nur noch eine normale Sicherung stehen. Jeder
# andere Eintrag (Takt, Lauf, `detail.tag`, ein zweiter Umzug, eine unlesbare Zeile) heißt: Zwischen Umzugsarchiv und Sicherung lag kein Safe State, ein Tag
# im Umzugsarchiv hätte eine Lücke gegenüber der Kette.
UMZUG_DANACH = ("sicherung.sichern",)


def _umzug_name(name):
    """Ein Name unter `laufzeit/detail` oder `laufzeit/laeufe` (auch der Ordner selbst), relativ, ohne `..`; sonst None."""
    if not isinstance(name, str) or not name:
        return None
    pfad = PurePosixPath(name)
    teile = pfad.parts
    if pfad.is_absolute() or ".." in teile or "." in teile or "\\" in name or len(teile) < 2 or teile[0] != "laufzeit" or teile[1] not in UMZUG_TEILE:
        return None
    return pfad


def _umzug_mitglied(mitglied):
    """Nur `manifest.json`, der Ordner `laufzeit` und was unter `laufzeit/detail/` oder `laufzeit/laeufe/` liegt, nur Dateien und Ordner."""
    pfad = PurePosixPath(mitglied.name)
    if pfad.is_absolute() or ".." in pfad.parts or not (mitglied.isfile() or mitglied.isdir()):
        raise Verweigert("archiv_pfad_ungueltig")
    if any(t in SECRET_TEILE or t.endswith(SECRET_ENDUNGEN) for t in pfad.parts):
        raise Verweigert("archiv_secret")
    if (pfad.parts == ("manifest.json",) and mitglied.isfile()) or (pfad.parts == ("laufzeit",) and mitglied.isdir()) or _umzug_name(mitglied.name):
        return
    raise Verweigert("umzug_archiv_unerwartet")


def _umzug_manifest(ordner):
    """Liest und prüft das Manifest des entpackten Umzugsarchivs gegen die Dateien: genau die genannten, je mit Größe und sha256."""
    try:
        manifest = json.loads((ordner / "manifest.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise Verweigert("manifest_fehlt") from None
    if not isinstance(manifest, dict):
        raise Verweigert("umzug_manifest_ungueltig")
    dateien, ordnerliste = manifest.get("dateien"), manifest.get("ordner")
    if (manifest.get("art") != UMZUG_ART or manifest.get("format") != 1 or not isinstance(dateien, dict) or not isinstance(ordnerliste, list)
            or not all(_umzug_name(n) for n in [*dateien, *ordnerliste])
            or not all(isinstance(a, dict) and isinstance(a.get("groesse"), int) and isinstance(a.get("sha256"), str) for a in dateien.values())):
        raise Verweigert("umzug_manifest_ungueltig")
    vorhanden = {p.relative_to(ordner).as_posix() for p in ordner.rglob("*") if p.is_file()} - {"manifest.json"}
    if vorhanden != set(dateien):
        raise Verweigert("umzug_pruefsummen_passen_nicht")
    for name, angabe in dateien.items():
        roh = (ordner / name).read_bytes()
        if len(roh) != angabe["groesse"] or hashlib.sha256(roh).hexdigest() != angabe["sha256"]:
            raise Verweigert("umzug_pruefsumme_falsch")
    return manifest


def _umzug_in_kette(kette, summe):
    """Eigener Prüfsummen-Nachweis: Die Kette der eingespielten Firma trägt `sicherung.umzug_sichern` (DECIDED) mit genau diesem sha256 des Archivs.
    U15c: Nach dem letzten solchen Eintrag stehen nur Einträge aus `UMZUG_DANACH`, sonst `umzug_nicht_im_safe_state`."""
    try:
        zeilen = kette.read_bytes().split(b"\n")
    except OSError:
        raise Verweigert("umzug_nicht_in_kette") from None
    eintraege = []
    for zeile in zeilen:
        if not zeile.strip():
            continue
        try:
            eintraege.append(json.loads(zeile))
        except ValueError:
            eintraege.append(None)
    stelle = None
    for nummer, eintrag in enumerate(eintraege):
        if (isinstance(eintrag, dict) and eintrag.get("art") == UMZUG_NACHWEIS and eintrag.get("ergebnis") == "DECIDED"
                and isinstance(eintrag.get("daten"), dict) and eintrag["daten"].get("sha256") == summe):
            stelle = nummer
    if stelle is None:
        raise Verweigert("umzug_nicht_in_kette")
    if any(not isinstance(eintrag, dict) or eintrag.get("art") not in UMZUG_DANACH for eintrag in eintraege[stelle + 1:]):
        raise Verweigert("umzug_nicht_im_safe_state")


def umzug_einspielen(archiv, ziel):
    """U15b: Gegenstück zu `./firma sicherung umzug` (`sicherung.umzug_sichern`). Schreibt nur nach `<ziel>/laufzeit/detail/` und `<ziel>/laufzeit/laeufe/`.
    Fail-closed in dieser Reihenfolge, jede Weigerung vor dem ersten Schreiben: `umzug_archiv_fehlt`, `umzug_archiv_unlesbar`, `archiv_pfad_ungueltig`,
    `archiv_secret`, `umzug_archiv_unerwartet` (ein anderer Eintrag als Manifest und die beiden Ordner), `manifest_fehlt`, `umzug_manifest_ungueltig`,
    `umzug_pruefsummen_passen_nicht`, `umzug_pruefsumme_falsch`, `umzug_nicht_in_kette` (sha256 des Archivs nicht in `laufzeit/nachweis.jsonl` des Ziels),
    `umzug_nicht_im_safe_state` (U15c: hinter dem Nachweis steht ein anderer Eintrag als `sicherung.sichern`),
    `umzug_ziel_verknuepfung` (eine Verknüpfung auf dem Weg), `umzug_ziel_vorhanden` (eine Datei gibt es schon: nichts wird überschrieben).
    Die Dateien entstehen exklusiv (`xb`), Bytes wie im Archiv. Liefert {dateien, ordner}. Checked by: bootstrap/tests/test_sicherung_einspielen.py (U15b…)."""
    archiv, ziel = Path(archiv), Path(ziel)
    if not archiv.is_file():
        raise Verweigert("umzug_archiv_fehlt")
    summe = _sha256(archiv)
    with tempfile.TemporaryDirectory(prefix="firma-umzug-") as temp:
        ordner = Path(temp)
        try:
            with tarfile.open(archiv, "r:gz") as tar:
                mitglieder = tar.getmembers()
                for mitglied in mitglieder:
                    _umzug_mitglied(mitglied)
                tar.extractall(ordner, members=mitglieder, **({"filter": "data"} if hasattr(tarfile, "data_filter") else {}))
        except (tarfile.TarError, OSError, EOFError):
            raise Verweigert("umzug_archiv_unlesbar") from None
        manifest = _umzug_manifest(ordner)
        _umzug_in_kette(ziel / "laufzeit" / "nachweis.jsonl", summe)
        namen = sorted({*manifest["ordner"], *manifest["dateien"]})
        for name in namen:
            stelle = ziel
            for teil in PurePosixPath(name).parts:
                stelle = stelle / teil
                if stelle.is_symlink():
                    raise Verweigert("umzug_ziel_verknuepfung")
        if any((ziel / n).exists() for n in manifest["dateien"]) or any((ziel / n).exists() and not (ziel / n).is_dir() for n in manifest["ordner"]):
            raise Verweigert("umzug_ziel_vorhanden")
        for name in sorted(manifest["ordner"]):
            (ziel / name).mkdir(parents=True, exist_ok=True)
        for name in sorted(manifest["dateien"]):
            (ziel / name).parent.mkdir(parents=True, exist_ok=True)
            with open(ziel / name, "xb") as aus:
                aus.write((ordner / name).read_bytes())
    return {"dateien": len(manifest["dateien"]), "ordner": len(manifest["ordner"])}


# --- Start ----------------------------------------------------------------

def main(argumente=None):
    parser = argparse.ArgumentParser(description="Baut eine Firma in einem leeren Ordner.")
    parser.add_argument("ziel", nargs="?", type=Path, default=Path.home() / "Projekte" / "CoaseAI" / "firma")
    parser.add_argument("--git-name", required=True, help="wird lokal in jedem Repo der Firma gesetzt")
    parser.add_argument("--git-email", required=True, help="wird lokal in jedem Repo der Firma gesetzt")
    parser.add_argument("--geruest", help="Quelle des Gerüsts, Pfad oder URL; Standard: dieses Repo")
    parser.add_argument("--ref", help="Tag oder Branch des Gerüsts")
    parser.add_argument("--produkt", action="append", metavar="NAME=QUELLE", help="Produkt-Repo; Standard: coaseAI neben diesem Repo")
    parser.add_argument("--austausch-remote", help="privates Repo für `firma austausch`; später: `firma austausch verbinden`")
    parser.add_argument("--ohne-venv", action="store_true", help="dieser Interpreter statt .venv; er braucht PyYAML")
    parser.add_argument("--aus-sicherung", metavar="ARCHIV", help="Firma aus einem Archiv von `firma sichern` wiederherstellen")
    parser.add_argument("--umzug-archiv", metavar="ARCHIV", help="nur mit --aus-sicherung (U15b): Detaildaten und Läufe aus `firma sicherung umzug` dazu")
    args = parser.parse_args(argumente)
    ziel = args.ziel.expanduser().resolve()
    try:
        if args.umzug_archiv and not args.aus_sicherung:
            raise Verweigert("umzug_nur_mit_sicherung")
        if sys.version_info < (3, 11):
            raise Verweigert("python_zu_alt")
        if shutil.which("git") is None:
            raise Verweigert("git_fehlt")
        _identitaet_pruefen(args.git_name, args.git_email)
        if args.austausch_remote and (args.austausch_remote.startswith("-") or re.search(r"://[^/]*@", args.austausch_remote)):
            raise Verweigert("remote_ungueltig")
        _ziel_pruefen(ziel)
        gut = aus_sicherung(ziel, args) if args.aus_sicherung else neu(ziel, args)
    except Verweigert as fehler:
        print(f"REFUSED {fehler}", file=sys.stderr)
        if str(fehler).startswith("ziel_nicht_leer"):
            print("Dort liegt schon etwas. Ist es eine laufende Firma, lösche sie nicht: Ein neuer Stand kommt mit `./firma update` hinein.", file=sys.stderr)
        elif ziel.is_dir() and any(ziel.iterdir()):
            print("Der Zielordner ist unvollständig. Leere ihn, bevor du es noch einmal versuchst.", file=sys.stderr)
        return 2
    if not gut:
        print("REFUSED pruefung_rot: Die Firma ist erzeugt, die Prüfung nennt oben, was fehlt.", file=sys.stderr)
        return 1
    print(f"DECIDED Firma steht. Nächster Schritt: cd {ziel}, dann den Schritten 4 bis 6 der Anleitung „Firma gründen“ folgen (eigenes Shell-Fenster: ./firma pruefumgebung bauen, ./firma lauf stabs-agent; mit eigener Session: ./firma stab, dann /initialisierung). Es läuft noch kein Agent.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
