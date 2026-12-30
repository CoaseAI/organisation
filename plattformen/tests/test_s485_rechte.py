"""S-485 (G-31, k7-Bericht, k7-Impuls-Rueckgabe, FV-4; Z-38 A-k7), Rechte-Teil (Entscheidung des Gründers 03.12.: jetzt bauen, ausgeschaltet): die Werkzeuge
`planpruefung_lesen` und `pruefung_abgeben` an der Plattform backlog für die Identität des Planprüfers, der Weckweg (Arbeit `planpruefer_bericht`) und ihr
Schalter (`planpruefung.werkzeug_an`). Ausgeliefert ist nichts davon wirksam; die Positivtests schalten nur in der Fixture ein, über den Weg des Gründers im
eigenen Terminal. Der Planprüfer selbst gilt in der Fixture (`test_planfreigabe.MitAntrag`, Ersatz von `planpruefung.eingeschaltet`)."""
import contextvars
import importlib
import inspect
import json
import os
import sqlite3
import unittest
from pathlib import Path
from unittest import mock

import test_planfreigabe as basis
from hilfe import schreibe_json
from test_handlung_weg import architekt

import backlog
import dauerauftrag
import freigabe
import handlung_weg
import kern
import launcher
import planpruefer
import planpruefung
import planung
import profile
import server
import takt
import vollmacht
import weckregeln

PRUEFER = basis.PRUEFER
NAMEN = ("planpruefung_lesen", "pruefung_abgeben")


class S485Test(basis.MitAntrag):
    """Beantragt, Planprüfer gilt, Identität erteilt; das Werkzeug ist aus, bis `ein` es über den Weg des Gründers einschaltet."""

    def ein(self):
        with self.als(None):
            self.ok(planpruefung.werkzeug_einschalten_mensch("gruender", "Fixture"))

    def aus(self):
        with self.als(None):
            self.ok(planpruefung.werkzeug_ausschalten_mensch("gruender", "Befund im Betrieb"))

    def an(self):
        with kern.lesen() as db:
            return planpruefung.werkzeug_an(db)

    def zeilen_schalter(self):
        with kern.lesen() as db:
            return db.execute("SELECT COUNT(*) FROM planpruefer_werkzeug_schalter").fetchone()[0]

    def zeile_schalter(self, stand):
        with kern.transaktion() as db:
            db.execute("INSERT INTO planpruefer_werkzeug_schalter (id, stand, grund, mensch, ts) VALUES (?, ?, 'g', 'gruender', ?)",
                       (kern.neue_id(db, "PPW"), stand, kern.jetzt_iso()))

    def eingabe(self):
        with kern.lesen() as db:
            paket = planung.eingabepaket(db, self.p)
        return paket["plan_hash"], planpruefer.eingabe_sha256(paket)

    def im_lauf(self, lauf="L-s485"):
        """S-1673: Der Lesestand hängt am Lauf, den sonst der Launcher setzt."""
        return mock.patch.dict(os.environ, {"COASE_RUN": lauf})

    def lesen(self, agent=PRUEFER, planung_id=None, seite=0, lauf="L-s485"):
        with self.als(agent), self.im_lauf(lauf):
            return backlog.planpruefung_lesen(planung_id or self.p, seite)

    def lesen_alles(self, lauf="L-s485"):
        """S-1673: jede Seite lesen, wie es `pruefung_abgeben` verlangt."""
        erste = self.ok(self.lesen(lauf=lauf))
        for nr in range(2, erste.get("seiten", 1) + 1):
            self.ok(self.lesen(seite=nr, lauf=lauf))

    def abgeben(self, agent=PRUEFER, urteil="bestanden", befunde=(), eingabe=None, planung_id=None, lauf="L-s485"):
        plan_hash, richtig = self.eingabe()
        with self.als(agent), self.im_lauf(lauf):
            return backlog.pruefung_abgeben(planung_id or self.p, richtig if eingabe is None else eingabe,
                                            {"planung": self.p, "plan_hash": plan_hash, "urteil": urteil, "befunde": list(befunde)})

    def berichte(self):
        with kern.lesen() as db:
            return db.execute("SELECT COUNT(*) FROM planpruefungen").fetchone()[0]

    def angeboten(self):
        """Die Werkzeuge aus NAMEN, die der Server der Plattform backlog anbietet."""
        with mock.patch("mcp_stdio.bedienen") as bedienen, mock.patch("sys.stderr"):
            code = contextvars.copy_context().run(server.main, ["backlog"])
        self.assertEqual(code, 0)
        return {w.werkzeug["name"] for w in bedienen.call_args.args[1]} & set(NAMEN)

    def ausloesen(self):
        with kern.im_kontext(kern.plattform_kontext("takt")):
            return planpruefung.ausloesen()

    def geweckt(self):
        with kern.lesen() as db:
            return {a[1]: a for a in planung.faellige_arbeit(db, kern.modell()) if a[0] == planpruefung.ART}

    def vorlage(self):
        with self.als("a1-po"):
            return self.ok(planung.planung_lesen(self.p))

    def tabelle(self, aendern):
        """Ändert nur die Weck-Tabelle im Modell der Fixture (wie test_weckregeln.Basis.tabelle)."""
        pfad = self.home / "laufzeit" / "modell.json"
        modell = json.loads(pfad.read_text(encoding="utf-8"))
        aendern(modell["platforms"]["wecken"])
        schreibe_json(pfad, modell)


