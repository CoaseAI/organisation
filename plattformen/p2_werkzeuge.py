"""S-564 (G-52, Z-40 k1), Rechte-Teil (Entscheidung des Gründers 03.12.: jetzt bauen, ausgeschaltet): Werkzeuge für Rollenbeitrag und Impuls von P2, das
Wecken der Beitragenden und ihre Schalter.

- Zwei MCP-Werkzeuge in einer eigenen Liste `GESCHALTET`, nie in `backlog.WERKZEUGE`, `planung.WERKZEUGE` oder als `p2.WERKZEUGE`:
  `p2_beitrag_abgeben` ruft `p2.beitrag_abgeben`, `p2_impuls_geben` ruft `p2_runden.impuls_geben`. Beide prüfen zuerst die Identität, dann ihren Schalter
  (`p2_beitrag_aus`, `p2_impuls_aus`), dann P2 (`p2_ausgeschaltet`), dann die Zeile der Positivliste unter `backlog` (`werkzeug_nicht_auf_positivliste`),
  danach gelten die Prüfungen des Verbs. Die Rolle kommt aus dem Modell, nie aus der Eingabe (`kein_beitragender`, `nur_eskalationsstelle`).
- Impuls auf der Ebene team (Entscheidung E2 des Gründers 03.12.): Der Aufruf des E-PO ist nur ein Vorschlag (Tabelle `p2_impuls_vorschlaege`, Auftrag an den
  E-AM). Der Impuls gilt erst, wenn der E-AM der Einheit dasselbe Werkzeug zum selben Text aufruft (`impuls_ohne_vorschlag`, `impuls_text_abweichend`); erst
  dann steht er in `p2_runden_impulse`. Die Bestätigung hängt am selben Schalter `impuls`: aus heißt, auch sie wird verweigert.
- Angebot (`angebot`, Aufruf in server.py): nur, wenn zugleich der Schalter an ist, P2 an ist (`p2.eingeschaltet`) und der Name auf der Positivliste unter
  `backlog` steht. Diese Zeile setzt der Gründer beim Erteilen; sie wird nicht ausgeliefert. Fehlt eine Bedingung, gibt es kein Angebot.
- Wecken (`wecken`, Aufruf in `planung.faellige_arbeit`): Arbeit der Art `p2_beitrag` an jeden Beitragenden mit fehlendem Beitrag, nur bei Schalter
  `beitraege` an und P2 an (`p2.eingeschaltet`, wie `_frei`). Ist eines aus, liefert `faellige_arbeit` dieselbe Ausgabe wie ohne dieses Modul. Die
  Weck-Tabelle (`platforms.wecken`) hat seit S-864 eine Zeile `p2_beitrag` (wer: beitragender) und `weckregeln.REGELN` die Regel: Der Takt weckt je
  fehlendem Beitrag genau den Beitragenden. Fehlte die Zeile, nennt der Takt die Arbeit unter `uebersprungen` (`weckregel_ohne_zeile`), und das Einschalten
  von `beitraege` nennt den Grund in der Antwort (`weckregel`, `hinweis`), damit der Schalter nicht mehr verspricht, als er bewirkt.
- Schalter: Tabelle `p2_werkzeug_schalter`, je Art (`ARTEN`) gilt die letzte Zeile; ohne Zeile, mit anderem Stand oder unlesbarer Tabelle aus. Schreiben nur
  `_schalten`, nur der Gründer im eigenen Terminal (`./firma p2 beitraege|impuls einschalten|ausschalten --grund …`, `handlung_weg.nur_gruender_terminal`).
  Anders als `p2.gilt` wirkt aus sofort, auch für eine laufende Planung. Kein Werkzeug, keine Konfiguration, keine Vollmacht und kein Dauerauftrag setzt ihn.

Nicht hier (OFFEN): der Schritt vom E-PO zum Stab nach Runde 4 (E3).
Checked by: tests/test_s564_rechte.py.
"""
import hashlib
import sqlite3

import bus
import detail
import handlung_weg
import kern
import p2
import p2_halt
import p2_runden
import profile
import weckregeln

ARTEN = ("beitraege", "impuls")
RICHTUNGEN = ("einschalten", "ausschalten")
AN, AUS = "an", "aus"
PLATTFORM = "backlog"  # die Plattform, an der der Server die Werkzeuge anbietet
ART = "p2_beitrag"  # Art der Arbeit im Takt
GRUND_AUS = {"beitraege": "p2_beitrag_aus", "impuls": "p2_impuls_aus"}
BESTAETIGT = "team"  # E2: Auf dieser Ebene gilt der Impuls des E-PO erst mit der Bestätigung des E-AM zum selben Text
ERSATZ = ("Das schaltet nur der Gründer im eigenen Terminal ein: ./firma p2 beitraege|impuls einschalten --grund \"…\" --mensch gruender; dazu P2 an und die "
          "Zeile des Werkzeugs in der Positivliste unter backlog.")


