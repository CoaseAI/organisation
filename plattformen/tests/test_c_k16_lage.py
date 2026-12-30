"""S-615, S-616, S-617, S-618 (Z-40 A-k16): Lage und Stand, Retro-Protokoll, Verb je Handlung, Subagentenläufe ohne Trace-ID, Detailprotokoll mit Leserecht.
Testkatalog TESTKATALOG.md: T-78, T-79."""
import argparse
import ast
import contextlib
import contextvars
import copy
import hashlib
import io
import json
import os
import re
import shutil
import sys
import tempfile
import unittest
from datetime import timedelta
from pathlib import Path
from unittest import mock

from hilfe import PLATTFORMEN_ORDNER, FirmaTest

import falsches_claude
import test_architektweg
import test_launcher
import test_stab_sitzung  # als Modul: Seine Testklassen laufen so nicht ein zweites Mal

import architekt_lage
import ausfuehrbarkeit
import aussen
import buchung
import bus
import cli
import controlling
import dashboard
import detail
import entscheidungspflicht
import guard
import handlung_weg
import kern
import lagestand
import planung
import retro
import sitzung
import statuslint
import subagent_start
import takt
import verblint


def cli_lauf(*argumente):
    """Ein Aufruf der CLI im selben Prozess, in eigener Kopie des Kontexts. Liefert (Exit, Ausgabe)."""
    ausgabe = io.StringIO()
    with contextlib.redirect_stdout(ausgabe):
        code = contextvars.copy_context().run(cli.main, list(argumente))
    return code, ausgabe.getvalue()


def kette_zeilen():
    return len(kern.nachweise_lesen())


def ordner_stand(wurzel):
    return {str(p.relative_to(wurzel)): p.read_bytes() for p in sorted(Path(wurzel).rglob("*")) if p.is_file() and ".sqlite" not in p.name}


class Subagenten(FirmaTest):
    """T-78 (P5, Trace, I-16, A-k16): Ein Subagentenlauf ohne Trace-ID ist eine gemeldete Lücke."""

    def starten(self, lauf, subagent, story=""):
        ordner = kern.laufzeit() / "laeufe" / lauf
        ordner.mkdir(parents=True, exist_ok=True)
        if story:
            kern.json_schreiben(ordner / "prozess.json", {"run": lauf, "story": story})
        eingabe = io.StringIO(json.dumps({"hook_event_name": "SubagentStart", "agent_type": "Explore", "agent_id": subagent}))
        with self.als("a1-autor-1"), mock.patch.dict(os.environ, {"COASE_RUN": lauf}), mock.patch.object(sys, "stdin", eingabe), \
                contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(contextvars.copy_context().run(subagent_start.main), 0)

    def luecken(self):
        with kern.lesen() as db:
            return buchung.subagenten_ohne_trace(db)

    def test_t78_subagentenlauf_ohne_trace_id_wird_gemeldet(self):
        self.assertEqual(self.luecken(), {"anzahl": 0, "juengste": []})
        self.starten("L-5", "s1", story="S-9")  # keine Nachricht zur Story: kein erfundener Wert
        self.starten("L-6", "s2")
        self.assertEqual(self.luecken(), {"anzahl": 2, "juengste": [{"lauf": "L-6", "subagent": "s2"}, {"lauf": "L-5", "subagent": "s1"}]})
        lage = architekt_lage.daten()
        self.assertEqual(lage["subagenten_ohne_trace"]["anzahl"], 2)
        self.assertIn("Subagenten ohne Trace-ID: 2, zuletzt L-6/s2, L-5/s1", architekt_lage.text(lage))
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM nachrichten").fetchone()[0], 0, "die Meldung schreibt keine Nachricht")

    def test_t78_mit_trace_id_keine_luecke(self):
        with kern.transaktion() as db:
            kennung = bus._einfuegen(db, "a1-autor-1", "a1-po", "info.share", "auto", "S-9")
        self.starten("L-5", "s1", story="S-9")
        self.assertEqual(self.luecken(), {"anzahl": 0, "juengste": []})
        with kern.lesen() as db:
            spur = db.execute("SELECT trace_id FROM nachrichten WHERE id = ?", (kennung,)).fetchone()[0]
            self.assertEqual(db.execute("SELECT trace_id FROM subagent_laeufe").fetchone()[0], spur)
        self.starten("L-6", "s2", story="S-10")
        self.assertEqual(self.luecken()["anzahl"], 1, "eine fremde Story gibt keine Trace-ID")

    def test_t78_bestand_zaehlt_nicht(self):
        self.starten("L-5", "s1")
        with kern.transaktion() as db:
            db.execute("ALTER TABLE subagent_laeufe DROP COLUMN trace_id")
            neu = set()
            kern._schritt_subagent_trace(db, neu)
            kern._schritt_subagent_trace(db, set())  # idempotent
        self.assertEqual(neu, {("subagent_laeufe", "trace_id")})
        self.assertEqual(self.luecken()["anzahl"], 0)

    def test_t78_hoechstens_zwanzig(self):
        for n in range(22):
            self.starten("L-5", f"s{n}")
        self.assertEqual((self.luecken()["anzahl"], len(self.luecken()["juengste"])), (22, 20))


class Lagebefehle(FirmaTest):
    def test_lagebefehle(self):
        self.ziel_bereit()
        vorher, kette = ordner_stand(kern.laufzeit()), kette_zeilen()
        code, seite = cli_lauf("stand")
        self.assertEqual(code, 0)
        code, roh = cli_lauf("stand", "--json")
        self.assertEqual(code, 0)
        self.assertEqual((ordner_stand(kern.laufzeit()), kette_zeilen()), (vorher, kette), "schreibt weder Datei noch Kette")
        daten = json.loads(roh)
        self.assertEqual(daten["stand_sha256"], lagestand.pruefsumme(daten))
        self.assertTrue(seite.startswith("<!doctype html>"))
        for verweis in ("http://", "https://", "<script", "src=", "@import"):
            self.assertNotIn(verweis, seite)
        # Keine Daten über die beiden Quellen hinaus
        self.assertEqual(set(daten), {"lage", "dashboard", "stand_sha256"})
        self.assertEqual(set(daten["lage"]), set(architekt_lage.daten()))
        self.assertEqual(set(daten["dashboard"]), set(json.loads(dashboard.export_json())))

    def test_html_und_json_nennen_denselben_stand(self):
        datensatz = lagestand.daten()
        self.assertIn(datensatz["stand_sha256"], lagestand.als_html(datensatz))
        self.assertEqual(json.loads(lagestand.als_json(datensatz)), datensatz)

    def test_jeder_wert_maskiert_und_sperren_ohne_wortlaut(self):
        seite = lagestand.als_html({"lage": {"a": "<b>&\"x"}, "dashboard": [{"<k>": None}], "stand_sha256": "0"})
        self.assertIn("&lt;b&gt;&amp;&quot;x", seite)
        self.assertIn("&lt;k&gt;", seite)
        self.assertNotIn("<b>", seite)
        kern.nachweis("guard.sperre", {"regel": "r1", "klausel": "GEHEIM-WORTLAUT"}, ergebnis="REFUSED")
        for text in (lagestand.ausgeben(), lagestand.ausgeben(True)):
            self.assertIn("r1", text)
            self.assertNotIn("GEHEIM-WORTLAUT", text)

    def test_guard_gibt_stand_keinem_agenten_frei(self):
        self.assertNotIn("stand", guard.FIRMA_LESEN)
        self.assertIn("stand", cli.LESEND)

    def test_planung_als_grafik(self):
        eins = self.story_bereit()
        with kern.lesen() as db:
            feature = db.execute("SELECT parent FROM eintraege WHERE id = ?", (eins,)).fetchone()["parent"]
        zwei = self.story_bereit(feature)  # in derselben Planung; die Grafik zeigt nur deren Stories
        kennung = self.planung_von(eins)["id"]
        with kern.transaktion() as db:
            db.execute("INSERT INTO story_vorgaenger VALUES (?, ?, 'x', 'x')", (zwei, eins))
        code, text = cli_lauf("planung", "zeigen", kennung, "--grafik")
        self.assertEqual(code, 0)
        self.assertTrue(text.startswith("DECIDED"), "die bisherige Ausgabe bleibt")
        grafik = text[text.index("```mermaid\nflowchart LR\n"):]
        self.assertTrue(grafik.endswith("```\n"))
        self.assertIn(f'["{eins}"]', grafik)
        self.assertIn(f"  {eins.replace('-', '_')} --> {zwei.replace('-', '_')}\n", grafik)
        self.assertEqual(cli_lauf("planung", "zeigen", kennung, "--grafik")[1][-len(grafik):], grafik, "bytegleich")
        self.assertNotIn("mermaid", cli_lauf("planung", "zeigen", kennung)[1])
        with kern.lesen() as db:
            self.assertEqual(planung.grafik(db, kennung), grafik)

    def test_grafik_ohne_planung_verweigert(self):
        code, text = cli_lauf("planung", "zeigen", "--grafik")
        self.assertEqual((code, text.strip()), (2, "REFUSED id_noetig"))
        code, text = cli_lauf("planung", "zeigen", "PL-999", "--grafik")
        self.assertNotEqual(code, 0)
        self.assertNotIn("mermaid", text)


class RetroBasis(test_launcher.LauferTest):
    PAKET = ()  # Einträge der Zwischenschritte (S-402); ohne Einträge schreibt `retro.anlegen` kein Paket

    def setUp(self):
        super().setUp()
        self.budget()
        retro.anlegen(kern.modell())
        self.planung = self.planung_von(self.story_abgenommen())["id"]
        with mock.patch.object(entscheidungspflicht, "retro_paket", return_value=list(self.PAKET)):
            self.termin = retro.anlegen(kern.modell())[0]

    def beenden(self):
        self.claude.verhalten(json=dict(falsches_claude.ERFOLG, result=f"Getragen hat die Prüfung.\n{sitzung.ZUSTIMMUNG}"))
        daten = self.ok(takt.einmal())
        self.assertIn(self.termin, [g["gegenstand"] for g in daten["gestartet"] if g["art"] == "sitzung"])
        return self.letzter("sitzung.beendet")["daten"]

    def lesen(self, kennung=None, mensch="gruender"):
        with self.als(None):
            return retro.protokoll_mensch(mensch, kennung or self.termin)


