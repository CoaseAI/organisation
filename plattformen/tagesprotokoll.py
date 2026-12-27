"""S-453 (Z-38 A-k12, E-25): Tagesprotokoll je UTC-Tag, die Handlungen des Tages mit Lastmessung. Grundlage der Lastregel in Z-40; hier wird nur gemessen,
nichts gesperrt. Das Tagesprotokoll des Architekten (`takt._aussen_protokoll`) ist etwas anderes und bleibt.

Regeln (Checked by: tests/test_tagesprotokoll.py):
- Handlungen: jede Zeile der Nachweiskette des Tags mit Folge, Zeit, Art, Akteur, `fuer`, Herkunft, Ergebnis und Bezug. Keine weiteren Daten, kein Freitext.
  Zeilen, die kein JSON-Objekt sind und den Tag nennen, werden gezählt (`unlesbar`); die Kette selbst prüft `kern.kette_pruefen`.
- Last je Bereich: Läufe, Kosten (`laeufe.kosten_usd`) und Wartezeit. Bereich ist die Einheit, `stab` für die Einheit `stabs`, `ohne_einheit` ohne Angabe. Jede
  Einheit des Modells und der Stab stehen auch mit 0 da. Tag eines Laufs ist sein Ende, ohne Ende sein Start (UTC; wie `controlling.wochenbudget_stand`).
- Wartezeit: die Intervalle aus `wartezeiten`, auf den Tag beschnitten, je Story und Grund summiert (wie `planung._sprint_messung`: Warten aus zwei Gründen
  zählt doppelt). Der Bereich ist die Einheit der Story.
- Summe der Kosten gleich Summe über die Läufe des Tags: `abweichungen` rechnet sie ein zweites Mal ohne die Aufteilung nach Bereichen.
- Richtsätze je Story und je Außenschritt sind Daten (`tagesprotokoll.json`), fail-closed: Ist die Datei ungültig, entsteht kein Protokoll.
- `pflegen` schreibt je abgeschlossenem Tag `laufzeit/dashboards/tagesprotokoll-<Tag>.md`, holt die letzten NACHHOLEN_TAGE nach, nie vor dem ersten Eintrag der
  Kette. Die Datei ist ein Stand: Was danach für den Tag gebucht wird, steht erst nach `schreiben(<Tag>)` darin. Bei einer Abweichung steht sie in der Datei,
  und `pflegen` wirft danach einen Fehler (an `takt._nebenher`).
Von Hand: `python3 plattformen/tagesprotokoll.py <Tag>` gibt den Text aus und schreibt nichts.
"""
import json
import math
import os
import sys
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path

import kern

DATEI = Path(__file__).resolve().parent / "tagesprotokoll.json"
RICHTSAETZE = ("je_story", "je_aussenschritt")
NACHHOLEN_TAGE = 7  # wie tagesblatt.NACHHOLEN_TAGE
STAB, OHNE_EINHEIT = "stab", "ohne_einheit"
STAB_EINHEIT = "stabs"  # `unit` des Stabs-Agenten im Modell
TOLERANZ_USD = 1e-6
BEZUG_FELDER = ("id", "eintrag", "story", "run", "ziel", "planung", "freigabe")


def richtsaetze(pfad=None):
    """{je_story: {usd, platzhalter}, je_aussenschritt: {…}} aus den Daten. Wirft ValueError, wenn etwas fehlt, zu viel ist oder nicht passt."""
    daten = json.loads(Path(pfad or DATEI).read_text(encoding="utf-8"))
    werte = daten.get("richtsaetze") if isinstance(daten, dict) else None
    if not isinstance(werte, dict) or set(werte) != set(RICHTSAETZE):
        raise ValueError("richtsaetze_ungueltig")
    for name, satz in werte.items():
        if not isinstance(satz, dict) or set(satz) != {"usd", "platzhalter"} or not isinstance(satz["platzhalter"], bool):
            raise ValueError(f"richtsatz_ungueltig:{name}")
        usd = satz["usd"]
        if isinstance(usd, bool) or not isinstance(usd, (int, float)) or not math.isfinite(usd) or usd < 0 or (not satz["platzhalter"] and usd == 0):
            raise ValueError(f"richtsatz_ungueltig:{name}")
    return werte


def _grenzen(tag):
    anfang = datetime.combine(date.fromisoformat(tag), time(), tzinfo=timezone.utc)
    return anfang, anfang + timedelta(days=1)


