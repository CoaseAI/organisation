"""S-432 (A-k23 Teil 7, T-95): Die festen Prüfungen ohne Modell laufen vor jedem Commit der Plattform auf einem Story-Zweig (`commit_erstellen`, die
Merge-Commits aus `einarbeiten_anfordern` und vom Takt); mit Befund entsteht kein Commit.

Drei Prüfungen: `paketliste` (Paketlisten des Bootstraps), `lr28` (Register der fachlich Verantwortlichen, wie LR28 im Modell-Linter) und `verantwortung`
(CLI und Linter führen dieselbe Kennung für kommissarisch). Sie prüfen den Baum, der committet würde, also nach `.gitignore`.

Sicherheit: `commit_erstellen` läuft außerhalb der Sandbox. Aus dem Baum des Agenten wird deshalb nie Code ausgeführt oder importiert. Jede Datei ist Daten:
gelesen als Git-Objekt (nie über das Dateisystem, also nie durch einen Verweis), begrenzt in der Größe, Python nur mit `ast.parse`. Die Regeln der
Paketlisten kommen aus `paket/pfadlisten_pruefen.py` der laufenden Plattform, nie aus dem Baum.

Ohne PyYAML: Die Plattform braucht zur Laufzeit nur die Standardbibliothek. `model/verantwortung.yaml` und `platforms` in `model/platforms.yaml` liest ein
strenger Zeilenleser in der Form, die beide Dateien führen. Jede andere Zeile an einer gelesenen Stelle ist ein Befund, auch wenn sie gültiges YAML ist.

Wann eine Prüfung gilt: nur in Produkten aus dem Gerüst, und nur, wenn ihr Anker im Elternstand oder im neuen Baum steht. Wer den Anker im selben Commit
löscht, schaltet die Prüfung damit nicht ab. Kann eine geltende Prüfung nicht laufen, wird der Commit verweigert (`festpruefung_nicht_moeglich`).

LR28 steht hier ein zweites Mal neben `operator/uebergabe/linter/lint_model.py` (der Linter ist ein Skript des Produkts und darf hier nicht laufen);
`tests/test_festpruefung.py` vergleicht Arten, Fachgebiete und Kennung beider Stellen."""
import ast
import importlib.util
import re
from pathlib import Path

import kern

PRUEFUNGEN = ("paketliste", "lr28", "verantwortung")
MANIFEST = "paket/manifest.txt"
VERPACKUNG = "paket/verpackungspfade.txt"
REGISTER = "model/verantwortung.yaml"
PLATTFORMEN_YAML = "model/platforms.yaml"
LINTER = "operator/uebergabe/linter/lint_model.py"
CLI = "plattformen/cli.py"
ANKER = {"paketliste": MANIFEST, "lr28": REGISTER, "verantwortung": LINTER}
# Wie `test_manifest_enthaelt_jede_datei_der_plattform` (F-122 M2): `*` bleibt im Ordner.
PLATTFORM_DATEI = re.compile(r"plattformen/(?:[^/]*\.(?:py|md)|tests/[^/]*\.py)")
# Wie im Linter (LR28); tests/test_festpruefung.py vergleicht.
VERANTWORTUNG_ARTEN = ("plattform", "modul", "prozess", "fachgebiet")
FACHGEBIETE = ("qualitaet-iso", "hr", "vorgaben", "prozesse")
KOMMISSARISCH = "architekt-kommissarisch"
LISTE_MAX_BYTES = 200 * 1024
DATEN_MAX_BYTES = 2 * 1024 * 1024
ZEILE_MAX = 1000  # begrenzt auch das Zurücksetzen der Muster
# Ein Wert: in doppelten Anführungszeichen ohne Maskierung oder ein schlichtes Wort. Keine Anker, Aliasse, Tags oder geschachtelten Werte.
PAAR = re.compile(r' *([a-z_]+): ("[^"\\]*"|[A-Za-z0-9_][A-Za-z0-9_./-]*) *(?:,|$)')
EINTRAG = re.compile(r"  - \{(.*)\}(?: +#.*)?")
PLATTFORM_ID = re.compile(r"  - (?:id: ([A-Za-z0-9_-]+)(?: +#.*)?|\{id: ([A-Za-z0-9_-]+)(?:\}|, .*\}))")
BEFUNDE_MAX = 20
REGULAER = ("100644", "100755")
ERSATZ_NICHT_MOEGLICH = "Die festen Prüfungen können nicht laufen. Ohne sie gibt es keinen Commit; melde es dem T-PO, Gruender richtet die Plattform."


class _Befund(Exception):
    """Eine Datei, die eine Prüfung braucht, fehlt oder ist nicht lesbar."""


def _nicht_moeglich(ursache):
    raise kern.Verweigert("festpruefung_nicht_moeglich", ursache=ursache, ersatz=ERSATZ_NICHT_MOEGLICH)


