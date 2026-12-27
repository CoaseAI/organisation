#!/usr/bin/env python3
"""Suitenwerkzeug des Architekten (Patch 0.16.7, W1). Aufruf: <python> operator/werkzeuge/suiten_pruefen.py <ref> [--basis <ref>] [--suite <id>]…

Exportiert `<ref>` per `git archive` in ein frisches Temp mit eigenem git (init, ein Commit), liest die Suiten aus dessen `model/platforms.yaml`
(Prüfungen SUITEN: org-modell, org-plattform, org-bootstrap) und startet jede mit leerer Umgebung (wie `env -i`: nur PATH, HOME, TMPDIR, LANG) und
abgeschalteter Git-Autowartung (`GIT_CONFIG_COUNT`: maintenance.auto=false, gc.auto=0), mit dem Zeitlimit aus `zeitlimit_s`. `python3` im Befehl ist der
Interpreter, der dieses Skript ausführt (`sys.executable`, nicht aufgelöst, damit ein venv mit PyYAML bleibt), oder `--python`.

Je Suite: Summenzeile (`Ran N tests in …` und `OK`/`FAILED (…)`) und die Namen der roten Tests aus den Kopfzeilen `FAIL:`/`ERROR:` (mit Untertest).
Fail-closed: Zeitlimit, fehlende Summe oder Exit ungleich 0 ohne Namen ergeben einen roten Pseudotest `<suite>:zeitlimit`, `<suite>:ohne_summe` oder
`<suite>:exit_<n>`; ebenso ein Export oder Suitenbefehl, der nicht geht (`<suite>:nicht_gestartet`), und eine Suite ohne Tests (`Ran 0 tests`:
`<suite>:keine_tests`). Übersprungene Tests (`OK (skipped=n)`) ergeben den roten Pseudotest `<suite>:uebersprungen=<n>`: Ein Skip ist nur mit Eintrag in
bekannt_rot.txt (mit Grund) grün, nie stillschweigend; ein Eintrag `<suite>:uebersprungen=<m>` deckt höchstens m Skips, ein weiterer Skip ist rot.

Abgleich: ohne `--basis` mit `bekannt_rot.txt` neben diesem Skript (oder `--bekannt <datei>`). Jede Zeile: `<Testname> | <Grund> | <JJJJ-MM-TT>`, `#` beginnt
einen Kommentar. Ein Eintrag deckt den Test mit genau diesem Namen; ohne Untertest-Teil deckt er auch alle Untertests dieses Tests. Mit `--basis` wird
stattdessen gegen die roten Tests des Laufs auf der Basis abgeglichen, aber nur echte Tests: Pseudotests (`<suite>:…`) der Basis decken nichts, sie deckt
auch dann nur bekannt_rot.txt (sonst wäre eine Suite, die auf beiden Ständen nicht läuft, grün). Mit `--basis` ist rot außerdem: ein Fehler der Basis
(`basis:<fehler>`, etwa ein ungültiger Ref) und weniger Tests als auf der Basis (`<suite>:weniger_tests`).
Urteil `gruen`, wenn kein roter Test neu ist, sonst `rot` mit der Liste der neuen.
Ausgabe: kurzer Text, als letzte Zeile JSON. Exit 0 bei gruen, 1 bei rot, 2 bei falschem Aufruf. Kein Netz, kein Push, schreibt nur im eigenen Temp.
Checked by: plattformen/tests/test_werkzeuge.py (SuitenPruefen, Parser)."""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
from pathlib import Path

WURZEL = Path(__file__).resolve().parents[2]
BEKANNT = Path(__file__).resolve().parent / "bekannt_rot.txt"
SUITEN = ("org-modell", "org-plattform", "org-bootstrap")
GIT_OHNE_WARTUNG = (("maintenance.auto", "false"), ("gc.auto", "0"))
GIT_ICH = ("-c", "user.name=Suitenwerkzeug", "-c", "user.email=suiten@example.invalid", "-c", "commit.gpgsign=false")
_RAN = re.compile(r"Ran (\d+) tests? in ")
_KOPF = re.compile(r"(FAIL|ERROR): (.+)")
_ID = re.compile(r"(\S+) \(([^()\s]+)\)(.*)")
_TRENNER = re.compile(r"={20,}")
_SKIPS = re.compile(r"skipped=(\d+)")
_SKIP_NAME = re.compile(r"(.+):uebersprungen=(\d+)")
SUITEN_LESEN = """import json, sys, yaml
daten = yaml.safe_load(open(sys.argv[1], encoding="utf-8"))
print(json.dumps([p for p in daten.get("pruefungen") or [] if isinstance(p, dict)]))
"""


