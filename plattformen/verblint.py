"""S-615 (G-64, Z-40 A-k16): statischer Lint „jede Handlung hat ihr Verb“ und „keine Nachricht am Bus vorbei“.

Handlungen: jedes `ereignis` aus uebergaenge.json, jedes `durch` aus uebergaenge_warten.json und jede Handlung der Tabelle E-16 (`cli`, `intern`, `arten`).
Die Zuordnung liegt als Daten in verblint.json: {handlung, verb, verb_art, nachricht, an, grund}. `verb_art`: cli (Befehl des Parsers), werkzeug (MCP-Werkzeug,
`modul:funktion`), plattform (Funktion der Plattform, `modul:funktion`) oder offen (kein Weg im Code; nur die Handlungen in OHNE_WEG und nur mit Grund).
Eine Handlung aus E-16 hat immer einen Befehl der CLI. `nachricht`: ein Code aus model/codes.yaml oder null, dann steht der Grund dabei. Ein Code mit der Decke
`decke` geht nie an einen Agenten.
Bus: Außerhalb von bus.py schreibt kein SQL neue Zeilen in `nachrichten`, löscht dort oder ändert Absender, Empfänger, Code, Vorgang oder Inhalt; Ausnahmen mit
Grund stehen in verblint.json. Grenze: SQL mit einem erst zur Laufzeit bestimmten Tabellennamen und zusammengesetzte Zeichenketten sieht der Lint nicht.
Liest nur, ohne Modell. Checked by: tests/test_c_k16_lage.py (Linter).
S-615 (G-63 Teil C, Befund der Kriterienprüfung): Der Nachrichtenweg jeder Handlung wird aus dem Code geprüft (`wege`), nicht mehr nur ein handgelesener Grund.
Je Zeile `einstieg` (die Funktion `modul:funktion`, mit der die Handlung in der Plattform beginnt; bei verb_art werkzeug und plattform das Verb selbst, bei cli
eine Funktion, die der Befehl der CLI direkt nennt) und `sender` (die Funktionen, in denen ihre Nachricht entsteht). Die Klasse steht am Anfang von `grund`
(KLASSEN) oder ist fest (`nachricht` gesetzt). Gesendet heißt: ein Aufruf einer Funktion aus SENDEN in bus.py; der Code ist das Argument `code`, gelesen als
Literal, Konstante, einmalige Zuweisung, bedingter Ausdruck oder Funktion mit genau einer Rückgabe (so `bus.meldung_code`), sonst unbekannt. Prüfung: fest heißt,
die Sender senden genau diesen Code; „Kein fester Code“ heißt, sie senden mehr als einen oder einen berechneten; „Nur Nebenmeldung“ heißt, sie senden; jeder
Sender ist vom Einstieg aus über Verweise erreichbar (gleiches Modul oder `modul.funktion`). `./firma pruefen` ruft das nicht; org-modell ruft es als Befehl
(operator/uebergabe/linter/test_lint_model.py).
S-615 Nachbesserung (Befunde 1 bis 3 der Prüfung): „Keine Nachricht“ prüft den Rumpf des Einstiegs und jede Funktion bis TIEFE_WEG Verweise darunter
(`nachricht_im_weg`). Eine Zeile, deren Grund mit NUR_EINSTIEG beginnt („Keine Nachricht im Einstieg“), prüft nur den Rumpf des Einstiegs; das sagt sie
selbst, der Befehl zählt diese Zeilen, und `tief` nennt je Zeile die Funktionen bis TIEFE_WEG darunter, die senden. Grenze: Tiefer als TIEFE_WEG prüft der
Lint nicht. Bei cli mit Unterverb (`<befehl>.<aktion>`) muss der Einstieg im Zweig dieser Aktion stehen (`einstieg_nicht_im_verb`): Zweig ist der Rumpf einer
Bedingung `a.aktion == "<aktion>"` oder `a.aktion in (…)` (auch mit `or` und als bedingter Ausdruck), sonst der Teil des Befehls außerhalb aller solchen
Zweige anderer Aktionen. Grenze: Eine Aktion, die der Befehl über eine weitere Funktion der CLI verteilt, sieht der Lint dort nicht.
S-615 Nachbesserung (zweite Prüfung, Rest von Befund 2): Keine Zeile des Registers steht mehr in der Zwischenklasse NUR_EINSTIEG; jede Zeile „Keine Nachricht“
prüft der Lint bis TIEFE_WEG. Eine Zeile, die NUR_EINSTIEG wieder nutzt, ist in `pruefen` der Befund `nur_einstieg_ohne_tiefe` (`nur_einstieg_befunde`).
`wege` und `tief` behandeln solche Zeilen weiter wie zuvor, damit `tief` zeigt, was sie auslassen.
Liegt der Einstieg nicht auf dem Weg des Verbs (einstieg_nicht_im_befehl, einstieg_nicht_im_verb, einstieg_abweichend), meldet `_weg` nur diesen Befund: Was unter
einem falschen Einstieg sendet, ist nicht der Weg der Handlung."""
import argparse
import ast
import json
import re
import sys
from pathlib import Path

