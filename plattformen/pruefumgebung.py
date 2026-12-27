"""Prüfumgebung (Eintrag 039, Nachtrag 2026-11-04): eine venv mit den gepinnten Werkzeugen aus `model/pruefumgebung.txt`.

Richtung Gruender 2026-11-04: „Ja, so bauen, Netzzugriff auf PyPI ist ok.“ Gebaut wird nur von einem Menschen im eigenen Terminal, außerhalb der Sandbox,
mit `pip install --require-hashes --no-deps --only-binary=:all:`. Es läuft also kein Installationsskript, und jedes Paket muss seine Prüfsumme treffen.
Im Prüflauf ist die Umgebung nur lesbar und ohne Netz. Sie liegt in `laufzeit/pruefumgebung/`, gehört nicht in die Sicherung und wird nach dem Umzug neu gebaut.
Eintrag 042: Neben `pruefumgebung` (das `python3` des Systems) gibt es Umgebungen für eine feste Python-Version, `pruefumgebung-3.12` mit Sperrdatei
`model/pruefumgebung-3.12.txt` in `laufzeit/pruefumgebung-3.12/`, gebaut mit `python3.12`. So läuft die Produkt-CI mit der Version der CI des Produkts.
"""
import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile

import kern

PFAD = "/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin"  # Wie im Prüflauf: fest, nicht aus der Umgebung.
MARKE = "coase-pruefumgebung.json"
ZEITLIMIT_S = 900
STANDARD = "pruefumgebung"
NAME = re.compile(r"pruefumgebung(-3\.[0-9]{1,2})?")
ZEILE = re.compile(r"(?P<name>[a-z0-9][a-z0-9._-]*)==(?P<version>[A-Za-z0-9.+!_-]+)(?P<hashes>(\s+--hash=sha256:[0-9a-f]{64})+)")


def gueltig(name):
    return isinstance(name, str) and NAME.fullmatch(name) is not None


def version(name):
    """Die feste Python-Version einer Umgebung (`3.12`), leer für die Standardumgebung."""
    return name.split("-", 1)[1] if name != STANDARD else ""


def interpreter(name):
    return f"python{version(name)}" if version(name) else "python3"