# --- Parser -----------------------------------------------------------------------------------------------------------------------------

def testname(kopf):
    """Name eines roten Tests aus dem Rest einer Kopfzeile von unittest (nach `FAIL: `/`ERROR: `). Python 3.11+: `test_x (modul.Klasse.test_x) (a=1)`
    wird `modul.Klasse.test_x (a=1)`; `setUpClass (modul.Klasse)` wird `modul.Klasse.setUpClass`; ältere Form `test_x (modul.Klasse)` wird
    `modul.Klasse.test_x`. Sonst der Rest wie er ist."""
    kopf = kopf.strip()
    treffer = _ID.fullmatch(kopf)
    if not treffer:
        return kopf
    methode, kennung, rest = treffer.groups()
    name = kennung if kennung.endswith("." + methode) else f"{kennung}.{methode}"
    return f"{name} {rest.strip()}".strip()


def ausgabe_lesen(text):
    """{summe, tests, ende, rot} aus der vollen Ausgabe von `python -m unittest`. `summe` ist die letzte Zeile `Ran …` mit ihrem Ende (`OK …`/`FAILED …`),
    leer ohne Summe. Namen nur aus Kopfzeilen direkt unter einer Trennlinie aus `=`, damit Protokollzeilen mit `ERROR:` nicht zählen."""
    zeilen = [z.rstrip("\r\n") for z in text.splitlines()]
    rot, ran, ende = [], None, ""
    for i, zeile in enumerate(zeilen):
        kopf = _KOPF.fullmatch(zeile.rstrip())
        if kopf and i > 0 and _TRENNER.fullmatch(zeilen[i - 1].strip()):
            name = testname(kopf.group(2))
            if name not in rot:
                rot.append(name)
        treffer = _RAN.match(zeile)
        if treffer:
            ran, ende = (int(treffer.group(1)), zeile.strip()), ""
        elif ran is not None and not ende and zeile.startswith(("OK", "FAILED", "NO TESTS RAN")):
            ende = zeile.strip()
    if ran is None or not ende:
        return {"summe": "", "tests": None, "ende": "", "rot": rot}
    return {"summe": f"{ran[1]} · {ende}", "tests": ran[0], "ende": ende, "rot": rot}


def bekannt_lesen(text):
    """Einträge aus bekannt_rot.txt: [{name, grund, datum}]. Eine Zeile ohne drei Teile oder ohne Datum der Form JJJJ-MM-TT ist ein Fehler (ValueError
    mit Zeilennummer): Ein unlesbarer Eintrag darf keinen roten Test verdecken."""
    eintraege = []
    for nummer, zeile in enumerate(text.splitlines(), 1):
        zeile = zeile.strip()
        if not zeile or zeile.startswith("#"):
            continue
        teile = [t.strip() for t in zeile.split(" | ")]
        if len(teile) != 3 or not all(teile) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", teile[2]):
            raise ValueError(f"bekannt_rot: Zeile {nummer} nicht in der Form <Testname> | <Grund> | <JJJJ-MM-TT>")
        eintraege.append({"name": teile[0], "grund": teile[1], "datum": teile[2]})
    return eintraege


def pseudo(name):
    """Ist `name` ein Pseudotest des Werkzeugs (`<suite>:<art>`, `basis:<fehler>`), kein echter Test?"""
    return name.split(":", 1)[0] in (*SUITEN, "basis") and ":" in name


def gedeckt(name, namen):
    """Deckt eine der Angaben in `namen` den roten Test `name`? Genau gleich, oder die Angabe ist der Test ohne Untertest-Teil. `<suite>:uebersprungen=<n>`
    deckt ein Eintrag `<suite>:uebersprungen=<m>` mit m ≥ n."""
    skip = _SKIP_NAME.fullmatch(name)
    if skip:
        return any((t := _SKIP_NAME.fullmatch(e)) and t.group(1) == skip.group(1) and int(t.group(2)) >= int(skip.group(2)) for e in namen)
    return name in namen or name.split(" ", 1)[0] in namen


def neue(rot, bekannt_namen):
    return [n for n in rot if not gedeckt(n, bekannt_namen)]


# --- Lauf -------------------------------------------------------------------------------------------------------------------------------

def _git(*teile, cwd=None, eingabe=None, stdout=subprocess.PIPE):
    umgebung = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    umgebung.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull, GIT_TERMINAL_PROMPT="0")
    return subprocess.run(["git", *teile], cwd=cwd, input=eingabe, stdout=stdout, stderr=subprocess.PIPE, env=umgebung, check=True)


