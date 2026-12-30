"""Stab-Verben: Entscheiden im Rahmen. Jedes Verb prüft seine Grenzen selbst, tut genau eine Sache, schreibt einen Eintrag, antwortet DECIDED <id> oder REFUSED.

Zahlen in den Grenzen kommen aus dem Text des gültigen Rahmens. So gilt eine Änderung durch Gruender und das Sparring sofort, ohne Code.
"""
import hashlib
import json
import os
import re
from datetime import timedelta

import bus
import eskalation
import kern


def _rahmen():
    if not kern.rahmen_pfad().exists():
        raise kern.Verweigert("kein_rahmen")
    return json.loads(kern.rahmen_pfad().read_text(encoding="utf-8"))


VERBEN_MIT_ZAHL = ("retry", "defer", "repair.request")
VERBEN_MIT_SPANNE = ("accept.until",)


def verben_pruefen(verben, m=None):
    """Änderung aus einer Freigabe: nur die genannten Verben ändern sich, die übrigen bleiben (`festlegen`). Nur bekannte Verben, Pflichtfelder, kein reservierter Name (LR20), und die Zahlen im Text müssen sich lesen lassen."""
    m = m or kern.modell()
    if not isinstance(verben, list) or not verben:
        raise kern.Verweigert("verben_ungueltig")
    bekannt = {v["id"] for v in _rahmen()["verben"]}
    for eintrag in verben:
        if not isinstance(eintrag, dict) or not all(isinstance(eintrag.get(f), str) and eintrag[f].strip() for f in ("id", "wirkung", "grenze")):
            raise kern.Verweigert("verb_ohne_grenze")
        if kern.ist_reserviert(eintrag["id"], m=m):
            raise kern.Verweigert("verb_reserviert", verb=eintrag["id"])
        if eintrag["id"] not in bekannt:
            raise kern.Verweigert("verb_unbekannt", verb=eintrag["id"], ersatz="Ein neues Verb baut der Architekt.")
        if eintrag["id"] in VERBEN_MIT_ZAHL:
            _hoechstens(eintrag)
        if eintrag["id"] in VERBEN_MIT_SPANNE:
            _tage_spanne(eintrag)


def festlegen(akteur, verben=None):
    """Wirkung der Freigabe: Rahmen wird gültig. Liefert den vorigen Stand für eine Rücknahme."""
    vorher = _rahmen()
    neu = dict(vorher)
    if verben is not None:
        aenderung = {v["id"]: v for v in verben}
        neu["verben"] = [aenderung.get(v["id"], v) for v in vorher["verben"]]
    neu.update(status="festgelegt", festgelegt_von=akteur, festgelegt_am=kern.jetzt_iso())
    kern.json_schreiben(kern.rahmen_pfad(), neu)
    return vorher


def wiederherstellen(vorher):
    kern.json_schreiben(kern.rahmen_pfad(), vorher)


def einschraenkung_status(db, kennung, status, von):
    """Wirkung der Freigabe: Einschränkung aufheben oder wieder aktivieren. Aufheben dürfen nur Menschen."""
    aufgehoben = status == "aufgehoben"
    db.execute(
        "UPDATE einschraenkungen SET status = ?, aufgehoben_von = ?, aufgehoben_ts = ? WHERE id = ?",
        (status, von if aufgehoben else None, kern.jetzt_iso() if aufgehoben else None, kennung),
    )


def eingeschraenkt(agent, run=""):
    """Für Launcher und Takt: Ist das Team des Agenten oder dieser Lauf pausiert?"""
    team = kern.team_von(agent)
    with kern.lesen() as db:
        treffer = db.execute(
            "SELECT 1 FROM einschraenkungen WHERE status = 'aktiv' AND ((art = 'team' AND ziel = ?) OR (art = 'lauf' AND ziel = ?))",
            (team or "", run or ""),
        ).fetchone()
    return treffer is not None


def _hoechstens(definition):
    treffer = re.search(r"höchstens (\d+)", definition["grenze"])
    if not treffer:
        raise kern.Verweigert("grenze_nicht_lesbar", verb=definition["id"])
    return int(treffer.group(1))


def _tage_spanne(definition):
    treffer = re.search(r"(\d+) bis (\d+) Tage", definition["grenze"])
    if not treffer:
        raise kern.Verweigert("grenze_nicht_lesbar", verb=definition["id"])
    return int(treffer.group(1)), int(treffer.group(2))


def _frist_tage(definition):
    """Eintrag 046: Obergrenze für die Frist eines defer, nur wenn der Rahmentext sie nennt („Frist höchstens N Tage“). Sonst None, dann gibt es keine."""
    treffer = re.search(r"Frist höchstens (\d+) Tage", definition["grenze"])
    return int(treffer.group(1)) if treffer else None


