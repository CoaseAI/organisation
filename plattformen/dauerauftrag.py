"""Der eigene Weg des Architekten an der CLI (0.14.0, Baustein 2, Teil K2) und der Datensatz Dauerauftrag.

Die Session des Architekten läuft in Claude Code außerhalb der Firma: ohne COASE_AGENT, COASE_RUN und COASE_SITZUNG, aber mit CLAUDECODE. Bis 0.13.0 hat er über
einen Wrapper als `mensch:gruender` gehandelt; seit Teil K1 verweigert die Plattform das. Mit `--als architekt` handelt er unter `unternehmensarchitekt` für
`mensch:gruender`, und jeder Aufruf nennt genau eine Grundlage:

- `--dauerauftrag DA-n`: ein Datensatz, den Gruender im eigenen Terminal erteilt hat (Positivliste der Handlungen, Beginn, Ende oder offen, Widerruf).
  In der Kette steht `herkunft: dauerauftrag:DA-n`, `auftrag: {art: dauerauftrag, id}`.
- `--chat-klausel "<Satz>" --chat-zeit <ISO> --chat-sitzung <Kennung>`: Gruenders Wort im Chat. In der Kette steht `herkunft: chat` und
  `auftrag: {art: chat, sitzung, zeit, klausel, sha256}`. Nur der Anweisungssatz, höchstens KLAUSEL_MAX Zeichen, nie die ganze Nachricht.

Die Plattform kann den Chat nicht prüfen, und sie kann nicht beweisen, dass der Aufrufer der Architekt ist: `beleg` ist deshalb `umgebung`. Die Kontrolle ist das
Tagesprotokoll an Gruender (`takt._aussen_protokoll`). Bei Gruender bleiben immer die Handlungen „nur Terminal“ der Tabelle E-16, darunter einen Dauerauftrag erteilen
oder widerrufen (`kern.nur_gruender_terminal`); einen go-Schritt beginnt der Weg des Architekten nie (X6, `aussen._architekt_weg`).
Checked by: `als_architekt`, `kern.mensch_pruefen`, `kern.nur_gruender_terminal`; tests/test_architektweg.py.
"""
import decimal
import hashlib
import json
import math
import os
import re

import fachtabellen
import handlung_weg
import kern
import mandatsblock
import profile
import sicherung
import vollmacht as vollmacht_weg

ARCHITEKT = "unternehmensarchitekt"
ALS = ("architekt",)
KLAUSEL_MAX = 200
# Nachprüfung 0.14.0, R1-9: Das Fenster für --chat-zeit, gemessen an der Uhr dieses Rechners. Außerhalb REFUSED `chat_zeit_ungueltig` (mit `grenze`).
CHAT_VORLAUF_MIN = 5  # Minuten: so weit darf --chat-zeit in der Zukunft liegen (Uhren zweier Rechner gehen nie ganz gleich)
CHAT_ALTER_MAX_H = 24  # Stunden: so alt darf Gruenders Wort höchstens sein; ein älteres Wort braucht eine neue Bestätigung im Chat oder einen Dauerauftrag
SITZUNG_FORM = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,79}")
KENNUNG_FORM = re.compile(r"DA-[1-9][0-9]{0,8}")
FIRMA_VARIABLEN = ("COASE_AGENT", "COASE_RUN", "COASE_SITZUNG")
# Handlungen der CLI heißen `<befehl>` oder `<befehl>.<aktion>`. Was ein Dauerauftrag tragen kann, ist diese Positivliste (Eintrag 058, Punkt 6: Außenschritte der
# Arten werkzeug, messung, review und probe bedienen; Stories fortsetzen; Stories verwerfen, wenn neu geplant wird). Alles andere braucht je Handlung Gruenders Wort.
# Unter einem Dauerauftrag gelten dazu die Grenzen im Code: bei Außenschritten `aussen._mandat_pruefen` (vier Arten, nie Merge, Go, Budget), beim Verwerfen nur Stories.
HANDLUNGEN = ("aussen.beginnen", "aussen.abschliessen", "aussen.ablehnen", "story.fortsetzen", "verwerfen", "story.entsperren", "feature.verwerfen")
# S-467 (E1 des Gründers 03.12.): `story.entsperren` steht in der Positivliste, erteilt ist kein Dauerauftrag damit. Wirkung nur mit dem Schalter des Gründers
# (`backlog.entsperren_an`); ausgeschaltet verweigert `backlog.story_entsperren` jeden Aufrufer, auch unter einem Dauerauftrag mit dieser Handlung.
# S-693 (Z-38 A-k6, k6-Epic): Ein Feature bei Neuplanung verwerfen ist eine eigene Kennung, nicht `verwerfen`, sonst deckte ein schon erteilter Dauerauftrag
# das neue Recht still mit. Sie wirkt nur bei eingeschaltetem Schalter `prozesse.FEATURE_VERWERFEN_ARCHITEKT` (`backlog._feature_verwerfen_architekt`);
# der Aufruf an der CLI braucht dazu wie bisher `verwerfen` im Umfang. HANDLUNGEN bleibt ein Literal (`operator/werkzeuge/messregeln.py` liest es so).
FEATURE_VERWERFEN = "feature.verwerfen"
# Bleibt bei Gruender im eigenen Terminal, auch mit Wort im Chat. Der go-Schritt hängt an der Art des Außenschritts und steht in `aussen._beginnen`.
NUR_TERMINAL = ("dauerauftrag.erteilen", "dauerauftrag.widerrufen", "stab", "architekt", "freigabe",  # freigabe ohne Aktion ist der Dialog am Terminal
                "planung.go-vorab", *handlung_weg.CLI_NUR_TERMINAL)  # VZ-1a: dazu jede Handlung „nur Terminal“ der Tabelle E-16. Ein Go vorab setzen ist ein Go nach X6 und bleibt bei Gruender im Terminal (Richtung Gruender 14.11.: „Go … gibst nur du im eigenen Terminal“); widerrufen geht auch auf sein Wort im Chat