class S485Schalter(S485Test):
    def test_s485_ausgeliefert_ist_der_schalter_aus(self):
        self.assertIn("200_planpruefer_werkzeug", [name for name, _ in kern.MIGRATIONEN])
        self.assertEqual(self.zeilen_schalter(), 0)
        self.assertFalse(self.an())

    def test_s485_unlesbarer_oder_fremder_wert_ist_aus_und_die_letzte_zeile_gilt(self):
        for stand in ("AN", "ja", "", "true", " an", "an ", "ein"):
            self.zeile_schalter(stand)
            self.assertFalse(self.an(), repr(stand))
        self.zeile_schalter("an")
        self.assertTrue(self.an())
        self.zeile_schalter("kaputt")
        self.assertFalse(self.an(), "die letzte Zeile gilt, unlesbar ist aus")
        leer = sqlite3.connect(":memory:")
        self.addCleanup(leer.close)
        leer.row_factory = sqlite3.Row
        self.assertFalse(planpruefung.werkzeug_an(leer), "ohne Tabelle aus")

    def test_s485_einschalten_nur_mit_grund(self):
        with self.als(None):
            for grund in ("", "  ", None):
                self.nein(planpruefung.werkzeug_einschalten_mensch("gruender", grund), "pflichtfeld_leer:grund")
            self.nein(planpruefung.werkzeug_einschalten_mensch("gruender", "x" * (planung.GO_TEXT_MAX + 1)), "text_zu_lang:grund")
        self.assertEqual((self.an(), self.zeilen_schalter()), (False, 0))

    def test_s485_ausschalten_nimmt_den_schalter_zurueck(self):
        self.ein()
        self.assertTrue(self.an())
        self.ok(self.lesen())
        self.aus()
        self.assertFalse(self.an())
        self.nein(self.lesen(), planpruefung.WERKZEUG_AUS)
        self.nein(self.abgeben(), planpruefung.WERKZEUG_AUS)
        ein, aus = self.letzter("planpruefer.werkzeug_einschalten"), self.letzter("planpruefer.werkzeug_ausschalten")
        self.assertEqual((ein["agent"], aus["agent"], ein["daten"]["stand"], aus["daten"]["stand"]), ("mensch:gruender", "mensch:gruender", "an", "aus"))
        self.assertNotIn("Befund im Betrieb", json.dumps(aus["daten"], ensure_ascii=False), "der Grund steht nur in der Tabelle")
        self.assertEqual(self.berichte(), 0)

    def test_s485_kein_agentenweg_setzt_den_schalter(self):
        """Je Richtung: Agent, Architektenweg (Chat, Dauerauftrag, Vollmacht), Stab-Sitzung, fehlendes Terminal und das Sparring verweigert
        `nur_gruender_terminal`, vor jeder anderen Prüfung."""
        wege = set()
        for funktion in (planpruefung.werkzeug_einschalten_mensch, planpruefung.werkzeug_ausschalten_mensch):
            aufruf = lambda mensch: funktion(mensch, "g")  # noqa: E731
            for agent in (kern.STAB_AGENT, "unternehmensarchitekt", PRUEFER, "einheit-a-teamcoach"):
                with self.subTest(funktion=funktion.__name__, agent=agent), self.als(agent):
                    wege.add(self.nein(aufruf("gruender"), "nur_gruender_terminal")["daten"]["weg"])
            for weg in ("chat", "dauerauftrag", "vollmacht"):
                with self.subTest(funktion=funktion.__name__, weg=weg), kern.im_kontext(architekt(weg)):
                    wege.add(self.nein(aufruf("gruender"), "nur_gruender_terminal")["daten"]["weg"])
            with self.als(None), mock.patch.dict(os.environ, {"COASE_SITZUNG": "S-1"}):
                wege.add(self.nein(aufruf("gruender"), "nur_gruender_terminal")["daten"]["weg"])
            with self.als(None), mock.patch.object(kern, "terminal_fehlt", lambda *a, **k: "stdin"):
                wege.add(self.nein(aufruf("gruender"), "nur_gruender_terminal")["daten"]["weg"])
            with self.als(None):
                wege.add(self.nein(aufruf("sparring"), "nur_gruender_terminal")["daten"]["weg"])
        self.assertEqual(wege, {"agent", "architektenweg", "sitzung", "kein_terminal", "nur_gruender"})
        self.assertEqual((self.an(), self.zeilen_schalter()), (False, 0))

    def test_s485_kein_agent_schaltet_ueber_den_befehl(self):
        for agent in (kern.STAB_AGENT, "unternehmensarchitekt", PRUEFER):
            with self.als(agent):
                for aktion in ("werkzeug-einschalten", "werkzeug-ausschalten"):
                    text = basis.befehl("planpruefer", aktion, "--grund", "g")
                    self.assertTrue(text.startswith("REFUSED nur_gruender_terminal"), text)
        self.assertEqual((self.an(), self.zeilen_schalter()), (False, 0))

    def test_s485_schalter_ist_weder_werkzeug_noch_konfiguration_noch_vollmacht(self):
        namen = {f.werkzeug["name"] for p in profile.PLATTFORMEN for f in importlib.import_module(p).WERKZEUGE}
        self.assertEqual({n for n in namen if "schalten" in n}, set())
        for handlung in ("planpruefer.werkzeug-einschalten", "planpruefer.werkzeug-ausschalten"):
            self.assertNotIn(handlung, dauerauftrag.HANDLUNGEN, "kein Dauerauftrag trägt es")
            self.assertIsNone(handlung_weg.zeile_fuer(handlung), "keine Zeile von E-16, also keine der Vollmacht")
            self.assertNotIn(handlung, vollmacht.WIRKSAM)
            self.assertIn(handlung, handlung_weg.CLI_NUR_GRUENDER)
        self.assertIn("planpruefung:_werkzeug_schalten", handlung_weg.AUFRUFSTELLEN)
        self.assertIsNone(handlung_weg.AUFRUFSTELLEN["planpruefung:_werkzeug_schalten"], "nie in der Stab-Sitzung")
        kern.konfiguration_setzen(planpruefer_werkzeug="an", planpruefer_werkzeug_schalter="an", werkzeug="an")
        self.assertFalse(self.an(), "die Konfiguration schaltet nichts")
        ordner = Path(planpruefung.__file__).resolve().parent
        stellen = [d.name for d in sorted(ordner.glob("*.py")) for _ in range(d.read_text(encoding="utf-8").count("INTO planpruefer_werkzeug_schalter"))]
        self.assertEqual(stellen, ["planpruefung.py"])
        rumpf = inspect.getsource(planpruefung._werkzeug_schalten)
        self.assertLess(rumpf.index("nur_gruender_terminal"), rumpf.index("INTO planpruefer_werkzeug_schalter"))

    def test_s485_befehl_des_gruenders_schaltet_ein_und_aus(self):
        with self.als(None):
            text = basis.befehl("planpruefer", "werkzeug-einschalten", "--grund", "Gründer", "--mensch", "gruender")
        self.assertTrue(text.startswith("DECIDED"), text)
        self.assertTrue(self.an())
        with self.als(None):
            self.assertTrue(basis.befehl("planpruefer", "werkzeug-ausschalten", "--grund", "").startswith("REFUSED pflichtfeld_leer:grund"))
            self.assertTrue(self.an())
            self.assertTrue(basis.befehl("planpruefer", "werkzeug-ausschalten", "--grund", "Befund").startswith("DECIDED"))
        self.assertFalse(self.an())
        with kern.lesen() as db:
            self.assertTrue(planpruefung.eingeschaltet(db), "der Schalter des Planprüfers selbst bleibt, wie er ist")


