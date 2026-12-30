"""Z-40 k4, Adhoc-Ebene: S-590 (ON-k8, R-25; T-71, T-42), S-591 (G-36), S-592 (G-12 Teil C-E2), S-593 (H-43).

S-589 (RN-10): Die Überführungsdatei nennt jede der 52 Maßnahmen der Sichtungsliste als Adhoc-Eintrag mit Eigner.
Geprüft werden nur Daten des Commits neben dieser Datei. Beide nennen den Vornamen des Gründers nur als Platzhalter (D-93, D-101), damit der Test auch im
neutralisierten Paket dieselben Bytes liest; der sha256 gilt für die Liste im Original, der Test setzt den Platzhalter dafür zurück. Kein Test liest die Tabelle massnahmen oder legt einen Adhoc an (Adhoc-Ebene: S-590)."""
import contextlib
import contextvars
import copy
import hashlib
import importlib
import io
import json
import os
import sqlite3
import unittest
from pathlib import Path
from unittest import mock

import yaml

from hilfe import WECKEN, FirmaTest, schreibe_json
from durchlauf_geruest import DurchlaufTest
from test_handlung_weg import architekt

import ablaufgraph
import adhoc
import backlog
import buchung
import bus
import cli
import dauerauftrag
import handlung_weg
import kern
import launcher
import p2_pruefmodell
import planung
import probefirma
import profile
import rahmen
import systemblick
import takt

E_PO, E_AM = "einheit-a-po", "einheit-a-teamcoach"
FELDER = {"was": "Zugang zur Testablage klären", "erwartet": "Zugang besteht", "empfaenger": "a1-po"}

REPO = Path(__file__).resolve().parents[2]
LISTE = Path(__file__).with_name("liste-z40-s4-massnahmen.md")
DATEI = Path(__file__).with_name("ueberfuehrung-z40.json")
PLATZHALTER = "{VORNAME}"
VORNAME = "".join(map(chr, (71, 114, 117, 101, 110, 100, 101, 114)))  # aus Codepunkten wie in internes Dokument: nie als Text im Paket
# Wert aus feste-listen.md des Architekten (Startbedingung S-4, in zieltext-Z-40 S-1): die Datei im Original, nicht eine bereinigte Abschrift.
# S-1653: Die Liste ist privat; am gebauten Stand (ohne Zuordnungstabelle) steht keine Summe von ihr.
LISTE_SHA256 = ("0000000000000000000000000000000000000000000000000000000000000000" if (Path(__file__).resolve().parents[2] / "oeffentlich" / "zuordnung.tsv").is_file()
                else "0000000000000000000000000000000000000000000000000000000000000000")
TEAM_ZUR_LAUFZEIT = "B1"  # model/units/B.yaml: Das Team entsteht zur Laufzeit, seine Agenten stehen nicht in model/agents.


def original(text):
    """Die Bytes der Sichtungsliste vor dem Ersetzen des Vornamens; nur für den sha256."""
    return text.replace(PLATZHALTER, VORNAME).encode("utf-8")


def sha256(daten):
    return hashlib.sha256(daten).hexdigest()


def sichtungsliste():
    """{Maßnahme: {bezug, akteur, was}} in der Reihenfolge der Liste."""
    zeilen = {}
    for zeile in LISTE.read_text(encoding="utf-8").splitlines():
        zellen = [z.strip() for z in zeile.split("|")]
        if len(zellen) >= 8 and zellen[1].isdigit():
            zeilen[zellen[2]] = {"bezug": zellen[4], "akteur": zellen[5], "was": "|".join(zellen[6:-1])}
    return zeilen


def ueberfuehrung():
    return json.loads(DATEI.read_text(encoding="utf-8"))


def ohne_eigner(daten):
    return [e.get("massnahme") for e in daten["eintraege"] if not isinstance(e.get("eigner"), str) or not e["eigner"].strip()]


def befunde(daten, liste):
    """Abweichungen der Überführungsdatei von der Sichtungsliste, leer heißt 0 Befunde."""
    liste_befunde = []
    kennungen = [e.get("massnahme") for e in daten["eintraege"]]
    liste_befunde += [f"fehlt:{k}" for k in liste if k not in kennungen]
    liste_befunde += [f"unbekannt:{k}" for k in kennungen if k not in liste]
    liste_befunde += [f"doppelt:{k}" for k in sorted({k for k in kennungen if kennungen.count(k) > 1})]
    liste_befunde += [f"ohne_eigner:{k}" for k in ohne_eigner(daten)]
    for e in daten["eintraege"]:
        k = e.get("massnahme")
        if e.get("ebene") != "adhoc":
            liste_befunde.append(f"ebene:{k}")
        if k in liste and e.get("was") != liste[k]["was"]:
            liste_befunde.append(f"was:{k}")
    if daten.get("liste_sha256") != LISTE_SHA256:
        liste_befunde.append("sha256")
    return liste_befunde


def offene_befunde(daten):
    """Erwartetes Ergebnis und Kante: null nur mit Grund unter `offen`, gefüllt nur als nichtleerer Text."""
    liste_befunde = []
    for feld in ("erwartet", "blockiert"):
        grund = daten["offen"].get(feld)
        begruendet = isinstance(grund, str) and bool(grund.strip())
        for e in daten["eintraege"]:
            wert = e.get(feld)
            gefuellt = isinstance(wert, str) and bool(wert.strip())
            if feld not in e or not (gefuellt or (wert is None and begruendet)):
                liste_befunde.append(f"{feld}:{e.get('massnahme')}")
    return liste_befunde


def eigner_ohne_agent(daten, liste):
    """Maßnahmen, deren Eigner weder ein Agent des Modells noch ein in der Liste genannter Agent des Laufzeitteams ist."""
    team = {z["akteur"] for z in liste.values() if z["bezug"] == TEAM_ZUR_LAUFZEIT}
    ergebnis = []
    for e in daten["eintraege"]:
        pfad = REPO / "model" / "agents" / f"{e['eigner']}.yaml"
        if pfad.is_file():
            if yaml.safe_load(pfad.read_text(encoding="utf-8")).get("status") == "archiviert":
                ergebnis.append(e["massnahme"])
        elif e["eigner"] not in team:
            ergebnis.append(e["massnahme"])
    return ergebnis


class Helfer:
    def anlegen(self, story, akteur=E_PO, **felder):
        with self.als("stabs-agent"), kern.transaktion() as db:
            return adhoc.anlegen(db, akteur, **{**FELDER, "blockiert": story, **felder})

    def schliessen(self, kennung, akteur="a1-po", beleg="Zugang am Testkonto geprüft"):
        with self.als("stabs-agent"), kern.transaktion() as db:
            adhoc.abschliessen(db, kennung, beleg, akteur)

    def verweigert(self, grund, aufruf, *args, **kwargs):
        with self.assertRaises(kern.Verweigert) as fehler:
            aufruf(*args, **kwargs)
        self.assertEqual(fehler.exception.grund, grund)

    def zeile(self, sql, *werte):
        with kern.lesen() as db:
            return db.execute(sql, werte).fetchone()

    def ohne_eigner(self):
        with kern.lesen() as db:
            return adhoc.ohne_eigner(db)

    def loser_eintrag(self, story):
        """Gegenprobe: ein Adhoc an `adhoc.anlegen` vorbei, ohne Zeile, Empfänger und Kante."""
        with kern.transaktion() as db:
            db.execute("INSERT INTO eintraege (id, ebene, parent, fuer_wen, was, wozu, konsequenz, qualitaet, status, ersteller, erstellt, geaendert) "
                       "SELECT 'AH-999', 'adhoc', NULL, fuer_wen, was, wozu, konsequenz, qualitaet, 'bereit', ersteller, erstellt, geaendert "
                       "FROM eintraege WHERE id = ?", (story,))


class Basis(Helfer, FirmaTest):
    pass


