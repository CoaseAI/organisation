"""P13 Prozesse und Wertschöpfungsketten: Prozesse versioniert, Durchläufe mit Tokenkosten aus P12, Ketten mit Warnung bei mehr als drei je Team.

S-693 (Z-38 A-k6, k6-Epic, k6-Negativ; F-178): die Schalter der Kriterienänderung 4 (`K6_SCHALTER`), die Zieltor-Liste und die Rollentrennung bei
Vier-Augen-Prozessen und Codes mit Decke `decke` (`zweites_auge_pruefen`). Alles ausgeliefert aus. Checked by: tests/test_s693_k6_epic.py."""
import hashlib
import json

import handlung_weg
import kern

ARTEN = ("geschaeft", "qualitaet")
KETTEN_JE_TEAM = 3


def _darf_prozess(wer, m):
    kennung = wer["id"]
    return kern.ist_stab(kennung) or kern.ist_architekt(kennung) or kern.einheit_des_tandems(kennung, m) is not None or kern.team_von(kennung, m) == "Q2"


def _schritte_pruefen(schritte):
    if not isinstance(schritte, list) or not schritte:
        raise kern.Verweigert("schritte_fehlen")


def _aktuell(db, prozess_id):
    zeile = db.execute("SELECT * FROM prozesse WHERE id = ? ORDER BY version DESC LIMIT 1", (prozess_id,)).fetchone()
    if zeile is None:
        raise kern.Verweigert("prozess_unbekannt")
    return zeile


@kern.werkzeug("Prozess anlegen. art: geschaeft oder qualitaet. Nur Stab, Architekt, Einheiten-Tandem, Team Q2. vier_augen: Abschluss braucht eine zweite Identität und eine erteilte Freigabe.")
def prozess_anlegen(name: str, art: str, schritte: list, vier_augen: bool = False):
    m = kern.modell()
    wer = kern.ich(m)
    if not _darf_prozess(wer, m):
        raise kern.Verweigert("prozess_nicht_erlaubt")
    kern.pflicht(name=name)
    if art not in ARTEN:
        raise kern.Verweigert("art_ungueltig", erlaubt=list(ARTEN))
    _schritte_pruefen(schritte)
    with kern.transaktion() as db:
        kennung = kern.neue_id(db, "PZ")
        db.execute("INSERT INTO prozesse VALUES (?, 1, ?, ?, ?, ?, ?, ?)", (kennung, name, art, json.dumps(schritte, ensure_ascii=False), int(vier_augen), wer["id"], kern.jetzt_iso()))
        kern.nachweis("prozesse.prozess_anlegen", {"id": kennung, "art": art, "vier_augen": vier_augen}, db=db)
    return {"id": kennung, "version": 1}


@kern.werkzeug("Prozess ändern: neue Version, leere Angaben bleiben wie sie sind. Rechte wie beim Anlegen.")
def prozess_aendern(prozess_id: str, name: str = "", art: str = "", schritte: list = None, vier_augen: bool = None):
    m = kern.modell()
    wer = kern.ich(m)
    if not _darf_prozess(wer, m):
        raise kern.Verweigert("prozess_nicht_erlaubt")
    if art and art not in ARTEN:
        raise kern.Verweigert("art_ungueltig", erlaubt=list(ARTEN))
    if schritte is not None:
        _schritte_pruefen(schritte)
    with kern.transaktion() as db:
        alt = _aktuell(db, prozess_id)
        version = alt["version"] + 1
        db.execute(
            "INSERT INTO prozesse VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (prozess_id, version, name or alt["name"], art or alt["art"], json.dumps(schritte, ensure_ascii=False) if schritte is not None else alt["schritte"],
             alt["vier_augen"] if vier_augen is None else int(vier_augen), wer["id"], kern.jetzt_iso()),
        )
        kern.nachweis("prozesse.prozess_aendern", {"id": prozess_id, "version": version}, db=db)
    return {"id": prozess_id, "version": version}


