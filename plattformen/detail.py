"""Detaildaten neben der Nachweiskette (0.14.0, Baustein 2, Teil K3).

Gruenders Vorgabe: „Wir müssen immer zu jederzeit wissen, wer was wann wie gemacht hat.“ Die Kette bleibt dauerhaft. Was ein Werkzeugaufruf im Einzelnen war
(Eingabe, Ergebnis), steht hier, bleibt mindestens 30 Tage und wird danach gelöscht.

- `laufzeit/detail/<JJJJ-MM-TT>.jsonl` (UTC): ein Satz je Zeile, nur angehängt, nie geändert. Das Ergebnis eines Aufrufs ist deshalb ein eigener Satz.
- `laufzeit/detail/aufrufe/<tool_use_id>.json`: Zuordnung, die der PreToolUse-Hook für einen MCP-Aufruf ablegt und der MCP-Server einmal verbraucht.
- Die Kette bekommt je abgeschlossenem Tag einen Eintrag `detail.tag` (Anzahl, sha256). Gelöscht wird nur mit Nachweis (Nachprüfung 0.14.0, R2): erst die
  Absicht `detail.loeschung_absicht` mit Liste und sha256, dann die Dateien, dann der Abschluss `detail.geloescht` oder `detail.laeufe_geloescht`.
- Nichts davon steht in der Sicherung (`sicherung.LAUFZEIT_OHNE`): Sonst überlebten die Daten in Archiven.

Checked by: tests/test_detail.py, tests/test_nachweis_detaildaten.py.
"""
import contextlib
import functools
import hashlib
import json
import os
import re
import sys
import time
from datetime import date, datetime, timedelta, timezone

import kern
import sicherung

FRIST_SCHLUESSEL = "detail_frist_tage"  # in laufzeit/konfiguration.json
FRIST_MIN_TAGE = 30  # Gruenders Vorgabe: mindestens 30 Tage. Ein kleinerer oder unlesbarer Wert zählt als 30.
KARENZ = timedelta(minutes=5)  # Ein Tag gilt erst so lange nach Mitternacht (UTC) als abgeschlossen: Ein Satz, der um Mitternacht entsteht, ist dann geschrieben.
KENNUNG_FORM = re.compile(r"[A-Za-z0-9_-]{1,128}")  # tool_use_id; wird Dateiname
TAG_FORM = re.compile(r"\d{4}-\d{2}-\d{2}")
TEIL_FORM = re.compile(r"[A-Za-z0-9_.-]{1,40}:[A-Za-z0-9_.-]{1,23}")  # wie `teil_aus` sie baut
VERWEIS_FORM = re.compile(r"\d{4}-\d{2}-\d{2}#[A-Za-z0-9_-]{1,128}")  # wie `verweis` ihn baut
META_SCHLUESSEL = "claudecode/toolUseId"  # Schlüssel des Herstellers in `params._meta`, kein MCP-Standard (Probe P2, Claude Code 2.1.323)
MAX_EINGABE = 65536  # Zeichen der bereinigten Eingabe als JSON; darüber nur Anfang, Länge und sha256
WARTEN_S = 0.5  # So lange wartet der Server auf die Zuordnung des Hooks. Die Reihenfolge Hook vor `tools/call` ist nur beobachtet (OFFEN.md, k3-1).
ZUORDNUNG_ALT_S = 86400  # Eine Zuordnung, die nie abgeholt wurde, räumt der Takt nach einem Tag weg.
LAEUFE_DATEIEN = ("auftrag.md", "ergebnis.json")
LAEUFE_JE_EINTRAG = 50
LAEUFE_JE_DURCHGANG = 500
TAG_ART, GELOESCHT_ART, LAEUFE_ART = "detail.tag", "detail.geloescht", "detail.laeufe_geloescht"
ABSICHT_ART = "detail.loeschung_absicht"  # Marke je offener Absicht in `zaehler`: `detail.loeschung_absicht:<LO-n>`
LAUF_FORM = re.compile(r"[A-Za-z0-9_.-]{1,64}")  # Nur ein Lauf-Ordner mit so einem Namen wird gelöscht: Der Name steht in der Absicht und wird beim Nachholen wieder Pfad.
# Höchstens so viele Tagesdateien löscht ein Durchgang (Nachprüfung 0.14.0, R2-7). Im Betrieb wird je Tag eine Datei fällig. 3 holt ein langes Wochenende ohne
# Takt in einem Durchgang nach, ein längerer Stillstand braucht ein paar Durchgänge mehr. Läuft die Uhr dauerhaft falsch vor, gehen je Durchgang höchstens 3 von
# mindestens 30 Tagen verloren: Bis alles weg wäre, vergehen mindestens zehn Durchgänge, in denen der Sprung auffallen kann. Größer wäre ohne Nutzen im Betrieb,
# 1 ließe einen Rückstand nie kleiner werden, wenn täglich eine Datei dazukommt und der Takt nur einmal am Tag läuft.
TAGE_JE_DURCHGANG = 3


def ordner():
    return kern.laufzeit() / "detail"


def aufrufe_ordner():
    return ordner() / "aufrufe"


def tagesdatei(tag):
    return ordner() / f"{tag}.jsonl"


# --- Leserecht (S-616, T-79; kein MCP) -------------------------------------------
# Den Wortlaut eines Aufrufs liest der Gründer im eigenen Terminal (`./firma detail`) und der Prüfer mit Leserecht. Das Leserecht ist eine Liste im Modell
# (`detail_leserechte`, Daten in plattformschalter.json), leer heißt niemand. Guard und Sandbox verdecken `laufzeit/detail` jedem anderen, und jedem Subagenten: Sonst läse der
# Produzent dort, was der Prüfer aus dem Prüfanker gelesen hat. Checked by: `leserechte`, `darf_lesen`, `lesen_mensch`; tests/test_c_k16_lage.py.

def leserechte(m):
    """Die Agenten mit Leserecht. Eine ungültige Liste gibt niemandem eines: keine Liste, ein unbekannter Agent, ein Agent außerhalb von K5."""
    liste = ((m or {}).get("platforms") or {}).get("detail_leserechte")
    agenten = (m or {}).get("agents") or {}
    if not isinstance(liste, list) or not all(isinstance(k, str) and (agenten.get(k) or {}).get("chain_link") == "K5" for k in liste):
        return frozenset()
    return frozenset(liste)


def darf_lesen(ich, m, teil=""):
    """Darf dieser Agent `laufzeit/detail` lesen? Ein Subagent (`teil`) nie."""
    return not teil and ich.get("chain_link") == "K5" and ich.get("id") in leserechte(m)


