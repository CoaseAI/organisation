"""S-564 (G-52, Z-40 k1), Rechte-Teil (Entscheidung des Gründers 03.12.: jetzt bauen, ausgeschaltet): Werkzeuge für Rollenbeitrag und Impuls von P2, das
Wecken der Beitragenden und ihre Schalter (`p2_werkzeuge`). Ausgeliefert ist nichts davon erreichbar; die Positivtests schalten nur in der Fixture ein: den
Schalter über den Weg des Gründers im eigenen Terminal, die Zeile der Positivliste über einen Ersatz von `profile.werkzeug_positivliste`."""
import importlib
import inspect
import json
import os
import sqlite3
from pathlib import Path
from unittest import mock

import contextvars

from test_c_k1_p2 import P2Test, befehl
from test_handlung_weg import architekt

import backlog
import bus
import dauerauftrag
import handlung_weg
import kern
import p2
import p2_runden
import p2_werkzeuge
import planung
import profile
import server
import takt
import vollmacht
import weckregeln

NAMEN = ("p2_beitrag_abgeben", "p2_impuls_geben")


class S564Test(P2Test):
    """P2 ist an (Fixture von P2Test); die Schalter der Werkzeuge setzt hier nur die Fixture, über den Weg des Gründers."""

    def ein(self, *arten):
        with self.als(None):
            for art in arten:
                self.ok(p2_werkzeuge.schalten_mensch("gruender", art, "einschalten", "Fixture"))

    def an(self, art):
        with kern.lesen() as db:
            return p2_werkzeuge.schalter_an(db, art)

    def alle_an(self):
        return [a for a in p2_werkzeuge.ARTEN if self.an(a)]

    def zeile_schalter(self, art, stand):
        with kern.transaktion() as db:
            db.execute("INSERT INTO p2_werkzeug_schalter (id, art, stand, grund, mensch, ts) VALUES (?, ?, ?, 'g', 'gruender', ?)",
                       (kern.neue_id(db, "P2W"), art, stand, kern.jetzt_iso()))

    def liste(self):
        """Die Zeile, die der Gründer beim Erteilen in die Positivliste unter backlog setzt, nur für die Dauer des Blocks."""
        echt = profile.werkzeug_positivliste()
        return mock.patch.object(profile, "werkzeug_positivliste", return_value={**echt, "backlog": [*echt["backlog"], *NAMEN]})

    def beitrag(self, agent, planung_id, eintrag, text="Beitrag"):
        with self.als(agent):
            return p2_werkzeuge.p2_beitrag_abgeben(planung_id, eintrag, text)

    def impuls(self, agent, planung_id, ebene, bezug, text="Impuls von außen"):
        with self.als(agent):
            return p2_werkzeuge.p2_impuls_geben(planung_id, ebene, bezug, text)

    def angeboten(self):
        """Die Werkzeuge aus GESCHALTET, die der Server der Plattform backlog jetzt anbietet."""
        with mock.patch("mcp_stdio.bedienen") as bedienen, mock.patch("sys.stderr"):
            code = contextvars.copy_context().run(server.main, ["backlog"])
        self.assertEqual(code, 0)
        return {w.werkzeug["name"] for w in bedienen.call_args.args[1]} & set(NAMEN)

    def planung_mit_feature(self):
        feature = self.feature_bereit()
        return feature, self.planung_von(feature)["id"]

    def geweckt(self):
        with self.liste(), kern.lesen() as db:  # BF-471: Der Takt weckt nur, wenn die Zeile auf der Positivliste steht
            return {a[1]: a for a in planung.faellige_arbeit(db, kern.modell()) if a[0] == p2_werkzeuge.ART}


