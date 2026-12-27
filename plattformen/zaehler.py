"""S-651 (H-19; Z-38 A-k21): Zähler als Daten (`zaehler.json`), je Zähler Einheit, Rücksetzen und Vererbung.

Fail-closed: Hat die Tabelle einen Fehler, wird sie als Ganzes verweigert. `keine_zaehler` nennt je Grund die übrigen Ganzzahlspalten des Schemas; der
Pflichttest verlangt, dass jede Ganzzahlspalte genau einmal vorkommt, bei einem Zähler oder dort. Zähler ohne eigene Spalte haben `spalten: []`.
"""
import json
from pathlib import Path

import kern

DATEI = Path(__file__).resolve().parent / "zaehler.json"
ANGABEN = ("einheit", "ruecksetzen", "vererbung")
FELDER = frozenset({"id", "spalten", "quelle", *ANGABEN})


def laden():
    return json.loads(DATEI.read_text(encoding="utf-8"))


def _text(wert):
    return isinstance(wert, str) and bool(wert.strip())


def _texte(wert):
    return isinstance(wert, list) and all(_text(w) for w in wert)


def zeilenfehler(zeile):
    """Fehler eines einzelnen Zählers als Liste von Texten. Leer heißt gültig."""
    if not isinstance(zeile, dict):
        return ["zeile_kein_objekt"]
    fehler = [f"{feld}_fehlt" for feld in ("id", *ANGABEN) if not _text(zeile.get(feld))]
    fehler += [f"feld_unbekannt:{feld}" for feld in sorted(set(zeile) - FELDER)]
    if not _texte(zeile.get("spalten")):
        fehler.append("spalten_ungueltig")
    quelle = zeile.get("quelle")
    if not (isinstance(quelle, list) and quelle
            and all(isinstance(q, dict) and set(q) == {"datei", "symbol"} and all(_text(w) for w in q.values()) for q in quelle)):
        fehler.append("quelle_ungueltig")
    return fehler


def tabellenfehler(daten=None):
    """Alle Fehler der Tabelle als Liste von Texten `<id oder Stelle>: <fehler>`. Leer heißt gültig."""
    daten = laden() if daten is None else daten
    zeilen = daten.get("zaehler") if isinstance(daten, dict) else None
    if not isinstance(zeilen, list) or not zeilen:
        return ["tabelle: zaehler_fehlen"]
    uebrige = daten.get("keine_zaehler")
    if not (isinstance(uebrige, dict) and all(_text(grund) and _texte(spalten) for grund, spalten in uebrige.items())):
        return ["tabelle: keine_zaehler_ungueltig"]
    fehler, ids = [], set()
    vergeben = [spalte for spalten in uebrige.values() for spalte in spalten]
    for nummer, zeile in enumerate(zeilen):
        eigene = zeilenfehler(zeile)
        kennung = zeile["id"] if isinstance(zeile, dict) and _text(zeile.get("id")) else f"zeile {nummer}"
        fehler += [f"{kennung}: {f}" for f in eigene]
        if isinstance(zeile, dict) and _texte(zeile.get("spalten")):
            vergeben += zeile["spalten"]
        if kennung in ids:
            fehler.append(f"{kennung}: id_doppelt")
        ids.add(kennung)
    return fehler + [f"tabelle: spalte_doppelt:{s}" for s in sorted({s for s in vergeben if vergeben.count(s) > 1})]


def _verhaeltnis(zaehler_, nenner):
    return round(zaehler_ / nenner, 2) if nenner else None


_BEWEGUNGEN = {"backlog.abnehmen": "hauptzweig", "integration.vorspulen": "produkte", "integration.geruest_vorgespult": "produkte"}


def bewegungen_aus_nachweisen(eintraege):
    """Vorrückungen von main aus der Kette der Nachweise (AS-680: `einarbeitungen` zählt nur Einarbeitungen des Takts, nicht jede Bewegung):
    [(produkt, neu, ts)] aus `backlog.abnehmen` (hauptzweig), `integration.vorspulen` und `integration.geruest_vorgespult` (produkte), je Schritt mit alt != neu."""
    ergebnis = []
    for e in kern.wirksame_nachweise(eintraege):  # B4: ohne Ausgleichszeilen und ohne zurückgenommene (REVERTED) Zeilen
        feld = _BEWEGUNGEN.get(e.get("art")) if e.get("ergebnis") == "DECIDED" else None
        liste = (e.get("daten") or {}).get(feld) if feld else None
        if isinstance(liste, list):
            ergebnis += [(s.get("produkt"), s.get("neu"), e.get("ts") or "") for s in liste
                         if isinstance(s, dict) and s.get("neu") and s.get("alt") != s.get("neu")]
    return ergebnis