class RetroPaket(RetroBasis):
    PAKET = ({"story": "S-1", "entscheidung_id": "E-1"},)

    def test_schlussabschnitt_nennt_paket_und_pruefsumme(self):
        name = f"{self.planung}-A1.json"
        pfad = kern.laufzeit() / "retro" / name
        summe = hashlib.sha256(pfad.read_bytes()).hexdigest()
        self.beenden()
        self.assertTrue(self.ok(self.lesen())["text"].endswith(f"## Abschluss der Retro\n\npaket: {name} · sha256 {summe}\nlehren: 0\n"))
        pfad.unlink()
        with kern.lesen() as db:
            self.assertIn(f"\npaket: {name} · sha256 - (nicht lesbar)\n", retro.schlussabschnitt(db, self.termin), "ein genanntes Paket heißt nie `-`")
            self.assertIn("\npaket: -\n", retro.schlussabschnitt(db, "T-999"))


class RetroProtokoll(RetroBasis):
    FRIST = (kern.jetzt() + timedelta(days=25)).date().isoformat()  # Entscheidung 154: in der Zukunft, höchstens 30 Tage

    def test_lehre_nach_dem_abschluss_ist_nachtrag(self):
        def buchen(agent):
            with self.als(agent):
                return self.ok(retro.lehre_buchen("A1", self.planung, "Lehre", "playbooks/team.md", "a1-po", self.FRIST))["id"]

        vorher = buchen("a1-autor-1")
        self.beenden()
        self.assertEqual(self.ok(self.lesen())["nachtrag"], [])
        self.assertNotIn("nach dem Abschluss", self.befehl())
        spaet = buchen("a1-autor-2")
        daten = self.ok(self.lesen())
        self.assertIn(f"\nlehren: 1\n- {vorher} · ", daten["text"])
        self.assertNotIn(f"- {spaet} · ", daten["text"], "das versendete Protokoll bleibt")
        self.assertEqual(daten["nachtrag"], [spaet])
        self.assertTrue(self.befehl().endswith(f"Lehren nach dem Abschluss gebucht, nicht im Protokoll: {spaet}\n"))

    def befehl(self):
        ausgabe = io.StringIO()
        with self.als(None), contextlib.redirect_stdout(ausgabe):
            self.assertEqual(cli.retro_befehl(argparse.Namespace(mensch="gruender", id=self.termin)), 0)
        return ausgabe.getvalue()

    def test_retro_protokoll(self):
        with self.als("a1-autor-1"):
            lehre = self.ok(retro.lehre_buchen("A1", self.planung, "Lehre", "playbooks/team.md", "a1-po", self.FRIST))["id"]
        beleg = self.beenden()
        self.assertEqual(beleg["protokoll_sha256"], retro.protokoll_sha256(self.termin))
        daten = self.ok(self.lesen())
        self.assertEqual((daten["sha256"], daten["kopf"]), (beleg["protokoll_sha256"], f"sha256 {beleg['protokoll_sha256']}"))
        self.assertTrue(daten["text"].endswith(
            f"## Abschluss der Retro\n\npaket: -\nlehren: 1\n- {lehre} · Artefakt: playbooks/team.md · Akteur: a1-po · Frist: {self.FRIST}\n"))
        with kern.lesen() as db:
            inhalte = {z["inhalt"] for z in db.execute("SELECT inhalt FROM nachrichten WHERE code = 'info.share' AND vorgang = ?", (self.termin,))}
        self.assertEqual(inhalte, {retro.protokoll_pfad(self.termin).read_text(encoding="utf-8")}, "versendet ist, was die Prüfsumme deckt")

    def test_ohne_lehre_und_steuerzeichen(self):
        self.beenden()
        self.assertTrue(self.ok(self.lesen())["text"].endswith("paket: -\nlehren: 0\n"))
        with kern.lesen() as db:
            self.assertEqual(retro.schlussabschnitt(db, "T-999"), "\n## Abschluss der Retro\n\npaket: -\nlehren: 0\n")

    def test_offen_unbekannt_fehlend_veraendert(self):
        self.nein(self.lesen(), "status_falsch")
        self.nein(self.lesen("T-999"), "retro_unbekannt")
        self.beenden()
        pfad = retro.protokoll_pfad(self.termin)
        pfad.write_text(pfad.read_text(encoding="utf-8") + "x", encoding="utf-8")
        self.nein(self.lesen(), "retro_protokoll_veraendert")
        pfad.unlink()
        self.nein(self.lesen(), "retro_protokoll_fehlt")

    def test_bestand_ohne_pruefsumme(self):
        pfad = retro.protokoll_pfad(self.termin)
        kern.text_schreiben(pfad, "alt\x1b[31m\n")
        with kern.transaktion() as db:
            db.execute("UPDATE termine SET status = 'beendet' WHERE id = ?", (self.termin,))
        self.nein(self.lesen(), "retro_protokoll_ohne_nachweis")
        kern.nachweis("sitzung.beendet", {"id": self.termin, "ende": "einig", "runden": 1, "teilnehmer": []})
        daten = self.ok(self.lesen())
        self.assertEqual((daten["kopf"], daten["text"]), (retro.BESTAND, "alt?[31m\n"))

    def test_nur_gruender_im_terminal(self):
        self.beenden()
        for agent in ("a1-po", "a1-autor-1", kern.STAB_AGENT):
            with self.subTest(agent=agent), self.als(agent):
                self.assertEqual(retro.protokoll_mensch("gruender", self.termin)["status"], "REFUSED")
        self.assertEqual(self.lesen(mensch="niemand")["status"], "REFUSED")
        self.nein(self.lesen(mensch="sparring"), "nur_gruender")


class RetroWeg(test_architektweg.WegTest):
    def test_nicht_auf_dem_weg_des_architekten(self):
        with self.architekt_sitzung():
            self.verweigert(self.firma("retro", "protokoll", "T-1", *self.chat()), "nur_gruender_terminal")
            self.verweigert(self.firma("retro", "protokoll", "T-1"), "nur_mensch_im_eigenen_terminal")


class StabSitzung(test_stab_sitzung.SitzungTest):
    """Auch die Sitzung des Gründers (`./firma stab`, `./firma architekt`, mit gültigem Beleg und Klausel) liest geschützte Inhalte nicht."""

    def test_stab_sitzung_liest_weder_detail_noch_retro_protokoll(self):
        stelle = "handlung_weg:lesen_nur_terminal"
        self.assertIsNone(handlung_weg.AUFRUFSTELLEN[stelle])
        for aufruf, dahinter in ((lambda: detail.lesen_mensch("gruender", "x"), "detail_verweis_ungueltig"), (lambda: retro.protokoll_mensch("gruender", "T-1"), "retro_unbekannt")):
            for agent in test_stab_sitzung.AGENTEN:
                with self.subTest(agent=agent, dahinter=dahinter):
                    sid = self._sitzung(agent)
                    with self.drin(agent, sid):
                        self.assertEqual(kern.stab_sitzung_beleg(), "")
                        self.verweigert(aufruf())
                    self.assertEqual([e for e in self.kette() if e["art"] == "stab_sitzung.handlung" and e["daten"]["sitzung"] == sid], [])
                    # Gegenprobe: Allein der Eintrag None hält die Sitzung ab.
                    with mock.patch.dict(handlung_weg.AUFRUFSTELLEN, {stelle: "E16-01"}), self.drin(agent, sid):
                        self.nein(aufruf(), dahinter)