import handlung_weg
import statuslint
import uebergaenge
import uebergaenge_warten

WURZEL = Path(__file__).resolve().parent.parent
DATEI = Path(__file__).resolve().parent / "verblint.json"
VERB_ARTEN = ("cli", "werkzeug", "plattform", "offen")
AN = ("mensch", "agent", "beides")
FELDER = frozenset({"handlung", "verb", "verb_art", "nachricht", "an", "grund", "einstieg", "sender"})
# S-615: Funktionen in bus.py, die eine Nachricht anlegen; jede hat den Parameter `code`.
BUS = "bus"
SENDEN = ("_einfuegen", "systemnachricht", "plattform_senden", "mitteilung", "auftrag_an", "code_senden")
# S-615: Klasse einer Zeile ohne festen Code, am Anfang ihres Grundes.
KLASSEN = (("Keine Nachricht", "keine"), ("Kein fester Code", "berechnet"), ("Nur Nebenmeldung", "neben"))
UNBEKANNT = "?"  # ein Code, den der Lint nicht aus dem Code lesen kann
TIEFE = 4
# S-615 Nachbesserung (Befund 2): So viele Verweise unter dem Einstieg prüft „Keine Nachricht“ auf Senden (Einstieg → gerufene Funktion → deren Helfer).
TIEFE_WEG = 2
# S-615 Nachbesserung (Befund 2): Anfang des Grundes einer Zeile, die nur den Rumpf des Einstiegs prüft. Sie gehört zur Klasse „keine“ (KLASSEN).
NUR_EINSTIEG = "Keine Nachricht im Einstieg"
# S-734 Nachbesserung (Befund 1): die Ereignisse von wartet_mensch (S-733, D-6) haben wie konsequenz_onhold noch keinen Weg im Code.
OHNE_WEG = frozenset({"ereignis:konsequenz_onhold", "ereignis:mensch_warten", "ereignis:mensch_entschieden"})
GESCHUETZT = ("von", "an", "code", "vorgang", "inhalt")  # Spalten von `nachrichten`, die nur der Bus setzt
# Auf dem Text ohne `"`, Backtick und eckige Klammern (wie statuslint.sql_schreibt), mit oder ohne Schema davor.
_TABELLE = r"\s+(?:'?\w+'?\s*\.\s*)?'?nachrichten\b'?"
_NEU_ODER_WEG = re.compile(r"\b(?:insert(?:\s+or\s+\w+)?\s+into|replace\s+into|delete\s+from)" + _TABELLE, re.IGNORECASE)
_AENDERN = re.compile(r"\bupdate(?:\s+or\s+\w+)?" + _TABELLE, re.IGNORECASE)
_SET = re.compile(r"\s*(?:as\s+\w+\s+)?set\b", re.IGNORECASE)
_CODE = re.compile(r"^\s*- \{id: ([a-z0-9_.]+), decke: ([a-z]+)", re.MULTILINE)


def laden():
    return json.loads(DATEI.read_text(encoding="utf-8"))


def _befund(art, ort, **daten):
    return {"art": art, "ort": ort, **daten}


def handlungen():
    """{Handlung: Herkunft} mit Herkunft `uebergang` oder `e16`."""
    alle = {}
    for ebene in uebergaenge.EBENEN:
        alle.update({f"ereignis:{u['ereignis']}": "uebergang" for u in uebergaenge.laden()[ebene]["uebergaenge"]})
    for tabelle in uebergaenge_warten.laden()["tabellen"].values():
        alle.update({f"durch:{u['durch']}": "uebergang" for u in tabelle["uebergaenge"]})
    for zeile in handlung_weg.E16:
        for feld, name in (("cli", "cli"), ("intern", "intern"), ("arten", "art")):
            alle.update({f"{name}:{h}": "e16" for h in zeile[feld]})
    return alle