class AdhocEbene(Basis):
    def test_t71_adhoc_ohne_eigner_und_kante_verweigert(self):
        story = self.story_bereit()
        for feld in ("was", "erwartet", "empfaenger", "blockiert"):
            for leer in ("", "  ", None):
                self.verweigert(f"pflichtfeld_leer:{feld}", self.anlegen, story, **{feld: leer})
        for unbekannt in ("niemand", "architekt-kommissarisch"):
            self.verweigert("empfaenger_unbekannt", self.anlegen, story, empfaenger=unbekannt)
        self.verweigert("story_unbekannt", self.anlegen, "S-999")
        self.assertEqual(self.zeile("SELECT COUNT(*) FROM eintraege WHERE ebene = 'adhoc'")[0], 0)
        self.assertEqual(self.zeile("SELECT COUNT(*) FROM story_vorgaenger")[0], 0)

    def test_anlegen_schreibt_knoten_und_kante(self):
        story = self.story_bereit()
        kennung = self.anlegen(story)
        eintrag = self.zeile("SELECT * FROM eintraege WHERE id = ?", kennung)
        self.assertEqual((eintrag["ebene"], eintrag["status"], eintrag["parent"], eintrag["sprint"] or "", eintrag["planung"], eintrag["team"]),
                         ("adhoc", "bereit", None, "", "", None))
        self.assertEqual(self.zeile("SELECT frist_min FROM adhoc WHERE id = ?", kennung)[0], None)
        with kern.lesen() as db:
            self.assertEqual(planung.vorgaenger_offen(db, story), [kennung])
            self.assertEqual(planung._kanten(db, story), [], "kein Planinhalt")
            self.assertEqual([z for z in p2_pruefmodell._story_kanten(db) if kennung in z], [], "auch nicht im P2-Paket")
            g = ablaufgraph.graph(db, planung.planung_von(db, story)["id"])
            self.assertEqual((g["knoten"][f"adhoc:{kennung}"]["erfuellt"], (f"adhoc:{kennung}", f"story:{story}") in g["kanten"]), (False, True))
            self.assertNotIn(f"story:{kennung}", g["knoten"])
        with self.als("a1-autor-1"):
            self.nein(backlog.ziehen(story), "vorgaenger_offen")
            self.assertEqual(self.ok(backlog.lesen(kennung))["ebene"], "adhoc")
        self.schliessen(kennung)
        with self.als("a1-autor-1"):
            self.ok(backlog.ziehen(story))
        eintrag = self.letzter("adhoc.abschliessen")
        self.assertNotIn("Testkonto", json.dumps(eintrag, ensure_ascii=False))

    def test_anlegen_nur_tandem_der_einheit_und_takt(self):
        story = self.story_bereit()
        for fremd in ("a1-po", "a1-autor-1", "stabs-agent", "unternehmensarchitekt", "gruender", "einheit-q-po", "niemand", ""):
            self.verweigert("adhoc_nicht_erlaubt", self.anlegen, story, akteur=fremd)
        self.verweigert("adhoc_nicht_erlaubt", self.anlegen, story, akteur=adhoc.TAKT, impuls="SI-1")
        for darf in (E_PO, E_AM, adhoc.TAKT):
            self.anlegen(story, akteur=darf)

    def test_abschliessen_nur_eigner_mit_beleg(self):
        story = self.story_bereit()
        kennung = self.anlegen(story, empfaenger="gruender")
        for fremd in (E_PO, "stabs-agent", "unternehmensarchitekt", "a1-po"):
            self.verweigert("nicht_eigner", self.schliessen, kennung, akteur=fremd)
        self.verweigert("pflichtfeld_leer:beleg", self.schliessen, kennung, akteur="gruender", beleg=" ")
        self.verweigert("adhoc_unbekannt", self.schliessen, story, akteur="gruender")
        self.schliessen(kennung, akteur="gruender")
        self.verweigert("status_falsch", self.schliessen, kennung, akteur="gruender")

    def test_kein_anderes_verb_endet_den_adhoc_oder_seine_kante(self):
        story = self.story_bereit()
        kennung = self.anlegen(story)
        with self.als(E_PO):
            self.nein(backlog.abnehmen(kennung, "fertig"), "adhoc_nur_eigner")
        with self.als("a1-autor-1"):
            self.nein(backlog.ziehen(kennung), "adhoc_nur_eigner")
        with self.als("a1-po"):
            self.nein(planung.story_vorgaenger_entfernen(story, kennung), "adhoc_nur_eigner")
            self.nein(backlog.eintrag_anlegen("adhoc", "w", "f", "w", "k", "q"), "ebene_ungueltig")
        with self.als(None):
            self.nein(backlog.verwerfen_mensch("gruender", kennung, "weg"), "adhoc_nur_eigner")
        self.assertEqual(self.zeile("SELECT status FROM eintraege WHERE id = ?", kennung)[0], "bereit")

    def test_blockierte_story_am_ende_verweigert(self):
        story = self.story_bereit()
        with kern.transaktion() as db:
            db.execute("UPDATE eintraege SET status = 'verworfen' WHERE id = ?", (story,))
        self.verweigert("status_falsch", self.anlegen, story)

    def test_t42_gleiche_sache_neuer_vorgang_grenze(self):
        story = self.story_bereit()
        anderer = self.story_bereit()
        vorgaenge = [self.anlegen(story), self.anlegen(story), self.anlegen(story)]
        kern.konfiguration_setzen(bus_schleife_max=2)
        with self.als("a1-autor-1"):
            for vorgang in vorgaenge[:2]:
                self.ok(bus.code_senden("a1-po", "info.share", vorgang))
            self.nein(bus.code_senden("a1-po", "info.share", vorgaenge[2]), "schleife")
            self.nein(bus.code_senden("a1-po", "info.share", story), "schleife")
            self.ok(bus.code_senden("a1-teamcoach", "info.share", vorgaenge[2]))  # anderes Paar
            self.ok(bus.code_senden("a1-po", "info.share", anderer))  # anderer Gegenstand
        with self.als("a1-po"):
            self.nein(bus.code_senden("a1-autor-1", "info.share", vorgaenge[2]), "schleife")

    def test_t42_nachricht_und_termin_zur_sache_beginnen_die_grenze_nicht_neu(self):
        story, anderer = self.story_bereit(), self.story_bereit()
        kern.konfiguration_setzen(bus_schleife_max=2)
        with self.als("a1-autor-1"):
            eins = self.ok(bus.code_senden("a1-po", "info.share", story))["id"]
            zwei = self.ok(bus.code_senden("a1-po", "info.share", eins))["id"]
            with kern.transaktion() as db:
                db.execute("INSERT INTO termine (id, thema, story, runden, teilnehmer, zeitpunkt, status, von, erstellt) "
                           "VALUES ('T-900', 'Thema', ?, 1, '[]', ?, 'angefragt', 'a1-autor-1', ?)", (story, kern.jetzt_iso(), kern.jetzt_iso()))
                db.execute("INSERT INTO verben (id, verb, gegenstand, kette, lauf, einheit, grund, daten, agent, instanz, status, ts) "
                           "VALUES ('V-900', 'inform', ?, '', '', '', 'Grund', '{}', 'stabs-agent', '', 'geschlossen', ?)", (zwei, kern.jetzt_iso()))
            for vorgang in (zwei, "T-900", "V-900"):
                self.nein(bus.code_senden("a1-po", "info.share", vorgang), "schleife")
            self.ok(bus.code_senden("a1-po", "info.share", anderer))

    def test_t42_freigabe_fuehrt_zu_ihrer_sache(self):
        story = self.story_bereit()
        with kern.transaktion() as db:
            for kennung, wert in (("A-901", json.dumps({"eintrag": story})), ("A-902", json.dumps({"planung": "PL-9", "plan_hash": "x"})), ("A-903", "{}"), ("A-904", "{}")):
                spalten = {"id": kennung, "gegenstand": wert}
                pflicht = [s for s in db.execute("PRAGMA table_info(freigaben)") if s["notnull"] and s["dflt_value"] is None and s["name"] not in spalten]
                spalten.update({s["name"]: 0 if s["type"] in ("INTEGER", "REAL") else "x" for s in pflicht})
                db.execute(f"INSERT INTO freigaben ({', '.join(spalten)}) VALUES ({', '.join('?' * len(spalten))})", tuple(spalten.values()))
            self.assertEqual([bus.gegenstand(db, f"A-90{n}") for n in (1, 2, 3, 4)], [story, "PL-9", "A-903", "A-904"], "ohne Sache zählt jede für sich")

    def test_t42_termin_und_verb_ohne_sache_beginnen_die_grenze_nicht_neu(self):
        story = self.story_bereit()
        ts = kern.jetzt_iso()
        with kern.transaktion() as db:
            for nummer, von in ((901, "a1-autor-1"), (902, "a1-autor-1"), (903, "a1-po"), (904, "planung")):
                db.execute("INSERT INTO termine (id, thema, story, runden, teilnehmer, zeitpunkt, status, von, erstellt) "
                           "VALUES (?, 'Thema', '', 1, '[]', ?, 'angefragt', ?, ?)", (f"T-{nummer}", ts, von, ts))
            for nummer, text in ((901, "Frage zur Story"), (902, "Frage zur Story, neu formuliert"), (903, "S-999")):
                db.execute("INSERT INTO verben (id, verb, gegenstand, kette, lauf, einheit, grund, daten, agent, instanz, status, ts) "
                           "VALUES (?, 'inform', ?, '', '', '', 'Grund', '{}', 'stabs-agent', '', 'geschlossen', ?)", (f"V-{nummer}", text, ts))
        with kern.lesen() as db:
            t, v = [bus.gegenstand(db, f"T-90{n}") for n in (1, 2, 3, 4)], {bus.gegenstand(db, f"V-90{n}") for n in (1, 2, 3)}
        self.assertEqual((t[0] == t[1], t[0] == t[2], t[3], len(v)), (True, False, "T-904", 1))
        kern.konfiguration_setzen(bus_schleife_max=2)
        with self.als("a1-autor-1"):
            self.ok(bus.code_senden("a1-po", "info.share", "T-901"))
            self.ok(bus.code_senden("a1-po", "info.share", "T-902"))
            # O165f (k1, k5: geänderte Erwartung): Derselbe Code ohne Text zu T-902 ist wieder `duplikat` (wie bis O165b, O165c erwartete hier `schleife`);
            # dass die Grenze über T-901 und T-902 hält, zeigt ein anderer Code zu T-902.
            self.assertEqual(self.nein(bus.code_senden("a1-po", "info.share", "T-902"), "duplikat")["daten"]["nachricht_id"][:2], "N-")
            self.nein(bus.code_senden("a1-po", "info.request.clarification", "T-902"), "schleife")
            for vorgang in ("V-901", "V-902"):
                self.ok(bus.code_senden("a1-po", "info.share", vorgang))
            self.nein(bus.code_senden("a1-po", "info.share", "V-903"), "schleife")
            self.ok(bus.code_senden("a1-po", "info.share", story))

    def _verb_ohne_sache(self, *nummern):
        with kern.transaktion() as db:
            for nummer in nummern:
                db.execute("INSERT INTO verben (id, verb, gegenstand, kette, lauf, einheit, grund, daten, agent, instanz, status, ts) "
                           "VALUES (?, 'inform', 'Frage', '', '', '', 'Grund', '{}', 'stabs-agent', '', 'geschlossen', ?)", (f"V-{nummer}", kern.jetzt_iso()))

    def _zurueckdatieren(self, stunden):
        with kern.transaktion() as db:
            db.execute("UPDATE nachrichten SET erstellt = ?", (kern.in_minuten(-60 * stunden),))

    def test_t42_altbestand_zaehlt_nur_je_vorgang(self):
        """S-593: Vor der neuen Zählung Gesendetes sperrt weder die Sache noch den Topf; je Vorgang gilt die Grenze weiter."""
        story = self.story_bereit()
        adhoc_, neu = self.anlegen(story), [self.anlegen(story) for _ in range(3)]
        self._verb_ohne_sache(901, 902)
        kern.konfiguration_setzen(bus_schleife_max=2)
        with self.als("a1-autor-1"):
            for vorgang in (adhoc_, "V-901"):
                for code in ("info.share", "escalation.raise"):
                    self.ok(bus.code_senden("a1-po", code, vorgang))
            self._zurueckdatieren(1)  # vor dem Schritt, aber im Fenster des Topfs
            self.nein(bus.code_senden("a1-po", "info.system.notice", adhoc_), "schleife")
            self.nein(bus.code_senden("a1-po", "info.system.notice", "V-901"), "schleife")
            self.ok(bus.code_senden("a1-po", "info.share", "V-902"))
            for vorgang in neu[:2]:
                self.ok(bus.code_senden("a1-po", "info.share", vorgang))
            self.nein(bus.code_senden("a1-po", "info.share", neu[2]), "schleife")

    def test_t42_topf_ohne_sache_laeuft_nicht_ewig_voll(self):
        """S-593: Der Topf zählt gleitend, eine Sache (Story) dagegen ohne Fenster, ebenso jeder Vorgang."""
        story = self.story_bereit()
        eins, zwei = self.anlegen(story), self.anlegen(story)
        self._verb_ohne_sache(901, 902)
        kern.konfiguration_setzen(bus_schleife_max=1)
        with kern.transaktion() as db:
            db.execute("UPDATE migrationen SET ts = '2020-01-01T00:00:00+00:00' WHERE name = ?", (bus.ZAEHLBEGINN_SCHRITT,))
        with self.als("a1-autor-1"):
            for vorgang in (eins, "V-901"):
                self.ok(bus.code_senden("a1-po", "info.share", vorgang))
            self._zurueckdatieren(bus.OHNE_SACHE_STUNDEN - 1)
            self.nein(bus.code_senden("a1-po", "info.share", "V-902"), "schleife")
            self._zurueckdatieren(bus.OHNE_SACHE_STUNDEN + 1)
            self.ok(bus.code_senden("a1-po", "info.share", "V-902"))
            self.nein(bus.code_senden("a1-po", "info.share", zwei), "schleife")
            self.nein(bus.code_senden("a1-po", "escalation.raise", "V-901"), "schleife")

    def test_t42_neu_vermerkte_migrationen_beginnen_die_zaehlung_nicht_neu(self):
        """S-593: Setzt ein alter Prozess den Stempel zurück, trägt `migrationen` neue Zeiten; gezählt wird weiter ab dem ersten Vermerk, ohne ihn alles."""
        story = self.story_bereit()
        vorgaenge = [self.anlegen(story) for _ in range(3)]
        kern.konfiguration_setzen(bus_schleife_max=1)
        frueh = "2020-01-01T00:00:00+00:00"
        with kern.transaktion() as db:
            db.execute("UPDATE migrationen SET ts = ? WHERE name = ?", (frueh, bus.ZAEHLBEGINN_SCHRITT))
            db.execute("UPDATE bus_zaehlbeginn SET ts = ? WHERE schritt = ?", (frueh, bus.ZAEHLBEGINN_SCHRITT))
        with self.als("a1-autor-1"):
            self.ok(bus.code_senden("a1-po", "info.share", vorgaenge[0]))
            self._zurueckdatieren(48)
            with kern.transaktion() as db:
                db.execute(f"PRAGMA user_version={kern.USER_VERSION_ALT - 1}")
            with kern.lesen() as db:
                self.assertGreater(db.execute("SELECT ts FROM migrationen WHERE name = ?", (bus.ZAEHLBEGINN_SCHRITT,)).fetchone()[0], frueh, "neu vermerkt")
                self.assertEqual(db.execute("SELECT ts FROM bus_zaehlbeginn").fetchone()[0], frueh)
            self.nein(bus.code_senden("a1-po", "info.share", vorgaenge[1]), "schleife")
            with kern.transaktion() as db:
                db.execute("DELETE FROM bus_zaehlbeginn")
            self.nein(bus.code_senden("a1-po", "info.share", vorgaenge[2]), "schleife")

    def test_gegenstand_endet_auch_im_kreis(self):
        with kern.transaktion() as db:
            eins = bus.systemnachricht(db, "takt", "a1-po", bus.AUFTRAG, "x")
            zwei = bus.systemnachricht(db, "takt", "a1-po", bus.AUFTRAG, eins)
            db.execute("UPDATE nachrichten SET vorgang = ? WHERE id = ?", (zwei, eins))
            self.assertEqual(bus.gegenstand(db, eins), bus.gegenstand(db, zwei))
            self.assertEqual([bus.gegenstand(db, v) for v in ("S-999", "N-999", "systemblick:PL-1:A")], ["S-999", "N-999", "systemblick:PL-1:A"])

    def test_zaehlung_findet_jede_luecke(self):
        story = self.story_bereit()
        kennung = self.anlegen(story)
        with kern.transaktion() as db:
            db.execute("UPDATE adhoc SET empfaenger = 'niemand' WHERE id = ?", (kennung,))
        self.assertEqual(self.ohne_eigner(), 1)
        with kern.transaktion() as db:
            db.execute("UPDATE adhoc SET empfaenger = 'a1-po' WHERE id = ?", (kennung,))
            db.execute("DELETE FROM story_vorgaenger WHERE vorgaengerin = ?", (kennung,))
        self.assertEqual(self.ohne_eigner(), 1)
        with kern.transaktion() as db:
            db.execute("DELETE FROM adhoc WHERE id = ?", (kennung,))
        self.assertEqual(self.ohne_eigner(), 1)

    def test_tabelle_nimmt_keine_leeren_pflichtfelder(self):
        for werte in (("AH-9", " ", "a1-po", "S-1"), ("AH-9", "x", "", "S-1"), ("AH-9", "x", "a1-po", "")):
            with self.assertRaises(sqlite3.IntegrityError), kern.transaktion() as db:
                db.execute("INSERT INTO adhoc (id, erwartet, empfaenger, blockiert) VALUES (?, ?, ?, ?)", werte)