class Linter(unittest.TestCase):
    def setUp(self):
        self.register = verblint.laden()

    def arten(self, register):
        return [(b["art"], b["ort"]) for b in verblint.verben(register=register)]

    def zeile(self, register, handlung):
        return next(z for z in register["handlungen"] if z["handlung"] == handlung)

    def test_linter_handlung_verb(self):
        self.assertEqual(verblint.pruefen(), [])
        for feld, wert, art in (("verb", "", "handlung_ohne_verb"), ("verb", "backlog:gibt_es_nicht", "verb_unbekannt"), ("verb_art", "offen", "handlung_ohne_verb"),
                                ("verb_art", "frei", "handlung_ohne_verb"), ("nachricht", "gibt.es.nicht", "nachricht_unbekannt"), ("grund", "", "nachricht_ohne_grund"),
                                ("nachricht", "info.share", "empfaenger_fehlt")):
            with self.subTest(feld=feld, wert=wert):
                r = copy.deepcopy(self.register)
                self.zeile(r, "ereignis:ziehen")[feld] = wert
                self.assertEqual(self.arten(r), [(art, "ereignis:ziehen")])

    def test_zeile_fehlt_doppelt_ueberzaehlig(self):
        r = copy.deepcopy(self.register)
        r["handlungen"].remove(self.zeile(r, "ereignis:ziehen"))
        self.assertEqual(self.arten(r), [("handlung_ohne_verb", "ereignis:ziehen")])
        r = copy.deepcopy(self.register)
        r["handlungen"].append(dict(self.zeile(r, "ereignis:ziehen")))
        self.assertEqual(self.arten(r), [("handlung_doppelt", "ereignis:ziehen")])
        r = copy.deepcopy(self.register)
        r["handlungen"].append({**self.zeile(r, "ereignis:ziehen"), "handlung": "ereignis:erfunden"})
        self.assertEqual(self.arten(r), [("zeile_ueberzaehlig", "ereignis:erfunden")])

    def test_neuer_uebergang_ohne_zeile(self):
        alle = {**verblint.handlungen(), "ereignis:neu": "uebergang"}
        with mock.patch.object(verblint, "handlungen", lambda: alle):
            self.assertEqual(self.arten(self.register), [("handlung_ohne_verb", "ereignis:neu")])

    def test_entscheidung_des_menschen_braucht_die_cli(self):
        r = copy.deepcopy(self.register)
        self.zeile(r, "cli:ziel.anlegen").update(verb="backlog:ziehen", verb_art="werkzeug")
        self.assertEqual(self.arten(r), [("verb_unbekannt", "cli:ziel.anlegen")])

    # Handlung: die Funktion, die ihre Nachricht sendet. Die Tabelle steht hier, damit Register und Code zwei Quellen sind.
    SENDER = {"ereignis:verwerfen": ("backlog", "_verwerfen_melden"),
              "intern:verwerfen.ziel_freigegeben": ("backlog", "_verwerfen_melden"), "ereignis:impuls_ziele": ("planung", "impuls"),
              # U17j (k1): Story und Feature verwerfen in der Stab-Sitzung (E16-07, U17g) gehen über denselben Weg wie das freigegebene Ziel
              "intern:verwerfen.story": ("backlog", "_verwerfen_melden"), "intern:verwerfen.feature": ("backlog", "_verwerfen_melden"),
              "durch:sitzung_durchfuehren": ("sitzung", "_beitrag_buchen")}

    def gesendet(self, modul, funktion):
        """Die Codes der Aufrufe von `bus.systemnachricht` und `bus.mitteilung` in der Funktion; `bus.meldung_code` steht für den Auftrag an einen Agenten."""
        baum = ast.parse((verblint.WURZEL / "plattformen" / f"{modul}.py").read_text(encoding="utf-8"))
        knoten = next(k for k in baum.body if isinstance(k, ast.FunctionDef) and k.name == funktion)
        codes = set()
        for ruf in (k for k in ast.walk(knoten) if isinstance(k, ast.Call) and isinstance(k.func, ast.Attribute)):
            if ruf.func.attr in ("systemnachricht", "mitteilung"):
                wert = ruf.args[3]
                codes.add(wert.value if isinstance(wert, ast.Constant) else bus.AUFTRAG if "meldung_code" in ast.unparse(wert) else "?")
        return codes

    def test_nachricht_steht_so_im_code(self):
        zeilen = {z["handlung"]: z["nachricht"] for z in self.register["handlungen"] if z["nachricht"]}
        self.assertEqual(set(zeilen), set(self.SENDER))
        self.assertEqual(verblint.gefuellt(), len(self.SENDER))
        for handlung, code in zeilen.items():
            with self.subTest(handlung=handlung):
                self.assertEqual(self.gesendet(*self.SENDER[handlung]), {code}, "fest heißt: Die Funktion sendet genau diesen Code")
        self.assertEqual(self.gesendet("freigabe", "_beschliessen"), {"info.system.notice", bus.AUFTRAG}, "Gegenprobe: zwei Codes, also keiner fest")

    EMPFAENGER = {"_verwerfen_melden": "dict.fromkeys(an)", "impuls": "['stabs-agent', *einheiten_der_planung(db, kennung, m).values()]",
                  "_beitrag_buchen": "termin['von'] if termin['von'] not in (agent, retro.VON) else next((t for t in json.loads(termin['teilnehmer']) if t != agent), agent)"}

    def test_empfaenger_sind_agenten_wie_im_code(self):
        """Hält den am Code gelesenen Ausdruck des Empfängers fest; ändert er sich, ist `an` neu zu lesen. Dass er nur Agenten liefert, belegt das nicht."""
        for handlung, (modul, funktion) in self.SENDER.items():
            with self.subTest(handlung=handlung):
                baum = ast.parse((verblint.WURZEL / "plattformen" / f"{modul}.py").read_text(encoding="utf-8"))
                knoten = next(k for k in baum.body if isinstance(k, ast.FunctionDef) and k.name == funktion)
                ruf = next(k for k in ast.walk(knoten) if isinstance(k, ast.Call) and getattr(k.func, "attr", "") == "systemnachricht")
                name = ruf.args[2].id
                quellen = [k.iter for k in ast.walk(knoten) if isinstance(k, (ast.For, ast.comprehension)) and getattr(k.target, "id", "") == name]
                quellen += [k.value for k in ast.walk(knoten) if isinstance(k, ast.Assign) and any(getattr(z, "id", "") == name for z in k.targets)]
                self.assertEqual([ast.unparse(q) for q in quellen], [self.EMPFAENGER[funktion]])
                self.assertEqual(self.zeile(self.register, handlung)["an"], "agent")

    def test_negativ_pruefung_greift_an_echten_zeilen(self):
        for handlung in self.SENDER:
            for feld, wert, art in (("an", "", "empfaenger_fehlt"), ("nachricht", "gibt.es.nicht", "nachricht_unbekannt"), ("nachricht", None, "nachricht_ohne_grund")):
                with self.subTest(handlung=handlung, feld=feld, wert=wert):
                    r = copy.deepcopy(self.register)
                    self.zeile(r, handlung)[feld] = wert
                    self.assertEqual(self.arten(r), [(art, handlung)])
        self.assertNotIn("Code offen", {z["grund"] for z in self.register["handlungen"]})

    def test_decke_nie_an_agenten(self):
        code = next(c for c, d in verblint.codes(verblint.WURZEL).items() if d == "decke")
        for an, erwartet in (("agent", [("nachricht_an_agent_gesperrt", "ereignis:ziehen")]), ("beides", [("nachricht_an_agent_gesperrt", "ereignis:ziehen")]), ("mensch", [])):
            with self.subTest(an=an):
                r = copy.deepcopy(self.register)
                self.zeile(r, "ereignis:ziehen").update(nachricht=code, an=an)
                self.assertEqual(self.arten(r), erwartet)

    def test_am_bus_vorbei(self):
        with tempfile.TemporaryDirectory() as ordner:
            for name, pfad in statuslint.dateien(statuslint.WURZEL).items():
                ziel = Path(ordner) / name
                ziel.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy(pfad, ziel)
            neu = Path(ordner) / "plattformen" / "neu.py"
            for sql in ("INSERT INTO nachrichten (id) VALUES (1)", "insert or replace into nachrichten values (1)", "DELETE FROM nachrichten", "UPDATE nachrichten SET an = 'x'",
                        "UPDATE nachrichten SET status = 'x', inhalt = 'y' WHERE id = 1", "UPDATE nachrichten AS n SET inhalt = 1",
                        "UPDATE nachrichten SET (an, code) = (1, 2)", "UPDATE nachrichten SET status = (SELECT a FROM b WHERE c), inhalt = 1",
                        'UPDATE "main"."nachrichten" SET an=1', "UPDATE 'nachrichten' SET [an] = 1", "UPDATE nachrichten SET ", "UPDATE nachrichten",
                        "UPDATE nachrichten SET status = 'a,b', inhalt = 'y'", 'DELETE FROM "main"."nachrichten"', "INSERT INTO temp . nachrichten VALUES (1)"):
                with self.subTest(sql=sql):
                    neu.write_text(f"def f(db):\n    db.execute({sql!r})\n", encoding="utf-8")
                    self.assertEqual([(b["art"], b["ort"]) for b in verblint.am_bus_vorbei(ordner)], [("nachricht_am_bus_vorbei", "plattformen/neu.py::f")])
            for platz in ("UPDATE nachrichten SET {spalte} = ?", "UPDATE nachrichten SET status = 'x'{mehr} WHERE id = 1", "UPDATE nachrichten SET {', '.join(spalte)}"):
                with self.subTest(sql=platz):
                    neu.write_text(f"def f(db, spalte, mehr):\n    db.execute(f{platz!r})\n", encoding="utf-8")
                    self.assertEqual([(b["art"], b["ort"]) for b in verblint.am_bus_vorbei(ordner)], [("nachricht_am_bus_vorbei", "plattformen/neu.py::f")])
            for sql in ("UPDATE nachrichten AS n SET status = (SELECT an FROM b WHERE an = 1), prio = 2 WHERE code = 'x'", "UPDATE nachrichten SET (status, prio) = (1, 2)",
                        "UPDATE nachrichten_journal SET an = 1", "INSERT INTO nachrichten_journal VALUES (1)", "UPDATE nachrichten SET status = 'x' WHERE an = 'y'", "SELECT * FROM nachrichten"):
                with self.subTest(sql=sql):
                    neu.write_text(f"def f(db):\n    db.execute({sql!r})\n", encoding="utf-8")
                    self.assertEqual(verblint.am_bus_vorbei(ordner), [])
            ausnahme = {**self.register, "bus_ausnahmen": [{"datei": "plattformen/neu.py", "funktion": "f", "grund": "x"}]}
            self.assertEqual([b["art"] for b in verblint.am_bus_vorbei(ordner, ausnahme)], ["ausnahme_ueberzaehlig"])
            neu.write_text("def f(db):\n    db.execute('DELETE FROM nachrichten')\n", encoding="utf-8")
            self.assertEqual(verblint.am_bus_vorbei(ordner, ausnahme), [])

    # --- S-615 (G-63 Teil C): Nachrichtenweg je Handlung aus dem Code ---

    def wege(self, register):
        return [(b["art"], b["ort"]) for b in verblint.wege(register=register)]

    def test_s615_nachrichtenweg_jeder_handlung_aus_dem_code(self):
        """k1 (Linter): Jede Handlung außer der ohne Weg hat Einstieg und Klasse, und der Code bestätigt beides; die Prüfung steht in `pruefen`."""
        self.assertEqual(verblint.wege(), [])
        zeilen = self.register["handlungen"]
        self.assertEqual(verblint.wege_zahl(), len(zeilen) - len(verblint.OHNE_WEG))
        for zeile in zeilen:
            with self.subTest(handlung=zeile["handlung"]):
                if zeile["verb_art"] == "offen":
                    self.assertEqual((zeile["einstieg"], zeile["sender"]), ("", []))
                    continue
                self.assertTrue(zeile["einstieg"])
                self.assertIsNotNone(verblint.klasse(zeile))
                self.assertEqual(bool(zeile["sender"]), verblint.klasse(zeile) != "keine")
        with mock.patch.object(verblint, "wege", return_value=[{"art": "probe", "ort": "x"}]):
            self.assertEqual(verblint.pruefen(), [{"art": "probe", "ort": "x"}], "pruefen ruft die Wege")

    def test_s615_fester_code_hat_den_sender_der_tabelle(self):
        """Register und Testtabelle SENDER sind zwei Quellen und nennen dieselbe Funktion."""
        for handlung, (modul, funktion) in self.SENDER.items():
            with self.subTest(handlung=handlung):
                self.assertEqual(self.zeile(self.register, handlung)["sender"], [f"{modul}:{funktion}"])

    def test_s615_codes_aus_dem_code(self):
        """Der Lint liest den Code des Arguments `code`: Literal, `bus.meldung_code` (eine Rückgabe), bedingte Zuweisung und `bus.AUFTRAG`."""
        for name, erwartet in (("freigabe:_beschliessen", {"info.system.notice", bus.AUFTRAG}), ("aussen:_melden", {"info.system.notice", bus.AUFTRAG}),
                               ("sitzung:durchfuehren", {"info.share", "info.system.notice", bus.AUFTRAG}),
                               ("planung:_einheiten_abschliessen", {bus.AUFTRAG}), ("sitzung:_beitrag_buchen", {"meeting.contribute"}),
                               ("planung:impuls", {"info.system.notice"}), ("backlog:ziehen", set())):
            with self.subTest(name=name):
                self.assertEqual(verblint.gesendet(name), erwartet)

    def test_s615_weg_weigerungen(self):
        """Jeder Befund der Nachrichtenwege an einer echten Zeile, je genau einer."""
        faelle = (
            ("ereignis:ziehen", {"einstieg": "backlog:gibt_es_nicht"}, "einstieg_unbekannt"),
            ("ereignis:ziehen", {"einstieg": "backlog:bereit_setzen"}, "einstieg_abweichend"),
            ("cli:ziel.anlegen", {"einstieg": "backlog:ziehen"}, "einstieg_nicht_im_befehl"),
            ("ereignis:ziehen", {"sender": ["backlog:_verwerfen_melden"]}, "sender_bei_keiner_nachricht"),
            ("ereignis:verwerfen", {"verb": "backlog:_verwerfen_melden", "einstieg": "backlog:_verwerfen_melden", "nachricht": None, "an": "",
                                    "grund": "Keine Nachricht: Probe", "sender": []}, "nachricht_im_einstieg"),
            ("ereignis:abnehmen", {"grund": "Probe ohne Klasse"}, "grund_ohne_klasse"),
            ("ereignis:abnehmen", {"sender": []}, "sender_fehlt"),
            ("ereignis:abnehmen", {"sender": ["planung:gibt_es_nicht"]}, "sender_unbekannt"),
            ("ereignis:abnehmen", {"sender": ["planung:nach_abnahme"]}, "sender_sendet_nicht"),
            ("ereignis:verwerfen", {"verb": "backlog:_sha256", "einstieg": "backlog:_sha256"}, "sender_nicht_erreichbar"),
            ("ereignis:verwerfen", {"nachricht": "info.share"}, "nachricht_abweichend"),
            ("durch:sitzung_beenden", {"sender": ["sitzung:_beitrag_buchen"]}, "code_fest"),
            ("ereignis:ziehen", {"sender": "backlog:ziehen"}, "weg_ungueltig"),
            ("ereignis:konsequenz_onhold", {"einstieg": "backlog:ziehen"}, "weg_ohne_verb"),
        )
        for handlung, aenderung, art in faelle:
            with self.subTest(handlung=handlung, art=art):
                r = copy.deepcopy(self.register)
                self.zeile(r, handlung).update(aenderung)
                self.assertEqual(self.wege(r), [(art, handlung)])

    def test_s615_befehl_nennt_die_wege(self):
        """Der Befehl `python3 plattformen/verblint.py` (org-modell) nennt, wie viele Nachrichtenwege er aus dem Code geprüft hat."""
        ausgabe = io.StringIO()
        with contextlib.redirect_stdout(ausgabe):
            self.assertEqual(verblint.main(), 0)
        zeilen = self.register["handlungen"]
        self.assertTrue(ausgabe.getvalue().strip().endswith(
            f", {len(zeilen) - len(verblint.OHNE_WEG)} von {len(zeilen)} Nachrichtenwegen aus dem Code geprüft"), ausgabe.getvalue()[-500:])

    # --- S-615 Nachbesserung: Befunde der unabhängigen Prüfung ---

    def test_s615_befund_zielfreigabe_sendet_ueber_die_zielphase(self):
        """Befund 1: `freigabe._wirken` ruft `zielphase.nach_freigabe`, und das sendet Gruender „P1 abgeschlossen“. Die Zeilen sagen das, und „Keine Nachricht“
        an diesem Einstieg ist ein Befund, weil der Lint die gerufenen Funktionen prüft."""
        self.assertTrue(verblint.gesendet("zielphase:nach_freigabe"), "Gegenprobe: nach_freigabe sendet selbst")
        for handlung in ("ereignis:freigabe_erteilt", "ereignis:zielfreigabe_erteilt"):
            with self.subTest(handlung=handlung):
                zeile = self.zeile(self.register, handlung)
                self.assertEqual((zeile["einstieg"], verblint.klasse(zeile), zeile["sender"]), ("freigabe:_wirken", "neben", ["zielphase:nach_freigabe"]))
                r = copy.deepcopy(self.register)
                self.zeile(r, handlung).update(grund="Keine Nachricht: Probe", sender=[])
                befunde = verblint.wege(register=r)
                self.assertEqual([(b["art"], b["ort"]) for b in befunde], [("nachricht_im_weg", handlung)])
                self.assertIn("zielphase:nach_freigabe", befunde[0]["sender"])

    def test_s615_befund_keine_nachricht_prueft_gerufene_funktionen(self):
        """Befund 2: Die Abnahme des Ziels sendet über `zielphase.nach_ende` und `_schliessen`. „Keine Nachricht“ prüft bis TIEFE_WEG unter dem Einstieg; eine Zeile,
        die nur den Einstieg prüft, sagt es im Grund, `tief` nennt, was darunter sendet, und der alte Grund ohne Prüfung steht nirgends mehr."""
        for handlung in ("cli:ziel.abnehmen", "ereignis:ziel_abnehmen_mensch"):
            with self.subTest(handlung=handlung):
                zeile = self.zeile(self.register, handlung)
                self.assertEqual((verblint.klasse(zeile), zeile["sender"]), ("neben", ["zielphase:_schliessen"]))
        r = copy.deepcopy(self.register)
        self.zeile(r, "cli:ziel.abnehmen").update(grund="Keine Nachricht: Probe", sender=[])
        befunde = verblint.wege(register=r)
        self.assertEqual([(b["art"], b["ort"]) for b in befunde], [("nachricht_im_weg", "cli:ziel.abnehmen")])
        self.assertIn("zielphase:_schliessen", befunde[0]["sender"])
        self.assertEqual(befunde[0]["tiefe"], verblint.TIEFE_WEG)
        r = copy.deepcopy(self.register)
        self.zeile(r, "cli:ziel.abnehmen").update(grund=f"{verblint.NUR_EINSTIEG}: Probe", sender=[])
        self.assertEqual(verblint.wege(register=r), [], "nur am Einstieg: kein Befund")
        self.assertIn("zielphase:_schliessen", verblint.tief(register=r)["cli:ziel.abnehmen"], "aber `tief` zeigt den Sender darunter")
        gruende = {z["grund"] for z in self.register["handlungen"]}
        self.assertNotIn("Keine Nachricht: Im Weg des Verbs steht kein Senden am Bus", gruende, "der alte Grund behauptete den ganzen Weg")

    def test_s615_befund_befehl_nennt_was_nur_am_einstieg_geprueft_ist(self):
        """Befund 2: Der Befehl gibt nicht mehr an, als geprüft ist: Er zählt die Wege, die nur am Einstieg geprüft sind, und die mit Senden darunter."""
        ausgabe = io.StringIO()
        with contextlib.redirect_stdout(ausgabe):
            self.assertEqual(verblint.main(), 0)
        nur = sum(verblint.nur_einstieg(z) for z in self.register["handlungen"])
        self.assertEqual(verblint.nur_einstieg_zahl(), nur)
        self.assertIn(f", {nur} Wege ohne Nachricht nur am Einstieg geprüft, davon {len(verblint.tief())} mit Senden in gerufenen Funktionen bis Tiefe "
                      f"{verblint.TIEFE_WEG} (verblint.tief), ", ausgabe.getvalue())

    def test_s615_befund_einstieg_passt_zum_unterverb(self):
        """Befund 3: Bei cli mit Unterverb steht der Einstieg im Zweig dieser Aktion, nicht nur irgendwo im Befehl: `if a.aktion == …`, der Rest des Befehls
        (`ziel anlegen`) und der bedingte Ausdruck (`vollmacht`)."""
        self.assertEqual(verblint.wege(), [])
        for handlung, einstieg in (("cli:aussen.ablehnen", "aussen:abschliessen_mensch"), ("durch:freigabe_erteilen", "freigabe:ablehnen"),
                                   ("cli:vollmacht.setzen", "vollmacht:widerrufen_mensch"), ("cli:ziel.anlegen", "backlog:ziel_abnehmen_mensch")):
            with self.subTest(handlung=handlung):
                r = copy.deepcopy(self.register)
                self.zeile(r, handlung)["einstieg"] = einstieg
                self.assertEqual(self.wege(r), [("einstieg_nicht_im_verb", handlung)])

    def test_s615_befund_zweig_der_aktion(self):
        """Befund 3, die Regel des Zweigs an kleinen Befehlen: `==`, `in`, `or`, `else`, bedingter Ausdruck; eine Bedingung, die nicht nur von der Aktion
        abhängt, lässt beide Seiten gelten."""
        quelle = ("def f(a):\n"
                  "    if a.aktion == 'x':\n        return g1()\n"
                  "    if a.aktion in ('y', 'z') or a.aktion == 'w':\n        return g2()\n    else:\n        g3()\n"
                  "    if a.aktion == 'x' and a.frei:\n        g4()\n"
                  "    h = g5 if a.aktion == 'v' else g6\n"
                  "    return g7()\n")
        knoten = ast.parse(quelle).body[0]

        def namen(aktion):
            return {k.id for k in verblint._im_zweig(knoten, aktion) if isinstance(k, ast.Name) and k.id.startswith("g")}

        self.assertEqual(namen("x"), {"g1", "g3", "g4", "g6", "g7"})
        self.assertEqual(namen("z"), {"g2", "g4", "g6", "g7"})
        self.assertEqual(namen("w"), {"g2", "g4", "g6", "g7"})
        self.assertEqual(namen("v"), {"g3", "g4", "g5", "g7"})

    # --- S-615 Nachbesserung (zweite Prüfung): Rest von Befund 2 ---

    # Die Zeilen, die vorher nur am Einstieg geprüft waren und laut verblint.tief bis TIEFE_WEG keinen Sender haben (Lauf des Auftraggebers); 32, ohne die
    # zwei, die seit S-920 eine Nebenmeldung haben (NEBEN_S920: sicherung._rueckweg_eskalieren unter update und einspielen, D-1831).
    NEBEN_S920 = ("cli:einspielen", "cli:update")
    STRENG = ("cli:aussen.ablegen", "cli:aussen.beginnen", "cli:dauerauftrag.erteilen", "cli:dauerauftrag.widerrufen", "cli:kosten",
              "cli:nachweis.korrektur", "cli:plan", "cli:planung.go-vorab", "cli:team.einstellen", "cli:vollmacht.setzen", "cli:vollmacht.widerrufen",
              "cli:wochenbudget.setzen", "cli:ziel.anlegen", "durch:aussenschritt_beginnen", "ereignis:alle_ziele_am_ende", "ereignis:aussen_pruefung",
              "ereignis:bereit_setzen", "ereignis:bericht_abgeben", "ereignis:eintrag_anlegen", "ereignis:freigabe_anfragen", "ereignis:ohne_ziele",
              "ereignis:team_fertig", "ereignis:team_pruefung", "ereignis:ziehen", "ereignis:ziehen_nach_claim_ablauf", "ereignis:ziel_anlegen_mensch",
              "ereignis:ziele_wieder_bereit", "ereignis:zielfreigabe_zurueckgenommen", "ereignis:zurueckgeben", "intern:aussen.beginnen.go")

    def test_s615_befund_register_ohne_nur_einstieg(self):
        """Die 32 Zeilen stehen in der strengen Klasse „Keine Nachricht“ (geprüft bis TIEFE_WEG), keine Zeile nutzt noch NUR_EINSTIEG, und das echte Register
        ergibt keinen Befund der Wege."""
        self.assertEqual(len(self.STRENG) + len(self.NEBEN_S920), 32)
        for handlung in self.STRENG:
            with self.subTest(handlung=handlung):
                zeile = self.zeile(self.register, handlung)
                self.assertEqual((verblint.klasse(zeile), verblint.nur_einstieg(zeile), zeile["sender"]), ("keine", False, []))
        for handlung in self.NEBEN_S920:
            with self.subTest(handlung=handlung):
                zeile = self.zeile(self.register, handlung)
                self.assertEqual((verblint.klasse(zeile), zeile["sender"]), ("neben", ["sicherung:_rueckweg_eskalieren"]))
        self.assertEqual(verblint.nur_einstieg_zahl(), 0)
        self.assertEqual(verblint.tief(), {})
        self.assertEqual(verblint.nur_einstieg_befunde(), [])
        self.assertEqual(verblint.wege(), [])

    def test_s615_befund_nur_einstieg_ist_ein_befund(self):
        """Eine Zeile, die die Zwischenklasse wieder nutzt, meldet `pruefen` als nur_einstieg_ohne_tiefe; `wege` behandelt sie wie zuvor."""
        r = copy.deepcopy(self.register)
        self.zeile(r, "ereignis:ziehen")["grund"] = f"{verblint.NUR_EINSTIEG}: Probe"
        self.assertEqual(verblint.nur_einstieg_befunde(r), [{"art": "nur_einstieg_ohne_tiefe", "ort": "ereignis:ziehen"}])
        self.assertEqual([(b["art"], b["ort"]) for b in verblint.pruefen(register=r)], [("nur_einstieg_ohne_tiefe", "ereignis:ziehen")])

    def test_s615_befund_tiefer_sender_in_strenger_zeile(self):
        """Szenario der Prüfung: In einer Funktion zwei Verweise unter dem Einstieg `backlog.ziel_anlegen_mensch` steht neu ein Senden am Bus. Die Zeilen sagen
        weiter „Keine Nachricht“, und der Lint meldet nachricht_im_weg mit dem neuen Sender."""
        with tempfile.TemporaryDirectory() as ordner:
            ziel = Path(ordner) / "plattformen"
            ziel.mkdir()
            for pfad in sorted((verblint.WURZEL / "plattformen").glob("*.py")):
                shutil.copy(pfad, ziel / pfad.name)
            datei = ziel / "backlog.py"
            text = datei.read_text(encoding="utf-8")
            knoten = next(k for k in ast.parse(text).body if isinstance(k, ast.FunctionDef) and k.name == "ziel_anlegen_mensch")
            zeilen = text.splitlines(keepends=True)
            erste = knoten.body[0]
            zeilen.insert(erste.lineno - 1, " " * erste.col_offset + "_probe_mitte()\n")
            zeilen.append("\n\ndef _probe_mitte():\n    _probe_tief()\n\n\ndef _probe_tief():\n    import bus\n"
                          "    bus.systemnachricht(None, 'backlog', 'gruender', 'info.share', 'x', 'y')\n")
            datei.write_text("".join(zeilen), encoding="utf-8")
            befunde = verblint.wege(wurzel=ordner)
        self.assertEqual(sorted((b["art"], b["ort"]) for b in befunde),
                         [("nachricht_im_weg", "cli:ziel.anlegen"), ("nachricht_im_weg", "ereignis:ziel_anlegen_mensch")])
        for befund in befunde:
            self.assertEqual((befund["sender"], befund["tiefe"]), (["backlog:_probe_tief"], verblint.TIEFE_WEG))

    def test_s615_befund_impuls_schnitt_sendet_ueber_planung_impuls(self):
        """`planung.impuls_mensch` ruft `planung.impuls`, das info.system.notice sendet, im Code nur bei Art ziele. Die Zeile ist darum Nebenmeldung mit diesem
        Sender, und „Keine Nachricht“ an ihr ist ein Befund."""
        zeile = self.zeile(self.register, "ereignis:impuls_schnitt")
        self.assertEqual((zeile["einstieg"], verblint.klasse(zeile), zeile["sender"], zeile["nachricht"]), ("planung:impuls_mensch", "neben", ["planung:impuls"], None))
        self.assertIn("nur bei Art ziele", zeile["grund"])
        self.assertEqual(verblint.gesendet("planung:impuls"), {"info.system.notice"})
        r = copy.deepcopy(self.register)
        self.zeile(r, "ereignis:impuls_schnitt").update(grund="Keine Nachricht: Probe", sender=[])
        befunde = verblint.wege(register=r)
        self.assertEqual([(b["art"], b["ort"]) for b in befunde], [("nachricht_im_weg", "ereignis:impuls_schnitt")])
        self.assertIn("planung:impuls", befunde[0]["sender"])