def bedingung_lesen(bedingung):
    """Eintrag 046: Form der Weckbedingung eines defer, für Verb und Takt.
    ("zeitpunkt", datetime) für ISO-Datum oder -Zeitpunkt, ("freigabe", "A-n") für `freigabe:<A-n>`, sonst ("text", Text)."""
    text = (bedingung or "").strip()
    if text.startswith("freigabe:"):
        return "freigabe", text[len("freigabe:"):].strip()
    try:
        return "zeitpunkt", kern.zeit_lesen(text)
    except kern.Verweigert:
        return "text", text


def zurueckgestellt(db):
    """Gegenstände mit offenem `defer`, für Takt und Is-alive dieselbe Antwort (S-1318, OPL-331). Gilt, solange das Verb offen ist: Auch ein erreichter
    Zeitpunkt zählt, bis `takt._verben_abschliessen` das Verb geschlossen hat (Eintrag 046); ein geschlossenes oder zurückgenommenes zählt nicht."""
    return {z["gegenstand"] for z in db.execute("SELECT gegenstand FROM verben WHERE verb = 'defer' AND status = 'offen'")}


def _anzahl(db, verb, spalte, wert):
    return db.execute(f"SELECT COUNT(*) FROM verben WHERE verb = ? AND {spalte} = ?", (verb, wert)).fetchone()[0]


def _naechste_sache(db, kennung):
    """S-1697: ein Schritt von einer Kennung zu dem, wovon sie handelt, leer: sie führt nicht weiter. Ein Lauf führt zu seiner Story, ohne Story zu seinem
    Agenten. Ein Verb führt zu seinem Gegenstand, auch wenn der ein Team oder ein Lauf ist (`bus.gegenstand` legt solche Verben in seinen Topf). Alles übrige wie
    am Bus (`bus.GEGENSTAND_SQL`)."""
    lauf = db.execute("SELECT story, agent FROM laeufe WHERE run = ?", (kennung,)).fetchone()
    if lauf:
        return lauf["story"] or lauf["agent"]
    if not bus.VORGANG_KENNUNG.fullmatch(kennung):
        return ""
    art = kennung.split("-")[0]
    sql = bus.GEGENSTAND_SQL.get(art)
    zeile = db.execute(sql, (kennung,)).fetchone() if sql else None
    if zeile is None:
        return ""
    return (zeile[0] or "").strip() if art == "V" else bus._sache(db, art, zeile)


def _kette(db, gegenstand, agent, m):
    """S-1697 (e046-16): die Story oder der Auftrag hinter einem Gegenstand, abgeleitet aus den Daten, nie aus der Angabe `kette` des Aufrufers. Kennungen werden
    bis zu ihrer Sache verfolgt (`_naechste_sache`), so zählen Verb, Adhoc, Nachricht und Lauf zu ihrer Story. Ein Backlog-Eintrag steht für sich (nicht sein
    Feature oder Ziel), ebenso Planung, Einheit, Team und Agent. Alles andere (Freitext, erfundene oder lose Kennung) kann beliebig oft neu benannt werden und
    zählt je Urheber in einem Topf."""
    sache, gesehen = (gegenstand or "").strip(), set()
    while sache not in gesehen:
        gesehen.add(sache)
        sache = _naechste_sache(db, sache) or sache
    if sache in m["units"] or sache in m["teams"] or sache in m["agents"]:
        return sache
    if db.execute("SELECT 1 FROM eintraege WHERE id = ? UNION ALL SELECT 1 FROM planungen WHERE id = ?", (sache, sache)).fetchone():
        return sache
    return f"{bus.OHNE_SACHE}{agent}"


def _sicherheitsbezug(db, gegenstand, sicherheit):
    if sicherheit:
        return True
    return db.execute(
        "SELECT 1 FROM befunde WHERE (eintrag = ? OR id = ?) AND art = 'einwand' AND sicherheit = 1", (gegenstand, gegenstand)
    ).fetchone() is not None


def _einheit_von(db, gegenstand, einheit, m):
    """Einheit des Gegenstands: Backlog-Eintrag, Team, Einheit, Befund, früheres Verb, sonst das Argument."""
    zeile = db.execute("SELECT einheit FROM eintraege WHERE id = ?", (gegenstand,)).fetchone()
    if zeile:
        return zeile["einheit"] or ""
    if gegenstand in m["teams"]:
        return m["teams"][gegenstand].get("unit", "")
    if gegenstand in m["units"]:
        return gegenstand
    zeile = db.execute("SELECT e.einheit FROM befunde b JOIN eintraege e ON e.id = b.eintrag WHERE b.id = ?", (gegenstand,)).fetchone()
    if zeile:
        return zeile["einheit"] or ""
    zeile = db.execute("SELECT einheit FROM verben WHERE id = ?", (gegenstand,)).fetchone()
    if zeile:
        return zeile["einheit"]
    return einheit


# Jede Prüfung bekommt (db, definition, a) und liefert die Daten des Verbs. `a` hält die Argumente des Aufrufs.

