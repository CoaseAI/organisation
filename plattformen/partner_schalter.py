"""S-1630 (F-331, Z-52): je Partnerkennung ein Schalter, ausgeliefert aus. Entscheidung: internes Dokument.

Ein Partner heißt nur `P-<Zahl>`; ein Name kommt nie in Datei oder Kette. Der Stand steht in laufzeit/partner_schalter.json. An ist eine Kennung nur bei
genau `true` unter `ein`; fehlt die Datei, ist sie unlesbar, hat sie eine andere Form oder einen fremden Schlüssel, sind alle aus. Setzen und zurücknehmen
kann nur der Gründer im eigenen Terminal (`./firma partner einschalten|ausschalten P-<Zahl> --grund …`). Der Grund steht nur in der Datei, die Kette trägt
sha256. Beim Einschalten steht erst die Zeile in der Kette, beim Ausschalten erst die Datei. Ein Einschalten, das ein anderer Wechsel derselben Kennung
überholt hat, schreibt nicht (`partner_ueberholt`).

Alles, was zu einem Partner herein-, hinausgeht oder seinen Kern startet, geht durch `annehmen`, `hinausgeben` oder `kern_starten`. Dieses Modul öffnet keine
Netzverbindung, startet keinen Prozess und kennt keine Zugangsdaten. Checked by: tests/test_partner_schalter.py."""
import hashlib
import json
import re

import handlung_weg
import kern

DATEI = "partner_schalter.json"
KENNUNG = re.compile(r"P-[1-9][0-9]{0,3}")
FELDER = {"ein", "grund", "mensch", "ts", "wechsel"}


def pfad():
    return kern.laufzeit() / DATEI


def kennung_gueltig(kennung):
    return isinstance(kennung, str) and KENNUNG.fullmatch(kennung) is not None


def _lesen():
    try:
        daten = json.loads(pfad().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(daten, dict) or not all(kennung_gueltig(k) and isinstance(e, dict) and set(e) == FELDER for k, e in daten.items()):
        return {}
    return daten


def offen(kennung):
    """True nur, wenn der Gründer genau diese Kennung eingeschaltet hat."""
    return kennung_gueltig(kennung) and _lesen().get(kennung, {}).get("ein") is True


def _pruefen(kennung, grund):
    if not offen(kennung):
        raise kern.Verweigert(grund, ersatz="./firma partner einschalten <Kennung> --grund '…' (nur der Gründer im eigenen Terminal)")


def annehmen(kennung, nachricht, uebernehmen):
    """Die eine Stelle herein. Bei Aus wird die Nachricht weder gelesen noch weitergegeben oder gespeichert (`partner_annahme_aus`)."""
    _pruefen(kennung, "partner_annahme_aus")
    return uebernehmen(kennung, nachricht)


def hinausgeben(kennung, nachricht, senden):
    """Die eine Stelle hinaus. Bei Aus wird nichts übergeben (`partner_ausgabe_aus`)."""
    _pruefen(kennung, "partner_ausgabe_aus")
    return senden(kennung, nachricht)


def kern_starten(kennung, starten):
    """Die eine Stelle zum Kern eines Partners. Bei Aus startet nichts (`partner_kern_aus`)."""
    _pruefen(kennung, "partner_kern_aus")
    return starten(kennung)


def _schalten(mensch, kennung, grund, ein):
    """Erst der Weg (`nur_gruender_terminal`: nie Architekt, Dauerauftrag, Vollmacht, Stab-Sitzung, Lauf oder Agent), dann Mensch, Kennung und Grund."""
    import planung
    art = "partner.einschalten" if ein else "partner.ausschalten"
    handlung_weg.nur_gruender_terminal(mensch, art)
    akteur = kern.mensch_pruefen(mensch)
    if not kennung_gueltig(kennung):
        raise kern.Verweigert("partner_kennung_ungueltig", form="P-<Zahl>")
    kern.pflicht(grund=grund)
    if len(grund) > planung.GO_TEXT_MAX:
        raise kern.Verweigert("text_zu_lang:grund", hoechstens=planung.GO_TEXT_MAX)
    kette = {"kennung": kennung, "stand": "an" if ein else "aus", "grund_sha256": hashlib.sha256(grund.encode("utf-8")).hexdigest()}
    with kern.transaktion() as db:  # zugleich die Sperre gegen zwei Befehle zur selben Zeit
        daten = _lesen()
        vorher = daten.get(kennung)
        nummer = vorher.get("wechsel") if vorher else None
        neu = {"ein": ein, "grund": grund, "mensch": mensch, "ts": kern.jetzt_iso(), "wechsel": nummer + 1 if isinstance(nummer, int) else 1}
        if not ein:
            kern.json_schreiben(pfad(), {**daten, kennung: neu})
        kern.nachweis(art, kette, akteur=akteur, db=db)
    if ein:
        # Die Datei folgt erst nach dem COMMIT der Kettenzeile: frisch lesen und nur schreiben, wenn diese Kennung seither niemand gewechselt hat.
        with kern.transaktion():
            daten = _lesen()
            if daten.get(kennung) != vorher:
                raise kern.Verweigert("partner_ueberholt", kennung=kennung, ersatz="Stand prüfen und, wenn weiter gewollt, erneut einschalten")
            kern.json_schreiben(pfad(), {**daten, kennung: neu})
    return {"kennung": kennung, "stand": kette["stand"]}


@kern.antwortet
def einschalten_mensch(mensch, kennung, grund):
    """`./firma partner einschalten P-<Zahl> --grund …`: nur der Gründer im eigenen Terminal."""
    return _schalten(mensch, kennung, grund, True)


@kern.antwortet
def ausschalten_mensch(mensch, kennung, grund):
    """Der Rückweg: `./firma partner ausschalten P-<Zahl> --grund …`, derselbe Weg."""
    return _schalten(mensch, kennung, grund, False)