def _zeit(text):
    """B5 (S-1144): Zeitpunkt (UTC) aus einem ISO-Text; Zeit ohne Zone gilt als UTC. Vergleichen als Zeitpunkt, nie als Text. Unlesbar: None."""
    import datetime
    text = (text or "").strip()
    if not text:
        return None
    try:
        zeit = datetime.datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        try:
            zeit = datetime.datetime.fromisoformat(text + ":00") if len(text) == 13 else None
        except ValueError:
            zeit = None
    if zeit is None:
        return None
    return zeit.replace(tzinfo=datetime.timezone.utc) if zeit.tzinfo is None else zeit.astimezone(datetime.timezone.utc)


def _im_fenster(text, von, bis):
    zeit = _zeit(text)
    return zeit is not None and (von is None or zeit >= von) and (bis is None or zeit < bis)


def bewegungen_aus_git(repo, zweig="main", produkt="organisation"):
    """S-1144 (B1, B2): Vorrückungen von main = jeder Commit der first-parent-Linie (`git log --first-parent`), mit Committer-Zeit:
    [(produkt, commit, committer_zeit_iso)]. Liest nur."""
    import subprocess
    import sicherung  # jedes git der Plattform läuft über `sicherung.git_umgebung` (ohne Netz, ohne fremde Konfiguration)
    antwort = subprocess.run(["git", "-C", str(repo), "log", "--first-parent", "--format=%H\t%cI", zweig], capture_output=True, text=True,
                             stdin=subprocess.DEVNULL, env=sicherung.git_umgebung(), timeout=120)
    if antwort.returncode != 0:
        raise kern.Verweigert("git_log_fehlgeschlagen", fehler=antwort.stderr.strip()[:200])
    zeilen = [z.split("\t") for z in antwort.stdout.splitlines() if "\t" in z]
    return [(produkt, sha, zeit) for sha, zeit in zeilen]


