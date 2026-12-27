"""S-479 (Z-38 A-k5, SV-24, Träger k5-Mandatsblock, MP-b, FV-5; E-5, D-12): der Mandatsblock des Architekten in Daten, ausgeliefert unwirksam.

Der Block (`model/mandatsblock.json`, Schlüssel `unternehmensarchitekt`) ist die maschinenlesbare Liste der Handlungen, die der Architekt auf seinem Weg mit
Dauerauftrag tragen darf. Er spiegelt `dauerauftrag.HANDLUNGEN`, mit 0 Abweichungen in beide Richtungen (`abgleich`); die Quelle bleibt der Code: HANDLUNGEN
ist ein Literal in dauerauftrag.py und wird nie aus dem Block geladen (`operator/werkzeuge/messregeln.py` liest es so).

Wirkung nur einschränkend, hinter einem Schalter des Gründers (Tabelle `mandatsblock_schalter`, Migration `107_mandatsblock_schalter`, leer ausgeliefert):
- Schalter aus (keine Zeile, oder die jüngste hat einen anderen Stand als genau `an`): alles wie bisher, der Block wird nicht gelesen.
- Schalter an: Eine Handlung unter einem Dauerauftrag ist nur gedeckt, wenn sie in HANDLUNGEN und im Block steht (`dauerauftrag._dauerauftrag_pruefen`,
  `dauerauftrag.deckender`). Sonst REFUSED `ausserhalb_mandatsblock`. Ein unlesbarer oder ungültiger Block verweigert jede Handlung (`mandatsblock_ungueltig`).
  Ein Eintrag nur im Block wird nie wirksam: Die Prüfung gegen HANDLUNGEN kommt vorher und bleibt. Der Dauerauftrag der Art „Planfreigabe bis Betrag“
  (`dauerauftrag.PLANFREIGABE`, nicht in HANDLUNGEN) liest den Block nie; ihn prüft allein `dauerauftrag.planfreigabe_pruefen` (Nachbesserung, Befund 1).
Der Block vergibt kein Recht. Den Antrag der Art regel (SV-24) stellt der Stab in der laufenden Firma; seine Erteilung ist nur Beleg und schaltet nichts (E1).

Schalten nur der Gründer im eigenen Terminal (`./firma mandatsblock einschalten|ausschalten --grund … --mensch gruender`, `handlung_weg.nur_gruender_terminal`
vor jeder anderen Prüfung): nie auf dem Weg des Architekten (Chat, Dauerauftrag, Vollmacht), nie in der Stab-Sitzung, nie im Lauf. Beim Einschalten nennt
der Grund die Kennung des Antrags (A-n, E1); die Kette trägt sie und sha256 des Grundes. Kein Werkzeug, kein Wert in laufzeit/konfiguration.json und keine
Rolle setzt den Schalter. Checked by: tests/test_mandat_abgleich.py."""
import hashlib
import json
import re
from pathlib import Path

import handlung_weg
import kern

DATEI = Path(__file__).resolve().parents[1] / "model" / "mandatsblock.json"
VERSION = 1
ROLLE = "unternehmensarchitekt"
SCHLUESSEL = frozenset({"version", "hinweis", ROLLE})
KENNUNG = re.compile(r"[a-z][a-z0-9_-]*(\.[a-z][a-z0-9_-]*)*")
AN, AUS = "an", "aus"
SCHALTER_PRAEFIX = "MBS"
ANTRAG = re.compile(r"(?<![A-Za-z0-9-])A-[1-9][0-9]{0,8}(?![0-9])")  # E1: die Kennung des Antrags SV-24 im Grund
ERSATZ = "Den Mandatsblock schaltet nur der Gründer im eigenen Terminal: ./firma mandatsblock einschalten --grund \"… A-n …\" --mensch gruender."


def laden(pfad=None):
    """Die Handlungen des Blocks des Architekten als Tupel, in der Reihenfolge der Datei. Ungültig (fehlt, kein JSON, andere Schlüssel, andere Version, leerer
    Hinweis, leere Liste, eine Kennung in falscher Form oder doppelt): REFUSED `mandatsblock_ungueltig`."""
    try:
        daten = json.loads((pfad or DATEI).read_text(encoding="utf-8"))
        liste = daten[ROLLE]
        gueltig = (isinstance(daten, dict) and set(daten) == SCHLUESSEL and type(daten["version"]) is int and daten["version"] == VERSION
                   and isinstance(daten["hinweis"], str) and bool(daten["hinweis"].strip()) and isinstance(liste, list) and bool(liste)
                   and all(isinstance(h, str) and KENNUNG.fullmatch(h) for h in liste) and len(set(liste)) == len(liste))
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        gueltig = False
    if not gueltig:
        raise kern.Verweigert("mandatsblock_ungueltig")
    return tuple(liste)


