#!/usr/bin/env python3
"""Bootstrap aus dem Paket (S-272): legt in einem leeren Verzeichnis eine Firma an, ohne auf die laufende Firma zuzugreifen.

Aufruf: python3 paket/firma_gruenden.py ZIEL --git-name N --git-email E [--gesperrt PFAD_DER_LAUFENDEN_FIRMA ...] [--protokoll DATEI] [--ohne-venv]
Ohne --gesperrt wird nicht gesucht. Nach gelungener Gründung steht in ZIEL die Herkunftsmarke laufzeit/gruendung.json (quelle, version).
Nur Standardbibliothek. Startet nie einen Agenten. Exit 0 gut und 0 Treffer, 1 Bootstrap rot oder Treffer, 2 verweigert.

Ablauf: Das Paket (der Ordner über diesem Skript) wird ohne .git in einen Temp-Ordner kopiert und dort als Git-Repo mit lokaler Identität
eingecheckt; dazu entsteht ein leeres Beispielprodukt `beispiel` (Platzhalter für die Probe, S-320: nicht an die Pflichtprüfungen von coaseAI in
`produkt_pruefungen` gebunden; das Team A1 der Kopie arbeitet dort). Dann läuft bootstrap/spawn.py mit --geruest auf dieser
Kopie. Jeder Pfad, den dieses Skript liest oder schreibt, steht im Zugriffsprotokoll (paket/zugriffsprotokoll-und-messmethode.md).
Gemessen werden: zugriffe (Pfade im Protokoll und Spuren im Ziel unter einem gesperrten Pfad), dienste (neue Einträge in LaunchAgents/crontab und unter ~/.config/systemd/user, U9b),
globale_konfig (Pfade unter <gesperrt>/laufzeit oder <gesperrt>/.claude). Soll je Zahl: 0.
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

PAKET = Path(__file__).resolve().parent.parent
GROESSE_MAX = 2_000_000
PRODUKT = "beispiel"  # S-320: kein Name aus produkt_pruefungen (model/platforms.yaml)


def _produkt_binden(quelle):
    """S-320: In der Kopie arbeitet A1 im Beispielprodukt statt in coaseAI (nur Kopie im Temp-Ordner, das Gerüst der laufenden Firma bleibt unberührt)."""
    datei = Path(quelle) / "model" / "teams" / "A1.yaml"
    if datei.is_file():
        text = datei.read_text(encoding="utf-8")
        datei.write_text(text.replace("produkte: [coaseAI]", f"produkte: [{PRODUKT}]"), encoding="utf-8")


def _produkte_ausnehmen(quelle):
    """Die Produkte, die das Modell der liefernden Firma nennt, sind nicht im Paket. Die Kopie führt sie in nicht_mitgeliefert.json (Ordner model), damit
    `./firma pruefen` sie nicht als fehlende Produktordner meldet. Pflichtprüfungen und Fachreviews im Modell bleiben unverändert."""
    datei = Path(quelle) / "model" / "platforms.yaml"
    if not datei.is_file():
        return []
    namen = set(re.findall(r"^[ \t]*(?:- )?produkt:[ \t]*([A-Za-z0-9._-]+)[ \t]*(?:#.*)?$", datei.read_text(encoding="utf-8"), re.M))
    namen = sorted(namen - {PRODUKT})
    (datei.parent / "nicht_mitgeliefert.json").write_text(json.dumps({"produkte": namen}) + "\n", encoding="utf-8")
    return namen


def _version(paket):
    """Version aus model/organisation.yaml; leer, wenn keine lesbar ist. Selbst gelesen (S-1482): internes Dokument ist nicht öffentlich."""
    try:
        text = (Path(paket) / "model" / "organisation.yaml").read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return ""
    treffer = re.search(r'^version:[ \t]*"?([0-9]+\.[0-9]+\.[0-9]+(?:-[0-9A-Za-z.]+)?)"?[ \t]*(?:#.*)?$', text, re.M)
    return treffer[1] if treffer else ""


def _herkunft_schreiben(ziel, version, protokoll):
    datei = Path(ziel) / "laufzeit" / "gruendung.json"
    protokoll.add("schreiben", datei)
    datei.parent.mkdir(parents=True, exist_ok=True)
    datei.write_text(json.dumps({"quelle": "paket", "version": version}) + "\n", encoding="utf-8")


# S-1580: Der Auftakt der Stab-Sitzung liest zwei Briefe der Grundstruktur. Eine neue Firma hat noch keine; die Texte erteilen kein Recht.
BRIEFE_ORDNER = ("postfach", "von-grundstruktur")
BRIEFE = {
    "vereinbarungen-arbeitsweise.md": "# Vereinbarungen zur Arbeitsweise\n\nNoch keine Vereinbarungen, kein stehender Auftrag, kein Dauerwort.\n",
    "architekt-logbuch.md": "# Logbuch des Architekten\n\nNoch keine Einträge.\n",
}


def _briefe_anlegen(ziel, protokoll):
    """Legt die Dateien aus BRIEFE an. Eine vorhandene Datei, auch ein Verweis, bleibt unverändert."""
    ordner = Path(ziel).joinpath(*BRIEFE_ORDNER)
    ordner.mkdir(parents=True, exist_ok=True)
    for name, text in BRIEFE.items():
        try:
            with open(ordner / name, "x", encoding="utf-8") as datei:
                protokoll.add("schreiben", ordner / name)
                datei.write(text)
        except FileExistsError:
            continue


class Verweigert(Exception):
    pass


class Protokoll:
    """Zugriffsprotokoll: ein Pfad je Eintrag, mit Art (lesen, schreiben, ausfuehren)."""

    def __init__(self):
        self.eintraege = []

    def add(self, art, pfad):
        self.eintraege.append({"art": art, "pfad": os.path.abspath(str(pfad))})

    def speichern(self, datei):
        Path(datei).write_text("".join(json.dumps(e, ensure_ascii=False) + "\n" for e in self.eintraege), encoding="utf-8")


def _unter(pfad, wurzel):
    pfad, wurzel = os.path.abspath(str(pfad)), os.path.abspath(str(wurzel))
    return pfad == wurzel or pfad.startswith(wurzel.rstrip(os.sep) + os.sep)


def zaehlen_protokoll(eintraege, gesperrt):
    """Zahl der Protokolleinträge unter einem gesperrten Pfad."""
    return sum(1 for e in eintraege if any(_unter(e["pfad"], g) for g in gesperrt))


def zaehlen_globale_konfig(eintraege, gesperrt):
    return sum(1 for e in eintraege for g in gesperrt if _unter(e["pfad"], Path(g) / "laufzeit") or _unter(e["pfad"], Path(g) / ".claude"))


def zaehlen_spuren(ziel, gesperrt):
    """Textdateien im Ziel (ohne .git, .venv), die den gesperrten Pfad nennen: so ein Pfad zeigt, dass etwas aus der laufenden Firma übernommen wurde."""
    treffer = 0
    if not gesperrt:
        return treffer
    for wurzel, ordner, dateien in os.walk(ziel):
        ordner[:] = [o for o in ordner if o not in (".git", ".venv")]
        for name in dateien:
            pfad = Path(wurzel) / name
            try:
                if pfad.is_symlink() or pfad.stat().st_size > GROESSE_MAX:
                    continue
                text = pfad.read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError):
                continue
            if any(f in text for g in gesperrt for f in schreibweisen(g)):
                treffer += 1
    return treffer


def schreibweisen(pfad):
    """Absolute Form und Tilde-Form eines Pfads unter dem Home-Ordner (sonst nur die absolute Form)."""
    formen = [str(pfad)]
    try:
        rel = Path(pfad).relative_to(Path.home())
    except ValueError:
        return formen
    formen.append("~/" + rel.as_posix() if rel.parts else "~")
    return formen


def dienste_stand(home=None):
    """Menge der Dienste und Jobs: Dateien in ~/Library/LaunchAgents, Einträge unter ~/.config/systemd/user (U9b, Umzug WSL: Dateien und symbolische
    Verweise, auch in Unterordnern wie default.target.wants, als `systemd:<Pfad>`) und Zeilen von crontab -l. Ein Lesefehler geht durch."""
    def werfen(fehler):
        raise fehler

    stand = set()
    agenten = Path(home or Path.home()) / "Library" / "LaunchAgents"
    if agenten.is_dir():
        stand |= {f"launchd:{p.name}" for p in agenten.iterdir()}
    units = Path(home or Path.home()) / ".config" / "systemd" / "user"
    if units.is_dir():
        for wurzel, ordner, dateien in os.walk(units, followlinks=False, onerror=werfen):
            basis = Path(wurzel)
            namen = list(dateien) + [o for o in ordner if (basis / o).is_symlink()]
            stand |= {f"systemd:{(basis / n).relative_to(units).as_posix()}" for n in namen}
    try:
        fertig = subprocess.run(["crontab", "-l"], capture_output=True, text=True, stdin=subprocess.DEVNULL)
        if fertig.returncode == 0:
            stand |= {f"cron:{z}" for z in fertig.stdout.splitlines() if z.strip() and not z.startswith("#")}
    except OSError:
        pass
    return stand


_AUDIT_QUELLE = '''import json, os, sys
_G = [os.path.abspath(g) for g in json.loads(os.environ.get("FG_GESPERRT", "[]"))]
_LOG = os.environ.get("FG_AUDITLOG")
_EREIGNISSE = {"open", "os.listdir", "os.scandir", "os.chdir", "os.mkdir", "os.rename", "os.remove", "os.rmdir", "shutil.copyfile", "shutil.copytree"}


def _unter(p):
    p = os.path.abspath(p)
    return any(p == g or p.startswith(g.rstrip(os.sep) + os.sep) for g in _G)


def _hook(ereignis, args):
    try:
        kandidaten = []
        if ereignis in _EREIGNISSE:
            kandidaten = [a for a in args[:2] if isinstance(a, (str, bytes, os.PathLike))]
        elif ereignis == "subprocess.Popen":
            kandidaten = [str(a) for a in (list(args[1]) if len(args) > 1 else [])] + [str(args[0])]
        for k in kandidaten:
            k = os.fsdecode(k)
            if _LOG and _unter(k):
                fd = os.open(_LOG, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
                os.write(fd, (json.dumps({"ereignis": ereignis, "pfad": k}) + "\\n").encode("utf-8"))
                os.close(fd)
    except Exception:
        pass


if _G and _LOG:
    sys.addaudithook(_hook)
'''


def lauf_mit_audit(befehl, gesperrt, tmp, umgebung=None):
    """Startet einen Kindprozess (und seine Python-Kinder) mit Audit-Hook über sitecustomize; Rückgabe (exitcode, Zahl der Zugriffe auf gesperrte Pfade).
    Erfasst open, listdir, scandir, chdir und Prozessstarts mit gesperrtem Pfad im Python des Kindes; Nicht-Python-Kinder (git) bleiben außen vor, nur ihr Start wird gezählt."""
    tmp = Path(tmp)
    hook = tmp / "audit-hook"
    hook.mkdir(exist_ok=True)
    (hook / "sitecustomize.py").write_text(_AUDIT_QUELLE, encoding="utf-8")
    log = tmp / "audit.log"
    if log.exists():
        log.unlink()
    env = dict(os.environ if umgebung is None else umgebung)
    env["PYTHONPATH"] = os.pathsep.join([str(hook)] + ([env["PYTHONPATH"]] if env.get("PYTHONPATH") else []))
    env["FG_GESPERRT"] = json.dumps([os.path.abspath(g) for g in gesperrt])
    env["FG_AUDITLOG"] = str(log)
    code = subprocess.run([str(t) for t in befehl], stdin=subprocess.DEVNULL, env=env).returncode
    treffer = len(log.read_text(encoding="utf-8").splitlines()) if log.exists() else 0
    return code, treffer


def _git(*args, env=None):
    fertig = subprocess.run(["git", *map(str, args)], capture_output=True, text=True, stdin=subprocess.DEVNULL, env=env)
    if fertig.returncode != 0:
        print(fertig.stdout + fertig.stderr, file=sys.stderr)
        raise Verweigert("git_fehlgeschlagen")


def _repo_anlegen(ordner, name, email, protokoll):
    protokoll.add("schreiben", ordner)
    _git("-C", ordner, "init", "--quiet", "-b", "main")
    _git("-C", ordner, "config", "--local", "user.name", name)
    _git("-C", ordner, "config", "--local", "user.email", email)
    _git("-C", ordner, "add", "-A")
    _git("-C", ordner, "commit", "--quiet", "-m", "Stand aus dem Paket")


def _kopieren(paket, ziel, protokoll):
    protokoll.add("lesen", paket)
    shutil.copytree(paket, ziel, ignore=shutil.ignore_patterns(".git", ".venv", "__pycache__"), symlinks=False)


def gruenden(ziel, name, email, gesperrt, paket=PAKET, ohne_venv=False):
    """Gibt (exitcode, zahlen) zurück; zahlen = {zugriffe, dienste, globale_konfig, protokoll}."""
    ziel = Path(ziel).expanduser().absolute()
    gesperrt = [os.path.abspath(g) for g in gesperrt]
    if any(_unter(ziel, g) or _unter(paket, g) for g in gesperrt):
        raise Verweigert("ziel_oder_paket_in_gesperrtem_pfad")
    if ziel.exists() and (not ziel.is_dir() or any(ziel.iterdir())):
        raise Verweigert("ziel_nicht_leer")
    version = _version(paket)
    if not version:
        raise Verweigert("version_fehlt")
    protokoll = Protokoll()
    vorher = dienste_stand()
    with tempfile.TemporaryDirectory() as tmp:
        quelle, produkt = Path(tmp) / "geruest", Path(tmp) / PRODUKT
        _kopieren(paket, quelle, protokoll)
        _produkt_binden(quelle)
        _produkte_ausnehmen(quelle)
        _repo_anlegen(quelle, name, email, protokoll)
        produkt.mkdir()
        (produkt / "README.md").write_text("# Beispielprodukt für die Probe\n", encoding="utf-8")
        _repo_anlegen(produkt, name, email, protokoll)
        ziel.mkdir(parents=True, exist_ok=True)
        protokoll.add("schreiben", ziel)
        spawn = quelle / "bootstrap" / "spawn.py"
        befehl = [sys.executable, spawn, str(ziel), "--git-name", name, "--git-email", email, "--geruest", str(quelle), "--produkt", f"{PRODUKT}={produkt}"]
        if ohne_venv:
            befehl.append("--ohne-venv")
        protokoll.add("ausfuehren", spawn)
        umgebung = {k: v for k, v in os.environ.items() if not k.startswith(("COASE_", "CLAUDE_CODE_")) and k != "CLAUDECODE"}
        code, kind_zugriffe = lauf_mit_audit(befehl, gesperrt, tmp, umgebung)
    if code == 0:
        _herkunft_schreiben(ziel, version, protokoll)
        _briefe_anlegen(ziel, protokoll)
    zahlen = {
        "zugriffe": zaehlen_protokoll(protokoll.eintraege, gesperrt) + zaehlen_spuren(ziel, gesperrt) + kind_zugriffe,
        "kind_zugriffe": kind_zugriffe,
        "dienste": len(dienste_stand() - vorher),
        "globale_konfig": zaehlen_globale_konfig(protokoll.eintraege, gesperrt),
        "protokoll": protokoll.eintraege,
    }
    return (0 if code == 0 and not any(zahlen[k] for k in ("zugriffe", "dienste", "globale_konfig")) else 1), zahlen


def main(argv=None):
    p = argparse.ArgumentParser(description="Legt aus dem Paket eine Firma in einem leeren Verzeichnis an.")
    p.add_argument("ziel", type=Path)
    p.add_argument("--git-name", required=True)
    p.add_argument("--git-email", required=True)
    p.add_argument("--gesperrt", action="append", default=[], help="Pfad einer laufenden Firma, die nie berührt werden darf (freiwillig, mehrfach möglich)")
    p.add_argument("--protokoll", type=Path, help="Zugriffsprotokoll als JSON-Zeilen schreiben")
    p.add_argument("--ohne-venv", action="store_true")
    args = p.parse_args(argv)
    try:
        code, zahlen = gruenden(args.ziel, args.git_name, args.git_email, args.gesperrt, ohne_venv=args.ohne_venv)
    except Verweigert as e:
        print(f"REFUSED {e}", file=sys.stderr)
        return 2
    if args.protokoll:
        pr = Protokoll()
        pr.eintraege = zahlen["protokoll"]
        pr.speichern(args.protokoll)
    print(f"zugriffe: {zahlen['zugriffe']}\ndienste: {zahlen['dienste']}\nglobale_konfig: {zahlen['globale_konfig']}")
    print("DECIDED Firma steht" if code == 0 else "REFUSED Bootstrap rot oder Treffer > 0")
    return code


if __name__ == "__main__":
    sys.exit(main())
