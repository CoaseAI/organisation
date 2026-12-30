"""CLI `firma`. Aufruf: <python> <firma>/geruest/plattformen/cli.py <befehl>. Exit 0: DECIDED, 1: REFUSED oder Lauf mit Fehler, 2: falscher Aufruf."""
import argparse
import json
import os
import re
import signal
import stat
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import adhoc
import anfrage_eingang
import anfrage_schalter
import anfrage_vertraulich
import antwort_tor
import architekt_lage
import aussen
import austausch
import backlog
import betriebsumgebung
import buchung
import bus
import controlling
import dashboard
import dauerauftrag
import dauerbetrieb
import detail
import dienstleister
import eingriff
import einspielen
import freigabe
import invarianten
import is_alive_waechter
import kern
import kette as kettensicht
import konsequenzautomat
import lagestand
import launcher
import mandatsblock
import mcp_stdio
import messlauf
import messakteur
import nachweis
import p2
import p2_pruefmodell
import p2_werkzeuge
import partner_nachweis
import partner_schalter
import planlinter
import planpruefung
import planung
import profile
import prozesse
import pruefumgebung
import retro
import sicherung
import sitzung
import takt
import tickets
import teilfreigabe
import tokenbericht
import vollmacht
import werkstatt
import werkzeugschritt
import zaehlung
import zielphase
import zielrunden
import zustimmung


VERWORFEN_ZEILEN = 5  # Eintrag 048: so viele Verwerfungen zeigt `./firma status`
AGENT_ALIAS = {"architekt": "unternehmensarchitekt"}  # Eintrag 052: ./firma lauf architekt …
AUSSERHALB_PFADE = 10  # so viele Pfade je Regel zeigt die Freigabezeile einer Version außerhalb des Rahmens
# Nachprüfung 0.14.0, R1-3: Jede Handlung der CLI (`<befehl>` oder `<befehl>.<aktion>`) gehört zu genau einer von drei Klassen.
# LESEND: ändert nichts an der Firma und bleibt für jeden frei (Dashboards und `pruefen` schreiben nur ihren eigenen Eintrag unter dem festen Namen).
# OHNE_MENSCH: handelt, ohne einen Menschen zu prüfen (kein `--mensch`, oder es wird nicht gelesen). Aus einer Claude-Session außerhalb der Firma laufen sie nur
# mit `--als architekt` und einer Grundlage, sonst REFUSED `als_architekt_noetig` (`dauerauftrag.weg_noetig`). Am Terminal, unter launchd und für Agenten der
# Firma ändert sich nichts. Alles andere prüft den Menschen selbst (`kern.mensch_pruefen`) und verweigert dort `nur_mensch_im_eigenen_terminal`.
# Checked by: `_ohne_mensch`, `main`; tests/test_kern_identitaet.py (CliOhneMensch: jede Handlung des Parsers steht in der Tabelle `AUFRUFE` aus
# tests/aufrufe.py und hält ihre Klasse).
LESEND = frozenset({"status", "lage", "stand", "dashboard", "token", "kette", "trace", "pruefen", "zustimmungen", "messlaeufe", "freigabe", "freigabe.liste", "planung.zeigen", "aussen.liste", "aussen.zeigen",
                    "pruefumgebung.zeigen", "k9.liste", "dauerauftrag.liste", "verantwortung", "architekt.lage", "wochenbudget.liste",
                    "umgebung.pruefen",  # U1a (Umzug WSL): liest nur, schreibt auch keinen Nachweis
                    "rechner.zeigen", "dienstleister.liste"})  # S-1495: liest Register und Sperrtabelle; O168: liest laufzeit/konfiguration.json, schreibt bei Erfolg nichts  # `freigabe` ohne Aktion: ohne Terminal die Liste, am Terminal der Dialog, der den Menschen prüft
# S-501: lesende Befehle mit eigenem Eintrag in der Kette (DECIDED). Eine Probe schreibt nichts, darum verweigert sie auch diese vor der ersten Zeile.
MIT_EIGENEM_EINTRAG = frozenset({"dashboard", "pruefen"})
# 0.15.0, Baustein d: `token` liest nur `buchungen` und die Lieferdatei des Architekten.
# Patch 0.16.7, W5: `architekt lage` liest nur (architekt_lage.py); `architekt` ohne Aktion bleibt die Session im eigenen Terminal.
# 0.16.0, Baustein 1: Kennung für ein Element ohne besetzten Verantwortlichen; dieselbe steht im Linter (LR28, `KOMMISSARISCH`), tests/test_verantwortung.py vergleicht.
KOMMISSARISCH = "architekt-kommissarisch"
OHNE_MENSCH = frozenset({"lauf", "takt", "waechter", "sitzung","stop", "sichern", "bericht", "austausch.senden", "austausch.holen",
                         "aussen.arbeitsplatz-abschliessen",  # S-441 (SV-09): prüft keinen Menschen, sondern die Signatur des Arbeitsplatzes
                         "aussen.live-abgleichen",  # S-1036 (K14): liest nur zurück, prüft keinen Menschen
                         "werkstatt.raeumen",  # S-654: entfernt nur saubere Arbeitsbäume abgeschlossener Stories, wie der Takt
                         "story.entsperren"})  # S-467 (Nachbesserung, Befund 3): prüft keinen Menschen; außerhalb der Firma nur mit --als architekt und Dauerauftrag
# S-666 (E7-f2): Handlungen allein für den Stab. Sie prüfen die Rolle selbst und verweigern `nur_stab`, auch auf dem Weg `--als architekt`: `main` prüft
# für sie keine Grundlage des Architekten. Checked by: `main`, `nachweis.pruefvermerk_buchen`; tests/test_pruefvermerk.py, test_kern_identitaet (CliOhneMensch).
NUR_STAB = frozenset({"pruefvermerk.buchen",
                      "stab.rueckgabe", "stab.epic-anlegen", "stab.zweites-auge"})  # S-725 (k5-Stab): die Stab-Verben, ausgeliefert aus (stab_verben.py)
# S-670 (E7-i1): Handlungen allein für den Architekten außerhalb der Firma, ohne Grundlage. Sie prüfen den Weg selbst (`eingriff._nur_architekt`) und
# verweigern ohne `--als architekt` `nur_architekt`: `main` prüft für sie keine Grundlage. Checked by: `main`, `eingriff.melden`; tests/test_eingriff_melden.py,
# test_kern_identitaet (CliOhneMensch).
NUR_ARCHITEKT = frozenset({"eingriff.melden",
                           "produkt.richten"})  # S-723 (k5-Werkzeug): nur im Werkzeugschritt des Architekten (`werkzeugschritt.git_richten`), ausgeliefert aus


def _home_setzen():
    """Ohne COASE_HOME gilt die Firma, in deren geruest/plattformen/ diese Datei liegt."""
    if not os.environ.get("COASE_HOME"):
        firma = Path(__file__).resolve().parents[2]
        if (firma / "laufzeit").is_dir():
            os.environ["COASE_HOME"] = str(firma)


def _ausgeben(antwort):
    print(mcp_stdio.maskieren(kern.antwort_text(antwort)))  # S-892 (P0-3): zentral, nie Rohtext eines Agenten ins Terminal
    return 0 if antwort["status"] == "DECIDED" else 1


# --- Lesen ----------------------------------------------------------------

def lane_kennung():
    """S-O2.1: Kennung der Lane (Umgebung FIRMA_LANE), leer ohne Lane."""
    return os.environ.get("FIRMA_LANE", "")


def _verwerfer(art, kennung, mensch):
    """S-732: wer eine Verwerfung oder Vormerkung ausgeführt hat, für `status`. Auf dem Weg des Architekten er und die Grundlage, sonst `mensch`. Führte der
    Takt eine Vormerkung aus, steht die Grundlage in deren Kettenzeile."""
    zeile = kern.nachweis_zeile(art, kennung)
    vormerkung = (zeile.get("daten") or {}).get("vormerkung", "")
    auftrag = zeile.get("auftrag") or (kern.nachweis_zeile("backlog.verwerfen_vorgemerkt", vormerkung).get("auftrag") if vormerkung else None)
    return kern.zuschreibung_architekt(auftrag) or mensch


def status(a):
    if getattr(a, "liegezeit", False):  # S-1314 (Punkt 6)
        with kern.lesen() as db:
            print(json.dumps(backlog.liegezeit(db), ensure_ascii=False, sort_keys=True))
        return 0
    s = dashboard.stand()
    if getattr(a, "json", False):
        print(json.dumps({"lane": lane_kennung(), "lage": dashboard._ampel(s), "version": s["version"], "stop": bool(s["stop"])}, ensure_ascii=False, sort_keys=True))
        return 0
    print(f"Lage: {dashboard._ampel(s)}")
    with kern.lesen() as db:  # 0.15.0, Baustein d (Spec D1): oben, was bei Gruender liegt, mit Wozu und Danach (lokal)
        punkte = dashboard.bei_dir(db, mit_text=True)
    print(f"Bei dir: {len(punkte) or 'nichts'}")
    for zeile in dashboard.bei_dir_zeilen(punkte, mit_text=True, hoechstens=None):  # S-1742: alle Punkte, je eine Zeile
        print(f"  {zeile}")
    for f in s["fortschritt"]:  # Spec D3: eine Zeile je offenem Ziel
        print(f"Ziel {dashboard.fortschritt_zeile(f)}")
    with kern.lesen() as db:  # 0.16.1, Dashboard Scheibe 2a: nur die Kennzahlen über der Schwelle, mit Akteur; die Tabellen stehen in `./firma lage`
        wochen = dashboard.wochen_liste()
        signale = [dashboard.verhaeltnis_signal(dashboard.verhaeltnis_je_woche(db, wochen)), *dashboard.punkte_signale(dashboard.punkte_je_woche(db, wochen))]
    for sig in (x for x in signale if x["ueber"]):
        print(f"Über der Schwelle: {sig['kennzahl']} (Schwelle: {sig['schwelle']}) · Wer handelt: {sig['akteur']}")
    print(f"Organisation: {s['version']} · Rahmen: {s['rahmen']} · STOP: {'ja' if s['stop'] else 'nein'}")
    print(f"Nachweiskette: {'heil' if s['kette']['ok'] else 'DEFEKT'}, {s['kette']['eintraege']} Einträge")
    print(f"Aktive Läufe: {len(s['aktive_laeufe'])} · Offene Freigaben: {len(s['freigaben'])} · Offene Einwände: {s['einwaende_offen']}")
    if s["aussenschritte"]:  # Eintrag 052
        print("Offene Außenschritte: " + ", ".join(f"{z['id']} ({z['art']}, {z['bezug']}, {z['status']}, für {z['bediener']})" for z in s["aussenschritte"])
              + ". Zeigen: `./firma aussen zeigen <AS-n>`.")
    with kern.lesen() as db:  # Eintrag 052, Teil D: Testsuiten vor einer Zustimmung des Architekten, die der Takt noch ausführt
        offen = [z for z in zustimmung.testlaeufe(db) if z["zustand"] in ("angefordert", "laeuft")]
    if offen:
        print("Tests vor der Zustimmung: " + ", ".join(f"{z['id']} ({z['pruefung']}, {z['commit_hash'][:12]}, {z['zustand']})" for z in offen))
    with kern.lesen() as db:  # Eintrag 054: Messläufe von O1, die der Takt noch ausführt; sie zählen nicht für die Zustimmung
        messen = db.execute("SELECT id, pruefung, story, zustand FROM messlaeufe WHERE zustand IN ('angefordert', 'laeuft') ORDER BY rowid").fetchall()
    if messen:
        print("Messläufe offen: " + ", ".join(f"{z['id']} ({z['pruefung']}, {z['story']}, {z['zustand']})" for z in messen) + ". Zeigen: `./firma messlaeufe`.")
    stehen = takt.ohne_wirkung()  # 0.13.0, Block 1 (e046-9): nur, was noch gilt; Meldemarken in einer eigenen Zeile
    geweckt = [s for s in stehen if not s.startswith(backlog.MELDEMARKEN)]
    gemeldet = [s for s in stehen if s.startswith(backlog.MELDEMARKEN)]
    if geweckt:
        print(f"Geweckt ohne Wirkung, der Takt weckt nicht mehr: {', '.join(geweckt)}")
    if gemeldet:
        print(f"Angehalten und gemeldet, der Takt weckt nicht: {', '.join(gemeldet)}")
    stopps = takt.budget_stopps()
    if stopps:
        print(f"Arbeit wartet, weil Budget fehlt: {', '.join(stopps)}. Budget setzt `./firma plan einheit <Einheit> betrieb <Euro>` oder eine Freigabe.")
    ziele = takt.zielbudget_stopps()
    if ziele:
        print(f"Arbeit wartet, weil das Zielbudget aufgebraucht ist oder für die laufende Planung fehlt: {', '.join(ziele)}. Es zählt nur die Planung des Ziels. "
              "Mehr setzt `./firma plan ziel <Ziel> betrieb <Euro>` (für die laufende Planung des Ziels) oder eine Freigabe.")
    with kern.lesen() as db:  # 0.13.0, Block 7: abgeleitet, kein Status (Ziel bereit, Planung abgeschlossen)
        offen = planung.offen_nach_planung(db)
    if offen:
        print("Offen nach Planung: " + ", ".join(f"{z['ziel']} ({z['planung']})" for z in offen) + ". Entscheiden kann nur ein Mensch: abnehmen "
              "`./firma ziel abnehmen <Ziel> --mensch gruender`, nachplanen `./firma ziel nachplanen <Ziel> --grund \"…\" --mensch gruender` (danach `./firma planung starten`) "
              "oder verwerfen `./firma verwerfen <Ziel> --grund \"…\" --mensch gruender`.")
    bremse = launcher.notbremse()
    if bremse:  # Block 5 von 0.13.0
        print(f"Notbremse des Takts: {bremse['anzahl']} Läufe in Folge mit Ursache {bremse['ursache']} (zuletzt {bremse['run'] or '?'}, seit {bremse['seit'] or '?'}). "
              "Der Takt startet nichts; Ursache beheben, dann `./firma start`.")
    angemeldet = einspielen.vormerkung_gueltig()  # S-628
    if angemeldet:
        print(f"Einspielen vorgemerkt ({angemeldet.get('ref')}, seit {angemeldet.get('seit')}, bis {angemeldet.get('ablauf')}): Der Takt startet nichts Neues.")
    pause = launcher.kontingent_pause()
    if pause:
        print(f"Kontingent erschöpft: Es startet kein Lauf bis {pause}. Früher geht es nach `./firma start`.")
    with kern.lesen() as db:  # 0.13.0, Block 8: offene Vormerkungen, ohne Grund
        vorgemerkt = db.execute("SELECT id, eintrag, run, agent, mensch, ts FROM verwerfungen_vorgemerkt WHERE status = 'offen' ORDER BY rowid").fetchall()
    if vorgemerkt:
        teile = [f"{z['id']} {z['eintrag']} ({('Lauf ' + z['run']) if z['run'] else 'Claim'} von {z['agent']}, "
                 f"{_verwerfer('backlog.verwerfen_vorgemerkt', z['id'], z['mensch'])}, seit {z['ts']})" for z in vorgemerkt]
        print("Verwerfen vorgemerkt, der Takt verwirft nach dem Lauf und weckt bis dahin niemanden daran: " + ", ".join(teile) + ".")
    with kern.lesen() as db:  # Eintrag 048: die jüngsten Verwerfungen mit Grund; der Grund wurde beim Eintragen bereinigt.
        verworfen = db.execute("SELECT id, eintrag, grund, mensch, betroffen, ts FROM verwerfungen ORDER BY rowid DESC LIMIT ?", (VERWORFEN_ZEILEN,)).fetchall()
    for zeile in verworfen:
        wer = _verwerfer("backlog.verwerfen_mensch", zeile["id"], zeile["mensch"])
        print(f"Verworfen: {zeile['id']} {zeile['eintrag']} ({len(json.loads(zeile['betroffen']))} Einträge, {wer}, {zeile['ts']}): {zeile['grund']}")
    return 0


def lage(_):
    print(dashboard.unternehmen(lokal=True), end="")  # 0.15.0, Baustein d: lokal, mit Wozu und Danach
    notfaelle = einspielen.notfallpatches()  # S-703: alle aus der Kette, ohne Verfall
    if notfaelle:
        print("\n## Notfallpatches\n" + "".join(f"- {einspielen.notfall_zeile(e)}\n" for e in notfaelle), end="")
    return 0


def stand_befehl(a):
    """S-615 (G-63): die Stand-Seite auf stdout, HTML oder JSON aus demselben Datensatz. Schreibt nichts."""
    print(lagestand.ausgeben(a.json), end="")
    return 0


def retro_befehl(a):
    """S-615 (G-63): das Protokoll einer beendeten Retro; nur der Gründer im eigenen Terminal."""
    antwort = retro.protokoll_mensch(a.mensch, a.id)
    if antwort["status"] != "DECIDED":
        return _ausgeben(antwort)
    print(f"{antwort['daten']['id']} · {antwort['daten']['kopf']}\n\n{antwort['daten']['text']}", end="")
    if antwort["daten"]["nachtrag"]:
        print(f"\nLehren nach dem Abschluss gebucht, nicht im Protokoll: {', '.join(antwort['daten']['nachtrag'])}")
    return 0


def messregeln_befehl(a):
    """S-477, S-532: M-6, M-7 und der Endstand am Stand der Plattform; nur der Gründer im eigenen Terminal. Exit 1 auch bei nicht_erfuellt."""
    antwort = zaehlung.messregeln_pruefen_mensch(a.mensch, a.id, a.wellen, a.messungen, a.repo)
    return _ausgeben(antwort) or int(antwort["daten"]["ergebnis"] != "erfuellt")


def dashboard_erzeugen(a):
    if a.json:
        try:
            print(dashboard.export_json())
        except kern.Verweigert as v:
            print(f"REFUSED {v}")
            return 1
        return 0
    return _ausgeben(dashboard.erzeugen())


def kette(a):
    """F-63 (S-165): lesende Sicht auf die Nachweiskette je Ziel oder Story."""
    try:
        print(kettensicht.kette(a.kennung), end="")
    except kern.Verweigert as v:
        print(f"REFUSED {v}")
        return 1
    return 0


def _spur_uebergaenge(kennung):
    """RS-12 (S-736): die DECIDED-Zeilen `story.uebergang` zu `kennung` (Story über daten.id, Spur über daten.trace_id), aus der Kette wie `firma kette`."""
    return [e for e in kern.nachweise_lesen()
            if e.get("art") == "story.uebergang" and e.get("ergebnis") == "DECIDED" and isinstance(e.get("daten"), dict)
            and kennung in (e["daten"].get("id"), e["daten"].get("trace_id"))]


def trace(a):
    """S-400 (G-56): lesende Sicht auf die Kette der Nachrichten einer Spur (Trace-ID TR-… oder Vorgang): Absender, Empfänger, Code, antwort_auf.
    RS-12 (S-736): dazu die Übergänge der Story (`story.uebergang`) mit seq, von → nach, Code, Spur und antwortet-auf."""
    import bus
    with kern.lesen() as db:
        zeilen = bus.trace_lesen(db, a.kennung)
        subagenten = buchung.subagenten_lesen(db, a.kennung)  # S-616
    uebergaenge = _spur_uebergaenge(a.kennung)
    if not zeilen and not subagenten and not uebergaenge:
        print("REFUSED trace_unbekannt")
        return 1
    for z in zeilen:
        print(f"{z['id']} {z['von']} -> {z['an']} {z['code']} · Spur {z['trace_id'] or '(ohne, Bestand)'} · antwortet auf {z['antwort_auf'] or '-'} · {z['status']} · {z['erstellt']}")
    print(f"{len(zeilen)} Nachrichten.")
    for e in uebergaenge:
        d = e["daten"]
        print(f"{e['seq']} story.uebergang {d.get('id')} {d.get('von')} -> {d.get('nach')} · Code {d.get('code')} · Spur {d.get('trace_id')} · "
              f"antwortet auf {d.get('antwort_auf') or '-'} · {e.get('ts')}")
    if uebergaenge:
        print(f"{len(uebergaenge)} Übergänge.")
    saetze = {lauf: detail.saetze_je_teil(lauf) for lauf in {z["lauf"] for z in subagenten}}
    for z in subagenten:  # S-616: nur Kennungen, Zeiten und Zahlen, kein Inhalt
        teil = detail.teil_aus({"agent_type": z["typ"], "agent_id": z["subagent"]})
        print(f"{z['lauf']} Subagent {z['subagent']} ({z['typ']}) von {z['agent']} · Spur {z['trace_id'] or 'ohne Trace'} · {z['start']} bis {z['ende'] or 'offen'} · "
              f"{saetze[z['lauf']].get(teil, 0)} Detailsätze")
    return 0


def detail_befehl(a):
    """S-616 (T-79): Sätze des Detailprotokolls als JSON-Zeilen; nur der Gründer im eigenen Terminal, mit Nachweis ohne Inhalt."""
    antwort = detail.lesen_mensch(a.mensch, a.verweis)
    if antwort["status"] != "DECIDED":
        return _ausgeben(antwort)
    for satz in antwort["daten"]["saetze"]:
        print(json.dumps(satz, sort_keys=True))  # ASCII: keine Steuerzeichen ins Terminal
    return 0


def token(a):
    """0.15.0, Baustein d (Spec D6): Token und Kosten je UTC-Tag, lesend. REFUSED tage_ungueltig außerhalb von 1 bis tokenbericht.TAGE_MAX."""
    print(tokenbericht.bericht(a.tage)["text"], end="")
    return 0


# --- Läufe ----------------------------------------------------------------

def auftrag_an(a):
    """S-419 (R-29, C-08): Auftrag an eine Rolle als Nachricht mit Code und Anhang; den Lauf startet der Takt."""
    import bus
    return _ausgeben(bus.auftrag_an_mensch(a.mensch, a.rolle, a.datei, a.code, a.vorgang))


# RS-62 (OPL-76, L-8209): Marken aus `sicherung.bereinigen` samt angehängtem Pfadrest, Präfixe von Pfad-Tokens und Dateiendungen eines reinen Dateinamens.
VERWEIS_MARKE = re.compile(r"<(?:pfad|firma|entfernt)>[^\s]*")
VERWEIS_PRAEFIXE = ("~/", "/", "./", "../")
VERWEIS_ENDUNGEN = (".md", ".txt", ".json", ".yaml", ".yml", ".sh")
AUFTRAG_ERSATZ = "Den Auftrag als Text in einfachen Anführungszeichen übergeben: --auftrag 'Text'; ./firma allein in der Zeile, ohne $(…), Pipe oder Umleitung"


def _auftrag_nur_verweis(text):
    """RS-62: True, wenn der (schon bereinigte) Auftrag nicht leer ist und nur aus Pfaden, Dateinamen oder Marken besteht. Übrig bleiben darf nur Leerraum
    und Satzzeichen. Kurze Wörter wie „x“ sind Text, kein Platzhalter. Ein leerer Auftrag ist kein Verweis (dort greift `pflichtfeld_leer` bzw. der Weg stab)."""
    text = (text or "").strip()
    if not text:
        return False
    rest = VERWEIS_MARKE.sub(" ", text)
    uebrig = [t for t in rest.split() if not t.startswith(VERWEIS_PRAEFIXE) and not t.endswith(VERWEIS_ENDUNGEN)]
    return re.fullmatch(r"[\W_]*", " ".join(uebrig)) is not None


def lauf(a):
    if a.auftrag and _auftrag_nur_verweis(a.auftrag):  # RS-62: vor dem Launcher, also ohne Lauf, ohne Buchung und ohne claude
        print("REFUSED auftrag_nur_pfad")
        print("RESULT " + json.dumps({"status": "REFUSED", "grund": "auftrag_nur_pfad", "ersatz": AUFTRAG_ERSATZ}, ensure_ascii=False, sort_keys=True))
        return 1
    agent = AGENT_ALIAS.get(a.agent, a.agent)
    antwort = launcher.lauf(agent, a.auftrag, story=a.story, sitzung=a.sitzung, topf=a.topf, max_usd=a.max_usd, max_turns=a.max_turns, modell=a.modell, kette=a.kette,
                            weg=a.weg, referenz=a.referenz, mensch=a.mensch or None,
                            ausloeser="hand." + (str(a.weg or "").strip() or "ohne_weg"), art="auftrag")  # S-1032 (d)  # 0.15.0 (A3): Lauf von Hand, Modell der Rolle oder --modell
    if antwort["status"] == "REFUSED":
        print(f"REFUSED {antwort['grund']}")
    print("RESULT " + json.dumps({"status": antwort["status"], "grund": antwort["grund"], **antwort["daten"]}, ensure_ascii=False, sort_keys=True))
    return 0 if antwort["status"] == "DECIDED" and not antwort["daten"].get("is_error") else 1