@kern.werkzeug("Prozesse in der aktuellen Version auflisten.", liest=True)
def prozesse():
    kern.ich()
    with kern.lesen() as db:
        reihe = kern.zeilen(db.execute("SELECT p.* FROM prozesse p JOIN (SELECT id, MAX(version) AS v FROM prozesse GROUP BY id) n ON p.id = n.id AND p.version = n.v ORDER BY p.id"))
    for zeile in reihe:
        zeile["schritte"] = json.loads(zeile["schritte"])
    return {"prozesse": reihe}


@kern.werkzeug("Durchlauf eines Prozesses starten, mit Bezug auf story oder kette für die Kostenmessung.")
def durchlauf_start(prozess_id: str, story: str = "", kette: str = ""):
    wer = kern.ich()
    with kern.transaktion() as db:
        prozess = _aktuell(db, prozess_id)
        if story and db.execute("SELECT 1 FROM eintraege WHERE id = ?", (story,)).fetchone() is None:
            raise kern.Verweigert("story_unbekannt")
        if kette and db.execute("SELECT 1 FROM ketten WHERE id = ?", (kette,)).fetchone() is None:
            raise kern.Verweigert("kette_unbekannt")
        kennung = kern.neue_id(db, "DL")
        db.execute(
            "INSERT INTO durchlaeufe (id, prozess, prozess_version, story, kette, gestartet_von, start) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (kennung, prozess_id, prozess["version"], story, kette, wer["id"], kern.jetzt_iso()),
        )
        kern.nachweis("prozesse.durchlauf_start", {"id": kennung, "prozess": prozess_id, "story": story, "kette": kette}, db=db)
    return {"id": kennung}


@kern.werkzeug(
    "Durchlauf beenden und Tokenkosten aus P12 festhalten. Bei vier_augen nie durch den Starter und nur mit erteilter Freigabe: "
    "Zwei Agenten sind kein zweites Augenpaar (Invariante 6)."
)
def durchlauf_ende(durchlauf_id: str, ergebnis: str, freigabe_id: str = ""):
    wer = kern.ich()
    kern.pflicht(ergebnis=ergebnis)
    with kern.transaktion() as db:
        lauf = db.execute("SELECT * FROM durchlaeufe WHERE id = ?", (durchlauf_id,)).fetchone()
        if lauf is None:
            raise kern.Verweigert("durchlauf_unbekannt")
        if lauf["ende"]:
            raise kern.Verweigert("bereits_beendet")
        prozess = db.execute("SELECT vier_augen FROM prozesse WHERE id = ? AND version = ?", (lauf["prozess"], lauf["prozess_version"])).fetchone()
        rollentrennung = None
        if prozess["vier_augen"]:
            if lauf["gestartet_von"] == wer["id"]:
                raise kern.Verweigert("vier_augen_selbst")
            freigabe = db.execute("SELECT status FROM freigaben WHERE id = ?", (freigabe_id,)).fetchone()
            if freigabe is None or freigabe["status"] != "erteilt":
                # S-693 Nachbesserung (Befund 1): Nennt der Aufruf eine Freigabe, die nicht erteilt ist (abgelehnt, offen oder unbekannt), gilt sie: Das Nein
                # oder das Warten eines Menschen übergeht keine Rolle (restriktiv gewinnt, Invariante 2). Die Rollentrennung gilt nur ohne Freigabe-Kennung.
                if freigabe_id:
                    raise kern.Verweigert("vier_augen_ohne_menschen", ersatz="freigabe_anfragen")
                # S-693: eingeschaltet bestätigt eine andere Rolle statt der Freigabe, außer an einem Zieltor; aus bleibt die Weigerung wörtlich gleich
                rollentrennung = zweites_auge_pruefen(db, lauf["prozess"], lauf["gestartet_von"], wer["id"])
                if rollentrennung is None:
                    raise kern.Verweigert("vier_augen_ohne_menschen", ersatz="freigabe_anfragen")
        tokens, kosten = beenden(db, lauf, wer["id"], ergebnis, freigabe_id)
        kern.nachweis("prozesse.durchlauf_ende", {"id": durchlauf_id, "tokens": tokens, "kosten_usd": kosten,
                                                  **({"rollentrennung": rollentrennung} if rollentrennung else {})}, db=db)
    return {"id": durchlauf_id, "tokens": tokens, "kosten_usd": kosten, **({"rollentrennung": rollentrennung} if rollentrennung else {})}