class S485Werkzeuge(S485Test):
    def test_s485_werkzeuge_an_der_plattform_backlog_und_in_der_positivliste(self):
        werkzeuge = {f.werkzeug["name"]: f for f in backlog.WERKZEUGE}
        self.assertLessEqual(set(NAMEN), set(werkzeuge))
        self.assertLessEqual(set(NAMEN), set(profile.werkzeug_positivliste()["backlog"]))
        self.assertEqual((werkzeuge["planpruefung_lesen"].werkzeug["liest"], werkzeuge["pruefung_abgeben"].werkzeug["liest"]), (False, False))  # S-1673: Lesestand wird geschrieben
        self.assertEqual([werkzeuge[n].werkzeug["inputSchema"]["required"] for n in NAMEN], [["planung_id"], ["planung_id", "eingabe_sha256", "ergebnis"]])
        self.assertEqual(werkzeuge["pruefung_abgeben"].werkzeug["inputSchema"]["properties"]["ergebnis"]["type"], "object")
        self.assertEqual(self.angeboten(), set(NAMEN), "der Server bietet beide an; ausgeliefert verweigern sie")

    def test_s485_ausgeliefert_ist_kein_werkzeug_erreichbar(self):
        with self.als("fremd"):
            self.nein(backlog.pruefung_abgeben(self.p, "a" * 64, {}), "unbekannte_identitaet")
            self.nein(backlog.planpruefung_lesen(self.p), "unbekannte_identitaet")
        for agent in (PRUEFER, "a1-po", kern.STAB_AGENT):
            with self.subTest(agent=agent):
                self.nein(self.lesen(agent), planpruefung.WERKZEUG_AUS)
                self.nein(self.abgeben(agent), planpruefung.WERKZEUG_AUS)
        self.nein(self.lesen(planung_id="PL-999"), planpruefung.WERKZEUG_AUS)  # vor jeder Prüfung des Verbs
        self.nein(self.abgeben(planung_id="PL-999"), planpruefung.WERKZEUG_AUS)
        self.assertEqual(self.berichte(), 0)
        self.assertEqual([e for e in self.kette() if e["art"] in ("planung.pruefung", "backlog.pruefung_abgeben") and e["ergebnis"] != "REFUSED"], [])

    def test_s485_bericht_ueber_das_werkzeug_in_vorlage_und_impuls(self):
        """k7-Bericht und k7-Impuls-Rueckgabe auf dem Weg des Werkzeugs: Der Bericht steht lesbar in der Vorlage, und der Impuls des Ablehnenden trägt ihn."""
        self.ein()
        gelesen = self.ok(self.lesen())
        plan_hash, eingabe = self.eingabe()
        self.assertEqual((gelesen["plan_hash"], gelesen["eingabe_sha256"], gelesen["geprueft"]), (plan_hash, eingabe, False))
        self.assertEqual((gelesen["auftrag"], [r["id"] for r in gelesen["regeln"]]),
                         (planpruefer.checkliste()["auftrag"], [r["id"] for r in planpruefer.checkliste()["regeln"]]))
        self.assertEqual(planpruefer.eingabe_sha256(gelesen["paket"]), eingabe, "genau das Paket, an das der Bericht gebunden ist")
        antwort = self.ok(self.abgeben(urteil="nicht_bestanden", befunde=[basis.befund()]))
        self.assertEqual(antwort["urteil"], "nicht_bestanden")
        werkzeug, verb = self.letzter("backlog.pruefung_abgeben"), self.letzter("planung.pruefung")
        self.assertEqual((werkzeug["agent"], werkzeug["daten"]["id"], werkzeug["daten"]["weg"]), (PRUEFER, antwort["id"], "werkzeug"))
        self.assertEqual((verb["agent"], verb["daten"]["wer"], verb["daten"]["ergebnis"]), (PRUEFER, PRUEFER, "nicht_bestanden"))
        bericht = self.vorlage()["pruefung"]
        self.assertEqual((bericht["id"], bericht["gueltig"], bericht["befunde"]), (antwort["id"], True, [basis.befund()]))
        self.assertTrue(self.ok(self.lesen())["geprueft"])
        self.assertEqual(self.planung_von(self.story)["status"], "beantragt", "der Bericht lehnt nichts selbst ab")
        with self.als(None):
            self.ok(freigabe.ablehnen(self.antrag, "gruender", "zu groß", "schnitt"))
        with kern.lesen() as db:
            grund = planung.impulse_mit_antworten(db, self.p)[-1]["grund"]
        self.assertEqual(grund, f"zu groß (Planprüfung {antwort['id']}, nicht_bestanden: PF-2)")

    def test_s485_werkzeug_haelt_die_pruefungen_des_verbs(self):
        self.ein()
        self.nein(self.abgeben("a1-autor-2"), "nur_planpruefer")
        self.nein(self.lesen("a1-autor-2"), "nur_planpruefer")
        for agent in ("a1-po", kern.STAB_AGENT):
            with self.subTest(agent=agent):
                self.nein(self.abgeben(agent), "pruefer_nicht_unabhaengig")
                self.nein(self.lesen(agent), "pruefer_nicht_unabhaengig")
        for wert in ("", "b" * 64):
            self.nein(self.abgeben(eingabe=wert), "pruefung_eingabe_abweichend")
        self.nein(self.abgeben(befunde=[basis.befund(schwere="")]), "schwere_fehlt")
        with mock.patch.object(planpruefung, "eingeschaltet", lambda db: False):
            self.nein(self.abgeben(), "planpruefer_ausgeschaltet")
            self.nein(self.lesen(), "planpruefer_ausgeschaltet")
        self.assertEqual(self.berichte(), 0)
        self.lesen_alles()
        self.ok(self.abgeben())
        self.nein(self.abgeben(), "pruefung_bereits_da")
        self.sql("UPDATE planungen SET status = 'vorlage' WHERE id = ?", self.p)
        self.nein(self.abgeben(), "planung_nicht_beantragt")
        self.nein(self.lesen(), "planung_nicht_beantragt")
        self.assertEqual(self.berichte(), 1)

    def test_s485_widerrufene_identitaet_berichtet_nicht(self):
        self.ein()
        self.sql("UPDATE planpruefer_identitaeten SET widerrufen = ?", kern.jetzt_iso())
        self.nein(self.abgeben(), "nur_planpruefer")
        self.nein(self.lesen(), "nur_planpruefer")
        self.assertEqual(self.berichte(), 0)

    def test_s485_nach_ausschalten_verweigern_die_werkzeuge_sofort(self):
        self.ein()
        self.ok(self.lesen())
        self.ausloesen()
        self.assertEqual(set(self.geweckt()), {PRUEFER})
        self.aus()
        self.nein(self.lesen(), planpruefung.WERKZEUG_AUS)
        self.nein(self.abgeben(), planpruefung.WERKZEUG_AUS)
        self.assertEqual((self.geweckt(), self.berichte()), ({}, 0))
        with kern.lesen() as db:
            self.assertTrue(planpruefung.gilt(db, self.p), "der Planprüfer gilt weiter, nur sein Werkzeug ist aus")