# 0.16.6, Teil 3 (Richtung Gruender 16.11.): Dauerauftrag der Art „Planfreigabe bis Betrag“. Sein Umfang ist allein PLANFREIGABE, dazu eine Einheit und ein
# Höchstbetrag in USD (Tabelle `dauerauftrag_planfreigabe`). Er trägt nur die Erteilung einer offenen Freigabe der Art planung und nur, wenn `planfreigabe_pruefen`
# alle drei Bedingungen erfüllt sieht; jede fehlende Zahl verweigert. Ein Dauerauftrag der bisherigen Art trägt PLANFREIGABE nie (nicht in HANDLUNGEN).
# Checked by: `erteilen_mensch`, `_dauerauftrag_pruefen`, `planfreigabe_pruefen`, `freigabe.erteilen`; tests/test_wochenbudget.py.
PLANFREIGABE = "freigabe.erteilen"
PLANFREIGABE_AKTEUR = "Gruender"  # D17: wer eine Planfreigabe unter Dauerauftrag prüft und zurücknimmt
ERSATZ_CHAT = "Mit Gruenders Wort im Chat: --als architekt --chat-klausel \"<Anweisungssatz>\" --chat-zeit <ISO> --chat-sitzung <Kennung>. Sonst Gruender im eigenen Terminal."
# S-477 (Entscheidung E3 des Gründers 03.12.): Hat Gruender einen Dauerauftrag widerrufen, erteilt der Architekt unter Vollmacht keinen, der eine der
# zurückgenommenen Handlungen wieder deckt, bis Gruender selbst im eigenen Terminal einen neuen mit dieser Handlung erteilt hat. Schränkt nur ein, ohne Schalter.
# Checked by: `vom_gruender_zurueckgenommen`, `erteilen_mensch`; tests/test_widerruf.py (WiderrufDesWiderrufs).
WIDERRUF_DES_GRUENDERS = "vollmacht_widerruf_des_gruenders"
ERSATZ_NEU_ERTEILEN = "Gruender erteilt den Dauerauftrag selbst im eigenen Terminal neu: ./firma dauerauftrag erteilen --umfang <Handlungen> --mensch gruender"
GRUENDER = "mensch:gruender"


