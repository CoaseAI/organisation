"""S-650 (Z-38 A-k21): Lint über Tabellen und Code. Soll: 0 Statuswechsel außerhalb der Übergangstabellen von Story, Ziel und Planung, 0 undefinierte Prädikate.

Der Lint liest den Code als Syntaxbaum und findet jede Stelle, die `status` in `eintraege` oder `planungen` schreibt:
- SQL in einer Zeichenkette (UPDATE mit `status` im SET, INSERT mit Spalte `status`), auch ohne `uebergaenge.pruefen`;
- Aufrufe der Helfer aus dem Register, die selbst keinen Ausgangszustand prüfen und ihn dem Aufrufer überlassen.

Jede Stelle braucht eine Zeile im Register (`statuslint.json`) mit ihren Wegen (Ebene, von, nach). Jeder Weg muss in `uebergaenge.json` stehen.
Was der Lint selbst aus dem Code liest, muss zum Register passen: das Ziel (Literal im SQL oder im Aufruf), ein `status = '…'` im WHERE und jeder `waechter`
(Quelltext der Prüfung, die den Ausgangszustand begrenzt). Grenze: Dass ein Wächter vor der Schreibstelle wirkt, belegt der Lint nicht; das liest ein Mensch.
SQL, dessen Tabelle oder Spalten erst zur Laufzeit entstehen, ist nur als Ausnahme mit Grund erlaubt.
S-1758: Platzhalter der %-Formatierung (`%s`, `%(x)s`, `%d`) zählen wie die eines f-Strings. `getattr` auf einen Helfer ist ein `helfer_verweis`, ebenso
`getattr` auf ein Modul mit Helfern, wenn der Name erst zur Laufzeit entsteht. `getattr` über ein anderes Objekt mit berechnetem Namen sieht er nicht. SQL, das nicht in einer Zeichenkette steht, sieht er nicht. SQL, das vor der Tabelle abbricht, erkennt er nur am Anfang der Zeichenkette oder nach `;`.

RS-10 (S-735-E1): Dazu prüft er die Wartedaten. Jeder Wartezustand mit Frist in `uebergaenge.json` und `uebergaenge_warten.json` braucht ein gültiges Feld
`empfaenger` (Befund `wartezustand_ohne_empfaenger`, `empfaenger_befunde`). Zustände mit `empfaenger` offen gibt `main` als Zeilen `hinweis` aus
(`empfaenger_offen`); sie zählen nicht als Befund.

Aufruf: `python3 plattformen/statuslint.py` (Ende 1 bei Befund, Hinweise ändern den Exit-Code nicht).
"""
import ast
import functools
import json
import re
import sys
from pathlib import Path

import praedikate
import uebergaenge
import uebergaenge_warten

DATEI = Path(__file__).resolve().parent / "statuslint.json"
WURZEL = Path(__file__).resolve().parent.parent
ORDNER = ("plattformen", "operator", "bootstrap")
TABELLEN = {"eintraege": ("story", "ziel"), "planungen": ("planung",)}  # Ebenen mit Übergangstabelle je Datenbanktabelle
SELBST = "statuslint.py"
GEMERKT = 384  # S-1340: gemerkte Stände; mehr als die gelesenen Dateien, sonst verdrängt ein Durchgang sich selbst.

_UPDATE = re.compile(r"\bupdate\s+(?:or\s+\w+\s+)?(?:main\.)?(eintraege\b|planungen\b|\{[^}]*\})", re.IGNORECASE)
_INSERT = re.compile(r"\b(?:insert(?:\s+or\s+\w+)?|replace)\s+into\s+(?:main\.)?(eintraege\b|planungen\b|\{[^}]*\})", re.IGNORECASE)
# SQL, das vor der Tabelle abbricht (die Tabelle wird angehängt): Anweisung am Anfang oder nach `;`, danach Leerraum. Das Wort „update" allein ist kein SQL.
_ABGEBROCHEN = re.compile(r"(?:^|;)\s*(?:update(?:\s+or\s+\w+)?|(?:insert(?:\s+or\s+\w+)?|replace)\s+into)\s+\Z", re.IGNORECASE)