def befehle():
    """Jede Handlung, die der Parser der CLI kennt: `<befehl>` oder `<befehl>.<aktion>` (bei wahlfreier Aktion beides)."""
    import cli
    unter = next(a for a in cli._parser()._actions if isinstance(a, argparse._SubParsersAction))
    ergebnis = set()
    for name, teil in unter.choices.items():
        aktion = next((a for a in teil._actions if a.dest == "aktion"), None)
        if aktion is None or aktion.nargs == "?":
            ergebnis.add(name)
        if aktion is not None and aktion.choices:
            ergebnis |= {f"{name}.{wahl}" for wahl in aktion.choices}
    return ergebnis


def codes(wurzel):
    """{Code: Decke} aus model/codes.yaml. Ohne PyYAML: eine Zeile je Code."""
    return dict(_CODE.findall((Path(wurzel) / "model" / "codes.yaml").read_text(encoding="utf-8")))


def funktionen(wurzel):
    """(Funktionen der Plattform, Werkzeuge), je `modul:funktion`. Ein Werkzeug trägt `@kern.werkzeug` und steht in einer Liste WERKZEUGE."""
    alle, werkzeuge = set(), set()
    for pfad in sorted((Path(wurzel) / "plattformen").glob("*.py")):
        baum = ast.parse(pfad.read_text(encoding="utf-8"))
        gelistet = {e.id for k in baum.body if isinstance(k, ast.Assign) and any(getattr(z, "id", "") == "WERKZEUGE" for z in k.targets)
                    and isinstance(k.value, (ast.List, ast.Tuple)) for e in k.value.elts if isinstance(e, ast.Name)}
        for knoten in baum.body:
            if isinstance(knoten, ast.FunctionDef):
                name = f"{pfad.stem}:{knoten.name}"
                alle.add(name)
                if knoten.name in gelistet and any(isinstance(d, ast.Call) and getattr(d.func, "attr", "") == "werkzeug" for d in knoten.decorator_list):
                    werkzeuge.add(name)
    return alle, werkzeuge


def _zeile(zeile, herkunft, verben, bekannt):
    """Befunde einer Zeile."""
    ort, art, befunde = zeile["handlung"], zeile["verb_art"], []
    ohne_weg = art == "offen" and ort in OHNE_WEG and bool(zeile["grund"])
    if not ohne_weg:
        if not zeile["verb"] or art not in VERB_ARTEN or art == "offen":
            befunde.append(_befund("handlung_ohne_verb", ort))
        elif zeile["verb"] not in verben[art] or (herkunft == "e16" and art != "cli"):
            befunde.append(_befund("verb_unbekannt", ort, verb=zeile["verb"], verb_art=art))
    code, an = zeile["nachricht"], zeile["an"]
    if code is None:
        if not zeile["grund"]:
            befunde.append(_befund("nachricht_ohne_grund", ort))
    elif code not in bekannt:
        befunde.append(_befund("nachricht_unbekannt", ort, code=code))
    elif an not in AN:
        befunde.append(_befund("empfaenger_fehlt", ort, code=code))
    elif bekannt[code] == "decke" and an != "mensch":
        befunde.append(_befund("nachricht_an_agent_gesperrt", ort, code=code))
    return befunde


def verben(wurzel=WURZEL, register=None):
    """Befunde der Zuordnung: Handlung ohne Zeile oder ohne Verb, unbekanntes Verb, unbekannte oder gesperrte Nachricht, doppelte oder überzählige Zeile."""
    register = laden() if register is None else register
    soll, befunde, gesehen = handlungen(), [], set()
    alle, werkzeuge = funktionen(wurzel)
    arten, bekannt = {"cli": befehle(), "werkzeug": werkzeuge, "plattform": alle}, codes(wurzel)
    for zeile in register["handlungen"]:
        if set(zeile) != FELDER:
            befunde.append(_befund("felder_ungueltig", str(zeile.get("handlung", "?"))))
            gesehen.add(zeile.get("handlung"))
            continue
        ort = zeile["handlung"]
        if ort in gesehen:
            befunde.append(_befund("handlung_doppelt", ort))
        gesehen.add(ort)
        if ort not in soll:
            befunde.append(_befund("zeile_ueberzaehlig", ort))
        else:
            befunde += _zeile(zeile, soll[ort], arten, bekannt)
    return befunde + [_befund("handlung_ohne_verb", h) for h in sorted(set(soll) - gesehen)]