def _sigterm(signum, frame):
    """Block 5 von 0.13.0: launchd beendet den Takt mit SIGTERM (`launchctl bootout`). Er endet wie bei Strg-C: `einmal` löst die Taktsperre und beendet
    die eigenen Läufe, `dauer` gibt seine Sperre frei."""
    raise KeyboardInterrupt


TAKT_DIENST = einspielen.TAKT_DIENST  # Label des LaunchAgents (bootstrap/vorlagen/de.coaseai.firma.takt.plist); Patch 0.16.7: eine Quelle in einspielen.py
SYSTEMD_DIENST = "coaseai-takt"  # Wert von COASE_DIENST in bootstrap/vorlagen/linux/coaseai-takt.service (U9b)


def _herkunft_ohne_terminal():
    """U9b (Umzug WSL): `launchd`, `systemd` oder `ohne_terminal`. `launchd` nur an `XPC_SERVICE_NAME` (ohne `kern.betriebsart()`, Mac wie bisher). `systemd`
    nur, wenn `COASE_DIENST` genau `SYSTEMD_DIENST` ist, `INVOCATION_ID` nicht leer ist und `kern.betriebsart()` `linux` oder `wsl` liefert; `macos` und
    `betriebsart_unbekannt` ergeben `ohne_terminal`, andere Ausnahmen gehen durch. Ein Hinweis aus der Umgebung (Beleg `umgebung`), kein Beleg: Jeder Prozess
    kann beide Variablen setzen. Checked by: tests/test_u9b_systemd.py."""
    if os.environ.get("XPC_SERVICE_NAME") == TAKT_DIENST:
        return "launchd"
    if os.environ.get("COASE_DIENST") == SYSTEMD_DIENST and os.environ.get("INVOCATION_ID"):
        try:
            art = kern.betriebsart()
        except kern.Verweigert:
            return "ohne_terminal"
        return "systemd" if art in ("linux", "wsl") else "ohne_terminal"
    return "ohne_terminal"


def _start_vermerken():
    """Nachprüfung 0.14.0, R4-4: Wer `./firma takt` oder `./firma sitzung` startet, steht in der Kette. Am eigenen Terminal der Mensch (`mensch:terminal`, Beleg
    `tty`, wie bei `./firma lauf`), in `fuer` jeder Zeile des Takts und der Sitzung. Ohne Terminal und ohne Agenten bleibt es beim eigenen Mandat, und der
    Aufrufer steht in `herkunft`: `launchd` (der LaunchAgent, erkannt nur an `XPC_SERVICE_NAME`, Beleg `umgebung`), `systemd` (U9b: die User-Unit
    `coaseai-takt.service`, erkannt an `COASE_DIENST` und `INVOCATION_ID` unter linux/wsl, Beleg `umgebung`), sonst `ohne_terminal`. Ein Agent in der
    Umgebung ist selbst der Auftraggeber (`fuer`). Eine Claude-Session erkennt diese Funktion nicht eigens. Checked by: diese Funktion und `takt.einmal`;
    tests/test_launcher_sitzung.py (StartVonHand), tests/test_u9b_systemd.py."""
    if kern.mensch_am_terminal():
        return
    k = kern.kontext_oder_none()
    if k is not None and k["agent"] == "cli":
        kern.kontext_wechseln({**k, "herkunft": _herkunft_ohne_terminal()})


def takt_starten(a):
    _start_vermerken()
    vorher = signal.getsignal(signal.SIGTERM)
    try:
        signal.signal(signal.SIGTERM, _sigterm)
        gesetzt = True
    except ValueError:  # nicht im Hauptthread: dann gilt der Handler, der schon da ist
        gesetzt = False
    try:
        if a.dauer:
            try:
                return _ausgeben(takt.dauer(a.pause, a.max_parallel))
            except KeyboardInterrupt:
                print("takt: beendet", flush=True)
                return 0  # Exit 0: launchd mit KeepAlive SuccessfulExit=false startet ihn dann nicht neu
        try:
            return _ausgeben(takt.einmal(a.max_parallel))
        except KeyboardInterrupt:
            print("REFUSED beendet")
            return 1
    finally:
        if gesetzt:
            signal.signal(signal.SIGTERM, vorher if vorher is not None else signal.SIG_DFL)


def waechter_pruefen(a):
    """S-405: der Dienst außerhalb des Takts. Startet ihn der eigene LaunchAgent, regelmäßig und unabhängig vom Dauerlauf."""
    return _ausgeben(waechter_pruefungen())


def waechter_pruefungen():
    """S-838: alle Prüfungen des Wächters in einem Aufruf, als Liste mit Namen: `herzschlag` (Is-alive), `dauerbetrieb` (Takt-Neustart unter WSL; außerhalb
    von WSL und im Agentenlauf `uebersprungen`). Genau eine Unit ruft sie auf. Verweigert der Herzschlag, gilt seine Antwort; die Dauerbetrieb-Prüfung
    läuft trotzdem, damit ein Ausfall des einen die andere nicht verdeckt."""
    herzschlag = is_alive_waechter.pruefen()
    dauer = dauerbetrieb.pruefen()
    if herzschlag["status"] != "DECIDED":
        return herzschlag
    return {**herzschlag, "daten": {"pruefungen": [{"name": "herzschlag"} | herzschlag["daten"], dauer]}}


def sitzung_starten(a):
    _start_vermerken()
    return _ausgeben(sitzung.durchfuehren(a.id))


def stoppen(_):
    return _ausgeben(launcher.stoppen())


def starten(a):
    return _ausgeben(launcher.oeffnen(a.mensch))


def stab(a):
    """Ohne Aktion die interaktive Session des Stabs (nur im eigenen Terminal). S-725 (k5-Stab): mit `rueckgabe`, `epic-anlegen` oder `zweites-auge` ein Verb
    des Stabs, nur der Stab selbst (`stab_verben`, ausgeliefert aus); mit `schalten <Verb> an|aus` dessen Schalter, nur der Gründer im eigenen Terminal."""
    import stab_verben
    weg = _nennt_architektenweg(a)
    if a.aktion == "rueckgabe":
        return _ausgeben(stab_verben.rueckgabe(a.id, a.grund, a.art, architektenweg=weg))
    if a.aktion == "epic-anlegen":
        return _ausgeben(stab_verben.epic_anlegen(a.id, a.was, a.fuer_wen, a.wozu, a.konsequenz, a.qualitaet, _kriterien(a.kriterium), architektenweg=weg))
    if a.aktion == "zweites-auge":
        return _ausgeben(stab_verben.zweites_auge(a.id, a.ergebnis, architektenweg=weg))
    if a.aktion == "schalten":
        verb = stab_verben.AKTIONEN.get(a.id, a.id)
        if a.stand == stab_verben.AN:
            return _ausgeben(stab_verben.einschalten_mensch(a.mensch, verb, a.grund))
        if a.stand == stab_verben.AUS:
            return _ausgeben(stab_verben.ausschalten_mensch(a.mensch, verb, a.grund))
        print("REFUSED stand_noetig")
        return 2
    if getattr(a, "modus", None) is not None:  # U17t (k3): ausdrücklicher Modus nur für die Session; die Prüfung macht `launcher.interaktiv`
        return _ausgeben(launcher.interaktiv("stabs-agent", a.mensch, a.modus))
    return _ausgeben(launcher.interaktiv("stabs-agent", a.mensch))


def architekt(a):
    if a.aktion == "lage":  # Patch 0.16.7, W5: nur lesend, eine Seite in fester Reihenfolge; --json für Skripte (W4)
        print(architekt_lage.ausgeben(a.json), end="")
        return 0
    return _ausgeben(launcher.interaktiv("unternehmensarchitekt", a.mensch))


# --- Freigaben: der eine Weg für menschliche Entscheidungen ---------------

def _einzeilig(wert):
    """S-892 (BF-465, 4): Ein einzeiliges Feld eines Antrags zeigt einen Zeilenumbruch sichtbar als ⏎; so fälscht kein Feld eine eigene Zeile wie „Es wirkt:“."""
    return str(wert).replace("\r\n", "⏎").replace("\n", "⏎")


def _freigabe_zeile(z):
    """Zeigt, was beim Erteilen wirklich wirkt: den Gegenstand, nicht nur den Text des Agenten."""
    gegenstand = z.get("gegenstand") or {}
    if isinstance(gegenstand, str):
        gegenstand = json.loads(gegenstand or "{}")
    e = {feld: _einzeilig(z[feld]) for feld in ("id", "art", "von", "was", "warum", "risiko", "rollback", "nachweis")}
    zeilen = [f"{e['id']} [{e['art']}] von {e['von']}: {e['was']}", f"  Warum: {e['warum']}", f"  Risiko: {e['risiko']}", f"  Rücknahme: {e['rollback']}", f"  Nachweis: {e['nachweis']}",
              f"  Es wirkt:{json.dumps(gegenstand, ensure_ascii=False, sort_keys=True)}"]
    if z["art"] == "ziel" and gegenstand.get("eintrag"):
        zeilen += _ziel_zeilen(gegenstand["eintrag"])
    if z["art"] == "planung" and gegenstand.get("planung"):
        zeilen += _vorher_zeilen(gegenstand["planung"])
        zeilen += _impuls_zeilen(gegenstand["planung"], z["id"])
        with kern.lesen() as db:  # 0.15.0, Baustein c (C5): Hinweis vor dem Erteilen, keine Sperre
            if db.execute("SELECT 1 FROM planungen WHERE id = ?", (gegenstand["planung"],)).fetchone() is not None:
                zeilen += zaehlung.hinweis_zeilen(db, gegenstand["planung"])
                for feature in planung._features(db, gegenstand["planung"]):  # S-536: was der E-PO an den Features gesetzt hat
                    zeilen += invarianten.anzeige([r for r in invarianten.geltende(db, feature["id"]) if not r["geerbt"]])
    if z["art"] == "budget" and gegenstand.get("ebene") == "ziel" and z.get("status", "offen") == "offen":
        with kern.lesen() as db:  # 0.13.0, Block 7b: Ein Zielbudget gilt je Planung
            zeilen.append(f"  Gilt für: {controlling.budget_planung(db, gegenstand.get('id', '')) or controlling.NAECHSTE} des Ziels {gegenstand.get('id', '')}")
    if z["art"] == "organisation":
        zeilen += _zustimmung_zeilen(gegenstand.get("zustimmung"))
    if z["art"] == "kriterium":  # 0.13.0, Block 3: alt, neu und Grund des T-PO; erteilen nur Gruender
        zeilen += _kriterium_zeilen(gegenstand)
    return mcp_stdio.maskieren("\n".join(zeilen))  # S-892 (P0-3): jedes Feld, auch der Gegenstand


KRITERIUM_ORT = {"feature": "des Features", "ziel": "des Ziels"}  # S-507


def _kriterium_zeilen(gegenstand):
    def fassung(k):
        art = k.get("pruefart", "") + (f" {k['pruefung']}" if k.get("pruefung") else "") + (f", misst {k['misst']} ({k.get('ort', '')})" if k.get("misst") else "")
        art += (f", Stufe {k['stufe']}" if k.get("stufe") else "") + (f", Messung {zaehlung.kurz(k['messung'])}" if k.get("messung") else "")  # 0.15.0, Baustein c
        art += f", Ausnahme {k['ausnahme']}" if k.get("ausnahme") else ""  # S-521
        art += f", Messzeitpunkt {k['messzeitpunkt']}" if k.get("messzeitpunkt") else ""  # S-498
        art += f", Werte von {k['werte_von']}" if k.get("werte_von") else ""  # S-632
        return f"[{art}] {k.get('messbar', '')}"
    alt, neu = gegenstand.get("alt") or {}, gegenstand.get("neu") or {}
    return [f"  Kriterium {gegenstand.get('schluessel')} {KRITERIUM_ORT.get(gegenstand.get('ebene'), 'der Story')} {gegenstand.get('eintrag')} (Antrag {gegenstand.get('antrag')}, {gegenstand.get('art', 'ersetzen')}; erteilen nur Gruender)",
            f"  Alt, Version {alt.get('version')}: {fassung(alt)}", f"  Neu: {fassung(neu)}", f"  Grund des {'Antragstellers' if gegenstand.get('ebene') in KRITERIUM_ORT else 'T-PO'}: {gegenstand.get('grund', '')}"]


def _zustimmung_zeilen(kennung):
    """Eintrag 052: Was an einer Version der Organisation außerhalb des Rahmens liegt, mit Regel, Text und den ersten Pfaden."""
    with kern.lesen() as db:
        zeile = db.execute("SELECT * FROM zustimmungen WHERE id = ?", (kennung,)).fetchone()
        laeufe = {z["pruefung"]: z["id"] for z in db.execute("SELECT id, pruefung FROM zustimmungslaeufe WHERE commit_hash = ? AND zustand = 'gruen' ORDER BY rowid",
                                                             (zeile["commit_hash"] if zeile else "",))}
    if zeile is None:
        return [f"  Zustimmung {kennung} fehlt"]
    zeilen = [f"  Außerhalb {r['regel']}: {r['text']} ({r['anzahl']} Pfade): {', '.join(r['pfade'][:AUSSERHALB_PFADE])}"
              for r in json.loads(zeile["regeln"]) if r["ergebnis"] == "ausserhalb"]
    return zeilen + [f"  Version {zeile['org_version']} auf Basis {zeile['basis_version']}, Story {zeile['story']}, Commit {zeile['commit_hash'][:12]}",
                     "  Tests vor der Zustimmung grün: " + (", ".join(f"{p} ({k})" for p, k in sorted(laeufe.items())) or "keine")]


def _tests_text(tests):
    return "; ".join(f"{t['pruefung']} {t['zustand']}{' ' + t['grund'] if t['grund'] else ''}" + (f" ({t['id']}, {t['dauer_ms']} ms)" if t["id"] else "")
                     for t in tests) or "keine"


def zustimmungen_befehl(a):
    """Eintrag 054, Teil B: Zustimmungen, Regeln und Zustimmungsläufe je Version, nur lesen. Messläufe zeigt `./firma messlaeufe`."""
    grenze = zustimmung.ZEIGEN_MAX if a.alle else zustimmung.ZEIGEN_STANDARD
    antwort = zustimmung.uebersicht_mensch(a.ergebnis, a.id, a.commit, grenze)
    if antwort["status"] != "DECIDED":
        return _ausgeben(antwort)
    daten = antwort["daten"]
    if a.id:
        z = daten["zustimmung"]
        print(f"{z['id']} {z['ergebnis']} · Version {z['org_version']} auf Basis {z['basis_version']} · Commit {z['commit']} · Story {z['story']} · {z['agent']} · {z['ts']}"
              + (f" · Freigabe {z['freigabe']} ({z['freigabe_status']}{', ' + z['mensch'] if z['mensch'] else ''})" if z["freigabe"] else ""))
        print(f"  Basis-Commit: {z['basis_commit']} · geänderte Pfade: {z['pfade_anzahl']}" + (f" · Auftrag: {z['auftrag']}" if z["auftrag"] else ""))
        print(f"  Begründung: {z['begruendung']}")
        for r in z["regeln"]:
            print(f"  {r['regel']} {r['ergebnis']} ({r['anzahl']} Pfade): {r['text']}")
            for pfad in r["pfade"]:
                print(f"    {pfad}")
        print(f"  Tests vor der Zustimmung: {_tests_text(z['tests'])}")
        return 0
    print("Zustimmungen (neueste zuerst):" if daten["zustimmungen"] else "Zustimmungen: keine")
    for z in daten["zustimmungen"]:
        print(f"{z['id']} {z['ergebnis']} · Version {z['org_version']} auf Basis {z['basis_version']} · Commit {z['commit'][:12]} · Story {z['story']} · {z['agent']} · {z['ts']}"
              + (f" · Freigabe {z['freigabe']} ({z['freigabe_status']})" if z["freigabe"] else ""))
        for r in z["regeln"]:
            if r["regel"] != "A11":
                print(f"  {r['regel']} {r['ergebnis']}: {r['anzahl']} Pfade: {', '.join(r['pfade'][:AUSSERHALB_PFADE])}")
        print(f"  A11 gelöschte Testdateien: {z['a11']}")
        print(f"  Tests vor der Zustimmung: {_tests_text(z['tests'])}")
    if daten["laeufe_ohne_zustimmung"]:
        print("Zustimmungsläufe ohne Zustimmung (neueste zuerst):")
        for lauf in daten["laeufe_ohne_zustimmung"]:
            print(f"{lauf['commit'][:12]} Version {lauf['org_version']}: {_tests_text(lauf['tests'])}")
    print(f"{len(daten['zustimmungen'])} Zustimmungen, {len(daten['laeufe_ohne_zustimmung'])} Commits nur mit Zustimmungsläufen (höchstens {daten['grenze']}; "
          "eine Zustimmung mit --id, alle Regeln und Pfade)")
    return 0


def _befund_text(befund, zustand=""):
    if zustand in messlauf.OFFEN:
        return "noch ohne Ergebnis"
    if "tests" not in befund:  # Patch 0.16.5: ohne Summe kann der Befund die neuen Testfälle tragen
        return "ohne Summe" + messlauf.neu_text(befund)
    extra = "".join(f", {befund[k]} {k}" for k in messlauf.ZAHLEN_PYTEST if k in befund)  # Patch 0.16.3, Teil 2: bei pytest
    return (f"{befund['tests']} Tests, {befund['fehlschlaege']} Fehlschläge, {befund['fehler']} Fehler, {befund['uebersprungen']} übersprungen{extra}"
            f"{messlauf.neu_text(befund)}")


def _auswahl_text(z):
    """Patch 0.16.3, Teil 2: eine Teilmessung zeigt ihre Auswahl, damit sie nicht wie die ganze Suite aussieht."""
    return f" · Teilmessung: {', '.join(z['auswahl'])}" if z.get("auswahl") else ""


def messlaeufe_befehl(a):
    """Eintrag 054, Teil A: Messläufe von O1 lesen. Sie zählen nie für die Zustimmung."""
    antwort = messlauf.liste_mensch(a.story, a.id)
    if antwort["status"] != "DECIDED":
        return _ausgeben(antwort)
    if a.id:
        z = antwort["daten"]["messlauf"]
        print(f"{z['id']} {z['story']} {z['pruefung']} ({z['produkt']}) · Commit {z['commit_hash']} · {z['zustand']}{' ' + z['grund'] if z['grund'] else ''} · "
              f"{_befund_text(z['befund'], z['zustand'])} · {z['dauer_ms']} ms · von {z['angefordert_von']}, {z['angefordert']}{_auswahl_text(z)}")
        for name in z["befund"].get("namen", []):
            print(f"  rot: {name}")
        for knoten in z["befund"].get("knoten", []):
            print(f"  {knoten['ergebnis']}: {knoten['knoten']}{' ' + knoten['teiltest'] if knoten.get('teiltest') else ''}"
                  f"{' (' + str(knoten['anzahl']) + ')' if knoten.get('anzahl') else ''}")
        if z["befund"].get("knoten_gesamt"):  # Prüfung zu Teil 2, Befund 6: die Kappung sichtbar
            print(f"  … {z['befund']['knoten_gesamt']} Knoten in der Übersicht, gezeigt {len(z['befund']['knoten'])}")
        for eintrag in z["befund"].get("neu_befund", []):  # Patch 0.16.5: neue Testfälle, nur ein Hinweis
            print(f"  neu, {eintrag['grund']}: {eintrag['knoten']}")
        for knoten in z["befund"].get("neu_nicht_gemessen", []):
            print(f"  neu, nicht_gemessen: {knoten}")
        for knoten in z["befund"].get("neu_entfernt_knoten", []):  # Nachtrag (blinde Prüfung, M3)
            print(f"  entfernt: {knoten}")
        if z["befund"].get("neu_basis"):
            print(f"  neue Testfälle gegen merge-base {z['befund']['neu_basis']}")
        print("  Ende der Ausgabe:")
        print("\n".join("    " + zeile for zeile in z["ausgabe"].splitlines()) or "    (leer)")
        return 0
    for z in antwort["daten"]["messlaeufe"]:
        print(f"{z['id']} {z['story']} {z['pruefung']} · Commit {z['commit_hash'][:12]} · {z['zustand']}{' ' + z['grund'] if z['grund'] else ''} · "
              f"{_befund_text(z['befund'], z['zustand'])} · {z['dauer_ms']} ms · von {z['angefordert_von']}{_auswahl_text(z)}")
    print(f"{len(antwort['daten']['messlaeufe'])} Messläufe (Ausgabe und Namen mit --id). Ein Messlauf zählt nicht für die Zustimmung.")
    return 0


def _luecken(eintrag):
    return [teil for teil, offen in (("kommissarisch", eintrag.get("fachlich_verantwortlich") == KOMMISSARISCH), ("ohne Playbook", not eintrag.get("playbook"))) if offen]


def verantwortung_befehl(a):
    """0.16.0, Baustein 1: Register der fachlich Verantwortlichen und Playbooks, nur lesen. Quelle ist model/verantwortung.yaml, kompiliert nach
    laufzeit/modell.json (Teil `verantwortung`), damit die CLI ohne PyYAML auskommt. Ob jedes Element einen Eintrag hat, prüft LR28 (`./firma pruefen`), nicht
    dieser Befehl. Eine Firma, deren Modell vor 0.16.0 erzeugt wurde, kennt den Teil nicht: REFUSED `register_fehlt`, nach `./firma update` ist er da."""
    m = kern.modell()
    if not isinstance(m.get("verantwortung"), list):
        raise kern.Verweigert("register_fehlt")
    eintraege = [e for e in m["verantwortung"] if isinstance(e, dict)]
    mit_luecke = [e for e in eintraege if _luecken(e)]
    print(f"Register der Verantwortung: {len(eintraege)} Einträge, {len(mit_luecke)} mit Lücke "
          f"(kommissarisch {sum(e.get('fachlich_verantwortlich') == KOMMISSARISCH for e in eintraege)}, ohne Playbook {sum(not e.get('playbook') for e in eintraege)})")
    for e in mit_luecke if a.luecken else eintraege:
        luecke = _luecken(e)
        print(f"{e.get('element')} · {e.get('art')} · {e.get('fachlich_verantwortlich')} · {e.get('playbook') or '-'} · {e.get('stand')}"
              + (f" · Lücke: {', '.join(luecke)}" if luecke else ""))
    return 0


def _vorher_zeilen(kennung):
    """0.13.0, Block 7b: je nachgeplantem Ziel der Planung das Ist früherer Planungen, dazu das Zielbudget dieser Planung."""
    with kern.lesen() as db:
        if db.execute("SELECT 1 FROM planungen WHERE id = ?", (kennung,)).fetchone() is None:
            return []
        zeilen = []
        for ziel in planung._ziele(db, kennung):
            vorher = planung.vorher_zeile(db, kennung, ziel)
            if vorher:
                budget = ", ".join(f"{t} {controlling.zielbudget_eur(db, ziel, kennung, t):.2f} EUR" for t in controlling.TOEPFE
                                   if controlling.zielbudget_eur(db, ziel, kennung, t) is not None) or "keins"
                zeilen.append(f"  Ziel {ziel}, nachgeplant aus {', '.join(vorher['vorher_planungen'])}: {vorher['vorher']}; Zielbudget dieser Planung: {budget}")
    return zeilen


def _impuls_zeilen(kennung, antrag):
    """Eintrag 046: die Impulse, die dieser Antrag geschlossen hat, mit allen Antworten. `ohne_zustaendigen` ist das Muster aus Z-8."""
    with kern.lesen() as db:
        if db.execute("SELECT 1 FROM planungen WHERE id = ?", (kennung,)).fetchone() is None:
            return [f"  Planung {kennung} fehlt"]
        impulse = [im for im in planung.impulse_mit_antworten(db, kennung) if im["antrag"] == antrag]
    zeilen = []
    for im in impulse:
        zeilen.append(f"  Impuls {im['id']} ({im['art']}) von {im['von']}: {im['grund']}")
        zeilen += [f"    {a['ebene']} {a['bezug']}: {a['antwort']}, {a['text']}" for a in im["antworten"]]
        if im["ohne_zustaendigen"]:
            zeilen.append(f"    Niemand hat {im['id']} umgesetzt oder abgelehnt.")
    return zeilen


def _ziel_zeilen(kennung):
    with kern.lesen() as db:
        eintrag = db.execute("SELECT * FROM eintraege WHERE id = ?", (kennung,)).fetchone()
        if eintrag is None:
            return [f"  Eintrag {kennung} fehlt"]
        kriterien = backlog._kriterien_aktuell(db, kennung)
        geaendert = backlog.aenderungen(db, kennung)
        regeln = invarianten.anzeige(invarianten.geltende(db, kennung))  # S-536: bindet alles darunter, gehört vor die Entscheidung
    zeilen = [f"  {feld}: {eintrag[feld]}" for feld in ("was", "fuer_wen", "wozu", "konsequenz", "qualitaet", "etappe") if eintrag[feld]]
    if geaendert:  # Eintrag 049: Gruender sieht, dass sich das Ziel seit dem Anlegen geändert hat; die alten Texte zeigt `lesen`.
        zeilen.append(f"  Geändert nach dem Anlegen: {', '.join(dict.fromkeys(a['feld'] for a in geaendert))} ({', '.join(a['id'] for a in geaendert)})")
    return zeilen + [f"  Kriterium {k['schluessel']}: {k['messbar']} ({k['pruefart']}" + (f", Stufe {k['stufe']}" if k["stufe"] else "")
                     + (f", Messung {zaehlung.kurz(k['messung'])}" if k["messung"] else "")
                     + (f", Messzeitpunkt {k['messzeitpunkt']}" if k["messzeitpunkt"] else "")
                     + (f", Werte von {k['werte_von']}" if k["werte_von"] else "") + ")" for k in kriterien] + regeln  # S-498, S-632; 0.15.0, Baustein c: Stufe und Messvorschrift


