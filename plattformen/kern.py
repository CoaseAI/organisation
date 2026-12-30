"""Kern aller Plattformen: Pfade, SQLite (WAL), Schema, Nachweiskette, Modell, Identität, Rechte, Werkzeugform.

Alles hängt an COASE_HOME. Identität kommt nur aus dem Kontext (`kontext()`), nie aus Argumenten und nie aus einem Rückfall. Nur Standardbibliothek.
"""
import contextvars
import ctypes
import fnmatch
import functools
import hashlib
import inspect
import json
import os
import re
import sqlite3
import struct
import sys
import tempfile
import time
import traceback
import uuid
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

MENSCHEN = ("gruender", "sparring")
# S-219 (S-O1.2): Es gibt keine gemeinsame Schemaversion mehr. Jede Schemaänderung ist ein benannter, idempotenter Schritt in `MIGRATIONEN`; `verbinden`
# führt die Schritte aus, die in der Tabelle `migrationen` fehlen. `USER_VERSION_ALT` ist der eingefrorene Stempel `PRAGMA user_version` aus der Zeit der
# gemeinsamen Version (Stand 16) und wächst nie; neue Änderungen bekommen einen neuen Schritt, keine neue Nummer. Der Verlauf davor:
USER_VERSION_ALT = 16  # 16: Träger je Kriterium, Abdeckungsmodus je Planung, zurückgestellte Zielkriterien (0.16.6, OPL-51), Wochenbudget je Einheit und Dauerauftrag „Planfreigabe bis Betrag“ (0.16.6); 15: Auswahl an Messläufen (Patch 0.16.3, Teil 2, Teilmessung); 14: Art der Arbeit an Läufen, Einheiten je Planung, Stufe und Messvorschrift an Kriterien, Ergebnis je Kriterium, Rückgaben mit Art (0.15.0); 13: Daueraufträge an den Architekten (0.14.0, Baustein 2, Teil K2); 5: Fachreviews, Berichtsstände, Zählbeginn je T-PO (Eintrag 040); 6: Fassung des Prüfauftrags am Fachreview (Eintrag 042); 7: Impulse, Antworten, Fortsetzungen (Eintrag 046); 8: Verwerfungen (Eintrag 048); 9: Änderungen an Entwürfen (Eintrag 049); 10: Aufträge an den Architekten, Zustimmungen, Zustimmungsläufe und Außenschritte (Eintrag 052); 11: Messläufe (Eintrag 054); 12: Vorgängerinnen von Stories, Rückgaben in der Wartezeit, Deckel je Runde (0.13.0, Block 1), Verlauf der Planungsziele, Stempel der Planung an Einträgen, Kriterium und Fälligkeit an Außenschritten (0.13.0, Block 7), vorgemerktes Verwerfen (0.13.0, Block 8), Zielbudget je Planung (0.13.0, Block 7b), Bediener je Außenschritt und Übernahmen in den Arbeitsbaum (0.13.0, Block 4), Anträge auf Kriterien und misst/ort an Kriterien (0.13.0, Block 3), Etappe des Sprints an Stories, Korrektur-Features und Wache über leere Features (0.13.0, Block 2), Einarbeitungen des Hauptzweigs (0.13.0, Block 6), Go an Außenschritten, Go vorab je Planung, Prüfvermerke und Ablagen (0.13.0, Block 9)
GENESIS = "0" * 64
KONFIG_STANDARD = {
    "lauf_deckel_usd": 2,  # Standard; die Firma setzt ihren Wert in laufzeit/konfiguration.json (0.18.2-1: 8 USD, Richtung Gruender 2026-11-25)
    "max_parallel": 6,  # 0 = unbegrenzt (S-O3.1); 6 statt 3: S-1294, Entscheidung 136
    "abgekoppelt": False,  # S-O3.1: einmal koppelt Läufe ab; der Dauerlauf tut es immer
    "max_turns": 40,
    "eur_je_usd": 0.92,
    "austausch_remote": "",
    "git_name": "",
    "git_email": "",
    # 0.13.0, Block 6 (Eintrag 060): Identität der Merge-Commits, mit denen der Takt den Hauptzweig einarbeitet. Nie die Adresse eines Menschen
    # (`integration.firmen_identitaet` verweigert `git_email`); `.invalid` ist nach RFC 2606 nie zustellbar.
    "git_identitaet": {"name": "coaseAI Firma", "email": "firma@noreply.coaseai.invalid"},
    "steuerung_deckel_usd_tag": 5,
    "bus_schleife_max": 8,
    # S-1477 (ADR 171): feste Obergrenze je Paar und Sache in 24 Stunden; kein Fortschritt setzt sie zurück.
    "bus_schleife_tag_max": 24,
    # S-455 (G-35, KA-77): Menge der Restpfad-Stories der Zielmittelregel, als Vorgabe im Schema. Jeder andere Wert ergibt `konfiguration_ungueltig` und keine
    # Erhöhung (`controlling.restbedarf_eur`). Satz je Story und Faktor f setzt nur der Gründer; für sie steht hier kein Wert.
    "restbedarf_menge": "nicht_abgenommen",
}

# Nur Tests setzen das: bekommt (Werkzeugname, Status) je Aufruf.
BEOBACHTER = None
# Nur Tests: bekommt (Werkzeugname, Status, Namen der Argumente mit Wert) je Aufruf. So sieht `test_zz_abdeckung` jedes neue Argument mit Erfolg und Verbot (Eintrag 039).
BEOBACHTER_ARGUMENTE = None
# Nur Tests (0.14.0): bekommt (Modul, Funktion und Zeile der Aufrufstelle, Eintrag) je Eintrag der Kette. So sieht `test_zz_abdeckung_k`, dass jede Aufrufstelle von
# `nachweis` im Testlauf erreicht ist und alle fünf Fragen beantwortet.
BEOBACHTER_NACHWEIS = None


class Verweigert(Exception):
    """Fachliche Weigerung. Wird zu `REFUSED <grund>` und landet in der Nachweiskette."""

    def __init__(self, grund, **daten):
        super().__init__(grund)
        self.grund = grund
        self.daten = daten
        # O166u: Felder, die zusätzlich zu `grund` in der REFUSED-Zeile der Kette stehen (etwa Agent und Versuch). Ohne Angabe leer, die Zeile bleibt wie bisher.
        self.kette = {}


# --- Pfade ---------------------------------------------------------------

def home():
    wert = os.environ.get("COASE_HOME")
    if not wert:
        raise Verweigert("kein_coase_home")
    return Path(wert)


def laufzeit():
    return home() / "laufzeit"


def db_pfad():
    return laufzeit() / "firma.sqlite"


def nachweis_pfad():
    return laufzeit() / "nachweis.jsonl"


def modell_pfad():
    return laufzeit() / "modell.json"


def konfiguration_pfad():
    return laufzeit() / "konfiguration.json"


def rahmen_pfad():
    return laufzeit() / "rahmen.json"


def stop_pfad():
    return laufzeit() / "STOP"


def overlay_ordner():
    return laufzeit() / "overlay"


def overlay_teams_ordner():
    """Eintrag 049: Teams aus dem Laufbetrieb. Ein Unterordner, weil `modell()` jede *.json direkt in overlay/ als Agent liest."""
    return overlay_ordner() / "teams"


def overlay_produkte_ordner():
    """Eintrag 049: Register der Produkte, die nur in der Firma leben, mit ihren Pflichtprüfungen und Fachreviews."""
    return overlay_ordner() / "produkte"


def anker_ordner():
    return laufzeit() / "pruefung" / "anker"


def geruest():
    return home() / "geruest"


def agenten_ordner():
    return home() / ".claude" / "agents"


def stop_aktiv():
    return stop_pfad().exists()


# --- Zeit und Dateien ----------------------------------------------------

def jetzt():
    return datetime.now(timezone.utc)


def jetzt_iso():
    return jetzt().isoformat(timespec="seconds")


def in_minuten(minuten):
    return (jetzt() + timedelta(minutes=minuten)).isoformat(timespec="seconds")


def zeit_lesen(text, grund="zeit_ungueltig"):
    """Liest ISO-Datum oder -Zeitpunkt; ohne Zeitzone gilt UTC."""
    try:
        wert = datetime.fromisoformat(text)
    except (TypeError, ValueError):
        raise Verweigert(grund) from None
    return wert if wert.tzinfo else wert.replace(tzinfo=timezone.utc)


def json_text(daten):
    """Genau der Inhalt, den `json_schreiben` in die Datei schreibt."""
    return json.dumps(daten, ensure_ascii=False, indent=2, sort_keys=True) + "\n"


def json_schreiben(pfad, daten):
    """Schreibt atomar: erst Temp-Datei daneben, dann ersetzen."""
    pfad = Path(pfad)
    pfad.parent.mkdir(parents=True, exist_ok=True)
    fd, temp = tempfile.mkstemp(dir=pfad.parent, prefix=pfad.name, suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as datei:
            datei.write(json_text(daten))
        os.replace(temp, pfad)
    except BaseException:
        Path(temp).unlink(missing_ok=True)
        raise


def text_schreiben(pfad, text):
    pfad = Path(pfad)
    pfad.parent.mkdir(parents=True, exist_ok=True)
    fd, temp = tempfile.mkstemp(dir=pfad.parent, prefix=pfad.name, suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as datei:
            datei.write(text)
        os.replace(temp, pfad)
    except BaseException:
        Path(temp).unlink(missing_ok=True)
        raise


def konfiguration():
    werte = dict(KONFIG_STANDARD)
    if konfiguration_pfad().exists():
        werte.update(json.loads(konfiguration_pfad().read_text(encoding="utf-8")))
    return werte


def konfig_grenze(schluessel, standard, ganz=False):
    """0.18.2-1: Eine Grenze aus laufzeit/konfiguration.json, sonst `standard`. Gesteuert wird über die Budgets (Woche, Einheit, Ziel); die Grenzen sind
    Schleifenschutz und ohne Release einstellbar. Ein Wert, der keine positive Zahl ist, wird verweigert, nie still ersetzt."""
    wert = konfiguration().get(schluessel, standard)
    if isinstance(wert, bool) or not isinstance(wert, (int, float)) or wert <= 0 or (ganz and int(wert) != wert):
        raise Verweigert("konfiguration_ungueltig", schluessel=schluessel, wert=str(wert))
    return int(wert) if ganz else float(wert)


def konfiguration_setzen(**werte):
    """Ändert Werte in laufzeit/konfiguration.json und behält den Rest."""
    gespeichert = {}
    if konfiguration_pfad().exists():
        gespeichert = json.loads(konfiguration_pfad().read_text(encoding="utf-8"))
    gespeichert.update(werte)
    json_schreiben(konfiguration_pfad(), gespeichert)


# --- SQLite --------------------------------------------------------------

SCHEMA = """
CREATE TABLE IF NOT EXISTS zaehler (name TEXT PRIMARY KEY, wert INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS nachweis_kopf (id INTEGER PRIMARY KEY CHECK (id = 1), seq INTEGER NOT NULL, hash TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS sperren (agent TEXT NOT NULL, gegenstand TEXT NOT NULL, run TEXT NOT NULL, ablauf TEXT NOT NULL, PRIMARY KEY (agent, gegenstand));

-- P11
CREATE TABLE IF NOT EXISTS eintraege (
  id TEXT PRIMARY KEY, ebene TEXT NOT NULL, parent TEXT, fuer_wen TEXT NOT NULL, was TEXT NOT NULL, wozu TEXT NOT NULL,
  konsequenz TEXT NOT NULL, qualitaet TEXT NOT NULL, einheit TEXT, team TEXT, etappe TEXT NOT NULL DEFAULT '',
  status TEXT NOT NULL, ersteller TEXT NOT NULL, erstellt TEXT NOT NULL, geaendert TEXT NOT NULL,
  claim_agent TEXT, claim_instanz TEXT, claim_ablauf TEXT, fence INTEGER NOT NULL DEFAULT 0,
  bericht_fertig INTEGER NOT NULL DEFAULT 0, runde INTEGER NOT NULL DEFAULT 1, abgenommen_von TEXT,
  sprint TEXT, nachgeplant INTEGER NOT NULL DEFAULT 0, auto_rueckgaben INTEGER NOT NULL DEFAULT 0, rote_folge INTEGER NOT NULL DEFAULT 0,
  warte_rueckgaben INTEGER NOT NULL DEFAULT 0, deckel_seit TEXT NOT NULL DEFAULT '', planung TEXT NOT NULL DEFAULT '',
  etappe_sprint TEXT NOT NULL DEFAULT '', korrektur_von TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS kriterien (
  eintrag TEXT NOT NULL, schluessel TEXT NOT NULL, version INTEGER NOT NULL, messbar TEXT NOT NULL, pruefart TEXT NOT NULL,
  gesetzt_von TEXT NOT NULL, ts TEXT NOT NULL, pruefung TEXT NOT NULL DEFAULT '', misst TEXT NOT NULL DEFAULT '', ort TEXT NOT NULL DEFAULT '',
  PRIMARY KEY (eintrag, schluessel, version));
-- 0.13.0, Block 3 (Lücke d): Ein gesperrtes Kriterium einer Story ändert sich nur über einen Antrag des T-PO. Die Plattform ordnet `art` ein: schaerfen
-- (Zustimmung von E-PO und Prüfzelle) oder ersetzen (Zustimmung des E-PO, dann Freigabe Art kriterium bei Gruender, `freigabe`). status: offen, angenommen
-- (Version `version_neu` eingefügt), abgelehnt (`ablehnung` = Grund). `messbar` bis `ort` sind die neue Fassung. Texte hier, die Kette trägt sha256.
CREATE TABLE IF NOT EXISTS kriterium_antraege (
  id TEXT PRIMARY KEY, eintrag TEXT NOT NULL, schluessel TEXT NOT NULL, version_alt INTEGER NOT NULL, messbar TEXT NOT NULL, pruefart TEXT NOT NULL,
  pruefung TEXT NOT NULL DEFAULT '', misst TEXT NOT NULL DEFAULT '', ort TEXT NOT NULL DEFAULT '', grund TEXT NOT NULL, art TEXT NOT NULL, von TEXT NOT NULL,
  e_po TEXT NOT NULL DEFAULT '', e_po_ts TEXT NOT NULL DEFAULT '', pruefzelle TEXT NOT NULL DEFAULT '', pruefzelle_ts TEXT NOT NULL DEFAULT '',
  freigabe TEXT NOT NULL DEFAULT '', status TEXT NOT NULL, version_neu INTEGER NOT NULL DEFAULT 0, ablehnung TEXT NOT NULL DEFAULT '',
  entschieden TEXT NOT NULL DEFAULT '', ts TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS kriterium_antraege_eintrag ON kriterium_antraege (eintrag, schluessel, status);
-- S-536 (R-22): Invarianten und Pfadregeln an Ziel oder Feature (`invarianten.py`), vererbt beim Lesen. Nur anhängen. `pfade`: JSON-Liste der Muster.
CREATE TABLE IF NOT EXISTS invarianten (
  id TEXT PRIMARY KEY, eintrag TEXT NOT NULL, art TEXT NOT NULL, produkt TEXT NOT NULL, pfade TEXT NOT NULL, pruefart TEXT NOT NULL DEFAULT '',
  pruefung TEXT NOT NULL DEFAULT '', grund TEXT NOT NULL, von TEXT NOT NULL, ts TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS invarianten_eintrag ON invarianten (eintrag);
CREATE TABLE IF NOT EXISTS berichte (
  id TEXT PRIMARY KEY, eintrag TEXT NOT NULL, runde INTEGER NOT NULL, agent TEXT NOT NULL, instanz TEXT, fence INTEGER NOT NULL,
  zusammenfassung TEXT NOT NULL, belege TEXT NOT NULL, fertig INTEGER NOT NULL, ts TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS pruefungen (
  id TEXT PRIMARY KEY, eintrag TEXT NOT NULL, runde INTEGER NOT NULL, stufe TEXT NOT NULL, agent TEXT NOT NULL, notiz TEXT NOT NULL, ts TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS befunde (
  id TEXT PRIMARY KEY, eintrag TEXT NOT NULL, runde INTEGER NOT NULL, art TEXT NOT NULL, kriterium TEXT NOT NULL, beleg TEXT NOT NULL,
  text TEXT NOT NULL, sicherheit INTEGER NOT NULL, agent TEXT NOT NULL, ts TEXT NOT NULL, geschlossen TEXT);

-- P11 Planung (Eintrag 038)
-- 0.13.0, Block 9: `go_vorab` leer, erteilt oder widerrufen. Setzt nur Gruender (`planung.go_vorab_mensch`). Prüfung zu 0.13.0: ohne Vermerk je Planung,
-- `go_vorab_pruefung` bleibt leer (unbenutzt, im unveröffentlichten Schema 12 belassen).
-- Gründe nur hier, die Kette trägt sha256.
CREATE TABLE IF NOT EXISTS planungen (
  id TEXT PRIMARY KEY, status TEXT NOT NULL, etappen INTEGER NOT NULL, aktive_etappe INTEGER NOT NULL DEFAULT 0,
  gestartet_von TEXT NOT NULL, erstellt TEXT NOT NULL, geaendert TEXT NOT NULL, freigabe TEXT,
  go_vorab TEXT NOT NULL DEFAULT '', go_vorab_von TEXT NOT NULL DEFAULT '', go_vorab_ts TEXT NOT NULL DEFAULT '', go_vorab_grund TEXT NOT NULL DEFAULT '',
  go_vorab_pruefung TEXT NOT NULL DEFAULT '', go_vorab_widerruf_von TEXT NOT NULL DEFAULT '', go_vorab_widerruf_ts TEXT NOT NULL DEFAULT '',
  go_vorab_widerruf_grund TEXT NOT NULL DEFAULT '', abdeckung TEXT NOT NULL DEFAULT 'pflicht');
CREATE TABLE IF NOT EXISTS planung_ziele (ziel TEXT PRIMARY KEY, planung TEXT NOT NULL);
-- 0.13.0, Block 7: Ein Ziel, das nach dem Abschluss seiner Planung nachgeplant wird (`backlog.ziel_nachplanen_mensch`), zieht mit seiner Zeile aus planung_ziele hierher um.
-- Der Grund steht nur hier, die Kette trägt sha256. `mensch` ist gruender oder sparring.
CREATE TABLE IF NOT EXISTS planung_ziele_verlauf (ziel TEXT NOT NULL, planung TEXT NOT NULL, grund TEXT NOT NULL, mensch TEXT NOT NULL, ts TEXT NOT NULL, PRIMARY KEY (ziel, planung));
CREATE TABLE IF NOT EXISTS planung_fertig (planung TEXT NOT NULL, ebene TEXT NOT NULL, bezug TEXT NOT NULL, von TEXT NOT NULL, ts TEXT NOT NULL, PRIMARY KEY (planung, ebene, bezug));
-- S-564 (G-52): Rollenbeiträge, gültig nur zum Stand des Eintrags (`p2.eintrag_stand`). Je Barriere die Startmarke und ob erinnert und eskaliert ist.
-- `p2_schalter`: Entscheidungen des Gründers über P2 mehrstufig, es gilt die letzte, ohne eine ist es aus. Nur `p2._schalten` schreibt ihn.
CREATE TABLE IF NOT EXISTS planung_beitraege (
  planung TEXT NOT NULL, eintrag TEXT NOT NULL, rolle TEXT NOT NULL, agent TEXT NOT NULL, stand TEXT NOT NULL, text TEXT NOT NULL, ts TEXT NOT NULL,
  PRIMARY KEY (planung, eintrag, agent));
CREATE TABLE IF NOT EXISTS p2_barrieren (
  planung TEXT NOT NULL, ebene TEXT NOT NULL, bezug TEXT NOT NULL, beginn TEXT NOT NULL, erinnert TEXT NOT NULL DEFAULT '', eskaliert TEXT NOT NULL DEFAULT '',
  PRIMARY KEY (planung, ebene, bezug));
-- R-P2-3: je gescheiterter Runde eine Zeile (anlass: Paket oder Halt), je Impuls von außen eine.
CREATE TABLE IF NOT EXISTS p2_runden (
  planung TEXT NOT NULL, ebene TEXT NOT NULL, bezug TEXT NOT NULL, stufe TEXT NOT NULL, anlass TEXT NOT NULL, ts TEXT NOT NULL,
  PRIMARY KEY (planung, ebene, bezug, stufe, anlass));
CREATE TABLE IF NOT EXISTS p2_runden_impulse (
  id TEXT PRIMARY KEY, planung TEXT NOT NULL, ebene TEXT NOT NULL, bezug TEXT NOT NULL, stufe TEXT NOT NULL, runde INTEGER NOT NULL, text TEXT NOT NULL,
  von TEXT NOT NULL, ts TEXT NOT NULL);
-- S-567 (H-41): Stand der Einträge beim Anfragen einer Sitzung, nur zu diesem Stand zählt ihr Ergebnis als Beitrag. Ein Impuls leert ihn.
CREATE TABLE IF NOT EXISTS p2_sitzung_staende (termin TEXT NOT NULL, planung TEXT NOT NULL, eintrag TEXT NOT NULL, stand TEXT NOT NULL, PRIMARY KEY (termin, eintrag));
CREATE TABLE IF NOT EXISTS p2_schalter (id TEXT PRIMARY KEY, stand TEXT NOT NULL, grund TEXT NOT NULL, mensch TEXT NOT NULL, ts TEXT NOT NULL);
-- S-565 (G-51): vermutete Abhängigkeiten je Eintrag, Berichte des Prüfmodells je Paket und seine Identität (erteilt der Gründer, nur `p2_pruefmodell._identitaet` schreibt sie).
CREATE TABLE IF NOT EXISTS p2_vermutungen (
  id TEXT PRIMARY KEY, planung TEXT NOT NULL, eintrag TEXT NOT NULL, art TEXT NOT NULL, bezug TEXT NOT NULL, grund TEXT NOT NULL, status TEXT NOT NULL,
  von TEXT NOT NULL, ts TEXT NOT NULL, geklaert_grund TEXT NOT NULL DEFAULT '', geklaert_von TEXT NOT NULL DEFAULT '', geklaert TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS p2_pruefungen (
  id TEXT PRIMARY KEY, planung TEXT NOT NULL, ebene TEXT NOT NULL, bezug TEXT NOT NULL, schritt TEXT NOT NULL, paket_sha256 TEXT NOT NULL,
  kanten_sha256 TEXT NOT NULL, bericht TEXT NOT NULL, urteil TEXT NOT NULL, wer TEXT NOT NULL, ts TEXT NOT NULL, UNIQUE (planung, ebene, bezug, paket_sha256, wer));
CREATE TABLE IF NOT EXISTS p2_pruefer (agent TEXT PRIMARY KEY, erteilt TEXT NOT NULL, widerrufen TEXT NOT NULL DEFAULT '');
-- S-568 (D-8): Halt nur für die Betroffenen (betroffene und eintraege als JSON-Liste), ende leer: er gilt.
CREATE TABLE IF NOT EXISTS p2_halte (
  id TEXT PRIMARY KEY, planung TEXT NOT NULL, ebene TEXT NOT NULL, ausloeser TEXT NOT NULL, betroffene TEXT NOT NULL, eintraege TEXT NOT NULL, grund TEXT NOT NULL,
  von TEXT NOT NULL, beginn TEXT NOT NULL, ende TEXT NOT NULL DEFAULT '', ende_von TEXT NOT NULL DEFAULT '', entscheidung TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS nicht_betroffen (planung TEXT NOT NULL, ziel TEXT NOT NULL, einheit TEXT NOT NULL, grund TEXT NOT NULL, von TEXT NOT NULL, ts TEXT NOT NULL, PRIMARY KEY (planung, ziel, einheit));
CREATE TABLE IF NOT EXISTS feature_teams (feature TEXT NOT NULL, team TEXT NOT NULL, PRIMARY KEY (feature, team));
CREATE TABLE IF NOT EXISTS abhaengigkeiten (
  id TEXT PRIMARY KEY, planung TEXT NOT NULL, von_feature TEXT NOT NULL, auf_feature TEXT NOT NULL, grund TEXT NOT NULL, status TEXT NOT NULL,
  angefragt_von TEXT NOT NULL, entschieden_von TEXT, antwort TEXT, erstellt TEXT NOT NULL, entschieden TEXT);
CREATE TABLE IF NOT EXISTS sprints (
  id TEXT PRIMARY KEY, planung TEXT NOT NULL, team TEXT NOT NULL, etappe INTEGER NOT NULL, nummer INTEGER NOT NULL,
  schaetzung_h REAL, schaetz_termin TEXT, nachgeplant INTEGER NOT NULL DEFAULT 0, von TEXT NOT NULL, erstellt TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS etappen_zeiten (planung TEXT NOT NULL, etappe INTEGER NOT NULL, start TEXT NOT NULL, ende TEXT, PRIMARY KEY (planung, etappe));
CREATE TABLE IF NOT EXISTS takt_durchgang (id INTEGER PRIMARY KEY CHECK (id = 1), nummer INTEGER NOT NULL, ts TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS wartezeiten (
  gegenstand TEXT NOT NULL, grund TEXT NOT NULL, von_durchgang INTEGER NOT NULL, bis_durchgang INTEGER NOT NULL, von TEXT NOT NULL, bis TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS wartezeiten_gegenstand ON wartezeiten (gegenstand, grund, bis_durchgang);

-- P11 Impulse einer Planung (Eintrag 046): Offen heißt `antrag IS NULL`, der nächste Antrag schließt ihn. `staende` ist der Fingerabdruck je einheit:E und team:T im Moment des Impulses (JSON).
CREATE TABLE IF NOT EXISTS planung_impulse (
  id TEXT PRIMARY KEY, planung TEXT NOT NULL, art TEXT NOT NULL, grund TEXT NOT NULL, von TEXT NOT NULL, freigabe TEXT, staende TEXT NOT NULL, ts TEXT NOT NULL, antrag TEXT);
-- Je Impuls eine Antwort je Einheit bzw. Team, eine neue ersetzt die alte (gebaut wie planung_fertig).
CREATE TABLE IF NOT EXISTS impuls_antworten (
  impuls TEXT NOT NULL, ebene TEXT NOT NULL, bezug TEXT NOT NULL, antwort TEXT NOT NULL, text TEXT NOT NULL, von TEXT NOT NULL, ts TEXT NOT NULL,
  PRIMARY KEY (impuls, ebene, bezug));

-- P11 Prüfläufe (Eintrag 039): je Kriterium und Arbeitsbaum ein Ergebnis. `commit_hash`, weil COMMIT in SQL ein Schlüsselwort ist.
CREATE TABLE IF NOT EXISTS prueflaeufe (
  id TEXT PRIMARY KEY, story TEXT NOT NULL, runde INTEGER NOT NULL, kriterium TEXT NOT NULL, version INTEGER NOT NULL, pruefung TEXT NOT NULL,
  produkt TEXT NOT NULL, commit_hash TEXT NOT NULL, ergebnis TEXT NOT NULL, grund TEXT NOT NULL, ausgabe TEXT NOT NULL, dauer_ms INTEGER NOT NULL, ts TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS prueflaeufe_story ON prueflaeufe (story, runde, kriterium, version, produkt);
CREATE TABLE IF NOT EXISTS fachreviews (
  id TEXT PRIMARY KEY, story TEXT NOT NULL, runde INTEGER NOT NULL, review TEXT NOT NULL, produkt TEXT NOT NULL, commit_hash TEXT NOT NULL,
  agent TEXT NOT NULL, ergebnis TEXT NOT NULL, befunde TEXT NOT NULL, ts TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS fachreviews_story ON fachreviews (story, runde, review, produkt);
-- Vorgemerkte Berichte (S-652, gestuft messen): Der fertige Bericht wartet auf die Vollmessung aller Pflicht-Suiten am berichteten Commit, die die
-- Plattform bei der Abgabe angefordert hat. Je Story höchstens eine Zeile. `plan`: JSON-Liste [produkt, commit, prüfung], was voll und grün gemessen sein
-- muss. `entscheidung`: der bei der Abgabe verbrauchte Eintrag der Entscheidungspflicht (D-n) oder leer. Ist die Vollmessung grün, wird daraus ohne neue
-- Abgabe die Zeile in `berichte` (`messlauf.bericht_nach_vollmessung`). Sonst fällt die Zeile weg.
CREATE TABLE IF NOT EXISTS bericht_vormerkungen (
  story TEXT PRIMARY KEY, runde INTEGER NOT NULL, agent TEXT NOT NULL, instanz TEXT, fence INTEGER NOT NULL, zusammenfassung TEXT NOT NULL,
  belege TEXT NOT NULL, plan TEXT NOT NULL, entscheidung TEXT NOT NULL DEFAULT '', ts TEXT NOT NULL, schritt TEXT NOT NULL DEFAULT '');
-- S-445 (k1 d): Bindung je Kriterium an den angenommenen Schritt der Rolle, die es misst (`misst` T-UT: R-n in `berichte`, T-AM und Prüfzelle: P-n in
-- `pruefungen`). Der Schritt trägt selbst Fassung, Stand ({produkt: commit} als JSON, sonst `ohne_arbeitsbaum` 1), Runde und Person, festgehalten bei der
-- Abgabe. `herkunft`: angabe (die Rolle hat status, wert, beleg genannt) oder schritt_bestanden (muss oder ohne Stufe ohne Angabe). Nur anhängen. Schritte
-- ohne Zeile (Bestand) zählen nicht, nachgetragen wird nichts.
CREATE TABLE IF NOT EXISTS schritt_bindungen (
  schritt TEXT NOT NULL, story TEXT NOT NULL, runde INTEGER NOT NULL, misst TEXT NOT NULL, person TEXT NOT NULL, schluessel TEXT NOT NULL,
  version INTEGER NOT NULL, ohne_arbeitsbaum INTEGER NOT NULL, stand TEXT NOT NULL, status TEXT NOT NULL, wert TEXT NOT NULL DEFAULT '',
  beleg TEXT NOT NULL DEFAULT '', herkunft TEXT NOT NULL, PRIMARY KEY (schritt, schluessel));
CREATE TABLE IF NOT EXISTS berichtsstaende (
  story TEXT NOT NULL, runde INTEGER NOT NULL, produkt TEXT NOT NULL, commit_hash TEXT NOT NULL, bericht TEXT NOT NULL, ts TEXT NOT NULL,
  PRIMARY KEY (story, runde, produkt));
-- Einarbeitungen des Hauptzweigs (0.13.0, Block 6, Eintrag 060): Der Takt hat den Hauptzweig ohne Modell in den Story-Zweig eingearbeitet
-- (`integration.einarbeiten`). Je Schritt eine Kennung (EI-n), je Produkt eine Zeile: `von_commit` war der berichtete Stand, `nach_commit` ist der
-- Merge-Commit der Firma und jetzt der berichtete Stand derselben Runde, `main_sha` der eingearbeitete Stand des Hauptzweigs. Die Runde bleibt.
-- `fachreview.offen` folgt der Kette nach_commit → von_commit (`integration.kette`), der Deckel zählt Schritte je Story und Runde.
CREATE TABLE IF NOT EXISTS einarbeitungen (
  id TEXT NOT NULL, story TEXT NOT NULL, runde INTEGER NOT NULL, produkt TEXT NOT NULL, von_commit TEXT NOT NULL, nach_commit TEXT NOT NULL,
  main_sha TEXT NOT NULL, zeit TEXT NOT NULL, PRIMARY KEY (id, produkt));
CREATE INDEX IF NOT EXISTS einarbeitungen_story ON einarbeitungen (story, runde, produkt, nach_commit);
CREATE TABLE IF NOT EXISTS schaetz_zaehlbeginn (planung TEXT NOT NULL, von TEXT NOT NULL, ab_termin INTEGER NOT NULL, PRIMARY KEY (planung, von));
-- Merge-Queue (S-704, `mergequeue`): Platz je berichteter Story, und je Produkt höchstens eine Reservierung des Hauptzweigs mit Frist
CREATE TABLE IF NOT EXISTS merge_warteschlange (story TEXT PRIMARY KEY, runde INTEGER NOT NULL, seit TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS merge_reservierungen (produkt TEXT PRIMARY KEY, story TEXT NOT NULL, runde INTEGER NOT NULL, bis TEXT NOT NULL, ts TEXT NOT NULL);
-- S-1397 (ADR 161): kurze Reservierung nach einer automatischen Rückgabe der Art hauptzweig, `runde` ist die neue Runde, `rueckgabe` die Zeile in `rueckgaben`
CREATE TABLE IF NOT EXISTS merge_kurz (story TEXT PRIMARY KEY, runde INTEGER NOT NULL, rueckgabe TEXT NOT NULL, ts TEXT NOT NULL);
-- S-473 (A-k24 Teil 5, `etappenlauf`): die volle Suite am Hauptzweig nach der letzten Story einer Etappe, und ihre Messungen am Kopf und je Probe der Bisektion
CREATE TABLE IF NOT EXISTS etappenlaeufe (
  id TEXT PRIMARY KEY, planung TEXT NOT NULL, etappe TEXT NOT NULL, produkt TEXT NOT NULL, kopf TEXT NOT NULL, stories TEXT NOT NULL, zustand TEXT NOT NULL,
  grund TEXT NOT NULL DEFAULT '', ursache_story TEXT NOT NULL DEFAULT '', infra TEXT NOT NULL DEFAULT '', vorher_rot TEXT NOT NULL DEFAULT '',
  begonnen TEXT NOT NULL, beendet TEXT);
CREATE TABLE IF NOT EXISTS etappenlauf_messungen (
  etappenlauf TEXT NOT NULL, messlauf TEXT PRIMARY KEY, commit_hash TEXT NOT NULL, pruefung TEXT NOT NULL, art TEXT NOT NULL);
-- S-473: Seit wann der Merge-Stopp die laufende Release-Frist einer Story anhält, nach dem Stopp verlängert sich `merge_release.bis` um diese Dauer
CREATE TABLE IF NOT EXISTS merge_release_pausen (story TEXT PRIMARY KEY, seit TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS release_kennzeichen (eintrag TEXT PRIMARY KEY, von TEXT NOT NULL, ts TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS merge_release (
  story TEXT PRIMARY KEY, runde INTEGER NOT NULL, beginn TEXT NOT NULL, bis TEXT NOT NULL, produkte TEXT NOT NULL,
  aktiv INTEGER NOT NULL DEFAULT 1, verfallen INTEGER NOT NULL DEFAULT 0);

-- P2
CREATE TABLE IF NOT EXISTS nachrichten (
  id TEXT PRIMARY KEY, von TEXT NOT NULL, an TEXT NOT NULL, code TEXT NOT NULL, decke TEXT NOT NULL, vorgang TEXT NOT NULL, frist TEXT NOT NULL,
  fingerprint TEXT NOT NULL, status TEXT NOT NULL, prio INTEGER NOT NULL DEFAULT 0, inhalt TEXT, extern INTEGER NOT NULL DEFAULT 0,
  erstellt TEXT NOT NULL, erledigt_code TEXT, erledigt_ts TEXT);
CREATE INDEX IF NOT EXISTS nachrichten_an ON nachrichten (an, status);
CREATE TABLE IF NOT EXISTS termine (
  id TEXT PRIMARY KEY, thema TEXT NOT NULL, story TEXT NOT NULL, runden INTEGER NOT NULL, teilnehmer TEXT NOT NULL, zeitpunkt TEXT NOT NULL,
  verschiebungen INTEGER NOT NULL DEFAULT 0, status TEXT NOT NULL, von TEXT NOT NULL, erstellt TEXT NOT NULL,
  planung TEXT NOT NULL DEFAULT '', ende TEXT NOT NULL DEFAULT '', werte TEXT NOT NULL DEFAULT '');

-- P12
CREATE TABLE IF NOT EXISTS laeufe (
  run TEXT PRIMARY KEY, agent TEXT NOT NULL, instanz TEXT NOT NULL, modell TEXT NOT NULL, org_version TEXT NOT NULL, story TEXT NOT NULL, kette TEXT NOT NULL,
  ziel TEXT NOT NULL, topf TEXT NOT NULL, einheit TEXT NOT NULL, team TEXT NOT NULL, start TEXT NOT NULL, ende TEXT NOT NULL, dauer_ms INTEGER NOT NULL,
  turns INTEGER NOT NULL, kosten_usd REAL NOT NULL, is_error INTEGER NOT NULL, permission_denials TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS buchungen (
  id TEXT PRIMARY KEY, run TEXT NOT NULL, agent TEXT NOT NULL, team TEXT NOT NULL, einheit TEXT NOT NULL, story TEXT NOT NULL, ziel TEXT NOT NULL, kette TEXT NOT NULL,
  topf TEXT NOT NULL, modell TEXT NOT NULL, input_tokens INTEGER NOT NULL, output_tokens INTEGER NOT NULL, cache_read INTEGER NOT NULL, cache_creation INTEGER NOT NULL,
  kosten_usd REAL NOT NULL, ts TEXT NOT NULL);

-- P1
CREATE TABLE IF NOT EXISTS plaene (
  ebene TEXT NOT NULL, bezug TEXT NOT NULL, topf TEXT NOT NULL, betrag_eur REAL NOT NULL, gesetzt_von TEXT NOT NULL, ts TEXT NOT NULL, PRIMARY KEY (ebene, bezug, topf));
-- 0.13.0, Block 7b (Richtung Gruender 14.11.: neue Planung, neue Budgets): Zielbudget je Planung. `planung` leer heißt für die nächste Planung des Ziels,
-- `planung.starten_mensch` bindet die Zeile an die neue Planung. Zielbudgets stehen nur hier, `plaene` trägt keine Zeile der Ebene ziel mehr.
CREATE TABLE IF NOT EXISTS ziel_budgets (
  ziel TEXT NOT NULL, planung TEXT NOT NULL, topf TEXT NOT NULL, betrag_eur REAL NOT NULL, gesetzt_von TEXT NOT NULL, ts TEXT NOT NULL, PRIMARY KEY (ziel, planung, topf));
CREATE TABLE IF NOT EXISTS kosten (posten TEXT PRIMARY KEY, art TEXT NOT NULL, jahreswert_eur REAL NOT NULL, gesetzt_von TEXT NOT NULL, ts TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS massnahmen (
  id TEXT PRIMARY KEY, ebene TEXT NOT NULL, bezug TEXT NOT NULL, was TEXT NOT NULL, akteur TEXT NOT NULL, frist TEXT NOT NULL, status TEXT NOT NULL, notiz TEXT NOT NULL,
  von TEXT NOT NULL, erstellt TEXT NOT NULL, geaendert TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS struktur_posten (id TEXT PRIMARY KEY, agent TEXT NOT NULL, einheit TEXT NOT NULL, topf TEXT NOT NULL, von TEXT NOT NULL, run TEXT NOT NULL, ts TEXT NOT NULL);

-- P4
CREATE TABLE IF NOT EXISTS konsultationen (id TEXT PRIMARY KEY, vorgabe TEXT NOT NULL, story TEXT NOT NULL, agent TEXT NOT NULL, run TEXT NOT NULL, ts TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS regeln (id TEXT PRIMARY KEY, regel TEXT NOT NULL, gilt_fuer TEXT NOT NULL, festgelegt_von TEXT NOT NULL, beantragt_von TEXT NOT NULL, status TEXT NOT NULL, ts TEXT NOT NULL);

-- P13
CREATE TABLE IF NOT EXISTS prozesse (
  id TEXT NOT NULL, version INTEGER NOT NULL, name TEXT NOT NULL, art TEXT NOT NULL, schritte TEXT NOT NULL, vier_augen INTEGER NOT NULL, von TEXT NOT NULL, ts TEXT NOT NULL, PRIMARY KEY (id, version));
CREATE TABLE IF NOT EXISTS durchlaeufe (
  id TEXT PRIMARY KEY, prozess TEXT NOT NULL, prozess_version INTEGER NOT NULL, story TEXT NOT NULL, kette TEXT NOT NULL, gestartet_von TEXT NOT NULL, start TEXT NOT NULL,
  ende TEXT, beendet_von TEXT, ergebnis TEXT, freigabe TEXT, tokens INTEGER, kosten_usd REAL);
CREATE TABLE IF NOT EXISTS ketten (id TEXT PRIMARY KEY, auftrag TEXT NOT NULL, auftraggeber TEXT NOT NULL, teams TEXT NOT NULL, ansprechpartner TEXT NOT NULL, regelwerk TEXT NOT NULL, von TEXT NOT NULL, ts TEXT NOT NULL);

-- P6
CREATE TABLE IF NOT EXISTS entscheidungen (
  id TEXT PRIMARY KEY, ebene TEXT NOT NULL, titel TEXT NOT NULL, optionen TEXT NOT NULL, entscheidung TEXT NOT NULL, begruendung TEXT NOT NULL, erwartung TEXT NOT NULL, stichtag TEXT NOT NULL, agent TEXT NOT NULL, ts TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS entscheidung_belege (id TEXT PRIMARY KEY, quellen TEXT NOT NULL, bezug TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS entscheidung_nutzung (
  entscheidung TEXT PRIMARY KEY, story TEXT NOT NULL, schritt TEXT NOT NULL, gegenstand TEXT NOT NULL DEFAULT '', agent TEXT NOT NULL, ts TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS entscheidung_nutzung_story ON entscheidung_nutzung (story, schritt);
-- S-643 (D-411): Messläufe, die bei eingeschalteter Pflicht `messlauf_rot` angefordert wurden
CREATE TABLE IF NOT EXISTS messlauf_pflicht (messlauf TEXT PRIMARY KEY);
-- S-530: wozu und von wem ein Messlauf misst, den die Plattform zu einem Kriterium angestoßen hat. Festgehalten vor dem Lauf, danach nie geändert.
-- `vorschrift` ist die Messvorschrift der Fassung. Ein Messlauf eines Agenten hat keine Zeile und setzt nie ein Ergebnis.
CREATE TABLE IF NOT EXISTS messlauf_zwecke (
  messlauf TEXT NOT NULL, eintrag TEXT NOT NULL, schluessel TEXT NOT NULL, version INTEGER NOT NULL, vorschrift TEXT NOT NULL, misst TEXT NOT NULL,
  angestossen_von TEXT NOT NULL, ts TEXT NOT NULL, PRIMARY KEY (messlauf, schluessel, version));
-- S-532: Prüfsumme der JUnit-XML, die ein Messlauf zu einem Kriterium an diesem Commit geschrieben hat. Die Datei liegt in `laufzeit/messlauf_junit/`.
CREATE TABLE IF NOT EXISTS messlauf_junit (messlauf TEXT PRIMARY KEY, commit_hash TEXT NOT NULL, sha256 TEXT NOT NULL);
-- S-748: je Fernlauf mit Ergebnis, ob er gezogen wurde. `ergebnis` und `grund` sind die Rückmeldung, `gegen` die Gegenmessung auf dem Firmen-Mac
CREATE TABLE IF NOT EXISTS messlauf_stichproben (
  messlauf TEXT PRIMARY KEY, rechner TEXT NOT NULL, epoche TEXT NOT NULL, gezogen INTEGER NOT NULL, ergebnis TEXT NOT NULL, grund TEXT NOT NULL,
  gegen TEXT NOT NULL DEFAULT '', stand TEXT NOT NULL DEFAULT '');
-- S-748: gesperrte Messrechner, gesperrt solange `entsperrt` leer ist
CREATE TABLE IF NOT EXISTS messrechner_sperren (
  rechner TEXT NOT NULL, messlauf TEXT NOT NULL, gegen TEXT NOT NULL, gesperrt TEXT NOT NULL, entsperrt TEXT NOT NULL DEFAULT '',
  freigabe TEXT NOT NULL DEFAULT '');
-- S-531: Messbefehl (sha256 wie im Plan-Hash) je Prüfskript-Kriterium, festgehalten mit dem Planantrag
CREATE TABLE IF NOT EXISTS plan_messbefehle (
  freigabe TEXT NOT NULL, eintrag TEXT NOT NULL, schluessel TEXT NOT NULL, version INTEGER NOT NULL, sha256 TEXT NOT NULL,
  PRIMARY KEY (freigabe, eintrag, schluessel, version));
-- S-529 (RN-3): ein Mangel, der von einer Story an ein tragendes Kriterium einer anderen Story geht. Er gilt erst mit der Zustimmung des E-PO
CREATE TABLE IF NOT EXISTS mangel_verschiebungen (
  id TEXT PRIMARY KEY, mangel TEXT NOT NULL, story TEXT NOT NULL, ziel_story TEXT NOT NULL, schluessel TEXT NOT NULL, muss TEXT NOT NULL, frist TEXT NOT NULL,
  ziel TEXT NOT NULL, kriterien_sha256 TEXT NOT NULL, von TEXT NOT NULL, ts TEXT NOT NULL, zugestimmt_von TEXT NOT NULL DEFAULT '',
  zugestimmt_ts TEXT NOT NULL DEFAULT '');
-- S-529 (R-21): ein nicht erfülltes Ergebnis am Ziel oder Epic, das die Abnahme eines Korrektur-Features veraltet hat. Der Status bleibt stehen, `schritt` ist die Neumessung
CREATE TABLE IF NOT EXISTS ergebnisse_veraltet (
  ergebnis TEXT PRIMARY KEY, feature TEXT NOT NULL, schritt TEXT NOT NULL DEFAULT '', ts TEXT NOT NULL);
-- S-607 (G-61): der Abschlusscode je beendetem Ziel (`abschlusscode.py`).
CREATE TABLE IF NOT EXISTS abschlusscodes (eintrag TEXT PRIMARY KEY, code TEXT NOT NULL, ts TEXT NOT NULL);
-- S-515 (G-49): Firmenwissen vom Beginn von P1 je Ziel und das Protokoll der Zugriffe darauf (`firmenwissen`)
CREATE TABLE IF NOT EXISTS firmenwissen_pakete (ziel TEXT PRIMARY KEY, sha256 TEXT NOT NULL, inhalt TEXT NOT NULL, ts TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS firmenwissen_zugriffe (
  id TEXT PRIMARY KEY, ziel TEXT NOT NULL, agent TEXT NOT NULL, run TEXT NOT NULL, bereich TEXT NOT NULL, quellen TEXT NOT NULL, paket_sha256 TEXT NOT NULL, ts TEXT NOT NULL);
-- S-458 (k9-Staffel): jede Ziehung einer Story, für das gleitende Fenster des gestaffelten Starts (`vergabe`)
CREATE TABLE IF NOT EXISTS ziehungen (nr INTEGER PRIMARY KEY, story TEXT NOT NULL, agent TEXT NOT NULL, ts TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS ziehungen_ts ON ziehungen (ts);

-- S-541 (G-43): jeder Prüflauf eines Zielentwurfs mit seinem Kontextpaket (JSON), dem sha256 des Pakets und dem Ergebnis (JSON)
CREATE TABLE IF NOT EXISTS ziel_prueflaeufe (
  id TEXT PRIMARY KEY, ziel TEXT NOT NULL, pruefer TEXT NOT NULL, kontext TEXT NOT NULL, kontext_sha256 TEXT NOT NULL, ergebnis TEXT NOT NULL, ts TEXT NOT NULL);

-- S-543: Runden eines Zielentwurfs. `nummer` läuft je Ziel durch, `runde` ist der Zähler, `freigabe` die Zielfreigabe, die die Runde verbraucht hat. `antwort` (JSON) und `urteil` leer, solange die Runde offen ist
CREATE TABLE IF NOT EXISTS ziel_runden (
  ziel TEXT NOT NULL, nummer INTEGER NOT NULL, runde INTEGER NOT NULL, prueflauf TEXT NOT NULL, vorlage TEXT NOT NULL, antwort TEXT NOT NULL DEFAULT '', urteil TEXT NOT NULL DEFAULT '',
  von TEXT NOT NULL DEFAULT '', vorgelegt TEXT NOT NULL, beantwortet TEXT NOT NULL DEFAULT '',
  freigabe TEXT NOT NULL DEFAULT '', PRIMARY KEY (ziel, nummer));

-- S-545 (G-41): Zielvorgänge der Zielphase P1. stand: offen, entwurf, antrag, freigegeben, beendet. `antrag` ist die letzte Zielfreigabe der Plattform, `antrag_runde` ihre Runde, `weigerung` die gemeldete Weigerung des Takts
CREATE TABLE IF NOT EXISTS ziel_vorgaenge (
  id TEXT PRIMARY KEY, thema TEXT NOT NULL, stand TEXT NOT NULL, ersteller TEXT NOT NULL, eroeffnet_von TEXT NOT NULL, auftrag TEXT NOT NULL,
  ziel TEXT NOT NULL DEFAULT '', antrag TEXT NOT NULL DEFAULT '', antrag_runde INTEGER NOT NULL DEFAULT 0, stufe INTEGER NOT NULL DEFAULT 0, seit TEXT NOT NULL, erstellt TEXT NOT NULL,
  weigerung TEXT NOT NULL DEFAULT '');
CREATE UNIQUE INDEX IF NOT EXISTS ziel_vorgaenge_ziel ON ziel_vorgaenge (ziel) WHERE ziel != '' AND stand != 'beendet';

-- S-546 (P1.9, P1.10): Teilfreigaben eines Zielantrags je Kriterium. art: frei oder zurueck. `nummer` ist die Runde des Antrags, `verbraucht` die Zielfreigabe, die die Zeile ablöst
CREATE TABLE IF NOT EXISTS ziel_teilfreigaben (
  ziel TEXT NOT NULL, schluessel TEXT NOT NULL, teil_sha256 TEXT NOT NULL, art TEXT NOT NULL, grund TEXT NOT NULL DEFAULT '', nummer INTEGER NOT NULL, freigabe TEXT NOT NULL,
  von TEXT NOT NULL, ts TEXT NOT NULL, verbraucht TEXT NOT NULL DEFAULT '', PRIMARY KEY (freigabe, schluessel));

-- Freigaben
CREATE TABLE IF NOT EXISTS freigaben (
  id TEXT PRIMARY KEY, art TEXT NOT NULL, gegenstand TEXT NOT NULL, was TEXT NOT NULL, warum TEXT NOT NULL, risiko TEXT NOT NULL, rollback TEXT NOT NULL, nachweis TEXT NOT NULL,
  von TEXT NOT NULL, status TEXT NOT NULL, mensch TEXT, grund TEXT, vorher TEXT, erstellt TEXT NOT NULL, entschieden TEXT);

-- Stab-Verben
CREATE TABLE IF NOT EXISTS verben (
  id TEXT PRIMARY KEY, verb TEXT NOT NULL, gegenstand TEXT NOT NULL, kette TEXT NOT NULL, lauf TEXT NOT NULL, einheit TEXT NOT NULL, grund TEXT NOT NULL, daten TEXT NOT NULL,
  agent TEXT NOT NULL, instanz TEXT NOT NULL, status TEXT NOT NULL, ts TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS takt_versuche (schluessel TEXT PRIMARY KEY, zustand TEXT NOT NULL, anzahl INTEGER NOT NULL, gemeldet INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS einschraenkungen (id TEXT PRIMARY KEY, art TEXT NOT NULL, ziel TEXT NOT NULL, grund TEXT NOT NULL, von TEXT NOT NULL, status TEXT NOT NULL, ts TEXT NOT NULL, aufgehoben_von TEXT, aufgehoben_ts TEXT);

-- Fortsetzen einer angehaltenen Story (Eintrag 046), keine Stab-Verben. `entscheidung` ist die D-n des T-PO, NULL auf dem Weg für Menschen (UNIQUE lässt mehrere NULL zu).
CREATE TABLE IF NOT EXISTS fortsetzungen (
  id TEXT PRIMARY KEY, story TEXT NOT NULL, runde INTEGER NOT NULL, grenze INTEGER NOT NULL,
  entscheidung TEXT UNIQUE, von TEXT NOT NULL, grund TEXT NOT NULL,
  halt TEXT NOT NULL, marken TEXT NOT NULL, zaehlt INTEGER NOT NULL, ts TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS fortsetzungen_story ON fortsetzungen (story);

-- S-582 (Z-40 k3): Schritte des Konsequenzautomaten, je Story, Zahl roter Iterationen und Konsequenz einmal, und der Konsequenzimpuls (seine Adhoc stehen in `adhoc.impuls`, S-591).
-- Beide bleiben leer, solange der Automat ausgeschaltet ist (`konsequenzautomat`).
CREATE TABLE IF NOT EXISTS konsequenz_schritte (
  story TEXT NOT NULL, rote_iterationen INTEGER NOT NULL, zeile TEXT NOT NULL, konsequenz TEXT NOT NULL, ts TEXT NOT NULL,
  PRIMARY KEY (story, rote_iterationen, konsequenz));
CREATE TABLE IF NOT EXISTS story_impulse (
  id TEXT PRIMARY KEY, story TEXT NOT NULL, rote_iterationen INTEGER NOT NULL, ursache TEXT NOT NULL, von TEXT NOT NULL, ts TEXT NOT NULL,
  UNIQUE (story, rote_iterationen));

-- S-594 (Z-40 k5): Werkzeug-Schritte nach der zweiten gleichen Verweigerung (`laufzeit_werkzeug`). `zahl`: Läufe mit dieser Verweigerung beim Anlegen.
CREATE TABLE IF NOT EXISTS laufzeit_werkzeuge (
  story TEXT NOT NULL, faehigkeit TEXT NOT NULL, zahl INTEGER NOT NULL, aussenschritt TEXT NOT NULL, ts TEXT NOT NULL, PRIMARY KEY (story, faehigkeit, zahl));

-- S-597 (H-26): Diagnosepakete der Plattform vor dem Konsequenzimpuls und vor jeder Eskalation. Nur anhängen. `bezug`: die Nachricht oder der Impuls, vor dem
-- das Paket entsteht, beim Weckruf des Automaten leer. `inhalt` ist JSON, `sha256` darüber.
CREATE TABLE IF NOT EXISTS diagnosepakete (
  id TEXT PRIMARY KEY, gegenstand TEXT NOT NULL, anlass TEXT NOT NULL CHECK (anlass IN ('impuls', 'eskalation')), bezug TEXT NOT NULL DEFAULT '',
  inhalt TEXT NOT NULL, sha256 TEXT NOT NULL, ts TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS diagnosepakete_bezug ON diagnosepakete (bezug);

-- Verwerfen (Eintrag 048): nur ein Mensch. `eintrag` ist der verworfene Eintrag, `betroffen` die Kennungen, die dabei den Status verworfen bekamen
-- (JSON-Liste, sortiert, mit `eintrag`). `mensch` ist gruender oder sparring. Der Grund steht nur hier, nie in der Kette.
CREATE TABLE IF NOT EXISTS verwerfungen (
  id TEXT PRIMARY KEY, eintrag TEXT NOT NULL, grund TEXT NOT NULL, mensch TEXT NOT NULL, betroffen TEXT NOT NULL, ts TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS verwerfungen_eintrag ON verwerfungen (eintrag);

-- Vorgemerktes Verwerfen (0.13.0, Block 8): `./firma verwerfen … --nach-lauf`, wenn nur ein laufender Lauf oder ein lebender Claim hindert. Der Takt führt es
-- nach `launcher.aufraeumen` aus, sobald an den Betroffenen keine Sperre mehr liegt (`backlog._verwerfen`, Akteur bleibt der Mensch). `run` ist der Lauf,
-- der hinderte (leer bei einem Claim ohne Lauf), `agent` sein Agent oder der Inhaber des Claims. Dessen lebender Claim zählt bei der Ausführung nicht.
-- status: offen, ausgefuehrt (`verwerfung` = VW-n), abgebrochen (`abbruch` = Grund der Weigerung). Der Grund steht nur hier, nie in der Kette.
CREATE TABLE IF NOT EXISTS verwerfungen_vorgemerkt (
  id TEXT PRIMARY KEY, eintrag TEXT NOT NULL, grund TEXT NOT NULL, mensch TEXT NOT NULL, run TEXT NOT NULL, agent TEXT NOT NULL, status TEXT NOT NULL,
  verwerfung TEXT NOT NULL DEFAULT '', abbruch TEXT NOT NULL DEFAULT '', ts TEXT NOT NULL, erledigt TEXT);
CREATE INDEX IF NOT EXISTS verwerfungen_vorgemerkt_status ON verwerfungen_vorgemerkt (status, eintrag);

-- S-510 (N-6 Teil 1): Antrag VA-n eines T-PO, eine eigene, nie gezogene Story zu verwerfen. status: offen, bestaetigt, abgelehnt (`ablehnung` = Grund), ueberholt.
-- Die Gründe stehen nur hier, nie in der Kette (dort nur sha256).
CREATE TABLE IF NOT EXISTS verwerf_antraege (
  id TEXT PRIMARY KEY, eintrag TEXT NOT NULL, grund TEXT NOT NULL, ersatz TEXT NOT NULL, von TEXT NOT NULL, status TEXT NOT NULL,
  ablehnung TEXT NOT NULL DEFAULT '', entschieden_von TEXT NOT NULL DEFAULT '', entschieden TEXT NOT NULL DEFAULT '', ts TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS verwerf_antraege_eintrag ON verwerf_antraege (eintrag, status);

-- Entwürfe ändern (Eintrag 049): je geändertem Feld eine Zeile EA-n mit altem und neuem Text. Der Text steht nur hier, nie in der Kette (dort nur sha256).
CREATE TABLE IF NOT EXISTS eintrag_aenderungen (
  id TEXT PRIMARY KEY, eintrag TEXT NOT NULL, feld TEXT NOT NULL, vorher TEXT NOT NULL, nachher TEXT NOT NULL, von TEXT NOT NULL, ts TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS eintrag_aenderungen_eintrag ON eintrag_aenderungen (eintrag);

-- Aufträge an den Architekten (Eintrag 052): je Lauf der Weg. `referenz` ist die Freigabe A-n (Art architekt) beim Weg stab, sonst ''.
CREATE TABLE IF NOT EXISTS architekt_auftraege (
  run TEXT PRIMARY KEY, weg TEXT NOT NULL, referenz TEXT NOT NULL, auftraggeber TEXT NOT NULL, auftrag_sha256 TEXT NOT NULL, ts TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS architekt_auftraege_referenz ON architekt_auftraege (referenz);

-- Zustimmungen des Architekten (Eintrag 052). ergebnis: zugestimmt, ausserhalb, freigegeben (Gruender erteilt den Antrag), abgelehnt.
-- Basis ist der Baum von geruest/ beim Zustimmen. Ohne Wirkung auf geruest/ in 0.11.0.
CREATE TABLE IF NOT EXISTS zustimmungen (
  id TEXT PRIMARY KEY, produkt TEXT NOT NULL, version TEXT NOT NULL, commit_hash TEXT NOT NULL, org_version TEXT NOT NULL,
  basis_commit TEXT NOT NULL, basis_version TEXT NOT NULL, story TEXT NOT NULL, pfade TEXT NOT NULL, regeln TEXT NOT NULL,
  ergebnis TEXT NOT NULL, freigabe TEXT, auftrag TEXT NOT NULL DEFAULT '', begruendung TEXT NOT NULL,
  agent TEXT NOT NULL, run TEXT NOT NULL, ts TEXT NOT NULL, mensch TEXT, entschieden TEXT);
CREATE INDEX IF NOT EXISTS zustimmungen_commit ON zustimmungen (commit_hash, basis_commit);

-- Zustimmungsläufe (Eintrag 052, Teil D): Testsuiten aus `vor_zustimmung` für genau einen Commit, angefordert von `zustimmen`, ausgeführt vom Takt
-- in der Sandbox des Prüflaufs. zustand: angefordert, laeuft, gruen, rot, fehler. Die Ausgabe ist das gekürzte, bereinigte Ende, die Kette trägt sha256.
CREATE TABLE IF NOT EXISTS zustimmungslaeufe (
  id TEXT PRIMARY KEY, produkt TEXT NOT NULL, commit_hash TEXT NOT NULL, pruefung TEXT NOT NULL, zustand TEXT NOT NULL, grund TEXT NOT NULL DEFAULT '',
  angefordert_von TEXT NOT NULL, angefordert TEXT NOT NULL, begonnen TEXT, beendet TEXT, ausgabe TEXT NOT NULL DEFAULT '', dauer_ms INTEGER NOT NULL DEFAULT 0);
CREATE INDEX IF NOT EXISTS zustimmungslaeufe_commit ON zustimmungslaeufe (commit_hash, pruefung);
CREATE INDEX IF NOT EXISTS zustimmungslaeufe_zustand ON zustimmungslaeufe (zustand);

-- Außenschritte (Eintrag 052): Arbeit mit Netz, Docker oder Konto des Gründers, ausgeführt von einem Menschen. Texte nur hier, die Kette trägt sha256.
-- `paket` ist die relative Quelle beim Anlegen (leer ohne Paket), `paket_dateien` und `ergebnis` sind JSON-Listen [{datei, bytes, sha256}], sortiert nach `datei`.
-- 0.13.0, Block 7: `kriterium` (`<Eintrag>:<Schlüssel>`) und `faellig` (`PL-n/E<Etappe>`) nur bei Außenschritten, die die Plattform selbst anlegt (`aussen.anlegen_intern`).
-- 0.13.0, Block 4 (Mandat des Architekten 0.5): `bedient_von` ist, wer zuletzt begonnen, abgeschlossen oder abgelehnt hat (gruender, sparring oder unternehmensarchitekt),
-- leer bei einer Anfrage. `mensch` bleibt der Mensch, der Architekt schreibt ihn nicht.
-- 0.13.0, Block 9: Go an einem Außenschritt der Art go. `go_sha256` ist die Prüfsumme des Pakets, an die das Go gebunden ist, `go_von` gruender (Beginnen durch Gruender)
-- oder go_vorab (der Prüfer hat ihn unter dem Go vorab der Planung `go_planung` begonnen, bis 0.13.0 der Architekt, ab 0.14.0 der Stab), `go_pruefung` sein Vermerk an diesem Schritt (GP-n,
-- ok oder einwand, Prüfung zu 0.13.0), `go_widerrufen` der Zeitpunkt des Widerrufs (auch durch den Widerruf des Go vorab oder einen Abschluss ohne Ablage).
-- Ob ein Go gilt, leitet `aussen.go_gilt` ab.
CREATE TABLE IF NOT EXISTS aussenschritte (
  id TEXT PRIMARY KEY, art TEXT NOT NULL, bezug TEXT NOT NULL, zweck TEXT NOT NULL, erwartet TEXT NOT NULL, bediener TEXT NOT NULL,
  paket TEXT NOT NULL, paket_dateien TEXT NOT NULL, paket_sha256 TEXT NOT NULL,
  status TEXT NOT NULL, von TEXT NOT NULL, erstellt TEXT NOT NULL,
  mensch TEXT, begonnen TEXT, ergebnis TEXT NOT NULL DEFAULT '[]', notiz TEXT NOT NULL DEFAULT '', grund TEXT NOT NULL DEFAULT '', entschieden TEXT,
  kriterium TEXT NOT NULL DEFAULT '', faellig TEXT NOT NULL DEFAULT '', bedient_von TEXT NOT NULL DEFAULT '',
  go_sha256 TEXT NOT NULL DEFAULT '', go_von TEXT NOT NULL DEFAULT '', go_zeit TEXT NOT NULL DEFAULT '', go_planung TEXT NOT NULL DEFAULT '',
  go_widerrufen TEXT NOT NULL DEFAULT '', go_widerruf_von TEXT NOT NULL DEFAULT '', go_widerruf_grund TEXT NOT NULL DEFAULT '', go_pruefung TEXT NOT NULL DEFAULT '');
CREATE INDEX IF NOT EXISTS aussenschritte_bezug ON aussenschritte (bezug, status);

-- Übernahmen (0.13.0, Block 4, Lücke o): eine Ergebnisdatei eines abgeschlossenen Außenschritts, die ein T-UT mit `aussen_uebernehmen` bytegenau in den
-- Arbeitsbaum seiner Story gelegt hat. `ziel` relativ zur Firma (werkstatt/<story>/<produkt>/…), `bytes` und `sha256` der geschriebenen und nachgelesenen Datei.
CREATE TABLE IF NOT EXISTS aussen_uebernahmen (
  id TEXT PRIMARY KEY, aussenschritt TEXT NOT NULL, datei TEXT NOT NULL, story TEXT NOT NULL, ziel TEXT NOT NULL, bytes INTEGER NOT NULL, sha256 TEXT NOT NULL,
  agent TEXT NOT NULL, ts TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS aussen_uebernahmen_story ON aussen_uebernahmen (story);

-- Messläufe (Eintrag 054): Testsuiten aus `vor_zustimmung` auf dem HEAD des Arbeitsbaums einer Story, angefordert von T-UT oder T-PO, ausgeführt vom
-- Takt in der Sandbox des Prüflaufs. Zählen nie für Tor oder Abnahme, für zustimmen nur als Übernahme nach S-702 (e). zustand: angefordert, laeuft, gruen, rot, fehler.
-- befund: JSON {tests, fehlschlaege, fehler, uebersprungen, namen}, leer ohne Summe von unittest, bei pytest dazu bestanden, xfail, xpass, abgewaehlt, teiltests_bestanden und knoten (Patch 0.16.3).
-- auswahl (Patch 0.16.3, Teil 2, Schema 15): leer heißt die ganze Suite, sonst die geprüfte Auswahl als JSON-Liste in fester Form (`prueflauf.auswahl_pruefen`).
CREATE TABLE IF NOT EXISTS messlaeufe (
  id TEXT PRIMARY KEY, produkt TEXT NOT NULL, story TEXT NOT NULL, runde INTEGER NOT NULL, team TEXT NOT NULL, commit_hash TEXT NOT NULL,
  pruefung TEXT NOT NULL, zustand TEXT NOT NULL, grund TEXT NOT NULL DEFAULT '', angefordert_von TEXT NOT NULL, angefordert TEXT NOT NULL,
  begonnen TEXT, beendet TEXT, ausgabe TEXT NOT NULL DEFAULT '', befund TEXT NOT NULL DEFAULT '', dauer_ms INTEGER NOT NULL DEFAULT 0,
  auswahl TEXT NOT NULL DEFAULT '');
CREATE INDEX IF NOT EXISTS messlaeufe_story ON messlaeufe (story, pruefung);
CREATE INDEX IF NOT EXISTS messlaeufe_commit ON messlaeufe (commit_hash, pruefung);
CREATE INDEX IF NOT EXISTS messlaeufe_zustand ON messlaeufe (zustand);

-- Vorgängerinnen von Stories (0.13.0, Block 1): `story` wird erst vergeben, wenn `vorgaengerin` abgenommen oder verworfen ist (`planung.ziehbar`,
-- Grund `vorgaenger_offen`). Setzt und entfernt nur der T-PO des Teams von `story` (`story_vorgaenger_setzen`, `story_vorgaenger_entfernen`).
-- Zweiter Schreibweg (S-590): `adhoc.anlegen` setzt die Kante der blockierten Story auf ihren Adhoc (AH-n), sie entfernt niemand.
CREATE TABLE IF NOT EXISTS story_vorgaenger (story TEXT NOT NULL, vorgaengerin TEXT NOT NULL, von TEXT NOT NULL, ts TEXT NOT NULL, PRIMARY KEY (story, vorgaengerin));
CREATE INDEX IF NOT EXISTS story_vorgaenger_vorgaengerin ON story_vorgaenger (vorgaengerin);

-- Adhoc-Ebene (S-590, ON-k8): je Eintrag der Ebene adhoc seine Pflichtfelder. `empfaenger` ist der Eigner, `blockiert` die Story, die auf ihn wartet.
-- `impuls` und `beleg` dürfen leer sein. `frist_min` (I-14) ist leer und wirkt nicht, den Wert setzt der Gründer.
CREATE TABLE IF NOT EXISTS adhoc (
  id TEXT PRIMARY KEY, erwartet TEXT NOT NULL CHECK (TRIM(erwartet) != ''), empfaenger TEXT NOT NULL CHECK (TRIM(empfaenger) != ''),
  blockiert TEXT NOT NULL CHECK (TRIM(blockiert) != ''), impuls TEXT NOT NULL DEFAULT '', beleg TEXT NOT NULL DEFAULT '', frist_min INTEGER);
CREATE INDEX IF NOT EXISTS adhoc_blockiert ON adhoc (blockiert);
-- S-591 (G-36): Typ von `erwartet` (befund, datei, zahl, urteil), Pflicht bei einem Adhoc mit Impuls.
CREATE TABLE IF NOT EXISTS adhoc_typen (adhoc TEXT PRIMARY KEY, erwartet_typ TEXT NOT NULL CHECK (erwartet_typ IN ('befund', 'datei', 'zahl', 'urteil')));

-- Wache über leere Features (0.13.0, Block 2, Lücke e): ein bereites Feature einer freigegebenen Planung mit Teams, ohne offenes und ohne abgenommenes Kind.
-- Der Takt legt die Zeile im ersten Durchgang an (`seit`, `durchgaenge` 0) und zählt je weiteren Durchgang. Ab 1 weckt er die T-PO der Teams, ab 3 den E-PO,
-- je einmal (`t_po_geweckt`, `e_po_geweckt`: Zeitpunkt des gezählten Laufs). Hat das Feature wieder ein offenes oder ein abgenommenes Kind, fällt die Zeile.
CREATE TABLE IF NOT EXISTS feature_wache (
  feature TEXT PRIMARY KEY, seit TEXT NOT NULL, durchgaenge INTEGER NOT NULL DEFAULT 0, t_po_geweckt TEXT NOT NULL DEFAULT '', e_po_geweckt TEXT NOT NULL DEFAULT '');

-- (0.13.0, Block 9) Go als Außenschritt und Go vorab je Planung (Richtung Gruender 14.11., Eintrag 059).
-- Vermerke des Prüfers (bis 0.13.0 Architekt, ab 0.14.0 Stab, Rollenschnitt Eintrag 064) je go-Schritt unter einem Go vorab (`aussen.go_pruefung_vermerken`, Prüfung zu 0.13.0): ergebnis ok (er beginnt den Schritt) oder
-- einwand (Befund, Gruender entscheidet), `planung` die Planung des Schritts, der Schritt nennt ihn in `go_pruefung`. Die Notiz nur hier, die Kette trägt sha256.
CREATE TABLE IF NOT EXISTS go_pruefungen (id TEXT PRIMARY KEY, planung TEXT NOT NULL, ergebnis TEXT NOT NULL, notiz TEXT NOT NULL, von TEXT NOT NULL, ts TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS go_pruefungen_planung ON go_pruefungen (planung);
-- Ablagen eines Pakets mit gültigem Go (`./firma aussen ablegen`). `ort` ist der Ordner unter dem Ablageort aus konfiguration.json (`ablage_go`), immer die
-- Kennung des Außenschritts, nie ein Pfad dieses Rechners. `dateien` JSON [{datei, bytes, sha256}] der nachgelesenen Kopien, `paket_sha256` wie in go.json.
CREATE TABLE IF NOT EXISTS go_ablagen (
  id TEXT PRIMARY KEY, aussenschritt TEXT NOT NULL, ort TEXT NOT NULL, dateien TEXT NOT NULL, bytes INTEGER NOT NULL, paket_sha256 TEXT NOT NULL,
  go_von TEXT NOT NULL, mensch TEXT NOT NULL, ts TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS go_ablagen_aussenschritt ON go_ablagen (aussenschritt);
-- 0.14.0, Baustein 2, Teil K2 (Schema 13): Daueraufträge von Gruender an den Architekten. `umfang` ist eine JSON-Liste von Handlungen (Positivliste,
-- `dauerauftrag.HANDLUNGEN`), `von` der Mensch, der am Terminal erteilt hat, `beginn` und `ende` (leer heißt offen) begrenzen die Geltung,
-- `widerrufen` ist der Zeitpunkt des Widerrufs (leer heißt nicht widerrufen). Eine Zeile wird nie gelöscht und ausser beim Widerruf nie geändert.
CREATE TABLE IF NOT EXISTS dauerauftraege (
  id TEXT PRIMARY KEY, umfang TEXT NOT NULL, von TEXT NOT NULL, beginn TEXT NOT NULL, ende TEXT NOT NULL DEFAULT '', notiz TEXT NOT NULL DEFAULT '',
  erteilt TEXT NOT NULL, widerrufen TEXT NOT NULL DEFAULT '', widerruf_von TEXT NOT NULL DEFAULT '', widerruf_grund TEXT NOT NULL DEFAULT '');
-- 0.15.0, Bausteine c und d (Schema 14): Ergebnis je Kriterium in genau einer Fassung. Nur anhängen, nie ändern. Es gilt die jüngste Zeile je
-- (eintrag, schluessel, version), eine neue Fassung macht ältere Ergebnisse ungültig (Anzeige offen). status: erfuellt, nicht_erfuellt, offen.
-- quelle: zaehlung (Plattform nach Messvorschrift), abnahme (T-PO), aussenschritt (AS-n), messung (Architekt oder Mensch über die CLI).
-- test, linter und schema werden nicht gespiegelt, ihr Stand kommt aus prueflaeufe. notiz nur hier, die Kette trägt sha256.
CREATE TABLE IF NOT EXISTS kriterium_ergebnisse (
  id TEXT PRIMARY KEY, eintrag TEXT NOT NULL, schluessel TEXT NOT NULL, version INTEGER NOT NULL, status TEXT NOT NULL,
  wert TEXT NOT NULL DEFAULT '', soll TEXT NOT NULL DEFAULT '', quelle TEXT NOT NULL, bezug TEXT NOT NULL DEFAULT '',
  produkt TEXT NOT NULL DEFAULT '', commit_hash TEXT NOT NULL DEFAULT '', beleg TEXT NOT NULL, notiz TEXT NOT NULL DEFAULT '',
  von TEXT NOT NULL, ts TEXT NOT NULL,
  runde INTEGER);  -- S-445: Runde des Eintrags beim Schreiben, NULL im Bestand
CREATE INDEX IF NOT EXISTS kriterium_ergebnisse_kriterium ON kriterium_ergebnisse (eintrag, schluessel, version);
-- 0.15.0, Baustein d (Schema 14): jede Rückgabe einer Story mit Art aus fester Liste (ergebnisse.RUECKGABE_ARTEN) und optional dem Schlüssel des Kriteriums.
-- Rückgaben vor Schema 14 stehen nur in der Kette und bleiben ohne Art. grund nur hier, die Kette trägt sha256.
CREATE TABLE IF NOT EXISTS rueckgaben (
  id TEXT PRIMARY KEY, eintrag TEXT NOT NULL, runde INTEGER NOT NULL, art TEXT NOT NULL, kriterium TEXT NOT NULL DEFAULT '',
  automatisch INTEGER NOT NULL DEFAULT 0, grund TEXT NOT NULL DEFAULT '', von TEXT NOT NULL, ts TEXT NOT NULL,
  ursache TEXT NOT NULL DEFAULT 'ohne');
CREATE INDEX IF NOT EXISTS rueckgaben_eintrag ON rueckgaben (eintrag);
-- 0.16.6, OPL-51 (Schema 16): Träger je Kriterium. Das Kriterium (eintrag, schluessel) eines Features oder einer Story trägt das Kriterium `traeger`
-- ('<Eintrag>:<Schlüssel>' ohne Version) darüber: ein Feature ein Ziel- oder Epic-Kriterium, eine Story ein Kriterium ihres Features. Eigene Tabelle, keine
-- Spalte an `kriterien`, sonst schriebe jeder Nachtrag eine neue Fassung und entwertete die Ergebnisse. Befund 9: `version` und `traeger_version` sind die
-- Fassungen beim Zuordnen. Ist eine davon nicht mehr die aktuelle, meldet die Abdeckung `traeger_veraltet` (Hinweis), ein neues `kriterium_traegt`
-- frischt sie auf. Ein Antrag „ersetzen“ an der Story löscht ihre Zeilen (`backlog._antrag_anwenden`).
CREATE TABLE IF NOT EXISTS kriterium_traeger (
  eintrag TEXT NOT NULL, schluessel TEXT NOT NULL, version INTEGER NOT NULL, traeger TEXT NOT NULL, traeger_version INTEGER NOT NULL,
  von TEXT NOT NULL, ts TEXT NOT NULL, PRIMARY KEY (eintrag, schluessel, traeger));
CREATE INDEX IF NOT EXISTS kriterium_traeger_traeger ON kriterium_traeger (traeger);
-- 0.16.6, OPL-51 (Befund 10): Ein Ziel- oder Epic-Kriterium, das Gruender in dieser Planung bewusst nicht trägt (`./firma planung zurueckstellen`). Es gilt in
-- dieser Planung als gedeckt. Der Grund steht hier und im Gegenstand des Planantrags (S-488), die Kette trägt sha256. Die Vorlage zeigt den Vermerk.
CREATE TABLE IF NOT EXISTS kriterium_zurueckgestellt (
  planung TEXT NOT NULL, kriterium TEXT NOT NULL, grund TEXT NOT NULL, mensch TEXT NOT NULL, ts TEXT NOT NULL, PRIMARY KEY (planung, kriterium));
-- S-483 (Z-38 A-k7): Prüfvermerke des Planprüfers, je Plan-Hash, Eingabepaket und Prüfer einer, und seine Identität. Erteilen und Widerrufen gehört dem Gründer. In
-- `planpruefer_identitaeten` schreibt nur `planpruefung._identitaet`.
CREATE TABLE IF NOT EXISTS planpruefungen (
  id TEXT PRIMARY KEY, planung TEXT NOT NULL, plan_hash TEXT NOT NULL, eingabe_sha256 TEXT NOT NULL, bericht TEXT NOT NULL, bericht_sha256 TEXT NOT NULL,
  urteil TEXT NOT NULL, wer TEXT NOT NULL, ts TEXT NOT NULL, UNIQUE (planung, plan_hash, eingabe_sha256, wer));
CREATE TABLE IF NOT EXISTS planpruefer_identitaeten (agent TEXT PRIMARY KEY, erteilt TEXT NOT NULL, widerrufen TEXT NOT NULL DEFAULT '');
-- S-484 (k7): B des Ziels an seiner erteilten Zielfreigabe. Den Wert setzt nur der Gründer im eigenen Terminal, einmal je Zielfreigabe, und schreiben darf
-- nur `planpruefung.b_setzen_mensch` (`./firma planpruefer b-setzen`, Nachbesserung S-483).
CREATE TABLE IF NOT EXISTS zielfreigabe_b (freigabe TEXT PRIMARY KEY, b_eur REAL NOT NULL, ts TEXT NOT NULL);
-- S-484 (k7-Zurueck): Vormerkungen der E-PO in Phase B. Wirksam wird eine Zurückstellung erst mit dem Planantrag und seiner Erteilung durch den Gründer.
CREATE TABLE IF NOT EXISTS zurueckstellung_vorgemerkt (
  planung TEXT NOT NULL, kriterium TEXT NOT NULL, grund TEXT NOT NULL, von TEXT NOT NULL, ts TEXT NOT NULL, PRIMARY KEY (planung, kriterium));
-- S-484 (k7-Zurueck): welche Zeilen in kriterium_zurueckgestellt erst die Planfreigabe geschrieben hat. Mit ihrer Rücknahme fallen genau diese.
CREATE TABLE IF NOT EXISTS zurueckstellung_planfreigabe (planung TEXT NOT NULL, kriterium TEXT NOT NULL, PRIMARY KEY (planung, kriterium));
-- S-485 (G-31): Prüfaufträge des Takts, je Planung, Plan-Hash und Eingabepaket einer, mit Antrag und Zahl der Berichte, die es bei ihm schon gab. `ueberfaellig` ist der Zeitpunkt, zu dem der Takt die Frist verstrichen fand.
CREATE TABLE IF NOT EXISTS planpruef_auftraege (
  planung TEXT NOT NULL, plan_hash TEXT NOT NULL, eingabe_sha256 TEXT NOT NULL, ts TEXT NOT NULL,
  ueberfaellig TEXT NOT NULL DEFAULT '', freigabe TEXT NOT NULL DEFAULT '', berichte INTEGER NOT NULL DEFAULT 0, PRIMARY KEY (planung, plan_hash, eingabe_sha256));
-- S-486 (G-24): Entscheidungen des Gründers über das Einschalten des Planprüfers. Es gilt die letzte, ohne eine ist er aus.
CREATE TABLE IF NOT EXISTS planpruefer_schalter (id TEXT PRIMARY KEY, stand TEXT NOT NULL, grund TEXT NOT NULL, mensch TEXT NOT NULL, ts TEXT NOT NULL);
-- S-487 (Z-38 A-k7, R-11b): Entscheidungen des Gründers über Option b der Planfreigabe (Architekt nach blinder Prüfung). Es gilt die letzte, ohne eine oder mit
-- einem anderen Stand als genau `an` ist sie aus. Nur `planpruefung._option_b_schalten` schreibt sie, nur der Gründer im eigenen Terminal.
CREATE TABLE IF NOT EXISTS planfreigabe_b_schalter (id TEXT PRIMARY KEY, stand TEXT NOT NULL, grund TEXT NOT NULL, mensch TEXT NOT NULL, ts TEXT NOT NULL);
-- S-691 (Z-38 A-k6, Z36-k6, R-35): Entscheidungen des Gründers über die Kriterienänderung nach k6 (Ersetzen und Schärfen nach der Planfreigabe, erteilt vom
-- Architekten mit Prüfbericht). Es gilt die letzte, ohne eine oder mit einem anderen Stand als genau `an` ist sie aus. Nur `planpruefung._k6_schalten` schreibt
-- sie, nur der Gründer im eigenen Terminal.
CREATE TABLE IF NOT EXISTS kriterien_k6_schalter (id TEXT PRIMARY KEY, stand TEXT NOT NULL, grund TEXT NOT NULL, mensch TEXT NOT NULL, ts TEXT NOT NULL);
-- S-691: die Träger, die ein offener Kriterienantrag nach der Planfreigabe an der neuen Fassung haben soll (JSON-Liste '<Eintrag>:<Schlüssel>'), genannt mit
-- `backlog.kriterium_traegt`. Ohne Zeile behält die neue Fassung die Träger der alten. Wirksam erst mit der Übernahme des Antrags.
CREATE TABLE IF NOT EXISTS kriterium_k6_traeger (antrag TEXT PRIMARY KEY, traeger TEXT NOT NULL, von TEXT NOT NULL, ts TEXT NOT NULL);
-- S-691: welcher Bericht des Planprüfers (`planpruefungen`) zu welchem Kriterienantrag gehört (`planpruefung.pruefung_kriterium_abgeben`).
CREATE TABLE IF NOT EXISTS planpruefung_antraege (pruefung TEXT PRIMARY KEY, antrag TEXT NOT NULL);
-- S-691: Fortschreibungen der Planfreigabe auf den Plan-Hash nach einer Erteilung nach k6. Nur anhängen. Die jüngste Zeile je Planung nennt den Plan-Hash, auf
-- den die Planfreigabe jetzt zeigt (`planpruefung.freigegebener_plan_hash`), ohne Zeile der im Planantrag festgehaltene.
CREATE TABLE IF NOT EXISTS planfreigabe_fortschreibungen (
  id TEXT PRIMARY KEY, planung TEXT NOT NULL, planfreigabe TEXT NOT NULL, antrag TEXT NOT NULL, freigabe TEXT NOT NULL, pruefung TEXT NOT NULL,
  plan_hash_alt TEXT NOT NULL, plan_hash_neu TEXT NOT NULL, ts TEXT NOT NULL);
-- 0.16.6, OPL-51 (E-4, Befund 18): Übergang beim Einspielen von Schema 16, je Planung Status, gesetzter Modus und die gelöschten Fertig-Marken der Einheiten
-- (JSON). Die Migration schreibt keinen Nachweis (`_grenze_sichern`), den schreibt der erste Takt danach einmal (`abdeckung_migriert_nachweisen`), `nachweis`
-- ist dann die Nummer seines Eintrags.
CREATE TABLE IF NOT EXISTS abdeckung_migration (
  planung TEXT PRIMARY KEY, status TEXT NOT NULL, abdeckung TEXT NOT NULL, marken TEXT NOT NULL, ts TEXT NOT NULL, nachweis INTEGER NOT NULL DEFAULT 0);
-- 0.16.6, Teil 2 (Richtung Gruender 16.11.): Wochenbudget je Einheit in USD. `woche` leer ist der stehende Betrag, `JJJJ-Www` (ISO-Woche, UTC) Gruenders Erhöhung
-- nur für diese Woche. Gemessen wird aus `laeufe.kosten_usd` der Einheit (`controlling.wochenbudget_stand`). Ohne Zeile gilt kein Wochenbudget.
CREATE TABLE IF NOT EXISTS wochenbudgets (
  einheit TEXT NOT NULL, woche TEXT NOT NULL, betrag_usd REAL NOT NULL, gesetzt_von TEXT NOT NULL, ts TEXT NOT NULL, PRIMARY KEY (einheit, woche));
-- 0.16.6, Teil 2: Die Meldung „Wochenbudget erreicht“ an Stab und Gruender, einmal je Einheit, Woche und Betrag (eine Erhöhung meldet beim nächsten Erreichen neu).
CREATE TABLE IF NOT EXISTS wochenbudget_meldungen (
  einheit TEXT NOT NULL, woche TEXT NOT NULL, plan_usd REAL NOT NULL, ist_usd REAL NOT NULL, ts TEXT NOT NULL, PRIMARY KEY (einheit, woche, plan_usd));
-- 0.16.6, Teil 3: Dauerauftrag der Art „Planfreigabe bis Betrag“. Eine Zeile je solchem Dauerauftrag, nie geändert. Ein Dauerauftrag ohne Zeile ist von
-- der bisherigen Art (Positivliste `dauerauftrag.HANDLUNGEN`).
CREATE TABLE IF NOT EXISTS dauerauftrag_planfreigabe (id TEXT PRIMARY KEY, einheit TEXT NOT NULL, hoechst_usd REAL NOT NULL);
-- 0.16.6, Teil 3: jede Planfreigabe des Architekten unter einem solchen Dauerauftrag, mit Betrag und Rechnung (JSON, wie in der Kette). `gemeldet` ist der Tag
-- (UTC) der Meldung an Stab und Gruender (`takt._planfreigaben_melden`), leer bis dahin.
CREATE TABLE IF NOT EXISTS planfreigaben_dauerauftrag (
  freigabe TEXT PRIMARY KEY, dauerauftrag TEXT NOT NULL, planung TEXT NOT NULL, einheit TEXT NOT NULL, betrag_usd REAL NOT NULL, hoechst_usd REAL NOT NULL,
  rechnung TEXT NOT NULL, ts TEXT NOT NULL, gemeldet TEXT NOT NULL DEFAULT '');
-- S-495 (Z-39 B-k1): ausdrückliche Kanten des Ablaufgraphen auf eine Story, Knoten als `<art>:<kennung>` (`ablaufgraph`). Alles andere liest der Graph aus den
-- vorhandenen Tabellen. Setzen und entfernen nur `ablaufgraph.kante_setzen` und `kante_entfernen`.
CREATE TABLE IF NOT EXISTS ablauf_kanten (von TEXT NOT NULL, nach TEXT NOT NULL, gesetzt_von TEXT NOT NULL, ts TEXT NOT NULL, PRIMARY KEY (von, nach));
CREATE INDEX IF NOT EXISTS ablauf_kanten_nach ON ablauf_kanten (nach);
-- S-496 (Z-39 B-k1): Pflichtfelder je Außenschritt. Ein Schritt aus der Zeit davor hat keine Zeile. `faellig` (UTC) ist der Zeitpunkt, `aussenschritte.faellig` dagegen
-- die Etappe einer Messung der Planung. `ergebnis_status` und `ergebnis_wert` schreibt der Abschluss.
CREATE TABLE IF NOT EXISTS aussenschritt_angaben (
  aussenschritt TEXT PRIMARY KEY, faellig TEXT NOT NULL, ablauf TEXT NOT NULL, rueckzug TEXT NOT NULL, ergebnis_typ TEXT NOT NULL,
  ergebnis_status TEXT NOT NULL DEFAULT '', ergebnis_wert TEXT NOT NULL DEFAULT '');
-- S-569 (Z-40 k2, G-54): Tickets P3 (`tickets`). Je Lücke einer Story höchstens ein offenes. `frist` in Minuten als Text, die Runde zählt aus `ticket_verlauf`.
CREATE TABLE IF NOT EXISTS tickets (
  id TEXT PRIMARY KEY, schluessel TEXT NOT NULL UNIQUE, planung TEXT NOT NULL, story TEXT NOT NULL, team TEXT NOT NULL, luecke TEXT NOT NULL, art TEXT NOT NULL,
  klasse TEXT NOT NULL CHECK (klasse IN ('standard', 'normal', 'groesser')), bearbeiter TEXT NOT NULL CHECK (bearbeiter != ''),
  frist TEXT NOT NULL CHECK (frist != ''), faellig TEXT NOT NULL CHECK (faellig != ''), kriterium TEXT NOT NULL, erwartet TEXT NOT NULL,
  nach TEXT NOT NULL, vor TEXT NOT NULL, code TEXT NOT NULL, status TEXT NOT NULL, anfragend TEXT NOT NULL, erstellt TEXT NOT NULL,
  geloest TEXT NOT NULL DEFAULT '', geschlossen TEXT NOT NULL DEFAULT '', genehmiger TEXT NOT NULL DEFAULT '', ausgang TEXT NOT NULL DEFAULT '');
CREATE UNIQUE INDEX IF NOT EXISTS tickets_offen ON tickets (planung, story, luecke) WHERE status != 'geschlossen';
CREATE TABLE IF NOT EXISTS ticket_verlauf (
  ticket TEXT NOT NULL, nach TEXT NOT NULL, durch TEXT NOT NULL, von TEXT NOT NULL, text TEXT NOT NULL DEFAULT '', ts TEXT NOT NULL);
-- S-575 (D-15): normativer Befund des E-AM, der letzte zählt. `runde` ist der Durchgang des Tickets (`tickets.lesen`).
CREATE TABLE IF NOT EXISTS ticket_normbefunde (
  ticket TEXT NOT NULL, runde TEXT NOT NULL, befund TEXT NOT NULL CHECK (befund IN ('in_ordnung', 'verletzt')), regel TEXT NOT NULL, von TEXT NOT NULL, ts TEXT NOT NULL);
-- S-569 (Rechte-Teil): Entscheidungen des Gründers über die Rechte an den Ticketverben (`tickets.RECHTE`). Es gilt die letzte Zeile je Recht, ohne eine ist es
-- aus. Nur `tickets._schalten` schreibt sie.
CREATE TABLE IF NOT EXISTS ticket_rechte (id TEXT PRIMARY KEY, recht TEXT NOT NULL, stand TEXT NOT NULL, grund TEXT NOT NULL, mensch TEXT NOT NULL, ts TEXT NOT NULL);
-- S-1494 (F-328): Tickets der Art Anfrage (`tickets.anfrage_anlegen`), getrennt von den Lücken-Tickets, damit Takt und Ticketverben sie nicht sehen. Verlauf in
-- `ticket_verlauf`, Kennung TK-n wie dort. Ohne Text von außen: `bezug` ist nur die Kennung im Kanal.
-- S-1652: `produkt` aus `tickets.ANFRAGE_PRODUKTE`. `produkt_fest` = 1, wenn die Plattform den Wert gesetzt hat und die Triage ihn nicht ändert.
CREATE TABLE IF NOT EXISTS anfrage_tickets (
  id TEXT PRIMARY KEY, kanal TEXT NOT NULL, bezug TEXT NOT NULL, status TEXT NOT NULL, erstellt TEXT NOT NULL,
  geschlossen TEXT NOT NULL DEFAULT '', archiviert TEXT NOT NULL DEFAULT '',
  produkt TEXT NOT NULL DEFAULT 'unklar', produkt_fest INTEGER NOT NULL DEFAULT 0, UNIQUE (kanal, bezug));
-- S-1498 (F-328): Klasse der Triage je Anfrageticket, genau eine Zeile. `zusammenfassung` steht nur bei `beratung` und ist Text der Triage, nicht der Anfrage.
CREATE TABLE IF NOT EXISTS anfrage_klassen (
  ticket TEXT PRIMARY KEY, klasse TEXT NOT NULL, zusammenfassung TEXT NOT NULL DEFAULT '', zugewiesen TEXT NOT NULL DEFAULT '', von TEXT NOT NULL, ts TEXT NOT NULL);
-- S-1501 (F-328): vertrauliche Anfragetickets mit Bestätigungsfrist. Solange `weitergegeben` leer ist, sehen Q3 und Architekt nichts. Entwürfe nur von Q3, nie
-- gesendet. Ihr Text steht nur unter laufzeit/anfrage_texte/ (Guard und Sandbox sperren ihn), hier nur die Prüfsumme.
CREATE TABLE IF NOT EXISTS anfrage_vertraulich (
  ticket TEXT PRIMARY KEY, frist TEXT NOT NULL, anlass TEXT NOT NULL, weitergegeben TEXT NOT NULL DEFAULT '', frist_gemeldet TEXT NOT NULL DEFAULT '', ts TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS anfrage_entwuerfe (
  ticket TEXT NOT NULL, nr INTEGER NOT NULL, sha256 TEXT NOT NULL, von TEXT NOT NULL, ts TEXT NOT NULL, PRIMARY KEY (ticket, nr));
-- S-1506 (F-329): Freigaben des Gründers je Entwurf (`antwort_tor.freigeben_mensch`, nur in seinem Terminal). Nur Prüfsummen, nie Text oder Adresse.
-- `gesendet` leer: noch nicht verbraucht.
CREATE TABLE IF NOT EXISTS anfrage_freigaben (
  ticket TEXT NOT NULL, nr INTEGER NOT NULL, pruefsumme TEXT NOT NULL, text_sha256 TEXT NOT NULL, empfaenger_sha256 TEXT NOT NULL, mensch TEXT NOT NULL,
  ts TEXT NOT NULL, gesendet TEXT NOT NULL DEFAULT '', PRIMARY KEY (ticket, nr));
-- S-1495 (Z-52, Vorlage v0.4 k1): Sperrzustand je Dienstleister. Allein diese Tabelle führt ihn, sie schlägt model/dienstleister.yaml. Keine Zeile heißt nicht
-- gesperrt. Die Verben zum Sperren und Entsperren kommen mit k10.
CREATE TABLE IF NOT EXISTS dienstleister_sperren (dienstleister TEXT PRIMARY KEY, grund TEXT NOT NULL, von TEXT NOT NULL, ts TEXT NOT NULL);
-- S-1495: Adressen und Konten, unter denen ein Dienstleister schreibt, nie im Repo. Nur `dienstleister.kontakte_setzen_mensch` (Gründer) schreibt sie.
CREATE TABLE IF NOT EXISTS dienstleister_kontakte (dienstleister TEXT NOT NULL, adresse TEXT NOT NULL, mensch TEXT NOT NULL, ts TEXT NOT NULL,
  PRIMARY KEY (dienstleister, adresse));
-- S-1500 (Z-52, Vorlage v0.4 k2): Teilaufträge einer Story an einen Dienstleister. Nur `dienstleister.teilauftrag_anlegen` schreibt sie. `paket` (Positivliste)
-- und `kriterien` sind JSON-Listen. Offene Zeilen binden ihr Teilbudget am Zielbudget des Topfs und zählen je Dienstleister.
CREATE TABLE IF NOT EXISTS dienstleister_teilauftraege (
  id TEXT PRIMARY KEY, story TEXT NOT NULL, dienstleister TEXT NOT NULL, einheit TEXT NOT NULL, ziel TEXT NOT NULL, planung TEXT NOT NULL, topf TEXT NOT NULL,
  teilbudget_eur REAL NOT NULL, frist TEXT NOT NULL, paket TEXT NOT NULL, kriterien TEXT NOT NULL, status TEXT NOT NULL, von TEXT NOT NULL, ts TEXT NOT NULL);
-- S-590 (ON-k8, Rechte-Teil): Entscheidungen des Gründers über das Schließen eines Adhoc über Werkzeug und Befehl. Es gilt die letzte Zeile, ohne eine ist es
-- aus. Nur `adhoc._schalten` schreibt sie.
CREATE TABLE IF NOT EXISTS adhoc_schalter (id TEXT PRIMARY KEY, stand TEXT NOT NULL, grund TEXT NOT NULL, mensch TEXT NOT NULL, ts TEXT NOT NULL);
-- S-1664: eigener Schalter für das Ersetzen (es gilt die letzte Zeile, ohne eine ist es aus. Nur `adhoc._schalten` schreibt), je ersetzte Adhoc ihr Ersatz mit
-- Grund, und je Adhoc der erste Weckversuch des Takts, bei dem der Eigner hätte geweckt werden können (`adhoc.Gelegenheiten`).
CREATE TABLE IF NOT EXISTS adhoc_ersetzen_schalter (id TEXT PRIMARY KEY, stand TEXT NOT NULL, grund TEXT NOT NULL, mensch TEXT NOT NULL, ts TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS adhoc_ersetzungen (alt TEXT PRIMARY KEY, neu TEXT NOT NULL, grund TEXT NOT NULL, feststellung TEXT NOT NULL, akteur TEXT NOT NULL, ts TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS adhoc_gelegenheiten (adhoc TEXT PRIMARY KEY, empfaenger TEXT NOT NULL, ts TEXT NOT NULL);
-- S-506 (H-6): Abgleich von aendert, braucht und erzeugt gegen den Story-Zweig beim fertigen Bericht, je Runde eine Zeile. befunde: JSON (`eingriff`).
CREATE TABLE IF NOT EXISTS eingriff_abgleich (
  story TEXT NOT NULL, runde INTEGER NOT NULL, bericht TEXT NOT NULL, befunde TEXT NOT NULL, ts TEXT NOT NULL, PRIMARY KEY (story, runde));
-- S-573 (D-1): Pausen der Fristuhr (`fristuhr`). Leerer Gegenstand gilt für alle, leeres bis heißt offen. Je Art und Gegenstand höchstens eine offen.
CREATE TABLE IF NOT EXISTS pausen (art TEXT NOT NULL, gegenstand TEXT NOT NULL, von TEXT NOT NULL, bis TEXT NOT NULL DEFAULT '');
CREATE UNIQUE INDEX IF NOT EXISTS pausen_offen ON pausen (art, gegenstand) WHERE bis = '';
-- S-574 (D-2), S-598 (H-42, H-45): Eskalationen (`eskalation`), je Gegenstand höchstens eine offene (ende leer). `eskalation_empfaenger`: wer sie hat, je Empfänger
-- einmal. Ist `nachricht` gesetzt, läuft sie über die Stufen der Staffel: `runde` zählt die Nachrichten an eine Stufe, `frist` ist die Frist der laufenden Runde
-- (`planung:<Minuten>`, `mensch:<Minuten>`, `umsetzung:<negative Prüfungen>` oder leer), `frist_bis` ihr Zeitpunkt, wenn sie in Minuten läuft, `antwort_code` der Code
-- der Antwort, `ausgang` der Abschluss. Ohne `nachricht` (Tickets, P2) endet sie mit ihrem Anlass.
-- `p2_fristen`: je Säumigem und Runde eine Frist der Barriere, `beginn` ist der Auftrag der Runde (`p2_runden.frist_beginn`).
CREATE TABLE IF NOT EXISTS eskalationen (
  id TEXT PRIMARY KEY, gegenstand TEXT NOT NULL, grund TEXT NOT NULL, stufe INTEGER NOT NULL DEFAULT 1, runde INTEGER NOT NULL DEFAULT 0, seit TEXT NOT NULL,
  frist TEXT NOT NULL DEFAULT '', empfaenger TEXT NOT NULL DEFAULT '', nachricht TEXT NOT NULL DEFAULT '',
  frist_bis TEXT NOT NULL DEFAULT '', ausgang TEXT NOT NULL DEFAULT '', antwort_code TEXT NOT NULL DEFAULT '', ende TEXT NOT NULL DEFAULT '');
CREATE UNIQUE INDEX IF NOT EXISTS eskalationen_offen ON eskalationen (gegenstand) WHERE ende = '';
CREATE TABLE IF NOT EXISTS eskalation_empfaenger (
  eskalation TEXT NOT NULL, an TEXT NOT NULL, stufe INTEGER NOT NULL, grund TEXT NOT NULL, ts TEXT NOT NULL, PRIMARY KEY (eskalation, an));
-- Jede Nachricht der Staffel zu ihr, auch die früherer Runden: Der Abschluss erledigt alle, die noch offen sind.
CREATE TABLE IF NOT EXISTS eskalation_nachrichten (nachricht TEXT PRIMARY KEY, eskalation TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS eskalation_nachrichten_je ON eskalation_nachrichten (eskalation);
-- S-577 (P3.8): die letzte Probe eines Prüfbefehls je Produkt (`plattformprobe`). `stand` ist Definition und Sperrdatei, `fehlt` Paket, Befehl oder Grund.
CREATE TABLE IF NOT EXISTS plattformproben (
  pruefung TEXT NOT NULL, produkt TEXT NOT NULL, stand TEXT NOT NULL, commit_sha TEXT NOT NULL, urteil TEXT NOT NULL, fehlt TEXT NOT NULL, ts TEXT NOT NULL,
  PRIMARY KEY (pruefung, produkt));
CREATE TABLE IF NOT EXISTS p2_fristen (
  planung TEXT NOT NULL, ebene TEXT NOT NULL, bezug TEXT NOT NULL, beginn TEXT NOT NULL, erinnert TEXT NOT NULL DEFAULT '', eskaliert TEXT NOT NULL DEFAULT '',
  PRIMARY KEY (planung, ebene, bezug, beginn));
-- S-593: seit wann `bus` je Sache zählt. Anders als `migrationen` wird die Zeile nie gelöscht oder überschrieben.
CREATE TABLE IF NOT EXISTS bus_zaehlbeginn (schritt TEXT PRIMARY KEY, ts TEXT NOT NULL);
-- S-464 (Z-38 A-k10): Vorbereitungsschritte zu einer Planung. Ein anderer Außenschritt hat keine Zeile.
CREATE TABLE IF NOT EXISTS aussenschritt_vorbereitung (aussenschritt TEXT PRIMARY KEY, planung TEXT NOT NULL, kosten_eur TEXT NOT NULL);
-- S-657 (E7-d): Kennzeichen `einschub` an einem Feature „Einschübe Etappe n“, je Planung, Einheit und Etappe. Nur die Plattform legt es an
-- (`backlog._einschub_feature`), wenn der T-PO in der laufenden Etappe eine Story ohne Feature anlegt. Es trägt keine Kriterien (`einschub_ohne_kriterien`).
-- Eigene Tabelle, keine Spalte an `eintraege`: Bestehende Features und Stories bleiben, wie sie sind, und haben keine Zeile.
CREATE TABLE IF NOT EXISTS einschub_features (feature TEXT PRIMARY KEY, planung TEXT NOT NULL, einheit TEXT NOT NULL, etappe INTEGER NOT NULL, ts TEXT NOT NULL);
-- S-455 (Z-38 A-k8): Entscheidungen des Gründers über die Schalter der Zielmittelregel, `regel` G-35 oder k8-BD. Es gilt die jüngste Zeile je Regel, ohne
-- Zeile oder mit einem anderen Stand als an ist der Schalter aus. Ausgeliefert leer. Schreiben nur `controlling.zielmittel_einschalten_mensch` und `_ausschalten_mensch`.
CREATE TABLE IF NOT EXISTS zielmittel_schalter (id TEXT PRIMARY KEY, regel TEXT NOT NULL, stand TEXT NOT NULL, grund TEXT NOT NULL, mensch TEXT NOT NULL, ts TEXT NOT NULL);
-- S-455 (G-35): Block des Architekten gegen die nächste Erhöhung nach G-35 je Ziel, Planung und Topf, mit Regel-ID. `verbraucht` ist der Zeitpunkt, zu dem
-- er eine Erhöhung verhindert hat, leer bis dahin. Gründe nur hier, die Kette trägt sha256.
CREATE TABLE IF NOT EXISTS zielmittel_bloecke (
  id TEXT PRIMARY KEY, ziel TEXT NOT NULL, planung TEXT NOT NULL, topf TEXT NOT NULL, regel TEXT NOT NULL, grund TEXT NOT NULL, von TEXT NOT NULL, ts TEXT NOT NULL,
  verbraucht TEXT NOT NULL DEFAULT '');
-- S-669 (E7-g): Entscheidungen des Gründers über die Außenschritte jeder Art außer go unter der Vollmacht (Zeile E16-14). Es gilt die letzte Zeile, ohne
-- eine oder mit einem anderen Stand als an ist der Schalter aus. Ausgeliefert leer. Schreiben nur `vollmacht._aussen_schalten`, `grund` ist der Wortlaut.
CREATE TABLE IF NOT EXISTS vollmacht_aussen_schalter (id TEXT PRIMARY KEY, stand TEXT NOT NULL, grund TEXT NOT NULL, mensch TEXT NOT NULL, ts TEXT NOT NULL);
-- S-667 (E7-f3): Entscheidungen des Gründers über die zweite Stimme (Beleg `--beleg PV-n`) bei weitreichenden Handlungen unter der Vollmacht. Es gilt die
-- letzte Zeile, ohne eine oder mit einem anderen Stand als an ist der Schalter aus. Ausgeliefert leer. Schreiben nur `vollmacht._beleg_schalten`, `grund` ist
-- der Wortlaut.
CREATE TABLE IF NOT EXISTS vollmacht_beleg_schalter (id TEXT PRIMARY KEY, stand TEXT NOT NULL, grund TEXT NOT NULL, mensch TEXT NOT NULL, ts TEXT NOT NULL);
-- S-667 (E7-f3): Verwendung eines Belegs der zweiten Stimme. Je Prüfvermerk höchstens eine Zeile (Schlüssel `beleg`), angelegt in der Transaktion des Nachweises
-- der Handlung (`vollmacht._beleg_verbrauchen`), nie geändert. Eine zweite Verwendung scheitert an der Eindeutigkeit.
CREATE TABLE IF NOT EXISTS vollmacht_belege (beleg TEXT PRIMARY KEY, handlung TEXT NOT NULL, gegenstand TEXT NOT NULL, vorgang TEXT NOT NULL, ts TEXT NOT NULL);
-- S-456 (Z-38 A-k8): Schalter, mit dem der Gründer dem Architekten erlaubt, Ziele anzuhalten und fortzusetzen (zielhalt). Es gilt die jüngste Zeile, ohne
-- Zeile oder mit einem anderen Stand als an ist er aus. Ausgeliefert leer. Schreiben nur controlling.ziel_anhalten_einschalten_mensch und _ausschalten_mensch.
-- Den Anhaltezustand je Ziel hält die Fristuhr als offene Pause der Art `angehalten` (fristuhr.HALT), so ruhen auch die Fristen des Ziels und nichts wird gezogen.
CREATE TABLE IF NOT EXISTS ziel_anhalten_schalter (id TEXT PRIMARY KEY, stand TEXT NOT NULL, grund TEXT NOT NULL, mensch TEXT NOT NULL, ts TEXT NOT NULL);
-- S-457 (Z-38 A-k8, k8-DAn): Datensatz des Dauerauftrags Nachtbudget DA-n zu einer Zeile in `dauerauftraege` mit derselben Kennung. `gegenstand` (JSON
-- {art: wochenbudget, einheit}), `fenster` (JSON {start_utc, ende_utc, tage}) und `basiswert` (USD, der letzte stehende Wert des Gründers, eingetragen von der
-- Plattform). Ausgeliefert leer. Kein Erteilungsweg schreibt hier, die Prüfung `controlling.da_n_pruefen` ist ausgeschaltet.
CREATE TABLE IF NOT EXISTS dauerauftrag_nachtbudget (id TEXT PRIMARY KEY, gegenstand TEXT NOT NULL, fenster TEXT NOT NULL, basiswert REAL NOT NULL);
-- S-564 (Rechte-Teil): Entscheidungen des Gründers über die Werkzeuge von P2 (`p2_werkzeuge.ARTEN`: beitraege, impuls). Es gilt die letzte Zeile je Art, ohne
-- eine oder mit einem anderen Stand als an ist sie aus. Ausgeliefert leer. Nur `p2_werkzeuge._schalten` schreibt sie.
CREATE TABLE IF NOT EXISTS p2_werkzeug_schalter (id TEXT PRIMARY KEY, art TEXT NOT NULL, stand TEXT NOT NULL, grund TEXT NOT NULL, mensch TEXT NOT NULL, ts TEXT NOT NULL);
-- S-564 (E2 des Gründers 03.12.): Vorschläge des E-PO für den Impuls an ein Team (Ebene team). Er gilt erst, wenn der E-AM der Einheit ihn zum selben Text
-- bestätigt. Dann tragen `bestaetigt_von`, `bestaetigt` und `impuls` (PI-n in p2_runden_impulse) die Bestätigung, leer bis dahin. `runde` ist die Runde, die
-- er beginnen ließe. Nur `p2_werkzeuge._impuls_team` schreibt sie, hinter dem Schalter `impuls`. Der Text steht nur hier, die Kette trägt sha256.
CREATE TABLE IF NOT EXISTS p2_impuls_vorschlaege (
  id TEXT PRIMARY KEY, planung TEXT NOT NULL, bezug TEXT NOT NULL, stufe TEXT NOT NULL, runde INTEGER NOT NULL, text TEXT NOT NULL, von TEXT NOT NULL,
  ts TEXT NOT NULL, bestaetigt_von TEXT NOT NULL DEFAULT '', bestaetigt TEXT NOT NULL DEFAULT '', impuls TEXT NOT NULL DEFAULT '');
-- S-582 (ON-k7, Rechte-Teil): Entscheidungen des Gründers über das Recht des Tandems auf den Konsequenzimpuls (`konsequenzautomat.impuls_recht`). Es gilt die
-- jüngste Zeile, ohne Zeile oder mit einem anderen Stand als an ist es aus. Ausgeliefert leer. Nur `konsequenzautomat._impulsrecht_schalten` schreibt sie.
CREATE TABLE IF NOT EXISTS konsequenzimpuls_schalter (id TEXT PRIMARY KEY, stand TEXT NOT NULL, grund TEXT NOT NULL, mensch TEXT NOT NULL, ts TEXT NOT NULL);
-- S-467 (Z-38 A-k13, SV-21, G-34): das Pflichtfeld Hindernis einer blockierten Story, je Blockade eine Zeile, nur `backlog.blockieren` legt sie an.
-- art werkzeug (kennung AS-n) oder permission_denials (kennung <Lauf>:<Fähigkeit>). `entsperrt` leer heißt offen, sonst schreibt es nur `backlog.story_entsperren`
-- mit Grundlage (DA-n) und Beleg. Der Grund steht nur hier, die Kette trägt sha256.
CREATE TABLE IF NOT EXISTS hindernisse (
  id TEXT PRIMARY KEY, story TEXT NOT NULL, art TEXT NOT NULL CHECK (art IN ('werkzeug', 'permission_denials')),
  kennung TEXT NOT NULL CHECK (TRIM(kennung) != ''), lauf TEXT NOT NULL DEFAULT '', faehigkeit TEXT NOT NULL DEFAULT '', von TEXT NOT NULL, ts TEXT NOT NULL,
  entsperrt TEXT NOT NULL DEFAULT '', entsperrt_von TEXT NOT NULL DEFAULT '', grundlage TEXT NOT NULL DEFAULT '', grund TEXT NOT NULL DEFAULT '',
  beleg TEXT NOT NULL DEFAULT '');
CREATE INDEX IF NOT EXISTS hindernisse_story ON hindernisse (story, entsperrt);
-- S-467 (Rechte-Teil, Entscheidung des Gründers 03.12.): Entscheidungen des Gründers über das Verb story entsperren. Es gilt die jüngste Zeile, ohne Zeile oder mit
-- einem anderen Stand als an ist es aus. Ausgeliefert leer. Schreiben nur `backlog._entsperren_schalten` (Weg des Gründers im eigenen Terminal).
CREATE TABLE IF NOT EXISTS entsperren_schalter (id TEXT PRIMARY KEY, stand TEXT NOT NULL, grund TEXT NOT NULL, mensch TEXT NOT NULL, ts TEXT NOT NULL);
-- S-467 (Nachbesserung, Befund 1): eine infra-Rückgabe aus einem Lauf, der noch nicht gebucht ist. `permission_denials` kennt die Plattform erst nach dem Lauf,
-- `backlog.zurueckgeben` merkt die Rückgabe deshalb vor (Zustand der Story in `zustand`, Form `backlog.zustand`), und nach der Buchung entscheidet
-- `backlog.infra_nachtragen` (Launcher): blockiert, infra_unbelegt oder verfallen (`ausgang`, `erledigt` der Zeitpunkt). Je Lauf und Story höchstens eine.
CREATE TABLE IF NOT EXISTS infra_vormerkungen (
  id TEXT PRIMARY KEY, lauf TEXT NOT NULL, story TEXT NOT NULL, von TEXT NOT NULL, zustand TEXT NOT NULL, grund TEXT NOT NULL, kriterium TEXT NOT NULL DEFAULT '',
  ursache TEXT NOT NULL, ts TEXT NOT NULL, ausgang TEXT NOT NULL DEFAULT '', erledigt TEXT NOT NULL DEFAULT '', UNIQUE (lauf, story));
-- S-485 (Rechte-Teil): Entscheidungen des Gründers über die Werkzeuge des Planprüfers (`planpruefung.werkzeug_an`: planpruefung_lesen, pruefung_abgeben und der
-- Weckweg). Es gilt die jüngste Zeile, ohne Zeile oder mit einem anderen Stand als an ist es aus. Ausgeliefert leer. Nur `planpruefung._werkzeug_schalten` schreibt sie.
CREATE TABLE IF NOT EXISTS planpruefer_werkzeug_schalter (id TEXT PRIMARY KEY, stand TEXT NOT NULL, grund TEXT NOT NULL, mensch TEXT NOT NULL, ts TEXT NOT NULL);
-- S-1673: Welche Seiten aus `planpruefung_lesen` ein Lauf gelesen hat (`planpruefung.gelesen_merken`). Ohne jede Seite kein Bericht über MCP.
CREATE TABLE IF NOT EXISTS planpruefung_gelesen (
  agent TEXT NOT NULL, lauf TEXT NOT NULL, planung TEXT NOT NULL, inhalt_sha256 TEXT NOT NULL, seite INTEGER NOT NULL, ts TEXT NOT NULL,
  PRIMARY KEY (agent, lauf, planung, inhalt_sha256, seite));
-- S-1676 (V1): der Probelauf des Planprüfers, die Einschaltbedingung. Probe und Pakete schreibt die Prüfzelle (`planpruefung.probelauf_material_buchen`),
-- Rohberichte der geprüfte Planprüfer (`planpruefung._probe_bericht`), die Buchung der Architekt (`planpruefung.probelauf_buchen_db`). Widerrufen kann nur der
-- Gründer. Ausgeliefert leer: ohne Buchung ist der Planprüfer aus.
CREATE TABLE IF NOT EXISTS planproben (
  id TEXT PRIMARY KEY, paket_fehler TEXT NOT NULL, paket_sauber TEXT NOT NULL, loesung_sha256 TEXT NOT NULL, waehler TEXT NOT NULL, ts TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS planprobe_pakete (id TEXT PRIMARY KEY, probe TEXT NOT NULL, planinhalt TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS planprobe_berichte (
  id TEXT PRIMARY KEY, paket TEXT NOT NULL, agent TEXT NOT NULL, lauf TEXT NOT NULL, bericht TEXT NOT NULL, fingerabdruck TEXT NOT NULL, ts TEXT NOT NULL,
  UNIQUE (paket, lauf));
CREATE TABLE IF NOT EXISTS planprobe_buchungen (
  probe TEXT PRIMARY KEY, einreicher TEXT NOT NULL, agent TEXT NOT NULL, ergebnis TEXT NOT NULL, fingerabdruck TEXT NOT NULL, auswertung TEXT NOT NULL,
  schalter_vorher INTEGER NOT NULL, ts TEXT NOT NULL, widerrufen TEXT NOT NULL DEFAULT '', widerruf_grund TEXT NOT NULL DEFAULT '');
-- S-693 (Z-38 A-k6, k6-Epic): Entscheidungen des Gründers über die Schalter der Kriterienänderung 4 (`prozesse.K6_SCHALTER`). Es gilt die jüngste Zeile je
-- Schalter, ohne eine oder mit einem anderen Stand als genau `an` ist er aus. Ausgeliefert leer. Nur `prozesse._k6_schalten` schreibt sie, nur der Gründer
-- im eigenen Terminal.
CREATE TABLE IF NOT EXISTS k6_rechte_schalter (id TEXT PRIMARY KEY, schalter TEXT NOT NULL, stand TEXT NOT NULL, grund TEXT NOT NULL, mensch TEXT NOT NULL, ts TEXT NOT NULL);
-- S-711 (Z-38 A-k3, SV-17): Entscheidungen des Gründers über die drei Schalter des Go vorab (`planung.GO_VORAB_SCHALTER`). Es gilt die jüngste Zeile je
-- Schlüssel, ohne eine oder mit einem anderen Stand als genau `an` ist er aus. Ausgeliefert leer. Nur `planung.go_vorab_schalten_mensch` schreibt sie, nur der
-- Gründer im eigenen Terminal.
CREATE TABLE IF NOT EXISTS go_vorab_schalter (id TEXT PRIMARY KEY, schluessel TEXT NOT NULL, stand TEXT NOT NULL, grund TEXT NOT NULL, mensch TEXT NOT NULL, ts TEXT NOT NULL);
-- S-711 (Option b): Bindung des Go vorab je Planung, Ziel und Einheit an den sha256 des geprüften Planinhalts (`plan_hash`) und an den go-Hash. Nur bei
-- eingeschaltetem Schalter go_vorab_bindung entstehen Zeilen. `stand` gilt, erloschen (Planinhalt ohne Fortschreibung geändert) oder widerrufen.
-- `fortgeschrieben_von` nennt die letzte Fortschreibung der Planfreigabe (PFS-n), mit der die Plattform den Plan-Hash übernommen hat.
CREATE TABLE IF NOT EXISTS go_vorab_bindungen (
  id TEXT PRIMARY KEY, planung TEXT NOT NULL, ziel TEXT NOT NULL, einheit TEXT NOT NULL, plan_hash TEXT NOT NULL, go_hash TEXT NOT NULL,
  stand TEXT NOT NULL CHECK (stand IN ('gilt', 'erloschen', 'widerrufen')), gesetzt_von TEXT NOT NULL, akteur TEXT NOT NULL, ts TEXT NOT NULL,
  erloschen_ts TEXT NOT NULL DEFAULT '', erloschen_grund TEXT NOT NULL DEFAULT '', widerruf_von TEXT NOT NULL DEFAULT '', widerruf_ts TEXT NOT NULL DEFAULT '',
  widerruf_grund TEXT NOT NULL DEFAULT '', fortgeschrieben_von TEXT NOT NULL DEFAULT '');
CREATE INDEX IF NOT EXISTS go_vorab_bindungen_planung ON go_vorab_bindungen (planung, stand);
-- S-725 (Z-38 A-k5, SV-14, k5-Stab): Entscheidungen des Gründers über die Schalter der drei Verben des Stabs (`stab_verben.VERBEN`). Es gilt die jüngste
-- Zeile je Verb, ohne eine oder mit einem anderen Stand als genau `an` ist es aus. Ausgeliefert leer. Nur `stab_verben._schalten` schreibt sie, nur der
-- Gründer im eigenen Terminal.
CREATE TABLE IF NOT EXISTS stab_verb_schalter (id TEXT PRIMARY KEY, verb TEXT NOT NULL, stand TEXT NOT NULL, grund TEXT NOT NULL, mensch TEXT NOT NULL, ts TEXT NOT NULL);
-- S-722 (Z-38 A-k5, k5-Messakteur): Entscheidungen des Gründers über die vier Schalter des Messakteurs (`messakteur.BEFUGNISSE`). Es gilt die jüngste Zeile
-- je Befugnis, ohne eine oder mit einem anderen Stand als genau `an` ist sie aus. Ausgeliefert leer. Nur `messakteur._schalten` schreibt sie, nur der
-- Gründer im eigenen Terminal.
CREATE TABLE IF NOT EXISTS messakteur_schalter (id TEXT PRIMARY KEY, befugnis TEXT NOT NULL, stand TEXT NOT NULL, grund TEXT NOT NULL, mensch TEXT NOT NULL, ts TEXT NOT NULL);
-- S-722 (d): der alte und der neue Zweck eines Außenschritts, den der Architekt bei einem Impuls überarbeitet hat. Texte nur hier, die Kette trägt sha256.
CREATE TABLE IF NOT EXISTS aussen_zweck_aenderungen (
  id TEXT PRIMARY KEY, aussenschritt TEXT NOT NULL, impuls TEXT NOT NULL, vorher TEXT NOT NULL, nachher TEXT NOT NULL, von TEXT NOT NULL, ts TEXT NOT NULL);
-- S-723 (Z-38 A-k5, k5-Werkzeug): Entscheidungen des Gründers über die drei Schalter der Werkzeugschritte des Architekten (`werkzeugschritt.BEFUGNISSE`). Es
-- gilt die jüngste Zeile je Befugnis, ohne eine oder mit einem anderen Stand als genau `an` ist sie aus. Ausgeliefert leer. Nur `werkzeugschritt._schalten`
-- schreibt sie, nur der Gründer im eigenen Terminal.
CREATE TABLE IF NOT EXISTS werkzeugschritt_schalter (id TEXT PRIMARY KEY, befugnis TEXT NOT NULL, stand TEXT NOT NULL, grund TEXT NOT NULL, mensch TEXT NOT NULL, ts TEXT NOT NULL);
-- S-479 (Z-38 A-k5, SV-24, k5-Mandatsblock): Entscheidungen des Gründers über den Mandatsblock des Architekten (`mandatsblock`). Es gilt die jüngste Zeile,
-- ohne eine oder mit einem anderen Stand als genau `an` ist er aus und wird nicht gelesen. Ausgeliefert leer. Nur `mandatsblock._schalten` schreibt sie,
-- nur der Gründer im eigenen Terminal.
CREATE TABLE IF NOT EXISTS mandatsblock_schalter (id TEXT PRIMARY KEY, stand TEXT NOT NULL, grund TEXT NOT NULL, mensch TEXT NOT NULL, ts TEXT NOT NULL);
-- S-459 (Rechte-Teil, Nachbesserung Befund 3): Entscheidungen des Gründers über die Schalter von S-459 (`backlog.K9_SCHALTER`: story_besetzen, fortsetzen_k9,
-- seit RS-02b auch geruest_pflicht).
-- Es gilt die jüngste Zeile je Schalter, ohne Zeile oder mit einem anderen Stand als an ist er aus. Ausgeliefert leer. Schreiben nur `backlog._k9_schalten`
-- (Weg des Gründers im eigenen Terminal).
CREATE TABLE IF NOT EXISTS k9_schalter (id TEXT PRIMARY KEY, schalter TEXT NOT NULL, stand TEXT NOT NULL, grund TEXT NOT NULL, mensch TEXT NOT NULL, ts TEXT NOT NULL);
-- E1-c2 (k11-33 Nr. 3, Entscheidung des Gründers 04.12.): Entscheidungen des Gründers über die Rücknahme einer eigenen Planfreigabe durch den Architekten
-- (`freigabe.ruecknahme_an`). Es gilt die jüngste Zeile, ohne Zeile oder mit einem anderen Stand als genau `an` ist sie aus. Ausgeliefert leer. Schreiben nur
-- `freigabe._ruecknahme_schalten`, nur der Gründer im eigenen Terminal. `grund` ist der Wortlaut, die Kette trägt sha256.
CREATE TABLE IF NOT EXISTS planfreigabe_ruecknahme_schalter (id TEXT PRIMARY KEY, stand TEXT NOT NULL, grund TEXT NOT NULL, mensch TEXT NOT NULL, ts TEXT NOT NULL);
"""


# Spalten, die nach Version 1 dazukamen. `CREATE TABLE IF NOT EXISTS` ergänzt in einer bestehenden Datenbank keine Spalte.
NEUE_SPALTEN = (
    ("freigaben", "weg", "TEXT NOT NULL DEFAULT ''"),  # VZ-2: Weg der Entscheidung (WEGE), leer bis entschieden und im Bestand
    ("eintraege", "sprint", "TEXT"),
    ("eintraege", "nachgeplant", "INTEGER NOT NULL DEFAULT 0"),
    ("termine", "planung", "TEXT NOT NULL DEFAULT ''"),
    ("termine", "ende", "TEXT NOT NULL DEFAULT ''"),
    ("termine", "werte", "TEXT NOT NULL DEFAULT ''"),  # Schätzrunde: vereinbarte Stunden je Sprint (JSON), Version 4
    ("kriterien", "pruefung", "TEXT NOT NULL DEFAULT ''"),  # Eintrag 039, Version 3
    ("eintraege", "auto_rueckgaben", "INTEGER NOT NULL DEFAULT 0"),
    ("eintraege", "rote_folge", "INTEGER NOT NULL DEFAULT 0"),
    ("planungen", "impuls_termin", "INTEGER NOT NULL DEFAULT 0"),  # Schätzrunden zählen ab dem letzten Impuls neu (rowid in termine), Version 4
    ("fachreviews", "auftrag", "TEXT NOT NULL DEFAULT ''"),  # Eintrag 042, Version 6: Fassung des Prüfauftrags (`schluessel:version`), auf die das Review antwortet
    ("eintraege", "warte_rueckgaben", "INTEGER NOT NULL DEFAULT 0"),  # 0.13.0, Block 1, Version 12: Rückgaben, während ein Außenschritt oder eine Vorgängerin offen ist
    ("eintraege", "deckel_seit", "TEXT NOT NULL DEFAULT ''"),  # 0.13.0, Block 1, Version 12: Beginn des Deckels der laufenden gezählten Runde (leer: seit Anlage)
    ("eintraege", "planung", "TEXT NOT NULL DEFAULT ''"),  # 0.13.0, Block 7, Version 12: Stempel der Planung an Einträgen am Ende, gesetzt beim Nachplanen
    ("aussenschritte", "kriterium", "TEXT NOT NULL DEFAULT ''"),  # 0.13.0, Block 7, Version 12: Kriterium einer Messung, die die Plattform anlegt
    ("aussenschritte", "faellig", "TEXT NOT NULL DEFAULT ''"),  # 0.13.0, Block 7, Version 12: Planung und Etappe, zu deren Beginn sie angelegt wurde
    ("aussenschritte", "bedient_von", "TEXT NOT NULL DEFAULT ''"),  # 0.13.0, Block 4, Version 12: wer zuletzt bedient hat; im Bestand der Mensch
    ("kriterien", "misst", "TEXT NOT NULL DEFAULT ''"),  # 0.13.0, Block 3, Version 12: wer misst (backlog.MESSORTE); leer im Bestand, bleibt gültig
    ("kriterien", "ort", "TEXT NOT NULL DEFAULT ''"),  # 0.13.0, Block 3, Version 12: wo die Messung steht, fest je misst
    ("eintraege", "etappe_sprint", "TEXT NOT NULL DEFAULT ''"),  # 0.13.0, Block 2, Version 12: Etappe des Sprints einer eingeplanten Story (leer: die Etappe des Features)
    ("eintraege", "korrektur_von", "TEXT NOT NULL DEFAULT ''"),  # 0.13.0, Block 2, Version 12: Außenschritt AS-n, zu dem ein Korrektur-Feature angelegt ist
    # (0.13.0, Block 9) Version 12: Go an Außenschritten und Go vorab je Planung, im Bestand leer (kein Go, kein Go vorab)
    *(("aussenschritte", spalte, "TEXT NOT NULL DEFAULT ''") for spalte in ("go_sha256", "go_von", "go_zeit", "go_planung", "go_widerrufen", "go_widerruf_von",
                                                                         "go_widerruf_grund", "go_pruefung")),
    *(("planungen", spalte, "TEXT NOT NULL DEFAULT ''") for spalte in ("go_vorab", "go_vorab_von", "go_vorab_ts", "go_vorab_grund", "go_vorab_pruefung",
                                                                    "go_vorab_widerruf_von", "go_vorab_widerruf_ts", "go_vorab_widerruf_grund")),
    ("laeufe", "art", "TEXT NOT NULL DEFAULT ''"),  # 0.15.0, Baustein a, Version 14: Art der Arbeit (platforms.arbeit); leer im Bestand
    ("laeufe", "modell_grund", "TEXT NOT NULL DEFAULT ''"),  # 0.15.0, Version 14 (Release-Nachweis): Grund der Modellwahl; das Tor liest ihn nach dem Lauf
    ("planungen", "einheiten", "TEXT NOT NULL DEFAULT ''"),  # 0.15.0, Baustein a, Version 14: beteiligte Einheiten, durch Komma getrennt; leer heißt alle
    ("kriterien", "stufe", "TEXT NOT NULL DEFAULT ''"),  # 0.15.0, Baustein c, Version 14: muss, soll, kann oder leer; Nachtrag aus dem Textanfang
    ("kriterien", "messung", "TEXT NOT NULL DEFAULT ''"),  # 0.15.0, Baustein c, Version 14: Messvorschrift als JSON (Zählregel); leer heißt ohne Form
    ("kriterium_antraege", "stufe", "TEXT NOT NULL DEFAULT ''"),  # 0.15.0, Baustein c, Version 14: Stufe der neuen Fassung
    ("kriterium_antraege", "messung", "TEXT NOT NULL DEFAULT ''"),  # 0.15.0, Baustein c, Version 14: Messvorschrift der neuen Fassung
    ("messlaeufe", "auswahl", "TEXT NOT NULL DEFAULT ''"),  # Patch 0.16.3, Teil 2, Version 15: Auswahl einer Teilmessung; leer im Bestand (ganze Suite)
    ("planungen", "abdeckung", "TEXT NOT NULL DEFAULT 'pflicht'"),  # 0.16.6, OPL-51, Version 16: pflicht, hinweis oder alt; Übergang in `_abdeckung_uebergang`
)

# 0.13.0, Block 7: alle Nachfahren eines Eintrags (Kennung als Parameter), für den Stempel der Planung hier und in `planung.stempeln`.
NACHFAHREN_SQL = "WITH RECURSIVE unten(id) AS (SELECT id FROM eintraege WHERE parent = ? UNION SELECT e.id FROM eintraege e JOIN unten u ON e.parent = u.id) SELECT id FROM unten"


def _schritt_tabellen(db, neu):
    """Schritt 001: Tabellen und Indizes aus SCHEMA (`IF NOT EXISTS`, idempotent)."""
    for befehl in [b for b in SCHEMA.split(";") if b.strip()]:
        db.execute(befehl)


def _schritt_spalten(db, neu):
    """Schritt 002: Spalten aus NEUE_SPALTEN samt Nachtragen je neuer Spalte; jede Spalte nur, wenn sie fehlt (idempotent). `neu` sammelt die angelegten."""
    for tabelle, spalte, art in NEUE_SPALTEN:
        if spalte not in {z["name"] for z in db.execute(f"PRAGMA table_info({tabelle})")}:
            db.execute(f"ALTER TABLE {tabelle} ADD COLUMN {spalte} {art}")
            neu.add((tabelle, spalte))
            if (tabelle, spalte) == ("eintraege", "deckel_seit"):
                # 0.13.0, Block 1: Im Bestand beginnt der Deckel je Runde mit dem Update. Leer hieße „seit Anlage“, und jede lange Story stünde beim ersten Takt.
                db.execute("UPDATE eintraege SET deckel_seit = ?", (jetzt_iso(),))
            if (tabelle, spalte) == ("eintraege", "planung"):
                _planung_stempeln(db)
            if (tabelle, spalte) == ("eintraege", "etappe_sprint"):
                # 0.13.0, Block 2: Im Bestand liegt jede eingeplante Story in der Etappe ihres Sprints, die bis dahin immer die des Features war.
                db.execute("UPDATE eintraege SET etappe_sprint = COALESCE((SELECT CAST(s.etappe AS TEXT) FROM sprints s WHERE s.id = eintraege.sprint), '') "
                           "WHERE ebene = 'story' AND COALESCE(sprint, '') != ''")
            if (tabelle, spalte) == ("aussenschritte", "bedient_von"):
                # 0.13.0, Block 4: Vor dem Mandat 0.5 hat nur ein Mensch bedient (Eintrag 052), und `mensch` hält ihn.
                db.execute("UPDATE aussenschritte SET bedient_von = mensch WHERE mensch IS NOT NULL")


def _schritt_zielbudgets(db, neu):
    """Schritt 003: Zielbudgets je Planung umziehen (0.13.0, Block 7b); idempotent."""
    _zielbudgets_umziehen(db)


def _schritt_stufe(db, neu):
    """Schritt 004: Stufe der Kriterien aus dem Textanfang nachtragen (0.15.0); idempotent."""
    _stufe_nachtragen(db)


def _schritt_abdeckung(db, neu):
    """Schritt 005: Abdeckungsmodus je Planung (0.16.6, OPL-51): nur, wenn dieser Lauf die Spalte angelegt hat; nach allen anderen Spalten, die er liest."""
    if ("planungen", "abdeckung") in neu:
        _abdeckung_uebergang(db)


def _schritt_freigaben_weg(db, neu):
    """Schritt 006 (F-122, M1): Spalte `freigaben.weg` in einer Bestands-DB, in der 002 schon vermerkt ist; idempotent (nur, wenn sie fehlt)."""
    if "weg" not in {z["name"] for z in db.execute("PRAGMA table_info(freigaben)")}:
        db.execute("ALTER TABLE freigaben ADD COLUMN weg TEXT NOT NULL DEFAULT ''")
        neu.add(("freigaben", "weg"))


def _schritt_nachrichten_trace(db, neu):
    """Schritt 008 (S-400, G-56): Spalten `trace_id` und `antwort_auf` an `nachrichten`; im Bestand leer, bleibt lesbar; idempotent (nur, wenn sie fehlen)."""
    vorhanden = {z["name"] for z in db.execute("PRAGMA table_info(nachrichten)")}
    for spalte in ("trace_id", "antwort_auf"):
        if spalte not in vorhanden:
            db.execute(f"ALTER TABLE nachrichten ADD COLUMN {spalte} TEXT NOT NULL DEFAULT ''")
            neu.add(("nachrichten", spalte))


def _schritt_nachrichten_journal(db, neu):
    """Schritt 012 (S-417, H-1, G-63 Teil): Journal der Nachrichten, nur anhängen (Trigger gegen UPDATE und DELETE). Der Bestand bekommt je Nachricht ohne
    Eintrag einen Eintrag `bestand`; idempotent. Auf `nachrichten` liegt absichtlich kein Trigger: Code von vor dem Schritt schreibt nach einem Rückweg weiter,
    verweigert wird am Eingang (`bus.MIT_JOURNAL`)."""
    db.execute("CREATE TABLE IF NOT EXISTS nachrichten_journal (lfd INTEGER PRIMARY KEY, nachricht TEXT NOT NULL, ereignis TEXT NOT NULL "
               "CHECK (ereignis IN ('eingang', 'bestand', 'inhalt')), von TEXT NOT NULL, an TEXT NOT NULL, code TEXT NOT NULL, vorgang TEXT NOT NULL, "
               "inhalt_sha256 TEXT NOT NULL DEFAULT '', ts TEXT NOT NULL)")
    db.execute("CREATE INDEX IF NOT EXISTS nachrichten_journal_nachricht ON nachrichten_journal (nachricht)")
    db.execute("CREATE UNIQUE INDEX IF NOT EXISTS nachrichten_journal_ankunft ON nachrichten_journal (nachricht) WHERE ereignis IN ('eingang', 'bestand')")
    for aktion in ("UPDATE", "DELETE"):
        db.execute(f"CREATE TRIGGER IF NOT EXISTS nachrichten_journal_kein_{aktion.lower()} BEFORE {aktion} ON nachrichten_journal "
                   "BEGIN SELECT RAISE(ABORT, 'journal_nur_anhaengen'); END")
    db.execute("INSERT INTO nachrichten_journal (nachricht, ereignis, von, an, code, vorgang, ts) "
               "SELECT n.id, 'bestand', n.von, n.an, n.code, n.vorgang, ? FROM nachrichten n WHERE NOT EXISTS "
               "(SELECT 1 FROM nachrichten_journal j WHERE j.nachricht = n.id AND j.ereignis IN ('eingang', 'bestand')) ORDER BY n.rowid", (jetzt_iso(),))


def _schritt_subagent_laeufe(db, neu):
    """Schritt 013 (S-420, R-30): Subagenten als Läufe unter ihrem Elternlauf. Der SubagentStart-Hook legt die Zeile an, `buchung.lauf_buchen` bucht sie mit
    dem Elternlauf (`gebucht` = Kennung des Laufs). Kosten stehen nur am Elternlauf, Claude Code nennt sie nicht je Subagent; deshalb eine eigene Tabelle,
    Zeilen in `laeufe` zählten doppelt und gegen den Deckel je Runde. Im Bestand leer; idempotent."""
    db.execute("CREATE TABLE IF NOT EXISTS subagent_laeufe (lauf TEXT NOT NULL, subagent TEXT NOT NULL, typ TEXT NOT NULL, agent TEXT NOT NULL, "
               "modell_hoechstens TEXT NOT NULL DEFAULT '', start TEXT NOT NULL, ende TEXT NOT NULL DEFAULT '', gebucht TEXT NOT NULL DEFAULT '', "
               "PRIMARY KEY (lauf, subagent))")


def _schritt_subagent_trace(db, neu):
    """Schritt subagent_trace (S-615, S-616; T-78): Spalte `subagent_laeufe.trace_id`. Jede Zeile, die beim Anlegen der Spalte schon da ist, bekommt `bestand` und
    zählt nicht als Lücke; leer heißt Lücke. Älterer Code schreibt nach einem Rückweg ohne sie, also leer. Idempotent: nur, wenn die Spalte fehlt."""
    if "trace_id" not in {z["name"] for z in db.execute("PRAGMA table_info(subagent_laeufe)")}:
        db.execute("ALTER TABLE subagent_laeufe ADD COLUMN trace_id TEXT NOT NULL DEFAULT ''")
        db.execute("UPDATE subagent_laeufe SET trace_id = 'bestand'")
        neu.add(("subagent_laeufe", "trace_id"))


def _schritt_tabellen_nachziehen(db, neu):
    """Schritt 014 (Notfallpatch 0.18.3-1): SCHEMA noch einmal (`IF NOT EXISTS`, idempotent). S-401 hat `entscheidung_belege` nur in SCHEMA ergänzt; in
    einer Bestands-DB ist 001 schon vermerkt, die Tabelle fehlte, und `bericht_abgeben` und `messlauf_anfordern` brachen mit OperationalError ab."""
    _schritt_tabellen(db, neu)


def _schritt_entscheidung_nutzung(db, neu):
    """Schritt 007 (S-402): Tabelle `entscheidung_nutzung` (Entscheidungspflicht an Zwischenschritten) in einer Bestands-DB, in der 001 schon vermerkt ist; idempotent."""
    db.execute("CREATE TABLE IF NOT EXISTS entscheidung_nutzung (entscheidung TEXT PRIMARY KEY, story TEXT NOT NULL, schritt TEXT NOT NULL, "
               "gegenstand TEXT NOT NULL DEFAULT '', agent TEXT NOT NULL, ts TEXT NOT NULL)")
    db.execute("CREATE INDEX IF NOT EXISTS entscheidung_nutzung_story ON entscheidung_nutzung (story, schritt)")


def _schritt_aussen_wirkung(db, neu):
    """Schritt 009 (S-414, SV-03): Spalte `aussenschritte.wirkung`; im Bestand leer (vor dem Pflichtfeld angelegt); idempotent (nur, wenn sie fehlt)."""
    if "wirkung" not in {z["name"] for z in db.execute("PRAGMA table_info(aussenschritte)")}:
        db.execute("ALTER TABLE aussenschritte ADD COLUMN wirkung TEXT NOT NULL DEFAULT ''")
        neu.add(("aussenschritte", "wirkung"))


# S-415: die Akteurspalten der Fachtabellen, gleich `fachtabellen.json` (Checked by: tests/test_fachtabellen.py). Fest im Code, weil ein vermerkter Schritt nicht
# noch einmal läuft: Eine neue Spalte in den Daten braucht einen neuen Schritt.
FACHTABELLEN_AKTEUR = (
    ("freigaben", "antrag_akteur"), ("freigaben", "akteur"), ("wochenbudgets", "akteur"), ("go_ablagen", "akteur"),
    ("dauerauftraege", "akteur"), ("dauerauftraege", "widerruf_akteur"),
    *(("planungen", spalte) for spalte in ("start_akteur", "go_vorab_akteur", "go_vorab_widerruf_akteur", "planfreigabe_akteur", "zurueckstellung_akteur",
                                          "fortschreibung_akteur")),
)


def _schritt_fachtabellen_akteur(db, neu):
    """Schritt 010 (S-415, SV-06): Akteurspalten der Fachtabellen; im Bestand leer; idempotent (nur, wenn sie fehlen)."""
    for tabelle, spalte in FACHTABELLEN_AKTEUR:
        if spalte not in {z["name"] for z in db.execute(f"PRAGMA table_info({tabelle})")}:
            db.execute(f"ALTER TABLE {tabelle} ADD COLUMN {spalte} TEXT NOT NULL DEFAULT ''")
            neu.add((tabelle, spalte))


# S-416: neben jeder Akteurspalte die Herkunftsspalte (`fachtabellen.herkunftsspalte`; Checked by: tests/test_herkunft.py).
FACHTABELLEN_HERKUNFT = tuple((tabelle, spalte.removesuffix("akteur") + "herkunft") for tabelle, spalte in FACHTABELLEN_AKTEUR)


def _schritt_fachtabellen_herkunft(db, neu):
    """Schritt 011 (S-416, R-27): Herkunftsspalten der Fachtabellen. Jede Zeile, die beim Anlegen der Spalte schon da ist, bekommt `alt`; ihr Akteur bleibt,
    wie er ist (im Bestand leer). Idempotent: nur, wenn die Spalte fehlt, ein zweiter Lauf markiert also keine neue Zeile."""
    for tabelle, spalte in FACHTABELLEN_HERKUNFT:
        if spalte not in {z["name"] for z in db.execute(f"PRAGMA table_info({tabelle})")}:
            db.execute(f"ALTER TABLE {tabelle} ADD COLUMN {spalte} TEXT NOT NULL DEFAULT ''")
            db.execute(f"UPDATE {tabelle} SET {spalte} = 'alt'")
            neu.add((tabelle, spalte))


def _schritt_story_vorlage(db, neu):
    """Schritt 015 (S-434, G-2): die Pflichtfelder der Story-Vorlage `eintraege.aendert`, `braucht` und `erzeugt` und je Planung `planungen.story_vorlage`
    (pflicht oder alt). Jede Planung, die beim Anlegen der Spalte schon da ist, bekommt `alt` und läuft ohne die Felder weiter; jede neue hat pflicht.
    Idempotent: nur, wenn die Spalte fehlt, ein zweiter Lauf stellt also keine neue Planung um."""
    for feld in ("aendert", "braucht", "erzeugt"):
        if feld not in {z["name"] for z in db.execute("PRAGMA table_info(eintraege)")}:
            db.execute(f"ALTER TABLE eintraege ADD COLUMN {feld} TEXT NOT NULL DEFAULT ''")
            neu.add(("eintraege", feld))
    if "story_vorlage" not in {z["name"] for z in db.execute("PRAGMA table_info(planungen)")}:
        db.execute("ALTER TABLE planungen ADD COLUMN story_vorlage TEXT NOT NULL DEFAULT 'pflicht'")
        db.execute("UPDATE planungen SET story_vorlage = 'alt'")
        neu.add(("planungen", "story_vorlage"))


def _schritt_feature_review(db, neu):
    """Schritt 033 (S-497, G-27): `planungen.feature_review` (pflicht oder alt). Jede Planung, die beim Anlegen der Spalte schon da ist,
    bekommt `alt` und läuft ohne das Review-Tor weiter; jede neue hat pflicht. Idempotent: nur, wenn die Spalte fehlt."""
    if "feature_review" not in {z["name"] for z in db.execute("PRAGMA table_info(planungen)")}:
        db.execute("ALTER TABLE planungen ADD COLUMN feature_review TEXT NOT NULL DEFAULT 'pflicht'")
        db.execute("UPDATE planungen SET feature_review = 'alt'")
        neu.add(("planungen", "feature_review"))


def _schritt_rueckgaben_ursache(db, neu):
    """Schritt 016 (S-659, E7-b1): Spalte `rueckgaben.ursache`. Jede Rückgabe im Bestand trägt `ohne` (Vorgabe der Spalte), nachgetragen wird nichts.
    Die Vorgabe gilt auch für älteren Code, der nach einem Rückweg ohne die Spalte schreibt. Idempotent: nur, wenn die Spalte fehlt."""
    if "ursache" not in {z["name"] for z in db.execute("PRAGMA table_info(rueckgaben)")}:
        db.execute("ALTER TABLE rueckgaben ADD COLUMN ursache TEXT NOT NULL DEFAULT 'ohne'")
        neu.add(("rueckgaben", "ursache"))


def _schritt_zustimmung_uebernahme(db, neu):
    """Schritt 017 (S-702 e): `messlaeufe.definition`, die Prüfsumme der Prüfungsdefinition, mit der ein Messlauf gemessen hat, und
    `zustimmungslaeufe.messlauf`, die Herkunft einer übernommenen Messung (ML-Kennung). Der Bestand bleibt leer und wird nie übernommen. Idempotent."""
    for tabelle, spalte in (("messlaeufe", "definition"), ("zustimmungslaeufe", "messlauf")):
        if spalte not in {z["name"] for z in db.execute(f"PRAGMA table_info({tabelle})")}:
            db.execute(f"ALTER TABLE {tabelle} ADD COLUMN {spalte} TEXT NOT NULL DEFAULT ''")
            neu.add((tabelle, spalte))


def _schritt_nachmessen(db, neu):
    """Schritt 020 (S-707): `messlaeufe.ursprung`, bei einem übernommenen Lauf der ursprünglich gemessene (ML-Kennung), und `messlaeufe.umfeld`, die Prüfsumme
    aus Definition, Prüfumgebung und Code der Plattform eines gemessenen Laufs. Der Bestand bleibt leer und wird nie übernommen. Idempotent."""
    for spalte in ("ursprung", "umfeld"):
        if spalte not in {z["name"] for z in db.execute("PRAGMA table_info(messlaeufe)")}:
            db.execute(f"ALTER TABLE messlaeufe ADD COLUMN {spalte} TEXT NOT NULL DEFAULT ''")
            neu.add(("messlaeufe", spalte))


MESSLAUF_HERKUNFT = (("rechner", "TEXT NOT NULL DEFAULT ''"), ("image_digest", "TEXT NOT NULL DEFAULT ''"),
                     ("gestartet", "TEXT"), ("gewartet_ms", "INTEGER NOT NULL DEFAULT 0"))


def _schritt_messlauf_herkunft(db, neu):
    """Schritt 220 (S-740, F-214): Spalten `messlaeufe.rechner` (Mac = firmen-mac), `image_digest` (leer bei einem Lauf auf dem Mac), `gestartet` (der Zeitpunkt,
    an dem der Lauf nach dem Warten wirklich begann; NULL, solange er nicht begann) und `gewartet_ms` (Wartezeit auf das Kern-Budget). Der Bestand bleibt leer
    und wird nie nachgetragen. Alle Spalten haben eine Vorgabe, älterer Code schreibt nach einem Rückweg ohne sie. Idempotent."""
    vorhanden = {z["name"] for z in db.execute("PRAGMA table_info(messlaeufe)")}
    for spalte, art in MESSLAUF_HERKUNFT:
        if spalte not in vorhanden:
            db.execute(f"ALTER TABLE messlaeufe ADD COLUMN {spalte} {art}")
            neu.add(("messlaeufe", spalte))


def _schritt_messlauf_vergleich(db, neu):
    """Schritt 230 (S-741, F-214): Spalte `messlaeufe.vergleich` (leer: ein Lauf, der zählt; `mac` oder `container`: ein Vergleichslauf, der nie für Bericht,
    Zustimmung, Übernahme oder Entdopplung zählt). Der Bestand bleibt leer. Die Vorgabe sichert älteren Code nach einem Rückweg. Idempotent."""
    if "vergleich" not in {z["name"] for z in db.execute("PRAGMA table_info(messlaeufe)")}:
        db.execute("ALTER TABLE messlaeufe ADD COLUMN vergleich TEXT NOT NULL DEFAULT ''")
        neu.add(("messlaeufe", "vergleich"))


def _schritt_messlauf_architektur(db, neu):
    """Schritt 260 (S-839, F-220:k1): Spalte `messlaeufe.architektur` (x86_64, arm64, ...): die Architektur des Rechners, auf dem der Lauf misst; lokal
    `container_lauf.RECHNER_ARCHITEKTUR`, bei einem Fernlauf `messrechner[].architektur`. Der Bestand bleibt leer und wird nie nachgetragen. Idempotent."""
    if "architektur" not in {z["name"] for z in db.execute("PRAGMA table_info(messlaeufe)")}:
        db.execute("ALTER TABLE messlaeufe ADD COLUMN architektur TEXT NOT NULL DEFAULT ''")
        neu.add(("messlaeufe", "architektur"))


STORY_SPUR = (("spur", "TEXT NOT NULL DEFAULT ''"), ("spur_seq", "INTEGER NOT NULL DEFAULT 0"))


def _schritt_story_spur(db, neu):
    """Schritt 240 (RS-12, F-212, Inhalt S-736): Spalten `eintraege.spur` (Trace-ID des letzten Übergangs der Story) und `eintraege.spur_seq` (Nummer seiner
    Kettenzeile `story.uebergang`, Quelle von antwort_auf), geschrieben von `spur.uebergang`. Der Bestand bleibt leer (''/0) und wird nie nachgetragen; die
    Vorgaben sichern älteren Code nach einem Rückweg. Idempotent: nur, wenn die Spalte fehlt."""
    vorhanden = {z["name"] for z in db.execute("PRAGMA table_info(eintraege)")}
    for spalte, art in STORY_SPUR:
        if spalte not in vorhanden:
            db.execute(f"ALTER TABLE eintraege ADD COLUMN {spalte} {art}")
            neu.add(("eintraege", spalte))


def _schritt_bindung(db, neu):
    """Schritt 022 (S-445, k1 d): Tabelle `schritt_bindungen`, Spalte `kriterium_ergebnisse.runde` (NULL im Bestand) und `bericht_vormerkungen.schritt`
    (leer im Bestand). Nachgetragen wird nichts. Beide Spalten haben eine Vorgabe, älterer Code schreibt nach einem Rückweg ohne sie. Idempotent."""
    _schritt_tabellen(db, neu)
    for tabelle, spalte, art in (("kriterium_ergebnisse", "runde", "INTEGER"), ("bericht_vormerkungen", "schritt", "TEXT NOT NULL DEFAULT ''")):
        if spalte not in {z["name"] for z in db.execute(f"PRAGMA table_info({tabelle})")}:
            db.execute(f"ALTER TABLE {tabelle} ADD COLUMN {spalte} {art}")
            neu.add((tabelle, spalte))


def _schritt_storyfelder(db, neu):
    """Schritt storyfelder (S-463, A-k10): `eintraege.faehigkeiten` und `voraussetzungen`, die Angaben des Teams je Story; leer im Bestand. Idempotent."""
    for feld in ("faehigkeiten", "voraussetzungen"):
        if feld not in {z["name"] for z in db.execute("PRAGMA table_info(eintraege)")}:
            db.execute(f"ALTER TABLE eintraege ADD COLUMN {feld} TEXT NOT NULL DEFAULT ''")
            neu.add(("eintraege", feld))


def _schritt_ausfuehrbarkeit(db, neu):
    """Schritt ausfuehrbarkeit (S-464, A-k10): `planungen.ausfuehrbarkeit` (pflicht oder alt; jede Planung, die beim Anlegen der Spalte schon da ist, bekommt
    alt und läuft ohne die Regel weiter) und die Tabelle `aussenschritt_vorbereitung` (leer im Bestand). Idempotent."""
    _schritt_tabellen(db, neu)
    if "ausfuehrbarkeit" not in {z["name"] for z in db.execute("PRAGMA table_info(planungen)")}:
        db.execute("ALTER TABLE planungen ADD COLUMN ausfuehrbarkeit TEXT NOT NULL DEFAULT 'pflicht'")
        db.execute("UPDATE planungen SET ausfuehrbarkeit = 'alt'")
        neu.add(("planungen", "ausfuehrbarkeit"))


def _schritt_bauend_fachreviewer(db, neu):
    """Schritt 120_bauend_fachreviewer (S-459, Z-38 A-k9; A-16, R-3/R-4): `eintraege.bauend` und `eintraege.fachreviewer` (die Besetzung einer Story,
    `backlog.story_besetzen`) und `fortsetzungen.an` (der Zielagent einer Fortsetzung für genau ihre Runde). Leer im Bestand, nachgetragen wird nichts: Ohne
    Eintrag bleibt die Vergabe wie bisher. Idempotent: nur, wenn die Spalte fehlt."""
    for tabelle, spalte in (("eintraege", "bauend"), ("eintraege", "fachreviewer"), ("fortsetzungen", "an")):
        if spalte not in {z["name"] for z in db.execute(f"PRAGMA table_info({tabelle})")}:
            db.execute(f"ALTER TABLE {tabelle} ADD COLUMN {spalte} TEXT NOT NULL DEFAULT ''")
            neu.add((tabelle, spalte))


def _schritt_bus_zaehlbeginn(db, neu):
    """Schritt 051_adhoc_zaehlbeginn (S-593): hält den ersten Zeitpunkt von 051_adhoc fest. Läuft er noch einmal, weil die Vermerke neu entstehen, bleibt der erste."""
    _schritt_tabellen(db, neu)
    db.execute("INSERT OR IGNORE INTO bus_zaehlbeginn (schritt, ts) SELECT name, ts FROM migrationen WHERE name = '051_adhoc'")


def _schritt_verweigerte_faehigkeiten(db, neu):
    """Schritt verweigerte_faehigkeiten (S-465): `laeufe.verweigerte_faehigkeiten`, die Fähigkeiten hinter `permission_denials` als JSON-Liste ihrer
    Kennungen, nie ein Befehl. Idempotent."""
    if "verweigerte_faehigkeiten" not in {z["name"] for z in db.execute("PRAGMA table_info(laeufe)")}:
        db.execute("ALTER TABLE laeufe ADD COLUMN verweigerte_faehigkeiten TEXT NOT NULL DEFAULT '[]'")
        neu.add(("laeufe", "verweigerte_faehigkeiten"))


def _schritt_etappenlauf(db, neu):
    """Schritt `etappenlauf` (S-473, Z-38 A-k24 Teil 5): Tabellen `etappenlaeufe` und `etappenlauf_messungen` und je Planung die Regelgruppe
    `planungen.etappenlauf` (pflicht oder alt). Jede Planung im Bestand bekommt `alt` und läuft ohne Etappenlauf weiter. Idempotent: nur, wenn die Spalte
    fehlt."""
    _schritt_tabellen(db, neu)
    if "etappenlauf" not in {z["name"] for z in db.execute("PRAGMA table_info(planungen)")}:
        db.execute("ALTER TABLE planungen ADD COLUMN etappenlauf TEXT NOT NULL DEFAULT 'pflicht'")
        db.execute("UPDATE planungen SET etappenlauf = 'alt'")
        neu.add(("planungen", "etappenlauf"))


def _schritt_planpruefung(db, neu):
    """Schritt 039_planpruefung (S-483, Z-38 A-k7): Tabellen des Planprüfers und je Planung `planungen.planpruefung` (pflicht oder alt). Jede Planung, die beim
    Anlegen der Spalte schon da ist, bekommt `alt` und läuft ohne die Regeln weiter. Idempotent: nur, wenn die Spalte fehlt."""
    _schritt_tabellen(db, neu)
    if "planpruefung" not in {z["name"] for z in db.execute("PRAGMA table_info(planungen)")}:
        db.execute("ALTER TABLE planungen ADD COLUMN planpruefung TEXT NOT NULL DEFAULT 'pflicht'")
        db.execute("UPDATE planungen SET planpruefung = 'alt'")
        neu.add(("planungen", "planpruefung"))


def _schritt_planlinter(db, neu):
    """Schritt 043 (S-518, B-k4): `planungen.planlinter` (pflicht oder alt). Jede Planung, die beim Anlegen der Spalte schon da ist, bekommt `alt`.
    Idempotent: nur, wenn die Spalte fehlt."""
    if "planlinter" not in {z["name"] for z in db.execute("PRAGMA table_info(planungen)")}:
        db.execute("ALTER TABLE planungen ADD COLUMN planlinter TEXT NOT NULL DEFAULT 'pflicht'")
        db.execute("UPDATE planungen SET planlinter = 'alt'")
        neu.add(("planungen", "planlinter"))


def _schritt_messregeln(db, neu):
    """Schritt messregeln (S-527): `planungen.messregeln` (pflicht oder alt). Jede Planung, die beim Anlegen der Spalte schon da ist, bekommt `alt`.
    Idempotent: nur, wenn die Spalte fehlt."""
    if "messregeln" not in {z["name"] for z in db.execute("PRAGMA table_info(planungen)")}:
        db.execute("ALTER TABLE planungen ADD COLUMN messregeln TEXT NOT NULL DEFAULT 'pflicht'")
        db.execute("UPDATE planungen SET messregeln = 'alt'")
        neu.add(("planungen", "messregeln"))


def _schritt_kriterium_ausnahme(db, neu):
    """Schritt 044 (S-521, G-40): Spalte `ausnahme` (D-n einer Soll- oder Kann-Ausnahme) an `kriterien` und
    `kriterium_antraege`; leer im Bestand. Idempotent."""
    for tabelle in ("kriterien", "kriterium_antraege"):
        if "ausnahme" not in {z["name"] for z in db.execute(f"PRAGMA table_info({tabelle})")}:
            db.execute(f"ALTER TABLE {tabelle} ADD COLUMN ausnahme TEXT NOT NULL DEFAULT ''")
            neu.add((tabelle, "ausnahme"))


def _schritt_kriterium_werte_von(db, neu):
    """Schritt kriterium_werte_von (S-632, Planprüfung P-4): Spalte `werte_von` (leer oder gruender) an `kriterien` und `kriterium_antraege`; leer im Bestand.
    Idempotent."""
    for tabelle in ("kriterien", "kriterium_antraege"):
        if "werte_von" not in {z["name"] for z in db.execute(f"PRAGMA table_info({tabelle})")}:
            db.execute(f"ALTER TABLE {tabelle} ADD COLUMN werte_von TEXT NOT NULL DEFAULT ''")
            neu.add((tabelle, "werte_von"))


def _schritt_messplan(db, neu):
    """Schritt messplan (S-539, B-k12): `eintraege.messplan` (leer im Bestand) und `planungen.messplan` (pflicht oder alt). Jede Planung, die beim Anlegen der
    Spalte schon da ist, bekommt `alt`. Idempotent: nur, wenn die Spalte fehlt."""
    if "messplan" not in {z["name"] for z in db.execute("PRAGMA table_info(eintraege)")}:
        db.execute("ALTER TABLE eintraege ADD COLUMN messplan TEXT NOT NULL DEFAULT ''")
        neu.add(("eintraege", "messplan"))
    if "messplan" not in {z["name"] for z in db.execute("PRAGMA table_info(planungen)")}:
        db.execute("ALTER TABLE planungen ADD COLUMN messplan TEXT NOT NULL DEFAULT 'pflicht'")
        db.execute("UPDATE planungen SET messplan = 'alt'")
        neu.add(("planungen", "messplan"))


def _schritt_ziel_runden_hash(db, neu):
    """Schritt ziel_runden_hash (S-544): `ziel_runden.vorlage_sha256` und `antwort_sha256`, gerechnet von der Plattform. Eine Runde ohne Hash gilt nicht. Idempotent."""
    for spalte in ("vorlage_sha256", "antwort_sha256"):
        if spalte not in {z["name"] for z in db.execute("PRAGMA table_info(ziel_runden)")}:
            db.execute(f"ALTER TABLE ziel_runden ADD COLUMN {spalte} TEXT NOT NULL DEFAULT ''")
            neu.add(("ziel_runden", spalte))


def _schritt_tickets(db, neu):
    """Schritt tickets (S-569, G-54): Tabellen `tickets` und `ticket_verlauf` und `planungen.tickets` (pflicht oder alt). Jede Planung, die beim Anlegen der
    Spalte schon da ist, bekommt `alt` und läuft ohne die Ticketregel weiter; jede neue hat pflicht. Idempotent."""
    _schritt_tabellen(db, neu)
    if "tickets" not in {z["name"] for z in db.execute("PRAGMA table_info(planungen)")}:
        db.execute("ALTER TABLE planungen ADD COLUMN tickets TEXT NOT NULL DEFAULT 'pflicht'")
        db.execute("UPDATE planungen SET tickets = 'alt'")
        neu.add(("planungen", "tickets"))


def _schritt_pausen(db, neu):
    """Schritt pausen (S-573): Tabelle `pausen`. Tickets aus dem Bestand bekommen ihre Pausen ab `erstellt`, offene bleiben offen. Idempotent: nur ohne Ticketpause."""
    _schritt_tabellen(db, neu)
    if db.execute("SELECT 1 FROM pausen WHERE art = 'ticket' LIMIT 1").fetchone():
        return
    for gegenstand in ("story", "planung || ':' || team", "planung"):
        db.execute(f"INSERT INTO pausen (art, gegenstand, von, bis) SELECT 'ticket', {gegenstand}, erstellt, geschlossen FROM tickets "
                   "WHERE status = 'geschlossen' AND geschlossen != ''")
        db.execute(f"INSERT INTO pausen (art, gegenstand, von) SELECT 'ticket', {gegenstand}, MIN(erstellt) FROM tickets "
                   f"WHERE status != 'geschlossen' GROUP BY {gegenstand}")


def _schritt_eskalationen(db, neu):
    """Schritt eskalationen (S-574, S-598): Tabellen `eskalationen`, `eskalation_empfaenger`, `eskalation_nachrichten` und `p2_fristen`. Was eine Barriere im Bestand schon erinnert oder eskaliert
    hat, steht als `alt:<Bezug>` in `p2_fristen` und gilt für die Runden, die da liefen (`p2._frist_stand`). Idempotent: nur ohne Fristen der Planung."""
    _schritt_tabellen(db, neu)
    db.execute("INSERT INTO p2_fristen (planung, ebene, bezug, beginn, erinnert, eskaliert) SELECT planung, ebene, 'alt:' || bezug, beginn, erinnert, eskaliert "
               "FROM p2_barrieren WHERE (erinnert != '' OR eskaliert != '') AND planung NOT IN (SELECT planung FROM p2_fristen)")


def _schritt_stufenplanung(db, neu):
    """Schritt 053_stufenplanung (S-564, G-52): Tabellen von P2 mehrstufig und je Planung `planungen.p2` (pflicht oder alt). Jede Planung, die beim Anlegen der
    Spalte schon da ist, bekommt `alt` und läuft einstufig weiter. Idempotent: nur, wenn die Spalte fehlt."""
    _schritt_tabellen(db, neu)
    if "p2" not in {z["name"] for z in db.execute("PRAGMA table_info(planungen)")}:
        db.execute("ALTER TABLE planungen ADD COLUMN p2 TEXT NOT NULL DEFAULT 'pflicht'")
        db.execute("UPDATE planungen SET p2 = 'alt'")
        neu.add(("planungen", "p2"))


def _schritt_messzeitpunkt(db, neu):
    """Schritt messzeitpunkt (S-498, B-k1): Spalte `messzeitpunkt` an `kriterien` und `kriterium_antraege`, leer im Bestand, und je Planung
    `planungen.messzeitpunkt` (pflicht oder alt). Jede Planung, die beim Anlegen der Spalte schon da ist, bekommt `alt` und läuft weiter wie bisher. Idempotent."""
    for tabelle in ("kriterien", "kriterium_antraege"):
        if "messzeitpunkt" not in {z["name"] for z in db.execute(f"PRAGMA table_info({tabelle})")}:
            db.execute(f"ALTER TABLE {tabelle} ADD COLUMN messzeitpunkt TEXT NOT NULL DEFAULT ''")
            neu.add((tabelle, "messzeitpunkt"))
    if "messzeitpunkt" not in {z["name"] for z in db.execute("PRAGMA table_info(planungen)")}:
        db.execute("ALTER TABLE planungen ADD COLUMN messzeitpunkt TEXT NOT NULL DEFAULT 'pflicht'")
        db.execute("UPDATE planungen SET messzeitpunkt = 'alt'")
        neu.add(("planungen", "messzeitpunkt"))


def _schritt_restpfad(db, neu):
    """Schritt restpfad (S-500, B-k1): `planungen.restpfad` (pflicht oder alt). Jede Planung, die beim Anlegen der Spalte schon da ist, bekommt `alt` und läuft in
    der Reihenfolge der Anlage weiter. Idempotent: nur, wenn die Spalte fehlt."""
    if "restpfad" not in {z["name"] for z in db.execute("PRAGMA table_info(planungen)")}:
        db.execute("ALTER TABLE planungen ADD COLUMN restpfad TEXT NOT NULL DEFAULT 'pflicht'")
        db.execute("UPDATE planungen SET restpfad = 'alt'")
        neu.add(("planungen", "restpfad"))


def _schritt_eingang(db, neu):
    """Schritt eingang (S-504, R-13): `eintraege.eingang`, die Knoten, auf denen eine Story aufbaut (leer im Bestand), und je Planung die Regelgruppe
    `planungen.eingang` (pflicht oder alt). Jede Planung, die beim Anlegen der Spalte schon da ist, bekommt alt. Idempotent."""
    if "eingang" not in {z["name"] for z in db.execute("PRAGMA table_info(eintraege)")}:
        db.execute("ALTER TABLE eintraege ADD COLUMN eingang TEXT NOT NULL DEFAULT ''")
        neu.add(("eintraege", "eingang"))
    if "eingang" not in {z["name"] for z in db.execute("PRAGMA table_info(planungen)")}:
        db.execute("ALTER TABLE planungen ADD COLUMN eingang TEXT NOT NULL DEFAULT 'pflicht'")
        db.execute("UPDATE planungen SET eingang = 'alt'")
        neu.add(("planungen", "eingang"))


def _schritt_planlinter_regeln(db, neu):
    """Schritt planlinter_regeln (S-526, B-k4): `planungen.planlinter_regeln`, die beim Start eingeschalteten Regeln mit eigenem Schalter (pflicht: alle, alt:
    keine). Jede Planung, die beim Anlegen der Spalte schon da ist, bekommt `alt`. Idempotent: nur, wenn die Spalte fehlt."""
    if "planlinter_regeln" not in {z["name"] for z in db.execute("PRAGMA table_info(planungen)")}:
        db.execute("ALTER TABLE planungen ADD COLUMN planlinter_regeln TEXT NOT NULL DEFAULT 'pflicht'")
        db.execute("UPDATE planungen SET planlinter_regeln = 'alt'")
        neu.add(("planungen", "planlinter_regeln"))


def _schritt_sperre_einspielen(db, neu):
    """Schritt 078_sperre_einspielen (S-719, E7-h): `eintraege.sperre_einspielen`, das Feld am fertigen Bericht einer Release-Story (JSON {commit, sperre,
    grund}, `einspielsperre.festhalten`); leer im Bestand und bei jeder anderen Story, nachgetragen wird nichts. Idempotent: nur, wenn die Spalte fehlt."""
    if "sperre_einspielen" not in {z["name"] for z in db.execute("PRAGMA table_info(eintraege)")}:
        db.execute("ALTER TABLE eintraege ADD COLUMN sperre_einspielen TEXT NOT NULL DEFAULT ''")
        neu.add(("eintraege", "sperre_einspielen"))


def _schritt_ausloeser_code(db, neu):
    """Schritt 270_ausloeser_code (S-1032, Z41-k5, K2): `laeufe.ausloeser_code`, der Code, der den Lauf ausgelöst hat; nur `buchung.lauf_buchen` schreibt ihn,
    im Bestand leer. Idempotent: nur, wenn die Spalte fehlt."""
    if "ausloeser_code" not in {z["name"] for z in db.execute("PRAGMA table_info(laeufe)")}:
        db.execute("ALTER TABLE laeufe ADD COLUMN ausloeser_code TEXT NOT NULL DEFAULT ''")
        neu.add(("laeufe", "ausloeser_code"))


def _schritt_go_regeln(db, neu):
    """Schritt 271_go_regeln (S-1033, Z41-k5, K10): `go_pruefungen.regeln`, die Regel-IDs des Vermerks als JSON-Liste (`aussen.go_pruefung_vermerken`, Argument
    `regeln`); im Bestand leer. Idempotent: nur, wenn die Spalte fehlt."""
    if "regeln" not in {z["name"] for z in db.execute("PRAGMA table_info(go_pruefungen)")}:
        db.execute("ALTER TABLE go_pruefungen ADD COLUMN regeln TEXT NOT NULL DEFAULT ''")
        neu.add(("go_pruefungen", "regeln"))


def _schritt_anfrage_produkt(db, neu):
    """Schritt 283_anfrage_produkt (S-1652): `anfrage_tickets.produkt` und `produkt_fest`; der Bestand wird `unklar`. Idempotent: nur, wenn die Spalte fehlt."""
    spalten = {z["name"] for z in db.execute("PRAGMA table_info(anfrage_tickets)")}
    for spalte, art in (("produkt", "TEXT NOT NULL DEFAULT 'unklar'"), ("produkt_fest", "INTEGER NOT NULL DEFAULT 0")):
        if spalte not in spalten:
            db.execute(f"ALTER TABLE anfrage_tickets ADD COLUMN {spalte} {art}")
            neu.add(("anfrage_tickets", spalte))


# S-1477 (ADR 171): Der Schleifenzähler des Busses beginnt nach Fortschritt an einem Eintrag neu. `bus_fortschritt.lfd` ist die letzte laufende Nummer des
# Nachrichtenjournals zur Zeit des Fortschritts; gezählt wird nur, was danach einging. Die Marke setzt nur die Plattform: die Trigger unten (Statuswechsel,
# fertiger Bericht, neue oder geänderte Fassung eines Kriteriums, Einarbeitung) und `_nachweis_schreiben` (Commit eines Agenten). Die Trigger nennen nur
# Spalten, die seit der ersten Fassung ihrer Tabelle bestehen. Ein Zwischenbericht ist Freitext und zählt nicht.
BUS_FORTSCHRITT_SQL = ("INSERT INTO bus_fortschritt (sache, lfd) VALUES ({sache}, (SELECT COALESCE(MAX(lfd), 0) FROM nachrichten_journal)) "
                       "ON CONFLICT(sache) DO UPDATE SET lfd = excluded.lfd")
BUS_FORTSCHRITT_COMMITS = ("backlog.commit_erstellen", "backlog.einarbeiten_anfordern")
BUS_FORTSCHRITT_TRIGGER = (
    ("status", "AFTER UPDATE OF status ON eintraege WHEN OLD.status IS NOT NEW.status", "NEW.id"),
    ("bericht", "AFTER INSERT ON berichte WHEN NEW.fertig = 1", "NEW.eintrag"),
    ("kriterium", "AFTER INSERT ON kriterien WHEN NOT EXISTS (SELECT 1 FROM kriterien k WHERE k.eintrag = NEW.eintrag AND k.schluessel = NEW.schluessel "
                  "AND k.version = NEW.version - 1 AND k.messbar = NEW.messbar AND k.pruefart = NEW.pruefart)", "NEW.eintrag"),
    ("einarbeitung", "AFTER INSERT ON einarbeitungen WHEN NEW.nach_commit IS NOT NEW.von_commit", "NEW.story"),
)


def _schritt_bus_fortschritt(db, neu):
    """Schritt 280_bus_fortschritt (S-1477): Tabelle `bus_fortschritt`, leer, und ihre Trigger. Idempotent. Der Bestand bleibt ohne Marke, er zählt wie bisher."""
    db.execute("CREATE TABLE IF NOT EXISTS bus_fortschritt (sache TEXT PRIMARY KEY, lfd INTEGER NOT NULL)")
    for name, wann, sache in BUS_FORTSCHRITT_TRIGGER:
        db.execute(f"CREATE TRIGGER IF NOT EXISTS bus_fortschritt_{name} {wann} BEGIN {BUS_FORTSCHRITT_SQL.format(sache=sache)}; END")


# S-1740 (OPL-508): Arbeit an den Stories zählt auch als Fortschritt an ihrem Feature: eine neu angelegte und eine abgenommene Story setzen die Marke des
# Features, sonst nichts. Die Tagesobergrenze des Busses liest die Marke nicht und bleibt.
BUS_FORTSCHRITT_AM_FEATURE = "NEW.ebene = 'story' AND EXISTS (SELECT 1 FROM eintraege f WHERE f.id = NEW.parent AND f.ebene = 'feature')"
BUS_FORTSCHRITT_FEATURE_TRIGGER = (
    ("feature_neu", f"AFTER INSERT ON eintraege WHEN {BUS_FORTSCHRITT_AM_FEATURE}"),
    ("feature_abgenommen", "AFTER UPDATE OF status ON eintraege WHEN OLD.status IS NOT NEW.status AND NEW.status = 'abgenommen' "
                           f"AND {BUS_FORTSCHRITT_AM_FEATURE}"),
)


def _schritt_bus_fortschritt_feature(db, neu):
    """Schritt 286_bus_fortschritt_feature (S-1740): zwei Trigger neben denen aus 280, die die Marke am Feature der Story setzen. Idempotent. Der Bestand
    bekommt keine Marke."""
    for name, wann in BUS_FORTSCHRITT_FEATURE_TRIGGER:
        db.execute(f"CREATE TRIGGER IF NOT EXISTS bus_fortschritt_{name} {wann} BEGIN {BUS_FORTSCHRITT_SQL.format(sache='NEW.parent')}; END")


# Benannte Schritte in fester Reihenfolge. Neue Schemaänderung: neuer Schritt am Ende mit neuem Namen, idempotent geschrieben (zweimal ausgeführt dasselbe Schema).
MIGRATIONEN = (
    ("001_tabellen", _schritt_tabellen),
    ("002_spalten", _schritt_spalten),
    ("003_zielbudgets_umziehen", _schritt_zielbudgets),
    ("004_stufe_nachtragen", _schritt_stufe),
    ("005_abdeckung_uebergang", _schritt_abdeckung),
    ("006_freigaben_weg", _schritt_freigaben_weg),
    ("007_entscheidung_nutzung", _schritt_entscheidung_nutzung),
    ("008_nachrichten_trace", _schritt_nachrichten_trace),
    ("009_aussen_wirkung", _schritt_aussen_wirkung),
    ("010_fachtabellen_akteur", _schritt_fachtabellen_akteur),
    ("011_fachtabellen_herkunft", _schritt_fachtabellen_herkunft),
    ("012_nachrichten_journal", _schritt_nachrichten_journal),
    ("013_subagent_laeufe", _schritt_subagent_laeufe),
    ("014_tabellen_nachziehen", _schritt_tabellen_nachziehen),
    ("015_story_vorlage", _schritt_story_vorlage),
    ("016_rueckgaben_ursache", _schritt_rueckgaben_ursache),
    ("017_zustimmung_uebernahme", _schritt_zustimmung_uebernahme),
    ("018_merge_queue", _schritt_tabellen),
    ("019_release_vorrang", _schritt_tabellen),
    ("020_nachmessen", _schritt_nachmessen),
    ("021_bericht_vormerkung", _schritt_tabellen),  # S-652: Tabelle `bericht_vormerkungen`
    ("022_schrittbindung", _schritt_bindung),
    ("023_messlauf_pflicht", _schritt_tabellen),  # S-643: Tabelle `messlauf_pflicht`; der Bestand bleibt leer
    ("024_messlauf_zwecke", _schritt_tabellen),  # S-530: Tabelle `messlauf_zwecke`; der Bestand bleibt leer
    ("025_messlauf_junit", _schritt_tabellen),  # S-532: Tabelle `messlauf_junit`; der Bestand bleibt leer
    ("026_plan_messbefehle", _schritt_tabellen),  # S-531: Tabelle `plan_messbefehle`; der Bestand bleibt leer
    ("027_abschlusscodes", _schritt_tabellen),  # S-607
    ("028_subagent_trace", _schritt_subagent_trace),  # S-615
    ("029_firmenwissen", _schritt_tabellen),  # S-515: Tabellen `firmenwissen_pakete` und `firmenwissen_zugriffe`
    ("030_invarianten", _schritt_tabellen),  # S-536: Tabelle `invarianten`
    ("031_ablauf_kanten", _schritt_tabellen),  # S-495: Tabelle `ablauf_kanten`, leer
    ("032_aussenschritt_angaben", _schritt_tabellen),  # S-496: Tabelle `aussenschritt_angaben`; der Bestand bleibt ohne Zeile
    ("033_feature_review", _schritt_feature_review),  # S-497
    ("034_storyfelder", _schritt_storyfelder),  # S-463
    ("035_ausfuehrbarkeit", _schritt_ausfuehrbarkeit),  # S-464
    ("036_verweigerte_faehigkeiten", _schritt_verweigerte_faehigkeiten),  # S-465
    ("037_ziehungen", _schritt_tabellen),  # S-458: Tabelle `ziehungen`
    ("038_etappenlauf", _schritt_etappenlauf),  # S-473
    ("039_planpruefung", _schritt_planpruefung),  # S-483
    ("040_planfreigabe", _schritt_tabellen),  # S-484: `zielfreigabe_b`, `zurueckstellung_vorgemerkt`, `zurueckstellung_planfreigabe`
    ("041_planpruef_auftraege", _schritt_tabellen),  # S-485
    ("042_planpruefer_schalter", _schritt_tabellen),  # S-486
    ("043_planlinter", _schritt_planlinter),  # S-518
    ("044_kriterium_ausnahme", _schritt_kriterium_ausnahme),  # S-521
    ("045_ziel_prueflaeufe", _schritt_tabellen),  # S-541: Tabelle `ziel_prueflaeufe`
    ("046_ziel_runden", _schritt_tabellen),  # S-543: Tabelle `ziel_runden`
    ("047_ziel_runden_hash", _schritt_ziel_runden_hash),  # S-544
    ("048_tickets", _schritt_tickets),  # S-569
    ("049_ticket_normbefunde", _schritt_tabellen),  # S-575: Tabelle `ticket_normbefunde`
    ("050_konsequenzautomat", _schritt_tabellen),  # S-582: Tabellen `konsequenz_schritte` und `story_impulse`, leer
    ("051_adhoc", _schritt_tabellen),  # S-590: Tabelle `adhoc`, leer
    ("051_adhoc_zaehlbeginn", _schritt_bus_zaehlbeginn),  # S-593
    ("052_adhoc_typen", _schritt_tabellen),  # S-591: Tabelle `adhoc_typen`, leer
    ("053_stufenplanung", _schritt_stufenplanung),  # S-564
    ("054_stufenplanung_pruefmodell", _schritt_tabellen),  # S-565
    ("055_stufenplanung_halte", _schritt_tabellen),  # S-568
    ("056_messzeitpunkt", _schritt_messzeitpunkt),  # S-498
    ("057_restpfad", _schritt_restpfad),  # S-500
    ("058_eingang", _schritt_eingang),  # S-504
    ("059_eingriff_abgleich", _schritt_tabellen),  # S-506: Tabelle `eingriff_abgleich`
    ("060_verwerf_antraege", _schritt_tabellen),  # S-510: Tabelle `verwerf_antraege`, leer
    ("061_planlinter_regeln", _schritt_planlinter_regeln),  # S-526
    ("062_kriterium_werte_von", _schritt_kriterium_werte_von),  # S-632
    ("063_messregeln", _schritt_messregeln),  # S-527
    ("064_mangel_verschiebungen", _schritt_tabellen),  # S-529: Tabelle `mangel_verschiebungen`
    ("065_ergebnisse_veraltet", _schritt_tabellen),  # S-529: Tabelle `ergebnisse_veraltet`
    ("066_messplan", _schritt_messplan),  # S-539
    ("067_ziel_vorgaenge", _schritt_tabellen),  # S-545: Tabelle `ziel_vorgaenge`
    ("068_pausen", _schritt_pausen),  # S-573: Tabelle `pausen`
    ("069_eskalationen", _schritt_eskalationen),  # S-574, S-598: `eskalationen`, `eskalation_empfaenger`, `eskalation_nachrichten`, `p2_fristen`
    ("070_plattformproben", _schritt_tabellen),  # S-577: Tabelle `plattformproben`, leer
    ("071_laufzeit_werkzeuge", _schritt_tabellen),  # S-594: Tabelle `laufzeit_werkzeuge`, leer
    ("072_diagnosepakete", _schritt_tabellen),  # S-597: Tabelle `diagnosepakete`, leer
    ("073_ziel_teilfreigaben", _schritt_tabellen),  # S-546: Tabelle `ziel_teilfreigaben`, leer
    ("074_einschub_features", _schritt_tabellen),  # S-657: Tabelle `einschub_features`; der Bestand bleibt ohne Zeile
    ("075_ticket_rechte", _schritt_tabellen),  # S-569: Tabelle `ticket_rechte`, leer: Jedes Recht an den Ticketverben ist aus
    ("076_adhoc_schalter", _schritt_tabellen),  # S-590: Tabelle `adhoc_schalter`, leer: Das Schließen über Werkzeug und Befehl ist aus
    ("077_zielmittel", _schritt_tabellen),  # S-455: Tabellen `zielmittel_schalter` und `zielmittel_bloecke`, leer; beide Schalter bleiben aus
    ("078_sperre_einspielen", _schritt_sperre_einspielen),  # S-719
    ("079_vollmacht_aussen", _schritt_tabellen),  # S-669: Tabelle `vollmacht_aussen_schalter`, leer: Außenschritte unter Vollmacht bleiben aus
    ("100_planfreigabe_b_schalter", _schritt_tabellen),  # S-487: Tabelle `planfreigabe_b_schalter`, leer: Option b der Planfreigabe ist aus
    # S-691: Tabellen `kriterien_k6_schalter` (leer: die Kriterienänderung nach k6 ist aus), `kriterium_k6_traeger`, `planpruefung_antraege` und
    # `planfreigabe_fortschreibungen`, alle leer
    ("101_kriterienaenderung", _schritt_tabellen),
    ("102_rollentrennung", _schritt_tabellen),  # S-693: Tabelle `k6_rechte_schalter`, leer: Epic durch den E-PO, Feature verwerfen und Rollentrennung sind aus
    # S-711: Tabellen `go_vorab_schalter` (leer: alle drei Schalter des Go vorab sind aus) und `go_vorab_bindungen` (leer: ein Go vorab aus dem Bestand hat keine
    # Bindung und gilt bei eingeschaltetem Schalter nicht, der Gründer setzt es neu)
    ("103_go_vorab_bindungen", _schritt_tabellen),
    ("104_stab_verben", _schritt_tabellen),  # S-725: Tabelle `stab_verb_schalter`, leer: die Verben rueckgabe, epic-anlegen und zweites-auge des Stabs sind aus
    # S-722: Tabellen `messakteur_schalter` (leer: alle vier Befugnisse des Messakteurs sind aus) und `aussen_zweck_aenderungen` (leer)
    ("105_messakteur_schalter", _schritt_tabellen),
    ("106_werkzeugschritt_schalter", _schritt_tabellen),  # S-723: Tabelle `werkzeugschritt_schalter`, leer: alle drei Werkzeugschritte des Architekten sind aus
    ("107_mandatsblock_schalter", _schritt_tabellen),  # S-479: Tabelle `mandatsblock_schalter`, leer: der Mandatsblock des Architekten ist aus und wird nicht gelesen
    ("120_bauend_fachreviewer", _schritt_bauend_fachreviewer),  # S-459: Besetzung der Story und Zielagent der Fortsetzung, leer
    ("121_hindernisse", _schritt_tabellen),  # S-467: Tabellen `hindernisse` und `entsperren_schalter`, leer: Das Entsperren ist aus
    ("122_besetzen_fortsetzen_schalter", _schritt_tabellen),  # S-459 (Nachbesserung, Befund 3): Tabelle `k9_schalter`, leer: story_besetzen und fortsetzen_k9 sind aus
    ("123_infra_vormerkungen", _schritt_tabellen),  # S-467 (Nachbesserung, Befund 1): Tabelle `infra_vormerkungen`, leer
    ("140_ziel_anhalten", _schritt_tabellen),  # S-456: Tabelle `ziel_anhalten_schalter`, leer; der Schalter bleibt aus. Die Lücke ab 77 ist gewollt (mehrere Spuren, Entscheidung des Gründers 03.12.)
    ("141_da_n", _schritt_tabellen),  # S-457: Tabelle `dauerauftrag_nachtbudget` (gegenstand, fenster, basiswert), leer; die Prüfung DA-n bleibt aus
    ("142_stufenplanung_schalter", _schritt_tabellen),  # S-564 (Rechte-Teil): Tabelle `p2_werkzeug_schalter`, leer: beide Werkzeuge von P2 sind aus
    ("143_konsequenzimpuls_schalter", _schritt_tabellen),  # S-582 (Rechte-Teil): Tabelle `konsequenzimpuls_schalter`, leer: niemand darf den Impuls geben
    ("144_stufenplanung_impuls_bestaetigung", _schritt_tabellen),  # S-564 (E2): Tabelle `p2_impuls_vorschlaege`, leer: der Impuls an ein Team gilt erst mit dem E-AM
    ("180_vollmacht_beleg", _schritt_tabellen),  # S-667: Tabellen `vollmacht_beleg_schalter` und `vollmacht_belege`, leer: Die zweite Stimme bleibt aus
    ("200_planpruefer_werkzeug", _schritt_tabellen),  # S-485 (Rechte-Teil): Tabelle `planpruefer_werkzeug_schalter`, leer: Werkzeuge und Weckweg des Planprüfers sind aus
    ("201_planprobelauf", _schritt_tabellen),  # S-1676: Tabellen `planproben`, `planprobe_pakete`, `planprobe_berichte`, `planprobe_buchungen`, leer
    ("210_planfreigabe_ruecknahme", _schritt_tabellen),  # E1-c2 (k11-33 Nr. 3): Tabelle `planfreigabe_ruecknahme_schalter`, leer: die Rücknahme des Architekten ist aus
    ("220_messlauf_herkunft", _schritt_messlauf_herkunft),  # S-740: `messlaeufe.rechner`, `image_digest`, `gestartet`, `gewartet_ms`; der Bestand bleibt leer
    ("230_messlauf_vergleich", _schritt_messlauf_vergleich),  # S-741: `messlaeufe.vergleich`, leer im Bestand: nur ein Vergleichslauf trägt `mac` oder `container`
    ("240_messlauf_stichprobe", _schritt_tabellen),  # S-748: Tabellen `messlauf_stichproben` und `messrechner_sperren`, leer
    ("250_story_spur", _schritt_story_spur),  # RS-12 (S-736): `eintraege.spur` und `spur_seq`, leer im Bestand
    ("260_messlauf_architektur", _schritt_messlauf_architektur),  # S-839: `messlaeufe.architektur`, leer im Bestand
    ("270_ausloeser_code", _schritt_ausloeser_code),  # S-1032: `laeufe.ausloeser_code`, leer im Bestand
    ("271_go_regeln", _schritt_go_regeln),  # S-1033: `go_pruefungen.regeln`, leer im Bestand
    ("272_merge_kurz", _schritt_tabellen),  # S-1397: Tabelle `merge_kurz`, leer
    ("280_bus_fortschritt", _schritt_bus_fortschritt),  # S-1477: Tabelle `bus_fortschritt` und Trigger
    ("281_anfrage_tickets", _schritt_tabellen),  # S-1494: Tabelle `anfrage_tickets`, leer; der Schalter `anfrage` in `ticket_rechte` ist aus
    ("282_anfrage_klassen", _schritt_tabellen),  # S-1498: Tabelle `anfrage_klassen`, leer
    ("283_anfrage_produkt", _schritt_anfrage_produkt),  # S-1652: Produkt am Anfrageticket, im Bestand `unklar`
    ("283_dienstleister", _schritt_tabellen),  # S-1495: Tabellen `dienstleister_sperren` und `dienstleister_kontakte`, leer
    ("284_dienstleister_teilauftraege", _schritt_tabellen),  # S-1500: Tabelle `dienstleister_teilauftraege`, leer
    ("284_planpruefung_gelesen", _schritt_tabellen),  # S-1673: Tabelle `planpruefung_gelesen`, leer
    ("285_anfrage_vertraulich", _schritt_tabellen),  # S-1501: Tabellen `anfrage_vertraulich` und `anfrage_entwuerfe`, leer
    ("286_adhoc_ersetzen", _schritt_tabellen),  # S-1664: `adhoc_ersetzen_schalter` (leer: aus), `adhoc_ersetzungen`, `adhoc_gelegenheiten`, leer
    ("286_anfrage_freigaben", _schritt_tabellen),  # S-1506: Tabelle `anfrage_freigaben`, leer: nichts ist freigegeben
    ("286_bus_fortschritt_feature", _schritt_bus_fortschritt_feature),  # S-1740: Fortschrittsmarke am Feature bei neuer und abgenommener Story
)


def _migrieren(db):
    """Führt jeden Schritt aus MIGRATIONEN aus, der in `migrationen` fehlt, und vermerkt ihn. Aufruf in einer Schreibtransaktion."""
    db.execute("CREATE TABLE IF NOT EXISTS migrationen (name TEXT PRIMARY KEY, ts TEXT NOT NULL)")
    if _stempel_zu_alt(db):
        # Ein alter Prozess hat den Stempel zurückgesetzt: Die Schritte laufen noch einmal; sie sind idempotent.
        db.execute("DELETE FROM migrationen")
    fertig = {z["name"] for z in db.execute("SELECT name FROM migrationen")}
    neu = set()
    for name, schritt in MIGRATIONEN:
        if name not in fertig:
            schritt(db, neu)
            db.execute("INSERT INTO migrationen (name, ts) VALUES (?, ?)", (name, jetzt_iso()))


def _stempel_zu_alt(db):
    """True, wenn der eingefrorene Stempel `PRAGMA user_version` einer bestehenden Datenbank unter USER_VERSION_ALT liegt (Bestand aus der Zeit der gemeinsamen Version)."""
    stempel = db.execute("PRAGMA user_version").fetchone()[0]
    return 0 < stempel < USER_VERSION_ALT


def _migrationen_offen(db):
    """True, wenn ein Schritt aus MIGRATIONEN noch nicht vermerkt ist oder der Stempel zu alt ist."""
    if _stempel_zu_alt(db):
        return True
    if db.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'migrationen'").fetchone() is None:
        return True
    return {n for n, _ in MIGRATIONEN} - {z["name"] for z in db.execute("SELECT name FROM migrationen")} != set()


# 0.16.6, OPL-51 (E-4): Modus je Status beim Einspielen. einheiten, impuls und alle übrigen behalten pflicht.
ABDECKUNG_UEBERGANG = {"teams": "hinweis", "vorlage": "hinweis", "beantragt": "hinweis", "freigegeben": "alt", "abgeschlossen": "alt"}


def _abdeckung_uebergang(db):
    """0.16.6, OPL-51 (E-4, Befunde 4 und 18): Übergang beim Einspielen von Schema 16, einmal beim Anlegen von `planungen.abdeckung`.
    - Modus je Status nach ABDECKUNG_UEBERGANG; teams, vorlage und beantragt bekommen hinweis (Gruender entscheidet mit Erteilen oder Impuls schnitt), freigegeben
      und abgeschlossen alt.
    - In Planungen im Status einheiten fällt die Fertig-Marke jeder Einheit, der ein Zielkriterium ohne Träger fehlt (`zielblick.einheit_luecken`). So
      weckt der Takt ihren E-PO mit den Lücken im Auftrag, statt dass sie erst am Antrag auffallen.
    - Je Planung eine Zeile in `abdeckung_migration`; den Nachweis `kern.abdeckung_migriert` schreibt der erste Takt (`abdeckung_migriert_nachweisen`).
    Ohne Planungen geschieht nichts. Eine frische Datenbank hat die Spalte aus SCHEMA und kommt nie hierher."""
    planungen = db.execute("SELECT id, status FROM planungen ORDER BY rowid").fetchall()
    if not planungen:
        return
    ts = jetzt_iso()
    for zeile in planungen:
        modus = ABDECKUNG_UEBERGANG.get(zeile["status"], "pflicht")
        db.execute("UPDATE planungen SET abdeckung = ? WHERE id = ?", (modus, zeile["id"]))
        marken = []
        if zeile["status"] == "einheiten":
            import zielblick  # spät: zielblick liest über planung, und beide importieren kern
            for marke in db.execute("SELECT bezug FROM planung_fertig WHERE planung = ? AND ebene = 'einheit' ORDER BY bezug", (zeile["id"],)).fetchall():
                if zielblick.einheit_luecken(db, zeile["id"], marke["bezug"]):
                    db.execute("DELETE FROM planung_fertig WHERE planung = ? AND ebene = 'einheit' AND bezug = ?", (zeile["id"], marke["bezug"]))
                    marken.append(marke["bezug"])
        db.execute("INSERT OR REPLACE INTO abdeckung_migration (planung, status, abdeckung, marken, ts, nachweis) VALUES (?, ?, ?, ?, ?, 0)",
                   (zeile["id"], zeile["status"], modus, json.dumps(marken), ts))


def abdeckung_migriert_nachweisen():
    """0.16.6, OPL-51 (Befund 18): Schreibt einmal den Nachweis `kern.abdeckung_migriert` mit der Liste aus `_abdeckung_uebergang`, im Kontext des Aufrufers
    (der Takt am Anfang jedes Durchgangs). Danach tragen die Zeilen die Nummer des Eintrags, ein zweiter Aufruf findet nichts. Liefert die Daten oder None.
    Teil B (Befund 13): In derselben Transaktion merkt er für jede Planung, die beim Einspielen freigegeben war und es noch ist, einen Zielblick mit Etappe
    `zielblick.EINSPIELEN` vor (`zielblick.vormerken`): Ihr Modus ist alt, ohne Zielblick bliebe eine Lücke bis zum Ende der laufenden Etappe still."""
    with lesen() as db:
        if db.execute("SELECT 1 FROM abdeckung_migration WHERE nachweis = 0 LIMIT 1").fetchone() is None:
            return None  # der Normalfall: keine Schreibtransaktion je Durchgang
    import zielblick  # spät wie in `_abdeckung_uebergang`
    with transaktion() as db:
        zeilen = db.execute("SELECT * FROM abdeckung_migration WHERE nachweis = 0 ORDER BY rowid").fetchall()
        if not zeilen:
            return None
        daten = {"schema": USER_VERSION_ALT, "planungen": [{"planung": z["planung"], "status": z["status"], "abdeckung": z["abdeckung"],
                                                          **({"marken_geloescht": json.loads(z["marken"])} if json.loads(z["marken"]) else {})} for z in zeilen]}
        eintrag = nachweis("kern.abdeckung_migriert", daten, db=db)
        db.execute("UPDATE abdeckung_migration SET nachweis = ? WHERE nachweis = 0", (eintrag["seq"],))
        for z in zeilen:  # 0.16.6, OPL-51 (Befund 13)
            if z["status"] == "freigegeben" and db.execute("SELECT 1 FROM planungen WHERE id = ? AND status = 'freigegeben'", (z["planung"],)).fetchone():
                zielblick.vormerken(db, z["planung"], zielblick.EINSPIELEN)
    return daten


# Korrektur 0.15.0 (abnahme-c-7): Stufe nur mit Trennzeichen danach (Doppelpunkt, Klammer, Gedankenstrich mit Leerraum dahinter, Textende), Leerraum davor
# erlaubt: „Muss: …“, „soll (misst …)“, „[Kann] …“, „Soll – …“. Nie „Soll-Ist-Vergleich …“ oder „Kann der Nutzer …“; das bleibt ohne Stufe.
STUFE_AM_ANFANG = re.compile(r"^\W*(muss|soll|kann)(?=\s*(?:[:(\[\])]|[-–—](?:\s|$)|$))", re.IGNORECASE)


def _stufe_nachtragen(db):
    """0.15.0, Baustein c: Stufe aus dem Textanfang (muss, soll, kann) für jede Zeile ohne Stufe. Läuft bei jedem Unterschied von user_version,
    auch rückwärts (`verbinden`), und ist deshalb idempotent: Eine gesetzte Stufe bleibt, eine Zeile ohne erkennbaren Anfang bleibt leer."""
    if "stufe" not in {z["name"] for z in db.execute("PRAGMA table_info(kriterien)")}:
        return
    for z in db.execute("SELECT rowid, messbar FROM kriterien WHERE stufe = ''").fetchall():
        treffer = STUFE_AM_ANFANG.match(z["messbar"] or "")
        if treffer:
            db.execute("UPDATE kriterien SET stufe = ? WHERE rowid = ?", (treffer.group(1).lower(), z["rowid"]))


# Korrektur 0.15.0 (abnahme-c-1, c-2): Wer ein Kriterium außen misst, aus Feld `misst` ODER Text. „Misst“ auch am Satzanfang, „vermisst“ nie.
MISST_GRUENDER_TEXT = re.compile(r"\b[Mm]isst\s+(?:Gruender)\b")
MISST_ARCHITEKT_TEXT = re.compile(r"\b[Mm]isst\s+der\s+Architekt\b")


def misst_aussen(kriterium):
    """Korrektur 0.15.0 (abnahme-c-1, c-2): Die eine Regel „misst außen“ für Abnahme (`backlog.abnahme_lage`), Planung (`planung._kriterien_messung`, daraus
    der Außenschritt der Art messung) und Mandat (`aussen._misst_gruender`). `kriterium` ist eine Zeile oder ein dict mit `messbar` und (wenn vorhanden) `misst`.
    Liefert 'Gruender', 'Architekt' oder ''. Gruender gewinnt, wenn Feld oder Text ihn nennen: Feld Architekt mit Text „misst Gruender“ misst Gruender, nicht der Architekt.
    S-445 (BF-342): Für den Architekten gilt das Feld vor dem Text. „misst der Architekt“ im Text zählt nur bei leerem Feld (Bestand); nennt das Feld einen
    anderen, misst dieser."""
    try:
        feld = (kriterium["misst"] or "").strip()
    except (KeyError, IndexError):
        feld = ""
    text = kriterium["messbar"] or ""
    if feld in ("Gruender", "Gruender") or MISST_GRUENDER_TEXT.search(text):
        return "Gruender"
    if feld == "Architekt" or (not feld and MISST_ARCHITEKT_TEXT.search(text)):
        return "Architekt"
    return ""


def po_misst(kriterium):
    """S-445: Misst der abnehmende PO (`backlog.abnehmen`, Story und Feature)? Nur, wenn niemand außen misst (`misst_aussen`) und das Feld `misst` leer ist
    (Bestand) oder T-PO nennt."""
    try:
        feld = (kriterium["misst"] or "").strip()
    except (KeyError, IndexError):
        feld = ""
    return not misst_aussen(kriterium) and feld in ("", "T-PO", "E-PO")  # S-529: E-PO steht nur an Feature-Kriterien (`backlog._messort`)


def plattform_zaehlt(kriterium):
    """S-445: Darf die Plattform eine Messvorschrift zählen (`zaehlung.nach_prueflauf`)? Wo der PO messen dürfte, den sie ersetzt, oder wo das Feld sie nennt."""
    try:
        feld = (kriterium["misst"] or "").strip()
    except (KeyError, IndexError):
        feld = ""
    return po_misst(kriterium) or (feld == "Plattform" and not misst_aussen(kriterium))


M17_ENDE = (0, 19, 0)
VERSION_FORM = re.compile(r"(\d+)\.(\d+)\.(\d+)(?:-\d+)?")


def m17_beendet(m=None):
    """S-529 (R-21): Ab Version 0.19.0 der Organisation endet die Emulationsregel M-17 (der Architekt trägt vor der Feature-Abnahme nie nicht_erfuellt ein). Eine
    unlesbare Version beendet sie nicht."""
    treffer = VERSION_FORM.fullmatch(str(((m or modell()).get("organisation") or {}).get("version", "")))
    return treffer is not None and tuple(int(t) for t in treffer.groups()) >= M17_ENDE


def messregeln_ein(m=None):
    """S-527 (R-7, R-8): Schalter `platforms.messregeln.ein`, den der Gründer setzt. Fehlt er, ist er aus. Ein unlesbarer Wert schaltet ein (fail closed)."""
    regel = ((m or modell()).get("platforms") or {}).get("messregeln")
    return regel is not None and not (isinstance(regel, dict) and regel.get("ein") is False)


def zahl_nur_messlauf(ts, m=None):
    """S-528 (R-17, T-74): Gilt für eine um `ts` gesetzte Fassung der Prüfart zahl an einer Story „Zahl nur mit Prüfskript“? Der Beginn steht in
    `platforms.zahl_nur_messlauf_ab` (Zeitpunkt, den der Gründer setzt); fehlt er, ist die Regel aus. Ältere Fassungen bleiben ausgenommen. Ein unlesbarer
    Wert gilt für alle (fail closed)."""
    ab = ((m or modell()).get("platforms") or {}).get("zahl_nur_messlauf_ab")
    if ab is None or ab == "":
        return False
    try:
        return zeit_lesen(ts) >= zeit_lesen(ab)
    except Verweigert:
        return True


def messwerkzeug_erlaubt(wer, werkzeug, m=None):
    """S-445: Steht `werkzeug` in den `werkzeuge` der Zeile `wer` in `platforms.messakteure`? Ohne gültige Zeile nein (fail closed)."""
    return werkzeug in messakteure(m).get(wer, {}).get("werkzeuge", [])


def messakteure(m=None):
    """S-445 (Z-38 A-k5): {wer: Zeile} aus `platforms.messakteure`. Fehlt der Abschnitt oder ist eine Zeile verformt, zählt sie nicht (fail closed)."""
    zeilen = (m or modell()).get("platforms", {}).get("messakteure")
    return {z["wer"]: z for z in (zeilen if isinstance(zeilen, list) else [])
            if isinstance(z, dict) and isinstance(z.get("wer"), str) and isinstance(z.get("werkzeuge"), list)}


# Korrektur 0.15.0 (betrieb-ad-1): Die letzten Tore (Regel fest in `platforms.arbeit`) gelten im Werkzeug, nicht nur in der Art, die der Takt startet.
# Checked by: `tor_modell_pruefen`; tests/test_tore_und_messungen.py.
TORE = ("aussen_pruefung", "fachreview", "feature_abnahme", "go_pruefung")


def lauf_daten(run):
    """`laufzeit/laeufe/<run>/prozess.json` des laufenden Laufs (vom Launcher vor dem ersten Werkzeugaufruf geschrieben, nur der Launcher schreibt dort):
    dict, None ohne Datei, {} unlesbar oder in fremder Form."""
    try:
        daten = json.loads((laufzeit() / "laeufe" / run / "prozess.json").read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    except (OSError, ValueError):
        return {}
    return daten if isinstance(daten, dict) else {}


def _lauf_gebucht(run):
    """Zeile des beendeten Laufs in `laeufe` als {agent, modell, art, modell_grund} oder None."""
    try:
        with lesen() as db:
            zeile = db.execute("SELECT agent, modell, art, modell_grund FROM laeufe WHERE run = ?", (run,)).fetchone()
    except Exception:  # Datenbank ohne Schema 14 oder nicht lesbar: fail-closed über den Aufrufer
        return None
    return {"agent": zeile["agent"], "modell": zeile["modell"], "art": zeile["art"] or "", "modell_grund": zeile["modell_grund"] or ""} if zeile else None


def tor_modell_pruefen(m, art):
    """Korrektur 0.15.0 (betrieb-ad-1): Ein Torwerkzeug (`TORE`: aussen_pruefung, fachreview_abgeben, abnehmen am Feature, go_pruefung_vermerken) prüft das
    Modell des aufrufenden Laufs. Liegt es im Rang (`profile.modell_rang`) unter dem Modell, das `platforms.arbeit` für die Art des Tors fest vorgibt,
    verweigert es `tor_in_falscher_art`: Dann läuft der Agent in einer anderen Art (etwa eingang oder sitzung_beitrag mit Sonnet) und hätte das Tor dort.
    - Geprüft werden Agenten und ihre Subagenten (`art_akteur` agent oder subagent, Teil über den MCP-Server): Ein Subagent läuft höchstens mit dem Modell
      seines Laufs (Guard), es ist die obere Grenze.
    - Menschen, Plattform und der Weg des Architekten (`architekt_auftrag`) sind nicht betroffen; interaktive Sitzungen (ohne `COASE_RUN`) auch nicht, sie
      laufen mit dem Modell der Rolle und Gruender am Terminal.
    - Ein Lauf mit Ersatz (`modell_grund` ersatz in prozess.json, `COASE_MODELL_ERSATZ`, steht in `launcher.lauf_angenommen`) geht: Der Ersatz gilt dann auch
      für jeden Lauf der Art des Tors (A3).
    - Fail-closed (`tor_ohne_modell`): prozess.json unlesbar, eines anderen Agenten, ohne Modell, Rang unbekannt, oder die Art des Tors steht nicht mit
      Regel fest in der Tabelle.
    - Ohne prozess.json (Lauf beendet) gilt die Zeile in `laeufe` (`_lauf_gebucht`); so prüft es auch Aufrufe, die erst am Ende eines Laufs ankommen.
    - Ohne Ordner `laufzeit/laeufe/<COASE_RUN>/` und ohne Zeile führt der Launcher den Lauf nicht (er legt ihn vor dem Start an und schreibt prozess.json vor dem ersten
      Werkzeugaufruf, nur er schreibt unter laufzeit/): kein Lauf der Firma, keine Prüfung. So bleiben die Aufrufe der Tests ohne Lauf. Ein Ordner ohne
      prozess.json (`launcher.aufraeumen` hat den Lauf als verwaist abgeräumt) ist fail-closed."""
    import profile  # spät: profile importiert kern nicht, kern profile nur hier
    k = kontext()
    if k["art_akteur"] not in ("agent", "subagent") or architekt_auftrag() or not k.get("lauf"):
        return
    daten = lauf_daten(k["lauf"])
    if not daten:
        gebucht = _lauf_gebucht(k["lauf"])  # Release-Nachweis 0.15.0: nach dem Ende des Laufs ist prozess.json weg, die Zeile in `laeufe` trägt Agent, Modell, Art
        if gebucht is not None:
            daten = gebucht
        elif daten is None and not (laufzeit() / "laeufe" / k["lauf"]).exists():
            return
        else:
            daten = {}
    zeile = next((z for z in (m.get("platforms", {}).get("arbeit") or []) if isinstance(z, dict) and z.get("id") == art), None)
    soll = zeile.get("modell") if zeile and zeile.get("regel") == "fest" else None
    ist = daten.get("modell")
    basis = {"tor": art, "lauf": k["lauf"], "lauf_art": daten.get("art") or "", "modell": ist if isinstance(ist, str) else "", "verlangt": soll or ""}
    if art not in TORE or soll is None or daten.get("agent") != k["agent"] or profile.modell_rang(ist) is None or profile.modell_rang(soll) is None:
        raise Verweigert("tor_ohne_modell", **basis, ersatz=f"im Lauf der Art {art} (der Takt startet sie)")
    if daten.get("modell_grund") == "ersatz":
        return
    if profile.modell_rang(ist) < profile.modell_rang(soll):
        raise Verweigert("tor_in_falscher_art", **basis, ersatz=f"im Lauf der Art {art} (der Takt startet sie)")


def art_nur_lesen_pruefen(werkzeug):
    """0.16.0, Baustein 2 (S3): Läuft der aufrufende Agent (oder sein Subagent) in einer Art aus `profile.NUR_LESEN_JE_ART` (Art aus prozess.json seines
    Laufs, wie `tor_modell_pruefen`), geht ein schreibendes Werkzeug nur, wenn die Art es nennt; sonst `art_nur_lesen`. Lesende Werkzeuge prüft
    `_ausfuehren_im_kontext` nicht. Menschen, Plattform, Sitzungen ohne Lauf und Läufe ohne prozess.json (Tests ohne Launcher) sind nicht betroffen.
    Checked by: diese Funktion (REFUSED `art_nur_lesen`); tests/test_systemblick.py (NurLesen)."""
    import profile  # spät, wie in `tor_modell_pruefen`
    k = kontext()
    if k["art_akteur"] not in ("agent", "subagent") or not k.get("lauf"):
        return
    art = (lauf_daten(k["lauf"]) or {}).get("art") or ""
    erlaubt = profile.NUR_LESEN_JE_ART.get(art)
    if erlaubt is not None and werkzeug not in erlaubt:
        raise Verweigert("art_nur_lesen", art=art, werkzeug=werkzeug, erlaubt=list(erlaubt))


def _zielbudgets_umziehen(db):
    """0.13.0, Block 7b: Zielbudgets ziehen aus `plaene` (Ebene ziel) nach `ziel_budgets`. Der Bestand gehört zur Planung, in der das Ziel zuletzt geplant war:
    die Zeile in `planung_ziele` (gleich in welchem Status), sonst die jüngste in `planung_ziele_verlauf`, sonst leer (nächste Planung). Danach steht in `plaene`
    keine Zeile der Ebene ziel mehr, ein zweiter Lauf findet nichts. Eine Zeile aus `plaene` ersetzt eine gleiche in `ziel_budgets`: Sie kann nur von einer
    älteren Version stammen, die nach einem Rückweg geschrieben hat."""
    for z in db.execute("SELECT bezug, topf, betrag_eur, gesetzt_von, ts FROM plaene WHERE ebene = 'ziel' ORDER BY bezug, topf").fetchall():
        zeile = (db.execute("SELECT planung FROM planung_ziele WHERE ziel = ?", (z["bezug"],)).fetchone()
                 or db.execute("SELECT planung FROM planung_ziele_verlauf WHERE ziel = ? ORDER BY ts DESC, rowid DESC LIMIT 1", (z["bezug"],)).fetchone())
        db.execute("INSERT OR REPLACE INTO ziel_budgets (ziel, planung, topf, betrag_eur, gesetzt_von, ts) VALUES (?, ?, ?, ?, ?, ?)",
                   (z["bezug"], zeile["planung"] if zeile else "", z["topf"], z["betrag_eur"], z["gesetzt_von"], z["ts"]))
    db.execute("DELETE FROM plaene WHERE ebene = 'ziel'")


def _planung_stempeln(db):
    """0.13.0, Block 7: Stempel der Planung im Bestand, nur für Einträge am Ende (abgenommen, verworfen) aus abgeschlossenen Planungen und nur, wenn eindeutig:
    eine Story über ihren Sprint; ein Feature, wenn jede eingeplante Story darunter so dieselbe Planung bekam; der Rest über das Ziel in `planung_ziele`.
    Was nicht am Ende ist, bleibt leer und folgt seinem Ziel (`planung.planung_von`), wie beim Nachplanen."""
    if not {"ebene", "parent", "status", "sprint"} <= {z["name"] for z in db.execute("PRAGMA table_info(eintraege)")}:
        return  # Sehr alter Bestand ohne diese Spalten (Version 1): dort gibt es keine Planung.
    fertig = {z["id"] for z in db.execute("SELECT id FROM planungen WHERE status = 'abgeschlossen'")}
    if not fertig:
        return
    for z in db.execute("SELECT e.id, s.planung FROM eintraege e JOIN sprints s ON s.id = e.sprint "
                        "WHERE e.ebene = 'story' AND e.planung = '' AND e.status IN ('abgenommen', 'verworfen')").fetchall():
        if z["planung"] in fertig:
            db.execute("UPDATE eintraege SET planung = ? WHERE id = ?", (z["planung"], z["id"]))
    for f in db.execute("SELECT id FROM eintraege WHERE ebene = 'feature' AND planung = '' AND status IN ('abgenommen', 'verworfen')").fetchall():
        stempel = {z["planung"] for z in db.execute("SELECT planung FROM eintraege WHERE parent = ? AND ebene = 'story' AND COALESCE(sprint, '') != ''", (f["id"],))}
        if len(stempel) == 1 and "" not in stempel:
            db.execute("UPDATE eintraege SET planung = ? WHERE id = ?", (stempel.pop(), f["id"]))
    for z in db.execute("SELECT ziel, planung FROM planung_ziele ORDER BY ziel").fetchall():
        if z["planung"] in fertig:
            db.execute(f"UPDATE eintraege SET planung = ? WHERE planung = '' AND status IN ('abgenommen', 'verworfen') AND id IN ({NACHFAHREN_SQL})",
                       (z["planung"], z["ziel"]))


def _wal(db, sekunden=30):
    """WAL einschalten. Das Umschalten wartet nicht über busy_timeout: Starten mehrere Prozesse auf einer neuen Datenbank, kommt sonst „database is locked“."""
    ende = time.monotonic() + sekunden
    while True:
        try:
            if str(db.execute("PRAGMA journal_mode").fetchone()[0]).lower() != "wal":
                db.execute("PRAGMA journal_mode=WAL")
            return
        except sqlite3.OperationalError as fehler:
            if "locked" not in str(fehler) and "busy" not in str(fehler) or time.monotonic() > ende:
                raise
            time.sleep(0.05)


def _code_fremd():
    """S-1680: True, wenn die Firma ein installiertes Gerüst hat (`geruest/plattformen/kern.py`) und dieser Code nicht diese Datei ist. Verglichen wird die
    Datei selbst (`samefile`, auch über Verknüpfungen); ist sie nicht vergleichbar, gilt der Code als fremd (fail closed). Ohne installiertes Gerüst (Tests,
    Probefirma ohne Gerüst, Kopie nur der Datenbank) gibt es nichts, wovon der Code abweichen könnte."""
    installiert = geruest() / "plattformen" / "kern.py"
    if not installiert.is_file():
        return False
    try:
        return not os.path.samefile(__file__, installiert)
    except OSError:
        return True


def _herkunft_pruefen(db):
    """S-1680: Eine Datenbank mit Bestand stellt nur der Code aus dem installierten Gerüst um. Fremder Code verweigert `umstellen_fremder_code`, bevor er
    schreibt, auch den Journalmodus nicht. Eine leere Datenbank (keine Tabelle) hat keinen Bestand; sie darf auch anderer Code anlegen (etwa die Tests des
    Bootstraps). Checked by: tests/test_umstellen_herkunft.py."""
    if not _code_fremd():
        return
    if db.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' LIMIT 1").fetchone() is None:
        return
    if _migrationen_offen(db):
        raise Verweigert("umstellen_fremder_code",
                         ersatz="Die Datenbank ist nicht umgestellt; das tut nur der Code aus dem installierten Gerüst der Firma (./firma).")


def verbinden():
    """Öffnet die Datenbank im WAL-Modus. isolation_level=None: Transaktionen laufen explizit. In einer Probe (S-501) wird weder angelegt noch umgestellt.
    Fremder Code stellt eine Datenbank nicht um (S-1680, `_herkunft_pruefen`)."""
    if probe_aktiv():
        return _verbinden_probe()
    laufzeit().mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(db_pfad(), timeout=30, isolation_level=None)
    try:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA busy_timeout=30000")
        _herkunft_pruefen(db)
    except BaseException:
        db.close()
        raise
    _wal(db)
    if _migrationen_offen(db):
        db.execute("BEGIN IMMEDIATE")
        beginn = _sperruhr()
        try:
            if _migrationen_offen(db):  # Ein anderer Prozess war schneller.
                _migrieren(db)
                db.execute(f"PRAGMA user_version={USER_VERSION_ALT}")
            db.execute("COMMIT")
        except BaseException:
            db.execute("ROLLBACK")
            raise
        finally:
            _lange_transaktion_merken(_sperruhr() - beginn)  # S-1784: nach COMMIT oder ROLLBACK, die Sperre ist frei
    return db


def _verbinden_probe():
    """S-501: Fehlt die Datenbank oder steht ein Schritt aus MIGRATIONEN aus, verweigert die Probe (`probe_schreibt`), auch jeder lesende Aufruf und die Zeile der
    Weigerung: Umstellen hieße schreiben, und auf altem Schema läse neuer Code falsch."""
    if not db_pfad().is_file():
        raise Verweigert("probe_schreibt", ersatz="Die Datenbank fehlt; eine Probe legt sie nicht an.")
    db = sqlite3.connect(db_pfad(), timeout=30, isolation_level=None)
    try:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA busy_timeout=30000")
        if _migrationen_offen(db):
            raise Verweigert("probe_schreibt", ersatz="Die Datenbank ist nicht umgestellt; eine Probe stellt sie nicht um.")
    except BaseException:
        db.close()
        raise
    return db


# --- S-501 (Z-39 B-k1, RN-9): Probeaufruf ----------------------------------------------
# Ein Probeaufruf prüft ein Verb und darf nichts schreiben. Wer probt, sagt es: mit `probe()` im Prozess oder mit der Variable PROBE_VARIABLE (jeder nicht leere
# Wert). Dann verweigert die Plattform `probe_schreibt` an drei Stellen: ein Werkzeug, das nicht als lesend eingetragen ist, vor seiner ersten Zeile
# (`_ausfuehren_im_kontext`), ein Befehl der CLI außerhalb ihrer lesenden (`cli.main`), und jede Schreibtransaktion, gleich wer sie öffnet. Geschrieben wird nur
# die Zeile der Weigerung in der Kette, und auch sie nur, wenn die Datenbank schon umgestellt ist (`_verbinden_probe`). Die Probe nimmt Rechte weg
# und gibt keine; es gibt keinen Schalter, der aus einer Probe heraus schreibt.
# Die Probeliste der Live-Probe (`handlung_weg.PROBEN`) ist kein Probeaufruf in diesem Sinn: Sie geht den echten Weg und endet an ihrem eigenen Grund.
# Grenze: Ein Agent kann über MCP keine Probe erklären. Der Launcher reicht PROBE_VARIABLE nicht weiter, kein Werkzeug hat ein Argument dafür (ein unbekanntes
# verweigert `mcp_stdio` als `parameter_unbekannt`, auch dann läuft nichts). Im Betrieb wirkt die Regel an der CLI und für Aufrufe im selben Prozess.
# Checked by: tests/test_b_k1_ablaufgraph.py (Probeaufruf).
PROBE_VARIABLE = "COASE_PROBE"
_PROBE = contextvars.ContextVar("coase_probe", default=False)


def probe_aktiv():
    return _PROBE.get() or bool(os.environ.get(PROBE_VARIABLE))


@contextmanager
def probe():
    marke = _PROBE.set(True)
    try:
        yield
    finally:
        _PROBE.reset(marke)


@contextmanager
def transaktion():
    """Schreibtransaktion. BEGIN IMMEDIATE ist zugleich die prozessübergreifende Sperre für die Nachweiskette. S-501: in einer Probe verweigert."""
    if probe_aktiv():
        raise Verweigert("probe_schreibt")
    with _schreiben() as db:
        yield db


@contextmanager
def _schreiben():
    """Nur für `transaktion` und für die Zeile der Weigerung (`nachweis`).
    O175 (OPL-175, k1): Die Reihenfolge „Datei vor DB“ bleibt (`_eintrag_schreiben`). Hat diese Transaktion Zeilen an die Kette gehängt und wird sie dann
    zurückgerollt (Fehler im Block, auch nach dem Nachweis) oder scheitert ihr COMMIT, hängt `_ausgleich_nachholen` danach die Ausgleichszeile REVERTED an."""
    db = verbinden()
    _SCHREIBEND[id(db)] = None
    _TRANSAKTION[id(db)] = _neue_transaktion()  # O175r (k2): Kennung des Schreibvorgangs in `wie.transaktion` jeder Zeile dieser Transaktion
    beginn = ende = None
    try:
        db.execute("BEGIN IMMEDIATE")
        beginn = _sperruhr()  # S-1784: ab hier hält diese Verbindung die Schreibsperre
        try:
            yield db
        except BaseException:
            try:
                db.execute("ROLLBACK")
                ende = _sperruhr()  # S-1784: Der Ausgleich danach ist eine eigene Transaktion und zählt nicht zu dieser
            finally:
                _nach_ruecknahme(db)
            raise
        try:
            db.execute("COMMIT")
        except BaseException:
            try:  # O175: Ein gescheitertes COMMIT kann die Transaktion offen lassen (etwa SQLITE_BUSY); dann zurückrollen, sonst ist sie schon weg.
                db.execute("ROLLBACK")
            except sqlite3.Error:
                pass
            ende = _sperruhr()
            _nach_ruecknahme(db)
            raise
        ende = _sperruhr()
    finally:
        _SCHREIBEND.pop(id(db), None)
        _TRANSAKTION.pop(id(db), None)
        db.close()  # die Sperre ist frei, erst danach wird protokolliert
        if beginn is not None:
            _lange_transaktion_merken((_sperruhr() if ende is None else ende) - beginn)


# S-1784: Schreibtransaktionen über dieser Dauer stehen mit Zeitpunkt, Dauer und Aufrufstelle in `laufzeit/lange_transaktionen.jsonl`.
# Alle vier Stellen, die die Schreibsperre der Firmendatenbank nehmen, messen: `_schreiben`, `_ausgleich_nachholen`, die Umstellung in `verbinden`, `_luecke_offen`.
_sperruhr = time.monotonic  # eigener Name, damit ein Test nur diese Uhr stellt
LANGE_TRANSAKTION_S = 10
LANGE_TRANSAKTIONEN = "lange_transaktionen.jsonl"


def _lange_transaktion_merken(dauer):
    """Nur Modul und Funktion der Aufrufstelle, nie Argumente, Werte oder Texte. Ein Fehler beim Schreiben verdeckt nichts."""
    if dauer <= LANGE_TRANSAKTION_S:
        return
    rahmen, aufruf = sys._getframe(1), []
    while rahmen is not None and len(aufruf) < 3:
        datei = Path(rahmen.f_code.co_filename)
        if datei.stem != "contextlib" and rahmen.f_code.co_name not in ("_lange_transaktion_merken", "_schreiben", "transaktion"):
            aufruf.append(f"{datei.stem}.{rahmen.f_code.co_name}")
        rahmen = rahmen.f_back
    try:
        with open(laufzeit() / LANGE_TRANSAKTIONEN, "a", encoding="utf-8") as datei:
            datei.write(json.dumps({"zeit": jetzt_iso(), "dauer_s": round(dauer, 1), "aufruf": " < ".join(aufruf)}) + "\n")
    except OSError:
        traceback.print_exc(file=sys.stderr)


# S-1784: Ein Vorlauf auf einer Kopie der Datenbank schreibt nichts an die Nachweiskette.
_OHNE_KETTE = contextvars.ContextVar("ohne_kette", default=False)


@contextmanager
def ohne_kette():
    """Nur für das Vorrechnen auf einer Kopie im Speicher (`integration.ohne_git_buchen`): `nachweis` liefert eine leere Zeile und schreibt nichts."""
    marke = _OHNE_KETTE.set(True)
    try:
        yield
    finally:
        _OHNE_KETTE.reset(marke)


# O175 (OPL-175): Je offener Schreibtransaktion aus `_schreiben` die kleinste seq, die sie an die Kette gehängt hat, None ohne Zeile (Schlüssel `id` der
# Verbindung). Nur solange `_schreiben` läuft; eine Verbindung, die hier nicht steht, gleicht nie aus (sie hält die Schreibsperre nicht sicher).
_SCHREIBEND = {}
# O175r (k2): Je offener Schreibtransaktion aus `_schreiben` (und je Transaktion des Ausgleichs) ihre Kennung, Schlüssel `id` der Verbindung. Jede Zeile, die
# sie anhängt, trägt sie in `wie.transaktion`; Zeilen davor und Zeilen aus einer Verbindung ohne Eintrag (etwa `verbinden` mit eigenem BEGIN) tragen keine.
_TRANSAKTION = {}


def _neue_transaktion():
    return uuid.uuid4().hex[:16]


def _nach_ruecknahme(db):
    """O175 (k1): Nach ROLLBACK oder gescheitertem COMMIT einer Transaktion aus `_schreiben`, die Zeilen angehängt hat, die Ausgleichszeile nachholen."""
    ab = _SCHREIBEND.pop(id(db), None)
    if ab is not None:
        _ausgleich_nachholen(ab)


@contextmanager
def lesen():
    db = verbinden()
    try:
        if probe_aktiv():  # S-501: Auch außerhalb einer Transaktion schreibt eine Probe nichts
            db.execute("PRAGMA query_only = ON")
        yield db
    finally:
        db.close()


def neue_id(db, praefix):
    db.execute(
        "INSERT INTO zaehler (name, wert) VALUES (?, 1) ON CONFLICT (name) DO UPDATE SET wert = wert + 1",
        (praefix,),
    )
    wert = db.execute("SELECT wert FROM zaehler WHERE name = ?", (praefix,)).fetchone()[0]
    return f"{praefix}-{wert}"


def naechster_tag(zeit):
    """Beginn des Kalendertags (UTC) nach `zeit` als Text."""
    return (zeit_lesen(zeit) + timedelta(days=1)).strftime("%Y-%m-%dT00:00:00+00:00")


def zeilen(cursor):
    return [dict(zeile) for zeile in cursor.fetchall()]


# --- Nachweiskette -------------------------------------------------------

def _hash_von(eintrag):
    roh = json.dumps(eintrag, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(roh.encode("utf-8")).hexdigest()


def _letzter_eintrag():
    """Liest die letzte Zeile der Kette von hinten, ohne die ganze Datei zu laden."""
    pfad = nachweis_pfad()
    if not pfad.exists() or pfad.stat().st_size == 0:
        return None
    with open(pfad, "rb") as datei:
        datei.seek(0, os.SEEK_END)
        position = datei.tell()
        rest = b""
        while position > 0:
            schritt = min(65536, position)
            position -= schritt
            datei.seek(position)
            rest = datei.read(schritt) + rest
            zeilen_roh = rest.rstrip(b"\n").split(b"\n")
            if len(zeilen_roh) > 1 or position == 0:
                return json.loads(zeilen_roh[-1].decode("utf-8"))
    return None


def _akteur_felder(k, akteur):
    """(agent, art_akteur, fuer, beleg) eines Eintrags. `akteur` nennt, in wessen Namen der Kontext schreibt: ein fester Plattformname oder der Agent eines Laufs.
    Ein Mensch, den dieser Kontext nicht geprüft hat (`mensch_pruefen`), wird nie Akteur: Er steht in `fuer`, Akteur bleibt, wer schreibt (Takt für Gruender)."""
    if not akteur or akteur == k["agent"]:
        return k["agent"], k["art_akteur"], k["fuer"], k["beleg"]
    if akteur.startswith("mensch:"):
        if k["mensch"] == akteur:
            return akteur, "mensch", "", "tty"
        return k["agent"], k["art_akteur"], akteur, k["beleg"]
    if akteur == ARBEITSPLATZ_NAME:  # S-441: kein Agent eines Laufs; die Identität prüft aussen.py an der Signatur
        return akteur, "plattform", k["agent"], k["beleg"]
    if akteur in PLATTFORM_IDENTITAETEN:
        return akteur, "plattform", k["fuer"] if k["agent"] == "cli" else k["agent"], k["beleg"]
    # Im Namen eines Agenten schreiben nur Plattformprozesse (Launcher: Ergebnis seines Laufs; Sitzung: sein Beitrag; Takt: verwaister Lauf): belegt durch den
    # Launcher, `fuer` ist der Auftraggeber des Prozesses (beim Launcher der Starter), sonst der Prozess selbst. `wie.prozess` nennt, wer schrieb.
    if k["art_akteur"] == "plattform":
        return akteur, "agent", k["fuer"] or k["agent"], "launcher"
    return akteur, "agent", k["agent"], k["beleg"]


def _eintrag_bauen(letzter, k, art, daten, ergebnis, akteur, freigabe_art="", transaktion=""):
    """Eintragsfassung 2. Die Felder der Fassung 1 bleiben, wie sie sind (`agent`, `run`, `instanz`, `art`, `ergebnis`, `daten`); `run` ist weiter die Umgebung des
    Schreibers, der betroffene Lauf steht in `wie.lauf`. `auftrag` ist die Grundlage der Handlung auf dem Weg des Architekten (Teil K2: Dauerauftrag oder Gruenders
    Wort im Chat), sonst leer. `teil` (Subagent) und `detail` (Verweis auf Detaildaten) kommen aus dem Kontext (Teil K3). O175r (k2): `transaktion` ist die
    Kennung des Schreibvorgangs (`_TRANSAKTION`), dann steht sie in `wie.transaktion`; ohne Kennung fehlt das Feld wie bis O175."""
    agent, art_akteur, fuer, beleg = _akteur_felder(k, akteur)
    if ergebnis == "REFUSED":  # S-446 (Z-38 A-k5): feste Daten jeder Weigerung; gleichnamige Angaben des Aufrufers zählen nicht
        daten = {**(daten or {}), "handlung": art, "freigabe_art": freigabe_art}
    hinweise = _WIE.get() or {}
    wie = {"prozess": k["prozess"], "lauf": hinweise.get("lauf") or k["lauf"], "sitzung": hinweise.get("sitzung") or k["sitzung"], "aufruf": hinweise.get("aufruf") or aufruf_kennung(),
           "pid": os.getpid()}
    wie["weg"] = weg_aus_kontext(k)  # VZ-1a (kc): Jede Handlung trägt ihren Weg, auch ohne Freigabe
    if k.get("dauerwort"):  # U17s (k3): eine Handlung auf Gruenders stehendes Wort (Vereinbarungen 8.4), nicht auf sein Wort im Einzelfall
        wie["beleg"] = k["dauerwort"]
    if hinweise.get("werkzeug"):
        wie["werkzeug"] = hinweise["werkzeug"]
    else:
        wie["befehl"] = hinweise.get("befehl") or (_EINSTIEG.get() or {}).get("befehl") or art
    if transaktion:
        wie["transaktion"] = str(transaktion)[:64]
    eintrag = {
        "seq": letzter["seq"] + 1 if letzter else 1,
        "ts": jetzt_iso(),
        "agent": agent,
        "run": os.environ.get("COASE_RUN", ""),
        "instanz": os.environ.get("COASE_INSTANZ", ""),
        "art": art,
        "ergebnis": ergebnis,
        "daten": daten or {},
        "vorher": letzter["hash"] if letzter else GENESIS,
        "v": 2,
        "art_akteur": art_akteur,
        "teil": (k.get("teil") or "") if agent == k["agent"] else "",  # K3: Teil-Identität eines Subagenten, `<agent_type>:<agent_id>` (`detail.kontext_mit_teil`)
        "fuer": fuer,
        "herkunft": k["herkunft"],
        "wie": wie,
        "beleg": beleg,
        "auftrag": dict(k["auftrag"]) if k.get("auftrag") else "",
        "detail": k.get("detail") or "",  # K3: Verweis `<Tag>#<tool_use_id>` auf den Detailsatz (`detail.verweis`)
    }
    eintrag["hash"] = _hash_von(eintrag)
    return eintrag


def _eintrag_schreiben(db, eintrag):
    """Erst die Zeile in der Datei (fsync), dann der Kopf in der Transaktion `db`: keine Wirkung in der DB ohne Nachweis. O175: Die Zeile zählt für den
    Ausgleich der Transaktion (`_SCHREIBEND`), sobald sie in der Datei steht."""
    _zeile_anhaengen(eintrag)
    _angehaengt(db, eintrag)
    _kopf_setzen(db, eintrag)


def _angehaengt(db, eintrag):
    """O175: merkt für eine Transaktion aus `_schreiben` die kleinste seq, die sie angehängt hat (Grenze für den Ausgleich nach der Rücknahme)."""
    if id(db) in _SCHREIBEND and isinstance(eintrag.get("seq"), int):
        ab = _SCHREIBEND[id(db)]
        _SCHREIBEND[id(db)] = eintrag["seq"] if ab is None else min(ab, eintrag["seq"])


def _zeile_anhaengen(eintrag):
    zeile = json.dumps(eintrag, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n"
    with open(nachweis_pfad(), "ab") as datei:
        datei.write(zeile.encode("utf-8"))
        datei.flush()
        os.fsync(datei.fileno())


def _kopf_setzen(db, eintrag):
    db.execute(
        "INSERT INTO nachweis_kopf (id, seq, hash) VALUES (1, ?, ?) ON CONFLICT (id) DO UPDATE SET seq = excluded.seq, hash = excluded.hash",
        (eintrag["seq"], eintrag["hash"]),
    )


# --- O175 (OPL-175, BEFUND-O168s): Ausgleichszeile REVERTED ---------------------------------------------------------------------------------------------
# `_eintrag_schreiben` hängt die Zeile an (fsync), bevor UPDATE `nachweis_kopf` und COMMIT laufen. Scheitert danach die Transaktion (ROLLBACK nach einem Fehler
# im Block oder gescheitertes COMMIT), steht die Zeile in der Kette, ihre Wirkung und der Kopf aber nicht. Die Reihenfolge bleibt (keine DB-Wirkung ohne
# Nachweis, Richtung Architekt); statt die Zeile zu entfernen (append-only), hängt der Kern eine Ausgleichszeile an: Art AUSGLEICH_ART, Ergebnis AUSGLEICH,
# Akteur `kern` für den, der handelte, `daten.zurueckgenommen` = [{seq, hash, art, ergebnis}] der Zeilen ohne Commit, `daten.kopf` = seq des Kopfs davor.
# Zentral, nicht je Verb: (a) `_schreiben` holt den Ausgleich nach jeder Rücknahme einer Transaktion nach, die Zeilen angehängt hat (`_ausgleich_nachholen`,
# eigene Transaktion); (b) jeder Nachweis in einer Transaktion aus `_schreiben` gleicht vorher unter der Schreibsperre aus, was noch offen ist (`_nachweis_schreiben`),
# auch die Zeile eines abgebrochenen Prozesses. Woran: Unter der Sperre (BEGIN IMMEDIATE) liegt der Kopf genau dann hinter der Datei, wenn Zeilen angehängt und
# nie committet wurden. Steht der Kopf auf der letzten Zeile (das COMMIT wirkte doch), wird nichts ausgeglichen.
# Fail-closed (k5): Scheitert auch die Ausgleichszeile, bleibt die Lücke (Kopf hinter der Datei); jeder weitere Nachweis versucht zuerst den Ausgleich und
# schreibt ohne ihn nichts, eine spätere Zeile schließt die Lücke also nie still. `kette_pruefen` meldet sie (LUECKE_FEHLER).
# Lesen (k3): Eine zurückgenommene Zeile ist keine wirksame Entscheidung (`zurueckgenommen`, `wirksame_nachweise`, `nachweis_zeile`, `_sitzung_gebucht`).
# Checked by: tests/test_o175_ausgleich.py.
AUSGLEICH = "REVERTED"
AUSGLEICH_ART = "kern.ausgleich"
AUSGLEICH_AKTEUR = "kern"
LUECKE_FEHLER = "kette länger als kopf: zeile ohne commit und ohne ausgleich"
# --- O175r (Befund medium zu einspielen.py:976): Schranke für den automatischen Ausgleich ----------------------------------------------------------------
# Am Kopf allein ist eine Zeile ohne Commit nicht von einer committeten Zeile zu unterscheiden, deren Kopf eine ältere DB trägt (Sicherung von Hand oder per
# Skript zurückgespielt). Ohne Schranke schrieb der nächste Nachweis REVERTED für alles seit der Sicherung, und `kette_pruefen` meldete ok. Darum gleicht der
# Kern nur die Zeilen genau EINES ausstehenden Schreibvorgangs aus: alle mit derselben `wie.transaktion` (gesetzt in jeder Transaktion aus `_schreiben` und
# des Ausgleichs, `_TRANSAKTION`), ohne Kennung (Zeilen von vor O175r oder aus einer Verbindung mit eigenem BEGIN, etwa ein hart beendeter Prozess) alle aus
# demselben Prozess (`wie.pid`, ohne pid ist jede Zeile ein eigener Schreibvorgang). Eine Ausgleichszeile in der Lücke zählt als Schreibvorgang ihrer
# Transaktion und trägt die Zeilen, auf die sie verweist (sie müssen selbst hinter dem Kopf stehen). Dazu höchstens AUSGLEICH_HOECHSTENS Zeilen.
# (Stand O175s: Eine hängende Ausgleichszeile zählt nicht mehr als Schreibvorgang. Stand O175u: Verbund über Transaktionen, siehe unten bei O175u.)
# Sonst LUECKE: kein Ausgleich, keine Zeile (auch keine REFUSED-Zeile, wie U2: jeder Nachweis versucht zuerst den Ausgleich), Weigerung mit der seq-Spanne.
# Die Reparatur ist ein bewusster Schritt (SCHNITTSTELLEN O175r, OFFEN O175r). Checked by: tests/test_o175_ausgleich.py (O175rSchranke).
LUECKE = "kette_luecke"
# Obergrenze der Zeilen des ursprünglichen Vorgangs. Ein Verb schreibt in einer Transaktion seinen Nachweis, dazu höchstens den Grenzeintrag (einmal je Kette)
# und die Ausgleichszeile davor; Verben mit mehreren Nachweisen in einer Transaktion (etwa je betroffenem Eintrag) bleiben im Bereich weniger Dutzend. Gemessen
# ist die größte Zahl nicht (OFFEN O175r-2); 256 liegt weit über jedem gelesenen Verb und weit unter dem, was seit einer Sicherung zusammenkommt. Die eigentliche
# Schranke ist die Kennung des Schreibvorgangs, die Zahl begrenzt nur Zeilen ohne Kennung aus einem langlebigen Prozess.
# O175u (k2): Gezählt werden nur die echten Zeilen der Schlüssel ohne eigene Ausgleichszeile in der Lücke (`_verbund`, `ursprung`). Grund: Bei anhaltendem
# Fehler gleicht jeder weitere Verb-Aufruf zuerst vorab aus (Ausgleichszeile in seiner Transaktion) und hängt dann seinen Nachweis und seine REFUSED-Zeile an;
# all das liegt in derselben Komponente. Zählte die Grenze diese Folgezeilen mit, wäre die Kette nach rund 128 gescheiterten Aufrufen dauerhaft gesperrt,
# auch nach behobener Ursache. Folgetransaktionen belegen mit ihrer Ausgleichszeile selbst, dass sie die Lücke als nicht committet gesehen haben.
AUSGLEICH_HOECHSTENS = 256
# --- O175s (Befund medium zu kern.py:2184/2196): hängende Ausgleichszeilen sperren die Kette nicht --------------------------------------------------------
# Scheitert der Ausgleich selbst (DB busy oder I/O länger als ein paar ms), steht seine Zeile ohne Commit in der Lücke. Eine Ausgleichszeile in der Lücke ist
# „hängend“, wenn jeder ihrer Verweise eine frühere Zeile derselben Lücke mit genau diesem Hash nennt (auch eine andere hängende Ausgleichszeile); sonst ist
# sie fremd (Verweis auf eine committete Zeile vor dem Kopf, falscher Hash, ohne Verweis) → `kette_luecke`. Der neue Ausgleich nimmt die echten Zeilen in
# `daten.zurueckgenommen` zurück und nennt die hängenden Ausgleichszeilen in `daten.AUSGLEICH_HAENGEND` (append-only, `kette_pruefen` prüft beide Listen).
# --- O175u (Befunde medium zu kern.py:2220/2221, low zu kern.py:2158): Verbund über Transaktionen statt Zählung je Zeile ----------------------------------
# Ein Ausgleich gehört per Definition zum Vorgang, den er ausgleicht. `_verbund` verbindet den Schlüssel jeder Ausgleichszeile mit den Schlüsseln der Zeilen,
# auf die sie verweist; alle Zeilen eines Schlüssels gehören zusammen. Ein Schreibvorgang ist eine Zusammenhangskomponente mit mindestens einer echten Zeile.
# Genau eine Komponente (sie enthält dann alle Zeilen der Lücke) → ausgleichen; mehr als eine, eine Komponente nur aus Ausgleichszeilen oder eine fremde
# Ausgleichszeile → `kette_luecke`. So zählen auch die eigenen Zeilen einer Transaktion, die vorab ausgeglichen hat und dann zurückgerollt wurde (Befund 1),
# und die REFUSED-Zeile neben einer Ausgleichszeile (Befund 2) zum einen Vorgang.
# Die Grenze für hängende Ausgleichszeilen (O175s: 16) entfällt (Entscheidung Architekt): Sie liegen alle in der einen Komponente, eine Zahl ohne fachlichen
# Grund erzeugte nur neue Randfälle. Die Begründung „höchstens zwei je Aufruf“ stimmte auch nicht: Ein gescheiterter Verb-Aufruf hinterlässt bis zu drei (nach
# dem ROLLBACK des Verbs, vorab in der REFUSED-Transaktion, nach deren ROLLBACK).
AUSGLEICH_HAENGEND = "ausgleiche"
# --- O175t (k1): Jede automatisch geschriebene Ausgleichszeile ist als solche erkennbar ----------------------------------------------------------------
# `daten.grund` = AUSGLEICH_GRUND, dazu der ausgeglichene Schreibvorgang (`_schreibvorgang`): `daten.transaktion` (dessen `wie.transaktion`) bzw. ohne
# Kennung `daten.pid` (dessen `wie.pid`); ohne beides (Zeilen ohne `wie.pid`) keines der zwei Felder (OFFEN O175t-1). `zurueckgenommen`, `kopf` und
# `ausgleiche` bleiben unverändert. Alle Wege (`_ausgleich_nachholen`, Ausgleich vor dem Nachweis) schreiben über `_luecke_ausgleichen`.
# O175u (k4): Tragen die echten Zeilen der Komponente mehrere Schlüssel, stehen ALLE in Listen (`daten.transaktion`, `daten.pid`, je nur wenn vorhanden),
# nach seq der ersten Zeile; bei genau einem Schlüssel bleibt der Einzelwert wie O175t.
AUSGLEICH_GRUND = "ausgleich_automatisch"
LUECKE_ERSATZ = ("Kein automatischer Ausgleich: Die Zeilen hinter dem Kopf stammen nicht aus genau einem ausstehenden Schreibvorgang (etwa eine ältere "
                 "Datenbank neben der Kette). Reparatur ist ein bewusster Schritt des Architekten mit Gruender (SCHNITTSTELLEN O175r); bis dahin schreibt kein Nachweis")


def _ausgleich_bezug(eintrag):
    """Die Verweise einer Ausgleichszeile als Liste von {seq, hash, …}; [] bei jeder anderen Zeile oder fremder Form. O175s: dazu die Verweise auf hängende
    Ausgleichszeilen (`daten.AUSGLEICH_HAENGEND`)."""
    return _ausgleich_liste(eintrag, "zurueckgenommen") + _ausgleich_liste(eintrag, AUSGLEICH_HAENGEND)


def _ausgleich_liste(eintrag, feld):
    """Die Verweise einer Ausgleichszeile aus `daten[feld]`; [] bei jeder anderen Zeile oder fremder Form."""
    if not isinstance(eintrag, dict) or eintrag.get("ergebnis") != AUSGLEICH:
        return []
    bezug = (eintrag.get("daten") or {}).get(feld) if isinstance(eintrag.get("daten"), dict) else None
    return [z for z in bezug if isinstance(z, dict)] if isinstance(bezug, list) else []


def _haengend(eintrag, luecke):
    """O175s (k1): Ist die Ausgleichszeile `eintrag` in der Lücke hängend? Ja, wenn sie Verweise in `zurueckgenommen` trägt und jeder Verweis (auch auf
    hängende Ausgleichszeilen) eine frühere Zeile der Lücke mit genau diesem Hash nennt; `luecke` ist {seq: hash} der Zeilen hinter dem Kopf."""
    if not _ausgleich_liste(eintrag, "zurueckgenommen"):
        return False
    return all(isinstance(z.get("seq"), int) and not isinstance(z.get("seq"), bool) and z["seq"] < eintrag["seq"] and z["seq"] in luecke
               and luecke[z["seq"]] == z.get("hash") for z in _ausgleich_bezug(eintrag))


def _schreibvorgang(eintrag):
    """O175r (k2): Schlüssel des Schreibvorgangs einer Zeile: ('transaktion', Kennung), ohne Kennung ('prozess', pid), ohne pid ('zeile', seq)."""
    wie = eintrag.get("wie") if isinstance(eintrag.get("wie"), dict) else {}
    if isinstance(wie.get("transaktion"), str) and wie["transaktion"]:
        return ("transaktion", wie["transaktion"])
    if isinstance(wie.get("pid"), int) and not isinstance(wie.get("pid"), bool):
        return ("prozess", wie["pid"])
    return ("zeile", eintrag.get("seq"))


def _verbund(luecke):
    """O175u (k1): Verbund der Lücke über Schreibvorgänge (`_schreibvorgang`: Transaktion, ohne Kennung pid, ohne pid die Zeile). Alle Zeilen desselben
    Schlüssels gehören zusammen; jede Ausgleichszeile verbindet ihren Schlüssel mit den Schlüsseln aller Zeilen der Lücke, auf die sie gültig verweist
    (`daten.zurueckgenommen`, `daten.AUSGLEICH_HAENGEND`: frühere seq, in der Lücke, genau dieser Hash). Deterministisch, keine Regel je Zeile.
    Liefert {fremd, komponenten, vorgaenge, ursprung}: `fremd` = eine Ausgleichszeile ist nicht hängend (`_haengend`: ohne Verweis in `zurueckgenommen`,
    ein Verweis vor dem Kopf, auf eine spätere Zeile oder mit falschem Hash); `komponenten` = Zahl der Zusammenhangskomponenten; `vorgaenge` = Zahl der
    Komponenten mit mindestens einer Zeile, die keine Ausgleichszeile ist (die Schreibvorgänge im Sinn von O175u); `ursprung` = Zahl der echten Zeilen,
    deren Schlüssel keine Ausgleichszeile in der Lücke trägt (der ursprüngliche Vorgang; Folgetransaktionen, die vorab ausgleichen, zählen nicht, k2)."""
    eltern = {}

    def wurzel(s):
        eltern.setdefault(s, s)
        while eltern[s] != s:
            eltern[s] = eltern[eltern[s]]
            s = eltern[s]
        return s

    def vereinen(a, b):
        ra, rb = wurzel(a), wurzel(b)
        if ra != rb:
            eltern[max(ra, rb, key=repr)] = min(ra, rb, key=repr)  # feste Richtung: das Ergebnis hängt nicht an der Reihenfolge

    hashes = {e["seq"]: e.get("hash") for e in luecke}
    je_seq = {e["seq"]: e for e in luecke}
    for e in luecke:
        wurzel(_schreibvorgang(e))
    ausgleiche = [e for e in luecke if e.get("ergebnis") == AUSGLEICH]
    for a in ausgleiche:
        for z in _ausgleich_bezug(a):
            seq = z.get("seq")
            if isinstance(seq, int) and not isinstance(seq, bool) and seq < a["seq"] and seq in hashes and hashes[seq] == z.get("hash"):
                vereinen(_schreibvorgang(a), _schreibvorgang(je_seq[seq]))
    mit_ausgleich = {_schreibvorgang(a) for a in ausgleiche}
    echte = [e for e in luecke if e.get("ergebnis") != AUSGLEICH]
    return {"fremd": any(not _haengend(a, hashes) for a in ausgleiche),
            "komponenten": len({wurzel(s) for s in list(eltern)}),
            "vorgaenge": len({wurzel(_schreibvorgang(e)) for e in echte}),
            "ursprung": sum(1 for e in echte if _schreibvorgang(e) not in mit_ausgleich)}


def _luecke_ausgleichen(db, ab=None):
    """O175: In der Schreibtransaktion `db` (Sperre gehalten) die Ausgleichszeile für alle Zeilen hinter dem Kopf anhängen und den Kopf auf sie setzen.
    Eine Ausgleichszeile ohne Commit wird nicht selbst zurückgenommen, ihre Verweise gehen in die neue. Ohne Kopf zählt nur die Grenze `ab` (die kleinste seq,
    die die zurückgenommene Transaktion angehängt hat); ohne beides und ohne Lücke nichts. Liefert die Zeile oder None.
    O175r (k2): nur, wenn die Lücke aus genau einem Schreibvorgang stammt (`_schreibvorgang`) und höchstens AUSGLEICH_HOECHSTENS Zeilen nennt; sonst
    REFUSED LUECKE {von, bis, schreibvorgaenge, zeilen, ausgleiche, ersatz}, nichts geschrieben.
    O175s (k1): Hängende Ausgleichszeilen (`_haengend`) nennt die neue Zeile in `daten.AUSGLEICH_HAENGEND`. Eine fremde Ausgleichszeile in der Lücke → LUECKE.
    O175u (k1, k2): Statt einer Zählung je Zeile der Verbund (`_verbund`): genau eine Zusammenhangskomponente mit echten Zeilen, die alle Zeilen der Lücke
    umfasst, und höchstens AUSGLEICH_HOECHSTENS Zeilen des ursprünglichen Vorgangs; keine eigene Grenze für hängende Ausgleichszeilen mehr.
    `schreibvorgaenge` in der Weigerung ist die Zahl der Komponenten mit echten Zeilen, `ursprung` die Zahl der Zeilen des ursprünglichen Vorgangs."""
    kopf = db.execute("SELECT seq, hash FROM nachweis_kopf WHERE id = 1").fetchone()
    bis = kopf["seq"] if kopf is not None else (ab - 1 if isinstance(ab, int) else None)
    letzter = _letzter_eintrag()
    if bis is None or letzter is None or letzter.get("seq", 0) <= bis:
        return None
    luecke = [e for e in nachweise_lesen() if isinstance(e.get("seq"), int) and e["seq"] > bis]
    if not luecke:
        return None
    echte = [e for e in luecke if e.get("ergebnis") != AUSGLEICH]
    ausgleiche = [e for e in luecke if e.get("ergebnis") == AUSGLEICH]
    verbund = _verbund(luecke)
    if verbund["fremd"] or verbund["vorgaenge"] != 1 or verbund["komponenten"] != 1 or verbund["ursprung"] > AUSGLEICH_HOECHSTENS:
        raise Verweigert(LUECKE, von=bis + 1, bis=letzter["seq"], schreibvorgaenge=verbund["vorgaenge"], zeilen=len(echte), ausgleiche=len(ausgleiche),
                         ursprung=verbund["ursprung"], ersatz=LUECKE_ERSATZ)

    def verweis(e):
        return {"seq": e["seq"], "hash": e.get("hash"), "art": e.get("art", ""), "ergebnis": e.get("ergebnis", "")}

    daten = {"zurueckgenommen": [verweis(e) for e in echte], "kopf": bis, "grund": AUSGLEICH_GRUND}
    # O175t (k1), O175u (k4): die Schlüssel der echten Zeilen der einen Komponente, nach seq ihrer ersten Zeile. Genau einer: wie O175t ein Wert in
    # `daten.transaktion` bzw. `daten.pid`; mehrere: beide Felder als Liste (nur die, die vorkommen). Schlüssel ('zeile', seq) nennt keines der Felder.
    schluessel = list(dict.fromkeys(_schreibvorgang(e) for e in echte))
    transaktionen = [kennung for art_vorgang, kennung in schluessel if art_vorgang == "transaktion"]
    pids = [kennung for art_vorgang, kennung in schluessel if art_vorgang == "prozess"]
    if len(schluessel) == 1:
        if transaktionen:
            daten["transaktion"] = transaktionen[0]
        elif pids:
            daten["pid"] = pids[0]
    else:
        if transaktionen:
            daten["transaktion"] = transaktionen
        if pids:
            daten["pid"] = pids
    if ausgleiche:
        daten[AUSGLEICH_HAENGEND] = [verweis(e) for e in ausgleiche]
    k = kontext_oder_none() or _verweigerer()
    eintrag = _eintrag_bauen(letzter, k, AUSGLEICH_ART, daten, AUSGLEICH, AUSGLEICH_AKTEUR, transaktion=_TRANSAKTION.get(id(db), ""))
    _zeile_anhaengen(eintrag)
    _angehaengt(db, eintrag)
    _kopf_setzen(db, eintrag)
    return eintrag


def _ausgleich_nachholen(ab=None):
    """O175 (k1): eigene Schreibtransaktion nur für den Ausgleich (`_luecke_ausgleichen`). Wirft nie: Scheitert sie, bleibt die Lücke, und `kette_pruefen`
    meldet sie (k5, fail-closed); der Fehler der ursprünglichen Transaktion geht unverändert weiter. O175r: mit eigener Kennung (`_TRANSAKTION`); verweigert
    die Schranke (LUECKE), bleibt die Lücke ebenso."""
    try:
        db = verbinden()
        _TRANSAKTION[id(db)] = _neue_transaktion()
        beginn = None
        try:
            db.execute("BEGIN IMMEDIATE")
            beginn = _sperruhr()
            try:
                _luecke_ausgleichen(db, ab)
            except BaseException:
                db.execute("ROLLBACK")
                raise
            db.execute("COMMIT")
        finally:
            _TRANSAKTION.pop(id(db), None)
            db.close()
            if beginn is not None:
                _lange_transaktion_merken(_sperruhr() - beginn)  # S-1784
    except Exception:
        traceback.print_exc(file=sys.stderr)


def _kopf_an_kette(db):
    """O175: setzt in der Transaktion `db` den Kopf ohne Ausgleich auf die letzte Zeile der Kette. O175r (k1): nur an der Arbeitskopie einer DB-Sicherung vor
    dem Tausch (`einspielen.sicherung_wiederherstellen_mensch`), so ist der Kopf Teil des atomaren Tauschs; die Zeilen nach der Sicherung waren committet."""
    letzter = _letzter_eintrag()
    if letzter is not None:
        _kopf_setzen(db, letzter)


def zurueckgenommen(eintraege=None):
    """O175 (k3): {(seq, hash)} der Zeilen, die eine Ausgleichszeile zurücknimmt. Liest nur."""
    return {(z.get("seq"), z.get("hash")) for e in (nachweise_lesen() if eintraege is None else eintraege) for z in _ausgleich_bezug(e)}


def wirksame_nachweise(eintraege=None):
    """O175 (k3): die Zeilen der Kette ohne Ausgleichszeilen und ohne die Zeilen, die eine Ausgleichszeile zurücknimmt. Liest nur."""
    eintraege = nachweise_lesen() if eintraege is None else eintraege
    weg = zurueckgenommen(eintraege)
    return [e for e in eintraege if e.get("ergebnis") != AUSGLEICH and (e.get("seq"), e.get("hash")) not in weg]


def _luecke_offen():
    """O175 (k5): Liegt der Kopf unter der Schreibsperre hinter der letzten Zeile der Kette (Zeile ohne Commit und ohne Ausgleich)? True oder False; None ohne
    Urteil: Ein Schreiber hält die Sperre (dann ist eine Zeile ohne Kopf normal), in einer Probe (sie öffnet keine Schreibtransaktion), ohne Datenbank. Schreibt nichts."""
    if probe_aktiv() or not db_pfad().is_file():
        return None
    try:
        db = sqlite3.connect(db_pfad(), timeout=0, isolation_level=None)
    except sqlite3.Error:
        return None
    beginn = None
    try:
        try:
            db.execute("BEGIN IMMEDIATE")
        except sqlite3.Error:
            return None
        beginn = _sperruhr()
        try:
            kopf = db.execute("SELECT seq FROM nachweis_kopf WHERE id = 1").fetchone()
            letzter = _letzter_eintrag()
            return bool(kopf and letzter and letzter.get("seq", 0) > kopf[0])
        finally:
            db.execute("ROLLBACK")
    except (sqlite3.Error, OSError, ValueError):
        return None
    finally:
        db.close()
        if beginn is not None:
            _lange_transaktion_merken(_sperruhr() - beginn)  # S-1784: liest nur, hält aber die Schreibsperre


_GRENZE_BEKANNT = set()


def grenze():
    """Nummer des Grenzeintrags `nachweis.fassung_2`; 0, wenn die Kette mit Fassung 2 begonnen hat; None, solange noch kein Eintrag der Fassung 2 die Grenze
    gesetzt hat. Ab ihr gilt „null unbekannt“; die Zeilen davor bleiben, wie sie sind."""
    with lesen() as db:
        zeile = db.execute("SELECT wert FROM zaehler WHERE name = ?", (GRENZE_ART,)).fetchone()
    return zeile["wert"] if zeile else None


def _grenze_sichern(db, letzter, k):
    """Schreibt den Grenzeintrag genau einmal, vor dem ersten Eintrag der Fassung 2. Nur hier, nie beim Verbinden oder Migrieren: Lesewege (`kette_pruefen` für
    Archiv und Einspielen) vergleichen Kopf und Anzahl mit dem Manifest. Der Merker liegt in `zaehler` (kein Schemawechsel, den ein alter Prozess zurückstellte);
    fehlt er, etwa nach dem Einspielen einer Datenbank ohne ihn, entscheidet einmal die Kette selbst. Liefert den Eintrag, der danach der letzte ist."""
    schluessel = str(db_pfad())
    if schluessel in _GRENZE_BEKANNT:
        return letzter
    if db.execute("SELECT 1 FROM zaehler WHERE name = ?", (GRENZE_ART,)).fetchone() is None:
        # Eine Kette, die mit Fassung 2 beginnt, braucht keinen Grenzeintrag: Der Merker 0 heißt „von Anfang an“.
        seq = next((e["seq"] for e in nachweise_lesen() if e.get("art") == GRENZE_ART and e.get("v") == 2), None) if letzter else 0
        if seq is None:
            letzter = _eintrag_bauen(letzter, plattform_kontext("kern", herkunft="migration", lauf=k["lauf"], sitzung=k["sitzung"]) | {"prozess": k["prozess"]}, GRENZE_ART,
                                     {"fassung": 2, "felder": ["art_akteur", "teil", "fuer", "herkunft", "wie", "beleg", "auftrag", "detail", "v"],
                                      "regel": "Ab diesem Eintrag trägt jede Zeile Fassung 2. Zeilen davor bleiben unverändert und gelten weiter."}, "DECIDED", None,
                                     transaktion=_TRANSAKTION.get(id(db), ""))
            _eintrag_schreiben(db, letzter)
            seq = letzter["seq"]
        db.execute("INSERT OR REPLACE INTO zaehler (name, wert) VALUES (?, ?)", (GRENZE_ART, seq))
    _GRENZE_BEKANNT.add(schluessel)
    return letzter


def nachweis(art, daten=None, ergebnis="DECIDED", akteur=None, db=None, grenze_schreiben=True, freigabe_art=""):
    """Hängt einen Eintrag der Fassung 2 an die Hash-Kette. Innerhalb einer Transaktion `db` mitgeben und als Letztes aufrufen.
    Wer, für wen und wie kommen aus `kontext()`. Ohne Kontext gibt es keinen Eintrag (`identitaet_fehlt`); nur eine Weigerung steht dann unter dem Prozess, der
    verweigert, mit `beleg: keiner`. `grenze_schreiben=False` nur für das Erzeugen beim Update: Der alte Prozess schreibt danach noch eine Zeile der Fassung 1."""
    if _OHNE_KETTE.get():  # S-1784: Vorrechnen; die Zeile schreibt erst die Transaktion
        return {"seq": 0, "hash": "", "art": art, "daten": daten or {}}
    k = kontext_oder_none()
    if ergebnis == AUSGLEICH:  # O175: Die Ausgleichszeile schreibt nur der Kern selbst (`_luecke_ausgleichen`), nie ein Aufrufer
        raise Verweigert("ausgleich_nur_kern", art=str(art)[:64])
    if k is None:
        if ergebnis != "REFUSED":
            raise Verweigert(identitaet_fehlt_grund())
        k = _verweigerer()
    if db is None:
        with (_schreiben() if ergebnis == "REFUSED" and probe_aktiv() else transaktion()) as eigene:  # S-501: die Weigerung steht auch in einer Probe in der Kette
            return _nachweis_schreiben(eigene, k, art, daten, ergebnis, akteur, grenze_schreiben, freigabe_art)
    return _nachweis_schreiben(db, k, art, daten, ergebnis, akteur, grenze_schreiben, freigabe_art)


def _nachweis_schreiben(db, k, art, daten, ergebnis, akteur, grenze_schreiben, freigabe_art):
    if ergebnis == "DECIDED" and k.get("meldung") is not None and k.get("architekt_weg"):
        import vollmacht  # spät: vollmacht braucht kern. S-697: erst erneut prüfen und melden, dann schreiben (fail-closed)
        zusatz = vollmacht.vor_nachweis(db, k, art, daten)
        if isinstance(zusatz, dict) and zusatz:  # S-667: die Kennung des Belegs der zweiten Stimme steht im Nachweis der Handlung
            daten = {**(daten or {}), **zusatz}
    if id(db) in _SCHREIBEND:  # O175 (k5): unter der Sperre erst ausgleichen, was ohne Commit in der Kette steht; scheitert das, schreibt der Nachweis nicht
        _luecke_ausgleichen(db)
    letzter = _letzter_eintrag()
    if id(db) in _SCHREIBEND:  # S-911 (Q-1): fail-closed, ein abgeschnittenes oder umgeschriebenes Ende heilt nicht still
        kopf = db.execute("SELECT seq, hash FROM nachweis_kopf WHERE id = 1").fetchone()
        if kopf is not None and kopf["seq"] > 0 and (letzter is None or letzter.get("seq", 0) < kopf["seq"]
                                                    or (letzter.get("seq") == kopf["seq"] and letzter.get("hash") != kopf["hash"])):
            raise Verweigert("kette_kopf_passt_nicht", kopf_seq=kopf["seq"], letzte_seq=letzter.get("seq") if letzter else 0)
    if grenze_schreiben:
        letzter = _grenze_sichern(db, letzter, k)
    eintrag = _eintrag_bauen(letzter, k, art, daten, ergebnis, akteur, freigabe_art, transaktion=_TRANSAKTION.get(id(db), ""))
    _eintrag_schreiben(db, eintrag)
    if ergebnis == "DECIDED" and art in BUS_FORTSCHRITT_COMMITS and (daten or {}).get("commit"):  # S-1477: ein neuer Commit ist Fortschritt
        db.execute(BUS_FORTSCHRITT_SQL.format(sache="?"), (daten["story"],))
    if BEOBACHTER_NACHWEIS:
        rahmen = sys._getframe(2)  # 0: hier, 1: nachweis, 2: die Aufrufstelle
        BEOBACHTER_NACHWEIS(Path(rahmen.f_code.co_filename).stem, rahmen.f_code.co_name, rahmen.f_lineno, eintrag)
    return eintrag


def nachweise_lesen():
    pfad = nachweis_pfad()
    if not pfad.exists():
        return []
    with open(pfad, encoding="utf-8") as datei:
        return [json.loads(zeile) for zeile in datei if zeile.strip()]


def refused_ohne_feste_daten(eintraege=None, ab_seq=0):
    """S-446: die Nummern aller REFUSED-Zeilen der Fassung 2 ab `ab_seq`, deren `daten` die festen Felder nicht tragen: `handlung` (die Art der Zeile) und
    `freigabe_art` (aus `freigabe.ARTEN` oder leer, nie fehlend). Zeilen der Fassung 1 zählen nicht. Zeilen der Fassung 2 von vor S-446 meldet sie ohne `ab_seq` mit."""
    import freigabe  # spät: freigabe braucht kern

    def fest(e):
        daten = e.get("daten")
        return isinstance(daten, dict) and daten.get("handlung") == e.get("art") and daten.get("freigabe_art") in ("", *freigabe.ARTEN)

    return [e.get("seq") for e in (nachweise_lesen() if eintraege is None else eintraege)
            if e.get("v") == 2 and e.get("ergebnis") == "REFUSED" and e.get("seq", 0) >= ab_seq and not fest(e)]


def kette_pruefen():
    """Prüft Folge, Verkettung und Hash jeder Zeile und gleicht den Kopf aus der Datenbank ab (findet auch abgeschnittene Enden).
    O175: Eine Ausgleichszeile (Ergebnis AUSGLEICH) ist gültig, wenn jeder Verweis in `daten.zurueckgenommen` eine frühere Zeile mit genau diesem Hash nennt,
    sonst `ausgleich ohne bezug`; O175s: ebenso jeder Verweis in `daten.AUSGLEICH_HAENGEND`, und `zurueckgenommen` ist nicht leer. Liegt der Kopf unter der Schreibsperre hinter der letzten Zeile, meldet sie LUECKE_FEHLER (k5, `_luecke_offen`)."""
    vorher, seq = GENESIS, 0
    hashes = {}
    pfad = nachweis_pfad()
    with lesen() as db:  # Vor der Datei: Sonst ist ein Eintrag dazwischen ein falscher Alarm.
        kopf = db.execute("SELECT seq, hash FROM nachweis_kopf WHERE id = 1").fetchone()
    # Nur an \n trennen: `splitlines` zerschnitte Zeilen an U+2028 oder U+0085 aus einem Freitext.
    zeilen_roh = [z for z in pfad.read_text(encoding="utf-8").split("\n") if z] if pfad.exists() else []
    for nummer, roh in enumerate(zeilen_roh, 1):
        try:
            eintrag = json.loads(roh)
        except ValueError:
            return {"ok": False, "eintraege": seq, "kopf": vorher, "fehler": f"zeile {nummer}: kein json"}
        gespeichert = eintrag.pop("hash", None)
        if eintrag.get("seq") != seq + 1:
            return {"ok": False, "eintraege": seq, "kopf": vorher, "fehler": f"zeile {nummer}: folge"}
        if eintrag.get("vorher") != vorher:
            return {"ok": False, "eintraege": seq, "kopf": vorher, "fehler": f"zeile {nummer}: verkettung"}
        if _hash_von(eintrag) != gespeichert:
            return {"ok": False, "eintraege": seq, "kopf": vorher, "fehler": f"zeile {nummer}: hash"}
        if eintrag.get("ergebnis") == AUSGLEICH:
            bezug = _ausgleich_bezug(eintrag)
            if not _ausgleich_liste(eintrag, "zurueckgenommen") or any(not isinstance(z.get("seq"), int) or hashes.get(z["seq"]) != z.get("hash") for z in bezug):
                return {"ok": False, "eintraege": seq, "kopf": vorher, "fehler": f"zeile {nummer}: ausgleich ohne bezug"}
        vorher, seq = gespeichert, eintrag["seq"]
        hashes[seq] = gespeichert
    if kopf and kopf["seq"] > seq:
        return {"ok": False, "eintraege": seq, "kopf": vorher, "fehler": "kette kürzer als kopf"}
    if kopf and kopf["seq"] > 0 and kopf["seq"] <= seq and hashes.get(kopf["seq"]) != kopf["hash"]:  # S-911 (Q-1): der Kopf-Hash zählt, nicht nur die Zahl
        return {"ok": False, "eintraege": seq, "kopf": vorher, "fehler": "kopf-hash passt nicht"}
    if kopf and kopf["seq"] < seq and _luecke_offen():
        return {"ok": False, "eintraege": seq, "kopf": vorher, "fehler": LUECKE_FEHLER}
    return {"ok": True, "eintraege": seq, "kopf": vorher, "fehler": ""}


# --- Modell und Identität ------------------------------------------------

def _als_dict(wert):
    if isinstance(wert, list):
        return {eintrag["id"]: eintrag for eintrag in wert}
    return wert or {}


KETTE_FUEHRUNG_TEAM = ("K2", "K5A")  # Prüfung zu 049: Kettenglieder von T-PO und T-AM, nie Umsetzer


def _json_dateien(ordner):
    return [json.loads(datei.read_text(encoding="utf-8")) for datei in sorted(ordner.glob("*.json"))] if ordner.is_dir() else []


def _teams_mischen(roh):
    """Eintrag 049: Teams aus `overlay/teams/`. Bei gleicher Kennung gewinnt das Modell, der Konflikt steht in `laufzeit_konflikte`."""
    for team in _json_dateien(overlay_teams_ordner()):
        kennung = team.get("id")
        if not isinstance(kennung, str) or not kennung:
            continue
        if kennung in roh["teams"]:
            roh["laufzeit_konflikte"].append(f"team_doppelt:{kennung}")
            continue
        roh["teams"][kennung] = {**team, "umsetzung": list(team.get("umsetzung") or []), "quelle": "laufzeit"}
        einheit = roh["units"].get(team.get("unit") or "")
        if einheit is not None and kennung not in (einheit.get("teams") or []):
            einheit["teams"] = [*(einheit.get("teams") or []), kennung]


def _produkte_mischen(roh):
    """Eintrag 049: Register aus `overlay/produkte/`. Fachreviews nur mit einer id, die weder im Modell noch in einem anderen Register steht: `fachreview.regeln`
    ließe doppelte ids ganz weg, eine gleichnamige Regel aus dem Laufbetrieb schaltete die Regel des Repos still ab. Was nicht passt, steht in `laufzeit_konflikte`.
    Prüfung zu 049: Hat das Produkt auch eine Zeile im Modell (Pflichtprüfungen oder Fachreviews, wie `integration._im_modell`), gilt das Register trotzdem,
    zusätzlich zum Modell (`prueflauf.produkt_pruefungen` vereinigt die Zeilen). Vorher fielen mit dem ganzen Register auch seine Fachreviews weg, fail-open.
    S-1437: Trägt die Zeile in `produkt_pruefungen` `ort: firma`, ist das Nebeneinander gewollt und kein Konflikt `produkt_im_modell`.
    Eine Pflichtprüfung, die das Modell nicht kennt, bleibt drin (ihr Lauf endet nie grün) und steht als `pruefung_unbekannt:<p>:<id>` in den Konflikten."""
    platforms = roh["platforms"]
    im_modell = ({e.get("produkt") for e in platforms.get("produkt_pruefungen") or [] if isinstance(e, dict)}
                 | {e.get("produkt") for e in platforms.get("fachreviews") or [] if isinstance(e, dict)})
    # S-1437: Eine Zeile in `produkt_pruefungen` mit `ort: firma` nennt ein Produkt, das in der Firma lebt und sein Register behält: kein Konflikt, beide Zeilen gelten zusammen.
    mit_register = {e.get("produkt") for e in platforms.get("produkt_pruefungen") or [] if isinstance(e, dict) and e.get("ort") == "firma"}
    regeln_modell = {e.get("id") for e in platforms.get("fachreviews") or [] if isinstance(e, dict)}
    bekannt = {e.get("id") for e in platforms.get("pruefungen") or [] if isinstance(e, dict)}
    register = [e for e in _json_dateien(overlay_produkte_ordner()) if isinstance(e.get("produkt"), str) and e["produkt"]]
    zahl = {}
    for eintrag in register:
        for regel in eintrag.get("fachreviews") or []:
            if isinstance(regel, dict):
                zahl[regel.get("id")] = zahl.get(regel.get("id"), 0) + 1
    pflicht, reviews = list(platforms.get("produkt_pruefungen") or []), list(platforms.get("fachreviews") or [])
    for eintrag in register:
        name = eintrag["produkt"]
        roh["produkte_firma"][name] = eintrag
        if name in im_modell - mit_register:
            roh["laufzeit_konflikte"].append(f"produkt_im_modell:{name}")
        roh["laufzeit_konflikte"] += [f"pruefung_unbekannt:{name}:{i}" for i in eintrag.get("pruefungen") or [] if i not in bekannt]
        if eintrag.get("pruefungen"):
            pflicht.append({"produkt": name, "pruefungen": list(eintrag["pruefungen"]), "quelle": "Register der Firma (Eintrag 049)", "ort": "laufzeit"})
        for regel in eintrag.get("fachreviews") or []:
            if not isinstance(regel, dict):
                continue
            if regel.get("id") in regeln_modell:
                roh["laufzeit_konflikte"].append(f"regel_im_modell:{regel.get('id')}")
            elif zahl.get(regel.get("id")) != 1:
                roh["laufzeit_konflikte"].append(f"regel_doppelt:{regel.get('id')}")
            else:
                reviews.append({**regel, "produkt": name, "ort": "laufzeit"})
    platforms["produkt_pruefungen"], platforms["fachreviews"] = pflicht, reviews


_MODELL_FEST = contextvars.ContextVar("modell_fest", default=None)


@contextmanager
def modell_einmal(m=None):
    """S-1313 (ADR 141): Im Block liefert `modell()` immer denselben Stand (`m`, sonst einmal gelesen). Der Wert gilt nur im eigenen Thread und Kontext und endet
    mit dem Block. Nur für Wege, die ausschließlich lesen; wer im Block das Modell ändert, sähe den alten Stand."""
    m = m or modell()
    marke = _MODELL_FEST.set(m)
    try:
        yield m
    finally:
        _MODELL_FEST.reset(marke)


def mit_einem_modell(funktion):
    """S-1313: Ein Aufruf von `funktion(m, …)` liest das Modell höchstens einmal (`modell_einmal`). Ohne `m` wird es vorher gelesen und als `m` übergeben."""
    @functools.wraps(funktion)
    def aussen(m=None, *args, **kwargs):
        with modell_einmal(m) as fest:
            return funktion(fest, *args, **kwargs)
    return aussen


def modell():
    """Liest laufzeit/modell.json und mischt das Overlay aus P9 hinein: erst Teams, dann das Register der Produkte (beides Eintrag 049), dann die Agenten.
    Kein Cache: Server laufen lange; einzige Ausnahme ist der Block `modell_einmal`. Prüfung zu 049: Ein Agent aus dem Laufbetrieb (mit `erbauer`), dessen Kennung
    das Modell inzwischen selbst vergibt, wird nicht gemischt, das Modell gewinnt (`agent_doppelt:<id>`); ein Archiv-Vermerk über einen Agenten des Modells trägt
    kein `erbauer` und mischt wie bisher.
    T-PO und T-AM (K2, K5A) zählen nie als Umsetzer, auch nicht, wenn ihr Team aus dem Laufbetrieb einem gleichnamigen Team des Modells gewichen ist."""
    if (fest := _MODELL_FEST.get()) is not None:
        return fest
    if not modell_pfad().exists():
        raise Verweigert("kein_modell")
    roh = json.loads(modell_pfad().read_text(encoding="utf-8"))
    for teil in ("codes", "agents", "blueprints", "teams", "units", "platforms"):
        roh[teil] = _als_dict(roh.get(teil))
    roh["laufzeit_konflikte"], roh["produkte_firma"] = [], {}
    _teams_mischen(roh)
    _produkte_mischen(roh)
    if overlay_ordner().exists():
        for datei in sorted(overlay_ordner().glob("*.json")):
            ueber = json.loads(datei.read_text(encoding="utf-8"))
            if "erbauer" in ueber and ueber["id"] in roh["agents"]:
                roh["laufzeit_konflikte"].append(f"agent_doppelt:{ueber['id']}")
                continue
            agent_neu = {**roh["agents"].get(ueber["id"], {}), **ueber}
            roh["agents"][ueber["id"]] = agent_neu
            team = roh["teams"].get(agent_neu.get("team") or "")
            if team is not None:
                umsetzung = [a for a in team.get("umsetzung", []) if a != ueber["id"]]
                if (agent_neu.get("status") != "archiviert" and ueber["id"] not in (team.get("po_agent"), team.get("teamcoach_agent"))
                        and agent_neu.get("chain_link") not in KETTE_FUEHRUNG_TEAM):
                    umsetzung.append(ueber["id"])
                team["umsetzung"] = umsetzung
    return roh


# --- Kontext: wer handelt, für wen, wie belegt (0.14.0, Baustein 2) ---------
# Einzige Quelle der Identität ist `kontext()`. Es gibt keinen Rückfall auf den Stab: Ohne Kontext REFUSED `identitaet_fehlt`.
# Checked by: `kontext`, `nachweis`; tests/test_identitaet.py (Wege-Matrix, statische Prüfung, ohne Identität, Mensch und Wrapper).

# Namen der Plattformprozesse. Kein Agent trägt sie (`profile.name_reserviert`). Die ersten neun sind Prozesse und Bausteine, der Rest feste Namen von vor 0.14.0.
PLATTFORM_IDENTITAETEN = ("takt", "launcher", "cli", "sitzung", "sicherung", "bootstrap", "mcp", "hook", "kern", "pruefen", "dashboard", "austausch", "planung", "integration")
ARTEN_AKTEUR = ("mensch", "agent", "subagent", "plattform")
# Wie die Identität belegt ist. launcher: Der Launcher führt den Lauf oder die Sitzung (`prozess.json`, `laufzeit/sitzungen_aktiv/`). umgebung: nur aus der Umgebung
# des Prozesses (gesetzte Variable, oder der Plattformprozess selbst). tty: Terminal an stdin, steuerndes Terminal, kein claude in der Elternkette.
# dauerauftrag: nicht vergeben (Teil K2: Der Dauerauftrag ist die Grundlage einer Handlung und steht in `herkunft` und `auftrag`; die Identität des Architekten
# ausserhalb der Firma belegt nur die Umgebung). keiner: nur an der Weigerung `identitaet_fehlt`.
BELEGE = ("launcher", "umgebung", "tty", "dauerauftrag", "keiner")
# Nachprüfung 0.14.0, R1-1: Diese Namen gelten aus `COASE_AGENT` nie als Agent, auch wenn die Form passt: die Plattformidentitäten, die Menschen und die Wörter
# `mensch` und `terminal` (aus `mensch:<name>`, `mensch:terminal`). Sonst stünde in der Kette eine Zeile unter `takt` oder `gruender`, die weder der Takt noch Gruender
# schrieb. Checked by: `agent_aus_umgebung`, `kontext` (REFUSED `identitaet_reserviert`); tests/test_kern_identitaet.py (Reserviert).
ARBEITSPLATZ_NAME = "browser-arbeitsplatz"  # S-441 (SV-08): Akteur mit eigener Identität (Signatur, aussen.py); nie ein Agent
TESTCLIENT_NAME = "testclient"  # S-450 (SV-22): Identität des Testclients der Probefirma (tests/probefirma.py); nie ein Agent, nie ein Mensch
RESERVIERTE_NAMEN = frozenset(PLATTFORM_IDENTITAETEN) | frozenset(MENSCHEN) | {"mensch", "terminal", ARBEITSPLATZ_NAME, TESTCLIENT_NAME}
GRENZE_ART = "nachweis.fassung_2"
KENNUNG_FORM = re.compile(r"[a-z0-9][a-z0-9-]{0,63}")
LAUF_FORM = re.compile(r"[A-Za-z0-9][A-Za-z0-9-]{0,63}")
PROZESS_AUS_SKRIPT = {"cli": "cli", "server": "mcp", "guard": "hook", "subagent_start": "hook", "statuszeile": "hook", "erzeugen": "bootstrap", "spawn": "bootstrap"}
PROZESSE_MIT_EIGENER_IDENTITAET = ("cli", "bootstrap")  # handeln ohne Agenten unter dem eigenen Namen; `mcp` und `hook` nie, sie brauchen den Agenten

_KONTEXT = contextvars.ContextVar("coase_kontext", default=None)
_WIE = contextvars.ContextVar("coase_wie", default=None)
# Nur Tests setzen das, und nur im Prozess (`tests/hilfe.py`). Nie eine Umgebungsvariable, nie ein Schalter: `test_identitaet` prüft es statisch.
_TESTNAHT = contextvars.ContextVar("coase_testnaht", default=None)
_EINSTIEG = contextvars.ContextVar("coase_einstieg", default=None)
_AUFRUF_PROZESS = uuid.uuid4().hex[:12]  # gilt, solange kein Einstieg einen eigenen Aufruf nennt
_VOM_LAUNCHER = set()


def einstieg(prozess, befehl=""):
    """Jeder Einstiegspunkt nennt sich: cli, mcp, hook, bootstrap. Setzt den Prozess und eine Kennung des Aufrufs. Eine Identität vergibt das nicht:
    Die liefert `kontext()` (der Agent aus der Umgebung; nur CLI und Bootstrap handeln ohne Agenten unter dem eigenen Namen)."""
    if prozess not in PLATTFORM_IDENTITAETEN:
        raise Verweigert("prozess_unbekannt")
    _EINSTIEG.set({"name": prozess, "befehl": str(befehl)[:64], "aufruf": uuid.uuid4().hex[:12]})


def prozess_name():
    """Der schreibende Prozess: genannt über `einstieg`, sonst aus dem Namen des Skripts, sonst `kern`."""
    einstieg_jetzt = _EINSTIEG.get()
    if einstieg_jetzt:
        return einstieg_jetzt["name"]
    return PROZESS_AUS_SKRIPT.get(Path(sys.argv[0] if sys.argv and sys.argv[0] else "").stem, "kern")


def aufruf_kennung():
    """Kennung des laufenden Aufrufs: je Einstieg eine, sonst die des Prozesses. Verbindet alle Einträge eines Befehls oder eines Servers."""
    return (_EINSTIEG.get() or {}).get("aufruf") or _AUFRUF_PROZESS


def agent_umgebung_roh():
    """Die einzige Stelle, die `COASE_AGENT` liest (statisch geprüft). Roh, also auch ein Wert in fremder Form."""
    return os.environ.get("COASE_AGENT") or ""


def agent_aus_umgebung():
    """Der Agent aus der Umgebung. Leer, nicht aufgelöst (`${COASE_AGENT}`), in fremder Form oder ein reservierter Name (`RESERVIERTE_NAMEN`) zählt als fehlend."""
    wert = agent_umgebung_roh()
    return wert if KENNUNG_FORM.fullmatch(wert) and not umgebung_reserviert() else ""


def umgebung_reserviert():
    """Nachprüfung 0.14.0, R1-1: Steht in `COASE_AGENT` ein reservierter Name (ohne Rücksicht auf Groß- und Kleinschreibung und Leerraum)?"""
    return agent_umgebung_roh().strip().casefold() in RESERVIERTE_NAMEN


def _umgebung_kennung(name):
    wert = os.environ.get(name) or ""
    return wert if LAUF_FORM.fullmatch(wert) else ""


# U17d (Notfallpatch Linux): je PID aus der Datei das genaue Startfeld, das der Launcher daneben schreibt (`launcher.startzeit`, zweites Feld).
LAUNCHER_BELEG_FELDER = (("launcher_pid", "launcher_start_genau"), ("kind_pid", "kind_start_genau"))


def _launcher_pid_belegt(daten, kette):
    """U17d: Ist eine PID aus der Datei wirklich der Launcher bzw. sein Kind dieses Laufs oder dieser Sitzung, nicht irgendein gemeinsamer Vorfahr? Sie muss in der
    Elternkette stehen (`kette`, Menge der PIDs), und der Prozess unter ihr muss jetzt genau die Startzeit haben, die der Launcher daneben geschrieben hat
    (`launcher.prozess_start`: macOS `bsd:` über libproc, Linux `proc:` aus /proc/<pid>/stat Feld 22). Unter Linux und WSL dazu der Systemstart der Datei
    (`boot_id`, `launcher._boot_passt`). Ohne Startfeld (Datei von vor dem Feld, gefälscht) zählt die PID nicht. Ein Prozess eines anderen Benutzers (unter WSL
    /init mit PID 2, Relay, SessionLeader) hat für `prozess_start` keine Startzeit und zählt nie. `laeuft` (Windows, `tasklist`) ist keine Startzeit.
    Eine unlesbare Startzeit oder Boot-ID wirft; `_vom_launcher` macht daraus den Beleg `umgebung`."""
    import launcher  # spät: launcher braucht kern
    for feld_pid, feld_start in LAUNCHER_BELEG_FELDER:
        pid, start = daten.get(feld_pid), daten.get(feld_start)
        if type(pid) is not int or pid <= 1 or pid not in kette:
            continue
        if not isinstance(start, str) or not start or start == "laeuft":
            continue
        if launcher._boot_passt(daten) and launcher.prozess_start(pid) == start:
            return True
    return False


def _vom_launcher(agent, run, sitzung):
    """Führt der Launcher diesen Lauf (`laeufe/<run>/prozess.json`) oder diese Sitzung (`sitzungen_aktiv/<sitzung>.json`) für genau diesen Agenten, und stammt
    dieser Prozess von ihm ab? Ein Ja gilt für den Prozess weiter: Der Launcher räumt die Datei am Ende ab, der MCP-Server des Laufs kann dann noch antworten.
    Nachprüfung 0.14.0, R1-2: Die Datei allein reicht nicht. `launcher_pid` oder `kind_pid` muss in der Elternkette des Aufrufers stehen (der Prozess selbst zählt
    mit: Der Launcher schreibt so). Wer in der Kette steht, lebt. Nur ganze Zahlen über 1 zählen: PID 1 steht in jeder Kette, und `true` ist keine PID.
    U17d: Die Kette allein reicht auch nicht. Unter WSL stehen /init (PID 2), Relay, SessionLeader und `systemd --user` als gemeinsame Vorfahren in vielen Ketten;
    die PID zählt nur mit der Startzeit, die der Launcher daneben schreibt (`_launcher_pid_belegt`).
    Sonst, und bei unlesbarer Kette oder Startzeit, bleibt der Beleg `umgebung`; den Lauf verweigert deshalb nichts (eine unlesbare Kette darf einen echten Lauf
    nicht anhalten). Einzige Handlung, die `launcher` verlangt, ist der Prüfvermerk des Stabs (S-666, `nachweis.pruefvermerk_buchen`): Er verweigert dort
    fail closed. Erst die Datei, dann die Kette: Ohne passende Datei kostet der Aufruf keinen Blick auf die Prozesse.
    Checked by: diese Funktion; tests/test_kern_identitaet.py (BelegLauncher, BelegLauncherStartzeit)."""
    schluessel = (agent, run, sitzung)
    if schluessel in _VOM_LAUNCHER:
        return True
    try:
        datei = laufzeit() / "laeufe" / run / "prozess.json" if run else laufzeit() / "sitzungen_aktiv" / f"{sitzung}.json" if sitzung else None
        daten = json.loads(datei.read_text(encoding="utf-8")) if datei is not None else None
        if not isinstance(daten, dict) or daten.get("agent") != agent:
            return False
        pids = {pid for pid in (daten.get("launcher_pid"), daten.get("kind_pid")) if type(pid) is int and pid > 1}
        if not pids:
            return False
        kette = {pid for pid, _ in elternkette()}
        if not pids & kette or not _launcher_pid_belegt(daten, kette):
            return False
    except Exception:  # unlesbare Datei, Kette, Startzeit oder Boot-ID: Beleg `umgebung`, nie ein Abbruch
        return False
    _VOM_LAUNCHER.add(schluessel)
    return True


def _basis_kontext():
    """Kontext aus dem, was der Prozess mitbringt: der Agent aus der Umgebung, sonst die eigene Identität von CLI und Bootstrap, sonst None."""
    agent_env = agent_aus_umgebung()
    prozess = prozess_name()
    if agent_env:
        run, sitzung = _umgebung_kennung("COASE_RUN"), _umgebung_kennung("COASE_SITZUNG")
        return {"agent": agent_env, "art_akteur": "agent", "fuer": "", "herkunft": f"lauf:{run}" if run else f"sitzung:{sitzung}" if sitzung else "umgebung",
                "beleg": "launcher" if _vom_launcher(agent_env, run, sitzung) else "umgebung", "prozess": prozess, "lauf": run, "sitzung": sitzung, "mensch": ""}
    if agent_umgebung_roh():
        return None  # gesetzt, aber leer oder nicht aufgelöst: nie die eigene Identität des Prozesses an seine Stelle
    if prozess in PROZESSE_MIT_EIGENER_IDENTITAET:
        return plattform_kontext(prozess)
    return None


def plattform_kontext(name, fuer="", herkunft="", beleg="umgebung", lauf="", sitzung="", mensch=""):
    if name not in PLATTFORM_IDENTITAETEN:
        raise Verweigert("prozess_unbekannt")
    return {"agent": name, "art_akteur": "plattform", "fuer": fuer, "herkunft": herkunft or name, "beleg": beleg, "prozess": name, "lauf": lauf, "sitzung": sitzung, "mensch": mensch}


def _verweigerer():
    """Unter wem eine Weigerung ohne Identität steht: der Prozess, der verweigert, mit `beleg: keiner`. Sonst wäre gerade dieser Eintrag „unbekannt“."""
    return plattform_kontext(prozess_name(), herkunft="ohne_identitaet", beleg="keiner")


def kontext_oder_none():
    k = _KONTEXT.get()
    return k if k is not None else _basis_kontext()


def kontext():
    """Wer handelt: {agent, art_akteur, fuer, herkunft, beleg, prozess, lauf, sitzung, mensch}. Ohne Identität REFUSED `identitaet_fehlt`; steht in `COASE_AGENT`
    ein reservierter Name (Nachprüfung 0.14.0, R1-1), REFUSED `identitaet_reserviert`. Die Weigerung steht unter dem Prozess, mit `beleg: keiner`."""
    k = kontext_oder_none()
    if k is None:
        raise Verweigert(identitaet_fehlt_grund())
    return k


def identitaet_fehlt_grund():
    return "identitaet_reserviert" if umgebung_reserviert() else "identitaet_fehlt"


def kontext_wechseln(k):
    """Setzt den Kontext für den Rest des laufenden Aufrufs. Jede Funktion mit `antwortet` läuft in einer eigenen Kopie (`_ausfuehren`), der Wechsel endet mit ihr."""
    _KONTEXT.set(dict(k) if k is not None else None)


@contextmanager
def im_kontext(k):
    marke = _KONTEXT.set(dict(k) if k is not None else None)
    try:
        yield
    finally:
        _KONTEXT.reset(marke)


def plattform_wechseln(name, herkunft="", lauf="", sitzung="", starter=False):
    """Ein Baustein der Plattform übernimmt (Takt je Durchgang, Launcher je Lauf, Sitzung). `fuer` ist, in wessen Auftrag: der Agent oder Mensch davor; eine Kette
    von Plattformprozessen reicht den Auftraggeber durch, die CLI selbst zählt nie. `starter=True` (Launcher): `fuer` nennt den Starter auch dann, wenn er
    ein Plattformprozess ist (Takt, Sitzung). Liefert den Kontext davor."""
    davor = kontext()
    if davor["agent"] in ("cli", name) or (davor["art_akteur"] == "plattform" and not starter):
        fuer = davor["fuer"]
    else:
        fuer = davor["agent"]
    neu = plattform_kontext(name, fuer=fuer, herkunft=herkunft or davor["herkunft"], beleg="tty" if davor["mensch"] else "umgebung", lauf=lauf or davor["lauf"],
                            sitzung=sitzung or davor["sitzung"], mensch=davor["mensch"])
    if davor.get("auftrag"):  # Teil K2: Die Grundlage des Architekten (Dauerauftrag, Wort im Chat) bleibt an allem, was die Plattform daraufhin schreibt.
        neu["auftrag"] = dict(davor["auftrag"])
    kontext_wechseln(neu)
    return davor


def kontext_tragen(funktion):
    """Für Threads: Ein neuer Thread beginnt ohne Kontext, und `os.environ` gilt für alle zugleich. Die Hülle trägt den Kontext des Aufrufers als Wert in den Thread."""
    k, wie, einstieg_jetzt = kontext(), _WIE.get(), _EINSTIEG.get()

    @functools.wraps(funktion)
    def im_thread(*args, **kwargs):
        _KONTEXT.set(dict(k))
        _WIE.set(dict(wie) if wie else None)
        _EINSTIEG.set(dict(einstieg_jetzt) if einstieg_jetzt else None)
        return funktion(*args, **kwargs)

    return im_thread


def wie_ergaenzen(**felder):
    """Befehl, Werkzeug, Lauf, Sitzung oder Aufruf für alle Einträge des laufenden Aufrufs. Nie Argumente: Pfade und Inhalte bleiben aus der Kette."""
    _WIE.set({**(_WIE.get() or {}), **{k: str(v)[:64] for k, v in felder.items() if v}})


def im_mcp_aufruf():
    """S-485 (Nachbesserung, Befund 1): Läuft der Aufruf auf dem Weg eines Agenten über MCP? Ja im Prozess des MCP-Servers (`einstieg("mcp")`) und in jedem
    `tools/call` (`mcp_stdio._aufruf` setzt `wie.werkzeug` in einer Kopie des Kontexts). Liest nur."""
    return prozess_name() == "mcp" or bool((_WIE.get() or {}).get("werkzeug"))


def agent_id():
    """Die handelnde Identität aus dem Kontext. Kein Rückfall."""
    return kontext()["agent"]


# --- Terminal als Beleg für einen Menschen (Variante A) ------------------------
# Ein Terminal an stdin, ein steuerndes Terminal und kein claude in der Elternkette. Das wehrt den Aufruf aus dem Bash-Werkzeug einer Sitzung ab. Es beweist
# keinen Menschen: Wer sich ein Pseudo-Terminal öffnet und vom Elternprozess löst, kommt durch (OFFEN.md, k0140-1). Der Beleg heißt deshalb `tty`.

def _steuerndes_terminal():
    try:
        if os.name == "nt":
            with open("CONIN$"):  # Gegenstück auf Windows: Eine Konsole hängt am Prozess.
                return True
        fd = os.open("/dev/tty", os.O_RDONLY | getattr(os, "O_NOCTTY", 0))
        os.close(fd)
        return True
    except OSError:
        return False


@functools.lru_cache(maxsize=1)
def _libproc():
    try:
        lib = ctypes.CDLL("/usr/lib/libSystem.B.dylib", use_errno=True)
        lib.proc_pidinfo.restype, lib.proc_pidinfo.argtypes = ctypes.c_int, [ctypes.c_int, ctypes.c_int, ctypes.c_uint64, ctypes.c_void_p, ctypes.c_int]
        lib.proc_pidpath.restype, lib.proc_pidpath.argtypes = ctypes.c_int, [ctypes.c_int, ctypes.c_void_p, ctypes.c_uint32]
        return lib
    except (OSError, AttributeError):
        return None


def _prozess_macos(pid):
    """(ppid, Merkmale) über die Kurzform `proc_bsdshortinfo`: Sie lässt sich auch für Prozesse anderer Benutzer lesen (`login` gehört root). Gemessen an 2.1.323."""
    lib = _libproc()
    puffer = ctypes.create_string_buffer(64)
    if lib is None or lib.proc_pidinfo(int(pid), 13, 1, puffer, 64) != 64:
        return None
    ppid = struct.unpack_from("=I", puffer.raw, 4)[0]
    merkmale = [puffer.raw[16:32].split(b"\0")[0].decode("utf-8", "replace")]
    pfad = ctypes.create_string_buffer(4096)
    if lib.proc_pidpath(int(pid), pfad, 4096) > 0:
        merkmale.append(pfad.value.decode("utf-8", "replace"))
    try:  # argv: Ein über npm installiertes claude läuft als `node …/claude-code/cli.js`. Für fremde Benutzer nicht lesbar, das ist kein Befund.
        mib, groesse = (ctypes.c_int * 3)(1, 49, int(pid)), ctypes.c_size_t(0)  # CTL_KERN, KERN_PROCARGS2
        if lib.sysctl(mib, 3, None, ctypes.byref(groesse), None, 0) == 0 and groesse.value > 4:
            roh = ctypes.create_string_buffer(groesse.value)
            if lib.sysctl(mib, 3, roh, ctypes.byref(groesse), None, 0) == 0:
                anzahl = struct.unpack_from("=i", roh.raw, 0)[0]
                teile = [t for t in roh.raw[4:groesse.value].split(b"\0") if t]
                merkmale += [t.decode("utf-8", "replace") for t in teile[1:1 + min(anzahl, 2)]]
    except (OSError, AttributeError, struct.error, ValueError):
        pass
    return ppid, merkmale


def _prozess_linux(pid):
    try:
        text = Path(f"/proc/{int(pid)}/stat").read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    felder = text[text.rfind(")") + 2:].split()
    if len(felder) < 2 or not felder[1].isdigit():
        return None
    merkmale = [text[text.find("(") + 1:text.rfind(")")]]
    try:
        merkmale.append(os.readlink(f"/proc/{int(pid)}/exe"))
    except OSError:
        pass
    try:
        merkmale += [t.decode("utf-8", "replace") for t in Path(f"/proc/{int(pid)}/cmdline").read_bytes().split(b"\0")[:2] if t]
    except OSError:
        pass
    return int(felder[1]), merkmale


def _prozesse_windows():
    """{pid: (ppid, [Programmname])} über den Toolhelp-Schnappschuss. Ohne argv: Ein claude, das als `node.exe` läuft, erkennt die Elternkette auf Windows nicht
    (dokumentierte Lücke, OFFEN.md k0140-2); dort trägt nur die Umgebungsvariable `CLAUDECODE`. Auf Windows nicht im Testlauf geprüft."""
    from ctypes import wintypes

    class Eintrag(ctypes.Structure):
        _fields_ = [("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD), ("th32ProcessID", wintypes.DWORD), ("th32DefaultHeapID", ctypes.c_size_t),
                    ("th32ModuleID", wintypes.DWORD), ("cntThreads", wintypes.DWORD), ("th32ParentProcessID", wintypes.DWORD), ("pcPriClassBase", ctypes.c_long),
                    ("dwFlags", wintypes.DWORD), ("szExeFile", ctypes.c_wchar * 260)]

    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateToolhelp32Snapshot.restype, k32.CreateToolhelp32Snapshot.argtypes = wintypes.HANDLE, [wintypes.DWORD, wintypes.DWORD]
    k32.Process32FirstW.argtypes = k32.Process32NextW.argtypes = [wintypes.HANDLE, ctypes.POINTER(Eintrag)]
    k32.CloseHandle.argtypes = [wintypes.HANDLE]
    bild = k32.CreateToolhelp32Snapshot(2, 0)  # TH32CS_SNAPPROCESS
    if not bild or bild == wintypes.HANDLE(-1).value:
        return {}
    tabelle, eintrag = {}, Eintrag()
    eintrag.dwSize = ctypes.sizeof(Eintrag)
    try:
        weiter = k32.Process32FirstW(bild, ctypes.byref(eintrag))
        while weiter:
            tabelle[int(eintrag.th32ProcessID)] = (int(eintrag.th32ParentProcessID), [eintrag.szExeFile])
            weiter = k32.Process32NextW(bild, ctypes.byref(eintrag))
    finally:
        k32.CloseHandle(bild)
    return tabelle


# U1a (Umzug WSL): Kernelkennung, an der WSL erkannt wird (enthält dort `microsoft`).
OSRELEASE = "/proc/sys/kernel/osrelease"


def betriebsart(plattform=None, osrelease=OSRELEASE):
    """U1a (Umzug WSL): `macos`, `linux` oder `wsl`, sonst REFUSED `betriebsart_unbekannt`. Ohne Cache und ohne Umgebungsvariable oder Konfiguration, die den Wert
    setzt: Spätere Stories (U8, U10) ersetzen die Funktion im Test mit `mock.patch.object(kern, "betriebsart", …)`. Checked by: tests/test_u1a_betriebsumgebung.py."""
    plattform = sys.platform if plattform is None else plattform
    if plattform == "darwin":
        return "macos"  # osrelease wird nicht gelesen
    if plattform.startswith("linux"):
        try:
            with open(osrelease, encoding="utf-8", errors="replace") as datei:
                text = datei.read()
        except OSError:
            # Fail closed: Ist die Kennung nicht lesbar, gilt WSL. Unter `wsl` gelten alle Prüfungen von `linux` und zusätzlich die strengeren für WSL.
            return "wsl"
        return "wsl" if "microsoft" in text.lower() else "linux"
    raise Verweigert("betriebsart_unbekannt", plattform=plattform)


def elternkette(pid=None, tiefe=64):
    """[(pid, Merkmale)] vom Prozess aufwärts: Name, Pfad des Programms, die ersten zwei Argumente. Endet still, wo ein Vorfahr nicht lesbar ist."""
    pid = os.getpid() if pid is None else int(pid)
    kette, gesehen = [], set()
    try:
        tabelle = _prozesse_windows() if os.name == "nt" else None
    except Exception:
        tabelle = {}
    while pid > 0 and pid not in gesehen and len(kette) < tiefe:
        gesehen.add(pid)
        try:
            if tabelle is not None:
                info = tabelle.get(pid)
            elif sys.platform == "darwin":
                info = _prozess_macos(pid)
            else:
                info = _prozess_linux(pid)
        except Exception:
            info = None
        if info is None:
            break
        kette.append((pid, info[1]))
        pid = info[0]
    return kette


def ist_claude(merkmale):
    """Ein Teil des Programmpfads oder der ersten Argumente heißt `claude`, `claude.exe` oder beginnt mit `claude-code` (Cask, npm-Paket)."""
    for merkmal in merkmale:
        for teil in re.split(r"[/\\]", str(merkmal).casefold()):
            if teil in ("claude", "claude.exe") or teil.startswith("claude-code"):
                return True
    return False


def _terminal_probe():
    """Leer, wenn alles da ist; sonst, was fehlt. Wirft nie."""
    try:
        if sys.stdin is None or not sys.stdin.isatty():
            return "stdin_kein_terminal"
    except (ValueError, OSError):
        return "stdin_kein_terminal"
    if not _steuerndes_terminal():
        return "kein_steuerndes_terminal"
    try:
        if any(ist_claude(merkmale) for _, merkmale in elternkette()):
            return "claude_in_elternkette"
    except Exception:
        pass  # Eine unlesbare Kette sperrt den Menschen nicht aus.
    return ""


def terminal_fehlt():
    """Was am Beleg `tty` fehlt, leer wenn nichts. Nur wer einen Menschen braucht, ruft das: nie der Takt, nie ein Lauf."""
    for variable in ("COASE_RUN", "COASE_SITZUNG", "CLAUDECODE"):  # Nachprüfung 0.14.0, R1-8: auch die Sitzung der Firma; test_kern_identitaet.py (Terminal)
        if os.environ.get(variable):
            return f"umgebung:{variable}"
    naht = _TESTNAHT.get()
    if naht is not None:
        return "" if naht.get("terminal") else "testnaht"
    return _terminal_probe()


def _mensch_kontext(akteur):
    basis = kontext_oder_none() or _verweigerer()
    kontext_wechseln({**basis, "agent": akteur, "art_akteur": "mensch", "fuer": "", "herkunft": "terminal", "beleg": "tty", "mensch": akteur})


def mensch_am_terminal():
    """Der Mensch an der CLI ohne Namen (`./firma lauf`, `stop`): Sitzt der Prozess ohne Agenten am Terminal, wird der Kontext `mensch:terminal` mit Beleg `tty`.
    True, wenn danach ein Mensch handelt."""
    k = kontext_oder_none()
    if k is not None and k["art_akteur"] == "mensch":
        return True
    if k is None or k["agent"] != "cli" or agent_umgebung_roh() or terminal_fehlt():
        return False
    _mensch_kontext("mensch:terminal")
    return True


def architekt_auftrag():
    """Teil K2: die Grundlage, wenn der Architekt auf seinem eigenen Weg handelt (`dauerauftrag.als_architekt` hat den Kontext geprüft und gesetzt), sonst None.
    {art: dauerauftrag, id} oder {art: chat, sitzung, zeit, klausel, sha256}."""
    k = _KONTEXT.get()
    return dict(k["auftrag"]) if k and k.get("architekt_weg") and k.get("auftrag") else None


def zuschreibung_architekt(auftrag):
    """S-732 (D-426): Wer in einer Meldung gehandelt hat, wenn es der Architekt auf seinem Weg war: „vom Architekten für Gruender, Grundlage …“. Leer ohne
    Grundlage (None, '' oder unbekannte Art): Dann hat der Mensch selbst gehandelt, und die Meldung bleibt bei seinem Namen. Nur Kennungen, nie die Klausel
    oder der Grund. Nur für Meldungstexte; Absender und Kette ändert es nicht. Checked by: tests/test_zuschreibung.py."""
    auftrag = auftrag if isinstance(auftrag, dict) else {}
    art = auftrag.get("art")
    if art == "dauerauftrag":
        grundlage = f"Dauerauftrag {auftrag.get('id', '?')}"
    elif art == "vollmacht":
        grundlage = f"Vollmacht (Fassung {str(auftrag.get('fassung', '?'))[:12]})"
    elif art == "chat":
        grundlage = f"Gruenders Wort im Chat (Sitzung {auftrag.get('sitzung', '?')}, {auftrag.get('zeit', '?')})"
    else:
        return ""
    return f"vom Architekten für Gruender, Grundlage {grundlage}"


def nachweis_zeile(art, kennung):
    """S-732: die jüngste Kettenzeile (DECIDED) dieser Art mit `daten.id` gleich `kennung`, sonst {}. Für Meldungen, die erst nach der Handlung entstehen
    (Takt, Status): Ihre Grundlage steht in `auftrag` der Zeile, nicht in einer Fachtabelle. Nur lesen. O175 (k3): Eine zurückgenommene Zeile (Ausgleichszeile
    REVERTED) zählt nicht, dann gilt die jüngste davor."""
    pfad = nachweis_pfad()
    gefunden = []
    weg = set()
    if not kennung or not pfad.exists():
        return {}
    marke = json.dumps(kennung, ensure_ascii=False)
    with open(pfad, encoding="utf-8") as datei:
        for zeile in datei:
            ausgleich = f'"{AUSGLEICH}"' in zeile
            if not ausgleich and (marke not in zeile or art not in zeile):
                continue
            try:
                e = json.loads(zeile)
            except ValueError:
                continue
            if ausgleich:
                weg |= zurueckgenommen([e])
            if (isinstance(e, dict) and e.get("art") == art and e.get("ergebnis") == "DECIDED" and isinstance(e.get("daten"), dict)
                    and e["daten"].get("id") == kennung):
                gefunden.append(e)
    return next((e for e in reversed(gefunden) if (e.get("seq"), e.get("hash")) not in weg), {})


WEGE = ("terminal", "stab_sitzung", "chat", "dauerauftrag", "vollmacht")


def entscheidungsweg():
    """VZ-2: Auf welchem Weg wird gerade entschieden? Architekt mit Dauerauftrag: dauerauftrag; Architekt mit Wort im Chat: chat; Herkunft `sitzung:…`
    (Stab-Sitzung): stab_sitzung; sonst der Mensch im eigenen Terminal: terminal. Checked by: tests/test_freigabe_weg.py."""
    auftrag = architekt_auftrag()
    if auftrag:
        if auftrag.get("art") == "vollmacht":
            return "vollmacht"
        return "dauerauftrag" if auftrag.get("art") == "dauerauftrag" else "chat"
    k = kontext_oder_none()
    if k and str(k.get("herkunft", "")).startswith("sitzung:"):
        return "stab_sitzung"
    return "terminal"


def weg_aus_kontext(k):
    """VZ-1a (kc): feste Zuordnung Kontext → Weg für jede Kettenzeile. Die vier Wege der Entscheidung (WEGE) wie in `entscheidungsweg`: Architekt mit
    Dauerauftrag `dauerauftrag`, mit Wort im Chat `chat`, Herkunft `sitzung:…` `stab_sitzung`, Herkunft `terminal` `terminal`. Dazu für Handlungen, die kein
    Mensch entscheidet: `lauf` (Herkunft `lauf:…`) und `plattform` (alles andere, etwa Takt, Hook, Migration). Checked by: tests/test_handlung_weg.py (T-03)."""
    k = k or {}
    if k.get("architekt_weg") and k.get("auftrag"):
        if dict(k["auftrag"]).get("art") == "vollmacht":
            return "vollmacht"
        return "dauerauftrag" if dict(k["auftrag"]).get("art") == "dauerauftrag" else "chat"
    herkunft = str(k.get("herkunft", ""))
    if herkunft.startswith("sitzung:"):
        return "stab_sitzung"
    if herkunft == "terminal":
        return "terminal"
    return "lauf" if herkunft.startswith("lauf:") else "plattform"


def nur_gruender_terminal():
    """Teil K2: Was auch mit Dauerauftrag oder Wort im Chat bei Gruender im eigenen Terminal bleibt (go-Schritt beginnen, X6; Dauerauftrag erteilen und widerrufen).
    Checked by: diese Funktion; tests/test_architektweg.py."""
    if architekt_auftrag():
        raise Verweigert("nur_gruender_terminal", ersatz="Gruender führt das im eigenen Terminal aus, mit --mensch gruender und ohne --als.")


# --- VZ-1b (S-383): Stab-Sitzung des Gründers als eigener Kontext ------------------
# Die einzige Ausnahme vom Terminal-Tor. Sie gilt nur, wenn zugleich: `stabs-agent` mit `COASE_SITZUNG`, kein `COASE_RUN`, die Marke der Sitzung nennt
# `stabs-agent`, die Kette hat `launcher.interaktiv` für genau diese Sitzung (Akteur `mensch:gruender`, Beleg tty, `daten.agent` stabs-agent), und der Aufrufer ist
# Nachfahre des gestarteten Sitzungsprozesses (`launcher_pid` in der Elternkette; eine kopierte Kennung allein reicht nicht). Dazu steht die Aufrufstelle in der
# Positivliste (`handlung_weg.AUFRUFSTELLEN`, Zeilen von E-16 mit „Stab-Sitzung ja“) und die Klausel des Gründers liegt vor. Guard und kern prüfen dasselbe
# (`stab_sitzung_beleg`). Checked by: tests/test_stab_sitzung.py.
STAB_AGENT = "stabs-agent"
SITZUNG_AGENTEN = ("stabs-agent", "unternehmensarchitekt")  # A-177: die vom Gründer interaktiv gestarteten Sitzungen (`./firma stab`, `./firma architekt`)
KLAUSEL_MAX = 200
_STAB_KLAUSEL = contextvars.ContextVar("coase_stab_klausel", default="")


def stab_klausel_setzen(text):
    """Die Klausel des Gründers für diesen Aufruf (CLI `--klausel`). Nur ein Text zählt."""
    _STAB_KLAUSEL.set(text if isinstance(text, str) else "")


# --- U17s: Das Dauerwort (Vereinbarungen Abschnitt 8.4) prüft der Code, und es wird ehrlich gebucht -------------------------------------------------------
# Quelle (Postfach): vereinbarungen-arbeitsweise.md, Abschnitt 8, Punkt 4 „Tore mit Dauerwort“ (Gruender 14.12. per Klick): „Dein stehendes Wort in
# den Vereinbarungen gilt als Klausel für: Kriterien-Freigaben an Stories nach Zustimmung des E-PO und Entscheidung des Architekten, `story fortsetzen` und
# Verwerfungen als Folge. Nie für Ziel, Budget, Go, Einspielen oder Schalter.“ Feste Klausel dort: der Präfix unten, danach der Fall in einem Satz.
# Entscheidung des Architekten 14.12.: Gruenders Grenzen setzt der Code durch, die Buchung zeigt das Dauerwort. Kein neues Recht: Eine
# Klausel mit diesem Präfix gilt nur an den drei Stellen unten (die Prüfung im Einzelnen: `freigabe._dauerwort_pruefen`, `backlog._dauerwort_verwerfen`), jede
# andere Handlung verweigert `dauerwort_ausserhalb_8_4`, auf jedem Weg, auch in Gruenders Terminal. Eine Klausel ohne Präfix erkennt der Code nicht als Dauerwort
# (OFFEN U17s-1). Checked by: tests/test_stab_sitzung.py (U17sDauerwort, U17sStellen).
DAUERWORT_PRAEFIX = "Dauerwort Gruender 14.12. (Vereinbarungen Abschnitt 8.4):"  # die eine Stelle des Präfixes
DAUERWORT_BELEG = "dauerwort_8_4"  # steht als `wie.beleg` an jeder Kettenzeile einer Handlung mit Dauerwort
DAUERWORT_STELLEN = frozenset({"freigabe:erteilen", "backlog:fortsetzen_mensch", "backlog:verwerfen_mensch"})  # Aufrufstellen von `mensch_pruefen`
DAUERWORT_CLI = frozenset({"freigabe.erteilen", "story.fortsetzen", "verwerfen"})  # dieselben drei Handlungen als Befehle der CLI
DAUERWORT_ERSATZ = ("Das Dauerwort aus Abschnitt 8.4 gilt nur für eine Kriterien-Freigabe an einer Story nach Zustimmung des E-PO, `story fortsetzen` und das "
                    "Verwerfen eines Features ohne offene und ohne abgenommene Story. Für alles andere braucht es Gruenders eigenes Wort: Der Stab fragt ihn in der "
                    "Sitzung per Klick und nimmt seinen Satz als Klausel, oder Gruender handelt im eigenen Terminal (dort ohne Dauerwort).")


def ist_dauerwort(klausel):
    """Beginnt die Klausel (nach Leerraum am Anfang) mit `DAUERWORT_PRAEFIX`? Nur ein Text zählt."""
    return isinstance(klausel, str) and klausel.lstrip().startswith(DAUERWORT_PRAEFIX)


def dauerwort_aktiv():
    """True, wenn die Klausel dieses Aufrufs (`--klausel`) oder die Klausel im Chat auf dem Weg des Architekten ein Dauerwort ist."""
    return ist_dauerwort(_STAB_KLAUSEL.get()) or ist_dauerwort(str((architekt_auftrag() or {}).get("klausel") or ""))


def dauerwort_verweigern(handlung, **daten):
    """REFUSED `dauerwort_ausserhalb_8_4` mit der Handlung und dem Ersatztext, der auf Gruenders eigenes Wort verweist."""
    raise Verweigert("dauerwort_ausserhalb_8_4", handlung=handlung, **daten, ersatz=DAUERWORT_ERSATZ)


def _stelle(rahmen, handlung=""):
    """`<Modul>:<Funktion>` der Aufrufstelle von `mensch_pruefen`; `handlung` ersetzt den Funktionsnamen (Muster `_stab_sitzung_entscheiden`)."""
    modul = str(rahmen.f_globals.get('__name__', '')).rsplit('.', 1)[-1]
    return f"{modul}:{handlung or rahmen.f_code.co_name}"


def _dauerwort_stelle_pruefen(rahmen, handlung=""):
    """U17s: Mit Dauerwort geht `mensch_pruefen` nur an `DAUERWORT_STELLEN` weiter, sonst REFUSED `dauerwort_ausserhalb_8_4`. Liefert, ob ein Dauerwort vorliegt."""
    if not dauerwort_aktiv():
        return False
    stelle = _stelle(rahmen, handlung)
    if stelle not in DAUERWORT_STELLEN:
        dauerwort_verweigern(stelle)
    return True


def _dauerwort_markieren():
    """U17s (k3): Der Kontext dieses Aufrufs trägt das Dauerwort; jede Kettenzeile darunter nennt es in `wie.beleg` (`_eintrag_bauen`)."""
    k = kontext_oder_none()
    if k is not None:
        kontext_wechseln({**k, "dauerwort": DAUERWORT_BELEG})


def _sitzung_gebucht(sitzung, agent):
    """Steht für genau diese Sitzung eine Kettenzeile `launcher.interaktiv` von `mensch:gruender` mit Beleg tty und `daten.agent` gleich dem Agenten des Aufrufers?
    O175 (k3): Eine zurückgenommene Zeile (Ausgleichszeile REVERTED) belegt keine Sitzung."""
    pfad = nachweis_pfad()
    if not pfad.exists():
        return False
    treffer, weg = [], set()
    with open(pfad, encoding="utf-8") as datei:
        for zeile in datei:
            ausgleich = f'"{AUSGLEICH}"' in zeile
            if not ausgleich and (sitzung not in zeile or "launcher.interaktiv" not in zeile):
                continue
            try:
                e = json.loads(zeile)
            except ValueError:
                continue
            if ausgleich:
                weg |= zurueckgenommen([e])
            d = e.get("daten") if isinstance(e, dict) else None
            if (e.get("art") == "launcher.interaktiv" and e.get("agent") == "mensch:gruender" and e.get("art_akteur") == "mensch" and e.get("beleg") == "tty"
                    and isinstance(d, dict) and d.get("sitzung") == sitzung and d.get("agent") == agent and agent in SITZUNG_AGENTEN):
                treffer.append((e.get("seq"), e.get("hash")))
    return any(t not in weg for t in treffer)


def stab_sitzung_beleg():
    """Leer, wenn der Aufruf aus der Stab-Sitzung des Gründers kommt (alle Bedingungen oben), sonst der Grund. Wirft nie."""
    try:
        sitzung = _umgebung_kennung("COASE_SITZUNG")
        if not sitzung:
            return "keine_sitzung"
        if os.environ.get("COASE_RUN"):
            return "lauf"
        ich_agent = agent_umgebung_roh()
        if ich_agent not in SITZUNG_AGENTEN:
            return "agent"
        try:
            marke = json.loads((laufzeit() / "sitzungen_aktiv" / f"{sitzung}.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return "marke_fehlt"
        if not isinstance(marke, dict) or marke.get("agent") != ich_agent or marke.get("sitzung") != sitzung:
            return "marke_agent"
        pid = marke.get("launcher_pid")
        if type(pid) is not int or pid <= 1:
            return "marke_pid"
        if pid not in {p for p, _ in elternkette()}:
            return "kein_nachfahre"
        if not _sitzung_gebucht(sitzung, ich_agent):
            return "kette_ohne_start"
        return ""
    except Exception:
        return "pruefung_fehlt"


def stab_sitzung_aktiv():
    """True, wenn der laufende Aufruf über das Tor der Stab-Sitzung ging (Herkunft `sitzung:…`). Für Handlungen, die die Sitzung nur teilweise darf (B1, B2)."""
    k = kontext_oder_none() or {}
    return str(k.get("herkunft") or "").startswith("sitzung:")


def _stab_sitzung_entscheiden(mensch, rahmen, handlung=""):
    """Das Tor `mensch_pruefen` in einer Sitzung: nur die Stab-Sitzung des Gründers geht durch, für die Aufrufstelle `rahmen` in der Positivliste, mit Klausel.
    `handlung` benennt die öffentliche Handlung hinter einer gemeinsamen Hilfsfunktion (etwa `aussen:beginnen_go`); sie ersetzt dann den Funktionsnamen."""
    import handlung_weg  # spät: handlung_weg braucht kern
    grund = stab_sitzung_beleg()
    stelle = _stelle(rahmen, handlung)
    zeile = handlung_weg.AUFRUFSTELLEN.get(stelle)
    klausel = _STAB_KLAUSEL.get()
    if not grund and mensch != "gruender":
        grund = "nur_gruender"
    if not grund and (zeile is None or zeile not in handlung_weg.STAB_SITZUNG_JA):
        grund = "handlung_nicht_in_liste"
    if not grund and not (klausel.strip() and len(klausel) <= KLAUSEL_MAX):
        grund = "klausel_fehlt" if not klausel.strip() else "klausel_zu_lang"
    if grund:
        if agent_umgebung_roh() != STAB_AGENT:  # keine Stab-Sitzung im Spiel: die Antwort wie vor VZ-1b
            fehlt = "" if agent_umgebung_roh() else terminal_fehlt()
            raise Verweigert("nur_mensch_im_eigenen_terminal", **({"fehlt": fehlt} if fehlt else {}))
        raise Verweigert("nur_mensch_im_eigenen_terminal", stab_sitzung=grund)
    sitzung = _umgebung_kennung("COASE_SITZUNG")
    basis = kontext_oder_none() or _verweigerer()
    dauerwort = {"dauerwort": DAUERWORT_BELEG} if ist_dauerwort(klausel) else {}  # U17s (k3): kein Wort Gruenders im Einzelfall, sondern sein stehendes Wort
    kontext_wechseln({**basis, "agent": "mensch:gruender", "art_akteur": "mensch", "fuer": "", "herkunft": f"sitzung:{sitzung}", "beleg": "tty", "mensch": "mensch:gruender",
                      "sitzung": sitzung, **dauerwort})
    nachweis("stab_sitzung.handlung", {"weg": "stab_sitzung", "sitzung": sitzung, "stelle": stelle, "zeile": zeile, "klausel": klausel,
                                       "klausel_sha256": hashlib.sha256(klausel.encode("utf-8")).hexdigest(), **dauerwort}, akteur="mensch:gruender")
    return "mensch:gruender"


def mensch_pruefen(mensch, handlung=""):
    """Menschliche Wege laufen nur im eigenen Terminal: kein COASE_AGENT, COASE_RUN oder CLAUDECODE in der Umgebung, ein Terminal an stdin, ein steuerndes Terminal,
    kein claude in der Elternkette. Danach handelt für den Rest des Aufrufs `mensch:<name>` mit Beleg `tty`.
    Teil K2: Auf dem Weg des Architekten (`--als architekt`, Kontext aus `dauerauftrag.als_architekt`) gilt die Handlung für Gruender: Der Kontext bleibt
    `unternehmensarchitekt`, die Kette trägt `fuer: mensch:gruender` mit Herkunft und Auftrag. Nie für das Sparring.
    U17s: Ist die Klausel ein Dauerwort (`ist_dauerwort`), geht es nur an `DAUERWORT_STELLEN` weiter, auf jedem Weg; sonst `dauerwort_ausserhalb_8_4`.
    Danach trägt der Kontext das Dauerwort (`wie.beleg` `dauerwort_8_4` in der Kette)."""
    if mensch not in MENSCHEN:
        raise Verweigert("kein_mensch")
    dauerwort = _dauerwort_stelle_pruefen(sys._getframe(1), handlung)
    if architekt_auftrag():
        if mensch != "gruender":
            raise Verweigert("architekt_nur_fuer_gruender")
        if dauerwort:
            _dauerwort_markieren()
        return "mensch:gruender"
    if os.environ.get("COASE_SITZUNG"):
        return _stab_sitzung_entscheiden(mensch, sys._getframe(1), handlung)  # VZ-1b (S-383): die Stab-Sitzung des Gründers, sonst REFUSED
    if agent_umgebung_roh():
        raise Verweigert("nur_mensch_im_eigenen_terminal")
    fehlt = terminal_fehlt()
    if fehlt:
        raise Verweigert("nur_mensch_im_eigenen_terminal", fehlt=fehlt)
    _mensch_kontext(f"mensch:{mensch}")
    if dauerwort:
        _dauerwort_markieren()
    return f"mensch:{mensch}"


def agent(kennung, m=None):
    """Agent aus Modell plus Overlay, sonst REFUSED. `id` ist immer gesetzt."""
    m = m or modell()
    daten = m["agents"].get(kennung)
    if daten is None:
        raise Verweigert("unbekannte_identitaet", agent=kennung)
    if daten.get("status") == "archiviert":
        raise Verweigert("identitaet_archiviert", agent=kennung)
    return {**daten, "id": kennung}


def ich(m=None):
    return agent(agent_id(), m)


def blueprint_von(daten, m=None):
    m = m or modell()
    kennung = (daten.get("blueprint") or "").split("@")[0]
    return m["blueprints"].get(kennung, {})


def profil_von(daten, m=None):
    """Name des Werkzeugprofils: am Agenten (Overlay) oder am Blueprint."""
    return daten.get("werkzeuge") or blueprint_von(daten, m).get("werkzeuge")


def modell_von(daten, m=None):
    """Gepinntes Modell: am Agenten oder am Blueprint. Steht es in `platforms.modell_nachfolger`, gilt der Nachfolger (Entscheidung 123): So wechseln auch
    die zur Laufzeit angelegten Agenten das Modell, ohne dass jemand ihr Overlay ändert. Genau ein Schritt, keine Ketten (LR27)."""
    m = m or modell()
    eigenes = daten.get("modell") or blueprint_von(daten, m).get("modell")
    nachfolger = (m.get("platforms") or {}).get("modell_nachfolger")
    return nachfolger.get(eigenes, eigenes) if isinstance(nachfolger, dict) and isinstance(eigenes, str) else eigenes


def ist_team_po(kennung, team, m=None):
    return (m or modell())["teams"].get(team, {}).get("po_agent") == kennung


def ist_team_am(kennung, team, m=None):
    return (m or modell())["teams"].get(team, {}).get("teamcoach_agent") == kennung


def ist_ut(kennung, team, m=None):
    return kennung in (m or modell())["teams"].get(team, {}).get("umsetzung", [])


def team_von(kennung, m=None):
    """Team, in dem der Agent PO, AM oder UT ist."""
    m = m or modell()
    for tid, team in m["teams"].items():
        if kennung in (team.get("po_agent"), team.get("teamcoach_agent")) or kennung in team.get("umsetzung", []):
            return tid
    return None


def einheit_des_po(kennung, m=None):
    m = m or modell()
    for uid, einheit in m["units"].items():
        if einheit.get("tandem", {}).get("po_agent") == kennung:
            return uid
    return None


def einheit_des_tandems(kennung, m=None):
    m = m or modell()
    for uid, einheit in m["units"].items():
        if kennung in einheit.get("tandem", {}).values():
            return uid
    return None


def ist_stab(kennung):
    return kennung == "stabs-agent"


def ist_architekt(kennung):
    return kennung == "unternehmensarchitekt"


def ist_pruefzelle(daten):
    return daten.get("chain_link") == "K5"


def ist_reserviert(handlung, kettenglied=None, m=None):
    """Reservierter Name aus den Unvereinbarkeiten; `reserved_names_except` nimmt das genannte Kettenglied aus."""
    m = m or modell()
    regeln = m.get("policies", {}).get("unvereinbarkeiten", {})
    ausnahmen = regeln.get("reserved_names_except", {})
    if kettenglied and kettenglied in ausnahmen.get(handlung, []):
        return False
    return any(fnmatch.fnmatchcase(handlung, muster) for muster in regeln.get("reserved_names", []))


def recht(daten, handlung, m=None):
    """Darf der Agent die Handlung selbst? Reserviert und tabu schlagen `autonom`."""
    m = m or modell()
    if ist_reserviert(handlung, daten.get("chain_link"), m):
        return False
    bp = blueprint_von(daten, m)
    if handlung in bp.get("tabu", []):
        return False
    return handlung in bp.get("autonom", []) or handlung in daten.get("rechte", [])


# --- Sperren für Launcher und Takt ---------------------------------------

def sperre_nehmen(kennung, gegenstand, run, minuten=60):
    """True, wenn die Sperre je (Identität, Gegenstand) frei oder abgelaufen war."""
    with transaktion() as db:
        alt = db.execute("SELECT ablauf FROM sperren WHERE agent = ? AND gegenstand = ?", (kennung, gegenstand)).fetchone()
        if alt and zeit_lesen(alt["ablauf"]) > jetzt():
            return False
        db.execute(
            "INSERT OR REPLACE INTO sperren (agent, gegenstand, run, ablauf) VALUES (?, ?, ?, ?)",
            (kennung, gegenstand, run, in_minuten(minuten)),
        )
        nachweis("kern.sperre_nehmen", {"agent": kennung, "gegenstand": gegenstand, "run": run}, db=db)
        return True


def sperre_erneuern(kennung, gegenstand, run, minuten):
    """Herzschlag des Halters (S-421): neuer Ablauf nur, wenn die Zeile noch `run` gehört. False, wenn sie fehlt oder ein anderer sie übernommen hat; dann legt
    er sie nicht neu an. Ohne Eintrag in der Kette: Nehmen und Lösen stehen dort."""
    with transaktion() as db:
        return db.execute("UPDATE sperren SET ablauf = ? WHERE agent = ? AND gegenstand = ? AND run = ?",
                          (in_minuten(minuten), kennung, gegenstand, run)).rowcount == 1


def sperre_loesen(kennung, gegenstand, run=None):
    """Mit `run` nur die Sperre dieses Halters (S-421): Gehört sie inzwischen einem anderen, bleibt sie stehen, ohne Eintrag."""
    with transaktion() as db:
        bedingung, werte = ("", ()) if run is None else (" AND run = ?", (run,))
        geloescht = db.execute(f"DELETE FROM sperren WHERE agent = ? AND gegenstand = ?{bedingung}", (kennung, gegenstand, *werte)).rowcount
        if run is None or geloescht:
            nachweis("kern.sperre_loesen", {"agent": kennung, "gegenstand": gegenstand}, db=db)


# --- Werkzeugform --------------------------------------------------------

JSON_TYPEN = {str: "string", int: "integer", float: "number", bool: "boolean", list: "array", dict: "object"}


def _schema_aus(funktion):
    eigenschaften, pflicht = {}, []
    for name, parameter in inspect.signature(funktion, eval_str=True).parameters.items():
        eigenschaften[name] = {"type": JSON_TYPEN[parameter.annotation]}
        if parameter.default is inspect.Parameter.empty:
            pflicht.append(name)
    return {"type": "object", "properties": eigenschaften, "required": pflicht, "additionalProperties": False}


def _freigabe_art(funktion, args, kwargs):
    """S-446: die Freigabe-Art einer verweigerten Handlung der Freigaben: aus der genannten Freigabe (`freigabe_id`), sonst die beantragte Art (`art`). Leer bei
    Handlungen ohne Freigabe, bei unbekannter Kennung oder Art und wenn sie sich nicht lesen lässt: Die Zeile der Weigerung entsteht in jedem Fall."""
    if funktion.__module__ != "freigabe":
        return ""
    try:
        argumente = inspect.signature(funktion).bind_partial(*args, **kwargs).arguments
        wert = argumente.get("art")
        if "freigabe_id" in argumente:
            with lesen() as db:
                zeile = db.execute("SELECT art FROM freigaben WHERE id = ?", (argumente["freigabe_id"],)).fetchone()
            wert = zeile["art"] if zeile else ""
        return wert if wert in sys.modules["freigabe"].ARTEN else ""
    except Exception:
        traceback.print_exc(file=sys.stderr)
        return ""


# BP2-S2.3 (Z-46 Punkt 9, ADR 2026-12-22-128, S-1255): Dieselbe Weigerung desselben Agenten an derselben Story zum zweiten Mal eskaliert, aber nur, wenn der Agent
# sie selbst nicht auflösen kann: fehlendes Recht, fehlender Weg, fehlender Pfad in `aendert` (feste Liste VERWEIGERT_CODES, ein unbekannter Code zählt nie).
# Warte-Codes (messplan_offen, messlauf_offen, messplan_rot) sind Warten auf eine Messung und zählen nie. Gezählt wird je (Story, Agent) in `takt_versuche`
# unter `verweigert:<S-n>:<Agent>`; der Zustand nennt Handlung, Grund und Runde der Story, eine neue Runde oder ein anderer Grund beginnt neu. Gelingt dieselbe Handlung
# an derselben Story, wird die Zählung gelöscht. Beim zweiten Mal geht eine Nachricht an den T-PO des Teams (je Fall einmal, `gemeldet`), die Antwort trägt `eskaliert`
# (eine Sperre `rueckgabe:` setzt sie nicht: Die Rotation bleibt bei der Rückgabe des Agenten). `backlog.zurueckgeben` schreibt die Marke `verweigert` in die
# Rückgabe. Weigerungen des Guards und des don-t-ask-Modus laufen nicht durch `antwortet` und zählen hier nicht. Ein Fehler beim Zählen ändert die Weigerung nie.
# Checked by: tests/test_bp2_s23_doppelverweigerung.py.
VERWEIGERT_SCHWELLE = 2
VERWEIGERT_MARKE = "verweigert"
VERWEIGERT_CODES = frozenset({
    "nur_ut_des_teams", "nur_bauend", "nur_architekt", "nur_am_des_teams", "nur_pruefzelle", "nur_po_des_teams", "nur_einheiten_po", "nur_t_po", "nur_e_po",
    "nur_e_po_der_einheit", "nur_e_po_oder_pruefzelle", "nur_beteiligte", "nur_gruender", "nur_gruender_terminal", "nur_mensch_im_eigenen_terminal",
    "rueckgabe_nicht_erlaubt", "aendert_kein_pfad", "aendert_nur_mit_zustimmung", "pfad_plattform", "absender_nicht_berechtigt",
})
VERWEIGERT_WARTEN = frozenset({"messplan_offen", "messlauf_offen", "messplan_rot"})
_STORY_ID = re.compile(r"S-\d+")


def verweigerung_marke(story, agent):
    return f"{VERWEIGERT_MARKE}:{story}:{agent}"


def _verweigerung_ziel(funktion, args, kwargs):
    """(Story, Agent, Handlung) des Aufrufs, sonst None: ohne Story im Aufruf, ohne Agent oder in einer Probe zählt nichts."""
    if probe_aktiv():
        return None
    gebunden = inspect.signature(funktion).bind_partial(*args, **kwargs).arguments
    story = next((w for f in ("eintrag_id", "story", "story_id") if isinstance((w := gebunden.get(f)), str) and _STORY_ID.fullmatch(w)), None)
    k = kontext_oder_none()
    if story is None or not k or not k.get("agent"):
        return None
    return story, k["agent"], f"{funktion.__module__}.{funktion.__name__}"


def _verweigerung_erfolg(funktion, args, kwargs):
    """Gelingt dieselbe Handlung an derselben Story, beginnt die Zählung neu. Ein Fehler hier ändert nichts."""
    try:
        ziel = _verweigerung_ziel(funktion, args, kwargs)
        if ziel is None:
            return
        story, agent, handlung = ziel
        with transaktion() as db:
            db.execute("DELETE FROM takt_versuche WHERE schluessel = ? AND zustand LIKE ? ESCAPE '\\'",
                       (verweigerung_marke(story, agent), handlung.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "|%"))
    except Exception:
        traceback.print_exc(file=sys.stderr)


def _verweigerung_zaehlen(funktion, args, kwargs, grund):
    """Liefert {anzahl, story, code, handlung} ab der zweiten gleichen Weigerung mit Code aus VERWEIGERT_CODES, sonst None. Die Nachricht an den T-PO geht einmal je Fall."""
    try:
        code = str(grund or "").split(":", 1)[0]
        if code in VERWEIGERT_WARTEN or code not in VERWEIGERT_CODES:
            return None
        ziel = _verweigerung_ziel(funktion, args, kwargs)
        if ziel is None:
            return None
        story, agent, handlung = ziel
        schluessel = verweigerung_marke(story, agent)
        with transaktion() as db:
            zeile = db.execute("SELECT team, runde FROM eintraege WHERE id = ?", (story,)).fetchone()
            zustand = f"{handlung}|{grund}|{zeile['runde'] if zeile else 0}"
            alt = db.execute("SELECT zustand, anzahl, gemeldet FROM takt_versuche WHERE schluessel = ?", (schluessel,)).fetchone()
            gleich = alt is not None and alt["zustand"] == zustand
            anzahl = alt["anzahl"] + 1 if gleich else 1
            gemeldet = alt["gemeldet"] if gleich else 0
            if anzahl >= VERWEIGERT_SCHWELLE and not gemeldet:
                bus = sys.modules.get("bus") or __import__("bus")
                an = modell()["teams"].get((zeile["team"] if zeile else "") or "", {}).get("po_agent") or STAB_AGENT
                text = (f"{agent} wird an {story} zum zweiten Mal gleich verweigert: Handlung {handlung}, Grund {code}. Das löst der Agent nicht selbst "
                        f"(Recht, Weg oder Pfad fehlt). Gib die Story mit `zurueckgeben` ab; prüfe Rechte, Pfade in aendert oder den Zuschnitt.")
                bus.plattform_senden(db, "backlog", an, "info.system.notice", f"{story}", text)
                gemeldet = 1
            db.execute("INSERT OR REPLACE INTO takt_versuche (schluessel, zustand, anzahl, gemeldet) VALUES (?, ?, ?, ?)", (schluessel, zustand, anzahl, gemeldet))
        return {"anzahl": anzahl, "story": story, "code": code, "handlung": handlung} if anzahl >= VERWEIGERT_SCHWELLE else None
    except Exception:
        traceback.print_exc(file=sys.stderr)
        return None


def _ausfuehren(funktion, args, kwargs, huelle=None):
    """Jeder Aufruf läuft in einer eigenen Kopie des Kontexts: Ein Wechsel darin (`mensch_pruefen`, `plattform_wechseln`) endet mit dem Aufruf. Die Weigerung wird
    in dieser Kopie geschrieben, also unter dem, der am Ende wirklich handelte. Ein Mensch, der nur als Argument behauptet ist, steht in `daten.behauptet`."""
    antwort = contextvars.copy_context().run(_ausfuehren_im_kontext, funktion, args, kwargs, huelle)
    # BP2-S2.3: Zählen nach dem Aufruf, außerhalb von `_ausfuehren_im_kontext` (dessen Prüfsumme steht im Register der Widerrufe).
    if antwort["status"] == "DECIDED":
        _verweigerung_erfolg(funktion, args, kwargs)
    else:
        wiederholt = _verweigerung_zaehlen(funktion, args, kwargs, antwort["grund"])
        if wiederholt:
            antwort["daten"] = {**antwort["daten"], "verweigert": wiederholt["anzahl"], "eskaliert": True,
                                "ersatz": "Dieselbe Weigerung zum zweiten Mal an dieser Story: nicht erneut versuchen, mit `zurueckgeben` (Marke verweigert) abgeben."}
    return antwort


def _ausfuehren_im_kontext(funktion, args, kwargs, huelle):
    name = funktion.__name__
    in_kette = {}  # O166u: Felder, die eine Weigerung ausdrücklich für ihre REFUSED-Zeile nennt (`Verweigert.kette`), sonst keine
    hinweise = _WIE.get() or {}
    if not hinweise.get("werkzeug") and not hinweise.get("befehl"):  # der äußerste Aufruf nennt das Werkzeug oder den Befehl
        wie_ergaenzen(**({"werkzeug": name} if hasattr(huelle, "werkzeug") else {"befehl": f"{funktion.__module__}.{name}"}))
    try:
        kontext()  # Ohne Identität läuft nichts, auch kein lesender Aufruf: REFUSED identitaet_fehlt
        if hasattr(huelle, "werkzeug") and not huelle.werkzeug["liest"]:
            if probe_aktiv():  # S-501: vor der ersten Zeile des Werkzeugs, auch wenn es ohne Transaktion wirkt
                raise Verweigert("probe_schreibt", verb=name)
            art_nur_lesen_pruefen(name)  # 0.16.0, Baustein 2: in einer Art nur zum Lesen kein schreibendes Werkzeug
        ergebnis = funktion(*args, **kwargs) or {}
        antwort = {"status": "DECIDED", "id": ergebnis.get("id"), "grund": None, "daten": ergebnis}
    except Verweigert as fehler:
        antwort = {"status": "REFUSED", "id": None, "grund": fehler.grund, "daten": fehler.daten}
        in_kette = dict(getattr(fehler, "kette", None) or {})
    except Exception as fehler:
        # Fail closed. Nur der Typ geht nach außen: Meldungen können Pfade dieses Rechners enthalten.
        traceback.print_exc(file=sys.stderr)
        antwort = {"status": "REFUSED", "id": None, "grund": f"interner_fehler:{type(fehler).__name__}", "daten": {}}
    if antwort["status"] == "REFUSED":
        try:
            mensch = inspect.signature(funktion).bind_partial(*args, **kwargs).arguments.get("mensch")
        except TypeError:
            mensch = None
        daten = {"grund": antwort["grund"], **{f: w for f, w in in_kette.items() if f not in ("grund", "behauptet")}}
        k = kontext_oder_none()
        if isinstance(mensch, str) and mensch and (k is None or k["mensch"] != f"mensch:{mensch}") and not (k and k.get("architekt_weg")):  # K2: `fuer` nennt Gruender schon
            daten["behauptet"] = mensch[:64]
        try:
            nachweis(f"{funktion.__module__}.{name}", daten, "REFUSED", freigabe_art=_freigabe_art(funktion, args, kwargs))
        except Verweigert:
            pass  # Ohne COASE_HOME gibt es keine Kette.
        except Exception:
            traceback.print_exc(file=sys.stderr)
    if BEOBACHTER:
        BEOBACHTER(f"{funktion.__module__}.{name}", antwort["status"])
    if BEOBACHTER_ARGUMENTE:
        try:
            gebunden = inspect.signature(funktion).bind_partial(*args, **kwargs).arguments
        except TypeError:
            gebunden = {}
        BEOBACHTER_ARGUMENTE(f"{funktion.__module__}.{name}", antwort["status"], {k for k, v in gebunden.items() if v is not None and v != ""})
    return antwort


def antwortet(funktion):
    """Python-Weg (Launcher, CLI): liefert {status, id, grund, daten}, schreibt REFUSED in die Kette."""

    @functools.wraps(funktion)
    def huelle(*args, **kwargs):
        return _ausfuehren(funktion, args, kwargs, huelle)

    return huelle


def werkzeug(beschreibung, liest=False):
    """MCP-Werkzeug. Schema aus der Signatur, Antwort wie `antwortet`. `liest=True`: keine Wirkung."""

    def deko(funktion):
        huelle = antwortet(funktion)
        huelle.werkzeug = {
            "name": funktion.__name__,
            "description": beschreibung,
            "inputSchema": _schema_aus(funktion),
            "liest": liest,
        }
        return huelle

    return deko


@antwortet
def probe_pruefen(handlung, liest):
    """S-501: Ein Befehl der CLI, der nicht nur liest, wird in einer Probe verweigert (`probe_schreibt`), vor seiner ersten Zeile. Schreibt bei Erfolg nichts."""
    if probe_aktiv() and not liest:
        raise Verweigert("probe_schreibt", verb=handlung)
    return {}


@antwortet
def dauerwort_cli_pruefen(handlung):
    """U17s (k2): Ein Befehl der CLI mit Dauerwort außerhalb von `DAUERWORT_CLI` wird vor seiner ersten Zeile verweigert (`dauerwort_ausserhalb_8_4`), auch
    einer, der keinen Menschen prüft. Schreibt bei Erfolg nichts."""
    if dauerwort_aktiv() and handlung not in DAUERWORT_CLI:
        dauerwort_verweigern(handlung)
    return {}


def antwort_text(antwort):
    """Erste Zeile `DECIDED [id]` oder `REFUSED <grund>`, danach die Daten als JSON."""
    if antwort["status"] == "REFUSED":
        kopf = f"REFUSED {antwort['grund']}"
    else:
        kopf = f"DECIDED {antwort['id']}" if antwort.get("id") else "DECIDED"
    return kopf + "\n" + json.dumps(antwort["daten"], ensure_ascii=False, sort_keys=True)


def pflicht(**felder):
    """REFUSED, wenn ein Textfeld leer ist."""
    for name, wert in felder.items():
        if not isinstance(wert, str) or not wert.strip():
            raise Verweigert(f"pflichtfeld_leer:{name}")
