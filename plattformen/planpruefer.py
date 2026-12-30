"""S-436 (SV-12, H-11 Teil, Q-Begriff-Planpruefer; Z-38 A-k7): Struktur des Planprüfers als Daten (`planpruefer.json`).

Die Daten nennen den Begriff, die Felder von Eingabepaket, Ergebnis und Befund und die Kalibrierung mit Stub-Prüfer. Fail-closed: Ist die Struktur ungültig,
wird sie als Ganzes verweigert, und damit auch jede Prüfung gegen sie. Eingabepaket und Ergebnis tragen genau die Felder der Daten, keines mehr und keines
weniger.

S-437 (SV-15): Die feste Liste der Teile des Planinhalts steht im Modell (`model/planinhalt.json`). Sie ist fail-closed gegen `PLANINHALT_TEILE` geprüft: Keine
Änderung der Datei allein entfernt einen Teil oder erlaubt einen weiteren leeren. Den Inhalt baut `planung.planinhalt`. Nicht hier: Checkliste, Bestanden-Regel
und Auslöser; dieses Modul ruft kein Modell auf.
"""
import copy
import hashlib
import json
import re
from pathlib import Path

import kern
import planlinter

DATEI = Path(__file__).resolve().parent / "planpruefer.json"
VERSION = 1
BEGRIFF = "Planprüfer"
ABSCHNITTE = {"begriff": frozenset({"name", "definition", "quelle"}), "eingabe": frozenset({"felder", "quelle"}),
              "ergebnis": frozenset({"felder", "urteile", "quelle"}), "befund": frozenset({"felder", "quelle"}),
              "kalibrierung": frozenset({"pruefer", "laeufe", "zaehlfeld", "quelle"})}
# Diese Felder und Typen darf keine Änderung der Daten entfernen oder umdeuten; weitere Felder dürfen die Daten ergänzen.
PFLICHTFELDER = {"eingabe": {"planung": "text", "plan_hash": "sha256", "planinhalt": "objekt"},
                 "ergebnis": {"planung": "text", "plan_hash": "sha256", "urteil": "urteil", "befunde": "liste"},
                 "befund": {"regel": "text", "kennung": "text", "text": "text", "zitat": "zitat"}}
TYPEN = ("text", "sha256", "objekt", "liste", "urteil", "zitat")
BINDUNG = ("planung", "plan_hash")
# S-1677: die Beilage aus Modell und Datenbank neben dem Planinhalt. Ein Feld des Pakets, das es geben darf, nicht muss: `planung.eingabepaket` legt sie immer
# bei; ein Paket ohne sie (Kalibrierung mit Stub-Prüfer) bleibt gültig. Sie geht über das Paket in `eingabe_sha256` ein.
BEILAGE = "beilage"
PRUEFER = "stub"  # H-11 Teil: Kalibriert wird nur mit Stub-Prüfer.
LAEUFE_MIN = 2
ZAEHLFELD = {"liste": "befunde", "feld": "kennung"}  # M-13: gezählt wird am Ergebnisfeld, nie am Freitext.
SHA256 = re.compile(r"[0-9a-f]{64}")
PLANINHALT_DATEI = Path(__file__).resolve().parents[1] / "model" / "planinhalt.json"
# S-437: Teil -> darf leer sein. Vorhanden sein muss jeder; leer sein dürfen nur die Zurückstellungsliste und die go-Schritte.
PLANINHALT_TEILE = {"features": False, "stories": False, "kriterien": False, "traegt": False, "pflichttestlisten": False, "zurueckstellungsliste": True,
                    "budget": False, "geplante_knoten": False, "go_schritte": True, "messbefehle": False, "auswertungsskript": False}


