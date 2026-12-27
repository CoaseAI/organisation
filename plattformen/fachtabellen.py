"""S-415 und S-416 (Z-38 A-k12, Träger SV-06 und R-27): Akteur und Herkunft je Handlung in den Fachtabellen. Welche Spalte welche Handlung schreibt, steht
als Daten in `fachtabellen.json`. Beide Werte kommen immer aus dem Kontext (`kern.kontext`), nie aus einem Argument der Handlung, und passen so zur
Kettenzeile derselben Handlung.
- Akteur: Mensch (`mensch:<name>`), Agent (seine Kennung im Modell, sie steht für die Rolle) oder `plattform`. Auf dem Weg des Architekten ist der Akteur
  `unternehmensarchitekt`, nicht der Mensch, für den er handelt.
- Herkunft: der Weg der Kettenzeile (`kern.weg_aus_kontext`), übersetzt nach `herkunft.nach_weg` in den Daten. Ohne Herkunft im Kontext wird die Handlung
  verweigert.
Checked by: tests/test_fachtabellen.py, tests/test_herkunft.py."""
import json
import re
from pathlib import Path

import kern

DATEI = Path(__file__).with_name("fachtabellen.json")
PLATTFORM = "plattform"
DA_PLATZHALTER = "DA-n"  # in `herkunft.nach_weg`: steht für die Kennung des Dauerauftrags
DA_KENNUNG = re.compile(r"DA-[1-9][0-9]{0,8}")


def _daten():
    return json.loads(DATEI.read_text(encoding="utf-8"))


def tabellen():
    """{Tabelle: {Akteurspalte: [Handlung, …]}} aus `fachtabellen.json`."""
    return _daten()["tabellen"]


def herkunftsspalte(akteurspalte):
    """Die Herkunftsspalte neben einer Akteurspalte: `akteur` → `herkunft`, `widerruf_akteur` → `widerruf_herkunft`."""
    return akteurspalte.removesuffix("akteur") + "herkunft"


def art(wert):
    """'mensch', 'plattform' oder 'agent' zu einem gespeicherten Akteur; '' bei leerem Feld (nicht geschehen oder Altbestand)."""
    if not wert:
        return ""
    if wert.startswith("mensch:"):
        return "mensch"
    return PLATTFORM if wert == PLATTFORM else "agent"


def pruefen(wert, k):
    """Darf `wert` im Kontext `k` als Akteur gespeichert werden? Weigert `akteur_fehlt`; `akteur_mensch_ohne_beleg` (ein Mensch, den dieser Kontext nicht
    geprüft hat, also jede Handlung eines Agenten, auch unter Vollmacht); `akteur_ohne_rolle` (weder Agent im Modell noch `plattform`, oder `plattform`
    aus einem Kontext, der nicht die Plattform ist). Liefert `wert`."""
    if not wert:
        raise kern.Verweigert("akteur_fehlt")
    if wert.startswith("mensch:"):
        if not (k["art_akteur"] == "mensch" and k["mensch"] == wert and wert.split(":", 1)[1] in kern.MENSCHEN):
            raise kern.Verweigert("akteur_mensch_ohne_beleg")
        return wert
    if wert == PLATTFORM:
        if k["art_akteur"] != PLATTFORM:
            raise kern.Verweigert("akteur_ohne_rolle", akteur=wert)
        return wert
    if wert not in kern.modell()["agents"] and wert not in kern.SITZUNG_AGENTEN:
        raise kern.Verweigert("akteur_ohne_rolle", akteur=wert[:64])
    return wert


def herkunft_aus(k):
    """Die Herkunft, die der Kontext `k` belegt, sonst '': Er nennt keine (`herkunft` leer), sein Weg steht nicht in den Daten, oder beim Weg Dauerauftrag
    fehlt dessen Kennung."""
    if not k.get("herkunft"):
        return ""
    weg = kern.weg_aus_kontext(k)
    wert = _daten()["herkunft"]["nach_weg"].get(weg, "")
    if wert == DA_PLATZHALTER:
        kennung = str(dict(k.get("auftrag") or {}).get("id") or "")
        return kennung if DA_KENNUNG.fullmatch(kennung) else ""
    return wert


def herkunft_pruefen(wert, k):
    """Darf `wert` im Kontext `k` als Herkunft einer neuen Handlung gespeichert werden? Weigert `herkunft_fehlt` (leer); `herkunft_alt` (diese Marke setzt nur
    die Migration an den Bestand); `herkunft_unbelegt` (der Kontext belegt keine Herkunft); `herkunft_abweichend` (nicht die, die der Kontext belegt, also nicht
    die der Kettenzeile). Liefert `wert`."""
    if not wert:
        raise kern.Verweigert("herkunft_fehlt")
    if wert == _daten()["herkunft"]["altbestand"]:
        raise kern.Verweigert("herkunft_alt")
    belegt = herkunft_aus(k)
    if not belegt:
        raise kern.Verweigert("herkunft_unbelegt")
    if wert != belegt:
        raise kern.Verweigert("herkunft_abweichend", herkunft=wert[:64], belegt=belegt)
    return wert


def akteur(tabelle, spalte, handlung):
    """Der Akteur der laufenden Handlung für `tabelle.spalte`. Aufruf an jeder Schreibstelle, vor dem Schreiben. Weigert `fachtabelle_unbekannt` (Spalte oder
    Handlung steht nicht in den Daten), sonst wie `pruefen`; ohne Identität `identitaet_fehlt`."""
    if handlung not in tabellen().get(tabelle, {}).get(spalte, []):
        raise kern.Verweigert("fachtabelle_unbekannt", tabelle=tabelle, spalte=spalte, handlung=handlung)
    k = kern.kontext()
    return pruefen(PLATTFORM if k["art_akteur"] == PLATTFORM else k["agent"], k)


def herkunft(tabelle, spalte, handlung):
    """Die Herkunft der laufenden Handlung für die Herkunftsspalte `tabelle.spalte`. Aufruf an jeder Schreibstelle neben `akteur`, vor dem Schreiben. Weigert
    `fachtabelle_unbekannt`, sonst wie `herkunft_pruefen`; ohne Identität `identitaet_fehlt`."""
    if not any(herkunftsspalte(s) == spalte and handlung in handlungen for s, handlungen in tabellen().get(tabelle, {}).items()):
        raise kern.Verweigert("fachtabelle_unbekannt", tabelle=tabelle, spalte=spalte, handlung=handlung)
    k = kern.kontext()
    return herkunft_pruefen(herkunft_aus(k), k)