def _retry(db, definition, a):
    kern.pflicht(kette=a["kette"])
    letzter = db.execute("SELECT agent FROM laeufe WHERE run = ? OR story = ? ORDER BY ende DESC, run DESC LIMIT 1", (a["gegenstand"], a["gegenstand"])).fetchone()
    if letzter is not None and kern.ist_architekt(letzter["agent"]):  # Eintrag 052: Den Architekten startet der Stab nur mit Gruenders Auftrag
        raise kern.Verweigert("retry_nicht_fuer_architekt", ersatz="./firma lauf architekt --weg stab --referenz A-n")
    if _sicherheitsbezug(db, a["gegenstand"], a["sicherheit"]):
        raise kern.Verweigert("nach_einwand_wegen_sicherheit")
    grenze = _hoechstens(definition)
    if _anzahl(db, "retry", "kette", a["kette"]) >= grenze:
        raise kern.Verweigert("grenze_retry", hoechstens=grenze)
    return {}


def _reroute(db, definition, a):
    m = a["m"]
    an = a["an"]
    if an not in m["teams"] and an not in m["units"]:
        raise kern.Verweigert("nie_nach_aussen", an=an)
    eigene = a["eigene_einheit"]
    if eigene and (m["teams"].get(an, {}).get("unit") != eigene and an != eigene):
        raise kern.Verweigert("ausserhalb_einheit", an=an)
    ziel = db.execute("SELECT status FROM eintraege WHERE id = ? AND ebene = 'ziel'", (a["ziel_id"],)).fetchone()
    if ziel is None or ziel["status"] not in ("bereit", "abgenommen"):
        raise kern.Verweigert("ausserhalb_der_unternehmensziele")
    return {"an": an, "ziel_id": a["ziel_id"]}


def _reprioritize(db, definition, a):
    if a["richtung"] not in ("vor", "hinten"):
        raise kern.Verweigert("richtung_ungueltig", erlaubt=["vor", "hinten"])
    if a["auftragsart"] not in ("sicherheit", "fix", "normal"):
        raise kern.Verweigert("auftragsart_ungueltig", erlaubt=["sicherheit", "fix", "normal"])
    zeile = db.execute("SELECT * FROM nachrichten WHERE id = ?", (a["gegenstand"],)).fetchone()
    if zeile is None:
        raise kern.Verweigert("nachricht_unbekannt")
    geschuetzt = a["auftragsart"] in ("sicherheit", "fix") or zeile["code"].startswith("incident.")
    if a["richtung"] == "hinten" and geschuetzt:
        raise kern.Verweigert("sicherheit_und_fix_nie_nach_hinten")
    prio = zeile["prio"] + (1 if a["richtung"] == "vor" else -1)
    db.execute("UPDATE nachrichten SET prio = ? WHERE id = ?", (prio, a["gegenstand"]))
    return {"prio": prio}


def _defer(db, definition, a):
    """Eintrag 046: Das Warten endet am Fakt. Die Bedingung ist ein Zeitpunkt, eine offene Freigabe (`freigabe:<A-n>`) oder Text, dann nur mit Frist.
    Die Grenze je Story oder Auftrag (im Rahmentext „Kette“) kommt vor der Form. Die Obergrenze der Frist steht im Rahmentext; ein reiner Zeitpunkt hat keine.
    S-1697: Gezählt wird jedes frühere defer, dessen Gegenstand zur selben Story oder zum selben Auftrag führt (`_kette`), auch mit freiem Kettennamen. Die Angabe
    `kette` bleibt Pflicht und wird gespeichert, für die Grenze zählt sie nicht."""
    kern.pflicht(kette=a["kette"], bedingung=a["bedingung"])
    grenze = _hoechstens(definition)
    kette = _kette(db, a["gegenstand"], a["wer"], a["m"])
    frueher = db.execute("SELECT gegenstand, agent FROM verben WHERE verb = 'defer'").fetchall()
    if sum(_kette(db, z["gegenstand"], z["agent"], a["m"]) == kette for z in frueher) >= grenze:
        raise kern.Verweigert("grenze_defer", hoechstens=grenze, kette=kette)
    jetzt = kern.jetzt()
    frist = kern.zeit_lesen(a["frist"], "frist_ungueltig") if a["frist"] else None
    if frist is not None and frist <= jetzt:
        raise kern.Verweigert("frist_vergangen", frist=a["frist"])
    form, wert = bedingung_lesen(a["bedingung"])
    daten = {"bedingung": a["bedingung"]}
    if form == "freigabe":  # Eine Frist ist hier freiwillig: Die Freigabe läuft nicht ab, aber entschieden wird sie (freigabe.py:3).
        zeile = db.execute("SELECT status FROM freigaben WHERE id = ?", (wert,)).fetchone()
        if zeile is None:
            raise kern.Verweigert("freigabe_unbekannt", freigabe=wert)
        if zeile["status"] != "offen":
            raise kern.Verweigert("freigabe_entschieden", freigabe=wert, status=zeile["status"])
        daten["freigabe"] = wert
    elif form == "text" and frist is None:
        raise kern.Verweigert("text_braucht_frist", erlaubt=["Zeitpunkt (ISO)", "freigabe:<A-n>", "Text mit frist"])
    tage = _frist_tage(definition)
    if frist is not None and tage is not None and frist > jetzt + timedelta(days=tage):
        raise kern.Verweigert("frist_zu_weit", hoechstens_tage=tage)
    if frist is not None:
        daten["frist"] = a["frist"]
    return daten


