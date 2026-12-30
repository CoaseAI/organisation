"""Regeln des Planprüfers an einer Planung (Z-38 A-k7, Feature F-178). Struktur, Checkliste und Hash des Eingabepakets stehen ohne Datenbank in `planpruefer`.

Alles hier wirkt nur, wenn der Planprüfer eingeschaltet ist (`eingeschaltet`, Standard aus) und die Planung nicht aus dem Bestand kommt
(`planungen.planpruefung` alt): `gilt`. Sonst laufen Antrag, Erteilung und Ablehnung wie bisher; nur ein Antrag mit Verwerfliste oder Aufträgen wird
verweigert. Die Zurückstellungen eines Antrags gelten immer (S-488, S-695), auf genau einem Weg: `planung.zurueckstellungen_abgleichen`.
S-483 (G-9, G-16, Z36-k7, k7-Richtwert): Prüfvermerk `planung.pruefung`, Richtwert und Verwerfliste. Werte (Sätze) und die Identität des Planprüfers setzt der
Gründer; hier steht keiner.
S-484 (G-23, k7-Zurueck, k7-Ablehnen, k7-Auftraege): Urteil aus der Schwere, Zurückstellungen und Aufträge im Planantrag, Ablehnen mit Pflichtart, und die
Bedingungen der Planfreigabe als nur lesende Funktion ohne Erteilungsrecht (`bedingungen_pruefen`). Der Planprüfer selbst lehnt nichts ab und erteilt nichts.
S-484, Werkzeug-Teil (Eintrag 102): die Vormerkung in Phase B erreicht der E-PO über das Werkzeug `backlog.zurueckstellung_vormerken`, nur mit dem Schalter
`backlog.VORMERKEN_SCHALTER` des Gründers, ausgeliefert aus (`vormerkung_buchen`).
S-485 (G-31, k7-Bericht, k7-Impuls-Rueckgabe): Prüfauftrag im Takt, Bericht in der Vorlage, Bericht am Impuls des Ablehnenden. Ein Modell startet hier niemand.
S-486 (G-24), S-1676 (V1): Einschalten nur durch den Gründer und nur mit gültigem, gebuchtem Probelauf: `./firma planpruefer einschalten --grund …`.
S-485, Rechte-Teil (Entscheidung des Gründers 03.12.: jetzt bauen, ausgeschaltet): die Werkzeuge `planpruefung_lesen` und `pruefung_abgeben` an der Plattform
backlog für die Identität des Planprüfers, und der Weckweg (`wecken`, Art `planpruefer_bericht`). Alles hängt am Schalter `planpruefer_werkzeug_schalter`
(`werkzeug_an`): ohne Zeile, mit anderem Stand als `an` oder unlesbar aus. Schreiben nur `_werkzeug_schalten`, nur der Gründer im eigenen Terminal
(`./firma planpruefer werkzeug-einschalten|werkzeug-ausschalten --grund …`). Kein Werkzeug, keine Konfiguration, keine Vollmacht und kein Dauerauftrag setzt ihn.
Weckweg (S-867, Z-44): Die Weck-Tabelle hat die Zeile `planpruefer_bericht` (wer planpruefer, weckt true), `weckregeln.REGELN` kennt sie, und `planung.faellige_arbeit`
nimmt `wecken` auf. Mit Schalter an und beantragter Planung weckt der Takt den Planprüfer zum Bericht (Lauf `planpruefer_bericht`), mit Schalter aus niemanden.
Fehlt die Zeile im Modell, nennt der Takt die Arbeit unter `uebersprungen` (`weckregel_ohne_zeile`) und startet keinen Lauf (fail-closed).
Checked by: tests/test_z44_planpruefer_wecken.py.
S-487 (R-11, R-11b, GA-Z01, GC-Z01): Option b der Planfreigabe hinter einem eigenen Schalter des Gründers, ausgeliefert aus (`option_b_pruefen`).
S-691 (Z36-k6, SV-16, R-35, Z-38 A-k6): Ersetzen und Schärfen eines Story- oder Feature-Kriteriums nach der Planfreigabe mit Prüfbericht zum Plan-Hash nach der
Änderung, Erteilung durch den Architekten und Fortschreibung der Planfreigabe, hinter einem eigenen Schalter des Gründers, ausgeliefert aus (`k6_schalter`).
S-692 (R-35, k6-Zwischen, C-09 Teil 1, Z-38 A-k6): Zwischenfreigaben der Art kriterium an einer Story in einem freigegebenen Ziel liegen beim Architekten statt
beim Gründer und gehen nur mit Prüfbericht, hinter einem zweiten Schalter des Gründers, ausgeliefert aus (`zwischen_schalter`).
Checked by: tests/test_planpruefung.py, tests/test_planfreigabe.py, tests/test_planpruefung_bericht.py, tests/test_planpruefung_schalter.py,
tests/test_s485_rechte.py, tests/test_s487_option_b.py, tests/test_s691_kriterien_k6.py, tests/test_s692_zwischenfreigabe.py, tests/test_s484_vormerken_werkzeug.py.
S-1677: Beilage zum Eingabepaket (`beilage`): Rechte, Testsuiten, Unterlagen und Außenschritte aus Modell und Datenbank, ohne Freitext, neben dem Planinhalt.
Checked by: tests/test_planpruefung_beilage.py.
"""
import hashlib
import json
import math
import re
import secrets
import sqlite3

import fristuhr
import handlung_weg
import kern
import planlinter
import planpruefer

SPALTE = "planpruefung"
LISTEN = ("verwerfliste", "zurueckstellungen", "auftraege")  # Felder im `gegenstand` des Planantrags, die in den Planinhalt eingehen
SAETZE = ("satz_story_usd", "satz_aussenschritt_usd")  # laufzeit/konfiguration.json; ändert nur der Gründer, kein Standardwert


AN, AUS = "an", "aus"
BESTANDEN, NICHT_BESTANDEN = "bestanden", "nicht_bestanden"


def _agent_modell(agent):
    """Das Modell der Rolle des Agenten; None, wenn es ihn nicht mehr gibt oder er archiviert ist."""
    m = kern.modell()
    daten = m["agents"].get(agent)
    return None if daten is None or daten.get("status") == "archiviert" else kern.modell_von(daten, m)


def _fingerabdruck(modell):
    return planpruefer.fingerabdruck(_auftrag_text("{kennung}", "{plan_hash}"), modell)


def _geaendert(alt, agent):
    """Was sich seit dem Probelauf geändert hat. Lässt sich die Checkliste nicht lesen, gilt sie als geändert (fail-closed)."""
    try:
        jetzt = _fingerabdruck(_agent_modell(agent))
    except kern.Verweigert:
        return ["checkliste"]
    return sorted(k for k, wert in jetzt.items() if wert is None or alt.get(k) != wert)


def _letzte_buchung(db):
    return db.execute("SELECT * FROM planprobe_buchungen ORDER BY rowid DESC LIMIT 1").fetchone()


def probelauf_hindernis(db):
    """V1 (S-1676): None, wenn der zuletzt gebuchte Probelauf bestanden, nicht widerrufen und unverändert gültig ist, sonst (Grund, Daten). Nur die jüngste
    Buchung zählt: Ein Widerruf oder ein späterer Fehlschlag holt keinen früheren Probelauf zurück. Kein Schalter, keine Konfiguration und kein Parameter
    geht in diese Prüfung ein. Liest nur."""
    zeile = _letzte_buchung(db)
    if zeile is None or zeile["widerrufen"]:
        return "probelauf_fehlt", {}
    if zeile["ergebnis"] != BESTANDEN:
        return "probelauf_nicht_bestanden", {"probe": zeile["probe"]}
    geaendert = _geaendert(json.loads(zeile["fingerabdruck"]), zeile["agent"])
    if geaendert:
        return "probelauf_veraltet", {"probe": zeile["probe"], "geaendert": geaendert}
    return None


def eingeschaltet(db):
    """G-24, V1: an nur, wenn die letzte Entscheidung des Gründers ihn einschaltet, nach der jüngsten Buchung getroffen ist und der gebuchte Probelauf weiter
    gilt (`probelauf_hindernis`). Sonst aus. Eine neue Buchung schaltet darum nie wieder ein: Das entscheidet der Gründer erneut (S-1676 k2)."""
    zeile = db.execute("SELECT rowid AS nr, stand FROM planpruefer_schalter ORDER BY rowid DESC LIMIT 1").fetchone()
    if zeile is None or zeile["stand"] != AN or probelauf_hindernis(db) is not None:
        return False
    return zeile["nr"] > _letzte_buchung(db)["schalter_vorher"]


def ausgeschaltet(db, **daten):
    """Die Weigerung planpruefer_ausgeschaltet, mit der Ursache aus dem Probelauf, wenn es daran liegt."""
    hindernis = probelauf_hindernis(db)
    if hindernis:
        daten = {**daten, "ursache": hindernis[0], **hindernis[1]}
    return kern.Verweigert("planpruefer_ausgeschaltet", **daten)


def _modell_wie_geprueft(db, wer):
    """Berichte an echten Planungen nur mit dem Modell des Probelaufs, auch für eine andere benannte Identität und für den Lauf selbst (Ersatz, Wunsch)."""
    zeile = _letzte_buchung(db)
    if zeile is None:
        return  # ohne Probelauf gilt der Planprüfer nicht (`gilt`, davor geprüft)
    geprueft = json.loads(zeile["fingerabdruck"])["modell"]
    lauf = kern.kontext()["lauf"]
    im_lauf = ((kern.lauf_daten(lauf) or {}) if lauf else {}).get("modell")
    if _agent_modell(wer) != geprueft or (im_lauf and im_lauf != geprueft):
        raise kern.Verweigert("probelauf_veraltet", geaendert=["modell"], probe=zeile["probe"])


def gilt(db, kennung):
    import planung
    return eingeschaltet(db) and planung.regel_gilt(db, kennung, SPALTE)


# --- Listen im Planantrag -------------------------------------------------

def listen(gegenstand):
    """Die nicht leeren `LISTEN` aus dem Gegenstand eines Antrags."""
    return {name: gegenstand[name] for name in LISTEN if gegenstand.get(name)}


def listen_der_planung(db, kennung):
    """Die Listen des aktuellen Antrags der Planung; ohne Antrag keine, auch nicht die eines abgelehnten, wenn die Planung wieder in der Vorlage ist."""
    zeile = db.execute("SELECT f.gegenstand FROM planungen p JOIN freigaben f ON f.id = p.freigabe "
                       "WHERE p.id = ? AND p.status IN ('beantragt', 'freigegeben', 'abgeschlossen')", (kennung,)).fetchone()
    return listen(json.loads(zeile["gegenstand"])) if zeile else {}


def _zeilen(name, liste, felder):
    if not isinstance(liste, list) or not all(isinstance(z, dict) and set(z) == set(felder) for z in liste):
        raise kern.Verweigert(f"{name}_ungueltig", felder=sorted(felder))
    return liste


def _kette_oben(db, eintrag):
    """Die Kennungen über dem Eintrag, von unten nach oben."""
    oben, zeile = [], eintrag
    while zeile is not None and zeile["parent"]:
        oben.append(zeile["parent"])
        zeile = db.execute("SELECT * FROM eintraege WHERE id = ?", (zeile["parent"],)).fetchone()
    return oben


def _verwerfliste_pruefen(db, kennung, liste):
    """G-9: Jede Zeile nennt eine Story oder ein Feature unter einem Ziel der Planung, das nicht am Ende ist, mit Grund, keine doppelt und keine unter einer
    anderen genannten."""
    import planung
    ziele = set(planung._ziele(db, kennung))
    for zeile in _zeilen("verwerfliste", liste, ("eintrag", "grund")):
        kern.pflicht(eintrag=zeile["eintrag"], grund=zeile["grund"])
    genannt = [z["eintrag"] for z in liste]
    for zeile in liste:
        if len(zeile["grund"]) > planung.GO_TEXT_MAX:
            raise kern.Verweigert("text_zu_lang:grund", hoechstens=planung.GO_TEXT_MAX)
        eintrag = db.execute("SELECT * FROM eintraege WHERE id = ?", (zeile["eintrag"],)).fetchone()
        oben = _kette_oben(db, eintrag) if eintrag is not None else []
        if (eintrag is None or eintrag["ebene"] not in ("feature", "story") or eintrag["status"] in planung.ENDE or not ziele & set(oben)
                or genannt.count(zeile["eintrag"]) > 1 or set(genannt) & set(oben)):
            raise kern.Verweigert("verwerfliste_ungueltig", eintrag=zeile["eintrag"])


def listen_pruefen(db, kennung, gegenstand):
    """Vor dem Antrag: liefert die geprüften Listen, {} ohne eine. Solange der Planprüfer nicht gilt, wird ein Antrag mit Verwerfliste oder Aufträgen verweigert
    (`planpruefer_ausgeschaltet`), statt sie still zu übergehen; seine Zurückstellungen prüft `planung.antrag_pruefen` in jedem Fall (S-488, S-695)."""
    if gegenstand is None:
        return {}
    gewaehlt = listen(gegenstand)
    if not gewaehlt:
        return {}
    if not gilt(db, kennung):
        nur_mit_pruefer = sorted(set(gewaehlt) - {"zurueckstellungen"})
        if nur_mit_pruefer:
            raise ausgeschaltet(db, listen=nur_mit_pruefer)
        return {}
    _verwerfliste_pruefen(db, kennung, gewaehlt.get("verwerfliste", []))
    _zurueckstellungen_pruefen(db, kennung, gewaehlt)
    _auftraege_pruefen(db, kennung, gewaehlt.get("auftraege", []))
    return gewaehlt


def verworfene(gewaehlt):
    return {z["eintrag"] for z in gewaehlt.get("verwerfliste", [])}


def verwerfmenge(db, gewaehlt):
    """Die Einträge der Verwerfliste samt allem darunter."""
    ids = verworfene(gewaehlt)
    return ids.union(*({z["id"] for z in db.execute(kern.NACHFAHREN_SQL, (kennung,))} for kennung in ids))


def in_den_planinhalt(inhalt, gewaehlt):
    """Die Listen im Planinhalt, in vorhandenen Teilen (`PLANINHALT_TEILE` bleibt): die Verwerfliste als Knoten der Art verwerfen, die Aufträge an den Architekten
    als Knoten der Art auftrag, die Zurückstellungen stehen schon in der Zurückstellungsliste (`planung.planinhalt`)."""
    inhalt["geplante_knoten"] += [{"art": "verwerfen", "eintrag": z["eintrag"], "grund": z["grund"]}
                                  for z in sorted(gewaehlt.get("verwerfliste", []), key=lambda z: z["eintrag"])]
    inhalt["geplante_knoten"] += [{"art": "auftrag", **z} for z in sorted(gewaehlt.get("auftraege", []), key=lambda z: z["kennung"])]
    return inhalt


def erteilung_pruefen(db, kennung, mensch):
    """Vor der Wirkung der Planfreigabe. Trägt der Antrag eine Verwerfliste, Aufträge oder eine noch nicht eingetragene
    Zurückstellung, erteilt ihn nur der Gründer im eigenen Terminal: Verwerfen und Zurückstellen sind seine
    Handlungen, und kein Dauerauftrag und keine Vollmacht deckt sie. Nach dem Ausschalten wird verweigert, nicht still ohne die Liste freigegeben."""
    import zielblick
    gewaehlt = listen_der_planung(db, kennung)
    schon = zielblick.zurueckgestellt(db, kennung)
    nur_mit_pruefer = set(gewaehlt) - {"zurueckstellungen"}
    neu = [z for z in gewaehlt.get("zurueckstellungen", []) if z["kriterium"] not in schon]
    if not nur_mit_pruefer and (not neu or not gilt(db, kennung)):
        return  # S-488: neue Zurückstellungen macht auch ohne Planprüfer nur der Gründer im eigenen Terminal wirksam (`planung._zurueckstellungen_wirksam`)
    if not gilt(db, kennung):
        raise ausgeschaltet(db, ersatz="Ablehnen und ohne Listen neu beantragen.")
    handlung_weg.nur_gruender_terminal(mensch, "freigabe.erteilen")


def tore_der_erteilung(db, kennung, ohne):
    """S-464 (G-25): jede Lücke gelöst; S-539 (B-k12): der Messplan; S-518 (B-k4): der Plan-Linter. Alle ohne das, was der Antrag verwirft; die Weigerung rollt die Erteilung zurück."""
    import ausfuehrbarkeit
    import messplan
    ausfuehrbarkeit.pruefen(db, kennung, "planfreigabe", kern.modell(), ohne=ohne)
    messplan.tor(db, kennung, ohne=ohne)  # S-539 (B-k12)
    planlinter.tor(db, kennung, ohne=ohne, vorgemerkt=[z["kriterium"] for z in listen_der_planung(db, kennung).get("zurueckstellungen", [])])


def verwerfliste_vorbereiten(db, kennung):
    """G-9: alle Prüfungen des Verwerfens, ohne zu schreiben. Läuft an einem Eintrag noch Arbeit, wird er vorgemerkt (wie `--nach-lauf`).
    Eine Vormerkung kann noch scheitern: Was darunter ein leeres Pflichtfeld hat, hält deshalb die Erteilung auf (`vorlage_pflichtfeld_leer`)."""
    import backlog
    import planung
    vorbereitet = [(z, backlog._verwerfen_pruefen(db, "gruender", z["eintrag"], nach_lauf=True)) for z in listen_der_planung(db, kennung).get("verwerfliste", [])]
    bleibt = verwerfmenge(db, {"verwerfliste": [z for z, p in vorbereitet if p["hindernis"]]})
    luecken = [l for l in planung._vorlage_felder_luecken(db, kennung) if l.partition(":")[0] in bleibt]
    if luecken:
        raise kern.Verweigert("vorlage_pflichtfeld_leer", luecken=luecken, ersatz="An diesen Einträgen läuft noch Arbeit, sie würden nur vorgemerkt. Nach dem Lauf "
                              "erneut erteilen, oder ablehnen und die Felder füllen.")
    if bleibt:  # auch die anderen Tore gelten für das, was nur vorgemerkt würde
        tore_der_erteilung(db, kennung, verwerfmenge(db, listen_der_planung(db, kennung)) - bleibt)
    return vorbereitet


def verwerfliste_wirken(db, vorbereitet, m):
    """G-9: Die Verwerfliste wirkt in der Transaktion der Freigabe, also vor dem nächsten Durchgang des Takts."""
    import backlog
    for zeile, pruefung in vorbereitet:
        if pruefung["hindernis"]:
            backlog._vormerken(db, "mensch:gruender", "gruender", zeile["eintrag"], zeile["grund"], pruefung)
        else:
            backlog._verwerfen(db, "mensch:gruender", "gruender", zeile["eintrag"], zeile["grund"], m, pruefung=pruefung)


# --- Zurückstellungen und Aufträge im Planantrag (S-484) --------------------

def _kriterium_pruefen(db, zeile, menge, schon):
    """Kriterium und Grund einer Zurückstellung, in der Liste des Antrags wie in der Vormerkung."""
    import ergebnisse
    import planung
    import zielblick
    kern.pflicht(kriterium=zeile["kriterium"], grund=zeile["grund"])
    if len(zeile["grund"]) > planung.GO_TEXT_MAX:
        raise kern.Verweigert("text_zu_lang:grund", hoechstens=planung.GO_TEXT_MAX)
    teile = zielblick.traeger_lesen(zeile["kriterium"])
    if teile is None or zeile["kriterium"] != f"{teile[0]}:{teile[1]}":
        raise kern.Verweigert("kriterium_ungueltig", erwartet="<Z-n|E-n>:<Schlüssel>, etwa Z-3:k1")
    if teile[0] not in menge:
        raise kern.Verweigert("kriterium_nicht_in_planung", kriterium=zeile["kriterium"], erlaubt=menge)
    if ergebnisse.aktuelle_version(db, *teile) is None:
        raise kern.Verweigert("kriterium_unbekannt", kriterium=zeile["kriterium"])
    if zeile["kriterium"] in schon:
        raise kern.Verweigert("bereits_zurueckgestellt", kriterium=zeile["kriterium"])


