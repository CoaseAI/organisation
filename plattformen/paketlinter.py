"""S-601 (Z-40 k7; ON-k11 Teil 1, R-23, R-6): Paket-Linter vor dem Go und Zustandsautomat des Antrags zu unumstoesslich.yaml (R-34).

Der Linter ist deterministisch und versioniert. Er führt nichts aus dem Paket aus; jede Datei ist Daten. Ein Einwand trägt Regel-ID, Schwere, Datei und Grund,
nie Fundtext. Was er nicht lesen oder auswerten kann, ist ein Einwand, nie still grün. Die Listen pflegt die Einheit M: `paketregeln.json` und die dort genannte
Formenliste im Hauptzweig des Produkts, gelesen als Git-Objekt, nie aus dem Paket oder einem Arbeitsbaum. Fehlt eine Liste oder ist sie ungültig, ist jede
Regel rot. Feldnamen und Form der Listen sind Entwurf (keine Quelle nennt sie), Inhalte stehen hier keine.

Geprüft wird jeder Text vor der Ersetzung und so, wie er nach der Ersetzung aus der Faktenliste steht (die Ersetzung als wörtliches Einsetzen ist Entwurf).
Offen, keine Quelle sagt es: wie eine Regel ausgewiesen wird, die nicht zutrifft (Produkt ohne Web-Inhalt). Bis dahin gelten alle sechs Regeln für jedes
Produkt, eine Ausnahme gibt es nicht; ohne Anleitung, Faktenliste und Listen ist ein solches Paket rot, nie still grün.

Schalter: `paketlinter_regeln.json` (`gilt_ab`), im Auslieferungsstand `linter` aus und `go_regeln` (R-6) an. Der Linter verweigert nur das
Anlegen eines go-Schritts und den Vermerk ok des Stabs; Gruenders Go (X6) prüft er nicht. Kein Parameter übergeht ihn, und er gibt niemandem ein Recht.

Der Automat hat genau drei Zustände, keinen Zustand `erteilt`. Er speichert nichts: Der Zustand folgt aus den Kettenzeilen `paketlinter.zustand`, die nur
`uebergang` schreibt. Kein Werkzeug und kein Verb ruft ihn (das ist S-603). Eine andere Prüfsumme ist ein neuer Antrag.

S-603 (Z-40 k7, R-34, NZ-1; Entscheidung des Gründers 03.12.: jetzt bauen, ausgeschaltet): Der Architekt führt den Antrag mit `uebergang_architekt` durch
dieselben drei Zustände, mit denselben Prüfungen. Die Befugnis hängt am Schalter `paketlinter.schalter` (Kettenzeile, keine Tabelle), ausgeliefert aus: Ohne
Zeile, mit anderem oder unlesbarem Stand verweigert sie `antrag_architekt_aus`, bevor sie etwas liest. Ein- und ausschalten nur der Gründer im eigenen Terminal
(`./firma paketantrag schalter an|aus --grund …`, `schalter_mensch`); kein Werkzeug, keine Konfiguration, keine Vollmacht, kein Dauerauftrag. Der Weg erteilt
nichts und gibt kein Go (NZ-1, X6 unverändert)."""
import csv
import hashlib
import html
import io
import json
import os
import re
import stat
import subprocess
import unicodedata
import xml.etree.ElementTree as ET
from html.parser import HTMLParser
from pathlib import Path
from xml.parsers import expat

import kern

VERSION = 1
SCHWERE = "hoch"  # jede Weigerung eines Linters
REGELN = {"PK-1": "Dateien der Übertragungsanleitung liegen im Paket", "PK-2": "Marken, Faktenliste und Ersetzung stimmen überein",
          "PK-3": "Ziel-URL entspricht dem Zweck", "PK-4": "Inhaltsgrenzen und Namenssuche", "PK-5": "bekannte Grenzen des Web-Werkzeugs",
          "PK-6": "SVG-Formen nach der Formenliste"}
REGELN_ANTRAG = {"AN-1": "Ziel ist genau unumstoesslich.yaml", "AN-2": "Antrag ist lesbar und in der Form", "AN-3": "Inhalt gleich der Vorlage (S-9, D-8)"}
SCHALTER_DATEI = Path(__file__).resolve().parent / "paketlinter_regeln.json"
ZUSTAENDE_DATEI = Path(__file__).resolve().parent / "paketlinter_zustaende.json"
TEILE = ("linter", "go_regeln")
LISTE = "paketregeln.json"
LISTE_MAX_BYTES = 200 * 1024
ANTRAG_MAX_BYTES = 200 * 1024
REGULAER = ("100644", "100755")
HTML_ENDUNGEN = (".html", ".htm")
XML_ENDUNGEN = (".xml", ".xhtml", ".xht")
MARKE = "\ue000"  # Grenze zwischen Elementen oder an einer Ersetzung: beim Vergleich nichts oder Leerraum
SVG_NAMENSRAUM = "http://www.w3.org/2000/svg"
SVG_MIT_PRAEFIX = re.compile(r"<[^\s<>/]+:svg\b")
SVG_ENDUNGEN = (".svg", ".svgz")
SHA256 = re.compile(r"[0-9a-f]{64}")
PFAD = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.-]*(/[A-Za-z0-9_][A-Za-z0-9_.-]*)*")
LISTE_FELDER = frozenset({"version", "anleitung", "marken", "fakten", "url_je_zweck", "inhaltsgrenzen", "namen", "web_grenzen", "svg_formen", "binaer_endungen"})
ANLEITUNG_FELDER = frozenset({"datei", "datei_marke", "url_marke"})
FAKTEN_FELDER = frozenset({"datei", "spalte_marke", "spalte_ersetzung", "marke_anfang", "marke_ende"})