class S485Wecken(S485Test):
    def test_s485_ohne_schalter_weckt_der_auftrag_niemanden(self):
        self.assertEqual(self.ausloesen(), {"neu": [self.p]}, "der Prüfauftrag entsteht wie bisher")
        m = kern.modell()
        with kern.lesen() as db:
            self.assertEqual(planpruefung.wecken(db, m), [])
            arbeit = planung.faellige_arbeit(db, m)
            with mock.patch.object(planpruefung, "wecken", lambda *a, **k: []):
                self.assertEqual(planung.faellige_arbeit(db, m), arbeit, "dieselbe Ausgabe wie ohne das Wecken")
        self.assertEqual([a for a in arbeit if a[0] == planpruefung.ART], [])
        self.assertEqual([u for u in takt.faellige_arbeit()[1] if u.get("regel") == planpruefung.ART], [])

    def test_s485_mit_schalter_weckt_den_planpruefer_zum_auftrag(self):
        self.sql("INSERT INTO planpruefer_identitaeten (agent, erteilt) VALUES ('a1-po', ?)", kern.jetzt_iso())  # Planer: nie unabhängig
        self.ein()
        self.assertEqual(self.geweckt(), {}, "ohne Prüfauftrag weckt niemand")
        self.ausloesen()
        geweckt = self.geweckt()
        self.assertEqual(set(geweckt), {PRUEFER})
        plan_hash, eingabe = self.eingabe()
        art, agent, gegenstand, auftrag, zustand = geweckt[PRUEFER]
        self.assertEqual((art, agent, gegenstand, zustand), (planpruefung.ART, PRUEFER, f"{self.p}:{PRUEFER}", f"{plan_hash}|{eingabe}"))
        for text in ("`planpruefung_lesen`", "`pruefung_abgeben`", plan_hash, self.p):
            self.assertIn(text, auftrag)
        self.lesen_alles()
        self.ok(self.abgeben())
        self.assertEqual(self.geweckt(), {}, "mit gültigem Bericht weckt der Auftrag nicht mehr")

    def test_s485_neuer_stand_weckt_neu(self):
        self.ein()
        self.ausloesen()
        vorher = self.geweckt()[PRUEFER][4]
        self.sql("UPDATE eintraege SET braucht = 'anders' WHERE id = ?", self.story)
        self.assertEqual(self.geweckt(), {}, "zum neuen Stand gibt es noch keinen Prüfauftrag")
        self.ausloesen()
        self.assertNotEqual(self.geweckt()[PRUEFER][4], vorher)

    def test_s485_der_takt_startet_ohne_weckregel_keinen_lauf(self):
        """Fehlt der Weck-Tabelle die Zeile für planpruefer_bericht, startet der Takt auch eingeschaltet keinen Lauf und nennt den Grund (fail-closed).
        Nachbesserung (Befund 1): Ausgeliefert hat die Tabelle die Zeile; dieser Test nimmt sie im Modell der Fixture heraus."""
        self.tabelle(lambda t: t.remove(next(z for z in t if z["id"] == planpruefung.ART)))
        self.ein()
        self.ausloesen()
        arbeit, aus = takt.faellige_arbeit()
        self.assertEqual([a for a in arbeit if a["art"] == planpruefung.ART], [])
        self.assertEqual({(u["gegenstand"], u["grund"]) for u in aus if u.get("regel") == planpruefung.ART},
                         {(f"{self.p}:{PRUEFER}", "weckregel_ohne_zeile")})