def _utc_tag(text):
    """UTC-Tag eines Zeitpunkts. Fail-closed: Ist er unlesbar, gilt das Datum an seinem Anfang."""
    try:
        wert = datetime.fromisoformat(text)
    except (TypeError, ValueError):
        return str(text)[:10]
    return (wert.astimezone(timezone.utc) if wert.tzinfo else wert).date().isoformat()


def _laeufe(db, tag):
    anfang, ende = _grenzen(tag)
    # Das Datumsfenster hat je einen Tag Rand für Zeiten mit anderem Versatz; genau entscheidet `_utc_tag`.
    zeilen = db.execute("SELECT run, einheit, start, ende, kosten_usd FROM laeufe WHERE substr(COALESCE(NULLIF(ende, ''), start), 1, 10) BETWEEN ? AND ?",
                        ((anfang - timedelta(days=1)).date().isoformat(), ende.date().isoformat()))
    return [z for z in zeilen if _utc_tag(z["ende"] or z["start"]) == tag]


def _bereich(einheit):
    if einheit == STAB_EINHEIT:
        return STAB
    return einheit or OHNE_EINHEIT


def handlungen(tag):
    """(Handlungen des Tags in der Folge der Kette, Zahl der unlesbaren Zeilen)."""
    pfad = kern.nachweis_pfad()
    gefunden, unlesbar = [], 0
    if not pfad.exists():
        return gefunden, unlesbar
    with open(pfad, encoding="utf-8") as datei:
        for zeile in datei:
            if tag not in zeile:  # schneller Vorfilter, die Kette kann lang sein
                continue
            try:
                eintrag = json.loads(zeile)
            except ValueError:
                eintrag = None
            if not isinstance(eintrag, dict):
                unlesbar += 1
                continue
            if str(eintrag.get("ts", ""))[:10] != tag:
                continue
            daten = eintrag.get("daten") if isinstance(eintrag.get("daten"), dict) else {}
            bezug = next((str(daten[f]) for f in BEZUG_FELDER if isinstance(daten.get(f), (str, int)) and str(daten[f])), "")
            gefunden.append({**{f: eintrag.get(f, "") for f in ("seq", "ts", "art", "agent", "fuer", "herkunft", "ergebnis")}, "bezug": bezug})
    return gefunden, unlesbar


def protokoll(db, tag):
    """Das Tagesprotokoll eines UTC-Tags (JJJJ-MM-TT) als Daten."""
    anfang, ende = _grenzen(tag)
    saetze = richtsaetze()
    namen = [STAB, *(_bereich(e) for e in kern.modell()["units"])]
    last = {name: {"laeufe": 0, "kosten": [], "wartezeit_s": 0.0} for name in namen}

    def bereich(einheit):
        return last.setdefault(_bereich(einheit), {"laeufe": 0, "kosten": [], "wartezeit_s": 0.0})

    for lauf in _laeufe(db, tag):
        posten = bereich(lauf["einheit"])
        posten["laeufe"] += 1
        posten["kosten"].append(lauf["kosten_usd"] or 0.0)
    for z in db.execute("SELECT w.von, w.bis, e.einheit FROM wartezeiten w LEFT JOIN eintraege e ON e.id = w.gegenstand"):
        dauer = (min(kern.zeit_lesen(z["bis"]), ende) - max(kern.zeit_lesen(z["von"]), anfang)).total_seconds()
        if dauer > 0:
            bereich(z["einheit"])["wartezeit_s"] += dauer
    je_bereich = {name: {"laeufe": p["laeufe"], "kosten_usd": math.fsum(p["kosten"]), "wartezeit_h": round(p["wartezeit_s"] / 3600, 3)}
                  for name, p in sorted(last.items())}
    summe = {"laeufe": sum(p["laeufe"] for p in last.values()), "kosten_usd": math.fsum(k for p in last.values() for k in p["kosten"]),
             "wartezeit_h": round(sum(p["wartezeit_s"] for p in last.values()) / 3600, 3)}
    gefunden, unlesbar = handlungen(tag)
    return {"tag": tag, "handlungen": gefunden, "unlesbar": unlesbar, "last": je_bereich, "summe": summe, "richtsaetze": saetze}