ANKER_TEXT = "Wortlaut aus dem Prüfanker"


class Detailprotokoll(FirmaTest):
    """T-79 (P5, Trace, A-k16): Der Produzent erreicht den Prüfanker auch nicht über das Detailprotokoll."""

    def setUp(self):
        super().setUp()
        kern.nachweis("test.start", {})
        with self.als("qs-pruefer-1"):
            self.verweis = detail.satz_schreiben("Read", "post", "ok", {"file_path": "x", "wortlaut": ANKER_TEXT}, "toolu_1")
        self.datei = "laufzeit/detail/" + self.verweis.split("#")[0] + ".jsonl"

    def guard(self, werkzeug, subagent="", **eingabe):
        roh = {"tool_name": werkzeug, "tool_input": eingabe, "cwd": str(self.home), "tool_use_id": "toolu_2", **({"agent_type": "Explore", "agent_id": subagent} if subagent else {})}
        code, _, fehler = contextvars.copy_context().run(guard.ausfuehren, json.dumps(roh))
        return "" if code == 0 else fehler

    def wege(self):
        link = self.home / "werkstatt" / "harmlos"
        link.parent.mkdir(parents=True, exist_ok=True)
        if not link.exists():
            os.symlink(self.home / "laufzeit" / "detail", link)
        tag = Path(self.datei).name
        return (("Read", {"file_path": self.datei}), ("Read", {"file_path": f"{self.home}/{self.datei}"}), ("Read", {"file_path": self.datei.upper()}),
                ("Read", {"file_path": f"werkstatt/../{self.datei}"}), ("Read", {"file_path": f"werkstatt/harmlos/{tag}"}),
                ("Grep", {"pattern": "x", "path": "laufzeit/detail"}), ("Glob", {"pattern": "laufzeit/detail/*"}))

    def test_t79_produzent_liest_pruefanker_im_detailprotokoll_nicht(self):
        self.assertIn(ANKER_TEXT, (self.home / self.datei).read_text(encoding="utf-8"), "ohne Sperre stünde der Wortlaut dort")
        for agent in ("einheit-a-repair", "a1-po", kern.STAB_AGENT, "unternehmensarchitekt", "fehlerinjektion-1"):
            with self.als(agent):
                for werkzeug, eingabe in self.wege():
                    with self.subTest(agent=agent, werkzeug=werkzeug, eingabe=eingabe):
                        self.assertIn("detail_verdeckt", self.guard(werkzeug, **eingabe))
                for befehl in (f"cat {self.datei}", "cat laufzeit/detail/*", "cat laufzeit/det*/x.jsonl", "cd laufzeit && cat detail/x.jsonl", "ls laufzeit/detail",
                               "cat werkstatt/harmlos/x.jsonl", "cat werkstatt/../laufzeit/detail/x.jsonl"):
                    with self.subTest(agent=agent, befehl=befehl):
                        self.assertIn("detail_verdeckt", self.guard("Bash", command=befehl))
                self.assertIn("suche_umfasst", self.guard("Grep", pattern="x", path="laufzeit"))
        with self.als("a1-po"):
            self.assertNotIn("verdeckt", self.guard("Read", file_path="laufzeit/detailliert.md"), "nur dieser Ordner")

    def test_t79_subagent_ebenso(self):
        self.assertEqual(guard.Pruefung({"id": "qs-pruefer-1", "chain_link": "K5"}, self.mit(["qs-pruefer-1"]), str(self.home), "Explore:s1").verdeckt[-1], guard.DETAIL)
        with self.als("einheit-a-repair"), mock.patch.dict(os.environ, {"COASE_RUN": "L-5"}):
            buchung.subagent_beginnen("L-5", "s1", "Explore", "einheit-a-repair", "x")
            for werkzeug, eingabe in self.wege():
                with self.subTest(werkzeug=werkzeug, eingabe=eingabe):
                    self.assertIn("detail_verdeckt", self.guard(werkzeug, "s1", **eingabe))

    def test_t79_sandbox_deny_read(self):
        quelle = ast.parse((PLATTFORMEN_ORDNER.parent / "bootstrap" / "erzeugen.py").read_text(encoding="utf-8"))
        listen = [ast.literal_eval(w) for k in ast.walk(quelle) if isinstance(k, ast.Dict)
                  for s, w in zip(k.keys, k.values) if isinstance(s, ast.Constant) and s.value == "denyRead"]
        self.assertEqual(len(listen), 1)
        self.assertIn("./laufzeit/detail", listen[0])
        self.assertIn("./laufzeit/pruefung", listen[0])

    def mit(self, liste):
        m = copy.deepcopy(kern.modell())
        m["platforms"]["detail_leserechte"] = liste
        return m

    def test_detailprotokoll_leserechte(self):
        m = kern.modell()
        for kennung, daten in m["agents"].items():  # leere Liste: jeder Agent, also jeder Blueprint
            self.assertFalse(detail.darf_lesen({**daten, "id": kennung}, self.mit([])), kennung)
        erlaubt = self.mit(["qs-pruefer-1"])
        self.assertEqual([k for k, d in m["agents"].items() if detail.darf_lesen({**d, "id": k}, erlaubt)], ["qs-pruefer-1"])
        self.assertFalse(detail.darf_lesen({**m["agents"]["qs-pruefer-1"], "id": "qs-pruefer-1"}, erlaubt, "Explore:s1"), "nie ein Subagent")
        with mock.patch.object(guard.kern, "modell", lambda: erlaubt):
            with self.als("qs-pruefer-1"):
                self.assertEqual(self.guard("Read", file_path=self.datei), "")
            with self.als("a1-po"):
                self.assertIn("detail_verdeckt", self.guard("Read", file_path=self.datei))
            self.assertEqual(len(self.gelesen()), 1, "die Weigerung liest nichts")
        for liste in (["einheit-a-repair"], ["a1-teamcoach"], ["fehlerinjektion-1"], ["qs-pruefer-1", "a1-po"], ["gibt-es-nicht"], "qs-pruefer-1", {"qs-pruefer-1": 1}, [1], [None], None):
            with self.subTest(liste=liste):
                self.assertEqual(detail.leserechte(self.mit(liste)), frozenset())
        self.assertEqual(detail.leserechte(None), frozenset())

    def test_s1665_lesen_nur_die_zwei_pruefer_und_nie_ein_subagent(self):
        pruefer = ["qs-pruefer-1", "qs-pruefer-2"]
        m = self.mit(pruefer)
        # das kleine Testmodell führt nur den ersten Prüfer
        m["agents"]["qs-pruefer-2"] = {**copy.deepcopy(m["agents"]["qs-pruefer-1"]), "id": "qs-pruefer-2"}
        self.assertEqual(sorted(k for k, d in m["agents"].items() if detail.darf_lesen({**d, "id": k}, m)), pruefer)
        for kennung, daten in m["agents"].items():
            self.assertFalse(detail.darf_lesen({**daten, "id": kennung}, m, "Explore:s1"), kennung)
        with mock.patch.object(guard.kern, "modell", lambda: m):
            for kennung in sorted(m["agents"]):
                with self.subTest(agent=kennung), self.als(kennung):
                    antwort = self.guard("Read", file_path=self.datei)
                    if kennung in pruefer:
                        self.assertEqual(antwort, "")
                    else:
                        self.assertIn("detail_verdeckt", antwort)
            for kennung in pruefer:
                with self.subTest(subagent_von=kennung), self.als(kennung), mock.patch.dict(os.environ, {"COASE_RUN": "L-5"}):
                    buchung.subagent_beginnen("L-5", f"s-{kennung}", "Explore", kennung, "x")
                    self.assertIn("detail_verdeckt", self.guard("Read", f"s-{kennung}", file_path=self.datei))
        self.assertEqual(sorted(e["agent"] for e in self.gelesen()), pruefer, "nur die zwei Prüfer haben gelesen, je mit Nachweis")

    def gelesen(self):
        return [e for e in self.kette() if e["art"] == "detail.lesen"]

    def test_agent_mit_leserecht_hinterlaesst_je_lesen_einen_nachweis(self):
        tag = self.verweis.split("#")[0]
        erlaubt = self.mit(["qs-pruefer-1"])
        with mock.patch.object(guard.kern, "modell", lambda: erlaubt), self.als("qs-pruefer-1"):
            faelle = [("Read", {"file_path": self.datei}, [tag]), ("Read", {"file_path": f"{self.home}/{self.datei.upper()}"}, [tag]),
                      ("Grep", {"pattern": "x", "path": self.datei}, [tag]), ("Grep", {"pattern": "x", "path": "laufzeit/detail"}, ["alle"]),
                      ("Bash", {"command": "grep -r x laufzeit/detail"}, ["alle"]), ("Glob", {"pattern": "laufzeit/detail/*"}, ["alle"]),
                      ("Bash", {"command": f"cat {self.datei}"}, [tag]), ("Bash", {"command": "cat laufzeit/det*/x.jsonl"}, ["alle"]),
                      ("Bash", {"command": f"cd laufzeit && cat detail/{tag}.jsonl"}, [tag]), ("Bash", {"command": f"cat < {self.datei}"}, [tag]),
                      ("Bash", {"command": "cat laufzeit/detail/aufrufe/toolu_9.json"}, ["aufrufe"]), ("Bash", {"command": "cat laufzeit/detail/geheimer-name"}, ["alle"])]
            for werkzeug, eingabe, ziele in faelle:
                with self.subTest(werkzeug=werkzeug, eingabe=eingabe):
                    ab = len(self.gelesen())
                    self.assertEqual(self.guard(werkzeug, **eingabe), "")
                    neu = self.gelesen()[ab:]
                    self.assertEqual([(e["agent"], e["ergebnis"], e["daten"]["verweis"], set(e["daten"])) for e in neu],
                                     [("qs-pruefer-1", "DECIDED", z, {"verweis", "sha256"}) for z in ziele])
                    for text in (ANKER_TEXT, "geheimer-name", str(self.home)):
                        self.assertNotIn(text, json.dumps(neu, ensure_ascii=False))
                    if ziele == [tag]:
                        self.assertEqual(neu[0]["daten"]["sha256"], hashlib.sha256((self.home / self.datei).read_bytes()).hexdigest())
            ab = len(self.gelesen())
            self.assertEqual(self.guard("Read", file_path="werkstatt/x.md"), "")
            self.assertEqual(len(self.gelesen()), ab, "nur für das Detailprotokoll")
            with mock.patch.object(detail, "lesen_buchen", side_effect=OSError("x")):
                self.assertNotEqual(self.guard("Read", file_path=self.datei), "", "ohne Nachweis kein Lesen")

    def test_t79_bestehende_firma_ohne_sperre_wird_gemeldet(self):
        sys.path.insert(0, str(PLATTFORMEN_ORDNER.parent / "bootstrap"))
        try:
            import erzeugen
        finally:
            sys.path.remove(str(PLATTFORMEN_ORDNER.parent / "bootstrap"))
        kern.json_schreiben(self.home / ".mcp.json", {"mcpServers": {}})
        # U7a: Jeder der drei Fälle ohne Detail-Sperre hat auch kein `~/.claude` in denyRead, darum kommt `sandbox_claude_offen` dazu, unter `wsl` auch
        # `sandbox_wsl_offen`. Die Betriebsart ist gesetzt, damit das Ergebnis nicht vom Prüfrechner abhängt; unter macos und linux nie `sandbox_wsl_offen`.
        for art in ("macos", "linux", "wsl"):
            u7a = ["sandbox_claude_offen"] + (["sandbox_wsl_offen"] if art == "wsl" else [])
            for fall, deny_read, erwartet in (("ausgeliefert", None, []), ("ohne den Ordner", ["./laufzeit/pruefung"], ["sandbox_detail_offen"] + u7a),
                                              ("leer", [], ["sandbox_detail_offen"] + u7a), ("ohne Liste", "weg", ["sandbox_detail_offen"] + u7a)):
                with mock.patch.object(erzeugen.kern, "betriebsart", return_value=art):
                    werte = erzeugen.einstellungen("python3", self.home)
                    if deny_read == "weg":
                        del werte["sandbox"]["filesystem"]["denyRead"]
                    elif deny_read is not None:
                        werte["sandbox"]["filesystem"]["denyRead"] = deny_read
                    kern.json_schreiben(self.home / ".claude" / "settings.json", werte)
                    with self.subTest(betriebsart=art, fall=fall), mock.patch.object(erzeugen, "_plattform_probe", return_value=True), \
                            mock.patch.object(erzeugen, "_linter", return_value=""), mock.patch.object(erzeugen, "_git_wert", return_value=""), \
                            mock.patch.object(erzeugen.kern, "nachweis"):
                        befunde = erzeugen.pruefen("python3")
                self.assertNotIn("konfiguration_kaputt", befunde)
                self.assertEqual([b for b in befunde if b.startswith("sandbox_")], erwartet, (art, fall))
                if art == "macos":
                    self.assertNotIn("sandbox_wsl_offen", befunde, fall)

    def test_mensch_liest_im_terminal_mit_nachweis_ohne_inhalt(self):
        with self.als(None):
            daten = self.ok(detail.lesen_mensch("gruender", self.verweis))
        self.assertEqual([s["tool_use_id"] for s in daten["saetze"]], ["toolu_1"])
        eintrag = self.letzter("detail.lesen")
        self.assertEqual(eintrag["daten"], {"verweis": self.verweis, "saetze": 1, "sha256": daten["sha256"]})
        self.assertNotIn(ANKER_TEXT, json.dumps(eintrag, ensure_ascii=False))
        with self.als(None):
            for schlecht in ("", "x", "../x#y", "2026-12-01#a/b", None, "L-../x"):
                self.nein(detail.lesen_mensch("gruender", schlecht), "detail_verweis_ungueltig")
            for fehlt in ("2000-01-01#toolu_1", self.verweis + "x", "L-999999"):
                self.nein(detail.lesen_mensch("gruender", fehlt), "detail_unbekannt")

    def test_lauf_und_sparring_lesen_nicht(self):
        for agent in ("a1-autor-1", "qs-pruefer-1", kern.STAB_AGENT):
            with self.subTest(agent=agent), self.als(agent):
                self.assertEqual(detail.lesen_mensch("gruender", self.verweis)["status"], "REFUSED")
        with self.als(None):
            self.nein(detail.lesen_mensch("sparring", self.verweis), "nur_gruender")
        self.assertNotIn(("detail.lesen", "DECIDED"), {(e["art"], e["ergebnis"]) for e in kern.nachweise_lesen()})

    def test_subagenten_trace(self):
        buchung.subagent_beginnen("L-5", "s1", "Explore", "a1-autor-1", "x")
        self.assertEqual(cli_lauf("trace", "L-6"), (1, "REFUSED trace_unbekannt\n"))
        kontext = {"agent": "a1-autor-1", "lauf": "L-5", "teil": detail.teil_aus({"agent_type": "Explore", "agent_id": "s1"})}
        detail.satz_schreiben("Read", "pre", "ok", {"file_path": ANKER_TEXT}, "toolu_3", teil=kontext["teil"], kontext=kontext)
        code, text = cli_lauf("trace", "L-5")
        self.assertEqual(code, 0)
        self.assertIn("L-5 Subagent s1 (Explore) von a1-autor-1 · Spur ohne Trace · ", text)
        self.assertIn(" bis offen · 1 Detailsätze\n", text)
        self.assertNotIn(ANKER_TEXT, text)
        with kern.transaktion() as db:
            db.execute("UPDATE subagent_laeufe SET trace_id = 'TR-N-1'")
        self.assertIn("Spur TR-N-1", cli_lauf("trace", "TR-N-1")[1])
        with kern.transaktion() as db:
            db.execute("UPDATE subagent_laeufe SET trace_id = 'bestand'")
        for kennung in ("bestand", "", "TR-N-1"):
            self.assertEqual(cli_lauf("trace", kennung)[0], 1, kennung)