def _baum(git, ordner, stand):
    """{Pfad: (Modus, Objekt, Größe)} aller Blobs von `stand` (Commit oder Baum)."""
    lauf = git(ordner, "ls-tree", "-r", "-l", "-z", "--full-tree", stand)
    if lauf.returncode != 0:
        _nicht_moeglich("baum")
    ergebnis = {}
    for teil in lauf.stdout.split("\0"):
        if not teil:
            continue
        kopf, _, pfad = teil.partition("\t")
        felder = kopf.split()
        if len(felder) == 4 and felder[1] == "blob" and felder[3].isdigit():
            ergebnis[pfad] = (felder[0], felder[2], int(felder[3]))
    return ergebnis


class _Stand:
    def __init__(self, git, ordner, baum):
        self.git, self.ordner, self.dateien = git, ordner, _baum(git, ordner, baum)

    def datei(self, pfad):
        return self.dateien.get(pfad, ("",))[0] in REGULAER

    def lesen(self, pfad, hoechstens=DATEN_MAX_BYTES):
        if not self.datei(pfad):
            raise _Befund(f"{pfad} fehlt oder ist keine reguläre Datei")
        _, objekt, groesse = self.dateien[pfad]
        if groesse > hoechstens:
            raise _Befund(f"{pfad} ist größer als {hoechstens} Bytes")
        lauf = self.git(self.ordner, "cat-file", "blob", objekt)
        if lauf.returncode != 0:
            _nicht_moeglich("objekt")
        return lauf.stdout


def _pfadlisten():
    """`paket/pfadlisten_pruefen.py` neben dem Ordner dieser Datei: die laufende Plattform, nie der Baum des Agenten."""
    datei = Path(__file__).resolve().parent.parent / "paket" / "pfadlisten_pruefen.py"
    if not datei.is_file():
        _nicht_moeglich("pfadlisten_pruefen")
    spec = importlib.util.spec_from_file_location("pfadlisten_pruefen", datei)
    modul = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modul)
    return modul


def _zeilen(text):
    return [z for z in (roh.strip() for roh in text.splitlines()) if z and not z.startswith("#")]


def paketliste(stand):
    pl = _pfadlisten()
    manifest = _zeilen(stand.lesen(MANIFEST, LISTE_MAX_BYTES))
    verpackung = []
    for zeile in _zeilen(stand.lesen(VERPACKUNG, LISTE_MAX_BYTES)):
        teile = zeile.split(None, 1)
        verpackung.append((teile[0], teile[1].strip()) if len(teile) == 2 else ("", teile[0]))
    befunde = pl.pruefen(manifest, verpackung)  # ohne Wurzel: `fehlt_im_baum` prüft unten gegen den Baum, nicht gegen das Dateisystem
    genannt = set(manifest)
    befunde["fehlt_im_baum"] = sorted(p for p in genannt | {p for _, p in verpackung} if p not in befunde["unsicher"] and not stand.datei(p))
    befunde["nicht_im_manifest"] = sorted(set(befunde["nicht_im_manifest"])
                                          | {p for p in stand.dateien if PLATTFORM_DATEI.fullmatch(p) and p not in genannt})
    return [f"{art}: {eintrag}" for art, eintraege in sorted(befunde.items()) for eintrag in eintraege]


def _nummeriert(stand, pfad):
    for nummer, roh in enumerate(stand.lesen(pfad).split("\n"), 1):
        if len(roh) > ZEILE_MAX:
            raise _Befund(f"{pfad} Zeile {nummer}: länger als {ZEILE_MAX} Zeichen")
        zeile = roh.rstrip()
        if zeile and not zeile.lstrip().startswith("#"):
            yield nummer, zeile


def _plattform_ids(stand):
    """Die id jedes Punkts unter `platforms:`. Der Block endet am nächsten Schlüssel ohne Einzug; ab vier Leerzeichen gehört eine Zeile zum Punkt davor."""
    ids, bloecke, im_block = [], 0, False
    for nummer, zeile in _nummeriert(stand, PLATTFORMEN_YAML):
        if not zeile.startswith((" ", "-", "\t")):
            im_block = re.fullmatch(r"platforms:(?: +#.*)?", zeile) is not None
            bloecke += im_block
        elif im_block and not (ids and zeile.startswith("    ")):
            treffer = PLATTFORM_ID.fullmatch(zeile)
            if not treffer:
                raise _Befund(f"{PLATTFORMEN_YAML} Zeile {nummer}: unter platforms nur Punkte `  - id: <id>`")
            ids.append(treffer.group(1) or treffer.group(2))
    if bloecke != 1 or not ids:
        raise _Befund(f"{PLATTFORMEN_YAML} ohne genau eine Liste platforms mit id")
    return ids


def _felder(innen):
    """`schlüssel: wert, ...` als dict; None, wenn ein Teil eine andere Form hat oder ein Schlüssel doppelt ist."""
    felder, stelle = {}, 0
    while stelle < len(innen):
        paar = PAAR.match(innen, stelle)
        if not paar or paar.group(1) in felder:
            return None
        felder[paar.group(1)] = paar.group(2).strip('"')
        stelle = paar.end()
    return felder or None