def _firma_prozess(streng=False):
    """Kommt der Aufruf aus einem Lauf oder einer Sitzung der Firma, auch wenn die Variablen entfernt sind? Vergleicht die Elternkette mit den Prozessen, die der
    Launcher führt (`laeufe/<run>/prozess.json`, `sitzungen_aktiv/<id>.json`). Liefert die Fundstelle oder ''. Eine unlesbare Kette sperrt nicht: Die Variablen
    und der Guard (`firma_als_architekt`) sind die anderen beiden Schranken. `streng` (S-696, Weg der Vollmacht) ist fail-closed: Eine leere oder unlesbare
    Kette und eine unlesbare Marke zählen als Fundstelle."""
    import launcher  # spät, wie in `sicherung.safe_state_pruefen`
    try:
        vorfahren = {pid for pid, _ in kern.elternkette()}
    except Exception:
        vorfahren = set()
    if not vorfahren:
        return "elternkette_unlesbar" if streng else ""
    for muster, art in (("laeufe/*/prozess.json", "lauf"), ("sitzungen_aktiv/*.json", "sitzung")):
        for datei in sorted(kern.laufzeit().glob(muster)):
            try:
                daten = json.loads(datei.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                if streng:
                    return f"marke_unlesbar:{art}"
                continue
            if art == "sitzung" and not launcher.sitzung_lebt(daten):  # Nachprüfung 0.14.0, R4-5: Eine abgerissene Marke sperrt nichts
                continue
            if isinstance(daten, dict) and {daten.get("launcher_pid"), daten.get("kind_pid")} & vorfahren:
                return f"{art}:{daten.get('run') or daten.get('sitzung') or datei.stem}"
    return ""


def _umfang_lesen(zeile):
    try:
        umfang = json.loads(zeile["umfang"])
    except ValueError:
        return []
    return [u for u in umfang if isinstance(u, str)] if isinstance(umfang, list) else []


def _dauerauftrag_pruefen(kennung, handlung):
    """Gilt der Dauerauftrag jetzt, und deckt er die Handlung? Weigert `dauerauftrag_unbekannt`, `dauerauftrag_widerrufen`, `dauerauftrag_noch_nicht`,
    `dauerauftrag_abgelaufen`, `ausserhalb_dauerauftrag` (mit `handlung`, `umfang`, `ersatz`)."""
    if not KENNUNG_FORM.fullmatch(kennung or ""):
        raise kern.Verweigert("dauerauftrag_unbekannt")
    with kern.lesen() as db:
        zeile = db.execute("SELECT * FROM dauerauftraege WHERE id = ?", (kennung,)).fetchone()
    if zeile is None:
        raise kern.Verweigert("dauerauftrag_unbekannt", id=kennung)
    if zeile["widerrufen"]:
        raise kern.Verweigert("dauerauftrag_widerrufen", id=kennung, widerrufen=zeile["widerrufen"])
    jetzt = kern.jetzt()
    if kern.zeit_lesen(zeile["beginn"]) > jetzt:
        raise kern.Verweigert("dauerauftrag_noch_nicht", id=kennung, beginn=zeile["beginn"])
    if zeile["ende"] and kern.zeit_lesen(zeile["ende"]) <= jetzt:
        raise kern.Verweigert("dauerauftrag_abgelaufen", id=kennung, ende=zeile["ende"])
    umfang = _umfang_lesen(zeile)
    with kern.lesen() as db:  # 0.16.6, Teil 3: PLANFREIGABE nur mit der Zeile der Art „Planfreigabe bis Betrag“; die Bedingungen prüft `freigabe.erteilen`
        planfreigabe = db.execute("SELECT 1 FROM dauerauftrag_planfreigabe WHERE id = ?", (kennung,)).fetchone() is not None
    if handlung not in umfang or not (handlung in HANDLUNGEN or (handlung == PLANFREIGABE and planfreigabe)):
        raise kern.Verweigert("ausserhalb_dauerauftrag", id=kennung, handlung=handlung, umfang=umfang, ersatz=ERSATZ_CHAT)
    if handlung in HANDLUNGEN:  # S-479 (SV-24): nur bei eingeschaltetem Schalter des Gründers zusätzlich der Mandatsblock; aus liest ihn nicht.
        # Nachbesserung S-479, Befund 1: Der Block spiegelt HANDLUNGEN und kann PLANFREIGABE nicht enthalten; die Art „Planfreigabe bis Betrag“ prüft
        # weiter allein `planfreigabe_pruefen`, sonst sperrte das Einschalten sie still (ausserhalb_mandatsblock).
        with kern.lesen() as db:
            mandatsblock.pruefen(db, handlung, id=kennung, ersatz=ERSATZ_CHAT)
    return {"art": "dauerauftrag", "id": kennung}


def deckender(db, handlung):
    """S-464: die Kennung des ersten gültigen Dauerauftrags, der die Handlung deckt, sonst ''. Erteilt und ändert nichts. S-479: Bei eingeschaltetem Schalter
    des Mandatsblocks deckt keiner eine Handlung außerhalb des Blocks oder bei ungültigem Block."""
    jetzt = kern.jetzt()
    for zeile in db.execute("SELECT * FROM dauerauftraege ORDER BY rowid"):
        if (not zeile["widerrufen"] and kern.zeit_lesen(zeile["beginn"]) <= jetzt and not (zeile["ende"] and kern.zeit_lesen(zeile["ende"]) <= jetzt)
                and handlung in HANDLUNGEN and handlung in _umfang_lesen(zeile)):
            return zeile["id"] if mandatsblock.gedeckt(db, handlung) else ""
    return ""


def _chat_pruefen(klausel, zeit, sitzung):
    """Der Beleg für Gruenders Wort im Chat. Gespeichert und gehasht wird die bereinigte Klausel, so wie sie in der Kette steht."""
    klausel = " ".join(sicherung.bereinigen(klausel if isinstance(klausel, str) else "").split())
    if not klausel:
        raise kern.Verweigert("chat_klausel_fehlt")
    if len(klausel) > KLAUSEL_MAX:
        raise kern.Verweigert("chat_klausel_zu_lang", laenge=len(klausel), hoechstens=KLAUSEL_MAX)
    if not isinstance(zeit, str) or "T" not in zeit:
        raise kern.Verweigert("chat_zeit_ungueltig")
    wann = kern.zeit_lesen(zeit, "chat_zeit_ungueltig")
    abstand_s = (wann - kern.jetzt()).total_seconds()  # Nachprüfung 0.14.0, R1-9; Checked by: tests/test_kern_identitaet.py (ChatZeit)
    if abstand_s > CHAT_VORLAUF_MIN * 60:
        raise kern.Verweigert("chat_zeit_ungueltig", grenze="zukunft", hoechstens_min=CHAT_VORLAUF_MIN)
    if abstand_s < -CHAT_ALTER_MAX_H * 3600:
        raise kern.Verweigert("chat_zeit_ungueltig", grenze="alter", hoechstens_h=CHAT_ALTER_MAX_H,
                              ersatz="Gruenders Wort neu bestätigen lassen (neue Nachricht im Chat) oder unter einem Dauerauftrag handeln.")
    if not isinstance(sitzung, str) or not SITZUNG_FORM.fullmatch(sitzung):
        raise kern.Verweigert("chat_sitzung_ungueltig")
    return {"art": "chat", "sitzung": sitzung, "zeit": wann.isoformat(timespec="seconds"), "klausel": klausel, "sha256": hashlib.sha256(klausel.encode("utf-8")).hexdigest()}


@kern.antwortet
def als_architekt(handlung, als="architekt", dauerauftrag="", chat_klausel="", chat_zeit="", chat_sitzung="", fuer="gruender", vollmacht=False, grund="",
                  ruecknahme=""):
    """Prüft den Weg `--als architekt` für eine Handlung der CLI und liefert `{kontext}`; die CLI setzt ihn für den Rest des Aufrufs (`kern.kontext_wechseln`).
    Schreibt bei Erfolg nichts. Eine Weigerung steht in der Kette unter dem, der es versucht hat (ein Agent der Firma, sonst `cli`). Reihenfolge:
    `als_unbekannt`; `architekt_nur_ausserhalb_der_firma` (Agentenumgebung der Firma, oder der Aufruf stammt aus einem Lauf oder einer Sitzung);
    `architekt_nur_aus_claude_sitzung` (ohne CLAUDECODE: Am eigenen Terminal handelt Gruender mit --mensch); `architekt_nur_fuer_gruender`; `nur_gruender_terminal`;
    `grundlage_fehlt`, `grundlage_doppelt`; dann der Dauerauftrag oder der Chat-Beleg.
    S-696: `vollmacht` zweigt nach `architekt_nur_fuer_gruender` ab: `architekt_nur_ausserhalb_der_firma` (strenge Prüfung der Prozesse), `grundlage_doppelt`,
    dann `vollmacht.weg`: Es lässt nur die wirksamen Zeilen durch (S-647). S-668: `ruecknahme` gilt nur mit `vollmacht` und hat eine der vier Formen aus
    `vollmacht.ruecknahme_pruefen`. S-667: Beleg (`--beleg`) und Gegenstand der zweiten Stimme sind hier kein Parameter (`test_kein_parameter_schaltet_frei`);
    die CLI legt sie nach dem Weg in den Merker (`vollmacht.zweite_stimme_merken`). Checked by: tests/test_vollmacht.py (Weg), tests/test_vollmacht_weg.py, tests/test_vollmacht_zeilen.py, tests/test_vollmacht_beleg.py."""
    if als not in ALS:
        raise kern.Verweigert("als_unbekannt", erlaubt=list(ALS))
    if kern.agent_umgebung_roh():
        raise kern.Verweigert("architekt_nur_ausserhalb_der_firma", umgebung="COASE_AGENT")
    for variable in FIRMA_VARIABLEN[1:]:
        if os.environ.get(variable):
            raise kern.Verweigert("architekt_nur_ausserhalb_der_firma", umgebung=variable)
    aus = _firma_prozess()
    if aus:
        raise kern.Verweigert("architekt_nur_ausserhalb_der_firma", prozess=aus)
    if not os.environ.get("CLAUDECODE"):
        raise kern.Verweigert("architekt_nur_aus_claude_sitzung", ersatz="Im eigenen Terminal handelt Gruender selbst: --mensch gruender, ohne --als.")
    if fuer != "gruender":
        raise kern.Verweigert("architekt_nur_fuer_gruender")
    if vollmacht:
        aus = _firma_prozess(streng=True)
        if aus:
            raise kern.Verweigert("architekt_nur_ausserhalb_der_firma", prozess=aus)
        if dauerauftrag or chat_klausel or chat_zeit or chat_sitzung:
            raise kern.Verweigert("grundlage_doppelt")
        grundlage = vollmacht_weg.weg(handlung, grund, ruecknahme)  # wirft, wenn die Zeile der Handlung nicht wirksam ist
        return {"kontext": {**_kontext(handlung, "vollmacht", grundlage["auftrag"]), "meldung": grundlage["meldung"]}}
    if handlung in NUR_TERMINAL:
        zeile = handlung_weg.zeile_fuer(handlung)  # S-447: die Zeile von E-16, soweit die Tabelle die Handlung kennt
        raise kern.Verweigert("nur_gruender_terminal", handlung=handlung, **({"zeile": zeile["id"]} if zeile else {}), ersatz=handlung_weg.ERSATZ)
    chat = bool(chat_klausel or chat_zeit or chat_sitzung)
    if not dauerauftrag and not chat:
        raise kern.Verweigert("grundlage_fehlt", ersatz="Genau eine Grundlage je Aufruf: --dauerauftrag DA-n oder --chat-klausel … --chat-zeit … --chat-sitzung …")
    if dauerauftrag and chat:
        raise kern.Verweigert("grundlage_doppelt")
    if dauerauftrag:
        auftrag = _dauerauftrag_pruefen(dauerauftrag, handlung)
        herkunft = f"dauerauftrag:{dauerauftrag}"
    else:
        auftrag = _chat_pruefen(chat_klausel, chat_zeit, chat_sitzung)
        herkunft = "chat"
    return {"kontext": _kontext(handlung, herkunft, auftrag)}


def _kontext(handlung, herkunft, auftrag):
    return {"agent": ARCHITEKT, "art_akteur": "agent", "fuer": "mensch:gruender", "herkunft": herkunft, "beleg": "umgebung", "prozess": kern.prozess_name(),
            "lauf": "", "sitzung": "", "mensch": "", "auftrag": auftrag, "architekt_weg": handlung}


@kern.antwortet
def als_architekt_option_b(handlung, als="architekt", dauerauftrag="", chat_klausel="", chat_zeit="", chat_sitzung="", fuer="gruender", vollmacht=False):
    """S-487 (R-11b, Option b): der Weg `--als architekt --option-b`, nur für `freigabe.erteilen`. Eigene Funktion, damit `als_architekt` und seine Signatur
    unverändert bleiben. Prüft wie der Weg der Vollmacht: `als_unbekannt`, `architekt_nur_ausserhalb_der_firma` (Variable der Firma, oder ein Lauf oder eine
    Sitzung in der Elternkette, streng), `architekt_nur_aus_claude_sitzung`, `architekt_nur_fuer_gruender`; dann `grundlage_doppelt` (zusammen mit Dauerauftrag,
    Chat oder Vollmacht), `option_b_nur_planfreigabe` (andere Handlung) und `option_b_aus` (Schalter des Gründers nicht an). Der Kontext trägt
    `auftrag: {art: option_b, schalter}` und die Herkunft `option_b:<Schalter-ID>`; die Bedingungen prüft `freigabe.erteilen` (`planpruefung.option_b_pruefen`).
    Schreibt bei Erfolg nichts. Checked by: tests/test_s487_option_b.py."""
    import planpruefung  # spät: planpruefung braucht die Kette der Planung
    if als not in ALS:
        raise kern.Verweigert("als_unbekannt", erlaubt=list(ALS))
    if kern.agent_umgebung_roh():
        raise kern.Verweigert("architekt_nur_ausserhalb_der_firma", umgebung="COASE_AGENT")
    for variable in FIRMA_VARIABLEN[1:]:
        if os.environ.get(variable):
            raise kern.Verweigert("architekt_nur_ausserhalb_der_firma", umgebung=variable)
    aus = _firma_prozess(streng=True)
    if aus:
        raise kern.Verweigert("architekt_nur_ausserhalb_der_firma", prozess=aus)
    if not os.environ.get("CLAUDECODE"):
        raise kern.Verweigert("architekt_nur_aus_claude_sitzung", ersatz="Im eigenen Terminal handelt Gruender selbst: --mensch gruender, ohne --als.")
    if fuer != "gruender":
        raise kern.Verweigert("architekt_nur_fuer_gruender")
    if dauerauftrag or chat_klausel or chat_zeit or chat_sitzung or vollmacht:
        raise kern.Verweigert("grundlage_doppelt")
    if handlung != PLANFREIGABE:
        raise kern.Verweigert("option_b_nur_planfreigabe", handlung=str(handlung)[:64])
    with kern.lesen() as db:
        schalter = planpruefung.option_b_schalter(db)
    if schalter is None:
        raise kern.Verweigert("option_b_aus", ersatz="Einschalten nur der Gründer im eigenen Terminal: ./firma planpruefer option-b-einschalten --grund …")
    return {"kontext": _kontext(handlung, f"{planpruefung.OPTION_B}:{schalter}", {"art": planpruefung.OPTION_B, "schalter": schalter})}


@kern.antwortet
def weg_noetig(handlung):
    """Nachprüfung 0.14.0, R1-3: Für Handlungen der CLI, die keinen Menschen prüfen (`cli.OHNE_MENSCH`: stop, takt, sitzung, sichern, bericht, lauf, austausch
    senden und holen, Modellprobe). Aus einer Claude-Session außerhalb der Firma (CLAUDECODE gesetzt, keine Variable der Firma) liefen sie unter `cli` mit
    `fuer: ''`: Niemand stünde in der Kette. Dort REFUSED `als_architekt_noetig`; mit `--als architekt` und einer Grundlage ruft die CLI stattdessen
    `als_architekt`. Am eigenen Terminal, unter launchd und für Agenten der Firma (Variable gesetzt) bleibt alles, wie es war. Schreibt bei Erfolg nichts.
    Geprüft wird die Variable, nicht die Elternkette: Die Kette hinge am Ort, von dem der Takt-Dienst oder ein Test gestartet wurde (OFFEN.md, r1-3)."""
    if os.environ.get("CLAUDECODE") and not kern.agent_umgebung_roh() and not any(os.environ.get(variable) for variable in FIRMA_VARIABLEN[1:]):
        raise kern.Verweigert("als_architekt_noetig", handlung=handlung,
                              ersatz="Aus der Session des Architekten: --als architekt mit --dauerauftrag DA-n oder --chat-klausel … --chat-zeit … --chat-sitzung …. "
                                     "Sonst Gruender im eigenen Terminal.")
    return {}


# S-444 (H-49, Z-38 A-k5): Diese Befehle prüfen die Rolle auch in der Plattform, nicht nur im Guard, mit derselben Grenze wie er. `starten`: ein Profil mit
# `profile.darf_starten`; `stab`: nur der Stab; `mensch`: kein Agent der Firma.
ROLLEN_HANDLUNGEN = {"stop": "starten", "takt": "starten", "sichern": "mensch", "austausch.senden": "stab", "austausch.holen": "stab"}
ROLLEN_MANDAT = {"starten": "nur Rollen, die starten dürfen", "stab": "nur der Stab", "mensch": "kein Agent der Firma"}


@kern.antwortet
def rolle_pruefen(handlung):
    """`stop`, `sichern`, `takt` und `austausch` (senden, holen) prüfen die Rolle. Ohne Variable der Firma (eigenes Terminal, launchd) und auf dem Weg des
    Architekten (Grundlage schon geprüft, `als_architekt`) bleibt alles, wie es war. Mit einer Variable der Firma braucht es eine bekannte Rolle mit dem
    Recht: sonst REFUSED `rolle_fehlt` mit `verb` und `mandat`, auch ohne COASE_AGENT (nur COASE_RUN oder COASE_SITZUNG). Eine unbekannte Kennung verweigert
    `unbekannte_identitaet`. Die CLI kann nicht beweisen, wer aufruft (`beleg: umgebung`). Schreibt bei Erfolg nichts.
    Checked by: tests/test_mandat_verben.py (Rollen)."""
    art = ROLLEN_HANDLUNGEN.get(handlung)
    if art is None or kern.architekt_auftrag() or not (kern.agent_umgebung_roh() or any(os.environ.get(v) for v in FIRMA_VARIABLEN[1:])):
        return {}
    nein = {"verb": handlung, "mandat": ROLLEN_MANDAT[art]}
    if not kern.agent_umgebung_roh():
        raise kern.Verweigert("rolle_fehlt", **nein)
    wer = kern.agent_id()  # ein reservierter Name verweigert hier `identitaet_reserviert`
    daten = kern.agent(wer)
    if art == "stab":
        darf = kern.ist_stab(wer)
    elif art == "starten":
        name = kern.profil_von(daten)
        darf = name in profile.PROFILE and profile.darf_starten(name)
    else:
        darf = False
    if not darf:
        raise kern.Verweigert("rolle_fehlt", **nein)
    return {}


# --- Der Datensatz: erteilen und widerrufen nur Gruender im eigenen Terminal ----------

def _nur_gruender(mensch, handlung):
    if vollmacht_weg.auftrag():
        vollmacht_weg.zeile_pruefen(handlung)  # S-697: nur auf einer wirksamen Zeile
    else:
        kern.nur_gruender_terminal()
    akteur = kern.mensch_pruefen(mensch)
    if mensch != "gruender":
        raise kern.Verweigert("nur_gruender")
    return akteur


def _zeile(zeile, planfreigabe=None):
    return {"id": zeile["id"], "umfang": _umfang_lesen(zeile), "von": zeile["von"], "beginn": zeile["beginn"], "ende": zeile["ende"], "notiz": zeile["notiz"],
            "erteilt": zeile["erteilt"], "widerrufen": zeile["widerrufen"], "widerruf_von": zeile["widerruf_von"], "widerruf_grund": zeile["widerruf_grund"],
            **({"planfreigabe": {"einheit": planfreigabe["einheit"], "hoechst_usd": planfreigabe["hoechst_usd"]}} if planfreigabe else {})}


def vom_gruender_zurueckgenommen(db, umfang):
    """S-477 (E3): die Handlungen aus `umfang`, die Gruender mit dem Widerruf eines Dauerauftrags zurückgenommen und seitdem nicht selbst im eigenen Terminal
    neu erteilt hat, in der Reihenfolge von `umfang`. Ein Widerruf zählt als der des Gründers, wenn `widerruf_von` gruender ist und kein Agent ihn ausgeführt hat
    (`widerruf_akteur` mensch:gruender oder leer im Bestand: fail-closed); der Widerruf des Architekten unter Vollmacht zählt nicht. Dazu zählt auch das
    Erlöschen durch `./firma vollmacht widerrufen` (`vollmacht.widerrufen_mensch`, Grund „Vollmacht widerrufen“): Das ist der Widerruf der Grundlage durch
    Gruender, und `vollmacht setzen` erteilt keinen Dauerauftrag neu; die Sperre bleibt also auch nach dem Wiedersetzen der Vollmacht. Neu erteilt hat Gruender nur
    mit einer eigenen Zeile (`akteur` mensch:gruender), die er nicht selbst widerrufen hat und die nicht vor dem letzten Widerruf erteilt wurde; eine ältere,
    noch gültige Zeile hebt die Sperre nicht auf.
    Checked by: tests/test_widerruf.py (WiderrufDesWiderrufs, auch test_s477_befund_*)."""
    zeilen = db.execute("SELECT * FROM dauerauftraege ORDER BY rowid").fetchall()

    def vom_gruender(zeile):
        return bool(zeile["widerrufen"]) and zeile["widerruf_von"] == "gruender" and (zeile["widerruf_akteur"] or "") in ("", GRUENDER)

    zurueck = []
    for handlung in umfang:
        widerrufe = [kern.zeit_lesen(z["widerrufen"]) for z in zeilen if vom_gruender(z) and handlung in _umfang_lesen(z)]
        if not widerrufe:
            continue
        zuletzt = max(widerrufe)
        if not any(z["akteur"] == GRUENDER and not vom_gruender(z) and handlung in _umfang_lesen(z) and kern.zeit_lesen(z["erteilt"]) >= zuletzt
                   for z in zeilen):
            zurueck.append(handlung)
    return zurueck


def _planfreigabe_daten(umfang, einheit, hoechst_usd):
    """0.16.6, Teil 3: Ist das ein Dauerauftrag „Planfreigabe bis Betrag“? Dann {einheit, hoechst_usd}, sonst None. Weigert `planfreigabe_allein` (PLANFREIGABE
    mit anderen Handlungen), `planfreigabe_ohne_umfang` (Einheit oder Höchstbetrag ohne PLANFREIGABE), `planfreigabe_einheit_fehlt`, `einheit_unbekannt`,
    `planfreigabe_hoechstbetrag_ungueltig` (fehlt, keine endliche Zahl oder nicht über 0)."""
    if PLANFREIGABE not in umfang:
        if einheit or hoechst_usd is not None:
            raise kern.Verweigert("planfreigabe_ohne_umfang", erwartet=f"--umfang {PLANFREIGABE} --einheit <Einheit> --hoechstens-usd <usd>")
        return None
    if list(umfang) != [PLANFREIGABE]:
        raise kern.Verweigert("planfreigabe_allein", erwartet=f"--umfang {PLANFREIGABE} allein; andere Handlungen in einem eigenen Dauerauftrag")
    if not einheit:
        raise kern.Verweigert("planfreigabe_einheit_fehlt")
    m = kern.modell()
    if einheit not in m["units"]:
        raise kern.Verweigert("einheit_unbekannt", id=einheit, erlaubt=sorted(m["units"]))
    if isinstance(hoechst_usd, bool) or not isinstance(hoechst_usd, (int, float)) or not math.isfinite(hoechst_usd) or hoechst_usd <= 0:
        raise kern.Verweigert("planfreigabe_hoechstbetrag_ungueltig")
    return {"einheit": einheit, "hoechst_usd": float(hoechst_usd)}


@kern.antwortet
def erteilen_mensch(mensch, umfang, beginn="", ende="", notiz="", einheit="", hoechst_usd=None):
    """Gruender erteilt dem Architekten einen Dauerauftrag DA-n, nur im eigenen Terminal (`beleg: tty`). `umfang`: Liste von Handlungen aus HANDLUNGEN, mindestens
    eine. `beginn` leer heißt jetzt, `ende` leer heißt offen. Die Notiz steht nur in der Tabelle. Weigert `umfang_fehlt`, `umfang_unbekannt` (mit `unbekannt`,
    `erlaubt`), `beginn_ungueltig`, `ende_ungueltig`, `ende_vor_beginn`. 0.16.6, Teil 3: `umfang` allein PLANFREIGABE mit `einheit` und `hoechst_usd` ist die
    Art „Planfreigabe bis Betrag“ (`_planfreigabe_daten`)."""
    akteur = _nur_gruender(mensch, "dauerauftrag.erteilen")
    erlaubt = [*HANDLUNGEN, PLANFREIGABE]
    if vollmacht_weg.auftrag() and isinstance(umfang, (list, tuple)):  # S-697: unter Vollmacht nie eine Handlung nur Terminal oder eine Ausnahme
        gebunden = [str(u)[:64] for u in umfang if u == PLANFREIGABE or u in NUR_TERMINAL or u in vollmacht_weg.AUSNAHME_HANDLUNGEN]
        if gebunden:
            raise kern.Verweigert("vollmacht_dauerauftrag_nur_terminal", handlungen=gebunden)
    if not isinstance(umfang, (list, tuple)) or not umfang:
        raise kern.Verweigert("umfang_fehlt", erlaubt=erlaubt)
    unbekannt = [u for u in umfang if u not in erlaubt]
    if unbekannt:
        raise kern.Verweigert("umfang_unbekannt", unbekannt=[str(u)[:64] for u in unbekannt], erlaubt=erlaubt)
    umfang = [h for h in erlaubt if h in umfang]
    planfreigabe = _planfreigabe_daten(umfang, einheit, hoechst_usd)
    jetzt = kern.jetzt_iso()
    von = kern.zeit_lesen(beginn, "beginn_ungueltig").isoformat(timespec="seconds") if beginn else jetzt
    bis = kern.zeit_lesen(ende, "ende_ungueltig").isoformat(timespec="seconds") if ende else ""
    if bis and kern.zeit_lesen(bis) <= kern.zeit_lesen(von):
        raise kern.Verweigert("ende_vor_beginn")
    with kern.transaktion() as db:
        if vollmacht_weg.auftrag():  # S-477 (E3): kein Agent widerruft den Widerruf des Gründers
            zurueck = vom_gruender_zurueckgenommen(db, umfang)
            if zurueck:
                raise kern.Verweigert(WIDERRUF_DES_GRUENDERS, handlungen=zurueck, ersatz=ERSATZ_NEU_ERTEILEN)
        kennung = kern.neue_id(db, "DA")
        db.execute("INSERT INTO dauerauftraege (id, umfang, von, beginn, ende, notiz, erteilt, akteur, herkunft) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                   (kennung, json.dumps(umfang), mensch, von, bis, sicherung.bereinigen(notiz or ""), jetzt,
                    fachtabellen.akteur("dauerauftraege", "akteur", "dauerauftrag.erteilen"),
                    fachtabellen.herkunft("dauerauftraege", "herkunft", "dauerauftrag.erteilen")))
        if planfreigabe:
            db.execute("INSERT INTO dauerauftrag_planfreigabe (id, einheit, hoechst_usd) VALUES (?, ?, ?)", (kennung, planfreigabe["einheit"], planfreigabe["hoechst_usd"]))
        zusatz = {"planfreigabe": planfreigabe} if planfreigabe else {}
        kern.nachweis("dauerauftrag.erteilen", {"id": kennung, "an": ARCHITEKT, "umfang": umfang, "beginn": von, "ende": bis, **zusatz}, akteur=akteur, db=db)
    return {"id": kennung, "umfang": umfang, "beginn": von, "ende": bis, **zusatz}


