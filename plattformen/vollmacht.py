"""S-696 und S-697 (S-646a und b, E-16 Variante B): die Vollmacht des Architekten. Der Block `vollmacht_architekt` als Daten, die Pflichtnachricht an den
Gründer (`entscheidung_melden`, gerufen von `vor_nachweis`), die Ausnahmen (a) bis (e) an den Handlungen samt Deckelregel (`deckel`), der Widerruf des
Gründers (E16-15a), seine Aufhebung (E16-15b) und der Weg `--als architekt --vollmacht` (`weg`).

S-647: Der Weg (`weg`, gerufen von `dauerauftrag.als_architekt`) wirkt auf den Zeilen in `WIRKSAM`, nur mit gültigem, aktivem Block ohne Widerruf. Kein
Parameter, keine Umgebungsvariable und kein Datenwert erweitert diese Menge. Die bestehenden Bindungen von `handlung_weg` bleiben unverändert.

S-669 (E7-g): Außenschritte jeder Art außer go (Zeile E16-14, Handlungen `VOLLMACHT_AUSSEN`) gehen auf dem Weg der Vollmacht nur, wenn der Gründer den
eigenen Schalter `vollmacht_aussen_schalter` im eigenen Terminal eingeschaltet hat (`aussen_an`, `./firma vollmacht aussen-einschalten`). Ausgeliefert ist
er aus; dann bleibt alles wie vorher. `WIRKSAM` bleibt unberührt. Unter der Vollmacht fällt nur die Prüfung der Art weg (`aussen_art_frei`); Wirkung,
Messakteur, Messwerkzeug und Freigabe-Bezug prüft `aussen._mandat_pruefen` weiter, die Ausnahmen (a) bis (e) gelten weiter.

S-665 (E7-f1, Entscheidung des Gründers 03.12.): Die Liste der weitreichenden Handlungen steht im eigenen obersten Schlüssel `vollmacht_weitreichend` von
model/platforms.yaml (`weitreichend`), nicht im Block; der Block samt `fassung`, `FELDER` und `WIRKSAM` bleiben. Jede Nachricht `info.gruender.entscheidung` trägt
das Feld `klasse` (`klasse`, gerechnet in `vor_nachweis` aus den Merkmalen, die die Plattform während der Handlung vormerkt: `merken`, `budget_merken`), bei
einer Budgethandlung dazu `wert_alt`, `wert_neu` und `waehrung`. Eine fehlende oder ungültige Liste macht jede Handlung weitreichend, nie still Routine.
Den Schlüssel schützt `STAND_SCHLUESSEL`. Kein Recht ändert sich: Die Klasse ist nur Angabe in der Nachricht.

S-667 (E7-f3, Entscheidung des Gründers 03.12.: jetzt bauen, ausgeschaltet): die zweite Stimme. Unter `--vollmacht` verlangt eine Handlung der Klasse
`weitreichend` den Beleg `--beleg PV-n`, einen Prüfvermerk des Stabs (S-666) mit Urteil einverstanden zu genau dieser Handlung und diesem Gegenstand, der
noch für keine Handlung verwendet wurde (`beleg_pruefen`). Die Ausnahmen (a) bis (e) gehen vor; ein Beleg hebt keine auf. Die Pflicht hängt am Schalter
des Gründers (`beleg_an`, `./firma vollmacht beleg-einschalten`); ausgeliefert ist er aus, dann ändert sich nichts. Ohne `--vollmacht` ändert sich nie etwas.

Annahmen (die Vorgabe legt sie nicht fest): `fassung` ist der sha256 über den Block ohne `fassung` als JSON mit sortierten Schlüsseln, ohne Leerraum, in UTF-8.
Ein formal falscher Block verweigert `vollmacht_ungueltig`. `ziel` ist ein Text oder eine nicht leere Liste von Texten. Alles ist fail-closed: Nur `aktiv: true`
(Wahrheitswert) mit passender Fassung gilt.
Checked by: tests/test_vollmacht.py, tests/test_vollmacht_klasse.py (S-665), tests/test_vollmacht_beleg.py (S-667)."""
import argparse
import hashlib
import json
import math
import re
import shlex
import sqlite3
from datetime import timedelta
from pathlib import Path

import bus
import fachtabellen
import handlung_weg
import kern
import sicherung

# Vorgabe, Inhalt 3: Pflichtfelder der Nachricht in dieser Reihenfolge. Die Frage, was ein Platzhalter ist, legt die Vorgabe nicht fest.
# Annahme: ein Text ohne Buchstaben und Ziffern, ein Feld in spitzen oder geschweiften Klammern oder eines der Wörter TODO, TBD, FIXME, XXX.
NACHRICHT_FELDER = ("handlung", "gegenstand", "ziel", "wozu", "danach", "ruecknahme", "klasse")  # S-665: klasse am Ende
PLATZHALTER = re.compile(r"<[^<>\n]+>|\{[^{}\n]*\}|\b(?:TODO|TBD|FIXME|XXX)\b", re.IGNORECASE)
# S-665 (E7-f1): die Klasse einer Handlung unter Vollmacht, nur diese zwei Werte (`klasse_unbekannt`). Die Zeile heißt wie das Feld, klein: `klasse: …`.
KLASSE_WEITREICHEND, KLASSE_ROUTINE = "weitreichend", "routine"
KLASSEN = (KLASSE_WEITREICHEND, KLASSE_ROUTINE)
# Nur bei einer Budgethandlung, nur alle drei zusammen, nach `klasse` in dieser Reihenfolge.
BUDGET_FELDER = ("wert_alt", "wert_neu", "waehrung")
WAEHRUNGEN = ("EUR", "USD")  # Plan und Kosten in EUR, Wochenbudget in USD
TITEL = {"ruecknahme": "Rücknahme", "klasse": "klasse"}
# S-667 (E7-f3): die Kennung des Belegs der zweiten Stimme, nur bei einer weitreichenden Handlung mit eingeschaltetem Schalter, als letzte Zeile der Nachricht
# (`beleg: PV-n`) und im Nachweis `vollmacht.entscheidung` (Feld `beleg`); im Nachweis der Handlung heißt das Feld BELEG_NACHWEIS. Ältere Nachrichten bleiben.
BELEG_FELD = "beleg"
BELEG_NACHWEIS = "zweite_stimme"
BELEG_FORM = re.compile(r"PV-[1-9][0-9]{0,11}")

FELDER = ("aktiv", "seit", "grundlage", "fassung", "ausnahmen")
AUSNAHME_FELDER = ("id", "art", "ziel", "probe")
AUSNAHME_IDS = ("a", "b", "c", "d", "e")
AUSNAHME_ARTEN = ("zeile", "freigabe_art", "regel", "schwelle")


def fassung_von(block):
    """Der sha256 des Blocks ohne das Feld `fassung`."""
    ohne = {k: v for k, v in block.items() if k != "fassung"}
    try:
        text = json.dumps(ohne, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)
    except (TypeError, ValueError):
        raise kern.Verweigert("vollmacht_ungueltig", feld="block")
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _text(wert):
    return isinstance(wert, str) and bool(wert.strip())


def _ausnahme_pruefen(eintrag):
    if not isinstance(eintrag, dict) or set(eintrag) != set(AUSNAHME_FELDER):
        raise kern.Verweigert("vollmacht_ungueltig", feld="ausnahmen")
    ziel = eintrag["ziel"]
    ziel_gut = _text(ziel) or (isinstance(ziel, list) and bool(ziel) and all(_text(z) for z in ziel))
    if eintrag["id"] not in AUSNAHME_IDS or eintrag["art"] not in AUSNAHME_ARTEN or not ziel_gut or not _text(eintrag["probe"]):
        raise kern.Verweigert("vollmacht_ungueltig", feld="ausnahmen")


def block_pruefen(block):
    """Form des Blocks. Eine entfernte Ausnahme ist erlaubt (der Gründer darf einzeln entfernen), eine doppelte oder unbekannte nicht."""
    if not isinstance(block, dict) or set(block) != set(FELDER):
        raise kern.Verweigert("vollmacht_ungueltig", feld="block")
    if not isinstance(block["aktiv"], bool):
        raise kern.Verweigert("vollmacht_ungueltig", feld="aktiv")
    for feld in ("seit", "grundlage"):
        if not _text(block[feld]):
            raise kern.Verweigert("vollmacht_ungueltig", feld=feld)
    if not isinstance(block["ausnahmen"], list):
        raise kern.Verweigert("vollmacht_ungueltig", feld="ausnahmen")
    for eintrag in block["ausnahmen"]:
        _ausnahme_pruefen(eintrag)
    ids = [e["id"] for e in block["ausnahmen"]]
    if len(ids) != len(set(ids)):
        raise kern.Verweigert("vollmacht_ungueltig", feld="ausnahmen")
    if block["fassung"] != fassung_von(block):
        raise kern.Verweigert("vollmacht_ungueltig", feld="fassung")


def aktive_fassung(block):
    """Die Fassung eines gültigen, aktiven Blocks. Fehlt der Block oder ist er nicht aktiv: `vollmacht_inaktiv`; sonst gilt `block_pruefen`."""
    if block is None or (isinstance(block, dict) and block.get("aktiv") is False):
        raise kern.Verweigert("vollmacht_inaktiv")
    block_pruefen(block)
    return block["fassung"]


def zahl_text(wert):
    """S-665: eine Zahl der Nachricht. Ganze Werte ohne Nachkommastellen (`40`), sonst wie Python (`40.5`)."""
    return str(int(wert)) if float(wert).is_integer() else str(float(wert))


def nachricht_text(felder):
    """Der Freitext der Nachricht aus genau den Feldern NACHRICHT_FELDER, je eine Zeile. Verweigert `pflichtfeld_leer:<feld>` (fehlt, kein Text oder leer),
    `pflichtfeld_platzhalter:<feld>` und `nachricht_feld_unbekannt`. S-665: `klasse` nur `weitreichend` oder `routine` (`klasse_unbekannt`); die
    BUDGET_FELDER nur alle drei zusammen (`pflichtfeld_leer:<feld>` für das fehlende), die Werte als Betrag ab 0 (`budget_wert_ungueltig`), die Währung aus
    WAEHRUNGEN (`waehrung_unbekannt`). S-667: `beleg` wahlweise, nur eine Kennung PV-n (`zweite_stimme_ungueltig`), als letzte Zeile."""
    unbekannt = sorted(str(f) for f in set(felder) - set(NACHRICHT_FELDER) - set(BUDGET_FELDER) - {BELEG_FELD})
    if unbekannt:
        raise kern.Verweigert("nachricht_feld_unbekannt", unbekannt=unbekannt)
    zeilen = []
    for feld in NACHRICHT_FELDER:
        kern.pflicht(**{feld: felder.get(feld)})
        wert = " ".join(sicherung.bereinigen(felder[feld]).split())  # einzeilig: Kein Wert täuscht ein weiteres Feld vor
        if PLATZHALTER.search(wert) or not any(z.isalnum() for z in wert):
            raise kern.Verweigert(f"pflichtfeld_platzhalter:{feld}")
        if feld == "klasse" and wert not in KLASSEN:
            raise kern.Verweigert("klasse_unbekannt", erlaubt=list(KLASSEN))
        zeilen.append(f"{TITEL.get(feld, feld.capitalize())}: {wert}")
    if any(f in felder for f in BUDGET_FELDER):
        fehlt = [f for f in BUDGET_FELDER if f not in felder]
        if fehlt:
            raise kern.Verweigert(f"pflichtfeld_leer:{fehlt[0]}")
        for feld in ("wert_alt", "wert_neu"):
            if not _betrag(felder[feld]):
                raise kern.Verweigert("budget_wert_ungueltig", feld=feld)
        if felder["waehrung"] not in WAEHRUNGEN:
            raise kern.Verweigert("waehrung_unbekannt", erlaubt=list(WAEHRUNGEN))
        zeilen += [f"wert_alt: {zahl_text(felder['wert_alt'])}", f"wert_neu: {zahl_text(felder['wert_neu'])}", f"waehrung: {felder['waehrung']}"]
    if BELEG_FELD in felder:  # S-667: die Kennung des Belegs der zweiten Stimme
        if not isinstance(felder[BELEG_FELD], str) or not BELEG_FORM.fullmatch(felder[BELEG_FELD]):
            raise kern.Verweigert("zweite_stimme_ungueltig", feld=BELEG_FELD)
        zeilen.append(f"{BELEG_FELD}: {felder[BELEG_FELD]}")
    return "\n".join(zeilen)


