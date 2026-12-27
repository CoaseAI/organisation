"""S-469 (Z-38 A-k15; Träger ON-k1 Rest, R-2, MP-R2-Regression): Lint über die Schreibstellen der Nachrichten- und Abschlusscodes und der Rückgabebuchung.
Soll: 0 Codes außerhalb von model/codes.yaml, 0 Rückgabe-Arten außerhalb von `ergebnisse.RUECKGABE_ARTEN`, 0 Schreibstellen außerhalb des Registers.

Der Lint liest den Code als Syntaxbaum, ohne Docstrings und ohne Tests (Leser aus `statuslint`, je Stand einer Datei nur einmal geparst, S-1340), und findet
je Funktion:
- Schreibstellen: SQL in einer Zeichenkette, das Zeilen in die Tabelle der Nachrichten einfügt (Art senden), dort im SET `erledigt_code` oder `code` setzt
  (abschluss) oder Zeilen in die Tabelle der Rückgaben einfügt (rueckgabe), jeweils Weg `sql`; dazu jeden Aufruf eines Helfers aus dem Register
  (`bus._einfuegen`, `ergebnisse.rueckgabe_schreiben`), Weg ist der Name des Helfers. Jede Stelle braucht eine Zeile im Register (`codelint.json`) mit Datei,
  Funktion, Art, Weg und der Story, die sie eingeführt hat; eine Zeile ohne Stelle ist ebenso ein Befund. `pruefung` einer Zeile ist Quelltext, der in der
  Funktion stehen muss (die Katalogprüfung oder die Katalogkonstante des Wegs).
- Codes: jedes Literal an der Stelle `code` eines Sendewegs von `bus` (SENDEWEGE) und jedes Literal hinter `erledigt_code =` oder `code =` im SET. Als Literal
  zählt auch eine Konstante des Moduls oder `modul.NAME` einer Plattform, wenn der Name in seinem Modul genau einmal zugewiesen wird, eine Zeichenkette ist und
  dort nie Parameter heißt. Ein Sendeweg zählt auch, wenn er per `from bus import <weg> [as <alias>]` importiert ist (Nachbesserung, Befund 1).
- Rückgabe-Arten: jedes Literal an der Stelle `art` von `ergebnisse.rueckgabe_schreiben` und `backlog.rueckgabe_buchen`. Leer gilt als sonstiges,
  `ergebnisse.PLATTFORM_ARTEN` nur mit `automatisch=True`.
Grenzen: Werte, die erst zur Laufzeit entstehen (Parameter, Daten aus JSON), prüfen die Wege selbst (`code_unbekannt`, `rueckgabe_art_unbekannt`). SQL mit
einem Tabellennamen aus einem Platzhalter und zusammengesetzte Zeichenketten sieht der Lint nicht. Den Bestand in der Datenbank prüft er nicht (keine Migration).

Aufruf: `python3 plattformen/codelint.py` (Ende 1 bei Befund). Checked by: tests/test_codelint.py.
"""
import ast
import json
import re
import sys
from pathlib import Path

import ergebnisse
import statuslint

DATEI = Path(__file__).resolve().parent / "codelint.json"
WURZEL = Path(__file__).resolve().parent.parent
KATALOG = WURZEL / "model" / "codes.yaml"
SELBST = "codelint.py"
ARTEN = ("senden", "abschluss", "rueckgabe")
SQL = "sql"
BUS = "plattformen/bus.py"
# Sendewege in bus.py: Name und Position des Parameters `code` (geprüft in `_wege_pruefen`).
SENDEWEGE = {"_einfuegen": 3, "systemnachricht": 3, "mitteilung": 3, "plattform_senden": 3, "code_senden": 1, "auftrag_an": 4,
             "auftrag_der_teamrolle": 5, "auftrag_an_mensch": 3, "erledigen": 1}
# Wege der Rückgabebuchung: (Datei, Funktion) und Position des Parameters `art`.
RUECKGABE_WEGE = {("plattformen/ergebnisse.py", "rueckgabe_schreiben"): 3, ("plattformen/backlog.py", "rueckgabe_buchen"): 3}
AUTOMATISCH = 6  # Position von `automatisch` in `ergebnisse.rueckgabe_schreiben`