def beenden(db, lauf, wer, ergebnis, freigabe_id=""):
    """Die Wirkung des Endes eines Durchlaufs in der Transaktion des Aufrufers: Tokenkosten aus P12 seit dem Start, Ende, beendet_von und Freigabe. Prüft
    nichts, das tut der Aufrufer (`durchlauf_ende`, S-725 `stab_verben.zweites_auge`); den Nachweis schreibt er ebenso. Liefert (tokens, kosten_usd)."""
    tokens, kosten = 0, 0.0
    if lauf["story"] or lauf["kette"]:
        zeile = db.execute(
            """SELECT COALESCE(SUM(input_tokens + output_tokens + cache_read + cache_creation), 0) AS tokens, COALESCE(SUM(kosten_usd), 0) AS usd
               FROM buchungen WHERE ((? != '' AND story = ?) OR (? != '' AND kette = ?)) AND ts >= ?""",
            (lauf["story"], lauf["story"], lauf["kette"], lauf["kette"], lauf["start"]),
        ).fetchone()
        tokens, kosten = zeile["tokens"], zeile["usd"]
    db.execute(
        "UPDATE durchlaeufe SET ende = ?, beendet_von = ?, ergebnis = ?, freigabe = ?, tokens = ?, kosten_usd = ? WHERE id = ?",
        (kern.jetzt_iso(), wer, ergebnis, freigabe_id or None, tokens, kosten, lauf["id"]),
    )
    return tokens, kosten


def _ketten_je_team(db):
    zaehler = {}
    for zeile in db.execute("SELECT teams FROM ketten"):
        for team in json.loads(zeile["teams"]):
            zaehler[team] = zaehler.get(team, 0) + 1
    return zaehler


def _warnungen(zaehler):
    return [f"Team {team} ist in {anzahl} Ketten, mehr als {KETTEN_JE_TEAM}." for team, anzahl in sorted(zaehler.items()) if anzahl > KETTEN_JE_TEAM]


@kern.werkzeug("Wertschöpfungskette anlegen: Auftrag, Auftraggeber, mindestens zwei Teams, Ansprechpartner, Regelwerk. Nur Stab und Einheiten-Tandem. Warnt bei mehr als drei Ketten je Team.")
def kette_anlegen(auftrag: str, auftraggeber: str, teams: list, ansprechpartner: str, regelwerk: str):
    m = kern.modell()
    wer = kern.ich(m)
    if not (kern.ist_stab(wer["id"]) or kern.einheit_des_tandems(wer["id"], m)):
        raise kern.Verweigert("kette_nicht_erlaubt")
    kern.pflicht(auftrag=auftrag, auftraggeber=auftraggeber, regelwerk=regelwerk)
    if len(set(teams)) < 2:
        raise kern.Verweigert("mindestens_zwei_teams")
    unbekannt = [t for t in teams if t not in m["teams"]]
    if unbekannt:
        raise kern.Verweigert("team_unbekannt", teams=unbekannt)
    kern.agent(ansprechpartner, m)
    with kern.transaktion() as db:
        kennung = kern.neue_id(db, "K")
        db.execute("INSERT INTO ketten VALUES (?, ?, ?, ?, ?, ?, ?, ?)", (kennung, auftrag, auftraggeber, json.dumps(sorted(set(teams))), ansprechpartner, regelwerk, wer["id"], kern.jetzt_iso()))
        warnungen = _warnungen(_ketten_je_team(db))
        kern.nachweis("prozesse.kette_anlegen", {"id": kennung, "teams": sorted(set(teams)), "warnungen": warnungen}, db=db)
    return {"id": kennung, "warnungen": warnungen}