def entscheidung_melden(db, fassung, vorgang, felder, klasse_grund=""):
    """Die Nachricht an den Gründer in der offenen Transaktion `db` des Aufrufers, dazu der Nachweis mit der Grundlage `vollmacht` und der Fassung. Scheitert
    hier etwas, rollt die Transaktion auch die Zustandsänderung zurück (fail-closed), sofern der Aufrufer die Ausnahme nicht abfängt. Die Nachricht hat keine
    Frist und weckt niemanden (`info.*`). Prüft die Vollmacht nicht selbst, das ist Sache des Aufrufers; noch ruft sie keine Handlung (S-646b).
    S-665: Der Nachweis trägt die Klasse, mit `klasse_grund` auch, warum sie ohne gültige Liste weitreichend ist (`weitreichend_ungueltig`).
    Liefert die Kennung der Nachricht."""
    kern.pflicht(fassung=fassung, vorgang=vorgang)
    text = nachricht_text(felder)
    kennung = bus.plattform_senden(db, "plattform", "gruender", bus.ENTSCHEIDUNG, vorgang, text)
    daten = {"nachricht": kennung, "vorgang": vorgang, "grundlage": "vollmacht", "fassung": fassung, "klasse": felder["klasse"],
             **({BELEG_FELD: felder[BELEG_FELD]} if felder.get(BELEG_FELD) else {})}  # S-667
    kern.nachweis("vollmacht.entscheidung", {**daten, **({"klasse_grund": klasse_grund} if klasse_grund else {})}, db=db)
    return kennung


# Vorgabe, Inhalt 3: so lange zeigt die Lage eine Entscheidung.
ANZEIGE_TAGE = 7
ANZEIGE_TITEL = "Vom Architekten entschieden"
# S-670 (E7-i1): Der Abschnitt der Lage zeigt dazu die Betriebseingriffe, die der Architekt gemeldet hat (`eingriff.melden`). `entscheidungen` ohne Angabe
# zählt weiter nur die Entscheidungen unter Vollmacht.
ANZEIGE_CODES = (bus.ENTSCHEIDUNG, bus.EINGRIFF)


def entscheidungen(db, tage=ANZEIGE_TAGE, codes=(bus.ENTSCHEIDUNG,)):
    """Die Meldungen der letzten `tage` Tage in der Reihenfolge ihrer Entstehung: [{id, erstellt, vorgang, zeilen}]. Gezählt wird nur, was die Plattform
    an den Gründer gesendet hat (Code aus `codes`, Absender und Empfänger); der Status zählt nicht, eine erledigte Nachricht bleibt sichtbar. Liest nur."""
    seit = (kern.jetzt() - timedelta(days=tage)).isoformat(timespec="seconds")
    codes = tuple(codes)
    treffer = db.execute(f"SELECT id, erstellt, vorgang, inhalt FROM nachrichten WHERE code IN ({', '.join('?' * len(codes))}) AND von = 'plattform' "
                         "AND an = 'gruender' AND erstellt >= ? ORDER BY rowid", (*codes, seit)).fetchall()
    return [{"id": z["id"], "erstellt": z["erstellt"], "vorgang": z["vorgang"], "zeilen": (z["inhalt"] or "").split("\n")} for z in treffer]


def entscheidungen_text(db):
    """Der Abschnitt der lokalen Lage. Er trägt Freitext und gehört deshalb nie in den Bericht an die Grundstruktur. S-670: mit den Betriebseingriffen."""
    liste = entscheidungen(db, codes=ANZEIGE_CODES)
    text = f"## {ANZEIGE_TITEL} ({len(liste)})\n\nLetzte {ANZEIGE_TAGE} Tage. Nur zur Kenntnis, niemand wartet auf dich.\n\n"
    for e in liste:
        text += f"- {e['id']} · {e['erstellt']} · {e['vorgang']}\n" + "".join(f"  - {zeile}\n" for zeile in e["zeilen"])
    return text + ("\n" if liste else "keine\n\n")


# Nachtrag des Architekten, Ausnahme e: „Deckel ×2 je Ziel“. Unter der Vollmacht höchstens das Doppelte des Werts des Gründers.
DECKEL_FAKTOR = 2


def _betrag(wert):
    return type(wert) in (int, float) and math.isfinite(wert) and wert >= 0


def deckel_pruefen(gruender_wert, neu):
    """Ausnahme (e) für eine Größe. `gruender_wert` ist der letzte Wert, den der Gründer selbst und ohne Vollmacht für dieselbe Größe gesetzt hat (oder
    None); diesen Wert sucht der Aufrufer, nie den zuletzt gesetzten Wert überhaupt. So zählt ein Wert unter der Vollmacht nie als Deckel, und mehrere
    Erhöhungen schaukeln sich nicht hoch. Verweigert `vollmacht_ausnahme:e` ohne Wert des Gründers, über dem Doppelten und bei allem, was kein endlicher
    Betrag ab 0 ist."""
    if not _betrag(gruender_wert) or not _betrag(neu) or neu > DECKEL_FAKTOR * gruender_wert:
        raise kern.Verweigert("vollmacht_ausnahme:e")


# Die Suche nach dem Wert des Gründers. Größen: ("plan", ebene, bezug, topf), ("wochenbudget", einheit), ("kosten", posten).
# Annahmen: Gründer ist nur `mensch:gruender` (nie das Sparring). Sein eigener Weg ist das Terminal oder die Stab-Sitzung, ohne Auftrag; eine Whitelist, damit
# auch ein künftiger Weg der Vollmacht nie zählt. Beim Wochenbudget zählt nur der stehende Betrag: Eine Erhöhung für eine Woche liegt immer darüber, ohne
# sie ist die Obergrenze also nie höher.
GRUENDER = "mensch:gruender"
GRUENDER_WEGE = ("terminal", "stab_sitzung")


def _eigene_handlung(eintrag):
    return (eintrag.get("ergebnis") == "DECIDED" and eintrag.get("agent") == GRUENDER and eintrag.get("art_akteur") == "mensch"
            and (eintrag.get("wie") or {}).get("weg") in GRUENDER_WEGE and not eintrag.get("auftrag"))


def _gesetzt(art, daten):
    """(Größe, Wert), die ein Eintrag der Kette setzt, oder None. Eine erteilte Freigabe der Art budget oder kosten setzt ihren Wert wie der Befehl."""
    if art == "freigabe.erteilen":
        gegenstand = daten.get("gegenstand") or {}
        art = {"budget": "controlling.plan_setzen_mensch", "kosten": "controlling.kosten_setzen_mensch"}.get(daten.get("art"))
        daten = gegenstand
    if art == "controlling.plan_setzen_mensch":
        bezug = daten.get("id") or ""  # Die Ebene unternehmen hat keinen Bezug.
        return ("plan", daten.get("ebene"), "" if daten.get("ebene") == "unternehmen" else bezug, daten.get("topf")), daten.get("betrag")
    if art == "controlling.wochenbudget_setzen" and daten.get("woche") == "stehend":
        return ("wochenbudget", daten.get("einheit")), daten.get("betrag_usd")
    if art == "controlling.kosten_setzen_mensch" and "posten" in daten:
        return ("kosten", daten["posten"]), daten.get("jahreswert")
    return None


def gruender_wert(groesse, eintraege=None):
    """Der letzte Wert, den der Gründer selbst und ohne Vollmacht für `groesse` gesetzt hat, oder None. Liest die Nachweiskette (`eintraege`, ohne Angabe die
    laufende) und schreibt nichts; ob die Kette unversehrt ist, prüft diese Funktion nicht. Eine Rücknahme einer Freigabe wertet sie nicht aus: Zurücknehmen
    lässt sich nur eine Erteilung des Sparrings (`freigabe._entscheidung_pruefen`), und die zählt hier nie."""
    eintraege = kern.nachweise_lesen() if eintraege is None else eintraege
    wert = None
    for eintrag in eintraege:
        if not _eigene_handlung(eintrag):
            continue
        treffer = _gesetzt(eintrag.get("art"), eintrag.get("daten") or {})
        if treffer is not None and treffer[0] == tuple(groesse):
            wert = treffer[1]
    return wert


SCHLUESSEL = "vollmacht_architekt"


def block_lesen():
    """Der Block aus dem laufenden Modell, bei jedem Aufruf neu gelesen (`kern.modell` hält keinen Zwischenspeicher), oder None."""
    return kern.modell()["platforms"].get(SCHLUESSEL)


# S-665 (E7-f1, Entscheidung des Gründers 03.12.): die Liste der weitreichenden Handlungen unter Vollmacht, im eigenen obersten Schlüssel neben dem Block.
# Ein Eintrag ist {handlung, bedingung}; `handlung` ist der Name des Wegs (`architekt_weg`, wie in `dauerauftrag.als_architekt`), bei BUDGET_BEDINGUNG das
# Wort `budget` für jede Handlung, die einen Budgetwert setzt. Bekannte Bedingungen (`_bekannt`): `immer` an einer Handlung aus einer Spalte `cli` von E-16,
# `art:<Art>` an `freigabe.erteilen` mit einer Art aus E-16, `trotz` an `ziel.abnehmen`, `ziel_freigegeben` an `verwerfen`, BUDGET_BEDINGUNG an `budget`.
# Alle anderen Handlungen unter Vollmacht sind Routine. Fail-closed: Fehlt die Liste oder ist sie ungültig, ist jede Handlung weitreichend
# (`weitreichend_ungueltig` im Nachweis), ein Tippfehler macht nie still eine Handlung zur Routine.
WEITREICHEND_SCHLUESSEL = "vollmacht_weitreichend"
WEITREICHEND_FELDER = ("handlung", "bedingung")
BUDGET_HANDLUNG = "budget"
BUDGET_BEDINGUNG = "plan_je_ziel_wochenbudget_oder_kosten_ueber_letztem_wert"
BEDINGUNG_IMMER = "immer"
BEDINGUNG_ART = "art:"
BEDINGUNGEN = {"trotz": "ziel.abnehmen", "ziel_freigegeben": "verwerfen", BUDGET_BEDINGUNG: BUDGET_HANDLUNG}
CLI_HANDLUNGEN = frozenset(h for z in handlung_weg.E16 for h in z["cli"])
FREIGABE_ARTEN = frozenset(a for z in handlung_weg.E16 for a in z["arten"])


def _bekannt(handlung, bedingung):
    if bedingung == BEDINGUNG_IMMER:
        return handlung in CLI_HANDLUNGEN
    if bedingung.startswith(BEDINGUNG_ART):
        return handlung == "freigabe.erteilen" and bedingung[len(BEDINGUNG_ART):] in FREIGABE_ARTEN
    return BEDINGUNGEN.get(bedingung) == handlung


