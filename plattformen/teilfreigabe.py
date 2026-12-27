"""S-546 (Z-39 B-k7; P1.9, P1.10): Teilfreigabe eines Zielantrags je Kriterium. Sie wirkt nur auf die freigegebenen Teile.

`erteilen` teilt die offenen Kriterien des Ziels vollständig auf: frei oder zurück, jedes zurückgegebene mit Grund. Es gelten dieselben Tore wie vor der Erteilung der
Zielfreigabe. Entscheiden darf nur Gruender im eigenen Terminal, gelesen aus dem Kontext, auch unter der Vollmacht niemand sonst.
- Ein freier Teil ist mit dem Hash seines Wortlauts eingefroren (`teil_eingefroren`), mehr bewirkt er nicht: Das Ziel bleibt Entwurf, die Planung startet nicht.
- Ein zurückgegebener Teil sperrt Antrag und Erteilung (`teil_nicht_freigegeben`, über `zielrunden.teile_zurueck`), bis sein Wortlaut geändert ist oder eine spätere
  Runde denselben Wortlaut mit Urteil passend beantwortet.
- Bereit wird das Ziel nur mit der Erteilung des ganzen Zielantrags. Sie verbraucht alle Zeilen (`verbrauchen`); danach ist nichts mehr eingefroren.
  Nimmt Gruender eine Erteilung des Sparrings zurück (N14), gelten die Zeilen wieder, die sie verbraucht hat (`wiederherstellen`).
- Eine spätere Runde gibt einen eingefrorenen Teil nicht zurück (`teil_eingefroren`): Er wäre sonst gesperrt und nicht änderbar. Gruender gibt die Runde im Ganzen
  zurück; einen Befund der Schwere hoch dazu beantwortet er wie bisher mit einer Begründung.
Den Antrag selbst entscheidet die Teilfreigabe nicht: Gruender lehnt ihn wie bisher ab. Budget, Etappen und Einheiten sind keine Teile.

Schalter `teilfreigabe.json`: aus; unlesbare oder unbekannte Daten verweigern. Er gilt nur für `erteilen`, die Tore an vorhandenen Zeilen gelten immer.
Befehl: `./firma ziel teilfreigabe A-n --frei <Schlüssel> --zurueck <Schlüssel>=<Grund>` (`erteilen_mensch`), nur der Gründer im eigenen Terminal.
Grenzen: Kein Werkzeug ruft `erteilen` auf; der Rückgabecode `delegate.task.return` an den Ersteller, das Öffnen eines eingefrorenen Teils und gemeinsame Teile bei
Querverweisen fehlen. Von P1.10 fehlt „nur sie gehen in die nächste Runde“: Jede Runde legt alle Teile vor, auch die eingefrorenen, und ein neuer Teil ist erlaubt.
Eine Planung nach einem Impuls wartet auf ein Ziel mit offener Teilfreigabe ohne eigene Meldung.
Checked by: tests/test_p1_probefirma.py (Klasse Teilfreigabe)."""
import json
from pathlib import Path

import handlung_weg
import kern

DATEI = Path(__file__).with_name("teilfreigabe.json")
VERSION = 1
SCHALTER = ("aus", "an")


def aktiv():
    """True, wenn der Schalter an ist. Unlesbare oder unbekannte Daten: verweigert mit `teilfreigabe_daten_ungueltig`."""
    try:
        daten = json.loads(DATEI.read_text(encoding="utf-8"))
        gueltig, wert = type(daten["version"]) is int and daten["version"] == VERSION, daten["schalter"]
    except (OSError, ValueError, KeyError, TypeError):
        gueltig, wert = False, None
    if not gueltig or wert not in SCHALTER:
        raise kern.Verweigert("teilfreigabe_daten_ungueltig")
    return wert == "an"


def _zeilen(db, ziel, art):
    return db.execute("SELECT * FROM ziel_teilfreigaben WHERE ziel = ? AND art = ? AND verbraucht = '' ORDER BY rowid", (ziel, art)).fetchall()


def eingefroren(db, ziel):
    """{Schlüssel: Hash des Wortlauts} der freigegebenen Teile eines Ziels, das noch nicht ganz freigegeben ist."""
    return {z["schluessel"]: z["teil_sha256"] for z in _zeilen(db, ziel, "frei")}


def zurueckgegeben(db, ziel):
    """[(Schlüssel, Hash des Wortlauts, Nummer der Runde)] der zurückgegebenen Teile."""
    return [(z["schluessel"], z["teil_sha256"], z["nummer"]) for z in _zeilen(db, ziel, "zurueck")]