@kern.antwortet
def _freigabe_dialog(mensch):
    """Interaktive Liste. Nur im eigenen Terminal. Alles ohne klare Antwort bleibt offen: Schweigen ist keine Zustimmung."""
    if mensch is None:
        mensch = input("Wer entscheidet (gruender/sparring)? ").strip()
    kern.mensch_pruefen(mensch)
    ergebnisse = []
    try:
        for zeile in freigabe.liste_mensch()["daten"]["freigaben"]:
            print(_freigabe_zeile(zeile))
            wahl = input("[e]rteilen, [a]blehnen, sonst überspringen: ").strip().lower()
            if wahl == "e":
                ergebnisse.append(freigabe.erteilen(zeile["id"], mensch))
            elif wahl == "a":
                grund = sicherung.bereinigen(input("Grund: ").strip())
                art = "ziele"
                if zeile["art"] == "planung":  # Eintrag 046 (z8-7): Wer nichts angibt, bekäme ziele; deshalb fragt der Dialog ausdrücklich.
                    art = {"s": "schnitt", "z": "ziele"}.get(input("[s]chnitt (Ziele bleiben freigegeben) oder [z]iele (Ziele gehen auf Entwurf)? ").strip().lower())
                    if art is None:
                        print(f"Ohne klare Antwort bleibt {zeile['id']} offen.")
                        continue
                ergebnisse.append(freigabe.ablehnen(zeile["id"], mensch, grund, art))
    except (EOFError, KeyboardInterrupt):
        print("\nAbgebrochen. Was offen ist, bleibt offen.")
    return {"entschieden": [{"id": r["daten"].get("id"), "status": r["status"], "grund": r["grund"]} for r in ergebnisse]}


def freigabe_befehl(a):
    if a.aktion == "erteilen":
        return _ausgeben(freigabe.erteilen(a.id, a.mensch))
    if a.aktion == "ablehnen":
        return _ausgeben(freigabe.ablehnen(a.id, a.mensch, a.grund, a.impuls))
    if a.aktion is None and sys.stdin.isatty():
        return _ausgeben(_freigabe_dialog(a.mensch))
    antwort = freigabe.liste_mensch(a.status)
    if antwort["status"] == "DECIDED":
        for zeile in antwort["daten"]["freigaben"]:
            print(_freigabe_zeile(zeile))
        print(f"{len(antwort['daten']['freigaben'])} Freigaben, Status {a.status or 'alle'}")
        return 0
    return _ausgeben(antwort)


# --- Weitere Wege für Menschen --------------------------------------------

def _kriterien(texte):
    kriterien = []
    for text in texte or []:
        teile = text.split("|")
        if len(teile) != 3 and not (len(teile) == 4 and teile[3] == planlinter.WERTE_VON):  # S-632: das vierte Feld ist werte_von
            raise kern.Verweigert("kriterium_form", erwartet=f"schluessel|messbar|pruefart[|{planlinter.WERTE_VON}]")
        kriterien.append(dict(zip(("schluessel", "messbar", "pruefart", "werte_von"), teile)))
    return kriterien


def paketantrag(a):
    """S-601: ein Schritt des Antrags, nur der Gründer im eigenen Terminal. S-603: `schalter an|aus` schaltet den Weg des Architekten (nur der Gründer im
    eigenen Terminal, ausgeliefert aus); handelt der Architekt (Lauf, Sitzung oder `--als architekt`), geht der Schritt über `uebergang_architekt`. Jede Funktion
    prüft den Weg selbst."""
    import paketlinter
    if a.datei == "schalter":
        return _ausgeben(paketlinter.schalter_mensch(a.mensch, a.stand, a.grund))
    if a.stand:
        raise kern.Verweigert("aufruf_ungueltig", erwartet="./firma paketantrag schalter an|aus --grund \"…\" --mensch gruender")
    if not a.nach:  # Nachbesserung S-603, Befund 2: Aufruffehler wie vorher am Parser (S-601: --nach Pflicht), Exit 2, nichts in der Kette
        print("REFUSED nach_noetig")
        return 2
    if kern.ist_architekt((kern.kontext_oder_none() or {}).get("agent", "")):
        return _ausgeben(paketlinter.uebergang_architekt(a.datei, a.nach, a.junit))
    return _ausgeben(paketlinter.uebergang_mensch(a.mensch, a.datei, a.nach, a.junit))


def ticket_befehl(a):
    """S-577: `liste`, der Standard. S-569: `einschalten` und `ausschalten` eines Rechts an den Ticketverben; jede Funktion prüft den Weg selbst
    (`handlung_weg.nur_gruender_terminal`)."""
    if a.aktion == "einschalten":
        return _ausgeben(tickets.einschalten_mensch(a.mensch, a.recht, a.grund))
    if a.aktion == "ausschalten":
        return _ausgeben(tickets.ausschalten_mensch(a.mensch, a.recht, a.grund))
    return _ausgeben(tickets.liste_mensch(a.mensch))


def anfrage_befehl(a):
    """S-1554: `einschalten` und `ausschalten` des Eingangs oder des Versands, nur der Gründer im eigenen Terminal; die Funktion prüft den Weg selbst
    (`handlung_weg.nur_gruender_terminal`)."""
    if a.aktion == "zurueckgehalten":  # S-1497
        return _ausgeben(anfrage_eingang.zurueckgehalten_mensch(a.mensch))
    if a.aktion == "lesen":
        return _ausgeben(anfrage_eingang.lesen_mensch(a.mensch, a.richtung))
    if a.aktion == "verwerfen":
        return _ausgeben(anfrage_eingang.verwerfen_mensch(a.mensch, a.richtung, a.grund))
    if a.aktion == "kennzeichnen":  # S-1501: zurückgehaltene Anfrage als Sicherheitsmeldung weitergeben
        return _ausgeben(anfrage_vertraulich.kennzeichnen_mensch(a.mensch, a.richtung))
    if a.aktion == "antwort":  # S-1506: Text, Empfänger und Prüfsumme ansehen
        return _ausgeben(antwort_tor.antwort_mensch(a.mensch, a.richtung))
    if a.aktion == "freigeben":
        return _ausgeben(antwort_tor.freigeben_mensch(a.mensch, a.richtung, a.summe))
    funktion = anfrage_schalter.einschalten_mensch if a.aktion == "einschalten" else anfrage_schalter.ausschalten_mensch
    return _ausgeben(funktion(a.mensch, a.richtung, a.grund))


def partner_befehl(a):
    """S-1630: Schalter je Partnerkennung und Annahme eines Vertrags, nur der Gründer im eigenen Terminal; die Funktionen prüfen den Weg selbst
    (`handlung_weg.nur_gruender_terminal`)."""
    if a.aktion == "vertrag":
        return _ausgeben(partner_nachweis.vertrag_mensch(a.mensch, a.kennung, a.sha256, a.datum))
    funktion = partner_schalter.einschalten_mensch if a.aktion == "einschalten" else partner_schalter.ausschalten_mensch
    return _ausgeben(funktion(a.mensch, a.kennung, a.grund))


def adhoc_befehl(a):
    """S-590 (ON-k8, Rechte-Teil): `abschliessen` eines Adhoc durch einen Menschen als Eigner, `einschalten` und `ausschalten` des Schließens durch den Gründer;
    jede Funktion prüft den Weg selbst (`adhoc.abschliessen_mensch`, `handlung_weg.nur_gruender_terminal`)."""
    if a.aktion == "einschalten":
        return _ausgeben(adhoc.einschalten_mensch(a.mensch, a.grund))
    if a.aktion == "ausschalten":
        return _ausgeben(adhoc.ausschalten_mensch(a.mensch, a.grund))
    if a.aktion == "ersetzen-einschalten":  # S-1664
        return _ausgeben(adhoc.ersetzen_einschalten_mensch(a.mensch, a.grund))
    if a.aktion == "ersetzen-ausschalten":
        return _ausgeben(adhoc.ersetzen_ausschalten_mensch(a.mensch, a.grund))
    return _ausgeben(adhoc.abschliessen_mensch(a.mensch, a.id, a.beleg))


def konsequenzimpuls_befehl(a):
    """S-582 (ON-k7, Rechte-Teil): `einschalten` und `ausschalten` des Impulsrechts durch den Gründer; die Funktion prüft den Weg selbst
    (`handlung_weg.nur_gruender_terminal`)."""
    if a.aktion == "einschalten":
        return _ausgeben(konsequenzautomat.impulsrecht_einschalten_mensch(a.mensch, a.grund))
    return _ausgeben(konsequenzautomat.impulsrecht_ausschalten_mensch(a.mensch, a.grund))


def p2_befehl(a):
    """S-564: nur der Gründer im eigenen Terminal; jede Funktion prüft das selbst."""
    if a.aktion == "einschalten":
        return _ausgeben(p2.einschalten_mensch(a.mensch, a.grund))
    if a.aktion == "pruefer-benennen":  # S-565
        return _ausgeben(p2_pruefmodell.pruefer_benennen_mensch(a.mensch, a.id))
    if a.aktion == "pruefer-widerrufen":
        return _ausgeben(p2_pruefmodell.pruefer_widerrufen_mensch(a.mensch, a.id))
    if a.aktion in p2_werkzeuge.ARTEN:  # S-564, Rechte-Teil: `./firma p2 beitraege|impuls einschalten|ausschalten`
        return _ausgeben(p2_werkzeuge.schalten_mensch(a.mensch, a.aktion, a.id, a.grund))
    return _ausgeben(p2.ausschalten_mensch(a.mensch, a.grund))


def sandbox_befehl(a):
    """S-1461: `./firma sandbox messen --mensch gruender`, nur der Gründer im eigenen Terminal (`launcher.sandbox_messen`, `handlung_weg.nur_gruender_terminal`)."""
    return _ausgeben(launcher.sandbox_messen(a.mensch))


def dienstleister_befehl(a):
    """S-1495: `./firma dienstleister liste` zeigt Soll (model/dienstleister.yaml) und Sperrzustand (DB), liest nur. `kontakte <id> --adresse …` setzt die
    Adressen, nur der Gründer im eigenen Terminal (`dienstleister.kontakte_setzen_mensch`)."""
    if a.aktion == "kontakte":
        return _ausgeben(dienstleister.kontakte_setzen_mensch(a.mensch, a.id, a.adresse, leeren=a.leeren))
    antwort = dienstleister.liste()
    if antwort["status"] != "DECIDED":
        return _ausgeben(antwort)
    zeilen = antwort["daten"]["dienstleister"]
    if not zeilen:
        print("keine Dienstleister registriert")
    for z in zeilen:
        soll = z["soll"]
        sperre = f"gesperrt ({z['sperre']['grund']}, {z['sperre']['von']}, {z['sperre']['ts']})" if z["gesperrt"] else "nicht gesperrt"
        kopf = f"art {soll.get('art')}, datenklasse_max {soll.get('datenklasse_max')}, verantwortlich {soll.get('responsible_human')}" if soll else "ohne Eintrag im Register"
        print(mcp_stdio.maskieren(f"{z['id']}: {sperre}; {kopf}; Kontakte in der DB: {z['kontakte']}"))
        if soll:
            print(mcp_stdio.maskieren("  Soll: " + json.dumps(soll, ensure_ascii=False, sort_keys=True, default=str)))
    return 0


def planpruefer_befehl(a):
    """S-486: nur der Gründer im eigenen Terminal; jede Funktion prüft das selbst (`handlung_weg.nur_gruender_terminal`)."""
    if a.aktion == "einschalten":
        return _ausgeben(planpruefung.einschalten_mensch(a.mensch, a.grund))
    if a.aktion == "benennen":  # S-485
        return _ausgeben(planpruefung.benennen_mensch(a.mensch, a.id))
    if a.aktion == "widerrufen":
        return _ausgeben(planpruefung.widerrufen_mensch(a.mensch, a.id))
    if a.aktion == "probelauf-widerrufen":  # S-1676
        return _ausgeben(planpruefung.probelauf_widerrufen_mensch(a.mensch, a.id, a.grund))
    if a.aktion == "bedingungen":  # S-484
        return _ausgeben(planpruefung.bedingungen_mensch(a.mensch, a.id))
    if a.aktion == "auftrag":
        return _ausgeben(planpruefung.auftrag_mensch(a.mensch, a.id, a.auftrag))
    if a.aktion == "werkzeug-einschalten":  # S-485 (Rechte-Teil)
        return _ausgeben(planpruefung.werkzeug_einschalten_mensch(a.mensch, a.grund))
    if a.aktion == "werkzeug-ausschalten":
        return _ausgeben(planpruefung.werkzeug_ausschalten_mensch(a.mensch, a.grund))
    if a.aktion == "option-b-einschalten":  # S-487 (R-11b)
        return _ausgeben(planpruefung.option_b_einschalten_mensch(a.mensch, a.grund))
    if a.aktion == "option-b-ausschalten":
        return _ausgeben(planpruefung.option_b_ausschalten_mensch(a.mensch, a.grund))
    if a.aktion == "k6-einschalten":  # S-691 (R-35, Nachbesserung Befund 1): Kriterienänderung nach k6
        return _ausgeben(planpruefung.k6_einschalten_mensch(a.mensch, a.grund))
    if a.aktion == "k6-ausschalten":
        return _ausgeben(planpruefung.k6_ausschalten_mensch(a.mensch, a.grund))
    if a.aktion == "k6-zwischen-einschalten":  # S-692 (R-35, k6-Zwischen, Nachbesserung Befund 1 und 3): Zwischenfreigabe der Art kriterium beim Architekten
        return _ausgeben(planpruefung.zwischen_einschalten_mensch(a.mensch, a.grund))
    if a.aktion == "k6-zwischen-ausschalten":
        return _ausgeben(planpruefung.zwischen_ausschalten_mensch(a.mensch, a.grund))
    if a.aktion == "ruecknahme-einschalten":  # E1-c2 (k11-33 Nr. 3): Rücknahme einer eigenen Planfreigabe durch den Architekten
        return _ausgeben(freigabe.ruecknahme_einschalten_mensch(a.mensch, a.grund))
    if a.aktion == "ruecknahme-ausschalten":
        return _ausgeben(freigabe.ruecknahme_ausschalten_mensch(a.mensch, a.grund))
    if a.aktion == "b-setzen":  # Nachbesserung S-483 (k7-Richtwert): B des Ziels, nur der Gründer im eigenen Terminal
        return _ausgeben(planpruefung.b_setzen_mensch(a.mensch, a.id, a.betrag))
    return _ausgeben(planpruefung.ausschalten_mensch(a.mensch, a.grund))


def zielmittel_befehl(a):
    """S-455 (Z-38 A-k8): Schalter der Zielmittelregel G-35 und k8-BD, nur der Gründer im eigenen Terminal; jede Funktion prüft das selbst
    (`handlung_weg.nur_gruender_terminal`)."""
    if a.aktion == "einschalten":
        return _ausgeben(controlling.zielmittel_einschalten_mensch(a.mensch, a.regel, a.grund))
    return _ausgeben(controlling.zielmittel_ausschalten_mensch(a.mensch, a.regel, a.grund))


def zielmittel_architekt_befehl(a):
    """Nachbesserung S-455, Befund 4: der Aufrufweg des Architekten für k8-BD (`erhoehen`, `budget.erhoehung_bis_d`) und den Block nach G-35 (`blocken`),
    nur mit `--als architekt` und Gruenders Wort im Chat. Jede Funktion prüft Schalter, Weg und Grundlage selbst (`controlling._architekt_mit_chat`); ohne den Weg
    des Architekten verweigert `controlling.zielmittel_architekt_ohne_weg`."""
    if not kern.architekt_auftrag():
        return _ausgeben(controlling.zielmittel_architekt_ohne_weg(a.mensch, _handlung(a)))
    if a.aktion == "erhoehen":
        return _ausgeben(controlling.erhoehung_bis_d(a.id, a.topf, a.betrag, a.regel))
    return _ausgeben(controlling.zielmittel_blocken(a.id, a.topf, a.regel, a.grund))


def zielhalt_befehl(a):
    """S-456 (A7): Schalter, der dem Architekten das Anhalten/Fortsetzen von Zielen erlaubt, nur der Gründer im eigenen Terminal
    (`handlung_weg.nur_gruender_terminal`)."""
    if a.aktion == "einschalten":
        return _ausgeben(controlling.ziel_anhalten_einschalten_mensch(a.mensch, a.grund))
    return _ausgeben(controlling.ziel_anhalten_ausschalten_mensch(a.mensch, a.grund))


def messakteur_befehl(a):
    """S-722 (k5-Messakteur): Schalter der vier Befugnisse am Messakteur, nur der Gründer im eigenen Terminal; jede Funktion prüft das selbst
    (`handlung_weg.nur_gruender_terminal`)."""
    if a.stand == messakteur.AN:
        return _ausgeben(messakteur.einschalten_mensch(a.mensch, a.befugnis, a.grund))
    if a.stand == messakteur.AUS:
        return _ausgeben(messakteur.ausschalten_mensch(a.mensch, a.befugnis, a.grund))
    print("REFUSED stand_noetig")
    return 2


def werkzeugschritt_befehl(a):
    """S-723 (k5-Werkzeug): Schalter der drei Werkzeugschritte des Architekten, nur der Gründer im eigenen Terminal; jede Funktion prüft das selbst
    (`handlung_weg.nur_gruender_terminal`)."""
    if a.stand == werkzeugschritt.AN:
        return _ausgeben(werkzeugschritt.einschalten_mensch(a.mensch, a.befugnis, a.grund))
    if a.stand == werkzeugschritt.AUS:
        return _ausgeben(werkzeugschritt.ausschalten_mensch(a.mensch, a.befugnis, a.grund))
    print("REFUSED stand_noetig")
    return 2


def mandatsblock_befehl(a):
    """S-479 (SV-24, k5-Mandatsblock): Schalter des Mandatsblocks des Architekten, nur der Gründer im eigenen Terminal; jede Funktion prüft das selbst
    (`handlung_weg.nur_gruender_terminal`)."""
    if a.aktion == "einschalten":
        return _ausgeben(mandatsblock.einschalten_mensch(a.mensch, a.grund))
    return _ausgeben(mandatsblock.ausschalten_mensch(a.mensch, a.grund))


def k6_befehl(a):
    """S-693 (Nachbesserung, Befund 1): `./firma k6 schalten <Schalter> an|aus --grund … --mensch gruender` für die drei Schalter der Kriterienänderung 4
    (`prozesse.K6_SCHALTER`) und `./firma k6 zieltore [--prozess PZ-n …] [--code <Code> …] --grund … --mensch gruender` für die Zieltor-Liste als Ganzes (ohne
    beide Listen leer, also streng). Nur der Gründer im eigenen Terminal; jede Funktion prüft das selbst (`handlung_weg.nur_gruender_terminal`)."""
    if a.aktion == "zieltore":
        return _ausgeben(prozesse.zieltore_setzen_mensch(a.mensch, a.prozess or [], a.code or [], a.grund))
    if a.stand == prozesse.AN:
        return _ausgeben(prozesse.k6_einschalten_mensch(a.mensch, a.schalter, a.grund))
    if a.stand == prozesse.AUS:
        return _ausgeben(prozesse.k6_ausschalten_mensch(a.mensch, a.schalter, a.grund))
    print("REFUSED stand_noetig")
    return 2


def k9_befehl(a):
    """S-817 (F-226 k1): `./firma k9 schalten <Schalter> an|aus --grund … --mensch gruender` für die Schalter aus `backlog.K9_SCHALTER`, nur der Gründer im eigenen
    Terminal (`handlung_weg.nur_gruender_terminal` in `backlog._k9_schalten`; der Wechsel steht in der Kette). `./firma k9 liste` zeigt alle K9_SCHALTER mit
    Stand (`an` oder `aus`, fail-closed wie `backlog.schalter_an`) und liest nur."""
    if a.aktion == "liste":
        print(json.dumps({"schalter": backlog.k9_liste()}, ensure_ascii=False, sort_keys=False))
        return 0
    return _ausgeben(backlog.k9_schalten_mensch(a.mensch, a.schalter, a.stand, a.grund))


def ziel(a):
    if a.aktion == "eroeffnen":  # S-552 (k2-Zeile 3.1): P1 beginnt mit einem Zielvorgang ZV-n
        return _ausgeben(zielphase.eroeffnen_mensch(a.mensch, a.thema))
    if a.aktion == "beenden":
        return _ausgeben(zielphase.beenden_mensch(a.mensch, a.id, a.grund))
    if a.aktion == "runde":  # S-553 (k2-Zeile 3.3): die Runde „Passend?“ mit ihren Rückfragen
        return _ausgeben(zielphase.runde_mensch(a.mensch, a.id))
    if a.aktion == "antworten":
        return _ausgeben(zielphase.antworten_mensch(a.mensch, a.id, a.nummer, a.urteil, a.antwort, a.begruendung, a.zurueck, a.k10_hash))
    if a.aktion == "teilfreigabe":  # S-546 (P1.9): nur der Gründer, auch unter der Vollmacht niemand sonst
        return _ausgeben(teilfreigabe.erteilen_mensch(a.mensch, a.id, a.frei, a.zurueck))
    if a.aktion == "anhalten":  # S-456 (A7): Gründer im eigenen Terminal ohne Schalter; der Architekt mit --als architekt nur bei eingeschaltetem Schalter
        if kern.architekt_auftrag():
            return _ausgeben(controlling.ziel_anhalten_architekt(a.id, a.grund, True))
        return _ausgeben(controlling.ziel_anhalten_mensch(a.mensch, a.id, a.grund))
    if a.aktion == "fortsetzen":
        if kern.architekt_auftrag():
            return _ausgeben(controlling.ziel_anhalten_architekt(a.id, a.grund, False))
        return _ausgeben(controlling.ziel_fortsetzen_mensch(a.mensch, a.id, a.grund))
    if a.aktion == "abnehmen":
        return _ausgeben(backlog.ziel_abnehmen_mensch(a.mensch, a.id, trotz=a.trotz, grund=a.grund))  # 0.16.6, OPL-51 (Befund 11): --trotz nur Gruender
    if a.aktion == "nachplanen":  # 0.13.0, Block 7: `--grund` ist Pflicht, das prüft backlog
        return _ausgeben(backlog.ziel_nachplanen_mensch(a.mensch, a.id, a.grund))
    if a.aktion == "akteur":  # S-722 (b): nur den Messakteur eines Zielkriteriums, ohne Anhalten; der Architekt hinter dem Schalter ziel_akteur
        return _ausgeben(messakteur.ziel_akteur_mensch(a.mensch, a.id, a.schluessel, a.misst))
    if a.aktion == "epic":
        return _ausgeben(backlog.epic_anlegen_mensch(a.mensch, a.id, a.was, a.fuer_wen, a.wozu, a.konsequenz, a.qualitaet, _kriterien(a.kriterium)))
    return _ausgeben(backlog.ziel_anlegen_mensch(a.mensch, a.was, a.fuer_wen, a.wozu, a.konsequenz, a.qualitaet, _kriterien(a.kriterium), a.etappe))