@kern.antwortet
def widerrufen_mensch(mensch, kennung, grund=""):
    """Gruender widerruft einen Dauerauftrag, nur im eigenen Terminal. Der Grund steht nur in der Tabelle. Ab dann verweigert `als_architekt` ihn."""
    akteur = _nur_gruender(mensch, "dauerauftrag.widerrufen")
    kern.pflicht(grund=grund)
    with kern.transaktion() as db:
        zeile = db.execute("SELECT * FROM dauerauftraege WHERE id = ?", (kennung,)).fetchone()
        if zeile is None:
            raise kern.Verweigert("dauerauftrag_unbekannt")
        if zeile["widerrufen"]:
            raise kern.Verweigert("dauerauftrag_widerrufen", widerrufen=zeile["widerrufen"])
        jetzt = kern.jetzt_iso()
        db.execute("UPDATE dauerauftraege SET widerrufen = ?, widerruf_von = ?, widerruf_grund = ?, widerruf_akteur = ?, widerruf_herkunft = ? WHERE id = ?",
                   (jetzt, mensch, sicherung.bereinigen(grund), fachtabellen.akteur("dauerauftraege", "widerruf_akteur", "dauerauftrag.widerrufen"),
                    fachtabellen.herkunft("dauerauftraege", "widerruf_herkunft", "dauerauftrag.widerrufen"), kennung))
        kern.nachweis("dauerauftrag.widerrufen", {"id": kennung, "an": ARCHITEKT}, akteur=akteur, db=db)
    return {"id": kennung, "widerrufen": jetzt}


