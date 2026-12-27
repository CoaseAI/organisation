"""S-725 (Z-38 A-k5, SV-14, Träger k5-Stab; R2d, Reststory aus S-445): die Stab-Verben G5 bis G7, ausgeliefert aus.

Drei Befugnisse des Stabs, je hinter einem eigenen Schalter des Gründers (Tabelle `stab_verb_schalter`, Migration `104_stab_verben`):
- RUECKGABE (Inventar 4.3, `./firma stab rueckgabe <PL-n> --grund …`): Der Stab gibt eine Planung vor dem Start an die Einheiten zurück, wie
  `planung.impuls_mensch` mit Art schnitt. Nur Art schnitt (Art ziele berührt die Zielfreigabe und bleibt beim Gründer), nur in den Status einheiten, teams
  und vorlage; nach dem Start (`nach_start`) gibt nur der Gründer zurück. Gilt der Planprüfer, greift weiter `planpruefung.impuls_art_pruefen`.
- EPIC_ANLEGEN (Inventar 3.8, `./firma stab epic-anlegen <Z-n> --was … --kriterium …`): Der Stab legt ein Epic unter einem gültigen Ziel an, über die
  Anlage aus S-693 (`backlog._epic_einfuegen`). Abnehmen gehört nicht dazu, das tut nur der E-PO (S-693) oder der Gründer.
- ZWEITES_AUGE (Inventar 2.8, `./firma stab zweites-auge <DL-n> --ergebnis …`): Der Stab beendet als andere Rolle einen Vier-Augen-Durchlauf nach der Regel
  aus S-693 (`prozesse.rollentrennung_pruefen`); an einem Zieltor und bei fehlender, leerer oder unlesbarer Zieltor-Liste verweigert er
  (`zieltor_mensch_entscheidet`), wer gestartet hat, ist nicht das zweite Auge (`vier_augen_selbst`). Einschalten erst mit gefüllter Zieltor-Liste.
  Nachbesserung (Befund 1, A2 c): ebenso der zweite Fall aus 2.8, Codes mit Decke `decke` (`./firma stab zweites-auge <N-n> --ergebnis …`): Der Stab
  bestätigt eine offene Nachricht eines Agenten an Gruender oder das Sparring und schließt sie; Zieltor ist dort der Code (Liste `codes`). Die Decke kommt aus der
  Zeile der Nachricht (wie `bus.erledigen`), das Ergebnis geht als Kenntnis `info.share` an Absender und Menschen (Nachbesserung, Befund 3).
Die bestehende Go-Prüfung des Stabs (Inventar 1.6, `aussen.go_pruefung_vermerken`, `nur_stab`) bleibt, wie sie ist: kein neues Recht, kein Schalter.

Nur der Stab, in seinem Lauf oder in der Stab-Sitzung (`beleg: launcher`, wie `nachweis.pruefvermerk_buchen`), nie auf dem Weg `--als architekt`:
`nur_stab` vor allem anderen, danach der Schalter (`stab_verb_aus`). Kein MCP-Werkzeug und kein Rahmen-Verb. Es gilt die jüngste Zeile je Verb; ein Stand,
der nicht genau `an` ist, gilt als aus. Schalten nur der Gründer im eigenen Terminal (`handlung_weg.nur_gruender_terminal`): nie auf dem Weg des
Architekten (Chat, Dauerauftrag, Vollmacht), nie in der Stab-Sitzung, nie im Lauf. Kein Wert in laufzeit/konfiguration.json und keine Rolle setzt einen
Schalter. Checked by: tests/test_s725_stab_verben.py."""
import hashlib

import backlog
import handlung_weg
import kern
import kettenfelder
import planung
import prozesse

