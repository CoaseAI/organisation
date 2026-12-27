"""Probefirma (SV-22): Testclient, Fixture und Stubs für die Messung aller Teile ohne Menschen.

Die Probefirma kennt keinen Gründer und keinen Architekten: Keines ihrer Kriterien wird von ihnen gemessen, und ihre Reviews gibt ein Stub ohne eigene
Identität. Der Testclient trägt die einzige Identität, die die Probefirma selbst hat: einen reservierten Namen und einen eigenen ed25519-Schlüssel (S-450,
SV-22 nach A-k4). Er handelt nur unter diesem Namen, nie unter einem Mensch-Konto. Kein Netz, kein claude-Programm.
Checked by: tests/test_probefirma.py, tests/test_probefirma_durchlauf.py."""
import os
import sys
import threading
from pathlib import Path

PLATTFORMEN_ORDNER = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PLATTFORMEN_ORDNER))

import kern

TESTCLIENT = kern.TESTCLIENT_NAME  # Identität des Testclients; nie eine Rolle der Firma (kern.RESERVIERTE_NAMEN)
MENSCHLICHE_MESSER = ("Architekt", "Gründer")  # Werte von `misst`, die in der Fixture nie vorkommen
MENSCHLICHE_AKTEURE = (*kern.MENSCHEN, "unternehmensarchitekt")  # Akteure, die ein Durchlauf der Probefirma nie hat


def fixture():
    """Das Beispielziel der Probefirma mit seinen Kriterien. Gemessen wird von Plattform, Prüfzelle, T-PO oder T-UT, nie vom Architekten oder Gründer."""
    return {
        "firma": "probefirma",
        "ziel": {"id": "PZ-1", "was": "Beispielprodukt enthält HALLO.md", "kriterien": [
            {"schluessel": "k1", "pruefart": "test", "misst": "Plattform", "messbar": "HALLO.md vorhanden"},
            # S-482 (E1-e3, Entscheidung 079): k2 und k3 neu geschnitten, vorher urteil mit misst Prüfzelle bzw. T-PO; jetzt mechanisch wie k1, belegt durch
            # den grünen Prüflauf jeder Story mit demselben Paar (Prüfart, Prüfung).
            {"schluessel": "k2", "pruefart": "test", "misst": "Plattform", "messbar": "HALLO.md nennt den Zweck in einem Satz"},
            {"schluessel": "k3", "pruefart": "test", "misst": "Plattform", "messbar": "Abnahmenotiz liegt vor"},
        ]},
        "feature": {"id": "PF-1", "parent": "PZ-1", "kriterien": [{"schluessel": "f1", "pruefart": "urteil", "misst": "T-PO", "messbar": "Story abgenommen"}]},
        "story": {"id": "PS-1", "parent": "PF-1", "kriterien": [{"schluessel": "s1", "pruefart": "test", "misst": "Plattform", "messbar": "Test grün"}]},
        "beispielprodukt": "beispiel",
        # S-480 (k1-Stubs): die feste Antwort jeder Agentenrolle, die im Durchlauf handelt. Kein Schritt der Probefirma fragt ein Modell. Der Architekt und ein
        # Planprüfer stehen nicht hier: Der eine handelt im Durchlauf nie (A-k1), für den anderen hat die Plattform kein Verb.
        "antworten": {
            "Stab": {"planantrag": "Vorlage vollständig"},
            "E-PO": {"abnahme": "erfuellt"}, "T-PO": {"abnahme": "erfuellt"}, "T-AM": {"team_pruefung": "ok"},
            "T-UT": {"bericht": "HALLO.md geschrieben"}, "Prüfzelle": {"aussen_pruefung": "ok"},
        },
    }


def alle_kriterien(daten):
    return [k for ebene in ("ziel", "feature", "story") for k in daten.get(ebene, {}).get("kriterien", [])]


def zaehle_menschliche_messer(daten):
    """Anzahl der Kriterien mit `misst` Architekt oder Gründer."""
    return sum(1 for k in alle_kriterien(daten) if k.get("misst") in MENSCHLICHE_MESSER)


def zaehle_menschliche_handlungen(handlungen):
    """Anzahl der Handlungen (Einträge mit `akteur`), deren Akteur ein Mensch oder der Architekt ist."""
    return sum(1 for h in handlungen if h.get("akteur") in MENSCHLICHE_AKTEURE)