def _aendert_geschuetzt(sauber):
    """Ändert ein UPDATE auf `nachrichten` eine geschützte Spalte? Was sich nicht lesen lässt (Platzhalter im SET, kein SET, keine Zuweisung), zählt als ja."""
    for treffer in _AENDERN.finditer(sauber):
        rest = statuslint._oben(sauber[treffer.end():], ";")[0]
        satz = _SET.match(rest)
        if not satz:
            return True
        zuweisungen = statuslint._oben(rest[satz.end():], r"\bwhere\b")[0]
        if "{" in zuweisungen:
            return True
        for zuweisung in statuslint._oben(zuweisungen, ","):
            seiten = statuslint._oben(zuweisung, "=")
            if len(seiten) < 2 or set(re.findall(r"\w+", seiten[0].lower())) & set(GESCHUETZT):
                return True
    return False


def _am_bus_vorbei(text):
    sauber = " ".join(re.sub(r'["`\[\]]', "", text).split())
    return bool(_NEU_ODER_WEG.search(sauber)) or _aendert_geschuetzt(sauber)


def am_bus_vorbei(wurzel=WURZEL, register=None):
    """Befunde: SQL außerhalb von bus.py, das eine Nachricht anlegt, löscht oder in einer geschützten Spalte ändert. Eine Ausnahme ohne Stelle ist ein Befund."""
    register = laden() if register is None else register
    ausnahmen = {(a["datei"], a["funktion"]) for a in register["bus_ausnahmen"] if a.get("grund")}
    befunde, benutzt = [], set()
    for datei, pfad in statuslint.dateien(wurzel).items():
        if not datei.startswith("plattformen/") or datei == "plattformen/bus.py":
            continue
        for funktion, text, _ in statuslint.lesen(pfad).sql:
            if not text or not _am_bus_vorbei(text):
                continue
            if (datei, funktion) in ausnahmen:
                benutzt.add((datei, funktion))
            else:
                befunde.append(_befund("nachricht_am_bus_vorbei", f"{datei}::{funktion}"))
    return befunde + [_befund("ausnahme_ueberzaehlig", f"{d}::{f}") for d, f in sorted(ausnahmen - benutzt)]


# --- S-615: Nachrichtenweg je Handlung aus dem Code -----------------------------------------------------------------------------------------------------

_QUELLEN = {}  # ein Stand: (Pfad, mtime, Größe) je Datei → gelesene Quellen; ändert sich eine Datei, wird neu gelesen


def _quellen(wurzel):
    """{Modul: {funktionen: {Name: Knoten}, namen: {Name im Modul: Plattformmodul}, werte: {Konstante: Text}}} für jedes plattformen/*.py. `namen` kommt aus
    jedem `import` im Modul, auch einem späten in einer Funktion; `werte` nur aus Zuweisungen eines Textes auf oberster Ebene. Nur lesen: Das Ergebnis teilen
    sich die Aufrufer."""
    pfade = sorted((Path(wurzel) / "plattformen").glob("*.py"))
    stand = tuple((str(p), p.stat().st_mtime_ns, p.stat().st_size) for p in pfade)
    if stand in _QUELLEN:
        return _QUELLEN[stand]
    module = {p.stem for p in pfade}
    quellen = {}
    for pfad in pfade:
        baum = ast.parse(pfad.read_text(encoding="utf-8"))
        namen, werte = {}, {}
        for knoten in ast.walk(baum):
            if isinstance(knoten, ast.Import):
                namen.update({a.asname or a.name: a.name for a in knoten.names if a.name in module})
        for knoten in baum.body:
            if isinstance(knoten, ast.Assign) and isinstance(knoten.value, ast.Constant) and isinstance(knoten.value.value, str):
                werte.update({z.id: knoten.value.value for z in knoten.targets if isinstance(z, ast.Name)})
        quellen[pfad.stem] = {"funktionen": {k.name: k for k in baum.body if isinstance(k, ast.FunctionDef)}, "namen": namen, "werte": werte}
    _QUELLEN.clear()
    _QUELLEN[stand] = quellen
    return quellen


def _ziel(quellen, modul, knoten):
    """Die Funktion `modul:funktion`, die ein Name (im selben Modul) oder `modul.name` (importiertes Plattformmodul) nennt, sonst None."""
    q = quellen[modul]
    if isinstance(knoten, ast.Name) and knoten.id in q["funktionen"]:
        return f"{modul}:{knoten.id}"
    if isinstance(knoten, ast.Attribute) and isinstance(knoten.value, ast.Name):
        anderes = q["namen"].get(knoten.value.id)
        if anderes and knoten.attr in quellen[anderes]["funktionen"]:
            return f"{anderes}:{knoten.attr}"
    return None


def _knoten(quellen, name):
    modul, _, funktion = name.partition(":")
    return modul, quellen[modul]["funktionen"][funktion]