def _zurueckstellungen_pruefen(db, kennung, gewaehlt):
    """k7-Zurueck (R-18): Jede Zeile nennt ein Ziel- oder Epic-Kriterium der Planung, den Grund und die betroffenen Träger. Die Träger rechnet danach
    `planung.zurueckstellungen_abgleichen` (S-695); weicht die Angabe ab, wird verweigert (`traeger_abweichend`). Eine schon eingetragene gehört dort in die Liste."""
    import zielblick
    liste = _zeilen("zurueckstellungen", gewaehlt.get("zurueckstellungen", []), ("kriterium", "grund", "traeger"))
    menge, gesehen = zielblick.ziel_menge(db, kennung), set()
    for zeile in liste:
        _kriterium_pruefen(db, zeile, menge, gesehen)
        gesehen.add(zeile["kriterium"])


def vorgemerkt(gewaehlt):
    """Die Zurückstellungen des Antrags in der Form von `zielblick.zurueckgestellt`. Sie zählen nur in der Prüfung genau dieses Antrags und seiner Erteilung."""
    return {z["kriterium"]: {"mensch": "", "ts": "", "grund": z["grund"]} for z in gewaehlt.get("zurueckstellungen", [])}


def stand_der_abdeckung(db, kennung):
    """(ohne, vorgemerkt) für `zielblick.abdeckung` ohne Angabe: Liegt ein Antrag vor, gelten seine Listen wie in Antrag und Erteilung, sonst die Vormerkungen.
    Ohne geltenden Planprüfer keines von beidem: Eine Zurückstellung zählt dann erst mit der Erteilung (S-488)."""
    zeile = db.execute("SELECT status FROM planungen WHERE id = ?", (kennung,)).fetchone()
    if zeile is None or zeile["status"] != "beantragt" or not gilt(db, kennung):
        return set(), vorgemerkt_in_phase_b(db, kennung)
    gewaehlt = listen_der_planung(db, kennung)
    return verworfene(gewaehlt), vorgemerkt(gewaehlt)


def zurueckstellungen_zuruecknehmen(db, kennung, akteur, kriterium=None, grund=None):
    """Mit der Planfreigabe fallen die Zurückstellungen, die erst sie wirksam gemacht hat. Was der Gründer selbst zurückgestellt hat, bleibt. Im Impuls.
    Nachbesserung S-484 (Eintrag 108): Mit `kriterium` fällt nur diese eine, auf dem Weg `planung.zurueckstellung_zuruecknehmen_mensch`; die Kette trägt
    dann `weg` und den sha256 von `grund`, nie den Wortlaut. Ohne `kriterium` unverändert alle. Liefert die zurückgenommenen Kriterien."""
    if kriterium is None:
        weg = [z["kriterium"] for z in db.execute("SELECT kriterium FROM zurueckstellung_planfreigabe WHERE planung = ? ORDER BY kriterium", (kennung,))]
    else:
        weg = [z["kriterium"] for z in db.execute("SELECT kriterium FROM zurueckstellung_planfreigabe WHERE planung = ? AND kriterium = ?", (kennung, kriterium))]
    if not weg:
        return []
    for k in weg:
        db.execute("DELETE FROM kriterium_zurueckgestellt WHERE planung = ? AND kriterium = ?", (kennung, k))
        db.execute("DELETE FROM zurueckstellung_planfreigabe WHERE planung = ? AND kriterium = ?", (kennung, k))
    if not db.execute("SELECT 1 FROM kriterium_zurueckgestellt WHERE planung = ?", (kennung,)).fetchone():
        db.execute("UPDATE planungen SET zurueckstellung_akteur = '', zurueckstellung_herkunft = '' WHERE id = ?", (kennung,))
    daten = {"planung": kennung, "kriterien": weg}
    if kriterium is not None:
        daten.update(weg="gruender_terminal", grund_sha256=hashlib.sha256((grund or "").encode("utf-8")).hexdigest())
    kern.nachweis("planung.zurueckstellung_zurueckgenommen", daten, akteur=akteur, db=db)
    return weg


# --- Vormerkung in Phase B (S-484, k7-Zurueck) ------------------------------

def vorgemerkt_in_phase_b(db, kennung):
    """Die Vormerkungen der Planung in der Form von `zielblick.zurueckgestellt`; {} solange der Planprüfer nicht gilt."""
    zeilen = db.execute("SELECT kriterium, grund, ts FROM zurueckstellung_vorgemerkt WHERE planung = ? ORDER BY kriterium", (kennung,)).fetchall()
    return {z["kriterium"]: {"mensch": "", "ts": z["ts"], "grund": z["grund"], "vorgemerkt": True} for z in zeilen} if zeilen and gilt(db, kennung) else {}


def _wirkende_vormerkungen(db, kennung, gewaehlt):
    """Die Vormerkungen, ohne die ein Kriterium offen wäre: nicht getragen, nicht erfüllt, nicht vom Gründer zurückgestellt, im Ziel der Planung und nicht in
    der Liste `zurueckstellungen` von `gewaehlt`. Die Einträge seiner Verwerfliste tragen nichts."""
    import zielblick
    da = {k: z for k, z in vorgemerkt_in_phase_b(db, kennung).items() if k not in vorgemerkt(gewaehlt)}
    if not da:
        return {}
    matrix = zielblick.abdeckung(db, kennung, verworfene(gewaehlt), {**vorgemerkt(gewaehlt), **da})["matrix"]
    return {z["kriterium"]: da[z["kriterium"]] for z in matrix if z["kriterium"] in da and z.get("zurueckgestellt", {}).get("vorgemerkt")}


def vormerkungen_der_vorlage(db, kennung):
    """Bis zum Antrag: die wirkenden Vormerkungen samt gerechneten Trägern, so gehören sie in die Liste `zurueckstellungen` des Planantrags. {} ohne eine. Dazu
    die schon eingetragenen Zurückstellungen: Nennt der Antrag eine Liste, gehört jede hinein (`planung.zurueckstellungen_abgleichen`). Trägt der Antrag auch eine Verwerfliste, zählen deren Einträge nicht als Träger, die Weigerung `traeger_abweichend` nennt dann die gerechneten."""
    import planung
    import zielblick
    da = _wirkende_vormerkungen(db, kennung, {}) if planung._planung(db, kennung)["status"] in ("einheiten", "teams", "vorlage") else {}
    if not da:
        return {}
    menge = zielblick.ziel_menge(db, kennung)
    eingetragen = {k: z for k, z in zielblick.zurueckgestellt(db, kennung).items() if k.partition(":")[0] in menge and k not in da}
    transitiv = zielblick.transitiv_der_planung(db, kennung, {**zielblick.zurueckgestellt(db, kennung), **da})
    return {"zurueckstellungen_vorgemerkt": [{"kriterium": k, "grund": z["grund"], "traeger": sorted(c for c, wurzeln in transitiv.items() if k in wurzeln)}
                                             for k, z in sorted({**eingetragen, **da}.items())]}


def vormerkungen_loeschen(db, kennung):
    db.execute("DELETE FROM zurueckstellung_vorgemerkt WHERE planung = ?", (kennung,))


@kern.antwortet
def zurueckstellung_vormerken(planung_id, kriterium, grund):
    """Der benannte Weg in Phase B: Der E-PO einer beteiligten Einheit merkt ein Ziel- oder Epic-Kriterium zum Zurückstellen vor, das in dieser Planung niemand
    trägt. Ist es schon gedeckt, wird verweigert, trägt es später doch jemand, wirkt die Vormerkung nicht. Es hält dann in Phase B und C nicht auf. Gedeckt ist es damit nicht: Der Planantrag zählt nur seine eigene Liste `zurueckstellungen`, wirksam wird sie
    nur mit der Erteilung durch den Gründer, und ein Impuls löscht die Vormerkung. S-484 (Eintrag 102): Ein Agent erreicht das über das Werkzeug
    `backlog.zurueckstellung_vormerken`, nur bei eingeschaltetem Schalter `backlog.VORMERKEN_SCHALTER`; kein Befehl ruft es auf. Prüfungen und Wirkung stehen
    in `vormerkung_buchen`.
    Weigert zurueckstellung_vormerken_aus (nur über MCP), nur_e_po, planpruefer_ausgeschaltet, planung_nicht_in_phase_einheiten, einheit_nicht_in_planung,
    pflichtfeld_leer, text_zu_lang:grund, kriterium_ungueltig, kriterium_nicht_in_planung, kriterium_unbekannt, bereits_zurueckgestellt, kriterium_gedeckt."""
    m = kern.modell()
    wer = kern.ich(m)
    with kern.transaktion() as db:
        return vormerkung_buchen(db, planung_id, kriterium, grund, wer, m)


def vormerkung_buchen(db, planung_id, kriterium, grund, wer, m):
    """Die Prüfungen und die Wirkung von `zurueckstellung_vormerken` in der offenen Transaktion, für das Verb und das Werkzeug (S-484, Eintrag 102). Auf dem
    Weg über MCP (`kern.im_mcp_aufruf`) zuerst der Schalter des Werkzeugs, vor jeder anderen Prüfung, gleich welches Werkzeug hierher führt (wie
    `bericht_buchen`); der Weg ohne MCP bleibt, wie er ist. `wer` ist die Identität aus `kern.ich`."""
    import backlog
    import planung
    import zielblick
    if kern.im_mcp_aufruf():
        backlog.vormerken_frei(db)
    einheit = planung._einheit_des_e_po(wer, m)
    plan = planung._planung(db, planung_id)
    if not gilt(db, planung_id):
        raise ausgeschaltet(db)
    if plan["status"] != "einheiten":
        raise kern.Verweigert("planung_nicht_in_phase_einheiten", status=plan["status"])
    planung._einheit_der_planung_pruefen(db, planung_id, einheit, m)
    schon = {**zielblick.zurueckgestellt(db, planung_id), **vorgemerkt_in_phase_b(db, planung_id)}
    _kriterium_pruefen(db, {"kriterium": kriterium, "grund": grund}, zielblick.ziel_menge(db, planung_id), schon)
    deckung = next(z["grund"] for z in zielblick.abdeckung(db, planung_id)["matrix"] if z["kriterium"] == kriterium)
    if deckung:
        raise kern.Verweigert("kriterium_gedeckt", kriterium=kriterium, deckung=deckung)
    ts = kern.jetzt_iso()
    db.execute("INSERT INTO zurueckstellung_vorgemerkt (planung, kriterium, grund, von, ts) VALUES (?, ?, ?, ?, ?)",
               (planung_id, kriterium, grund, wer["id"], ts))
    db.execute("UPDATE planungen SET geaendert = ? WHERE id = ?", (ts, planung_id))
    status = planung._einheiten_abschliessen(db, planung_id, m)
    kern.nachweis("planung.zurueckstellung_vorgemerkt", {"planung": planung_id, "kriterium": kriterium, "einheit": einheit, "status": status,
                                                          "grund_sha256": hashlib.sha256(grund.encode("utf-8")).hexdigest()}, db=db)
    return {"planung": planung_id, "kriterium": kriterium, "status": status}


def weg_vor_dem_start(db, kennung):
    """k7-Zurueck: Vor dem Start der ersten Story stellen Architekt und Agenten nur über den Planantrag zurück, danach bleibt es beim Gründer im eigenen
    Terminal. Sein eigener Weg bleibt in jedem Status. Ohne Wirkung, solange der Planprüfer nicht gilt."""
    import planung
    if db.execute("SELECT 1 FROM planungen WHERE id = ?", (kennung,)).fetchone() is None or not gilt(db, kennung):
        return
    if (kern.architekt_auftrag() or kern.agent_umgebung_roh()) and not planung._gezogen(db, kennung):
        raise kern.Verweigert("zurueckstellen_nur_im_planantrag", ersatz="Liste `zurueckstellungen` im Planantrag.")


def _letzte_zielfreigabe(db, ziel):
    """Die letzte erteilte Zielfreigabe des Ziels samt B (`b_eur`, None ohne Zeile in `zielfreigabe_b`), sonst None. Liest nur."""
    for zeile in db.execute("SELECT f.id, f.gegenstand, b.b_eur FROM freigaben f LEFT JOIN zielfreigabe_b b ON b.freigabe = f.id "
                            "WHERE f.art = 'ziel' AND f.status = 'erteilt' ORDER BY f.rowid DESC"):
        if json.loads(zeile["gegenstand"]).get("eintrag") == ziel:
            return zeile
    return None


def freigabewert_eur(db, ziel):
    """B des Ziels: der Wert in `zielfreigabe_b` zu seiner letzten erteilten Zielfreigabe. Ein Wert im Gegenstand des Antrags zählt nicht, den schriebe der
    Antragsteller. None ohne Wert; es gibt keinen Vorgabewert. Schreiben nur `b_setzen_mensch`, der Gründer im eigenen Terminal (Nachbesserung S-483)."""
    zeile = _letzte_zielfreigabe(db, ziel)
    return zeile["b_eur"] if zeile is not None and _zahl(zeile["b_eur"]) else None


@kern.antwortet
def b_setzen_mensch(mensch, ziel, b_eur):
    """`./firma planpruefer b-setzen <Z-n> --betrag <EUR> --mensch gruender` (Nachbesserung S-483, k7-Richtwert „Richtwert ≤ Planbudget ≤ B“, KA-Ziel „Ziel
    freigeben (mit B)“): B des Ziels an seiner letzten erteilten Zielfreigabe. Nur der Gründer im eigenen Terminal, nie auf dem Weg des Architekten (auch nicht
    mit Dauerauftrag oder Vollmacht), nie in der Stab-Sitzung, nie für einen Agenten (`nur_gruender_terminal`). Den Wert nennt der Gründer, es gibt keinen
    Vorgabewert. Einmal je Zielfreigabe: Ein anderes B kommt mit einer neuen Zielfreigabe, eine Erhöhung über B folgt den Regeln der Zielmittel (k8).
    Weigert nur_gruender_terminal, b_ungueltig, zielfreigabe_fehlt, b_bereits_gesetzt."""
    handlung_weg.nur_gruender_terminal(mensch, "planpruefer.b_setzen")
    akteur = kern.mensch_pruefen(mensch)
    # Geprüft wird auch der gespeicherte, auf Cent gerundete Wert: Ein Betrag unter 0,005 EUR würde sonst als 0.0 gespeichert, `freigabewert_eur` läse None
    # und `b_bereits_gesetzt` sperrte jeden Korrekturversuch (Nachbesserung S-483, Befund 3).
    if not _zahl(b_eur) or not _zahl(round(float(b_eur), 2)):
        raise kern.Verweigert("b_ungueltig", erwartet="Betrag in EUR größer 0, auf Cent gerundet")
    with kern.transaktion() as db:
        zeile = _letzte_zielfreigabe(db, ziel)
        if zeile is None:
            raise kern.Verweigert("zielfreigabe_fehlt", ziel=ziel, ersatz="B gehört zu einer erteilten Zielfreigabe.")
        if zeile["b_eur"] is not None:
            raise kern.Verweigert("b_bereits_gesetzt", ziel=ziel, freigabe=zeile["id"], b_eur=zeile["b_eur"])
        betrag = round(float(b_eur), 2)
        db.execute("INSERT INTO zielfreigabe_b (freigabe, b_eur, ts) VALUES (?, ?, ?)", (zeile["id"], betrag, kern.jetzt_iso()))
        kern.nachweis("planpruefer.b_setzen", {"ziel": ziel, "freigabe": zeile["id"], "b_eur": betrag}, akteur=akteur, db=db)
    return {"ziel": ziel, "freigabe": zeile["id"], "b_eur": betrag}


def b_pruefen(db, inhalt, streng=False):
    """Je Ziel: Planbudget ≤ B, sonst `budget_ueber_b`. `streng`: ohne B wird verweigert (`b_fehlt`)."""
    je_ziel = {}
    for zeile in inhalt["budget"]:
        je_ziel[zeile["ziel"]] = je_ziel.get(zeile["ziel"], 0) + zeile["betrag_eur"]
    for ziel, betrag in sorted(je_ziel.items()):
        b = freigabewert_eur(db, ziel)
        if b is None and streng:
            raise kern.Verweigert("b_fehlt", ziel=ziel)
        if b is not None and round(betrag, 2) > b:
            raise kern.Verweigert("budget_ueber_b", ziel=ziel, planbudget_eur=round(betrag, 2), b_eur=b)


def _kosten_pruefen(db, kennung, auftraege):
    """Die Summe der Kosten liegt in B. Fehlen Kosten oder B, gilt sie als darüber."""
    import planung
    werte = [freigabewert_eur(db, ziel) for ziel in planung._ziele_offen(db, kennung)]
    if not werte or None in werte or not all(_zahl(z["kosten_eur"]) for z in auftraege) or round(sum(z["kosten_eur"] for z in auftraege), 2) > sum(werte):
        raise kern.Verweigert("kosten_ueber_b")


def _auftraege_pruefen(db, kennung, liste):
    """k7-Auftraege: Aufträge an den Architekten im Planinhalt, je mit Kennung, Zweck und Kosten; zusammen in B."""
    for zeile in _zeilen("auftraege", liste, ("kennung", "zweck", "kosten_eur")):
        kern.pflicht(kennung=zeile["kennung"], zweck=zeile["zweck"])
    if len({z["kennung"] for z in liste}) != len(liste):
        raise kern.Verweigert("auftraege_ungueltig", doppelt=True)
    if liste:
        _kosten_pruefen(db, kennung, liste)


def auftrag_gedeckt(db, kennung, auftrag):
    """Steht der Auftrag im Planinhalt der laufenden, freigegebenen Planung, und liegen die Kosten in B? Nur lesend, `auftrag_mensch` zeigt es. Die Ausnahme
    von der eigenen Freigabe ist ein Recht und bleibt aus."""
    import planung
    if not gilt(db, kennung) or planung._planung(db, kennung)["status"] != "freigegeben":
        raise kern.Verweigert("auftrag_ausserhalb_planinhalt", auftrag=auftrag)
    knoten = [k for k in planung.planinhalt(db, kennung)["geplante_knoten"] if k["art"] == "auftrag"]
    if auftrag not in [k["kennung"] for k in knoten]:
        raise kern.Verweigert("auftrag_ausserhalb_planinhalt", auftrag=auftrag)
    _kosten_pruefen(db, kennung, knoten)


# --- Bedingungen der Planfreigabe (S-484), nur lesend -----------------------

def budget_pruefen(db, kennung):
    """Budget ist Pflichtteil des Planantrags: jedes offene Ziel hat eines für diese Planung, sonst `budget_fehlt`."""
    import planung
    if not gilt(db, kennung):
        return
    ohne = [z for z in planung._ziele_offen(db, kennung)
            if db.execute("SELECT 1 FROM ziel_budgets WHERE ziel = ? AND planung = ?", (z, kennung)).fetchone() is None]
    if ohne:
        raise kern.Verweigert("budget_fehlt", ziele=ohne)


def bedingungen_pruefen(db, kennung, m=None):
    """Die Bedingungen, unter denen die Planfreigabe nicht beim Gründer liegen muss (k7), ohne zu erteilen: Ziele freigegeben, Richtwert ≤ Planbudget ≤ B, und
    ein bestandener Prüfvermerk eines unabhängigen Planprüfers zu genau diesem Plan-Hash und Eingabepaket. Die Planfreigabe durch den Gründer hängt nicht
    daran. Weigert planpruefer_ausgeschaltet, ziel_nicht_freigegeben, budget_fehlt, richtsatz_fehlt, planbudget_unter_richtwert, b_fehlt, budget_ueber_b,
    pruefung_fehlt, pruefung_anderer_plan, pruefung_eingabe_abweichend, pruefer_nicht_unabhaengig, nur_planpruefer, pruefung_nicht_bestanden, pruefung_ohne_h5 (der
    Bericht erfüllt H-5 nicht, etwa weil er vor dem Einschalten des Plan-Linters kam), mit H-5 planlinter_ungueltig (`planpruefer.checkliste_abgleichen`)."""
    import planung
    m = m or kern.modell()
    if not gilt(db, kennung):
        raise ausgeschaltet(db)
    ziele = planung._ziele_offen(db, kennung)
    nicht = [z for z in ziele if db.execute("SELECT status FROM eintraege WHERE id = ?", (z,)).fetchone()["status"] != "bereit"]
    if nicht or not ziele:
        raise kern.Verweigert("ziel_nicht_freigegeben", ziele=nicht)
    budget_pruefen(db, kennung)
    paket = planung.eingabepaket(db, kennung, m)
    richtwert_pruefen(db, kennung, paket["planinhalt"])
    b_pruefen(db, paket["planinhalt"], streng=True)
    if letzte_pruefung(db, kennung) is None:
        raise kern.Verweigert("pruefung_fehlt")
    if pruefung_zum_plan(db, kennung, paket["plan_hash"]) is None:
        raise kern.Verweigert("pruefung_anderer_plan")
    pruefung = pruefung_zum_plan(db, kennung, paket["plan_hash"], planpruefer.eingabe_sha256(paket))
    if pruefung is None:
        raise kern.Verweigert("pruefung_eingabe_abweichend")
    unabhaengig_pruefen(db, kennung, pruefung["wer"], m)
    identitaet_pruefen(db, pruefung["wer"])
    if pruefung["urteil"] != "bestanden":
        raise kern.Verweigert("pruefung_nicht_bestanden", pruefung=pruefung["id"])
    h5 = planlinter.aktiv(db, kennung)
    if h5:
        planpruefer.checkliste_abgleichen()  # S-522 (Nachbesserung): auch eine Abweichung der Checklisten, die nach dem Bericht kam
    try:
        gesperrt = gesperrte_regeln(json.loads(pruefung["bericht"]), paket, h5)  # S-522: auch eine Sperre, die nach dem Bericht kam
    except kern.Verweigert as e:
        if e.grund != "planlinter_verstoss":
            raise
        raise kern.Verweigert("pruefung_ohne_h5", pruefung=pruefung["id"], einwaende=e.daten.get("einwaende"),
                              ersatz="Der Mangel liegt am Bericht, nicht am Plan. Einen anderen Planprüfer benennen und diesen widerrufen, dann ist ein neuer "
                                     "Bericht möglich; oder der Gründer entscheidet die Planfreigabe selbst.") from None
    if gesperrt:
        raise kern.Verweigert("pruefung_nicht_bestanden", pruefung=pruefung["id"], gesperrt=gesperrt,
                              ersatz="Die Sperre kam nach dem Bericht. Den Planantrag mit der Impuls-Art schnitt ablehnen; oder der Gründer entscheidet "
                                     "die Planfreigabe selbst.")
    return {"pruefung": pruefung["id"], "plan_hash": paket["plan_hash"]}