def _nie_sicherheit_nie_l1_l2(db, a):
    if _sicherheitsbezug(db, a["gegenstand"], a["sicherheit"]):
        raise kern.Verweigert("nie_sicherheit")
    if a["stufe"] in ("L0", "L1", "L2"):
        raise kern.Verweigert("nie_l1_oder_l2")


def _accept_until(db, definition, a):
    _nie_sicherheit_nie_l1_l2(db, a)
    if a["risiko"] == "R3":
        raise kern.Verweigert("nie_r3")
    von, bis = _tage_spanne(definition)
    if not von <= a["tage"] <= bis:
        raise kern.Verweigert("tage_ausserhalb", von=von, bis=bis)
    return {"bis": kern.in_minuten(a["tage"] * 1440), "tage": a["tage"]}


_SICHERHEIT_BELEG = re.compile(r"^\s*(ML-\d+)\s+(\S+:\d+)\s*$")


def darf_sicherheitsbefund_schliessen(wer):
    """S-912 (S-892/BF-465): Rolle mit Prüfmandat security (Fähigkeit security_review) oder der Architekt. Der Stab schließt nie (nie_sicherheit)."""
    return kern.ist_architekt(wer["id"]) or "security_review" in (wer.get("faehigkeiten") or [])


def _sicherheitsbefund_schliessen(db, a, befund):
    """S-912 k1: Ein Befund mit sicherheit=1 schließt nur mit Nachweis. `nachweis_lauf` trägt `ML-n Datei:Zeile`: ein grüner Messlauf der Story des Befunds,
    angefordert nach dem Befund, mit Commit, dazu die Fundstelle. Geschlossen wird nicht durch den Bauer der Story (Vier Augen). Fail-closed: jedes Fehlen,
    jeder unlesbare Beleg ergibt eine Weigerung."""
    if a["wer"] not in a["m"]["agents"] or not darf_sicherheitsbefund_schliessen({**a["m"]["agents"][a["wer"]], "id": a["wer"]}):
        raise kern.Verweigert("nie_sicherheit")
    return _sicherheitsbefund_beleg_pruefen(db, a["wer"], a["nachweis_lauf"], a["gegenstand"], befund)


_COMMIT_HASH = re.compile(r"[0-9a-f]{7,64}")


def _commit_zeit(produkt, commit):
    """FR-373 B1: Commit-Zeit (ISO, Committer) des Commits im Repo `produkte/<produkt>`; liest nur. Fail-closed: jeder Fehler wirft (Aufrufer weigert)."""
    import prueflauf
    if not _COMMIT_HASH.fullmatch(commit or "") or not prueflauf.NAME.fullmatch(produkt or ""):
        raise ValueError("commit_ungueltig")
    antwort = prueflauf._git(kern.home() / "produkte" / produkt, "show", "-s", "--format=%cI", commit + "^{commit}", zeit=20)
    if antwort.returncode != 0 or not antwort.stdout.strip():
        raise ValueError("commit_unlesbar")
    return antwort.stdout.strip()


