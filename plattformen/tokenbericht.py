"""0.15.0, Baustein d (Spec D6): Token und Kosten je UTC-Tag. Lesend, ohne Modell, ohne Nachweis.

Firma: aus `buchungen` (eine Zeile je Lauf und Modell, geschrieben vom Launcher). Die Summe der USD je Tag ist die Summe der Buchungen dieses Tags, nichts
anderes. Der Name ist nicht `token`: Ein Modul dieses Namens verdeckte das gleichnamige Modul der Standardbibliothek (`sys.path` beginnt mit plattformen/).

Architekt (Spec D6, Variante B): Die Hauptsitzung des Architekten läuft außerhalb von `./firma` und ist nicht gebucht. Er liefert je Tag eine Datei
`laufzeit/eingang/architekt-token/<Tag>.json` (Skript `operator/skills/coase-architect/scripts/token_bericht.py`). Regeln (erzwingt `architekt_lieferung`):
- Die Firma prüft nur die Form (LIEFER_FELDER, Typen, Tag gleich Dateiname, keine Verknüpfung, höchstens LIEFER_MAX_BYTES, direkt im Ordner) und kann die
  Zahlen nicht nachrechnen. Angezeigt wird darum „geliefert, nicht geprüft“; fehlt die Datei oder ist sie ungültig, „nicht geliefert“, nie 0.
- Nur lokal: `./firma token`, `./firma lage`, das Tagesblatt. Nie in `stand()` und nie im Bericht an die Grundstruktur, bis Gruender das freigibt.
- Fehlt die Lieferung FEHLT_TAGE Tage in Folge, bekommt der Architekt einmal je Lücke eine Nachricht (`tagesblatt.architekt_token_melden`). Akteur: Architekt.
"""
import hashlib
import json
import re
from datetime import timedelta

import kern

TAGE_STANDARD = 7
TAGE_MAX = 90  # Regel (erzwingt `tage_pruefen`): mehr liest `./firma token` nicht, die Ausgabe bliebe sonst unlesbar
FELDER = ("input_tokens", "output_tokens", "cache_read", "cache_creation")


def tage_pruefen(tage):
    """Verweigert `tage_ungueltig` außerhalb von 1 bis TAGE_MAX."""
    if isinstance(tage, bool) or not isinstance(tage, int) or not 1 <= tage <= TAGE_MAX:
        raise kern.Verweigert("tage_ungueltig", erlaubt=f"1 bis {TAGE_MAX}")
    return tage


def tage_liste(tage, bis=None):
    """Die letzten `tage` UTC-Tage bis einschließlich `bis` (Standard heute), älteste zuerst, als ISO-Datum."""
    ende = bis or kern.jetzt().date()
    return [(ende - timedelta(days=abstand)).isoformat() for abstand in range(tage - 1, -1, -1)]


def je_tag(db, tage):
    """{Tag: {laeufe, input_tokens, output_tokens, cache_read, cache_creation, usd, modelle: {Modell: {...}}}} für jeden der Tage, auch ohne Buchung (dann 0:
    in der Firma ist ohne Buchung wirklich nichts gelaufen, anders als bei der Lieferung des Architekten)."""
    aus = {tag: {"laeufe": 0, **dict.fromkeys(FELDER, 0), "usd": 0.0, "modelle": {}} for tag in tage}
    if not tage:
        return aus
    zeilen = db.execute(
        "SELECT substr(ts, 1, 10) AS tag, modell, COUNT(DISTINCT run) AS laeufe, SUM(input_tokens) AS input_tokens, SUM(output_tokens) AS output_tokens, "
        "SUM(cache_read) AS cache_read, SUM(cache_creation) AS cache_creation, SUM(kosten_usd) AS usd FROM buchungen WHERE ts >= ? AND ts < ? "
        "GROUP BY tag, modell ORDER BY tag, modell", (tage[0], (kern.zeit_lesen(tage[-1]) + timedelta(days=1)).date().isoformat())).fetchall()
    for z in zeilen:
        if z["tag"] not in aus:
            continue
        tag = aus[z["tag"]]
        tag["modelle"][z["modell"]] = {"laeufe": z["laeufe"], **{f: z[f] or 0 for f in FELDER}, "usd": round(z["usd"] or 0.0, 4)}
        for f in FELDER:
            tag[f] += z[f] or 0
        tag["usd"] = round(tag["usd"] + (z["usd"] or 0.0), 4)
    for z in db.execute("SELECT substr(ts, 1, 10) AS tag, COUNT(DISTINCT run) AS n FROM buchungen WHERE ts >= ? GROUP BY tag", (tage[0],)):
        if z["tag"] in aus:
            aus[z["tag"]]["laeufe"] = z["n"]  # je Tag zählt ein Lauf mit mehreren Modellen einmal
    return aus