def _verweise(quellen, name, merker):
    """Die Funktionen, die der Rumpf von `name` nennt (aufgerufen oder als Wert), einmal je Funktion gelesen."""
    if name not in merker:
        modul, knoten = _knoten(quellen, name)
        merker[name] = {z for k in ast.walk(knoten) if (z := _ziel(quellen, modul, k))}
    return merker[name]


def _erreichbar(quellen, start, ziel, merker):
    """Führt ein Weg über Verweise von `start` zu `ziel`? `start` erreicht sich selbst."""
    offen, gesehen = [start], set()
    while offen:
        name = offen.pop()
        if name == ziel:
            return True
        if name in gesehen:
            continue
        gesehen.add(name)
        offen.extend(_verweise(quellen, name, merker) - gesehen)
    return False


def _wert(quellen, modul, funktion, knoten, tiefe=0):
    """Die Codes, die ein Ausdruck ergeben kann: Literal, Konstante des Moduls oder eines importierten, einmalige Zuweisung in der Funktion, bedingter Ausdruck
    oder Aufruf einer Funktion mit genau einer Rückgabe. Alles andere ist UNBEKANNT."""
    if tiefe > TIEFE:
        return {UNBEKANNT}
    if isinstance(knoten, ast.Constant) and isinstance(knoten.value, str):
        return {knoten.value}
    if isinstance(knoten, ast.IfExp):
        return _wert(quellen, modul, funktion, knoten.body, tiefe + 1) | _wert(quellen, modul, funktion, knoten.orelse, tiefe + 1)
    if isinstance(knoten, ast.Name):
        zuweisungen = [k.value for k in ast.walk(funktion) if isinstance(k, ast.Assign) and any(isinstance(z, ast.Name) and z.id == knoten.id for z in k.targets)]
        if len(zuweisungen) == 1:
            return _wert(quellen, modul, funktion, zuweisungen[0], tiefe + 1)
        if not zuweisungen and knoten.id in quellen[modul]["werte"]:
            return {quellen[modul]["werte"][knoten.id]}
        return {UNBEKANNT}
    if isinstance(knoten, ast.Attribute) and isinstance(knoten.value, ast.Name):
        anderes = quellen[modul]["namen"].get(knoten.value.id)
        return {quellen[anderes]["werte"][knoten.attr]} if anderes and knoten.attr in quellen[anderes]["werte"] else {UNBEKANNT}
    if isinstance(knoten, ast.Call):
        name = _ziel(quellen, modul, knoten.func)
        if name:
            anderes, gerufen = _knoten(quellen, name)
            rueckgaben = [k.value for k in ast.walk(gerufen) if isinstance(k, ast.Return) and k.value is not None]
            if len(rueckgaben) == 1:
                return _wert(quellen, anderes, gerufen, rueckgaben[0], tiefe + 1)
    return {UNBEKANNT}


def _code_im_ruf(quellen, modul, funktion, ruf, sende):
    """Die Codes eines Aufrufs von `bus:<sende>`: das Argument `code` (Schlüsselwort oder Stelle), ohne Angabe dessen Standardwert in bus.py."""
    gerufen = quellen[BUS]["funktionen"][sende]
    parameter = [a.arg for a in gerufen.args.args]
    if "code" not in parameter:
        return {UNBEKANNT}
    stelle = parameter.index("code")
    wert = next((k.value for k in ruf.keywords if k.arg == "code"), None)
    if wert is None and any(isinstance(a, ast.Starred) for a in ruf.args[:stelle + 1]):
        return {UNBEKANNT}
    if wert is None and stelle < len(ruf.args):
        wert = ruf.args[stelle]
    if wert is not None:
        return _wert(quellen, modul, funktion, wert)
    versatz = len(parameter) - len(gerufen.args.defaults)
    return _wert(quellen, BUS, gerufen, gerufen.args.defaults[stelle - versatz]) if stelle >= versatz else {UNBEKANNT}


def _sendungen(quellen, name):
    """Je Aufruf einer Funktion aus SENDEN direkt im Rumpf von `name` die Menge seiner Codes, in der Reihenfolge des Syntaxbaums."""
    modul, knoten = _knoten(quellen, name)
    rufe = []
    for ruf in ast.walk(knoten):
        if isinstance(ruf, ast.Call):
            ziel = _ziel(quellen, modul, ruf.func)
            if ziel and ziel.partition(":")[0] == BUS and ziel.partition(":")[2] in SENDEN:
                rufe.append(_code_im_ruf(quellen, modul, knoten, ruf, ziel.partition(":")[2]))
    return rufe