class ProbefirmaAdhoc(Helfer, DurchlaufTest):
    """S-590 k1: der Durchlauf der Probefirma, alle Rollen als Stubs, mit einem Adhoc an ihrer Story."""

    def test_probefirma_adhoc_ohne_eigner_null(self):
        self.freigeben()
        kennung = self.anlegen(self.story, was=probefirma.fixture()["story"]["kriterien"][0]["messbar"])
        self.verweigert("pflichtfeld_leer:empfaenger", self.anlegen, self.story, empfaenger="")
        self.assertEqual(self.ohne_eigner(), 0)
        with self.als("a1-autor-1"):
            self.nein(backlog.ziehen(self.story), "vorgaenger_offen")
        self.schliessen(kennung)
        self.durchlaufen()
        self.assertEqual((self.status(self.feature), self.status(kennung)), ("abgenommen", "abgenommen"))
        self.assertEqual(self.ohne_eigner(), 0)
        self.loser_eintrag(self.story)
        self.assertEqual(self.ohne_eigner(), 1, "Gegenprobe: die Zählung findet einen Adhoc ohne Eigner")


class OhneEignerImTakt(Basis):
    """S-590: Die Zählung läuft im Durchgang des Takts, nicht nur im Test."""

    def meldungen(self):
        with kern.lesen() as db:
            return [tuple(z) for z in db.execute("SELECT an, code, decke FROM nachrichten WHERE vorgang = ? ORDER BY rowid", (adhoc.OHNE_EIGNER_MARKE,))]

    def schalten(self, wert):
        kern.konfiguration_setzen(konsequenzautomat=wert)

    def test_takt_meldet_jede_neue_zahl_einmal(self):
        story = self.story_bereit()
        self.loser_eintrag(story)
        self.schalten(True)
        for _ in range(2):
            self.ok(takt.einmal())
        self.assertEqual(self.meldungen(), [(kern.STAB_AGENT, "info.system.notice", "ask")])
        with kern.transaktion() as db:
            db.execute("DELETE FROM eintraege WHERE id = 'AH-999'")
        self.ok(takt.einmal())
        self.loser_eintrag(story)
        self.ok(takt.einmal())
        self.assertEqual(len(self.meldungen()), 2, "nach null zählt ein neuer Fall neu")

    def verlieren(self, kennung, an="niemand"):
        with kern.transaktion() as db:
            db.execute("UPDATE adhoc SET empfaenger = ? WHERE id = ?", (an, kennung))

    def test_neuer_fall_bei_gleicher_zahl_und_start(self):
        story = self.story_bereit()
        eins, zwei = self.anlegen(story), self.anlegen(story, was="Zweites Anliegen")
        self.schalten(True)
        self.verlieren(eins)
        self.assertEqual(adhoc.zaehlen(), 1)
        self.verlieren(eins, "a1-po")
        self.verlieren(zwei)
        self.assertEqual((adhoc.zaehlen(), len(self.meldungen())), (1, 2), "gleiche Zahl, neuer Fall")
        self.verlieren(eins)
        self.assertEqual((adhoc.zaehlen(), len(self.meldungen())), (2, 3))
        self.verlieren(eins, "a1-po")
        self.assertEqual((adhoc.zaehlen(), len(self.meldungen())), (1, 3), "der alte Fall kommt nicht noch einmal")
        with self.als(None):
            self.ok(launcher.oeffnen("gruender"))
        takt._alte_versuche_entfernen([])
        self.assertEqual((adhoc.zaehlen(), len(self.meldungen())), (1, 3), "auch nicht nach einem Start")

    def test_marke_ist_keine_stehende_arbeit(self):
        self.loser_eintrag(self.story_bereit())
        self.schalten(True)
        self.assertEqual(adhoc.zaehlen(), 1)
        with kern.lesen() as db:
            self.assertEqual([s for s in backlog.gemeldet_aktuell(db) if s.startswith(adhoc.OHNE_EIGNER_MARKE)], [])

    def test_ausschalten_raeumt_die_marke(self):
        self.loser_eintrag(self.story_bereit())
        for wert in (True, False):
            self.schalten(wert)
            adhoc.zaehlen()
        self.assertIsNone(self.zeile("SELECT 1 FROM takt_versuche WHERE schluessel = ?", adhoc.OHNE_EIGNER_MARKE))

    def test_negativ_abgenommen_oder_story_am_ende_zaehlt_nicht(self):
        story = self.story_bereit()
        eins, zwei = self.anlegen(story), self.anlegen(story, was="Zweites Anliegen")
        self.schliessen(eins)
        self.verlieren(eins)
        self.assertEqual(self.ohne_eigner(), 0)
        self.verlieren(zwei)
        self.assertEqual(self.ohne_eigner(), 1)
        with kern.transaktion() as db:
            db.execute("UPDATE eintraege SET status = 'verworfen' WHERE id = ?", (story,))
        self.assertEqual(self.ohne_eigner(), 0)

    def test_negativ_schalter_aus_oder_jeder_mit_eigner(self):
        story = self.story_bereit()
        self.anlegen(story)
        self.schalten(True)
        self.ok(takt.einmal())
        self.assertEqual(self.meldungen(), [])
        self.loser_eintrag(story)
        for wert in (False, "true", 1):
            self.schalten(wert)
            self.ok(takt.einmal())
        self.assertEqual(self.meldungen(), [])
        self.assertIsNone(self.zeile("SELECT 1 FROM takt_versuche WHERE schluessel = ?", adhoc.OHNE_EIGNER_MARKE))