def planung_befehl(a):
    """Eintrag 038: Planung starten (Etappen 1 bis 12, 0.18.2), zeigen oder Impuls geben. Eintrag 046: Impuls mit Art ziele oder schnitt."""
    if a.aktion == "starten":
        return _ausgeben(planung.starten_mensch(a.mensch, a.etappen, a.einheiten, a.ziele))  # 0.15.0 (A2): --einheiten O,A, leer heißt alle; VZ-6: --ziele Z-1,Z-2, leer heißt alle
    if a.aktion == "impuls":
        return _ausgeben(planung.impuls_mensch(a.mensch, a.id, a.grund, a.art))
    if a.aktion == "entfernen":
        return _ausgeben(planung.entfernen_mensch(a.mensch, a.id, a.ziel))
    if a.aktion == "go-vorab":  # 0.13.0, Block 9: nur Gruender; Prüfung zu 0.13.0: ohne Vorbedingung; 0.14.0: der Stab prüft danach je go-Schritt
        return _ausgeben(planung.go_vorab_mensch(a.mensch, a.id, a.grund))
    if a.aktion == "go-vorab-widerrufen":
        return _ausgeben(planung.go_vorab_widerrufen_mensch(a.mensch, a.id, a.grund))
    if a.aktion == "go-vorab-schalten":  # S-711: Schalter des Go vorab, nur der Gründer im eigenen Terminal (die Funktion prüft es selbst)
        return _ausgeben(planung.go_vorab_schalten_mensch(a.mensch, a.id, a.kriterium, a.grund))
    if a.aktion == "go-vorab-widerrufen-architekt":  # S-711 (k3-Widerruf): nur der Architekt mit --als architekt, Schalter go_vorab_widerruf_architekt
        return _ausgeben(planung.go_vorab_widerrufen_architekt(a.id, a.befund))
    if a.aktion == "zurueckstellen":  # 0.16.6, OPL-51 (Befund 10): nur Gruender, ein Zielkriterium gilt in dieser Planung als gedeckt
        return _ausgeben(planung.zurueckstellen_mensch(a.mensch, a.id, a.kriterium, a.grund))
    if a.aktion == "zurueckstellung-zuruecknehmen":  # Nachbesserung S-484 (Eintrag 108): nur der Gründer im eigenen Terminal, die Funktion prüft es selbst
        return _ausgeben(planung.zurueckstellung_zuruecknehmen_mensch(a.mensch, a.id, a.kriterium, a.grund))
    if a.grafik and not a.id:  # S-615
        print("REFUSED id_noetig")
        return 2
    code = _ausgeben(planung.zeigen_mensch(a.id))
    if a.grafik and code == 0:
        with kern.lesen() as db:
            print(planung.grafik(db, a.id), end="")
    return code


def story_befehl(a):
    """Eintrag 046: eine angehaltene Story fortsetzen (nur Gruender oder das Sparring im eigenen Terminal). `--grund` ist der Hinweis an den nächsten T-UT, Pflicht prüft backlog.
    S-459: `--an` nur mit eingeschaltetem Schalter `fortsetzen_k9` (backlog prüft). S-1331: `--an` trägt `bauend` mit um.
    S-467 (Nachbesserung, Befund 3): `entsperren <story> --grund … [--beleg AS-n]` nur der Architekt mit `--als architekt` und Dauerauftrag, nur bei
    eingeschaltetem Schalter; jede Weigerung prüft `backlog.story_entsperren` selbst.
    E2b: `extern-abnehmen <story> --ref <commit> --grund … --mensch gruender` oder mit `--liste <datei>` statt der Kennung; die Funktion prüft den Weg selbst
    (`handlung_weg.nur_gruender_terminal`)."""
    if a.aktion == "extern-abnehmen":
        return _extern_abnehmen(a)
    if not a.id:  # wie vorher am Parser: ohne Kennung ein Aufruffehler, Exit 2, nichts in der Kette
        print("REFUSED id_noetig")
        return 2
    if a.aktion == "entsperren":
        return _ausgeben(backlog.story_entsperren(a.id, a.grund, a.beleg))
    return _ausgeben(backlog.fortsetzen_mensch(a.mensch, a.id, a.grund, **({"an": a.an} if getattr(a, "an", "") else {})))


def _extern_abnehmen(a):
    """E2b: eine Story (`<S-n>`) oder eine Liste (`--liste`, eine Kennung je Zeile) als von außen gebaut abnehmen. Die Liste gibt je Story eine JSON-Zeile aus
    und endet nach der ersten Weigerung (`backlog.extern_abnehmen_liste`); Exit 0 nur, wenn jede DECIDED ist."""
    if bool(a.liste) == bool(a.id):
        print("REFUSED aufruf_ungueltig")
        return 2
    if not a.liste:
        return _ausgeben(backlog.extern_abnehmen_mensch(a.mensch, a.id, a.ref, a.grund))
    try:
        zeilen = Path(a.liste).read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeDecodeError):
        print("REFUSED liste_unlesbar")
        return 1
    kennungen = [z.strip() for z in zeilen if z.strip() and not z.strip().startswith("#")]
    if not kennungen:
        print("REFUSED liste_leer")
        return 1
    ergebnisse = backlog.extern_abnehmen_liste(a.mensch, kennungen, a.ref, a.grund)
    for kennung, antwort in ergebnisse:
        print(json.dumps({"id": kennung, "status": antwort["status"], "grund": antwort["grund"], "daten": antwort["daten"]}, ensure_ascii=False, sort_keys=True))
    return 0 if all(antwort["status"] == "DECIDED" for _, antwort in ergebnisse) else 1


def story_entsperren_befehl(a):
    """S-467 (Nachbesserung, Befund 3): `./firma story-entsperren einschalten|ausschalten --grund "…" --mensch gruender`, nur der Gründer im eigenen Terminal; die
    Funktion prüft den Weg selbst (`handlung_weg.nur_gruender_terminal`)."""
    if a.aktion == "einschalten":
        return _ausgeben(backlog.entsperren_einschalten_mensch(a.mensch, a.grund))
    return _ausgeben(backlog.entsperren_ausschalten_mensch(a.mensch, a.grund))


def _aussen_text(d):
    """Eintrag 052: was Gruender ausführt und was zurückkommt. Pfade relativ zur Firma."""
    zeilen = [f"{d['id']} [{d['art']}] {d['status']} zu {d['bezug']} von {d['von']}, für {d['bediener']}, seit {d['erstellt']}",
              f"  Zweck: {d['zweck']}", f"  Erwartet: {d['erwartet']}",
              f"  Wirkung nach außen (Angabe beim Anlegen): {d['wirkung'] or 'keine Angabe, Bestand'}"]  # S-414 (SV-03): Gruender sieht sie vor dem Beginnen
    if d.get("kriterium"):  # 0.13.0, Block 7: von der Plattform angelegte Messung
        zeilen.append(f"  Kriterium: {d['kriterium']}, angelegt bei Beginn von {d['faellig']}")
    if d.get("messbar") and d["status"] in aussen.OFFEN:  # Prüfung zu 0.13.0 (R2-3): erst messen, wenn der Bezug fertig ist
        zeilen.append("  Messbar: ja, alles darunter ist am Ende" if d["messbar"]["jetzt"] else
                      f"  Messbar: noch nicht, erst messen, wenn alles darunter am Ende ist (offen: {', '.join(d['messbar']['offen'])})")
    if d["paket_ordner"]:
        zeilen.append(f"  Paket: {d['paket_ordner']}/ ({len(d['paket_dateien'])} Dateien, sha256 {d['paket_sha256']}, Quelle {d['paket']})")
        zeilen += [f"    {p['datei']}  {p['bytes']} Bytes  {p['sha256'][:16]}" for p in d["paket_dateien"]]
    else:
        zeilen.append("  Paket: keins")
    if d["ergebnis_ordner"]:
        zeilen.append(f"  Ergebnis: {d['ergebnis_ordner']}/")
        zeilen += [f"    {e['datei']}  {e['bytes']} Bytes  {e['sha256'][:16]}" for e in d["ergebnis"]]
    if d.get("bedient_von"):  # 0.13.0, Block 4: Gruender, das Sparring oder der Architekt (Mandat 0.5)
        zeilen.append(f"  Bedient von: {d['bedient_von']}")
    if d["art"] == "go":  # 0.13.0, Block 9: Go, Widerruf, Ablagen
        zeilen += _go_zeilen(d)
    elif d.get("kein_go"):  # Prüfung zu 0.13.0 (R4-4)
        zeilen.append(f"  {d['kein_go']}")
    if d["notiz"]:
        zeilen.append(f"  Notiz: {d['notiz']}")
    if d["grund"]:
        zeilen.append(f"  Abgelehnt ({d.get('bedient_von') or d['mensch']}): {d['grund']}")
    if d["art"] == "go" and d.get("go_gilt"):
        zeilen += [f"  Weiter: ./firma aussen ablegen {d['id']} --mensch gruender (Ablageort `{aussen.ABLAGE_SCHLUESSEL}` in laufzeit/konfiguration.json)",
                   f"         ./firma aussen widerrufen {d['id']} --grund \"…\" --mensch gruender"]
    if d["status"] in aussen.OFFEN:
        go_offen = d["art"] == "go" and d["status"] == "anfrage"  # 0.13.0, Block 9: Beginnen ist bei go das Go, nur aus anfrage
        bindet = d.get("einwand_bindet")  # Nachprüfung zu 0.13.0 (N-2): nach einem Befund zum selben Paket nur Gruenders Go
        if go_offen and bindet:  # 0.14.0: gleich, wer den Befund vermerkt hat
            zeilen.append(f"  Zu genau diesem Paket steht ein Befund aus der Go-Prüfung ({bindet['aussenschritt']}, {bindet['pruefung']}): das Go gibst nur du")
        elif go_offen and d.get("go_pruefung_offen"):  # 0.14.0 (Rollenschnitt): Der Stab prüft, der Takt weckt ihn
            zeilen.append(f"  Go vorab {d['go_pruefung_offen']}: wartet auf die Inhaltsprüfung des Stabs, der Takt weckt ihn dafür; oder du gibst das Go selbst")
        elif go_offen and d.get("go_vorab_planung") and not d.get("go_pruefung_vermerk") and kern.ist_stab(d["von"]):  # 0.14.0: keine Selbstprüfung
            zeilen.append(f"  Go vorab {d['go_vorab_planung']}: Den Schritt hat der Stab angelegt, er prüft ihn nicht (go_selbst_angelegt): das Go gibst nur du")
        zeilen += [f"  Weiter: ./firma aussen beginnen {d['id']} --mensch gruender" + (" (das ist dein Go für genau dieses Paket, X6)" if go_offen else ""),
                   f"         ./firma aussen abschliessen {d['id']} --datei <Datei> [--datei …] [--notiz \"…\"]"
                   + (" --ergebnis erfuellt|nicht_erfuellt|offen [--wert …]" if d.get("kriterium") else "") + " --mensch gruender",  # 0.15.0, Baustein c
                   f"         ./firma aussen ablehnen {d['id']} --grund \"…\" --mensch gruender (oder sparring)"]
    zeilen.append(f"  {d['hinweis']}")
    return "\n".join(zeilen)


def _go_zeilen(d):
    """0.13.0, Block 9: das Go eines go-Schritts, ob es gilt, und wo das Paket abgelegt ist (Ort relativ zum Ablageort, nie ein Pfad dieses Rechners)."""
    vermerk = d.get("go_pruefung_vermerk")  # Prüfung zu 0.13.0: Vermerk unter dem Go vorab; 0.14.0 vom Stab, darum mit `von`
    vermerk_zeile = [f"  Go-Prüfung {vermerk['id']} von {vermerk['von']} ({vermerk['ergebnis']}, {vermerk['ts']}): {vermerk['notiz']}"] if vermerk else []
    if not d.get("go_sha256"):
        return ["  Go: noch keins. Beginnen gibt es, gebunden an sha256 des Pakets."] + vermerk_zeile
    zeile = f"  Go: {d['go_von']} am {d['go_zeit']} für sha256 {d['go_sha256']}" + (f", Planung {d['go_planung']}" if d.get("go_planung") else "")
    zeile += ", gilt" if d.get("go_gilt") else f", gilt nicht ({d.get('go_grund', '')})"
    zeilen = [zeile, *vermerk_zeile]
    if d.get("go_widerrufen"):
        zeilen.append(f"  Widerrufen am {d['go_widerrufen']} ({d['go_widerruf_von']}): {d['go_widerruf_grund']}")
    zeilen += [f"  Abgelegt: {g['id']} nach {aussen.ABLAGE_SCHLUESSEL}/{g['ort']}/ am {g['ts']} ({g['bytes']} Bytes, sha256 {g['paket_sha256']})" for g in d.get("ablagen") or []]
    return zeilen


def kriterium_befehl(a):
    """0.15.0, Baustein c (C6): `./firma kriterium ergebnis <Eintrag> <Schlüssel> --status … --beleg … [--wert …] [--notiz …]`."""
    if werkzeugschritt.im_schritt():  # S-724 (d): derselbe Schreibweg im Werkzeugschritt des Architekten
        return _ausgeben(werkzeugschritt.kriterium_ergebnis(a.id, a.schluessel, a.status, a.beleg, a.wert, a.notiz))
    return _ausgeben(backlog.kriterium_ergebnis_mensch(a.mensch, a.id, a.schluessel, a.status, a.beleg, a.wert, a.notiz))


def aussen_befehl(a):
    """Eintrag 052: Außenschritte zeigen (ohne Identität), als Gruender beginnen oder abschließen, als Gruender oder Sparring ablehnen.
    0.13.0, Block 9: als Gruender ein Go widerrufen oder das Paket mit gültigem Go am Ablageort ablegen."""
    if a.aktion == "arbeitsplatz-erteilen":  # S-441 (SV-08)
        return _ausgeben(aussen.arbeitsplatz_erteilen_mensch(a.mensch, a.schluessel))
    if a.aktion == "arbeitsplatz-widerrufen":
        return _ausgeben(aussen.arbeitsplatz_widerrufen_mensch(a.mensch, a.id))
    if a.aktion == "arbeitsplatz-abschliessen":  # S-441 (SV-09): bedient der Browser-Arbeitsplatz, ohne --mensch
        return _ausgeben(aussen.abschliessen_arbeitsplatz(a.id, a.sha256, a.signatur, a.notiz))
    if a.aktion == "live-abgleichen":  # S-1036 (Z41-k5, K14): liest den Live-Stand zurück, prüft keinen Menschen
        return _ausgeben(aussen.live_abgleichen(a.id))
    if a.aktion == "beginnen":
        return _ausgeben(aussen.beginnen_mensch(a.mensch, a.id))
    if a.aktion == "widerrufen":
        return _ausgeben(aussen.widerrufen_mensch(a.mensch, a.id, a.grund))
    if a.aktion == "widerrufen-architekt":  # S-711 (k3-Widerruf): nur der Architekt mit --als architekt, Schalter go_widerruf_architekt
        return _ausgeben(aussen.widerrufen_architekt(a.id, a.befund))
    if a.aktion == "kriterium-nachtragen":  # S-722 (c): nur der Architekt mit --als architekt, Schalter kriterium_nachtragen
        return _ausgeben(messakteur.kriterium_nachtragen_architekt(a.id, a.kriterium))
    if a.aktion == "zweck":  # S-722 (d): nur der Architekt mit --als architekt bei einem Impuls, Schalter zweck_impuls
        return _ausgeben(messakteur.zweck_ueberarbeiten_architekt(a.id, a.zweck, a.impuls))
    if a.aktion == "ablegen":
        return _ausgeben(aussen.ablegen_mensch(a.mensch, a.id))
    if a.aktion == "abschliessen":
        return _ausgeben(aussen.abschliessen_mensch(a.mensch, a.id, a.datei or [], a.notiz, a.ergebnis, a.wert, a.grund))  # 0.15.0: Ergebnis je Kriterium; S-442: grund
    if a.aktion == "ablehnen":
        return _ausgeben(aussen.ablehnen_mensch(a.mensch, a.id, a.grund))
    if a.aktion == "zeigen":
        antwort = aussen.zeigen_mensch(a.id)
        if antwort["status"] == "DECIDED":
            print(_aussen_text(antwort["daten"]))
            return 0
        return _ausgeben(antwort)
    antwort = aussen.liste_mensch(a.status)
    if antwort["status"] == "DECIDED":
        for z in antwort["daten"]["aussenschritte"]:
            print(f"{z['id']} [{z['art']}] {z['status']} zu {z['bezug']} von {z['von']}, für {z['bediener']}, seit {z['erstellt']}")
        print(f"{len(antwort['daten']['aussenschritte'])} Außenschritte, Status {a.status or 'alle'}")
        return 0
    return _ausgeben(antwort)


def verwerfen_befehl(a):
    """Eintrag 048: Ziel, Epic, Feature oder Story verwerfen (nur Gruender oder das Sparring im eigenen Terminal). `--grund` ist Pflicht, das prüft backlog.
    0.13.0, Block 8: `--nach-lauf` merkt vor, wenn nur ein Lauf oder lebender Claim hindert; `--trotz-fortsetzung` übersteuert eine frische Fortsetzung."""
    return _ausgeben(backlog.verwerfen_mensch(a.mensch, a.id, a.grund, nach_lauf=a.nach_lauf, trotz_fortsetzung=a.trotz_fortsetzung))


def werkstatt_befehl(a):
    """S-654: `./firma werkstatt raeumen` entfernt die sauberen Arbeitsbäume abgenommener und verworfener Stories (`werkstatt.alle_raeumen`)."""
    return _ausgeben(werkstatt.nachholen())


def messlauf_container_befehl(a):
    """S-767: den Container-Lauf der Messläufe (`messlauf_container`) ein- und ausschalten; Gruender oder der Architekt auf Gruenders Wort im Chat."""
    return _ausgeben(messlauf.container_schalten_mensch(a.mensch, "an" if a.aktion == "einschalten" else "aus"))


def sicherung_befehl(a):
    """RS-04 (Gruender 09.12.): `./firma sicherung wiederherstellen --mensch gruender` spielt die DB-Sicherung vor dem letzten Einspielen zurück
    (`einspielen.sicherung_wiederherstellen_mensch`), nur der Gründer im eigenen Terminal; die Funktion verweigert jeden anderen Weg selbst.
    U15b (Umzug WSL): `./firma sicherung umzug --mensch gruender` baut das Umzugsarchiv mit `laufzeit/detail/` und `laufzeit/laeufe/`
    (`sicherung.umzug_sichern`); auch sie prüft den Weg selbst (`handlung_weg.lesen_nur_terminal`)."""
    if a.aktion == "umzug":
        return _ausgeben(sicherung.umzug_sichern(mensch=a.mensch))
    return _ausgeben(einspielen.sicherung_wiederherstellen_mensch(a.mensch))
def messlauf_fernvergabe_befehl(a):
    """S-782: die Fernvergabe der Messläufe (`messlauf_fernvergabe`) ein- und ausschalten; nur der Gründer im eigenen Terminal."""
    return _ausgeben(messlauf.fernvergabe_schalten_mensch(a.mensch, "an" if a.aktion == "einschalten" else "aus"))


def rechner_befehl(a):
    """O168 (OPL-168): `./firma rechner setzen <kennung> --mensch gruender` schreibt den Schlüssel `rechner` in laufzeit/konfiguration.json
    (`container_lauf.rechner_setzen_mensch`, nur der Gründer im eigenen Terminal, auch unter STOP); `./firma rechner zeigen` liest ihn
    (`container_lauf.rechner_zeigen`). Exit-Codes, abweichend vom allgemeinen Exit 1 im Kopf dieser Datei: setzen endet bei einer Konfiguration, die kein
    JSON-Objekt ist (`konfiguration_kein_objekt`), mit Exit 3, wie bis O168 `rechner_tun` in `umzug/einrichten.sh`. zeigen mit einer Kennung ist ein falscher
    Aufruf (Exit 2)."""
    import container_lauf
    if a.aktion == "zeigen":
        if a.kennung:
            print("REFUSED aufruf_ungueltig")
            return 2
        return _ausgeben(container_lauf.rechner_zeigen())
    antwort = container_lauf.rechner_setzen_mensch(a.mensch, a.kennung)
    code = _ausgeben(antwort)
    if antwort["status"] == "REFUSED" and antwort["grund"] == container_lauf.KONFIGURATION_KEIN_OBJEKT:
        return 3
    return code


def befund_befehl(a):
    """S-912 (BF-481): `./firma befund schliessen <BF-n> --beleg "ML-n Datei:Zeile" --grund "…" --mensch gruender`, nur der Gründer im eigenen Terminal
    (`rahmen.befund_schliessen_mensch`), für Befunde mit sicherheit=1, mit derselben Belegprüfung wie `resolve.evidence`."""
    import rahmen
    return _ausgeben(rahmen.befund_schliessen_mensch(a.mensch, a.id, a.beleg, a.grund))


def pruefumgebung_befehl(a):
    """Eintrag 039, Nachtrag: Prüfumgebung aus model/pruefumgebung.txt bauen (nur Mensch, mit Netz oder aus --quelle) oder zeigen."""
    if a.aktion == "bauen":
        if werkzeugschritt.im_schritt():  # S-724 (c): Kontext aus `werkzeugschritt.weg`
            return _ausgeben(werkzeugschritt.pruefumgebung_bauen(a.quelle, a.python))
        return _ausgeben(pruefumgebung.bauen_mensch(a.mensch, a.quelle, a.python))
    return _ausgeben(pruefumgebung.zeigen_mensch(a.python))


def umgebung_befehl(a):
    """U1a (Umzug WSL): Betriebsumgebung prüfen, nur lesend (`betriebsumgebung.umgebung_pruefen`). Exit-Codes dieses Befehls: 0 grün oder macOS (keine Prüfung);
    1 bei REFUSED und, abweichend vom allgemeinen Exit 1 im Kopf dieser Datei, auch bei DECIDED mit roter Umgebung („DECIDED, Umgebung rot“, `ok: false`)."""
    antwort = betriebsumgebung.umgebung_pruefen()
    code = _ausgeben(antwort)
    if antwort["status"] == "DECIDED" and not antwort["daten"]["ok"]:
        return 1
    return code


def produkt_befehl(a):
    """Eintrag 040: eine abgenommene Story von Hand in den Hauptzweig ihres Produkts vorspulen (nur Mensch, mit Nachweis).
    Eintrag 042: `uebernahme <ziel>` schreibt das Übernahmepaket für den Weg nach GitHub.
    Eintrag 049: `anlegen <name>` legt ein Produkt an, das nur in der Firma lebt; `regeln <name>` setzt seine Pflichtprüfungen und Fachreviews (ersetzt die angegebenen Listen, Prüfung zu 049).
    Eintrag 054: `abgleichen <name>` holt den Stand des laufenden Gerüsts nach `refs/geruest/kopf` im Produkt (Kopie des Gerüsts); eine Story führt ihn zusammen.
    Notfallpatch 0.19.0-2 (Entscheidung 087): `vorspulen <name>` spult den Hauptzweig per Fast-Forward auf `refs/geruest/kopf`, nur der Gründer im eigenen
    Terminal; vor dem Zweig des Werkzeugschritts, damit die Funktion dort selbst verweigert (`nur_gruender_terminal`) und nichts auf einen anderen Schritt fällt."""
    import integration
    if a.aktion == "vorspulen":
        return _ausgeben(integration.geruest_vorspulen_mensch(a.mensch, a.story))
    if a.aktion == "richten":  # S-723 (a): nur im Werkzeugschritt des Architekten, sonst nur_architekt
        return _ausgeben(werkzeugschritt.git_richten(a.story, a.anlass, a.zweig))
    if werkzeugschritt.im_schritt():  # S-723 (b), (c); S-724 (a): Kontext aus `werkzeugschritt.weg`
        if a.aktion == "integrieren":
            return _ausgeben(werkzeugschritt.integrieren(a.story))
        if a.aktion == "anlegen":
            return _ausgeben(werkzeugschritt.produkt_anlegen(a.story, aus_geruest=a.aus_geruest))
        if a.aktion == "regeln":
            if (a.keine_pruefung and a.pruefung) or (a.kein_fachreview and a.fachreview):
                raise kern.Verweigert("optionen_widersprechen", erwartet="--pruefung oder --keine-pruefung, --fachreview oder --kein-fachreview")
            return _ausgeben(werkzeugschritt.produkt_regeln(a.story, [] if a.keine_pruefung else a.pruefung, [] if a.kein_fachreview else a.fachreview))
        return _ausgeben(werkzeugschritt.uebernahme(a.story))
    if a.aktion == "abgleichen":
        return _ausgeben(integration.geruest_holen_mensch(a.mensch, a.story))
    if a.aktion == "uebernahme":
        return _ausgeben(integration.uebernahme_mensch(a.mensch, a.story))
    if a.aktion == "anlegen":
        return _ausgeben(integration.produkt_anlegen_mensch(a.mensch, a.story, aus_geruest=a.aus_geruest))
    if a.aktion == "regeln":  # Prüfung zu 049: Was fehlt, bleibt; leeren nur ausdrücklich
        if (a.keine_pruefung and a.pruefung) or (a.kein_fachreview and a.fachreview):
            raise kern.Verweigert("optionen_widersprechen", erwartet="--pruefung oder --keine-pruefung, --fachreview oder --kein-fachreview")
        return _ausgeben(integration.produkt_regeln_mensch(a.mensch, a.story, [] if a.keine_pruefung else a.pruefung, [] if a.kein_fachreview else a.fachreview))
    return _ausgeben(integration.integrieren_mensch(a.mensch, a.story))


def _rollen(texte):
    """Eintrag 049: je Rolle `Rolle|faehigkeit,faehigkeit|commit` oder `…|text`."""
    besetzung = []
    for text in texte or []:
        teile = [t.strip() for t in text.split("|")]
        if len(teile) != 3 or teile[2] not in ("commit", "text"):
            raise kern.Verweigert("rolle_form", erwartet="rolle|faehigkeit,faehigkeit|commit oder text")
        besetzung.append({"rolle": teile[0], "faehigkeiten": [f.strip() for f in teile[1].split(",") if f.strip()], "committet": teile[2] == "commit"})
    return besetzung