def _paketfirma():
    """Aus dem Paket gegründet: `laufzeit/gruendung.json` nennt `quelle: paket` (schreibt `paket/firma_gruenden.py`)."""
    try:
        daten = json.loads((kern.laufzeit() / "gruendung.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return isinstance(daten, dict) and daten.get("quelle") == "paket"


def _system_python():
    """`3.<minor>` des `python3` auf dem festen PATH, leer, wenn es keines gibt oder es nicht antwortet."""
    python = shutil.which("python3", path=PFAD)
    if python is None:
        return ""
    try:
        return subprocess.run([python, "-c", "import sys; print('%d.%d' % sys.version_info[:2])"], env={"PATH": PFAD}, stdin=subprocess.DEVNULL,
                              capture_output=True, text=True, timeout=60).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return ""


def feste_version(name):
    """Die Python-Version, deren Sperrdatei für die Umgebung gilt. S-1473: Nur in einer Firma aus dem Paket nimmt die Standardumgebung bei
    `python3` 3.12 (Ubuntu 24.04) die Sperrdatei `pruefumgebung-3.12.txt`; in jeder anderen Firma gilt allein der Name."""
    if name == STANDARD and _paketfirma() and _system_python() == "3.12" and (kern.geruest() / "model" / f"{STANDARD}-3.12.txt").is_file():
        return "3.12"
    return version(name)


def verlangt_python(name, text):
    """Die Python-Version, für die die Prüfsummen gelten: bei fester Version diese, sonst aus dem Kopfkommentar `(Python 3.x)` der
    Sperrdatei. Leer, wenn sie keine nennt."""
    if feste_version(name):
        return feste_version(name)
    treffer = re.search(r"^#.*\(Python (3\.[0-9]{1,2})\)", text, re.M)
    return treffer[1] if treffer else ""


def sperrdatei(name=STANDARD):
    fest = feste_version(name)
    return kern.geruest() / "model" / (f"{STANDARD}-{fest}.txt" if fest else f"{name}.txt")


def ordner(name=STANDARD):
    return kern.laufzeit() / name


def pakete_lesen(text):
    """Gültige Sperrdatei: nur `name==version` mit mindestens einer sha256-Prüfsumme, keine Optionen, keine Quellen, kein Name doppelt. Sonst None."""
    logisch = re.sub(r"\\\n", " ", text)
    pakete = []
    for roh in logisch.splitlines():
        zeile = roh.split("#", 1)[0].strip()
        if not zeile:
            continue
        treffer = ZEILE.fullmatch(zeile)
        if treffer is None:
            return None
        pakete.append(f"{treffer['name']}=={treffer['version']}")
    namen = [p.split("==")[0] for p in pakete]
    return pakete if pakete and len(namen) == len(set(namen)) else None


def _hash(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def zustand(name=STANDARD):
    """{ok, grund, python}: ok nur, wenn die gebaute Umgebung genau zur Sperrdatei im Gerüst passt und, bei fester Version, mit dieser Version gebaut ist."""
    if not gueltig(name):
        return {"ok": False, "grund": "umgebung_unbekannt", "python": None}
    pfad = sperrdatei(name)
    if not pfad.is_file():
        return {"ok": False, "grund": "keine_sperrdatei", "python": None}
    marke = ordner(name) / MARKE
    python = ordner(name) / "bin" / "python3"
    if not marke.is_file() or not os.access(python, os.X_OK):
        return {"ok": False, "grund": "pruefumgebung_fehlt", "python": None}
    try:
        daten = json.loads(marke.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"ok": False, "grund": "pruefumgebung_fehlt", "python": None}
    if daten.get("sperre") != _hash(pfad.read_text(encoding="utf-8")):
        return {"ok": False, "grund": "pruefumgebung_veraltet", "python": None}
    fest = feste_version(name)
    if fest and not str(daten.get("python") or "").startswith(fest + "."):
        return {"ok": False, "grund": "pruefumgebung_falsches_python", "python": None}
    return {"ok": True, "grund": None, "python": str(python)}


def _umgebung(temp):
    """Keine PIP_-Variablen und keine Konfiguration: Niemand lenkt die Quelle um, ohne dass es in der Sperrdatei steht."""
    return {"PATH": PFAD, "HOME": temp, "TMPDIR": temp, "LANG": "C.UTF-8", "PIP_CONFIG_FILE": os.devnull, "PIP_DISABLE_PIP_VERSION_CHECK": "1",
            "PYTHONDONTWRITEBYTECODE": "1"}


def _name(python):
    """`--python 3.12` wählt `pruefumgebung-3.12`, ohne Angabe die Standardumgebung."""
    name = f"{STANDARD}-{python}" if python else STANDARD
    if not gueltig(name):
        raise kern.Verweigert("python_ungueltig", erwartet="3.<minor>, etwa 3.12")
    return name


@kern.antwortet
def bauen_mensch(mensch, quelle="", python="", *, vorab=None, danach=None):
    """Gruender oder das Sparring baut die Prüfumgebung neu. `quelle`: Ordner mit Wheels für einen Bau ohne Netz, sonst PyPI. `python`: feste Version (Eintrag 042).
    S-724 (Nachbesserung, Befund 2): Der Tausch der fertigen Umgebung und der Nachweis stehen in einer Transaktion; scheitert der Nachweis, bleibt die alte
    Umgebung. Gebaut wird vorher ohne Sperre (bis ZEITLIMIT_S). `vorab(db)` und `danach(db, ergebnis)` gibt nur der Werkzeugschritt des Architekten mit
    (`werkzeugschritt.pruefumgebung_bauen`): `vorab` prüft unter der Sperre vor dem Tausch, `danach` schreibt den Nachweis des Schritts mit."""
    akteur = kern.mensch_pruefen(mensch)
    name = _name(python)
    pfad = sperrdatei(name)
    if not pfad.is_file():
        raise kern.Verweigert("keine_sperrdatei", erwartet=f"geruest/model/{name}.txt")
    text = pfad.read_text(encoding="utf-8")
    pakete = pakete_lesen(text)
    if pakete is None:
        raise kern.Verweigert("sperrdatei_ungueltig", erwartet="name==version mit --hash=sha256:…, sonst nichts")
    if quelle and not os.path.isdir(quelle):
        raise kern.Verweigert("quelle_unbekannt")
    python = shutil.which(interpreter(name), path=PFAD)
    if python is None:
        raise kern.Verweigert("python_fehlt", programm=interpreter(name), pfad=PFAD)
    verlangt = verlangt_python(name, text)
    if verlangt:  # Vor dem Bau: Sonst scheitert erst pip an den Prüfsummen, ohne den Grund zu nennen.
        try:
            gefunden = subprocess.run([python, "-c", "import sys; print(sys.version.split()[0])"], env={"PATH": PFAD}, stdin=subprocess.DEVNULL,
                                      capture_output=True, text=True, timeout=60).stdout.strip()
        except (OSError, subprocess.SubprocessError):
            gefunden = ""
        if not gefunden.startswith(verlangt + "."):
            raise kern.Verweigert("python_falsche_version", verlangt=verlangt, gefunden=gefunden or "unbekannt")
    neu, alt = kern.laufzeit() / f"{name}.neu", kern.laufzeit() / f"{name}.alt"
    for rest in (neu, alt):
        shutil.rmtree(rest, ignore_errors=True)
    temp = tempfile.mkdtemp(prefix="coase-pruefumgebung-")
    getauscht = False
    try:
        umgebung = _umgebung(temp)
        schritte = [
            [python, "-m", "venv", str(neu)],
            [str(neu / "bin" / "python3"), "-m", "pip", "install", "--no-input", "--require-hashes", "--no-deps", "--only-binary=:all:",
             *(["--no-index", "--find-links", quelle] if quelle else []), "-r", str(pfad)],
        ]
        for befehl in schritte:
            try:
                fertig = subprocess.run(befehl, env=umgebung, cwd=temp, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=ZEITLIMIT_S)
            except (OSError, subprocess.SubprocessError):
                raise kern.Verweigert("installation_fehlgeschlagen") from None
            if fertig.returncode != 0:
                letzte = [z for z in (fertig.stdout + fertig.stderr).splitlines() if z.strip()][-3:]
                raise kern.Verweigert("installation_fehlgeschlagen", code=fertig.returncode, meldung=[_ohne_pfade(z) for z in letzte])
        gebaut = subprocess.run([str(neu / "bin" / "python3"), "-c", "import sys; print(sys.version.split()[0])"], env=umgebung, capture_output=True, text=True, timeout=60).stdout.strip()
        fest = feste_version(name)
        if fest and not gebaut.startswith(fest + "."):
            raise kern.Verweigert("python_falsche_version", erwartet=fest, gebaut=gebaut)
        (neu / MARKE).write_text(json.dumps({"sperre": _hash(text), "pakete": pakete, "python": gebaut, "gebaut": kern.jetzt_iso(), "von": akteur}, ensure_ascii=False), encoding="utf-8")
        ergebnis = {"umgebung": name, "ordner": f"laufzeit/{name}", "sperre": _hash(text)[:16], "pakete": pakete, "python": gebaut}
        with kern.transaktion() as db:  # S-724 (Befund 2): Tausch und Nachweis gemeinsam oder gar nicht
            if vorab is not None:
                vorab(db)
            if ordner(name).exists():
                ordner(name).rename(alt)
            neu.rename(ordner(name))
            getauscht = True
            kern.nachweis("pruefumgebung.bauen", {"umgebung": name, "sperre": _hash(text)[:16], "pakete": pakete, "python": gebaut, "ohne_netz": bool(quelle)},
                          akteur=akteur, db=db)
            if danach is not None:
                danach(db, ergebnis)
        shutil.rmtree(alt, ignore_errors=True)
    except BaseException:
        if getauscht:  # der Tausch gilt nicht ohne Nachweis: die neue Umgebung weg, die alte zurück
            shutil.rmtree(ordner(name), ignore_errors=True)
        shutil.rmtree(neu, ignore_errors=True)
        if alt.exists() and not ordner(name).exists():
            alt.rename(ordner(name))  # Die alte Umgebung bleibt, wenn der Bau scheitert.
        raise
    finally:
        shutil.rmtree(temp, ignore_errors=True)
    return ergebnis


def _ohne_pfade(zeile):
    import sicherung
    return sicherung.bereinigen(zeile)[:300]


@kern.antwortet
def zeigen_mensch(python=""):
    name = _name(python)
    stand = zustand(name)
    stand.pop("python", None)
    stand["umgebung"] = name
    marke = ordner(name) / MARKE
    if stand["ok"] and marke.is_file():
        daten = json.loads(marke.read_text(encoding="utf-8"))
        stand.update({"pakete": daten.get("pakete", []), "python": daten.get("python"), "gebaut": daten.get("gebaut")})
    return stand