class S485BefundWeckweg(S485Test):
    """Nachbesserung, Befund 1: Der Weckweg hängt am Schalter des Gründers, nicht an einer Codeänderung. Die Weckregel planpruefer_bericht steht im Code
    (weckregeln.REGELN), in der Weck-Tabelle und in `platforms.arbeit`; ausgeliefert weckt sie trotzdem niemanden, weil `planpruefung.wecken` ohne Schalter
    leer ist."""

    def planpruefer_arbeit(self):
        arbeit, aus = takt.faellige_arbeit()
        return ([(a["art"], a["agent"], a["gegenstand"], a["lauf_art"]) for a in arbeit if a["art"] == planpruefung.ART],
                {(u["gegenstand"], u["grund"]) for u in aus if u.get("regel") == planpruefung.ART})

    def test_s485_befund_eingeschaltet_weckt_der_takt_den_planpruefer(self):
        self.ein()
        self.ausloesen()
        self.assertEqual(self.planpruefer_arbeit(), ([(planpruefung.ART, PRUEFER, f"{self.p}:{PRUEFER}", planpruefung.ART)], set()))
        m = kern.modell()
        modell, grund, _ = launcher._modell_waehlen(m["agents"][PRUEFER], None, m, planpruefung.ART)
        self.assertEqual(grund, "rolle", "der Launcher kennt die Art (kein art_unbekannt) und nimmt das Modell der Rolle")
        self.assertIn(modell, m["platforms"]["modelle_gepinnt"])

    def test_s485_befund_weckregel_in_code_und_tabelle(self):
        self.assertEqual(weckregeln.REGELN.get(planpruefung.ART), ("planpruefer",))
        m = kern.modell()
        self.assertEqual([(z["wer"], z["weckt"]) for z in m["platforms"]["wecken"] if z["id"] == planpruefung.ART], [("planpruefer", True)])
        self.assertEqual([z["regel"] for z in m["platforms"]["arbeit"] if z["id"] == planpruefung.ART], ["rolle"])
        self.assertIsNone(weckregeln.hindernis(m, planpruefung.ART))
        self.assertNotIn(planpruefung.ART, weckregeln.BREMSE_REGELN, "weckt an einer Planung, nicht an einer Story")

    def test_s485_befund_ausgeliefert_weckt_der_weckweg_niemanden(self):
        """aus bleibt aus: Mit der Zeile und ohne Schalter entsteht weder Arbeit noch ein Übersprung, auch mit Prüfauftrag."""
        self.assertIsNone(weckregeln.hindernis(kern.modell(), planpruefung.ART), "die Zeile ist da und weckt")
        self.ausloesen()
        self.assertEqual(self.planpruefer_arbeit(), ([], set()))
        self.ein()
        self.aus()
        self.assertEqual(self.planpruefer_arbeit(), ([], set()))

    def test_s485_befund_zeile_aus_haelt_den_weckweg_an(self):
        self.ein()
        self.ausloesen()
        self.tabelle(lambda t: next(z for z in t if z["id"] == planpruefung.ART).update(weckt=False))
        self.assertEqual(self.planpruefer_arbeit(), ([], {(f"{self.p}:{PRUEFER}", "weckregel_aus")}))
        self.tabelle(lambda t: next(z for z in t if z["id"] == planpruefung.ART).update(weckt=True, wer="t_po"))
        self.assertEqual(self.planpruefer_arbeit(), ([], {(f"{self.p}:{PRUEFER}", "weckregel_wer_unbekannt")}))