def planinhalt_teile(daten=None):
    """Die feste Liste aus dem Modell als {Teil: leer_zulaessig}. Fehlt die Datei, ist sie unlesbar oder weicht sie von `PLANINHALT_TEILE` ab, wird
    verweigert (`planinhalt_liste_ungueltig`)."""
    try:
        daten = json.loads(PLANINHALT_DATEI.read_text(encoding="utf-8")) if daten is None else daten
        teile = [(t["name"], t["leer_zulaessig"]) for t in daten["teile"]]
        gueltig = daten["version"] == VERSION and len(teile) == len(PLANINHALT_TEILE) and all(
            type(leer) is bool and PLANINHALT_TEILE.get(name) is leer for name, leer in teile) and len(dict(teile)) == len(teile)
    except (OSError, ValueError, KeyError, TypeError):
        gueltig = False
    if not gueltig:
        raise kern.Verweigert("planinhalt_liste_ungueltig")
    return dict(teile)


def laden():
    return json.loads(DATEI.read_text(encoding="utf-8"))


def _text(wert):
    return isinstance(wert, str) and bool(wert.strip())


def strukturfehler(daten):
    """Alle Fehler der Struktur als Liste von Texten `<stelle>: <fehler>`. Leer heißt gültig."""
    if not isinstance(daten, dict) or set(daten) != {"version", *ABSCHNITTE}:
        return ["struktur: abschnitte_ungueltig"]
    fehler = [] if type(daten["version"]) is int and daten["version"] == VERSION else ["version: unbekannt"]
    for name, schluessel in ABSCHNITTE.items():
        abschnitt = daten[name]
        if not isinstance(abschnitt, dict) or set(abschnitt) != schluessel:
            fehler.append(f"{name}: schluessel_ungueltig")
        elif not _text(abschnitt["quelle"]):
            fehler.append(f"{name}: quelle_fehlt")
    if fehler:
        return fehler
    if daten["begriff"]["name"] != BEGRIFF:
        fehler.append("begriff: name_unbekannt")
    if not _text(daten["begriff"]["definition"]):
        fehler.append("begriff: definition_fehlt")
    for name, pflicht in PFLICHTFELDER.items():
        felder = daten[name]["felder"]
        if not isinstance(felder, dict):
            fehler.append(f"{name}: felder_ungueltig")
            continue
        fehler += [f"{name}: pflichtfeld_fehlt:{feld}" for feld, typ in pflicht.items() if felder.get(feld) != typ]
        fehler += [f"{name}: typ_unbekannt:{feld}" for feld, typ in felder.items() if typ not in TYPEN]
        if name != "ergebnis":
            fehler += [f"{name}: urteil_nur_im_ergebnis:{feld}" for feld, typ in felder.items() if typ == "urteil"]
    urteile = daten["ergebnis"]["urteile"]
    if not (isinstance(urteile, list) and all(_text(u) for u in urteile) and len(set(urteile)) == len(urteile) >= 2):
        fehler.append("ergebnis: urteile_ungueltig")
    kalibrierung = daten["kalibrierung"]
    if kalibrierung["pruefer"] != PRUEFER:
        fehler.append("kalibrierung: pruefer_unzulaessig")
    if type(kalibrierung["laeufe"]) is not int or kalibrierung["laeufe"] < LAEUFE_MIN:
        fehler.append("kalibrierung: laeufe_ungueltig")
    if kalibrierung["zaehlfeld"] != ZAEHLFELD:
        fehler.append("kalibrierung: zaehlfeld_ungueltig")
    return fehler


def pruefen(daten=None):
    """Die gültige Struktur; sonst verweigert mit `planpruefer_struktur_ungueltig`."""
    daten = laden() if daten is None else daten
    fehler = strukturfehler(daten)
    if fehler:
        raise kern.Verweigert("planpruefer_struktur_ungueltig", fehler=fehler)
    return daten


def _passt(wert, typ, urteile):
    if typ == "text":
        return _text(wert)
    if typ == "zitat":  # S-522: leer nur ohne Sperrwirkung; am Befund mit Regel-ID prüft H-5 den Inhalt
        return isinstance(wert, str)
    if typ == "sha256":
        return isinstance(wert, str) and SHA256.fullmatch(wert) is not None
    if typ == "objekt":
        return isinstance(wert, dict) and bool(wert)
    if typ == "liste":
        return isinstance(wert, list)
    return isinstance(wert, str) and wert in urteile