def gesendet(name, wurzel=WURZEL):
    """Die Codes, die `modul:funktion` direkt sendet (Vereinigung über `_sendungen`), leer ohne Senden."""
    return set().union(*_sendungen(_quellen(wurzel), name))


def _sendet(quellen, name):
    """S-615 Nachbesserung: Ruft der Rumpf von `name` eine Funktion aus SENDEN? Ohne die Codes zu lesen."""
    modul, knoten = _knoten(quellen, name)
    for ruf in ast.walk(knoten):
        if isinstance(ruf, ast.Call):
            ziel = _ziel(quellen, modul, ruf.func)
            if ziel and ziel.partition(":")[0] == BUS and ziel.partition(":")[2] in SENDEN:
                return True
    return False


def _im_weg(quellen, start, merker, tiefe=TIEFE_WEG):
    """S-615 Nachbesserung (Befund 2): Die Funktionen bis `tiefe` Verweise unter `start` (ohne `start` selbst), die senden, sortiert."""
    gesehen, rand, sender = {start}, [start], set()
    for _ in range(tiefe):
        neu = []
        for name in rand:
            for ziel in sorted(_verweise(quellen, name, merker) - gesehen):
                gesehen.add(ziel)
                neu.append(ziel)
                if ("sendet", ziel) not in merker:
                    merker[("sendet", ziel)] = _sendet(quellen, ziel)
                if merker[("sendet", ziel)]:
                    sender.add(ziel)
        rand = neu
    return sorted(sender)


def _aktionen(test):
    """S-615 Nachbesserung (Befund 3): Die Aktionen, die eine Bedingung `a.aktion == "x"`, `a.aktion in ("x", …)` oder ein `or` davon nennt; None, wenn die
    Bedingung nicht nur von der Aktion abhängt (dann laufen beide Seiten)."""
    if isinstance(test, ast.BoolOp) and isinstance(test.op, ast.Or):
        teile = [_aktionen(wert) for wert in test.values]
        return None if any(t is None for t in teile) else set().union(*teile)
    if not (isinstance(test, ast.Compare) and len(test.ops) == 1 and isinstance(test.left, ast.Attribute) and test.left.attr == "aktion"):
        return None
    rechts = test.comparators[0]
    if isinstance(test.ops[0], ast.Eq) and isinstance(rechts, ast.Constant) and isinstance(rechts.value, str):
        return {rechts.value}
    if (isinstance(test.ops[0], ast.In) and isinstance(rechts, (ast.Tuple, ast.List, ast.Set))
            and all(isinstance(e, ast.Constant) and isinstance(e.value, str) for e in rechts.elts)):
        return {e.value for e in rechts.elts}
    return None


def _im_zweig(knoten, aktion):
    """S-615 Nachbesserung (Befund 3): Die Knoten unter `knoten`, die bei dieser Aktion laufen können. An einer Bedingung über die Aktion (`_aktionen`) nur ihr
    Rumpf, wenn sie die Aktion nennt, sonst nur ihr `else`; alles andere ganz."""
    aktionen = _aktionen(knoten.test) if isinstance(knoten, (ast.If, ast.IfExp)) else None
    if aktionen is None:
        yield knoten
        for kind in ast.iter_child_nodes(knoten):
            yield from _im_zweig(kind, aktion)
        return
    teil = knoten.body if aktion in aktionen else knoten.orelse
    for kind in [knoten.test, *(teil if isinstance(teil, list) else [teil])]:
        yield from _im_zweig(kind, aktion)


def _verweise_der_aktion(quellen, befehl, aktion, merker):
    """S-615 Nachbesserung (Befund 3): Die Funktionen, die der Befehl der CLI im Zweig dieser Aktion nennt."""
    schluessel = (befehl, aktion)
    if schluessel not in merker:
        modul, knoten = _knoten(quellen, befehl)
        merker[schluessel] = {z for k in _im_zweig(knoten, aktion) if (z := _ziel(quellen, modul, k))}
    return merker[schluessel]


def befehl_funktionen():
    """{Befehl der CLI: `cli:<Funktion>`}, die Funktion, die der Parser für den Befehl ruft (`funktion` im Unterparser)."""
    import cli
    unter = next(a for a in cli._parser()._actions if isinstance(a, argparse._SubParsersAction))
    ergebnis = {}
    for name, teil in unter.choices.items():
        funktion = teil.get_default("funktion")
        if funktion is not None and getattr(funktion, "__module__", "") == "cli":
            ergebnis[name] = f"cli:{funktion.__name__}"
    return ergebnis


