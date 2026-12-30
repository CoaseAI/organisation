"""S-742 (F-214:k4, k5): Lastschreiber LS-n und feste Auswertung der Wartezeiten.

Lastschreiber: `python3 lastschreiber.py` legt minütlich einen Eintrag LS-n ab (`einmal`): 1-Minuten-Last des Rechners, belegte und wartende Plätze aus
`laufzeit/kernbudget/stand.db` (nur gelesen, nichts geräumt), laufende Agenten-, Zustimmungs- und Suitenläufe aus der Datenbank der Firma. Die Einträge stehen in
`laufzeit/last/last.db` (Tabelle `last`, Kennung LS-<n> aus einer fortlaufenden Nummer). Fehlende Minuten zählt `fehlende_minuten`, den Nachweis zu k4 führt
`spanne_pruefen` (Kennung des ersten und letzten Eintrags; erfüllt erst ab 24 h).

Betrieb (S-768): `takt --dauer` startet `schleife` in einem eigenen Faden und beendet sie mit dem Dauerlauf. Bei STOP schreibt sie nichts und wartet, danach
schreibt sie weiter. Ein Fehler eines Eintrags steht im Protokoll, die nächste Minute versucht es neu. Eine Sperre mit Zeichen in `last.db` (Tabelle `halter`)
lässt nur einen Schreiber zu.

Auswertung (feste Abfrage `AW-WARTEZEIT-1`): `python3 lastschreiber.py auswerten` liest `messlaeufe` mit Prüfung in den vier Suiten (`SUITEN`), leerer auswahl und leerem
ursprung und liefert je Tag (Tag der Anforderung, UTC) und je Rechner p90 von beendet minus angefordert und von gestartet minus angefordert (Sekunden, Nearest-Rank)
sowie die Zahl der Läufe mit zustand fehler je Grund. Nur lesen."""

import json
import os
import sqlite3
import sys
import threading
import time
import uuid
from datetime import datetime, timezone

import kern

SUITEN = ("org-modell", "org-plattform", "org-plattform-2", "org-bootstrap")
ABFRAGE = "AW-WARTEZEIT-1"
TAKT_S = 60
TOLERANZ_MINUTEN = 5  # k4: höchstens 5 fehlende Minuten je 24 h
MINDEST_MINUTEN = 24 * 60  # S-768: eine kürzere Spanne belegt nichts
SPERRE_FRIST_S = 150  # ohne Zeichen so lange ist der Schreiber weg; ein hartes Ende kostet höchstens 3 Minuten

_SCHEMA = ("CREATE TABLE IF NOT EXISTS last (nummer INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT NOT NULL, last1 REAL NOT NULL, belegt INTEGER NOT NULL, "
           "wartend INTEGER NOT NULL, agenten INTEGER NOT NULL, zustimmung INTEGER NOT NULL, suiten INTEGER NOT NULL)")
_SCHEMA_HALTER = "CREATE TABLE IF NOT EXISTS halter (id INTEGER PRIMARY KEY CHECK (id = 1), kennung TEXT NOT NULL, ts TEXT NOT NULL)"


def kennung(nummer):
    return f"LS-{nummer}"


def _ordner():
    ordner = kern.laufzeit() / "last"
    ordner.mkdir(parents=True, exist_ok=True)
    return ordner


def _last_db():
    db = sqlite3.connect(_ordner() / "last.db", timeout=30, isolation_level=None)
    db.row_factory = sqlite3.Row
    db.execute(_SCHEMA)
    db.execute(_SCHEMA_HALTER)
    return db


def plaetze():
    """(belegt, wartend) aus kernbudget/stand.db; (0, 0), wenn die Datei fehlt. Nur lesend, verwaiste Zeilen räumt weiter nur das Kern-Budget."""
    pfad = kern.laufzeit() / "kernbudget" / "stand.db"
    if not pfad.is_file():
        return 0, 0
    try:
        db = sqlite3.connect(f"file:{pfad}?mode=ro", uri=True, timeout=5)
        try:
            belegt = db.execute("SELECT COALESCE(SUM(prozesse), 0) FROM laeufe WHERE laeuft = 1").fetchone()[0]
            spalten = {z[1] for z in db.execute("PRAGMA table_info(laeufe)")}  # S-1718: auch wem mitten im Lauf Plätze fehlen; ältere Datei ohne `offen`
            wartend = db.execute(f"SELECT COUNT(*) FROM laeufe WHERE laeuft = 0{' OR offen > 0' if 'offen' in spalten else ''}").fetchone()[0]
        finally:
            db.close()
    except sqlite3.Error:
        return 0, 0
    return int(belegt), int(wartend)