def weitreichend_pruefen(liste):
    """Die Paare (Handlung, Bedingung) einer Liste in der Reihenfolge der Liste. Verweigert `weitreichend_ungueltig` (mit `feld`), wenn sie keine nicht leere Liste
    ist, ein Eintrag nicht genau `handlung` und `bedingung` als nicht leere Texte hat, ein Paar doppelt oder unbekannt ist."""
    if not isinstance(liste, list) or not liste:
        raise kern.Verweigert("weitreichend_ungueltig", feld="liste")
    paare = []
    for eintrag in liste:
        if not isinstance(eintrag, dict) or set(eintrag) != set(WEITREICHEND_FELDER) or not all(_text(eintrag[f]) for f in WEITREICHEND_FELDER):
            raise kern.Verweigert("weitreichend_ungueltig", feld="eintrag")
        paar = (eintrag["handlung"], eintrag["bedingung"])
        if paar in paare:
            raise kern.Verweigert("weitreichend_ungueltig", feld="doppelt", handlung=paar[0], bedingung=paar[1])
        if not _bekannt(*paar):
            raise kern.Verweigert("weitreichend_ungueltig", feld="unbekannt", handlung=paar[0][:64], bedingung=paar[1][:80])
        paare.append(paar)
    return paare


def weitreichend():
    """Die Paare der Liste aus dem laufenden Modell, bei jedem Aufruf neu gelesen. Fehlt der Schlüssel: `weitreichend_ungueltig` wie bei einer ungültigen Liste."""
    return weitreichend_pruefen(kern.modell()["platforms"].get(WEITREICHEND_SCHLUESSEL))


def _budget_zaehlt(groesse):
    """Plan je Ziel, Wochenbudget je Einheit und Kosten zählen; ein Plan einer anderen Ebene (unternehmen, einheit, team) ist Routine."""
    groesse = list(groesse or [])
    return bool(groesse) and (groesse[0] in ("wochenbudget", "kosten") or (groesse[0] == "plan" and len(groesse) > 1 and groesse[1] == "ziel"))


def _budget_hoeher(eintrag):
    """Liegt der neue Wert über dem zuletzt gültigen derselben Größe? Ohne alten Wert gilt 0. Ein Wert, der kein Betrag ist, zählt als höher (fail-closed)."""
    alt, neu = eintrag.get("alt"), eintrag.get("neu")
    alt = 0 if alt is None else alt
    return not (_betrag(alt) and _betrag(neu)) or neu > alt


def klasse(handlung, merkmale, liste):
    """`weitreichend`, wenn ein Paar der Liste auf die Handlung `handlung` mit den vorgemerkten `merkmale` passt, sonst `routine`. `liste`: Paare wie aus
    `weitreichend`; None heißt ungültig, dann weitreichend. `merkmale`: {trotz, ziel_freigegeben, art, budget: [{groesse, alt, neu, waehrung}]}. Liest nichts."""
    if liste is None:
        return KLASSE_WEITREICHEND
    merkmale = merkmale or {}
    for eintrag_handlung, bedingung in liste:
        if bedingung == BUDGET_BEDINGUNG:
            treffer = any(_budget_zaehlt(b.get("groesse")) and _budget_hoeher(b) for b in merkmale.get("budget") or [])
        elif eintrag_handlung != handlung:
            treffer = False
        elif bedingung == BEDINGUNG_IMMER:
            treffer = True
        elif bedingung.startswith(BEDINGUNG_ART):
            treffer = merkmale.get("art") == bedingung[len(BEDINGUNG_ART):]
        elif bedingung in BEDINGUNGEN:
            treffer = merkmale.get(bedingung) is True
        else:
            treffer = True  # eine Bedingung, die `weitreichend_pruefen` nicht kennt, gibt es hier nicht; sonst weitreichend
        if treffer:
            return KLASSE_WEITREICHEND
    return KLASSE_ROUTINE


def budget_anzeige(eintraege, klasse_wert):
    """S-665 (Nachbesserung, Befund 3): der Budgetwert, dessen `wert_alt`, `wert_neu` und `waehrung` die Nachricht trägt, oder None ohne Budgetwert. Ist die
    Klasse weitreichend, der erste Eintrag, der als Budget zählt und über dem zuletzt gültigen Wert liegt (dieselbe Regel wie in `klasse`), damit Klasse und
    Werte zusammenpassen; sonst und ohne solchen Eintrag der erste. Liest nichts."""
    eintraege = list(eintraege or [])
    if not eintraege:
        return None
    if klasse_wert == KLASSE_WEITREICHEND:
        return next((b for b in eintraege if _budget_zaehlt(b.get("groesse")) and _budget_hoeher(b)), eintraege[0])
    return eintraege[0]


def _meldung():
    """Der Merker der Nachricht im Kontext des Aufrufs unter Vollmacht (`weg`), sonst None."""
    if auftrag() is None:
        return None
    meldung = kern.kontext().get("meldung")
    return meldung if isinstance(meldung, dict) else None


def merken(**merkmale):
    """S-665: Merkmale der laufenden Handlung für die Klasse (`trotz`, `ziel_freigegeben`, `art`). Ohne Vollmacht tut sie nichts."""
    meldung = _meldung()
    if meldung is not None:
        meldung.setdefault("merkmale", {}).update(merkmale)


def budget_merken(groesse, alt, neu, waehrung):
    """S-665: ein Budgetwert der laufenden Handlung: Größe wie bei `deckel`, der zuletzt gültige Wert derselben Größe (None ohne, dann 0), der neue, die
    Währung. Für Klasse und Werte der Nachricht. Ohne Vollmacht tut sie nichts."""
    meldung = _meldung()
    if meldung is not None:
        meldung.setdefault("budget", []).append({"groesse": [str(g) for g in groesse], "alt": 0 if alt is None else alt, "neu": neu, "waehrung": waehrung})


# E16-15a (Vorgabe, Inhalt 5): der Widerruf des Gründers. Er steht als Eintrag in der Nachweiskette, nicht im Block, und gilt deshalb sofort, auch wenn ein
# neuer Stand einen anderen Block bringt. Annahme (fail-closed): Er gilt für jede Fassung. Aufheben kann ihn nur E16-15b (`vollmacht setzen`).
WIDERRUF = "vollmacht.widerrufen"
SETZEN = "vollmacht.setzen"


def _setzt_wieder(eintrag):
    """Die Fassung, für die ein Eintrag den Widerruf aufhebt, oder None. Es zählt nur die eigene Handlung des Gründers im eigenen Terminal: Eine Stab-Sitzung,
    ein Weg des Architekten oder ein anderer Akteur hebt nie etwas auf."""
    if eintrag.get("art") != SETZEN or not _eigene_handlung(eintrag) or eintrag["wie"]["weg"] != "terminal":
        return None
    return (eintrag.get("daten") or {}).get("fassung") or None


def widerrufen_seit(eintraege=None):
    """Zeitpunkt des geltenden Widerrufs in der Nachweiskette oder None. Als Widerruf zählt jeder DECIDED-Eintrag der Art WIDERRUF. Er gilt, bis der Gründer
    ihn mit `vollmacht setzen` aufhebt, und zwar nur für die dort genannte Fassung: Hat der laufende Block eine andere, gilt er wieder (Annahme,
    fail-closed). Ob die Kette unversehrt ist, prüft diese Funktion nicht. Lässt sich die Kette nicht lesen, wirft sie: Der Aufrufer verweigert dann. Liest
    nur."""
    eintraege = kern.nachweise_lesen() if eintraege is None else eintraege
    seit = aufgehoben = None
    for e in eintraege:
        if e.get("ergebnis") != "DECIDED":
            continue
        if e.get("art") == WIDERRUF:
            if seit is None or aufgehoben is not None:
                seit, aufgehoben = e.get("ts") or "unbekannt", None
        elif seit is not None:
            aufgehoben = _setzt_wieder(e) or aufgehoben
    if seit is None or (aufgehoben is not None and aufgehoben == _laufende_fassung(block_lesen())):
        return None
    return seit


def _laufende_fassung(block):
    return block.get("fassung") if isinstance(block, dict) else None


@kern.antwortet
def setzen_mensch(mensch, fassung="", grund=""):
    """`./firma vollmacht setzen --fassung <sha256> --mensch gruender` (E16-15b): nur Gruender und nur im eigenen Terminal, weder in einer Sitzung noch auf dem
    Architektenweg. Annahme, die Vorgabe lässt die Argumente offen: Der Befehl setzt den laufenden Block wieder in Kraft, hebt also einen Widerruf für genau
    diese Fassung auf. Er verlangt die Fassung (`pflichtfeld_leer:fassung`, `vollmacht_fassung_abweichend`) und einen gültigen, aktiven Block
    (`vollmacht_inaktiv`, `vollmacht_ungueltig`). Den Block ändert er nicht, auch keine Ausnahme: Das tut nur ein neuer Stand. Er öffnet kein Tor.
    Checked by: tests/test_vollmacht.py (Setzen)."""
    handlung_weg.architektenweg_pruefen("vollmacht.setzen")
    akteur = kern.mensch_pruefen(mensch)
    if mensch != "gruender":
        raise kern.Verweigert("nur_gruender")
    kern.pflicht(fassung=fassung)
    block = block_lesen()
    if fassung != _laufende_fassung(block):
        raise kern.Verweigert("vollmacht_fassung_abweichend")
    aktive_fassung(block)
    with kern.transaktion() as db:
        kern.nachweis(SETZEN, {"fassung": str(fassung), "grund": sicherung.bereinigen(grund or "")}, akteur=akteur, db=db)
    return {"gesetzt": True, "fassung": str(fassung)}


@kern.antwortet
def widerrufen_mensch(mensch, fassung="", grund=""):
    """`./firma vollmacht widerrufen --mensch gruender` (E16-15a): nur Gruender, im eigenen Terminal oder in der Stab-Sitzung, nie auf dem Architektenweg
    (`nur_gruender_terminal`). Er verlangt keinen Grund und prüft den Block nicht: Auch ein ungültiger oder fehlender Block lässt sich widerrufen, und ein
    zweiter Widerruf gelingt. Nur wer `fassung` nennt, bindet den Widerruf an den laufenden Block, sonst `vollmacht_fassung_abweichend`. Der Grund steht in
    der Nachweiskette. Alle Daueraufträge, die unter Vollmacht erteilt wurden, erlöschen in derselben Transaktion; die Antwort nennt sie (S-697).
    Checked by: tests/test_vollmacht.py (Widerruf), tests/test_vollmacht_weg.py."""
    handlung_weg.architektenweg_pruefen("vollmacht.widerrufen")
    akteur = kern.mensch_pruefen(mensch)
    if mensch != "gruender":
        raise kern.Verweigert("nur_gruender")
    block = block_lesen()
    laufend = _laufende_fassung(block)
    if fassung and fassung != laufend:
        raise kern.Verweigert("vollmacht_fassung_abweichend")
    unter_vollmacht = dauerauftraege_unter_vollmacht()
    beendet = []
    with kern.transaktion() as db:
        for kennung in unter_vollmacht:
            if db.execute("SELECT 1 FROM dauerauftraege WHERE id = ? AND COALESCE(widerrufen, '') = ''", (kennung,)).fetchone() is None:
                continue
            db.execute("UPDATE dauerauftraege SET widerrufen = ?, widerruf_von = ?, widerruf_grund = ?, widerruf_akteur = ?, widerruf_herkunft = ? WHERE id = ?",
                       (kern.jetzt_iso(), mensch, "Vollmacht widerrufen",
                        fachtabellen.akteur("dauerauftraege", "widerruf_akteur", "dauerauftrag.widerrufen"),
                        fachtabellen.herkunft("dauerauftraege", "widerruf_herkunft", "dauerauftrag.widerrufen"), kennung))
            beendet.append(kennung)
        kern.nachweis(WIDERRUF, {"fassung": str(laufend or ""), "grund": sicherung.bereinigen(grund or ""), "dauerauftraege": beendet}, akteur=akteur, db=db)
    return {"widerrufen": True, "fassung": str(laufend or ""), "dauerauftraege": beendet}