class DetailWeg(test_architektweg.WegTest):
    def test_nicht_auf_dem_weg_des_architekten(self):
        with self.architekt_sitzung():
            self.verweigert(self.firma("detail", "2026-12-01#toolu_1", *self.chat()), "nur_gruender_terminal")
            self.verweigert(self.firma("detail", "2026-12-01#toolu_1"), "nur_mensch_im_eigenen_terminal")


class Mehrkosten(FirmaTest):
    """S-617: Die Lage zählt beim Budget nur offene Ziele."""

    def mehrkosten(self, run):
        kern.konfiguration_setzen(eur_je_usd=1.0)
        ziel = self.ziel_bereit()
        with self.als(None):
            self.ok(controlling.plan_setzen_mensch("gruender", "ziel", ziel, "betrieb", 100))
        self.lauf_buchen(run=run, story=ziel, kosten=125)
        return ziel

    def status(self, ziel, status):
        with kern.transaktion() as db:
            db.execute("UPDATE eintraege SET status = ? WHERE id = ?", (status, ziel))

    def gemeldet(self):
        """Wo die Lage das Ziel nennt: Ampel, „Bei dir“, Lage des Architekten, Stand-Seite."""
        s = dashboard.stand()
        with kern.lesen() as db:
            bei_dir = {p["ziel"] for p in dashboard.bei_dir(db) if p["art"] == "mehrkosten"}
        return dashboard._ampel(s), bei_dir, set(architekt_lage.daten(s)["budget"]["ziele_mehrkosten"]), set(lagestand.daten()["lage"]["budget"]["ziele_mehrkosten"])

    def test_abgenommenes_ziel_nicht_in_gelb(self):
        ziel = self.mehrkosten("mk-1")
        ampel, *stellen = self.gemeldet()
        self.assertTrue(ampel.startswith(f"GELB: Mehrkosten {ziel} "), ampel)  # Gegenprobe: offen bleibt GELB
        self.assertEqual(stellen, [{ziel}] * 3)
        for ende in ("abgenommen", "verworfen"):
            with self.subTest(ende=ende):
                self.status(ziel, ende)
                ampel, *stellen = self.gemeldet()
                self.assertEqual(ampel, "GRÜN")
                self.assertEqual(stellen, [set()] * 3)
                self.assertIn(ziel, {z["ziel"] for z in controlling.ziele_uebersicht() if z["mehrkosten"]}, "die Übersicht zeigt es weiter")

    def test_offenes_neben_abgenommenem_ziel(self):
        eins, zwei = self.mehrkosten("mk-1"), self.mehrkosten("mk-2")
        self.status(eins, "abgenommen")
        ampel, *stellen = self.gemeldet()
        self.assertTrue(ampel.startswith(f"GELB: Mehrkosten {zwei} "), ampel)
        self.assertNotIn(f"{eins} (", ampel)
        self.assertEqual(stellen, [{zwei}] * 3)

    def test_unbekanntes_ziel_bleibt(self):
        zeile = {"ziel": "Z-999", "mehrkosten": True}
        self.assertEqual(controlling.ziele_offen([zeile]), [zeile])