LIEFER_ORDNER = ("eingang", "architekt-token")  # unter laufzeit/
LIEFER_MAX_BYTES = 65536
LIEFER_FELDER = {"tag": str, "quelle": str, "sitzungen": int, "input": int, "output": int, "cache_read": int, "cache_creation": int,
                 "usd_aequivalent": (int, float, type(None)), "erzeugt_von": str, "erzeugt": str}
GELIEFERT = "geliefert, nicht geprüft"
NICHT_GELIEFERT = "nicht geliefert"
FEHLT_TAGE = 2
TAG_FORM = re.compile(r"\d{4}-\d{2}-\d{2}")


def liefer_ordner():
    return kern.laufzeit().joinpath(*LIEFER_ORDNER)


def architekt_lieferung(tag):
    """{status: geliefert, werte, sha256} oder {status: nicht_geliefert, grund}. grund: fehlt, verknuepfung, zu_gross, ungueltig. Liest nur."""
    if not isinstance(tag, str) or not TAG_FORM.fullmatch(tag):
        return {"status": "nicht_geliefert", "grund": "ungueltig"}
    ordner = liefer_ordner()
    pfad = ordner / f"{tag}.json"
    try:
        if any(p.is_symlink() for p in (kern.laufzeit() / LIEFER_ORDNER[0], ordner, pfad)):
            return {"status": "nicht_geliefert", "grund": "verknuepfung"}
        if not pfad.is_file():
            return {"status": "nicht_geliefert", "grund": "fehlt"}
        if pfad.resolve().parent != ordner.resolve():
            return {"status": "nicht_geliefert", "grund": "verknuepfung"}
        if pfad.stat().st_size > LIEFER_MAX_BYTES:
            return {"status": "nicht_geliefert", "grund": "zu_gross"}
        roh = pfad.read_bytes()
        daten = json.loads(roh.decode("utf-8"))
    except (OSError, ValueError):
        return {"status": "nicht_geliefert", "grund": "ungueltig"}
    if not isinstance(daten, dict) or set(daten) != set(LIEFER_FELDER) or daten.get("tag") != tag:
        return {"status": "nicht_geliefert", "grund": "ungueltig"}
    for feld, typ in LIEFER_FELDER.items():
        wert = daten[feld]
        if isinstance(wert, bool) or not isinstance(wert, typ) or (isinstance(wert, (int, float)) and wert < 0) or (isinstance(wert, str) and len(wert) > 200):
            return {"status": "nicht_geliefert", "grund": "ungueltig"}
    return {"status": "geliefert", "werte": daten, "sha256": hashlib.sha256(roh).hexdigest()}


def architekt_text(tag, lieferung=None):
    """Eine Zeile für den Tag: „geliefert, nicht geprüft“ mit den Zahlen oder „nicht geliefert“ mit Grund. Nie eine 0 an Stelle einer fehlenden Lieferung."""
    lieferung = lieferung or architekt_lieferung(tag)
    if lieferung["status"] != "geliefert":
        return f"{NICHT_GELIEFERT} ({lieferung['grund']})"
    w = lieferung["werte"]
    usd = "USD unbekannt" if w["usd_aequivalent"] is None else f"{w['usd_aequivalent']:.2f} USD Listenpreis"
    return (f"{GELIEFERT}: {w['sitzungen']} Sitzungen, Input {_zahl(w['input'])}, Output {_zahl(w['output'])}, Cache lesen {_zahl(w['cache_read'])}, "
            f"Cache schreiben {_zahl(w['cache_creation'])}, {usd}")