# S-727 Nachbesserung, Befund 1: je Akteurspalte ab der zweiten ein Merkmal, das die Handlung unabhängig von Akteur und Herkunft belegt (SQL-Bedingung an
# die Zeile). Gesetzt von denselben Schreibstellen: freigabe._beschliessen und backlog (entschieden), dauerauftrag/vollmacht (widerrufen), planung.go_vorab
# (go_vorab_ts), planung.go_vorab_widerrufen[_architekt] (go_vorab_widerruf_ts), planung.freigeben (die Freigabe der Planung ist erteilt), Zurückstellungen
# (eine Zeile in kriterium_zurueckgestellt; ohne Zeile leert planpruefung die Spalten).
GESCHEHEN = {
    ("freigaben", "akteur"): "COALESCE(entschieden, '') != ''",
    ("dauerauftraege", "widerruf_akteur"): "COALESCE(widerrufen, '') != ''",
    ("planungen", "go_vorab_akteur"): "COALESCE(go_vorab_ts, '') != ''",
    ("planungen", "go_vorab_widerruf_akteur"): "COALESCE(go_vorab_widerruf_ts, '') != ''",
    ("planungen", "planfreigabe_akteur"): "EXISTS (SELECT 1 FROM freigaben f WHERE f.id = planungen.freigabe AND f.status = 'erteilt')",
    ("planungen", "zurueckstellung_akteur"): "EXISTS (SELECT 1 FROM kriterium_zurueckgestellt z WHERE z.planung = planungen.id)",
}
OHNE_MERKMAL = {("planungen", "fortschreibung_akteur")}  # kein Schreibweg (fachtabellen.json, `_ohne_schreibweg`), also auch kein Merkmal


def eintraege_ohne_herkunft_oder_akteur(kette, db):
    """S-727 (Z-38 A-k12, F-128): Prüfung auf der Probefirma, dass kein Eintrag ohne Herkunft oder Akteur ist. Liefert {nachweis, fachtabellen, befunde}:
    die Zahl der geprüften Einträge je Quelle und je Lücke ein Befund. Rot heißt: `befunde` nicht leer.
    - Nachweiskette (`kette`, Zeilen wie `kern.nachweise_lesen`): jede Zeile; Akteur ist `agent`, Herkunft `herkunft`. Befund `nachweis:<seq>:akteur` bzw.
      `nachweis:<seq>:herkunft`.
    - Fachtabellen (`fachtabellen.tabellen()`, Datenbank `db`): je Zeile die erste Akteurspalte der Tabelle (sie schreibt das Einfügen, also jede Zeile) und
      jede weitere Akteurspalte, deren Handlung geschehen ist: Das belegt das Merkmal aus `GESCHEHEN` unabhängig von Akteur und Herkunft (Befund 1), oder
      Akteur oder Herkunft ist gesetzt. Ohne Merkmal und mit beiden leer: noch nicht geschehen. Befund `<tabelle>:<rowid>:<spalte>` für die leere Spalte.
    - Leer ist auch Leerraum und die Marke des Altbestands (`alt`), die nur die Migration setzt: Die Probefirma hat keinen Altbestand.
    - Ohne einen einzigen geprüften Eintrag ist die Prüfung rot (`keine_eintraege`)."""
    import fachtabellen

    alt = fachtabellen._daten()["herkunft"]["altbestand"]

    def leer(wert):
        return not isinstance(wert, str) or not wert.strip() or wert == alt

    befunde, gezaehlt = [], {"nachweis": 0, "fachtabellen": 0}
    for eintrag in kette:
        gezaehlt["nachweis"] += 1
        if not isinstance(eintrag, dict):
            befunde.append("nachweis:?:unlesbar")
            continue
        seq = eintrag.get("seq", "?")
        if leer(eintrag.get("agent")):
            befunde.append(f"nachweis:{seq}:akteur")
        if leer(eintrag.get("herkunft")):
            befunde.append(f"nachweis:{seq}:herkunft")
    for tabelle, felder in fachtabellen.tabellen().items():
        spalten = list(felder)
        for zeile in db.execute(f"SELECT rowid AS _zeile, * FROM {tabelle} ORDER BY rowid"):
            for nummer, spalte in enumerate(spalten):
                herkunft = fachtabellen.herkunftsspalte(spalte)
                if nummer and not zeile[spalte] and not zeile[herkunft] and not _geschehen(db, tabelle, spalte, zeile["_zeile"]):
                    continue
                gezaehlt["fachtabellen"] += 1
                befunde += [f"{tabelle}:{zeile['_zeile']}:{name}" for name in (spalte, herkunft) if leer(zeile[name])]
    if not gezaehlt["nachweis"] + gezaehlt["fachtabellen"]:
        befunde.append("keine_eintraege")
    return {**gezaehlt, "befunde": befunde}