def _feldfehler(wert, felder, urteile=()):
    if not isinstance(wert, dict):
        return ["kein_objekt"]
    fehler = [f"feld_fehlt:{f}" for f in sorted(set(felder) - set(wert))]
    fehler += [f"feld_unbekannt:{f}" for f in sorted(map(str, set(wert) - set(felder)))]
    return fehler + [f"typ:{f}" for f, typ in felder.items() if f in wert and not _passt(wert[f], typ, urteile)]


def eingabe_pruefen(paket, daten=None):
    """Das Eingabepaket (SV-12), wenn es genau die Felder der Struktur trägt, dazu höchstens die `BEILAGE` (S-1677) als nicht leeres Objekt; sonst verweigert
    mit `planpruefer_eingabe_ungueltig`."""
    daten = pruefen(daten)
    felder = daten["eingabe"]["felder"]
    if isinstance(paket, dict) and BEILAGE in paket:
        felder = {**felder, BEILAGE: "objekt"}
    fehler = _feldfehler(paket, felder)
    if fehler:
        raise kern.Verweigert("planpruefer_eingabe_ungueltig", fehler=fehler)
    return paket


def ergebnis_pruefen(ergebnis, paket, daten=None, *, h5):
    """Das Ergebnis zu genau diesem Eingabepaket; sonst verweigert mit `planpruefer_ergebnis_ungueltig`. S-522: `h5` ist Pflicht und kommt aus
    `planlinter.aktiv(db, planung)`, denn der Schalter gilt je Planung. Mit `h5` trägt ein Befund `schwere` und `zitat`, und die Regel H-5 gilt
    (`planlinter_verstoss`); die Befunde kommen dann samt `schwere` hier an. Ohne darf `zitat` fehlen (Bestand, Tor aus)."""
    h5 = h5 and planlinter.schalter() == "an"
    daten = pruefen(daten)
    eingabe_pruefen(paket, daten)
    fehler = _feldfehler(ergebnis, daten["ergebnis"]["felder"], daten["ergebnis"]["urteile"])
    if not fehler:
        fehler = [f"fremdes_paket:{f}" for f in BINDUNG if ergebnis[f] != paket[f]]
        for nummer, befund in enumerate(ergebnis["befunde"]):
            fehler += [f"befund {nummer}: {f}" for f in _feldfehler(_ohne_schwere(befund, daten) if h5 else befund, _befundfelder(befund, daten, h5))]
    if fehler:
        raise kern.Verweigert("planpruefer_ergebnis_ungueltig", fehler=fehler)
    if h5:
        planlinter.befunde_tor(ergebnis["befunde"], paket)
    return ergebnis


def _befundfelder(befund, daten, h5):
    felder = daten["befund"]["felder"]
    return felder if h5 or (isinstance(befund, dict) and "zitat" in befund) else {f: t for f, t in felder.items() if f != "zitat"}


def _ohne_schwere(befund, daten):
    """Der Befund ohne `schwere`, solange die Daten das Feld nicht selbst führen; ihren Wert prüft H-5."""
    if not isinstance(befund, dict) or "schwere" in daten["befund"]["felder"]:
        return befund
    return {feld: wert for feld, wert in befund.items() if feld != "schwere"}


