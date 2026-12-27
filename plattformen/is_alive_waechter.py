"""S-405 (G-59, H-18; Z-38 A-k20): Is-alive, der Wächter außerhalb des Takts. Wer alle Stories prüft, kann selbst ausfallen. Darum schreibt Is-alive nach jedem
vollständigen Durchgang einen Herzschlag (`laufzeit/is-alive-herzschlag.json`), und `./firma waechter` prüft dessen Alter, gestartet von einem eigenen Dienst
(bootstrap/vorlagen/de.coaseai.firma.waechter.plist), nie vom Takt.

Ist der Herzschlag älter als `schwellen.herzschlag_max_min`, fehlt er oder ist er unlesbar, meldet der Wächter mit Absender `plattform` an `waechter.an` aus
`is_alive.json`, einmal je veraltetem Herzschlag; ein frischer Herzschlag beginnt neu. Während STOP meldet er nichts: Den Takt hat dann ein Mensch angehalten.
Checked by: `pruefen`; tests/test_is_alive_eskalation.py.
"""
import json

import bus
import is_alive
import kern

DATEI = "is-alive-herzschlag.json"
MARKE = "waechter:herzschlag"  # in `takt_versuche`; zustand: der gemeldete Herzschlag
VORGANG = "is-alive-waechter"
ABSENDER = "plattform"


def herzschlag_datei():
    return kern.laufzeit() / DATEI


def herzschlag_schreiben():
    kern.json_schreiben(herzschlag_datei(), {"herzschlag": kern.jetzt_iso()})


def herzschlag_lesen():
    """Der Zeitpunkt als Text, '' ohne lesbare Datei."""
    try:
        wert = json.loads(herzschlag_datei().read_text(encoding="utf-8"))["herzschlag"]
    except (OSError, ValueError, KeyError, TypeError):
        return ""
    return wert if isinstance(wert, str) else ""


def _alter_min(herzschlag):
    """Alter in Minuten, None ohne lesbaren Zeitpunkt."""
    try:
        return (kern.jetzt() - kern.zeit_lesen(herzschlag)).total_seconds() / 60
    except kern.Verweigert:
        return None


@kern.antwortet
def pruefen(daten=None):
    """Ein Blick auf den Herzschlag. Liefert {stand: frisch | veraltet | stop, herzschlag, alter_min, schwelle_min, gemeldet}."""
    daten = daten or is_alive.laden()
    schwelle = daten["schwellen"]["herzschlag_max_min"]
    herzschlag = herzschlag_lesen()
    alter = _alter_min(herzschlag)
    ergebnis = {"herzschlag": herzschlag, "alter_min": None if alter is None else round(alter, 1), "schwelle_min": schwelle, "gemeldet": False}
    if kern.stop_aktiv():
        return {"stand": "stop"} | ergebnis
    with kern.transaktion() as db:
        # Ein Herzschlag weit in der Zukunft ist nicht frisch, sonst verdeckte eine verstellte Uhr den Ausfall.
        if alter is not None and -schwelle <= alter <= schwelle:
            db.execute("DELETE FROM takt_versuche WHERE schluessel = ?", (MARKE,))
            return {"stand": "frisch"} | ergebnis
        gemeldet = db.execute("SELECT zustand FROM takt_versuche WHERE schluessel = ?", (MARKE,)).fetchone()
        if gemeldet and gemeldet["zustand"] == herzschlag:
            return {"stand": "veraltet"} | ergebnis
        regel = daten["waechter"]
        seit = f"Der letzte Herzschlag ist von {herzschlag}" if alter is not None else "Es gibt keinen lesbaren Herzschlag"
        text = (f"Wächter: Is-alive prüft die Stories nicht mehr. {seit} (Schwelle {schwelle} min). Prüfe den Takt: ./firma status und sein Log; "
                "stehende Stories werden bis dahin weder geweckt noch eskaliert.")
        nachricht = bus.plattform_senden(db, ABSENDER, regel["an"], regel["code"], VORGANG, text)
        db.execute("INSERT OR REPLACE INTO takt_versuche (schluessel, zustand, anzahl, gemeldet) VALUES (?, ?, 0, 0)", (MARKE, herzschlag))
        kern.nachweis("isalive.waechter_meldung", {"herzschlag": herzschlag, "schwelle_min": schwelle, "an": regel["an"], "nachricht": nachricht},
                      akteur="waechter", db=db)
    return {"stand": "veraltet"} | ergebnis | {"gemeldet": True, "an": regel["an"]}