def _geschehen(db, tabelle, spalte, zeile):
    """Belegt das Merkmal aus `GESCHEHEN` die Handlung der Spalte in Zeile `zeile` (rowid)? Ohne Merkmal False."""
    bedingung = GESCHEHEN.get((tabelle, spalte))
    return bool(bedingung) and db.execute(f"SELECT 1 FROM {tabelle} WHERE rowid = ? AND ({bedingung})", (zeile,)).fetchone() is not None


def _utc_tag(text):
    """UTC-Tag eines Zeitpunkts (ohne Zone gilt UTC), None, wenn er unlesbar ist. Eigene Rechnung, unabhängig von `tagesprotokoll`."""
    from datetime import datetime, timezone
    try:
        wert = datetime.fromisoformat(text)
    except (TypeError, ValueError):
        return None
    return (wert if wert.tzinfo else wert.replace(tzinfo=timezone.utc)).astimezone(timezone.utc).date().isoformat()


def tagesprotokoll_befunde(db, tag, daten=None):
    """S-727 (Z-38 A-k12, F-128): Prüfung des Tagesprotokolls eines Probefirma-Tags (UTC). `daten` ist das Protokoll (`tagesprotokoll.protokoll`), ohne
    Angabe rechnet es die Prüfung selbst. Liefert die Befunde, leer heißt grün:
    - `tag_ohne_lauf`: Am Tag endet kein Lauf (Tag eines Laufs: sein Ende, ohne Ende sein Start, nach UTC).
    - `bereich_fehlt:<b>`, `feld_fehlt:<b>:<feld>`, `wert_ungueltig:<b>:<feld>`: Jede Einheit des Modells, der Stab und jede Einheit eines Laufs des Tags stehen
      mit Läufen, Kosten und Wartezeit da, jede Zahl endlich und nicht negativ.
    - `laeufe:<b>: …`, `kosten:<b>: …`, `summe_laeufe: …`, `summe_kosten: …`: Läufe und Kosten je Bereich und in der Summe gleich der eigenen Rechnung über die
      Tabelle `laeufe`; die Summe der Kosten ist so gleich der Summe über die Läufe des Tags.
    - dazu jede Abweichung, die `tagesprotokoll.abweichungen` selbst meldet."""
    import math
    import tagesprotokoll

    daten = tagesprotokoll.protokoll(db, tag) if daten is None else daten
    befunde = []

    def bereich(einheit):
        return tagesprotokoll.STAB if einheit == tagesprotokoll.STAB_EINHEIT else (einheit or tagesprotokoll.OHNE_EINHEIT)

    soll = {}
    for zeile in db.execute("SELECT run, einheit, start, ende, kosten_usd FROM laeufe ORDER BY run"):
        lauf_tag = _utc_tag(zeile["ende"] or zeile["start"])
        if lauf_tag is None:
            befunde.append(f"lauf_zeit_unlesbar:{zeile['run']}")
        elif lauf_tag == tag:
            soll.setdefault(bereich(zeile["einheit"]), []).append(zeile["kosten_usd"] or 0.0)
    if not soll:
        befunde.append("tag_ohne_lauf")
    last = daten.get("last") if isinstance(daten.get("last"), dict) else {}
    pflicht = {tagesprotokoll.STAB, *(bereich(e) for e in kern.modell()["units"]), *soll}
    for name in sorted(pflicht | set(last)):
        posten = last.get(name)
        if not isinstance(posten, dict):
            befunde.append(f"bereich_fehlt:{name}")
            continue
        for feld in ("laeufe", "kosten_usd", "wartezeit_h"):
            wert = posten.get(feld)
            if feld not in posten:
                befunde.append(f"feld_fehlt:{name}:{feld}")
            elif isinstance(wert, bool) or not isinstance(wert, (int, float)) or not math.isfinite(wert) or wert < 0:
                befunde.append(f"wert_ungueltig:{name}:{feld}")
        kosten = math.fsum(soll.get(name, []))
        if posten.get("laeufe") != len(soll.get(name, [])):
            befunde.append(f"laeufe:{name}: {posten.get('laeufe')} statt {len(soll.get(name, []))}")
        ist = posten.get("kosten_usd")
        if _zahl(ist) and not math.isclose(ist, kosten, rel_tol=0.0, abs_tol=tagesprotokoll.TOLERANZ_USD):
            befunde.append(f"kosten:{name}: {ist:.6f} USD statt {kosten:.6f} USD")
    alle = [k for liste in soll.values() for k in liste]
    summe = daten.get("summe") if isinstance(daten.get("summe"), dict) else {}
    if summe.get("laeufe") != len(alle):
        befunde.append(f"summe_laeufe: {summe.get('laeufe')} statt {len(alle)}")
    ist = summe.get("kosten_usd")
    if not _zahl(ist):
        befunde.append("summe_kosten: fehlt")
    elif not math.isclose(ist, math.fsum(alle), rel_tol=0.0, abs_tol=tagesprotokoll.TOLERANZ_USD):
        befunde.append(f"summe_kosten: {ist:.6f} USD statt {math.fsum(alle):.6f} USD")
    try:  # die eigene Rechnung des Moduls; ein Protokoll in fremder Form hat oben schon Befunde
        befunde += tagesprotokoll.abweichungen(db, daten)
    except (KeyError, TypeError, AttributeError, ValueError):
        befunde.append("abweichungen_unlesbar")
    return befunde