class S564Schalter(S564Test):
    def test_s564_ausgeliefert_ist_jeder_schalter_aus(self):
        self.assertEqual(p2_werkzeuge.ARTEN, ("beitraege", "impuls"))
        self.assertIn("142_stufenplanung_schalter", [name for name, _ in kern.MIGRATIONEN])
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM p2_werkzeug_schalter").fetchone()[0], 0)
        self.assertEqual(self.alle_an(), [])

    def test_s564_unlesbarer_oder_fremder_wert_ist_aus_und_die_letzte_zeile_gilt(self):
        for stand in ("AN", "ja", "", "true", " an", "an "):
            self.zeile_schalter("beitraege", stand)
            self.assertFalse(self.an("beitraege"), repr(stand))
        self.zeile_schalter("beitraege", "an")
        self.assertTrue(self.an("beitraege"))
        self.zeile_schalter("beitraege", "kaputt")
        self.assertFalse(self.an("beitraege"), "die letzte Zeile gilt, unlesbar ist aus")
        self.zeile_schalter("impuls", "an")
        self.assertEqual(self.alle_an(), ["impuls"], "je Art ein eigener Schalter")
        for art in ("gibt_es_nicht", "", "p2"):
            self.zeile_schalter(art, "an")
            self.assertFalse(self.an(art), art)
        leer = sqlite3.connect(":memory:")
        self.addCleanup(leer.close)
        leer.row_factory = sqlite3.Row
        self.assertFalse(p2_werkzeuge.schalter_an(leer, "beitraege"), "ohne Tabelle aus")

    def test_s564_einschalten_nur_mit_bekannter_art_richtung_und_grund(self):
        with self.als(None):
            for art in ("", "gibt_es_nicht", None, "einschalten"):
                self.nein(p2_werkzeuge.schalten_mensch("gruender", art, "einschalten", "g"), "art_unbekannt")
            for richtung in ("", "an", None, "EINSCHALTEN"):
                self.nein(p2_werkzeuge.schalten_mensch("gruender", "beitraege", richtung, "g"), "richtung_unbekannt")
            for grund in ("", "  ", None):
                self.nein(p2_werkzeuge.schalten_mensch("gruender", "beitraege", "einschalten", grund), "pflichtfeld_leer:grund")
            self.nein(p2_werkzeuge.schalten_mensch("gruender", "beitraege", "einschalten", "x" * (planung.GO_TEXT_MAX + 1)), "text_zu_lang:grund")
        self.assertEqual(self.alle_an(), [])

    def test_s564_ausschalten_nimmt_den_schalter_zurueck(self):
        feature, p = self.planung_mit_feature()
        self.ein("beitraege")
        self.assertEqual(self.alle_an(), ["beitraege"])
        with self.als(None):
            self.ok(p2_werkzeuge.schalten_mensch("gruender", "beitraege", "ausschalten", "Befund im Betrieb"))
        self.assertEqual(self.alle_an(), [])
        with self.liste():
            self.nein(self.beitrag("einheit-a-teamcoach", p, feature), "p2_beitrag_aus")
        ein, aus = self.letzter("p2.beitraege_einschalten"), self.letzter("p2.beitraege_ausschalten")
        self.assertEqual((ein["agent"], aus["agent"], ein["daten"]["art"], aus["daten"]["stand"]), ("mensch:gruender", "mensch:gruender", "beitraege", "aus"))
        self.assertNotIn("Befund im Betrieb", json.dumps(aus["daten"], ensure_ascii=False), "der Grund steht nur in der Tabelle")
        self.ein("impuls")
        with self.als(None):
            self.ok(p2_werkzeuge.schalten_mensch("gruender", "impuls", "ausschalten", "Befund"))
        self.assertEqual((self.alle_an(), self.letzter("p2.impuls_ausschalten")["daten"]["stand"]), ([], "aus"))

    def test_s564_kein_agentenweg_setzt_einen_schalter(self):
        """Je Art und je Richtung: Agent, Architektenweg (Chat, Dauerauftrag, Vollmacht), Stab-Sitzung, fehlendes Terminal und das Sparring verweigert
        `nur_gruender_terminal`, vor jeder anderen Prüfung."""
        wege = set()
        for art in p2_werkzeuge.ARTEN:
            for richtung in p2_werkzeuge.RICHTUNGEN:
                aufruf = lambda mensch: p2_werkzeuge.schalten_mensch(mensch, art, richtung, "g")  # noqa: E731
                for agent in (kern.STAB_AGENT, "unternehmensarchitekt", "einheit-a-teamcoach"):
                    with self.subTest(art=art, richtung=richtung, agent=agent), self.als(agent):
                        wege.add(self.nein(aufruf("gruender"), "nur_gruender_terminal")["daten"]["weg"])
                for weg in ("chat", "dauerauftrag", "vollmacht"):
                    with self.subTest(art=art, richtung=richtung, weg=weg), kern.im_kontext(architekt(weg)):
                        wege.add(self.nein(aufruf("gruender"), "nur_gruender_terminal")["daten"]["weg"])
                with self.als(None), mock.patch.dict(os.environ, {"COASE_SITZUNG": "S-1"}):
                    wege.add(self.nein(aufruf("gruender"), "nur_gruender_terminal")["daten"]["weg"])
                with self.als(None), mock.patch.object(kern, "terminal_fehlt", lambda *a, **k: "stdin"):
                    wege.add(self.nein(aufruf("gruender"), "nur_gruender_terminal")["daten"]["weg"])
                with self.als(None):
                    wege.add(self.nein(aufruf("sparring"), "nur_gruender_terminal")["daten"]["weg"])
        self.assertEqual(wege, {"agent", "architektenweg", "sitzung", "kein_terminal", "nur_gruender"})
        self.assertEqual(self.alle_an(), [])
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM p2_werkzeug_schalter").fetchone()[0], 0)

    def test_s564_kein_agent_schaltet_ueber_den_befehl(self):
        for agent in (kern.STAB_AGENT, "unternehmensarchitekt"):
            with self.als(agent):
                for art in p2_werkzeuge.ARTEN:
                    for richtung in p2_werkzeuge.RICHTUNGEN:
                        text = befehl("p2", art, richtung, "--grund", "g")
                        self.assertTrue(text.startswith("REFUSED nur_gruender_terminal"), text)
        self.assertEqual(self.alle_an(), [])

    def test_s564_schalter_ist_weder_werkzeug_noch_konfiguration_noch_vollmacht(self):
        namen = {f.werkzeug["name"] for p in profile.PLATTFORMEN for f in importlib.import_module(p).WERKZEUGE}
        namen |= {f.werkzeug["name"] for f in p2_werkzeuge.GESCHALTET}
        self.assertEqual({n for n in namen if "schalten" in n}, set())
        self.assertFalse([n for liste in profile.werkzeug_positivliste().values() for n in liste if "schalten" in n])
        for handlung in ("p2.beitraege", "p2.impuls"):
            self.assertNotIn(handlung, dauerauftrag.HANDLUNGEN, "kein Dauerauftrag trägt es")
            self.assertIsNone(handlung_weg.zeile_fuer(handlung), "keine Zeile von E-16, also keine der Vollmacht")
            self.assertNotIn(handlung, vollmacht.WIRKSAM)
            self.assertIn(handlung, handlung_weg.CLI_NUR_GRUENDER)
        self.assertIsNone(handlung_weg.AUFRUFSTELLEN["p2_werkzeuge:_schalten"], "nie in der Stab-Sitzung")
        kern.konfiguration_setzen(p2_werkzeug_schalter={a: "an" for a in p2_werkzeuge.ARTEN}, beitraege="an", impuls="an")
        self.assertEqual(self.alle_an(), [], "die Konfiguration schaltet nichts")
        ordner = Path(p2_werkzeuge.__file__).resolve().parent
        stellen = [d.name for d in sorted(ordner.glob("*.py")) for _ in range(d.read_text(encoding="utf-8").count("INTO p2_werkzeug_schalter"))]
        self.assertEqual(stellen, ["p2_werkzeuge.py"])
        rumpf = inspect.getsource(p2_werkzeuge._schalten)
        self.assertLess(rumpf.index("nur_gruender_terminal"), rumpf.index("INTO p2_werkzeug_schalter"))

    def test_s564_befehl_des_gruenders_schaltet_ein_und_aus(self):
        with self.als(None):
            text = befehl("p2", "beitraege", "einschalten", "--grund", "Gründer", "--mensch", "gruender")
        self.assertTrue(text.startswith("DECIDED"), text)
        self.assertEqual(self.alle_an(), ["beitraege"])
        with self.als(None):
            self.assertTrue(befehl("p2", "impuls", "einschalten", "--grund", "g").startswith("DECIDED"))
            self.assertTrue(befehl("p2", "impuls", "umschalten", "--grund", "g").startswith("REFUSED richtung_unbekannt"))
            self.assertTrue(befehl("p2", "beitraege", "ausschalten", "--grund", "").startswith("REFUSED pflichtfeld_leer:grund"))
            self.assertTrue(befehl("p2", "beitraege", "ausschalten", "--grund", "Befund").startswith("DECIDED"))
        self.assertEqual(self.alle_an(), ["impuls"])
        with kern.lesen() as db:
            self.assertTrue(p2.eingeschaltet(db), "der Schalter von P2 selbst bleibt, wie er ist")