def _aufteilung_pruefen(offen, frei, zurueck):
    """Jeder offene Teil steht genau einmal, in `frei` (Liste) oder `zurueck` (Schlüssel: Grund). Nichts ergibt sich aus Schweigen."""
    if (not isinstance(frei, list) or not all(isinstance(s, str) for s in frei) or not isinstance(zurueck, dict)
            or not all(isinstance(g, str) and g.strip() for g in zurueck.values())):
        raise kern.Verweigert("teilfreigabe_ungueltig", erwartet="frei: Liste von Schlüsseln, zurueck: Schlüssel mit Grund")
    genannt = [*frei, *zurueck]
    if len(genannt) != len(set(genannt)) or set(genannt) != offen:
        raise kern.Verweigert("teilfreigabe_unvollstaendig", teile=sorted(offen), ersatz="Jeden offenen Teil genau einmal nennen.")
    if not frei or not zurueck:
        raise kern.Verweigert("teilfreigabe_nicht_geteilt", ersatz="Alles frei: den Antrag erteilen. Alles zurück: ihn ablehnen.")


def erteilen(db, freigabe_id, frei, zurueck):
    """P1.9: Gruenders Teilfreigabe zu einem offenen Zielantrag mit passender Runde, in der offenen Transaktion. Ändert weder den Antrag noch den Status des Ziels."""
    import backlog  # spät: backlog, zielrunden und zielphase laden über planung viele Module
    import zielphase
    import zielpruefung
    import zielrunden
    if not aktiv():
        raise kern.Verweigert("teilfreigabe_aus")
    akteur = zielrunden._gruender()
    zeile = db.execute("SELECT * FROM freigaben WHERE id = ?", (freigabe_id,)).fetchone()
    if zeile is None:
        raise kern.Verweigert("freigabe_unbekannt")
    if zeile["art"] != "ziel":
        raise kern.Verweigert("teilfreigabe_nur_ziel", art=zeile["art"])
    if zeile["status"] != "offen":
        raise kern.Verweigert("bereits_entschieden", status=zeile["status"])
    gegenstand = json.loads(zeile["gegenstand"])
    ziel = gegenstand["eintrag"]
    backlog.ziel_pruefen_fuer_freigabe(db, ziel)
    if zielpruefung.letzter_lauf(db, ziel) is None:  # ohne Prüflauf gibt es keine Runde, die einen zurückgegebenen Teil wieder passend machen könnte
        raise kern.Verweigert("teilfreigabe_ohne_prueflauf", ziel=ziel)
    zielrunden.erteilung_pruefen(db, gegenstand)
    zielphase.erteilung_pruefen(db, ziel, freigabe_id)
    teile = zielrunden.teile(zielpruefung.ziel_stand(db, ziel))
    _aufteilung_pruefen(set(teile) - set(eingefroren(db, ziel)), frei, zurueck)
    nummer, ts = zielrunden.letzte(db, ziel)["nummer"], kern.jetzt_iso()
    for art, schluessel, grund in [*(("frei", s, "") for s in sorted(frei)), *(("zurueck", s, zurueck[s]) for s in sorted(zurueck))]:
        db.execute("INSERT INTO ziel_teilfreigaben (ziel, schluessel, teil_sha256, art, grund, nummer, freigabe, von, ts) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                   (ziel, schluessel, teile[schluessel], art, grund, nummer, freigabe_id, akteur, ts))
    kern.nachweis("teilfreigabe.erteilen", {"ziel": ziel, "freigabe": freigabe_id, "nummer": nummer, "frei": {s: teile[s] for s in sorted(frei)},
                                            "zurueck": {s: teile[s] for s in sorted(zurueck)}}, db=db)
    return {"ziel": ziel, "freigabe": freigabe_id, "frei": sorted(frei), "zurueck": sorted(zurueck)}


@kern.antwortet
def erteilen_mensch(mensch, freigabe_id, frei=(), zurueck=()):
    """`./firma ziel teilfreigabe A-n`: nur der Gründer im eigenen Terminal, nie auf dem Weg des Architekten (auch nicht unter der Vollmacht) und nie in einer
    Stab-Sitzung. `zurueck` sind Texte `<Schlüssel>=<Grund>`; ein Schlüssel doppelt ist keine Aufteilung."""
    kern.mensch_pruefen(mensch)  # zuerst, wie bei jedem Befehl: ohne eigenes Terminal `nur_mensch_im_eigenen_terminal`
    handlung_weg.nur_gruender_terminal(mensch, "ziel.teilfreigabe")
    paare = [tuple(teil.strip() for teil in text.partition("=")[::2]) for text in zurueck or ()]
    if len({schluessel for schluessel, _ in paare}) != len(paare):
        raise kern.Verweigert("teilfreigabe_ungueltig", erwartet="<Schlüssel>=<Grund>, jeder Schlüssel einmal")
    with kern.transaktion() as db:
        return erteilen(db, freigabe_id, list(frei or ()), dict(paare))


def gruende(db, freigabe):
    """{Schlüssel: Grund} der Teile, die mit der Teilfreigabe zu genau diesem Antrag zurückkamen. Ältere nennt sie nicht, sie sind inzwischen geändert oder passend."""
    return {z["schluessel"]: z["grund"] for z in db.execute(
        "SELECT schluessel, grund FROM ziel_teilfreigaben WHERE freigabe = ? AND art = 'zurueck' AND verbraucht = '' ORDER BY rowid", (freigabe,))}


# --- Tore an vorhandenen Zeilen, unabhängig vom Schalter ----------------------

def aenderung_pruefen(db, ziel, schluessel):
    """Vor jeder neuen Fassung eines Zielkriteriums: Ein freigegebener Teil ändert sich nicht, auch nicht mit demselben Wortlaut."""
    if schluessel in eingefroren(db, ziel):
        raise kern.Verweigert("teil_eingefroren", schluessel=schluessel)


def eingefroren_pruefen(db, ziel, teile):
    """Vor Antrag und Erteilung: Jeder freigegebene Teil steht noch mit genau seinem Wortlaut im Ziel."""
    anders = sorted(s for s, summe in eingefroren(db, ziel).items() if teile.get(s) != summe)
    if anders:
        raise kern.Verweigert("teil_veraendert", teile=anders)


def antwort_pruefen(db, ziel, schluessel):
    """Vor der Antwort auf eine Runde: Ein freigegebener Teil kommt nicht zurück, denn ändern ließe er sich nicht."""
    fest = sorted(set(schluessel) & set(eingefroren(db, ziel)))
    if fest:
        raise kern.Verweigert("teil_eingefroren", teile=fest, ersatz="Die Runde ohne diese Teile zurückgeben.")


def offene_ziele(db, ziele):
    """Die Ziele mit einer Teilfreigabe, die keine ganze Zielfreigabe abgelöst hat."""
    return sorted(ziel for ziel in ziele if _zeilen(db, ziel, "frei") or _zeilen(db, ziel, "zurueck"))


def start_pruefen(db, ziele):
    """T-58: Eine Teilfreigabe startet keine Planung, auch nicht an einem Ziel, das auf anderem Weg bereit wurde."""
    offen = offene_ziele(db, ziele)
    if offen:
        raise kern.Verweigert("teil_nicht_freigegeben", ziele=offen)


def verbrauchen(db, ziel, freigabe):
    """Die ganze Zielfreigabe löst die Teilfreigaben ab."""
    db.execute("UPDATE ziel_teilfreigaben SET verbraucht = ? WHERE ziel = ? AND verbraucht = ''", (freigabe, ziel))


def wiederherstellen(db, ziel, freigabe):
    """Rücknahme der ganzen Zielfreigabe (N14): Die Zeilen, die sie verbraucht hat, gelten wieder. Ein freier Teil bleibt gelöst, wenn er inzwischen anders lautet
    oder zurückkam (nach einem Impuls möglich): Eingefroren wäre er dann gesperrt und nicht mehr zu ändern. Aufruf mit dem Ziel in der offenen Transaktion."""
    import zielpruefung  # spät: zielrunden lädt dieses Modul
    import zielrunden
    zeilen = db.execute("SELECT * FROM ziel_teilfreigaben WHERE ziel = ? AND verbraucht = ?", (ziel, freigabe)).fetchall()
    if not zeilen:
        return
    jetzt, zurueck = zielrunden.teile(zielpruefung.ziel_stand(db, ziel)), zielrunden.teile_zurueck(db, ziel)
    for zeile in zeilen:
        if zeile["art"] == "frei" and (jetzt.get(zeile["schluessel"]) != zeile["teil_sha256"] or zeile["schluessel"] in zurueck):
            continue
        db.execute("UPDATE ziel_teilfreigaben SET verbraucht = '' WHERE freigabe = ? AND schluessel = ?", (zeile["freigabe"], zeile["schluessel"]))
