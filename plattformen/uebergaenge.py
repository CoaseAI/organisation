"""S-390, S-648 (Z-38 A-k21): Übergangstabelle der Story-, Ziel- und Planungszustände als Daten (`uebergaenge.json`).

Was nicht in der Tabelle steht, ist nicht erlaubt: `pruefen` verweigert mit `uebergang_nicht_erlaubt`.
E2b (Entscheidung des Gründers 04.12.): Eine Zeile mit `nur_ereignis: true` ist ereignisgebunden. Sie gilt nur, wenn der Aufrufer genau ihr Ereignis nennt
(`erlaubt(ebene, von, nach, ereignis)`); ohne Ereignis oder mit einem anderen bleibt die alte Antwort. `zeilen(ebene)` liefert sie nicht, nur
`zeilen(ebene, alle=True)`: Jeder bestehende Leser der Tabelle sieht so denselben Stand wie vorher.
"""
import json
from pathlib import Path

import kern

DATEI = Path(__file__).resolve().parent / "uebergaenge.json"
EBENEN = ("story", "ziel", "planung")
NUR_EREIGNIS = "nur_ereignis"  # E2b: Feld einer ereignisgebundenen Zeile
# RS-10 (S-735-E1): erlaubte Werte des Felds `empfaenger` je Wartezustand (`wartezustaende.<z>`). `offen` heißt: Den Wert setzt Gruender (F7); bis dahin löst
# der Zustand keine Nachricht aus. Rollenwerte (T-PO, E-PO, Stab) liest `takt._wartefrist_weitere`; bei eskalieren löst `takt._wartefrist_senden` sie
# über `eskalation.empfaenger` auf (S-762, ausgeliefert story.blockiert: T-PO). RS-11 (Architekt 09.12., F7-Startwert): story.geprueft_team und
# story.geprueft_aussen tragen T-PO; bei wecken bekommt die Rolle eine Kenntnis (info.system.notice) nur mit dem Schalter `wartefrist_rolle_wecken`
# (plattformschalter.json, ausgeliefert aus), sonst einmal REFUSED empfaenger_fehlt. Gruender kann den Wert ändern.
# S-763 (H-17, A-k21): `sparring` heißt, der Zustand wartet nur auf das Sparring. Für wartet_mensch nennt `menschwarten.liste` dann das Sparring als Wartenden,
# und nach Ablauf geht die Eskalation an dessen nächste Stelle (`uebergaenge_warten.naechste_stelle_wartet_mensch`, ausgeliefert Gruender). Ausgeliefert trägt
# kein Zustand diesen Wert.
EMPFAENGER = ("gruender", "T-PO", "E-PO", "Stab", "offen", "sparring")
EMPFAENGER_OFFEN = "offen"


def laden():
    return json.loads(DATEI.read_text(encoding="utf-8"))


def gebunden(zeile):
    """E2b: Gilt die Zeile nur mit ihrem Ereignis?"""
    return zeile.get(NUR_EREIGNIS) is True


def zeilen(ebene, alle=False):
    """Alle Übergänge der Ebene als Liste von Dicts (von, nach, ereignis, quelle). Ohne `alle` ohne die ereignisgebundenen Zeilen (E2b)."""
    if ebene not in EBENEN:
        raise kern.Verweigert("ebene_unbekannt", ebene=ebene, erlaubt=list(EBENEN))
    liste = laden()[ebene]["uebergaenge"]
    return liste if alle else [z for z in liste if not gebunden(z)]


def zustaende(ebene):
    zeilen(ebene)
    return tuple(laden()[ebene]["zustaende"])


def erlaubt(ebene, von, nach, ereignis=None):
    """Steht von → nach als Zeile da? Eine ereignisgebundene Zeile zählt nur mit genau ihrem Ereignis (E2b)."""
    return any(z["von"] == von and z["nach"] == nach and (not gebunden(z) or (ereignis is not None and z["ereignis"] == ereignis))
               for z in zeilen(ebene, alle=True))


def pruefen(ebene, von, nach, ereignis=None):
    """Verweigert, wenn der Übergang von → nach nicht als Zeile vorliegt (bei einer ereignisgebundenen Zeile: nicht mit diesem Ereignis)."""
    if not erlaubt(ebene, von, nach, ereignis):
        raise kern.Verweigert("uebergang_nicht_erlaubt", ebene=ebene, von=von, nach=nach)
