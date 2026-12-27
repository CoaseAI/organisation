"""S-629 bis S-631 und S-634 (Z-39 B-k4, Vorgabe Planprüfung P-1 bis P-3 und P-6): Regeln des Plan-Linters über die Texte des Plans. Nur lesend; Schwere, Schalter und Tor liegen in `planlinter`.

Das Trägerregister `internes Dokument` ist das Nachschlagewerk der Träger in der Fassung, deren sha256 die festen Listen des Architekten nennen. Eine Zeile
ist `| Träger | Stories | Quelle | Definition |`; Folgezeilen gehören zur Definition. Ob ein Träger zum Kriterium passt, prüft keine Regel.
"""
import ast
import fnmatch
import functools
import re
from pathlib import Path

import kern

REGISTER = Path(__file__).resolve().parent / "traegerregister.md"
KATALOG = Path(__file__).resolve().parent / "TESTKATALOG.md"
REGISTER_ZEILE = re.compile(r"^\| ([^|]+?) \| [^|]*? \| [^|]*? \|(.*)$")
# H-, G-, D-, T-, KA-, SV-, R-, RN-, ON-k, k…, M-, N-, Q-Begriff-, Z36-. `k…` heißt k<n>-<Name>: ein bloßes k1 ist der Schlüssel eines Kriteriums. Eine Rolle
# (T-PO) ist keine Kennung.
KENNUNG = re.compile(r"(?<![\w-])(?:Z36-\w+(?:[.-]\w+)*|Q-Begriff-\w+|ON-k\d+|KA-\w+|SV-\d+(?:\.\d+)*|H-k\d+(?:-\w+)+|(?:RN|[HGDTRMN])-\d+[a-z]?"
                     r"|k\d+-\w+(?:[.-]\w+)*)(?!\w)")
DATEI = re.compile(r"\.(?:csv|json|md|py|txt|ya?ml)$")


def _ungueltig(fehler):
    raise kern.Verweigert("planlinter_ungueltig", fehler=[fehler])


def _lesen(pfad, name):
    try:
        return pfad.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as grund:
        _ungueltig(f"{name}: {type(grund).__name__}")


def register():
    """{Träger: Inhalt} aus dem Trägerregister. Unlesbar oder ohne Zeile: verweigert mit `planlinter_ungueltig`."""
    zeilen = {}
    for zeile in _lesen(REGISTER, "traegerregister").splitlines():
        treffer = REGISTER_ZEILE.match(zeile)
        if treffer and treffer.group(1) != "Träger":
            inhalt = treffer.group(2).strip()
            zeilen[treffer.group(1)] = (inhalt[:-1] if inhalt.endswith("|") else inhalt).strip()
    return zeilen or _ungueltig("traegerregister: leer")


def stellen(plan):
    """[(Kennung der Stelle, Text)]: `was` und Kriterien der Stories und Features. Ziel und Epic gehören nicht dazu."""
    return [*((e["id"], e.get("was") or "") for e in [*plan["features"], *plan["stories"]]),
            *((f"{k['eintrag']}:{k['schluessel']}", k["messbar"]) for k in plan["kriterien"] if k["ebene"] in ("story", "feature"))]


@functools.lru_cache(maxsize=8)
def _muster(namen):
    """Muster für jeden Namen aus `namen` (der längste gilt) und für KENNUNG. Ein bloßer Buchstabe und ein Ziel (Z-39) sind im Text kein Träger: Sie stehen
    dort als Aufzählung und als Eintrag des Backlogs."""
    namen = sorted((n for n in namen if "-" in n and not re.fullmatch(r"Z-\d+", n)), key=lambda n: (-len(n), n))
    if not namen:
        return KENNUNG
    alle, eigene = ("|".join(map(re.escape, liste)) or r"(?!)" for liste in (namen, [n for n in namen if not KENNUNG.match(n)]))
    return re.compile(rf"(?<![\w-])(?:{alle})(?![\w-])|{KENNUNG.pattern}|(?<![\w-])(?:{eigene})(?!\w)")


def kennungen(text, namen=()):
    """[(von, bis, Kennung)] in der Reihenfolge des Textes: die Formen aus KENNUNG und jeder Name aus `namen`, auch anderer Form (A-04, FV-1). Steht an der
    Stelle ein Name (auch „ON-k11 Teil 1“), gilt der längste. Ein Dateiname ist keine Kennung."""
    return [(t.start(), t.end(), t.group()) for t in _muster(frozenset(namen)).finditer(text)
            if not DATEI.search(t.group()) and not re.match(r"\.(?:csv|json|md|py|txt|ya?ml)\b", text[t.end():])]