# S-647: die Zeilen von E-16, auf denen die Vollmacht wirkt: genau die mit Bindung nur Terminal und „Vollmacht ja“. E16-12 (Ausnahme c), E16-15a und
# E16-15b sind nicht dabei. Die Menge ist eine Konstante im Code: Kein Parameter, keine Umgebungsvariable und kein Datenwert ändert sie.
WIRKSAM = frozenset(("E16-01", "E16-02", "E16-04", "E16-05", "E16-06", "E16-07", "E16-08", "E16-09", "E16-10", "E16-11", "E16-13", "E16-21"))
# Befehle der CLI, deren Zeile in E-16 unter einem internen Namen steht.
CLI_NAMEN = {"verwerfen": "verwerfen.ziel_freigegeben"}
GRUNDLAGE = "vollmacht"
# Bis S-668 stand dieser feste Text als Rücknahme in jeder Nachricht. Er hat keine der vier Formen (`ruecknahme_pruefen`) und steht nicht mehr in der
# Nachricht; die Rücknahme nennt jetzt jeder Aufruf selbst (`--ruecknahme`).
RUECKNAHME = ("Du nimmst die Entscheidung im eigenen Terminal zurück. Alle weiteren Entscheidungen stoppst du mit ./firma vollmacht widerrufen "
              "--mensch gruender.")
# S-668 (E7-f4): die vier Formen der Rücknahme unter Vollmacht.
RUECKNAHME_NICHT = "nicht rücknehmbar"
RUECKNAHME_FIRMA = "./firma "
RUECKNAHME_GIT = "git "
RUECKNAHME_FORMEN = (f"wörtlich „{RUECKNAHME_NICHT}“", f"„{RUECKNAHME_FIRMA}<Verb> …“ mit einem Verb der Plattform", f"„{RUECKNAHME_GIT}…“",
                     "Pfad einer vorhandenen Datei, relativ zum Ordner der Firma")
# Ausnahmen, die an der Handlung selbst hängen: Handlung -> Kennung.
AUSNAHME_HANDLUNGEN = {"vollmacht.setzen": "a", "vollmacht.widerrufen": "a", "planung.go-vorab": "c", "aussen.beginnen.go": "c"}
AUSNAHME_WIRKUNGEN = ("zahlung", "kundenkontakt")  # Ausnahme (d): Cashout (X4) und Kundenkontakt (X5)
# Ausnahmen (a) und (b) bei Freigaben. Annahme (die Vorgabe legt kein Merkmal fest): Es zählt, was Gegenstand oder Text des Antrags nennen.
FREIGABE_MERKMAL_ARTEN = ("organisation", "architekt", "regel", "rahmen")
FREIGABE_MERKMALE = (("a", re.compile(r"vollmacht|unternehmensarchitekt\.md|\bX8\b", re.IGNORECASE)),
                     ("b", re.compile(r"unumstoesslich|unumstößlich|\bX[1-7]\b", re.IGNORECASE)))
# Stand, den `einspielen` und `update` unter Vollmacht nicht ändern dürfen. Deckel und Bindungen von E-16 stehen im Code, und ein Vergleich erkennt nicht, ob
# eine Änderung dort eine Grenze verschiebt. Darum fail-closed: JEDE geänderte Datei verweigert, außer reiner Doku (STAND_FREI_*) und STAND_DATEI (je
# oberstem Schlüssel). STAND_UNUMSTOESSLICH und STAND_DECKEL bestimmen nur die Kennung; jede andere gesperrte Datei verweigert mit (a).
STAND_FREI_ORDNER = ("docs/", "decisions/")
STAND_FREI_DATEIEN = ("CHANGELOG.md",)
STAND_DATEI = "model/platforms.yaml"
# S-709 (Entscheidung des Gründers zu A-264 / FR-248 Hinweis 2): oberste Schlüssel in STAND_DATEI, die unter Vollmacht wie die Deckel geschützt sind:
# Fachreview-Regeln, Prüfbefehle, Pflichtprüfungen je Produkt, Subagenten und Plattformangaben. Code `vollmacht_schluessel_geschuetzt`.
STAND_SCHLUESSEL = ("fachreviews", "pruefungen", "produkt_pruefungen", "subagenten", "platforms",
                   "vollmacht_weitreichend")  # S-665 (Entscheidung des Gründers 03.12.): die Liste der weitreichenden Handlungen ändert nur der Gründer
STAND_UNUMSTOESSLICH = "model/policies/unumstoesslich.yaml"  # Ausnahme (b)
STAND_DECKEL = tuple(f"plattformen/{n}.py" for n in ("backlog", "buchung", "controlling", "kern", "launcher", "rahmen", "takt"))  # Ausnahme (e)
# Die geänderten Pfade zweier Stände: ohne Umbenennungen (beide Seiten zählen), NUL-getrennt (kein Pfad wird zitiert).
STAND_DIFF = ("diff", "--name-only", "-z", "--no-renames", "--no-relative", "--ignore-submodules=none")


def auftrag():
    """Die Grundlage `vollmacht` des laufenden Aufrufs ({art, fassung, grund}) oder None."""
    a = kern.architekt_auftrag()
    return a if a and a.get("art") == GRUNDLAGE else None


def ausnahme_verweigern(kennung, **daten):
    """Verweigert `vollmacht_ausnahme:<id>`, wenn die Ausnahme im laufenden Block steht. Nur der Gründer entfernt eine (ein neuer Stand)."""
    if any(e.get("id") == kennung for e in (block_lesen() or {}).get("ausnahmen", [])):
        raise kern.Verweigert(f"vollmacht_ausnahme:{kennung}", bleibt_beim="gruender", **daten)


def _wirksam(zeile):
    return zeile is not None and zeile["bindung"] == handlung_weg.NUR_TERMINAL and zeile["id"] in WIRKSAM


# U17j (k3, Befund low der blinden Prüfung von U17g): Von den internen Namen einer wirksamen Zeile erfasst die Vollmacht nur die, unter denen ein Befehl der
# CLI dort steht (CLI_NAMEN, heute nur `verwerfen.ziel_freigegeben`, S-647). Die Namen, die U17g für die Stab-Sitzung an E16-07 gehängt hat (Story und Feature
# verwerfen), sind für sie auf keiner Zeile wirksam, wie vor U17g, als sie keine Zeile hatten. Eine Positivliste: Ein künftiger interner Name wirkt nie still.
def _zeile_der_vollmacht(handlung, art=""):
    """Die Zeile von E-16, die die Vollmacht für `handlung` liest: wie `handlung_weg.zeile_fuer`, aber None für einen internen Namen einer wirksamen Zeile,
    der nicht in CLI_NAMEN steht."""
    zeile = handlung_weg.zeile_fuer(handlung, art)
    if zeile is not None and zeile["id"] in WIRKSAM and handlung in zeile["intern"] and handlung not in CLI_NAMEN.values():
        return None
    return zeile


def pruefen(fassung=None):
    """Frisch gelesen, ohne Zwischenspeicher: kein Widerruf, Block gültig und aktiv, Fassung unverändert. Liefert die Fassung."""
    if widerrufen_seit() is not None:
        raise kern.Verweigert("nur_gruender_terminal", vollmacht="widerrufen", ersatz=handlung_weg.ERSATZ)
    jetzt = aktive_fassung(block_lesen())
    if fassung is not None and jetzt != fassung:
        raise kern.Verweigert("vollmacht_fassung_abweichend")
    return jetzt


def zeile_pruefen(handlung, art=""):
    """Die Bindung nur Terminal auf dem Weg der Vollmacht: Nur eine wirksame Zeile geht durch, dann gelten die Ausnahmen an der Handlung. U17j: Für
    U17j: Für einen internen Namen außerhalb von CLI_NAMEN ist keine Zeile wirksam (`_zeile_der_vollmacht`)."""
    zeile = _zeile_der_vollmacht(handlung, art)
    if not _wirksam(zeile):
        raise kern.Verweigert("nur_gruender_terminal", handlung=handlung, zeile=zeile["id"] if zeile else "", vollmacht="auf_keiner_zeile_wirksam",
                              ersatz=handlung_weg.ERSATZ, **({"art": art} if art else {}))
    pruefen(auftrag()["fassung"])
    if handlung in AUSNAHME_HANDLUNGEN:
        ausnahme_verweigern(AUSNAHME_HANDLUNGEN[handlung], handlung=handlung)


def aktiv():
    """S-664 (E7-e2): Gilt die Vollmacht jetzt? Dieselben Bedingungen wie `pruefen` (gültiger, aktiver Block, kein Widerruf), nur lesend und ohne Weigerung.
    Eine unlesbare Kette zählt als nicht aktiv (fail-closed). Für die Liste „Beim Architekten“."""
    try:
        aktive_fassung(block_lesen())
        return widerrufen_seit() is None
    except (kern.Verweigert, ValueError, OSError):
        return False


def zeile_wirksam(handlung, art=""):
    """S-664 (E7-e2): Ließe der Weg der Vollmacht `handlung` (bei einer Freigabe-Handlung die Art `art`) an der Zeile von E-16 durch? Dieselbe Regel wie `weg`
    und `handlung_weg.architektenweg_pruefen` unter Vollmacht: eine wirksame Zeile (`_wirksam`); bei einer Freigabe muss eine Zeile mit Art wirksam sein, und die
    Zeile der Art ist wirksam oder hat die Bindung `architektenweg` (E16-03). Prüft weder Block noch Ausnahmen. Liest nur.
    S-669: Eine Handlung aus `VOLLMACHT_AUSSEN` an E16-14 geht genau dann durch, wenn der Schalter des Gründers an ist (`_aussen_wirksam`), wie in `weg`."""
    if handlung in handlung_weg.FREIGABE_HANDLUNGEN:
        zeile = handlung_weg.zeile_fuer(handlung, art)
        return (any(_wirksam(z) for z in handlung_weg.E16 if z["arten"]) and zeile is not None
                and (zeile["bindung"] != handlung_weg.NUR_TERMINAL or _wirksam(zeile)))
    return _wirksam(_zeile_der_vollmacht(CLI_NAMEN.get(handlung, handlung))) or _aussen_wirksam(handlung)


def deckel(groesse, neu):
    """Ausnahme (e) an einer Handlung: Unter der Vollmacht höchstens das Doppelte des Werts des Gründers. Merkt die Änderung für die Nachricht vor.
    Ohne Vollmacht oder ohne die Ausnahme (e) im Block tut sie nichts."""
    if auftrag() is None:
        return
    wert = gruender_wert(groesse)
    try:
        deckel_pruefen(wert, neu)
    except kern.Verweigert:
        ausnahme_verweigern("e", groesse=[str(g) for g in groesse])
        return
    kern.kontext()["meldung"].setdefault("betraege", []).append(
        f"{' '.join(str(g) for g in groesse if g)} auf {neu} (Wert des Gründers {wert}, Obergrenze {DECKEL_FAKTOR * wert})")


def _ausnahme_ids():
    """S-664: die Kennungen der Ausnahmen im laufenden Block, wie `ausnahme_verweigern` sie liest."""
    block = block_lesen()
    ausnahmen = block.get("ausnahmen", []) if isinstance(block, dict) else []
    return {e.get("id") for e in ausnahmen if isinstance(e, dict)} if isinstance(ausnahmen, list) else set()