class S485BefundVerb(S485Test):
    """Nachbesserung, Befund 1: Der Schalter hängt an der Wirkung (`planpruefung.bericht_buchen`) für jeden Aufruf über MCP, nicht nur an der Aufrufstelle im
    Werkzeug `backlog.pruefung_abgeben`. Ein späteres zweites Werkzeug auf dem Verb `planpruefung.pruefung_abgeben` umgeht ihn nicht. Der reguläre Weg ohne
    MCP bleibt bei Schalter aus, wie er ist (sonst die Regression aus 4da9c83)."""

    def argumente(self):
        plan_hash, eingabe = self.eingabe()
        return {"planung_id": self.p, "eingabe_sha256": eingabe, "ergebnis": {"planung": self.p, "plan_hash": plan_hash, "urteil": "bestanden", "befunde": []}}

    def verb(self):
        with self.als(PRUEFER):
            return planpruefung.pruefung_abgeben(**self.argumente())

    def zweites_werkzeug(self):
        """Ein künftiges Werkzeug, das nur das öffentliche Verb aufruft (etwa aus S-522), echt über `mcp_stdio` bedient."""
        import mcp_stdio
        from hilfe import aufruf_anmelden

        def planpruefung_bericht_probe(planung_id: str, eingabe_sha256: str, ergebnis: dict):
            antwort = planpruefung.pruefung_abgeben(planung_id, eingabe_sha256, ergebnis)
            if antwort["status"] == "REFUSED":
                raise kern.Verweigert(antwort["grund"])
            return antwort["daten"]

        werkzeug = kern.werkzeug("Probe: ein zweites Werkzeug auf dem Verb pruefung_abgeben")(planpruefung_bericht_probe)
        name = werkzeug.werkzeug["name"]
        argumente = self.argumente()
        with self.als(PRUEFER), self.im_lauf():
            anfrage = {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                       "params": {"name": name, "arguments": argumente, "_meta": aufruf_anmelden("backlog", name)}}
            antwort = mcp_stdio.verarbeiten("backlog", {name: werkzeug}, anfrage)
        return antwort["result"]["content"][0]["text"]

    def test_s485_befund_zweites_werkzeug_auf_dem_verb_verweigert_bei_schalter_aus(self):
        text = self.zweites_werkzeug()
        self.assertTrue(text.startswith(f"REFUSED {planpruefung.WERKZEUG_AUS}"), text)
        self.assertEqual((self.berichte(), self.an()), (0, False))
        self.assertEqual([e for e in self.kette() if e["art"] == "planung.pruefung" and e["ergebnis"] != "REFUSED"], [])

    def test_s485_befund_zweites_werkzeug_bucht_erst_bei_schalter_an(self):
        self.ein()
        text = self.zweites_werkzeug()
        self.assertTrue(text.startswith("REFUSED seiten_ungelesen"), text)  # S-1673: auch das zweite Werkzeug braucht das Lesen
        self.lesen_alles()
        text = self.zweites_werkzeug()
        self.assertTrue(text.startswith("DECIDED"), text)
        self.assertEqual(self.berichte(), 1)
        self.assertEqual(self.letzter("planung.pruefung")["daten"]["wer"], PRUEFER)

    def test_s485_befund_verb_im_mcp_prozess_verweigert_bei_schalter_aus(self):
        """Der Prozess des MCP-Servers (`server.main`: `kern.einstieg("mcp")`), auch ohne `tools/call`: aus bleibt aus, vor jeder anderen Prüfung."""
        def im_server(aufruf):
            def lauf():
                kern.einstieg("mcp", "backlog")
                self.assertTrue(kern.im_mcp_aufruf())
                return aufruf()
            return contextvars.copy_context().run(lauf)

        self.nein(im_server(self.verb), planpruefung.WERKZEUG_AUS)
        with self.als(PRUEFER):
            self.nein(im_server(lambda: planpruefung.pruefung_abgeben("PL-999", "a" * 64, {})), planpruefung.WERKZEUG_AUS)
        self.assertEqual(self.berichte(), 0)
        self.ein()
        self.lesen_alles()

        def verb_im_lauf():
            with self.im_lauf():
                return self.verb()
        self.assertEqual(self.ok(im_server(verb_im_lauf))["urteil"], "bestanden")
        self.assertEqual(self.berichte(), 1)

    def test_s485_befund_regulaerer_weg_bleibt_bei_schalter_aus(self):
        """Negativtest (Auftraggeber): Der reguläre Weg des Planprüfers ohne MCP liefert bei Schalter aus weiter DECIDED."""
        self.assertFalse(kern.im_mcp_aufruf())
        self.assertFalse(self.an())
        antwort = self.verb()
        self.assertEqual(antwort["status"], "DECIDED", antwort)
        self.assertEqual((antwort["daten"]["urteil"], self.berichte(), self.an()), ("bestanden", 1, False))
        self.assertEqual(self.letzter("planung.pruefung")["daten"]["wer"], PRUEFER)


if __name__ == "__main__":
    unittest.main()