class ImpulsMindestAdhoc(Basis):
    """S-591 (G-36). Den Impuls selbst gibt der Konsequenzautomat (S-582); hier die Regel, die er in seiner Transaktion aufruft."""
    EINER = {"was": "Testdaten klären", "erwartet": "Testdaten liegen vor", "erwartet_typ": "befund", "empfaenger": "a1-po"}

    def impuls(self, story, *adhocs, akteur=E_PO, kennung="SI-1"):
        with self.als("stabs-agent"), kern.transaktion() as db:
            return adhoc.zum_konsequenzimpuls(db, akteur, kennung, story, list(adhocs))

    def erfuellt(self, kennung="SI-1"):
        with kern.lesen() as db:
            return adhoc.impuls_erfuellt(db, kennung)

    def test_impuls_mindest_adhoc(self):
        story = self.story_bereit()
        self.verweigert("adhoc_leer", self.impuls, story)
        self.assertFalse(self.erfuellt(), "ohne Adhoc nie erfüllt")
        eins, zwei = self.impuls(story, self.EINER, {**self.EINER, "empfaenger": E_AM})
        self.assertFalse(self.erfuellt())
        self.schliessen(eins)
        self.assertFalse(self.erfuellt())
        self.schliessen(zwei, akteur=E_AM)
        self.assertTrue(self.erfuellt())
        self.assertFalse(self.erfuellt("SI-2"))
        self.assertFalse(self.erfuellt(""))

    def test_ungueltiger_adhoc_legt_keinen_an(self):
        story = self.story_bereit()
        for grund, fehler in (("pflichtfeld_leer:erwartet_typ", {"erwartet_typ": ""}), ("erwartet_typ_unbekannt", {"erwartet_typ": "gefühl"}),
                              ("erwartet_platzhalter", {"erwartet": "tbd"}), ("empfaenger_unbekannt", {"empfaenger": "niemand"}),
                              ("pflichtfeld_leer:erwartet", {"erwartet": " "})):
            self.verweigert(grund, self.impuls, story, self.EINER, {**self.EINER, **fehler})
        for ungueltig in ("Text", {"was": "nur das"}):
            self.verweigert("adhoc_ungueltig", self.impuls, story, ungueltig)
        self.verweigert("adhoc_nicht_erlaubt", self.impuls, story, self.EINER, akteur="stabs-agent")
        self.verweigert("pflichtfeld_leer:impuls", self.impuls, story, self.EINER, kennung="")
        self.assertEqual(self.zeile("SELECT COUNT(*) FROM eintraege WHERE ebene = 'adhoc'")[0], 0)

    def test_beleg_muss_zum_typ_passen(self):
        story = self.story_bereit()
        (self.home / "beleg.txt").write_text("gemessen", encoding="utf-8")
        (self.home / "leer.txt").write_text("", encoding="utf-8")
        faelle = {"befund": ("Zugang geprüft, Konto aktiv", ()), "zahl": ("12,5", ("zwölf", "nan", "inf")), "urteil": ("erfuellt", ("nicht_erfuellt", "ja")),
                  "datei": ("beleg.txt", ("leer.txt", "fehlt.txt", "../beleg.txt", str(self.home / "beleg.txt")))}
        for typ, (gut, schlecht) in faelle.items():
            kennung, = self.impuls(story, {**self.EINER, "erwartet_typ": typ})
            for beleg in ("ok", "TODO", "-", "folgt.", "..."):
                self.verweigert("beleg_platzhalter", self.schliessen, kennung, beleg=beleg)
            for beleg in schlecht:
                self.verweigert("beleg_passt_nicht", self.schliessen, kennung, beleg=beleg)
            self.schliessen(kennung, beleg=gut)
            summe = hashlib.sha256(b"gemessen").hexdigest() if typ == "datei" else None
            self.assertEqual(self.letzter("adhoc.abschliessen")["daten"].get("datei_sha256"), summe, "die Kette bindet den Inhalt der Datei")

    def test_typen_gleich_tabelle(self):
        self.assertRegex(kern.SCHEMA, r"erwartet_typ IN \('" + "', '".join(adhoc.ERWARTET_TYPEN) + r"'\)")