class S564Werkzeuge(S564Test):
    def test_s564_eigene_liste_kein_werkzeug_einer_plattform(self):
        namen = [f.werkzeug["name"] for f in p2_werkzeuge.GESCHALTET]
        self.assertEqual(namen, list(NAMEN))
        self.assertFalse(set(namen) & {f.werkzeug["name"] for f in backlog.WERKZEUGE})
        self.assertFalse(set(namen) & {f.werkzeug["name"] for f in planung.WERKZEUGE})
        self.assertFalse(hasattr(p2, "WERKZEUGE") or hasattr(p2_runden, "WERKZEUGE"))
        alle = {f.werkzeug["name"] for p in profile.PLATTFORMEN for f in importlib.import_module(p).WERKZEUGE}
        self.assertFalse(set(namen) & alle)
        self.assertFalse(set(namen) & {n for liste in profile.werkzeug_positivliste().values() for n in liste}, "die Zeile setzt der Gründer beim Erteilen")
        self.assertNotIn("impulse.apply.direct", namen)
        self.assertFalse([f for f in p2_werkzeuge.GESCHALTET if f.werkzeug["liest"]])
        self.assertEqual([f.werkzeug["inputSchema"]["required"] for f in p2_werkzeuge.GESCHALTET],
                         [["planung_id", "eintrag_id", "text"], ["planung_id", "ebene", "bezug", "text"]])

    def test_s564_ausgeliefert_ist_kein_werkzeug_erreichbar(self):
        feature, p = self.planung_mit_feature()
        with self.als("fremd"):
            self.nein(p2_werkzeuge.p2_beitrag_abgeben(p, feature, "Beitrag"), "unbekannte_identitaet")
        with self.liste():
            self.nein(self.beitrag("einheit-a-teamcoach", p, feature), "p2_beitrag_aus")
            self.nein(self.beitrag("einheit-a-teamcoach", "PL-999", "F-999"), "p2_beitrag_aus")  # vor jeder Prüfung des Verbs
            self.nein(self.impuls(kern.STAB_AGENT, p, "einheit", "A"), "p2_impuls_aus")
            self.nein(self.impuls(kern.STAB_AGENT, "PL-999", "einheit", "X"), "p2_impuls_aus")
            self.assertEqual(self.angeboten(), set())
        self.assertEqual(self.angeboten(), set())
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM planung_beitraege").fetchone()[0], 0)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM p2_runden_impulse").fetchone()[0], 0)
        self.assertEqual([e for e in self.kette() if e["art"] in ("planung.beitrag", "planung.p2_impuls")], [])

    def test_s564_server_bietet_nur_mit_allen_drei_bedingungen_an(self):
        self.assertEqual(self.angeboten(), set(), "ausgeliefert")
        self.ein(*p2_werkzeuge.ARTEN)
        self.assertEqual(self.angeboten(), set(), "ohne die Zeile der Positivliste")
        with self.liste():
            self.assertEqual(self.angeboten(), set(NAMEN))
            self.schalten("aus")
            self.assertEqual(self.angeboten(), set(), "P2 aus")
            self.schalten("an")
            with self.als(None):
                self.ok(p2_werkzeuge.schalten_mensch("gruender", "impuls", "ausschalten", "g"))
            self.assertEqual(self.angeboten(), {"p2_beitrag_abgeben"}, "je Schalter sein Werkzeug")
            with mock.patch.object(profile, "werkzeuge_zugelassen", side_effect=kern.Verweigert("werkzeug_positivliste_ungueltig")):
                self.assertEqual(p2_werkzeuge.angebot(), [], "eine ungültige Positivliste heißt kein Angebot")
            with mock.patch.object(p2_werkzeuge, "schalter_an", side_effect=sqlite3.OperationalError("kaputt")):
                self.assertEqual(p2_werkzeuge.angebot(), [], "ein Fehler beim Lesen heißt kein Angebot")

    def test_s564_nach_ausschalten_verweigern_die_werkzeuge_sofort(self):
        feature, p = self.planung_mit_feature()
        self.ein(*p2_werkzeuge.ARTEN)
        with self.liste():
            self.assertEqual(self.ok(self.beitrag("einheit-a-teamcoach", p, feature))["rolle"], "E-AM", "Gegenprobe: eingeschaltet geht der Aufruf")
            with self.als(None):
                self.ok(p2_werkzeuge.schalten_mensch("gruender", "beitraege", "ausschalten", "Befund"))
                self.ok(p2_werkzeuge.schalten_mensch("gruender", "impuls", "ausschalten", "Befund"))
            self.nein(self.beitrag("a1-po", p, feature), "p2_beitrag_aus")
            self.nein(self.impuls(kern.STAB_AGENT, p, "einheit", "A"), "p2_impuls_aus")
            self.assertEqual(self.angeboten(), set())
        with kern.lesen() as db:
            self.assertTrue(p2.gilt(db, p), "die Planung läuft weiter mehrstufig")
            self.assertEqual([tuple(z) for z in db.execute("SELECT rolle, agent FROM planung_beitraege")], [("E-AM", "einheit-a-teamcoach")])

    def test_s564_ohne_p2_oder_positivliste_verweigert(self):
        feature, p = self.planung_mit_feature()
        self.ein(*p2_werkzeuge.ARTEN)
        self.nein(self.beitrag("einheit-a-teamcoach", p, feature), "werkzeug_nicht_auf_positivliste")
        self.nein(self.impuls(kern.STAB_AGENT, p, "einheit", "A"), "werkzeug_nicht_auf_positivliste")
        with mock.patch.object(profile, "POSITIVLISTE_DATEI", Path(os.devnull)):
            self.nein(self.beitrag("einheit-a-teamcoach", p, feature), "werkzeug_nicht_auf_positivliste")
        with self.liste():
            self.schalten("aus")
            self.nein(self.beitrag("einheit-a-teamcoach", p, feature), "p2_ausgeschaltet")
            self.nein(self.impuls(kern.STAB_AGENT, p, "einheit", "A"), "p2_ausgeschaltet")
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM planung_beitraege").fetchone()[0], 0)

    def test_s564_beitrag_ueber_das_werkzeug_rolle_aus_dem_modell(self):
        feature, p = self.planung_mit_feature()
        self.ein("beitraege")
        with self.liste():
            for agent in ("einheit-a-po", "a1-autor-1", kern.STAB_AGENT, "qs-pruefer-1"):
                with self.subTest(agent=agent):
                    self.nein(self.beitrag(agent, p, feature), "kein_beitragender")
            self.nein(self.beitrag("einheit-a-teamcoach", p, feature, " "), "pflichtfeld_leer:text")
            self.nein(self.beitrag("einheit-a-teamcoach", p, feature, "x" * (p2.TEXT_MAX + 1)), "text_zu_lang")
            self.nein(self.beitrag("einheit-a-teamcoach", p, "F-999"), "eintrag_nicht_in_planung")
            for rolle, agent in self.pflicht(feature):
                with self.subTest(rolle=rolle, agent=agent):
                    self.assertEqual(self.ok(self.beitrag(agent, p, feature))["rolle"], rolle)
        with kern.lesen() as db:
            self.assertEqual(sorted(tuple(z) for z in db.execute("SELECT rolle, agent FROM planung_beitraege WHERE eintrag = ?", (feature,))),
                             sorted(self.pflicht(feature)))
        self.assertEqual(self.letzter("planung.beitrag")["daten"]["eintrag"], feature)

    def test_s564_null_freigaben_ohne_alle_beitraege_auch_ueber_das_werkzeug(self):
        feature, p = self.planung_mit_feature()
        self.ein("beitraege")
        self.q_ohne_beitrag(p)
        self.geprueft(p, "einheit", "A")
        alle = self.pflicht(feature)
        with self.liste():
            for rolle, agent in alle:
                if rolle != "E-AM":
                    self.ok(self.beitrag(agent, p, feature))
        with self.als("einheit-a-po"):
            antwort = self.nein(planung.einheit_fertig(p), "einheit_nicht_fertig")
        self.assertEqual(antwort["daten"]["luecken"], [f"rollenbeitrag_fehlt:{feature}:E-AM"])
        self.nein(self.beantragen(p))
        self.assertEqual(self.freigaben(p), 0)
        with kern.transaktion() as db:
            db.execute("UPDATE planungen SET status = 'vorlage' WHERE id = ?", (p,))
            with self.assertRaises(kern.Verweigert) as fehler:
                p2.freigabe_pruefen(db, p)
            db.execute("UPDATE planungen SET status = 'einheiten' WHERE id = ?", (p,))
        self.assertEqual(fehler.exception.grund, "rollenbeitrag_fehlt")
        with self.liste():
            self.ok(self.beitrag(next(agent for rolle, agent in alle if rolle == "E-AM"), p, feature))
        with kern.lesen() as db:
            self.assertEqual(p2.luecken(db, p, "einheit", "A"), [], "mit allen Beiträgen keine Lücke mehr")
        self.assertEqual(self.freigaben(p), 0)

    def test_s564_impuls_ueber_das_werkzeug(self):
        feature, p = self.planung_mit_feature()
        self.ein("impuls")
        m = kern.modell()
        with kern.transaktion() as db:
            plan = planung._planung(db, p)
            for anlass in ("x", "y"):
                p2_runden.scheitert(db, plan, "einheit", "A", anlass, m)
            self.assertEqual(p2_runden.sperre(db, p, "einheit", "A"), "runde_ohne_impuls")
        with self.liste():
            self.nein(self.impuls("einheit-a-po", p, "einheit", "A"), "nur_eskalationsstelle")
            self.nein(self.impuls(kern.STAB_AGENT, p, "team", "A1"), "bezug_unbekannt")
            self.nein(self.impuls(kern.STAB_AGENT, p, "einheit", "A", " "), "pflichtfeld_leer:text")
            self.assertEqual(self.ok(self.impuls(kern.STAB_AGENT, p, "einheit", "A"))["runde"], 3)
            self.nein(self.impuls(kern.STAB_AGENT, p, "einheit", "A"), "impuls_nicht_faellig")
        with kern.lesen() as db:
            self.assertEqual(p2_runden.sperre(db, p, "einheit", "A"), "")
        self.assertEqual(self.letzter("planung.p2_impuls")["daten"]["runde"], 3)