def klasse(zeile):
    """fest (mit `nachricht`), sonst die Klasse aus dem Anfang des Grundes (KLASSEN) oder None."""
    if zeile["nachricht"] is not None:
        return "fest"
    return next((k for anfang, k in KLASSEN if str(zeile["grund"] or "").startswith(anfang)), None)


def nur_einstieg(zeile):
    """S-615 Nachbesserung (Befund 2): Klasse „keine“, geprüft nur am Rumpf des Einstiegs (Grund beginnt mit NUR_EINSTIEG)."""
    return klasse(zeile) == "keine" and str(zeile["grund"] or "").startswith(NUR_EINSTIEG)


def _weg(zeile, quellen, funktionen, befehle_, merker):
    """Befunde des Nachrichtenwegs einer Zeile."""
    ort, art, einstieg, sender = zeile["handlung"], zeile["verb_art"], zeile["einstieg"], zeile["sender"]
    if not isinstance(einstieg, str) or not isinstance(sender, list) or not all(isinstance(s, str) for s in sender):
        return [_befund("weg_ungueltig", ort)]
    if art == "offen":
        return [] if not einstieg and not sender else [_befund("weg_ohne_verb", ort)]
    if einstieg not in funktionen:
        return [_befund("einstieg_unbekannt", ort, einstieg=einstieg)]
    befunde = []
    if art == "cli":
        oben, _, aktion = str(zeile["verb"]).partition(".")
        befehl = befehle_.get(oben)
        if befehl is None or befehl not in funktionen or einstieg not in _verweise(quellen, befehl, merker):
            befunde.append(_befund("einstieg_nicht_im_befehl", ort, einstieg=einstieg, befehl=befehl or ""))
        elif aktion and einstieg not in _verweise_der_aktion(quellen, befehl, aktion, merker):  # S-615 Nachbesserung (Befund 3)
            befunde.append(_befund("einstieg_nicht_im_verb", ort, einstieg=einstieg, befehl=befehl, aktion=aktion))
    elif einstieg != zeile["verb"]:
        befunde.append(_befund("einstieg_abweichend", ort, einstieg=einstieg, verb=zeile["verb"]))
    if befunde:
        # Der Einstieg liegt nicht auf dem Weg des Verbs: Was unter ihm sendet, ist nicht der Weg dieser Handlung. Wie bei einstieg_unbekannt nur dieser Befund.
        return befunde
    art_weg = klasse(zeile)
    if art_weg is None:
        return befunde + [_befund("grund_ohne_klasse", ort)]
    if art_weg == "keine":
        if sender:
            return befunde + [_befund("sender_bei_keiner_nachricht", ort, sender=sender)]
        rufe = _sendungen(quellen, einstieg)
        if rufe:
            return befunde + [_befund("nachricht_im_einstieg", ort, einstieg=einstieg, codes=sorted(set().union(*rufe)))]
        if nur_einstieg(zeile):
            return befunde
        tief_ = _im_weg(quellen, einstieg, merker)  # S-615 Nachbesserung (Befund 2): auch die gerufenen Funktionen
        return befunde + ([_befund("nachricht_im_weg", ort, einstieg=einstieg, sender=tief_, tiefe=TIEFE_WEG)] if tief_ else [])
    if not sender:
        return befunde + [_befund("sender_fehlt", ort)]
    codes, fehler = set(), []
    for name in sender:
        if name not in funktionen:
            fehler.append(_befund("sender_unbekannt", ort, sender=name))
            continue
        rufe = _sendungen(quellen, name)
        if not rufe:
            fehler.append(_befund("sender_sendet_nicht", ort, sender=name))
            continue
        if not _erreichbar(quellen, einstieg, name, merker):
            fehler.append(_befund("sender_nicht_erreichbar", ort, sender=name, einstieg=einstieg))
        codes |= set().union(*rufe)
    if fehler:
        return befunde + fehler
    if art_weg == "fest" and codes != {zeile["nachricht"]}:
        befunde.append(_befund("nachricht_abweichend", ort, code=zeile["nachricht"], codes=sorted(codes)))
    if art_weg == "berechnet" and len(codes) == 1 and UNBEKANNT not in codes:
        befunde.append(_befund("code_fest", ort, code=next(iter(codes))))
    return befunde