class Begriffe(unittest.TestCase):
    """S-618 (Q-Begriff-Endstand, Teil C): Die Begriffe im Glossar stehen auf dem Endstand des Codes."""

    WURZEL = PLATTFORMEN_ORDNER.parent
    ABSCHNITT = "## Begriffe auf dem Endstand"
    IM_CODE, OHNE = "Im Code:", "Ohne Gegenstück im Code:"
    ERWARTET = {"Endstand", "Wirkung nach außen", "Plan-Hash", "go-Hash", "Vorbereitungsschritt zur Planung", "Weg C", "Stub", "Deckel D",
                "Dauerauftrag Nachtbudget DA-n", "`takt.durchgang`", "Zielbudget B", "Verfügbares Zielbudget", "Topf-Periode", "Akteur-Zählregel", "Merge / Integration",
                "Hindernis", "`bauend` / `fachreviewer`"}
    # Je Begriff die tragenden Teile der Vorgabe (z35neu-ziel.md, Begriffe; vorgabe-e34 zu S-457, S-460, S-468), ohne Beträge und Faktoren
    INHALT = {
        "Plan-Hash": ("sha256 des geprüften Planinhalts", "einschließlich der Zurückstellungsliste"),
        "Weg C": ("`--als architekt` mit dem Wort des Gründers im Chat", "Herkunft chat"),
        "Stub": ("Agentenrolle der Probefirma mit fester Antwort aus der Fixture", "ohne Modellaufruf"),
        "Zielbudget B": ("EUR, vom Gründer bei der Zielfreigabe festgelegt",),
        "Deckel D": ("D = B × f", "Zwischen B und D erhöht der Architekt das verfügbare Zielbudget", "Ketteneintrag und Sofortnachricht", "B und D bleiben dabei unverändert",
                     "über D entscheidet nur der Gründer"),
        "Verfügbares Zielbudget": ("Betrag, bis zu dem ein Ziel buchen darf", "Zu Beginn B", "bis höchstens D", "Umbuchungen verschieben es zwischen Zielen derselben Einheit",
                                   "Freigabewert B bleibt dabei unverändert"),
        "Topf-Periode": ("Tagesdeckel je Kalendertag (UTC), Wochenbudget je Budgetwoche, Zielbudget und D je Ziel",),
        "Dauerauftrag Nachtbudget DA-n": ("Gegenstand (Wochenbudget genau einer Einheit), Fenster und Basiswert", "erhöht der Architekt den Gegenstand im Fenster",
                                          "kumuliert höchstens", "des Basiswerts", "Ein Zielbudget ist kein Gegenstand", "nur der Gründer im Terminal"),
        "`takt.durchgang`": ("Kettentyp je Takt-Durchgang; Zählquelle für k14",),
        "Akteur-Zählregel": ("zählt als Gründer, wenn wer oder fuer_wen gleich `mensch:gruender` ist", "in der Probefirma auch bei der Prüfrolle"),
        "Merge / Integration": ("Merge ist Push oder PR ins entfernte Repo (Klasse A)", "lokalen Hauptzweigs (Klasse B)"),
        "Hindernis": ("Von der Plattform belegter Grund für blockiert mit Bezug zur Story",),
        "`bauend` / `fachreviewer`": ("Story-Felder", "Zur Umsetzung weckt der Takt nur den Bauenden, zur Fachreview nur den Fachreviewer"),
    }

    def setUp(self):
        self.text = (self.WURZEL / "operator" / "werkzeuge" / "glossar.md").read_text(encoding="utf-8")

    def symbol(self, name):
        """Steht `modul.name` als Funktion, Klasse oder Konstante auf oberster Ebene des Moduls?"""
        modul, _, rest = name.partition(".")
        for ordner in ("plattformen", "operator/werkzeuge", "plattformen/tests"):
            pfad = self.WURZEL / ordner / f"{modul}.py"
            if pfad.is_file():
                namen = set()
                for knoten in ast.parse(pfad.read_text(encoding="utf-8")).body:
                    if isinstance(knoten, (ast.FunctionDef, ast.ClassDef)):
                        namen.add(knoten.name)
                    elif isinstance(knoten, ast.Assign):
                        namen |= {z.id for z in knoten.targets if isinstance(z, ast.Name)}
                return rest in namen
        return False

    def texte_im_code(self):
        """Alle Texte des Codes ohne Docstrings, dazu die Datendateien der Plattform als Ganzes."""
        texte = [p.read_text(encoding="utf-8") for p in sorted(PLATTFORMEN_ORDNER.glob("*.json"))]
        for pfad in (*sorted(PLATTFORMEN_ORDNER.glob("*.py")), *sorted((self.WURZEL / "operator" / "werkzeuge").glob("*.py"))):
            baum = ast.parse(pfad.read_text(encoding="utf-8"))
            lose = {id(k.value) for k in ast.walk(baum) if isinstance(k, ast.Expr)}
            texte += [k.value for k in ast.walk(baum) if isinstance(k, ast.Constant) and isinstance(k.value, str) and id(k) not in lose]
        return "\n".join(texte)

    def funktion(self, modul, name):
        baum = ast.parse((PLATTFORMEN_ORDNER / f"{modul}.py").read_text(encoding="utf-8"))
        return next(k for k in baum.body if isinstance(k, ast.FunctionDef) and k.name == name)

    def vorbereitung_im_code(self):
        """Was `vorbereitung_pruefen` zulässt, als Satzteile des Glossars: Arten und Planungsstatus aus dem Code."""
        status = [[w.value for w in k.elts] for k in ast.walk(self.funktion("ausfuehrbarkeit", "vorbereitung_pruefen"))
                  if isinstance(k, ast.Tuple) and k.elts and all(isinstance(w, ast.Constant) and isinstance(w.value, str) for w in k.elts)]
        self.assertEqual(len(status), 1, "genau eine Wertemenge: die Planungsstatus")
        oder = lambda werte: ", ".join(werte[:-1]) + " oder " + werte[-1]
        return f"nimmt die Art {oder(ausfuehrbarkeit.SCHRITT_ARTEN)} an, solange die Planung im Status {oder(status[0])} steht"

    def eintraege(self, text):
        """[(Begriff, Definition, Namen im Code, Namen ohne Gegenstück)] des Abschnitts."""
        ergebnis = []
        for zeile in text.partition(self.ABSCHNITT)[2].partition("\n## ")[0].splitlines():
            if not zeile.startswith("- "):
                continue
            begriff, _, rest = zeile[len("- **"):].partition("**: ")
            rest, _, ohne = rest.partition(self.OHNE)
            definition, _, im_code = rest.partition(self.IM_CODE)
            ergebnis.append((begriff, definition.strip(), re.findall(r"`([^`]+)`", im_code), re.findall(r"`([^`]+)`", ohne)))
        return ergebnis

    def befunde(self, text):
        fund = [("pfad_fehlt", p) for p in re.findall(r"`((?:plattformen|operator|model)/[^`]+)`", text) if not (self.WURZEL / p).is_file()]
        eintraege, vorhanden = self.eintraege(text), self.texte_im_code()
        namen = [e[0] for e in eintraege]
        fund += [("begriff_fehlt", b) for b in sorted(self.ERWARTET - set(namen))]
        fund += [("begriff_doppelt", b) for b in sorted({b for b in namen if namen.count(b) > 1})]
        fund += [("begriff_doppelt", b) for b in sorted({b for b in namen if text.count(f"- **{b}**:") > 1 and namen.count(b) == 1})]
        for begriff, definition, im_code, ohne in eintraege:
            if not definition:
                fund.append(("definition_fehlt", begriff))
            if not im_code and not ohne:
                fund.append(("verweis_fehlt", begriff))
            fund += [("nicht_im_code", v) for v in im_code if not self.symbol(v)]
            fund += [("doch_im_code", v) for v in ohne if v in vorhanden or self.symbol(v)]
        werte = {b: d for b, d, _, _ in eintraege}
        if not werte.get("Wirkung nach außen", "").endswith("mit den Werten " + ", ".join(aussen.WIRKUNGEN) + "."):
            fund.append(("werte_abweichend", "Wirkung nach außen"))
        if not werte.get("go-Hash", "").endswith("mit den Feldern " + ", ".join(planung.GO_HASH_FELDER) + "."):
            fund.append(("werte_abweichend", "go-Hash"))
        modell = json.loads((self.WURZEL / "model" / "k10-faehigkeiten.yaml").read_text(encoding="utf-8"))["begriffe"]
        fund += [("definition_abweichend", b) for b, d in modell.items() if not werte.get(b, "").startswith(d + ". ")]
        fund += [("inhalt_fehlt", b) for b, teile in self.INHALT.items() if not all(t in werte.get(b, "") for t in teile)]
        if self.vorbereitung_im_code() not in werte.get("Vorbereitungsschritt zur Planung", ""):
            fund.append(("werte_abweichend", "Vorbereitungsschritt zur Planung"))
        return fund

    def test_begriffe_endstand(self):
        self.assertEqual(self.befunde(self.text), [])
        endstand = next(e for e in self.eintraege(self.text) if e[0] == "Endstand")
        for teil in ("Commit der Integration der letzten Story des Ziels", "lokalen Hauptzweig des Produkts organisation", "Ketteneintrag", "je Ziel ein eigener", "denselben Commit (M-5)"):
            self.assertIn(teil, endstand[1])

        # Weg C: `als_architekt` ruft die Prüfung des Worts im Chat wirklich auf und setzt die Herkunft chat
        weg = list(ast.walk(self.funktion("dauerauftrag", "als_architekt")))
        self.assertIn("_chat_pruefen", {k.func.id for k in weg if isinstance(k, ast.Call) and isinstance(k.func, ast.Name)})
        self.assertIn("chat", {k.value for k in weg if isinstance(k, ast.Constant)})
        self.assertEqual(self.ERWARTET - set(self.INHALT), {"Endstand", "Wirkung nach außen", "go-Hash", "Vorbereitungsschritt zur Planung"}, "diese vier prüft `befunde` oder dieser Test eigens")

    def test_begriffe_abweichung_wird_gemeldet(self):
        for alt, neu, erwartet in (
                ("`planung.go_hash`", "`planung.go_summe`", ("nicht_im_code", "planung.go_summe")),
                ("`messregeln.endstand`", "`gibtesnicht.endstand`", ("nicht_im_code", "gibtesnicht.endstand")),
                ("- **Endstand**", "- **Schlussstand**", ("begriff_fehlt", "Endstand")),
                ("- **Weg C**", "- **Stub**", ("begriff_doppelt", "Stub")),
                ("- **Basiswert**", "- **Plan-Hash**", ("begriff_doppelt", "Plan-Hash")),
                (" Im Code: `aussen.WIRKUNGEN`.", "", ("verweis_fehlt", "Wirkung nach außen")),
                ("zahlung, merge", "zahlung", ("werte_abweichend", "Wirkung nach außen")),
                ("paketbezug, anleger", "paketbezug", ("werte_abweichend", "go-Hash")),
                ("eine Infrastrukturlücke schließt. Grenze", "eine Lücke schließt. Grenze", ("definition_abweichend", "Vorbereitungsschritt zur Planung")),
                ("Ohne Gegenstück im Code: `takt.durchgang`", "Ohne Gegenstück im Code: `integration.einarbeiten`", ("doch_im_code", "integration.einarbeiten")),
                ("teams, vorlage oder beantragt", "teams oder vorlage", ("werte_abweichend", "Vorbereitungsschritt zur Planung")),
                ("die Art werkzeug oder probe", "die Art werkzeug", ("werte_abweichend", "Vorbereitungsschritt zur Planung")),
                ("D = B × f", "D = B + f", ("inhalt_fehlt", "Deckel D")),
                ("kumuliert höchstens", "höchstens", ("inhalt_fehlt", "Dauerauftrag Nachtbudget DA-n")),
                ("fester Antwort aus der Fixture", "freier Antwort", ("inhalt_fehlt", "Stub")),
                ("Herkunft chat", "Herkunft dauerauftrag", ("inhalt_fehlt", "Weg C")),
                ("- **Hindernis**", "- **Sperre**", ("begriff_fehlt", "Hindernis")),
                ("`storyfelder.bauende`", "`storyfelder.gibtesnicht`", ("nicht_im_code", "storyfelder.gibtesnicht")),
                ("Ohne Gegenstück im Code: `story.besetzen`", "Ohne Gegenstück im Code: `_ohne_schreibweg`", ("doch_im_code", "_ohne_schreibweg")),
                ("`plattformen/planpruefer.json`", "`plattformen/planpruefer_alt.json`", ("pfad_fehlt", "plattformen/planpruefer_alt.json"))):
            with self.subTest(erwartet=erwartet):
                self.assertEqual(self.text.count(alt), 1, "der Eingriff trifft genau eine Stelle")
                self.assertIn(erwartet, self.befunde(self.text.replace(alt, neu)))

    def test_begriffe_abschnitt_fehlt(self):
        fund = self.befunde(self.text.replace(self.ABSCHNITT, "## Anderes"))
        self.assertTrue({("begriff_fehlt", b) for b in self.ERWARTET} <= set(fund))