def _sha(daten):
    return hashlib.sha256(daten).hexdigest()


def _ohne_doppelte(paare):
    if len({k for k, _ in paare}) != len(paare):
        raise ValueError("doppelter Schlüssel")
    return dict(paare)


def _json(text):
    return json.loads(text, object_pairs_hook=_ohne_doppelte)


# --- Schalter ----------------------------------------------------------------

def _schalter():
    return json.loads(SCHALTER_DATEI.read_text(encoding="utf-8"))["gilt_ab"]


def gilt(teil, erstellt):
    """Gilt der Teil (`linter`, `go_regeln`) für einen go-Schritt, der zu `erstellt` angelegt ist? Leer in den Daten heißt nein. Unlesbar, unbekannt oder kein
    Zeitpunkt: `paketlinter_ungueltig`, nie nein."""
    try:
        ab = _schalter()
        wert = ab[teil]
        if set(ab) != set(TEILE) or not isinstance(wert, str):
            raise ValueError
        if not wert:
            return False
        ab_zeit = kern.zeit_lesen(wert)
    except (OSError, ValueError, KeyError, TypeError, kern.Verweigert):
        raise kern.Verweigert("paketlinter_ungueltig", stelle=f"gilt_ab: {teil}") from None
    return kern.zeit_lesen(erstellt) >= ab_zeit


# --- Listen der Einheit M (Form ohne Werte) ----------------------------------

def _text(wert):
    return isinstance(wert, str) and bool(wert.strip())


def _texte(wert, leer=False):
    return isinstance(wert, list) and (leer or bool(wert)) and all(_text(w) for w in wert) and len(set(wert)) == len(wert)


def _pfad(wert):
    return isinstance(wert, str) and bool(PFAD.fullmatch(wert))


def liste_gueltig(daten):
    """Hat `paketregeln.json` genau die Felder und Formen? Leere Namen, Grenzen und Zwecke sind ungültig (nicht gepflegt), keine Marken sind erlaubt."""
    if not isinstance(daten, dict) or set(daten) != LISTE_FELDER or type(daten["version"]) is not int or daten["version"] != VERSION:
        return False
    anleitung, fakten, urls = daten["anleitung"], daten["fakten"], daten["url_je_zweck"]
    if not isinstance(anleitung, dict) or set(anleitung) != ANLEITUNG_FELDER or not _pfad(anleitung["datei"]):
        return False
    if not _text(anleitung["datei_marke"]) or not _text(anleitung["url_marke"]) or anleitung["datei_marke"] == anleitung["url_marke"]:
        return False
    if not isinstance(fakten, dict) or set(fakten) != FAKTEN_FELDER or not _pfad(fakten["datei"]):
        return False
    if not all(_text(fakten[f]) for f in FAKTEN_FELDER) or fakten["spalte_marke"] == fakten["spalte_ersetzung"]:
        return False
    if not isinstance(urls, dict) or not urls or not all(_text(z) and _texte(u) for z, u in urls.items()):
        return False
    if not all(_texte(daten[f]) and all(_norm(w) for w in daten[f]) for f in ("inhaltsgrenzen", "namen", "web_grenzen")):
        return False  # was sich zu nichts normalisiert, träfe alles oder nichts
    if not _texte(daten["marken"], leer=True) or not _pfad(daten["svg_formen"]):
        return False
    return _texte(daten["binaer_endungen"], leer=True) and all(re.fullmatch(r"\.[a-z0-9]+", e) and e not in HTML_ENDUNGEN + SVG_ENDUNGEN
                                                              for e in daten["binaer_endungen"])


def formen_gueltig(daten):
    return isinstance(daten, dict) and set(daten) == {"elemente"} and _texte(daten["elemente"])


def _git_text(produkt, pfad):
    """Text einer regulären Datei im Hauptzweig des Produkts, als Git-Objekt; None, wenn es sie so nicht gibt."""
    import integration  # spät: integration importiert planung
    zweig = integration.hauptzweig(produkt)
    if not zweig:
        return None
    repo = integration._repo(produkt)
    lauf = integration._git(repo, *integration.OHNE_ERSATZ, "ls-tree", "-l", "-z", "--full-tree", f"refs/heads/{zweig}", "--", pfad)
    zeilen = [z for z in lauf.stdout.split("\0") if z]
    if lauf.returncode != 0 or len(zeilen) != 1:
        return None
    kopf, _, name = zeilen[0].partition("\t")
    felder = kopf.split()
    if name != pfad or len(felder) != 4 or felder[0] not in REGULAER or not felder[3].isdigit() or int(felder[3]) > LISTE_MAX_BYTES:
        return None
    blob = integration._git(repo, *integration.OHNE_ERSATZ, "cat-file", "blob", felder[2])
    return blob.stdout if blob.returncode == 0 and "�" not in blob.stdout else None


