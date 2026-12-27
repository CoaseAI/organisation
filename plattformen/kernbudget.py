"""Kern-Budget (S-642, Z-38, Etappe 3; Richtung des Gründers 26.11.2026): Die Summe der gleichzeitig laufenden Testprozesse über alle Läufe der Firma bleibt
unter einem Budget. Ein Lauf zählt so viele Prozesse, wie seine Prüfung startet (`prozesse` oder 1). `belegen` gilt am gemeinsamen Startpfad
(`prueflauf._einzeln` und das Sammeln neuer Testfälle), also für Messlauf, Zustimmungslauf und Prüflauf.

Regeln:
- Passt ein Lauf nicht ins Budget, wartet er. Er startet nie mit weniger Prozessen.
- Braucht ein Lauf allein mehr als das Budget, startet er, wenn sonst nichts läuft.
- Wartende starten in der Reihenfolge ihrer Anforderung (`rang`, sonst der Zeitpunkt der Ankunft). Unter einem Budget von SPUREN_AB (8) gilt eine
  Reihenfolge für alle: Keiner überholt einen früheren Wartenden.
- Zwei Spuren (S-1323) ab einem Budget von SPUREN_AB: Kleine Läufe (genau ein Prozess) und große (mehr als einer) haben je ihre eigene Reihenfolge.
  - Große Läufe belegen zusammen höchstens Budget minus RESERVE (2); diese Plätze bleiben für kleine frei. Ein großer Lauf mit mehr Prozessen (Festwert)
    startet nur, wenn kein anderer großer läuft und die Summe passt, über dem Budget nur allein.
  - Wartet ein großer Lauf, laufen höchstens RESERVE kleine zugleich; sonst so viele, wie die Summe erlaubt.
  - Wartet ein großer Lauf mit mehr als Budget minus RESERVE Prozessen, überholt ihn kein später angeforderter kleiner.
- Das Warten liegt vor der Uhr von `zeitlimit_s`. STOP beendet es mit `stop`.

Zustand über Prozesse hinweg in `<home>/laufzeit/kernbudget/`, nur mit `sqlite3` (portabel, ohne `fcntl`): `stand.db` hat je wartendem oder laufendem Lauf
eine Zeile; gelesen und entschieden wird nur in ihrer exklusiven Transaktion. Dazu hält jeder Lauf auf seiner Datei `<nummer>.halt` eine exklusive
Transaktion offen. Stirbt sein Prozess, fällt diese Sperre, und der Nächste räumt Zeile und Datei weg."""

import contextlib
import os
import sqlite3
import threading
import time

import kern

TAKT_S = 0.2  # Abstand der Versuche eines wartenden Laufs
STAND = "stand.db"
ENDUNG = ".halt"
SPERRFRIST_S = 60  # Wartezeit auf die kurze Transaktion an stand.db
SPUREN_AB = 8  # S-1323: ab diesem Budget zwei Spuren
RESERVE = 2  # S-1323: Plätze, die große Läufe für Läufe mit genau einem Prozess freilassen

_lokal = threading.local()


def standard():
    """Zahl der Kerne minus 2, mindestens 1."""
    return max(1, (os.cpu_count() or 1) - 2)


def budget(m=None):
    """`kern_budget` aus model/platforms.yaml des laufenden Modells (ganze Zahl ab 1), sonst `standard()`."""
    wert = (((m if m is not None else kern.modell()).get("platforms")) or {}).get("kern_budget")
    if isinstance(wert, int) and not isinstance(wert, bool) and wert >= 1:
        return wert
    return standard()


@contextlib.contextmanager
def rang(angefordert):
    """Setzt für diesen Thread den Zeitpunkt der Anforderung; er bestimmt den Platz in der Warteschlange."""
    vorher = getattr(_lokal, "rang", "")
    _lokal.rang = angefordert or ""
    try:
        yield
    finally:
        _lokal.rang = vorher


def _ordner():
    ordner = kern.home() / "laufzeit" / "kernbudget"
    ordner.mkdir(parents=True, exist_ok=True)
    return ordner


@contextlib.contextmanager
def _gesperrt(ordner):
    """Die exklusive Transaktion an `stand.db`; Commit am Ende, bei einem Fehler Rollback."""
    db = sqlite3.connect(ordner / STAND, timeout=SPERRFRIST_S, isolation_level=None)
    try:
        db.execute("BEGIN EXCLUSIVE")
        db.execute("CREATE TABLE IF NOT EXISTS laeufe (nummer INTEGER PRIMARY KEY AUTOINCREMENT, rang TEXT NOT NULL, "
                   "prozesse INTEGER NOT NULL, laeuft INTEGER NOT NULL DEFAULT 0)")
        yield db
        db.execute("COMMIT")
    finally:
        db.close()  # ohne Commit verwirft das Schließen die Transaktion