def p1(plan, daten):
    """P-1: Jede genannte Kennung hat im Trägerregister einen Eintrag mit nicht leerem Inhalt. Es gelten nur die Formen der Vorgabe (KENNUNG)."""
    traeger = register()
    return [(stelle, "traeger_ohne_inhalt", f"{k} hat im Trägerregister keinen Eintrag mit Inhalt")
            for stelle, text in stellen(plan) for k in sorted({k for _, _, k in kennungen(text, traeger)})
            if KENNUNG.match(k) and not traeger.get(k)]


# --- P-2: Testkatalog --------------------------------------------------------

T_NUMMER = re.compile(r"(?<![\w-])T-\d+(?!\w)")
SPALTEN = {"szenario": "szenario", "fall": "szenario", "soll": "soll", "erwartung": "soll", "testknoten": "knoten", "test": "knoten", "knoten": "knoten",
           "stand": "knoten"}
KNOTEN = re.compile(r"([\w./-]+\.py)?((?:::[\w*]+)+)")
# Eine Aufzählung darf Glieder enthalten, die kein Träger sind (B-k4, S-518): Buchstabe, Bindestrich und irgendwo eine Ziffer, dazu „Teil …“ und „Rest“.
TEIL = r"(?:\s+Teil(?:\s+(?:\d+|[a-z]|C-E\d+))?)?(?:\s+Rest)?"
TRENNER = r"\s*(?:[,/]|und|oder|sowie)\s*(?:und\s+)?"
GLIEDER = rf"(?:(?=[\w.-]*\d)[A-Za-z]\w*(?:[.-]\w+)+{TEIL}{TRENNER})*"
REIHE = re.compile(TEIL + TRENNER + GLIEDER)
NUTZT = re.compile(rf"\bnutzt(?:\s+(?:den|die)?\s*Träger)?:?\s*{GLIEDER}$", re.IGNORECASE)
REGRESSION = re.compile(rf"\bRegression(?:en)?(?:\s+zu)?:?\s*{GLIEDER}$", re.IGNORECASE)


def nennungen(text, namen=()):
    """[(Kennung, Art)], Art `nutzt` oder `regression`, wenn das Wort unmittelbar vor der Kennung oder vor der Aufzählung steht, in der sie steht; sonst `bau`."""
    fund, art, ende = [], "bau", None
    for von, bis, name in kennungen(text, namen):
        davor = text[:von]
        if NUTZT.search(davor):
            art = "nutzt"
        elif REGRESSION.search(davor):
            art = "regression"
        elif ende is None or not REIHE.fullmatch(text[ende:von]):
            art = "bau"
        fund.append((name, art))
        ende = bis
    return fund


def stories_lesen(db):
    """{Story: [Texte]}: `was` und aktuelle Kriterien jeder nicht verworfenen Story des Backlogs, auch abgenommener und solcher anderer Planungen."""
    stories = {z["id"]: [z["was"]] for z in db.execute("SELECT id, was FROM eintraege WHERE ebene = 'story' AND status != 'verworfen' ORDER BY id")}
    for k in db.execute("SELECT eintrag, messbar FROM kriterien k WHERE version = (SELECT MAX(version) FROM kriterien n WHERE n.eintrag = k.eintrag "
                        "AND n.schluessel = k.schluessel) ORDER BY eintrag, schluessel"):
        if k["eintrag"] in stories:
            stories[k["eintrag"]].append(k["messbar"])
    return stories


def _bauende(plan, namen=()):
    """{Kennung: Stories, die sie nennen, außer als nutzt oder Regression}."""
    bauende = {}
    for story, texte in plan["alle_stories"].items():
        for name, art in {n for t in texte for n in nennungen(t, namen)}:
            if art == "bau":
                bauende.setdefault(name, set()).add(story)
    return bauende