class WeckTabelleAdhoc(Basis):
    """S-592 (G-12 Teil C-E2). Die ausgelieferte Zeile weckt (S-869); die Tests setzen sie über die Daten ausdrücklich."""

    def setUp(self):
        super().setUp()
        self.zeile_setzen(weckt=True)

    def geweckt(self):
        return [(a["agent"], a["gegenstand"]) for a in takt.faellige_arbeit()[0] if a["art"] == "adhoc"]

    def gruende(self, gegenstand):
        return [u["grund"] for u in takt.faellige_arbeit()[1] if u["gegenstand"] == gegenstand]

    def zeile_setzen(self, **werte):
        pfad = self.home / "laufzeit" / "modell.json"
        modell = json.loads(pfad.read_text(encoding="utf-8"))
        next(z for z in modell["platforms"]["wecken"] if z["id"] == "adhoc").update(werte)
        schreibe_json(pfad, modell)

    def test_weck_tabelle_adhoc_teil(self):
        story = self.story_bereit()
        self.assertIs(next(z["weckt"] for z in WECKEN if z["id"] == "adhoc"), True, "ausgeliefert eingeschaltet (S-869, SW-36, Werte-Termin 19.12.2026)")
        self.assertEqual(self.geweckt(), [])
        eins, zwei = self.anlegen(story), self.anlegen(story, empfaenger=E_AM)
        self.assertEqual(self.geweckt(), [("a1-po", eins), (E_AM, zwei)])
        self.zeile_setzen(weckt=False)
        self.assertEqual(self.geweckt(), [])
        self.assertEqual(self.gruende(eins), ["weckregel_aus"])
        self.zeile_setzen(weckt=True, wer="t_po")
        self.assertEqual(self.gruende(eins), ["weckregel_wer_unbekannt"])
        self.zeile_setzen(wer="empfaenger")
        self.schliessen(eins)
        self.assertEqual(self.geweckt(), [(E_AM, zwei)])

    def test_mensch_und_architekt_werden_nicht_geweckt(self):
        story = self.story_bereit()
        for empfaenger in ("gruender", "unternehmensarchitekt"):
            kennung = self.anlegen(story, empfaenger=empfaenger)
            self.assertEqual(self.gruende(kennung), ["adhoc_empfaenger_nicht_geweckt"])
        self.assertEqual(self.geweckt(), [])

    def test_laufender_lauf_und_story_am_ende_wecken_nicht(self):
        story = self.story_bereit()
        kennung = self.anlegen(story)
        self.assertTrue(kern.sperre_nehmen("a1-po", kennung, "run-laeuft", minuten=60))
        self.assertEqual(self.geweckt(), [])
        self.assertEqual(self.gruende(kennung), ["laeuft"])
        kern.sperre_loesen("a1-po", kennung, "run-laeuft")
        self.assertEqual(self.geweckt(), [("a1-po", kennung)])
        with kern.transaktion() as db:
            db.execute("UPDATE eintraege SET status = 'verworfen' WHERE id = ?", (story,))
        self.assertEqual(self.geweckt(), [])

    def test_zurueckgestellt_aussenschritt_und_vormerkung_wecken_nicht(self):
        """Wie bei der Story selbst, gleich ob der Adhoc oder die Story gemeint ist, die er blockiert."""
        story = self.story_bereit()
        kennung = self.anlegen(story)
        for gegenstand in (kennung, story):
            with mock.patch.object(takt, "_zurueckgestellt", return_value={gegenstand}):
                self.assertEqual((self.geweckt(), self.gruende(kennung)), ([], ["zurueckgestellt"]))
            with mock.patch.object(takt.aussen, "wartend", return_value={gegenstand: "AS-1"}):
                self.assertEqual((self.geweckt(), self.gruende(kennung)), ([], ["aussenschritt"]))
        with mock.patch.object(backlog, "vorgemerkt", return_value={story: "VV-1"}):
            self.assertEqual((self.geweckt(), self.gruende(kennung)), ([], ["verwerfen_vorgemerkt"]))
        self.assertEqual(self.geweckt(), [("a1-po", kennung)])

    def test_defer_am_adhoc_stellt_ihn_zurueck(self):
        kennung = self.anlegen(self.story_bereit())
        rahmen.festlegen("mensch:gruender")
        self.ok(rahmen.verb("defer", kennung, "warten", kette="K-1", bedingung=kern.in_minuten(2880)))
        self.assertEqual((self.geweckt(), self.gruende(kennung)), ([], ["zurueckgestellt"]))

    def test_ziel_und_zielsperre_der_blockierten_story(self):
        story = self.story_bereit()
        kennung = self.anlegen(story)
        with kern.lesen() as db:
            ziel = buchung.ziel_von(db, story)
            self.assertEqual((bool(ziel), buchung.ziel_von(db, kennung)), (True, ziel))
        arbeit = next(a for a in takt.faellige_arbeit()[0] if a["art"] == "adhoc")
        m, gefragt = kern.modell(), []
        with mock.patch.object(takt.launcher, "budget_rest", return_value=(1.0, None)), \
                mock.patch.object(takt.controlling, "wochenbudget_stand", return_value=None), \
                mock.patch.object(takt.controlling, "zielbudget_fehlt", side_effect=lambda db, z, topf: gefragt.append(z) or "PL-1"):
            self.assertEqual(takt._hindernis(arbeit, m), "zielbudget_fehlt")
        self.assertEqual(gefragt, [ziel])
        self.lauf_buchen("run-adhoc", agent="a1-po", story=kennung, kosten=0.5)
        self.assertEqual(self.zeile("SELECT ziel FROM laeufe WHERE run = 'run-adhoc'")[0], ziel)

    def test_auftrag_ohne_freitext(self):
        story = self.story_bereit()
        self.anlegen(story, was="GEHEIMES ANLIEGEN")
        text = next(a["auftrag"] for a in takt.faellige_arbeit()[0] if a["art"] == "adhoc")
        self.assertNotIn("GEHEIMES", text)
        self.assertIn(story, text)


class VorgangIstKennung(Basis):
    """S-593 (H-43)."""

    def test_vorgang_kennung(self):
        story = self.story_bereit()
        kennung = self.anlegen(story)
        with self.als("a1-autor-1"):
            for text in ("Frage zur Story", f"{story} Rückfrage", f" {story}", f"{story}\n", "S-0", "S-01", "s-1", "ABCD-1", "S-1:k1", "auftrag:abc", "notbremse"):
                self.nein(bus.code_senden("a1-po", "info.share", text), "vorgang_keine_kennung")
            for unbekannt in ("S-999", "F-999", "Z-999", "AH-999", "PL-999", "AS-999", "A-999", "T-999", "N-999", "V-999", "ML-999", "BF-999",
                              "V-1", "X-7", "QQQ-1", "D-1", "SI-1", "ABC-123456789"):
                self.nein(bus.code_senden("a1-po", "info.share", unbekannt), "vorgang_unbekannt")
            for gut in (story, kennung):
                self.ok(bus.code_senden("a1-po", "info.share", gut))
            self.nein(bus.code_senden("a1-po", "info.share", " "), "pflichtfeld_leer:vorgang")
        self.assertEqual(self.zeile("SELECT COUNT(*) FROM nachrichten WHERE von = 'a1-autor-1'")[0], 2)
        self.vorgaenge(1)
        with self.als("a1-autor-1"):
            self.ok(bus.code_senden("a1-po", "info.share", "V-1"))  # die Zeile gibt es jetzt
            self.nein(bus.code_senden("a1-po", "info.share", "V-2"), "vorgang_unbekannt")

    def test_vorgang_der_plattform_setzt_nur_der_empfaenger_fort(self):
        with kern.transaktion() as db:
            bus.systemnachricht(db, "takt", "a1-po", bus.AUFTRAG, "systemblick:PL-1:A")
        with self.als("a1-teamcoach"):
            self.nein(bus.code_senden("a1-autor-1", "info.share", "systemblick:PL-1:A"), "vorgang_keine_kennung")
        with self.als("a1-po"):
            self.ok(bus.code_senden("a1-teamcoach", "info.share", "systemblick:PL-1:A"))
        with self.als("a1-teamcoach"):  # von einem Agenten weitergegeben ist er noch kein Vorgang der Plattform
            self.nein(bus.code_senden("a1-autor-1", "info.share", "systemblick:PL-1:A"), "vorgang_keine_kennung")

    def test_auftrag_des_menschen_mit_vorgang(self):
        self.vorgaenge(1)
        datei = self.home / "auftrag.md"
        datei.write_text("Bitte prüfen", encoding="utf-8")
        with self.als(None):
            self.nein(bus.auftrag_an_mensch("gruender", "a1-po", str(datei), vorgang="Bitte um Prüfung"), "vorgang_keine_kennung")
            self.nein(bus.auftrag_an_mensch("gruender", "a1-po", str(datei), vorgang="S-999"), "vorgang_unbekannt")
            self.ok(bus.auftrag_an_mensch("gruender", "a1-po", str(datei), vorgang="V-1"))
            self.ok(bus.auftrag_an_mensch("gruender", "a1-teamcoach", str(datei)))

    def test_systemblick_setzt_der_adressat_fort(self):
        """Der echte Systemblick kommt unter dem Namen des E-AM; sein Adressat antwortet unter demselben Vorgang, weitergeben kann ihn niemand."""
        p = self.zwei_ziele_abgeschlossen()["p"]
        with self.als(E_AM):
            self.ok(systemblick.systemblick_melden(p, "A", [{"adressat": "querschnitt", "text": "Zweiter Prüfer"}]))
        vorgang = systemblick.vorgang(p, "A")
        with self.als("einheit-q-po"):
            self.ok(bus.code_senden(E_AM, "info.share", vorgang))
            self.ok(bus.code_senden("a1-po", "info.share", vorgang))
        with self.als("a1-po"):
            self.nein(bus.code_senden("a1-autor-1", "info.share", vorgang), "vorgang_keine_kennung")

    def test_verben_schreiben_keinen_freitext_als_vorgang(self):
        story = self.story_bereit()
        rahmen.festlegen("mensch:gruender")
        for verb, rest in (("escalate.gruender", {}), ("escalate.architect", {"anlass": "verb_fehlt"}), ("repair.request", {"einheit": "A", "lauf": "L-1"})):
            daten = self.ok(rahmen.verb(verb, "Frage zur Story, neu formuliert", "Grund", **rest))
            self.assertEqual(self.zeile("SELECT vorgang FROM nachrichten WHERE id = ?", daten["nachricht"])[0], daten["id"])
            daten = self.ok(rahmen.verb(verb, story, "Grund", **rest))
            self.assertEqual(self.zeile("SELECT vorgang FROM nachrichten WHERE id = ?", daten["nachricht"])[0], story)
        with self.als("einheit-a-repair"):  # der Reparatur-Agent antwortet unter dem Vorgang, auch wenn der Gegenstand keine Kennung war
            for vorgang in [n["vorgang"] for n in self.ok(bus.eingang())["nachrichten"]]:
                self.ok(bus.code_senden("a1-po", "info.share", vorgang))