def kennzahl_k(db, von=None, bis=None, bewegungen=None, produkt=None):
    """Z45-1 (S-1070): Kennzahl K und ihre Nachbarn, lesend und getrennt ausgewiesen. Nichts wird geschrieben.
    Fenster `von` und `bis` (ISO-Zeitpunkte, `bis` ausschließlich; None heißt offen) gelten für Zähler und Nenner gleich.
    - K (Quelle: Auftrag St1, Z. 6 und 23) = Anzahl VERSCHIEDENER Stände (Produkt, Kopf-Commit der Story), die im Fenster mit der Rückgabe-Art `hauptzweig`
      ("Hauptzweig ist weiter") zurückgegeben wurden, geteilt durch die Anzahl der Vorrückungen von main im selben Fenster. Stand einer Rückgabe: der
      jüngste Berichtsstand der Story mit `ts` bis zur Rückgabe. Vorrückung: verschiedene neue Stände von main je Produkt aus den Nachweisen der Bewegungen (`bewegungen`,
      `bewegungen_aus_nachweisen`; AS-680); ohne `bewegungen` ersatzweise verschiedene `main_sha` in `einarbeitungen` (zu klein, nur Einarbeitungen des Takts).
      Ohne Vorrückung ist K None. Ausgangswert 1,64 = 97 Stände im Fenster 15.-19.12.
    - Erfolgsquote der Einarbeitung durch den Takt = Schritte (verschiedene EI-Kennungen) je Schritte plus automatische Rückgaben der Art `hauptzweig`.
    - Rote Nachmessungen: Messläufe am Merge-Commit einer Einarbeitung (`nach_commit` der Story), je Zustand gezählt; rot getrennt von fehler.
    S-1144: Der Nenner zählt Vorrückungen von organisation main (`bewegungen_aus_git`: jeder first-parent-Commit nach Committer-Zeit), nicht Nachweise
    (B1, B2). `produkt` filtert Vorrückungen und Stände auf ein Produkt (B3). Zeiten werden als Zeitpunkte verglichen (B5). Rückgaben der Art `hauptzweig`
    ohne Berichtsstand fallen nicht still weg, sondern stehen als `ohne_berichtsstand` im Ergebnis (B6)."""
    von_z, bis_z = _zeit(von), _zeit(bis)
    drin = lambda text: _im_fenster(text, von_z, bis_z)  # noqa: E731
    if bewegungen is None:
        vorrueckungen = len({(p, s) for p, s, z in db.execute("SELECT produkt, main_sha, zeit FROM einarbeitungen") if drin(z) and (produkt is None or p == produkt)})
    else:
        vorrueckungen = len({(p, n) for p, n, t in bewegungen if drin(t) and (produkt is None or p == produkt)})
    staende_menge, ohne_stand = set(), set()
    rueck = db.execute("SELECT id, eintrag, ts FROM rueckgaben WHERE art = 'hauptzweig'").fetchall()
    for rid, eintrag, ts in rueck:
        if not drin(ts):
            continue
        zeit = _zeit(ts)
        passend = [(_zeit(t), p, c) for p, c, t in db.execute("SELECT produkt, commit_hash, ts FROM berichtsstaende WHERE story = ?", (eintrag,))
                   if _zeit(t) is not None and _zeit(t) <= zeit and (produkt is None or p == produkt)]
        if passend:
            _, p, c = max(passend, key=lambda x: x[0])
            staende_menge.add((p, c))
        elif produkt is None or not db.execute("SELECT 1 FROM berichtsstaende WHERE story = ?", (eintrag,)).fetchone():
            ohne_stand.add(rid)
    staende = len(staende_menge)
    schritte = len({i for i, z in db.execute("SELECT id, zeit FROM einarbeitungen") if drin(z)})
    gescheitert = sum(1 for (t,) in db.execute("SELECT ts FROM rueckgaben WHERE art = 'hauptzweig' AND automatisch = 1") if drin(t))
    nach = {}
    for zustand, story, p, c in db.execute("SELECT zustand, story, produkt, commit_hash FROM messlaeufe WHERE zustand IN ('gruen', 'rot', 'fehler')"):
        if db.execute("SELECT zeit FROM einarbeitungen WHERE story = ? AND produkt = ? AND nach_commit = ?", (story, p, c)).fetchall() and any(
                drin(z) for (z,) in db.execute("SELECT zeit FROM einarbeitungen WHERE story = ? AND produkt = ? AND nach_commit = ?", (story, p, c))):
            nach[zustand] = nach.get(zustand, 0) + 1
    gemessen = sum(nach.values())
    return {
        "fenster": {"von": von or None, "bis": bis or None},
        "kennzahl_k": {"wert": _verhaeltnis(staende, vorrueckungen), "staende": staende, "vorrueckungen": vorrueckungen,
                       "ohne_berichtsstand": len(ohne_stand)},
        "einarbeitung": {"erfolgsquote": _verhaeltnis(schritte, schritte + gescheitert), "erfolgreich": schritte, "gescheitert": gescheitert},
        "nachmessungen": {"rot": nach.get("rot", 0), "fehler": nach.get("fehler", 0), "gruen": nach.get("gruen", 0), "gemessen": gemessen,
                          "rot_anteil": _verhaeltnis(nach.get("rot", 0), gemessen)},
    }


def kennzahl_k_ausgabe(von=None, bis=None):
    """Lesende Werkzeugausgabe (JSON) aus der Datenbank der Firma, schreibgeschützt geöffnet: `python3 plattformen/zaehler.py [von [bis]]`."""
    import sqlite3
    db = sqlite3.connect(f"file:{kern.db_pfad()}?mode=ro", uri=True, timeout=30)
    try:
        repo = kern.home() / "produkte" / "organisation"
        return json.dumps(kennzahl_k(db, von, bis, bewegungen_aus_git(repo, "main", "organisation"), "organisation"), indent=2, ensure_ascii=False)
    finally:
        db.close()


def pruefen(daten=None):
    """Die Zähler einer gültigen Tabelle; sonst verweigert mit `zaehlertabelle_ungueltig`."""
    daten = laden() if daten is None else daten
    fehler = tabellenfehler(daten)
    if fehler:
        raise kern.Verweigert("zaehlertabelle_ungueltig", fehler=fehler)
    return daten["zaehler"]


if __name__ == "__main__":
    import sys
    print(kennzahl_k_ausgabe(*sys.argv[1:3]))