_KATALOG_ZEILE = re.compile(r"^\s*-\s*\{\s*id:\s*([^,}\s]+)", re.MULTILINE)
# Auf dem Text ohne `"`, Backtick und eckige Klammern (wie statuslint.sql_schreibt), Leerraum zusammengezogen.
_EINFUEGEN = re.compile(r"\b(?:insert(?:\s+or\s+\w+)?|replace)\s+into\s+(?:main\.)?(nachrichten|rueckgaben)\b", re.IGNORECASE)
_AENDERN = re.compile(r"\bupdate(?:\s+or\s+\w+)?\s+(?:main\.)?nachrichten\b(?:\s+as\s+\w+)?\s+set\b", re.IGNORECASE)
_CODE_SPALTE = re.compile(r"(?<![\w.])(?:erledigt_code|code)\s*=", re.IGNORECASE)
_CODE_LITERAL = re.compile(r"(?<![\w.])(?:erledigt_code|code)\s*=\s*'([^']*)'", re.IGNORECASE)
_SET_ENDE = re.compile(r"\bwhere\b|;", re.IGNORECASE)


def laden():
    return json.loads(DATEI.read_text(encoding="utf-8"))


def katalog(pfad=KATALOG):
    """Die Kennungen aus model/codes.yaml, eine Zeile je Code (`- {id: …}`), ohne PyYAML. Fehlt die Datei: leer."""
    try:
        return frozenset(_KATALOG_ZEILE.findall(Path(pfad).read_text(encoding="utf-8")))
    except OSError:
        return frozenset()


def _befund(art, ort, **daten):
    return {"art": art, "ort": ort, **daten}


def dateien(wurzel):
    """Dieselben Dateien wie `statuslint.dateien` (plattformen, operator, bootstrap; ohne Tests), ohne diesen Lint."""
    return {name: pfad for name, pfad in statuslint.dateien(wurzel).items() if Path(name).name != SELBST}


def _konstanten(baum):
    """{Name: Zeichenkette} der Konstanten eines Moduls: auf oberster Ebene genau einmal zugewiesen, sonst nirgends im Modul, und nie Name eines Parameters."""
    zuweisungen, parameter, werte = {}, set(), {}
    for knoten in ast.walk(baum):
        if isinstance(knoten, ast.Name) and isinstance(knoten.ctx, (ast.Store, ast.Del)):
            zuweisungen[knoten.id] = zuweisungen.get(knoten.id, 0) + 1
        elif isinstance(knoten, ast.arg):
            parameter.add(knoten.arg)
        elif isinstance(knoten, (ast.Global, ast.Nonlocal)):
            parameter.update(knoten.names)
    for knoten in baum.body:
        if (isinstance(knoten, ast.Assign) and len(knoten.targets) == 1 and isinstance(knoten.targets[0], ast.Name)
                and isinstance(knoten.value, ast.Constant) and isinstance(knoten.value.value, str)):
            werte[knoten.targets[0].id] = knoten.value.value
    return {name: wert for name, wert in werte.items() if zuweisungen.get(name) == 1 and name not in parameter}


def _wert(knoten, datei, leser, module, konstanten):
    """Die Zeichenkette eines Arguments: Literal, Konstante des Moduls oder `modul.NAME` einer Plattform. Sonst None (zur Laufzeit bestimmt)."""
    if isinstance(knoten, ast.Constant):
        return knoten.value if isinstance(knoten.value, str) else None
    if isinstance(knoten, ast.Name):
        return konstanten.get(datei, {}).get(knoten.id)
    if isinstance(knoten, ast.Attribute) and isinstance(knoten.value, ast.Name):
        ziel = module.get(leser.aliase.get(knoten.value.id, knoten.value.id))
        return konstanten.get(ziel, {}).get(knoten.attr) if ziel else None
    return None


def _ziel(aufruf, datei, leser, module):
    """(Datei, Funktion), die ein Aufruf nennt: ein Name im eigenen Modul oder `modul.funktion` einer Plattform. Sonst None."""
    f = aufruf.func
    if isinstance(f, ast.Name):
        return (datei, f.id)
    if isinstance(f, ast.Attribute) and isinstance(f.value, ast.Name):
        modul = module.get(leser.aliase.get(f.value.id, f.value.id))
        return (modul, f.attr) if modul else None
    return None


def _importiert(baum, module):
    """S-469 Nachbesserung (Befund 1): {lokaler Name: (Datei, Funktion)} aus `from <plattform> import <name> [as <alias>]` irgendwo im Modul.
    Nur für die Code-Prüfung der Sendewege; die Helfer unter anderem Namen meldet weiter `helfer_verweis`. `import *` sieht der Lint nicht."""
    ergebnis = {}
    for knoten in ast.walk(baum):
        if not isinstance(knoten, ast.ImportFrom) or not knoten.module:
            continue
        name = knoten.module
        if "." in name:
            if not name.startswith("plattformen."):
                continue
            name = name.rsplit(".", 1)[-1]
        datei = module.get(name)
        if datei is None:
            continue
        for a in knoten.names:
            if a.name != "*":
                ergebnis[a.asname or a.name] = (datei, a.name)
    return ergebnis


