"""P7 Prüfung: verdeckte Anker in laufzeit/pruefung/anker/. Nur K5 liest und legt an. Inhalte bleiben aus der Nachweiskette."""
import re

import detail
import kern


def _nur_k5():
    m = kern.modell()
    wer = kern.ich(m)
    if not kern.ist_pruefzelle(wer) or not kern.recht(wer, "qa.holdout.read", m):
        raise kern.Verweigert("nur_k5")
    return wer


def _gegenstand_pruefen(gegenstand):
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", gegenstand):
        raise kern.Verweigert("gegenstand_ungueltig")


@kern.werkzeug("Verdeckte Prüfanker lesen, nur Prüfzelle (K5). Mit gegenstand nur dessen Anker, sonst die Liste der Gegenstände.")
def anker_lesen(gegenstand: str = ""):
    _nur_k5()
    ordner = kern.anker_ordner()
    if not gegenstand:
        namen = sorted({p.name.split("--")[0] for p in ordner.glob("*.md")}) if ordner.exists() else []
        kern.nachweis("pruefung.anker_lesen", {"gegenstand": "", "anzahl": len(namen)})
        return {"gegenstaende": namen}
    _gegenstand_pruefen(gegenstand)
    anker = [{"name": p.stem, "text": p.read_text(encoding="utf-8")} for p in sorted(ordner.glob(f"{gegenstand}--*.md"))] if ordner.exists() else []
    kern.nachweis("pruefung.anker_lesen", {"gegenstand": gegenstand, "anzahl": len(anker)})
    return {"gegenstand": gegenstand, "anker": anker}


@kern.werkzeug("Verdeckten Prüfanker zu einem Gegenstand anlegen, nur Prüfzelle (K5).")
@detail.ohne_zitat
def anker_anlegen(gegenstand: str, text: str):
    _nur_k5()
    _gegenstand_pruefen(gegenstand)
    kern.pflicht(text=text)
    with kern.transaktion() as db:
        kennung = kern.neue_id(db, "AK")
        kern.text_schreiben(kern.anker_ordner() / f"{gegenstand}--{kennung}.md", text)
        kern.nachweis("pruefung.anker_anlegen", {"id": kennung, "gegenstand": gegenstand}, db=db)
    return {"id": kennung, "gegenstand": gegenstand}


WERKZEUGE = [anker_lesen, anker_anlegen]