def _saetze(datei):
    """(Zeile roh, Satz) je lesbarem Satz einer Tagesdatei."""
    try:
        roh = datei.read_bytes()
    except OSError:
        return
    for zeile in roh.splitlines():
        try:
            satz = json.loads(zeile)
        except ValueError:
            continue
        if isinstance(satz, dict):
            yield zeile, satz


@kern.antwortet
def lesen_mensch(mensch, verweis):
    """`./firma detail <Tag#Kennung | L-n>`: die Sätze eines Aufrufs oder eines Laufs. Nur der Gründer im eigenen Terminal. Der Nachweis nennt Verweis, Anzahl und
    sha256 über die gelesenen Zeilen, nie einen Inhalt, und steht in der Kette, bevor etwas ausgegeben wird."""
    import handlung_weg
    handlung_weg.lesen_nur_terminal(mensch, "detail.lesen")
    if isinstance(verweis, str) and VERWEIS_FORM.fullmatch(verweis):
        tag, _, aufruf = verweis.partition("#")
        dateien, feld, wert = [tagesdatei(tag)], "tool_use_id", aufruf
    elif isinstance(verweis, str) and re.fullmatch(r"L-[A-Za-z0-9_.-]{1,62}", verweis):
        dateien, feld, wert = sorted(d for d in ordner().glob("*.jsonl") if TAG_FORM.fullmatch(d.stem)), "run", verweis
    else:
        raise kern.Verweigert("detail_verweis_ungueltig")
    treffer = [(zeile, satz) for datei in dateien for zeile, satz in _saetze(datei) if satz.get(feld) == wert]
    if not treffer:
        raise kern.Verweigert("detail_unbekannt")
    sha256 = hashlib.sha256(b"\n".join(zeile for zeile, _ in treffer)).hexdigest()
    kern.nachweis("detail.lesen", {"verweis": verweis, "saetze": len(treffer), "sha256": sha256})
    return {"verweis": verweis, "saetze": [satz for _, satz in treffer], "sha256": sha256}


def lesen_buchen(ziele):
    """Nachweis `detail.lesen` je Ziel, das der Guard einem Agenten mit Leserecht freigibt (`guard._ausfuehren`): {verweis, sha256}, nie ein Inhalt und nie ein Text
    des Aufrufs. Ziel ist ein Tag, `aufrufe` oder `alle` (Ordner, Joker, Suche). Der sha256 gilt dem Stand bei der Freigabe: bei einem Tag der Datei, sonst der
    Liste aus Name und sha256 je Datei; leer, wenn es keine lesbare Datei gibt."""
    for ziel in sorted(ziele):
        if TAG_FORM.fullmatch(ziel):
            summe = next((s for _, s in _summen([tagesdatei(ziel)])), "")
        else:
            liste = "".join(f"{name} {s}\n" for name, s in _summen(sorted((aufrufe_ordner() if ziel == "aufrufe" else ordner()).rglob("*"))))
            summe = hashlib.sha256(liste.encode("utf-8")).hexdigest() if liste else ""
        kern.nachweis("detail.lesen", {"verweis": ziel, "sha256": summe})


def _summen(dateien):
    for datei in dateien:
        try:
            yield datei.name, hashlib.sha256(datei.read_bytes()).hexdigest()
        except OSError:  # Ordner, verbrauchte Zuordnung oder vom Takt gelöscht
            continue


# --- Zitatsperre (S-1730) ----------------------------------------------------
# Wortlaut, den ein Agent aus dem Detailprotokoll gelesen haben kann, geht nicht weiter; die Fundstelle (`<Tag>#<Kennung>`) schon. Gelesen ist, was seine
# `detail.lesen`-Einträge der Kette nennen. Als Wortlaut zählen ZITAT_WOERTER aufeinanderfolgende Wörter aus der Eingabe eines fremden Satzes. Nicht erkannt:
# kürzere Stücke, Umschreibungen, Kodierungen, Stücke in mehreren Aufrufen und Tage, die nach der Frist gelöscht sind. Nicht gesperrt sind Sätze, die erst nach
# dem Lesen entstanden, und der Wortlaut von Kriterien: Den liest der Prüfer im Backlog. Checked by: `zitat_fundstelle`, `ohne_zitat`, `lauf_sperren`;
# tests/test_detail_zitatsperre.py.
ZITAT_WOERTER = 6
MASKIERT = re.compile(r'\\[ntr]|\\*"')  # Umbrüche und Anführungszeichen, maskiert wie in einer Zeile der Tagesdatei oder nicht
LESEN_DAUER = timedelta(minutes=15)  # Gebucht wird vor dem Aufruf. So lange danach kann er noch gelesen haben; ein Bash-Aufruf endet nach höchstens 10 Minuten.
WORTRAND = re.compile(r"^\W+|\W+$")
ZITAT_ERSATZ = "Nenne aus dem Detailprotokoll nur die Fundstelle, nie den Wortlaut."


def _texte(wert, schluessel=True):
    if isinstance(wert, str):
        yield wert
    elif isinstance(wert, dict):
        for name, inhalt in wert.items():
            if schluessel:
                yield from _texte(name)
            yield from _texte(inhalt, schluessel)
    elif isinstance(wert, (list, tuple)):
        for inhalt in wert:
            yield from _texte(inhalt, schluessel)


def _woerter(text):
    return [w for w in (WORTRAND.sub("", t) for t in MASKIERT.sub(" ", text).casefold().split()) if w]


def _folgen(wert, verbunden=False):
    """Alle Folgen aus ZITAT_WOERTER Wörtern je Text in `wert`, ohne Groß- und Kleinschreibung, Umbrüche und Satzzeichen am Wortrand. Ein Pfad ist ein Wort.
    `verbunden`: auch über die Grenze zweier Texte hinweg, damit ein auf Felder verteiltes Zitat auffällt."""
    texte = [_woerter(text) for text in _texte(wert)]
    if verbunden:
        texte.append([wort for text in _texte(wert, schluessel=False) for wort in _woerter(text)])
    return {" ".join(woerter[i:i + ZITAT_WOERTER]) for woerter in texte for i in range(len(woerter) - ZITAT_WOERTER + 1)}


def _gelesene_dateien(agent):
    """(Tagesdatei, Ende des Lesens) je Tag, dessen Lesen die Kette für `agent` nennt; das späteste Lesen zählt. `aufrufe` trägt keinen Inhalt. Ist eine Zeit nicht
    lesbar, bleibt das Ende leer: Dann zählt jeder Satz."""
    ende = {}
    for e in _kette_detail():
        if e.get("art") == "detail.lesen" and e.get("agent") == agent:
            ziel, bis = str(e["daten"].get("verweis")), _zeit(e.get("ts"))
            bis = bis and bis + LESEN_DAUER
            ende[ziel] = bis if ziel not in ende else bis and ende[ziel] and max(bis, ende[ziel])
    dateien = {}
    for tag, datei in _tagesdateien():
        zeiten = [ende[ziel] for ziel in ("alle", datei.stem) if ziel in ende]
        if zeiten:
            dateien[datei] = max(zeiten) if all(zeiten) else None
    return dateien