def _argument(aufruf, stelle, name):
    """Das Argument `name` eines Aufrufs, als Schlüsselwort oder an der Position `stelle`. None, wenn es fehlt oder sich nicht lesen lässt."""
    for kw in aufruf.keywords:
        if kw.arg == name:
            return kw.value
    if any(isinstance(a, ast.Starred) for a in aufruf.args[:stelle + 1]):
        return None
    return aufruf.args[stelle] if len(aufruf.args) > stelle else None


def _parameter(gelesen, datei, funktion):
    leser = gelesen.get(datei)
    knoten = leser.funktionen.get(funktion) if leser else None
    if not isinstance(knoten, (ast.FunctionDef, ast.AsyncFunctionDef)):
        return None
    return [a.arg for a in (*knoten.args.posonlyargs, *knoten.args.args)]


def _helfer(register):
    """{(Datei, Funktion): (Name, Art)} der Helfer aus dem Register: Jeder Aufruf ist eine Schreibstelle."""
    return {(h["datei"], h["funktion"]): (name, h["art"]) for name, h in register["helfer"].items()}


def _wege_pruefen(gelesen, helfer):
    """Die Wege und Helfer gibt es, und ihr Parameter steht an der Stelle, an der der Lint ihn liest."""
    befunde = []
    for (datei, funktion), stelle, name in ([((BUS, f), s, "code") for f, s in SENDEWEGE.items()]
                                            + [(paar, s, "art") for paar, s in RUECKGABE_WEGE.items()]):
        namen = _parameter(gelesen, datei, funktion)
        if namen is None or len(namen) <= stelle or namen[stelle] != name:
            befunde.append(_befund("weg_signatur", f"{datei}::{funktion}", erwartet=name, stelle=stelle))
    for (datei, funktion), (name, _) in sorted(helfer.items()):
        if _parameter(gelesen, datei, funktion) is None:
            befunde.append(_befund("helfer_fehlt", f"{datei}::{funktion}", helfer=name))
    return befunde


def _rueckgabe_erlaubt(ziel, aufruf):
    erlaubt = {"", *ergebnisse.RUECKGABE_ARTEN}
    automatisch = _argument(aufruf, AUTOMATISCH, "automatisch") if ziel[1] == "rueckgabe_schreiben" else None
    if isinstance(automatisch, ast.Constant) and automatisch.value is True:
        erlaubt |= set(ergebnisse.PLATTFORM_ARTEN)
    return erlaubt