def fehlende_folge(bis, ab=None):
    """Tage ohne gültige Lieferung in Folge bis einschließlich `bis` (ISO), rückwärts, höchstens 31, nicht vor `ab` (ISO). Liefert die Liste, älteste zuerst."""
    tage = []
    tag = kern.zeit_lesen(bis).date()
    for _ in range(31):
        if ab and tag.isoformat() < ab:
            break
        if architekt_lieferung(tag.isoformat())["status"] == "geliefert":
            break
        tage.insert(0, tag.isoformat())
        tag -= timedelta(days=1)
    return tage


def _zahl(wert):
    return f"{wert:,}".replace(",", ".")


def tabelle(daten):
    """Markdown-Tabelle je Tag (Firma) und je Modell über alle Tage."""
    kopf = "| Tag | Läufe | Input | Output | Cache lesen | Cache schreiben | USD |\n|---|---|---|---|---|---|---|\n"
    text = "".join(f"| {tag} | {d['laeufe']} | {_zahl(d['input_tokens'])} | {_zahl(d['output_tokens'])} | {_zahl(d['cache_read'])} | "
                   f"{_zahl(d['cache_creation'])} | {d['usd']:.2f} |\n" for tag, d in daten.items())
    modelle = {}
    for d in daten.values():
        for modell, werte in d["modelle"].items():
            summe = modelle.setdefault(modell, {"laeufe": 0, **dict.fromkeys(FELDER, 0), "usd": 0.0})
            for feld in ("laeufe", *FELDER, "usd"):
                summe[feld] += werte[feld]
    je_modell = "".join(f"| {modell} | {w['laeufe']} | {_zahl(w['input_tokens'])} | {_zahl(w['output_tokens'])} | {_zahl(w['cache_read'])} | "
                        f"{_zahl(w['cache_creation'])} | {w['usd']:.2f} |\n" for modell, w in sorted(modelle.items()))
    return (kopf + text + "\nJe Modell über diese Tage:\n\n" + kopf.replace("| Tag |", "| Modell |") + (je_modell or "| - | 0 | 0 | 0 | 0 | 0 | 0.00 |\n"))


def bericht(tage=TAGE_STANDARD):
    """`./firma token [--tage n]`: Firma je Tag aus `buchungen`. Liefert {tage, firma, text}. Lesend, auch ohne Nachweis einer Weigerung: `tage_ungueltig`
    wirft `kern.Verweigert`, die CLI gibt REFUSED aus (wie die anderen lesenden Befehle, kein Eintrag je Tippfehler)."""
    tage_pruefen(tage)
    liste = tage_liste(tage)
    with kern.lesen() as db:
        firma = je_tag(db, liste)
    architekt = {tag: architekt_lieferung(tag) for tag in liste}
    text = (f"Token und Kosten je UTC-Tag, Firma aus den Buchungen ({liste[0]} bis {liste[-1]}):\n\n" + tabelle(firma)
            + "\n" + architekt_abschnitt(liste, architekt))
    return {"tage": liste, "firma": firma, "architekt": architekt, "text": text}


def architekt_abschnitt(tage, architekt=None):
    """Nur lokal: je Tag die Lieferung des Architekten."""
    architekt = architekt or {tag: architekt_lieferung(tag) for tag in tage}
    return ("Architekt, Lieferdatei je Tag (die Firma prüft nur die Form, nicht die Zahlen):\n\n| Tag | Architekt |\n|---|---|\n"
            + "".join(f"| {tag} | {architekt_text(tag, architekt[tag])} |\n" for tag in tage))