class Ueberfuehrung:  # S-1486: liest private Listen, läuft in internes Dokument (ebenso UeberfuehrungNegativ)
    def test_52_massnahmen_ueberfuehrt(self):
        """52 Einträge, 0 ohne Eigner, sha256 der Sichtungsliste gleich dem hier genannten."""
        self.assertEqual(sha256(original(LISTE.read_bytes().decode("utf-8"))), LISTE_SHA256)
        liste, daten = sichtungsliste(), ueberfuehrung()
        self.assertEqual(len(liste), 52)
        self.assertEqual(len(daten["eintraege"]), 52)
        self.assertEqual(ohne_eigner(daten), [])
        self.assertEqual(daten["liste"], LISTE.relative_to(REPO).as_posix())
        self.assertEqual(befunde(daten, liste), [])

    def test_jeder_eigner_ist_ein_agent_des_modells_oder_des_laufzeitteams(self):
        """Ein Agent außerhalb des Modells ist nur im Team zulässig, das zur Laufzeit entsteht; archivierte und erfundene Kennungen fallen auf."""
        self.assertEqual(eigner_ohne_agent(ueberfuehrung(), sichtungsliste()), [])

    def test_offene_felder_sind_als_offen_ausgewiesen(self):
        """Wo keine Quelle das erwartete Ergebnis oder die Kante nennt, steht null mit Grund unter `offen`; ob der Eigner noch Annahme ist, steht als Wahrheitswert da."""
        daten = ueberfuehrung()
        self.assertIsInstance(daten["eigner_annahme"], bool)
        self.assertTrue(daten["eigner_regel"].strip())
        self.assertEqual(offene_befunde(daten), [])


class UeberfuehrungNegativ:
    """Gegenproben: Jede Abweichung ergibt genau ihren Befund."""

    def setUp(self):
        self.liste = sichtungsliste()
        self.daten = copy.deepcopy(ueberfuehrung())
        self.erster = self.daten["eintraege"][0]
        self.kennung = self.erster["massnahme"]

    def test_ohne_eigner(self):
        for wert in (None, "", "  ", 7):
            with self.subTest(wert=wert):
                self.erster["eigner"] = wert
                self.assertEqual(ohne_eigner(self.daten), [self.kennung])
                self.assertIn(f"ohne_eigner:{self.kennung}", befunde(self.daten, self.liste))
        del self.erster["eigner"]
        self.assertEqual(ohne_eigner(self.daten), [self.kennung])

    def test_fehlender_eintrag(self):
        self.daten["eintraege"].pop(0)
        self.assertEqual(befunde(self.daten, self.liste), [f"fehlt:{self.kennung}"])

    def test_doppelter_eintrag_ersetzt_keinen_fehlenden(self):
        letzter = self.daten["eintraege"].pop()["massnahme"]
        self.daten["eintraege"].append(copy.deepcopy(self.erster))
        self.assertEqual(len(self.daten["eintraege"]), 52)
        self.assertEqual(befunde(self.daten, self.liste), [f"fehlt:{letzter}", f"doppelt:{self.kennung}"])

    def test_massnahme_ausserhalb_der_liste(self):
        self.daten["eintraege"].append(dict(self.erster, massnahme="M-57"))
        self.assertEqual(befunde(self.daten, self.liste), ["unbekannt:M-57"])

    def test_anderer_text_ebene_oder_hash(self):
        for feld, wert, befund in (("was", "anders", "was"), ("ebene", "story", "ebene")):
            with self.subTest(feld=feld):
                daten = copy.deepcopy(self.daten)
                daten["eintraege"][0][feld] = wert
                self.assertEqual(befunde(daten, self.liste), [f"{befund}:{self.kennung}"])
        self.daten["liste_sha256"] = "0" * 64
        self.assertEqual(befunde(self.daten, self.liste), ["sha256"])

    def test_festgelegter_eigner_weicht_vom_akteur_ab(self):
        """RN-10 legt den Eigner fest: ein anderer Agent ist kein Befund, eine erfundene Kennung schon."""
        self.assertNotEqual(self.liste[self.kennung]["akteur"], "einheit-a-scout")
        self.erster["eigner"] = "einheit-a-scout"
        self.assertEqual((befunde(self.daten, self.liste), eigner_ohne_agent(self.daten, self.liste)), ([], []))
        for wert in ("b1-erfunden", "gibt-es-nicht"):
            with self.subTest(wert=wert):
                self.erster["eigner"] = wert
                self.assertEqual(eigner_ohne_agent(self.daten, self.liste), [self.kennung])

    def test_offene_felder(self):
        for feld in ("erwartet", "blockiert"):
            with self.subTest(feld=feld):
                daten = copy.deepcopy(self.daten)
                daten["eintraege"][0][feld] = "S-1"
                self.assertEqual(offene_befunde(daten), [])  # nachgetragen ist zulässig
                for wert in ("", "  ", 7, False):
                    daten["eintraege"][0][feld] = wert
                    self.assertEqual(offene_befunde(daten), [f"{feld}:{self.kennung}"])
                del daten["eintraege"][0][feld]
                self.assertEqual(offene_befunde(daten), [f"{feld}:{self.kennung}"])
                ohne_grund = copy.deepcopy(self.daten)
                del ohne_grund["offen"][feld]
                erwartet = [f"{feld}:{e['massnahme']}" for e in self.daten["eintraege"] if e[feld] is None]
                self.assertTrue(erwartet)
                self.assertEqual(offene_befunde(ohne_grund), erwartet)

    def test_liste_geaendert_oder_platzhalter_im_paket_ersetzt(self):
        text = LISTE.read_bytes().decode("utf-8")
        self.assertEqual(text.count(PLATZHALTER), 1)
        for anders in (text + " ", text.replace(PLATZHALTER, "Gruender"), text.replace("M-10", "M-9", 1)):
            self.assertNotEqual(sha256(original(anders)), LISTE_SHA256)


# --- S-590, Rechte-Teil: Schließen über Werkzeug und Befehl, hinter einem Schalter, ausgeliefert aus ----------------------------

def befehl_s590(*argumente):
    """Ein Aufruf der CLI im selben Prozess, in einer eigenen Kopie des Kontexts. Liefert die Ausgabe."""
    ausgabe = io.StringIO()
    with contextlib.redirect_stdout(ausgabe):
        contextvars.copy_context().run(cli.main, list(argumente))
    return ausgabe.getvalue()