def exportieren(repo, ref, ziel):
    """`git archive <ref>` nach `ziel`, dort ein eigenes git mit einem Commit. Liefert den vollen Commit von `ref`."""
    commit = _git("-C", str(repo), "rev-parse", "--verify", "--end-of-options", f"{ref}^{{commit}}").stdout.decode().strip()
    ziel.mkdir(parents=True)
    archiv = ziel.parent / f"{ziel.name}.tar"
    with open(archiv, "wb") as aus:
        _git("-C", str(repo), "archive", "--format=tar", commit, stdout=aus)
    with tarfile.open(archiv) as tar:
        try:
            tar.extractall(ziel, filter="data")
        except TypeError:  # Python ohne Filter (vor 3.11.4): das Archiv kommt aus dem eigenen Repo
            tar.extractall(ziel)
    archiv.unlink()
    _git("init", "--quiet", "-b", "main", cwd=ziel)
    _git("add", "-A", cwd=ziel)
    _git(*GIT_ICH, "commit", "--quiet", "--allow-empty", "-m", f"Export {commit[:12]}", cwd=ziel)
    return commit


def umgebung(python, temp):
    """Leere Umgebung wie `env -i`, dazu die Git-Autowartung aus. PATH: der Ordner des Interpreters (ein venv bleibt), dann /usr/bin und /bin."""
    (temp / "home").mkdir(exist_ok=True)
    (temp / "tmp").mkdir(exist_ok=True)
    env = {"PATH": os.pathsep.join((str(Path(python).parent), "/usr/bin", "/bin")), "HOME": str(temp / "home"), "TMPDIR": str(temp / "tmp"),
           "LANG": "de_DE.UTF-8", "GIT_CONFIG_COUNT": str(len(GIT_OHNE_WARTUNG))}
    for nummer, (schluessel, wert) in enumerate(GIT_OHNE_WARTUNG):
        env[f"GIT_CONFIG_KEY_{nummer}"], env[f"GIT_CONFIG_VALUE_{nummer}"] = schluessel, wert
    return env


def suiten_lesen(baum, python, env, auswahl):
    fertig = subprocess.run([python, "-c", SUITEN_LESEN, str(baum / "model" / "platforms.yaml")], capture_output=True, text=True, env=env, cwd=baum,
                            stdin=subprocess.DEVNULL, timeout=120)
    if fertig.returncode != 0:
        raise RuntimeError("platforms_yaml_unlesbar")
    alle = {p.get("id"): p for p in json.loads(fertig.stdout)}
    suiten = []
    for kennung in auswahl:
        p = alle.get(kennung)
        befehl = p.get("befehl") if p else None
        if not isinstance(befehl, list) or not befehl or befehl[0] != "python3":
            suiten.append({"id": kennung, "befehl": None, "zeitlimit_s": 0})
            continue
        suiten.append({"id": kennung, "befehl": [python, *[str(t) for t in befehl[1:]]], "zeitlimit_s": int(p.get("zeitlimit_s") or 600)})
    return suiten


def suite_starten(suite, baum, env, protokolle):
    """Startet eine Suite, die Ausgabe in eine Datei. Liefert (Prozess, Datei, Start) oder None."""
    if not suite["befehl"]:
        return None
    datei = protokolle / f"{suite['id']}.log"
    aus = open(datei, "wb")
    prozess = subprocess.Popen(suite["befehl"], cwd=baum, env=env, stdin=subprocess.DEVNULL, stdout=aus, stderr=subprocess.STDOUT, start_new_session=True)
    aus.close()
    return prozess, datei, time.monotonic(), time.time()