def agentenlaeufe():
    """Laufende Agentenläufe: Läufe mit prozess.json (laufzeit/laeufe/*), deren Kindprozess lebt. Die Tabelle `laeufe` der Firma bucht erst am Ende und
    kennt keine laufenden Läufe (BF-403)."""
    import launcher
    return sum(1 for lauf in launcher.aktive_laeufe() if lauf.get("kind_pid") and launcher._kind_lebt(lauf))


def laufende():
    """(agenten, zustimmung, suiten): Agentenläufe mit lebendem Kind (`agentenlaeufe`), Zustimmungsläufe und Messläufe im Zustand laeuft."""
    db = kern.verbinden()
    try:
        agenten = agentenlaeufe()
        zustimmung = db.execute("SELECT COUNT(*) FROM zustimmungslaeufe WHERE zustand = 'laeuft'").fetchone()[0]
        suiten = db.execute("SELECT COUNT(*) FROM messlaeufe WHERE zustand = 'laeuft'").fetchone()[0]
    finally:
        db.close()
    return int(agenten), int(zustimmung), int(suiten)


def einmal(last1=None):
    """Legt einen Eintrag ab und liefert seine Kennung (LS-n); bei STOP nichts (None)."""
    if kern.stop_aktiv():
        return None
    if last1 is None:
        last1 = os.getloadavg()[0]
    belegt, wartend = plaetze()
    agenten, zustimmung, suiten = laufende()
    if kern.stop_aktiv():  # STOP kam während des Lesens
        return None
    db = _last_db()
    try:
        nummer = db.execute("INSERT INTO last (ts, last1, belegt, wartend, agenten, zustimmung, suiten) VALUES (?, ?, ?, ?, ?, ?, ?)",
                            (kern.jetzt_iso(), float(last1), belegt, wartend, agenten, zustimmung, suiten)).lastrowid
    finally:
        db.close()
    return kennung(nummer)


def eintraege(von=None, bis=None):
    db = _last_db()
    try:
        zeilen = db.execute("SELECT * FROM last ORDER BY nummer").fetchall()
    finally:
        db.close()
    return [dict(z, id=kennung(z["nummer"])) for z in zeilen if (von is None or z["ts"] >= von) and (bis is None or z["ts"] <= bis)]


def schwelle():
    """Z-44 (S-865): die Schwelle des Lastnachweises (1-Minuten-Last) aus `platforms.lastnachweis_schwelle_last1`. Ausgeliefert ohne Wert: None (fail-closed,
    dann gilt kein LS-n). Nur eine Zahl über 0 zählt; Wahrheitswert, Text, Null, negativ oder nicht endlich gelten als nicht gesetzt."""
    try:
        wert = kern.modell()["platforms"].get("lastnachweis_schwelle_last1")
    except Exception:  # ohne lesbares Modell gilt keine Schwelle
        return None
    if isinstance(wert, bool) or not isinstance(wert, (int, float)) or not wert > 0 or wert == float("inf"):
        return None
    try:
        return float(wert)
    except OverflowError:  # etwa 10**400
        return None


def ls_gilt(kennung_ls, grenze="modell"):
    """Z-44: Gilt `LS-n` als Lastnachweis? Nur wenn eine Schwelle gesetzt ist (`grenze`, Standard `schwelle()`) und last1 des Eintrags sie überschreitet.
    Unbekannter LS-n, falsch geformte Kennung, ohne Schwelle, ohne `last.db` oder last1 höchstens gleich der Schwelle: False. `last.db` wird nur gelesen
    (mode=ro), nie angelegt."""
    if grenze == "modell":
        grenze = schwelle()
    if isinstance(grenze, bool) or not isinstance(grenze, (int, float)) or not isinstance(kennung_ls, str) or not kennung_ls.startswith("LS-") or not kennung_ls[3:].isascii() or not kennung_ls[3:].isdigit():
        return False
    pfad = kern.laufzeit() / "last" / "last.db"
    if not pfad.is_file():
        return False
    try:
        db = sqlite3.connect(f"file:{pfad}?mode=ro", uri=True, timeout=5)
        try:
            zeile = db.execute("SELECT last1 FROM last WHERE nummer = ?", (int(kennung_ls[3:]),)).fetchone()
        finally:
            db.close()
    except (sqlite3.Error, OverflowError, TypeError, ValueError):
        return False
    try:
        return zeile is not None and zeile[0] > grenze
    except TypeError:
        return False


