"""Übergangstabellen 2 (Außenschritte, Freigaben, Termine) als Daten laden und abfragen (Datei uebergaenge_warten.json)."""
import json
from pathlib import Path

DATEI = Path(__file__).with_name("uebergaenge_warten.json")
REAKTIONEN = ("wecken", "eskalieren")
# RS-10 (S-735-E1): Feld `empfaenger` je Zustand mit warten true. `wartender`: der Wartende aus `menschwarten.liste` (Bediener, Entscheider, Teilnehmer).
EMPFAENGER = ("wartender",)
# RS-10: `naechste_stelle` je Wartendem, gültig bei bei_ablauf eskalieren. `Stab`: Eskalation an den Stab; `zweite_meldung`: eine zweite Meldung an den
# Wartenden selbst; `offen` (oder kein Eintrag): keine Stelle belegt, REFUSED empfaenger_fehlt. S-765 (Gruender 11.12.2026, F7): ausgeliefert hat auch das
# Sparring die Stelle `Stab`; je Gegenstand und Stelle geht genau eine Nachricht (`takt._wartefrist_senden`).
NAECHSTE_STELLE = "naechste_stelle"
STELLE_STAB = "Stab"
STELLE_ZWEITE_MELDUNG = "zweite_meldung"
STELLE_OFFEN = "offen"
# S-763 (Nachbesserung A-k21, AS-362, BF-397; H-17): nächste Stelle für den Wartezustand wartet_mensch von Story, Ziel und Planung, je Wartendem, gültig bei
# bei_ablauf eskalieren. Eigene Tabelle neben `naechste_stelle`, die für Außenschritte, Freigaben und Termine gilt: Für wartet_mensch ist der Stab nie die
# nächste Stelle (S-733, D-6). Werte sind nur die Menschen der Geschäftsführung, ungleich dem Wartenden; alles andere ist keine Stelle (empfaenger_fehlt).
NAECHSTE_STELLE_WARTET_MENSCH = "naechste_stelle_wartet_mensch"
WARTENDE_MENSCHEN = ("gruender", "sparring")


class UebergangVerweigert(Exception):
    pass


def laden():
    return json.loads(DATEI.read_text(encoding="utf-8"))


def tabelle(name):
    return laden()["tabellen"][name]


def erlaubt(name, von, nach):
    return any(u["von"] == von and u["nach"] == nach for u in tabelle(name)["uebergaenge"])


def pruefen(name, von, nach):
    if not erlaubt(name, von, nach):
        raise UebergangVerweigert(f"{name}: {von} -> {nach} nicht erlaubt")
    return True


def frist(name, zustand):
    """(Frist in Minuten, Reaktion) eines Wartezustands, sonst None."""
    z = tabelle(name)["zustaende"][zustand]
    return (z["frist_min"], z["bei_ablauf"]) if z["warten"] else None


def naechste_stelle(wartender, daten=None):
    """RS-10: nächste Stelle eines Wartenden (`gruender`, `architekt`, `sparring`) bei bei_ablauf eskalieren aus `naechste_stelle`. `offen`, ein fehlender
    Eintrag, ein ungültiger Wert und eine fehlende Tabelle ergeben None: keine Stelle belegt."""
    daten = laden() if daten is None else daten
    tabelle = daten.get(NAECHSTE_STELLE) if isinstance(daten, dict) else None
    wert = tabelle.get(wartender) if isinstance(tabelle, dict) and isinstance(wartender, str) else None
    return wert if wert in (STELLE_STAB, STELLE_ZWEITE_MELDUNG) else None


def naechste_stelle_wartet_mensch(wartender, daten=None):
    """S-763: nächste Stelle eines Wartenden (`gruender`, `sparring`) im Zustand wartet_mensch bei bei_ablauf eskalieren, aus `naechste_stelle_wartet_mensch`.
    Ausgeliefert: Gruender wartet, also das Sparring; das Sparring wartet, also Gruender. Ein fehlender oder leerer Eintrag, ein Wert außerhalb `WARTENDE_MENSCHEN`,
    der Wartende selbst und eine fehlende Tabelle ergeben None: keine Stelle belegt."""
    daten = laden() if daten is None else daten
    tabelle = daten.get(NAECHSTE_STELLE_WARTET_MENSCH) if isinstance(daten, dict) else None
    wert = tabelle.get(wartender) if isinstance(tabelle, dict) and isinstance(wartender, str) else None
    return wert if wert in WARTENDE_MENSCHEN and wert != wartender else None


def bediener_frist(bediener):
    """S-472 (E-31): (Frist in Minuten, Reaktion) eines Außenschritts ohne Beginn je Bediener (`gruender`, `architekt`), ohne Datenzeile None. Eine ungültige Zeile
    und eine fehlende oder ungültige Tabelle verweigern, statt still keine Frist zu haben."""
    fristen = laden().get("frist_je_bediener")
    if not isinstance(fristen, dict):
        raise UebergangVerweigert("frist_je_bediener fehlt oder ungültig")
    if bediener not in fristen:
        return None
    zeile = fristen[bediener]
    if not isinstance(zeile, dict):
        raise UebergangVerweigert(f"frist_je_bediener: {bediener} ungültig")
    frist_min, reaktion = zeile.get("frist_min"), zeile.get("bei_ablauf")
    if not isinstance(frist_min, int) or isinstance(frist_min, bool) or frist_min <= 0 or reaktion not in REAKTIONEN:
        raise UebergangVerweigert(f"frist_je_bediener: {bediener} ungültig")
    return frist_min, reaktion