def suite_auswerten(suite, gestartet):
    if gestartet is None:
        return {"suite": suite["id"], "summe": "", "exit": None, "dauer_s": 0, "rot": [f"{suite['id']}:nicht_gestartet"]}
    prozess, datei, start, start_uhr = gestartet
    try:
        code = prozess.wait(timeout=max(1.0, suite["zeitlimit_s"] - (time.monotonic() - start)))
        zeitlimit = False
    except subprocess.TimeoutExpired:
        try:
            os.killpg(prozess.pid, 9)
        except OSError:
            prozess.kill()
        code, zeitlimit = prozess.wait(), True
    # Dauer bis zur letzten Ausgabe (Zeit der Protokolldatei): Mit --parallel wird erst später ausgewertet, die Uhr beim Auswerten wäre zu spät.
    try:
        dauer = os.path.getmtime(datei) - start_uhr if not zeitlimit else time.monotonic() - start
    except OSError:
        dauer = time.monotonic() - start
    befund = ausgabe_lesen(datei.read_text(encoding="utf-8", errors="replace"))
    rot = list(befund["rot"])
    if zeitlimit:
        rot.append(f"{suite['id']}:zeitlimit")
    elif not befund["summe"]:
        rot.append(f"{suite['id']}:ohne_summe")
    elif code != 0 and not rot:
        rot.append(f"{suite['id']}:exit_{code}")
    if befund["summe"] and befund["tests"] == 0:
        rot.append(f"{suite['id']}:keine_tests")
    skips = _SKIPS.search(befund["ende"])
    if skips and int(skips.group(1)) > 0:
        rot.append(f"{suite['id']}:uebersprungen={int(skips.group(1))}")
    return {"suite": suite["id"], "summe": befund["summe"], "tests": befund["tests"], "exit": code, "dauer_s": round(max(0.0, dauer), 1), "rot": rot}


def stand_pruefen(repo, ref, python, auswahl, temp, parallel=False):
    """Export und Suiten für einen Stand. Liefert {ref, commit, suiten: [...]}."""
    baum = temp / "baum"
    try:
        commit = exportieren(repo, ref, baum)
    except (subprocess.CalledProcessError, OSError, tarfile.TarError):
        return {"ref": ref, "commit": "", "suiten": [{"suite": s, "summe": "", "exit": None, "dauer_s": 0, "rot": [f"{s}:nicht_gestartet"]} for s in auswahl],
                "fehler": "export_fehlgeschlagen"}
    env = umgebung(python, temp)
    try:
        suiten = suiten_lesen(baum, python, env, auswahl)
    except (RuntimeError, ValueError, OSError, subprocess.TimeoutExpired):
        return {"ref": ref, "commit": commit, "suiten": [{"suite": s, "summe": "", "exit": None, "dauer_s": 0, "rot": [f"{s}:nicht_gestartet"]} for s in auswahl],
                "fehler": "platforms_yaml_unlesbar"}
    protokolle = temp / "protokolle"
    protokolle.mkdir()
    ergebnisse = []
    if parallel:
        gestartet = [(s, suite_starten(s, baum, env, protokolle)) for s in suiten]
        ergebnisse = [suite_auswerten(s, g) for s, g in gestartet]
    else:
        for s in suiten:
            ergebnisse.append(suite_auswerten(s, suite_starten(s, baum, env, protokolle)))
    return {"ref": ref, "commit": commit, "suiten": ergebnisse}


def urteil(stand, vergleich_namen, bekannt_namen=None):
    """Neue rote Tests je Suite. Echte Tests deckt `vergleich_namen` (bekannt_rot.txt oder die roten Tests der Basis), Pseudotests nur `bekannt_namen`
    (bekannt_rot.txt; ohne Angabe dieselbe Menge wie `vergleich_namen`)."""
    bekannt_namen = vergleich_namen if bekannt_namen is None else bekannt_namen
    for s in stand["suiten"]:
        s["neu"] = [n for n in s["rot"] if not gedeckt(n, bekannt_namen if pseudo(n) else vergleich_namen)]
    neu = [n for s in stand["suiten"] for n in s["neu"]]
    return ("gruen" if not neu else "rot"), neu


def basis_abgleich(stand, vorher):
    """Mit --basis: rote Pseudotests des Ref für einen Fehler der Basis und für weniger Tests als auf der Basis. Ändert `stand` und liefert die Namen."""
    neu = []
    if vorher.get("fehler"):
        neu.append(f"basis:{vorher['fehler']}")
    zahlen = {s["suite"]: s.get("tests") for s in vorher["suiten"]}
    for s in stand["suiten"]:
        basis = zahlen.get(s["suite"])
        if isinstance(basis, int) and isinstance(s.get("tests"), int) and s["tests"] < basis:
            s["rot"].append(f"{s['suite']}:weniger_tests")
    return neu