def _sicherheitsbefund_beleg_pruefen(db, wer, nachweis_lauf, gegenstand, befund):
    """Belegprüfung und Schreiben für beide Wege (Agent über `resolve.evidence`, Gruender über `befund_schliessen_mensch`). `wer` ist der Agent oder
    `mensch:gruender`; ein Mensch ist nie Bauer. Der Beleg ist für Gruender derselbe: grüner Messlauf der Story, nach dem Befund, mit Fundstelle."""
    treffer = _SICHERHEIT_BELEG.match(nachweis_lauf or "")
    if treffer is None:
        raise kern.Verweigert("befund_beleg_fehlt", erwartet="ML-n Datei:Zeile")
    messlauf, fundstelle = treffer.groups()
    eintrag = db.execute("SELECT bauend FROM eintraege WHERE id = ?", (befund["eintrag"],)).fetchone()
    bauer = {z["agent"] for z in db.execute("SELECT agent FROM berichte WHERE eintrag = ?", (befund["eintrag"],))}
    if eintrag is not None and eintrag["bauend"]:
        bauer.add(eintrag["bauend"])
    # S-1331: `fortsetzen --an` trägt `bauend` um. Wer die Story je gezogen hat, bleibt Bauer, auch ohne Bericht.
    bauer |= {z["agent"] for z in db.execute("SELECT DISTINCT agent FROM ziehungen WHERE story = ?", (befund["eintrag"],))}
    if wer in bauer:
        raise kern.Verweigert("befund_eigene_story", eintrag=befund["eintrag"])
    lauf = db.execute("SELECT story, produkt, zustand, commit_hash, angefordert, vergleich FROM messlaeufe WHERE id = ?", (messlauf,)).fetchone()
    if lauf is None:
        raise kern.Verweigert("befund_beleg_unbekannt", messlauf=messlauf)
    if lauf["story"] != befund["eintrag"]:
        raise kern.Verweigert("befund_beleg_fremd", messlauf=messlauf)
    if (lauf["vergleich"] or "") != "":  # FR-373 B2: ein Vergleichslauf zählt nie als Beleg
        raise kern.Verweigert("befund_beleg_vergleich", messlauf=messlauf)
    if lauf["zustand"] != "gruen" or not (lauf["commit_hash"] or "").strip():
        raise kern.Verweigert("befund_beleg_nicht_gruen", messlauf=messlauf)
    try:
        spaeter = kern.zeit_lesen(lauf["angefordert"]) > kern.zeit_lesen(befund["ts"])
    except Exception:
        raise kern.Verweigert("befund_beleg_unlesbar", messlauf=messlauf)
    if not spaeter:
        raise kern.Verweigert("befund_beleg_nicht_spaeter", messlauf=messlauf)
    # FR-373 B1: Auch der Commit des Laufs muss nach dem Befund entstanden sein; ein später angeforderter Lauf an einem alten Commit belegt nichts.
    try:
        commit_nach = kern.zeit_lesen(_commit_zeit(lauf["produkt"], lauf["commit_hash"].strip())) > kern.zeit_lesen(befund["ts"])
    except Exception:
        raise kern.Verweigert("befund_beleg_unlesbar", messlauf=messlauf)
    if not commit_nach:
        raise kern.Verweigert("befund_beleg_commit_zu_alt", messlauf=messlauf)
    db.execute("UPDATE befunde SET geschlossen = ? WHERE id = ?", (nachweis_lauf.strip(), gegenstand))
    return {"nachweis_lauf": nachweis_lauf.strip(), "messlauf": messlauf, "fundstelle": fundstelle}


@kern.antwortet
def befund_schliessen_mensch(mensch, befund_id, nachweis_lauf, grund):
    """S-912 k1 (BF-481): Gruender schließt einen Befund mit sicherheit=1, nur im eigenen Terminal (`./firma befund schliessen <BF-n> --beleg "ML-n Datei:Zeile"
    --grund … --mensch gruender`), mit derselben Belegprüfung wie der Agent (grüner Messlauf der Story nach dem Befund, Fundstelle; fail-closed). Nie der Weg des
    Architekten, die Stab-Sitzung oder ein Lauf (`nur_gruender_terminal`); der Architekt schließt über `resolve.evidence`. Die Zeile steht als `rahmen.verb`
    (resolve.evidence) in der Kette, Akteur `mensch:gruender`."""
    import handlung_weg
    handlung_weg.nur_gruender_terminal(mensch, "befund.schliessen")
    akteur = kern.mensch_pruefen(mensch)
    kern.pflicht(gegenstand=befund_id, grund=grund)
    with kern.transaktion() as db:
        befund = db.execute("SELECT id, eintrag, ts, geschlossen FROM befunde WHERE id = ? AND art = 'einwand' AND sicherheit = 1", (befund_id,)).fetchone()
        if befund is None:
            raise kern.Verweigert("item_unbekannt")
        if befund["geschlossen"]:
            raise kern.Verweigert("item_bereits_geschlossen")
        daten = _sicherheitsbefund_beleg_pruefen(db, akteur, nachweis_lauf, befund_id, befund)
        kennung = kern.neue_id(db, "V")
        db.execute("INSERT INTO verben VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'offen', ?)",
                   (kennung, "resolve.evidence", befund_id, "", "", "", grund, json.dumps(daten, ensure_ascii=False), akteur,
                    os.environ.get("COASE_INSTANZ", ""), kern.jetzt_iso()))
        kern.nachweis("rahmen.verb", {"id": kennung, "verb": "resolve.evidence", "gegenstand": befund_id, "daten": daten}, akteur=akteur, db=db)
    return {"id": kennung, "verb": "resolve.evidence", **daten}


# S-1734 (D-8222): die Vermeidungsfrage beim Schließen einer escalate.gruender. Zwei Formen, jede mit Herkunft: die Antwort selbst oder der Grund, warum die
# Eskalation nicht vermeidbar war. Kein Feld des Gründers: Er schließt seine Nachricht über `bus.erledigen_mensch`, das hier nie vorbeikommt.
VERMEIDUNG_HERKUNFT = ("vom Eskalierenden", "Einschätzung des Abschließenden")
VERMEIDUNG_ANTWORT = ("frage", "zeitpunkt", "adressat")
VERMEIDUNG_TEXT_MAX = 500
VERMEIDUNG_FORM = ("vermeidung = {frage, zeitpunkt, adressat, herkunft} oder {nicht_vermeidbar: Grund, herkunft}; herkunft ist genau „vom Eskalierenden“ oder "
                   "„Einschätzung des Abschließenden“")