def katalog():
    """{T-Nummer: [Knoten]} der Zeilen des Testkatalogs, die Szenario (oder Fall), Soll (oder Erwartung) und einen Testknoten haben. Es zählen nur Tabellen, deren
    Kopf diese Spalten nennt. Ein Knoten ohne Datei gehört zur zuletzt genannten Datei der Tabelle."""
    eintraege, spalten, datei, vorige = {}, None, "", []
    for zeile in _lesen(KATALOG, "testkatalog").splitlines():
        if not zeile.startswith("|"):
            spalten, vorige = None, []
            continue
        zellen = [z.strip() for z in re.split(r"(?<!\\)\|", zeile)[1:]]
        if re.fullmatch(r"[|\s:-]+", zeile):
            spalten = {SPALTEN[kopf]: i for i, kopf in reversed(list(enumerate(re.sub(r"\(.*\)", "", z).strip().lower() for z in vorige))) if kopf in SPALTEN}
            datei = next(iter(re.findall(r"[\w./-]+\.py", " ".join(vorige))), "")
        elif spalten is not None:
            werte = {art: zellen[i] if i < len(zellen) else "" for art, i in spalten.items()}
            knoten = []
            for pfad, rest in KNOTEN.findall(werte.get("knoten", "")):
                datei = pfad or datei
                if datei:
                    knoten.append(datei + rest)
            if werte.get("szenario") and werte.get("soll") and knoten:
                for t in T_NUMMER.findall(zellen[0]):
                    eintraege.setdefault(t, []).extend(knoten)
        vorige = zellen
    return eintraege