def schalter_an(db, art):
    """Ist der Schalter der Art an? Nur, wenn die letzte Zeile der Art genau `an` sagt. Ohne Zeile, bei unbekannter Art, anderem Wert oder unlesbarer Tabelle aus
    (fail-closed für eine Befugnis)."""
    if art not in ARTEN:
        return False
    try:
        zeile = db.execute("SELECT stand FROM p2_werkzeug_schalter WHERE art = ? ORDER BY rowid DESC LIMIT 1", (art,)).fetchone()
        return zeile is not None and zeile["stand"] == AN
    except (sqlite3.Error, IndexError, KeyError, TypeError):
        return False


def _auf_der_liste(name):
    try:
        return name in profile.werkzeug_positivliste().get(PLATTFORM, [])
    except kern.Verweigert:
        return False


def _frei(art, name):
    """Die erste Prüfung jedes Werkzeugs nach der Identität: Schalter, P2, Positivliste. Liest nur."""
    with kern.lesen() as db:
        if not schalter_an(db, art):
            raise kern.Verweigert(GRUND_AUS[art], ersatz=ERSATZ)
        if not p2.eingeschaltet(db):
            raise kern.Verweigert("p2_ausgeschaltet")
    if not _auf_der_liste(name):
        raise kern.Verweigert("werkzeug_nicht_auf_positivliste", werkzeug=name, ersatz=ERSATZ)


@kern.werkzeug("Rollenbeitrag zu einem Feature (E-AM, E-UT) oder einer Story (T-AM, T-UT) der mehrstufigen Planung P2 abgeben, text höchstens 4000 Zeichen. Die "
               "Rolle kommt aus dem Modell; er gilt nur für den heutigen Stand des Eintrags. Verweigert p2_beitrag_aus, solange der Gründer das Werkzeug nicht "
               "eingeschaltet hat.")
@detail.ohne_zitat
def p2_beitrag_abgeben(planung_id: str, eintrag_id: str, text: str):
    kern.ich()
    _frei("beitraege", "p2_beitrag_abgeben")
    return p2.beitrag_abgeben.__wrapped__(planung_id, eintrag_id, text)


@kern.werkzeug("Impuls von außen vor Runde 3, andere Systematik vor Runde 4 einer Schleife von P2: der Stab für eine Einheit (ebene einheit), der E-PO für ein "
               "Team seiner Einheit (ebene team). Auf der Ebene team gilt der Impuls des E-PO erst, wenn der E-AM der Einheit ihn mit demselben Aufruf zum "
               "selben Text bestätigt. Verweigert p2_impuls_aus, solange der Gründer das Werkzeug nicht eingeschaltet hat.")
@detail.ohne_zitat
def p2_impuls_geben(planung_id: str, ebene: str, bezug: str, text: str):
    kern.ich()
    _frei("impuls", "p2_impuls_geben")
    if ebene != BESTAETIGT:
        return p2_runden.impuls_geben.__wrapped__(planung_id, ebene, bezug, text)
    return _impuls_team(planung_id, bezug, text)


def _e_am(bezug, m):
    """Der aktive E-AM der Einheit des Teams, sonst None."""
    import systemblick
    return systemblick.e_am((m["teams"].get(bezug or "") or {}).get("unit"), m)