@kern.werkzeug("Wertschöpfungsketten auflisten, wahlweise je Team, mit Warnungen.", liest=True)
def ketten(team: str = ""):
    kern.ich()
    with kern.lesen() as db:
        reihe = kern.zeilen(db.execute("SELECT * FROM ketten ORDER BY ts, id"))
        warnungen = _warnungen(_ketten_je_team(db))
    for zeile in reihe:
        zeile["teams"] = json.loads(zeile["teams"])
    if team:
        reihe = [z for z in reihe if team in z["teams"]]
    return {"ketten": reihe, "warnungen": warnungen}


WERKZEUGE = [prozess_anlegen, prozess_aendern, prozesse, durchlauf_start, durchlauf_ende, kette_anlegen, ketten]


# --- S-693 (Z-38 A-k6, k6-Epic, k6-Negativ; F-178): Schalter der Kriterienänderung 4 ----------------------------------------------------------------------
# Drei Befugnisse, je hinter einem eigenen Schalter des Gründers (Tabelle `k6_rechte_schalter`, Migration `102_rollentrennung`), ausgeliefert aus (keine Zeile):
# - EPIC_E_PO: Der E-PO legt Epics an und nimmt sie ab (`backlog.epic_anlegen_e_po`, `backlog.epic_abnehmen_e_po`).
# - FEATURE_VERWERFEN_ARCHITEKT: Der Architekt verwirft unter einem Dauerauftrag mit `feature.verwerfen` ein Feature bei Neuplanung
#   (`backlog._feature_verwerfen_architekt`). DA-2 ist widerrufen; Grundlage ist ein gültiger Dauerauftrag mit passendem Umfang.
# - ZWEITES_AUGE_ROLLE: Rollentrennung bei Vier-Augen-Prozessen (`durchlauf_ende`) und Codes mit Decke `decke` (`bus.code_senden`): Eine andere Rolle als die
#   startende oder sendende Identität bestätigt statt der Freigabe eines Menschen, außer an einem Zieltor. Entscheidung E1 (wie Eintrag 052 E1): benannt als
#   Rollentrennung, nicht als zweites Augenpaar; Invariante 6 bleibt unverändert. Einschalten erst mit gefüllter Zieltor-Liste (`zieltore_leer`).
# Es gilt die jüngste Zeile je Schalter; ein Stand, der nicht genau `an` ist, gilt als aus. Schalten nur der Gründer im eigenen Terminal
# (`handlung_weg.nur_gruender_terminal`): nie auf dem Weg des Architekten (Chat, Dauerauftrag, Vollmacht), nie in der Stab-Sitzung, nie im Lauf.
# Kein Wert in laufzeit/konfiguration.json und keine Rolle setzt einen Schalter. Die Zeilen sind je Schalter getrennt, jeder Teil ist abtrennbar.
# Zieltore (Zeile 5.4 der k2): `laufzeit/zieltore.json` mit den Listen `prozesse` (Kennungen PZ-n) und `codes` (Codes des Katalogs), ausgeliefert ohne Datei.
# Fehlend, leer oder ungültig heißt streng: Jede Kennung gilt als Zieltor. Ändern nur der Gründer im eigenen Terminal (`zieltore_setzen_mensch`, Befehl
# `./firma k6 zieltore`); der Inhalt der Liste ist nicht benannt, ihn setzt der Gründer.
# Nachbesserung (Befund 2): Die Datei gilt nur, wenn ihr sha256 der des jüngsten Eintrags `prozesse.zieltore_setzen` in der Kette ist (`zieltore`). Eine Datei
# ohne Eintrag, von Hand geändert oder nach einem gescheiterten Schreiben ist streng. `zieltore_setzen_mensch` schreibt die Datei erst nach dem Eintrag.
EPIC_E_PO = "epic_e_po"
FEATURE_VERWERFEN_ARCHITEKT = "feature_verwerfen_architekt"
ZWEITES_AUGE_ROLLE = "zweites_auge_rolle"
K6_SCHALTER = (EPIC_E_PO, FEATURE_VERWERFEN_ARCHITEKT, ZWEITES_AUGE_ROLLE)
AN, AUS = "an", "aus"
SCHALTER_PRAEFIX = "K6R"
GRUND_MAX = 4000  # wie planung.GO_TEXT_MAX
SCHALTER_ERSATZ = ("Einschalten nur der Gründer im eigenen Terminal: ./firma k6 schalten <Schalter> an --grund \"…\" --mensch gruender; bis dahin gilt der "
                   "bisherige Weg.")