if __name__ == "__main__":
    unittest.main()


class U17jVerblint(unittest.TestCase):
    """U17j (k1): Die Handlungen aus U17g (E16-16 `story.fortsetzen`, E16-07 intern `verwerfen.story` und `verwerfen.feature`) haben ihre Zeile im Register,
    nach dem Muster von `verwerfen.ziel_freigegeben`, und `verblint.pruefen` hat am Repo keinen Befund. Am alten Stand (ef299c22) fehlen die drei Zeilen,
    `pruefen` meldet je `handlung_ohne_verb`."""

    def zeile(self, handlung):
        treffer = [z for z in verblint.laden()["handlungen"] if z["handlung"] == handlung]
        self.assertEqual(len(treffer), 1, handlung)
        return treffer[0]

    def test_s1_verwerfen_story_und_feature_wie_das_freigegebene_ziel(self):
        muster = {k: v for k, v in self.zeile("intern:verwerfen.ziel_freigegeben").items() if k != "handlung"}
        for name in handlung_weg.VERWERFEN_STAB_SITZUNG.values():
            with self.subTest(name=name):
                self.assertEqual(verblint.handlungen()[f"intern:{name}"], "e16")
                self.assertEqual({k: v for k, v in self.zeile(f"intern:{name}").items() if k != "handlung"}, muster)

    def test_s1_story_fortsetzen_hat_verb_und_weg(self):
        zeile = self.zeile("cli:story.fortsetzen")
        self.assertEqual(verblint.handlungen()["cli:story.fortsetzen"], "e16")
        self.assertEqual((zeile["verb"], zeile["verb_art"], zeile["einstieg"], zeile["sender"]),
                         ("story.fortsetzen", "cli", "backlog:fortsetzen_mensch", ["backlog:_fortsetzen"]))
        self.assertEqual(verblint.klasse(zeile), "neben")
        self.assertIn("story.fortsetzen", verblint.befehle())

    def test_s1_pruefen_am_repo_ohne_befund(self):
        self.assertEqual(verblint.pruefen(), [])
        aus = io.StringIO()
        with contextlib.redirect_stdout(aus):
            self.assertEqual(verblint.main(), 0)
        self.assertTrue(aus.getvalue().strip().splitlines()[-1].startswith("verblint: 0 Befunde, "))