# S-664 (E7-e2): Ausnahme (c) an einem Antrag. Die Vorgabe der Vollmacht nennt (c) „Go für eine Veröffentlichung (X6)“; ein Antrag, dessen Gegenstand die
# Wirkung veroeffentlichung nennt, ist ein solches Go und bleibt beim Gründer (Annahme, wie (d) über `wirkung`).
FREIGABE_VEROEFFENTLICHUNG = "veroeffentlichung"


def _freigabe_groesse(art, gegenstand):
    """(Größe, neuer Wert) für die Deckelregel (e) eines Antrags der Art budget oder kosten, sonst (None, None)."""
    if art == "budget":
        bezug = "" if gegenstand.get("ebene") == "unternehmen" else gegenstand.get("id") or ""
        return ("plan", gegenstand.get("ebene"), bezug, gegenstand.get("topf")), gegenstand.get("betrag")
    if art == "kosten":  # Ein Kurs (`eur_je_usd`) hat keinen Wert des Gründers und bleibt damit bei ihm (fail-closed).
        return ("kosten", gegenstand.get("posten")), gegenstand.get("jahreswert")
    return None, None


def freigabe_ausnahme(art, texte, gegenstand):
    """S-664 (E7-e2): die Ausnahme, die einen Antrag unter Vollmacht trifft und im laufenden Block steht, sonst None. Eine Regel für das Erteilen
    (`freigabe_pruefen`) und die Liste „Beim Architekten“ (`dashboard.beim_architekten`): (a) und (b) nach den Merkmalen, (c) bei der Wirkung
    veroeffentlichung, (d) bei zahlung oder kundenkontakt, (e) bei Budget und Kosten über dem Doppelten des Werts des Gründers. Liest Block und Kette,
    schreibt nichts; eine unlesbare Kette wirft wie bei `gruender_wert`."""
    ids = _ausnahme_ids()
    inhalt = " ".join([json.dumps(gegenstand, ensure_ascii=False), *[str(t or "") for t in texte]])
    for kennung, muster in FREIGABE_MERKMALE:
        if art in FREIGABE_MERKMAL_ARTEN and kennung in ids and muster.search(inhalt):
            return kennung
    wirkung = str(gegenstand.get("wirkung", ""))
    if wirkung == FREIGABE_VEROEFFENTLICHUNG and "c" in ids:
        return "c"
    if wirkung in AUSNAHME_WIRKUNGEN and "d" in ids:
        return "d"
    groesse, neu = _freigabe_groesse(art, gegenstand)
    if groesse is not None and "e" in ids:
        try:
            deckel_pruefen(gruender_wert(groesse), neu)
        except kern.Verweigert:
            return "e"
    return None


def freigabe_pruefen(art, texte, gegenstand, db=None):
    """Ausnahmen beim Erteilen einer Freigabe unter Vollmacht nach `freigabe_ausnahme`; innerhalb des Deckels merkt (e) die Änderung für die Nachricht vor
    (`deckel`). S-667: danach, vor der Wirkung, der Beleg der zweiten Stimme (`zweite_stimme_vorab`, in der offenen Verbindung `db` des Aufrufers), denn die
    Wirkung der Art rahmen liegt in einer Datei. Ohne Vollmacht tut sie nichts."""
    if auftrag() is None:
        return
    merken(art=art)  # S-665: die Art für die Klasse (`art:rahmen`, `art:regel`)
    kennung = freigabe_ausnahme(art, texte, gegenstand)
    groesse, neu = _freigabe_groesse(art, gegenstand)
    if kennung == "e":
        ausnahme_verweigern("e", groesse=[str(g) for g in groesse])
    if kennung:
        ausnahme_verweigern(kennung, art=art)
    if groesse is not None:
        deckel(groesse, neu)
    zweite_stimme_vorab(db=db)


def aussen_ausnahme(art, wirkung):
    """S-664 (E7-e2): die Ausnahme (c) oder (d), die einen Außenschritt unter Vollmacht trifft und im laufenden Block steht, sonst None. Dieselbe Regel wie
    `aussen_pruefen`, nur lesend."""
    ids = _ausnahme_ids()
    if art == "go" and "c" in ids:
        return "c"
    if wirkung in AUSNAHME_WIRKUNGEN and "d" in ids:
        return "d"
    return None


def aussen_pruefen(art, wirkung):
    """Ausnahmen (c) und (d) an einem Außenschritt (`aussen_ausnahme`). Ohne Vollmacht tut sie nichts."""
    if auftrag() is None:
        return
    kennung = aussen_ausnahme(art, wirkung)
    if kennung == "c":
        ausnahme_verweigern("c", handlung="aussen.beginnen.go")
    if kennung == "d":
        ausnahme_verweigern("d", wirkung=wirkung)


# S-669 (E7-g, Entscheidung des Gründers 03.12.: jetzt bauen, ausgeschaltet): Außenschritte jeder Art außer go unter der Vollmacht. Die Handlungen der Zeile
# E16-14, die die Vorgabe nennt (beginnen, abschließen, ablehnen, wie `aussen.ARCHITEKT_VERBEN`); widerrufen und ablegen bleiben beim Gründer. Sie wirken nur
# bei eingeschaltetem Schalter (Tabelle `vollmacht_aussen_schalter`): Es gilt die letzte Zeile, ohne Zeile, mit einem anderen Stand als genau `an` oder bei
# einer unlesbaren Tabelle ist er aus. Setzen kann ihn nur der Gründer im eigenen Terminal (`_aussen_schalten`, zuerst `handlung_weg.nur_gruender_terminal`),
# nie eine Konfiguration, ein Modellwert, ein Werkzeug, ein Dauerauftrag oder die Vollmacht selbst. `WIRKSAM` und die Spalte `vollmacht` von E16-14 bleiben.
AUSSEN_ZEILE = "E16-14"
VOLLMACHT_AUSSEN = ("aussen.beginnen", "aussen.abschliessen", "aussen.ablehnen")
AUSSEN_AN, AUSSEN_AUS = "an", "aus"
AUSSEN_ERSATZ = "Den Schalter setzt nur der Gründer im eigenen Terminal: ./firma vollmacht aussen-einschalten --grund \"…\" --mensch gruender."


def _aussen_stand(db):
    zeile = db.execute("SELECT stand FROM vollmacht_aussen_schalter ORDER BY rowid DESC LIMIT 1").fetchone()
    return AUSSEN_AUS if zeile is None else zeile["stand"]


def aussen_an(db=None):
    """S-669: Ist der Schalter für Außenschritte unter der Vollmacht an? Nur, wenn die letzte Zeile genau `an` sagt. Mit `db` in der offenen Verbindung des
    Aufrufers, sonst in einer eigenen zum Lesen. Jeder Fehler beim Lesen zählt als aus (fail-closed für eine Befugnis). Liest nur."""
    try:
        if db is None:
            with kern.lesen() as offen:
                return _aussen_stand(offen) == AUSSEN_AN
        return _aussen_stand(db) == AUSSEN_AN
    except Exception:
        return False


def _aussen_wirksam(handlung, db=None):
    """S-669: Ließe der Weg der Vollmacht `handlung` an E16-14 durch? Nur eine Handlung aus `VOLLMACHT_AUSSEN`, deren Zeile E16-14 ist, und nur bei
    eingeschaltetem Schalter. Ein go-Schritt heißt am Weg `aussen.beginnen.go` (Zeile E16-12) und bleibt bei Ausnahme (c)."""
    zeile = handlung_weg.zeile_fuer(handlung)
    return handlung in VOLLMACHT_AUSSEN and zeile is not None and zeile["id"] == AUSSEN_ZEILE and aussen_an(db)


def aussen_art_frei(verb, db=None):
    """S-669: Entfällt für `verb` die Prüfung der Art in `aussen._mandat_pruefen`? Nur unter der Vollmacht, nur für ein Verb aus `VOLLMACHT_AUSSEN` und nur bei
    eingeschaltetem Schalter. Die Art go bleibt dort trotzdem verweigert."""
    return auftrag() is not None and verb in VOLLMACHT_AUSSEN and aussen_an(db)


def aussen_schalter_pruefen(verb, db=None):
    """S-669: zweite Prüfung in der Transaktion der Handlung (`aussen._architekt_weg`). Unter der Vollmacht verweigert ein Außenschritt `nur_gruender_terminal` (mit
    `vollmacht: auf_keiner_zeile_wirksam`), wenn der Schalter aus ist, auch wenn er nach dem Weg ausgeschaltet wurde. Ohne Vollmacht tut sie nichts."""
    if auftrag() is None:
        return
    if verb not in VOLLMACHT_AUSSEN or not aussen_an(db):
        raise kern.Verweigert("nur_gruender_terminal", handlung=verb, zeile=AUSSEN_ZEILE, vollmacht="auf_keiner_zeile_wirksam", ersatz=handlung_weg.ERSATZ)


def _aussen_schalten(mensch, grund, stand):
    """S-669: eine Entscheidung des Gründers über den Schalter. Erst der Weg (`nur_gruender_terminal`: nie Architekt, Dauerauftrag, Vollmacht, Stab-Sitzung, Lauf
    oder Agent), dann der Mensch, dann der Grund. Der Grund (Wortlaut der Bestätigung) und der Zeitpunkt stehen in der Tabelle, die Kette trägt sha256."""
    import planung  # spät, wie in `p2._schalten`
    art = "vollmacht.aussen_einschalten" if stand == AUSSEN_AN else "vollmacht.aussen_ausschalten"
    handlung_weg.nur_gruender_terminal(mensch, art)
    akteur = kern.mensch_pruefen(mensch)
    kern.pflicht(grund=grund)
    if len(grund) > planung.GO_TEXT_MAX:
        raise kern.Verweigert("text_zu_lang:grund", hoechstens=planung.GO_TEXT_MAX)
    with kern.transaktion() as db:
        kennung = kern.neue_id(db, "VAS")
        db.execute("INSERT INTO vollmacht_aussen_schalter (id, stand, grund, mensch, ts) VALUES (?, ?, ?, ?, ?)", (kennung, stand, grund, mensch, kern.jetzt_iso()))
        kern.nachweis(art, {"id": kennung, "stand": stand, "grund_sha256": hashlib.sha256(grund.encode("utf-8")).hexdigest()}, akteur=akteur, db=db)
    return {"id": kennung, "stand": stand}


@kern.antwortet
def aussen_einschalten_mensch(mensch, grund=""):
    """`./firma vollmacht aussen-einschalten --grund … --mensch gruender` (S-669): nur der Gründer im eigenen Terminal. Danach gehen unter der Vollmacht
    Außenschritte jeder Art außer go (beginnen, abschließen, ablehnen), mit den Ausnahmen (a) bis (e) und dem übrigen Mandat.
    Checked by: tests/test_vollmacht_aussen.py."""
    return _aussen_schalten(mensch, grund, AUSSEN_AN)


@kern.antwortet
def aussen_ausschalten_mensch(mensch, grund=""):
    """`./firma vollmacht aussen-ausschalten --grund … --mensch gruender` (S-669), derselbe Weg. Danach verweigert der Weg der Vollmacht diese Außenschritte wieder."""
    return _aussen_schalten(mensch, grund, AUSSEN_AUS)