def wege(wurzel=WURZEL, register=None):
    """S-615: Befunde der Nachrichtenwege. Zeilen mit falschen Feldern oder ohne Handlung meldet `verben`, hier zählen sie nicht."""
    register = laden() if register is None else register
    soll, quellen, merker = handlungen(), _quellen(wurzel), {}
    funktionen = {f"{m}:{n}" for m, q in quellen.items() for n in q["funktionen"]}
    befehle_ = befehl_funktionen()
    befunde = []
    for zeile in register["handlungen"]:
        if isinstance(zeile, dict) and set(zeile) == FELDER and zeile["handlung"] in soll:
            befunde += _weg(zeile, quellen, funktionen, befehle_, merker)
    return befunde


def wege_zahl(register=None):
    """Zähler: Zeilen, deren Nachrichtenweg `wege` aus dem Code prüft (alle außer verb_art offen)."""
    return sum(z["verb_art"] != "offen" for z in (laden() if register is None else register)["handlungen"])


def tief(wurzel=WURZEL, register=None):
    """S-615 Nachbesserung (Befund 2): {Handlung: Funktionen bis TIEFE_WEG unter dem Einstieg, die senden} je Zeile „Keine Nachricht im Einstieg“ (`nur_einstieg`)
    mit solchen Funktionen. Kein Befund: Es zeigt, was diese Zeilen nicht prüfen. Zeilen mit falschen Feldern oder unbekanntem Einstieg zählen nicht."""
    register = laden() if register is None else register
    soll, quellen, merker = handlungen(), _quellen(wurzel), {}
    funktionen = {f"{m}:{n}" for m, q in quellen.items() for n in q["funktionen"]}
    ergebnis = {}
    for zeile in register["handlungen"]:
        if (isinstance(zeile, dict) and set(zeile) == FELDER and zeile["handlung"] in soll and zeile["verb_art"] != "offen" and nur_einstieg(zeile)
                and isinstance(zeile["einstieg"], str) and zeile["einstieg"] in funktionen):
            sender = _im_weg(quellen, zeile["einstieg"], merker)
            if sender:
                ergebnis[zeile["handlung"]] = sender
    return ergebnis


def nur_einstieg_zahl(register=None):
    """S-615 Nachbesserung (Befund 2): Zähler: Zeilen „Keine Nachricht im Einstieg“, die nur am Rumpf des Einstiegs geprüft sind."""
    return sum(isinstance(z, dict) and set(z) == FELDER and nur_einstieg(z) for z in (laden() if register is None else register)["handlungen"])


def nur_einstieg_befunde(register=None):
    """S-615 Nachbesserung (zweite Prüfung, Rest von Befund 2): Befund `nur_einstieg_ohne_tiefe` je Zeile der Zwischenklasse NUR_EINSTIEG. Die Klasse prüft nur
    den Rumpf des Einstiegs; ein später eingefügter Sender in einer gerufenen Funktion bliebe so unbemerkt. Jede Zeile ohne Nachricht gehört in „Keine Nachricht“."""
    register = laden() if register is None else register
    return [_befund("nur_einstieg_ohne_tiefe", z["handlung"]) for z in register["handlungen"] if isinstance(z, dict) and set(z) == FELDER and nur_einstieg(z)]


def gefuellt(register=None):
    """Zähler: Handlungen mit festem Nachrichtencode; nur an ihnen greifen die Prüfungen von Code, Empfänger und Decke."""
    return sum(z["nachricht"] is not None for z in (laden() if register is None else register)["handlungen"])


def ohne_cli(register=None):
    """Zähler ohne Befund: Handlungen, deren Verb kein Befehl der CLI ist."""
    return sum(z["verb_art"] != "cli" for z in (laden() if register is None else register)["handlungen"])


def pruefen(wurzel=WURZEL, register=None):
    return verben(wurzel, register) + wege(wurzel, register) + nur_einstieg_befunde(register) + am_bus_vorbei(wurzel, register)


def main():
    befunde = pruefen()
    for b in befunde:
        print(json.dumps(b, ensure_ascii=False, sort_keys=True))
    print(f"verblint: {len(befunde)} Befunde, {ohne_cli()} Handlungen ohne Befehl der CLI, {gefuellt()} mit festem Nachrichtencode, "
          f"{nur_einstieg_zahl()} Wege ohne Nachricht nur am Einstieg geprüft, davon {len(tief())} mit Senden in gerufenen Funktionen bis Tiefe {TIEFE_WEG} "
          f"(verblint.tief), {wege_zahl()} von {len(laden()['handlungen'])} Nachrichtenwegen aus dem Code geprüft")
    return 1 if befunde else 0


if __name__ == "__main__":
    sys.exit(main())