def team_befehl(a):
    """Eintrag 049: ein Team mit T-PO, T-AM und Besetzung gründen oder einen Umsetzer einstellen (nur Gruender oder das Sparring im eigenen Terminal).
    Prüfung zu 049: `ergaenzen` gibt einem Team aus dem Laufbetrieb weitere Rollen, Fähigkeiten des T-AM oder Produkte."""
    import hr
    if a.aktion == "anlegen":
        if not a.mandat and not a.rolle and not werkzeugschritt.im_schritt():  # S-1240: Standardvorlage statt pflichtfeld_leer:mandat_text
            return _ausgeben(hr.team_anlegen_standard_mensch(a.mensch, a.id, a.einheit, a.zweck))
        if werkzeugschritt.im_schritt():  # S-724 (b): Kontext aus `werkzeugschritt.weg`
            return _ausgeben(werkzeugschritt.team_anlegen(a.id, a.einheit, a.zweck, a.mandat, _rollen(a.rolle), a.am_faehigkeit or None, a.produkt or None))
        return _ausgeben(hr.team_anlegen_mensch(a.mensch, a.id, a.einheit, a.zweck, a.mandat, _rollen(a.rolle), a.am_faehigkeit or None, a.produkt or None))
    if a.aktion == "ergaenzen":
        return _ausgeben(hr.team_ergaenzen_mensch(a.mensch, a.id, _rollen(a.rolle) if a.rolle else None, a.am_faehigkeit or None, a.produkt or None))
    rollen = a.rolle or [""]
    if len(rollen) != 1:
        raise kern.Verweigert("eine_rolle", erwartet="--rolle <Rolle> genau einmal")
    if werkzeugschritt.im_schritt():  # S-724 (b), E1: eigener Schalter agent_anlegen
        if a.tut_rolle:  # O166: Der Werkzeugschritt des Architekten nimmt keine Rolle an; still übergehen hieße eine andere Rolle als verlangt
            raise kern.Verweigert("tut_rolle_im_werkzeugschritt", ersatz="Ohne --tut-rolle gilt die Ableitung aus Rechten und Fähigkeiten (O166, k2).")
        return _ausgeben(werkzeugschritt.agent_anlegen(a.id, a.team, rollen[0], a.zweck, a.mandat, a.faehigkeit or None, a.werkzeuge, a.modell, a.erfahrung))
    return _ausgeben(hr.agent_anlegen_mensch(a.mensch, a.id, a.team, rollen[0], a.zweck, a.mandat, a.faehigkeit or None, a.werkzeuge, a.modell, a.erfahrung,
                                             a.tut_rolle))


def plan(a):
    return _ausgeben(controlling.plan_setzen_mensch(a.mensch, a.ebene, a.id, a.topf, a.betrag))


def wochenbudget(a):
    """0.16.6, Teil 2: Wochenbudget je Einheit in USD. setzen nur Gruender (oder der Architekt auf Gruenders Wort im Chat), liste liest."""
    if a.aktion == "setzen":
        if not a.einheit or a.betrag is None:
            raise kern.Verweigert("einheit_und_betrag_noetig", erwartet="./firma wochenbudget setzen <Einheit> <usd> [--diese-woche] --mensch gruender")
        return _ausgeben(controlling.wochenbudget_setzen_mensch(a.mensch, a.einheit, a.betrag, a.diese_woche))
    return _ausgeben(controlling.wochenbudgets_liste())


def kosten(a):
    return _ausgeben(controlling.kosten_setzen_mensch(a.mensch, a.posten, a.art, a.jahreswert))


def eingang(a):
    if a.erledigen:
        return _ausgeben(bus.erledigen_mensch(a.mensch, a.erledigen))
    return _ausgeben(bus.eingang_mensch(a.mensch))


def dauerauftrag_befehl(a):
    """0.14.0, Baustein 2, Teil K2: Dauerauftrag an den Architekten. Erteilen und widerrufen nur Gruender im eigenen Terminal."""
    if a.aktion == "erteilen":
        return _ausgeben(dauerauftrag.erteilen_mensch(a.mensch, [teil.strip() for wert in (a.umfang or []) for teil in wert.split(",") if teil.strip()], a.beginn, a.ende, a.notiz,
                                                      a.einheit, a.hoechstens_usd))
    if a.aktion == "widerrufen":
        return _ausgeben(dauerauftrag.widerrufen_mensch(a.mensch, a.id, a.grund))
    return _ausgeben(dauerauftrag.liste_mensch(a.id))


def vollmacht_befehl(a):
    """S-696: die Vollmacht des Architekten widerrufen (E16-15a) oder wieder in Kraft setzen (E16-15b). S-669: der Schalter für Außenschritte jeder Art außer go
    unter der Vollmacht, nur der Gründer im eigenen Terminal; die Funktion prüft den Weg selbst (`handlung_weg.nur_gruender_terminal`). S-667: ebenso der
    Schalter der zweiten Stimme."""
    if a.aktion == "aussen-einschalten":
        return _ausgeben(vollmacht.aussen_einschalten_mensch(a.mensch, a.grund))
    if a.aktion == "aussen-ausschalten":
        return _ausgeben(vollmacht.aussen_ausschalten_mensch(a.mensch, a.grund))
    if a.aktion == "beleg-einschalten":
        return _ausgeben(vollmacht.beleg_einschalten_mensch(a.mensch, a.grund))
    if a.aktion == "beleg-ausschalten":
        return _ausgeben(vollmacht.beleg_ausschalten_mensch(a.mensch, a.grund))
    funktion = vollmacht.setzen_mensch if a.aktion == "setzen" else vollmacht.widerrufen_mensch
    return _ausgeben(funktion(a.mensch, a.fassung, a.grund))


# --- Sichern, Update, Prüfen, Austausch -----------------------------------

def sichern(a):
    return _ausgeben(sicherung.sichern(a.frist))


def update(a):
    return _ausgeben(sicherung.update(a.ref, a.mensch))


def buendel_befehl(a):
    """BP2-S2.1: `./firma buendel uebernehmen <datei> <kopf>`, Rechte und Weigerungen in `einspielen.buendel_uebernehmen_mensch`."""
    return _ausgeben(einspielen.buendel_uebernehmen_mensch(a.mensch, a.datei, a.kopf, a.produkt))


def einspielen_befehl(a):
    """Patch 0.16.7, W6: Takt-Dienst anhalten (nur wenn geladen), update, pruefen, Takt starten (nur wenn er lief), Abschluss prüfen. Rechte wie update."""
    notfall = {f: getattr(a, f) for f in einspielen.NOTFALL_FELDER} if a.notfallpatch else None  # S-703
    if not a.vormerken:
        return _ausgeben(einspielen.einspielen(a.ref, a.mensch, notfall))
    try:  # S-628: der Befehl wartet; SIGTERM und SIGHUP wie Strg-C, damit die Vormerkung fällt
        with einspielen.abbruch_signale(_sigterm):
            return _ausgeben(einspielen.vormerken(a.ref, a.mensch, notfall))
    except KeyboardInterrupt:
        print("REFUSED beendet")
        return 1


def bericht(_):
    return _ausgeben(austausch.bericht())


def austausch_befehl(a):
    if a.aktion == "verbinden":
        return _ausgeben(austausch.verbinden(a.remote, a.mensch))
    return _ausgeben(austausch.senden() if a.aktion == "senden" else austausch.holen())


def _pruefung(name, ok, info=""):
    return {"pruefung": name, "ok": bool(ok), "info": str(info)}


def _team_fehler(kennung, team, m):
    """Eintrag 049: was an einem Team aus dem Laufbetrieb nicht stimmt. Offene Rollen sind kein Fehler."""
    import hr
    fehler = [] if team.get("unit") in m["units"] else [f"{kennung}: einheit"]
    for art, feld in (("po", "po_agent"), ("am", "teamcoach_agent")):
        blueprint, kette, _ = hr.TEAM_BLUEPRINTS[art]
        daten = m["agents"].get(team.get(feld) or "")
        if (daten is None or daten.get("status") == "archiviert" or daten.get("chain_link") != kette or str(daten.get("blueprint") or "").split("@")[0] != blueprint
                or not (kern.agenten_ordner() / f"{team.get(feld)}.md").exists()):
            fehler.append(f"{kennung}: {art}")
    if len(team.get("umsetzung") or []) > hr.UT_GRENZE:
        fehler.append(f"{kennung}: umsetzung")
    import integration
    fehler += [f"{kennung}: produkt:{p}" for p in team.get("produkte") or [] if p not in integration.bekannte_produkte(m)]  # Prüfung zu 049
    return fehler


def _modell_pruefen():
    """Agenten mit Profil, Modell und Datei; Eintrag 049: Teams aus dem Laufbetrieb und Konflikte des Laufbetriebs mit dem Modell als Fehler, offene Rollen als Hinweis."""
    import hr
    m = kern.modell()
    fehler, hinweise = [], []
    for kennung, daten in sorted(m["agents"].items()):
        if daten.get("status") == "archiviert":
            continue
        if kern.profil_von(daten, m) not in profile.PROFILE:
            fehler.append(f"{kennung}: profil")
        if kern.modell_von(daten, m) not in m["platforms"].get("modelle_gepinnt", []):
            fehler.append(f"{kennung}: modell")
        if not (kern.agenten_ordner() / f"{kennung}.md").exists():
            fehler.append(f"{kennung}: agentendatei")
    for kennung, team in sorted(m["teams"].items()):
        if team.get("quelle") == "laufzeit":
            fehler += _team_fehler(kennung, team, m)
            offen = hr.offene_rollen(kennung, m)
            if offen:
                hinweise.append(f"Hinweis: {kennung} hat offene Rollen: {', '.join(offen)}")
    fehler += list(m.get("laufzeit_konflikte") or [])
    return _pruefung("modell", not fehler, "; ".join(fehler + hinweise))


def _pfadmuster_argumente():
    """S-514 (N-11, Z-39 B-k6): was der Linter für die Pfadmuster der Fachreviews braucht. (Argumente, Regeln): `--produkt <name>=<ordner>` je Git-Repo unter
    `produkte/` mit gültigem Namen, außer `organisation` (das prüft der Linter am Gerüst selbst), und die Fachreviews aus dem Laufbetrieb (`./firma produkt
    regeln`, im Modell mit `ort` laufzeit) als [{id, produkt, pfade}]. Liest nur, ohne git: Der Linter vergleicht mit den Dateien im Ordner."""
    import prueflauf
    argumente = []
    ordner = kern.home() / "produkte"
    for repo in sorted(ordner.iterdir()) if ordner.is_dir() else []:
        if repo.is_dir() and (repo / ".git").exists() and prueflauf.NAME.fullmatch(repo.name) and repo.name != zustimmung.ORG_PRODUKT:
            argumente += ["--produkt", f"{repo.name}={repo}"]
    regeln = [{"id": r.get("id"), "produkt": r.get("produkt"), "pfade": r.get("pfade")}
              for r in kern.modell()["platforms"].get("fachreviews") or [] if isinstance(r, dict) and r.get("ort") == "laufzeit"]
    return argumente, regeln


def _linter():
    skript = kern.geruest() / "operator" / "uebergabe" / "linter" / "lint_model.py"
    if not skript.exists():
        return _pruefung("linter", False, "fehlt")
    venv = kern.home() / ".venv" / "bin" / "python3"
    argumente, regeln = _pfadmuster_argumente()
    datei = None
    try:
        if regeln:  # S-514: Die Regeln aus dem Laufbetrieb gehen als Datei an den Linter, die nach dem Lauf wieder fällt.
            with tempfile.NamedTemporaryFile("w", encoding="utf-8", prefix="pfadregeln-", suffix=".json", delete=False) as fh:
                datei = fh.name
                json.dump(regeln, fh, ensure_ascii=False)
            argumente += ["--regeln", datei]
        fertig = subprocess.run([str(venv if venv.exists() else sys.executable), "-I", str(skript), str(kern.geruest()), *argumente], capture_output=True, text=True,
                                stdin=subprocess.DEVNULL)
    finally:
        if datei:
            Path(datei).unlink(missing_ok=True)
    zeilen = fertig.stdout.strip().splitlines()
    return _pruefung("linter", fertig.returncode == 0, zeilen[-1] if zeilen else f"exit {fertig.returncode}")