class S590Test(Basis):
    """Den Schalter setzt hier nur die Fixture, über den Weg des Gründers im eigenen Terminal."""
    BELEG = "Zugang am Testkonto geprüft"

    def schalter_ein(self, grund="Fixture"):
        with self.als(None):
            self.ok(adhoc.einschalten_mensch("gruender", grund))

    def schalter_an(self):
        with kern.lesen() as db:
            return adhoc.schliessen_an(db)

    def schalterzeile(self, stand):
        with kern.transaktion() as db:
            db.execute("INSERT INTO adhoc_schalter (id, stand, grund, mensch, ts) VALUES (?, ?, 'g', 'gruender', ?)", (kern.neue_id(db, "AHS"), stand, kern.jetzt_iso()))

    def schalterzeilen(self):
        return self.zeile("SELECT COUNT(*) FROM adhoc_schalter")[0]

    def per_werkzeug(self, agent, kennung, beleg=BELEG):
        with self.als(agent):
            return backlog.adhoc_abschliessen(kennung, beleg)

    def per_mensch(self, mensch, kennung, beleg=BELEG):
        with self.als(None):
            return adhoc.abschliessen_mensch(mensch, kennung, beleg)

    def adhoc_status(self, kennung):
        return self.zeile("SELECT status FROM eintraege WHERE id = ?", kennung)[0]


class S590Schalter(S590Test):
    def test_s590_ausgeliefert_ist_das_schliessen_aus(self):
        self.assertIn("076_adhoc_schalter", [name for name, _ in kern.MIGRATIONEN])
        self.assertEqual(self.schalterzeilen(), 0)
        self.assertFalse(self.schalter_an())

    def test_s590_unlesbarer_oder_fremder_wert_ist_aus_und_die_letzte_zeile_gilt(self):
        for stand in ("AN", "ja", "", "true", " an", "an ", "1"):
            self.schalterzeile(stand)
            self.assertFalse(self.schalter_an(), repr(stand))
        self.schalterzeile("an")
        self.assertTrue(self.schalter_an())
        self.schalterzeile("kaputt")
        self.assertFalse(self.schalter_an(), "die letzte Zeile gilt, ein unbekannter Wert ist aus")
        leer = sqlite3.connect(":memory:")
        self.addCleanup(leer.close)
        leer.row_factory = sqlite3.Row
        self.assertFalse(adhoc.schliessen_an(leer), "ohne Tabelle aus")
        with self.assertRaises(kern.Verweigert) as fehler:
            adhoc.schliessen_pruefen(leer)
        self.assertEqual(fehler.exception.grund, "adhoc_schliessen_aus")

    def test_s590_einschalten_nur_mit_grund(self):
        with self.als(None):
            for grund in ("", "  ", None):
                self.nein(adhoc.einschalten_mensch("gruender", grund), "pflichtfeld_leer:grund")
            self.nein(adhoc.einschalten_mensch("gruender", "x" * (planung.GO_TEXT_MAX + 1)), "text_zu_lang:grund")
        self.assertEqual((self.schalterzeilen(), self.schalter_an()), (0, False))

    def test_s590_kein_agentenweg_setzt_den_schalter(self):
        """Je Richtung: Agent (Stab, Architekt, Tandem, T-PO), Architektenweg (Chat, Dauerauftrag, Vollmacht), Stab-Sitzung, fehlendes Terminal und das Sparring
        verweigern `nur_gruender_terminal`, vor jeder anderen Prüfung."""
        wege = set()
        for aufruf in (adhoc.einschalten_mensch, adhoc.ausschalten_mensch):
            for agent in (kern.STAB_AGENT, "unternehmensarchitekt", E_PO, E_AM, "a1-po"):
                with self.subTest(aufruf=aufruf.__name__, agent=agent), self.als(agent):
                    wege.add(self.nein(aufruf("gruender", "g"), "nur_gruender_terminal")["daten"]["weg"])
            for art in ("chat", "dauerauftrag", "vollmacht"):
                with self.subTest(aufruf=aufruf.__name__, art=art), kern.im_kontext(architekt(art)):
                    wege.add(self.nein(aufruf("gruender", "g"), "nur_gruender_terminal")["daten"]["weg"])
            with self.als(None), mock.patch.dict(os.environ, {"COASE_SITZUNG": "S-1"}):
                wege.add(self.nein(aufruf("gruender", "g"), "nur_gruender_terminal")["daten"]["weg"])
            with self.als(None), mock.patch.object(kern, "terminal_fehlt", lambda *a, **k: "stdin"):
                wege.add(self.nein(aufruf("gruender", "g"), "nur_gruender_terminal")["daten"]["weg"])
            with self.als(None):
                wege.add(self.nein(aufruf("sparring", "g"), "nur_gruender_terminal")["daten"]["weg"])
        self.assertEqual(wege, {"agent", "architektenweg", "sitzung", "kein_terminal", "nur_gruender"})
        self.assertEqual((self.schalterzeilen(), self.schalter_an()), (0, False))

    def test_s590_kein_agent_schaltet_ueber_den_befehl(self):
        for agent in (kern.STAB_AGENT, "unternehmensarchitekt"):
            with self.als(agent):
                for aktion in ("einschalten", "ausschalten"):
                    text = befehl_s590("adhoc", aktion, "--grund", "g")
                    self.assertTrue(text.startswith("REFUSED nur_gruender_terminal"), text)
        self.assertEqual((self.schalterzeilen(), self.schalter_an()), (0, False))

    def test_s590_schalter_ist_weder_werkzeug_noch_konfiguration_noch_vollmacht(self):
        namen = {f.werkzeug["name"] for p in profile.PLATTFORMEN for f in importlib.import_module(p).WERKZEUGE}
        # S-1664: `adhoc_ersetzen` schaltet auch nicht; es steht erst da, wenn der Gründer es in die Positivliste einträgt
        self.assertEqual({n for n in namen if "adhoc" in n} - {"adhoc_ersetzen"}, {"adhoc_abschliessen"}, "kein Werkzeug schaltet")
        self.assertFalse([n for liste in profile.werkzeug_positivliste().values() for n in liste if "adhoc" in n and n not in ("adhoc_abschliessen", "adhoc_ersetzen")])
        for handlung in ("adhoc.einschalten", "adhoc.ausschalten"):
            self.assertIsNone(handlung_weg.zeile_fuer(handlung), "keine Zeile von E-16, also keine der Vollmacht")
            self.assertIn(handlung, handlung_weg.CLI_NUR_GRUENDER)
        for handlung in ("adhoc.einschalten", "adhoc.ausschalten", "adhoc.abschliessen"):
            self.assertNotIn(handlung, dauerauftrag.HANDLUNGEN, "kein Dauerauftrag trägt es")
        self.assertIsNone(handlung_weg.AUFRUFSTELLEN["adhoc:_schalten"], "nie in der Stab-Sitzung")
        self.assertIsNone(handlung_weg.AUFRUFSTELLEN["adhoc:abschliessen_mensch"], "nie in der Stab-Sitzung")
        kern.konfiguration_setzen(adhoc_schalter="an", adhoc_schliessen=True)
        self.assertFalse(self.schalter_an(), "die Konfiguration schaltet nichts")

    def test_s590_ausschalten_nimmt_das_schliessen_zurueck(self):
        kennung = self.anlegen(self.story_bereit())
        self.schalter_ein()
        self.assertTrue(self.schalter_an())
        with self.als(None):
            self.ok(adhoc.ausschalten_mensch("gruender", "Befund im Betrieb"))
        self.assertFalse(self.schalter_an())
        self.nein(self.per_werkzeug("a1-po", kennung), "adhoc_schliessen_aus")
        self.assertEqual(self.adhoc_status(kennung), "bereit")
        ein, aus = self.letzter("adhoc.einschalten"), self.letzter("adhoc.ausschalten")
        self.assertEqual((ein["agent"], aus["agent"], ein["daten"]["stand"], aus["daten"]["stand"]), ("mensch:gruender", "mensch:gruender", "an", "aus"))
        self.assertNotIn("Befund im Betrieb", json.dumps(aus["daten"], ensure_ascii=False), "der Grund steht nur in der Tabelle")

    def test_s590_gruender_schaltet_ueber_den_befehl_ein_und_aus(self):
        with self.als(None):
            text = befehl_s590("adhoc", "einschalten", "--grund", "Gründer", "--mensch", "gruender")
        self.assertTrue(text.startswith("DECIDED"), text)
        self.assertTrue(self.schalter_an())
        with self.als(None):
            self.assertTrue(befehl_s590("adhoc", "einschalten", "--grund", "").startswith("REFUSED pflichtfeld_leer:grund"))
            self.assertTrue(befehl_s590("adhoc", "ausschalten", "--grund", "Befund").startswith("DECIDED"))
        self.assertFalse(self.schalter_an())