def untersuchen(wurzel=WURZEL, register=None, codes=None):
    """(Stellen {(Datei, Funktion, Art, Weg): Anzahl}, Befunde zu Codes, Arten, Verweisen, Wegen und unlesbaren Dateien, gelesene Dateien)."""
    register = laden() if register is None else register
    codes = katalog() if codes is None else codes
    gelesen, befunde = {}, []
    for name, pfad in dateien(wurzel).items():
        try:
            gelesen[name] = statuslint.lesen(pfad)
        except SyntaxError as fehler:
            befunde.append(_befund("datei_unlesbar", name, detail=str(fehler)))
    module = {Path(d).stem: d for d in gelesen if d.startswith("plattformen/")}
    konstanten = {d: _konstanten(leser.funktionen["<modul>"]) for d, leser in gelesen.items()}
    helfer = _helfer(register)
    befunde += _wege_pruefen(gelesen, helfer)
    gefunden = {}

    def merken(*schluessel):
        gefunden[schluessel] = gefunden.get(schluessel, 0) + 1

    for datei, leser in gelesen.items():
        for funktion, text, _ in leser.sql:
            if not text:
                continue
            sauber = " ".join(re.sub(r'["`\[\]]', "", text).split())
            for treffer in _EINFUEGEN.finditer(sauber):
                merken(datei, funktion, "senden" if treffer.group(1).lower() == "nachrichten" else "rueckgabe", SQL)
            for treffer in _AENDERN.finditer(sauber):
                rest = sauber[treffer.end():]
                ende = _SET_ENDE.search(rest)
                satz = rest[:ende.start()] if ende else rest
                if not _CODE_SPALTE.search(satz):
                    continue  # eine andere Spalte (Status, Inhalt, Priorität): kein Abschlusscode
                merken(datei, funktion, "abschluss", SQL)
                for code in _CODE_LITERAL.findall(satz):
                    if code not in codes:
                        befunde.append(_befund("code_unbekannt", f"{datei}::{funktion}", code=code, weg=SQL))
        importiert = _importiert(leser.funktionen["<modul>"], module)
        for funktion, aufruf in leser.aufrufe:
            ziel = _ziel(aufruf, datei, leser, module)
            if ziel is None:
                continue
            if ziel in helfer and ziel != (datei, funktion):
                name, art = helfer[ziel]
                merken(datei, funktion, art, name)
            # Befund 1: ein Sendeweg, der per `from bus import <weg> [as …]` importiert ist, trägt sein Code-Literal genauso.
            weg = importiert.get(aufruf.func.id, ziel) if isinstance(aufruf.func, ast.Name) else ziel
            if weg[0] == BUS and weg[1] in SENDEWEGE:
                wert = _wert(_argument(aufruf, SENDEWEGE[weg[1]], "code"), datei, leser, module, konstanten)
                if wert is not None and wert not in codes:
                    befunde.append(_befund("code_unbekannt", f"{datei}::{funktion}", code=wert, weg=f"bus.{weg[1]}"))
            if ziel in RUECKGABE_WEGE:
                wert = _wert(_argument(aufruf, RUECKGABE_WEGE[ziel], "art"), datei, leser, module, konstanten)
                if wert is not None and wert not in _rueckgabe_erlaubt(ziel, aufruf):
                    befunde.append(_befund("rueckgabe_art_unbekannt", f"{datei}::{funktion}", rueckgabe_art=wert, weg=f"{Path(ziel[0]).stem}.{ziel[1]}"))
        for funktion, modul, attr in leser.verweise:  # ein Helfer unter anderem Namen wäre eine Schreibstelle, die der Lint nicht sieht
            paar = (datei, attr) if modul is None else (module.get(leser.aliase.get(modul, modul)), attr)
            if paar in helfer:
                befunde.append(_befund("helfer_verweis", f"{datei}::{funktion}", helfer=helfer[paar][0]))
        for modul, attr, funktion in leser.importe:
            if (module.get(modul), attr) in helfer:
                befunde.append(_befund("helfer_verweis", f"{datei}::{funktion}", helfer=helfer[(module[modul], attr)][0]))
    return gefunden, befunde, gelesen


def pruefen(wurzel=WURZEL, register=None, codes=None):
    """Alle Befunde. Leer heißt: Jede Schreibstelle steht im Register, jede Zeile des Registers hat ihre Stelle, und jeder lesbare Code und jede lesbare
    Rückgabe-Art steht im Katalog bzw. in `ergebnisse.RUECKGABE_ARTEN`."""
    register = laden() if register is None else register
    codes = katalog() if codes is None else frozenset(codes)
    befunde = [] if codes else [_befund("katalog_leer", "model/codes.yaml")]
    gefunden, weitere, gelesen = untersuchen(wurzel, register, codes)
    befunde += weitere
    gesehen = set()
    for zeile in register["stellen"]:
        schluessel = tuple(str(zeile.get(feld) or "") for feld in ("datei", "funktion", "art", "weg"))
        ort = f"{schluessel[0]}::{schluessel[1]}"
        if schluessel in gesehen:
            befunde.append(_befund("register_doppelt", ort, stelle_art=schluessel[2], weg=schluessel[3]))
        gesehen.add(schluessel)
        if schluessel[2] not in ARTEN:
            befunde.append(_befund("art_unbekannt", ort, stelle_art=schluessel[2], erlaubt=list(ARTEN)))
        if not str(zeile.get("story") or "").strip():
            befunde.append(_befund("ohne_story", ort, stelle_art=schluessel[2], weg=schluessel[3]))
        if schluessel not in gefunden:
            befunde.append(_befund("register_ohne_stelle", ort, stelle_art=schluessel[2], weg=schluessel[3]))
        pruefung = zeile.get("pruefung")
        if pruefung:
            leser = gelesen.get(schluessel[0])
            knoten = leser.funktionen.get(schluessel[1]) if leser else None
            if knoten is None or pruefung not in ast.unparse(knoten):
                befunde.append(_befund("pruefung_fehlt", ort, pruefung=pruefung))
    for datei, funktion, art, weg in sorted(set(gefunden) - gesehen):
        befunde.append(_befund("nicht_im_register", f"{datei}::{funktion}", stelle_art=art, weg=weg))
    return befunde


def main():
    befunde = pruefen()
    for b in befunde:
        print(json.dumps(b, ensure_ascii=False, sort_keys=True))
    print(f"codelint: {len(befunde)} Befunde")
    return 1 if befunde else 0


if __name__ == "__main__":
    sys.exit(main())
