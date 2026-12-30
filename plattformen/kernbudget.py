"""Kern-Budget (S-642, Z-38, Etappe 3; Richtung des Gründers 26.11.2026): Die Summe der gleichzeitig laufenden Testprozesse über alle Läufe der Firma bleibt
unter einem Budget. Ein Lauf zählt so viele Prozesse, wie seine Prüfung startet (`prozesse` oder 1). `belegen` gilt am gemeinsamen Startpfad
(`prueflauf._einzeln` und das Sammeln neuer Testfälle), also für Messlauf, Zustimmungslauf und Prüflauf.

Regeln:
- Passt ein Lauf nicht ins Budget, wartet er.
- S-1718 (D-8051): Ein verteilter Lauf (`einzeln`) braucht zum Start nur einen Platz. Jeder weitere Testprozess bekommt seinen Platz einzeln, sobald einer frei
  ist (`Belegung.platz`). Ein Lauf behält bis zu seinem Ende mindestens einen Platz. Was ihm noch fehlt, steht in der Spalte `offen`: Solange einem früher
  angeforderten Lauf derselben Reihenfolge Plätze fehlen, bekommt ein späterer keinen. Er gilt so auch als wartender großer Lauf (Spurregeln).
- Ohne `einzeln` belegt `belegen` alle Plätze zugleich; braucht so ein Lauf allein mehr als das Budget, startet er, wenn sonst nichts läuft.
- Wartende starten in der Reihenfolge ihrer Anforderung (`rang`, sonst der Zeitpunkt der Ankunft). Unter einem Budget von SPUREN_AB (8) gilt eine
  Reihenfolge für alle: Keiner überholt einen früheren Wartenden.
- S-1714 (D-8044): Hat ein Lauf den Vorrang der Hauptzweig-Halterin (`rang(..., vorrang)`), bekommt er den frühesten Rang seiner Spur. Während des Wartens
  wird das neu gefragt; entfällt der Vorrang, gilt wieder die Zeit der Anforderung. Laufende Läufe, Budget, Reserve und Spurregeln bleiben.
- Zwei Spuren (S-1323) ab einem Budget von SPUREN_AB: Kleine Läufe (genau ein Prozess) und große (mehr als einer) haben je ihre eigene Reihenfolge.
  - Große Läufe belegen zusammen höchstens Budget minus RESERVE (2); diese Plätze bleiben für kleine frei. Ein großer Lauf ohne `einzeln` mit mehr Prozessen
    (Festwert) startet nur, wenn kein anderer großer läuft und die Summe passt, über dem Budget nur allein.
  - Wartet ein großer Lauf, laufen höchstens RESERVE kleine zugleich; sonst so viele, wie die Summe erlaubt.
  - Wartet ein großer Lauf mit mehr als Budget minus RESERVE Prozessen, überholt ihn kein später angeforderter kleiner.
- Das Warten liegt vor der Uhr von `zeitlimit_s`, auch mitten im Lauf (S-1718, `parallel_suite.laufen`). STOP beendet es mit `stop`.
- S-1716 (D-8049): Ein laufender Lauf kann Plätze zurückgeben (`aktuell().verringern`); dazu nimmt er nur über `platz` (S-1718); so ist der Platz eines
  beendeten Testprozesses frei. Ein großer Lauf, der schrumpft, bleibt in der großen Spur (Spalte `gross`): Er zählt nicht als kleiner und nimmt den
  reservierten Plätzen nichts weg.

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
VORRANG_S = 5  # S-1714: Abstand, in dem ein wartender Lauf seinen Vorrang neu fragt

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
def rang(angefordert, vorrang=None, wartet=None):
    """Setzt für diesen Thread den Zeitpunkt der Anforderung; er bestimmt den Platz in der Warteschlange. `vorrang`: Funktion ohne Argumente, die sagt, ob
    der Lauf jetzt vor allen ohne Vorrang steht (S-1714). `wartet` (S-1699): Funktion mit einem Wahrheitswert; `belegen` meldet ihr True, solange der Lauf
    noch keinen Platz hat und auf den Start wartet, danach False."""
    vorher = getattr(_lokal, "rang", ""), getattr(_lokal, "vorrang", None), getattr(_lokal, "wartet", None)
    _lokal.rang, _lokal.vorrang, _lokal.wartet = angefordert or "", vorrang, wartet
    try:
        yield
    finally:
        _lokal.rang, _lokal.vorrang, _lokal.wartet = vorher


@contextlib.contextmanager
def einzeln():
    """S-1718: Ein `belegen` in diesem Block nimmt zum Start nur einen Platz; die übrigen holt jeder Testprozess selbst (`Belegung.platz`)."""
    vorher = getattr(_lokal, "einzeln", False)
    _lokal.einzeln = True
    try:
        yield
    finally:
        _lokal.einzeln = vorher


def _schluessel(angefordert, vorne):
    """Sortierschlüssel aus 20 Ziffern. Mit Vorrang eine führende 0: vor jeder Zeit ab dem Jahr 1000, untereinander weiter nach der Zeit."""
    zeit = "".join(z for z in angefordert if z.isdigit())[:20].ljust(20, "0")
    return ("0" + zeit)[:20] if vorne else zeit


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
                   "prozesse INTEGER NOT NULL, laeuft INTEGER NOT NULL DEFAULT 0, gross INTEGER NOT NULL DEFAULT 0, offen INTEGER NOT NULL DEFAULT 0)")
        spalten = {spalte[1] for spalte in db.execute("PRAGMA table_info(laeufe)")}
        for spalte in ("gross", "offen"):  # S-1716, S-1718: eine stand.db von vorher
            if spalte not in spalten:
                db.execute(f"ALTER TABLE laeufe ADD COLUMN {spalte} INTEGER NOT NULL DEFAULT 0")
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


def _anstellen(ordner, prozesse, zeit, offen=0):
    """Legt die Zeile des Laufs an und sperrt seine Haltedatei, bevor ein anderer die Zeile sehen kann. Liefert (Nummer, Halter)."""
    with _gesperrt(ordner) as db:
        nummer = db.execute("INSERT INTO laeufe (rang, prozesse, gross, offen) VALUES (?, ?, ?, ?)", (zeit, prozesse, int(offen > 0), offen)).lastrowid
        halter = _sperren(_halt(ordner, nummer))
        if halter is None:
            raise OSError(f"kernbudget: Haltedatei {nummer} ist fremd gesperrt")
    return nummer, halter


def _geschrumpft(db):
    """S-1716: Nummern der Läufe, die unabhängig von ihren jetzigen Plätzen zur großen Spur gehören: mit mehr als einem Prozess gestartet und
    Plätze zurückgegeben, oder (S-1718) einzeln startend."""
    return frozenset(nummer for nummer, in db.execute("SELECT nummer FROM laeufe WHERE gross = 1"))


def _offen(db):
    """S-1718: {Nummer: Plätze, die diesem Lauf noch fehlen}."""
    return dict(db.execute("SELECT nummer, offen FROM laeufe WHERE offen > 0"))


def _darf(staende, nummer, prozesse, grenze, geschrumpft=frozenset(), offen=None):
    """Ob der Lauf `nummer` jetzt `prozesse` Plätze (dazu) bekommen darf; `staende` aus `_staende`, in Reihenfolge der Anforderung. `geschrumpft` (S-1716):
    Läufe, die unabhängig von ihren jetzigen Plätzen zur großen Spur gehören. `offen` (S-1718): Läufe, denen Plätze fehlen; laufende warten auf je einen."""
    offen = offen or {}
    belegt = sum(n for _, n, laeuft in staende if laeuft)
    if belegt and belegt + prozesse > grenze:
        return False
    wartend = [(eintrag, 1 if laeuft else n) for eintrag, n, laeuft in staende if not laeuft or eintrag in offen]
    if grenze < SPUREN_AB:
        return wartend[0][0] == nummer

    def gross(eintrag, n):
        return n > 1 or eintrag in geschrumpft

    klein = not gross(nummer, prozesse)
    if next(eintrag for eintrag, n in wartend if gross(eintrag, n) != klein) != nummer:
        return False
    if not klein:
        grosse = sum(n for eintrag, n, laeuft in staende if laeuft and gross(eintrag, n))
        return not grosse or grosse + prozesse <= grenze - RESERVE
    for eintrag, n in wartend:
        if eintrag == nummer:
            break
        if n > grenze - RESERVE:  # er bekäme sonst nie seine Plätze
            return False
    kleine = sum(1 for eintrag, n, laeuft in staende if laeuft and not gross(eintrag, n))
    return kleine < RESERVE or not any(gross(eintrag, n) for eintrag, n in wartend)


def _versuchen(ordner, nummer, prozesse, grenze, zeit=None):
    with _gesperrt(ordner) as db:
        if zeit is not None:  # S-1714: der Vorrang hat gewechselt
            db.execute("UPDATE laeufe SET rang = ? WHERE nummer = ?", (zeit, nummer))
        if not _darf(_staende(ordner, db), nummer, prozesse, grenze, _geschrumpft(db), _offen(db)):
            return False
        db.execute("UPDATE laeufe SET laeuft = 1 WHERE nummer = ?", (nummer,))
    return True


def _dazu(ordner, nummer, offen, grenze, zeit=None):
    """S-1718: ein Platz mehr für den laufenden Lauf `nummer`, dem `offen` Plätze fehlen; False, wenn jetzt keiner für ihn frei ist."""
    with _gesperrt(ordner) as db:
        if zeit is not None:
            db.execute("UPDATE laeufe SET rang = ? WHERE nummer = ?", (zeit, nummer))
        db.execute("UPDATE laeufe SET offen = ? WHERE nummer = ?", (offen, nummer))
        if not _darf(_staende(ordner, db), nummer, 1, grenze, _geschrumpft(db), _offen(db)):
            return False
        db.execute("UPDATE laeufe SET prozesse = prozesse + 1, offen = offen - 1 WHERE nummer = ?", (nummer,))
    return True


def sofort(prozesse, angefordert, zugesagt=(), m=None, vorrang=False):
    """S-1709: Dürfte ein Lauf mit `prozesse` Prozessen und dieser Anforderungszeit jetzt ohne Warten starten? `zugesagt`: Prozesszahlen der Läufe, die
    schon nach Main gehen, ihr Budget aber noch nicht halten; sie gelten als laufend. Belegt nichts: Die Probezeile entsteht und vergeht in derselben
    exklusiven Transaktion, kein anderer sieht sie. Dieselbe Regel wie beim Start ohne `einzeln` (`_darf`)."""
    ordner, grenze = _ordner(), budget(m)
    zeit = _schluessel(angefordert or kern.jetzt_iso(), vorrang)
    with _gesperrt(ordner) as db:
        _staende(ordner, db)  # verwaiste Zeilen zuerst weg
        nummer = db.execute("INSERT INTO laeufe (rang, prozesse) VALUES (?, ?)", (zeit, prozesse)).lastrowid
        halter = _sperren(_halt(ordner, nummer))
        if halter is None:
            raise OSError(f"kernbudget: Haltedatei {nummer} ist fremd gesperrt")
        try:  # die eigene Zeile liest `_staende` als lebend, weil ihre Haltedatei gesperrt ist
            staende = [(0, n, 1) for n in zugesagt] + _staende(ordner, db)
            darf = _darf(staende, nummer, prozesse, grenze, _geschrumpft(db), _offen(db))
            db.execute("DELETE FROM laeufe WHERE nummer = ?", (nummer,))
        finally:
            halter.close()
            _halt(ordner, nummer).unlink(missing_ok=True)
    return darf


class Belegung:
    """S-1716: die Plätze eines laufenden Laufs, aus jedem Thread. S-1718: `prozesse` hält er, `offen` fehlen ihm noch; `platz` gibt jedem Testprozess
    seinen Platz. `gewartet`: Sekunden, um die das Warten auf Plätze den laufenden Lauf verzögert hat (trägt `parallel_suite.laufen` ein)."""

    def __init__(self, ordner, nummer, prozesse, offen=0, grenze=0, angefordert="", frage=None, vorne=False):
        self.ordner, self.nummer, self.prozesse = ordner, nummer, prozesse
        self.offen, self.grenze, self.genutzt, self.gewartet = offen, grenze, 0, 0.0
        self.angefordert, self.frage, self.vorne, self._gefragt = angefordert, frage, vorne, time.monotonic()
        self._schloss = threading.Lock()

    def _schreiben(self, prozesse, offen):
        """Lässt sich das nicht schreiben, bleiben die Plätze belegt: zu viel ist sicher, zu wenig nie."""
        try:
            with _gesperrt(self.ordner) as db:  # rechts stehen die alten Werte
                db.execute("UPDATE laeufe SET gross = MAX(gross, prozesse > 1), prozesse = ?, offen = ? WHERE nummer = ?", (prozesse, offen, self.nummer))
        except (sqlite3.Error, OSError):
            return
        self.prozesse, self.offen = prozesse, offen

    def verringern(self, prozesse):
        """Hält und fordert zusammen noch höchstens `prozesse` Plätze."""
        with self._schloss:
            gesamt = min(self.prozesse + self.offen, max(0, prozesse))
            neu = min(self.prozesse, gesamt)
            if (neu, gesamt - neu) != (self.prozesse, self.offen):
                self._schreiben(neu, gesamt - neu)

    def _nehmen(self, abbruch):
        """Ein Platz für einen Testprozess: ein gehaltener, ungenutzter, sonst ein neuer. Liefert die Wartezeit, None bei `abbruch()`."""
        beginn, gewartet = time.monotonic(), 0.0
        while True:
            with self._schloss:
                if self.prozesse > self.genutzt:
                    self.genutzt += 1
                    return gewartet
                zeit = None
                if self.frage and time.monotonic() - self._gefragt >= VORRANG_S:  # S-1714: auch mitten im Lauf
                    self._gefragt, neu = time.monotonic(), bool(self.frage())
                    if neu != self.vorne:
                        self.vorne, zeit = neu, _schluessel(self.angefordert, neu)
                self.offen = max(1, self.offen)
                if _dazu(self.ordner, self.nummer, self.offen, self.grenze, zeit):
                    self.prozesse, self.offen, self.genutzt = self.prozesse + 1, self.offen - 1, self.genutzt + 1
                    return gewartet
            if kern.stop_aktiv():
                raise kern.Verweigert("stop")
            if abbruch is not None and abbruch():
                return None
            time.sleep(TAKT_S)
            gewartet = time.monotonic() - beginn

    @contextlib.contextmanager
    def platz(self, behalten=False, abbruch=None):
        """S-1718: der Platz eines Testprozesses für die Dauer des Blocks. Liefert die Wartezeit in Sekunden (ohne Warten genau 0), None, wenn `abbruch()`
        das Warten beendet hat (dann ohne Platz: nichts starten). Am Ende geht der Platz zurück ins Budget, wer früher angefordert hat, bekommt ihn zuerst.
        Den letzten behält der Lauf, solange ihm Plätze fehlen oder `behalten` (eine weitere Phase folgt)."""
        gewartet = self._nehmen(abbruch)
        if gewartet is None:
            yield None
            return
        try:
            yield gewartet
        finally:
            with self._schloss:
                self.genutzt -= 1
                if self.prozesse > 1 or not (self.offen or behalten):
                    self._schreiben(self.prozesse - 1, self.offen)
                elif self.offen:  # der behaltene Platz dient einem wartenden Prozess
                    self._schreiben(self.prozesse, self.offen - 1)


def aktuell():
    """Die `Belegung` des Blocks `belegen`, in dem dieser Thread gerade ist, sonst None."""
    return getattr(_lokal, "belegung", None)


@contextlib.contextmanager
def belegen(prozesse, m=None):
    """Wartet, bis `prozesse` Testprozesse ins Budget passen, und hält sie für die Dauer des Blocks. Liefert die Wartezeit in Sekunden, ohne Warten genau 0.
    In `einzeln()` wartet es nur auf den ersten Platz (S-1718)."""
    ordner, grenze = _ordner(), budget(m)
    angefordert, frage = getattr(_lokal, "rang", "") or kern.jetzt_iso(), getattr(_lokal, "vorrang", None)
    vorne = bool(frage and frage())
    offen = prozesse - 1 if getattr(_lokal, "einzeln", False) and prozesse > 1 else 0
    jetzt = prozesse - offen
    nummer, halter = _anstellen(ordner, jetzt, _schluessel(angefordert, vorne), offen)
    try:
        gewartet, beginn = 0.0, time.monotonic()
        gefragt, zeit = beginn, None
        melden = getattr(_lokal, "wartet", None) if aktuell() is None else None  # S-1699: wer schon Plätze hält, läuft
        try:
            while not _versuchen(ordner, nummer, jetzt, grenze, zeit):
                if melden:
                    melden(True)
                if kern.stop_aktiv():
                    raise kern.Verweigert("stop")
                time.sleep(TAKT_S)
                gewartet, zeit = time.monotonic() - beginn, None
                if frage and time.monotonic() - gefragt >= VORRANG_S:
                    gefragt, neu = time.monotonic(), bool(frage())
                    if neu != vorne:
                        vorne, zeit = neu, _schluessel(angefordert, neu)
        finally:
            if melden:
                melden(False)
        aussen, _lokal.belegung = aktuell(), Belegung(ordner, nummer, jetzt, offen, grenze, angefordert, frage, vorne)
        try:
            yield gewartet
        finally:
            _lokal.belegung = aussen
    finally:
        try:
            with _gesperrt(ordner) as db:
                db.execute("DELETE FROM laeufe WHERE nummer = ?", (nummer,))
                halter.close()
                _halt(ordner, nummer).unlink(missing_ok=True)
        finally:
            halter.close()  # auch wenn stand.db nicht erreichbar ist: Die Zeile gilt dann als verwaist