# S-667 (E7-f3, Entscheidung des Gründers 03.12.: jetzt bauen, ausgeschaltet): die zweite Stimme bei weitreichenden Handlungen unter der Vollmacht.
# Pflicht nur bei eingeschaltetem Schalter (Tabelle `vollmacht_beleg_schalter`): Es gilt die letzte Zeile, ohne Zeile, mit einem anderen Stand als genau `an`
# oder bei einer unlesbaren Tabelle ist er aus. Setzen und zurücksetzen kann ihn nur der Gründer im eigenen Terminal (`_beleg_schalten`, zuerst
# `handlung_weg.nur_gruender_terminal`), auch das Ausschalten, nie eine Konfiguration, ein Modellwert, ein Werkzeug, ein Dauerauftrag oder die Vollmacht.
# Gegenstand des Belegs (Entscheidung E1 des Gründers 03.12.): die Kennung aus dem Aufruf bei `ziel abnehmen`, `verwerfen` und Freigaben (Z-n, A-n, gesetzt
# von der CLI über `weg`), der aufgelöste volle Commit bei einspielen und update (`zweite_stimme_vorab`), bei Budget Größe und neuer Wert mit Währung
# (`budget_gegenstand`, etwa „kosten fix 150 EUR“). Verwendet wird ein Beleg in derselben Transaktion wie der erste Nachweis der Handlung (`vor_nachweis`,
# Tabelle `vollmacht_belege` mit der Kennung als Schlüssel): Scheitert die Handlung, auch an einer Ausnahme, bleibt er unverbraucht.
BELEG_AN, BELEG_AUS = "an", "aus"
PRUEFVERMERK = "pruefvermerk"  # die Art des Nachweises aus S-666 (`nachweis.pruefvermerk_buchen`)
URTEIL_EINVERSTANDEN = "einverstanden"
BELEG_MAX = 64
STAND_HANDLUNGEN = ("einspielen", "update")
BELEG_ERSATZ = ("Der Stab bucht den Prüfvermerk: ./firma pruefvermerk buchen --handlung <Handlung> --gegenstand <Kennung> --urteil einverstanden "
                "--grund \"…\"; dann mit --beleg PV-n. Sonst der Gründer im eigenen Terminal.")
# S-667 Nachbesserung (Befund 3): Die Weigerungen `zweite_stimme_fehlt` und `zweite_stimme_fremd` nennen zusätzlich den Befehl des Stabs mit genau dem
# Gegenstand, an den der Beleg bindet (`vermerk_befehl`). Bei Budget ist das „<Größe> <neuer Wert> <Währung>“ mit der Währung der Größe (Wochenbudget USD).
VERMERK_BEFEHL = "./firma pruefvermerk buchen --handlung {handlung} --gegenstand {gegenstand} --urteil einverstanden --grund \"…\""


def vermerk_befehl(handlung, gegenstand):
    """S-667 Nachbesserung (Befund 3): der Befehl, mit dem der Stab den passenden Prüfvermerk bucht, mit Handlung und Gegenstand in Shell-Quoting. Liest nichts."""
    return VERMERK_BEFEHL.format(handlung=shlex.quote(_einheitlich(handlung)[:64]), gegenstand=shlex.quote(_einheitlich(gegenstand)[:120]))


def _beleg_stand(db):
    zeile = db.execute("SELECT stand FROM vollmacht_beleg_schalter ORDER BY rowid DESC LIMIT 1").fetchone()
    return BELEG_AUS if zeile is None else zeile["stand"]


def beleg_an(db=None):
    """S-667: Verlangt der Weg der Vollmacht bei weitreichenden Handlungen einen Beleg? Nur, wenn die letzte Zeile des Schalters genau `an` sagt. Mit `db` in der
    offenen Verbindung des Aufrufers, sonst in einer eigenen zum Lesen. Jeder Fehler beim Lesen zählt als aus, wie bei den übrigen Schaltern. Liest nur."""
    try:
        if db is None:
            with kern.lesen() as offen:
                return _beleg_stand(offen) == BELEG_AN
        return _beleg_stand(db) == BELEG_AN
    except Exception:
        return False


def _beleg_schalten(mensch, grund, stand):
    """S-667: eine Entscheidung des Gründers über den Schalter der zweiten Stimme. Erst der Weg (`nur_gruender_terminal`: nie Architekt, Dauerauftrag, Vollmacht,
    Stab-Sitzung, Lauf oder Agent), dann der Mensch, dann der Grund. Der Grund (Wortlaut) und der Zeitpunkt stehen in der Tabelle, die Kette trägt sha256."""
    import planung  # spät, wie in `_aussen_schalten`
    art = "vollmacht.beleg_einschalten" if stand == BELEG_AN else "vollmacht.beleg_ausschalten"
    handlung_weg.nur_gruender_terminal(mensch, art)
    akteur = kern.mensch_pruefen(mensch)
    kern.pflicht(grund=grund)
    if len(grund) > planung.GO_TEXT_MAX:
        raise kern.Verweigert("text_zu_lang:grund", hoechstens=planung.GO_TEXT_MAX)
    with kern.transaktion() as db:
        kennung = kern.neue_id(db, "VBS")
        db.execute("INSERT INTO vollmacht_beleg_schalter (id, stand, grund, mensch, ts) VALUES (?, ?, ?, ?, ?)", (kennung, stand, grund, mensch, kern.jetzt_iso()))
        kern.nachweis(art, {"id": kennung, "stand": stand, "grund_sha256": hashlib.sha256(grund.encode("utf-8")).hexdigest()}, akteur=akteur, db=db)
    return {"id": kennung, "stand": stand}


@kern.antwortet
def beleg_einschalten_mensch(mensch, grund=""):
    """`./firma vollmacht beleg-einschalten --grund … --mensch gruender` (S-667): nur der Gründer im eigenen Terminal. Danach verlangt der Weg der Vollmacht bei
    jeder weitreichenden Handlung `--beleg PV-n`, nach den Ausnahmen (a) bis (e). Checked by: tests/test_vollmacht_beleg.py (S667Schalter)."""
    return _beleg_schalten(mensch, grund, BELEG_AN)


@kern.antwortet
def beleg_ausschalten_mensch(mensch, grund=""):
    """`./firma vollmacht beleg-ausschalten --grund … --mensch gruender` (S-667), derselbe Weg. Danach verlangt der Weg der Vollmacht keinen Beleg mehr."""
    return _beleg_schalten(mensch, grund, BELEG_AUS)


def budget_gegenstand(eintrag):
    """S-667: der Gegenstand eines Budgetwerts (ein Eintrag aus `budget_merken`): die Größe ohne leere Teile, der neue Wert wie in der Nachricht und die Währung,
    etwa „kosten fix 150 EUR“ oder „wochenbudget O 50 USD“. Liest nichts."""
    neu = eintrag.get("neu")
    wert = zahl_text(neu) if _betrag(neu) else str(neu)
    return " ".join([*(str(g) for g in eintrag.get("groesse") or [] if g), wert, str(eintrag.get("waehrung") or "")]).strip()


def budget_beleg_gegenstand(budget):
    """S-667 Nachbesserung (Befund 1): der Gegenstand, an den der Beleg einer Handlung mit Budgetwerten (`budget`: die Einträge aus `budget_merken`) bindet.
    Es zählen dieselben Werte wie für die Klasse (`klasse`: Größe zählt und Wert über dem zuletzt gültigen), in der Reihenfolge der Handlung, je
    `budget_gegenstand`, getrennt mit „; “. So deckt ein Beleg jeden Wert, der die Handlung weitreichend macht, nicht einen anderen. Macht keiner sie
    weitreichend, der erste Wert wie vorher. Leer ohne Budgetwert. Liest nichts."""
    budget = list(budget or [])
    hoeher = [b for b in budget if _budget_zaehlt(b.get("groesse")) and _budget_hoeher(b)]
    return "; ".join(budget_gegenstand(b) for b in (hoeher or budget[:1]))


def _einheitlich(text):
    return " ".join(str(text if text is not None else "").split())


def _vermerk(kennung, eintraege=None):
    """S-667: (Eintrag, Ursache) zu einer Kennung, gesucht über `daten.id` der Kette. Ein DECIDED-Eintrag der Art `pruefvermerk` des Stabs mit Urteil
    einverstanden ist gültig (Ursache leer); sonst (None, unbekannt, andere_art, nicht_vom_stab oder einwand). Liest nur."""
    eintraege = kern.nachweise_lesen() if eintraege is None else eintraege
    treffer = [e for e in eintraege if e.get("ergebnis") == "DECIDED" and isinstance(e.get("daten"), dict) and e["daten"].get("id") == kennung]
    vermerk = next((e for e in treffer if e.get("art") == PRUEFVERMERK), None)
    if vermerk is None:
        return None, "andere_art" if treffer else "unbekannt"
    if vermerk.get("agent") != kern.STAB_AGENT or vermerk.get("art_akteur") != "agent":
        return None, "nicht_vom_stab"
    if vermerk["daten"].get("urteil") != URTEIL_EINVERSTANDEN:
        return None, "einwand"
    return vermerk, ""


def beleg_pruefen(db, handlung, gegenstand, kennung):
    """S-667 (E7-f3): der Beleg der zweiten Stimme zu `handlung` und `gegenstand`, in der Verbindung `db`. Reihenfolge der Weigerungen:
    `zweite_stimme_fehlt` (kein Beleg), `zweite_stimme_ungueltig` (unbekannte Kennung, Nachweis einer anderen Art, nicht vom Stab, Urteil einwand),
    `zweite_stimme_fremd` (Handlung oder Gegenstand des Vermerks passen nicht), `zweite_stimme_verbraucht` (schon für eine Handlung verwendet). Leerraum
    zählt beim Vergleich nicht. Liefert die Kennung. Schreibt nichts."""
    if not isinstance(kennung, str) or not kennung.strip():
        raise kern.Verweigert("zweite_stimme_fehlt", handlung=handlung, gegenstand=_einheitlich(gegenstand)[:120], ersatz=BELEG_ERSATZ,
                              vermerk_befehl=vermerk_befehl(handlung, gegenstand))
    kennung = kennung.strip()
    if len(kennung) > BELEG_MAX:
        raise kern.Verweigert("zweite_stimme_ungueltig", ursache="form")
    vermerk, ursache = _vermerk(kennung)
    if vermerk is None:
        raise kern.Verweigert("zweite_stimme_ungueltig", beleg=kennung, ursache=ursache)
    daten = vermerk["daten"]
    if _einheitlich(daten.get("handlung")) != _einheitlich(handlung) or _einheitlich(daten.get("gegenstand")) != _einheitlich(gegenstand):
        raise kern.Verweigert("zweite_stimme_fremd", beleg=kennung, handlung=handlung, gegenstand=_einheitlich(gegenstand)[:120],
                              vermerk={"handlung": _einheitlich(daten.get("handlung"))[:64], "gegenstand": _einheitlich(daten.get("gegenstand"))[:120]},
                              vermerk_befehl=vermerk_befehl(handlung, gegenstand))
    if db.execute("SELECT 1 FROM vollmacht_belege WHERE beleg = ?", (kennung,)).fetchone() is not None:
        raise kern.Verweigert("zweite_stimme_verbraucht", beleg=kennung)
    return kennung


def _beleg_verbrauchen(db, kennung, handlung, gegenstand, vorgang):
    """S-667: vermerkt die Verwendung in der offenen Transaktion der Handlung. Die Eindeutigkeit der Kennung entscheidet, auch bei zwei Aufrufen zugleich."""
    try:
        db.execute("INSERT INTO vollmacht_belege (beleg, handlung, gegenstand, vorgang, ts) VALUES (?, ?, ?, ?, ?)",
                   (kennung, handlung, _einheitlich(gegenstand), vorgang, kern.jetzt_iso()))
    except sqlite3.IntegrityError:
        raise kern.Verweigert("zweite_stimme_verbraucht", beleg=kennung) from None


