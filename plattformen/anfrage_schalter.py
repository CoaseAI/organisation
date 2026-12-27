"""S-1554 (F-328, F-329): die zwei Schalter des Wegs herein und hinaus, `eingang` und `versand`, je ausgeliefert aus. Entscheidung:
internes Dokument.

Der Stand steht in laufzeit/anfrage_schalter.json. An ist eine Richtung nur bei genau `true` unter `ein`; fehlt die Datei, ist sie unlesbar, hat sie eine
andere Form oder einen fremden Schlüssel, sind beide aus. Setzen und zurücknehmen kann nur der Gründer im eigenen Terminal
(`./firma anfrage einschalten|ausschalten eingang|versand --grund …`); kein Werkzeug, keine Konfiguration. Der Grund steht nur in der Datei, die Kette trägt
sha256. Beim Einschalten steht erst die Zeile in der Kette, beim Ausschalten erst die Datei: Ein Abbruch dazwischen lässt nie offen, was die Kette zu nennt.
Jeder Wechsel zählt je Richtung `wechsel` hoch; ein Einschalten, das ein anderer Wechsel derselben Richtung überholt hat, schreibt nicht (`anfrage_ueberholt`).

Jeder Eingang geht durch `annehmen`; der Versand geht durch `antwort_tor.senden`. Dieses Modul öffnet keine Netzverbindung und kennt keine Zugangsdaten.
Checked by: tests/test_anfrage_schalter.py."""
import hashlib
import json

import handlung_weg
import kern

DATEI = "anfrage_schalter.json"
KANAELE = ("github_issues", "email", "formular")
RICHTUNGEN = ("eingang", "versand")


def pfad():
    return kern.laufzeit() / DATEI


def _lesen():
    try:
        daten = json.loads(pfad().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(daten, dict) or set(daten) - set(RICHTUNGEN):
        return {}
    return daten


def offen(richtung):
    """True nur, wenn der Gründer die Richtung eingeschaltet hat."""
    eintrag = _lesen().get(richtung)
    return richtung in RICHTUNGEN and isinstance(eintrag, dict) and eintrag.get("ein") is True


def pruefen(richtung):
    """REFUSED `anfrage_eingang_aus` oder `anfrage_versand_aus`, solange die Richtung aus ist."""
    if richtung not in RICHTUNGEN:
        raise kern.Verweigert("anfrage_richtung_unbekannt", erlaubt=list(RICHTUNGEN))
    if not offen(richtung):
        raise kern.Verweigert(f"anfrage_{richtung}_aus", ersatz=f"./firma anfrage einschalten {richtung} --grund '…' (nur der Gründer im eigenen Terminal)")


def annehmen(kanal, nachricht, uebernehmen):
    """Die eine Stelle herein: Erst der Schalter, dann der Kanal, dann `uebernehmen(kanal, nachricht)`. Bei Aus wird die Nachricht weder gelesen noch
    weitergegeben oder gespeichert."""
    pruefen("eingang")
    if kanal not in KANAELE:
        raise kern.Verweigert("anfrage_kanal_unbekannt", erlaubt=list(KANAELE))
    return uebernehmen(kanal, nachricht)


def _schalten(mensch, richtung, grund, ein):
    """Erst der Weg (`nur_gruender_terminal`: nie Architekt, Dauerauftrag, Vollmacht, Stab-Sitzung, Lauf oder Agent), dann Mensch, Richtung und Grund."""
    import planung
    art = "anfrage.einschalten" if ein else "anfrage.ausschalten"
    handlung_weg.nur_gruender_terminal(mensch, art)
    akteur = kern.mensch_pruefen(mensch)
    if richtung not in RICHTUNGEN:
        raise kern.Verweigert("anfrage_richtung_unbekannt", erlaubt=list(RICHTUNGEN))
    kern.pflicht(grund=grund)
    if len(grund) > planung.GO_TEXT_MAX:
        raise kern.Verweigert("text_zu_lang:grund", hoechstens=planung.GO_TEXT_MAX)
    kette = {"richtung": richtung, "stand": "an" if ein else "aus", "grund_sha256": hashlib.sha256(grund.encode("utf-8")).hexdigest()}
    with kern.transaktion() as db:  # zugleich die Sperre gegen zwei Befehle zur selben Zeit
        daten = _lesen()
        vorher = daten.get(richtung)
        nummer = vorher.get("wechsel") if isinstance(vorher, dict) else None
        neu = {"ein": ein, "grund": grund, "mensch": mensch, "ts": kern.jetzt_iso(), "wechsel": nummer + 1 if isinstance(nummer, int) else 1}
        if not ein:
            kern.json_schreiben(pfad(), {**daten, richtung: neu})
        kern.nachweis(art, kette, akteur=akteur, db=db)
    if ein:
        # Die Datei folgt erst nach dem COMMIT der Kettenzeile. Darum eine zweite Sperre: frisch lesen (die andere Richtung bleibt, wie sie jetzt ist)
        # und nur schreiben, wenn diese Richtung seither niemand gewechselt hat. Ein Ausschalten dazwischen gewinnt.
        with kern.transaktion():
            daten = _lesen()
            if daten.get(richtung) != vorher:
                raise kern.Verweigert("anfrage_ueberholt", richtung=richtung, ersatz="Stand prüfen und, wenn weiter gewollt, erneut einschalten")
            kern.json_schreiben(pfad(), {**daten, richtung: neu})
    return {"richtung": richtung, "stand": kette["stand"]}


@kern.antwortet
def einschalten_mensch(mensch, richtung, grund):
    """`./firma anfrage einschalten eingang|versand --grund …`: nur der Gründer im eigenen Terminal."""
    return _schalten(mensch, richtung, grund, True)


@kern.antwortet
def ausschalten_mensch(mensch, richtung, grund):
    """Der Rückweg: `./firma anfrage ausschalten eingang|versand --grund …`, derselbe Weg."""
    return _schalten(mensch, richtung, grund, False)