def _minute(ts):
    return int(datetime.fromisoformat(ts).timestamp() // 60)


def fehlende_minuten(zeitpunkte):
    """Zahl der Minuten zwischen erstem und letztem Zeitpunkt (ISO), in denen kein Eintrag liegt."""
    minuten = sorted({_minute(z) for z in zeitpunkte})
    if len(minuten) < 2:
        return 0
    return (minuten[-1] - minuten[0] + 1) - len(minuten)


def spanne_pruefen(zeilen):
    """Nachweis zu k4 für eine Spanne von Einträgen: erste und letzte Kennung, Dauer in Minuten, fehlende Minuten, erfüllt (mindestens 1440 Minuten und
    höchstens 5 fehlend)."""
    if not zeilen:
        return {"erster": None, "letzter": None, "minuten": 0, "fehlend": 0, "erfuellt": False}
    fehlend = fehlende_minuten([z["ts"] for z in zeilen])
    minuten = _minute(zeilen[-1]["ts"]) - _minute(zeilen[0]["ts"]) + 1
    return {"erster": zeilen[0]["id"], "letzter": zeilen[-1]["id"], "minuten": minuten, "fehlend": fehlend,
            "erfuellt": minuten >= MINDEST_MINUTEN and fehlend <= TOLERANZ_MINUTEN}


def p90(werte):
    """Nearest-Rank: der Wert an Stelle ceil(0,9 * n) der sortierten Liste; None ohne Werte."""
    if not werte:
        return None
    sortiert = sorted(werte)
    rang = -(-9 * len(sortiert) // 10)
    return sortiert[max(rang, 1) - 1]


def _sekunden(von, bis):
    if not von or not bis:
        return None
    try:
        a, b = datetime.fromisoformat(von), datetime.fromisoformat(bis)
        if a.tzinfo is None:
            a = a.replace(tzinfo=timezone.utc)
        if b.tzinfo is None:
            b = b.replace(tzinfo=timezone.utc)
    except ValueError:
        return None
    return (b - a).total_seconds()


MAC_BIS = datetime(2026, 12, 13, 13, 7, tzinfo=timezone.utc)  # S-807: ab hier misst Main; davor der Firmen-Mac
MAC, MAIN, OHNE_RECHNER = "firmen-mac", "main", "(ohne Rechner)"


def rechner_von(rechner, angefordert):
    """S-807: der Rechner einer Zeile für die Auswertung. Ein genannter Rechner gilt, außer `firmen-mac` ab der Grenze `MAC_BIS` (der Mac ist weg, die Zeile
    stammt von Main aus der Zeit vor dem Wechsel der Kennung: `main`). Ein leerer Rechner gilt nur vor der Grenze als Firmen-Mac, danach als `(ohne Rechner)`;
    ohne lesbaren Zeitpunkt nie als Firmen-Mac."""
    try:
        spaet = kern.zeit_lesen(angefordert) >= MAC_BIS
    except kern.Verweigert:
        spaet = None
    if rechner and rechner != MAC:
        return rechner
    if spaet is None:
        return rechner or OHNE_RECHNER
    if not rechner:
        return OHNE_RECHNER if spaet else MAC
    return MAIN if spaet else MAC


def auswerten(db=None):
    """Feste Abfrage `AW-WARTEZEIT-1`. Liefert {abfrage, tage: [{tag, rechner, laeufe, p90_gesamt_s, p90_warten_s}], fehler: {grund: zahl}}.
    `p90_warten_s` misst bis zum ersten Platz (`gestartet`); das Warten einzelner Prozesse mitten im Lauf (S-1718) steht nur in `gewartet_ms`."""
    eigen = db is None
    if eigen:
        db = kern.verbinden()
    try:
        marken = ", ".join("?" for _ in SUITEN)
        zeilen = db.execute(f"SELECT angefordert, gestartet, beendet, zustand, grund, rechner FROM messlaeufe WHERE pruefung IN ({marken}) "
                            "AND COALESCE(auswahl, '') IN ('', '[]') AND COALESCE(ursprung, '') = '' ORDER BY rowid", SUITEN).fetchall()
    finally:
        if eigen:
            db.close()
    gruppen, fehler = {}, {}
    for z in zeilen:
        if z["zustand"] == "fehler":
            fehler[z["grund"] or "(ohne Grund)"] = fehler.get(z["grund"] or "(ohne Grund)", 0) + 1
        schluessel = ((z["angefordert"] or "")[:10], rechner_von(z["rechner"], z["angefordert"]))
        g = gruppen.setdefault(schluessel, {"laeufe": 0, "gesamt": [], "warten": []})
        g["laeufe"] += 1
        gesamt, warten = _sekunden(z["angefordert"], z["beendet"]), _sekunden(z["angefordert"], z["gestartet"])
        if gesamt is not None:
            g["gesamt"].append(gesamt)
        if warten is not None:
            g["warten"].append(warten)
    tage = [{"tag": tag, "rechner": rechner, "laeufe": g["laeufe"], "p90_gesamt_s": p90(g["gesamt"]), "p90_warten_s": p90(g["warten"])}
            for (tag, rechner), g in sorted(gruppen.items())]
    return {"abfrage": ABFRAGE, "tage": tage, "fehler": dict(sorted(fehler.items()))}


def _frisch(ts):
    """Zeichen jünger als `SPERRE_FRIST_S`? Eines aus der Zukunft gilt auch nur so lange, sonst hielte eine verstellte Uhr den Schreiber beliebig lange an."""
    return abs((kern.jetzt() - kern.zeit_lesen(ts)).total_seconds()) < SPERRE_FRIST_S


def halter():
    """Kennung des Schreibers mit frischem Zeichen, sonst None."""
    db = _last_db()
    try:
        zeile = db.execute("SELECT kennung, ts FROM halter WHERE id = 1").fetchone()
    finally:
        db.close()
    return zeile["kennung"] if zeile and _frisch(zeile["ts"]) else None


def halten(kennung):
    """Nimmt oder erneuert die Sperre. False, solange ein anderer sie mit frischem Zeichen hält."""
    db = _last_db()
    try:
        db.execute("BEGIN IMMEDIATE")  # `close` ohne COMMIT verwirft
        zeile = db.execute("SELECT kennung, ts FROM halter WHERE id = 1").fetchone()
        if zeile and zeile["kennung"] != kennung and _frisch(zeile["ts"]):
            return False
        db.execute("INSERT OR REPLACE INTO halter (id, kennung, ts) VALUES (1, ?, ?)", (kennung, kern.jetzt_iso()))
        db.execute("COMMIT")
    finally:
        db.close()
    return True


def _loesen(kennung):
    db = _last_db()
    try:
        db.execute("DELETE FROM halter WHERE kennung = ?", (kennung,))
    finally:
        db.close()


def _melden(text):
    print(text, file=sys.stderr, flush=True)


def schleife(halt=None, melden=_melden):
    """Ein Eintrag je Minute, bis `halt` (ein `threading.Event`) gesetzt ist. Bei STOP und solange ein anderer die Sperre hält, wartet sie, ohne zu schreiben."""
    halt = halt or threading.Event()
    kennung = uuid.uuid4().hex
    try:
        while not halt.is_set():
            try:
                if not kern.stop_aktiv() and halten(kennung):
                    einmal()
            except Exception as fehler:  # bewusst breit: Ein einzelner Fehler beendet den Schreiber nicht. Ohne Text, der Pfade nennen kann.
                melden(f"lastschreiber: Fehler {type(fehler).__name__}")
            halt.wait(TAKT_S - time.time() % TAKT_S + 1)  # an der Uhr ausgerichtet: kurz nach jeder vollen Minute, ohne Drift
    finally:
        try:
            if not kern.stop_aktiv():  # unter STOP verfällt die Sperre von selbst
                _loesen(kennung)
        except Exception:  # wie oben; die Sperre verfällt nach `SPERRE_FRIST_S`
            pass


def main(argv):
    befehl = argv[1] if len(argv) > 1 else "schreiben"
    if befehl == "auswerten":
        print(json.dumps(auswerten(), ensure_ascii=False, indent=2))
    elif befehl == "einmal":
        print(einmal() or "STOP")
    elif befehl == "schreiben":
        if halter():
            print("REFUSED lastschreiber_laeuft: der Dauerlauf oder ein anderer Aufruf schreibt schon", file=sys.stderr)
            return 1
        schleife()
    else:
        print("Aufruf: lastschreiber.py [schreiben|einmal|auswerten]", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