def _beleg_noetig(handlung, meldung, db=None):
    """S-667: Ist die Handlung jetzt weitreichend (dieselbe Regel wie `klasse` in `vor_nachweis`, ohne gültige Liste weitreichend) und der Schalter an?"""
    merkmale = {**(meldung.get("merkmale") or {}), "budget": list(meldung.get("budget") or [])}
    try:
        liste = weitreichend()
    except kern.Verweigert:
        liste = None
    return klasse(handlung, merkmale, liste) == KLASSE_WEITREICHEND and beleg_an(db)


def zweite_stimme_vorab(gegenstand="", db=None):
    """S-667: Prüfung des Belegs vor einer Wirkung außerhalb der Datenbank: einspielen und update (nach `einspielen_pruefen`, `gegenstand` ist der volle
    Commit), Freigaben (nach `freigabe_ausnahme`, Gegenstand aus dem Aufruf). Merkt den Gegenstand für `vor_nachweis` vor. Verbraucht nichts. Ohne Vollmacht,
    bei ausgeschaltetem Schalter oder für eine Handlung, die jetzt Routine ist, tut sie nichts."""
    meldung = _meldung()
    if meldung is None:
        return
    handlung = kern.kontext().get("architekt_weg") or ""
    if not _beleg_noetig(handlung, meldung, db):
        return
    if gegenstand:
        meldung["gegenstand"] = str(gegenstand)
    if db is not None:
        beleg_pruefen(db, handlung, meldung.get("gegenstand", ""), meldung.get(BELEG_FELD, ""))
        return
    with kern.lesen() as offen:
        beleg_pruefen(offen, handlung, meldung.get("gegenstand", ""), meldung.get(BELEG_FELD, ""))


SCHLUESSEL_ZEILE = re.compile(r"([A-Za-z0-9_]+):(?:[ \t].*)?")
ALIAS = re.compile(r"(?:^|[\s\[{,:])\*[A-Za-z0-9_]|<<:", re.MULTILINE)
BLOCKSKALAR_KOPF = re.compile(r"[|>][-+]?([1-9])?[-+]?(?:[ \t]+#.*)?[ \t]*")


def _einzug(zeile):
    return len(zeile) - len(zeile.lstrip(" "))


def _offen_ohne_einzug(text):
    """S-709 (Nachbesserung, Befund 2): True, wenn eine nicht leere Zeile ohne Einzug innerhalb eines offenen Skalars in Anführungszeichen oder einer offenen
    Flow-Klammer steht. PyYAML prüft dort den Einzug der Folgezeilen nicht, ein offenes `'` in einem freien Schlüssel schluckte sonst einen geschützten
    Block, den der Textvergleich je Block unverändert sieht. Ein Anführungszeichen öffnet nur am Anfang eines Knotens (Zeilenanfang, nach `: `, `- `, nach
    Tag oder Anker) bzw. in Flow an einem Tokenanfang (nach `[`, `{`, `,`, `?`, `:` und nach einem geschlossenen Skalar in Anführungszeichen, wie im Scanner
    von PyYAML, S-709 Nachbesserung 2); in einem einfachen Skalar ist es Text. Inhalt von Blockskalaren (`|`, `>`) wird übersprungen, ihr Einzug wie in
    PyYAML bestimmt. Endet der Text offen, gilt das auch als True (fail-closed)."""
    zitat, tiefe = "", 0  # offenes Anführungszeichen, Tiefe der Flow-Klammern
    block, block_einzug = None, None  # Elternspalte und Inhaltseinzug eines offenen Blockskalars
    for zeile in text.splitlines():
        if block is not None:
            if not zeile.strip():
                continue
            einzug = _einzug(zeile)
            if block_einzug is None and einzug > block:
                block_einzug = einzug
            if block_einzug is not None and einzug >= block_einzug:
                continue
            block, block_einzug = None, None
        if (zitat or tiefe) and zeile.strip() and not zeile[0].isspace():
            return True
        i, n = 0, len(zeile)
        anfang = not zitat  # steht ein neuer Knoten an?
        knoten = None  # Spalte des letzten Knotens im Blockkontext (Schlüssel oder `-`)
        while i < n:
            z = zeile[i]
            if zitat == "'":
                if z == "'":
                    if i + 1 < n and zeile[i + 1] == "'":
                        i += 2
                        continue
                    zitat, anfang = "", tiefe > 0  # in Flow beginnt danach ein neues Token
                i += 1
                continue
            if zitat == '"':
                if z == "\\":
                    i += 2
                    continue
                if z == '"':
                    zitat, anfang = "", tiefe > 0
                i += 1
                continue
            if z in " \t":
                i += 1
                continue
            if z == "#" and (i == 0 or zeile[i - 1] in " \t"):
                break
            if tiefe:
                # S-709 (Nachbesserung 2, Befund 2): Flow wie der Scanner von PyYAML. `anfang` heißt hier Tokenanfang, sonst steht ein einfacher Skalar
                # offen. Am Tokenanfang sind `:` und `?` in Flow immer Wert- und Schlüsselanzeiger (auch ohne Leerzeichen danach, etwa `"a" :'x`,
                # `[a, :'x`, `[a, ?'x`), ein einfacher Skalar endet an `,?[]{}` und an `:` vor Leerzeichen oder `,[]{}` (etwa `{a:['x`).
                if not anfang:
                    if z in ",?[]{}" or (z == ":" and (i + 1 == n or zeile[i + 1] in " \t,[]{}")):
                        anfang = True
                        continue  # dasselbe Zeichen als Tokenanfang
                    i += 1
                    continue
                if z in "'\"":
                    zitat = z
                elif z in "[{":
                    tiefe += 1
                elif z in "]}":
                    tiefe -= 1
                    anfang = tiefe > 0  # zurück im Blockkontext wie bisher: kein neuer Knoten
                elif z in "!&*":
                    while i < n and zeile[i] not in " \t,[]{}":
                        i += 1
                    continue
                elif z not in ",?:" and not (z == "-" and (i + 1 == n or zeile[i + 1] in " \t")):
                    anfang = False  # ein einfacher Skalar beginnt
                i += 1
                continue
            if anfang:  # Blockkontext (tiefe 0)
                if z in "'\"":
                    zitat, anfang, knoten = z, False, i
                    i += 1
                    continue
                if z in "[{":
                    tiefe, i = tiefe + 1, i + 1
                    continue
                if z in "-?" and (i + 1 == n or zeile[i + 1] in " \t"):
                    knoten = i
                    i += 1
                    continue
                if z in "!&":
                    while i < n and zeile[i] not in " \t":
                        i += 1
                    continue
                if z in "|>" and BLOCKSKALAR_KOPF.fullmatch(zeile[i:]):
                    eltern = _einzug(zeile) if knoten is None else knoten
                    stufe = BLOCKSKALAR_KOPF.fullmatch(zeile[i:]).group(1)
                    block, block_einzug = eltern, (eltern + int(stufe) if stufe else None)
                    break
                anfang = False
                knoten = i
            if z == ":" and (i + 1 == n or zeile[i + 1] in " \t"):  # Blockkontext: Wertanzeiger nur vor Leerzeichen
                anfang = True
            i += 1
    return bool(zitat or tiefe)


def oberste_bloecke(text):
    """Ohne PyYAML (die Plattform braucht nur die Standardbibliothek): {oberster Schlüssel: Text seines Blocks} ohne Leerzeilen und ohne Kommentarzeilen ohne
    Einzug. None bei jeder Form, die sich so nicht sicher trennen lässt: kein Text, eine andere Zeile ohne Einzug, ein doppelter Schlüssel, eine Zeile ohne
    Einzug in einem offenen Skalar in Anführungszeichen oder einer offenen Flow-Klammer (`_offen_ohne_einzug`, S-709 Befund 2)."""
    if not isinstance(text, str) or _offen_ohne_einzug(text):
        return None
    bloecke, offen = {}, None
    for zeile in text.splitlines():
        if not zeile.strip() or zeile.startswith("#"):
            continue
        if zeile.startswith((" ", "- ")):
            if offen is None:
                return None
            bloecke[offen].append(zeile.rstrip())
            continue
        treffer = SCHLUESSEL_ZEILE.fullmatch(zeile.rstrip())
        if not treffer or treffer.group(1) in bloecke:
            return None
        offen = treffer.group(1)
        bloecke[offen] = [zeile.rstrip()]
    return {k: "\n".join(v) for k, v in bloecke.items()} or None


def stand_pfade(antwort):
    """Aus der Antwort von `git` mit STAND_DIFF die geänderten Pfade, bei einem Fehler None."""
    return [p for p in antwort.stdout.split("\0") if p] if antwort.returncode == 0 else None


def einspielen_pruefen(alt, neu, geaendert):
    """`alt` und `neu`: Funktionen Pfad -> Inhalt (Text oder None) des laufenden und des neuen Stands. `geaendert`: die Pfade, in denen sie sich
    unterscheiden, oder None, wenn sie sich nicht bestimmen lassen (`vollmacht_ausnahme:a`). Jede geänderte Datei außer reiner Doku (`STAND_FREI_*`)
    verweigert: `unumstoesslich.yaml` (b), eine Datei mit Budgetdeckel (`STAND_DECKEL`, e), jede andere (a). In `model/platforms.yaml` zählt der Text je
    oberstem Schlüssel (`oberste_bloecke`): `vollmacht_architekt` (a), Schlüssel mit „deckel“ oder „budget“ (e), danach `STAND_SCHLUESSEL`
    (`vollmacht_schluessel_geschuetzt`, S-709), die übrigen sind frei; Ändern, Entfernen und neu Hinzufügen zählen gleich. Eine Form, die sich
    nicht trennen lässt, oder ein Alias in einem geschützten Block verweigert (fail-closed). Ohne Vollmacht tut sie nichts.
    Checked by: tests/test_vollmacht_weg.py (Einspielstand, GeschuetzteSchluessel)."""
    if auftrag() is None:
        return
    einspielen_sperre(alt, neu, geaendert)


def einspielen_sperre(alt, neu, geaendert):
    """S-719 (E7-h): die Prüfung von `einspielen_pruefen` ohne die Frage nach dem Auftrag, mit denselben Argumenten. Verweigert mit demselben
    `kern.Verweigert` (Code, `datei`, `schluessel`) wie das Einspielen unter Vollmacht, sonst None. Liest nur. Das Feld `sperre_einspielen` ruft genau diese
    Funktion (`einspielsperre.sperre`), so hat es keine eigene Regel und keine eigene Reihenfolge. Checked by: tests/test_einspielsperre.py."""
    if geaendert is None:
        raise kern.Verweigert("vollmacht_ausnahme:a", stand="aenderungen_unbestimmbar", bleibt_beim="gruender")
    gesperrt = {}
    for datei in sorted(geaendert):
        if datei == STAND_DATEI or datei in STAND_FREI_DATEIEN or datei.startswith(STAND_FREI_ORDNER):
            continue
        gesperrt.setdefault("b" if datei == STAND_UNUMSTOESSLICH else "e" if datei in STAND_DECKEL else "a", datei)
    for kennung in ("b", "e", "a"):  # die genaueste Kennung zuerst
        if kennung in gesperrt:
            raise kern.Verweigert(f"vollmacht_ausnahme:{kennung}", datei=gesperrt[kennung], bleibt_beim="gruender")
    if STAND_DATEI not in geaendert:
        return
    pfad = STAND_DATEI
    a, b = (oberste_bloecke(inhalt(pfad)) for inhalt in (alt, neu))
    if a is None or b is None:
        raise kern.Verweigert("vollmacht_ausnahme:a", datei=pfad, bleibt_beim="gruender")
    # Reihenfolge: (a), dann (e), dann die STAND_SCHLUESSEL (S-709); die Kennungen (a) und (e) bleiben, wie sie waren.
    geschuetzt = [(SCHLUESSEL, "vollmacht_ausnahme:a"),
                  *((s, "vollmacht_ausnahme:e") for s in sorted(s for s in set(a) | set(b) if "deckel" in s or "budget" in s)),
                  *((s, "vollmacht_schluessel_geschuetzt") for s in STAND_SCHLUESSEL)]
    for schluessel, code in geschuetzt:
        if a.get(schluessel) != b.get(schluessel) or ALIAS.search(b.get(schluessel, "")):
            raise kern.Verweigert(code, datei=pfad, schluessel=schluessel, bleibt_beim="gruender")