class S564Wecken(S564Test):
    def test_s564_ohne_schalter_weckt_faellige_arbeit_niemanden(self):
        feature, p = self.planung_mit_feature()
        self.ein("impuls")  # nur der Schalter beitraege weckt
        m = kern.modell()
        with kern.lesen() as db:
            arbeit = planung.faellige_arbeit(db, m)
            self.assertEqual(p2_werkzeuge.wecken(db, m), [])
            with mock.patch.object(p2_werkzeuge, "wecken", lambda *a, **k: []):
                self.assertEqual(planung.faellige_arbeit(db, m), arbeit, "dieselbe Ausgabe wie ohne das Wecken")
        self.assertEqual([a for a in arbeit if a[0] == p2_werkzeuge.ART], [])
        self.assertEqual([u for u in takt.faellige_arbeit()[1] if u.get("regel") == p2_werkzeuge.ART], [])
        self.assertEqual(self.geweckt(), {})

    def test_s564_mit_schalter_weckt_die_beitragenden(self):
        feature, p = self.planung_mit_feature()
        self.ein("beitraege")
        soll = {agent for _, agent in self.pflicht(feature)}
        self.assertEqual(set(self.geweckt()), soll)
        eintrag = self.geweckt()["einheit-a-teamcoach"]
        self.assertEqual(eintrag[2], f"{p}:einheit-a-teamcoach")
        self.assertIn(feature, eintrag[3])
        self.assertIn("p2_beitrag_abgeben", eintrag[3])
        with self.liste():
            self.ok(self.beitrag("einheit-a-teamcoach", p, feature))
        self.assertEqual(set(self.geweckt()), soll - {"einheit-a-teamcoach"}, "wer beigetragen hat, wird nicht mehr geweckt")
        vorher = self.geweckt()["a1-po"][4]
        with self.als("einheit-a-po"):
            self.ok(backlog.kriterium_setzen(feature, "f1", "Test grün, neue Fassung", "urteil"))
        self.assertIn("einheit-a-teamcoach", self.geweckt(), "ein geänderter Eintrag braucht den Beitrag neu")
        self.assertNotEqual(self.geweckt()["a1-po"][4], vorher)
        with self.als(None):
            self.ok(p2_werkzeuge.schalten_mensch("gruender", "beitraege", "ausschalten", "g"))
        self.assertEqual(self.geweckt(), {}, "aus wirkt sofort")

    def test_s564_der_takt_weckt_mit_weckregel_die_beitragenden(self):
        """S-864: Die Weck-Tabelle hat für p2_beitrag eine Zeile: Eingeschaltet weckt der Takt genau die Beitragenden, nichts steht unter uebersprungen."""
        feature, p = self.planung_mit_feature()
        self.ein("beitraege")
        with self.liste():
            arbeit, aus = takt.faellige_arbeit()
        self.assertEqual({a["gegenstand"] for a in arbeit if a["art"] == p2_werkzeuge.ART}, {f"{p}:{agent}" for _, agent in self.pflicht(feature)})
        self.assertEqual([u for u in aus if u.get("regel") == p2_werkzeuge.ART], [])