def _plattformen():
    """Jeder Server antwortet über echten stdio-Austausch und meldet Werkzeuge."""
    server = str(Path(__file__).resolve().parent / "server.py")
    umgebung = dict(os.environ)  # 0.14.0: `tools/list` braucht keine Identität; der Server bekommt keine geliehene
    anfragen = (
        json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": mcp_stdio.PROTOKOLL}}) + "\n"
        + json.dumps({"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}}) + "\n"
    )
    fehler = []
    for plattform in profile.PLATTFORMEN:
        try:
            fertig = subprocess.run([sys.executable, server, plattform], input=anfragen, capture_output=True, text=True, env=umgebung, timeout=30)
            werkzeuge = json.loads(fertig.stdout.splitlines()[1])["result"]["tools"]
            if not werkzeuge:
                fehler.append(f"{plattform}: keine werkzeuge")
        except (subprocess.TimeoutExpired, ValueError, IndexError, KeyError):
            fehler.append(f"{plattform}: keine antwort")
    return _pruefung("plattformen", not fehler, "; ".join(fehler))


def _nicht_mitgeliefert():
    """Produkte der liefernden Firma, die eine aus dem Paket gegründete Firma nicht hat (nicht_mitgeliefert.json im Ordner model, geschrieben von
    paket/firma_gruenden.py). Sie gelten nicht als fehlender Produktordner; ist der Ordner da, gilt alles wie für jedes Produkt."""
    try:
        daten = json.loads((kern.geruest() / "model" / "nicht_mitgeliefert.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return set()
    liste = daten.get("produkte") if isinstance(daten, dict) else None
    return {n for n in liste if isinstance(n, str)} if isinstance(liste, list) else set()


def _produkte():
    """Eintrag 042 (Prüfung, Befunde 4 und 13), nur als Hinweis: Produkte mit Pflichtprüfung oder Fachreview ohne Ordner unter `produkte/` (etwa ein Tippfehler
    im Namen, dann gilt dort keine Pflicht) und Prüfumgebungen der Pflichtprüfungen, die nicht bereit sind.
    Eintrag 049, ebenso nur Hinweise: Produkte, die nur in der Firma leben (Register), solche ohne Hauptzweig oder Commit und solche ohne Pflichtprüfung.
    Prüfung zu 049, als erster Hinweis: Git-Repos unter `produkte/` ohne Zeile im Modell und ohne Register. Für sie gilt keine Pflichtprüfung, und ein Skript in
    der Sandbox kann so ein Repo anlegen (SCHNITTSTELLEN.md, Grenzen). Ein Fehler ist es nicht, weil Produkte von vor Eintrag 049 so aussehen (OFFEN.md, e049-19).
    Härtung zu 054, als Fehler: Produkte, deren Git-Konfiguration `prueflauf.git_konfiguration_unsicher` meldet, mit den Klassen, nie den Schlüsseln."""
    import fachreview
    import integration
    import prueflauf
    m = kern.modell()
    je_produkt, bekannt = prueflauf.produkt_pruefungen(m), prueflauf.pruefungen(m)
    firma = sorted(p.stem for p in kern.overlay_produkte_ordner().glob("*.json")) if kern.overlay_produkte_ordner().is_dir() else []
    namen = set(je_produkt) | {r["produkt"] for r in fachreview.regeln(m).values()} | set(firma)
    ordner = kern.home() / "produkte"
    # Härtung zu 054: Produkte mit unsicherer Git-Konfiguration machen die Prüfung rot; in ihnen ruft die Plattform kein git, auch hier nicht.
    unsicher = [b for b in (prueflauf.git_konfiguration_unsicher(p) for p in sorted(ordner.iterdir()) if p.is_dir()) if b] if ordner.is_dir() else []
    gesperrt = {b[0] for b in unsicher}
    fehlend = {n for n in namen | set(integration.produkte_aus_geruest(m)) if not (kern.home() / "produkte" / n / ".git").exists()}
    ohne = sorted((fehlend & namen) - _nicht_mitgeliefert())
    ohne_zweig = sorted(n for n in firma if n not in fehlend and n not in gesperrt and not integration.mit_commit(n))
    fremd = sorted(p.name for p in ordner.iterdir() if (p / ".git").exists() and p.name not in integration.bekannte_produkte(m)) if ordner.is_dir() else []
    umgebungen = sorted({bekannt[i]["umgebung"] for ids in je_produkt.values() for i in ids if i in bekannt and bekannt[i].get("umgebung")})
    nicht_bereit = [f"{u}: {pruefumgebung.zustand(u)['grund']}" for u in umgebungen if not pruefumgebung.zustand(u)["ok"]]
    kopie = sorted(n for n in ohne if n in integration.produkte_aus_geruest(m))  # Eintrag 052: Der Weg steht im Hinweis.
    hinter = sorted(n for n in integration.produkte_aus_geruest(m) if n not in fehlend and n not in gesperrt and integration.auf_geruest(n) is False)  # Eintrag 054
    teile = ([f"ohne Produktordner: {', '.join(ohne)}"] if ohne else []) + ([f"Prüfumgebung nicht bereit: {'; '.join(nicht_bereit)}"] if nicht_bereit else [])
    teile += [f"Kopie des Gerüsts anlegen: ./firma produkt anlegen {n} --aus-geruest --mensch gruender" for n in kopie]
    teile += [f"{n} steht nicht auf dem Gerüst: ./firma produkt abgleichen {n} --mensch gruender" for n in hinter]
    teile += [f"nur in der Firma: {', '.join(firma)}"] if firma else []
    teile += [f"ohne Hauptzweig oder Commit: {', '.join(ohne_zweig)}"] if ohne_zweig else []
    teile += [f"ohne Pflichtprüfung: {', '.join(n for n in firma if not je_produkt.get(n))}"] if any(not je_produkt.get(n) for n in firma) else []
    teile = ([f"ohne Zeile im Modell und ohne Register: {', '.join(fremd)}"] if fremd else []) + teile
    teile = [f"git_konfiguration_unsicher: {p} ({', '.join(k)})" for p, _, k in unsicher] + teile
    return _pruefung("produkte", not unsicher, "; ".join(teile) or "ok")


def _ablage():
    """S-442 (k4-Grenze): Befund zu `ablage_go` (fehlt, ungültig, in der Firma), als Hinweis wie bei den Produkten: Ohne Ablageort läuft die Firma, nur
    `aussen ablegen` verweigert. Nennt nie den Pfad."""
    import aussen
    stand = aussen.ablage_nennen()
    return _pruefung("ablage", True, "ok" if stand["gueltig"] else f"Befund: {stand['grund']}; {stand['pflichtschritt']}")


# Z-44 P0-2 (S-891): Was in der Wurzel der Firma liegen darf. Alles andere ist fremd: Stab-Sitzung, Architekt und Gruender lesen die Wurzel und das Postfach.
WURZEL_BEKANNT = frozenset({
    ".claude", ".venv", ".mcp.json", "CLAUDE.md", "firma", "firma.cmd", "geruest", "laufzeit", "postfach", "produkte", "sicherung", "werkstatt",
    ".gitignore", ".gitmodules",  # Git
})
# Shell- und Editor-Namen legt die Sandbox als leere Platzhalter an (reguläre Datei, Größe 0, kein Ordner); mit Inhalt oder als Ordner sind sie fremd.
# CLAUDE.local.md ist nie bekannt: erzeugen.py legt sie nicht an, und genau sie soll P0-2 schützen, denn Claude Code lädt sie.
# S-1320 (OPL-342): Einzige Ausnahme ist der Platzhalter der Bash-Sandbox (`_sandbox_platzhalter_claude_local`); er steht als Hinweis in der Info.
SANDBOX_CLAUDE_LOCAL = "CLAUDE.local.md"
WURZEL_PLATZHALTER = frozenset({".gitconfig", ".bashrc", ".bash_profile", ".profile", ".zshrc", ".zprofile", ".ripgreprc", ".vscode", ".idea"})
BRIEF_ART = "nachweis.brief_an_grundstruktur"


def _leerer_platzhalter(p):
    try:
        return p.is_file() and not p.is_symlink() and p.stat().st_size == 0
    except OSError:
        return False


def _sandbox_platzhalter_claude_local(p):
    """S-1320: `CLAUDE.local.md` als reguläre Datei (kein Link), 0 Byte und ohne Schreibbit für Eigentümer, Gruppe und andere. Zählt die Dateirechte,
    nicht `os.access`, damit das Ergebnis nicht am Nutzer hängt."""
    if p.name != SANDBOX_CLAUDE_LOCAL:
        return False
    try:
        st = p.lstat()
    except OSError:
        return False
    return stat.S_ISREG(st.st_mode) and st.st_size == 0 and not st.st_mode & (stat.S_IWUSR | stat.S_IWGRP | stat.S_IWOTH)


def wurzel_unbekannt(home):
    """Namen in der Wurzel der Firma, die weder zur Firma noch zu Git gehören noch ein Platzhalter der Sandbox sind, sortiert."""
    return sorted(p.name for p in Path(home).iterdir()
                  if p.name not in WURZEL_BEKANNT and not (p.name in WURZEL_PLATZHALTER and _leerer_platzhalter(p))
                  and not _sandbox_platzhalter_claude_local(p))


def briefe_ohne_kettenzeile(home, eintraege):
    """Dateien in `postfach/an-grundstruktur`, zu denen die Kette keine Zeile `nachweis.brief_an_grundstruktur` mit genau diesem Dateinamen trägt, sortiert.
    Ein Brief entsteht nur über `brief_an_grundstruktur`; was sonst dort liegt, hat niemand nachweisbar geschrieben."""
    ordner = Path(home) / "postfach" / "an-grundstruktur"
    belegt = {(e.get("daten") or {}).get("datei") for e in eintraege if e.get("art") == BRIEF_ART}
    return sorted(p.name for p in ordner.iterdir() if p.name not in belegt) if ordner.is_dir() else []


def _wurzel(kette_ok):
    """Z-44 P0-2: rot für jede unbekannte Datei in der Wurzel und jede Datei in `postfach/an-grundstruktur` ohne Kettenzeile `brief_an_grundstruktur`.
    Der geduldete Platzhalter `CLAUDE.local.md` (S-1320) macht nicht rot, steht aber als Hinweis in der Info."""
    home = kern.home()
    fremd = wurzel_unbekannt(home)
    ohne = briefe_ohne_kettenzeile(home, kern.nachweise_lesen()) if kette_ok else []
    teile = ([f"unbekannt in der Wurzel: {', '.join(fremd)}"] if fremd else []) + ([f"Brief ohne Kettenzeile: {', '.join(ohne)}"] if ohne else [])
    info = "; ".join(teile) or "ok"
    if _sandbox_platzhalter_claude_local(Path(home) / SANDBOX_CLAUDE_LOCAL):
        info += f"; Hinweis: {SANDBOX_CLAUDE_LOCAL} liegt leer und schreibgeschützt in der Wurzel (Platzhalter der Sandbox)"
    return _pruefung("wurzel", not teile, info)


@kern.antwortet
def _pruefen(modelle, nur_nachweis=False, kopf_vorher=""):
    """0.14.0, Baustein 2, Teil K4: Die Prüfung `nachweis` zählt den Altbestand und hält „null unbekannt“ ab der Grenze (`nachweis.altbestand_zaehlen`), vor dem
    eigenen Eintrag `cli.pruefen`. `nur_nachweis` (`--nachweis`): nur Kette und Nachweis, dazu die Zählung ganz in der Antwort. Gezählt wird nur eine heile Kette."""
    kette = kern.kette_pruefen()
    altbestand = nachweis.altbestand_zaehlen(kopf_vorher) if kette["ok"] else None
    ergebnisse = [_pruefung("kette", kette["ok"], kette["fehler"] or f"{kette['eintraege']} Einträge")]
    if not nur_nachweis:
        ergebnisse += [_modell_pruefen(), _linter(), _plattformen(), _produkte(), _ablage(), _wurzel(kette["ok"])]
        stand = detail.pruefung()  # 0.14.0, K3: fehlende Tagesdateien als „gelöscht“ oder „nicht gesichert“, rot nur bei verändertem Inhalt
        ergebnisse.append(_pruefung("detail", stand["ok"], stand["info"]))
    ergebnisse.append(_pruefung("nachweis", altbestand["ok"], nachweis.altbestand_text(altbestand)) if altbestand else _pruefung("nachweis", False, "nicht gezählt: Kette defekt"))
    if modelle and not nur_nachweis:
        probe = launcher.modellprobe()
        ergebnisse.append(_pruefung("modelle", probe["status"] == "DECIDED" and probe["daten"]["ok"], probe["grund"] or json.dumps(probe["daten"].get("modelle"), ensure_ascii=False)))
    ok = all(e["ok"] for e in ergebnisse)
    kern.nachweis("cli.pruefen", {"ok": ok, "pruefungen": {e["pruefung"]: e["ok"] for e in ergebnisse}}, akteur="pruefen")
    zaehlung = {"nachweis": altbestand} if nur_nachweis and altbestand else {}
    if not ok:
        raise kern.Verweigert("pruefung_fehlgeschlagen", ergebnisse=ergebnisse, **zaehlung)
    return {"ok": ok, "ergebnisse": ergebnisse, **zaehlung}


def pruefen(a):
    if a.archiv:
        return _ausgeben(sicherung.archiv_pruefen(a.archiv))
    return _ausgeben(_pruefen(a.modelle, a.nachweis, a.kopf_vorher))


def nachweis_befehl(a):
    """0.14.0, Baustein 2, Teil K4: Korrektur des Altbestands vor dem Grenzeintrag, durch den Menschen im eigenen Terminal (`--mensch`)
    oder den Architekten mit `--als architekt` auf Gruenders Wort im Chat (`nachweis._korrektur_befugt`)."""
    return _ausgeben(nachweis.korrektur_mensch(a.mensch, a.datei, a.grund))


def pruefvermerk_befehl(a):
    """S-666 (E7-f2): Prüfvermerk des Stabs als Nachweis der Art `pruefvermerk`. Nur der Stab, in seinem Lauf oder in der Stab-Sitzung."""
    return _ausgeben(nachweis.pruefvermerk_buchen(a.handlung, a.gegenstand, a.urteil, a.grund, architektenweg=_nennt_architektenweg(a)))


def _nennt_architektenweg(a):
    return any(getattr(a, name, "") for name in ("als", "dauerauftrag", "chat_klausel", "chat_zeit", "chat_sitzung", "vollmacht", "option_b"))


def eingriff_befehl(a):
    """S-670 (E7-i1): Betriebseingriff des Architekten melden. Nur der Architekt mit `--als architekt`, ohne Grundlage; erlaubt nichts."""
    grundlage = any(getattr(a, name, "") for name in ("dauerauftrag", "chat_klausel", "chat_zeit", "chat_sitzung", "vollmacht"))
    return _ausgeben(eingriff.melden(a.als, a.anlass, a.handlung, a.messung_vorher, a.messung_nachher, a.ruecknahme, a.folge, grundlage=grundlage))


# --- Aufbau ---------------------------------------------------------------

def _parser():
    p = argparse.ArgumentParser(prog="firma", description="Befehle der Firma. Menschliche Entscheidungen laufen über `firma freigabe`.")
    u = p.add_subparsers(dest="befehl", required=True)

    def neu(name, funktion, hilfe):
        teil = u.add_parser(name, help=hilfe)
        teil.set_defaults(funktion=funktion)
        return teil

    wege = []  # S-696: jeder Befehl mit dem Weg des Architekten; am Ende bekommt jeder ohne eigenes --grund eines

    def architekt_weg(teil):
        """0.14.0, Baustein 2, Teil K2: der eigene Weg des Architekten an jedem Befehl, der `--mensch` nimmt; seit der Nachprüfung (R1-3) auch an denen, die ohne
        Menschen handeln (takt, sitzung, stop, sichern, bericht, Modellprobe)."""
        teil.add_argument("--als", default="", help="architekt: Die Session des Architekten außerhalb der Firma handelt für Gruender; dazu genau eine Grundlage")
        teil.add_argument("--dauerauftrag", default="", help="mit --als architekt: Grundlage Dauerauftrag DA-n")
        teil.add_argument("--chat-klausel", default="", help=f"mit --als architekt: Grundlage Gruenders Wort im Chat, nur der Anweisungssatz, höchstens {dauerauftrag.KLAUSEL_MAX} Zeichen")
        teil.add_argument("--chat-zeit", default="", help="mit --chat-klausel: Zeitpunkt der Nachricht, ISO")
        teil.add_argument("--chat-sitzung", default="", help="mit --chat-klausel: Kennung der Chat-Sitzung")
        teil.add_argument("--vollmacht", action="store_true", help="mit --als architekt: Grundlage Vollmacht (S-647), dazu --grund; wirkt auf den Zeilen von E-16 mit Vollmacht ja und Bindung nur Terminal")
        teil.add_argument("--ruecknahme", default="", help="mit --vollmacht Pflicht (S-668): wie die Handlung zurückgenommen wird, eine von vier Formen: "
                                                           "„nicht rücknehmbar“, „./firma <Verb> …“, „git …“ oder der Pfad einer vorhandenen Datei im Ordner der Firma")
        wege.append(teil)

    def klausel(teil):
        teil.add_argument("--klausel", default="", help=f"nur in der Stab-Sitzung des Gründers (VZ-1b): sein Wort für diese Handlung, höchstens {kern.KLAUSEL_MAX} Zeichen")

    def mensch_noetig(teil):
        teil.add_argument("--mensch", required=True, choices=kern.MENSCHEN)
        architekt_weg(teil)
        klausel(teil)

    def mensch_standard(teil):
        teil.add_argument("--mensch", default="gruender", choices=kern.MENSCHEN)
        architekt_weg(teil)
        klausel(teil)

    t = neu("status", status, "kurzer Stand")
    t.add_argument("--json", action="store_true", help="Lane-Kennung und Lage als JSON")
    t.add_argument("--liegezeit", action="store_true", help="S-1314: Liegezeit je abgenommener Story und ihr Median als JSON, lesend")
    neu("lage", lage, "Lage des Unternehmens")
    neu("stand", stand_befehl, "Stand-Seite als HTML, lesend (S-615)").add_argument("--json", action="store_true", help="dieselben Daten als JSON")
    t = neu("retro", retro_befehl, "Protokoll einer beendeten Retro ausgeben, nur der Gründer im eigenen Terminal (S-615)")
    t.add_argument("aktion", choices=["protokoll"])
    t.add_argument("id", help="T-n")
    mensch_standard(t)
    t = neu("messregeln", messregeln_befehl, "Reihenfolge und Ausgang der Messungen eines Ziels prüfen, nur der Gründer im eigenen Terminal (S-477, S-532)")
    t.add_argument("aktion", choices=["pruefen"])
    t.add_argument("id", help="Z-n")
    t.add_argument("--wellen", required=True, help="Kriterien je Welle, etwa k2,k3;k1")
    t.add_argument("--messungen", default="", help="Messungsdatei für den Endstand")
    t.add_argument("--repo", default="", help="Arbeitsbaum des Endstands")
    mensch_standard(t)
    t = neu("detail", detail_befehl, "Sätze des Detailprotokolls lesen, nur der Gründer im eigenen Terminal (S-616)")
    t.add_argument("verweis", help="<Tag>#<Kennung> aus dem Feld detail der Kette, oder ein Lauf (L-n)")
    mensch_standard(t)
    neu("dashboard", dashboard_erzeugen, "Dashboards erzeugen").add_argument("--json", action="store_true", help="Kennzahlen als JSON ausgeben, gegen das Schema geprüft")
    t = neu("token", token, "Token und Kosten je UTC-Tag aus den Buchungen, lesend (0.15.0)")
    t.add_argument("--tage", type=int, default=tokenbericht.TAGE_STANDARD, help=f"so viele Tage bis heute, 1 bis {tokenbericht.TAGE_MAX}")
    neu("kette", kette, "Nachweiskette zu einem Ziel oder einer Story, lesend (F-63)").add_argument("kennung", help="Z-n oder S-n")
    neu("trace", trace, "Nachrichtenkette einer Spur lesen, lesend (G-56)").add_argument("kennung", help="Trace-ID TR-… oder Vorgang")
    t = neu("lauf", lauf, "einen Agentenlauf starten")
    t.add_argument("agent")
    t.add_argument("--auftrag", default="", help="Pflicht, außer beim Architekten auf dem Weg stab: dann aus der Freigabe")
    t.add_argument("--story", default="")
    t.add_argument("--sitzung", default="")
    t.add_argument("--kette", default="")
    t.add_argument("--topf", default="", choices=["", *launcher.TOEPFE])
    t.add_argument("--max-usd", type=float, default=None)
    t.add_argument("--max-turns", type=int, default=None)
    t.add_argument("--modell", default=None)
    t.add_argument("--weg", default="", choices=["", *launcher.WEGE_ARCHITEKT], help="nur für den Architekten, Pflicht: gruender (Gruender im eigenen Terminal) oder stab (mit --referenz)")
    t.add_argument("--referenz", default="", help="bei --weg stab: Freigabe A-n der Art architekt, von Gruender erteilt")
    t.add_argument("--mensch", default="", choices=["", *kern.MENSCHEN], help="bei --weg gruender")
    architekt_weg(t)
    t = neu("paketantrag", paketantrag, "Antrag des Paket-Linters um einen Zustand weiterführen, nur der Gründer im eigenen Terminal (S-601); "
                                        "schalter an|aus: Weg des Architekten ein- oder ausschalten, nur der Gründer im eigenen Terminal, ausgeliefert aus (S-603)")
    t.add_argument("datei", help="JSON {ziel, inhalt}; oder das Wort schalter (S-603)")
    t.add_argument("stand", nargs="?", default="", choices=["", "an", "aus"], help="nur nach schalter: an oder aus, dazu --grund")
    t.add_argument("--nach", default="", help="Pflicht beim Antrag: Zustand aus paketlinter_zustaende.json")
    t.add_argument("--junit", default="", help="JUnit-Datei der Rollentests, für rollentests_gruen")
    mensch_standard(t)
    t = neu("auftrag_an", auftrag_an, "Auftrag an eine Rolle in ihren Eingang legen, der Takt weckt sie; nur im eigenen Terminal (S-419)")
    t.add_argument("rolle")
    t.add_argument("--datei", required=True, help="Textdatei mit dem Auftrag (Anhang)")
    t.add_argument("--code", default="auftrag_an", help="Code aus model/codes.yaml mit Decke auto, nicht info.*")
    t.add_argument("--vorgang", default="")
    t.add_argument("--mensch", default="gruender", choices=kern.MENSCHEN)
    t = neu("takt", takt_starten, "fällige Arbeit starten")
    art = t.add_mutually_exclusive_group()
    art.add_argument("--einmal", action="store_true")
    art.add_argument("--dauer", action="store_true")
    t.add_argument("--pause", type=float, default=60)
    t.add_argument("--max-parallel", type=int, default=None)
    architekt_weg(t)  # Nachprüfung 0.14.0, R1-3; `--dauer` bleibt als ganzes Wort der Dauerlauf
    t = neu("waechter", waechter_pruefen, "Wächter: Is-alive-Herzschlag und Dauerbetrieb (Takt-Neustart unter WSL) prüfen, außerhalb des Takts")
    architekt_weg(t)
    t = neu("sitzung", sitzung_starten, "eine Sitzung durchführen")
    t.add_argument("id")
    architekt_weg(t)
    t = neu("freigabe", freigabe_befehl, "offene Freigaben entscheiden, nur im eigenen Terminal")
    t.add_argument("aktion", nargs="?", choices=["liste", "erteilen", "ablehnen"])
    t.add_argument("id", nargs="?")
    t.add_argument("--mensch", choices=kern.MENSCHEN)
    architekt_weg(t)
    klausel(t)  # M5a (S-387): wie bei den anderen Befehlen mit Zeile „ja“ in E-16
    t.add_argument("--grund", default="")
    t.add_argument("--impuls", default=None, choices=planung.IMPULS_ARTEN,
                   help="nur beim Ablehnen einer Planung (Eintrag 046): ziele, die Ziele gehen zurück auf Entwurf (Standard, außer der Planprüfer oder der Plan-Linter gilt für die Planung: dann Pflicht); schnitt, die Ziele bleiben freigegeben")
    t.add_argument("--status", default="offen")
    t.add_argument("--option-b", action="store_true",
                   help="nur mit --als architekt bei erteilen (S-487, R-11b): Planfreigabe nach blinder Prüfung; ohne Schalter des Gründers REFUSED option_b_aus")
    architekt_weg(neu("stop", stoppen, "Kill-Switch: STOP setzen, laufende Prozesse beenden"))
    mensch_standard(neu("start", starten, "STOP aufheben, nur im eigenen Terminal"))
    t = neu("stab", stab, "interaktive Session des Stabs-Agenten; mit rueckgabe, epic-anlegen oder zweites-auge ein Verb des Stabs, nur der Stab, "
                          "ausgeliefert aus (S-725); mit schalten dessen Schalter, nur der Gründer im eigenen Terminal")
    t.add_argument("aktion", nargs="?", choices=["rueckgabe", "epic-anlegen", "zweites-auge", "schalten"],
                   help="ohne: die Session; rueckgabe <PL-n>, epic-anlegen <Z-n>, zweites-auge <DL-n|N-n>; schalten <Verb> an|aus")
    t.add_argument("id", nargs="?", default="", help="Planung, Ziel, Durchlauf (DL-n) oder Nachricht mit Code der Decke decke (N-n); "
                                                     "bei schalten das Verb: rueckgabe, epic-anlegen oder zweites-auge")
    t.add_argument("stand", nargs="?", default="", help="bei schalten: an oder aus")
    t.add_argument("--grund", default="", help="Pflicht bei rueckgabe und schalten")
    t.add_argument("--art", default="schnitt", choices=planung.IMPULS_ARTEN, help="bei rueckgabe: nur schnitt, Art ziele gibt nur der Gründer")
    t.add_argument("--ergebnis", default="", help="Pflicht bei zweites-auge: das Ergebnis des Durchlaufs")
    for feld in ("was", "fuer-wen", "wozu", "konsequenz", "qualitaet"):
        t.add_argument(f"--{feld}", default="", help="bei epic-anlegen Pflicht")
    t.add_argument("--kriterium", action="append", help="bei epic-anlegen: schluessel|messbar|pruefart[|gruender], mehrfach, mindestens eines")
    t.add_argument("--permission-mode", dest="modus", default=None, choices=list(profile.STAB_SITZUNG_MODI),
                   help="ohne Aktion, nur mit eingeschaltetem k9-Schalter der vollen Stab-Sitzung (U17t): Modus statt des Auto-Modus")
    mensch_standard(t)
    t = neu("architekt", architekt, "interaktive Session des Architekten; mit lage die Lage für den Architekten, nur lesend (0.16.7)")
    t.add_argument("aktion", nargs="?", choices=["lage"], help="lage: Liegt bei Gruender, Blockaden, Läufe und Takt, Messläufe, Planungen, Lage und Budget")
    t.add_argument("--json", action="store_true", help="bei lage: dieselben Daten als JSON, mit dem Block signale für Skripte")
    mensch_standard(t)
    t = neu("sichern", sichern, "im Safe State sichern")
    t.add_argument("--frist", type=float, default=60)
    architekt_weg(t)
    t = neu("update", update, "Gerüst aktualisieren und neu erzeugen")
    t.add_argument("--ref", default="")
    mensch_standard(t)
    t = neu("sicherung", sicherung_befehl, "DB-Sicherung vor dem letzten Einspielen nach dem Code-Rückweg zurückspielen (RS-04): wiederherstellen, "
                                           "nur der Gründer im eigenen Terminal; umzug (U15b): eigenes Archiv nur mit laufzeit/detail/ und laufzeit/laeufe/ "
                                           "für den Umzug, im Safe State, nur der Gründer im eigenen Terminal, vor ./firma sichern; einspielen mit "
                                           "spawn.py --aus-sicherung … --umzug-archiv …")
    t.add_argument("aktion", choices=["wiederherstellen", "umzug"])
    mensch_standard(t)
    t = neu("einspielen", einspielen_befehl, "Neuen Stand einspielen (0.16.7): Takt-Dienst anhalten, update, pruefen, Takt wieder starten; Rechte wie update")
    t.add_argument("--ref", required=True, help="Tag, Zweig oder Commit des Gerüsts")
    t.add_argument("--notfallpatch", action="store_true",
                   help="Produktinhalt ohne Zustimmung einspielen (S-703): nur mit --mensch gruender im eigenen Terminal des Gründers, mit allen fünf Angaben")
    for feld in einspielen.NOTFALL_FELDER:
        t.add_argument(f"--{feld}", default="", help=f"nur mit --notfallpatch, Pflicht: {feld.capitalize()}")
    t.add_argument("--vormerken", action="store_true",
                   help=f"vormerken und warten: Der Takt startet nichts Neues, eingespielt wird, sobald nichts mehr läuft; verfällt nach {einspielen.VORMERKUNG_MIN} Minuten")
    mensch_standard(t)
    t = neu("buendel", buendel_befehl, "Bündel einer Vorarbeit übernehmen (BP2-S2.1): die Commits einer Git-Bundle-Datei als refs/buendel/<kopf> im Produkt ablegen, "
                                       "nie in den Hauptzweig; der Gründer im eigenen Terminal oder, nur bei eingeschaltetem k9-Schalter buendel_uebernehmen_architekt, "
                                       "der Architekt mit --als architekt --vollmacht (S-1745)")
    t.add_argument("aktion", choices=["uebernehmen"])
    t.add_argument("datei", help="Pfad der Bundle-Datei")
    t.add_argument("kopf", help="voller Commit-Hash, den das Bündel tragen muss")
    t.add_argument("--produkt", default="", help="Standard organisation")
    mensch_standard(t)
    t = neu("pruefen", pruefen, "Kette, Modell, Linter, Plattformen, Nachweis; mit --modelle echte Modellprobe; mit --archiv ein Archiv; mit --nachweis nur Kette und Nachweis")
    t.add_argument("--modelle", action="store_true")
    t.add_argument("--archiv", default="")
    t.add_argument("--nachweis", action="store_true", help="0.14.0: nur Kette und Nachweis, mit der ganzen Zählung des Altbestands vor dem Grenzeintrag")
    t.add_argument("--kopf-vorher", default="", help="Kopf der Kette vor dem Update (sha256); muss der Hash einer Zeile vor dem Grenzeintrag sein")
    architekt_weg(t)  # für die Modellprobe aus der Session des Architekten (Nachprüfung 0.14.0, R1-3)
    t = neu("nachweis", nachweis_befehl, "Korrektur des Altbestands vor dem Grenzeintrag anhängen (0.14.0): Mensch im Terminal oder Architekt auf Gruenders Wort im Chat")
    t.add_argument("aktion", choices=["korrektur"])
    t.add_argument("--datei", required=True, help="CSV mit genau den Spalten seq,klasse; Klassen: " + ", ".join(nachweis.KORREKTUR_KLASSEN))
    t.add_argument("--grund", default="", help="Pflicht, höchstens 200 Zeichen: warum, etwa „Zuordnung der Wrapper-Zeilen des Architekten“")
    mensch_noetig(t)
    architekt_weg(neu("bericht", bericht, "Bericht für die Grundstruktur schreiben"))
    t = neu("pruefvermerk", pruefvermerk_befehl, "Prüfvermerk des Stabs buchen, die zweite Stimme als Nachweis der Art pruefvermerk (S-666): nur der Stab, "
                                                 "in seinem Lauf oder in der Stab-Sitzung")
    t.add_argument("aktion", choices=["buchen"])
    t.add_argument("--handlung", default="", help="Pflicht: die geprüfte Handlung, etwa einspielen")
    t.add_argument("--gegenstand", default="", help="Pflicht: Kennung des Gegenstands, etwa A-12 oder Z-3")
    t.add_argument("--urteil", default="", help="Pflicht: " + " oder ".join(nachweis.PRUEFVERMERK_URTEILE))
    t.add_argument("--grund", default="", help="Pflicht: Begründung; sie steht im Nachweis")
    architekt_weg(t)  # nur damit der Weg des Architekten hier mit nur_stab verweigert statt am Parser zu scheitern
    t = neu("eingriff", eingriff_befehl, "Betriebseingriff des Architekten melden (S-670): nur der Architekt mit --als architekt, ohne Grundlage; "
                                         "erfasst den Eingriff, erlaubt keinen")
    t.add_argument("aktion", choices=["melden"])
    t.add_argument("--anlass", default="", help="Pflicht: Kennung einer Story (S-n) oder eines Außenschritts (AS-n), die es gibt")
    t.add_argument("--handlung", default="", help="Pflicht: was der Architekt ohne Befehl der Plattform getan hat")
    t.add_argument("--messung-vorher", default="", help="Pflicht: der gemessene Stand vor dem Eingriff")
    t.add_argument("--messung-nachher", default="", help="Pflicht: der gemessene Stand nach dem Eingriff")
    t.add_argument("--folge", default="", help="Pflicht: Kennung einer Story (S-n), die es gibt, oder Pfad einer vorhandenen Vorgabe-Datei im Ordner der Firma")
    architekt_weg(t)  # --als und --ruecknahme (Pflicht, eine der vier Formen aus E7-f4); eine Grundlage verweigert die Meldung selbst
    t = neu("austausch", austausch_befehl, "Bericht senden oder Impulse holen")
    t.add_argument("aktion", choices=["senden", "holen", "verbinden"])
    t.add_argument("remote", nargs="?", default="", help="Adresse des privaten Austausch-Repos, nur bei verbinden")
    mensch_standard(t)
    t = neu("ticket", ticket_befehl, "offene Tickets und Hindernisse zeigen (S-577), ein Recht an den Ticketverben ein- oder ausschalten (S-569), "
            "nur der Gründer im eigenen Terminal")
    t.add_argument("aktion", choices=["liste", "einschalten", "ausschalten"])
    t.add_argument("--recht", default="", help="Pflicht bei einschalten und ausschalten: " + ", ".join(tickets.RECHTE))
    t.add_argument("--grund", default="", help="Pflicht bei einschalten und ausschalten")
    mensch_standard(t)
    t = neu("anfrage", anfrage_befehl, "Eingang oder Versand der Anfragen von außen ein- oder ausschalten (S-1554), ausgeliefert aus, "
            "nur der Gründer im eigenen Terminal; zurückgehaltene Anfragen ansehen und verwerfen (S-1497), als Sicherheitsmeldung kennzeichnen (S-1501), "
            "Antwort ansehen und freigeben (S-1506)")
    t.add_argument("aktion", choices=["einschalten", "ausschalten", "zurueckgehalten", "lesen", "verwerfen", "kennzeichnen", "antwort", "freigeben"])
    t.add_argument("richtung", nargs="?", default="", help=f"{' oder '.join(anfrage_schalter.RICHTUNGEN)}; sonst die Kennung TK-n")
    t.add_argument("--summe", default="", help="Pflicht bei freigeben: die Prüfsumme aus anfrage antwort TK-n")
    t.add_argument("--grund", default="", help="Pflicht bei einschalten, ausschalten und verwerfen")
    mensch_standard(t)
    t = neu("partner", partner_befehl, "Austausch mit einem Partner je Kennung ein- oder ausschalten, ausgeliefert aus, und die Annahme eines Vertrags "
            "nachweisen (S-1630), nur der Gründer im eigenen Terminal")
    t.add_argument("aktion", choices=["einschalten", "ausschalten", "vertrag"])
    t.add_argument("kennung", nargs="?", default="", help="neutrale Kennung P-<Zahl>, nie ein Name")
    t.add_argument("--grund", default="", help="Pflicht bei einschalten und ausschalten")
    t.add_argument("--sha256", action="append", default=[], help="bei vertrag: Prüfsumme je Datei, wiederholbar")
    t.add_argument("--datum", default="", help="bei vertrag: Datum JJJJ-MM-TT")
    mensch_standard(t)
    t = neu("adhoc", adhoc_befehl, "Adhoc als Eigner schließen (S-590), das Schließen oder das Ersetzen (S-1664) ein- oder ausschalten, nur der Gründer im "
            "eigenen Terminal; ausgeliefert aus")
    t.add_argument("aktion", choices=["abschliessen", "einschalten", "ausschalten", "ersetzen-einschalten", "ersetzen-ausschalten"])
    t.add_argument("id", nargs="?", default="", help="AH-n bei abschliessen")
    t.add_argument("--beleg", default="", help="Pflicht bei abschliessen: in der Form des erwarteten Typs")
    t.add_argument("--grund", default="", help="Pflicht bei einschalten und ausschalten")
    mensch_standard(t)
    t = neu("konsequenzimpuls", konsequenzimpuls_befehl, "Recht von E-PO und E-AM auf den Konsequenzimpuls (S-582) ein- oder ausschalten, ausgeliefert aus, "
            "nur der Gründer im eigenen Terminal; wirkt nur zusammen mit konsequenzautomat true")
    t.add_argument("aktion", choices=["einschalten", "ausschalten"])
    t.add_argument("--grund", default="", help="Pflicht")
    mensch_standard(t)
    t = neu("p2", p2_befehl, "P2 mehrstufig (S-564), nur der Gründer im eigenen Terminal. "
            "Einschalten trifft jede Planung, die danach startet, und nach einem Impuls auch eine aus dem Bestand. Ohne Werkzeug für Beitrag und Prüfung endet sie nicht in einer Freigabe; Ausschalten löst sie nicht")
    t.add_argument("aktion", choices=["einschalten", "ausschalten", "pruefer-benennen", "pruefer-widerrufen", "beitraege", "impuls"])
    t.add_argument("id", nargs="?", default="", help="Agent bei pruefer-benennen und pruefer-widerrufen; einschalten oder ausschalten bei beitraege und impuls "
                                                     "(S-564, Rechte-Teil: die Werkzeuge p2_beitrag_abgeben und p2_impuls_geben, ausgeliefert aus)")
    t.add_argument("--grund", default="", help="Pflicht bei einschalten und ausschalten, auch bei beitraege und impuls")
    mensch_standard(t)
    t = neu("planpruefer", planpruefer_befehl, "Planprüfer (S-486), nur der Gründer im eigenen Terminal; werkzeug-einschalten und werkzeug-ausschalten (S-485, "
            "Rechte-Teil): die Werkzeuge planpruefung_lesen und pruefung_abgeben und der Weckweg des Planprüfers, ausgeliefert aus; "
            "Option b der Planfreigabe (S-487) ein- und ausschalten; k6-einschalten und k6-ausschalten: Kriterienänderung nach k6 (S-691, R-35), ausgeliefert aus; "
            "k6-zwischen-einschalten und k6-zwischen-ausschalten: Zwischenfreigaben der Art kriterium an einer Story beim Architekten, nur mit Prüfbericht "
            "(S-692, R-35), ausgeliefert aus, wirkt nur zusammen mit k6; ruecknahme-einschalten und ruecknahme-ausschalten (E1-c2, k11-33 Nr. 3): Rücknahme einer eigenen Planfreigabe durch den Architekten, ausgeliefert aus; "
            "b-setzen (Nachbesserung S-483, k7-Richtwert): B eines Ziels an seiner letzten erteilten Zielfreigabe, einmal je Zielfreigabe")
    t.add_argument("aktion", choices=["einschalten", "ausschalten", "benennen", "widerrufen", "bedingungen", "auftrag", "werkzeug-einschalten", "werkzeug-ausschalten",
                                      "option-b-einschalten", "option-b-ausschalten", "k6-einschalten", "k6-ausschalten", "k6-zwischen-einschalten",
                                      "k6-zwischen-ausschalten", "ruecknahme-einschalten", "ruecknahme-ausschalten", "b-setzen", "probelauf-widerrufen"])
    t.add_argument("id", nargs="?", default="", help="Agent bei benennen und widerrufen, PL-n bei bedingungen und auftrag, Z-n bei b-setzen, PPR-n bei probelauf-widerrufen")
    t.add_argument("auftrag", nargs="?", default="", help="Kennung des Auftrags im Planinhalt, bei auftrag")
    t.add_argument("--betrag", type=float, default=None, help="Pflicht bei b-setzen: B in EUR, größer 0; es gibt keinen Vorgabewert")
    t.add_argument("--grund", default="", help="Pflicht bei einschalten und ausschalten, auch bei werkzeug-einschalten und werkzeug-ausschalten, "
                                               "option-b-einschalten und option-b-ausschalten, k6-einschalten und k6-ausschalten, "
                                               "k6-zwischen-einschalten und k6-zwischen-ausschalten")
    mensch_standard(t)
    t = neu("zielmittel", zielmittel_befehl, "Zielmittelregel (S-455): Schalter G-35 (Erhöhung um den Restbedarf) und k8-BD (Erhöhung durch den Architekten bis D), "
                                             "ausgeliefert aus, nur der Gründer im eigenen Terminal")
    t.add_argument("aktion", choices=["einschalten", "ausschalten"])
    t.add_argument("regel", help="G-35, k8-BD oder k8-UB (E1-c2, k11-33 Nr. 11: Umbuchung durch den Architekten bis D)")
    t.add_argument("--grund", default="", help="Pflicht")
    mensch_standard(t)
    t = neu("zielmittel-architekt", zielmittel_architekt_befehl, "Zielmittelregel (S-455): erhoehen nach k8-BD bis höchstens D, blocken der nächsten Erhöhung "
                                                                 "nach G-35; nur der Architekt mit --als architekt und Gruenders Wort im Chat, je hinter dem Schalter "
                                                                 "des Gründers (ausgeliefert aus)")
    t.add_argument("aktion", choices=["erhoehen", "blocken"])
    t.add_argument("id", help="Ziel, etwa Z-3")
    t.add_argument("--topf", default="", help="Pflicht: " + " oder ".join(controlling.TOEPFE))
    t.add_argument("--betrag", type=float, default=None, help="Pflicht bei erhoehen: die neuen Zielmittel des Topfs in EUR")
    t.add_argument("--regel", default="", help="Pflicht: Regel-ID, bei erhoehen k8-BD, bei blocken " + ", ".join(controlling.BLOCK_REGELN))
    t.add_argument("--grund", default="", help="Pflicht bei blocken")
    mensch_standard(t)
    t = neu("zielhalt", zielhalt_befehl, "Schalter (S-456): der Architekt darf Ziele anhalten und fortsetzen, ausgeliefert aus, nur der Gründer im eigenen Terminal. "
            "Der Gründer selbst hält mit `./firma ziel anhalten <Z-n>` ohne Schalter an")
    t.add_argument("aktion", choices=["einschalten", "ausschalten"])
    t.add_argument("--grund", default="", help="Pflicht")
    mensch_standard(t)
    t = neu("dienstleister", dienstleister_befehl, "Dienstleisterregister (S-1495): liste zeigt Soll und Sperrzustand; kontakte setzt die Adressen eines Dienstleisters, "
                                                   "nur der Gründer im eigenen Terminal")
    t.add_argument("aktion", choices=["liste", "kontakte"])
    t.add_argument("id", nargs="?", default="", help="bei kontakte: Kennung im Register")
    t.add_argument("--adresse", action="append", help="bei kontakte: Adresse oder Konto, mehrfach; ersetzt die bisherigen")
    t.add_argument("--leeren", action="store_true", help="bei kontakte: alle Adressen und Konten entfernen (ohne --adresse)")
    mensch_standard(t)
    t = neu("messakteur", messakteur_befehl,"Schalter der Befugnisse am Messakteur (S-722): standard_messakteur, ziel_akteur, kriterium_nachtragen, zweck_impuls; "
                                             "ausgeliefert aus, nur der Gründer im eigenen Terminal")
    t.add_argument("aktion", choices=["schalten"])
    t.add_argument("befugnis", help=", ".join(messakteur.BEFUGNISSE))
    t.add_argument("stand", nargs="?", default="", help="an oder aus")
    t.add_argument("--grund", default="", help="Pflicht")
    mensch_standard(t)
    t = neu("werkzeugschritt", werkzeugschritt_befehl, "Schalter der Werkzeugschritte des Architekten (S-723, S-724): " + ", ".join(werkzeugschritt.ALLE_BEFUGNISSE)
            + "; ausgeliefert aus, nur der Gründer im eigenen Terminal")
    t.add_argument("aktion", choices=["schalten"])
    t.add_argument("befugnis", help=", ".join(werkzeugschritt.ALLE_BEFUGNISSE))
    t.add_argument("stand", nargs="?", default="", help="an oder aus")
    t.add_argument("--grund", default="", help="Pflicht")
    mensch_standard(t)
    t = neu("mandatsblock", mandatsblock_befehl, "Schalter des Mandatsblocks des Architekten (S-479, SV-24): eingeschaltet deckt ein Dauerauftrag nur Handlungen, "
                                                 "die auch im Block stehen; ausgeliefert aus, nur der Gründer im eigenen Terminal")
    t.add_argument("aktion", choices=["einschalten", "ausschalten"])
    t.add_argument("--grund", default="", help="Pflicht; beim Einschalten mit der Kennung des Antrags A-n (E1)")
    mensch_standard(t)
    t = neu("k6", k6_befehl, "Kriterienänderung 4 (S-693): schalten der Schalter " + ", ".join(prozesse.K6_SCHALTER) + " und zieltore (die Zieltor-Liste, "
                             "Zeile 5.4 der k2); ausgeliefert aus und ohne Liste, nur der Gründer im eigenen Terminal")
    t.add_argument("aktion", choices=["schalten", "zieltore"])
    t.add_argument("schalter", nargs="?", default="", help="bei schalten: " + ", ".join(prozesse.K6_SCHALTER))
    t.add_argument("stand", nargs="?", default="", help="bei schalten: an oder aus")
    t.add_argument("--prozess", action="append", help="bei zieltore: Kennung eines Prozesses (PZ-n), der Zieltor ist, mehrfach")
    t.add_argument("--code", action="append", help="bei zieltore: Code des Katalogs, der Zieltor ist, mehrfach; ohne --prozess und --code ist die Liste leer, "
                                                   "also streng")
    t.add_argument("--grund", default="", help="Pflicht: Wortlaut der Entscheidung des Gründers, er steht nur in der Tabelle, die Kette trägt sha256")
    mensch_standard(t)
    t = neu("k9", k9_befehl, "k9-Schalter (S-817, F-226): schalten setzt einen Schalter aus " + ", ".join(backlog.K9_SCHALTER) + " an oder aus, nur der Gründer im "
                             "eigenen Terminal; liste zeigt alle mit Stand")
    t.add_argument("aktion", choices=["schalten", "liste"])
    t.add_argument("schalter", nargs="?", default="", help="bei schalten: einer der K9-Schalter")
    t.add_argument("stand", nargs="?", default="", help="bei schalten: an oder aus")
    t.add_argument("--grund", default="", help="Pflicht bei schalten: Wortlaut der Entscheidung des Gründers, er steht nur in der Tabelle, die Kette trägt sha256")
    mensch_standard(t)
    t = neu("ziel", ziel,"Ziel oder Epic anlegen, Ziel abnehmen oder nach dem Abschluss seiner Planung nachplanen (0.13.0), Zielvorgang eröffnen oder beenden (S-552), seine Runde zeigen oder beantworten (S-553), seinen Antrag teilweise freigeben (S-546), ein Ziel anhalten oder fortsetzen (S-456), nur Mensch oder Architekt")
    t.add_argument("aktion", choices=["anlegen", "epic", "abnehmen", "nachplanen", "eroeffnen", "beenden", "runde", "antworten", "teilfreigabe", "anhalten", "fortsetzen",
                                      "akteur"])
    t.add_argument("id", nargs="?", default="", help="Ziel für epic, abnehmen, nachplanen, runde, antworten, anhalten, fortsetzen und akteur; Vorgang ZV-n für beenden; Antrag A-n für teilfreigabe")
    t.add_argument("--schluessel", default="", help="Pflicht bei akteur (S-722): Schlüssel des Zielkriteriums, etwa k1")
    t.add_argument("--misst", default="", help="Pflicht bei akteur (S-722): der neue Messakteur mit Zeile in platforms.messakteure, etwa Architekt; nur misst und ort "
                                                 "ändern sich, das Ziel wird nicht angehalten. Der Architekt mit --als architekt hinter dem Schalter ziel_akteur")
    t.add_argument("--thema", default="", help="Pflicht bei eroeffnen (S-552): Thema des Zielvorgangs")
    t.add_argument("--nummer", type=int, default=0, help="Pflicht bei antworten (S-553): laufende Nummer der Runde, `ziel runde` zeigt sie")
    t.add_argument("--urteil", default="", choices=["", *zielrunden.URTEILE], help="Pflicht bei antworten: passend oder zurueck")
    t.add_argument("--antwort", action="append", help="bei antworten: <Nummer der Rückfrage>=<Option>, mehrfach")
    t.add_argument("--begruendung", action="append", help="bei antworten: <Nummer des Befunds der Schwere hoch>=<Text>, mehrfach")
    t.add_argument("--zurueck", action="append", help="bei antworten mit Urteil zurueck: Teil der Vorlage, mehrfach; bei teilfreigabe: <Teil>=<Grund>, mehrfach")
    t.add_argument("--k10-hash", default="", help="bei antworten mit Urteil passend an einem Ziel mit Zielvorgang Pflicht (S-558): der Referenzwert der Fähigkeiten-Tabelle")
    t.add_argument("--frei", action="append", help="bei teilfreigabe (S-546): Teil, der frei ist, mehrfach; jeder offene Teil steht genau einmal in --frei oder --zurueck")
    t.add_argument("--grund", default="", help="Pflicht bei nachplanen: warum das Ziel noch einmal geplant wird; danach `./firma planung starten`. "
                                                "Pflicht bei abnehmen mit --trotz (0.16.6): warum Gruender trotz offenem Muss abnimmt")
    t.add_argument("--trotz", action="store_true",
                   help="bei abnehmen (0.16.6, nur Gruender): trotz eines Muss-Kriteriums, das nicht erfüllt ist, abnehmen, sonst REFUSED muss_nicht_erfuellt")
    mensch_standard(t)
    for feld in ("was", "fuer-wen", "wozu", "konsequenz", "qualitaet", "etappe"):
        t.add_argument(f"--{feld}", default="")
    t.add_argument("--kriterium", action="append", help="schluessel|messbar|pruefart[|gruender], mehrfach; gruender: die Werte setzt der Gründer (werte_von)")
    t = neu("planung", planung_befehl, "Planung starten, zeigen, Impuls geben, ein Ziel entfernen, ein Go vorab erteilen und widerrufen oder ein Zielkriterium "
                                        "zurückstellen (außer zeigen nur Mensch)")
    t.add_argument("aktion", choices=["starten", "zeigen", "impuls", "entfernen", "go-vorab", "go-vorab-widerrufen", "zurueckstellen", "go-vorab-schalten",
                                      "go-vorab-widerrufen-architekt", "zurueckstellung-zuruecknehmen"])
    t.add_argument("id", nargs="?", default="", help="Planung für zeigen, impuls, go-vorab, go-vorab-widerrufen, go-vorab-widerrufen-architekt, zurueckstellen "
                                                     "und zurueckstellung-zuruecknehmen; "
                                                     "bei go-vorab-schalten der Schalter (S-711): " + ", ".join(planung.GO_VORAB_SCHALTER))
    t.add_argument("kriterium", nargs="?", default="", help="bei zurueckstellen (0.16.6, nur Gruender): das Kriterium des Ziels oder Epics, etwa Z-3:k1; "
                                                             "es gilt in dieser Planung als gedeckt, --grund Pflicht. Bei zurueckstellung-zuruecknehmen "
                                                             "(Nachbesserung S-484, nur der Gründer im eigenen Terminal): das Kriterium, das erst die "
                                                             "Planfreigabe zurückgestellt hat; es ist danach wieder Pflicht, --grund Pflicht. "
                                                             "Bei go-vorab-schalten (S-711) an oder aus")
    t.add_argument("--grafik", action="store_true", help="bei zeigen (S-615): dazu der Plan als Mermaid-Text, Stories je Sprint und ihre Vorgängerinnen")
    t.add_argument("--etappen", type=int, default=0, help="1 bis 12, beim Starten (0.18.2)")
    t.add_argument("--einheiten", default="", help="beim Starten (0.15.0): beteiligte Einheiten mit Komma, etwa O,A; leer heißt alle. Nur genannte weckt der Takt in Phase B")
    t.add_argument("--ziele", default="", help="beim Starten (VZ-6): nur diese Ziele mit Komma, etwa Z-1,Z-2; leer heißt alle freigegebenen Ziele ohne Planung")
    t.add_argument("--grund", default="", help="Pflicht beim Impuls, bei go-vorab (0.13.0, Block 9: nur Gruender; danach prüft der Stab je go-Schritt und beginnt ihn, 0.14.0) und bei zurueckstellen (0.16.6)")
    t.add_argument("--art", default=None, choices=planung.IMPULS_ARTEN,
                   help="beim Impuls (Eintrag 046): ziele, die Ziele gehen zurück auf Entwurf (Standard); schnitt, die Ziele bleiben freigegeben, Phase B beginnt sofort")
    t.add_argument("--ziel", default="", help="Ziel für entfernen")
    t.add_argument("--befund", default="", help="Pflicht bei go-vorab-widerrufen-architekt (S-711, k3-Widerruf): der Befund, nur in der Tabelle")
    mensch_standard(t)
    t = neu("story", story_befehl, "Angehaltene Story fortsetzen (Eintrag 046), nur Mensch; blockierte Story entsperren (S-467), nur der Architekt mit "
                                   "--als architekt und Dauerauftrag, nur wenn der Gründer das Verb eingeschaltet hat (ausgeliefert aus); von außen gebaute "
                                   "Story als abgenommen buchen (extern-abnehmen, E2b), nur der Gründer im eigenen Terminal")
    t.add_argument("aktion", choices=["fortsetzen", "entsperren", "extern-abnehmen"])
    t.add_argument("id", nargs="?", default="", help="Story, etwa S-17; Pflicht außer bei extern-abnehmen mit --liste")
    t.add_argument("--grund", default="", help="Pflicht: Hinweis an den nächsten T-UT; bei entsperren der Grund, oder hindernis_entfallen mit --beleg; "
                                               "bei extern-abnehmen warum die Story außerhalb gebaut und abgenommen ist")
    t.add_argument("--beleg", default="", help="bei entsperren mit --grund hindernis_entfallen: der abgelehnte Außenschritt AS-n zum Hindernis (G-34)")
    t.add_argument("--ref", default="", help="Pflicht bei extern-abnehmen (E2b): der Commit, in dem die Story gebaut ist, 7 bis 40 Zeichen 0-9a-f; nur gespeichert")
    t.add_argument("--liste", default="", help="bei extern-abnehmen statt <S-n>: Datei mit einer Kennung je Zeile (leere Zeilen und # zählen nicht); je Story "
                                               "eine JSON-Zeile, Abbruch bei der ersten Weigerung außer unveraendert")
    t.add_argument("--an", default="", help="S-459, nur mit dem Schalter fortsetzen_k9 des Gründers: Zielagent genau dieser Runde, ein aktiver bauender T-UT "
                                            "des Teams, nicht der Agent der letzten Rückgabe und nicht der Fachreviewer; er wird bauend (S-1331); "
                                            "ohne Schalter fortsetzen_an_aus")
    mensch_standard(t)
    t = neu("story-entsperren", story_entsperren_befehl, "Schalter des Verbs story entsperren (S-467) ein- oder ausschalten, ausgeliefert aus, "
                                                          "nur der Gründer im eigenen Terminal")
    t.add_argument("aktion", choices=["einschalten", "ausschalten"])
    t.add_argument("--grund", default="", help="Pflicht: Wortlaut der Entscheidung des Gründers, er steht mit dem Zeitpunkt in der Tabelle")
    mensch_standard(t)
    t = neu("befund", befund_befehl, "Befund mit sicherheit=1 schließen (S-912): nur Gruender im eigenen Terminal, mit Beleg ML-n Datei:Zeile")
    t.add_argument("aktion", choices=["schliessen"])
    t.add_argument("id", help="Befund, etwa BF-465")
    t.add_argument("--beleg", default="", help="Pflicht: grüner Messlauf der Story nach dem Befund und Fundstelle, etwa `ML-4647 plattformen/rahmen.py:240`")
    t.add_argument("--grund", default="", help="Pflicht: Begründung")
    mensch_standard(t)
    t = neu("aussen", aussen_befehl, "Außenschritte: liste, zeigen; beginnen und abschliessen (mit Ergebnis) nur Gruender, ablehnen Gruender oder das Sparring (Eintrag 052); "
                                     "bei der Art go ist beginnen Gruenders Go, widerrufen und ablegen nur Gruender (0.13.0, Block 9)")
    t.add_argument("aktion", choices=["liste", "zeigen", "beginnen", "abschliessen", "ablehnen", "widerrufen", "ablegen",
                                      "arbeitsplatz-erteilen", "arbeitsplatz-widerrufen", "arbeitsplatz-abschliessen", "widerrufen-architekt",
                                      "kriterium-nachtragen", "zweck", "live-abgleichen"])
    t.add_argument("--kriterium", default="", help="Pflicht bei kriterium-nachtragen (S-722, nur der Architekt mit --als architekt, Schalter kriterium_nachtragen): "
                                                   "<Eintrag>:<Schlüssel> für einen offenen Messschritt ohne Kriterium")
    t.add_argument("--zweck", default="", help="Pflicht bei zweck (S-722, nur der Architekt mit --als architekt, Schalter zweck_impuls): der neue Zweck eines "
                                               "Schritts, der noch nicht begonnen ist")
    t.add_argument("--impuls", default="", help="Pflicht bei zweck (S-722): der Impuls IM-n der Planung des Bezugs, bei dem der Zweck überarbeitet wird")
    t.add_argument("--schluessel", default="", help="bei arbeitsplatz-erteilen: öffentlicher ed25519-Schlüssel, 64 Hex-Zeichen; nie der private")
    t.add_argument("--sha256", default="", help="bei arbeitsplatz-abschliessen: Prüfsumme des übertragenen Pakets")
    t.add_argument("--signatur", default="", help="bei arbeitsplatz-abschliessen: ed25519-Signatur über <AS-n>|<paket_sha256>, 128 Hex-Zeichen")
    t.add_argument("id", nargs="?", default="", help="Außenschritt, etwa AS-3; außer bei liste Pflicht")
    t.add_argument("--status", default="offen", help="bei liste: offen (Standard), leer für alle, oder anfrage, in_arbeit, abgeschlossen, abgelehnt")
    t.add_argument("--datei", action="append", help="bei abschliessen: Ergebnisdatei, mehrfach, höchstens 5; wird nach laufzeit/aussen/<AS-n>/ergebnis/ kopiert")
    t.add_argument("--notiz", default="", help="bei abschliessen: kurzer Befund, Pflicht ohne --datei")
    t.add_argument("--grund", default="", help="Pflicht bei ablehnen und widerrufen; bei abschliessen nur der Architekt am go-Schritt, "
                                               "dessen Go ohne Ablage erlischt (dann Pflicht); mit --vollmacht nur die Begründung der Vollmacht, "
                                               "bei abschliessen nie der Grund nach AS-160 (S-669)")
    t.add_argument("--ergebnis", default="", help="bei abschliessen eines Schritts mit Kriterium (0.15.0): erfuellt, nicht_erfuellt oder offen, Pflicht")
    t.add_argument("--wert", default="", help="bei abschliessen eines Schritts mit Kriterium: der gemessene Wert")
    t.add_argument("--befund", default="", help="Pflicht bei widerrufen-architekt (S-711, k3-Widerruf, nur der Architekt mit --als architekt): der Befund")
    mensch_standard(t)
    t = neu("kriterium", kriterium_befehl, "Ergebnis je Kriterium eintragen (0.15.0, Quelle messung): Gruender, das Sparring oder der Architekt mit --als architekt")
    t.add_argument("aktion", choices=["ergebnis"])
    t.add_argument("id", help="Eintrag, etwa Z-17 oder S-3")
    t.add_argument("schluessel", help="Schlüssel des Kriteriums, etwa k2; es gilt die aktuelle Fassung")
    t.add_argument("--status", default="", help="Pflicht: erfuellt, nicht_erfuellt oder offen")
    t.add_argument("--beleg", default="", help="Pflicht: Pfad mit Zeile oder Kennung (AS-n, ML-n, PR-n)")
    t.add_argument("--wert", default="", help="gemessener Wert")
    t.add_argument("--notiz", default="", help="steht nur in der Tabelle, die Kette trägt sha256")
    t.add_argument("--werkzeugschritt", default="", help="S-724 (d): mit --als architekt --dauerauftrag DA-n der Außenschritt AS-n der Art werkzeug, den der "
                                                         "Architekt unter diesem Dauerauftrag begonnen hat; hinter dem Schalter kriterium_ergebnis des Gründers")
    mensch_standard(t)
    t = neu("zustimmungen", zustimmungen_befehl, "Zustimmungen des Architekten, Regeln und Zustimmungsläufe je Version, nur lesen (Eintrag 054)")
    t.add_argument("--ergebnis", default="", help="nur zugestimmt, ausserhalb, freigegeben oder abgelehnt")
    t.add_argument("--id", default="", help="eine Zustimmung ZU-n mit allen Regeln, Pfaden und der Begründung")
    t.add_argument("--commit", default="", help="nur dieser Commit (7 bis 40 Zeichen des SHA)")
    t.add_argument("--alle", action="store_true", help=f"bis zu {zustimmung.ZEIGEN_MAX} statt {zustimmung.ZEIGEN_STANDARD}")
    t = neu("messlaeufe", messlaeufe_befehl, "Messläufe von O1 lesen; sie zählen nie für die Zustimmung (Eintrag 054)")
    t.add_argument("--story", default="", help="nur diese Story")
    t.add_argument("--id", default="", help="ein Messlauf ML-n mit Namen der roten Tests und dem Ende der Ausgabe")
    t = neu("messlauf-container", messlauf_container_befehl, "Container-Lauf der Messläufe ein- oder ausschalten (S-767, ausgeliefert aus): Gruender im eigenen "
            "Terminal oder der Architekt mit --als architekt und Gruenders Wort im Chat; einschalten nur mit gültigem Digest in messimage")
    t.add_argument("aktion", choices=["einschalten", "ausschalten"])
    mensch_standard(t)
    t = neu("messlauf-fernvergabe", messlauf_fernvergabe_befehl, "Fernvergabe der Messläufe an entfernte Messrechner ein- oder ausschalten (S-782, ausgeliefert "
            "aus): nur Gruender im eigenen Terminal")
    t.add_argument("aktion", choices=["einschalten", "ausschalten"])
    mensch_standard(t)
    t = neu("sandbox", sandbox_befehl, "Sandbox auf diesem Rechner messen (S-1461), nur in einer aus dem Paket gegründeten Firma, nur der Gründer im eigenen Terminal")
    t.add_argument("aktion", choices=["messen"])
    mensch_standard(t)
    t = neu("rechner", rechner_befehl, "Schlüssel rechner in laufzeit/konfiguration.json (O168): setzen nur Gruender im eigenen Terminal, auch unter STOP; "
                                       "zeigen liest nur")
    t.add_argument("aktion", choices=["setzen", "zeigen"])
    t.add_argument("kennung", nargs="?", default="", help="bei setzen Pflicht: Kennung dieses Rechners, etwa main (Buchstaben, Ziffern, Punkt, Unterstrich, "
                                                          "Bindestrich)")
    mensch_standard(t)
    t = neu("verantwortung", verantwortung_befehl,"Register der fachlich Verantwortlichen und Playbooks aus model/verantwortung.yaml, nur lesen (0.16.0)")
    t.add_argument("--luecken", action="store_true", help="nur Lücken: kommissarisch oder ohne Playbook")
    t = neu("verwerfen", verwerfen_befehl, "Ziel, Epic, Feature oder Story verwerfen (Eintrag 048), nur Mensch; nach dem Lauf vormerken (0.13.0)")
    t.add_argument("id", help="Kennung, etwa S-17, F-3 oder Z-2; offene Nachfahren werden mit verworfen")
    t.add_argument("--grund", default="", help="Pflicht: warum, etwa „überholt durch …, entschieden von Gruender“")
    t.add_argument("--nach-lauf", action="store_true",
                   help="nur wenn allein ein laufender Lauf oder lebender Claim hindert (laeuft): vormerken, der Takt verwirft nach dem Lauf; sonst sofort")
    t.add_argument("--trotz-fortsetzung", action="store_true",
                   help="eine frische Fortsetzung (danach lief noch kein Lauf an der Story) bewusst übersteuern, sonst REFUSED fortsetzung_frisch")
    mensch_standard(t)
    t = neu("werkstatt", werkstatt_befehl, "Arbeitsbäume abgenommener und verworfener Stories räumen, nur saubere, ohne --force; der Zweig bleibt (S-654)")
    t.add_argument("aktion", choices=["raeumen"])
    architekt_weg(t)
    t = neu("pruefumgebung", pruefumgebung_befehl, "Prüfumgebung bauen (nur Mensch, lädt von PyPI oder aus --quelle) oder zeigen")
    t.add_argument("aktion", choices=["bauen", "zeigen"])
    t.add_argument("--quelle", default="", help="Ordner mit Wheels für einen Bau ohne Netz")
    t.add_argument("--python", default="", help="feste Python-Version, etwa 3.12: Umgebung pruefumgebung-3.12 aus model/pruefumgebung-3.12.txt (Eintrag 042)")
    t.add_argument("--werkzeugschritt", default="", help="S-724 (c): bei bauen mit --als architekt --dauerauftrag DA-n der Außenschritt AS-n der Art werkzeug, "
                                                         "den der Architekt unter diesem Dauerauftrag begonnen hat; hinter dem Schalter pruefumgebung_bauen")
    mensch_standard(t)
    t = neu("umgebung", umgebung_befehl, "Betriebsumgebung prüfen, nur lesend: unter Linux und WSL je Abweichung ein Grund, unter macOS keine Prüfung (U1a)")
    t.add_argument("aktion", choices=["pruefen"])
    t = neu("produkt", produkt_befehl, "Abgenommene Story in den Hauptzweig vorspulen (Eintrag 040), Übernahmepaket eines Ziels schreiben (Eintrag 042), "
                                       "ein Produkt anlegen, das nur in der Firma lebt, und seine Regeln setzen (Eintrag 049) oder eine Kopie des Gerüsts "
                                       "mit dem laufenden Gerüst abgleichen (Eintrag 054), nur Mensch; den Hauptzweig per Fast-Forward auf den abgeglichenen "
                                       "Stand vorspulen (vorspulen, Notfallpatch 0.19.0-2), nur der Gründer im eigenen Terminal")
    t.add_argument("aktion", choices=["integrieren", "uebernahme", "anlegen", "regeln", "abgleichen", "richten", "vorspulen"])
    t.add_argument("story", help="Story, Ziel oder Produkt: Story bei integrieren, Ziel bei uebernahme, Name des Produkts bei anlegen, regeln, abgleichen, "
                                 "richten und vorspulen")
    t.add_argument("--werkzeugschritt", default="", help="S-723: mit --als architekt --dauerauftrag DA-n der Außenschritt AS-n der Art werkzeug, den der "
                                                         "Architekt unter diesem Dauerauftrag begonnen hat; bei integrieren, uebernahme und richten (S-723), "
                                                         "anlegen und regeln (S-724), je hinter dem Schalter des Gründers")
    t.add_argument("--anlass", default="", help="Pflicht bei richten (S-723): vorgang_offen oder kein_hauptzweig")
    t.add_argument("--zweig", default="", help="bei richten mit kein_hauptzweig Pflicht: der lokale Zweig, der den HEAD enthält")
    t.add_argument("--pruefung", action="append", help="bei regeln: Kennung einer benannten Prüfung aus model/platforms.yaml, mehrfach")
    t.add_argument("--fachreview", action="append", help="bei regeln: id|faehigkeit|pfad,pfad, mehrfach")
    t.add_argument("--keine-pruefung", action="store_true", help="bei regeln: alle Pflichtprüfungen entfernen; ohne --pruefung bleiben sie sonst unverändert")
    t.add_argument("--kein-fachreview", action="store_true", help="bei regeln: alle Fachreviews entfernen; ohne --fachreview bleiben sie sonst unverändert")
    t.add_argument("--aus-geruest", action="store_true", help="bei anlegen: Kopie des laufenden Gerüsts ohne Remote, nur für ein Produkt mit herkunft geruest im Modell (Eintrag 052)")
    mensch_standard(t)
    t = neu("team", team_befehl, "Team gründen, Umsetzer einstellen (Eintrag 049) oder ein Team aus dem Laufbetrieb ergänzen (Prüfung zu 049), nur Mensch")
    t.add_argument("aktion", choices=["anlegen", "einstellen", "ergaenzen"])
    t.add_argument("id", help="Team bei anlegen und ergaenzen (Einheit und eine oder zwei Ziffern, etwa M2), Agent bei einstellen (etwa m2-texte-1)")
    t.add_argument("--einheit", default="", help="bei anlegen")
    t.add_argument("--zweck", default="")
    t.add_argument("--mandat", default="", help="Mandatstext des Teams bzw. des Agenten")
    t.add_argument("--rolle", action="append", help="bei anlegen und ergaenzen mehrfach Rolle|faehigkeit,faehigkeit|commit oder text; bei einstellen einmal der Name der Rolle")
    t.add_argument("--am-faehigkeit", action="append", help="bei anlegen und ergaenzen: weitere Fähigkeit des T-AM, mehrfach")
    t.add_argument("--produkt", action="append", help="bei anlegen und ergaenzen: Produkt, in dem das Team arbeitet, mehrfach")
    t.add_argument("--team", default="", help="bei einstellen")
    t.add_argument("--faehigkeit", action="append", help="bei einstellen, mehrfach")
    t.add_argument("--werkzeuge", default="", help="bei einstellen umsetzung_code oder umsetzung_text; ohne gilt das Profil der Rolle")
    t.add_argument("--modell", default="claude-sonnet-5-6")
    t.add_argument("--erfahrung", type=int, default=0, help="Jahre Erfahrung im Profil")
    t.add_argument("--tut-rolle", default="", help="bei einstellen (O166): bauend oder mitwirkend; ohne Angabe wird mitwirkend, wer nur prüft (kein Recht zu "
                                                   "ziehen, nur Fähigkeiten aus den Fachreviews), sonst bauend")
    t.add_argument("--werkzeugschritt", default="", help="S-724 (b): bei anlegen und einstellen mit --als architekt --dauerauftrag DA-n der Außenschritt AS-n "
                                                         "der Art werkzeug, den der Architekt unter diesem Dauerauftrag begonnen hat; hinter den Schaltern "
                                                         "team_anlegen und agent_anlegen")
    mensch_standard(t)
    t = neu("plan", plan, "Budget setzen, nur Mensch. Ebene ziel: für die laufende Planung des Ziels, sonst für die nächste")
    t.description = ("Budget in EUR setzen, nur Mensch. 0.13.0, Block 7b: Ein Zielbudget (Ebene ziel) gilt je Planung, für die laufende Planung des Ziels; "
                     "ist sie abgeschlossen oder hat das Ziel keine (nachgeplant, noch nicht geplant), für die nächste, und `./firma planung starten` bindet es. "
                     "Die Zielsperre zählt nur die Kosten dieser Planung; was frühere Planungen gekostet haben, zeigt `./firma lage` unter Budget je Ziel.")
    t.add_argument("ebene", choices=controlling.EBENEN)
    t.add_argument("id", help="Einheit, Team oder Ziel (Z-n); bei unternehmen leer")
    t.add_argument("topf", choices=controlling.TOEPFE)
    t.add_argument("betrag", type=float, help="EUR; bei Ebene ziel für die laufende oder nächste Planung des Ziels")
    mensch_standard(t)
    t = neu("wochenbudget", wochenbudget, "Wochenbudget je Einheit in USD (ISO-Woche, UTC): setzen nur Gruender, liste liest (0.16.6)")
    t.description = ("Wochenbudget je Einheit in USD (0.16.6). Gemessen aus den Kosten der Läufe der Einheit je ISO-Woche (UTC, ab Montag 00:00). Ist es erreicht, "
                     "startet der Takt keine Läufe der Einheit bis zum Wochenwechsel. --diese-woche erhöht nur für die laufende Woche. Die Budgets in EUR "
                     "(`./firma plan`) bleiben unverändert.")
    t.add_argument("aktion", choices=["liste", "setzen"])
    t.add_argument("einheit", nargs="?", default="", help="bei setzen: Einheit, etwa O")
    t.add_argument("betrag", nargs="?", type=float, default=None, help="bei setzen: USD je Woche")
    t.add_argument("--diese-woche", action="store_true", help="bei setzen: nur für die laufende ISO-Woche und nur höher als der Betrag, der jetzt gilt")
    mensch_standard(t)
    t = neu("kosten", kosten, "Kostenposten setzen, nur Mensch")
    t.add_argument("posten")
    t.add_argument("art", choices=controlling.KOSTENARTEN)
    t.add_argument("jahreswert", type=float)
    mensch_standard(t)
    t = neu("eingang", eingang, "Nachrichten an Gruender oder das Sparring")
    mensch_standard(t)
    t.add_argument("--erledigen", default="")
    t = neu("dauerauftrag", dauerauftrag_befehl, "Dauerauftrag an den Architekten: liste; erteilen und widerrufen nur Gruender im eigenen Terminal (0.14.0)")
    t.add_argument("aktion", choices=["liste", "erteilen", "widerrufen"])
    t.add_argument("id", nargs="?", default="", help="DA-n bei widerrufen, wahlweise bei liste")
    t.add_argument("--umfang", action="append", help="bei erteilen: Handlungen, mit Komma getrennt oder mehrfach: " + ", ".join(dauerauftrag.HANDLUNGEN)
                   + f"; oder allein {dauerauftrag.PLANFREIGABE} mit --einheit und --hoechstens-usd (Planfreigabe bis Betrag, 0.16.6)")
    t.add_argument("--einheit", default="", help=f"bei erteilen mit {dauerauftrag.PLANFREIGABE}: die eine Einheit, deren Planungen der Architekt freigeben darf")
    t.add_argument("--hoechstens-usd", type=float, default=None, help=f"bei erteilen mit {dauerauftrag.PLANFREIGABE}: Höchstbetrag der Planung in USD")
    t.add_argument("--beginn", default="", help="bei erteilen: ISO-Zeitpunkt, ohne Angabe jetzt")
    t.add_argument("--ende", default="", help="bei erteilen: ISO-Zeitpunkt, ohne Angabe offen")
    t.add_argument("--notiz", default="", help="bei erteilen: steht nur in der Tabelle")
    t.add_argument("--grund", default="", help="Pflicht bei widerrufen")
    mensch_standard(t)
    t = neu("vollmacht", vollmacht_befehl, "Vollmacht des Architekten, nur Gruender: widerrufen im eigenen Terminal oder in der Stab-Sitzung (E16-15a), setzen nur im eigenen Terminal (E16-15b); "
            "aussen-einschalten und aussen-ausschalten (S-669): Außenschritte jeder Art außer go unter der Vollmacht, nur der Gründer im eigenen Terminal, ausgeliefert aus; "
            "beleg-einschalten und beleg-ausschalten (S-667): zweite Stimme (--beleg) bei weitreichenden Handlungen unter der Vollmacht, nur der Gründer im eigenen "
            "Terminal, ausgeliefert aus")
    t.add_argument("aktion", choices=["widerrufen", "setzen", "aussen-einschalten", "aussen-ausschalten", "beleg-einschalten", "beleg-ausschalten"])
    t.add_argument("--fassung", default="", help="bei setzen Pflicht, bei widerrufen wahlweise: nur, wenn der laufende Block diese Fassung hat")
    t.add_argument("--grund", default="", help="bei widerrufen und setzen wahlweise: warum; bei aussen-einschalten, aussen-ausschalten, beleg-einschalten und "
                                                "beleg-ausschalten Pflicht: Wortlaut der Entscheidung des Gründers, er steht mit dem Zeitpunkt in der Tabelle")
    mensch_standard(t)
    for teil in wege:
        if all(aktion.dest != "grund" for aktion in teil._actions):
            teil.add_argument("--grund", default="", help="mit --vollmacht: Pflicht, warum")
        if all("--beleg" not in aktion.option_strings for aktion in teil._actions):  # S-667: kriterium und adhoc haben ein eigenes --beleg
            teil.add_argument("--beleg", dest="vollmacht_beleg", default="",
                              help="mit --vollmacht bei einer weitreichenden Handlung (S-667): Kennung PV-n des Prüfvermerks des Stabs; verlangt nur, "
                                   "wenn der Gründer die zweite Stimme eingeschaltet hat (./firma vollmacht beleg-einschalten)")
    return p


def _handlung(a):
    return ".".join(str(teil) for teil in (a.befehl, getattr(a, "aktion", None)) if teil and isinstance(teil, str))


def _handlung_architekt(a):
    """S-647: Unter `--vollmacht` heißt `aussen beginnen` an einem go-Schritt `aussen.beginnen.go` (Zeile E16-12), die Weigerung nennt damit die Ausnahme (c).
    Ohne `--vollmacht` bleibt der Name der Handlung. Liest nur. Checked by: tests/test_vollmacht_zeilen.py (NegativEcht)."""
    handlung = _handlung(a)
    if handlung == "aussen.beginnen" and getattr(a, "vollmacht", False):
        with kern.lesen() as db:
            if db.execute("SELECT 1 FROM aussenschritte WHERE id = ? AND art = 'go'", (a.id,)).fetchone():
                return "aussen.beginnen.go"
    return handlung


def _ohne_mensch(a):
    """Nachprüfung 0.14.0, R1-3: Handelt dieser Aufruf, ohne einen Menschen zu prüfen? Die Modellprobe (`pruefen --modelle`) zählt dazu: Sie startet Modelle und
    bucht Budget; `pruefen` sonst liest."""
    return _handlung(a) in OHNE_MENSCH or (a.befehl == "pruefen" and bool(a.modelle))


# S-667 (E7-f3, Entscheidung E1 des Gründers 03.12.): Handlungen, bei denen der Gegenstand eines Belegs der zweiten Stimme die Kennung aus dem Aufruf ist (Z-n,
# A-n). einspielen und update binden an den aufgelösten Commit, Budget an Größe und neuen Wert; beides bestimmt die Plattform während der Handlung.
ZWEITE_STIMME_KENNUNG = frozenset({"ziel.abnehmen", "verwerfen", "freigabe.erteilen"})


def _zweite_stimme(a):
    """S-667: `--beleg` und die Kennung aus dem Aufruf für den Weg `--als architekt --vollmacht`, nur was der Aufruf nennt. Liest nur."""
    zusatz = {"beleg": getattr(a, "vollmacht_beleg", "") or ""}
    kennung = getattr(a, "id", "")
    if _handlung(a) in ZWEITE_STIMME_KENNUNG and isinstance(kennung, str):
        zusatz["gegenstand"] = kennung
    return {name: wert for name, wert in zusatz.items() if wert}


def _texte_bereinigen(a):
    """Was jemand eingibt, landet in Tabellen und Kette, und dort lässt es sich nicht mehr ändern. Ein Pfad darin machte die Firma sonst dauerhaft unsicherbar. Nur Pfade, die der Befehl wirklich braucht, bleiben."""
    for name, wert in vars(a).items():  # S-892 (BF-465, 2): vor jeder Ausnahme unten, auch für Pfade und Listen; wie mcp_stdio._saeubern
        for text in (wert if isinstance(wert, list) else [wert]):
            if isinstance(text, str) and any(mcp_stdio._verboten(z) for z in text):
                raise kern.Verweigert("zeichen_unzulaessig")
    for name, wert in vars(a).items():
        if a.befehl == "messregeln" and name in ("messungen", "repo"):  # beide werden nur gelesen, nichts davon wird gespeichert
            continue
        if a.befehl == "story" and name == "liste":  # E2b: die Liste wird nur gelesen; in Tabelle und Kette stehen nur die Kennungen
            continue
        if name in ("funktion", "archiv", "remote", "quelle", "datei", "junit"):  # datei: Ergebnis eines Außenschritts (Eintrag 052); in Tabelle und Kette steht nur der Dateiname
            continue
        if isinstance(wert, str):
            setattr(a, name, sicherung.bereinigen(wert))
        elif isinstance(wert, list):
            setattr(a, name, [sicherung.bereinigen(w) if isinstance(w, str) else w for w in wert])


class _MaskierendeAusgabe:
    """S-892 (BF-465, 1): Jede Ausgabe der CLI über sys.stdout und sys.stderr läuft durch mcp_stdio.maskieren, auch Ausgabe und Testnamen von Messläufen und
    Altdaten aus der Datenbank. Alles andere (fileno, isatty, encoding, buffer) reicht der Wrapper an den echten Strom weiter."""

    def __init__(self, strom):
        self._strom = strom

    def write(self, text):
        return self._strom.write(mcp_stdio.maskieren(text))

    def writelines(self, zeilen):
        for zeile in zeilen:
            self.write(zeile)

    def __getattr__(self, name):
        return getattr(self._strom, name)


def main(argumente=None):
    alt = (sys.stdout, sys.stderr)
    sys.stdout, sys.stderr = _MaskierendeAusgabe(alt[0]), _MaskierendeAusgabe(alt[1])
    try:
        return _main(argumente)
    finally:
        try:
            sys.stdout.flush()
            sys.stderr.flush()
        finally:
            sys.stdout, sys.stderr = alt


def _main(argumente=None):
    kern.einstieg("cli")  # 0.14.0: Ohne Agenten in der Umgebung handelt die CLI unter der eigenen Identität `cli`, ein Mensch erst nach `mensch_pruefen`
    a = _parser().parse_args(argumente)
    _home_setzen()
    try:
        _texte_bereinigen(a)
    except kern.Verweigert as fehler:  # S-892 (BF-465, 2): vor jeder Handlung
        print(f"REFUSED {fehler.grund}")
        return 1
    kern.stab_klausel_setzen(getattr(a, "klausel", ""))  # VZ-1b: gilt nur in der Stab-Sitzung (`kern.mensch_pruefen`)
    kern.wie_ergaenzen(befehl=" ".join(str(teil) for teil in (a.befehl, getattr(a, "aktion", None)) if teil and isinstance(teil, str)))
    if kern.probe_aktiv():  # S-501: vor jedem Weg, auch vor dem des Architekten
        antwort = kern.probe_pruefen(_handlung(a), _handlung(a) in LESEND - MIT_EIGENEM_EINTRAG)
        if antwort["status"] != "DECIDED":
            return _ausgeben(antwort)
    if _handlung(a) in NUR_STAB:
        pass  # S-666: Die Handlung prüft die Rolle selbst; eine Grundlage des Architekten wird nie angenommen
    elif getattr(a, "werkzeugschritt", ""):
        # S-723 (k5-Werkzeug): der Weg in einen Werkzeugschritt des Architekten, nur mit dem Dauerauftrag, unter dem er ihn begonnen hat. Ohne
        # `--werkzeugschritt` bleibt der Weg C (`als_architekt`) unverändert.
        antwort = werkzeugschritt.weg(_handlung(a), a.als, a.werkzeugschritt, a.dauerauftrag,
                                      chat=bool(a.chat_klausel or a.chat_zeit or a.chat_sitzung), vollmacht=getattr(a, "vollmacht", False),
                                      fuer=getattr(a, "mensch", "") or "gruender")
        if antwort["status"] != "DECIDED":
            return _ausgeben(antwort)
        kern.kontext_wechseln(antwort["daten"]["kontext"])
        a.mensch = "gruender"
    elif _handlung(a) in NUR_ARCHITEKT:
        pass  # S-670: Die Meldung prüft den Weg selbst; eine Grundlage des Architekten wird nie angenommen
    elif _nennt_architektenweg(a):
        # 0.14.0, Baustein 2, Teil K2: Der Architekt handelt für Gruender. Geprüft wird vor dem Befehl; der Kontext gilt für den ganzen Aufruf.
        if getattr(a, "option_b", False):  # S-487 (R-11b): eigener Weg, `als_architekt` bleibt unverändert
            antwort = dauerauftrag.als_architekt_option_b(_handlung(a), a.als, a.dauerauftrag, a.chat_klausel, a.chat_zeit, a.chat_sitzung,
                                                          fuer=getattr(a, "mensch", "") or "gruender", vollmacht=getattr(a, "vollmacht", False))
        else:
            antwort = dauerauftrag.als_architekt(_handlung_architekt(a), a.als, a.dauerauftrag, a.chat_klausel, a.chat_zeit, a.chat_sitzung,
                                                 fuer=getattr(a, "mensch", "") or "gruender", vollmacht=getattr(a, "vollmacht", False), grund=getattr(a, "grund", ""),
                                                 ruecknahme=getattr(a, "ruecknahme", ""))
        if antwort["status"] != "DECIDED":
            return _ausgeben(antwort)
        if getattr(a, "vollmacht", False):  # S-667: Beleg und Gegenstand der zweiten Stimme, nur im Merker; sie verschärfen nur
            vollmacht.zweite_stimme_merken(antwort["daten"]["kontext"].get("meldung"), **_zweite_stimme(a))
        kern.kontext_wechseln(antwort["daten"]["kontext"])
        if a.befehl != "lauf" or a.weg == "gruender":
            a.mensch = "gruender"
    elif _ohne_mensch(a):
        # Nachprüfung 0.14.0, R1-3: Aus einer Claude-Session außerhalb der Firma stünde die Handlung sonst unter `cli`, für niemanden.
        antwort = dauerauftrag.weg_noetig(_handlung(a))
        if antwort["status"] != "DECIDED":
            return _ausgeben(antwort)
    if kern.dauerwort_aktiv():  # U17s (k2): das Dauerwort gilt nur für die drei Handlungen aus Abschnitt 8.4, auf jedem Weg
        antwort = kern.dauerwort_cli_pruefen(_handlung(a))
        if antwort["status"] != "DECIDED":
            return _ausgeben(antwort)
    if _handlung(a) in dauerauftrag.ROLLEN_HANDLUNGEN:  # S-444 (H-49): stop, sichern, takt und austausch prüfen die Rolle
        antwort = dauerauftrag.rolle_pruefen(_handlung(a))
        if antwort["status"] != "DECIDED":
            return _ausgeben(antwort)
    if a.befehl == "freigabe" and a.aktion in ("erteilen", "ablehnen") and (not a.id or not a.mensch):
        print("REFUSED id_und_mensch_noetig")
        return 2
    if a.befehl == "aussen" and a.aktion not in ("liste", "arbeitsplatz-erteilen") and not a.id:
        print("REFUSED id_noetig")
        return 2
    try:
        return a.funktion(a)
    except kern.Verweigert as fehler:
        print(f"REFUSED {fehler.grund}")
        return 1
    except Exception as fehler:  # Fail closed. Nur der Typ geht nach außen: Meldungen können Pfade enthalten.
        print(f"REFUSED interner_fehler:{type(fehler).__name__}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