# --- Richtwert (k7-Richtwert) ---------------------------------------------

def _zahl(wert):
    return not isinstance(wert, bool) and isinstance(wert, (int, float)) and math.isfinite(wert) and wert > 0


def richtwert_eur(db, kennung, inhalt):
    """Untergrenze des Planbudgets: Stories × Satz je Story plus geplante Außenschritte × Satz je Außenschritt, umgerechnet in EUR. Verworfenes und die Einträge
    der Verwerfliste samt allem darunter zählen nicht, auch ihre Messungen nicht. Fehlt ein Satz oder der Kurs, wird verweigert (`richtsatz_fehlt`)."""
    import planung
    konfiguration = kern.konfiguration()
    fehlt = [name for name in (*SAETZE, "eur_je_usd") if not _zahl(konfiguration.get(name))]
    if fehlt:
        raise kern.Verweigert("richtsatz_fehlt", fehlt=fehlt, ersatz="Die Sätze setzt nur der Gründer.")
    weg = verwerfmenge(db, {"verwerfliste": [k for k in inhalt["geplante_knoten"] if k["art"] == "verwerfen"]})
    weg |= {z["id"] for z in db.execute("SELECT id FROM eintraege WHERE status = 'verworfen'")}
    stories = [s for s in planung._stories(db, [f["id"] for f in planung._features(db, kennung) if f["id"] not in weg])
               if s["id"] not in weg]
    schritte = sum(k["art"] == "auftrag" or (k["art"] == "messung" and k["eintrag"] not in weg) for k in inhalt["geplante_knoten"]) + len(inhalt["go_schritte"])
    usd = len(stories) * konfiguration["satz_story_usd"] + schritte * konfiguration["satz_aussenschritt_usd"]
    return round(usd * konfiguration["eur_je_usd"], 2)


def richtwert_pruefen(db, kennung, inhalt):
    richtwert = richtwert_eur(db, kennung, inhalt)
    budget = round(sum(z["betrag_eur"] for z in inhalt["budget"]), 2)
    if budget < richtwert:
        raise kern.Verweigert("planbudget_unter_richtwert", planbudget_eur=budget, richtwert_eur=richtwert)


# --- Prüfvermerk `planung.pruefung` (Z36-k7) ------------------------------

def unabhaengig_pruefen(db, kennung, wer, m):
    """Der Prüfer ist nie Architekt, Stab oder Planer, also auch kein E-PO oder T-PO einer Einheit oder eines Teams der Planung."""
    import planung
    planer = {kern.STAB_AGENT, *planung.einheiten_der_planung(db, kennung, m).values()}
    planer |= {m["teams"][t].get("po_agent") for t in planung._teams_der_planung(db, kennung) if t in m["teams"]}
    if kern.ist_architekt(wer) or wer in planer:
        raise kern.Verweigert("pruefer_nicht_unabhaengig", wer=wer)


def identitaet_da(eintrag=""):
    """Gibt es eine erteilte, nicht widerrufene Identität, deren Agent noch besteht und, mit `eintrag`, für dessen Planung unabhängig ist? Liest nur."""
    import planung
    m = kern.modell()
    with kern.lesen() as db:
        plan = planung.planung_von(db, eintrag) if eintrag else None
        for zeile in db.execute("SELECT agent FROM planpruefer_identitaeten WHERE widerrufen = ''").fetchall():
            try:
                benennbar_pruefen(zeile["agent"])
                if plan is not None:
                    unabhaengig_pruefen(db, plan["id"], zeile["agent"], m)
                return True
            except kern.Verweigert:
                continue
    return False


def identitaet_pruefen(db, wer):
    """Nur eine erteilte, nicht widerrufene Identität. Erteilt wird sie nur vom Gründer (`benennen_mensch`)."""
    if db.execute("SELECT 1 FROM planpruefer_identitaeten WHERE agent = ? AND widerrufen = ''", (wer,)).fetchone() is None:
        raise kern.Verweigert("nur_planpruefer", wer=wer)


def letzte_pruefung(db, kennung):
    zeile = db.execute("SELECT * FROM planpruefungen WHERE planung = ? ORDER BY rowid DESC LIMIT 1", (kennung,)).fetchone()
    return dict(zeile) if zeile else None


GUELTIG = "wer IN (SELECT agent FROM planpruefer_identitaeten WHERE widerrufen = '')"  # Berichte einer erteilten, nicht widerrufenen Identität


def pruefung_zum_plan(db, kennung, plan_hash, eingabe=None):
    """Der Bericht zu genau diesem Plan-Hash, mit `eingabe` auch zu genau diesem Eingabepaket. Der einer gültigen Identität geht vor. Gibt es mehrere, gilt der
    nicht bestandene, sonst der jüngste. Ein Bericht zu einem anderen Stand verdeckt ihn nicht."""
    zeile = db.execute("SELECT * FROM planpruefungen WHERE planung = ? AND plan_hash = ? AND (? IS NULL OR eingabe_sha256 = ?) "
                       f"ORDER BY {GUELTIG} DESC, urteil = 'bestanden', rowid DESC LIMIT 1", (kennung, plan_hash, eingabe, eingabe)).fetchone()
    return dict(zeile) if zeile else None


def gueltig_geprueft(db, kennung, plan_hash, eingabe):
    return db.execute(f"SELECT 1 FROM planpruefungen WHERE planung = ? AND plan_hash = ? AND eingabe_sha256 = ? AND {GUELTIG}",
                      (kennung, plan_hash, eingabe)).fetchone() is not None


@kern.antwortet
def pruefung_abgeben(planung_id, eingabe_sha256, ergebnis):
    """Der Planprüfer schreibt seinen Bericht zum Plan-Hash des offenen Antrags, einmal je Plan-Hash und Eingabepaket. Ein Bericht, dessen
    Identität widerrufen ist, hält keinen neuen auf. Ein Agent erreicht das nur über das Werkzeug `backlog.pruefung_abgeben`, und das nur bei
    eingeschaltetem Schalter (`werkzeug_frei`, S-485 Rechte-Teil); kein Befehl ruft es auf. Nachbesserung, Befund 1: Der Schalter hängt an der Wirkung
    (`bericht_buchen`) für jeden Aufruf auf dem Weg über MCP (`kern.im_mcp_aufruf`), auch für ein späteres zweites Werkzeug auf diesem Verb; der Weg ohne
    MCP bleibt, wie er ist.
    Weigert planpruefer_werkzeug_aus (nur über MCP), planpruefer_ausgeschaltet, planung_nicht_beantragt, pruefer_nicht_unabhaengig, nur_planpruefer, pruefung_eingabe_abweichend,
    planpruefer_ergebnis_ungueltig, pruefung_bereits_da, sonst wie `planpruefer.bericht_pruefen`."""
    m = kern.modell()
    wer = kern.agent_id()
    with kern.transaktion() as db:
        return bericht_buchen(db, planung_id, eingabe_sha256, ergebnis, wer, m)