class S564Befunde(S564Test):
    """Sammelnachbesserung zu S-564: Befunde 1 bis 3 der blinden Prüfung."""

    def test_s564_befund_1_einschalten_nennt_die_fehlende_weckregel(self):
        """Der Schalter verspricht nicht mehr, als er bewirkt: Startet der Takt für p2_beitrag keinen Lauf, sagt das Einschalten es mit dem Grund des Takts."""
        feature, p = self.planung_mit_feature()
        with self.als(None):
            antwort = self.ok(p2_werkzeuge.schalten_mensch("gruender", "beitraege", "einschalten", "Fixture"))
        self.assertIsNone(weckregeln.hindernis(kern.modell(), p2_werkzeuge.ART), "S-864: Stand der Auslieferung, die Zeile steht")
        self.assertEqual((antwort.get("weckregel"), "hinweis" in antwort), ("", False), "mit gültiger Weckregel kein Hinweis")
        grund = "weckregel_ohne_zeile"
        with self.als(None), mock.patch.object(weckregeln, "hindernis", return_value=grund):
            antwort = self.ok(p2_werkzeuge.schalten_mensch("gruender", "beitraege", "einschalten", "Fixture"))
        self.assertEqual(antwort.get("weckregel"), grund)
        self.assertIn(p2_werkzeuge.ART, antwort.get("hinweis", ""))
        self.assertIn(grund, antwort["hinweis"])
        with self.als(None):
            for art, richtung in (("beitraege", "ausschalten"), ("impuls", "einschalten")):
                self.assertNotIn("weckregel", self.ok(p2_werkzeuge.schalten_mensch("gruender", art, richtung, "g")), (art, richtung))

    def test_s564_befund_2_nach_p2_ausschalten_weckt_niemanden(self):
        """Wecken und Werkzeug prüfen dieselbe Bedingung: Ist P2 aus, verweigert das Werkzeug p2_ausgeschaltet, also weckt der Takt auch niemanden dafür."""
        feature, p = self.planung_mit_feature()
        self.ein("beitraege")
        soll = {agent for _, agent in self.pflicht(feature)}
        self.assertEqual(set(self.geweckt()), soll, "Gegenprobe: P2 an")
        self.schalten("aus")
        with kern.lesen() as db:
            self.assertTrue(p2.gilt(db, p), "die Planung läuft weiter mehrstufig")
            self.assertFalse(p2.eingeschaltet(db))
            self.assertEqual(p2_werkzeuge.wecken(db, kern.modell()), [])
        self.assertEqual(self.geweckt(), {})
        self.assertEqual([u for u in takt.faellige_arbeit()[1] if u.get("regel") == p2_werkzeuge.ART], [])
        with self.liste():
            self.nein(self.beitrag("einheit-a-teamcoach", p, feature), "p2_ausgeschaltet")
        self.schalten("an")
        self.assertEqual(set(self.geweckt()), soll, "wieder an, wieder geweckt")

    def test_s564_befund_3_wecken_folgt_der_zahl_der_status(self):
        """Die Abfrage hat so viele Platzhalter wie planung.OFFEN und EINGEFROREN Werte; ein Status mehr oder weniger bricht die Arbeitsliste nicht."""
        feature, p = self.planung_mit_feature()
        self.ein("beitraege")
        m = kern.modell()
        with self.liste(), kern.lesen() as db:
            status = db.execute("SELECT status FROM planungen WHERE id = ?", (p,)).fetchone()["status"]
            soll = p2_werkzeuge.wecken(db, m)
            self.assertTrue(soll)
            for offen, eingefroren in (((*planung.OFFEN, "neu"), planung.EINGEFROREN), (planung.OFFEN, (*planung.EINGEFROREN, "neu", "noch_einer")),
                                       ((status,), planung.EINGEFROREN)):
                with self.subTest(offen=offen, eingefroren=eingefroren), mock.patch.object(planung, "OFFEN", offen), \
                        mock.patch.object(planung, "EINGEFROREN", eingefroren):
                    self.assertEqual(p2_werkzeuge.wecken(db, m), soll)
            with mock.patch.object(planung, "OFFEN", tuple(s for s in planung.OFFEN if s != status)):
                self.assertEqual(p2_werkzeuge.wecken(db, m), [], "ein Status außerhalb der Liste weckt niemanden")


