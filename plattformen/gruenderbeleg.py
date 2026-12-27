"""OPL-213 (S-1201, ADR internes Dokument): Eine Berufung auf Gruender im Grund braucht eine Belegkennung aus der Kette.

Erkennen (feste Liste im Code, nicht im Modell): Ein Satz des Grundes nennt „Gruender“ (auch Gruender) oder „Gründer“ zusammen mit einem Entscheidungswort
(`ENTSCHEIDUNG`). Dann muss der Grund eine Belegkennung nennen, die es in der Kette gibt und die von Gruender stammt:
- `chat:<sha256>`: die Prüfsumme der Klausel einer Zeile mit `auftrag.art` chat (Gruenders Wort im Chat, Weg `--chat-klausel`);
- `seq:<n>`: die Nummer einer Kettenzeile, deren Akteur `mensch:gruender` ist (Klick der Stab-Sitzung oder Handlung im Terminal) oder die ein Chat-Auftrag trägt.
Sonst REFUSED `gruender_beleg_fehlt`. Gilt für `freigabe.freigabe_anfragen` (warum), `backlog.kriterium_aendern_beantragen` und `freigabe.ablehnen`;
die Notizen von `aussen.abschliessen` sind ausgenommen (dort steht kein Aufruf). Die Prüfung nimmt nur Rechte weg. Checked by: tests/test_rechtepunkt_b.py."""
import re

import kern

NAMEN = re.compile(r"\b(?:gr[üu]nder|gruender|founder)\b", re.IGNORECASE)
ENTSCHEIDUNG = re.compile(r"\b(?:entschieden\w*|entscheid\w*|gew[äa]hlt|will|wollte|sagt|sagte|per\s+klick|klick|freigabe|freigegeben|wort)\b", re.IGNORECASE)
BELEG = re.compile(r"\b(?:chat:(?P<sha>[0-9a-f]{64})|seq:(?P<seq>[1-9][0-9]{0,11}))\b")
GRUENDER = "mensch:gruender"
ERSATZ = "Nenne die Belegkennung aus der Kette (chat:<sha256 der Klausel> oder seq:<Nummer einer Zeile des Gründers>) oder streiche die Berufung."


def beruft_sich(text):
    """True, wenn ein Satz des Textes Gruender oder den Gründer zusammen mit einem Entscheidungswort nennt."""
    if not isinstance(text, str):
        return False
    return any(NAMEN.search(satz) and ENTSCHEIDUNG.search(satz) for satz in re.split(r"[.!?;\n]+", text))


def _von_gruender(zeile, sha=None):
    auftrag = zeile.get("auftrag") if isinstance(zeile.get("auftrag"), dict) else {}
    chat = auftrag.get("art") == "chat"
    if sha is not None:
        return chat and auftrag.get("sha256") == sha
    return chat or zeile.get("agent") == GRUENDER


def belege_gefunden(text, zeilen):
    """Die Belegkennungen aus `text`, die in `zeilen` (Kettenzeilen) vorkommen und von Gruender stammen."""
    gefunden = []
    for treffer in BELEG.finditer(text):
        if treffer.group("sha"):
            if any(_von_gruender(z, treffer.group("sha")) for z in zeilen):
                gefunden.append(treffer.group(0))
        elif any(z.get("seq") == int(treffer.group("seq")) and _von_gruender(z) for z in zeilen):
            gefunden.append(treffer.group(0))
    return gefunden


def _zeilen():
    return kern.nachweise_lesen()


def pruefen(grund, handlung, zeilen=None):
    """Weigert `gruender_beleg_fehlt`, wenn `grund` sich auf Gruender beruft und keine gültige Belegkennung nennt. Sonst nichts."""
    if not beruft_sich(grund):
        return
    if not BELEG.search(grund) or not belege_gefunden(grund, _zeilen() if zeilen is None else zeilen):
        raise kern.Verweigert("gruender_beleg_fehlt", handlung=handlung, ersatz=ERSATZ)