def _vermeidung_pruefen(wert):
    """Die geprüfte Antwort auf die Vermeidungsfrage, sonst `vermeidung_fehlt`, `vermeidung_ungueltig`, `vermeidung_herkunft_ungueltig` oder
    `text_zu_lang:vermeidung`. Prüft nur die Form, nicht den Inhalt. Checked by: tests/test_vermeiden_rueckspiegeln.py."""
    if not wert:
        raise kern.Verweigert("vermeidung_fehlt", ersatz=VERMEIDUNG_FORM)
    if not isinstance(wert, dict):
        raise kern.Verweigert("vermeidung_ungueltig", ersatz=VERMEIDUNG_FORM)
    felder = ("nicht_vermeidbar",) if "nicht_vermeidbar" in wert else VERMEIDUNG_ANTWORT
    if set(wert) - {*felder, "herkunft"}:
        raise kern.Verweigert("vermeidung_ungueltig", ersatz=VERMEIDUNG_FORM)
    geprueft = {}
    for feld in (*felder, "herkunft"):
        text = wert.get(feld)
        if not isinstance(text, str) or not text.strip():
            raise kern.Verweigert("vermeidung_fehlt", feld=feld, ersatz=VERMEIDUNG_FORM)
        if len(text.strip()) > VERMEIDUNG_TEXT_MAX:
            raise kern.Verweigert("text_zu_lang:vermeidung", feld=feld, hoechstens=VERMEIDUNG_TEXT_MAX)
        geprueft[feld] = text.strip()
    if geprueft["herkunft"] not in VERMEIDUNG_HERKUNFT:
        raise kern.Verweigert("vermeidung_herkunft_ungueltig", erlaubt=list(VERMEIDUNG_HERKUNFT))
    return geprueft


def _fuer_kette(daten):
    """Die Daten eines Verbs für die Nachweiskette. S-1734: Die Kette ist nur anfügbar, der Freitext der Antwort steht darum nur in der Tabelle `verben`,
    die Kette trägt Art, Herkunft und sha256."""
    antwort = daten.get("vermeidung")
    if antwort is None:
        return daten
    roh = json.dumps(antwort, ensure_ascii=False, sort_keys=True).encode("utf-8")
    return {**daten, "vermeidung": {"vermeidbar": "nicht_vermeidbar" not in antwort, "herkunft": antwort["herkunft"], "sha256": hashlib.sha256(roh).hexdigest()}}


def _resolve_evidence(db, definition, a):
    sicher = db.execute("SELECT id, eintrag, ts, sicherheit, geschlossen FROM befunde WHERE id = ? AND art = 'einwand' AND sicherheit = 1", (a["gegenstand"],)).fetchone()
    if sicher is not None and sicher["geschlossen"]:
        raise kern.Verweigert("item_bereits_geschlossen")
    if sicher is not None and a["stufe"] not in ("L0", "L1", "L2"):
        return _sicherheitsbefund_schliessen(db, a, sicher)
    if not kern.ist_stab(a["wer"]) and a["eigene_einheit"] is None:
        raise kern.Verweigert("nur_stab_oder_tandem")  # S-912: security und Architekt nur für Sicherheitsbefunde
    _nie_sicherheit_nie_l1_l2(db, a)
    kern.pflicht(nachweis_lauf=a["nachweis_lauf"])
    befund = db.execute("SELECT ts, sicherheit, geschlossen FROM befunde WHERE id = ?", (a["gegenstand"],)).fetchone()
    verb_alt = db.execute("SELECT ts, status, verb FROM verben WHERE id = ?", (a["gegenstand"],)).fetchone()
    if befund is None and verb_alt is None:
        raise kern.Verweigert("item_unbekannt")
    if (befund and befund["geschlossen"]) or (verb_alt and verb_alt["status"] != "offen"):
        raise kern.Verweigert("item_bereits_geschlossen")
    if befund and befund["sicherheit"]:
        raise kern.Verweigert("nie_sicherheit")
    if befund and db.execute("SELECT 1 FROM befunde b JOIN eintraege e ON e.id = b.eintrag WHERE b.id = ? AND b.art = 'einwand' AND e.ebene = 'story' "
                             "AND e.status = 'abgenommen' AND b.runde = e.runde", (a["gegenstand"],)).fetchone():
        raise kern.Verweigert("nacharbeit_nur_e_po", ersatz="nacharbeit_erledigen")  # S-443: genau ein Weg schließt die Nacharbeit
    lauf = db.execute("SELECT ende, is_error FROM laeufe WHERE run = ?", (a["nachweis_lauf"],)).fetchone()
    if lauf is None:
        raise kern.Verweigert("lauf_unbekannt")
    if lauf["is_error"]:
        raise kern.Verweigert("lauf_nicht_sauber")
    item_ts = (befund or verb_alt)["ts"]
    if kern.zeit_lesen(lauf["ende"]) <= kern.zeit_lesen(item_ts):
        raise kern.Verweigert("lauf_nicht_spaeter")
    antwort = {}
    if not befund and verb_alt["verb"] == "escalate.gruender":  # S-1734: zuletzt geprüft, vor der einzigen Wirkung
        antwort = {"vermeidung": _vermeidung_pruefen(a["vermeidung"])}
    if befund:
        db.execute("UPDATE befunde SET geschlossen = ? WHERE id = ?", (a["nachweis_lauf"], a["gegenstand"]))
    else:
        db.execute("UPDATE verben SET status = 'geschlossen' WHERE id = ?", (a["gegenstand"],))
    return {"nachweis_lauf": a["nachweis_lauf"], **antwort}