def kalibrieren(pruefer, art, paket, mangel, daten=None, *, h5):
    """H-11 Teil: Der Stub-Prüfer bekommt das Paket mit dem eingebauten Mangel so oft, wie die Struktur es nennt. Erkannt ist ein Lauf nur, wenn ein Befund
    die Kennung des Mangels im Zählfeld trägt (M-13). Bestanden heißt in jedem Lauf erkannt. Ein ungültiges Ergebnis wird verweigert, nicht gezählt."""
    daten = pruefen(daten)
    if art != daten["kalibrierung"]["pruefer"]:
        raise kern.Verweigert("planpruefer_art_unzulaessig", art=art)
    if not _text(mangel):
        raise kern.Verweigert("planpruefer_mangel_fehlt")
    eingabe_pruefen(paket, daten)
    zaehlfeld = daten["kalibrierung"]["zaehlfeld"]
    laeufe, erkannt = daten["kalibrierung"]["laeufe"], 0
    for _ in range(laeufe):
        # Jeder Lauf bekommt eine eigene Kopie: Der Prüfer ändert weder das Paket noch die Eingabe des nächsten Laufs.
        ergebnis = ergebnis_pruefen(pruefer(copy.deepcopy(paket)), paket, daten, h5=h5)
        erkannt += any(befund[zaehlfeld["feld"]] == mangel for befund in ergebnis[zaehlfeld["liste"]])
    return {"laeufe": laeufe, "erkannt": erkannt, "bestanden": erkannt == laeufe}


# --- Checkliste und Eingabepaket-Hash (S-483; Z-38 A-k7, G-16, Z36-k7) ------

CHECKLISTE_DATEI = Path(__file__).resolve().parent / "planpruefer_checkliste.json"
CHECKLISTE_IDS = tuple(f"PF-{n}" for n in range(1, 17))  # S-1675: die 16 Fragen an einen Plan; frühere Regel-IDs stehen nur noch in alten Berichten
BUENDELFRAGE = "PF-16"  # S-1675: ein Befund dazu ist ein Bündelvorschlag (`planpruefung._buendel_hinweis`)
NICHT_PRUEFBAR = "nicht_pruefbar"  # S-1675 (Z3): wahlfreies Feld eines Befunds im Bericht; true zählt nie als bestanden
URTEIL_OHNE_REGEL = "urteil"  # G-16: Einwand ohne Regel-ID; er sperrt nicht
SCHWEREN = ("hoch", "mittel")  # belegt ist nur hoch; mittel ist Annahme für „sperrt nicht“ (Festlegung 6)


def checkliste(daten=None):
    """G-16: der feste Auftragstext und die Regeln des Planprüfers. Fehlt die Datei, eine Regel oder der Auftragstext, kommt eine unbekannte Regel dazu oder ist
    eine Schwere unbekannt, wird verweigert (`planpruefer_checkliste_ungueltig`). Eine leere Schwere heißt: nicht festgelegt."""
    try:
        daten = json.loads(CHECKLISTE_DATEI.read_text(encoding="utf-8")) if daten is None else daten
        regeln = daten["regeln"]
        gueltig = (type(daten["version"]) is int and daten["version"] == VERSION and _text(daten["auftrag"]) and tuple(r["id"] for r in regeln) == CHECKLISTE_IDS
                   and all({"id", "text", "schwere"} <= set(r) <= {"id", "text", "schwere", "vorschlag"} and r.get("vorschlag", True) is True
                           and _text(r["text"]) and r["schwere"] in ("", *SCHWEREN) for r in regeln))
    except (OSError, ValueError, KeyError, TypeError):
        gueltig = False
    if not gueltig:
        raise kern.Verweigert("planpruefer_checkliste_ungueltig")
    return daten


def eingabe_sha256(paket, daten=None):
    """Z36-k7: sha256 über Auftragstext samt Checkliste und das Eingabepaket. Anderer Text geht nicht ein."""
    liste = checkliste(daten)
    roh = json.dumps({"auftrag": liste["auftrag"], "regeln": liste["regeln"], "paket": eingabe_pruefen(paket)}, ensure_ascii=False, sort_keys=True,
                     separators=(",", ":"))
    return hashlib.sha256(roh.encode("utf-8")).hexdigest()


# --- Probelauf (S-1676, V1): Ergebnis und Fingerabdruck, ohne Datenbank -----

PROBE_FEHLER = 5         # eingebaute Fehler im Fehlerplan
PROBE_LAEUFE_FEHLER = 2  # Läufe auf dem Fehlerplan; der saubere Plan hat einen
PROBE_GEFUNDEN_MIN = 4   # je Lauf
PROBE_FALSCHE_MAX = 1    # falsche Sperren am sauberen Plan