class S564BefundE2(S564Test):
    """Befund 1 der Nachbesserung (Entscheidung E2 des Gründers 03.12.): Der Impuls des E-PO an ein Team gilt erst, wenn der E-AM ihn zum selben Text
    bestätigt, und die Bestätigung liegt hinter dem Schalter `p2 impuls`."""

    E_PO, E_AM = "einheit-a-po", "einheit-a-teamcoach"

    def team_wartet(self):
        """Team A1 ist in der ersten Fassung zweimal gescheitert: Runde 3 beginnt erst mit einem Impuls."""
        p, _ = self.in_teams()
        m = kern.modell()
        with kern.transaktion() as db:
            plan = planung._planung(db, p)
            for anlass in ("x", "y"):
                p2_runden.scheitert(db, plan, "team", "A1", anlass, m)
        self.assertEqual(self.sperre(p), "runde_ohne_impuls")
        return p

    def sperre(self, p):
        with kern.lesen() as db:
            return p2_runden.sperre(db, p, "team", "A1")

    def impulse(self, p):
        with kern.lesen() as db:
            return [tuple(z) for z in db.execute("SELECT von, text, runde FROM p2_runden_impulse WHERE planung = ? AND bezug = 'A1'", (p,))]

    def test_s564_befund_e2_impuls_des_e_po_gilt_erst_mit_bestaetigung_des_e_am(self):
        p = self.team_wartet()
        self.ein("impuls")
        with kern.lesen() as db:
            self.assertEqual(p2_werkzeuge._e_am("A1", kern.modell()), self.E_AM)
        with self.liste():
            self.nein(self.impuls(self.E_AM, p, "team", "A1", "Impuls"), "impuls_ohne_vorschlag")
            vorschlag = self.ok(self.impuls(self.E_PO, p, "team", "A1", "Impuls"))
            self.assertEqual((vorschlag.get("gilt"), vorschlag.get("wartet_auf"), vorschlag.get("runde")), (False, self.E_AM, 3))
            self.assertEqual((self.sperre(p), self.impulse(p)), ("runde_ohne_impuls", []), "ohne Bestätigung des E-AM beginnt Runde 3 nicht")
            with kern.lesen() as db:
                auftrag = db.execute("SELECT code, inhalt FROM nachrichten WHERE an = ? AND vorgang = ? AND von = 'planung' ORDER BY rowid DESC LIMIT 1",
                                     (self.E_AM, p)).fetchone()
            self.assertEqual(auftrag["code"], bus.AUFTRAG)
            self.assertIn(vorschlag["id"], auftrag["inhalt"])
            for agent in (kern.STAB_AGENT, "a1-po", "a1-teamcoach", "a1-autor-1"):
                with self.subTest(agent=agent):
                    self.nein(self.impuls(agent, p, "team", "A1", "Impuls"), "nur_eskalationsstelle")
            self.nein(self.impuls(self.E_AM, p, "team", "A1", "Impuls, anders"), "impuls_text_abweichend")
            self.assertEqual((self.sperre(p), self.impulse(p)), ("runde_ohne_impuls", []))
            self.ok(self.impuls(self.E_PO, p, "team", "A1", "Neuer Impuls"))
            self.nein(self.impuls(self.E_AM, p, "team", "A1", "Impuls"), "impuls_text_abweichend")  # es gilt der jüngste Vorschlag
            bestaetigt = self.ok(self.impuls(self.E_AM, p, "team", "A1", "Neuer Impuls"))
            self.assertEqual((bestaetigt["gilt"], bestaetigt["runde"]), (True, 3))
            self.assertEqual((self.sperre(p), self.impulse(p)), ("", [(self.E_PO, "Neuer Impuls", 3)]), "der Impuls ist der des E-PO")
            self.nein(self.impuls(self.E_AM, p, "team", "A1", "Neuer Impuls"), "impuls_nicht_faellig")
        eintrag = self.letzter("planung.p2_impuls")
        self.assertEqual((eintrag["agent"], eintrag["daten"]["bestaetigt"], eintrag["daten"]["runde"]), (self.E_AM, self.E_AM, 3))
        self.assertNotIn("Neuer Impuls", json.dumps(self.letzter("planung.p2_impuls_vorschlag")["daten"], ensure_ascii=False), "die Kette trägt sha256")
        with kern.lesen() as db:
            zeilen = [tuple(z) for z in db.execute("SELECT von, text, bestaetigt_von, impuls FROM p2_impuls_vorschlaege WHERE planung = ? ORDER BY rowid", (p,))]
        self.assertEqual(zeilen, [(self.E_PO, "Impuls", "", ""), (self.E_PO, "Neuer Impuls", self.E_AM, bestaetigt["id"])])

    def test_s564_befund_e2_bestaetigung_liegt_hinter_dem_schalter(self):
        p = self.team_wartet()
        self.ein("impuls")
        with self.liste():
            self.ok(self.impuls(self.E_PO, p, "team", "A1", "Impuls"))
            with self.als(None):
                self.ok(p2_werkzeuge.schalten_mensch("gruender", "impuls", "ausschalten", "Befund"))
            self.nein(self.impuls(self.E_AM, p, "team", "A1", "Impuls"), "p2_impuls_aus")
            self.assertEqual((self.sperre(p), self.impulse(p)), ("runde_ohne_impuls", []), "aus bleibt aus, auch für die Bestätigung")
            with mock.patch.object(p2_werkzeuge, "_frei", lambda art, name: None):  # an Schalter und Positivliste vorbei: E2 gilt trotzdem
                self.assertFalse(self.ok(self.impuls(self.E_PO, p, "team", "A1", "Impuls"))["gilt"])
            self.assertEqual(self.impulse(p), [])
        self.assertEqual(self.angeboten(), set())

    def test_s564_e2_einheit_bleibt_ohne_bestaetigung(self):
        """Die Ebene einheit (Stab) betrifft E2 nicht: Dort gilt der Impuls sofort, wie gebaut."""
        feature, p = self.planung_mit_feature()
        self.ein("impuls")
        with kern.transaktion() as db:
            plan = planung._planung(db, p)
            for anlass in ("x", "y"):
                p2_runden.scheitert(db, plan, "einheit", "A", anlass, kern.modell())
        with self.liste():
            antwort = self.ok(self.impuls(kern.STAB_AGENT, p, "einheit", "A"))
        self.assertEqual(antwort["runde"], 3)
        self.assertNotIn("gilt", antwort)
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM p2_impuls_vorschlaege").fetchone()[0], 0)


if __name__ == "__main__":
    import unittest
    unittest.main()