def text(ergebnis):
    abgleich = ergebnis["abgleich"]
    gegen = (f"Basis {abgleich['ref']} ({abgleich['commit'][:12] or '?'}, {len(abgleich['rot'])} rot"
             + (f", Fehler {abgleich['fehler']}" if abgleich.get("fehler") else "") + f"; Pseudotests nur über bekannt_rot.txt, {abgleich['eintraege']} Einträge)"
             if abgleich["art"] == "basis"
             else f"bekannt_rot.txt ({abgleich['eintraege']} Einträge)")
    zeilen = [f"Suiten auf {ergebnis['ref']} ({ergebnis['commit'][:12] or '?'}), Abgleich mit {gegen}"]
    zeilen += [f"  neu: {n}" for n in ergebnis["neu"] if n.startswith("basis:")]
    for s in ergebnis["suiten"]:
        zeilen.append(f"  {s['suite']}: {s['summe'] or 'ohne Summe'} (Exit {s['exit']}, {s['dauer_s']} s), rot {len(s['rot'])}, neu {len(s['neu'])}")
        zeilen += [f"    neu: {n}" for n in s["neu"]]
        zeilen += [f"    bekannt: {n}" for n in s["rot"] if n not in s["neu"]]
    zeilen.append(f"Urteil: {ergebnis['urteil']}" + (f" ({len(ergebnis['neu'])} neu)" if ergebnis["neu"] else ""))
    return "\n".join(zeilen)


def pruefen(repo, ref, basis="", python=None, auswahl=SUITEN, bekannt=BEKANNT, parallel=False, behalten=False):
    python = python or sys.executable
    temp = Path(tempfile.mkdtemp(prefix="suiten-")).resolve()
    try:
        (temp / "ref").mkdir()
        eintraege = bekannt_lesen(Path(bekannt).read_text(encoding="utf-8")) if Path(bekannt).exists() else []
        bekannt_namen = {e["name"] for e in eintraege}
        stand = stand_pruefen(repo, ref, python, auswahl, temp / "ref", parallel)
        basis_neu = []
        if basis:
            (temp / "basis").mkdir()
            vorher = stand_pruefen(repo, basis, python, auswahl, temp / "basis", parallel)
            vergleich = {n for s in vorher["suiten"] for n in s["rot"] if not pseudo(n)}
            basis_neu = basis_abgleich(stand, vorher)
            abgleich = {"art": "basis", "ref": basis, "commit": vorher["commit"], "rot": sorted(vergleich), "eintraege": len(eintraege),
                        **({"fehler": vorher["fehler"]} if vorher.get("fehler") else {})}
        else:
            vergleich = bekannt_namen
            abgleich = {"art": "bekannt_rot", "eintraege": len(eintraege)}
        ergebnis_urteil, neu = urteil(stand, vergleich, bekannt_namen)
        if basis_neu:
            ergebnis_urteil, neu = "rot", [*basis_neu, *neu]
        return {"ref": ref, "commit": stand["commit"], "suiten": stand["suiten"], "abgleich": abgleich, "urteil": ergebnis_urteil, "neu": neu,
                **({"fehler": stand["fehler"]} if stand.get("fehler") else {}), **({"temp": str(temp)} if behalten else {})}
    finally:
        if not behalten:
            shutil.rmtree(temp, ignore_errors=True)


def main(argumente=None):
    p = argparse.ArgumentParser(prog="suiten_pruefen", description="Die drei Suiten des Gerüsts auf einem Stand, abgeglichen mit bekannt_rot.txt oder einer Basis")
    p.add_argument("ref")
    p.add_argument("--basis", default="", help="Abgleich mit dem Lauf auf diesem Stand statt mit bekannt_rot.txt")
    p.add_argument("--suite", action="append", choices=SUITEN, help="nur diese Suite, mehrfach; ohne alle drei")
    p.add_argument("--python", default="", help="Interpreter für die Suiten (mit PyYAML), Standard: der Interpreter dieses Skripts")
    p.add_argument("--bekannt", default=str(BEKANNT), help="Liste der bekannt roten Tests, Standard: bekannt_rot.txt neben diesem Skript")
    p.add_argument("--repo", default=str(WURZEL), help="Repo, aus dem exportiert wird, Standard: das Repo dieses Skripts")
    p.add_argument("--parallel", action="store_true", help="die Suiten gleichzeitig starten")
    p.add_argument("--behalten", action="store_true", help="das Temp mit Export und Protokollen nicht löschen")
    a = p.parse_args(argumente)
    if a.ref.startswith("-") or a.basis.startswith("-"):
        print("REFUSED ref_ungueltig")
        return 2
    try:
        ergebnis = pruefen(Path(a.repo), a.ref, a.basis, a.python or None, tuple(a.suite or SUITEN), a.bekannt, a.parallel, a.behalten)
    except ValueError as fehler:
        print(f"REFUSED bekannt_rot_unlesbar: {fehler}")
        return 2
    print(text(ergebnis))
    print(json.dumps(ergebnis, ensure_ascii=False, sort_keys=True))
    return 0 if ergebnis["urteil"] == "gruen" else 1


if __name__ == "__main__":
    sys.exit(main())