@kern.antwortet
def liste_mensch(kennung=""):
    """Alle Daueraufträge oder einer, mit `gilt` (jetzt). Nur lesen."""
    with kern.lesen() as db:
        zeilen = db.execute("SELECT * FROM dauerauftraege WHERE (? = '' OR id = ?) ORDER BY rowid", (kennung, kennung)).fetchall()
        planfreigaben = {z["id"]: z for z in db.execute("SELECT * FROM dauerauftrag_planfreigabe")}
    if kennung and not zeilen:
        raise kern.Verweigert("dauerauftrag_unbekannt")
    jetzt = kern.jetzt()
    return {"dauerauftraege": [{**_zeile(z, planfreigaben.get(z["id"])),
                                "gilt": not z["widerrufen"] and kern.zeit_lesen(z["beginn"]) <= jetzt and (not z["ende"] or kern.zeit_lesen(z["ende"]) > jetzt)}
                               for z in zeilen]}


# --- 0.16.6, Teil 3: Planfreigabe bis Betrag ---------------------------------------------------------------------------------

def planfreigabe_pruefen(db, kennung, freigabe):
    """Darf der Architekt unter dem Dauerauftrag `kennung` die Freigabe `freigabe` (Zeile aus `freigaben`) erteilen? In der offenen Transaktion von
    `freigabe.erteilen`, vor der Wirkung. Liefert die Rechnung für Kette und Tabelle, sonst REFUSED, und jede fehlende Zahl verweigert:
    - Art: nur ein Dauerauftrag der Art „Planfreigabe bis Betrag“ (`ausserhalb_dauerauftrag`), nur eine offene Freigabe der Art planung
      (`dauerauftrag_nur_planfreigabe`, `dauerauftrag_nur_offene_freigabe`).
    - 1. Einheit: Gruender hat die Planung mit genau dieser Einheit gestartet (`planungen.einheiten`), jedes Feature, das nicht verworfen ist, gehört ihr, jedes
      seiner Teams ebenso, und jedes Ziel hat mindestens ein solches Feature (`planfreigabe_fremde_einheit` mit `befund`).
    - 2. Betrag: Summe der Zielbudgets dieser Planung über alle Töpfe in EUR, umgerechnet mit dem Kurs der Konfiguration (`controlling.kurs`, EUR je USD) und auf
      Cent aufgerundet (Befund 4 der blinden Prüfung: nie unter den genauen Betrag, also nie über den Höchstbetrag); ein Ziel ohne Budget dieser
      Planung, ein Kurs oder eine Summe nicht über 0 verweigern (`planfreigabe_betrag_fehlt`); über dem Höchstbetrag `planfreigabe_ueber_hoechstbetrag`.
    - 3. Wochenbudget: Die Einheit hat eines (`planfreigabe_wochenbudget_fehlt`) und es ist nicht erreicht (`planfreigabe_wochenbudget_erreicht`)."""
    import controlling  # spät: controlling liest über systemblick die Planung
    import planung
    pf = db.execute("SELECT * FROM dauerauftrag_planfreigabe WHERE id = ?", (kennung,)).fetchone()
    da = db.execute("SELECT widerrufen FROM dauerauftraege WHERE id = ?", (kennung,)).fetchone()
    if pf is None or da is None or da["widerrufen"]:
        raise kern.Verweigert("ausserhalb_dauerauftrag", id=kennung, handlung=PLANFREIGABE, ersatz=ERSATZ_CHAT)
    einheit, hoechst = pf["einheit"], pf["hoechst_usd"]
    if freigabe["art"] != "planung":
        raise kern.Verweigert("dauerauftrag_nur_planfreigabe", id=kennung, art=freigabe["art"], ersatz=ERSATZ_CHAT)
    if freigabe["status"] != "offen":
        raise kern.Verweigert("dauerauftrag_nur_offene_freigabe", id=kennung, status=freigabe["status"])
    kennung_planung = json.loads(freigabe["gegenstand"]).get("planung", "")
    zeile = db.execute("SELECT einheiten FROM planungen WHERE id = ?", (kennung_planung,)).fetchone()
    if zeile is None:
        raise kern.Verweigert("planung_unbekannt", planung=kennung_planung)
    m = kern.modell()
    befund = []
    genannt = [e for e in (zeile["einheiten"] or "").split(",") if e]
    if genannt != [einheit]:
        befund.append({"einheiten_der_planung": genannt or "alle"})
    ziele = planung._ziele(db, kennung_planung)
    features = [f for f in planung._features(db, kennung_planung) if f["status"] != "verworfen"]
    for f in features:
        teams = planung._feature_teams(db, f["id"])
        fremd = [t for t in teams if m["teams"].get(t, {}).get("unit") != einheit]
        if f["einheit"] != einheit or fremd:
            befund.append({"feature": f["id"], "einheit": f["einheit"] or "", **({"teams": fremd} if fremd else {})})
    mit_feature = {planung._ziel_von(db, f) for f in features}
    befund += [{"ziel_ohne_feature": z} for z in ziele if z not in mit_feature]
    if befund or not ziele:
        raise kern.Verweigert("planfreigabe_fremde_einheit", id=kennung, einheit=einheit, planung=kennung_planung, befund=befund or [{"ziele": 0}])
    je_ziel, ohne = [], []
    for ziel in ziele:
        betraege = [b for b in (controlling.zielbudget_eur(db, ziel, kennung_planung, topf) for topf in controlling.TOEPFE) if b is not None]
        if not betraege:
            ohne.append(ziel)
        je_ziel.append({"ziel": ziel, "eur": round(sum(betraege), 2)})
    try:
        kurs = controlling.kurs()
    except (KeyError, TypeError, ValueError):
        kurs = None
    summe_eur = round(sum(z["eur"] for z in je_ziel), 2)
    if ohne or kurs is None or not math.isfinite(kurs) or kurs <= 0 or summe_eur <= 0:
        raise kern.Verweigert("planfreigabe_betrag_fehlt", id=kennung, planung=kennung_planung, ziele_ohne_budget=ohne, eur_je_usd=kurs, summe_eur=summe_eur,
                              ersatz=f"Gruender setzt das Zielbudget der Planung: ./firma plan ziel <Z-n> <topf> <eur> --mensch gruender")
    # Dezimal statt float: 55,20 EUR / 0,92 sind genau 60,00 USD; was darüber liegt, wird auf den nächsten Cent aufgerundet und so verweigert.
    betrag_usd = float((decimal.Decimal(str(summe_eur)) / decimal.Decimal(str(kurs))).quantize(decimal.Decimal("0.01"), rounding=decimal.ROUND_CEILING))
    rechnung = {"dauerauftrag": kennung, "planung": kennung_planung, "einheit": einheit, "ziele": je_ziel, "summe_eur": summe_eur, "eur_je_usd": kurs,
                "betrag_usd": betrag_usd, "hoechst_usd": hoechst, "akteur": "gruender"}
    if betrag_usd > hoechst:
        raise kern.Verweigert("planfreigabe_ueber_hoechstbetrag", **rechnung)
    woche = controlling.wochenbudget_stand(db, einheit)
    if woche is None:
        raise kern.Verweigert("planfreigabe_wochenbudget_fehlt", id=kennung, einheit=einheit,
                              ersatz=f"Gruender setzt es: ./firma wochenbudget setzen {einheit} <usd> --mensch gruender")
    rechnung["woche"] = {"woche": woche["woche"], "plan_usd": woche["plan_usd"], "ist_usd": woche["ist_usd"], "rest_usd": woche["rest_usd"]}
    if woche["erreicht"]:
        raise kern.Verweigert("planfreigabe_wochenbudget_erreicht", **rechnung)
    return rechnung