def _zahl(wert):
    return isinstance(wert, (int, float)) and not isinstance(wert, bool)


_SCHREIBEN = os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND
_ZUGRIFFE = []  # das laufende Zählwerk, höchstens eins; leer heißt: der Haken tut nichts
_HAKEN = []
# Audit-Ereignis: (Stellen der geschriebenen Pfade, Stellen von dir_fd)
_PFADE = {"os.rename": ((0, 1), (2, 3)), "os.remove": ((0,), (1,)), "os.rmdir": ((0,), (1,)), "os.mkdir": ((0,), (2,)), "os.link": ((1,), (2, 3)),
          "os.symlink": ((1,), (2,)), "os.truncate": ((0,), ())}


def _haken(ereignis, argumente):
    if not _ZUGRIFFE:
        return
    zaehler = _ZUGRIFFE[-1]
    if threading.get_ident() in zaehler.fremde:
        return
    if ereignis == "open" and isinstance(argumente[0], (str, bytes, os.PathLike)):
        zaehler.merken(os.fsdecode(argumente[0]), bool((argumente[2] or 0) & _SCHREIBEN))
    elif ereignis == "sqlite3.connect" and isinstance(argumente[0], (str, bytes, os.PathLike)):
        zaehler.merken(os.fsdecode(argumente[0]), True)
    elif ereignis in _PFADE:
        stellen, ordner = _PFADE[ereignis]
        if all(argumente[i] in (-1, None) for i in ordner):  # mit dir_fd ist der Pfad relativ zu einem offenen Ordner und hier nicht auflösbar
            for i in stellen:
                if isinstance(argumente[i], (str, bytes, os.PathLike)):
                    zaehler.merken(os.fsdecode(argumente[i]), True)
    elif ereignis == "subprocess.Popen":
        zaehler.prozesse.append(os.path.basename(os.fsdecode(argumente[0])) if argumente[0] else "")


class Zugriffe:
    """S-481 (k1-Negativ): Zählt die Dateizugriffe (öffnen, SQLite verbinden, umbenennen, löschen, anlegen, verknüpfen, kürzen) über den Audit-Haken von Python, in
    diesem Faden und in jedem, der während der Zählung entsteht. Eine SQLite-Verbindung gilt als Schreibzugriff. `prozesse` nennt die gestarteten Programme.
    Nicht gezählt: was ein Unterprozess selbst tut, Zugriffe über `dir_fd`, Geräte (`/dev/`) und Python-Bytecode (`__pycache__`)."""

    def __init__(self):
        self.alle, self.schreibend, self.prozesse = [], [], []
        self.fremde = {t.ident for t in threading.enumerate()} - {threading.get_ident()}

    def merken(self, pfad, schreibt):
        if pfad == ":memory:" or pfad.startswith("/dev/") or "__pycache__" in pfad:
            return
        if pfad.startswith("file:"):
            pfad = pfad[len("file:"):].split("?", 1)[0]
        pfad = os.path.realpath(pfad)
        self.alle.append(pfad)
        if schreibt:
            self.schreibend.append(pfad)

    @staticmethod
    def _in(pfad, ordner):
        wurzel = os.path.realpath(ordner)
        return pfad == wurzel or pfad.startswith(wurzel + os.sep)

    def unter(self, ordner):
        return [p for p in self.alle if self._in(p, ordner)]

    def schreibend_ausserhalb(self, ordner):
        return [p for p in self.schreibend if not self._in(p, ordner)]

    def __enter__(self):
        if not _HAKEN:  # ein Audit-Haken lässt sich nicht entfernen, darum genau einer je Prozess
            sys.addaudithook(_haken)
            _HAKEN.append(True)
        _ZUGRIFFE.append(self)
        return self

    def __exit__(self, *_):
        _ZUGRIFFE.remove(self)