_PROZENT = re.compile(r"%(?:\([^)]*\))?[-#0+]*(?:\*|\d+)?(?:\.(?:\*|\d+))?[sdirfxa]")  # S-1758: Platzhalter der %-Formatierung


def laden():
    return json.loads(DATEI.read_text(encoding="utf-8"))


def _befund(art, ort, **daten):
    return {"art": art, "ort": ort, **daten}


# --- Code lesen -----------------------------------------------------------------

def dateien(wurzel):
    """Jede .py-Datei der Plattform, ohne Tests und ohne den Lint selbst, als {Name relativ zur Wurzel: Pfad}."""
    ergebnis = {}
    for ordner in ORDNER:
        for pfad in sorted((Path(wurzel) / ordner).rglob("*.py")):
            relativ = pfad.relative_to(wurzel)
            if "tests" in relativ.parts or pfad.name.startswith("test_") or pfad.name == SELBST:
                continue
            ergebnis[relativ.as_posix()] = pfad
    return ergebnis


def _ohne_docstrings(baum):
    for knoten in ast.walk(baum):
        if isinstance(knoten, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            erster = knoten.body[0] if knoten.body else None
            if isinstance(erster, ast.Expr) and isinstance(erster.value, ast.Constant) and isinstance(erster.value.value, str):
                knoten.body = knoten.body[1:] or [ast.Pass()]
    return baum


def _text(knoten):
    """Der Text einer Zeichenkette; Platzhalter eines f-Strings bleiben als {Ausdruck} stehen. Sonst None."""
    if isinstance(knoten, ast.Constant) and isinstance(knoten.value, str):
        return knoten.value
    if isinstance(knoten, ast.JoinedStr):
        return "".join(t.value if isinstance(t, ast.Constant) else "{" + ast.unparse(t.value) + "}" for t in knoten.values)
    return None


class _Leser(ast.NodeVisitor):
    """Sammelt je Datei die Funktionen, SQL-Zeichenketten, Aufrufe und Verweise mit ihrer Funktion."""

    def __init__(self):
        self.weg, self.funktionen, self.sql, self.aufrufe, self.verweise, self.importe, self.aliase = [], {}, [], [], [], [], {}
        self.getattrs = []  # S-1758: (Funktion, Name des Objekts oder None, Attribut oder None, wenn erst zur Laufzeit)

    def _funktion(self):
        return ".".join(self.weg) or "<modul>"

    def _bereich(self, knoten):
        self.weg.append(knoten.name)
        if not isinstance(knoten, ast.ClassDef):
            self.funktionen[self._funktion()] = knoten
        self.generic_visit(knoten)
        self.weg.pop()

    visit_FunctionDef = visit_AsyncFunctionDef = visit_ClassDef = _bereich

    def visit_Import(self, knoten):
        for a in knoten.names:
            self.aliase[a.asname or a.name] = a.name

    def visit_ImportFrom(self, knoten):
        self.importe += [(knoten.module or "", a.name, self._funktion()) for a in knoten.names]

    def visit_Constant(self, knoten):
        if isinstance(knoten.value, str):
            self.sql.append((self._funktion(), knoten.value, knoten))

    def visit_JoinedStr(self, knoten):
        self.sql.append((self._funktion(), _text(knoten), knoten))
        for teil in knoten.values:
            if isinstance(teil, ast.FormattedValue):
                self.visit(teil.value)

    def visit_Call(self, knoten):
        self.aufrufe.append((self._funktion(), knoten))
        if isinstance(knoten.func, ast.Name) and knoten.func.id == "getattr" and len(knoten.args) >= 2:
            objekt, attribut = knoten.args[0], knoten.args[1]
            self.getattrs.append((self._funktion(), objekt.id if isinstance(objekt, ast.Name) else None, _text(attribut)))
        # Der Funktionsname eines Aufrufs ist kein Verweis; alles darunter wird normal gelesen.
        if isinstance(knoten.func, ast.Attribute):
            self.visit(knoten.func.value)
        elif not isinstance(knoten.func, ast.Name):
            self.visit(knoten.func)
        for teil in [*knoten.args, *knoten.keywords]:
            self.visit(teil)

    def visit_Name(self, knoten):
        if isinstance(knoten.ctx, ast.Load):
            self.verweise.append((self._funktion(), None, knoten.id))

    def visit_Attribute(self, knoten):
        if isinstance(knoten.value, ast.Name):
            self.verweise.append((self._funktion(), knoten.value.id, knoten.attr))
        self.generic_visit(knoten)


@functools.lru_cache(maxsize=GEMERKT)
def _lesen_text(text):
    leser = _Leser()
    baum = _ohne_docstrings(ast.parse(text))
    leser.funktionen["<modul>"] = baum  # Wächter auf Konstanten des Moduls
    leser.visit(baum)
    return leser


def lesen(pfad):
    """S-1340 (ADR 149): Der Leser samt Syntaxbaum wird je Stand einer Datei nur einmal gebaut. Die Datei wird bei jedem Aufruf neu gelesen, Schlüssel ist
    ihr ganzer Inhalt, nie Pfad oder Änderungszeit: Ein geänderter Stand kann keinen alten Baum liefern. Wer den Leser bekommt, liest ihn nur."""
    return _lesen_text(Path(pfad).read_text(encoding="utf-8"))


# --- SQL zerlegen ---------------------------------------------------------------

def _oben(text, trenner):
    """Teilt auf oberster Ebene (außerhalb von Klammern und Anführungszeichen) an `trenner` (Regex)."""
    teile, tiefe, zitat, start, i = [], 0, "", 0, 0
    muster = re.compile(trenner, re.IGNORECASE)
    while i < len(text):
        zeichen = text[i]
        if zitat:
            zitat = "" if zeichen == zitat else zitat
        elif zeichen == "'":
            zitat = zeichen
        elif zeichen == "(":
            tiefe += 1
        elif zeichen == ")":
            tiefe -= 1
        elif tiefe == 0:
            treffer = muster.match(text, i)
            if treffer:
                teile.append(text[start:i])
                start = i = treffer.end()
                continue
        i += 1
    return [*teile, text[start:]]


def _wert(ausdruck, fragezeichen_davor):
    """Ziel eines Werts: ('literal', x), ('parameter', Nummer des ?) oder ('unlesbar', Text)."""
    ausdruck = ausdruck.strip()
    literal = re.fullmatch(r"'(\w+)'", ausdruck)
    if literal:
        return ("literal", literal.group(1))
    if ausdruck == "?":
        return ("parameter", fragezeichen_davor)
    return ("unlesbar", ausdruck)


def sql_schreibt(text):
    """Jede Schreibstelle in einer SQL-Zeichenkette, die `status` in eintraege oder planungen setzt oder deren Ziel sich nicht lesen lässt:
    [{tabelle, art: update|anlage|dynamisch, ziel, wo_status}]."""
    # S-1758: wie ein f-String-Platzhalter lesen, auch wenn die Vorlage erst woanders mit % gefüllt wird.
    roh = _PROZENT.sub("{%}", re.sub(r'["`\[\]]', "", text))
    sauber = " ".join(roh.split())
    ergebnis = [{"tabelle": "", "art": "dynamisch"}] if _ABGEBROCHEN.search(roh) else []
    for treffer in _UPDATE.finditer(sauber):
        tabelle = (treffer.group(1) or "").lower()
        rest = _oben(sauber[treffer.end():], ";")[0]
        satz = re.match(r"\s*(?:as\s+\w+\s+)?set\b", rest, re.IGNORECASE)
        if tabelle not in TABELLEN or not satz:
            ergebnis.append({"tabelle": tabelle, "art": "dynamisch"})
            continue
        teile = _oben(rest[satz.end():], r"\bwhere\b")
        davor, ziel, offen = sauber[:treffer.end() + satz.end()].count("?"), None, False
        for zuweisung in _oben(teile[0], ","):
            seiten = _oben(zuweisung, "=")
            links = seiten[0].strip()
            if links.lower() == "status" and len(seiten) == 2:
                ziel = _wert(seiten[1], davor)
            elif len(seiten) < 2 or "{" in links or re.search(r"\bstatus\b", links, re.IGNORECASE):
                offen = True  # Spaltenliste oder Platzhalter an Stelle einer Spalte: Der Lint weiß nicht, was geschrieben wird.
            davor += zuweisung.count("?")
        offen = offen or (ziel is None and "{" in teile[0])  # Ein Platzhalter im SET kann `status` nachliefern.
        if offen:
            ergebnis.append({"tabelle": tabelle, "art": "dynamisch"})
        elif ziel:
            wo = re.findall(r"(?:^|\band\s+)status\s*=\s*'(\w+)'", teile[1].strip(), re.IGNORECASE) if len(teile) > 1 else []
            ergebnis.append({"tabelle": tabelle, "art": "update", "ziel": ziel, "wo_status": wo[0] if wo else None})
    for treffer in _INSERT.finditer(sauber):
        tabelle = (treffer.group(1) or "").lower()
        rest = _oben(sauber[treffer.end():], ";")[0]
        form = re.match(r"\s*\(([^()]*)\)\s*values\s*\((.*)", rest, re.IGNORECASE)
        if tabelle not in TABELLEN or not form or re.search(r"\bdo\s+update\b", rest, re.IGNORECASE):
            ergebnis.append({"tabelle": tabelle, "art": "dynamisch"})
            continue
        spalten = [s.strip().lower() for s in form.group(1).split(",")]
        if "status" not in spalten:
            continue
        werte = _oben(_oben(form.group(2), r"\)")[0], ",")
        stelle = spalten.index("status")
        if "{" in form.group(1) or len(werte) != len(spalten):
            ergebnis.append({"tabelle": tabelle, "art": "dynamisch"})
            continue
        davor = sauber[:treffer.end()].count("?") + sum(w.count("?") for w in werte[:stelle])
        ergebnis.append({"tabelle": tabelle, "art": "anlage", "ziel": _wert(werte[stelle], davor), "wo_status": None})
    return ergebnis


def _kurz(text):
    return " ".join(text.split())


def _parameter_name(leser, funktion, konstante, nummer):
    """Quelltext des Werts, den der Aufruf mit diesem SQL an das `?` mit dieser Nummer bindet; None, wenn er sich nicht lesen lässt."""
    for wo, aufruf in leser.aufrufe:
        if wo == funktion and aufruf.args and aufruf.args[0] is konstante and len(aufruf.args) > 1 and isinstance(aufruf.args[1], ast.Tuple):
            werte = aufruf.args[1].elts
            if nummer < len(werte) and not any(isinstance(w, ast.Starred) for w in werte[:nummer + 1]):
                return ast.unparse(werte[nummer])
    return None


# --- Prüfen ----------------------------------------------------------------------

def _helfer_ziel(aufruf, angabe):
    """Das Ziel eines Helferaufrufs als Quelltext: das feste Ziel des Helfers oder das Argument an der Stelle `arg`."""
    if "ziel" in angabe:
        return repr(angabe["ziel"])
    for kw in aufruf.keywords:
        if kw.arg == angabe["name"]:
            return ast.unparse(kw.value)
    if len(aufruf.args) > angabe["arg"] and not any(isinstance(a, ast.Starred) for a in aufruf.args[:angabe["arg"] + 1]):
        return ast.unparse(aufruf.args[angabe["arg"]])
    return "<unlesbar>"


def stellen(wurzel, register):
    """Alle Schreibstellen im Code. Liefert (Stellen {Schlüssel: {anzahl, wo_status, ziel}}, dynamische {Schlüssel: Anzahl}, Befunde, gelesene Dateien)."""
    gefunden, dynamisch, befunde, gelesen = {}, {}, [], {}
    helfer = register["helfer"]
    kurznamen = {tuple(k.split("::")): v for k, v in helfer.items()}
    for name, pfad in dateien(wurzel).items():
        try:
            gelesen[name] = lesen(pfad)
        except SyntaxError as fehler:
            befunde.append(_befund("datei_unlesbar", name, detail=str(fehler)))
    for schluessel, angabe in helfer.items():
        datei, funktion = schluessel.split("::")
        knoten = gelesen[datei].funktionen.get(funktion) if datei in gelesen else None
        if knoten is None:
            befunde.append(_befund("helfer_fehlt", schluessel))
        elif "arg" in angabe:
            namen = [a.arg for a in knoten.args.args]
            if len(namen) <= angabe["arg"] or namen[angabe["arg"]] != angabe["name"]:
                befunde.append(_befund("helfer_signatur", schluessel, erwartet=angabe["name"]))

    def merken(datei, funktion, was, ziel, wo_status=None):
        eintrag = gefunden.setdefault((datei, funktion, was, ziel), {"anzahl": 0, "wo_status": set()})
        eintrag["anzahl"] += 1
        eintrag["wo_status"].add(wo_status)

    for datei, leser in gelesen.items():
        module = {Path(d).stem: d for d in gelesen if d.startswith("plattformen/")}
        for funktion, text, konstante in leser.sql:
            for s in sql_schreibt(text):
                if s["art"] == "dynamisch":
                    schluessel = (datei, funktion, _kurz(text))
                    dynamisch[schluessel] = dynamisch.get(schluessel, 0) + 1
                    continue
                art, wert = s["ziel"]
                eigener = helfer.get(f"{datei}::{funktion}", {})
                if art == "literal":
                    if eigener.get("ziel") == wert:
                        continue  # Die Schreibstelle eines Helfers mit festem Ziel: Ihre Ausgangszustände prüft jeder Aufruf.
                    merken(datei, funktion, f"{s['art']} {s['tabelle']}", repr(wert), s["wo_status"])
                    continue
                name = _parameter_name(leser, funktion, konstante, wert) if art == "parameter" else None
                if name is None:
                    befunde.append(_befund("ziel_unlesbar", f"{datei}::{funktion}", sql=_kurz(text)))
                    continue
                if eigener.get("name") == name:
                    continue  # Die Schreibstelle des Helfers selbst: Ihr Ziel prüft jeder Aufruf.
                merken(datei, funktion, f"{s['art']} {s['tabelle']}", name, s["wo_status"])
        eigene = {f: (d, f) for d, f in kurznamen if d == datei}
        for funktion, aufruf in leser.aufrufe:
            ziel_helfer = None
            if isinstance(aufruf.func, ast.Name):
                ziel_helfer = eigene.get(aufruf.func.id)
            elif isinstance(aufruf.func, ast.Attribute) and isinstance(aufruf.func.value, ast.Name):
                modul = leser.aliase.get(aufruf.func.value.id, aufruf.func.value.id)
                paar = (module.get(modul), aufruf.func.attr)
                ziel_helfer = paar if paar in kurznamen else None
            if ziel_helfer is None:
                continue
            angabe, rufer = kurznamen[ziel_helfer], helfer.get(f"{datei}::{funktion}")
            ziel = _helfer_ziel(aufruf, angabe)
            # Weiterreichen zählt nicht als Stelle: Ein Helfer gibt sein eigenes Ziel weiter, dann zählen seine Aufrufer.
            if rufer is not None and (rufer.get("name") == ziel or ("ziel" in rufer and ziel == repr(rufer["ziel"]))):
                continue
            merken(datei, funktion, f"aufruf {ziel_helfer[0]}::{ziel_helfer[1]}", ziel)
        for funktion, modul, attr in leser.verweise:
            paar = eigene.get(attr) if modul is None else (module.get(leser.aliase.get(modul, modul)), attr)
            if paar in kurznamen:
                befunde.append(_befund("helfer_verweis", f"{datei}::{funktion}", helfer="::".join(paar)))
        for funktion, objekt, attr in leser.getattrs:
            modul = module.get(leser.aliase.get(objekt, objekt))
            # Ein f-String behält seine Platzhalter als {…}: Der Name steht dann so wenig fest wie bei einer Variablen.
            fest = attr is not None and "{" not in attr
            for datei_h, name_h in kurznamen:
                # Fester Name: jedes Objekt außer einem anderen Modul der Plattform. Berechneter Name: nur an einem Modul mit Helfern.
                trifft = (name_h == attr and modul in (None, datei_h)) if fest else modul == datei_h
                if trifft:
                    befunde.append(_befund("helfer_verweis", f"{datei}::{funktion}", helfer=f"{datei_h}::{name_h}", ueber="getattr"))
        for modul, attr, funktion in leser.importe:
            if (module.get(modul), attr) in kurznamen:
                befunde.append(_befund("helfer_verweis", f"{datei}::{funktion}", helfer=f"{module[modul]}::{attr}"))
    return gefunden, dynamisch, befunde, gelesen


def _waechter_pruefen(ort, liste, gelesen):
    befunde = []
    for w in liste:
        datei, funktion = w["in"].split("::")
        knoten = gelesen[datei].funktionen.get(funktion) if datei in gelesen else None
        if knoten is None or w["code"] not in ast.unparse(knoten):
            befunde.append(_befund("waechter_fehlt", ort, waechter=w["in"], code=w["code"]))
    return befunde


def _wege_pruefen(ort, stelle, tabelle):
    """Jeder Weg einer Registerzeile gegen die Übergangstabelle; jede Ebene der Datenbanktabelle hat Wege oder steht mit Grund unter `nicht`."""
    befunde, ebenen = [], TABELLEN[tabelle]
    genannt = {w["ebene"] for w in stelle["wege"]}
    for ebene in sorted(genannt - set(ebenen)):
        befunde.append(_befund("ebene_passt_nicht", ort, ebene=ebene, tabelle=tabelle))
    for ebene in ebenen:
        if (ebene in genannt) == bool(stelle.get("nicht", {}).get(ebene)):
            befunde.append(_befund("ebene_ungeklaert", ort, ebene=ebene))
    for weg in stelle["wege"]:
        if weg["ebene"] not in ebenen:
            continue
        if not weg["von"]:
            befunde.append(_befund("von_leer", ort, ebene=weg["ebene"]))
        for von in weg["von"]:
            # E2b: Ein Weg mit `ereignis` trifft auch eine ereignisgebundene Zeile (nur_ereignis); ohne `ereignis` gilt die Prüfung wie bisher.
            if not uebergaenge.erlaubt(weg["ebene"], von, weg["nach"], weg.get("ereignis")):
                befunde.append(_befund("ausserhalb_tabelle", ort, ebene=weg["ebene"], von=von, nach=weg["nach"]))
    return befunde


def statuswechsel(wurzel=WURZEL, register=None):
    """Alle Befunde zu Statuswechseln. Leer heißt: Jede Schreibstelle steht im Register und jeder ihrer Wege in der Übergangstabelle."""
    register = laden() if register is None else register
    gefunden, dynamisch, befunde, gelesen = stellen(wurzel, register)
    gesehen, geschrieben = set(), set()
    # S-460: Ein Zustand aus `nie_geschrieben` darf genau die Stellen haben, die `nie_geschrieben_ausser` je Zustand nennt (`<datei>::<funktion>`).
    ausser = register.get("nie_geschrieben_ausser", {})
    for stelle in register["stellen"]:
        schluessel = (stelle["datei"], stelle["funktion"], stelle["was"], stelle["ziel"])
        ort = f"{stelle['datei']}::{stelle['funktion']} ({stelle['was']}, {stelle['ziel']})"
        if schluessel in gesehen:
            befunde.append(_befund("register_doppelt", ort))
        gesehen.add(schluessel)
        code = gefunden.get(schluessel)
        if code is None:
            befunde.append(_befund("register_ohne_stelle", ort))
            continue
        if code["anzahl"] != stelle.get("anzahl", 1):
            befunde.append(_befund("anzahl_passt_nicht", ort, im_code=code["anzahl"], im_register=stelle.get("anzahl", 1)))
        art, gegenstand = stelle["was"].split(" ", 1)
        tabelle = gegenstand if art != "aufruf" else register["helfer"].get(gegenstand, {}).get("tabelle")
        if tabelle not in TABELLEN:
            befunde.append(_befund("tabelle_unbekannt", ort, tabelle=tabelle))
            continue
        befunde += _wege_pruefen(ort, stelle, tabelle)
        nach = {w["nach"] for w in stelle["wege"]}
        ort_kurz = f"{stelle['datei']}::{stelle['funktion']}"
        geschrieben |= {z for z in nach if ort_kurz not in (ausser.get(z) or ())}
        literal = re.fullmatch(r"'(\w+)'", stelle["ziel"])
        if literal and nach - {literal.group(1)}:
            befunde.append(_befund("ziel_passt_nicht", ort, im_code=literal.group(1), im_register=sorted(nach)))
        if art == "anlage" and any(w["von"] != [None] for w in stelle["wege"]):
            befunde.append(_befund("anlage_mit_von", ort))
        for wo in sorted(w for w in code["wo_status"] if w):
            if any(w["von"] != [wo] for w in stelle["wege"]):
                befunde.append(_befund("where_passt_nicht", ort, where=wo))
        anlage = all(w["von"] == [None] for w in stelle["wege"]) and bool(stelle["wege"])
        if not anlage and not stelle.get("waechter") and not any(code["wo_status"]):
            befunde.append(_befund("ohne_waechter", ort))
        befunde += _waechter_pruefen(ort, stelle.get("waechter", []), gelesen)
    for schluessel in sorted(set(gefunden) - gesehen):
        datei, funktion, was, ziel = schluessel
        befunde.append(_befund("nicht_im_register", f"{datei}::{funktion} ({was}, {ziel})"))
    # Ein Wächter darf einen Zustand nur ausblenden, weil kein Weg ihn schreibt (etwa onhold bei „nicht am Ende“). Schreibt ihn doch einer, ist neu zu prüfen.
    for zustand in sorted(set(register.get("nie_geschrieben", {})) & geschrieben):
        befunde.append(_befund("nie_geschrieben_wird_geschrieben", "register", zustand=zustand))
    erlaubt = {}
    for ausnahme in register["ausnahmen"]:
        ort = f"{ausnahme['datei']}::{ausnahme['funktion']}"
        schluessel = (ausnahme["datei"], ausnahme["funktion"], ausnahme["sql"])
        erlaubt[schluessel] = ausnahme.get("anzahl", 1)
        if not ausnahme.get("grund"):
            befunde.append(_befund("ausnahme_ohne_grund", ort))
        befunde += _waechter_pruefen(ort, ausnahme.get("waechter", []), gelesen)
    for schluessel in sorted(set(dynamisch) | set(erlaubt)):
        if dynamisch.get(schluessel, 0) != erlaubt.get(schluessel, 0):
            befunde.append(_befund("sql_dynamisch", f"{schluessel[0]}::{schluessel[1]}", sql=schluessel[2], im_code=dynamisch.get(schluessel, 0),
                                   ausgenommen=erlaubt.get(schluessel, 0)))
    return befunde


def praedikat_befunde(wurzel=WURZEL):
    """Undefinierte Prädikate: in den Tabellen, in den Definitionen selbst und als Name in einem Aufruf von `praedikate.gilt` oder `praedikate.definition`."""
    befunde = [_befund("praedikat_undefiniert", ort, praedikat=name) for ort, name in praedikate.undefinierte()]
    befunde += [_befund("praedikat_definition", "praedikate.json", detail=f) for f in praedikate.definitionsfehler()]
    bekannt = praedikate.laden()["praedikate"]
    for datei, pfad in dateien(wurzel).items():
        leser = lesen(pfad)
        for funktion, aufruf in leser.aufrufe:
            f = aufruf.func
            if (isinstance(f, ast.Attribute) and isinstance(f.value, ast.Name) and leser.aliase.get(f.value.id, f.value.id) == "praedikate"
                    and f.attr in ("gilt", "definition") and aufruf.args):
                name = _text(aufruf.args[0])
                if name is not None and name not in bekannt:
                    befunde.append(_befund("praedikat_undefiniert", f"{datei}::{funktion}", praedikat=name))
    return befunde


def _wartezustaende(daten=None, warten=None):
    """RS-10: jeder Wartezustand mit Frist aus beiden Tabellen als (Datei, Ort, Zustand, Regel, erlaubte Werte). In `uebergaenge.json` jede Zeile unter
    `wartezustaende` mit `frist_min`, in `uebergaenge_warten.json` jeder Zustand mit warten true oder mit `frist_min`."""
    daten = uebergaenge.laden() if daten is None else daten
    warten = uebergaenge_warten.laden() if warten is None else warten
    ergebnis = []
    for ebene in uebergaenge.EBENEN:
        tabelle = daten.get(ebene) if isinstance(daten, dict) else None
        zustaende = tabelle.get("wartezustaende") if isinstance(tabelle, dict) else None
        for zustand, regel in (zustaende.items() if isinstance(zustaende, dict) else ()):
            if isinstance(regel, dict) and "frist_min" in regel:
                ergebnis.append(("uebergaenge.json", f"{ebene}.{zustand}", zustand, regel, uebergaenge.EMPFAENGER))
    tabellen = warten.get("tabellen") if isinstance(warten, dict) else None
    for name, tabelle in (tabellen.items() if isinstance(tabellen, dict) else ()):
        zustaende = tabelle.get("zustaende") if isinstance(tabelle, dict) else None
        for zustand, regel in (zustaende.items() if isinstance(zustaende, dict) else ()):
            if isinstance(regel, dict) and (regel.get("warten") is True or "frist_min" in regel):
                ergebnis.append(("uebergaenge_warten.json", f"{name}.{zustand}", zustand, regel, uebergaenge_warten.EMPFAENGER))
    return ergebnis


def empfaenger_befunde(daten=None, warten=None):
    """RS-10 (S-735-E1): Befund `wartezustand_ohne_empfaenger` für jeden Wartezustand mit Frist ohne gültiges Feld `empfaenger`, in beiden Tabellen.
    Gültig ist in `uebergaenge.json` ein Wert aus `uebergaenge.EMPFAENGER` (auch `offen`), in `uebergaenge_warten.json` einer aus
    `uebergaenge_warten.EMPFAENGER`."""
    return [_befund("wartezustand_ohne_empfaenger", f"{datei}:{ort}", zustand=zustand, wert=regel.get("empfaenger"), erlaubt=list(erlaubt))
            for datei, ort, zustand, regel, erlaubt in _wartezustaende(daten, warten) if regel.get("empfaenger") not in erlaubt]


def empfaenger_offen(daten=None, warten=None):
    """RS-10: Wartezustände mit `empfaenger` offen (den Wert setzt Gruender mit F7). Nur Hinweis, kein Befund: `main` gibt sie aus, der Exit-Code bleibt."""
    return [{"hinweis": "empfaenger_offen", "ort": f"{datei}:{ort}", "zustand": zustand}
            for datei, ort, zustand, regel, _ in _wartezustaende(daten, warten) if regel.get("empfaenger") == uebergaenge.EMPFAENGER_OFFEN]


def pruefen(wurzel=WURZEL, register=None):
    return statuswechsel(wurzel, register) + praedikat_befunde(wurzel) + empfaenger_befunde()


def main():
    befunde = pruefen()
    for b in befunde:
        print(json.dumps(b, ensure_ascii=False, sort_keys=True))
    for h in empfaenger_offen():  # RS-10: Hinweise zählen nicht als Befund
        print(json.dumps(h, ensure_ascii=False, sort_keys=True))
    print(f"statuslint: {len(befunde)} Befunde")
    return 1 if befunde else 0


if __name__ == "__main__":
    sys.exit(main())