def knoten_gibt_es(knoten):
    """Steht der Testknoten `datei.py::Klasse::test` (auch `datei.py::Klasse`, `datei.py::test`, mit `*`) in der Datei? `tests/` liegt unter plattformen."""
    datei, *teile = knoten.split("::")
    wurzel = KATALOG.parent if datei.startswith("tests/") else KATALOG.parent.parent
    try:
        baum = ast.parse((wurzel / datei).read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, SyntaxError, ValueError):
        return False
    namen = set()
    for oben in baum.body:
        if isinstance(oben, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            namen.add(oben.name)
        if isinstance(oben, ast.ClassDef):
            for f in oben.body:
                if isinstance(f, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    namen |= {f"{oben.name}::{f.name}", f.name}
    return any(fnmatch.fnmatchcase(n, "::".join(teile)) for n in namen)


def p2(plan, daten):
    """P-2: Jede genannte T-Nummer hat einen Eintrag im Testkatalog und genau eine bauende Story. Nur als Regression genannt braucht sie keine, wenn jeder ihrer
    Knoten schon existiert; eine Regression ohne Knoten ist immer ein Verstoß."""
    namen = register()
    eintraege, bauende, orte = katalog(), _bauende(plan, namen), {}
    for stelle, text in stellen(plan):
        for name, art in nennungen(text, namen):
            if T_NUMMER.fullmatch(name):
                orte.setdefault(name, []).append((stelle, art))
    fund = []
    for t, genannt in sorted(orte.items()):
        erste, regression = genannt[0][0], next((s for s, art in genannt if art == "regression"), None)
        da = bool(eintraege.get(t)) and all(knoten_gibt_es(k) for k in eintraege[t])
        bau = sorted(bauende.get(t, ()))
        if not eintraege.get(t):
            fund.append((erste, "test_ohne_eintrag", f"{t} steht nicht mit Szenario, Soll und Testknoten im Testkatalog"))
        if regression and not da:
            fund.append((regression, "test_ohne_bauende_story", f"{t} ist als Regression genannt, der Testknoten existiert nicht"))
        elif len(bau) > 1 or (not bau and not regression):
            fund.append((erste, "test_ohne_bauende_story", f"{t} hat {len(bau)} bauende Stories statt genau einer" + (f": {', '.join(bau)}" if bau else "")))
    return fund


# --- P-3: eindeutige Zuordnung -----------------------------------------------

def p3(plan, daten):
    """P-3: Jeder in diesem Plan genannte Träger hat genau eine bauende Story. Eine Nennung als nutzt (oder als Regression) zählt nicht als Bau. Die
    T-Nummern prüft P-2."""
    namen, orte = register(), {}
    for stelle, text in stellen(plan):
        for _, _, name in kennungen(text, namen):
            if not T_NUMMER.fullmatch(name):
                orte.setdefault(name, stelle)
    bauende, fund = _bauende(plan, namen), []
    for name, stelle in sorted(orte.items()):
        bau = sorted(bauende.get(name, ()))
        if len(bau) > 1:
            fund.append((stelle, "traeger_doppelt", f"{name} hat mehr als eine bauende Story: {', '.join(bau)}"))
        elif not bau:
            fund.append((stelle, "traeger_ohne_story", f"{name} hat keine bauende Story"))
    return fund


# --- P-6: Ablaufregeln -------------------------------------------------------

# Ein einzelner Zeilenumbruch trennt nur vor einem Listenpunkt oder einer Tabellenzeile.
SATZ = re.compile(r"(?<=[.;!?])\s+|\n\s*\n|\n(?=\s*(?:[-*•|#]|\d+[.)])\s)")
PLATZHALTER = re.compile(r"(?<![\w/-])[A-Za-z]\w*(?:-\w+)*-\*(?!\w|\.\w|/)")
COMMIT = re.compile(r"\bCommits?\b(?:-\w+)?[\s:=„“”\"'»«`(-]+([0-9a-f]{7,40})(?!\w)|(?<!\w)(?=[0-9a-f]*[0-9])(?=[0-9a-f]*[a-f])([0-9a-f]{7,40})(?!\w)",
                    re.IGNORECASE)
FESTE_LISTE = re.compile(r"\bfeste[nrm]?\s+(?:\w+\s+)?\w*liste[n]?\b", re.IGNORECASE)
DATEINAME = re.compile(r"[\w*./-]+\.(?:csv|json|md|py|txt|ya?ml)\b")
STUFEN = re.compile(r"(?:mehrere[rn]?|zwei(?:er)?|verschiedene[rn]?|beide[rn]?)\s+Pr(?:ü|ue)fstufen", re.IGNORECASE)
RUNDE = re.compile(r"\b(?:derselben|selben|gleichen|einer|einzigen)\s+Runde\b", re.IGNORECASE)
# „parallele Messläufe“, „Messläufe … parallel“ oder „parallel … Messläufe“ im selben Satz; nicht über ein „kein“ hinweg und nicht „nicht parallel“.
MESSLAUF = r"(?<![\w-])[\w-]*Messl(?:auf|äufe|aeufe)\w*"
NICHT = r"(?<!nicht )(?<!nicht mehr )(?<!nie )(?<!statt )"
GLEICHZEITIG = NICHT + r"\bparallel\b"
BIS = r"(?:(?!\bkeine?[nrms]?\b|Messl(?:auf|äufe|aeufe)).)*?"
PARALLEL = re.compile(rf"{NICHT}\bparallel\w*\s+(?:(?!kein)[\w-]+\s+){{0,3}}?{MESSLAUF}"
                      rf"|{MESSLAUF}{BIS}{GLEICHZEITIG}|{GLEICHZEITIG}{BIS}{MESSLAUF}", re.IGNORECASE | re.DOTALL)
VERNEINT = re.compile(r"\bkeine?[nr]?\s+(?:Funde?\s+(?:aus\s+|von\s+)?)?$", re.IGNORECASE)
TEXTFELDER = ("was", "wozu", "konsequenz", "qualitaet")


def _unverneint(muster, satz):
    """Trifft das Muster, ohne dass „kein“ (oder „keine Funde“) unmittelbar davor steht?"""
    return any(not VERNEINT.search(satz[:t.start()]) for t in muster.finditer(satz))


def ablauf_widersprueche(text):
    """Die Verstöße eines Textes gegen die Lint-Liste, je Satz."""
    fund = []
    for satz in SATZ.split(text or ""):
        if re.search(r"\bFunde?n?\b", satz, re.IGNORECASE) and _unverneint(STUFEN, satz) and RUNDE.search(satz):
            fund.append("Funde mehrerer Prüfstufen in derselben Runde")
        if re.search(r"\bvor\s+dem\s+Einspielen\b", satz, re.IGNORECASE) and _unverneint(PARALLEL, satz):
            fund.append("paralleler Messlauf vor dem Einspielen")
        fund += [f"fester Commit {t[1] or t[2]}" for t in COMMIT.finditer(satz)]
        if _unverneint(FESTE_LISTE, satz) and not DATEINAME.search(satz):
            fund.append("feste Liste ohne Datei")
        fund += [f"offene Platzhalterliste {t.group()}" for t in PLATZHALTER.finditer(satz)]
    return list(dict.fromkeys(fund))


def p6(plan, daten):
    """P-6: kein Widerspruch im Ablauf, geprüft an den Texten der Stories, Features und ihrer Kriterien (auch Messvorschrift)."""
    texte = [*((e["id"], e.get(f)) for e in [*plan["features"], *plan["stories"]] for f in TEXTFELDER),
             *((f"{k['eintrag']}:{k['schluessel']}", k.get(f)) for k in plan["kriterien"] if k["ebene"] in ("story", "feature") for f in ("messbar", "messung"))]
    return list(dict.fromkeys((stelle, "ablauf_widerspruch", w) for stelle, text in texte for w in ablauf_widersprueche(text)))