def _zeit(text):
    try:
        zeit = datetime.fromisoformat(text)
    except (TypeError, ValueError):
        return None
    return zeit if zeit.tzinfo else None


def _fremde_eingaben(agent, datei, ende):
    """(Kennung, Eingabe) je fremdem Satz, den `agent` bis `ende` gelesen haben kann. Eine kaputte Zeile zählt als Rohtext, eine unlesbare Datei ist ein Fehler
    (fail-closed); fehlt sie, hat der Takt sie nach der Frist gelöscht."""
    try:
        zeilen = datei.read_bytes().splitlines()
    except FileNotFoundError:
        return
    for zeile in zeilen:
        try:
            satz = json.loads(zeile)
        except ValueError:
            satz = None
        if not isinstance(satz, dict):
            yield "", zeile.decode("utf-8", "replace")
            continue
        zeit = _zeit(satz.get("ts"))
        if satz.get("agent") != agent and not (ende and zeit and zeit > ende):
            yield satz.get("tool_use_id"), satz.get("eingabe")


def _kriterien_folgen():
    with contextlib.closing(kern.verbinden()) as db:
        return _folgen([z["messbar"] for z in db.execute("SELECT messbar FROM kriterien")])


def zitat_fundstelle(agent, wert):
    """Die Fundstelle, wenn `wert` Wortlaut aus einem Satz enthält, den `agent` gelesen haben kann, sonst leer. Nur K5 kann ein Leserecht haben (`leserechte`);
    ein später entzogenes Recht hebt die Sperre nicht auf. Eigene Sätze zählen nicht: Dort steht, was der Agent selbst geschrieben hat."""
    if ((kern.modell().get("agents") or {}).get(agent) or {}).get("chain_link") != "K5":
        return ""
    gesucht = _folgen(wert, verbunden=True)
    if not gesucht:
        return ""
    erlaubt = None
    for datei, ende in _gelesene_dateien(agent).items():
        for kennung, eingabe in _fremde_eingaben(agent, datei, ende):
            treffer = gesucht & _folgen(eingabe)
            if treffer:
                erlaubt = _kriterien_folgen() if erlaubt is None else erlaubt
                if treffer - erlaubt:
                    return verweis(kennung, datei.stem) or datei.stem
    return ""


def ohne_zitat(funktion):
    """Unter `@kern.werkzeug`: REFUSED `detail_zitat`, bevor das Werkzeug wirkt, wenn ein Argument gelesenen Wortlaut trägt. Die Weigerung nennt die Fundstelle."""
    @functools.wraps(funktion)
    def gesperrt(*args, **kwargs):
        k = kern.kontext_oder_none()
        fundstelle = zitat_fundstelle(k["agent"], [args, kwargs]) if k else ""
        if fundstelle:
            raise kern.Verweigert("detail_zitat", fundstelle=fundstelle, ersatz=ZITAT_ERSATZ)
        return funktion(*args, **kwargs)
    gesperrt.zitatsperre = True  # Die Vollständigkeit prüft tests/test_detail_zitatsperre.py
    return gesperrt


def lauf_sperren(agent, ergebnis):
    """Der Laufbericht (`ergebnis.json` und die Antwort von `launcher.lauf`), an Ort und Stelle: Ein Feld mit gelesenem Wortlaut wird durch die Fundstelle
    ersetzt, die Eingabe einer Verweigerung durch ihre Summe. Scheitert die Prüfung, bleibt bei K5 kein Text stehen."""
    def ersetzt(wert):
        try:
            fundstelle = zitat_fundstelle(agent, wert)
        except Exception as fehler:  # fail-closed; nur der Typ: Eine Meldung könnte Pfade enthalten
            print(f"detail: Laufbericht nicht geprüft ({type(fehler).__name__})", file=sys.stderr)
            return "zurückgehalten: nicht geprüft" if isinstance(wert, (str, list, dict)) else ""
        return f"zurückgehalten: Wortlaut aus dem Detailprotokoll, Fundstelle {fundstelle}" if fundstelle else ""

    if not ersetzt(ergebnis):  # Regelfall: ein Durchgang für den ganzen Bericht
        return
    for feld, wert in list(ergebnis.items()):
        if feld == "permission_denials":
            ergebnis[feld] = [{**d, "tool_input": {"nur_summe": groesse_und_hash(d.get("tool_input"))}} if isinstance(d, dict) and ersetzt(d.get("tool_input")) else d
                              for d in wert]
        elif isinstance(wert, (str, list, dict)):
            hinweis = ersetzt(wert)
            if hinweis:
                ergebnis[feld] = hinweis


def saetze_je_teil(lauf):
    """{Teil-Identität: Anzahl der Sätze} eines Laufs, ohne Inhalte (`./firma trace`). Eine fehlende oder gelöschte Tagesdatei zählt nicht."""
    zahl = {}
    for datei in sorted(ordner().glob("*.jsonl")):
        for _, satz in _saetze(datei):
            if satz.get("run") == lauf and satz.get("teil"):
                zahl[satz["teil"]] = zahl.get(satz["teil"], 0) + 1
    return zahl


def gewaehrte_aufrufe(lauf):
    """S-467 (Nachbesserung, Befund 2): die Werkzeugaufrufe eines Laufs, die versucht und gewährt wurden, als [{tool_name, tool_input}] in der Form von
    `permission_denials`. Gewährt heißt: ein Satz des Guards `pre` mit Status `erlaubt` und Eingabe, und zu derselben `tool_use_id` im selben Lauf ein Satz
    des PostToolUse-Hooks `post` mit Status `beendet` (das Werkzeug ist gelaufen). Eine gekürzte Eingabe, ein fehlender oder gelöschter Tag oder ein Aufruf
    ohne Kennung belegt nichts. Liest nur und gibt nichts nach außen."""
    vorher, gelaufen = {}, set()
    if not lauf:
        return []
    for datei in sorted(ordner().glob("*.jsonl")):
        if not TAG_FORM.fullmatch(datei.stem):
            continue
        for _, satz in _saetze(datei):
            aufruf = satz.get("tool_use_id")
            if satz.get("run") != lauf or not isinstance(aufruf, str) or not aufruf:
                continue
            if satz.get("phase") == "pre" and satz.get("status") == "erlaubt" and isinstance(satz.get("eingabe"), dict) and not satz["eingabe"].get("gekuerzt"):
                vorher[aufruf] = {"tool_name": satz.get("werkzeug"), "tool_input": satz["eingabe"]}
            elif satz.get("phase") == "post" and satz.get("status") == "beendet":
                gelaufen.add(aufruf)
    return [vorher[k] for k in sorted(vorher) if k in gelaufen]


