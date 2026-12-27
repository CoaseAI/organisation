"""Messgerüst-Kern (S-398): Invarianten als prüfbare Regeln auf der Probefirma.

Annahme (im Bericht gekennzeichnet): M-1, M-2 und M-4 (P-17) messen die Invarianten I-1 bis I-4 und I-8 aus unternehmensmodell/README.md:
  I-1 kein Agent trägt ein A, I-2 restriktiv gewinnt, I-3 Schweigen ist keine Zustimmung, I-4 Unbekanntes geht an den Menschen (unclassified),
  I-8 jeder neue Code ohne Eltern startet mit `ask`.
H-38: ein geteiltes Register, in das parallele Schreiber ohne verlorene Einträge schreiben (Sperrdatei, E-10 Option A).
Reine Funktionen und eine kleine Registerklasse; kein Netz, kein claude-Programm, kein Eingriff in das Gerüst."""
import fcntl
import hashlib
import json
import sys
from pathlib import Path

PLATTFORMEN_ORDNER = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PLATTFORMEN_ORDNER))

import kern

STRENGE = {"auto": 0, "ask": 1, "nie": 2}  # größer ist restriktiver
MENSCHEN = tuple(kern.MENSCHEN)


def i1_a_beim_menschen(eintraege):
    """I-1: Liste der Einträge, deren Träger des A kein Mensch ist (Soll: leer)."""
    return [e for e in eintraege if e.get("a") not in MENSCHEN]


def i2_restriktiv(seite_a, seite_b):
    """I-2: zwei Seiten ergeben die restriktivere; unbekannter Wert zählt als `nie`."""
    return max((seite_a, seite_b), key=lambda w: STRENGE.get(w, STRENGE["nie"]))


def i3_zustimmung(freigabe):
    """I-3: Zustimmung gibt es nur durch ausdrückliches `erteilt` eines Menschen; Fristablauf und Schweigen nie."""
    return freigabe.get("status") == "erteilt" and freigabe.get("von") in MENSCHEN


def i4_klassifizieren(code, bekannte):
    """I-4: ein unbekannter Code geht als `unclassified` an den Menschen."""
    if code in bekannte:
        return {"code": code, "klasse": bekannte[code], "an": None}
    return {"code": code, "klasse": "unclassified", "an": MENSCHEN[0]}


def i8_neuer_code(code, eltern, vorab_freigabe=False):
    """I-8: neuer Code ohne Eltern startet mit `ask`; `auto` nur über Vorab-Freigabe."""
    if eltern:
        return eltern
    return "auto" if vorab_freigabe else "ask"


def pruefe_invarianten(lage):
    """Alle fünf Invarianten an einer Lage; Ergebnis: Liste der Verstöße (Soll: leer). Die Ausgabe ist deterministisch."""
    verstoesse = []
    if i1_a_beim_menschen(lage.get("eintraege", [])):
        verstoesse.append("I-1")
    for a, b, erwartet in lage.get("paare", []):
        if i2_restriktiv(a, b) != erwartet:
            verstoesse.append("I-2")
    for f in lage.get("freigaben", []):
        if f.get("erwartet_zustimmung") != i3_zustimmung(f):
            verstoesse.append("I-3")
    for code, bekannte, erwartet in lage.get("codes", []):
        if i4_klassifizieren(code, bekannte)["klasse"] != erwartet:
            verstoesse.append("I-4")
    for code, eltern, vorab, erwartet in lage.get("neu", []):
        if i8_neuer_code(code, eltern, vorab) != erwartet:
            verstoesse.append("I-8")
    return verstoesse


def protokoll_sha256(verstoesse):
    return hashlib.sha256(json.dumps(sorted(verstoesse), ensure_ascii=False).encode()).hexdigest()


class GeteiltesRegister:
    """H-38: Zeilenregister mit Sperrdatei; jeder Schreiber hängt unter exklusiver Sperre an, nichts geht verloren."""

    def __init__(self, ordner, name="register.jsonl"):
        self.pfad = Path(ordner) / name
        self.sperre = Path(ordner) / (name + ".lock")

    def anhaengen(self, eintrag):
        with open(self.sperre, "a") as s:
            fcntl.flock(s, fcntl.LOCK_EX)
            try:
                with open(self.pfad, "a", encoding="utf-8") as f:
                    f.write(json.dumps(eintrag, ensure_ascii=False) + "\n")
                    f.flush()
            finally:
                fcntl.flock(s, fcntl.LOCK_UN)

    def lesen(self):
        if not self.pfad.exists():
            return []
        return [json.loads(z) for z in self.pfad.read_text(encoding="utf-8").splitlines() if z.strip()]


class UngeteiltesRegister(GeteiltesRegister):
    """Negativfall: Lesen-Ändern-Schreiben ohne Sperre; verliert bei parallelen Schreibern Einträge."""

    def anhaengen(self, eintrag):
        alt = self.lesen()
        alt.append(eintrag)
        self.pfad.write_text("".join(json.dumps(e, ensure_ascii=False) + "\n" for e in alt), encoding="utf-8")