def _impuls_team(planung_id, bezug, text):
    """S-564 (E2): Auf der Ebene team schlägt der E-PO den Impuls vor; er gilt erst, wenn der E-AM der Einheit ihn zum selben Text bestätigt (zweites Auge).
    Jeder Aufrufer außer dem E-AM gilt als Vorschlagender und wird geprüft wie in `p2_runden.impuls_pruefen` (Fremde: nur_eskalationsstelle). Der E-AM bestätigt
    den jüngsten offenen Vorschlag zur laufenden Runde; ohne ihn `impuls_ohne_vorschlag`, mit anderem Text `impuls_text_abweichend`."""
    m = kern.modell()
    wer = kern.ich(m)["id"]
    kern.pflicht(text=text)
    with kern.transaktion() as db:
        geber, am = p2_runden._geber(BESTAETIGT, bezug, m), _e_am(bezug, m)
        if wer != am or wer == geber:
            stufe, runde = p2_runden.impuls_pruefen(db, planung_id, BESTAETIGT, bezug, wer, m)
            kennung = kern.neue_id(db, "PIV")
            db.execute("INSERT INTO p2_impuls_vorschlaege (id, planung, bezug, stufe, runde, text, von, ts) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                       (kennung, planung_id, bezug, stufe, runde, text, wer, kern.jetzt_iso()))
            if am:
                bus.plattform_senden(db, "planung", am, bus.AUFTRAG, planung_id,
                                     f"Planung {planung_id}: Der E-PO schlägt für {bezug} den Impuls vor Runde {runde} vor ({kennung}). Er gilt erst mit deiner "
                                     "Bestätigung: Prüfe ihn und rufe `p2_impuls_geben` (planung_id, ebene team, bezug, text) mit genau seinem Text auf.")
            kern.nachweis("planung.p2_impuls_vorschlag", {"id": kennung, "planung": planung_id, "bezug": bezug, "stufe": stufe, "runde": runde,
                                                          "bestaetiger": am or "", "text_sha256": hashlib.sha256(text.encode("utf-8")).hexdigest()}, db=db)
            return {"id": kennung, "runde": runde, "gilt": False, "wartet_auf": am}
        stufe, runde = p2_runden.impuls_pruefen(db, planung_id, BESTAETIGT, bezug, geber, m)
        vorschlag = db.execute("SELECT * FROM p2_impuls_vorschlaege WHERE planung = ? AND bezug = ? AND stufe = ? AND runde = ? AND von = ? AND impuls = '' "
                               "ORDER BY rowid DESC LIMIT 1", (planung_id, bezug, stufe, runde, geber)).fetchone()
        if vorschlag is None:
            raise kern.Verweigert("impuls_ohne_vorschlag", bezug=bezug, runde=runde)
        if vorschlag["text"] != text:
            raise kern.Verweigert("impuls_text_abweichend", vorschlag=vorschlag["id"])
        ergebnis = p2_runden.impuls_eintragen(db, planung_id, BESTAETIGT, bezug, text, geber, m, bestaetigt=wer)
        db.execute("UPDATE p2_impuls_vorschlaege SET bestaetigt_von = ?, bestaetigt = ?, impuls = ? WHERE id = ?",
                   (wer, kern.jetzt_iso(), ergebnis["id"], vorschlag["id"]))
    return {**ergebnis, "gilt": True, "vorschlag": vorschlag["id"]}


# Eigene Liste, nicht an einer Plattform: Der Server nimmt sie nur unter den drei Bedingungen dazu (`angebot`).
GESCHALTET = [p2_beitrag_abgeben, p2_impuls_geben]
ART_VON = {"p2_beitrag_abgeben": "beitraege", "p2_impuls_geben": "impuls"}


def angebot():
    """Die Werkzeuge aus GESCHALTET, die der Server der Plattform backlog jetzt anbietet: Schalter an, P2 an, Name auf der Positivliste. Jeder Fehler beim Lesen
    heißt: kein Angebot."""
    try:
        with kern.lesen() as db:
            an = [f for f in GESCHALTET if schalter_an(db, ART_VON[f.werkzeug["name"]])] if p2.eingeschaltet(db) else []
        return profile.werkzeuge_zugelassen(PLATTFORM, an)
    except Exception:  # bewusst breit: fail-closed, der Server startet ohne diese Werkzeuge
        return []


# --- Wecken ------------------------------------------------------------------------

def _fehlende(db, plan, m, vorgemerkt):
    """{Agent: [(Eintrag, Rolle, Stand)]} der Pflichtbeiträge zum heutigen Stand, die ein Agent abgeben kann; ohne angehaltene und vorgemerkte Einträge."""
    import planung
    features = [f for f in planung._features(db, plan["id"]) if f["status"] not in planung.ENDE]
    eintraege = features + [s for s in planung._stories(db, [f["id"] for f in features]) if s["status"] not in planung.ENDE]
    offen = {}
    for eintrag in eintraege:
        if eintrag["id"] in vorgemerkt:
            continue
        try:
            p2_halt.eintrag_pruefen(db, plan, eintrag)  # angehalten: `beitrag_abgeben` verweigerte planung_angehalten
        except kern.Verweigert:
            continue
        stand = p2.eintrag_stand(db, eintrag)
        for rolle, agent in p2.pflichtrollen(db, eintrag, m):
            if agent and not p2._beitrag_da(db, plan["id"], eintrag, rolle, agent):
                offen.setdefault(agent, []).append((eintrag["id"], rolle, stand))
    return offen


def wecken(db, m, vorgemerkt=frozenset()):
    """Tupel (art, agent, gegenstand, auftrag, zustand) wie in `planung.faellige_arbeit`, je Planung und Beitragendem eines. Leer, solange der Schalter
    `beitraege` oder P2 aus ist oder `p2_beitrag_abgeben` nicht auf der Positivliste steht. Liest nur."""
    if not schalter_an(db, "beitraege") or not p2.eingeschaltet(db):  # Nachbesserung, Befund 2: dieselbe Bedingung wie `_frei`, sonst Arbeit ohne Werkzeug
        return []
    if not _auf_der_liste("p2_beitrag_abgeben"):  # BF-471: fail-closed wie `_frei`, sonst startet der Takt Läufe ohne Werkzeug
        return []
    import planung
    arbeit = []
    status = (*planung.OFFEN, *planung.EINGEFROREN)  # Nachbesserung, Befund 3: so viele Platzhalter wie Werte
    for plan in db.execute(f"SELECT * FROM planungen WHERE status IN ({', '.join('?' * len(status))}) ORDER BY erstellt, id", status).fetchall():
        if not p2.gilt(db, plan):
            continue
        for agent, liste in sorted(_fehlende(db, plan, m, vorgemerkt).items()):
            namen = ", ".join(f"{eintrag} ({rolle})" for eintrag, rolle, _ in liste)
            auftrag = (f"Planung {plan['id']}: Dein Rollenbeitrag fehlt zu {namen}. Lies die Einträge mit `planung_lesen` und `lesen` und gib je Eintrag deinen "
                       "Beitrag mit `p2_beitrag_abgeben` (planung_id, eintrag_id, text) ab. Er gilt nur für den heutigen Stand; ändert sich der Eintrag, "
                       "brauchst du ihn neu.")
            zustand = "|".join(f"{eintrag}:{rolle}:{stand}" for eintrag, rolle, stand in liste)
            arbeit.append((ART, agent, f"{plan['id']}:{agent}", auftrag, zustand))
    return arbeit


# --- Schalter des Gründers ---------------------------------------------------------

def _schalten(mensch, art, grund, richtung):
    """Eine Entscheidung des Gründers über einen Schalter. Erst der Weg (`nur_gruender_terminal`: nie Architekt, Dauerauftrag, Vollmacht, Stab-Sitzung, Lauf oder
    Agent), dann der Mensch, dann Art, Richtung und Grund. Der Grund steht nur in der Tabelle, die Kette trägt sha256."""
    import planung
    handlung_weg.nur_gruender_terminal(mensch, f"p2.{art}" if art in ARTEN else "p2")
    akteur = kern.mensch_pruefen(mensch)
    if art not in ARTEN:
        raise kern.Verweigert("art_unbekannt", art=str(art or ""), erwartet=list(ARTEN))
    if richtung not in RICHTUNGEN:
        raise kern.Verweigert("richtung_unbekannt", richtung=str(richtung or ""), erwartet=list(RICHTUNGEN))
    kern.pflicht(grund=grund)
    if len(grund) > planung.GO_TEXT_MAX:
        raise kern.Verweigert("text_zu_lang:grund", hoechstens=planung.GO_TEXT_MAX)
    stand = AN if richtung == "einschalten" else AUS
    kette = (("p2.beitraege_einschalten" if stand == AN else "p2.beitraege_ausschalten") if art == "beitraege"
             else ("p2.impuls_einschalten" if stand == AN else "p2.impuls_ausschalten"))
    with kern.transaktion() as db:
        kennung = kern.neue_id(db, "P2W")
        db.execute("INSERT INTO p2_werkzeug_schalter (id, art, stand, grund, mensch, ts) VALUES (?, ?, ?, ?, ?, ?)",
                   (kennung, art, stand, grund, mensch, kern.jetzt_iso()))
        kern.nachweis(kette, {"id": kennung, "art": art, "stand": stand, "grund_sha256": hashlib.sha256(grund.encode("utf-8")).hexdigest()}, akteur=akteur, db=db)
    ergebnis = {"id": kennung, "art": art, "stand": stand}
    if art == "beitraege" and stand == AN:
        # Nachbesserung, Befund 1: Der Schalter sagt, ob der Takt die Beitragenden wirklich weckt. Ohne gültige Weckregel nennt er den Grund.
        hindernis = weckregeln.hindernis(kern.modell(), ART)
        ergebnis["weckregel"] = hindernis or ""
        if hindernis:
            ergebnis["hinweis"] = (f"Die Arbeit {ART} steht in der Arbeitsliste, aber der Takt startet keinen Lauf ({hindernis}): Die Beitragenden wachen nicht "
                                   "auf. Dafür fehlen die Weckregel im Code (weckregeln.REGELN, Linter LR27/LR30) und die Zeilen in wecken und arbeit "
                                   "(model/platforms.yaml). Bis dahin geben sie ihren Beitrag nur ab, wenn sie aus einem anderen Grund laufen.")
    return ergebnis


@kern.antwortet
def schalten_mensch(mensch, art, richtung, grund):
    """`./firma p2 beitraege|impuls einschalten|ausschalten --grund …`: nur der Gründer im eigenen Terminal. Danach gilt der Stand sofort, für jede Planung."""
    return _schalten(mensch, art, grund, richtung)