def _register(stand):
    """Die Einträge des Registers: genau einmal `eintraege:`, danach je Eintrag eine Zeile `  - {schlüssel: wert, ...}`, sonst nur Kommentare."""
    eintraege, kopf = [], False
    for nummer, zeile in _nummeriert(stand, REGISTER):
        if zeile == "eintraege:" and not kopf:
            kopf = True
            continue
        treffer = EINTRAG.fullmatch(zeile) if kopf else None
        felder = _felder(treffer.group(1)) if treffer else None
        if felder is None:
            raise _Befund(f"{REGISTER} Zeile {nummer}: Form nicht lesbar, je Eintrag eine Zeile `  - {{schlüssel: wert, ...}}` unter eintraege")
        eintraege.append(felder)
    if not kopf:
        raise _Befund(f"{REGISTER} ohne Liste eintraege")
    return eintraege


def lr28(stand):
    plattform_ids = _plattform_ids(stand)
    register = _register(stand)

    def namen(muster):
        return {t.group(1) for t in (re.fullmatch(muster, p) for p in stand.dateien) if t}

    agenten = namen(r"model/agents/([^/.][^/]*)\.yaml")
    elemente = ({("plattform", p) for p in plattform_ids} | {("fachgebiet", f) for f in FACHGEBIETE}
                | {("modul", p) for p in namen(r"(plattformen/(?!test_)[^/]*\.py)")}
                | {("prozess", n) for n in namen(r"model/processes/([^/.][^/]*)\.yaml")})
    befunde, gesehen = [], set()
    for eintrag in register:
        element, art = eintrag.get("element"), eintrag.get("art")
        if not element or art not in VERANTWORTUNG_ARTEN:
            befunde.append(f"Eintrag {element or '?'}: element fehlt oder art unbekannt")
            continue
        name = f"{art} {element}"
        if (art, element) in gesehen:
            befunde.append(f"{name}: Eintrag doppelt")
        gesehen.add((art, element))
        if (art, element) not in elemente:
            befunde.append(f"{name}: Element gibt es nicht")
        wer = eintrag.get("fachlich_verantwortlich")
        if wer != KOMMISSARISCH and wer not in agenten:
            befunde.append(f"{name}: fachlich_verantwortlich unbekannt")
        playbook = eintrag.get("playbook", "")
        if playbook and not stand.datei(playbook):
            befunde.append(f"{name}: Playbook fehlt im Repo")
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", eintrag.get("stand", "")):
            befunde.append(f"{name}: stand nicht JJJJ-MM-TT")
    return befunde + [f"{art} {element}: ohne Eintrag in {REGISTER}" for art, element in sorted(elemente - gesehen)]


def verantwortung(stand):
    """`./firma verantwortung` zählt kommissarische Einträge nach derselben Kennung, die der Linter zulässt (wie `test_kennung_wie_im_linter`)."""
    werte = {}
    for pfad in (CLI, LINTER):
        try:
            baum = ast.parse(stand.lesen(pfad))
            werte[pfad] = [ast.literal_eval(k.value) for k in baum.body
                           if isinstance(k, ast.Assign) and getattr(k.targets[0], "id", "") == "KOMMISSARISCH"]
        except (SyntaxError, ValueError, TypeError, MemoryError, RecursionError):
            raise _Befund(f"{pfad} ist nicht lesbar (Syntax oder KOMMISSARISCH ohne festen Wert)") from None
        if len(werte[pfad]) != 1:
            raise _Befund(f"{pfad}: genau eine Zuweisung KOMMISSARISCH erwartet")
    return [] if werte[CLI] == werte[LINTER] else [f"Kennung KOMMISSARISCH in {CLI} und {LINTER} verschieden"]


def pruefen(git, ordner, eltern, baum):
    """Führt jede geltende Prüfung auf `baum` aus. `git(ordner, *teile)` ist der geschützte Aufruf von `werkstatt`, `eltern` die Commits vor dem neuen.
    Liefert die Namen der gelaufenen Prüfungen; mit Befund `festpruefung_rot`."""
    neu = _Stand(git, ordner, baum)
    vorher = set()
    for commit in eltern:
        vorher |= set(_baum(git, ordner, commit))
    gelaufen, befunde = [], []
    for name in PRUEFUNGEN:
        if ANKER[name] not in neu.dateien and ANKER[name] not in vorher:
            continue
        gelaufen.append(name)
        try:
            gefunden = globals()[name](neu)
        except _Befund as fehler:
            gefunden = [str(fehler)]
        befunde += [f"{name}: {text}"[:300] for text in gefunden]
    if befunde:
        raise kern.Verweigert("festpruefung_rot", befunde=befunde[:BEFUNDE_MAX], befunde_zahl=len(befunde), pruefungen=gelaufen,
                              ersatz="Behebe die Befunde im Arbeitsbaum, dann erneut commit_erstellen. Nichts ist committet, die Runde zählt nicht.")
    return gelaufen