class StubRolle:
    """Eine Agentenrolle der Probefirma mit fester Antwort aus der Fixture (k1-Stubs): dieselbe Frage, dieselbe Antwort, kein Modell. Eine Rolle oder ein Schritt
    ohne Antwort wird verweigert, nie erfunden. Der Stub handelt nicht: Das Verb ruft der Durchlauf unter der Identität der Rolle."""

    def __init__(self, rolle, daten=None):
        antworten = (fixture() if daten is None else daten).get("antworten", {})
        if rolle not in antworten:
            raise kern.Verweigert("stub_rolle_unbekannt", rolle=rolle)
        self.rolle = rolle
        self._antworten = dict(antworten[rolle])
        self.verwendet = []  # die Schritte, zu denen der Durchlauf die Antwort geholt hat

    def antwort(self, schritt):
        if schritt not in self._antworten:
            raise kern.Verweigert("stub_antwort_fehlt", rolle=self.rolle, schritt=schritt)
        self.verwendet.append(schritt)
        return self._antworten[schritt]


class StubFachreviewer:
    """Gibt Reviews ohne eigene Identität: `identitaet` ist None, das Ergebnis trägt keinen Akteur außer dem Testclient als Veranlasser."""
    identitaet = None

    def __init__(self, ergebnis="ok"):
        self.ergebnis = ergebnis
        self.reviews = []

    def review(self, eintrag_id, regel):
        eintrag = {"eintrag": eintrag_id, "review": regel, "ergebnis": self.ergebnis, "akteur": None}
        self.reviews.append(eintrag)
        return eintrag


def ist_mensch_konto(name):
    """Meint `name` ein Mensch-Konto? Die Menschen aus `kern.MENSCHEN` und alles mit `mensch` oder `mensch:…`, ohne Rücksicht auf Schreibung und Leerraum."""
    gefaltet = str(name).strip().casefold()
    return gefaltet in kern.MENSCHEN or gefaltet.split(":", 1)[0].strip() == "mensch"


class Testclient:
    """Die einzige Identität der Probefirma. Führt Handlungen aus und hält sie fest, damit ein Durchlauf gezählt werden kann.
    Er belegt sich mit einem eigenen ed25519-Schlüssel: Jede Instanz erzeugt ihren im Speicher, der private verlässt sie nie. `cryptography` wird erst beim
    ersten Gebrauch des Schlüssels geladen (E-13: nur in der Prüfumgebung vorhanden)."""
    identitaet = TESTCLIENT

    def __init__(self):
        self.handlungen = []
        self._privat = None

    def _schluessel(self):
        if self._privat is None:
            from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
            self._privat = Ed25519PrivateKey.generate()
        return self._privat

    @property
    def oeffentlich(self):
        """Der öffentliche Schlüssel als 64 Hex-Zeichen, so wie ihn `aussen.arbeitsplatz_erteilen_mensch` annimmt."""
        from cryptography.hazmat.primitives import serialization
        return self._schluessel().public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw).hex()

    def signiere(self, aussenschritt_id, paket_sha256):
        """Signatur über Schritt-Kennung und sha256 in der Form der Plattform (`aussen.signatur_nachricht`), 128 Hex-Zeichen."""
        import aussen
        return self._schluessel().sign(aussen.signatur_nachricht(aussenschritt_id, paket_sha256)).hex()

    def handeln(self, name, akteur=None, **daten):
        """Hält eine Handlung unter der eigenen Identität fest. Ein genannter `akteur` muss genau sie sein: Ein Mensch-Konto wird als Verwechslung
        verweigert, jede andere Identität als fremd. Verweigert wird vor dem Festhalten."""
        if akteur is not None and akteur != self.identitaet:
            raise kern.Verweigert("verwechslung_mensch_konto" if ist_mensch_konto(akteur) else "identitaet_fremd", erwartet=self.identitaet)
        eintrag = {"name": name, "akteur": self.identitaet, **daten}
        self.handlungen.append(eintrag)
        return eintrag

    def menschliche_handlungen(self):
        return zaehle_menschliche_handlungen(self.handlungen)