RUECKGABE = "rueckgabe"
EPIC_ANLEGEN = "epic_anlegen"
ZWEITES_AUGE = "zweites_auge"
VERBEN = (RUECKGABE, EPIC_ANLEGEN, ZWEITES_AUGE)
AKTIONEN = {"rueckgabe": RUECKGABE, "epic-anlegen": EPIC_ANLEGEN, "zweites-auge": ZWEITES_AUGE}  # Aktion der CLI -> Verb
AN, AUS = "an", "aus"
SCHALTER_PRAEFIX = "SVS"
GRUND_MAX = prozesse.GRUND_MAX
RUECKGABE_ART = "schnitt"
RUECKGABE_STATUS = ("einheiten", "teams", "vorlage")  # vor dem Start; wie `planung.impuls_mensch` ohne nach_start
SCHALTER_ERSATZ = "Einschalten nur der Gründer im eigenen Terminal: ./firma stab schalten <Verb> an --grund … --mensch gruender; bis dahin gilt der bisherige Weg."
NUR_STAB_ERSATZ = "Dieses Verb nutzt nur der Stab, in seinem Lauf oder in der Stab-Sitzung. Der Gründer handelt mit seinen eigenen Befehlen."


def schalter(db, verb):
    """Die Kennung der jüngsten Entscheidung des Gründers zu diesem Verb, wenn ihr Stand genau `an` ist; sonst None (keine Zeile, ein anderer Stand oder ein
    unbekanntes Verb: aus). Liest nur."""
    if verb not in VERBEN:
        return None
    zeile = db.execute("SELECT id, stand FROM stab_verb_schalter WHERE verb = ? ORDER BY rowid DESC LIMIT 1", (verb,)).fetchone()
    return zeile["id"] if zeile is not None and zeile["stand"] == AN else None


def _schalter_an(db, verb):
    kennung = schalter(db, verb)
    if kennung is None:
        raise kern.Verweigert("stab_verb_aus", verb=verb, ersatz=SCHALTER_ERSATZ)
    return kennung


def _nur_stab(architektenweg):
    """Wie `nachweis.pruefvermerk_buchen`: nur der Stab als Agent mit Beleg des Launchers, ohne Auftrag des Architekten. Liefert seine Kennung."""
    k = kern.kontext()
    if architektenweg or not kern.ist_stab(k["agent"]) or k["art_akteur"] != "agent" or k.get("auftrag") or k["beleg"] != "launcher":
        raise kern.Verweigert("nur_stab", ersatz=NUR_STAB_ERSATZ)
    kern.agent(k["agent"])  # unbekannt oder archiviert: verweigert
    return k["agent"]


def _vorab(verb, architektenweg):
    """Rolle vor dem Schalter, der Schalter vor jeder anderen Prüfung. Liefert (Stab, Kennung des Schalters)."""
    stab = _nur_stab(architektenweg)
    with kern.lesen() as db:
        return stab, _schalter_an(db, verb)