ZIELTORE_ERSATZ = ("Erst die Zieltor-Liste füllen (./firma k6 zieltore --prozess PZ-n --code <Code> --grund \"…\" --mensch gruender), dann einschalten "
                   "(Entscheidung E1).")
ZIELTORE_DATEI = "zieltore.json"
ZIELTORE_FELDER = ("prozesse", "codes")
ZIELTORE_ART = "prozesse.zieltore_setzen"
KENNUNG_MAX = 64


def k6_schalter(db, schalter):
    """Die Kennung der jüngsten Entscheidung des Gründers zu diesem Schalter, wenn ihr Stand genau `an` ist; sonst None (keine Zeile, ein anderer Stand oder
    ein unbekannter Schalter: aus). Liest nur."""
    if schalter not in K6_SCHALTER:
        return None
    zeile = db.execute("SELECT id, stand FROM k6_rechte_schalter WHERE schalter = ? ORDER BY rowid DESC LIMIT 1", (schalter,)).fetchone()
    return zeile["id"] if zeile is not None and zeile["stand"] == AN else None


def _grund_pruefen(grund):
    if not isinstance(grund, str) or not grund.strip():
        raise kern.Verweigert("pflichtfeld_leer:grund")
    if len(grund) > GRUND_MAX:
        raise kern.Verweigert("text_zu_lang:grund", hoechstens=GRUND_MAX)


def _kennung_gut(wert):
    return isinstance(wert, str) and bool(wert.strip()) and wert == wert.strip() and len(wert) <= KENNUNG_MAX


def zieltore_pfad():
    return kern.laufzeit() / ZIELTORE_DATEI