def _fix_request(db, definition, a):
    kern.pflicht(akteur=a["akteur"])
    kern.agent(a["akteur"], a["m"])
    if a["frist"]:
        kern.zeit_lesen(a["frist"], "frist_ungueltig")
    return {"akteur": a["akteur"], "frist": a["frist"]}


def _restrict(db, definition, a):
    art = "team" if a["gegenstand"] in a["m"]["teams"] else "lauf"
    kennung = kern.neue_id(db, "EG")
    db.execute(
        "INSERT INTO einschraenkungen (id, art, ziel, grund, von, status, ts) VALUES (?, ?, ?, ?, ?, 'aktiv', ?)",
        (kennung, art, a["gegenstand"], a["grund"], a["wer"], kern.jetzt_iso()),
    )
    return {"einschraenkung": kennung, "art": art}


def _vorgang(db, a):
    """S-593 (H-43): Vorgang der Nachricht eines Verbs: der Gegenstand, wenn er eine Kennung ist, die es gibt, sonst das Verb selbst (V-n). So trägt nie ein
    Text des Agenten den Vorgang, und keine Eskalation scheitert an ihm. Welche Sache gemeint ist, steht in `verben.gegenstand`."""
    try:
        bus.vorgang_pruefen(db, a["gegenstand"])
        return a["gegenstand"]
    except kern.Verweigert:
        return a["kennung"]


def _repair_request(db, definition, a):
    m = a["m"]
    kern.pflicht(einheit=a["einheit"])
    lauf = a["lauf"] or os.environ.get("COASE_RUN", "")
    kern.pflicht(lauf=lauf)
    a["lauf"] = lauf
    grenze = _hoechstens(definition)
    if _anzahl(db, "repair.request", "lauf", lauf) >= grenze:
        raise kern.Verweigert("grenze_repair", hoechstens=grenze)
    reparatur = [
        kennung for kennung, d in m["agents"].items()
        if d.get("unit") == a["einheit"] and (d.get("blueprint") or "").startswith("reparatur-agent@") and d.get("status") != "archiviert"
    ]
    if not reparatur:
        raise kern.Verweigert("kein_reparatur_agent", einheit=a["einheit"])
    nachricht = bus.systemnachricht(db, a["wer"], reparatur[0], bus.AUFTRAG, _vorgang(db, a), a["grund"])
    return {"an": reparatur[0], "nachricht": nachricht}


def _escalate_gruender(db, definition, a):
    vorgang = _vorgang(db, a)
    nachricht = eskalation.melden(db, a["wer"], vorgang, "stab_verb", "gruender", vorgang, a["grund"])  # S-574 (D-2): eine Zeile je Gegenstand
    return {"nachricht": nachricht}


def _escalate_architect(db, definition, a):
    if a["anlass"] not in ("verb_fehlt", "grenze_passt_nicht", "geruest"):
        raise kern.Verweigert("anlass_ungueltig", erlaubt=["verb_fehlt", "grenze_passt_nicht", "geruest"])
    vorgang = _vorgang(db, a)
    nachricht = eskalation.melden(db, a["wer"], vorgang, "stab_verb", "unternehmensarchitekt", vorgang, a["grund"])
    return {"nachricht": nachricht, "anlass": a["anlass"]}


def _inform(db, definition, a):
    return {}


VERBEN = {
    "retry": _retry, "reroute": _reroute, "reprioritize": _reprioritize, "defer": _defer, "accept.until": _accept_until,
    "resolve.evidence": _resolve_evidence, "fix.request": _fix_request, "restrict": _restrict, "repair.request": _repair_request,
    "escalate.gruender": _escalate_gruender, "escalate.architect": _escalate_architect, "inform": _inform,
}