def listen_lesen(produkt):
    """{liste, formen, sha256, grund}. Mit `grund` (liste_fehlt, liste_ungueltig) sind beide Listen None."""
    leer = {"liste": None, "formen": None, "sha256": "", "grund": ""}
    try:
        if not (kern.home() / "produkte" / produkt).is_dir():
            return {**leer, "grund": "liste_fehlt"}
        roh = _git_text(produkt, LISTE)
        if roh is None:
            return {**leer, "grund": "liste_fehlt"}
        liste = _json(roh)
        if not liste_gueltig(liste):
            return {**leer, "grund": "liste_ungueltig"}
        formen_roh = _git_text(produkt, liste["svg_formen"])
        if formen_roh is None:
            return {**leer, "grund": "liste_fehlt"}
        formen = _json(formen_roh)
        if not formen_gueltig(formen):
            return {**leer, "grund": "liste_ungueltig"}
    except (OSError, ValueError, RecursionError, subprocess.SubprocessError, kern.Verweigert):  # auch eine unsichere Git-Konfiguration: rot, nie grün
        return {**leer, "grund": "liste_fehlt"}
    return {"liste": liste, "formen": formen, "sha256": _sha((roh + "\0" + formen_roh).encode("utf-8")), "grund": ""}


# --- Regeln ------------------------------------------------------------------

def _einwand(regel, datei, grund):
    return {"regel": regel, "schwere": SCHWERE, "datei": datei, "grund": grund}


def _norm(text):
    """Für den Vergleich: NFKC, ohne unsichtbare Zeichen, ohne Groß und Klein, Leerraum einfach."""
    text = unicodedata.normalize("NFKC", text).casefold()
    return " ".join("".join(z for z in text if unicodedata.category(z) != "Cf").split())


def _vergleich(text):
    """Zwei normalisierte Fassungen: jede Grenze ist ein Zeichen MARKE (neben Leerraum nur der Leerraum), und ohne Grenzen."""
    norm = re.sub(f"{MARKE}+", MARKE, _norm(text))
    norm = re.sub(f"[ {MARKE}]* [ {MARKE}]*", " ", norm)
    return norm, _norm(text.replace(MARKE, ""))


def _muster(wort):
    """Sucht das normalisierte Wort. Eine Grenze darf mitten im Wort stehen („ge<b>heim</b>“) und für den Leerraum („a<br>b“), auch beides zugleich."""
    teile = [f"{MARKE}?".join(re.escape(z) for z in stueck) for stueck in _norm(wort).split(" ")]
    return re.compile(f"[ {MARKE}]".join(teile))