def _sha256(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


@kern.antwortet
def rueckgabe(planung_id, grund, art=RUECKGABE_ART, architektenweg=False):
    """G5 (4.3): Rückgabe einer Planung vor dem Start an die Einheiten durch den Stab, wie `planung.impuls_mensch` mit Art schnitt und dem Stab als Akteur.
    Weigert `nur_stab`, `stab_verb_aus`, `stab_rueckgabe_nur_schnitt`, `pflichtfeld_leer:grund`, `text_zu_lang:grund`, `planung_unbekannt`, `status_falsch`
    (auch nach dem Start), sonst wie `planung.impuls`."""
    stab, _ = _vorab(RUECKGABE, architektenweg)
    if art != RUECKGABE_ART:
        raise kern.Verweigert("stab_rueckgabe_nur_schnitt", art=str(art)[:32],
                              ersatz=f"Art ziele gibt nur der Gründer: ./firma planung impuls {planung_id} --grund … --art ziele --mensch gruender")
    kern.pflicht(grund=grund)
    if len(grund) > GRUND_MAX:
        raise kern.Verweigert("text_zu_lang:grund", hoechstens=GRUND_MAX)
    import planpruefung  # spät, wie in planung.impuls_mensch
    with kern.transaktion() as db:
        verb_schalter = _schalter_an(db, RUECKGABE)  # unter der Sperre noch einmal
        stand = planung._planung(db, planung_id)
        if stand["status"] not in RUECKGABE_STATUS:
            raise kern.Verweigert("status_falsch", status=stand["status"], erlaubt=list(RUECKGABE_STATUS),
                                  ersatz=f"Nach dem Start gibt nur der Gründer zurück: ./firma planung impuls {planung_id} --grund … --art schnitt --mensch gruender")
        if planpruefung.gilt(db, planung_id):
            planpruefung.impuls_art_pruefen(RUECKGABE_ART)
        kettenfelder.pruefen("stab.rueckgabe", grundlage=verb_schalter, ziel=planung._ziele(db, planung_id))  # S-720 (SV-06, F1, F2)
        impuls_id = planung.impuls(db, planung_id, grund, stab, RUECKGABE_ART, False)
        status = planung._planung(db, planung_id)["status"]
        erloschen = planung._go_vorab_erloeschen(db, planung_id)  # S-711 (b): wie nach jedem Impuls
        kern.nachweis("stab.rueckgabe", {"planung": planung_id, "impuls": impuls_id, "art": RUECKGABE_ART, "status": status, "schalter": verb_schalter,
                                         "grund_sha256": _sha256(grund)}, db=db)
    return {"id": planung_id, "status": status, "impuls": impuls_id, "schalter": verb_schalter, **erloschen}


@kern.antwortet
def epic_anlegen(parent, was, fuer_wen, wozu, konsequenz, qualitaet, kriterien, architektenweg=False):
    """G6 (3.8): Der Stab legt ein Epic unter einem gültigen Ziel an, sofort bereit, über die Anlage aus S-693 (`backlog._epic_einfuegen`). Weigert
    `nur_stab`, `stab_verb_aus`, `pflichtfeld_leer:<feld>`, `ohne_kriterien`, `parent_nicht_gueltig`, sonst wie `backlog._kriterium_einfuegen`."""
    stab, _ = _vorab(EPIC_ANLEGEN, architektenweg)
    kern.pflicht(was=was, fuer_wen=fuer_wen, wozu=wozu, konsequenz=konsequenz, qualitaet=qualitaet)
    if not kriterien:
        raise kern.Verweigert("ohne_kriterien")
    with kern.transaktion() as db:
        verb_schalter = _schalter_an(db, EPIC_ANLEGEN)
        kettenfelder.pruefen("stab.epic_anlegen", grundlage=verb_schalter, ziel=parent)  # S-720 (SV-06, F1, F2): Ziel ist der parent
        kennung = backlog._epic_einfuegen(db, parent, was, fuer_wen, wozu, konsequenz, qualitaet, kriterien, stab)
        kern.nachweis("stab.epic_anlegen", {"id": kennung, "parent": parent, "schalter": verb_schalter}, db=db)
    return {"id": kennung, "status": "bereit", "schalter": verb_schalter}


@kern.antwortet
def zweites_auge(kennung, ergebnis, architektenweg=False):
    """G7 (2.8, A2 c): Der Stab gibt als andere Rolle das zweite Auge, nach der Regel aus S-693, in beiden Fällen des Inventars:
    - `DL-n`: Er beendet einen Vier-Augen-Durchlauf ohne Freigabe eines Menschen (`_auge_durchlauf`).
    - `N-n` (S-725 Nachbesserung, Befund 1): Er bestätigt eine offene Nachricht mit einem Code der Decke `decke`, die ein Agent an einen Menschen gesendet hat
      (`bus.code_senden` an einen Agenten verweigert `decke_mensch_entscheidet`, darum liegt der Schritt dort beim Gründer), und schließt sie (`_auge_code`).
    Weigert `nur_stab`, `stab_verb_aus`, `pflichtfeld_leer:ergebnis`; beim Durchlauf `durchlauf_unbekannt`, `bereits_beendet`, `kein_vier_augen_prozess`;
    bei der Nachricht `nachricht_unbekannt`, `kein_decke_code`, `decke_nicht_beim_menschen`, `bereits_erledigt`, `nachricht_ohne_journal`; in beiden
    `vier_augen_selbst` (der Stab hat gestartet oder gesendet), `zieltor_mensch_entscheidet` (Prozess oder Code auf der Zieltor-Liste, oder die Liste fehlt,
    ist leer oder unlesbar), `rollentrennung_gleiche_rolle`."""
    stab, _ = _vorab(ZWEITES_AUGE, architektenweg)
    kern.pflicht(ergebnis=ergebnis)
    m = kern.modell()
    with kern.transaktion() as db:
        verb_schalter = _schalter_an(db, ZWEITES_AUGE)
        auge = _auge_code if str(kennung).startswith(NACHRICHT_PRAEFIX) else _auge_durchlauf
        daten = auge(db, kennung, ergebnis, stab, verb_schalter, m)
        kern.nachweis("stab.zweites_auge", daten, db=db)
    return {k: daten[k] for k in ZWEITES_AUGE_ANTWORT if k in daten}


NACHRICHT_PRAEFIX = "N-"  # Kennung einer Nachricht (`bus._einfuegen`); jede andere Kennung ist ein Durchlauf
ZWEITES_AUGE_ANTWORT = ("id", "art", "code", "tokens", "kosten_usd", "rollentrennung", "antworten")
# S-725 Nachbesserung (Befund 3): Das Ergebnis des zweiten Auges an einer Nachricht geht als Kenntnis (weckt nicht, `bus.nur_kenntnis`) an den Absender und an
# den Menschen, bei dem die Nachricht lag; dort steht der Text im Eingang. Die Kette trägt weiter nur die Prüfsumme.
ANTWORT_CODE = "info.share"


def _antwort_text(nachricht_id, code, ergebnis):
    return f"Zweites Auge des Stabs zu {nachricht_id} ({code}): {ergebnis}"


def _auge_durchlauf(db, durchlauf_id, ergebnis, stab, verb_schalter, m):
    """Der Fall Vier-Augen-Prozess (`prozesse.durchlauf_ende`). Liefert die Daten des Nachweises."""
    lauf = db.execute("SELECT * FROM durchlaeufe WHERE id = ?", (durchlauf_id,)).fetchone()
    if lauf is None:
        raise kern.Verweigert("durchlauf_unbekannt")
    if lauf["ende"]:
        raise kern.Verweigert("bereits_beendet")
    prozess = db.execute("SELECT vier_augen FROM prozesse WHERE id = ? AND version = ?", (lauf["prozess"], lauf["prozess_version"])).fetchone()
    if prozess is None or not prozess["vier_augen"]:
        raise kern.Verweigert("kein_vier_augen_prozess", ersatz="Einen Durchlauf ohne Vier-Augen-Prinzip beendet der Beteiligte mit durchlauf_ende.")
    if lauf["gestartet_von"] == stab:
        raise kern.Verweigert("vier_augen_selbst")
    kettenfelder.pruefen("stab.zweites_auge", grundlage=verb_schalter, ziel=kettenfelder.ziel_des_durchlaufs(db, lauf))  # S-720 (SV-06, F1, F2)
    rollentrennung = prozesse.rollentrennung_pruefen(lauf["prozess"], lauf["gestartet_von"], stab, verb_schalter, m)
    tokens, kosten = prozesse.beenden(db, lauf, stab, ergebnis)
    return {"id": durchlauf_id, "prozess": lauf["prozess"], "tokens": tokens, "kosten_usd": kosten, "rollentrennung": rollentrennung}


def _auge_code(db, nachricht_id, ergebnis, stab, verb_schalter, m):
    """Der Fall Code mit Decke `decke` (`bus.code_senden`, `decke_mensch_entscheidet`): eine offene Nachricht an Gruender oder das Sparring mit einem Code, dessen
    Decke beim Senden `decke` war (Spalte `decke` der Nachricht, wie `bus.erledigen`; der Katalog kann sich seither geändert haben). Zieltor ist hier der
    Code (Liste `codes` aus S-693), erster ist der Absender. Der Stab schließt die Nachricht wie `bus.erledigen_mensch` mit MITWISSEN. Das Ergebnis geht als
    Kenntnis (ANTWORT_CODE, Vorgang der Nachricht, Marke extern geerbt) an den Absender und an den Menschen, bei dem die Nachricht lag (Befund 3); in der Kette
    steht es nur als sha256. Liefert die Daten des Nachweises."""
    import bus  # spät: bus importiert über retro und tickets weitere Plattformmodule
    import buchung
    zeile = db.execute("SELECT * FROM nachrichten WHERE id = ?", (nachricht_id,)).fetchone()
    if zeile is None:
        raise kern.Verweigert("nachricht_unbekannt")
    if zeile["decke"] != "decke":
        raise kern.Verweigert("kein_decke_code", code=str(zeile["code"])[:64], ersatz="Nur ein Code mit der Decke decke braucht ein zweites Auge.")
    if zeile["an"] not in kern.MENSCHEN:
        raise kern.Verweigert("decke_nicht_beim_menschen", ersatz="Nur eine Nachricht, die beim Gründer oder beim Sparring liegt, bestätigt der Stab.")
    bus.journal_pruefen(db, nachricht_id)
    if zeile["status"] != "offen":
        raise kern.Verweigert("bereits_erledigt")
    if zeile["von"] == stab:
        raise kern.Verweigert("vier_augen_selbst")
    ziel = buchung.ziel_von(db, bus.gegenstand(db, zeile["vorgang"])) or kettenfelder.OHNE_ZIEL  # F2: wie beim Durchlauf über den Gegenstand
    kettenfelder.pruefen("stab.zweites_auge", grundlage=verb_schalter, ziel=ziel)  # S-720 (SV-06, F1, F2)
    rollentrennung = prozesse.rollentrennung_pruefen(zeile["code"], zeile["von"], stab, verb_schalter, m)
    db.execute("UPDATE nachrichten SET status = 'erledigt', erledigt_code = ?, erledigt_ts = ? WHERE id = ? AND status = 'offen'",
               (bus.MITWISSEN, kern.jetzt_iso(), nachricht_id))
    text = _antwort_text(nachricht_id, zeile["code"], ergebnis)
    antworten = [bus.systemnachricht(db, stab, empfaenger, ANTWORT_CODE, zeile["vorgang"], text, extern=bool(zeile["extern"]))
                 for empfaenger in (zeile["von"], zeile["an"]) if empfaenger in m["agents"] or empfaenger in kern.MENSCHEN]  # ein Absender der Plattform liest nicht
    return {"id": nachricht_id, "art": "code", "code": zeile["code"], "vorgang": zeile["vorgang"], "an": zeile["an"], "abschluss": bus.MITWISSEN,
            "ergebnis_sha256": _sha256(ergebnis), "rollentrennung": rollentrennung, "antworten": antworten}


def _schalten(mensch, verb, grund, stand, art):
    """Nur der Gründer im eigenen Terminal (`nur_gruender_terminal` vor jeder anderen Prüfung), mit Grund; der Grund steht nur in der Tabelle, die Kette
    trägt sha256. Weigert `schalter_unbekannt`, `pflichtfeld_leer:grund`, `text_zu_lang:grund`, beim Einschalten von zweites_auge `zieltore_leer`."""
    handlung_weg.nur_gruender_terminal(mensch, art)
    akteur = kern.mensch_pruefen(mensch)
    if verb not in VERBEN:
        raise kern.Verweigert("schalter_unbekannt", erlaubt=list(VERBEN))
    if not isinstance(grund, str) or not grund.strip():
        raise kern.Verweigert("pflichtfeld_leer:grund")
    if len(grund) > GRUND_MAX:
        raise kern.Verweigert("text_zu_lang:grund", hoechstens=GRUND_MAX)
    if stand == AN and verb == ZWEITES_AUGE and prozesse.zieltore() is None:
        raise kern.Verweigert("zieltore_leer", ersatz="Erst die Zieltor-Liste füllen (prozesse.zieltore_setzen_mensch), dann einschalten.")
    with kern.transaktion() as db:
        kennung = kern.neue_id(db, SCHALTER_PRAEFIX)
        db.execute("INSERT INTO stab_verb_schalter (id, verb, stand, grund, mensch, ts) VALUES (?, ?, ?, ?, ?, ?)",
                   (kennung, verb, stand, grund, mensch, kern.jetzt_iso()))
        kern.nachweis(art, {"id": kennung, "verb": verb, "stand": stand, "grund_sha256": _sha256(grund)}, akteur=akteur, db=db)
    return {"id": kennung, "verb": verb, "stand": stand}


@kern.antwortet
def einschalten_mensch(mensch, verb, grund):
    """`./firma stab schalten <Verb> an --grund … --mensch gruender`, nur der Gründer im eigenen Terminal."""
    return _schalten(mensch, verb, grund, AN, "stab.verb_einschalten")


@kern.antwortet
def ausschalten_mensch(mensch, verb, grund):
    """`./firma stab schalten <Verb> aus --grund … --mensch gruender`, auf demselben Weg: der Widerruf jedes Verbs."""
    return _schalten(mensch, verb, grund, AUS, "stab.verb_ausschalten")