def abweichungen(db, daten):
    """Vergleicht Summe und Aufteilung eines Protokolls mit den Läufen des Tags. Liste von Texten, leer heißt gleich."""
    laeufe = _laeufe(db, daten["tag"])
    soll_usd = math.fsum(z["kosten_usd"] or 0.0 for z in laeufe)
    ist = (("summe", daten["summe"]["laeufe"], daten["summe"]["kosten_usd"]),
           ("bereiche", sum(p["laeufe"] for p in daten["last"].values()), math.fsum(p["kosten_usd"] for p in daten["last"].values())))
    fehler = []
    for name, anzahl, usd in ist:
        if anzahl != len(laeufe):
            fehler.append(f"{name}: Läufe {anzahl} statt {len(laeufe)}")
        if not math.isclose(usd, soll_usd, rel_tol=0.0, abs_tol=TOLERANZ_USD):
            fehler.append(f"{name}: Kosten {usd:.6f} USD statt {soll_usd:.6f} USD")
    return fehler


def _zelle(wert):
    """Ein Wert als Tabellenzelle: eine Zeile, ohne Trennstrich."""
    return " ".join(str(wert).split()).replace("|", "/") or "-"


def text(daten, fehler=()):
    zeilen = [f"# Tagesprotokoll {daten['tag']} (UTC)", "", "## Last", "", "| Bereich | Läufe | Kosten USD | Wartezeit h |", "| --- | --- | --- | --- |"]
    for name, p in [*daten["last"].items(), ("Summe", daten["summe"])]:
        zeilen.append(f"| {_zelle(name)} | {p['laeufe']} | {p['kosten_usd']:.4f} | {p['wartezeit_h']:.3f} |")
    if fehler:
        zeilen += ["", *(f"ABWEICHUNG: {f}" for f in fehler)]
    zeilen += ["", "## Richtsätze", ""]
    for name in RICHTSAETZE:
        satz = daten["richtsaetze"][name]
        zeilen.append(f"- {name}: " + ("Platzhalter, Wert offen" if satz["platzhalter"] else f"{satz['usd']:.2f} USD"))
    zeilen += ["", f"## Handlungen ({len(daten['handlungen'])}, unlesbare Zeilen {daten['unlesbar']})", "",
               "| Folge | Zeit | Art | Akteur | für | Herkunft | Ergebnis | Bezug |", "| --- | --- | --- | --- | --- | --- | --- | --- |"]
    zeilen += ["| " + " | ".join(_zelle(h[f]) for f in ("seq", "ts", "art", "agent", "fuer", "herkunft", "ergebnis", "bezug")) + " |" for h in daten["handlungen"]]
    return "\n".join(zeilen) + "\n"


def pfad_des_tags(tag):
    return kern.laufzeit() / "dashboards" / f"tagesprotokoll-{tag}.md"


def schreiben(tag):
    """Schreibt die Datei des Tags neu (ersetzt eine vorhandene in einem Zug). Liefert die Abweichungen."""
    with kern.lesen() as db:
        daten = protokoll(db, tag)
        fehler = abweichungen(db, daten)
    ziel = pfad_des_tags(tag)
    ziel.parent.mkdir(parents=True, exist_ok=True)
    neu = ziel.with_name(f".{ziel.name}.{os.getpid()}")
    neu.write_text(text(daten, fehler), encoding="utf-8")
    os.replace(neu, ziel)
    return fehler


def _erster_tag():
    """Tag der ersten Zeile der Kette, None ohne Kette."""
    pfad = kern.nachweis_pfad()
    if not pfad.exists():
        return None
    with open(pfad, encoding="utf-8") as datei:
        zeile = datei.readline()
    return str(json.loads(zeile)["ts"])[:10] if zeile.strip() else None


def pflegen():
    """Fehlende Dateien der letzten abgeschlossenen Tage schreiben. Liefert immer None (keine Zeile im Protokoll des Takts); Abweichungen sind ein Fehler."""
    erster = _erster_tag()
    if erster is None:
        return None
    heute = kern.jetzt().date()
    fehler = []
    for abstand in range(NACHHOLEN_TAGE, 0, -1):
        tag = (heute - timedelta(days=abstand)).isoformat()
        if tag >= erster and not pfad_des_tags(tag).exists():
            fehler += [f"{tag} {f}" for f in schreiben(tag)]
    if fehler:
        raise RuntimeError("tagesprotokoll_abweichung: " + "; ".join(fehler))
    return None


if __name__ == "__main__":
    with kern.lesen() as offen:
        ergebnis = protokoll(offen, sys.argv[1])
        gefunden = abweichungen(offen, ergebnis)
    sys.stdout.write(text(ergebnis, gefunden))
    sys.exit(1 if gefunden else 0)