def vor_nachweis(db, k, art, daten):
    """Gerufen von `kern.nachweis` unmittelbar vor dem ersten DECIDED-Eintrag einer Handlung unter Vollmacht, in derselben Transaktion wie die Änderung:
    prüft die Vollmacht noch einmal und schreibt die eine Nachricht an den Gründer. Scheitert eines, rollt die Transaktion alles zurück.
    S-667: Ist die Handlung weitreichend und der Schalter an, prüft sie vorher den Beleg der zweiten Stimme (`beleg_pruefen`) und vermerkt seine Verwendung
    (`_beleg_verbrauchen`). Liefert dann {BELEG_NACHWEIS: Kennung} für den Nachweis der Handlung, sonst None."""
    meldung = k["meldung"]
    if meldung.get("laeuft"):
        return None  # die Einträge, die beim Senden der Nachricht selbst entstehen
    if meldung.get("nachricht") and db.execute("SELECT 1 FROM nachrichten WHERE id = ? AND vorgang = ?",
                                               (meldung["nachricht"], meldung["vorgang"])).fetchone():
        return None  # schon gemeldet und nicht zurückgerollt
    meldung["laeuft"] = True
    beleg = ""
    try:
        fassung = pruefen(k["auftrag"]["fassung"])
        daten = daten or {}
        namen = [f"{n} {daten[n]}" for n in ("id", "einheit", "ebene", "topf", "posten", "art") if isinstance(daten.get(n), str) and daten[n]]
        gegenstand = re.sub(r"[<>{}]", " ", " ".join([art, *namen]))
        betraege = meldung.get("betraege")
        meldung["vorgang"] = f"vollmacht:{k['architekt_weg']}:{kern.aufruf_kennung()}"
        # S-665: die Klasse im Moment der Handlung, aus der Liste und den vorgemerkten Merkmalen; ohne gültige Liste weitreichend
        merkmale = {**(meldung.get("merkmale") or {}), "budget": list(meldung.get("budget") or [])}
        try:
            liste, klasse_grund = weitreichend(), ""
        except kern.Verweigert as fehler:
            liste, klasse_grund = None, fehler.grund
        klasse_wert = klasse(k["architekt_weg"], merkmale, liste)
        budget = budget_anzeige(merkmale["budget"], klasse_wert)
        if klasse_wert == KLASSE_WEITREICHEND and beleg_an(db):  # S-667: nach allen Ausnahmen, vor der Nachricht
            gegenstand_beleg = meldung.get("gegenstand") or budget_beleg_gegenstand(merkmale["budget"]) or str(
                (daten.get("neu") if k["architekt_weg"] in STAND_HANDLUNGEN else daten.get("id")) or "")
            beleg = beleg_pruefen(db, k["architekt_weg"], gegenstand_beleg, meldung.get(BELEG_FELD, ""))
            _beleg_verbrauchen(db, beleg, k["architekt_weg"], gegenstand_beleg, meldung["vorgang"])
        meldung["nachricht"] = entscheidung_melden(db, fassung, meldung["vorgang"], {
            "handlung": k["architekt_weg"], "gegenstand": gegenstand,
            "ziel": re.sub(r"[<>{}]", " ", str(daten.get("id") or daten.get("einheit") or gegenstand)),
            "wozu": k["auftrag"]["grund"],
            "danach": ("Erhöhung: " + "; ".join(betraege)) if betraege else "Die Handlung ist ausgeführt, niemand wartet auf dich.",
            "ruecknahme": meldung.get("ruecknahme", ""),  # S-668: die Rücknahme des Aufrufs, geprüft in `weg`; fehlt sie, verweigert die Nachricht
            "klasse": klasse_wert,
            **({"wert_alt": budget["alt"], "wert_neu": budget["neu"], "waehrung": budget["waehrung"]} if budget else {}),
            **({BELEG_FELD: beleg} if beleg else {})}, klasse_grund=klasse_grund)
    finally:
        meldung["laeuft"] = False
    return {BELEG_NACHWEIS: beleg} if beleg else None


def dauerauftraege_unter_vollmacht(eintraege=None):
    """Kennungen der Daueraufträge, die laut Nachweiskette unter Vollmacht erteilt wurden."""
    eintraege = kern.nachweise_lesen() if eintraege is None else eintraege
    return [e["daten"]["id"] for e in eintraege
            if e.get("art") == "dauerauftrag.erteilen" and e.get("ergebnis") == "DECIDED" and (e.get("auftrag") or {}).get("art") == GRUNDLAGE]


def verben():
    """Die Verben der CLI (`./firma <Verb> …`), aus dem Parser gelesen. Liest nur."""
    import cli  # spät: cli importiert dieses Modul
    return frozenset(name for aktion in cli._parser()._actions if isinstance(aktion, argparse._SubParsersAction) for name in aktion.choices)


def _datei_vorhanden(wert):
    """Ist `wert` der Pfad einer vorhandenen Datei, relativ zum Ordner der Firma und innerhalb davon? Ein absoluter Pfad zählt nicht: Pfade dieses Rechners
    nimmt `sicherung.bereinigen` ohnehin aus jedem Text, der in die Laufzeit geht."""
    pfad = Path(wert)
    if pfad.is_absolute() or ".." in pfad.parts:
        return False
    basis = kern.home().resolve()
    try:
        ziel = (basis / pfad).resolve()
        return ziel.is_relative_to(basis) and ziel.is_file()
    except (OSError, RuntimeError, ValueError):
        return False


def ruecknahme_pruefen(text):
    """S-668 (E7-f4): Die Rücknahme einer Handlung unter Vollmacht hat eine von vier Formen (`RUECKNAHME_FORMEN`): wörtlich „nicht rücknehmbar“, ein Text,
    der mit „./firma “ beginnt und dessen Verb die Plattform kennt (`verben`), ein Text, der mit „git “ beginnt (und danach etwas nennt), oder der Pfad einer
    vorhandenen Datei (`_datei_vorhanden`). Liefert den bereinigten, einzeiligen Text, so wie er in der Nachricht steht. Verweigert
    `pflichtfeld_leer:ruecknahme` (fehlt, kein Text oder leer) und `ruecknahme_ungueltig` (keine der Formen). Liest nur; E7-i1 nutzt dieselbe Prüfung.
    Checked by: tests/test_vollmacht_zeilen.py (S668Ruecknahme)."""
    kern.pflicht(ruecknahme=text)
    wert = " ".join(sicherung.bereinigen(text).split())
    if wert == RUECKNAHME_NICHT:
        gueltig = True
    elif wert.startswith(RUECKNAHME_FIRMA):
        teile = wert[len(RUECKNAHME_FIRMA):].split()
        gueltig = bool(teile) and teile[0] in verben()
    elif wert.startswith(RUECKNAHME_GIT):
        gueltig = bool(wert[len(RUECKNAHME_GIT):].strip())
    else:
        gueltig = bool(wert) and _datei_vorhanden(wert)
    if not gueltig:
        raise kern.Verweigert("ruecknahme_ungueltig", formen=list(RUECKNAHME_FORMEN))
    return wert


def zweite_stimme_merken(meldung, beleg="", gegenstand=""):
    """S-667: legt Beleg (`--beleg`) und Gegenstand aus dem Aufruf in den Merker `meldung`, den `weg` geliefert hat. Gerufen von der CLI nach einem
    erfolgreichen Weg unter `--vollmacht`, bevor der Kontext gilt. Bewusst kein Parameter von `weg` oder `dauerauftrag.als_architekt`
    (`test_vollmacht.Weg.test_kein_parameter_schaltet_frei`): Beides verschärft nur, denn geprüft wird erst nach den Ausnahmen und nur bei eingeschaltetem
    Schalter (`zweite_stimme_vorab`, `vor_nachweis`). Ohne Merker tut sie nichts. Liefert den Merker."""
    if not isinstance(meldung, dict):
        return meldung
    if isinstance(beleg, str) and beleg.strip():
        meldung[BELEG_FELD] = beleg.strip()
    if isinstance(gegenstand, str) and gegenstand.strip():
        meldung["gegenstand"] = gegenstand.strip()
    return meldung


def weg(handlung, grund, ruecknahme=""):
    """Der Weg `--als architekt --vollmacht` für eine Handlung der CLI: Liefert die Grundlage und den Merker für die Nachricht, wenn die Zeile wirksam ist,
    sonst die Weigerung. Reihenfolge: `pflichtfeld_leer:grund`, nach einem Widerruf `nur_gruender_terminal` (mit `vollmacht: widerrufen`), `vollmacht_inaktiv`
    oder `vollmacht_ungueltig`, an einer nicht wirksamen Handlung mit eigener Ausnahme `vollmacht_ausnahme:<id>`, `nur_gruender_terminal` (mit
    `vollmacht: auf_keiner_zeile_wirksam`), `pflichtfeld_platzhalter:wozu`, S-668: `pflichtfeld_leer:ruecknahme`, `ruecknahme_ungueltig`,
    `pflichtfeld_platzhalter:ruecknahme`. Die geprüfte Rücknahme steht im Merker und wörtlich in der Nachricht. Bei einer Freigabe steht die
    Art noch nicht fest: Die Zeile ihrer Art prüft `zeile_pruefen`. Liest Block und Kette bei jedem Aufruf neu. Checked by: tests/test_vollmacht_weg.py,
    tests/test_vollmacht_zeilen.py (S668Ruecknahme). S-667: Beleg und Gegenstand legt die CLI danach in den Merker (`zweite_stimme_merken`); geprüft
    wird der Beleg erst nach den Ausnahmen und nur bei eingeschaltetem Schalter (`zweite_stimme_vorab`, `vor_nachweis`)."""
    kern.pflicht(grund=grund)
    fassung = pruefen()
    if handlung in handlung_weg.FREIGABE_HANDLUNGEN:
        zeilen = [z for z in handlung_weg.E16 if z["arten"]]
    else:
        zeilen = [handlung_weg.zeile_fuer(CLI_NAMEN.get(handlung, handlung))]
    if not any(_wirksam(z) for z in zeilen) and not _aussen_wirksam(handlung):  # S-669: E16-14 nur mit dem Schalter des Gründers
        if handlung in AUSNAHME_HANDLUNGEN:  # sie bleibt beim Gründer, und die Weigerung nennt die Ausnahme
            ausnahme_verweigern(AUSNAHME_HANDLUNGEN[handlung], handlung=handlung)
        raise kern.Verweigert("nur_gruender_terminal", handlung=handlung, vollmacht="auf_keiner_zeile_wirksam", ersatz=handlung_weg.ERSATZ)
    grund = " ".join(sicherung.bereinigen(grund).split())
    if PLATZHALTER.search(grund) or not any(z.isalnum() for z in grund):
        raise kern.Verweigert("pflichtfeld_platzhalter:wozu")
    ruecknahme = ruecknahme_pruefen(ruecknahme)
    if PLATZHALTER.search(ruecknahme):  # wie in `nachricht_text`, aber vor der Handlung
        raise kern.Verweigert("pflichtfeld_platzhalter:ruecknahme")
    meldung = {"ruecknahme": ruecknahme}
    return {"auftrag": {"art": GRUNDLAGE, "fassung": fassung, "grund": grund}, "meldung": meldung}