def probe_auswerten(fehler, berichte_fehler, bericht_sauber):
    """Die Plattform rechnet aus den drei Rohberichten und der Liste der Fehler. Gefunden: ein Befund trägt die Kennung im Feld `kennung`. Falsche Sperre:
    ein Befund am sauberen Plan mit Schwere hoch und Regel-ID."""
    gefunden = [len(set(fehler) & {b["kennung"] for b in bericht["befunde"]}) for bericht in berichte_fehler]
    falsche = sum(b["schwere"] == "hoch" and b["regel"] != URTEIL_OHNE_REGEL for b in bericht_sauber["befunde"])
    bestanden = len(gefunden) == PROBE_LAEUFE_FEHLER and min(gefunden) >= PROBE_GEFUNDEN_MIN and falsche <= PROBE_FALSCHE_MAX
    return {"gefunden": gefunden, "falsche_sperren": falsche, "bestanden": bestanden}


def _sha(wert):
    return hashlib.sha256(json.dumps(wert, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()


def fingerabdruck(vorlage, modell):
    """Checkliste, Prüfauftrag (Auftragstext der Checkliste und `vorlage` des Weckauftrags) und Modell, je für sich, damit eine Weigerung nennen kann, was sich
    geändert hat."""
    liste = checkliste()
    return {"checkliste": _sha([liste["version"], liste["regeln"]]), "pruefauftrag": _sha([liste["auftrag"], vorlage]), "modell": modell}


# --- Schwere und Bestanden-Regel (S-484; G-23) ------------------------------

def _im_paket(zitat, paket):
    """S-1739 (c): Steht das Zitat an einer Stelle zusammenhängend im Paket, an Wortgrenzen und mit Zwischenraum jeder Länge? Eine Stelle ist ein einzelner Text
    oder ein Ausschnitt des Pakets, wie `planpruefung_lesen` es als JSON zeigt; zwei Felder trennt dort immer ihre Schreibweise."""
    gesucht = " ".join(zitat.split())
    if not gesucht:
        return True
    texte, offen = [json.dumps(paket, ensure_ascii=False)], [paket]
    while offen:
        wert = offen.pop()
        if isinstance(wert, str):
            texte.append(wert)
        elif isinstance(wert, (dict, list, tuple)):
            offen.extend(wert.values() if isinstance(wert, dict) else wert)
    muster = re.compile(rf"(?<!\w){re.escape(gesucht)}(?!\w)")
    return any(muster.search(" ".join(text.split())) for text in texte)


def bericht_pruefen(ergebnis, paket, *, h5):
    """Der Bericht des Planprüfers zu diesem Paket: ein Ergebnis wie in `ergebnis_pruefen`, dazu je Befund das Pflichtfeld `schwere`. Fehlt sie, wird verweigert
    (`schwere_fehlt`), ebenso eine unbekannte Schwere oder Regel-ID und eine andere Schwere als die der Checkliste. Liefert das Urteil, das die Plattform rechnet;
    nennt der Bericht ein anderes, wird er verweigert (`urteil_abweichend`).
    S-522: Der einzige Weg des Prüfberichts. `h5` wie in `ergebnis_pruefen`; mit `h5` gelten H-5 samt Zitat und diese Prüfung zusammen.
    S-1739 (c): Auch ohne H-5, also bei ausgeschaltetem Tor, steht ein genanntes Zitat zusammenhängend im Paket (`_im_paket`); leer darf es dort bleiben."""
    festgelegt = {r["id"]: r["schwere"] for r in checkliste()["regeln"]}
    befunde = ergebnis.get("befunde") if isinstance(ergebnis, dict) else None
    if isinstance(befunde, list) and all(isinstance(b, dict) for b in befunde):
        falsch = [f"befund {n}: typ:{NICHT_PRUEFBAR}" for n, b in enumerate(befunde) if type(b.get(NICHT_PRUEFBAR, False)) is not bool]
        if falsch:
            raise kern.Verweigert("planpruefer_ergebnis_ungueltig", fehler=falsch)
        ohne = {NICHT_PRUEFBAR} if h5 else {NICHT_PRUEFBAR, "schwere"}  # beide prüft diese Funktion selbst
        ergebnis_pruefen({**ergebnis, "befunde": [{k: w for k, w in b.items() if k not in ohne} for b in befunde]}, paket, h5=h5)
    else:
        ergebnis_pruefen(ergebnis, paket, h5=h5)
    if h5 and planlinter.schalter() == "an":
        checkliste_abgleichen()  # S-522: erst nach dem Ergebnis, damit dessen Weigerungen bleiben, wie sie sind
    for nummer, befund in enumerate(befunde):
        regel, schwere = befund["regel"], befund.get("schwere", "")
        if not schwere:
            raise kern.Verweigert("schwere_fehlt", befund=nummer)
        if schwere not in SCHWEREN:
            raise kern.Verweigert("schwere_unbekannt", befund=nummer)
        if regel != URTEIL_OHNE_REGEL and regel not in festgelegt:
            raise kern.Verweigert("regel_id_unbekannt", befund=nummer, regel=regel)
        if festgelegt.get(regel) not in (None, "", schwere):
            raise kern.Verweigert("schwere_abweichend", befund=nummer, regel=regel, schwere=festgelegt[regel])
        if befund.get(NICHT_PRUEFBAR) and regel == URTEIL_OHNE_REGEL:
            raise kern.Verweigert("nicht_pruefbar_ohne_frage", befund=nummer)
        if not _im_paket(befund.get("zitat", ""), paket):
            raise kern.Verweigert("planpruefer_ergebnis_ungueltig", fehler=[f"befund {nummer}: zitat_nicht_im_paket"])
    urteil = urteil_rechnen(befunde)
    if ergebnis["urteil"] != urteil:
        raise kern.Verweigert("urteil_abweichend", gerechnet=urteil)
    return urteil


def checkliste_abgleichen(daten=None, liste=None):
    """S-522 (Nacharbeit „Zwei Checklisten … sind zu einer zu führen“): Die Checkliste des Plan-Linters (`daten`, sonst `planlinter.laden()`) führt, die des
    Planprüfers (`liste`, sonst `planpruefer_checkliste.json`) darf ihr nicht widersprechen. Fail-closed, verweigert `planlinter_ungueltig` mit
    `checkliste: abweichend_von_planpruefer`, wenn eine Regel-ID des Plan-Linters dort fehlt, ihre Schwere dort gesetzt ist und abweicht oder keine Schwere aus
    `SCHWEREN` ist. Werte trägt diese Prüfung keine ein; Aufrufer: `bericht_pruefen` und `planpruefung.bedingungen_pruefen`, nur mit H-5."""
    zeilen = planlinter.checkliste_pruefen(daten)
    festgelegt = {r["id"]: r["schwere"] for r in checkliste(liste)["regeln"]}
    abweichend = sorted(regel for regel, z in zeilen.items()
                        if regel not in festgelegt or festgelegt[regel] not in ("", z["schwere"]) or z["schwere"] not in SCHWEREN)
    if abweichend:
        raise kern.Verweigert("planlinter_ungueltig", fehler=["checkliste: abweichend_von_planpruefer"], regeln=abweichend)
    return zeilen


def urteil_rechnen(befunde):
    """G-23: bestanden genau dann, wenn kein Befund Schwere hoch und eine Regel-ID hat. Ein Einwand ohne Regel-ID (`urteil`) sperrt nicht.
    S-1675 (Z3): Ein Befund „nicht prüfbar“ zählt nie als bestanden, gleich welche Schwere die Frage hat."""
    sperrt = any(b.get(NICHT_PRUEFBAR) or b["schwere"] == "hoch" and b["regel"] != URTEIL_OHNE_REGEL for b in befunde)
    return "nicht_bestanden" if sperrt else "bestanden"