def abgleich(block, handlungen):
    """Block gegen Code in beide Richtungen: {nur_im_block, nur_im_code}, je sortiert. Beide leer heißt 0 Abweichungen."""
    return {"nur_im_block": sorted(set(block) - set(handlungen)), "nur_im_code": sorted(set(handlungen) - set(block))}


def schalter(db):
    """Die Kennung der jüngsten Entscheidung des Gründers, wenn ihr Stand genau `an` ist; sonst None (keine Zeile oder ein anderer Stand: aus). Liest nur."""
    zeile = db.execute("SELECT id, stand FROM mandatsblock_schalter ORDER BY rowid DESC LIMIT 1").fetchone()
    return zeile["id"] if zeile is not None and zeile["stand"] == AN else None


def pruefen(db, handlung, **angaben):
    """Für eine Handlung, die der Dauerauftrag schon deckt (HANDLUNGEN, Umfang): Schalter aus liefert None und liest den Block nicht. Schalter an: die Kennung
    des Schalters, wenn die Handlung im Block steht; sonst REFUSED `ausserhalb_mandatsblock` (mit `handlung` und `angaben`), bei ungültigem Block
    `mandatsblock_ungueltig`. Schreibt nichts."""
    kennung = schalter(db)
    if kennung is None:
        return None
    if handlung not in laden():
        raise kern.Verweigert("ausserhalb_mandatsblock", handlung=str(handlung)[:64], schalter=kennung, **angaben)
    return kennung


def gedeckt(db, handlung):
    """Wie `pruefen`, aber ohne Weigerung (für `dauerauftrag.deckender`): True bei Schalter aus oder Handlung im Block, False sonst und bei ungültigem Block."""
    try:
        pruefen(db, handlung)
    except kern.Verweigert:
        return False
    return True


def _schalten(mensch, grund, stand, art):
    """Nur der Gründer im eigenen Terminal (`nur_gruender_terminal` vor jeder anderen Prüfung), mit Grund; der Grund steht nur in der Tabelle, die Kette trägt
    sha256. Weigert `pflichtfeld_leer:grund`, `text_zu_lang:grund`, beim Einschalten `antrag_fehlt` (kein A-n im Grund)."""
    import planung  # spät, wie in p2._schalten
    handlung_weg.nur_gruender_terminal(mensch, art)
    akteur = kern.mensch_pruefen(mensch)
    if not isinstance(grund, str) or not grund.strip():
        raise kern.Verweigert("pflichtfeld_leer:grund")
    if len(grund) > planung.GO_TEXT_MAX:
        raise kern.Verweigert("text_zu_lang:grund", hoechstens=planung.GO_TEXT_MAX)
    antrag = ANTRAG.search(grund)
    if stand == AN and antrag is None:
        raise kern.Verweigert("antrag_fehlt", ersatz="Im Grund die Kennung des Antrags SV-24 der Art regel nennen, etwa: Antrag A-12 erteilt im Einspieltermin 0.18.7.")
    with kern.transaktion() as db:
        kennung = kern.neue_id(db, SCHALTER_PRAEFIX)
        db.execute("INSERT INTO mandatsblock_schalter (id, stand, grund, mensch, ts) VALUES (?, ?, ?, ?, ?)", (kennung, stand, grund, mensch, kern.jetzt_iso()))
        kern.nachweis(art, {"id": kennung, "stand": stand, "antrag": antrag.group(0) if antrag else "",
                            "grund_sha256": hashlib.sha256(grund.encode("utf-8")).hexdigest()}, akteur=akteur, db=db)
    return {"id": kennung, "stand": stand}


@kern.antwortet
def einschalten_mensch(mensch, grund):
    """`./firma mandatsblock einschalten --grund "… A-n …" --mensch gruender`: nur der Gründer im eigenen Terminal."""
    return _schalten(mensch, grund, AN, "mandatsblock.einschalten")


@kern.antwortet
def ausschalten_mensch(mensch, grund):
    """`./firma mandatsblock ausschalten --grund … --mensch gruender`, auf demselben Weg: der Widerruf. Danach gilt wieder allein HANDLUNGEN."""
    return _schalten(mensch, grund, AUS, "mandatsblock.ausschalten")
