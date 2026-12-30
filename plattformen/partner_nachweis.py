"""S-1630 (F-331, Z-52): Nachweis des Austauschs mit einem Partner in der Nachweiskette, nie Inhalt. Entscheidung:
internes Dokument.

`nachricht` schreibt je gesendeter oder empfangener Nachricht eine Zeile. Sie nimmt nur Werte mit fester Form (Kennung, Richtung, sha256, zwei Zeitpunkte),
damit kein Text in die Kette gerät, und hängt nicht am Schalter: Was geschehen ist, bleibt nachweisbar. Die Annahme eines Vertrags kann nur der Gründer im
eigenen Terminal buchen (`./firma partner vertrag P-<Zahl> --sha256 … --datum JJJJ-MM-TT`). Checked by: tests/test_partner_schalter.py."""
import datetime
import re

import handlung_weg
import kern
import partner_schalter

RICHTUNGEN = ("gesendet", "empfangen")
SHA256 = re.compile(r"[0-9a-f]{64}")
DATUM = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")


def _kennung(kennung):
    if not partner_schalter.kennung_gueltig(kennung):
        raise kern.Verweigert("partner_kennung_ungueltig", form="P-<Zahl>")


def _sha256(wert):
    if not isinstance(wert, str) or not SHA256.fullmatch(wert):
        raise kern.Verweigert("partner_pruefsumme_ungueltig", form="64 Zeichen 0-9a-f")
    return wert


@kern.antwortet
def nachricht(kennung, richtung, sha256, gesendet, empfangen):
    """Eine Zeile `partner.nachricht` mit Richtung, Kennung, sha256, Zeitpunkt des Sendens und des Empfangs (ISO, ohne Zone UTC)."""
    _kennung(kennung)
    if richtung not in RICHTUNGEN:
        raise kern.Verweigert("partner_richtung_unbekannt", erlaubt=list(RICHTUNGEN))
    zeile = {"kennung": kennung, "richtung": richtung, "sha256": _sha256(sha256),
             "gesendet": kern.zeit_lesen(gesendet, "partner_zeit_ungueltig").isoformat(),
             "empfangen": kern.zeit_lesen(empfangen, "partner_zeit_ungueltig").isoformat()}
    kern.nachweis("partner.nachricht", zeile)
    return zeile


@kern.antwortet
def vertrag_mensch(mensch, kennung, pruefsummen, datum):
    """Der Gründer nimmt einen Vertrag an: Kette `partner.vertrag` mit Kennung, Prüfsummen und Datum. Die Plattform bekommt und öffnet keinen Vertrag."""
    handlung_weg.nur_gruender_terminal(mensch, "partner.vertrag")
    akteur = kern.mensch_pruefen(mensch)
    _kennung(kennung)
    if not isinstance(pruefsummen, (list, tuple)) or not pruefsummen:
        raise kern.Verweigert("pflichtfeld_leer:sha256")
    summen = [_sha256(s) for s in pruefsummen]
    try:
        if not isinstance(datum, str) or not DATUM.fullmatch(datum):
            raise ValueError
        datetime.date.fromisoformat(datum)
    except ValueError:
        raise kern.Verweigert("partner_datum_ungueltig", form="JJJJ-MM-TT") from None
    zeile = {"kennung": kennung, "pruefsummen": summen, "datum": datum}
    kern.nachweis("partner.vertrag", zeile, akteur=akteur)
    return zeile