class _Html(HTMLParser):
    """Sammelt den sichtbaren Text, mit einer Grenze je Tag und Kommentar, und die Elemente in eingebettetem SVG."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.teile, self.formen, self.tiefe, self.svg = [], [], 0, 0

    def handle_data(self, data):
        self.teile.append(data)

    def handle_comment(self, data):
        self.teile.append(MARKE)

    handle_decl = handle_pi = unknown_decl = handle_comment

    def handle_starttag(self, tag, attrs):
        self.teile.append(MARKE)
        if tag == "svg":
            self.tiefe += 1
            self.svg += 1
        if self.tiefe:
            self.formen.append(tag)

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag == "svg":
            self.tiefe -= 1

    def handle_endtag(self, tag):
        self.teile.append(MARKE)
        if tag == "svg" and self.tiefe:
            self.tiefe -= 1


def _html(text):
    leser = _Html()
    leser.feed(text)
    leser.close()
    return leser


def _endung(name):
    return os.path.splitext(name)[1].lower()


def _texte_lesen(gelesen, liste):
    """({Name: Text}, Einwände). Binär ist eine Datei nur mit einer Endung aus der Liste und nur, wenn sie kein Text ist."""
    texte, einwaende = {}, []
    for name, daten in gelesen:
        try:
            text = daten.decode("utf-8")
        except UnicodeDecodeError:
            text = None
        if text is not None and "\0" not in text:
            texte[name] = text.removeprefix("﻿")
        elif _endung(name) not in liste["binaer_endungen"]:
            einwaende.append(_einwand("PK-4", name, "nicht_lesbar"))
    return texte, einwaende


def _pk1_pk3(namen, texte, zweck, liste):
    """Anleitung: Jede Zeile mit `datei_marke` nennt eine Datei des Pakets, jede mit `url_marke` eine Ziel-URL."""
    regel = liste["anleitung"]
    text = texte.get(regel["datei"])
    if text is None:
        return [_einwand("PK-1", "", "anleitung_fehlt"), _einwand("PK-3", "", "anleitung_fehlt")]
    zeilen = [z.strip() for z in text.splitlines()]
    dateien = [z[len(regel["datei_marke"]):].strip() for z in zeilen if z.startswith(regel["datei_marke"])]
    urls = [z[len(regel["url_marke"]):].strip() for z in zeilen if z.startswith(regel["url_marke"])]
    einwaende = []
    if not dateien:
        einwaende.append(_einwand("PK-1", regel["datei"], "anleitung_ohne_datei"))
    if any(d not in namen for d in dateien):
        einwaende.append(_einwand("PK-1", regel["datei"], "datei_fehlt"))
    erlaubt = liste["url_je_zweck"].get(zweck)
    if erlaubt is None:
        einwaende.append(_einwand("PK-3", "", "zweck_ohne_url"))
    elif not urls:
        einwaende.append(_einwand("PK-3", regel["datei"], "url_fehlt"))
    elif any(u not in erlaubt for u in urls):
        einwaende.append(_einwand("PK-3", regel["datei"], "url_passt_nicht"))
    return einwaende


def _marken_muster(regel):
    return re.compile(re.escape(regel["marke_anfang"]) + r"(.*?)" + re.escape(regel["marke_ende"]), re.DOTALL)


def _ersetzt(texte, liste, ersetzung, form):
    """{Name: Text nach der Ersetzung}, nur Dateien mit einer bekannten Marke. `form` macht aus dem Wert der Faktenliste den eingesetzten Text."""
    regel, muster = liste["fakten"], _marken_muster(liste["fakten"])

    def einsetzen(fund):
        wert = ersetzung.get(fund.group(1).strip())
        return fund.group(0) if wert is None else form(wert)
    neu = {n: muster.sub(einsetzen, t) for n, t in texte.items() if n != regel["datei"]}
    return {n: t for n, t in neu.items() if t != texte[n]}


def _pk2(texte, liste):
    """(Einwände, Ersetzung je Marke). Die benutzten Marken sind genau die Marken der Faktenliste, jede ist gepflegt und hat genau eine Ersetzung. Die
    Gegenrichtung verlangt der Linter bewusst nicht: Eine gepflegte Marke, die dieses Paket nicht benutzt, ist kein Einwand (die Liste gilt je Produkt)."""
    regel = liste["fakten"]
    text = texte.get(regel["datei"])
    if text is None:
        return [_einwand("PK-2", "", "fakten_fehlt")], {}
    try:
        leser = csv.DictReader(io.StringIO(text, newline=""), strict=True)
        spalten, zeilen = leser.fieldnames or [], list(leser)
    except csv.Error:
        return [_einwand("PK-2", regel["datei"], "fakten_ungueltig")], {}
    ungleich = len(set(spalten)) != len(spalten) or not {regel["spalte_marke"], regel["spalte_ersetzung"]} <= set(spalten)
    if ungleich or any(None in z or None in z.values() for z in zeilen):
        return [_einwand("PK-2", regel["datei"], "fakten_ungueltig")], {}
    einwaende, ersetzung = [], {}
    for zeile in zeilen:
        marke, wert = zeile[regel["spalte_marke"]].strip(), zeile[regel["spalte_ersetzung"]]
        if marke in ersetzung:
            einwaende.append(_einwand("PK-2", regel["datei"], "marke_doppelt"))
        if not marke or not wert.strip():
            einwaende.append(_einwand("PK-2", regel["datei"], "ersetzung_fehlt"))
        ersetzung[marke] = wert
        if regel["marke_anfang"] in wert or regel["marke_ende"] in wert:
            einwaende.append(_einwand("PK-2", regel["datei"], "ersetzung_mit_marke"))
        if marke not in liste["marken"]:
            einwaende.append(_einwand("PK-2", regel["datei"], "marke_unbekannt"))
    benutzt = set()
    muster = _marken_muster(regel)
    for name, inhalt in texte.items():
        if name == regel["datei"]:
            continue
        funde = [f.strip() for f in muster.findall(inhalt)]
        if regel["marke_anfang"] in muster.sub("", inhalt):
            einwaende.append(_einwand("PK-2", name, "marke_unvollstaendig"))
        if any(f not in ersetzung for f in funde):
            einwaende.append(_einwand("PK-2", name, "marke_ohne_ersetzung"))
        benutzt |= set(funde)
    if set(ersetzung) - benutzt:
        einwaende.append(_einwand("PK-2", regel["datei"], "marke_ungenutzt"))
    for name, inhalt in _ersetzt(texte, liste, ersetzung, str.strip).items():
        if regel["marke_anfang"] in inhalt:  # auch eine Marke, die erst durch das Einsetzen entsteht
            einwaende.append(_einwand("PK-2", name, "marke_unvollstaendig"))
    return einwaende, ersetzung


def _xml_text(text):
    """Text eines XML mit einer Grenze je Tag, None bei ENTITY oder ungültigem XML."""
    if "<!entity" in text.casefold():
        return None
    teile = []
    leser = expat.ParserCreate("utf-8")
    leser.StartElementHandler = lambda name, attribute: teile.append(MARKE)
    leser.EndElementHandler = lambda name: teile.append(MARKE)
    leser.CommentHandler = lambda inhalt: teile.append(MARKE)
    leser.CharacterDataHandler = teile.append
    try:
        leser.Parse(text.encode("utf-8"), True)
    except (expat.ExpatError, ValueError):
        return None
    return "".join(teile)


def _fassungen(name, text, streng):
    """(Fassungen zum Vergleich, auswertbar?): roh, mit aufgelösten Zeichen und ohne Tags, für jede Textdatei gleich welcher Endung. XML, das sich nicht lesen
    lässt, ist mit `streng` nicht auswertbar (ein ungültiges SVG meldet PK-6)."""
    fassungen, auswertbar = [text, html.unescape(text)], True
    try:
        fassungen.append("".join(_html(text).teile))
    except (AssertionError, ValueError):
        auswertbar = False
    if _endung(name) in XML_ENDUNGEN + SVG_ENDUNGEN:
        xml = _xml_text(text)
        if xml is not None:
            fassungen.append(xml)
        elif streng and _endung(name) in XML_ENDUNGEN:
            auswertbar = False
    return fassungen, auswertbar


def _pk4_pk5(gelesen, texte, liste, ersetzung):
    """Namen, Inhalts- und Web-Grenzen in jedem Text, vor und nach der Ersetzung (Wert wie in der Faktenliste, ohne Rand, mit Grenze am Rand)."""
    stufen = [(texte, True), (_ersetzt(texte, liste, ersetzung, str), True), (_ersetzt(texte, liste, ersetzung, str.strip), True),
              (_ersetzt(texte, liste, ersetzung, lambda wert: MARKE + wert.strip() + MARKE), False)]
    regeln = [(regel, grund, [_muster(w) for w in liste[feld]]) for regel, feld, grund in
              (("PK-4", "inhaltsgrenzen", "inhaltsgrenze"), ("PK-4", "namen", "name_gefunden"), ("PK-5", "web_grenzen", "web_grenze"))]
    einwaende = []
    for name, _ in gelesen:
        fassungen = [name]
        for stufe, streng in stufen:
            if name in stufe:
                neu, auswertbar = _fassungen(name, stufe[name], streng)
                fassungen += neu
                if streng and not auswertbar:
                    einwaende += [_einwand(regel, name, "nicht_auswertbar") for regel in ("PK-4", "PK-5")]
        fassungen = [f for roh in fassungen for f in _vergleich(roh)]
        for regel, grund, muster in regeln:
            if any(m.search(f) for m in muster for f in fassungen):
                einwaende.append(_einwand(regel, name, grund))
    return einwaende


def _svg_elemente(text):
    """Elementnamen eines SVG, None bei DOCTYPE, ENTITY oder ungültigem XML. Ohne Entitäten, ohne Netz."""
    if "<!doctype" in text.casefold() or "<!entity" in text.casefold():
        return None
    namen = []
    leser = expat.ParserCreate()
    leser.StartElementHandler = lambda name, attribute: namen.append(name)
    try:
        leser.Parse(text.encode("utf-8"), True)
    except (expat.ExpatError, ValueError):
        return None
    return namen if namen and namen[0] == "svg" else None


def _pk6(gelesen, texte, formen):
    erlaubt = {e.casefold() for e in formen["elemente"]}
    einwaende = []
    for name, _ in gelesen:
        text = texte.get(name)
        if _endung(name) in SVG_ENDUNGEN:
            elemente = None if text is None else _svg_elemente(text)
        elif text is None:
            continue
        else:
            klein = html.unescape(text).casefold()
            zahl = text.casefold().count("<svg")
            fremd = _endung(name) not in HTML_ENDUNGEN and (zahl or SVG_NAMENSRAUM in klein)
            if "data:image/svg" in klein or "%3csvg" in klein or fremd or SVG_MIT_PRAEFIX.search(text.casefold()):
                elemente = None
            elif zahl:
                leser = _html(text)
                elemente = leser.formen if leser.svg == zahl and leser.tiefe == 0 else None
            else:
                continue
        if elemente is None:
            einwaende.append(_einwand("PK-6", name, "svg_nicht_auswertbar"))
        elif any(e.casefold() not in erlaubt for e in elemente):
            einwaende.append(_einwand("PK-6", name, "form_nicht_erlaubt"))
    return einwaende


def pruefen(gelesen, zweck, listen):
    """{version, gruen, einwaende, liste_sha256}. `gelesen`: [(Name, Bytes)] wie `aussen._paket_lesen`, `listen` wie `listen_lesen`."""
    if listen["grund"]:
        einwaende = [_einwand(r, "", listen["grund"]) for r in REGELN]
    elif not gelesen:
        einwaende = [_einwand(r, "", "paket_leer") for r in REGELN]
    else:
        liste = listen["liste"]
        try:
            texte, einwaende = _texte_lesen(gelesen, liste)
            einwaende += _pk1_pk3({n for n, _ in gelesen}, texte, zweck, liste)
            marken, ersetzung = _pk2(texte, liste)
            einwaende += marken + _pk4_pk5(gelesen, texte, liste, ersetzung)
            for form in (None, str, str.strip):  # vor und nach der Ersetzung
                neu = {} if form is None else _ersetzt(texte, liste, ersetzung, form)
                einwaende += _pk6([(n, d) for n, d in gelesen if form is None or n in neu], {**texte, **neu}, listen["formen"])
            einwaende = [e for i, e in enumerate(einwaende) if e not in einwaende[:i]]
        except (AssertionError, ValueError, RecursionError):  # der HTML-Leser kann an einer kaputten Deklaration scheitern
            einwaende = [_einwand(r, "", "nicht_auswertbar") for r in REGELN]
    return {"version": VERSION, "gruen": not einwaende, "einwaende": einwaende, "liste_sha256": listen["sha256"]}


def regel_ids(ergebnis):
    return sorted({e["regel"] for e in ergebnis["einwaende"]})


def produkt_der_quelle(quelle):
    """Das Produkt einer Paketquelle: werkstatt/<Story>/<Produkt>/… oder produkte/<Produkt>/…; '' sonst. Ob es zum Bezug gehört, prüft `aussen._go_quelle_pruefen`."""
    teile = quelle.split("/")
    stelle = {"werkstatt": 2, "produkte": 1}.get(teile[0])
    return teile[stelle] if stelle is not None and len(teile) > stelle else ""


def go_verlangen(gelesen, zweck, quelle):
    """Verweigert `go_paket_nicht_gruen` mit Version, Regel-IDs und Einwänden, sonst das Ergebnis. Rechnet jedes Mal neu."""
    produkt = produkt_der_quelle(quelle)
    listen = listen_lesen(produkt) if produkt else {"liste": None, "formen": None, "sha256": "", "grund": "liste_fehlt"}
    ergebnis = pruefen(gelesen, zweck, listen)
    if not ergebnis["gruen"]:
        raise kern.Verweigert("go_paket_nicht_gruen", linter_version=VERSION, regel_ids=regel_ids(ergebnis), einwaende=ergebnis["einwaende"][:20],
                              ersatz="Das Paket nach den Einwänden richten und den go-Schritt neu anlegen. Die Listen pflegt die Einheit M.")
    return ergebnis


# --- Zustandsautomat des Antrags zu unumstoesslich.yaml ----------------------

def zustaende_laden():
    return json.loads(ZUSTAENDE_DATEI.read_text(encoding="utf-8"))


def _antrag_lesen(pfad):
    try:
        info = os.lstat(pfad)
        if not stat.S_ISREG(info.st_mode) or info.st_size > ANTRAG_MAX_BYTES:
            raise OSError
        return Path(pfad).read_bytes()
    except OSError:
        raise kern.Verweigert("antrag_datei_fehlt") from None


def antrag_pruefen(roh, daten=None):
    """Einwände zum Antrag. Form (Entwurf): JSON {ziel, inhalt}; der Inhalt ist der ganze Text der Vorlage, gebunden über `vorlage_sha256`."""
    daten = zustaende_laden() if daten is None else daten
    try:
        antrag = _json(roh.decode("utf-8"))
        gueltig = isinstance(antrag, dict) and set(antrag) == {"ziel", "inhalt"} and all(_text(w) for w in antrag.values())
        inhalt = antrag["inhalt"].encode("utf-8") if gueltig else b""
    except (ValueError, RecursionError):
        gueltig = False
    if not gueltig:
        return [_einwand("AN-2", "", "nicht_lesbar")]
    einwaende = []
    if antrag["ziel"] != daten["ziel"]:
        einwaende.append(_einwand("AN-1", "", "ziel_falsch"))
    if not SHA256.fullmatch(daten["vorlage_sha256"]):
        einwaende.append(_einwand("AN-3", "", "vorlage_fehlt"))
    elif _sha(inhalt) != daten["vorlage_sha256"]:
        einwaende.append(_einwand("AN-3", "", "inhalt_abweichend"))
    return einwaende


def _knoten_zu_junit(knoten):
    """Dieselbe Umrechnung wie `knoten_zu_junit` in operator/werkzeuge/auswertung.py (kein Teil der Plattform): pytest-Knoten-ID zu (classname, name)."""
    teile = knoten.split("::")
    if len(teile) < 2 or not teile[0].endswith(".py"):
        raise ValueError("knoten_ungueltig")
    return ".".join([teile[0][:-3].replace("/", "."), *teile[1:-1]]), teile[-1]


def rollentests_rot(junit, knoten):
    """Gründe, warum die Rollentests nicht grün sind (leer: grün). Grün nur, wenn jeder erwartete Knoten genau einmal und jeder gesammelte bestanden ist;
    übersprungen, xfail, xpass, fehlend und eine leere Erwartung zählen als rot (Regel M-2). `knoten` sind pytest-Knoten-IDs (<ordner>/test_x.py::K::t)."""
    if not _texte(knoten):
        return ["erwartung_leer"]
    try:
        erwartet = {k: _knoten_zu_junit(k) for k in knoten}
    except ValueError:
        return ["knoten_ungueltig"]
    try:
        text = junit.decode("utf-8")
        if "<!doctype" in text.casefold() or "<!entity" in text.casefold():
            raise ValueError
        faelle = list(ET.fromstring(text.encode("utf-8")).iter("testcase"))
    except (ValueError, AttributeError, ET.ParseError):
        return ["ergebnis_ungueltig"]
    status = {}
    for fall in faelle:
        kennung = (fall.get("classname") or "", fall.get("name") or "")
        rot = any(k.tag in ("failure", "error", "skipped") for k in fall) or any(p.get("name") == "xpass" for p in fall.iter("property"))
        status.setdefault(kennung, []).append("rot" if rot else "bestanden")
    gruende = [f"fehlt:{k}" for k, kennung in erwartet.items() if kennung not in status]
    return gruende + sorted(f"rot:{'::'.join(k)}" for k, s in status.items() if s != ["bestanden"])


def _erlaubt(von, nach, daten):
    return any(u["von"] == von and u["nach"] == nach for u in daten["uebergaenge"])


def _bindung(daten):
    """Wogegen geprüft wurde: die Summe der Vorlage und die der erwarteten Rollentests."""
    return {"vorlage_sha256": daten["vorlage_sha256"], "rollentests_sha256": _sha(json.dumps(sorted(daten["rollentests"])).encode("utf-8"))}


def zustand(antrag_sha256):
    """Zustand des Antrags mit dieser Prüfsumme aus der Kette, None ohne Antrag. Zeilen einer anderen Linter-Version zählen nicht: Der Antrag beginnt neu.
    Eine grüne Prüfung gegen eine andere Vorlage und grüne Rollentests zu einer anderen Knotenliste zählen ebenso nicht: Der Antrag steht wieder davor.
    Eine Zeile, die nicht anschließt oder die Bindung nicht trägt, verweigert `paketlinter_ungueltig`."""
    daten, jetzt = zustaende_laden(), None
    bindung = _bindung(daten)
    gebunden = {"maschinenpruefung_gruen": ("vorlage_sha256",), "rollentests_gruen": ("vorlage_sha256", "rollentests_sha256")}
    for zeile in kern.nachweise_lesen():
        if zeile.get("art") != "paketlinter.zustand" or zeile.get("ergebnis") != "DECIDED":
            continue
        d = zeile.get("daten") or {}
        if d.get("antrag_sha256") != antrag_sha256 or d.get("linter_version") != VERSION:
            continue
        if not set(bindung) <= set(d):
            raise kern.Verweigert("paketlinter_ungueltig", stelle="kette")
        if any(d[feld] != bindung[feld] for feld in gebunden.get(d.get("nach"), ())):
            continue
        if d.get("von") != jetzt or not _erlaubt(d.get("von"), d.get("nach"), daten):
            raise kern.Verweigert("paketlinter_ungueltig", stelle="kette")
        jetzt = d["nach"]
    return jetzt


def uebergang(db, pfad, nach, junit=b""):
    """Ein Schritt des Antrags, als Letztes in der Schreibtransaktion. Verweigert `antrag_datei_fehlt`, `uebergang_nicht_erlaubt`, `paketlinter_rot`
    (mit Regel-IDs) oder `rollentests_rot`. Schreibt `paketlinter.zustand`, nie den Inhalt. Erteilt nichts."""
    roh = _antrag_lesen(pfad)
    daten, summe = zustaende_laden(), _sha(roh)
    von = zustand(summe)
    if not _erlaubt(von, nach, daten):
        raise kern.Verweigert("uebergang_nicht_erlaubt", von=von or "", nach=nach)
    if nach != "antrag_gestellt":
        einwaende = antrag_pruefen(roh, daten)
        if einwaende:
            raise kern.Verweigert("paketlinter_rot", linter_version=VERSION, regel_ids=sorted({e["regel"] for e in einwaende}), einwaende=einwaende)
    if nach == "rollentests_gruen":
        gruende = rollentests_rot(junit, daten["rollentests"])
        if gruende:
            raise kern.Verweigert("rollentests_rot", gruende=gruende[:20])
    kern.nachweis("paketlinter.zustand", {"antrag": Path(pfad).name, "antrag_sha256": summe, "von": von, "nach": nach, "linter_version": VERSION,
                                          "regel_ids": sorted(REGELN_ANTRAG), "junit_sha256": _sha(junit) if nach == "rollentests_gruen" else "",
                                          **_bindung(daten)}, db=db)
    return {"antrag_sha256": summe, "zustand": nach}


@kern.antwortet
def uebergang_mensch(mensch, pfad, nach, junit=""):
    """S-601: `./firma paketantrag <datei> --nach <zustand>`, ein Schritt des Antrags. Nur der Gründer im eigenen Terminal, nicht auf dem Weg des Architekten (auch
    nicht mit Dauerauftrag oder Vollmacht), nicht in der Stab-Sitzung, nicht in einem Lauf. Die Prüfungen sind die von `uebergang`; eine fehlende oder zu große
    JUnit-Datei zählt als leer. Checked by: tests/test_c_k7_paketlinter.py (Befehl)."""
    import handlung_weg
    if kern.architekt_auftrag():  # vor `mensch_pruefen`, dort gälte er für den Gründer
        handlung_weg.nur_gruender_terminal(mensch, "paketlinter.uebergang")
    kern.mensch_pruefen(mensch)
    handlung_weg.nur_gruender_terminal(mensch, "paketlinter.uebergang")
    roh = b""
    if junit:
        try:
            roh = _antrag_lesen(junit)
        except kern.Verweigert:
            pass
    with kern.transaktion() as db:
        return uebergang(db, pfad, nach, roh)


# --- S-603: Weg des Architekten am Antrag, hinter einem Schalter, ausgeliefert aus ------------------------------------------
# Quelle: zieltext-Z-40.md:152 („Entscheidung des Architekten nach dem Linter läuft als Zustandsautomat“). Abtrennbar: Ohne diesen Abschnitt bleibt S-601.
SCHALTER_ART = "paketlinter.schalter"
SCHALTER_AN, SCHALTER_AUS = "an", "aus"
SCHALTER_STAENDE = (SCHALTER_AN, SCHALTER_AUS)
SCHALTER_ERSATZ = "Den Weg des Architekten schaltet nur der Gründer im eigenen Terminal ein: ./firma paketantrag schalter an --grund \"…\" --mensch gruender."


def architekt_schalter_an():
    """Ist der Weg des Architekten eingeschaltet? An nur, wenn die jüngste Kettenzeile `paketlinter.schalter` (DECIDED) vom Gründer stammt (`mensch:gruender`, Art
    mensch) und genau `an` sagt. Ohne Zeile aus. Ein unlesbarer Stand (anderer Wert, fremder Schreiber, kaputte Kette) ist aus, nie an. Liest nur."""
    try:
        stand = SCHALTER_AUS
        for zeile in kern.nachweise_lesen():
            if not isinstance(zeile, dict) or zeile.get("art") != SCHALTER_ART or zeile.get("ergebnis") != "DECIDED":
                continue
            daten = zeile.get("daten")
            gueltig = (zeile.get("agent") == "mensch:gruender" and zeile.get("art_akteur") == "mensch" and isinstance(daten, dict)
                       and daten.get("stand") in SCHALTER_STAENDE)
            stand = daten["stand"] if gueltig else "unlesbar"
        return stand == SCHALTER_AN
    except Exception:  # unlesbar: aus für eine Befugnis
        return False


@kern.antwortet
def schalter_mensch(mensch, stand, grund):
    """`./firma paketantrag schalter an|aus --grund … --mensch gruender`: Weg des Architekten am Antrag ein- oder ausschalten. Nur der Gründer im eigenen Terminal,
    nicht auf dem Weg des Architekten (auch nicht mit Dauerauftrag oder Vollmacht), nicht in der Stab-Sitzung, nicht in einem Lauf. Der Grund steht nicht in der
    Kette, nur seine Prüfsumme. Checked by: tests/test_c_k7_paketlinter.py (ArchitektSchalter)."""
    import handlung_weg
    import planung  # spät: planung braucht viele Module
    if kern.architekt_auftrag():  # vor `mensch_pruefen`, dort gälte er für den Gründer
        handlung_weg.nur_gruender_terminal(mensch, SCHALTER_ART)
    akteur = kern.mensch_pruefen(mensch)
    handlung_weg.nur_gruender_terminal(mensch, SCHALTER_ART)
    if stand not in SCHALTER_STAENDE:
        raise kern.Verweigert("schalter_stand_unbekannt", erlaubt=list(SCHALTER_STAENDE))
    kern.pflicht(grund=grund)
    if len(grund) > planung.GO_TEXT_MAX:
        raise kern.Verweigert("text_zu_lang:grund", hoechstens=planung.GO_TEXT_MAX)
    with kern.transaktion() as db:
        kern.nachweis(SCHALTER_ART, {"stand": stand, "grund_sha256": _sha(grund.encode("utf-8"))}, akteur=akteur, db=db)
    return {"stand": stand}


@kern.antwortet
def uebergang_architekt(pfad, nach, junit=""):
    """S-603: ein Schritt des Antrags durch den Architekten, mit den Prüfungen von `uebergang`. Erst der Schalter (`antrag_architekt_aus`, bevor etwas gelesen
    oder geschrieben wird), dann die Identität: nur der Architekt (`nur_architekt`; Stab, T-PO, E-PO, andere Agenten und Menschen nicht). Erteilt nichts und gibt
    kein Go. Eine fehlende oder zu große JUnit-Datei zählt als leer. Checked by: tests/test_c_k7_paketlinter.py (ArchitektSchalter)."""
    if not architekt_schalter_an():
        raise kern.Verweigert("antrag_architekt_aus", ersatz=SCHALTER_ERSATZ)
    akteur = kern.kontext()["agent"]
    if not kern.ist_architekt(akteur):
        raise kern.Verweigert("nur_architekt", wer=akteur)
    roh = b""
    if junit:
        try:
            roh = _antrag_lesen(junit)
        except kern.Verweigert:
            pass
    with kern.transaktion() as db:
        # Nachbesserung S-603, Befund 3: unter der Schreibsperre (BEGIN IMMEDIATE sperrt auch die Kette) noch einmal, wie `planpruefung._schalten`. Schaltet der
        # Gründer zwischen der ersten Prüfung und hier aus, schreibt der Architekt keinen Schritt mehr.
        if not architekt_schalter_an():
            raise kern.Verweigert("antrag_architekt_aus", ersatz=SCHALTER_ERSATZ)
        return uebergang(db, pfad, nach, roh)