@kern.werkzeug(
    "Verb im gültigen Rahmen ausführen. Nur Stabs-Agent; Tandem für die eigene Einheit und nur leitstand_verben. "
    "Verben und Pflichtangaben: retry(kette), reroute(an, ziel_id), reprioritize(richtung vor|hinten, auftragsart sicherheit|fix|normal), "
    "defer(kette, bedingung: Zeitpunkt ISO | freigabe:<A-n> | Text, dann frist Pflicht), "
    "accept.until(tage, stufe, risiko), resolve.evidence(nachweis_lauf, stufe), fix.request(akteur, frist), restrict (gegenstand Team oder Lauf), repair.request(einheit, lauf), "
    "escalate.gruender, escalate.architect(anlass verb_fehlt|grenze_passt_nicht|geruest), inform. "
    "S-1734: Schließt resolve.evidence eine escalate.gruender, ist vermeidung Pflicht (Welche Frage, wann und an wen gestellt, hätte sie vermieden?): "
    "{frage, zeitpunkt, adressat, herkunft} oder {nicht_vermeidbar: Grund, herkunft}; herkunft genau „vom Eskalierenden“ oder „Einschätzung des Abschließenden“. "
    "Ohne: vermeidung_fehlt."
)
def verb(verb: str, gegenstand: str, grund: str, kette: str = "", lauf: str = "", an: str = "", ziel_id: str = "", tage: int = 0, bedingung: str = "",
         akteur: str = "", frist: str = "", richtung: str = "", auftragsart: str = "", sicherheit: bool = False, stufe: str = "", risiko: str = "",
         anlass: str = "", einheit: str = "", nachweis_lauf: str = "", vermeidung: dict = None):
    m = kern.modell()
    wer = kern.ich(m)
    eigene = None
    if verb == "resolve.evidence" and not kern.ist_stab(wer["id"]) and darf_sicherheitsbefund_schliessen(wer):
        pass  # S-912: Prüfmandat security und Architekt dürfen allein dieses Verb, und nur zu Sicherheitsbefunden (der Rest bleibt unten Stab und Tandem)
    elif not kern.ist_stab(wer["id"]):
        eigene = kern.einheit_des_tandems(wer["id"], m)
        if eigene is None:
            raise kern.Verweigert("nur_stab_oder_tandem")
        if verb not in kern.blueprint_von(wer, m).get("leitstand_verben", []):
            raise kern.Verweigert("verb_nicht_im_leitstand", verb=verb)
    stand = _rahmen()
    if stand.get("status") != "festgelegt":
        raise kern.Verweigert("rahmen_nicht_festgelegt", status=stand.get("status"))
    definition = next((v for v in stand.get("verben", []) if v["id"] == verb), None)
    if definition is None or verb not in VERBEN:
        raise kern.Verweigert("verb_unbekannt", verb=verb, ersatz="escalate.architect")
    kern.pflicht(gegenstand=gegenstand, grund=grund)
    argumente = dict(
        m=m, wer=wer["id"], eigene_einheit=eigene, gegenstand=gegenstand, grund=grund, kette=kette, lauf=lauf, an=an, ziel_id=ziel_id, tage=tage,
        bedingung=bedingung, akteur=akteur, frist=frist, richtung=richtung, auftragsart=auftragsart, sicherheit=sicherheit, stufe=stufe, risiko=risiko,
        anlass=anlass, einheit=einheit,
        nachweis_lauf=nachweis_lauf, vermeidung=vermeidung,
    )
    with kern.transaktion() as db:
        zugehoerig = _einheit_von(db, gegenstand, einheit, m)
        if eigene and zugehoerig != eigene:
            raise kern.Verweigert("ausserhalb_einheit", einheit=zugehoerig)
        argumente["einheit"] = einheit or zugehoerig
        kennung = argumente["kennung"] = kern.neue_id(db, "V")  # S-593: vor dem Verb, seine Nachricht kann sie als Vorgang tragen
        daten = VERBEN[verb](db, definition, argumente)
        db.execute(
            "INSERT INTO verben VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'offen', ?)",
            (kennung, verb, gegenstand, kette, argumente["lauf"], argumente["einheit"], grund, json.dumps(daten, ensure_ascii=False), wer["id"],
             os.environ.get("COASE_INSTANZ", ""), kern.jetzt_iso()),
        )
        kern.nachweis("rahmen.verb", {"id": kennung, "verb": verb, "gegenstand": gegenstand, "daten": _fuer_kette(daten)}, db=db)
    return {"id": kennung, "verb": verb, **daten}


@kern.werkzeug("Gültigen Rahmen lesen: Status, Verben, Grenzen.", liest=True)
def rahmen_lesen():
    kern.ich()
    return _rahmen()


@kern.werkzeug("Verb-Einträge lesen (für Dashboard und Takt), wahlweise je verb und status.", liest=True)
def verben_liste(verb: str = "", status: str = ""):
    kern.ich()
    with kern.lesen() as db:
        eintraege = kern.zeilen(db.execute(
            "SELECT * FROM verben WHERE (? = '' OR verb = ?) AND (? = '' OR status = ?) ORDER BY ts, id", (verb, verb, status, status)))
    for eintrag in eintraege:
        eintrag["daten"] = json.loads(eintrag["daten"])
    return {"verben": eintraege}


WERKZEUGE = [verb, rahmen_lesen, verben_liste]