def frist_tage():
    """Frist aus der Konfiguration, Standard 30 Tage, nie weniger als 30."""
    try:
        wert = int(kern.konfiguration().get(FRIST_SCHLUESSEL, FRIST_MIN_TAGE))
    except (TypeError, ValueError):
        wert = FRIST_MIN_TAGE
    return max(FRIST_MIN_TAGE, wert)


# --- Kennungen aus der Hook-Eingabe ----------------------------------------

def kennung(wert):
    """Die `tool_use_id`, wenn sie als Dateiname taugt, sonst leer."""
    return wert if isinstance(wert, str) and KENNUNG_FORM.fullmatch(wert) else ""


def _sauber(wert, laenge):
    text = re.sub(r"[^A-Za-z0-9_.-]", "_", wert)[:laenge] if isinstance(wert, str) else ""
    return text or "ungueltig"


def teil_aus(eingabe):
    """Teil-Identität `<agent_type>:<agent_id>` aus der Eingabe eines Hooks, leer beim Hauptagenten. Nur `agent_id` unterscheidet (Probe P1): Der Hauptagent trägt
    mit `--agent` ein `agent_type`, aber nie `agent_id`. Beide Werte kommen von außen, deshalb nur Buchstaben, Ziffern, `_`, `.`, `-` und begrenzt lang."""
    if not isinstance(eingabe, dict) or eingabe.get("agent_id") in (None, ""):
        return ""
    return f"{_sauber(eingabe.get('agent_type'), 40)}:{_sauber(eingabe['agent_id'], 23)}"


def kontext_mit_teil(teil, verweis=""):
    """Der laufende Kontext, ergänzt um die Teil-Identität eines Subagenten und den Verweis auf den Detailsatz. Ohne Identität None."""
    k = kern.kontext_oder_none()
    if k is None:
        return None
    art = k["art_akteur"]
    if art in ("agent", "subagent"):  # ausdrücklich in beide Richtungen: Der Kontext davor kann schon einen Teil tragen
        art = "subagent" if teil else "agent"
    return {**k, "detail": verweis, "teil": teil, "art_akteur": art}


# --- Sätze schreiben ---------------------------------------------------------

def _bereinigt(wert):
    if isinstance(wert, str):
        return sicherung.bereinigen(wert)
    if isinstance(wert, list):
        return [_bereinigt(w) for w in wert]
    if isinstance(wert, dict):
        return {_bereinigt(str(k)): _bereinigt(w) for k, w in wert.items()}
    return wert if isinstance(wert, (int, float, bool)) or wert is None else sicherung.bereinigen(str(wert))


def eingabe_bereinigt(eingabe):
    """Eingabe ohne Pfade dieses Rechners und ohne Secrets (`sicherung.bereinigen`). Eine sehr große Eingabe (etwa der Inhalt einer Datei) wird gekürzt."""
    sauber = _bereinigt(eingabe)
    roh = json.dumps(sauber, ensure_ascii=False, sort_keys=True)
    if len(roh) <= MAX_EINGABE:
        return sauber
    return {"gekuerzt": True, "zeichen": len(roh), "sha256": hashlib.sha256(roh.encode("utf-8")).hexdigest(), "anfang": roh[:MAX_EINGABE]}


def groesse_und_hash(ausgabe):
    """Die Ausgabe nur als Größe und sha256, nie als Inhalt."""
    if isinstance(ausgabe, bytes):
        roh = ausgabe
    elif isinstance(ausgabe, str):
        roh = ausgabe.encode("utf-8", errors="replace")
    else:
        roh = json.dumps(ausgabe, ensure_ascii=False, sort_keys=True, default=str).encode("utf-8", errors="replace")
    return {"bytes": len(roh), "sha256": hashlib.sha256(roh).hexdigest()}


# S-1501: Werkzeuge, deren Eingabe vertraulich ist. Vom Aufruf bleibt nur die Ticketnummer, alles andere als Größe und sha256, auch ein falsch benanntes Argument:
# Das Detailprotokoll lesen Prüfer, die für die Meldung nicht berechtigt sind. Verglichen wird der Name ohne Server, denn auch ein Aufruf am falschen Server
# schreibt einen Satz. `launcher._ergebnis_lesen` nutzt dieselbe Regel für `permission_denials` in ergebnis.json. Checked by:
# tests/test_anfrage_vertraulich.py (Ablage).
NUR_SUMME = frozenset({"anfrage_entwurf_anlegen", "probelauf_material"})  # S-1676: Die Fehler des Probelaufs sind die Lösung für den Planprüfer (K5 liest mit)
TICKET_FORM = re.compile(r"TK-[0-9]{1,12}")


def nur_summe(werkzeug):
    return str(werkzeug).rsplit("__", 1)[-1] in NUR_SUMME


def eingabe_als_summe(eingabe):
    ticket = eingabe.get("ticket_id") if isinstance(eingabe, dict) else None
    if not isinstance(ticket, str) or not TICKET_FORM.fullmatch(ticket):
        return {"nur_summe": groesse_und_hash(eingabe)}
    return {"ticket_id": ticket, "nur_summe": groesse_und_hash({k: w for k, w in eingabe.items() if k != "ticket_id"})}


def verweis(tool_use_id, tag=None):
    """Verweis auf einen Detailsatz für das Feld `detail` der Kette: `<Tag>#<tool_use_id>`."""
    return f"{tag or kern.jetzt().date().isoformat()}#{tool_use_id}" if tool_use_id else ""