class S590Schliessen(S590Test):
    def test_s590_aus_bleibt_aus_werkzeug_und_befehl(self):
        story = self.story_bereit()
        fuer_agent = self.anlegen(story)
        fuer_mensch = self.anlegen(story, empfaenger="gruender", was="Zweites Anliegen")
        antwort = self.nein(self.per_werkzeug("a1-po", fuer_agent), "adhoc_schliessen_aus")
        self.assertIn("einschalten", antwort["daten"]["ersatz"])
        self.nein(self.per_werkzeug("a1-po", "AH-99"), "adhoc_schliessen_aus")  # vor jedem Lesen des Adhoc
        self.nein(self.per_mensch("gruender", fuer_mensch), "adhoc_schliessen_aus")
        with self.als(None):
            text = befehl_s590("adhoc", "abschliessen", fuer_mensch, "--beleg", "Zugang geprüft", "--mensch", "gruender")
        self.assertTrue(text.startswith("REFUSED adhoc_schliessen_aus"), text)
        self.assertEqual([self.adhoc_status(k) for k in (fuer_agent, fuer_mensch)], ["bereit", "bereit"])
        with kern.lesen() as db:
            self.assertEqual(sorted(planung.vorgaenger_offen(db, story)), sorted([fuer_agent, fuer_mensch]), "die Kanten bleiben")
        self.assertEqual([e for e in self.kette() if e["art"] in ("adhoc.abschliessen", "backlog.adhoc_abschliessen") and e["ergebnis"] == "DECIDED"], [])
        with self.als("a1-autor-1"):
            self.nein(backlog.ziehen(story), "vorgaenger_offen")

    def test_s590_eingeschaltet_schliesst_der_eigner_ueber_das_werkzeug(self):
        story = self.story_bereit()
        kennung = self.anlegen(story)
        self.schalter_ein()
        daten = self.ok(self.per_werkzeug("a1-po", kennung))
        self.assertEqual((daten["id"], daten["status"]), (kennung, "abgenommen"))
        self.assertEqual(tuple(self.zeile("SELECT status, abgenommen_von FROM eintraege WHERE id = ?", kennung)), ("abgenommen", "a1-po"))
        eintrag = self.letzter("backlog.adhoc_abschliessen")
        self.assertEqual((eintrag["agent"], eintrag["ergebnis"], eintrag["daten"]["id"]), ("a1-po", "DECIDED", kennung))
        self.assertEqual(self.letzter("adhoc.abschliessen")["daten"]["akteur"], "a1-po")
        self.assertNotIn("Testkonto", json.dumps([eintrag, self.letzter("adhoc.abschliessen")], ensure_ascii=False), "der Beleg steht nur in der Datenbank")
        with self.als("a1-autor-1"):
            self.ok(backlog.ziehen(story))

    def test_s590_nur_der_eigner_auch_nicht_architekt_und_stab(self):
        kennung = self.anlegen(self.story_bereit())
        self.schalter_ein()
        for fremd in (E_PO, E_AM, kern.STAB_AGENT, "unternehmensarchitekt", "a1-teamcoach", "a1-autor-1"):
            with self.subTest(fremd=fremd):
                self.nein(self.per_werkzeug(fremd, kennung), "nicht_eigner")
        for mensch in ("gruender", "sparring"):
            self.nein(self.per_mensch(mensch, kennung), "nicht_eigner")
        self.assertEqual(self.adhoc_status(kennung), "bereit")
        self.nein(self.per_werkzeug("a1-po", "AH-99"), "adhoc_unbekannt")
        self.nein(self.per_werkzeug("a1-po", kennung, " "), "pflichtfeld_leer:beleg")
        self.nein(self.per_werkzeug("a1-po", kennung, "ok"), "beleg_platzhalter")
        self.assertEqual(self.adhoc_status(kennung), "bereit")
        self.ok(self.per_werkzeug("a1-po", kennung))
        self.nein(self.per_werkzeug("a1-po", kennung), "status_falsch")

    def test_s590_mensch_als_eigner_schliesst_ueber_den_befehl(self):
        story = self.story_bereit()
        fuer_gruender = self.anlegen(story, empfaenger="gruender")
        fuer_sparring = self.anlegen(story, empfaenger="sparring", was="Zweites Anliegen")
        self.schalter_ein()
        self.nein(self.per_mensch("gruender", fuer_sparring), "nicht_eigner")
        self.nein(self.per_werkzeug("a1-po", fuer_gruender), "nicht_eigner")
        with self.als(None):
            text = befehl_s590("adhoc", "abschliessen", fuer_gruender, "--beleg", "Zugang geprüft", "--mensch", "gruender")
        self.assertTrue(text.startswith(f"DECIDED {fuer_gruender}"), text)
        self.assertEqual(tuple(self.zeile("SELECT status, abgenommen_von FROM eintraege WHERE id = ?", fuer_gruender)), ("abgenommen", "gruender"))
        eintrag = self.letzter("adhoc.abschliessen")
        self.assertEqual((eintrag["agent"], eintrag["art_akteur"], eintrag["daten"]["akteur"]), ("mensch:gruender", "mensch", "gruender"))
        self.ok(self.per_mensch("sparring", fuer_sparring))
        self.assertEqual(self.adhoc_status(fuer_sparring), "abgenommen")

    def test_s590_kein_agentenweg_schliesst_fuer_den_menschen(self):
        """Eingeschaltet: Agent, Architektenweg (dort gälte er sonst als Gruender), Stab-Sitzung und fehlendes Terminal schließen keinen Adhoc des Gründers."""
        kennung = self.anlegen(self.story_bereit(), empfaenger="gruender")
        self.schalter_ein()
        for agent in (kern.STAB_AGENT, "unternehmensarchitekt", "a1-po"):
            with self.subTest(agent=agent), self.als(agent):
                self.nein(adhoc.abschliessen_mensch("gruender", kennung, self.BELEG), "nur_mensch_im_eigenen_terminal")
        for art in ("chat", "dauerauftrag", "vollmacht"):
            with self.subTest(art=art), kern.im_kontext(architekt(art)):
                antwort = self.nein(adhoc.abschliessen_mensch("gruender", kennung, self.BELEG), "nur_mensch_im_eigenen_terminal")
                self.assertEqual(antwort["daten"]["weg"], "architektenweg")
        with self.als(None), mock.patch.dict(os.environ, {"COASE_SITZUNG": "S-1"}):
            self.nein(adhoc.abschliessen_mensch("gruender", kennung, self.BELEG), "nur_mensch_im_eigenen_terminal")
        with self.als(None), mock.patch.object(kern, "terminal_fehlt", lambda *a, **k: "stdin"):
            self.nein(adhoc.abschliessen_mensch("gruender", kennung, self.BELEG), "nur_mensch_im_eigenen_terminal")
        self.nein(self.per_mensch("niemand", kennung), "kein_mensch")
        self.assertEqual(self.adhoc_status(kennung), "bereit")
        self.assertEqual([e for e in self.kette() if e["art"] == "adhoc.abschliessen"], [])

    def test_s590_ausschalten_verweigert_wieder(self):
        story = self.story_bereit()
        eins, zwei = self.anlegen(story), self.anlegen(story, empfaenger="gruender", was="Zweites Anliegen")
        self.schalter_ein()
        self.ok(self.per_werkzeug("a1-po", eins))
        with self.als(None):
            self.ok(adhoc.ausschalten_mensch("gruender", "Befund im Betrieb"))
        self.nein(self.per_mensch("gruender", zwei), "adhoc_schliessen_aus")
        self.nein(self.per_werkzeug("a1-po", eins), "adhoc_schliessen_aus")  # vor status_falsch
        self.assertEqual((self.adhoc_status(eins), self.adhoc_status(zwei)), ("abgenommen", "bereit"))
        self.schalter_ein("Gegenprobe")
        self.ok(self.per_mensch("gruender", zwei))
        self.assertEqual(self.adhoc_status(zwei), "abgenommen")

    def test_s590_werkzeug_an_backlog_und_in_der_positivliste(self):
        werkzeuge = {f.werkzeug["name"]: f for f in backlog.WERKZEUGE}
        self.assertIn("adhoc_abschliessen", werkzeuge)
        self.assertFalse(werkzeuge["adhoc_abschliessen"].werkzeug["liest"])
        self.assertEqual(set(werkzeuge["adhoc_abschliessen"].werkzeug["inputSchema"]["properties"]), {"adhoc_id", "beleg"})
        liste = profile.werkzeug_positivliste()["backlog"]
        self.assertIn("adhoc_abschliessen", liste)
        self.assertEqual({n for n in liste if "adhoc" in n} - set(werkzeuge), set(), "die Liste nennt kein Werkzeug, das es nicht gibt")


if __name__ == "__main__":
    unittest.main()