def _halt(ordner, nummer):
    return ordner / f"{nummer}{ENDUNG}"


def _sperren(pfad):
    """Offene Verbindung mit exklusiver Transaktion auf `pfad`, ohne zu warten; None, wenn ein anderer die Sperre hält."""
    halter = sqlite3.connect(pfad, timeout=0, isolation_level=None, check_same_thread=False)
    try:
        halter.execute("BEGIN EXCLUSIVE")
    except sqlite3.OperationalError as fehler:
        halter.close()
        if "locked" not in str(fehler):
            raise
        return None
    return halter


def _staende(ordner, db):
    """Zeilen (nummer, prozesse, laeuft) aller lebenden Läufe in Reihenfolge der Warteschlange; verwaiste werden gelöscht. Nur unter `_gesperrt`."""
    liste = []
    for zeile in db.execute("SELECT nummer, prozesse, laeuft FROM laeufe ORDER BY rang, nummer").fetchall():
        halter = _sperren(_halt(ordner, zeile[0]))
        if halter is None:
            liste.append(zeile)
            continue
        halter.close()  # niemand hält die Sperre: der Besitzer ist weg
        db.execute("DELETE FROM laeufe WHERE nummer = ?", (zeile[0],))
        _halt(ordner, zeile[0]).unlink(missing_ok=True)
    return liste


def _anstellen(ordner, prozesse):
    """Legt die Zeile des Laufs an und sperrt seine Haltedatei, bevor ein anderer die Zeile sehen kann. Liefert (Nummer, Halter)."""
    zeit = "".join(z for z in (getattr(_lokal, "rang", "") or kern.jetzt_iso()) if z.isdigit())[:20].ljust(20, "0")
    with _gesperrt(ordner) as db:
        nummer = db.execute("INSERT INTO laeufe (rang, prozesse) VALUES (?, ?)", (zeit, prozesse)).lastrowid
        halter = _sperren(_halt(ordner, nummer))
        if halter is None:
            raise OSError(f"kernbudget: Haltedatei {nummer} ist fremd gesperrt")
    return nummer, halter


def _darf(staende, nummer, prozesse, grenze):
    """Ob der wartende Lauf `nummer` jetzt starten darf; `staende` aus `_staende`, in Reihenfolge der Anforderung."""
    belegt = sum(n for _, n, laeuft in staende if laeuft)
    if belegt and belegt + prozesse > grenze:
        return False
    wartend = [(eintrag, n) for eintrag, n, laeuft in staende if not laeuft]
    if grenze < SPUREN_AB:
        return wartend[0][0] == nummer
    klein = prozesse == 1
    if next(eintrag for eintrag, n in wartend if (n == 1) == klein) != nummer:
        return False
    if not klein:
        gross = sum(n for _, n, laeuft in staende if laeuft and n > 1)
        return not gross or gross + prozesse <= grenze - RESERVE
    for eintrag, n in wartend:
        if eintrag == nummer:
            break
        if n > grenze - RESERVE:  # er bekäme sonst nie seine Plätze
            return False
    kleine = sum(1 for _, n, laeuft in staende if laeuft and n == 1)
    return kleine < RESERVE or all(n == 1 for _, n in wartend)


def _versuchen(ordner, nummer, prozesse, grenze):
    with _gesperrt(ordner) as db:
        if not _darf(_staende(ordner, db), nummer, prozesse, grenze):
            return False
        db.execute("UPDATE laeufe SET laeuft = 1 WHERE nummer = ?", (nummer,))
    return True


@contextlib.contextmanager
def belegen(prozesse, m=None):
    """Wartet, bis `prozesse` Testprozesse ins Budget passen, und hält sie für die Dauer des Blocks. Liefert die Wartezeit in Sekunden, ohne Warten genau 0."""
    ordner, grenze = _ordner(), budget(m)
    nummer, halter = _anstellen(ordner, prozesse)
    try:
        gewartet, beginn = 0.0, time.monotonic()
        while not _versuchen(ordner, nummer, prozesse, grenze):
            if kern.stop_aktiv():
                raise kern.Verweigert("stop")
            time.sleep(TAKT_S)
            gewartet = time.monotonic() - beginn
        yield gewartet
    finally:
        try:
            with _gesperrt(ordner) as db:
                db.execute("DELETE FROM laeufe WHERE nummer = ?", (nummer,))
                halter.close()
                _halt(ordner, nummer).unlink(missing_ok=True)
        finally:
            halter.close()  # auch wenn stand.db nicht erreichbar ist: Die Zeile gilt dann als verwaist