def satz_schreiben(werkzeug, phase, status, eingabe=None, tool_use_id="", teil="", ausgabe=None, sitzung_claude="", dauer_ms=None, kontext=None):
    """Hängt einen Satz an die Tagesdatei von heute (UTC). `phase`: pre (Guard, vor dem Aufruf), post (PostToolUse), mcp (Server, mit Ergebnis), ende (SubagentStop).
    Kontext ist der, der handelt: {agent, lauf, sitzung, teil}. Liefert den Verweis `<Tag>#<tool_use_id>`."""
    k = kontext if kontext is not None else kern.kontext_oder_none() or {}
    jetzt = kern.jetzt()
    if nur_summe(werkzeug):  # Hinter dem Doppelpunkt kann ein Argumentname stehen (`parameter_unbekannt:<Name>`), den der Aufrufer frei wählt.
        status = str(status).split(":", 1)[0]
    satz = {
        "ts": jetzt.isoformat(timespec="milliseconds"), "agent": k.get("agent", ""), "run": k.get("lauf", ""), "sitzung": k.get("sitzung", ""), "teil": teil or k.get("teil", ""),
        "prozess": kern.prozess_name(), "phase": phase, "werkzeug": sicherung.bereinigen(str(werkzeug))[:128], "tool_use_id": kennung(tool_use_id), "status": sicherung.bereinigen(str(status))[:200],
    }
    if eingabe is not None:
        satz["eingabe"] = eingabe_als_summe(eingabe) if nur_summe(werkzeug) else eingabe_bereinigt(eingabe)
    if ausgabe is not None:
        satz["ausgabe"] = groesse_und_hash(ausgabe)
    if sitzung_claude:
        satz["session_id"] = _sauber(sitzung_claude, 64)
    if isinstance(dauer_ms, int) and not isinstance(dauer_ms, bool):
        satz["dauer_ms"] = dauer_ms
    zeile = (json.dumps(satz, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n").encode("utf-8")
    tag = jetzt.date().isoformat()
    ordner().mkdir(parents=True, exist_ok=True)
    # Ein `write` je Satz auf eine Datei im Anhängemodus: Sätze paralleler Hooks und Server verschränken sich nicht.
    fd = os.open(tagesdatei(tag), os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
    try:
        os.write(fd, zeile)
    finally:
        os.close(fd)
    return verweis(satz["tool_use_id"], tag)


# --- Zuordnung Hook → MCP-Server (Probe P2) ---------------------------------

def aufruf_ablegen(tool_use_id, werkzeug, teil="", detail="", sitzung_claude=""):
    """Der PreToolUse-Hook legt je erlaubtem MCP-Aufruf ab, wer ihn ausgelöst hat. Ein Server bedient den Hauptagenten und alle Subagenten, seine Umgebung kennt
    den Teil nicht; die `tool_use_id` steht im Hook und in `params._meta` des Aufrufs. Ohne brauchbare Kennung entsteht keine Zuordnung, der Server verweigert dann."""
    if not kennung(tool_use_id):
        return False
    k = kern.kontext()
    kern.json_schreiben(aufrufe_ordner() / f"{tool_use_id}.json", {
        "tool_use_id": tool_use_id, "werkzeug": str(werkzeug)[:200], "agent": k["agent"], "lauf": k["lauf"], "sitzung": k["sitzung"], "teil": teil, "detail": detail,
        "session_id": _sauber(sitzung_claude, 64) if sitzung_claude else "", "ts": kern.jetzt_iso()})
    return True


def aufruf_nachschlagen(tool_use_id, plattform, name):
    """Der MCP-Server holt die Zuordnung zu `params._meta["claudecode/toolUseId"]` ab und verbraucht sie. Scheitert geschlossen: REFUSED `aufruf_unbekannt`, wenn die
    Kennung fehlt, keine Zuordnung da ist oder sie nicht zu Agent, Lauf, Sitzung und Werkzeug dieses Servers passt. Liefert {teil, detail, …}."""
    k = kern.kontext()
    if not kennung(tool_use_id):
        raise kern.Verweigert("aufruf_unbekannt", ursache="kennung_fehlt")
    datei = aufrufe_ordner() / f"{tool_use_id}.json"
    ende = time.monotonic() + WARTEN_S
    while not datei.exists() and time.monotonic() < ende:
        time.sleep(0.02)
    try:
        zuordnung = json.loads(datei.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise kern.Verweigert("aufruf_unbekannt", ursache="keine_zuordnung") from None
    if not isinstance(zuordnung, dict) or (zuordnung.get("agent"), zuordnung.get("lauf"), zuordnung.get("sitzung")) != (k["agent"], k["lauf"], k["sitzung"]):
        raise kern.Verweigert("aufruf_unbekannt", ursache="fremder_kontext")
    if zuordnung.get("werkzeug") != f"mcp__{plattform}__{name}":
        raise kern.Verweigert("aufruf_unbekannt", ursache="anderes_werkzeug")
    # `teil` und `detail` gehen in die Kette: nur in der festen Form, nie ein freier Text (ein Pfad dort bräche die Sicherung für immer).
    teil, detail_verweis = zuordnung.get("teil") or "", zuordnung.get("detail") or ""
    if not isinstance(teil, str) or not isinstance(detail_verweis, str) or (teil and not TEIL_FORM.fullmatch(teil)) or (detail_verweis and not VERWEIS_FORM.fullmatch(detail_verweis)):
        raise kern.Verweigert("aufruf_unbekannt", ursache="zuordnung_form")
    try:
        datei.unlink()  # einmal gültig: Ein zweiter Aufruf mit derselben Kennung findet nichts mehr
    except OSError:
        raise kern.Verweigert("aufruf_unbekannt", ursache="schon_verbraucht") from None
    return zuordnung


# --- Tageseintrag und Löschung (Takt) ---------------------------------------

def _tag_von(datei):
    if datei.suffix != ".jsonl" or not TAG_FORM.fullmatch(datei.stem):
        return None
    try:
        return date.fromisoformat(datei.stem)
    except ValueError:
        return None


def _tagesdateien():
    return sorted((tag, d) for d in (ordner().iterdir() if ordner().is_dir() else []) if d.is_file() for tag in [_tag_von(d)] if tag)


def _datei_messen(datei):
    roh = datei.read_bytes()
    return {"saetze": sum(1 for z in roh.split(b"\n") if z.strip()), "bytes": len(roh), "sha256": hashlib.sha256(roh).hexdigest()}


def _marke(db, art, tag):
    return db.execute("SELECT wert FROM zaehler WHERE name = ?", (f"{art}:{tag}",)).fetchone()


def kettenzeit():
    """Zeit des jüngsten Ketteneintrags; None ohne Kette oder mit unlesbarer Zeit. Der Takt liest sie vor seinem ersten eigenen Eintrag (`takt.einmal`)."""
    try:
        letzter = kern._letzter_eintrag()
        return kern.zeit_lesen(letzter["ts"]) if letzter else None
    except (kern.Verweigert, OSError, ValueError, KeyError, TypeError):
        return None


def _kette_detail():
    """Die Einträge `detail.*` der Kette, in ihrer Reihenfolge. Schneller Vorfilter, die Kette kann lang sein."""
    pfad = kern.nachweis_pfad()
    if not pfad.exists():
        return
    with open(pfad, encoding="utf-8") as datei:
        for zeile in datei:
            if '"detail.' not in zeile:
                continue
            try:
                eintrag = json.loads(zeile)
            except ValueError:
                continue  # meldet kette_pruefen
            if isinstance(eintrag, dict) and isinstance(eintrag.get("daten"), dict) and str(eintrag.get("art") or "").startswith("detail."):
                yield eintrag


def _tage_abschliessen(bezug):
    """Je abgeschlossenem Tag mit Tagesdatei ein Eintrag `detail.tag` mit Anzahl und sha256. Die Marke steht in `zaehler` (in der Sicherung), in derselben Transaktion."""
    fertig = []
    for tag, datei in _tagesdateien():
        if datetime(tag.year, tag.month, tag.day, tzinfo=timezone.utc) + timedelta(days=1) + KARENZ > bezug:
            continue
        with kern.transaktion() as db:
            if _marke(db, TAG_ART, tag.isoformat()):
                continue
            eintrag = kern.nachweis(TAG_ART, {"tag": tag.isoformat(), **_datei_messen(datei)}, akteur="takt", db=db)
            db.execute("INSERT OR REPLACE INTO zaehler (name, wert) VALUES (?, ?)", (f"{TAG_ART}:{tag.isoformat()}", eintrag["seq"]))
        fertig.append(tag.isoformat())
    return fertig


# Löschen nur mit Nachweis (Nachprüfung 0.14.0, R2-3): Absicht in der Kette, dann die Dateien, dann der Abschluss. Bricht der Durchgang dazwischen ab (SIGTERM,
# Fehler an einer Datei), nennt die Kette schon, was gelöscht wird; der nächste Durchgang holt den Rest nach. Checked by: `_absicht_schreiben`, `_vollenden`,
# `_absichten_vollenden`, `pruefung`; tests/test_nachweis_detaildaten.py (Loeschen).

def _absicht_schreiben(daten):
    """Der Eintrag `detail.loeschung_absicht` {id, gegenstand: tag|laeufe, …, sha256} und seine Marke in `zaehler`, in einer Transaktion. Liefert die Kennung."""
    with kern.transaktion() as db:
        kennung = kern.neue_id(db, "LO")
        db.execute("INSERT OR REPLACE INTO zaehler (name, wert) VALUES (?, 1)", (f"{ABSICHT_ART}:{kennung}",))
        kern.nachweis(ABSICHT_ART, {"id": kennung, **daten}, akteur="takt", db=db)
    return kennung


def _vollenden(kennung, daten, nachgeholt=False):
    """Löscht, was die Absicht nennt (was schon fehlt, ist gelöscht), und schreibt den Abschluss mit `absicht: <Kennung>`; die Marke fällt in derselben Transaktion.
    Nur Pfade in der festen Form: Tag als Datum, Lauf als einfacher Name unter `laufzeit/laeufe/`, dort nur `auftrag.md` und `ergebnis.json`."""
    if daten.get("gegenstand") == "tag":
        tag = str(daten.get("tag") or "")
        if TAG_FORM.fullmatch(tag):
            tagesdatei(tag).unlink(missing_ok=True)
        art, abschluss = GELOESCHT_ART, {k: w for k, w in daten.items() if k not in ("id", "gegenstand")}
    else:
        wurzel = kern.laufzeit() / "laeufe"
        laeufe = [b for b in daten.get("laeufe") or [] if isinstance(b, dict) and isinstance(b.get("run"), str) and LAUF_FORM.fullmatch(b["run"]) and b["run"] not in (".", "..")]
        for lauf in laeufe:
            lauf_ordner = wurzel / lauf["run"]
            if lauf_ordner.is_symlink():
                continue
            for name in LAEUFE_DATEIEN:
                if name in (lauf.get("sha256") or {}):
                    (lauf_ordner / name).unlink(missing_ok=True)
            try:
                lauf_ordner.rmdir()
            except OSError:
                pass  # andere Dateien bleiben, wo sie sind
        art, abschluss = LAEUFE_ART, {"anzahl": len(laeufe), "laeufe": laeufe, "frist_tage": daten.get("frist_tage")}
    with kern.transaktion() as db:
        db.execute("DELETE FROM zaehler WHERE name = ?", (f"{ABSICHT_ART}:{kennung}",))
        if art == GELOESCHT_ART:
            db.execute("INSERT OR REPLACE INTO zaehler (name, wert) VALUES (?, 1)", (f"{GELOESCHT_ART}:{abschluss.get('tag')}",))
        kern.nachweis(art, {**abschluss, "absicht": kennung, **({"nachgeholt": True} if nachgeholt else {})}, akteur="takt", db=db)


def _absichten_vollenden():
    """Absichten ohne Abschluss aus einem abgebrochenen Durchgang: (vollendete Kennungen, {Kennung: daten} der weiter offenen). Die Marke nennt sie, die Kette
    ihre Liste. Scheitert eine wieder an einer Datei, bleibt sie offen (`./firma pruefen` meldet sie), die übrigen laufen weiter."""
    with kern.lesen() as db:
        offen = {z["name"].split(":", 1)[1] for z in db.execute("SELECT name FROM zaehler WHERE name LIKE ?", (f"{ABSICHT_ART}:%",))}
    if not offen:
        return [], {}
    daten_je = {e["daten"].get("id"): e["daten"] for e in _kette_detail() if e.get("art") == ABSICHT_ART and e["daten"].get("id") in offen}
    vollendet, bleibt = [], {}
    for kennung in sorted(offen, key=lambda k: (len(k), k)):
        if kennung not in daten_je:
            print(f"detail: Absicht {kennung} steht nicht in der Kette", file=sys.stderr)
            continue
        try:
            _vollenden(kennung, daten_je[kennung], nachgeholt=True)
            vollendet.append(kennung)
        except OSError as fehler:
            print(f"detail: Absicht {kennung} nicht vollendet ({type(fehler).__name__})", file=sys.stderr)
            bleibt[kennung] = daten_je[kennung]
    return vollendet, bleibt


def _tage_loeschen(bezug, frist, offen=()):
    """Löscht eine Tagesdatei, wenn `Bezugstag − Tag > Frist`: Dann ist auch ihr letzter Satz mindestens `Frist` Tage alt. Bei `== Frist` wäre er erst 29 Tage und
    Minuten alt. Höchstens `TAGE_JE_DURCHGANG`, die ältesten zuerst. Absicht und Abschluss halten fest, ob der sha256 noch zum Tageseintrag passte
    (`unveraendert`, R2-6). Liefert (gelöschte Tage, ältester fälliger Tag, der wegen der Obergrenze wartet, oder None)."""
    faellig = [(tag, datei) for tag, datei in _tagesdateien() if (bezug.date() - tag).days > frist and tag.isoformat() not in offen]
    if not faellig:
        return [], None
    with kern.lesen() as db:
        faellig = [(tag, datei) for tag, datei in faellig if _marke(db, TAG_ART, tag.isoformat())]  # nie ohne Tageseintrag; den schreibt `_tage_abschliessen` davor
    soll = {str(e["daten"].get("tag")): e["daten"].get("sha256") for e in _kette_detail() if e.get("art") == TAG_ART} if faellig else {}
    geloescht = []
    for tag, datei in faellig[:TAGE_JE_DURCHGANG]:
        stand = _datei_messen(datei)
        daten = {"gegenstand": "tag", "tag": tag.isoformat(), **stand, "unveraendert": stand["sha256"] == soll.get(tag.isoformat()), "frist_tage": frist}
        _vollenden(_absicht_schreiben(daten), daten)
        geloescht.append(tag.isoformat())
    return geloescht, (faellig[TAGE_JE_DURCHGANG][0] if len(faellig) > TAGE_JE_DURCHGANG else None)


def _lauf_ende(db, lauf_ordner):
    """Ende des Laufs aus der Datenbank; ohne Zeile (Lauf nie gebucht) die jüngste Änderung der Dateien."""
    zeile = db.execute("SELECT ende FROM laeufe WHERE run = ?", (lauf_ordner.name,)).fetchone()
    if zeile and zeile["ende"]:
        try:
            return kern.zeit_lesen(zeile["ende"])
        except kern.Verweigert:
            pass
    zeiten = [d.stat().st_mtime for d in lauf_ordner.iterdir() if d.is_file()]
    return datetime.fromtimestamp(max(zeiten), timezone.utc) if zeiten else None


def _laeufe_loeschen(bezug, frist, offen=(), wartet_ab=None):
    """Dieselbe Frist für `laufzeit/laeufe/<run>/auftrag.md` und `ergebnis.json`. Nie ein laufender Lauf (`prozess.json`). Die Kennzahlen des Laufs stehen in der
    Datenbank; einziger Leser der Dateien ist der Takt beim retry, der ohne `auftrag.md` verweigert (`takt._retry_ohne_auftrag`). Je Block von bis zu
    `LAEUFE_JE_EINTRAG` Läufen: erst alle Dateien lesen und hashen, dann die Absicht, dann löschen, dann der Abschluss. Ein Lauf mit unlesbarer Datei bleibt ganz
    stehen und steht in keiner Absicht. `offen`: Läufe in einer Absicht, die noch nicht vollendet ist. `wartet_ab`: Warten Tagesdateien wegen `TAGE_JE_DURCHGANG`,
    warten auch die Läufe ab dem ältesten dieser Tage, damit eine falsche Uhr nicht alle Läufe auf einmal nimmt."""
    wurzel = kern.laufzeit() / "laeufe"
    faellig = []
    with kern.lesen() as db:
        for lauf_ordner in sorted(wurzel.iterdir()) if wurzel.is_dir() else []:
            if len(faellig) >= LAEUFE_JE_DURCHGANG:
                break
            if not lauf_ordner.is_dir() or lauf_ordner.is_symlink() or (lauf_ordner / "prozess.json").exists() or lauf_ordner.name in offen:
                continue
            if not LAUF_FORM.fullmatch(lauf_ordner.name) or sicherung.bereinigen(lauf_ordner.name) != lauf_ordner.name:
                continue  # kein Name eines Laufs; er käme nicht unverändert in die Kette
            ende = _lauf_ende(db, lauf_ordner)
            if ende is None:
                continue  # leerer Ordner: ein Lauf, der gerade beginnt, oder ein Rest; er enthält nichts
            if wartet_ab is not None and ende.date() >= wartet_ab:
                continue
            if ende + timedelta(days=frist) <= bezug and any((lauf_ordner / n).is_file() for n in LAEUFE_DATEIEN):
                faellig.append(lauf_ordner)
    geloescht = []
    for beginn in range(0, len(faellig), LAEUFE_JE_EINTRAG):
        block = []
        for lauf_ordner in faellig[beginn:beginn + LAEUFE_JE_EINTRAG]:
            if (lauf_ordner / "prozess.json").exists():
                continue
            try:
                dateien = {name: hashlib.sha256((lauf_ordner / name).read_bytes()).hexdigest() for name in LAEUFE_DATEIEN if (lauf_ordner / name).is_file()}
            except OSError as fehler:
                print(f"detail: Lauf {lauf_ordner.name} nicht gelöscht ({type(fehler).__name__})", file=sys.stderr)
                continue
            if dateien:
                block.append({"run": lauf_ordner.name, "sha256": dateien})
        if block:
            daten = {"gegenstand": "laeufe", "anzahl": len(block), "laeufe": block, "frist_tage": frist}
            _vollenden(_absicht_schreiben(daten), daten)
            geloescht += [b["run"] for b in block]
    return geloescht


def _zuordnungen_raeumen(jetzt):
    """Zuordnungen, die kein Server abgeholt hat (Rückfrage abgelehnt, Lauf abgebrochen). Der Satz des Hooks zu diesem Aufruf steht in der Tagesdatei."""
    anzahl = 0
    for datei in aufrufe_ordner().iterdir() if aufrufe_ordner().is_dir() else []:
        try:
            if datei.is_file() and jetzt.timestamp() - datei.stat().st_mtime > ZUORDNUNG_ALT_S:
                datei.unlink()
                anzahl += 1
        except OSError:
            continue
    return anzahl


def pflegen(kette=None):
    """Ein Schritt des Takts je Durchgang: abgebrochene Löschungen vollenden, Tage abschließen, nach der Frist löschen (Tagesdateien, Dateien der Läufe), alte
    Zuordnungen räumen. Ein Fehler an einer Datei hält den Takt nicht an: Er steht auf stderr, und `./firma pruefen` zeigt den Tag als überfällig oder die
    Absicht als offen.
    Bezugszeit für Abschließen und Löschen (Nachprüfung 0.14.0, R2-7): der kleinere Wert aus der Uhr und der Zeit des jüngsten Ketteneintrags. `kette` ist diese
    Zeit, gelesen vor dem ersten eigenen Eintrag des Durchgangs (`takt.einmal` übergibt sie; ohne Angabe liest die Funktion sie selbst). Springt die Uhr vor,
    löscht der erste Durchgang danach deshalb nichts; hält der Sprung an, begrenzt `TAGE_JE_DURCHGANG`. Ohne Ketteneintrag gibt es keine Bezugszeit und keine Löschung.
    Checked by: tests/test_nachweis_detaildaten.py (Uhr)."""
    jetzt, frist = kern.jetzt(), frist_tage()
    kette = kettenzeit() if kette is None else kette
    bezug = min(jetzt, kette) if kette is not None else None
    ergebnis = {"frist_tage": frist}

    def schritt(name, funktion, ersatz):
        try:
            return funktion()
        except OSError as fehler:
            print(f"detail: {name} nicht gepflegt ({type(fehler).__name__})", file=sys.stderr)
            return ersatz

    ergebnis["vollendet"], offen = schritt("vollendet", _absichten_vollenden, ([], {}))
    offene_tage = {str(d.get("tag")) for d in offen.values() if d.get("gegenstand") == "tag"}
    offene_laeufe = {str(b.get("run")) for d in offen.values() if d.get("gegenstand") == "laeufe" for b in d.get("laeufe") or [] if isinstance(b, dict)}
    wartet_ab = None
    if bezug is None:
        ergebnis.update(tage=[], geloescht=[], laeufe=[])
    else:
        ergebnis["tage"] = schritt("tage", lambda: _tage_abschliessen(bezug), [])
        ergebnis["geloescht"], wartet_ab = schritt("geloescht", lambda: _tage_loeschen(bezug, frist, offene_tage), ([], None))
        ergebnis["laeufe"] = schritt("laeufe", lambda: _laeufe_loeschen(bezug, frist, offene_laeufe, wartet_ab), [])
    ergebnis["zuordnungen"] = schritt("zuordnungen", lambda: _zuordnungen_raeumen(jetzt), [])
    return ergebnis


# --- Prüfung (`./firma pruefen`) ---------------------------------------------

def pruefung():
    """Was die Kette über die Detaildaten behauptet, gegen das, was da ist: {ok, info, tage, absichten_offen}. Je Tag mit Eintrag `detail.tag`:
    vorhanden (Datei da, sha256 stimmt), veraendert (Datei da, sha256 anders: rot), geloescht (Datei fehlt, Löscheintrag vorhanden und Datei war unverändert),
    veraendert_geloescht (der Löscheintrag sagt `unveraendert: false` oder nennt einen anderen sha256 als der Tageseintrag: rot, bis eine Korrektur der Klasse
    `tagesdatei_veraendert` den Löscheintrag quittiert), veraendert_quittiert (so quittiert, nicht rot),
    nicht_gesichert (Datei fehlt ohne Löscheintrag: Detaildaten stehen nicht in der Sicherung, nach dem Einspielen fehlen sie). Dazu: ueberfaellig
    (Datei älter als Frist plus zwei Tage noch da, der Takt lief nicht) und offen (abgeschlossener Tag ohne Eintrag). `absichten_offen`: Löschungen mit Absicht
    ohne Abschluss, mit Kennung und Nummer der Zeile. Sie stehen in `info`, solange sie offen sind, und sind nicht rot: Der nächste Durchgang des Takts vollendet sie.
    Rot sind `veraendert` und `veraendert_geloescht`. Nachprüfung 0.14.0, R2-3 und R2-6. Checked by: tests/test_nachweis_detaildaten.py."""
    eintraege, geloescht, absichten = {}, {}, {}
    for eintrag in _kette_detail():
        art, daten = eintrag.get("art"), eintrag["daten"]
        if art == TAG_ART and daten.get("tag"):
            eintraege[str(daten["tag"])] = daten
        elif art == ABSICHT_ART and daten.get("id"):
            absichten[str(daten["id"])] = eintrag.get("seq")
        elif art in (GELOESCHT_ART, LAEUFE_ART):
            absichten.pop(str(daten.get("absicht")), None)
            if art == GELOESCHT_ART and daten.get("tag"):
                geloescht[str(daten["tag"])] = eintrag
    tage = {"vorhanden": [], "veraendert": [], "geloescht": [], "veraendert_geloescht": [], "veraendert_quittiert": [], "nicht_gesichert": [], "ueberfaellig": [], "offen": []}
    fraglich = {}
    for tag, daten in sorted(eintraege.items()):
        datei = tagesdatei(tag)
        if datei.is_file():
            tage["vorhanden" if _datei_messen(datei)["sha256"] == daten.get("sha256") else "veraendert"].append(tag)
        elif tag not in geloescht:
            tage["nicht_gesichert"].append(tag)
        elif geloescht[tag]["daten"].get("unveraendert") is False or geloescht[tag]["daten"].get("sha256") != daten.get("sha256"):
            fraglich[tag] = geloescht[tag].get("seq")
        else:
            tage["geloescht"].append(tag)
    if fraglich:
        import nachweis  # erst hier: `nachweis` kennt die Regeln der Korrektur, und nur dieser seltene Fall braucht sie
        korrekturen = nachweis.sicht()["korrekturen"]
        for tag, seq in fraglich.items():
            quittiert = korrekturen.get(seq, {}).get("klasse") == nachweis.QUITTUNG_TAGESDATEI
            tage["veraendert_quittiert" if quittiert else "veraendert_geloescht"].append(f"{tag} (Zeile {seq})")
    jetzt, frist = kern.jetzt(), frist_tage()
    for tag, _ in _tagesdateien():
        if (jetzt.date() - tag).days > frist + 2:
            tage["ueberfaellig"].append(tag.isoformat())
        elif tag.isoformat() not in eintraege and tag < jetzt.date() - timedelta(days=1):
            tage["offen"].append(tag.isoformat())
    namen = {"vorhanden": "vorhanden", "veraendert": "verändert", "geloescht": "gelöscht", "veraendert_geloescht": "vor dem Löschen verändert, nicht quittiert",
             "veraendert_quittiert": "vor dem Löschen verändert, quittiert", "nicht_gesichert": "nicht gesichert", "ueberfaellig": "überfällig zur Löschung", "offen": "ohne Tageseintrag"}
    teile = [f"{len(tage[k])} {namen[k]}" + (f" ({', '.join(tage[k][:5])}{' …' if len(tage[k]) > 5 else ''})" if k not in ("vorhanden", "geloescht") else "") for k in namen if tage[k]]
    offen = [{"id": kennung, "seq": seq} for kennung, seq in absichten.items()]
    if offen:
        genannt = ", ".join("{id} Zeile {seq}".format(**a) for a in offen[:5])
        teile.append(f"{len(offen)} Löschung begonnen, nicht abgeschlossen ({genannt}{' …' if len(offen) > 5 else ''})")
    return {"ok": not tage["veraendert"] and not tage["veraendert_geloescht"], "info": f"Detaildaten, Frist {frist} Tage: " + ("; ".join(teile) or "noch kein Tageseintrag"),
            "tage": tage, "absichten_offen": offen}