def bericht_buchen(db, planung_id, eingabe_sha256, ergebnis, wer, m):
    """Die Prüfungen und die Wirkung von `pruefung_abgeben` in der offenen Transaktion, für das Verb und das Werkzeug (S-485, Rechte-Teil).
    Nachbesserung, Befund 1: Auf dem Weg über MCP zuerst der Schalter des Werkzeugs, vor jedem Lesen der Planung, gleich welches Werkzeug hierher führt."""
    import planung
    if kern.im_mcp_aufruf():
        werkzeug_frei(db)
    if _ist_probe(planung_id):
        return _probe_bericht(db, planung_id, eingabe_sha256, ergebnis, wer)
    plan = planung._planung(db, planung_id)
    if not gilt(db, planung_id):
        raise ausgeschaltet(db)
    if plan["status"] != "beantragt":
        raise kern.Verweigert("planung_nicht_beantragt", status=plan["status"])
    unabhaengig_pruefen(db, planung_id, wer, m)
    identitaet_pruefen(db, wer)
    _modell_wie_geprueft(db, wer)
    paket = planung.eingabepaket(db, planung_id, m)
    eingabe = planpruefer.eingabe_sha256(paket)
    if eingabe_sha256 != eingabe:
        raise kern.Verweigert("pruefung_eingabe_abweichend")
    h5 = planlinter.aktiv(db, planung_id)
    planpruefer.bericht_pruefen(ergebnis, paket, h5=h5)  # S-484 (G-23), S-522 (H-5)
    gesperrt = gesperrte_regeln(ergebnis, paket, h5)  # S-522
    urteil = "nicht_bestanden" if gesperrt else ergebnis["urteil"]
    if gueltig_geprueft(db, planung_id, paket["plan_hash"], eingabe):
        raise kern.Verweigert("pruefung_bereits_da")
    if kern.im_mcp_aufruf():  # S-1673: nach allen bisherigen Weigerungen, damit deren Reihenfolge bleibt
        _alles_gelesen(db, wer, planung_id, eingabe, paket)
    zusatz = {"gesperrt": gesperrt} if gesperrt else {}  # Zusatz der Plattform zum Bericht: Aus ihm lässt sich das gebuchte Urteil nachrechnen
    bericht = json.dumps({**ergebnis, **zusatz}, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    pruefsumme = hashlib.sha256(bericht.encode("utf-8")).hexdigest()
    kennung = kern.neue_id(db, "PP")
    db.execute("INSERT INTO planpruefungen (id, planung, plan_hash, eingabe_sha256, bericht, bericht_sha256, urteil, wer, ts) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
               (kennung, planung_id, paket["plan_hash"], eingabe, bericht, pruefsumme, urteil, wer, kern.jetzt_iso()))
    kern.nachweis("planung.pruefung", {"id": kennung, "planung": planung_id, "plan_hash": paket["plan_hash"], "eingabe_sha256": eingabe,
                                       "bericht_sha256": pruefsumme, "ergebnis": urteil, "wer": wer, **zusatz}, db=db)
    _buendel_hinweis(db, planung_id, kennung, ergebnis["befunde"])
    return {"id": kennung, "urteil": urteil, **zusatz}


HINWEIS_JE_VORSCHLAG = 500   # S-1739: Zeichen je Vorschlag im Bündelhinweis
HINWEIS_GESAMT = 2000        # S-1739: Zeichen der ganzen Nachricht
HINWEIS_GEKUERZT = " … [gekürzt]"


def _kurz(text, hoechstens):
    """S-1739: höchstens `hoechstens` Zeichen; eine Kürzung ist sichtbar."""
    return text if len(text) <= hoechstens else text[:hoechstens - len(HINWEIS_GEKUERZT)] + HINWEIS_GEKUERZT


def _vorschlag_text(befund):
    """S-1739: ein Vorschlag mit höchstens HINWEIS_JE_VORSCHLAG Zeichen; das Zitat bleibt auch gekürzt geschlossen."""
    kennung = _kurz(befund["kennung"], 100)
    return f"{kennung}: „{_kurz(befund['text'], HINWEIS_JE_VORSCHLAG - len(kennung) - len(': „“'))}“"


def _buendel_hinweis(db, planung_id, pruefung, befunde):
    """S-1675: Trägt ein gebuchter Bericht einen Bündelvorschlag (Befund zu `planpruefer.BUENDELFRAGE`, nicht „nicht prüfbar“), bekommen Stab und Architekt ihn
    als Hinweis in den Eingang. `info.*` weckt nicht (`bus.nur_kenntnis`); ausgelöst wird nichts.
    S-1739: gekürzt je Vorschlag und im Ganzen; der Verweis auf den Bericht steht am Anfang und bleibt darum immer ganz."""
    import bus
    vorschlaege = [b for b in befunde if b["regel"] == planpruefer.BUENDELFRAGE and not b.get(planpruefer.NICHT_PRUEFBAR)]
    if not vorschlaege:
        return
    text = (f"Bündelvorschlag des Planprüfers zu {planung_id} (Bericht {pruefung}), nur zur Kenntnis, es wird nichts ausgelöst. Wortlaut des Prüfers (Zitat): "
            + " | ".join(_vorschlag_text(b) for b in vorschlaege))
    text = _kurz(text, HINWEIS_GESAMT)
    for empfaenger in (kern.STAB_AGENT, "unternehmensarchitekt"):
        bus.systemnachricht(db, "planung", empfaenger, "info.system.notice", planung_id, text, decke="ask")


# --- Tore in Antrag und Erteilung -----------------------------------------

def gesperrte_regeln(ergebnis, paket, h5):
    """S-522: die Regel-IDs der Befunde, die die Checkliste des Plan-Linters sperrt (`sperrt` je Regel, Wert des Gründers), sonst leer. Mit einer ist nicht
    bestanden, auch wenn die Schwere allein es zuließe. Die Sperre verschärft nur: Ein nicht bestandenes Urteil bleibt."""
    if not h5 or planlinter.schalter() != "an":
        return []
    return sorted({z["regel"] for z in planlinter.befunde_tor(ergebnis["befunde"], paket) if z["sperrt"]})


def _sperre_seither(db, kennung, zeile):
    """S-522: die Regel-IDs, die erst seit einem bestandenen Bericht sperren. Der gespeicherte Bericht bleibt, wie er ist; Vorlage und Impuls zeigen sie dazu."""
    import planung
    if zeile["urteil"] != "bestanden":
        return []
    try:
        return gesperrte_regeln(json.loads(zeile["bericht"]), planung.eingabepaket(db, kennung), planlinter.aktiv(db, kennung))
    except kern.Verweigert:  # ungültige Daten oder ein Bericht ohne H-5: Das meldet `bedingungen_pruefen`
        return []


def antrag_pruefen(db, kennung, gegenstand):
    """Nach allen bisherigen Toren des Antrags: Richtwert ≤ Planbudget ≤ B, ohne B verweigert (`b_fehlt`). Ohne Wirkung, solange der Planprüfer nicht gilt."""
    import planung
    if gilt(db, kennung):
        inhalt = planung.planinhalt(db, kennung, **planung.mit_listen(gegenstand))
        richtwert_pruefen(db, kennung, inhalt)
        b_pruefen(db, inhalt, streng=True)


# --- Auslöser, Bericht und Impuls-Rückgabe (S-485) --------------------------

def _aktuell(db, kennung):
    """(Plan-Hash, sha256 des Eingabepakets) jetzt, None, wenn das Paket sich nicht bilden lässt. Für Vorlage und Ablehnen, die daran nicht scheitern sollen."""
    import planung
    try:
        paket = planung.eingabepaket(db, kennung)
        return paket["plan_hash"], planpruefer.eingabe_sha256(paket)
    except kern.Verweigert:
        return None


def _anlass(db, kennung, plan_hash, eingabe):
    """Wozu ein Prüfauftrag gehört: der Antrag und die Zahl der Berichte, die zu diesem Stand schon da sind (ein widerrufener zählt mit)."""
    berichte = db.execute("SELECT COUNT(*) FROM planpruefungen WHERE planung = ? AND plan_hash = ? AND eingabe_sha256 = ?",
                          (kennung, plan_hash, eingabe)).fetchone()[0]
    return db.execute("SELECT freigabe FROM planungen WHERE id = ?", (kennung,)).fetchone()["freigabe"] or "", berichte


def _auftrag(db, kennung, plan_hash, eingabe):
    """Der laufende Prüfauftrag zu diesem Stand. None auch, wenn er zu einem früheren Antrag gehört oder schon ein Bericht auf ihn kam."""
    zeile = db.execute("SELECT * FROM planpruef_auftraege WHERE planung = ? AND plan_hash = ? AND eingabe_sha256 = ?", (kennung, plan_hash, eingabe)).fetchone()
    return zeile if zeile and (zeile["freigabe"], zeile["berichte"]) == _anlass(db, kennung, plan_hash, eingabe) else None


def ausloesen():
    """G-31: Im Takt-Durchgang bekommt jede beantragte Planung ohne Prüfung zu ihrem Plan-Hash einen Prüfauftrag, je Plan-Hash genau einen. Derselbe
    Stand bekommt ihn nur neu, mit neuer Frist, wenn sein Bericht durch Widerruf entfallen ist oder er neu beantragt wurde. Eine fehlgeschlagene Planung hält die anderen nicht auf. Ohne erteilte Identität entsteht kein Auftrag. Ein Modell startet hier niemand. Ist die Frist eines Auftrags verstrichen,
    steht das einmal in der Kette, im Protokoll des Takts und in der Vorlage."""
    import planung
    neu, fehler = [], {}
    with kern.lesen() as db:
        identitaet = db.execute("SELECT 1 FROM planpruefer_identitaeten WHERE widerrufen = ''").fetchone()
        offen = [p["id"] for p in db.execute("SELECT id FROM planungen WHERE status = 'beantragt' ORDER BY erstellt, id").fetchall()
                 if identitaet and gilt(db, p["id"])]
    for kennung in offen:
        try:
            with kern.transaktion() as db:
                if planung._planung(db, kennung)["status"] != "beantragt":
                    continue
                paket = planung.eingabepaket(db, kennung)
                eingabe = planpruefer.eingabe_sha256(paket)
                if gueltig_geprueft(db, kennung, paket["plan_hash"], eingabe) or _auftrag(db, kennung, paket["plan_hash"], eingabe):
                    continue
                db.execute("INSERT OR REPLACE INTO planpruef_auftraege (planung, plan_hash, eingabe_sha256, ts, freigabe, berichte) VALUES (?, ?, ?, ?, ?, ?)",
                           (kennung, paket["plan_hash"], eingabe, kern.jetzt_iso(), *_anlass(db, kennung, paket["plan_hash"], eingabe)))
                kern.nachweis("planung.pruefauftrag", {"planung": kennung, "plan_hash": paket["plan_hash"], "eingabe_sha256": eingabe}, akteur="takt", db=db)
                neu.append(kennung)
        except kern.Verweigert as weigerung:
            fehler[kennung] = weigerung.grund
    spaet = _frist_festhalten(offen, fehler)
    return {**({"neu": neu} if neu else {}), **({"ueberfaellig": spaet} if spaet else {}), **({"fehler": fehler} if fehler else {})}


def _frist_festhalten(offen, fehler):
    gemeldet = []
    for kennung in offen:
        try:
            with kern.transaktion() as db:
                for z in [z for z in ueberfaellig(db, kennung) if not z["festgehalten"]]:
                    db.execute("UPDATE planpruef_auftraege SET ueberfaellig = ? WHERE planung = ? AND plan_hash = ? AND eingabe_sha256 = ?",
                               (kern.jetzt_iso(), kennung, z["plan_hash"], z["eingabe_sha256"]))
                    kern.nachweis("planung.pruefauftrag_ueberfaellig", {"planung": kennung, "plan_hash": z["plan_hash"], "seit": z["seit"]}, akteur="takt", db=db)
                    gemeldet.append(kennung)
        except kern.Verweigert as weigerung:
            fehler[kennung] = weigerung.grund
    return gemeldet


def ueberfaellig(db, kennung):
    """G-31: der Prüfauftrag zum Stand des offenen Antrags, wenn seine Frist ohne gültigen Bericht verstrichen ist. Die Frist `planpruefer_frist_min` setzt der
    Gründer; ohne sie ist nichts überfällig. Eine Nachricht geht an niemanden, der Empfänger ist nicht festgelegt. Liest nur."""
    import datetime
    import planung
    frist = kern.konfiguration().get("planpruefer_frist_min")
    if not _zahl(frist) or not db.execute("SELECT 1 FROM planungen p JOIN planpruef_auftraege a ON a.planung = p.id WHERE p.id = ? AND p.status = 'beantragt'",
                                          (kennung,)).fetchone() or not gilt(db, kennung):
        return []
    paket = planung.eingabepaket(db, kennung)
    eingabe = planpruefer.eingabe_sha256(paket)
    auftrag = _auftrag(db, kennung, paket["plan_hash"], eingabe)
    if (auftrag is None or gueltig_geprueft(db, kennung, paket["plan_hash"], eingabe)
            or kern.jetzt() - (seit := datetime.datetime.fromisoformat(auftrag["ts"].replace("Z", "+00:00")))
            < datetime.timedelta(minutes=frist + fristuhr.ruhe_min(db, seit, kern.jetzt(), kennung, (*fristuhr.HALT, "ticket")))):  # S-599: STOP und Sperre der Zielmittel; S-573: offenes Ticket
        return []
    return [{"planung": kennung, "plan_hash": auftrag["plan_hash"], "eingabe_sha256": eingabe, "seit": auftrag["ts"], "festgehalten": auftrag["ueberfaellig"]}]


def frist_der_vorlage(db, kennung):
    """Für die Vorlage: was der Takt zum jetzigen Stand des offenen Antrags als überfällig festgehalten hat, solange der gültige Bericht fehlt. {} ohne."""
    if not db.execute("SELECT 1 FROM planungen p JOIN planpruef_auftraege a ON a.planung = p.id WHERE p.id = ? AND p.status = 'beantragt' "
                      "AND a.ueberfaellig != ''", (kennung,)).fetchone() or not gilt(db, kennung):
        return {}
    stand = _aktuell(db, kennung)
    zeile = None if stand is None or gueltig_geprueft(db, kennung, *stand) else _auftrag(db, kennung, *stand)
    if zeile is None or not zeile["ueberfaellig"]:
        return {}
    return {"pruefung_ueberfaellig": {"plan_hash": zeile["plan_hash"], "seit": zeile["ts"], "festgehalten": zeile["ueberfaellig"]}}


def bericht(db, kennung):
    """k7-Bericht: der gültige Bericht zum jetzigen Stand, sonst der zum Plan-Hash, sonst der jüngste, für die Vorlage, also auch für Agenten lesbar. Er enthält
    Regel-ID, Kennung, Text und Schwere je Befund und keinen Impuls. `gueltig` sagt, ob er zu Plan-Hash und Eingabepaket von jetzt gehört und seine Identität
    erteilt ist."""
    zeile = letzte_pruefung(db, kennung)
    if zeile is None:
        return {}
    stand = _aktuell(db, kennung)
    if stand is not None:
        zeile = pruefung_zum_plan(db, kennung, *stand) or pruefung_zum_plan(db, kennung, stand[0]) or zeile
    gueltig = stand is not None and stand == (zeile["plan_hash"], zeile["eingabe_sha256"]) and gueltig_geprueft(db, kennung, *stand)
    inhalt = json.loads(zeile["bericht"])
    seither = _sperre_seither(db, kennung, zeile) if gueltig else []
    return {"pruefung": {"id": zeile["id"], "plan_hash": zeile["plan_hash"], "ergebnis": zeile["urteil"], "wer": zeile["wer"], "ts": zeile["ts"],
                         "gueltig": gueltig, "befunde": inhalt["befunde"], **({"gesperrt": inhalt["gesperrt"]} if inhalt.get("gesperrt") else {}),
                         **({"gesperrt_seither": seither} if seither else {})}}


def impuls_art_pruefen(impuls_art):
    """k7-Impuls-Rueckgabe, in `freigabe.ablehnen` und `planung.impuls_mensch`: Ohne Art wird verweigert (`impuls_art_fehlt`). Der Architekt gibt einen Plan nur mit der Art schnitt zurück, die Art ziele bleibt beim Gründer (`impuls_nur_schnitt`)."""
    import planung
    if impuls_art is None:
        raise kern.Verweigert("impuls_art_fehlt", erlaubt=list(planung.IMPULS_ARTEN))
    if kern.architekt_auftrag() and impuls_art != "schnitt":
        raise kern.Verweigert("impuls_nur_schnitt")


def impuls_grund(db, kennung, grund):
    """Der Grund des Impulses, dazu Kennung, Ergebnis und Regel-IDs des Berichts, wenn er gültig ist (Plan-Hash, Eingabepaket, Identität) und nicht bestanden.
    Der Grund selbst bleibt Pflicht: Der Anhang füllt einen leeren nicht (`pflichtfeld_leer:grund`)."""
    kern.pflicht(grund=grund)
    stand = _aktuell(db, kennung)
    if stand is None or not gueltig_geprueft(db, kennung, *stand):
        return grund
    zeile = pruefung_zum_plan(db, kennung, *stand)
    seither = _sperre_seither(db, kennung, zeile)
    if seither:
        return f"{grund} (Planprüfung {zeile['id']}, seit dem Bericht gesperrt: {', '.join(seither)})"
    if zeile["urteil"] == "bestanden":
        return grund
    regeln = sorted({b["regel"] for b in json.loads(zeile["bericht"])["befunde"]})
    return f"{grund} (Planprüfung {zeile['id']}, {zeile['urteil']}: {', '.join(regeln)})"


# --- Einschalten nach Probelauf (S-486; G-24; S-1676) -----------------------

def _schalten(mensch, akteur, grund, stand, art):
    import planung
    if not isinstance(grund, str) or not grund.strip():
        raise kern.Verweigert("pflichtfeld_leer:grund")
    if len(grund) > planung.GO_TEXT_MAX:
        raise kern.Verweigert("text_zu_lang:grund", hoechstens=planung.GO_TEXT_MAX)
    with kern.transaktion() as db:
        hindernis = probelauf_hindernis(db) if stand == AN else None
        if hindernis:
            raise kern.Verweigert(hindernis[0], **hindernis[1])
        kennung = kern.neue_id(db, "PS")
        db.execute("INSERT INTO planpruefer_schalter (id, stand, grund, mensch, ts) VALUES (?, ?, ?, ?, ?)", (kennung, stand, grund, mensch, kern.jetzt_iso()))
        kern.nachweis(art, {"id": kennung, "grund_sha256": hashlib.sha256(grund.encode("utf-8")).hexdigest()}, akteur=akteur, db=db)
    return {"id": kennung, "stand": stand}


@kern.antwortet
def einschalten_mensch(mensch, grund):
    """Nur der Gründer im eigenen Terminal, nicht auf dem Weg des Architekten, auch nicht mit Vollmacht (`nur_gruender_terminal`); ohne gültigen Probelauf
    verweigert (`probelauf_fehlt`, `probelauf_nicht_bestanden`, `probelauf_veraltet` mit `geaendert`)."""
    handlung_weg.nur_gruender_terminal(mensch, "planpruefer.einschalten")
    return _schalten(mensch, kern.mensch_pruefen(mensch), grund, AN, "planpruefer.einschalten")


@kern.antwortet
def ausschalten_mensch(mensch, grund):
    """Auf demselben Weg; braucht keinen Probelauf."""
    handlung_weg.nur_gruender_terminal(mensch, "planpruefer.ausschalten")
    return _schalten(mensch, kern.mensch_pruefen(mensch), grund, AUS, "planpruefer.ausschalten")


# --- Option b der Planfreigabe (S-487; R-11, R-11b, GA-Z01, GC-Z01) --------
# Option b: Die Planfreigabe gibt der Architekt nach blinder Prüfung mit gestaffeltem Start (R-11b). Grundlage ist ein eigener Schalter des Gründers
# (`planfreigabe_b_schalter`), ausgeliefert aus; das Einschalten ist zugleich seine Mandatsfreigabe R-11b. Wirksam nur, wenn zugleich der Schalter an ist, der
# Planprüfer für die Planung gilt (`gilt`, damit nie für den Bestand) und die Staffel wirkt (`vergabe.staffel`). Danach entscheidet `bedingungen_pruefen`
# (GC-Z01: Pflicht-Prüfbericht). E-16, `vollmacht.WIRKSAM` und `dauerauftrag.PLANFREIGABE_AKTEUR` bleiben unverändert; den Weg prüft
# `dauerauftrag.als_architekt_option_b`, die Erteilung `freigabe.erteilen`. Checked by: tests/test_s487_option_b.py.
OPTION_B = "option_b"


def option_b_schalter(db):
    """Die Kennung der letzten Entscheidung des Gründers, wenn ihr Stand genau `an` ist; sonst None (keine Zeile oder ein anderer Stand: aus). Liest nur."""
    zeile = db.execute("SELECT id, stand FROM planfreigabe_b_schalter ORDER BY rowid DESC LIMIT 1").fetchone()
    return zeile["id"] if zeile is not None and zeile["stand"] == AN else None


def _staffel_pruefen():
    """R-11b „mit gestaffeltem Start“: Ohne wirksame Staffel ist es nicht Option b. Fehlen beide Werte oder sind sie ungültig, verweigert `option_b_ohne_staffel`.
    Nur lesend; die Werte setzt allein der Gründer (`vergabe.staffel`)."""
    import vergabe
    try:
        wirkt = vergabe.staffel() is not None
    except kern.Verweigert:
        wirkt = False
    if not wirkt:
        raise kern.Verweigert("option_b_ohne_staffel", schluessel=[vergabe.N_SCHLUESSEL, vergabe.F_SCHLUESSEL], ersatz="Die Staffel setzt nur der Gründer.")


def option_b_pruefen(db, zeile, auftrag):
    """Vor der Erteilung einer Freigabe auf dem Weg Option b, in der Transaktion des Aufrufers: `option_b_nur_planfreigabe` (andere Art), `option_b_aus`
    (Schalter aus oder seit dem Weg neu geschaltet), `planpruefer_ausgeschaltet` (Planprüfer aus, Z41-k6 offen oder Planung aus dem Bestand),
    `option_b_ohne_staffel`, danach die Weigerungen von `bedingungen_pruefen` unverändert. Liefert, was in den Nachweis gehört. Erteilt nichts."""
    if zeile["art"] != "planung":
        raise kern.Verweigert("option_b_nur_planfreigabe", art=zeile["art"])
    schalter = option_b_schalter(db)
    if schalter is None or schalter != (auftrag or {}).get("schalter"):
        raise kern.Verweigert("option_b_aus", ersatz="Einschalten nur der Gründer im eigenen Terminal: ./firma planpruefer option-b-einschalten --grund …")
    kennung = json.loads(zeile["gegenstand"]).get("planung")
    if not gilt(db, kennung):
        raise ausgeschaltet(db, planung=kennung)
    _staffel_pruefen()
    return {"grundlage": OPTION_B, "schalter": schalter, **bedingungen_pruefen(db, kennung)}


def _option_b_schalten(mensch, akteur, grund, stand, art):
    import planung
    if not isinstance(grund, str) or not grund.strip():
        raise kern.Verweigert("pflichtfeld_leer:grund")
    if len(grund) > planung.GO_TEXT_MAX:
        raise kern.Verweigert("text_zu_lang:grund", hoechstens=planung.GO_TEXT_MAX)
    with kern.transaktion() as db:
        kennung = kern.neue_id(db, "OB")
        db.execute("INSERT INTO planfreigabe_b_schalter (id, stand, grund, mensch, ts) VALUES (?, ?, ?, ?, ?)", (kennung, stand, grund, mensch, kern.jetzt_iso()))
        kern.nachweis(art, {"id": kennung, "stand": stand, "grund_sha256": hashlib.sha256(grund.encode("utf-8")).hexdigest()}, akteur=akteur, db=db)
    return {"id": kennung, "stand": stand}


@kern.antwortet
def option_b_einschalten_mensch(mensch, grund):
    """`./firma planpruefer option-b-einschalten --grund … --mensch gruender`: nur der Gründer im eigenen Terminal, nie auf dem Weg des Architekten (auch nicht mit
    Dauerauftrag oder Vollmacht), nie in der Stab-Sitzung, nie für einen Agenten (`nur_gruender_terminal`). Zugleich seine Mandatsfreigabe R-11b."""
    handlung_weg.nur_gruender_terminal(mensch, "planpruefer.option_b_einschalten")
    return _option_b_schalten(mensch, kern.mensch_pruefen(mensch), grund, AN, "planpruefer.option_b_einschalten")


@kern.antwortet
def option_b_ausschalten_mensch(mensch, grund):
    """`./firma planpruefer option-b-ausschalten --grund … --mensch gruender`: auf demselben Weg."""
    handlung_weg.nur_gruender_terminal(mensch, "planpruefer.option_b_ausschalten")
    return _option_b_schalten(mensch, kern.mensch_pruefen(mensch), grund, AUS, "planpruefer.option_b_ausschalten")


# --- Kriterienänderung nach k6 (S-691; Z36-k6, SV-16, R-35, Z-38 A-k6) -----
# Ersetzen und Schärfen eines Story- oder Feature-Kriteriums nach der Planfreigabe erteilt der Architekt auf seinem Weg (Freigabe der Art kriterium,
# `freigabe.erteilen`) mit Zustimmung des E-PO, wenn (a) der sha256 über die Zielkriterien gleich bleibt, (b) jedes Zielkriterium danach ein tragendes Kriterium
# behält und (c) ein bestandener Bericht des Planprüfers (`planung.pruefung`) zum Plan-Hash nach der Änderung vorliegt. Danach schreibt die Plattform die
# Planfreigabe auf den neuen Plan-Hash fort (`planfreigabe_fortschreibungen`, Kettentyp `planung.freigabe_fortgeschrieben`, Akteur Plattform). Nach der
# Planfreigabe ändert sich `traegt` nur noch über einen solchen Antrag (`backlog.kriterium_traegt`, `traegt_nur_ueber_k6`). Grundlage ist R-35, ein eigener
# Schalter des Gründers (`kriterien_k6_schalter`, Migration `101_kriterienaenderung`), ausgeliefert aus; das Einschalten ist zugleich seine Mandatsfreigabe R-35.
# Wirksam nur, wenn zugleich der Planprüfer für die Planung gilt (`gilt`, damit nie für den Bestand) und die Planung freigegeben ist. Aus wirkt alles wie bisher.
# `vollmacht_architekt`, `vollmacht.WIRKSAM`, E16-03 und das Mandat des Architekten bleiben unverändert. Checked by: tests/test_s691_kriterien_k6.py.
K6 = "k6"
NACH_FREIGABE = ("freigegeben", "abgeschlossen")
K6_ERSATZ = ("Einschalten nur der Gründer im eigenen Terminal: ./firma planpruefer k6-einschalten --grund … --mensch gruender; bis dahin gilt der bisherige "
             "Weg.")
K6_PRAEFIX = "K6S"
# S-692: Die Entscheidungen zum Schalter der Zwischenfreigabe stehen in derselben Tabelle (keine eigene Migration), mit eigenem Präfix der Kennung. `k6_schalter`
# liest sie nie, `zwischen_schalter` liest nur sie.
ZWISCHEN_PRAEFIX = "K6Z"
_ZWISCHEN_MUSTER = f"{ZWISCHEN_PRAEFIX}-%"


def k6_schalter(db):
    """Die Kennung der letzten Entscheidung des Gründers, wenn ihr Stand genau `an` ist; sonst None (keine Zeile oder ein anderer Stand: aus). Liest nur.
    S-692: Die Zeilen des Schalters der Zwischenfreigabe (`ZWISCHEN_PRAEFIX`) zählen hier nicht."""
    zeile = db.execute("SELECT id, stand FROM kriterien_k6_schalter WHERE id NOT LIKE ? ORDER BY rowid DESC LIMIT 1", (_ZWISCHEN_MUSTER,)).fetchone()
    return zeile["id"] if zeile is not None and zeile["stand"] == AN else None


def k6_planung(db, eintrag_id):
    """Die Planung des Eintrags, wenn k6 für ihn gilt: Schalter an, Planprüfer gilt für die Planung, Planung nach der Freigabe. Sonst None. Liest nur."""
    import planung
    if k6_schalter(db) is None:
        return None
    plan = planung.planung_von(db, eintrag_id)
    if plan is None or plan["status"] not in NACH_FREIGABE or not gilt(db, plan["id"]):
        return None
    return plan


def k6_weg(db, antrag):
    """Erteilt der Architekt auf seinem Weg nach k6? Ja, wenn k6 für den Eintrag gilt (`k6_planung`: Schalter an, Planprüfer gilt, Planung nach der
    Freigabe). Sonst None: der bisherige Weg (E16-03), auch bei Schalter an, solange die Planung nicht nach der Freigabe steht (S-691, Nachbesserung 2,
    Befund 1: dasselbe Prädikat wie bei der Zustimmung des E-PO und bei `traegt`)."""
    if not kern.architekt_auftrag():
        return None
    return k6_planung(db, antrag["eintrag"])


def _k6_plan_pruefen(db, eintrag_id):
    import planung
    plan = planung.planung_von(db, eintrag_id)
    if plan is None or not gilt(db, plan["id"]):
        raise ausgeschaltet(db, planung=plan["id"] if plan is not None else "")
    if plan["status"] not in NACH_FREIGABE:
        raise kern.Verweigert("planung_nicht_freigegeben", planung=plan["id"], status=plan["status"])
    return plan


def _ziel_des_eintrags(db, eintrag_id):
    """Das Ziel über dem Eintrag (oder der Eintrag selbst, wenn er ein Ziel ist), sonst None."""
    kennung, gesehen = eintrag_id, set()
    while kennung and kennung not in gesehen:
        gesehen.add(kennung)
        zeile = db.execute("SELECT id, ebene, parent, status FROM eintraege WHERE id = ?", (kennung,)).fetchone()
        if zeile is None:
            return None
        if zeile["ebene"] == "ziel":
            return zeile
        kennung = zeile["parent"]
    return None


def zielkriterien_sha256(db, kennung):
    """(a): sha256 über die Menge aller Zielkriterien der Planung (offene Ziele und ihre Epics, `zielblick.ziel_menge`), je Kriterium Eintrag, Schlüssel,
    Fassung, Wortlaut, Prüfart und Stufe. Liest nur."""
    import zielblick
    menge = sorted(({"eintrag": oben, "schluessel": k["schluessel"], "version": k["version"], "messbar": k["messbar"], "pruefart": k["pruefart"],
                     "stufe": k["stufe"]} for oben in zielblick.ziel_menge(db, kennung) for k in zielblick._kriterien(db, oben)),
                   key=lambda z: (z["eintrag"], z["schluessel"]))
    return hashlib.sha256(json.dumps(menge, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()


def _deckung(db, kennung):
    """(b): ({Zielkriterien mit mindestens einem tragenden Kriterium}, {Muss-Zielkriterien ohne Deckung}) aus `zielblick.abdeckung`. Liest nur."""
    import zielblick
    lage = zielblick.abdeckung(db, kennung)
    tragend = {z["kriterium"] for z in lage["matrix"] if any(not t["unpassend"] for t in z["traeger"])}
    luecken = {s.partition(":")[2] for s in lage["sperren"] if s.startswith("zielkriterium_ohne_traeger:")}
    return tragend, luecken


def _ungedeckt(db, kennung):
    """(b), S-691 Nachbesserung 2, Befund 2: {Zielkriterien jeder Stufe ohne Deckung} aus `zielblick.abdeckung`. Ohne Deckung heißt: kein tragendes
    Kriterium und auch nicht erfüllt, vererbt oder zurückgestellt (`gedeckt` falsch). Liest nur."""
    import zielblick
    return {z["kriterium"] for z in zielblick.abdeckung(db, kennung)["matrix"] if not z["gedeckt"]}


def stand_nach_aenderung(db, antrag, m=None):
    """Der Stand der Planung vor und nach der Übernahme des Antrags. Die Übernahme läuft auf demselben Weg wie die echte (`backlog.fassung_einsetzen` mit k6)
    in einem Sicherungspunkt, der danach zurückgerollt wird: derselbe Plan-Hash wie nach der tatsächlichen Übernahme. Schreibt nichts, was bleibt.
    Liefert {planung, vorher, nachher, paket, ziel_vorher, ziel_nachher, tragend_vorher, tragend_nachher, luecken_vorher, luecken_nachher}."""
    import backlog
    import planung
    m = m or kern.modell()
    plan = planung.planung_von(db, antrag["eintrag"])
    if plan is None:
        raise kern.Verweigert("planung_fehlt", eintrag=antrag["eintrag"])
    kennung = plan["id"]
    vorher = planung.plan_hash(db, kennung, m)["sha256"]
    ziel_vorher = zielkriterien_sha256(db, kennung)
    tragend_vorher, luecken_vorher = _deckung(db, kennung)
    db.execute("SAVEPOINT k6_vorschau")
    try:
        backlog.fassung_einsetzen(db, antrag, m, k6=True)
        paket = planung.eingabepaket(db, kennung, m)
        ziel_nachher = zielkriterien_sha256(db, kennung)
        tragend_nachher, luecken_nachher = _deckung(db, kennung)
        ungedeckt_nachher = _ungedeckt(db, kennung)
    finally:
        db.execute("ROLLBACK TO k6_vorschau")
        db.execute("RELEASE k6_vorschau")
    return {"planung": kennung, "vorher": vorher, "nachher": paket["plan_hash"], "paket": paket, "ziel_vorher": ziel_vorher, "ziel_nachher": ziel_nachher,
            "tragend_vorher": tragend_vorher, "tragend_nachher": tragend_nachher, "luecken_vorher": luecken_vorher, "luecken_nachher": luecken_nachher,
            "ungedeckt_nachher": ungedeckt_nachher}


def plan_hashes(db, antrag, m=None):
    """{plan_hash_vorher, plan_hash_nachher} des Antrags für die Kette."""
    stand = stand_nach_aenderung(db, antrag, m)
    return {"plan_hash_vorher": stand["vorher"], "plan_hash_nachher": stand["nachher"]}


@kern.antwortet
def pruefung_kriterium_abgeben(antrag_id, eingabe_sha256, ergebnis):
    """(c), A3: Der Planprüfer schreibt seinen Bericht zu einem offenen Kriterienantrag an einer freigegebenen Planung, zum Plan-Hash nach der Änderung
    (`stand_nach_aenderung`), einmal je Plan-Hash und Eingabepaket. Nachbesserung, Befund 3: Ein inhaltsgleicher neuer Antrag ergibt denselben Plan-Hash nach
    der Änderung; für ihn gilt der Bericht schon (`pruefung_bereits_da`), und die Erteilung findet ihn (`_pruefung_k6_zum_plan`). Dasselbe Ereignis
    `planung.pruefung` derselben Planung wie `pruefung_abgeben`, dazu der
    Antrag (`planpruefung_antraege`). Nur bei Schalter an. Nachbesserung 3 (Befunde 1 und 2): Ein Agent erreicht das über das Werkzeug
    `backlog.pruefung_kriterium_abgeben`, gelesen mit `backlog.planpruefung_kriterium_lesen`, und das nur bei eingeschaltetem Werkzeug des Planprüfers
    (`werkzeug_frei`, Schalter aus S-485) und eingeschaltetem k6. Auf dem Weg über MCP hängt der Schalter des Werkzeugs an der Wirkung
    (`kriterium_bericht_buchen`), wie bei `bericht_buchen`. Kein Befehl ruft das auf.
    Weigert planpruefer_werkzeug_aus (nur über MCP), k6_aus, antrag_unbekannt, antrag_entschieden, planpruefer_ausgeschaltet, planung_nicht_freigegeben,
    pruefer_nicht_unabhaengig, nur_planpruefer, pruefung_eingabe_abweichend, pruefung_bereits_da, sonst wie `planpruefer.bericht_pruefen`."""
    m = kern.modell()
    wer = kern.agent_id()
    with kern.transaktion() as db:
        return kriterium_bericht_buchen(db, antrag_id, eingabe_sha256, ergebnis, wer, m)


def _kriterium_vorab(db, antrag_id, wer, m):
    """Die gemeinsamen Prüfungen von Lesen und Bericht zu einem Kriterienantrag, in der offenen Transaktion: k6 an, Antrag offen, Planprüfer gilt, Planung
    freigegeben, Prüfer unabhängig und mit Identität. Liefert (Antrag, Planung, `stand_nach_aenderung`)."""
    import backlog
    if k6_schalter(db) is None:
        raise kern.Verweigert("k6_aus", ersatz=K6_ERSATZ)
    antrag = backlog._antrag(db, antrag_id)
    if antrag["status"] != "offen":
        raise kern.Verweigert("antrag_entschieden", status=antrag["status"])
    plan = _k6_plan_pruefen(db, antrag["eintrag"])
    unabhaengig_pruefen(db, plan["id"], wer, m)
    identitaet_pruefen(db, wer)
    _modell_wie_geprueft(db, wer)
    return antrag, plan, stand_nach_aenderung(db, antrag, m)


def kriterium_auftrag_lesen(db, antrag_id, wer, m):
    """Nachbesserung 3 (Befunde 1 und 2), für `backlog.planpruefung_kriterium_lesen`: Auftragstext, Checkliste, das Eingabepaket nach der Änderung und dessen
    sha256 zum offenen Kriterienantrag, genau das, worauf `pruefung_kriterium_abgeben` den Bericht bindet (A3). Zuerst der Schalter des Werkzeugs, dann
    dieselben Bedingungen wie beim Bericht. Braucht eine Transaktion für die Vorschau (`stand_nach_aenderung`), die zurückgerollt wird; ändert nichts."""
    werkzeug_frei(db)
    antrag, plan, stand = _kriterium_vorab(db, antrag_id, wer, m)
    paket = stand["paket"]
    eingabe = planpruefer.eingabe_sha256(paket)
    return {"antrag": antrag["id"], "planung": plan["id"], "plan_hash": paket["plan_hash"], "plan_hash_vorher": stand["vorher"], "eingabe_sha256": eingabe,
            **_leseinhalt(paket), "geprueft": gueltig_geprueft(db, plan["id"], paket["plan_hash"], eingabe)}


def kriterium_bericht_buchen(db, antrag_id, eingabe_sha256, ergebnis, wer, m):
    """Die Prüfungen und die Wirkung von `pruefung_kriterium_abgeben` in der offenen Transaktion, für das Verb und das Werkzeug
    (`backlog.pruefung_kriterium_abgeben`, das dazu wie `backlog.pruefung_abgeben` seinen Weg in der Kette festhält). Auf dem Weg über MCP zuerst der Schalter
    des Werkzeugs, vor jedem Lesen des Antrags, gleich welches Werkzeug hierher führt."""
    if kern.im_mcp_aufruf():
        werkzeug_frei(db)
    _, plan, stand = _kriterium_vorab(db, antrag_id, wer, m)
    paket = stand["paket"]
    eingabe = planpruefer.eingabe_sha256(paket)
    if eingabe_sha256 != eingabe:
        raise kern.Verweigert("pruefung_eingabe_abweichend")
    h5 = planlinter.aktiv(db, plan["id"])
    planpruefer.bericht_pruefen(ergebnis, paket, h5=h5)
    gesperrt = gesperrte_regeln(ergebnis, paket, h5)
    urteil = "nicht_bestanden" if gesperrt else ergebnis["urteil"]
    if gueltig_geprueft(db, plan["id"], paket["plan_hash"], eingabe):
        raise kern.Verweigert("pruefung_bereits_da")
    if kern.im_mcp_aufruf():  # S-1674: wie in `bericht_buchen` nach allen bisherigen Weigerungen
        _alles_gelesen(db, wer, plan["id"], eingabe, paket)
    zusatz = {"gesperrt": gesperrt} if gesperrt else {}
    bericht = json.dumps({**ergebnis, **zusatz}, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    pruefsumme = hashlib.sha256(bericht.encode("utf-8")).hexdigest()
    kennung = kern.neue_id(db, "PP")
    db.execute("INSERT INTO planpruefungen (id, planung, plan_hash, eingabe_sha256, bericht, bericht_sha256, urteil, wer, ts) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
               (kennung, plan["id"], paket["plan_hash"], eingabe, bericht, pruefsumme, urteil, wer, kern.jetzt_iso()))
    db.execute("INSERT INTO planpruefung_antraege (pruefung, antrag) VALUES (?, ?)", (kennung, antrag_id))
    kern.nachweis("planung.pruefung", {"id": kennung, "planung": plan["id"], "antrag": antrag_id, "plan_hash": paket["plan_hash"],
                                       "plan_hash_vorher": stand["vorher"], "plan_hash_nachher": paket["plan_hash"], "eingabe_sha256": eingabe,
                                       "bericht_sha256": pruefsumme, "ergebnis": urteil, "wer": wer, **zusatz}, db=db)
    _buendel_hinweis(db, plan["id"], kennung, ergebnis["befunde"])
    return {"id": kennung, "urteil": urteil, "plan_hash": paket["plan_hash"], **zusatz}


def _pruefung_k6_zum_plan(db, kennung, plan_hash, eingabe=None):
    """S-691 (Nachbesserung, Befund 3): Der Bericht zu einem Kriterienantrag dieser Planung (`planpruefung_antraege`) zu genau diesem Plan-Hash, mit `eingabe`
    auch zu diesem Eingabepaket, gleich zu welchem Antrag. Der Bericht gilt dem Stand der Planung nach der Änderung (A3), und je Planung, Plan-Hash,
    Eingabepaket und Prüfer gibt es nur einen (`pruefung_bereits_da`); ein inhaltsgleicher neuer Antrag nach einem abgelehnten findet so den Bericht zu
    seinem Stand. Ein Bericht zur Planfreigabe (k7) zählt nicht. Reihenfolge wie `pruefung_zum_plan`."""
    zeile = db.execute("SELECT p.* FROM planpruefungen p WHERE p.planung = ? AND p.plan_hash = ? AND (? IS NULL OR p.eingabe_sha256 = ?) "
                       "AND p.id IN (SELECT pruefung FROM planpruefung_antraege) ORDER BY p.wer IN (SELECT agent FROM planpruefer_identitaeten "
                       "WHERE widerrufen = '') DESC, p.urteil = 'bestanden', p.rowid DESC LIMIT 1", (kennung, plan_hash, eingabe, eingabe)).fetchone()
    return dict(zeile) if zeile else None


def _pruefung_des_antrags(db, antrag_id, plan_hash, eingabe=None):
    """Der Bericht zum Antrag und zu genau diesem Plan-Hash (mit `eingabe` auch zu diesem Eingabepaket); Reihenfolge wie `pruefung_zum_plan`."""
    zeile = db.execute("SELECT p.* FROM planpruefungen p JOIN planpruefung_antraege a ON a.pruefung = p.id WHERE a.antrag = ? AND p.plan_hash = ? "
                       "AND (? IS NULL OR p.eingabe_sha256 = ?) ORDER BY p.wer IN (SELECT agent FROM planpruefer_identitaeten WHERE widerrufen = '') DESC, "
                       "p.urteil = 'bestanden', p.rowid DESC LIMIT 1", (antrag_id, plan_hash, eingabe, eingabe)).fetchone()
    return dict(zeile) if zeile else None


def k6_erteilung_pruefen(db, antrag, m=None):
    """Vor der Wirkung einer Freigabe der Art kriterium auf dem Weg des Architekten bei Schalter an, in der Transaktion der Erteilung. Liest nur. Weigert in
    dieser Reihenfolge: planpruefer_ausgeschaltet, planung_nicht_freigegeben, ziel_nicht_freigegeben, zielkriterien_hash_ungleich (a),
    zustimmung_e_po_fehlt, zielkriterium_ohne_traeger (b), pruefung_fehlt, pruefung_anderer_plan, pruefung_eingabe_abweichend, pruefer_nicht_unabhaengig,
    nur_planpruefer, pruefung_nicht_bestanden, pruefung_ohne_h5 (c). Liefert, was Fortschreibung und Kette brauchen."""
    m = m or kern.modell()
    plan = _k6_plan_pruefen(db, antrag["eintrag"])
    ziel = _ziel_des_eintrags(db, antrag["eintrag"])
    if ziel is None or ziel["status"] != "bereit":
        raise kern.Verweigert("ziel_nicht_freigegeben", ziele=[ziel["id"]] if ziel is not None else [])
    stand = stand_nach_aenderung(db, antrag, m)
    if stand["ziel_vorher"] != stand["ziel_nachher"]:
        raise kern.Verweigert("zielkriterien_hash_ungleich", vorher=stand["ziel_vorher"], nachher=stand["ziel_nachher"],
                              ersatz="Nach k6 ändern sich nur Kriterien von Stories und Features; ein Zielkriterium entscheidet der Gründer.")
    if not antrag["e_po"] or antrag["e_po"] == antrag["von"]:  # Nachbesserung, Befund 2: auch für Anträge, denen der Antragsteller vorher selbst zustimmte
        raise kern.Verweigert("zustimmung_e_po_fehlt", antrag=antrag["id"], ersatz="Der E-PO der Einheit stimmt mit `kriterium_zustimmen` zu; nie der "
                                                                                    "Antragsteller selbst.")
    # (b) „Jedes Zielkriterium hat danach mindestens ein tragendes Kriterium“: verloren gegangene Deckung, neue Muss-Lücken und (Nachbesserung 2, Befund 2)
    # jedes Zielkriterium jeder Stufe, das danach ohne Deckung ist, auch wenn es schon vorher keine hatte.
    verloren = sorted((stand["tragend_vorher"] - stand["tragend_nachher"]) | (stand["luecken_nachher"] - stand["luecken_vorher"]) | stand["ungedeckt_nachher"])
    if verloren:
        raise kern.Verweigert("zielkriterium_ohne_traeger", kriterien=verloren,
                              ersatz="Die Träger des Antrags nennt der Antragsteller mit `kriterium_traegt`; jedes Zielkriterium behält ein tragendes Kriterium.")
    paket = stand["paket"]
    zum_plan = _pruefung_k6_zum_plan(db, plan["id"], paket["plan_hash"])
    if zum_plan is None and db.execute("SELECT 1 FROM planpruefung_antraege WHERE antrag = ?", (antrag["id"],)).fetchone() is None:
        raise kern.Verweigert("pruefung_fehlt", antrag=antrag["id"])
    if zum_plan is None:
        raise kern.Verweigert("pruefung_anderer_plan", plan_hash=paket["plan_hash"])
    pruefung = _pruefung_k6_zum_plan(db, plan["id"], paket["plan_hash"], planpruefer.eingabe_sha256(paket))
    if pruefung is None:
        raise kern.Verweigert("pruefung_eingabe_abweichend")
    unabhaengig_pruefen(db, plan["id"], pruefung["wer"], m)
    identitaet_pruefen(db, pruefung["wer"])
    if pruefung["urteil"] != "bestanden":
        raise kern.Verweigert("pruefung_nicht_bestanden", pruefung=pruefung["id"])
    try:
        gesperrt = gesperrte_regeln(json.loads(pruefung["bericht"]), paket, planlinter.aktiv(db, plan["id"]))
    except kern.Verweigert as e:
        if e.grund != "planlinter_verstoss":
            raise
        raise kern.Verweigert("pruefung_ohne_h5", pruefung=pruefung["id"], einwaende=e.daten.get("einwaende")) from None
    if gesperrt:
        raise kern.Verweigert("pruefung_nicht_bestanden", pruefung=pruefung["id"], gesperrt=gesperrt)
    return {"grundlage": K6, "schalter": k6_schalter(db), "planung": plan["id"], "antrag": antrag["id"], "pruefung": pruefung["id"],
            "plan_hash_vorher": stand["vorher"], "plan_hash_nachher": paket["plan_hash"]}


def freigegebener_plan_hash(db, kennung):
    """Der Plan-Hash, auf den die Planfreigabe zeigt: die letzte Fortschreibung, sonst der im Planantrag festgehaltene. Leer ohne beides. Liest nur."""
    zeile = db.execute("SELECT plan_hash_neu FROM planfreigabe_fortschreibungen WHERE planung = ? ORDER BY rowid DESC LIMIT 1", (kennung,)).fetchone()
    if zeile is not None:
        return zeile["plan_hash_neu"]
    antrag = db.execute("SELECT f.gegenstand FROM planungen p JOIN freigaben f ON f.id = p.freigabe WHERE p.id = ?", (kennung,)).fetchone()
    return json.loads(antrag["gegenstand"]).get("plan_hash", "") if antrag is not None else ""


def fortschreiben(db, k6, freigabe_id):
    """Nach der Wirkung, in der Transaktion der Erteilung: Die Planfreigabe zeigt jetzt auf den Plan-Hash nach der Änderung. Weicht er von dem geprüften ab,
    rollt `plan_hash_abweichend` die Erteilung zurück. Schreibt die Zeile; die Kettenzeile folgt nach der Erteilung (`fortschreibung_nachweisen`)."""
    import planung
    neu = planung.plan_hash(db, k6["planung"])["sha256"]
    if neu != k6["plan_hash_nachher"]:
        raise kern.Verweigert("plan_hash_abweichend", erwartet=k6["plan_hash_nachher"], jetzt=neu)
    alt = freigegebener_plan_hash(db, k6["planung"])
    planfreigabe = planung._planung(db, k6["planung"])["freigabe"] or ""
    kennung = kern.neue_id(db, "PFS")
    db.execute("INSERT INTO planfreigabe_fortschreibungen (id, planung, planfreigabe, antrag, freigabe, pruefung, plan_hash_alt, plan_hash_neu, ts) "
               "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)", (kennung, k6["planung"], planfreigabe, k6["antrag"], freigabe_id, k6["pruefung"], alt, neu, kern.jetzt_iso()))
    return {**k6, "fortschreibung": kennung, "planfreigabe": planfreigabe, "freigabe": freigabe_id, "plan_hash_alt": alt, "plan_hash_neu": neu}


def k6_erteilung_daten(k6):
    """Was der Nachweis `freigabe.erteilen` bei einer Erteilung nach k6 dazu trägt."""
    return {feld: k6[feld] for feld in ("grundlage", "schalter", "pruefung", "fortschreibung", "plan_hash_vorher", "plan_hash_nachher")}


def fortschreibung_nachweisen(db, k6):
    """Der Ketteneintrag `planung.freigabe_fortgeschrieben` nach dem der Erteilung, Akteur die Plattform (k12)."""
    kern.nachweis("planung.freigabe_fortgeschrieben", {"id": k6["fortschreibung"], **{feld: k6[feld] for feld in (
        "planung", "planfreigabe", "antrag", "freigabe", "pruefung", "plan_hash_alt", "plan_hash_neu", "plan_hash_vorher", "plan_hash_nachher")}},
                  akteur="planung", db=db)


def _k6_schalten(mensch, akteur, grund, stand, art, praefix=K6_PRAEFIX):
    import planung
    if not isinstance(grund, str) or not grund.strip():
        raise kern.Verweigert("pflichtfeld_leer:grund")
    if len(grund) > planung.GO_TEXT_MAX:
        raise kern.Verweigert("text_zu_lang:grund", hoechstens=planung.GO_TEXT_MAX)
    with kern.transaktion() as db:
        kennung = kern.neue_id(db, praefix)
        db.execute("INSERT INTO kriterien_k6_schalter (id, stand, grund, mensch, ts) VALUES (?, ?, ?, ?, ?)", (kennung, stand, grund, mensch, kern.jetzt_iso()))
        kern.nachweis(art, {"id": kennung, "stand": stand, "grund_sha256": hashlib.sha256(grund.encode("utf-8")).hexdigest()}, akteur=akteur, db=db)
    return {"id": kennung, "stand": stand}


@kern.antwortet
def k6_einschalten_mensch(mensch, grund):
    """`./firma planpruefer k6-einschalten --grund … --mensch gruender` (Nachbesserung, Befund 1): nur der Gründer im eigenen Terminal, nie auf dem Weg des
    Architekten (auch nicht mit Dauerauftrag oder Vollmacht), nie in der Stab-Sitzung, nie für einen Agenten (`nur_gruender_terminal`). Zugleich seine
    Mandatsfreigabe R-35."""
    handlung_weg.nur_gruender_terminal(mensch, "planpruefer.k6_einschalten")
    return _k6_schalten(mensch, kern.mensch_pruefen(mensch), grund, AN, "planpruefer.k6_einschalten")


@kern.antwortet
def k6_ausschalten_mensch(mensch, grund):
    """`./firma planpruefer k6-ausschalten --grund … --mensch gruender`: auf demselben Weg."""
    handlung_weg.nur_gruender_terminal(mensch, "planpruefer.k6_ausschalten")
    return _k6_schalten(mensch, kern.mensch_pruefen(mensch), grund, AUS, "planpruefer.k6_ausschalten")


# --- Zwischenfreigabe der Art kriterium beim Architekten (S-692; R-35, k6-Zwischen, C-09 Teil 1, Z-38 A-k6) --------------------------------------------
# Eine Freigabe der Art kriterium an einer Story (Entscheidung E1: nur Story; Feature und Ziel bleiben beim Gründer) in einem freigegebenen Ziel (Status bereit)
# liegt beim Architekten statt beim Gründer. Er erteilt sie nur auf dem Weg von S-691 (`k6_erteilung_pruefen`: Zustimmung des E-PO, `planung.pruefung`
# bestanden zum Plan-Hash nach der Änderung, Fortschreibung), mit den vier Ketteneinträgen von S-691. Grundlage ist R-35, ein zweiter Schalter des Gründers
# (`zwischen_schalter`), ausgeliefert aus; ohne Migration in `kriterien_k6_schalter` mit eigenem Präfix. Wirkt nur zusammen mit k6 (`k6_planung`).
# Eingeschaltet endet für diese Fälle der Weg des Architekten ohne Prüfbericht (Chat nach E16-03, Dauerauftrag, Vollmacht: `pruefung_fehlt`, auch wenn k6 aus
# ist), die Stab-Sitzung verweigert `nur_gruender_terminal`, und das Terminal des Gründers bleibt Notweg ohne Prüfbericht, in der Kette als `zwischenfreigabe:
# gruender`. Der Adressat in „wartet auf Mensch“ (`menschwarten`) wird beim Lesen aus Schalter und Lage abgeleitet (`zwischen_an`); nach dem Ausschalten liegt
# eine offene Freigabe wieder beim Gründer. Kein Dauerauftrag und keine Vollmacht trägt den Weg (DA-2 widerrufen). `vollmacht_architekt`, `vollmacht.WIRKSAM`,
# E16-03 und `freigabe.NUR_GRUENDER_ERTEILT` bleiben unverändert. Checked by: tests/test_s692_zwischenfreigabe.py.
K6_ZWISCHEN = "k6_zwischen"
ZWISCHEN_ERSATZ = ("Der Architekt erteilt eine Zwischenfreigabe der Art kriterium nur mit bestandenem Prüfbericht zum Plan-Hash nach der Änderung (Weg k6); "
                   "sonst erteilt der Gründer im eigenen Terminal.")


def zwischen_schalter(db):
    """Die Kennung der letzten Entscheidung des Gründers zum Schalter der Zwischenfreigabe, wenn ihr Stand genau `an` ist; sonst None (keine Zeile oder ein
    anderer Stand: aus). Liest nur."""
    zeile = db.execute("SELECT id, stand FROM kriterien_k6_schalter WHERE id LIKE ? ORDER BY rowid DESC LIMIT 1", (_ZWISCHEN_MUSTER,)).fetchone()
    return zeile["id"] if zeile is not None and zeile["stand"] == AN else None


def zwischen_bereich(db, antrag):
    """E1, E2: Schalter an, Antrag an einem Kriterium einer Story, das Ziel darüber ist freigegeben (`bereit`). Liest nur."""
    if zwischen_schalter(db) is None:
        return False
    eintrag = db.execute("SELECT ebene FROM eintraege WHERE id = ?", (antrag["eintrag"],)).fetchone()
    if eintrag is None or eintrag["ebene"] != "story":
        return False
    ziel = _ziel_des_eintrags(db, antrag["eintrag"])
    return ziel is not None and ziel["status"] == "bereit"


def zwischen_beim_architekten(db, antrag):
    """A4, A5: Die Freigabe liegt beim Architekten, wenn sie im Bereich liegt und zugleich k6 für den Eintrag gilt; sonst beim Gründer. Liest nur."""
    return zwischen_bereich(db, antrag) and k6_planung(db, antrag["eintrag"]) is not None


def zwischen_an(db, gegenstand):
    """Für `menschwarten`: auf wen eine offene Freigabe der Art kriterium wartet, `architekt` oder `gruender`. Abgeleitet beim Lesen, ohne Spalte. Was sich nicht
    lesen lässt, bleibt beim Gründer."""
    if zwischen_schalter(db) is None:
        return "gruender"
    kennung = gegenstand.get("antrag") if isinstance(gegenstand, dict) else None
    antrag = db.execute("SELECT * FROM kriterium_antraege WHERE id = ?", (kennung,)).fetchone() if isinstance(kennung, str) else None
    if antrag is None or antrag["status"] != "offen":
        return "gruender"
    try:
        return "architekt" if zwischen_beim_architekten(db, antrag) else "gruender"
    except kern.Verweigert:
        return "gruender"


def zwischen_erteilung_pruefen(db, antrag, weg):
    """E2, vor der Wirkung einer Freigabe der Art kriterium, die nicht auf dem Weg k6 erteilt wird. Außerhalb des Bereichs None: alles wie bisher. Im Bereich
    verweigert der Weg des Architekten `pruefung_fehlt` (ohne Weg k6 gibt es keinen Prüfbericht), jeder andere Weg als das Terminal `nur_gruender_terminal`; im
    Terminal liefert sie `gruender` für die Kette. Liest nur."""
    if not zwischen_bereich(db, antrag):
        return None
    if kern.architekt_auftrag():
        raise kern.Verweigert("pruefung_fehlt", antrag=antrag["id"], grundlage=K6_ZWISCHEN, k6=AN if k6_schalter(db) else AUS, ersatz=ZWISCHEN_ERSATZ)
    if weg != "terminal":
        raise kern.Verweigert("nur_gruender_terminal", handlung="freigabe.erteilen", grundlage=K6_ZWISCHEN, weg=weg, ersatz=handlung_weg.ERSATZ)
    return "gruender"


@kern.antwortet
def zwischen_einschalten_mensch(mensch, grund):
    """`./firma planpruefer k6-zwischen-einschalten --grund … --mensch gruender` (Nachbesserung, Befund 1 und 3): nur der Gründer im eigenen Terminal, nie auf
    dem Weg des Architekten (auch nicht mit Dauerauftrag oder Vollmacht), nie in der Stab-Sitzung, nie für einen Agenten (`nur_gruender_terminal`). Zugleich
    seine Mandatsfreigabe R-35 für die Zwischenfreigaben."""
    handlung_weg.nur_gruender_terminal(mensch, "planpruefer.k6_zwischen_einschalten")
    return _k6_schalten(mensch, kern.mensch_pruefen(mensch), grund, AN, "planpruefer.k6_zwischen_einschalten", ZWISCHEN_PRAEFIX)


@kern.antwortet
def zwischen_ausschalten_mensch(mensch, grund):
    """`./firma planpruefer k6-zwischen-ausschalten --grund … --mensch gruender`: auf demselben Weg."""
    handlung_weg.nur_gruender_terminal(mensch, "planpruefer.k6_zwischen_ausschalten")
    return _k6_schalten(mensch, kern.mensch_pruefen(mensch), grund, AUS, "planpruefer.k6_zwischen_ausschalten", ZWISCHEN_PRAEFIX)


# --- S-1677: Beilage zum Eingabepaket (Angaben aus Modell und Datenbank) ----
# Die Beilage steht neben dem Planinhalt: Plan-Hash und `planinhalt` kennen sie nicht, `planpruefer.eingabe_sha256` schließt sie über das Paket ein. Hinein kommt
# nur, was eine Positivliste passieren lässt: Kennungen, Namen, Pfade und die Definitionen aus Modell und Code, nie ein Text aus einer Datenbankspalte, den jemand
# geschrieben hat (auch nicht `zweck` eines Außenschritts). Jeder Wert läuft durch `_klar` (Geheimnis, Konto, Kontakt, absoluter Pfad). Was fehlt oder
# zurückgehalten wird, steht als Lücke mit Bezug darin. Es zählt kein Status, sonst änderte schon die Umsetzung den sha256.
BEILAGE_VERSION = 1
ANGABEN = ("rechte", "testsuite", "unterlage", "aussenschritt_grund")
_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_.:*-]{0,80}")
_KENNUNG = re.compile(r"(?<![\w./-])[A-Z]{1,4}-[1-9]\d*(?![\w/-]|\.\w)")
# Arten ohne Tabelle hier stehen als Lücke `art_nicht_aufgeloest` in der Beilage.
_KENNUNG_TABELLE = {"AS": "aussenschritte", "A": "freigaben", "D": "entscheidungen", "AH": "adhoc", "S": "eintraege", "F": "eintraege", "E": "eintraege",
                    "Z": "eintraege", "BF": "befunde", "FR": "fachreviews", "KA": "kriterium_antraege", "ML": "messlaeufe", "N": "nachrichten",
                    "PL": "planungen", "R": "berichte", "RK": "rueckgaben", "T": "termine"}
# Ein Pfad mit Ordner und Endung; URL-Teile passen wegen des Zeichens davor nicht.
_PFAD = re.compile(r"(?<![\w./~@:\\-])(?:[\w.-]+/)+[\w.-]*\.[A-Za-z0-9]{1,8}(?![\w/@-])")
# Ein Dateiname ohne Ordner nur mit bekannter Endung, sonst zählte jedes „z.B“ und jede Versionsnummer.
_DATEI = re.compile(r"(?<![\w./~@:\\-])(?:\.env(?:\.[\w-]+)?|[\w-][\w.-]*\.(?:md|py|ya?ml|jsonl?|toml|tsv|csv|txt|sh|html|css|js|ts|svg|pdf|xml|ini|cfg|lock|plist|sql"
                    r"|env|pem|key))(?![\w/@-]|\.\w)")
# Absoluter Pfad: Er wird nie gezeigt und nie im Dateisystem gesucht.
_ABSOLUT = re.compile(r"(?<![\w./-])(?:~/[\w.-]+|/[\w.-]+/[\w.-]*|/[\w-]+\.[A-Za-z0-9]{1,8})|(?<![A-Za-z0-9])[A-Za-z]:\\\S")
_KRITERIUM = re.compile(r"(?:AH|S|F|E|Z)-[1-9]\d*:[A-Za-z0-9_.-]{1,40}")
# S-1785: ISO-Datum oder ISO-Zeitpunkt, mit oder ohne Zone; ohne re.ASCII zählten auch andere Ziffern.
_FAELLIG = re.compile(r"\d{4}-\d{2}-\d{2}(?:T\d{2}:\d{2}(?::\d{2}(?:\.(?:\d{3}|\d{6}))?)?(?:Z|[+-]\d{2}:\d{2})?)?", re.ASCII)
# Die Grenzen um IBAN und Rufnummer zählen den Unterstrich nicht als Wortzeichen: `konto_DE…` ist auch ein Konto.
_KONTAKT = re.compile(r"@|(?<![A-Za-z0-9])(?i:[A-Z]{2}\d{2}(?: ?[A-Z0-9]{4}){2,7}(?: ?[A-Z0-9]{1,3})?)(?![A-Za-z0-9])|\+\d{2}[\d /()-]{6,}"
                      r"|(?<![A-Za-z0-9.])0\d{2,4}[ /-]\d{5,}|(?<![A-Za-z0-9.])0\d{7,}(?![A-Za-z0-9])"
                      r"|(?i:(?:konto|account|passwor[dt]|token|secret|api[_-]?key)[\w-]*\s*[=:]\s*\S)")
# Mehr Ziffern hat keine Kennung der Firma; eine längere Zahl hinter dem Präfix kann ein Konto sein.
_KENNUNG_ZIFFERN = 6
# Eine Angabe, die als Ganzes ein Pfad sein kann (auch `Makefile` oder `src/`); absolut und `~` passen nicht.
_SCHLICHT = re.compile(r"(?:[\w.-]+/)*[\w.-]+/?")


def _klar(wert):
    """Ein Text ohne Geheimnis, Konto, Kontaktdatum und absoluten Pfad."""
    import sicherung
    return isinstance(wert, str) and not (sicherung.SECRET.search(wert) or sicherung.ABS_PFAD_LINUX.search(wert) or _KONTAKT.search(wert))


def _name(wert):
    return isinstance(wert, str) and _NAME.fullmatch(wert) is not None and _klar(wert)


class _Luecken:
    def __init__(self):
        self.zeilen = {}

    def __call__(self, angabe, grund, bezug, **mehr):
        schluessel = (angabe, grund, tuple(sorted(mehr.items())))
        self.zeilen.setdefault(schluessel, set()).update([bezug] if isinstance(bezug, str) else bezug)

    def liste(self):
        return [{"angabe": angabe, "grund": grund, **dict(mehr), "bezug": sorted(bezug)} for (angabe, grund, mehr), bezug in sorted(self.zeilen.items(), key=repr)]

    def bezuege(self, angabe):
        return {b for (a, _, _), bezug in self.zeilen.items() if a == angabe for b in bezug}


def _namensliste(werte, luecke, bezug):
    gut = sorted({w for w in werte or [] if _name(w)})
    if len(gut) != len(set(map(str, werte or []))):
        luecke("rechte", "wert_zurueckgehalten", bezug)
    return gut


def _beilage_rechte(m, inhalt, luecke):
    """(a) Je Agent der Teams, die im Plan Arbeit tragen, was Modell und Werkzeugprofil festlegen."""
    import profile
    teams = {}
    for story in inhalt["stories"]:
        if story["team"]:
            teams.setdefault(story["team"], set()).add(story["id"])
        else:
            luecke("rechte", "story_ohne_team", story["id"])
    for feature in inhalt["features"]:
        for team in feature["teams"]:
            teams.setdefault(team, set()).add(feature["id"])
    rechte, profile_genutzt = [], {}
    for team, bezug in sorted(teams.items()):
        daten = m["teams"].get(team)
        if daten is None:
            luecke("rechte", "team_unbekannt", bezug, **({"team": team} if _name(team) else {}))
            continue
        rollen = [("T-PO", daten.get("po_agent")), ("T-AM", daten.get("teamcoach_agent")), *(("T-UT", a) for a in daten.get("umsetzung") or [])]
        rollen = [(rolle, agent) for rolle, agent in rollen if agent]
        if not rollen:
            luecke("rechte", "team_ohne_mitglieder", bezug, team=team)
        for rolle, agent in sorted(rollen):
            if not _name(agent) or agent not in m["agents"]:
                luecke("rechte", "agent_unbekannt", bezug, **({"agent": agent} if _name(agent) else {}))
                continue
            zeile = m["agents"][agent]
            blueprint = kern.blueprint_von(zeile, m)
            profil = kern.profil_von(zeile, m)
            gueltig = isinstance(profil, str) and profil in profile.PROFILE
            # S-1783: Nur wer gar keinen Blueprint nennt, ist aus Profil und Agentendaten beschrieben; ein genannter, nicht vorhandener bleibt eine Lücke.
            ohne_blueprint = zeile.get("blueprint") in (None, "") and gueltig
            if not blueprint and not ohne_blueprint:
                luecke("rechte", "blueprint_fehlt", bezug, agent=agent)
            if not gueltig:
                luecke("rechte", "werkzeugprofil_fehlt", bezug, agent=agent)
                profil = ""
            else:
                profile_genutzt.setdefault(profil, set()).update(bezug)
            for klasse in ("autonom", "freigabe", "tabu"):
                if blueprint and klasse not in blueprint:  # eine leere Liste ist eine Angabe, ein fehlendes Feld nicht
                    luecke("rechte", "rechteklasse_fehlt", bezug, agent=agent, klasse=klasse)
            # Ohne Blueprint ist eine Klasse nicht festgelegt (None), nie geprüft leer.
            klassen = {klasse: _namensliste(blueprint.get(klasse), luecke, bezug) if blueprint else None for klasse in ("autonom", "freigabe", "tabu")}
            eintrag = {"agent": agent, "rolle": rolle, "team": team, "profil": profil, **klassen,
                       "zusatzrechte": _namensliste(zeile.get("rechte"), luecke, bezug), "bezug": sorted(bezug)}
            if ohne_blueprint:
                eintrag["herkunft"] = {"blueprint": "keiner_genannt", "profil": "agent.werkzeuge", "zusatzrechte": "agent.rechte"}
                verboten = profile._nie(zeile, {}, m)  # dieselbe Ableitung wie „Nie“ in der Agentendatei
                if verboten:
                    eintrag["tabu"] = _namensliste(verboten, luecke, bezug)
                    eintrag["herkunft"]["tabu"] = "policies.unvereinbarkeiten über agent.chain_link"
            rechte.append(eintrag)
    profile_liste = []
    for profil, bezug in sorted(profile_genutzt.items()):
        eintrag = profile.PROFILE[profil]
        teil = {"profil": profil}
        for feld in ("eingebaut", "plattformen", "bash"):
            teil[feld] = [w for w in eintrag[feld] if _klar(w)]
            if len(teil[feld]) != len(eintrag[feld]):
                luecke("rechte", "wert_zurueckgehalten", bezug, profil=profil)
        profile_liste.append(teil)
    return rechte, profile_liste


def _beilage_testsuiten(db, m, plan, luecke):
    """(b) Je Testsuite, die ein Messbefehl des Plans nennt, ihre Definition aus dem Modell und die Produkte, für die sie Pflicht ist."""
    import backlog
    import planung
    import prueflauf
    bekannt, pflicht = prueflauf.pruefungen(m), prueflauf.vor_zustimmung(m)
    suiten = {}
    for nr in plan:
        for k in backlog._kriterien_aktuell(db, nr):
            code = f"{nr}:{k['schluessel']}"
            name = planung._pruefung_des_kriteriums(k)
            if not name:
                if k["pruefart"] in prueflauf.MECHANISCH:
                    luecke("testsuite", "keine_suite_genannt", code)
                continue
            suite, _, auswahl = name.partition("@")
            if suite not in bekannt:
                luecke("testsuite", "suite_unbekannt", code, **({"name": suite} if _name(suite) else {}))
                continue
            dateien = [a for a in auswahl.split(",") if a]
            gut = tuple(sorted(a for a in dateien if re.fullmatch(r"[\w./-]+(?:::\w+)*", a) and _klar(a)))
            if len(gut) != len(set(dateien)):
                luecke("testsuite", "wert_zurueckgehalten", code, name=suite)
            suiten.setdefault((suite, gut), set()).add(code)
    ergebnis = []
    for (suite, auswahl), bezug in sorted(suiten.items()):
        definition = bekannt[suite]
        teil = {"suite": suite, "auswahl": list(auswahl), "produkte": sorted(p for p, liste in pflicht.items() if suite in liste and _name(p)),
                "bezug": sorted(bezug)}
        for feld in ("art", "befehl", "umgebung", "zeitlimit_s", "nur_vor_zustimmung", "konfiguration_hauptzweig"):
            if feld not in definition:
                continue
            wert = definition[feld]
            if all(isinstance(w, (bool, int)) or _klar(w) for w in (wert if isinstance(wert, list) else [wert])):
                teil[feld] = wert
            else:
                luecke("testsuite", "wert_zurueckgehalten", bezug, name=suite)
        ergebnis.append(teil)
    return ergebnis


def _pfad_erlaubt(pfad):
    """Kein Weg nach oben, nichts aus der Laufzeit, keine Git-Interna und kein Dateiname, den der Guard als geheim führt."""
    import aussen
    teile = pfad.split("/")
    return not ({"..", "."} & set(teile)) and teile[0] != "laufzeit" and not any(t.startswith(".git") for t in teile) and not aussen._geheim(teile) and _klar(pfad)


def _vorhanden(produkte, pfad):
    """Gesucht in der Firma und in den Produkten des Teams; `<produkt>/…` meint auch `produkte/<produkt>/…`. Endet die Angabe auf `/`, zählt nur ein Ordner."""
    home = kern.home()
    orte = [(home, pfad), *((home / "produkte" / p, pfad) for p in produkte)]
    erster, _, rest = pfad.partition("/")
    if rest and erster in produkte:
        orte.append((home / "produkte" / erster, rest))
    for wurzel, teil in orte:
        try:
            ziel = (wurzel / teil).resolve()
            if ziel.is_relative_to(wurzel.resolve()) and (ziel.is_dir() if pfad.endswith("/") else ziel.is_file()):
                return True
        except OSError:
            continue
    return False


def _kennung_tabelle(kennung):
    """Die Tabelle zur Art der Kennung; None bei unbekannter Art oder zu langer Zahl."""
    art, _, zahl = kennung.partition("-")
    return _KENNUNG_TABELLE.get(art) if len(zahl) <= _KENNUNG_ZIFFERN else None


def _beilage_unterlagen(db, m, inhalt, luecke):
    """(c) Kennungen und Pfade, die `braucht`, `eingang` und `voraussetzungen` der Stories nennen. Nur die Kennung oder der Pfad kommt heraus, nie der Satz.
    Was sich nicht auflösen lässt, steht als Lücke darin; ein absoluter oder unsauberer Pfad ohne seinen Wert, eine unbekannte Kennung nur mit ihrem Präfix.
    In `braucht` und `eingang` bekommt außerdem jede Angabe, die nicht als Ganzes eine Kennung oder ein Pfad ist, ihre eigene Lücke mit Feld und Nummer, ohne Wert."""
    import storyfelder
    genannt = {}
    for story in inhalt["stories"]:
        text = "\n".join(str(story.get(feld) or "") for feld in ("braucht", "eingang", "voraussetzungen"))
        produkte = [p for p in (m["teams"].get(story["team"], {}).get("produkte") or []) if _name(p)]
        for kennung in _KENNUNG.findall(text):
            tabelle = _kennung_tabelle(kennung)
            if tabelle is None:
                luecke("unterlage", "art_nicht_aufgeloest", story["id"], praefix=kennung.partition("-")[0])
                continue
            da = db.execute(f"SELECT 1 FROM {tabelle} WHERE id = ?", (kennung,)).fetchone() is not None
            genannt.setdefault(("kennung", kennung, "" if da else "nicht_vorhanden"), set()).add(story["id"])
        if _ABSOLUT.search(text):
            luecke("unterlage", "absoluter_pfad", story["id"])
        # Ohne Ordner wird nur in den Wurzeln gesucht; dort nicht gefunden heißt nicht, dass es die Datei nirgends gibt.
        for muster, fehlt in ((_PFAD, "nicht_vorhanden"), (_DATEI, "ohne_ordner_nicht_gefunden")):
            for pfad in muster.findall(text):
                if not _pfad_erlaubt(pfad):
                    luecke("unterlage", "wert_zurueckgehalten", story["id"])
                    continue
                genannt.setdefault(("pfad", pfad, "" if _vorhanden(produkte, pfad) else fehlt), set()).add(story["id"])
        for feld in ("braucht", "eingang"):
            for nr, angabe in enumerate(storyfelder.zerlegen(str(story.get(feld) or "")), 1):
                wert = angabe["wert"]
                datei = wert.partition("::")[0]
                if _KENNUNG.fullmatch(wert) and _kennung_tabelle(wert):
                    continue
                if (_PFAD.fullmatch(datei) or _DATEI.fullmatch(datei)) and _pfad_erlaubt(datei):
                    continue
                # `Makefile`, `src/`, `Umsatz.xlsx`: Der Wert kommt nur hinein, wenn es ihn gibt.
                if _SCHLICHT.fullmatch(wert) and _pfad_erlaubt(wert.rstrip("/")) and _vorhanden(produkte, wert):
                    genannt.setdefault(("pfad", wert, ""), set()).add(story["id"])
                    continue
                luecke("unterlage", "angabe_nicht_aufgeloest", story["id"], feld=feld, nr=nr)
    unterlagen = {}
    for (art, wert, grund), bezug in genannt.items():
        if grund:
            luecke("unterlage", grund, bezug, **{art: wert})
        else:
            unterlagen.setdefault((art, wert), set()).update(bezug)
    return [{art: wert, "bezug": sorted(bezug)} for (art, wert), bezug in sorted(unterlagen.items())]


def _faelligkeit_gueltig(wert):
    """S-1785: nur ein ISO-Datum oder ISO-Zeitpunkt, den es gibt. Die enge Form lässt keinen Freitext in die Beilage."""
    if not (isinstance(wert, str) and _FAELLIG.fullmatch(wert)):
        return False
    try:
        kern.zeit_lesen(wert.replace("Z", "+00:00"))
    except kern.Verweigert:
        return False
    return True


def _beilage_aussenschritte(db, plan, luecke):
    """(d) Die Außenschritte des Plans ohne Freitext: `zweck` und `erwartet` sind geschrieben und fehlen, das steht je Schritt als Lücke darin.
    S-1785: Fälligkeit (`aussenschritt_angaben.faellig`; die gleichnamige Spalte an `aussenschritte` trägt die Planmarke, kein Datum) und Bediener stehen als
    feste Angaben darin. Was fehlt oder ungültig ist, fehlt im Schritt und steht ohne seinen Wert als Lücke."""
    import aussen
    schritte = []
    for z in db.execute("SELECT a.id, a.art, a.bezug, a.kriterium, a.bediener, f.faellig FROM aussenschritte a "
                        "LEFT JOIN aussenschritt_angaben f ON f.aussenschritt = a.id WHERE a.status != 'abgelehnt' ORDER BY a.rowid").fetchall():
        if z["bezug"] not in plan:
            continue
        schritt = {"id": z["id"], "art": z["art"] if _name(z["art"]) else "", "bezug": z["bezug"],
                   **({"kriterium": z["kriterium"]} if _KRITERIUM.fullmatch(z["kriterium"] or "") else {})}
        # Ein Architekt als Bediener gilt auch bei später ausgeschaltetem Schalter: Die Zeile nennt den gespeicherten
        # Bediener, nicht den wirksamen (`aussen.bediener_wirksam`). Er gilt nur bei den Arten, die `aussen._bediener_pruefen` ihm erlaubt.
        architekt = z["art"] in aussen.BEDIENER_ARCHITEKT_ARTEN and kern.ist_architekt(z["bediener"])
        for feld, gueltig in (("faellig", _faelligkeit_gueltig), ("bediener", lambda w: w in aussen.BEDIENER or architekt)):
            wert = z[feld]
            if wert in (None, ""):
                luecke(f"aussenschritt_{feld}", "fehlt", z["bezug"], aussenschritt=z["id"])
            elif not gueltig(wert):
                luecke(f"aussenschritt_{feld}", "ungueltig", z["bezug"], aussenschritt=z["id"])
            else:
                schritt[feld] = wert
        schritte.append(schritt)
        luecke("aussenschritt_grund", "freitext_weggelassen", z["bezug"], aussenschritt=z["id"])
    return schritte


def beilage(db, kennung, m, inhalt):
    """S-1677: die Beilage zum Planinhalt `inhalt`. Liest nur. Je Bezug des Plans und je Angabe aus `ANGABEN` steht die Angabe oder eine Lücke darin."""
    plan = sorted({z["id"] for z in (*inhalt["features"], *inhalt["stories"])} | {z["eintrag"] for z in inhalt["kriterien"]})
    luecke = _Luecken()
    rechte, profile_liste = _beilage_rechte(m, inhalt, luecke)
    testsuiten = _beilage_testsuiten(db, m, plan, luecke)
    unterlagen = _beilage_unterlagen(db, m, inhalt, luecke)
    schritte = _beilage_aussenschritte(db, set(plan), luecke)
    belegt = {"rechte": {b for z in rechte for b in z["bezug"]}, "testsuite": {b.partition(":")[0] for z in testsuiten for b in z["bezug"]},
              "unterlage": {b for z in unterlagen for b in z["bezug"]}, "aussenschritt_grund": set()}
    for angabe in ANGABEN:
        ohne = set(plan) - belegt[angabe] - {b.partition(":")[0] for b in luecke.bezuege(angabe)}
        if ohne:
            luecke(angabe, "nichts_genannt", ohne)
    return {"version": BEILAGE_VERSION, "rechte": rechte, "werkzeugprofile": profile_liste, "testsuiten": testsuiten, "unterlagen": unterlagen,
            "aussenschritte": schritte, "luecken": luecke.liste()}


# --- Identität des Planprüfers (S-485), nur der Gründer ---------------------

def benennbar_pruefen(agent):
    """Ein Agent der Firma, nicht archiviert, nie Architekt oder Stab. Die Unabhängigkeit von der einzelnen Planung prüft der Bericht (`unabhaengig_pruefen`)."""
    daten = kern.modell()["agents"].get(agent)
    if daten is None or daten.get("status") == "archiviert":
        raise kern.Verweigert("agent_unbekannt", agent=agent)
    if kern.ist_architekt(agent) or agent == kern.STAB_AGENT:
        raise kern.Verweigert("pruefer_nicht_unabhaengig", wer=agent)


def _identitaet(mensch, agent, art):
    handlung_weg.nur_gruender_terminal(mensch, art)
    akteur = kern.mensch_pruefen(mensch)
    with kern.transaktion() as db:
        zeile = db.execute("SELECT widerrufen FROM planpruefer_identitaeten WHERE agent = ?", (agent,)).fetchone()
        if art == "planpruefer.benennen":
            benennbar_pruefen(agent)
            if zeile is not None:  # Auch eine widerrufene: Neu erteilt würden ihre alten Berichte wieder gelten.
                raise kern.Verweigert("identitaet_widerrufen" if zeile["widerrufen"] else "identitaet_bereits_da", agent=agent)
            db.execute("INSERT INTO planpruefer_identitaeten (agent, erteilt, widerrufen) VALUES (?, ?, '')", (agent, kern.jetzt_iso()))
        else:
            if zeile is None or zeile["widerrufen"]:
                raise kern.Verweigert("nur_planpruefer", wer=agent)
            db.execute("UPDATE planpruefer_identitaeten SET widerrufen = ? WHERE agent = ?", (kern.jetzt_iso(), agent))
        kern.nachweis(art, {"agent": agent}, akteur=akteur, db=db)
    return {"agent": agent}


@kern.antwortet
def benennen_mensch(mensch, agent):
    """`./firma planpruefer benennen <agent>`: Nur der Gründer im eigenen Terminal erteilt die Identität. Ein Werkzeug oder Recht bekommt der Agent damit nicht."""
    return _identitaet(mensch, agent, "planpruefer.benennen")


@kern.antwortet
def widerrufen_mensch(mensch, agent):
    """`./firma planpruefer widerrufen <agent>`: Seine Berichte zählen nicht mehr; endgültig, er wird nicht wieder benannt."""
    return _identitaet(mensch, agent, "planpruefer.widerrufen")


# --- Auskunft für den Gründer (S-484), nur lesend ---------------------------

def _nur_gruender(mensch, handlung):
    handlung_weg.nur_gruender_terminal(mensch, handlung)
    kern.mensch_pruefen(mensch)


@kern.antwortet
def bedingungen_mensch(mensch, kennung):
    """`./firma planpruefer bedingungen <PL-n>`: Was der Planfreigabe ohne den Gründer fehlte. Erteilt nichts und ändert nichts."""
    _nur_gruender(mensch, "planpruefer.bedingungen")
    with kern.lesen() as db:
        return bedingungen_pruefen(db, kennung)


@kern.antwortet
def auftrag_mensch(mensch, kennung, auftrag):
    """`./firma planpruefer auftrag <PL-n> <Auftrag>`: Deckt die freigegebene Planung den Auftrag? Nur Auskunft, keine Ausnahme von der eigenen Freigabe."""
    _nur_gruender(mensch, "planpruefer.auftrag")
    with kern.lesen() as db:
        auftrag_gedeckt(db, kennung, auftrag)
    return {"planung": kennung, "auftrag": auftrag, "gedeckt": True}


# --- Werkzeug des Planprüfers und Weckweg (S-485, Rechte-Teil) --------------
# Entscheidung des Gründers 03.12.: jetzt bauen, ausgeschaltet. Die Werkzeuge stehen an der Plattform backlog (`backlog.planpruefung_lesen`,
# `backlog.pruefung_abgeben`) und verweigern `planpruefer_werkzeug_aus` nach der Identität und vor jeder anderen Prüfung, solange der Schalter aus ist.

WERKZEUG_AUS = "planpruefer_werkzeug_aus"
WERKZEUG_ERSATZ = ("Das schaltet nur der Gründer im eigenen Terminal ein: ./firma planpruefer werkzeug-einschalten --grund \"…\" --mensch gruender; dazu muss der "
                   "Planprüfer selbst gelten (./firma planpruefer einschalten) und die Identität benannt sein (./firma planpruefer benennen <agent>).")
ART = "planpruefer_bericht"  # Art der Arbeit im Takt; Weckregel und Zeile in `wecken` und `arbeit` (model/platforms.yaml), wirksam nur mit `werkzeug_an`


def werkzeug_an(db):
    """Ist das Werkzeug des Planprüfers eingeschaltet? Nur, wenn die letzte Zeile in `planpruefer_werkzeug_schalter` genau `an` sagt. Ohne Zeile, mit anderem
    Wert oder unlesbarer Tabelle aus (fail-closed für eine Befugnis). Eine Konfiguration oder ein anderer Schalter zählt nicht."""
    try:
        zeile = db.execute("SELECT stand FROM planpruefer_werkzeug_schalter ORDER BY rowid DESC LIMIT 1").fetchone()
        return zeile is not None and zeile["stand"] == AN
    except (sqlite3.Error, IndexError, KeyError, TypeError):
        return False


def werkzeug_frei(db):
    """Die erste Prüfung beider Werkzeuge nach der Identität. Liest nur."""
    if not werkzeug_an(db):
        raise kern.Verweigert(WERKZEUG_AUS, ersatz=WERKZEUG_ERSATZ)


def auftrag_lesen(db, planung_id, wer, m):
    """Für `backlog.planpruefung_lesen`: Auftragstext, Checkliste, Eingabepaket und dessen sha256 zum offenen Antrag, genau das, worauf der Bericht sich bezieht
    (Z36-k7). Dieselben Bedingungen wie beim Bericht: Planprüfer gilt, Planung beantragt, unabhängig, erteilte Identität. Liest nur."""
    import planung
    werkzeug_frei(db)
    if _ist_probe(planung_id):
        return _probe_lesen(db, planung_id, wer)
    plan = planung._planung(db, planung_id)
    if not gilt(db, planung_id):
        raise ausgeschaltet(db)
    if plan["status"] != "beantragt":
        raise kern.Verweigert("planung_nicht_beantragt", status=plan["status"])
    unabhaengig_pruefen(db, planung_id, wer, m)
    identitaet_pruefen(db, wer)
    _modell_wie_geprueft(db, wer)
    paket = planung.eingabepaket(db, planung_id, m)
    eingabe = planpruefer.eingabe_sha256(paket)
    return {"planung": planung_id, "plan_hash": paket["plan_hash"], "eingabe_sha256": eingabe, **_leseinhalt(paket),
            "geprueft": gueltig_geprueft(db, planung_id, paket["plan_hash"], eingabe)}


# --- Probelauf (S-1676, V1) --------------------------------------------------
# Die Einschaltbedingung. Eine Identität der Prüfzelle stellt die Probe: zwei Planinhalte (einer mit fünf eingebauten Fehlern, einer sauber) und die Kennungen
# der Fehler; das ist ihre Bestätigung im Nachweis. Die benannte Identität des Planprüfers liest und berichtet über dieselben Werkzeuge wie an einer Planung
# (Paketkennung PPP-n statt PL-n), auch bei ausgeschaltetem Prüfer, nie ohne den Schalter des Werkzeugs. Der Architekt reicht die drei Rohberichte ein, die
# Plattform rechnet. Nichts davon schreibt an einer Planung. Widerrufen kann nur der Gründer. Checked by: tests/test_planpruefer_probelauf.py.
V3_STORY = "S-1675"  # die Checkliste (V3); wer daran mitgearbeitet hat, wählt keine Fehler
PROBE_PAKET = "PPP"


def _ist_probe(kennung):
    return isinstance(kennung, str) and kennung.startswith(f"{PROBE_PAKET}-")


def _v3_traeger(db):
    """V3 und jede Story, mit der ihr berichteter Commit in den Hauptzweig kam oder über die sie geschlossen wurde (Bündel): Auch wer das Bündel gebaut oder
    geprüft hat, war an V3 beteiligt. Es zählt der jüngste berichtete Commit je Produkt, auch aus einer früheren Runde. Fehlt an einer abgenommenen V3 der Stand
    und der Bezug auf ein Bündel, oder ist der Weg des Commits nicht zu finden, weigert es `v3_beteiligte_unklar` (fail-closed)."""
    import backlog
    traeger = {V3_STORY} | {z[0] for z in db.execute("SELECT DISTINCT bezug FROM kriterium_ergebnisse WHERE eintrag = ? AND bezug LIKE 'S-%'", (V3_STORY,))}
    staende = db.execute("SELECT produkt, commit_hash FROM berichtsstaende WHERE rowid IN (SELECT max(rowid) FROM berichtsstaende WHERE story = ? GROUP BY produkt)",
                         (V3_STORY,)).fetchall()
    ersatz = "Nichts umgehen: dem Architekten melden, mit welchem Stand die Story in den Hauptzweig kam."
    if not staende and traeger == {V3_STORY} and db.execute("SELECT 1 FROM eintraege WHERE id = ? AND status = 'abgenommen'", (V3_STORY,)).fetchone():
        raise kern.Verweigert("v3_beteiligte_unklar", story=V3_STORY, ersatz=ersatz)
    felder = {"backlog.abnehmen": ("id", "hauptzweig"), "integration.vorspulen": ("story", "produkte")}
    schritte = [(e["daten"].get(felder[e["art"]][0]), s) for e in kern.nachweise_lesen() if e.get("ergebnis") == "DECIDED" and e["art"] in felder
                for s in e["daten"].get(felder[e["art"]][1]) or [] if isinstance(s, dict)] if staende else []
    for stand in staende:
        gefunden = {story for story, s in schritte if story and s.get("produkt") == stand["produkt"] and s.get("alt") and s.get("neu") and s["alt"] != s["neu"]
                    and backlog._buendel_vorfahr(stand["produkt"], stand["commit_hash"], s["neu"])
                    and not backlog._buendel_vorfahr(stand["produkt"], stand["commit_hash"], s["alt"])}
        if not gefunden:
            raise kern.Verweigert("v3_beteiligte_unklar", story=V3_STORY, produkt=stand["produkt"], ersatz=ersatz)
        traeger |= gefunden
    return traeger


def _v3_beteiligte(db):
    beteiligt = set()
    for story in _v3_traeger(db):
        beteiligt |= {z[0] for z in db.execute(
            "SELECT agent FROM berichte WHERE eintrag = ?1 UNION SELECT agent FROM pruefungen WHERE eintrag = ?1 UNION SELECT agent FROM befunde WHERE eintrag = ?1 "
            "UNION SELECT agent FROM fachreviews WHERE story = ?1 UNION SELECT pruefzelle FROM kriterium_antraege WHERE eintrag = ?1 "
            "UNION SELECT von FROM rueckgaben WHERE eintrag = ?1", (story,))}
    return beteiligt


def _loesung_pfad(kennung):
    """Die eingebauten Fehler einer Probe, nur hier im Klartext: für jeden Agenten verdeckt (`guard.PROBELAUF`, Sandbox `denyRead` auf `laufzeit/pruefung`).
    Datenbank und Kette tragen nur die Prüfsumme mit Salz; ohne Salz wären fünf kurze Kennungen aus dem Plan zu erraten."""
    return kern.laufzeit() / "pruefung" / "probelauf" / f"{kennung}.json"


def _loesung_sha(salz, fehler):
    return planpruefer._sha([salz, sorted(fehler)])


def _loesung_lesen(probe):
    try:
        daten = json.loads(_loesung_pfad(probe["id"]).read_text(encoding="utf-8"))
        fehler = daten["fehler"]
        if _loesung_sha(daten["salz"], fehler) == probe["loesung_sha256"]:
            return fehler
    except (OSError, ValueError, KeyError, TypeError):
        pass
    raise kern.Verweigert("probelauf_loesung_fehlt", probe=probe["id"], ersatz="Die Prüfzelle stellt neues Material (`probelauf_material`).")


def probelauf_material_buchen(db, planinhalt_fehler, fehler, planinhalt_sauber, wer):
    """Die Prüfzelle wählt die eingebauten Fehler. `wer` ist die Identität aus `kern.ich`. Weigert planpruefer_werkzeug_aus, nur_pruefzelle,
    waehler_an_v3_beteiligt, v3_beteiligte_unklar, waehler_als_planpruefer_vorgesehen, probelauf_material_ungueltig."""
    werkzeug_frei(db)
    if not kern.ist_pruefzelle(wer):
        raise kern.Verweigert("nur_pruefzelle")
    if wer["id"] in _v3_beteiligte(db):
        raise kern.Verweigert("waehler_an_v3_beteiligt", story=V3_STORY)
    if db.execute("SELECT 1 FROM planpruefer_identitaeten WHERE agent = ?", (wer["id"],)).fetchone():
        raise kern.Verweigert("waehler_als_planpruefer_vorgesehen")
    for feld, inhalt in (("planinhalt_fehler", planinhalt_fehler), ("planinhalt_sauber", planinhalt_sauber)):
        if not isinstance(inhalt, dict) or not inhalt:
            raise kern.Verweigert("probelauf_material_ungueltig", feld=feld)
    text = json.dumps(planinhalt_fehler, ensure_ascii=False)
    if (not isinstance(fehler, list) or not all(isinstance(f, str) and f.strip() and f in text for f in fehler)
            or not len(set(fehler)) == len(fehler) == planpruefer.PROBE_FEHLER):
        raise kern.Verweigert("probelauf_material_ungueltig", feld="fehler", anzahl=planpruefer.PROBE_FEHLER,
                              ersatz="Fünf verschiedene Kennungen, jede steht im Fehlerplan.")
    if planinhalt_fehler == planinhalt_sauber:
        raise kern.Verweigert("probelauf_material_ungueltig", feld="planinhalt_sauber")
    kennung = kern.neue_id(db, "PPR")
    nummern = [kern.neue_id(db, PROBE_PAKET), kern.neue_id(db, PROBE_PAKET)]
    if secrets.randbelow(2):  # die Kennung verrät nicht, welches Paket das saubere ist
        nummern.reverse()
    ts, salz = kern.jetzt_iso(), secrets.token_hex(32)
    loesung = _loesung_sha(salz, fehler)
    kern.json_schreiben(_loesung_pfad(kennung), {"salz": salz, "fehler": fehler})  # vor der Zeile: Eine Datei ohne Probe wirkt nicht
    db.execute("INSERT INTO planproben (id, paket_fehler, paket_sauber, loesung_sha256, waehler, ts) VALUES (?, ?, ?, ?, ?, ?)",
               (kennung, *nummern, loesung, wer["id"], ts))
    for paket, inhalt in zip(nummern, (planinhalt_fehler, planinhalt_sauber)):
        db.execute("INSERT INTO planprobe_pakete (id, probe, planinhalt) VALUES (?, ?, ?)", (paket, kennung, json.dumps(inhalt, ensure_ascii=False, sort_keys=True)))
    kern.nachweis("planung.probelauf_material", {"probe": kennung, "pakete": sorted(nummern), "waehler": wer["id"], "bestaetigt": True,
                                                 "loesung_sha256": loesung,
                                                 "material_sha256": planpruefer._sha([planinhalt_fehler, planinhalt_sauber])}, db=db)
    return {"probe": kennung, "pakete": sorted(nummern)}


def _probe_vorab(db, kennung, wer):
    """Die gemeinsamen Prüfungen von Lesen und Bericht an einem Probepaket. Liefert (Probe, Paket)."""
    werkzeug_frei(db)
    zeile = db.execute("SELECT * FROM planprobe_pakete WHERE id = ?", (kennung,)).fetchone()
    if zeile is None:
        raise kern.Verweigert("probelauf_unbekannt", paket=kennung)
    probe = db.execute("SELECT * FROM planproben WHERE id = ?", (zeile["probe"],)).fetchone()
    benennbar_pruefen(wer)
    identitaet_pruefen(db, wer)
    if wer == probe["waehler"]:
        raise kern.Verweigert("pruefer_nicht_unabhaengig", wer=wer)
    if db.execute("SELECT 1 FROM planprobe_buchungen WHERE probe = ?", (probe["id"],)).fetchone():
        raise kern.Verweigert("probelauf_schon_gebucht", probe=probe["id"])
    # Ein Lauf sieht nur eines der beiden Pakete: Nebeneinander gelesen verrät der Unterschied die eingebauten Fehler
    anderes = probe["paket_sauber"] if kennung == probe["paket_fehler"] else probe["paket_fehler"]
    if db.execute("SELECT 1 FROM planpruefung_gelesen WHERE agent = ? AND lauf = ? AND lauf != '' AND planung = ?", (wer, _lesender_lauf(), anderes)).fetchone():
        raise kern.Verweigert("probelauf_ein_paket_je_lauf", paket=kennung, gelesen=anderes, ersatz="Jedes Paket in einem eigenen Lauf lesen und berichten.")
    inhalt = json.loads(zeile["planinhalt"])
    return probe, {"planung": kennung, "plan_hash": planpruefer._sha(inhalt), "planinhalt": inhalt}


def _probe_lesen(db, kennung, wer):
    paket = _probe_vorab(db, kennung, wer)[1]
    return {"planung": kennung, "plan_hash": paket["plan_hash"], "eingabe_sha256": planpruefer.eingabe_sha256(paket), **_leseinhalt(paket),
            "geprueft": False}


def _probe_bericht(db, kennung, eingabe_sha256, ergebnis, wer):
    """Ein Rohbericht zu einem Probepaket. Ungültig wird verweigert wie an einer Planung; je Paket so viele, wie der Probelauf zählt, jeder aus eigenem Lauf."""
    probe, paket = _probe_vorab(db, kennung, wer)
    eingabe = planpruefer.eingabe_sha256(paket)
    if eingabe_sha256 != eingabe:
        raise kern.Verweigert("pruefung_eingabe_abweichend")
    urteil = planpruefer.bericht_pruefen(ergebnis, paket, h5=planlinter.schalter() == "an")
    lauf = kern.kontext()["lauf"]
    modell = ((kern.lauf_daten(lauf) or {}) if lauf else {}).get("modell")
    if not modell:
        raise kern.Verweigert("probelauf_modell_unbekannt", ersatz="Probeberichte nur aus einem Lauf, dessen Modell der Launcher festgehalten hat.")
    if modell != _agent_modell(wer):
        raise kern.Verweigert("probelauf_modell_abweichend", modell=modell, rolle=_agent_modell(wer))
    andere = db.execute("SELECT 1 FROM planprobe_berichte b JOIN planprobe_pakete p ON p.id = b.paket WHERE p.probe = ? AND b.agent != ?",
                        (probe["id"], wer)).fetchone()
    if andere:
        raise kern.Verweigert("probelauf_anderer_agent", probe=probe["id"])
    laeufe = [z["lauf"] for z in db.execute("SELECT lauf FROM planprobe_berichte WHERE paket = ?", (kennung,))]
    hoechstens = planpruefer.PROBE_LAEUFE_FEHLER if kennung == probe["paket_fehler"] else 1
    if lauf in laeufe or len(laeufe) >= hoechstens:
        raise kern.Verweigert("probelauf_bericht_bereits_da", paket=kennung)
    if kern.im_mcp_aufruf():
        _alles_gelesen(db, wer, kennung, eingabe, paket)
    bericht = json.dumps(ergebnis, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    nummer = kern.neue_id(db, "PPB")
    db.execute("INSERT INTO planprobe_berichte (id, paket, agent, lauf, bericht, fingerabdruck, ts) VALUES (?, ?, ?, ?, ?, ?, ?)",
               (nummer, kennung, wer, lauf, bericht, json.dumps(_fingerabdruck(modell)), kern.jetzt_iso()))
    kern.nachweis("planung.probelauf_bericht", {"id": nummer, "probe": probe["id"], "paket": kennung, "wer": wer,
                                                "bericht_sha256": hashlib.sha256(bericht.encode("utf-8")).hexdigest()}, db=db)
    return {"id": nummer, "urteil": urteil}


def probelauf_buchen_db(db, probe_id, berichte, wer):
    """Der Architekt reicht die drei Rohberichte ein, die Plattform rechnet. Weigert planpruefer_werkzeug_aus, nur_architekt, probelauf_unbekannt,
    probelauf_schon_gebucht, probelauf_berichte_unvollstaendig, probelauf_gepruefter_bucht_nie, waehler_als_planpruefer_vorgesehen,
    waehler_an_v3_beteiligt, v3_beteiligte_unklar,
    nur_planpruefer, probelauf_veraltet, probelauf_loesung_fehlt."""
    werkzeug_frei(db)
    if not kern.ist_architekt(wer["id"]):
        raise kern.Verweigert("nur_architekt")
    probe = db.execute("SELECT * FROM planproben WHERE id = ?", (probe_id,)).fetchone()
    if probe is None:
        raise kern.Verweigert("probelauf_unbekannt", probe=probe_id)
    if db.execute("SELECT 1 FROM planprobe_buchungen WHERE probe = ?", (probe_id,)).fetchone():
        raise kern.Verweigert("probelauf_schon_gebucht", probe=probe_id)
    zeilen = db.execute("SELECT b.* FROM planprobe_berichte b JOIN planprobe_pakete p ON p.id = b.paket WHERE p.probe = ? ORDER BY b.rowid",
                        (probe_id,)).fetchall()
    fehlerplan = [z for z in zeilen if z["paket"] == probe["paket_fehler"]]
    sauber = [z for z in zeilen if z["paket"] == probe["paket_sauber"]]
    if (len(fehlerplan) != planpruefer.PROBE_LAEUFE_FEHLER or len(sauber) != 1 or not isinstance(berichte, list)
            or sorted(map(str, berichte)) != sorted(z["id"] for z in zeilen)):
        raise kern.Verweigert("probelauf_berichte_unvollstaendig", fehlerplan=len(fehlerplan), sauber=len(sauber))
    agent = zeilen[0]["agent"]
    if agent in (wer["id"], probe["waehler"]):
        raise kern.Verweigert("probelauf_gepruefter_bucht_nie", wer=agent)
    if db.execute("SELECT 1 FROM planpruefer_identitaeten WHERE agent = ?", (probe["waehler"],)).fetchone():  # nach dem Stellen des Materials benannt
        raise kern.Verweigert("waehler_als_planpruefer_vorgesehen", wer=probe["waehler"])
    if probe["waehler"] in _v3_beteiligte(db):  # ebenso nach dem Stellen des Materials
        raise kern.Verweigert("waehler_an_v3_beteiligt", story=V3_STORY, wer=probe["waehler"])
    identitaet_pruefen(db, agent)
    abdruck = json.loads(zeilen[0]["fingerabdruck"])
    geaendert = sorted({k for z in zeilen for k in _geaendert(json.loads(z["fingerabdruck"]), agent)})
    if geaendert:
        raise kern.Verweigert("probelauf_veraltet", probe=probe_id, geaendert=geaendert)
    auswertung = planpruefer.probe_auswerten(_loesung_lesen(probe), [json.loads(z["bericht"]) for z in fehlerplan], json.loads(sauber[0]["bericht"]))
    ergebnis = BESTANDEN if auswertung["bestanden"] else NICHT_BESTANDEN
    schalter_vorher = db.execute("SELECT COALESCE(MAX(rowid), 0) FROM planpruefer_schalter").fetchone()[0]  # was davor stand, schaltet nicht mehr ein
    db.execute("INSERT INTO planprobe_buchungen (probe, einreicher, agent, ergebnis, fingerabdruck, auswertung, schalter_vorher, ts) "
               "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
               (probe_id, wer["id"], agent, ergebnis, json.dumps(abdruck), json.dumps(auswertung), schalter_vorher, kern.jetzt_iso()))
    kern.nachweis("planpruefer.probelauf_gebucht", {"probe": probe_id, "waehler": probe["waehler"], "einreicher": wer["id"], "agent": agent,
                                                   "berichte": sorted(z["id"] for z in zeilen), "ergebnis": ergebnis, "fingerabdruck": abdruck,
                                                   **{k: auswertung[k] for k in ("gefunden", "falsche_sperren")}}, db=db)
    return {"probe": probe_id, "ergebnis": ergebnis, **{k: auswertung[k] for k in ("gefunden", "falsche_sperren")}}


@kern.antwortet
def probelauf_widerrufen_mensch(mensch, probe, grund):
    """`./firma planpruefer probelauf-widerrufen <PPR-n> --grund … --mensch gruender`: nur der Gründer im eigenen Terminal. Ist es die jüngste Buchung, ist der
    Planprüfer damit aus (`probelauf_fehlt`). Der Grund steht wie beim Schalter in der Tabelle, in der Kette nur seine Prüfsumme."""
    import planung
    handlung_weg.nur_gruender_terminal(mensch, "planpruefer.probelauf-widerrufen")
    akteur = kern.mensch_pruefen(mensch)
    kern.pflicht(grund=grund)
    if len(grund) > planung.GO_TEXT_MAX:
        raise kern.Verweigert("text_zu_lang:grund", hoechstens=planung.GO_TEXT_MAX)
    with kern.transaktion() as db:
        zahl = db.execute("UPDATE planprobe_buchungen SET widerrufen = ?, widerruf_grund = ? WHERE probe = ? AND widerrufen = ''",
                          (kern.jetzt_iso(), grund, probe)).rowcount
        if not zahl:
            raise kern.Verweigert("probelauf_unbekannt", probe=probe)
        kern.nachweis("planpruefer.probelauf_widerrufen", {"probe": probe, "grund_sha256": hashlib.sha256(grund.encode("utf-8")).hexdigest()},
                      akteur=akteur, db=db)
    return {"probe": probe, "widerrufen": True}


# --- S-1673: das Paket seitenweise und der Lesestand je Lauf -----------------

def _leseinhalt(paket):
    """Was `planpruefung_lesen` und `planpruefung_kriterium_lesen` teilen. Lesen und Abgeben bilden daraus dieselben Seiten."""
    liste = planpruefer.checkliste()
    return {"auftrag": liste["auftrag"], "regeln": liste["regeln"], "paket": paket}


def _inhalt_sha256(eingabe, inhalt):
    """Bindet den Lesestand an genau diese Seiten: Ändern sich Paket, Auftrag oder Checkliste, ist neu zu lesen."""
    return hashlib.sha256(json.dumps([eingabe, inhalt], ensure_ascii=True, default=str).encode("utf-8")).hexdigest()


def _lesender_lauf():
    """Der Lauf oder die Sitzung des Aufrufs, vom Launcher gesetzt, kein Argument des Werkzeugs. Leer: Es zählt kein Lesen (fail-closed)."""
    k = kern.kontext()
    if k["lauf"]:
        return f"lauf:{k['lauf']}"
    return f"sitzung:{k['sitzung']}" if k["sitzung"] else ""


def auftrag_seite(antwort, seite):
    """Die Seite `seite` der Antwort aus `auftrag_lesen` oder `kriterium_auftrag_lesen` (S-1674); eingabe_sha256 steht auf jeder. Liefert (antwort,
    seitennummer, inhalt_sha256)."""
    import planung
    kopf = {k: antwort[k] for k in ("antrag", "planung", "plan_hash", "plan_hash_vorher", "eingabe_sha256", "geprueft") if k in antwort}
    inhalt = {k: v for k, v in antwort.items() if k not in kopf}
    teil, nr = planung.antwortseite(kopf, inhalt, seite)
    return teil, nr, _inhalt_sha256(kopf["eingabe_sha256"], inhalt)


def gelesen_merken(db, wer, planung_id, inhalt_sha256, nr):
    lauf = _lesender_lauf()
    if lauf:
        db.execute("INSERT OR IGNORE INTO planpruefung_gelesen (agent, lauf, planung, inhalt_sha256, seite, ts) VALUES (?, ?, ?, ?, ?, ?)",
                   (wer, lauf, planung_id, inhalt_sha256, nr, kern.jetzt_iso()))


def _alles_gelesen(db, wer, planung_id, eingabe, paket):
    """Weigert seiten_ungelesen, solange derselbe Lauf nicht jede Seite zu diesem Paket gelesen hat."""
    import planung
    inhalt = _leseinhalt(paket)
    seiten = planung.seiten_von(inhalt)
    gelesen = {z["seite"] for z in db.execute("SELECT seite FROM planpruefung_gelesen WHERE agent = ? AND lauf = ? AND planung = ? AND inhalt_sha256 = ?",
                                              (wer, _lesender_lauf(), planung_id, _inhalt_sha256(eingabe, inhalt)))}
    fehlend = [n for n in range(1, (len(seiten) if seiten else 1) + 1) if n not in gelesen]
    if fehlend:
        raise kern.Verweigert("seiten_ungelesen", fehlende_seiten=fehlend)


def _auftrag_text(kennung, plan_hash):
    return (f"Planung {kennung}: Der Planantrag wartet auf deinen Bericht als Planprüfer (Prüfauftrag zum Plan-Hash {plan_hash}). Lies Auftrag, Checkliste "
            f"und Eingabepaket mit `planpruefung_lesen` (planung_id {kennung}). Gib deinen Bericht mit `pruefung_abgeben` ab: planung_id, eingabe_sha256 aus "
            "`planpruefung_lesen` und ergebnis {planung, plan_hash, urteil, befunde}, je Befund regel, kennung, text, schwere und zitat aus dem Paket. Gibt das "
            "Paket eine Frage nicht her, trägt der Befund dazu das Feld nicht_pruefbar: true, nicht nur einen Freitext. Einmal je "
            "Plan-Hash und Eingabepaket; du lehnst nichts ab und erteilst nichts.")


def wecken(db, m):
    """G-31, Weckweg: Tupel (art, agent, gegenstand, auftrag, zustand) wie in `planung.faellige_arbeit`, je beantragter Planung mit laufendem Prüfauftrag und ohne
    gültigen Bericht und je erteilter Identität, die für sie unabhängig ist. Leer, solange der Schalter aus ist; dann liefert `faellige_arbeit` dieselbe
    Ausgabe wie ohne dieses Wecken. Jeder Fehler beim Lesen heißt: niemand wird geweckt. Liest nur."""
    if not werkzeug_an(db):
        return []
    arbeit = []
    try:
        agenten = [z["agent"] for z in db.execute("SELECT agent FROM planpruefer_identitaeten WHERE widerrufen = '' ORDER BY agent").fetchall()]
        for zeile in db.execute("SELECT id FROM planungen WHERE status = 'beantragt' ORDER BY erstellt, id").fetchall() if agenten else []:
            kennung = zeile["id"]
            stand = _aktuell(db, kennung) if gilt(db, kennung) else None
            if stand is None or gueltig_geprueft(db, kennung, *stand) or _auftrag(db, kennung, *stand) is None:
                continue
            for agent in agenten:
                try:
                    benennbar_pruefen(agent)
                    unabhaengig_pruefen(db, kennung, agent, m)
                except kern.Verweigert:
                    continue
                arbeit.append((ART, agent, f"{kennung}:{agent}", _auftrag_text(kennung, stand[0]), "|".join(stand)))
    except (sqlite3.Error, KeyError, TypeError):
        return []
    return arbeit


def _werkzeug_schalten(mensch, grund, stand):
    """Eine Entscheidung des Gründers über den Schalter des Werkzeugs. Erst der Weg (`nur_gruender_terminal`: nie Architekt, Dauerauftrag, Vollmacht,
    Stab-Sitzung, Lauf oder Agent), dann der Mensch, dann der Grund. Der Grund steht nur in der Tabelle, die Kette trägt sha256."""
    import planung
    art = "planpruefer.werkzeug_einschalten" if stand == AN else "planpruefer.werkzeug_ausschalten"
    handlung_weg.nur_gruender_terminal(mensch, "planpruefer.werkzeug-einschalten" if stand == AN else "planpruefer.werkzeug-ausschalten")
    akteur = kern.mensch_pruefen(mensch)
    kern.pflicht(grund=grund)
    if len(grund) > planung.GO_TEXT_MAX:
        raise kern.Verweigert("text_zu_lang:grund", hoechstens=planung.GO_TEXT_MAX)
    with kern.transaktion() as db:
        kennung = kern.neue_id(db, "PPW")
        db.execute("INSERT INTO planpruefer_werkzeug_schalter (id, stand, grund, mensch, ts) VALUES (?, ?, ?, ?, ?)", (kennung, stand, grund, mensch, kern.jetzt_iso()))
        kern.nachweis(art, {"id": kennung, "stand": stand, "grund_sha256": hashlib.sha256(grund.encode("utf-8")).hexdigest()}, akteur=akteur, db=db)
    return {"id": kennung, "stand": stand}


@kern.antwortet
def werkzeug_einschalten_mensch(mensch, grund):
    """`./firma planpruefer werkzeug-einschalten --grund …`: nur der Gründer im eigenen Terminal. Danach gilt der Stand sofort."""
    return _werkzeug_schalten(mensch, grund, AN)


@kern.antwortet
def werkzeug_ausschalten_mensch(mensch, grund):
    """`./firma planpruefer werkzeug-ausschalten --grund …`: auf demselben Weg; aus wirkt sofort, auch für einen laufenden Prüfauftrag."""
    return _werkzeug_schalten(mensch, grund, AUS)