def _zieltore_pruefsumme(liste):
    """sha256 der Liste {prozesse, codes} in fester Form, wie sie die Kette trägt."""
    return hashlib.sha256(json.dumps(liste, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()


def _zieltore_beleg():
    """Der sha256 aus dem jüngsten Eintrag `prozesse.zieltore_setzen` mit DECIDED, oder None (kein Eintrag, Kette unlesbar). Liest die Kette von hinten; eine
    Zeile ohne die Marke wird nicht geparst (die Kette schreibt jede Zeile in fester Form, `kern._eintrag_schreiben`). Liest nur."""
    try:
        text = kern.nachweis_pfad().read_text(encoding="utf-8")
    except OSError:
        return None
    marke = json.dumps({"art": ZIELTORE_ART}, separators=(",", ":"))[1:-1]
    for zeile in reversed(text.splitlines()):
        if marke not in zeile:
            continue
        try:
            eintrag = json.loads(zeile)
        except ValueError:
            return None
        if isinstance(eintrag, dict) and eintrag.get("art") == ZIELTORE_ART and eintrag.get("ergebnis") == "DECIDED":
            beleg = (eintrag.get("daten") or {}).get("sha256")
            return beleg if isinstance(beleg, str) and beleg else None
    return None


def zieltore():
    """Die Kennungen der Zieltore als Menge, oder None für streng: Datei fehlt, ist unlesbar, hat andere Felder als genau `prozesse` und `codes`, eine Liste
    mit einem ungültigen Eintrag, beide Listen sind leer, oder ihr sha256 ist nicht der des jüngsten Eintrags `prozesse.zieltore_setzen` (Nachbesserung,
    Befund 2: eine Liste gilt nur so, wie der Gründer sie in die Kette gesetzt hat). Liest nur."""
    try:
        daten = json.loads(zieltore_pfad().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(daten, dict) or set(daten) != set(ZIELTORE_FELDER):
        return None
    kennungen = set()
    for feld in ZIELTORE_FELDER:
        liste = daten[feld]
        if not isinstance(liste, list) or not all(_kennung_gut(k) for k in liste):
            return None
        kennungen.update(liste)
    if not kennungen or _zieltore_pruefsumme({feld: daten[feld] for feld in ZIELTORE_FELDER}) != _zieltore_beleg():
        return None
    return frozenset(kennungen)


def rolle(kennung, m=None):
    """Die Rolle eines Agenten: sein Blueprint ohne Version (etwa `team-po`, `spec-autor`). Leer, wenn es ihn oder den Blueprint nicht gibt."""
    daten = (m or kern.modell())["agents"].get(kennung) or {}
    return str(daten.get("blueprint") or "").split("@")[0]


def zweites_auge_pruefen(db, kennung, erster, zweiter, m=None):
    """S-693: Ersetzt die Bestätigung durch eine andere Rolle die Freigabe eines Menschen? Schalter aus: None, der Aufrufer weigert wie bisher. Schalter an:
    `zieltor_mensch_entscheidet` (Kennung auf der Zieltor-Liste oder Liste streng), `rollentrennung_selbst` (dieselbe Identität),
    `rollentrennung_gleiche_rolle` (dieselbe oder eine unbekannte Rolle); sonst, was in die Kette gehört. `erster` startet oder sendet, `zweiter` bestätigt.
    Liest nur."""
    schalter = k6_schalter(db, ZWEITES_AUGE_ROLLE)
    if schalter is None:
        return None
    return rollentrennung_pruefen(kennung, erster, zweiter, schalter, m)


def rollentrennung_pruefen(kennung, erster, zweiter, schalter, m=None):
    """Die Regel aus S-693 ohne ihren Schalter, für `zweites_auge_pruefen` und S-725 (`stab_verben.zweites_auge`, hinter dessen eigenem Schalter): Zieltor
    oder strenge Liste (`zieltor_mensch_entscheidet`), dieselbe Identität (`rollentrennung_selbst`), dieselbe oder eine unbekannte Rolle
    (`rollentrennung_gleiche_rolle`). `schalter` ist die Kennung der Entscheidung des Gründers, die der Aufrufer schon geprüft hat. Liest nur."""
    tore = zieltore()
    if tore is None or kennung in tore:
        raise kern.Verweigert("zieltor_mensch_entscheidet", kennung=str(kennung)[:KENNUNG_MAX], streng=tore is None, ersatz="freigabe_anfragen")
    if erster == zweiter:
        raise kern.Verweigert("rollentrennung_selbst")
    m = m or kern.modell()
    rollen = [rolle(erster, m), rolle(zweiter, m)]
    if not all(rollen) or rollen[0] == rollen[1]:
        raise kern.Verweigert("rollentrennung_gleiche_rolle", rollen=rollen, ersatz="Eine andere Rolle bestätigt; sonst freigabe_anfragen.")
    return {"schalter": schalter, "erster": erster, "zweiter": zweiter, "rollen": rollen}


def _k6_schalten(mensch, akteur, schalter, grund, stand, art):
    if schalter not in K6_SCHALTER:
        raise kern.Verweigert("schalter_unbekannt", erlaubt=list(K6_SCHALTER))
    _grund_pruefen(grund)
    if stand == AN and schalter == ZWEITES_AUGE_ROLLE and zieltore() is None:
        raise kern.Verweigert("zieltore_leer", ersatz=ZIELTORE_ERSATZ)
    with kern.transaktion() as db:
        kennung = kern.neue_id(db, SCHALTER_PRAEFIX)
        db.execute("INSERT INTO k6_rechte_schalter (id, schalter, stand, grund, mensch, ts) VALUES (?, ?, ?, ?, ?, ?)",
                   (kennung, schalter, stand, grund, mensch, kern.jetzt_iso()))
        kern.nachweis(art, {"id": kennung, "schalter": schalter, "stand": stand, "grund_sha256": hashlib.sha256(grund.encode("utf-8")).hexdigest()},
                      akteur=akteur, db=db)
    return {"id": kennung, "schalter": schalter, "stand": stand}


@kern.antwortet
def k6_einschalten_mensch(mensch, schalter, grund):
    """Nur der Gründer im eigenen Terminal, nie auf dem Weg des Architekten (auch nicht mit Dauerauftrag oder Vollmacht), nie in der Stab-Sitzung, nie für
    einen Agenten (`nur_gruender_terminal`). Mit Grund; der Grund steht nur in der Tabelle, die Kette trägt sha256."""
    handlung_weg.nur_gruender_terminal(mensch, "prozesse.k6_einschalten")
    return _k6_schalten(mensch, kern.mensch_pruefen(mensch), schalter, grund, AN, "prozesse.k6_einschalten")


@kern.antwortet
def k6_ausschalten_mensch(mensch, schalter, grund):
    """Auf demselben Weg."""
    handlung_weg.nur_gruender_terminal(mensch, "prozesse.k6_ausschalten")
    return _k6_schalten(mensch, kern.mensch_pruefen(mensch), schalter, grund, AUS, "prozesse.k6_ausschalten")


@kern.antwortet
def zieltore_setzen_mensch(mensch, prozess_kennungen, codes, grund):
    """Zeile 5.4 der k2: Die Zieltor-Liste setzt nur der Gründer im eigenen Terminal (`nur_gruender_terminal`, Befehl `./firma k6 zieltore`), als Ganzes. Zwei
    Listen von Kennungen (je höchstens KENNUNG_MAX Zeichen, ohne Leerraum am Rand); leer ist erlaubt und heißt streng. Weigert `zieltore_ungueltig` (mit
    `feld`). Die Kette trägt die Listen, ihren sha256 und den sha256 des Grundes.
    Nachbesserung (Befund 2): erst der Eintrag, dann die Datei. Scheitert der Eintrag, bleibt die Datei, wie sie war; scheitert danach das Schreiben, nennt die
    Kette eine andere Liste als die Datei, und `zieltore` ist streng."""
    handlung_weg.nur_gruender_terminal(mensch, "prozesse.zieltore_setzen")
    akteur = kern.mensch_pruefen(mensch)
    _grund_pruefen(grund)
    liste = {}
    for feld, wert in (("prozesse", prozess_kennungen), ("codes", codes)):
        if not isinstance(wert, (list, tuple)) or not all(_kennung_gut(k) for k in wert):
            raise kern.Verweigert("zieltore_ungueltig", feld=feld)
        liste[feld] = sorted(set(wert))
    pruefsumme = _zieltore_pruefsumme(liste)
    streng = not (liste["prozesse"] or liste["codes"])
    with kern.transaktion() as db:
        kern.nachweis(ZIELTORE_ART, {**liste, "sha256": pruefsumme, "streng": streng,
                                     "grund_sha256": hashlib.sha256(grund.encode("utf-8")).hexdigest()}, akteur=akteur, db=db)
        kern.json_schreiben(zieltore_pfad(), liste)
    return {**liste, "sha256": pruefsumme, "streng": streng}
