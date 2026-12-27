"""S-455 (Z-38 A-k8, Feature F-168; Träger SV-18, G-35, R-28, Z36-R-28, Z36-k8, k8-BD): Zielmittelregel 1.

Die Plattform bucht Zielmittel je Ziel und Topf und verweigert über den Zielmitteln. Zwei Befugnisse, je hinter einem Schalter des Gründers, ausgeliefert aus:
G-35 (Erhöhung um den Restbedarf, `anhalten_noetig`, Antrag nach Zeile 5.4, Block des Architekten) und k8-BD (Erhöhung durch den Architekten bis D).
Positivtests schalten nur in der Fixture ein (Zeile in `zielmittel_schalter` oder `einschalten_mensch` am Terminal der Testnaht).
Fixture (A8): B = 100 EUR, f = 2, also D = 200 EUR; eur_je_usd = 0,5; satz_story_usd = 4,0; restbedarf_menge = nicht_abgenommen; fünf Stories unter dem Ziel,
drei offen (offen, gezogen, zurueck), eine abgenommen, eine verworfen: Restbedarf 3 × 4 × 0,5 = 6,00 EUR. Testkatalog: plattformen/TESTKATALOG.md (Z36-k8, k8-BD)."""
import contextlib
import contextvars
import hashlib
import io
import json
import os
import unittest
from unittest import mock

from hilfe import FirmaTest
from test_handlung_weg import architekt
from test_launcher import LauferTest

import cli
import controlling
import freigabe
import handlung_weg
import kern
import launcher
import takt

STORIES = (("S-901", "offen"), ("S-902", "gezogen"), ("S-903", "zurueck"), ("S-904", "abgenommen"), ("S-905", "verworfen"))
RESTPFAD = ["S-901", "S-902", "S-903"]


def befehl(*argumente):
    """Ein Aufruf der CLI im selben Prozess, in einer eigenen Kopie des Kontexts. Liefert die Ausgabe."""
    ausgabe = io.StringIO()
    with contextlib.redirect_stdout(ausgabe):
        contextvars.copy_context().run(cli.main, list(argumente))
    return ausgabe.getvalue()


def erwarteter_hash(ziel, planung, topf, betrag):
    text = json.dumps({"ziel": ziel, "planung": planung, "topf": topf, "betrag_eur": betrag}, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


class Basis(FirmaTest):
    def setUp(self):
        super().setUp()
        kern.konfiguration_setzen(eur_je_usd=0.5, satz_story_usd=4.0, deckel_faktor_f=2, restbedarf_menge="nicht_abgenommen")
        self.ziel = self.ziel_bereit()
        self._laeufe = 0
        jetzt = kern.jetzt_iso()
        with kern.transaktion() as db:
            db.execute("INSERT INTO freigaben (id, art, gegenstand, was, warum, risiko, rollback, nachweis, von, status, mensch, grund, vorher, erstellt, entschieden) "
                       "VALUES ('A-900', 'ziel', ?, 'w', 'w', 'r', 'r', 'n', 'stabs-agent', 'erteilt', 'gruender', '', '{}', ?, ?)",
                       (json.dumps({"eintrag": self.ziel}), jetzt, jetzt))
            db.execute("INSERT INTO zielfreigabe_b (freigabe, b_eur, ts) VALUES ('A-900', 100.0, ?)", (jetzt,))
            self._eintrag(db, "F-900", "feature", self.ziel, "bereit")
            for kennung, status in STORIES:
                self._eintrag(db, kennung, "story", "F-900", status)

    def _eintrag(self, db, kennung, ebene, parent, status):
        jetzt = kern.jetzt_iso()
        db.execute("INSERT INTO eintraege (id, ebene, parent, fuer_wen, was, wozu, konsequenz, qualitaet, einheit, team, status, ersteller, erstellt, geaendert) "
                   "VALUES (?, ?, ?, 'f', 'w', 'z', 'k', 'q', 'A', 'A1', ?, 'mensch:gruender', ?, ?)", (kennung, ebene, parent, status, jetzt, jetzt))

    # --- Hilfen ---

    def zielmittel_setzen(self, betrag, topf="betrieb"):
        with self.als(None):
            return controlling.plan_setzen_mensch("gruender", "ziel", self.ziel, topf, betrag)

    def buchen(self, usd):
        self._laeufe += 1
        self.lauf_buchen(run=f"zm-{self._laeufe}", story="S-901", kosten=usd)

    def zielmittel(self, topf="betrieb"):
        with kern.lesen() as db:
            return controlling.zielbudget_eur(db, self.ziel, "", topf)

    def schalter_fixture(self, regel, stand="an"):
        """Nur in der Fixture: der Schalter, wie ihn der Gründer setzt."""
        with kern.transaktion() as db:
            nummer = db.execute("SELECT COUNT(*) FROM zielmittel_schalter").fetchone()[0] + 1
            db.execute("INSERT INTO zielmittel_schalter (id, regel, stand, grund, mensch, ts) VALUES (?, ?, ?, 'Fixture', 'gruender', ?)",
                       (f"ZS-T{nummer}", regel, stand, kern.jetzt_iso()))

    def schalter_zeilen(self):
        with kern.lesen() as db:
            return db.execute("SELECT COUNT(*) FROM zielmittel_schalter").fetchone()[0]

    def an(self, regel):
        with kern.lesen() as db:
            return controlling.zielmittel_schalter_an(db, regel)

    def anwenden(self, topf="betrieb"):
        with kern.transaktion() as db:
            return controlling.zielmittelregel_anwenden(db, self.ziel, topf)

    def weigert(self, grund, funktion, *argumente):
        with self.assertRaises(kern.Verweigert) as f:
            funktion(*argumente)
        self.assertEqual(f.exception.grund, grund, f.exception.daten)
        return f.exception

    def erschoepft(self, usd=300):
        """Zielmittel betrieb 150,00 EUR, Verbrauch `usd` × 0,5 EUR."""
        self.ok(self.zielmittel_setzen(150))
        self.buchen(usd)

    def architekt_erhoeht(self, betrag, regel="k8-BD", art="chat", topf="betrieb"):
        with kern.im_kontext(architekt(art)):
            return controlling.erhoehung_bis_d(self.ziel, topf, betrag, regel)

    def architekt_blockt(self, regel="R-28", grund="Regel R-28 greift", art="chat"):
        with kern.im_kontext(architekt(art)):
            return controlling.zielmittel_blocken(self.ziel, "betrieb", regel, grund)

    def nachrichten_an_gruender(self):
        with kern.lesen() as db:
            return [(z["von"], z["code"]) for z in db.execute("SELECT von, code FROM nachrichten WHERE an = 'gruender' AND vorgang = ? ORDER BY rowid", (self.ziel,))]

    def offene_antraege_54(self):
        with kern.lesen() as db:
            return [z["id"] for z in db.execute("SELECT id, gegenstand FROM freigaben WHERE art = 'budget' AND status = 'offen'")
                    if json.loads(z["gegenstand"]).get("zeile") == "5.4"]


class Schalter(Basis):
    """A1: zwei Schalter, ausgeliefert aus; einschalten nur der Gründer im eigenen Terminal."""

    def test_s455_schalter_ausgeliefert_aus(self):
        self.assertEqual(self.schalter_zeilen(), 0)
        for regel in controlling.ZIELMITTEL_REGELN:
            self.assertFalse(self.an(regel), regel)
        self.assertEqual(controlling.ZIELMITTEL_REGELN, ("G-35", "k8-BD"))

    def test_s455_juengste_zeile_gilt_unlesbar_ist_aus(self):
        self.schalter_fixture("G-35")
        self.assertTrue(self.an("G-35"))
        self.assertFalse(self.an("k8-BD"), "die Schalter sind unabhängig")
        self.schalter_fixture("G-35", "aus")
        self.assertFalse(self.an("G-35"))
        for stand in ("AN", "ja", "1", ""):
            with self.subTest(stand=stand):
                self.schalter_fixture("G-35", stand)
                self.assertFalse(self.an("G-35"))

    def test_s455_gruender_schaltet_ein_und_aus(self):
        for regel in controlling.ZIELMITTEL_REGELN:
            with self.subTest(regel=regel):
                with self.als(None):
                    self.ok(controlling.zielmittel_einschalten_mensch("gruender", regel, "Testkatalog bestanden"))
                self.assertTrue(self.an(regel))
                eintrag = self.letzter("zielmittel.einschalten")
                self.assertEqual((eintrag["agent"], eintrag["daten"]["regel"]), ("mensch:gruender", regel))
                self.assertEqual(eintrag["daten"]["grund_sha256"], hashlib.sha256("Testkatalog bestanden".encode("utf-8")).hexdigest())
                self.assertNotIn("Testkatalog bestanden", json.dumps(eintrag["daten"], ensure_ascii=False))
                with self.als(None):
                    self.ok(controlling.zielmittel_ausschalten_mensch("gruender", regel, "Befund"))
                self.assertFalse(self.an(regel))
                self.assertEqual(self.letzter("zielmittel.ausschalten")["daten"]["regel"], regel)

    def test_s455_kein_agentenweg_setzt_den_schalter(self):
        """A1 (b): Architektenweg (Chat, Dauerauftrag, Vollmacht), Stab-Sitzung, Agentenumgebung und das Sparring: `nur_gruender_terminal`; die Tabelle bleibt leer."""
        for aufruf in (controlling.zielmittel_einschalten_mensch, controlling.zielmittel_ausschalten_mensch):
            for regel in controlling.ZIELMITTEL_REGELN:
                with self.subTest(aufruf=aufruf.__name__, regel=regel):
                    for art in ("chat", "dauerauftrag", "vollmacht"):
                        with kern.im_kontext(architekt(art)):
                            self.assertEqual(self.nein(aufruf("gruender", regel, "g"), "nur_gruender_terminal")["daten"]["weg"], "architektenweg")
                    with self.als_sitzung("stabs-agent"), mock.patch.dict(os.environ, {"COASE_SITZUNG": "s-1"}):
                        self.assertEqual(self.nein(aufruf("gruender", regel, "g"), "nur_gruender_terminal")["daten"]["weg"], "sitzung")
                    for agent in ("stabs-agent", "unternehmensarchitekt", "a1-po"):
                        with self.als(agent):
                            self.assertEqual(self.nein(aufruf("gruender", regel, "g"), "nur_gruender_terminal")["daten"]["weg"], "agent")
                    with self.als(None):
                        self.assertEqual(self.nein(aufruf("sparring", regel, "g"), "nur_gruender_terminal")["daten"]["weg"], "nur_gruender")
        self.assertEqual(self.schalter_zeilen(), 0)

    def test_s455_konfiguration_setzt_keinen_schalter(self):
        """Kein Agentenweg über `konfiguration_setzen`: Der Schalter steht in der Datenbank, nicht in der Konfiguration."""
        kern.konfiguration_setzen(**{"G-35": "an", "k8-BD": "an", "zielmittel_schalter": {"G-35": "an", "k8-BD": "an"}, "zielmittelregel": "an"})
        for regel in controlling.ZIELMITTEL_REGELN:
            self.assertFalse(self.an(regel), regel)

    def test_s455_befehl_nur_gruender(self):
        for agent in ("stabs-agent", "unternehmensarchitekt"):
            with self.als(agent):
                for aktion in ("einschalten", "ausschalten"):
                    text = befehl("zielmittel", aktion, "G-35", "--grund", "g")
                    self.assertTrue(text.startswith("REFUSED nur_gruender_terminal"), text)
        self.assertEqual(self.schalter_zeilen(), 0)
        with self.als(None):
            text = befehl("zielmittel", "einschalten", "k8-BD", "--grund", "Testkatalog")
        self.assertTrue(text.startswith("DECIDED"), text)
        self.assertTrue(self.an("k8-BD"))
        self.assertFalse(self.an("G-35"))
        self.assertIn("zielmittel.einschalten", handlung_weg.CLI_NUR_GRUENDER)

    def test_s455_ohne_grund_oder_unbekannte_regel_verweigert(self):
        with self.als(None):
            for grund in ("", "  ", None):
                self.nein(controlling.zielmittel_einschalten_mensch("gruender", "G-35", grund), "pflichtfeld_leer:grund")
            for regel in ("", "R-28", "g-35"):
                self.nein(controlling.zielmittel_einschalten_mensch("gruender", regel, "g"), "zielmittel_regel_unbekannt")
        self.assertEqual(self.schalter_zeilen(), 0)


class Ausgeliefert(FirmaTest):
    """Die Story schaltet nichts ein und setzt keinen Wert in der laufenden Konfiguration (k1); Migration wie die bestehenden."""

    def test_s455_ausgeliefert_ohne_werte_des_gruenders(self):
        self.assertEqual(json.loads(kern.konfiguration_pfad().read_text(encoding="utf-8")), {"rechner": "firmen-mac"})  # S-807: nur der Rechner der Testumgebung, sonst nichts
        werte = kern.konfiguration()
        self.assertEqual(werte["restbedarf_menge"], "nicht_abgenommen")
        for schluessel in ("satz_story_usd", "deckel_faktor_f"):
            self.assertNotIn(schluessel, kern.KONFIG_STANDARD)
            self.assertNotIn(schluessel, werte)
        self.assertNotIn("zielmittelregel", kern.KONFIG_STANDARD)

    def test_s455_migration_legt_leere_tabellen_an(self):
        self.assertIn(("077_zielmittel", kern._schritt_tabellen), kern.MIGRATIONEN)
        with kern.lesen() as db:
            self.assertIsNotNone(db.execute("SELECT 1 FROM migrationen WHERE name = '077_zielmittel'").fetchone())
            for tabelle in ("zielmittel_schalter", "zielmittel_bloecke"):
                self.assertEqual(db.execute(f"SELECT COUNT(*) FROM {tabelle}").fetchone()[0], 0, tabelle)


class G35(Basis):
    """G-35 (E-8): Restbedarf = |Restpfad-Stories| × satz_story_usd × eur_je_usd; erhöht nur, wenn er in D − Verbrauch passt."""

    def setUp(self):
        super().setUp()
        self.schalter_fixture("G-35")

    def test_s455_g35_restpfad_ohne_abgenommene_und_verworfene(self):
        with kern.lesen() as db:
            self.assertEqual(controlling.restpfad_stories(db, self.ziel), RESTPFAD)
            bedarf = controlling.restbedarf_eur(db, self.ziel)
        self.assertEqual((bedarf["restbedarf_eur"], bedarf["satz_story_usd"], bedarf["eur_je_usd"]), (6.0, 4.0, 0.5))

    def test_s455_g35_erhoeht_um_genau_den_restbedarf(self):
        self.erschoepft(300)  # Verbrauch 150,00 EUR, D − V = 50,00 ≥ 6,00
        self.assertAlmostEqual(controlling.rest_im_ziel(self.ziel, "betrieb")["rest_usd"], 0.0)
        ergebnis = self.anwenden()
        self.assertEqual((ergebnis["ergebnis"], ergebnis["restbedarf_eur"], ergebnis["nachher_eur"], ergebnis["d_eur"], ergebnis["verbrauch_eur"]),
                         ("erhoeht", 6.0, 156.0, 200.0, 150.0))
        self.assertEqual(self.zielmittel(), 156.0)
        eintrag = self.letzter("controlling.zielmittel_regel")
        self.assertEqual((eintrag["daten"]["ergebnis"], eintrag["daten"]["stories"], eintrag["daten"]["regel"]), ("erhoeht", 3, "G-35"))
        self.assertEqual(self.offene_antraege_54(), [])

    def test_s455_g35_gleichheit_erhoeht(self):
        self.erschoepft(388)  # Verbrauch 194,00 EUR, D − V = 6,00
        self.assertEqual(self.anwenden()["ergebnis"], "erhoeht")
        self.assertEqual(self.zielmittel(), 156.0)

    def test_s455_g35_ueber_d_anhalten_noetig_und_ein_antrag(self):
        self.erschoepft(390)  # Verbrauch 195,00 EUR, D − V = 5,00 < 6,00
        ergebnis = self.anwenden()
        self.assertEqual((ergebnis["ergebnis"], ergebnis["ersatz"], ergebnis["antrag_neu"]), ("anhalten_noetig", "ziel anhalten", True))
        self.assertEqual(self.zielmittel(), 150.0, "keine Erhöhung")
        with kern.lesen() as db:
            zeile = db.execute("SELECT * FROM freigaben WHERE id = ?", (ergebnis["antrag"],)).fetchone()
        self.assertEqual((zeile["art"], zeile["status"], zeile["von"]), ("budget", "offen", "stabs-agent"))
        self.assertEqual(json.loads(zeile["gegenstand"]), {"ebene": "ziel", "id": self.ziel, "topf": "betrieb", "betrag": 156.0, "zeile": "5.4", "regel": "G-35",
                                                           "planung": ""})
        zweites = self.anwenden()
        self.assertEqual((zweites["ergebnis"], zweites["antrag"], zweites["antrag_neu"]), ("anhalten_noetig", ergebnis["antrag"], False))
        self.assertEqual(self.offene_antraege_54(), [ergebnis["antrag"]], "ein zweiter Auslöser legt keinen zweiten Antrag an")
        self.assertEqual(self.letzter("controlling.zielmittel_regel")["daten"]["ergebnis"], "anhalten_noetig")

    def test_s455_g35_richtsatz_geaendert_aendert_betrag(self):
        kern.konfiguration_setzen(satz_story_usd=8.0)
        self.erschoepft(300)
        self.assertEqual(self.anwenden()["restbedarf_eur"], 12.0)
        self.assertEqual(self.zielmittel(), 162.0)

    def test_s455_g35_kurs_aus_der_konfiguration(self):
        kern.konfiguration_setzen(eur_je_usd=0.25)
        with kern.lesen() as db:
            self.assertEqual(controlling.restbedarf_eur(db, self.ziel)["restbedarf_eur"], 3.0)

    def test_s455_g35_restbedarf_menge_und_richtsatz(self):
        self.erschoepft(300)
        for wert in ("alle", "", None):
            with self.subTest(wert=wert):
                kern.konfiguration_setzen(restbedarf_menge=wert)
                self.weigert("konfiguration_ungueltig", self.anwenden)
        kern.konfiguration_setzen(restbedarf_menge="nicht_abgenommen")
        for wert in (None, 0, -4.0, "4", True):
            with self.subTest(satz=wert):
                kern.konfiguration_setzen(satz_story_usd=wert)
                self.weigert("richtsatz_fehlt", self.anwenden)
        self.assertEqual(self.zielmittel(), 150.0)

    def test_s455_g35_ohne_d_verweigert(self):
        self.erschoepft(300)
        for f in (None, 0, "2", False):
            with self.subTest(f=f):
                kern.konfiguration_setzen(deckel_faktor_f=f)
                self.weigert("d_fehlt", self.anwenden)
        kern.konfiguration_setzen(deckel_faktor_f=2)
        with kern.transaktion() as db:
            db.execute("DELETE FROM zielfreigabe_b")
        self.weigert("d_fehlt", self.anwenden)
        self.assertEqual(self.zielmittel(), 150.0)

    def test_s455_g35_ausloesen_nur_bei_erschoepften_zielmitteln(self):
        self.ok(self.zielmittel_setzen(150))
        self.buchen(100)  # 50,00 EUR von 150,00
        self.assertEqual(controlling.zielmittel_ausloesen(self.ziel, "betrieb")["ergebnis"], "nicht_erschoepft")
        self.assertEqual(controlling.zielmittel_ausloesen(self.ziel, "steuerung")["ergebnis"], "ohne_ziel")
        self.buchen(200)
        self.assertEqual(controlling.zielmittel_ausloesen(self.ziel, "betrieb")["ergebnis"], "erhoeht")
        self.assertEqual(self.zielmittel(), 156.0)

    def test_s455_g35_takt_haelt_erst_nach_der_regel(self):
        with self.als(None):
            self.ok(controlling.plan_setzen_mensch("gruender", "einheit", "A", "betrieb", 10000))
        self.erschoepft(300)
        arbeit = {"art": "umsetzung", "agent": "a1-autor-1", "gegenstand": "S-901", "story": "S-901", "zustand": ""}
        self.assertIsNone(takt._hindernis(arbeit, kern.modell()))
        self.assertEqual(self.zielmittel(), 156.0)

    def test_s455_g35_gruender_schaltet_aus_keine_erhoehung(self):
        """Widerruf (k11-widerruf, S-455): Nach dem Ausschalten durch den Gründer erhöht die Plattform nicht mehr; die Erhöhung davor bleibt."""
        with kern.transaktion() as db:
            db.execute("DELETE FROM zielmittel_schalter")
        with self.als(None):
            self.ok(controlling.zielmittel_einschalten_mensch("gruender", "G-35", "Testkatalog bestanden"))
        self.erschoepft(300)
        self.assertEqual(controlling.zielmittel_ausloesen(self.ziel, "betrieb")["ergebnis"], "erhoeht")
        self.assertEqual(self.zielmittel(), 156.0)
        with self.als(None):
            self.ok(controlling.zielmittel_ausschalten_mensch("gruender", "G-35", "Befund"))
        self.buchen(12)  # Verbrauch 156,00 EUR: wieder erschöpft
        self.assertEqual(controlling.zielmittel_ausloesen(self.ziel, "betrieb")["ergebnis"], "aus")
        self.weigert("zielmittelregel_aus", self.anwenden)
        self.assertEqual(self.zielmittel(), 156.0)

    def test_s455_g35_und_k8bd_unabhaengig(self):
        """Bei eingeschalteter Regel G-35 wirkt die Erhöhung des Architekten nach k8-BD weiter, wenn k8-BD an ist; ohne k8-BD nicht."""
        self.erschoepft(300)
        self.nein(self.architekt_erhoeht(180.0), "k8bd_aus")
        self.schalter_fixture("k8-BD")
        self.assertEqual(self.ok(self.architekt_erhoeht(180.0))["nachher_eur"], 180.0)
        self.assertEqual(self.zielmittel(), 180.0)


class G35Aus(Basis):
    """G-35 aus bleibt aus: keine Erhöhung, kein Antrag, kein Block; die Weigerung bleibt `budget` bzw. `zielbudget`; k8-BD wirkt allein weiter."""

    def test_s455_g35_aus_bleibt_aus(self):
        self.erschoepft(300)
        self.assertEqual(controlling.zielmittel_ausloesen(self.ziel, "betrieb"), {"ergebnis": "aus"})
        e = self.weigert("zielmittelregel_aus", self.anwenden)
        self.assertEqual(e.daten["regel"], "G-35")
        self.assertEqual(self.zielmittel(), 150.0)
        self.assertEqual(self.offene_antraege_54(), [])
        self.nein(self.architekt_blockt(), "zielmittelregel_aus")
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM zielmittel_bloecke").fetchone()[0], 0)
        self.assertEqual([e for e in self.kette() if e["art"] == "controlling.zielmittel_regel"], [])

    def test_s455_g35_aus_takt_bleibt_beim_zielbudget(self):
        with self.als(None):
            self.ok(controlling.plan_setzen_mensch("gruender", "einheit", "A", "betrieb", 10000))
        self.erschoepft(300)
        arbeit = {"art": "umsetzung", "agent": "a1-autor-1", "gegenstand": "S-901", "story": "S-901", "zustand": ""}
        self.assertEqual(takt._hindernis(arbeit, kern.modell()), "zielbudget")
        self.assertEqual(self.zielmittel(), 150.0)

    def test_s455_g35_aus_k8bd_wirkt_weiter(self):
        self.schalter_fixture("k8-BD")
        self.erschoepft(300)
        self.assertEqual(controlling.zielmittel_ausloesen(self.ziel, "betrieb"), {"ergebnis": "aus"})
        self.assertEqual(self.ok(self.architekt_erhoeht(190.0))["nachher_eur"], 190.0)
        self.assertEqual(self.zielmittel(), 190.0)


class Block(Basis):
    """A6: Der Architekt blockt nur mit Regel-ID; ein gültiger Block verhindert die nächste Erhöhung nach G-35."""

    def setUp(self):
        super().setUp()
        self.schalter_fixture("G-35")

    def test_s455_block_ohne_regel_id_verweigert(self):
        for regel in ("", "  "):
            self.nein(self.architekt_blockt(regel=regel), "zielmittel_regel_fehlt")
        for regel in ("X-1", "G35", "k8-bd"):
            self.nein(self.architekt_blockt(regel=regel), "zielmittel_regel_unbekannt")
        self.nein(self.architekt_blockt(grund=""), "pflichtfeld_leer:grund")
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM zielmittel_bloecke").fetchone()[0], 0)

    def test_s455_block_nur_der_architekt_mit_chat(self):
        for agent in ("stabs-agent", "einheit-a-po"):
            with self.als(agent):
                self.assertEqual(controlling.zielmittel_blocken(self.ziel, "betrieb", "R-28", "g")["grund"], "nur_architekt")
        with self.als(None):
            self.assertEqual(controlling.zielmittel_blocken(self.ziel, "betrieb", "R-28", "g")["grund"], "nur_architekt")
        for art in ("dauerauftrag", "vollmacht"):
            self.nein(self.architekt_blockt(art=art), "nur_architekt_chat")

    def test_s455_block_verhindert_die_naechste_erhoehung(self):
        for regel in controlling.BLOCK_REGELN:
            self.assertTrue(self.ok(self.architekt_blockt(regel=regel))["id"].startswith("ZB-"))
        self.assertEqual(self.letzter("controlling.zielmittel_block")["daten"]["regel"], "SV-18")
        self.erschoepft(300)
        for _ in controlling.BLOCK_REGELN:
            self.assertEqual(self.anwenden()["ergebnis"], "geblockt")
        self.assertEqual(self.zielmittel(), 150.0)
        self.assertEqual(self.anwenden()["ergebnis"], "erhoeht", "jeder Block gilt für genau eine Erhöhung")
        self.assertEqual(self.zielmittel(), 156.0)


class K8BD(Basis):
    """A5: Der Architekt erhöht die Zielmittel bis höchstens D, mit Regel-ID, Hash vorher und nachher und Sofortnachricht an den Gründer."""

    def setUp(self):
        super().setUp()
        self.schalter_fixture("k8-BD")

    def test_s455_k8bd_erhoeht_bis_d_mit_hash_und_nachricht(self):
        self.erschoepft(300)
        vorher = self.nachrichten_an_gruender()
        daten = self.ok(self.architekt_erhoeht(200.0))
        self.assertEqual(self.zielmittel(), 200.0)
        self.assertEqual((daten["d_eur"], daten["vorher_eur"], daten["nachher_eur"], daten["regel"]), (200.0, 150.0, 200.0, "k8-BD"))
        eintrag = self.letzter("budget.erhoehung_bis_d")
        self.assertEqual((eintrag["agent"], eintrag["auftrag"]["art"]), ("unternehmensarchitekt", "chat"))
        self.assertEqual(eintrag["daten"]["hash_vorher"], erwarteter_hash(self.ziel, "", "betrieb", 150.0))
        self.assertEqual(eintrag["daten"]["hash_nachher"], erwarteter_hash(self.ziel, "", "betrieb", 200.0))
        self.assertEqual(self.nachrichten_an_gruender(), vorher + [("plattform", "info.system.notice")], "Sofortnachricht an den Gründer")
        with kern.lesen() as db:
            b = db.execute("SELECT b_eur FROM zielfreigabe_b WHERE freigabe = 'A-900'").fetchone()["b_eur"]
        self.assertEqual((b, kern.konfiguration()["deckel_faktor_f"]), (100.0, 2), "B und f bleiben unverändert")

    def test_s455_k8bd_erhoehung_ueber_der_obergrenze_wird_verweigert(self):
        """Pflichtknoten k8-BD: über D verweigert, auch als Summe aller Töpfe der Planung."""
        self.erschoepft(300)
        antwort = self.nein(self.architekt_erhoeht(200.01), "zielmittel_ueber_d")
        self.assertEqual((antwort["daten"]["d_eur"], antwort["daten"]["ersatz"]), (200.0, "ziel anhalten"))
        self.assertEqual(self.zielmittel(), 150.0)
        self.ok(self.zielmittel_setzen(20, topf="weiterentwicklung"))
        self.nein(self.architekt_erhoeht(190.0), "zielmittel_ueber_d")
        self.assertEqual(self.ok(self.architekt_erhoeht(180.0))["nachher_eur"], 180.0)
        self.assertEqual([e for e in self.kette() if e["art"] == "budget.erhoehung_bis_d"][-1]["daten"]["nachher_eur"], 180.0)

    def test_s455_k8bd_regel_id_pflicht(self):
        self.erschoepft(300)
        for regel in ("", "   "):
            self.assertEqual(self.nein(self.architekt_erhoeht(180.0, regel=regel), "zielmittel_regel_fehlt")["daten"]["ersatz"], "ziel anhalten")
        for regel in ("G-35", "R-28", "k8-bd"):
            self.assertEqual(self.nein(self.architekt_erhoeht(180.0, regel=regel), "zielmittel_regel_unbekannt")["daten"]["ersatz"], "ziel anhalten")
        self.assertEqual(self.zielmittel(), 150.0)

    def test_s455_k8bd_ohne_b_oder_f_verweigert(self):
        self.erschoepft(300)
        kern.konfiguration_setzen(deckel_faktor_f=None)
        self.nein(self.architekt_erhoeht(180.0), "d_fehlt")
        kern.konfiguration_setzen(deckel_faktor_f=2)
        with kern.transaktion() as db:
            db.execute("DELETE FROM zielfreigabe_b")
        self.nein(self.architekt_erhoeht(180.0), "d_fehlt")
        self.assertEqual(self.zielmittel(), 150.0)

    def test_s455_k8bd_nur_der_architekt_mit_chat(self):
        self.erschoepft(300)
        for agent in ("stabs-agent", "einheit-a-po", "a1-po"):
            with self.als(agent):
                self.assertEqual(controlling.erhoehung_bis_d(self.ziel, "betrieb", 180.0, "k8-BD")["grund"], "nur_architekt")
        with self.als(None):
            self.assertEqual(controlling.erhoehung_bis_d(self.ziel, "betrieb", 180.0, "k8-BD")["grund"], "nur_architekt")
        for art in ("dauerauftrag", "vollmacht"):
            self.nein(self.architekt_erhoeht(180.0, art=art), "nur_architekt_chat")
        self.assertEqual(self.zielmittel(), 150.0)

    def test_s455_k8bd_nur_erhoehen_und_nie_unter_den_verbrauch(self):
        self.erschoepft(390)  # Verbrauch 195,00 EUR über den Zielmitteln von 150,00
        self.nein(self.architekt_erhoeht(150.0), "keine_erhoehung")
        self.assertEqual(self.nein(self.architekt_erhoeht(190.0), "zielmittel_unter_verbrauch")["daten"]["ersatz"], "ziel anhalten")
        self.assertEqual(self.zielmittel(), 150.0)
        self.assertEqual(self.ok(self.architekt_erhoeht(195.0))["nachher_eur"], 195.0)

    def test_s455_k8bd_gruender_schaltet_aus_folgehandlung_verweigert(self):
        """Widerruf (k11-33 Nr. 12): Schaltet der Gründer k8-BD aus, verweigert dieselbe Folgehandlung des Architekten; die Erhöhung davor bleibt."""
        with kern.transaktion() as db:
            db.execute("DELETE FROM zielmittel_schalter")
        with self.als(None):
            self.ok(controlling.zielmittel_einschalten_mensch("gruender", "k8-BD", "Testkatalog bestanden"))
        self.erschoepft(300)
        self.ok(self.architekt_erhoeht(180.0))
        with self.als(None):
            self.ok(controlling.zielmittel_ausschalten_mensch("gruender", "k8-BD", "Befund"))
        self.nein(self.architekt_erhoeht(190.0), "k8bd_aus")
        self.assertEqual(self.zielmittel(), 180.0)


class K8BDAus(Basis):
    def test_s455_k8bd_aus_bleibt_aus(self):
        self.erschoepft(300)
        vorher = self.nachrichten_an_gruender()
        for betrag in (180.0, 200.0):
            antwort = self.nein(self.architekt_erhoeht(betrag), "k8bd_aus")
            self.assertEqual(antwort["daten"]["regel"], "k8-BD")
        self.assertEqual(self.zielmittel(), 150.0)
        self.assertEqual([e for e in self.kette() if e["art"] == "budget.erhoehung_bis_d"], [])
        self.assertEqual(self.nachrichten_an_gruender(), vorher)


class Unterverbrauch(Basis):
    """A7: Zielmittel unter dem Verbrauch des Topfs werden verweigert, auf Cent, für jeden, auch für den Gründer; ohne Schalter."""

    def test_s455_zielmittel_unter_verbrauch_verweigert(self):
        self.erschoepft(300)  # Verbrauch betrieb 150,00 EUR
        antwort = self.nein(self.zielmittel_setzen(149.99), "zielmittel_unter_verbrauch")
        self.assertEqual((antwort["daten"]["verbrauch_eur"], antwort["daten"]["betrag_eur"], antwort["daten"]["ersatz"]), (150.0, 149.99, "ziel anhalten"))
        self.assertEqual(self.zielmittel(), 150.0)
        self.ok(self.zielmittel_setzen(150.0))
        self.ok(self.zielmittel_setzen(10, topf="weiterentwicklung"))  # je Topf: dort kein Verbrauch

    def test_s455_freigabe_budget_unter_verbrauch_verweigert(self):
        self.erschoepft(300)
        with self.als("stabs-agent"):
            kennung = self.ok(freigabe.freigabe_anfragen("budget", "Zielmittel senken", "w", "r", "rb", "n",
                                                         {"ebene": "ziel", "id": self.ziel, "topf": "betrieb", "betrag": 149.99}))["id"]
        with self.als(None):
            self.nein(freigabe.erteilen(kennung, "gruender"), "zielmittel_unter_verbrauch")
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT status FROM freigaben WHERE id = ?", (kennung,)).fetchone()["status"], "offen")
        self.assertEqual(self.zielmittel(), 150.0)


class Launcher(LauferTest, Basis):
    """Buchung über den Zielmitteln: Die Weigerung `budget` mit Ebene ziel nennt `ziel anhalten` (SV-18, R-28); G-35 dockt vor ihr an."""

    def setUp(self):
        super().setUp()
        self.budget(10000)

    def test_s455_buchung_ueber_zielmitteln_verweigert_mit_ersatz(self):
        self.erschoepft(300)
        antwort = self.nein(launcher.lauf("a1-autor-1", "x", story=self.ziel), "budget")
        self.assertEqual((antwort["daten"]["ebene"], antwort["daten"]["ziel"], antwort["daten"]["ersatz"]), ("ziel", self.ziel, "ziel anhalten"))
        self.assertEqual(self.claude.aufrufe(), [])
        self.assertEqual(self.zielmittel(), 150.0)

    def test_s455_launcher_erhoeht_nach_g35_vor_der_weigerung(self):
        self.schalter_fixture("G-35")
        self.erschoepft(300)
        self.ok(launcher.lauf("a1-autor-1", "x", story=self.ziel))
        self.assertEqual(self.zielmittel(), 156.0)
        self.assertEqual(len(self.claude.aufrufe()), 1)


# --- Nachbesserung S-455: Befunde der unabhängigen Prüfung (Befunddatei der Prüfung) ------------------------------------------------------------------------------


class BefundG35(Basis):
    """Befunde 1 und 2: Die Erhöhung nach G-35 hält die Summe der Zielmittel aller Töpfe unter D und erhöht je Erschöpfung genau einmal."""

    def setUp(self):
        super().setUp()
        self.schalter_fixture("G-35")

    def test_s455_befund_1_summe_aller_toepfe_bleibt_hoechstens_d(self):
        """A3: D gilt für die Summe aller Töpfe. betrieb 150,00 und weiterentwicklung 50,00 (Summe = D = 200,00), Verbrauch betrieb 150,00: D − V = 50,00
        reicht für den Restbedarf 6,00, die Summe nachher wäre aber 206,00 > D, also keine Erhöhung, `anhalten_noetig` und ein Antrag 5.4.
        Am alten Stand prüfte die Regel nur Restbedarf ≤ D − Verbrauch und erhöhte auf 156,00."""
        self.ok(self.zielmittel_setzen(50, topf="weiterentwicklung"))
        self.erschoepft(300)
        ergebnis = self.anwenden()
        self.assertEqual((ergebnis["ergebnis"], ergebnis["summe_nachher_eur"], ergebnis["d_eur"]), ("anhalten_noetig", 206.0, 200.0))
        self.assertEqual((self.zielmittel(), self.zielmittel("weiterentwicklung")), (150.0, 50.0))
        self.assertEqual(self.offene_antraege_54(), [ergebnis["antrag"]])

    def test_s455_befund_1_summe_gleich_d_erhoeht(self):
        """Gegenprobe: weiterentwicklung 44,00, Summe nachher 156,00 + 44,00 = 200,00 = D (Gleichheit zählt als ≤): Die Plattform erhöht um genau 6,00."""
        self.ok(self.zielmittel_setzen(44, topf="weiterentwicklung"))
        self.erschoepft(300)
        ergebnis = self.anwenden()
        self.assertEqual((ergebnis["ergebnis"], ergebnis["summe_nachher_eur"]), ("erhoeht", 200.0))
        self.assertEqual(self.zielmittel(), 156.0)

    def test_s455_befund_2_parallele_ausloeser_erhoehen_einmal(self):
        """Neun Auslöser lesen denselben alten Rest (0, erschöpft), wie parallele Launcher vor ihrer Transaktion. Nur der erste erhöht; die anderen finden in
        ihrer Transaktion den Topf nicht mehr erschöpft. Am alten Stand erhöhte jeder um den Restbedarf (150 + 9 × 6 = 204,00 > D, ohne Antrag)."""
        self.erschoepft(300)
        alt = controlling.rest_im_ziel(self.ziel, "betrieb")
        self.assertAlmostEqual(alt["rest_usd"], 0.0)
        with mock.patch.object(controlling, "rest_im_ziel", return_value=alt):
            ergebnisse = [controlling.zielmittel_ausloesen(self.ziel, "betrieb")["ergebnis"] for _ in range(9)]
        self.assertEqual(ergebnisse, ["erhoeht"] + ["nicht_erschoepft"] * 8)
        self.assertEqual(self.zielmittel(), 156.0)
        self.assertEqual(self.offene_antraege_54(), [])
        self.assertEqual([e["daten"]["ergebnis"] for e in self.kette() if e["art"] == "controlling.zielmittel_regel"], ["erhoeht"])

    def test_s455_befund_2_nicht_erschoepft_verbraucht_keinen_block(self):
        """Ein Block gilt für die nächste Erhöhung, nicht für einen Auslöser, der nichts mehr zu erhöhen hat."""
        self.erschoepft(300)
        self.assertEqual(self.anwenden()["ergebnis"], "erhoeht")
        self.ok(self.architekt_blockt())
        self.assertEqual(self.anwenden()["ergebnis"], "nicht_erschoepft")
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT verbraucht FROM zielmittel_bloecke").fetchone()["verbraucht"], "")


class BefundCli(Basis):
    """Befund 4: k8-BD und der Block haben einen Aufrufweg an der CLI (`./firma zielmittel-architekt erhoehen|blocken`), nur für den Architekten mit
    `--als architekt` und Gruenders Wort im Chat, je hinter dem Schalter. Am alten Stand kannte der Parser den Befehl nicht."""

    @contextlib.contextmanager
    def architekt_sitzung(self):
        """Wie test_architektweg.WegTest: Claude Code außerhalb der Firma, CLAUDECODE gesetzt, keine Variable der Firma, kein Terminal."""
        werte = {k: v for k, v in os.environ.items() if k not in ("COASE_AGENT", "COASE_RUN", "COASE_INSTANZ", "COASE_SITZUNG")}
        with mock.patch.dict(os.environ, {**werte, "CLAUDECODE": "1"}, clear=True), kern.im_kontext(None):
            yield

    def chat(self, klausel="Erhöhe die Zielmittel des Ziels."):
        return ["--als", "architekt", "--chat-klausel", klausel, "--chat-zeit", kern.jetzt_iso(), "--chat-sitzung", "session_01AbcDEF"]

    def erhoehen(self, betrag, *weg):
        return befehl("zielmittel-architekt", "erhoehen", self.ziel, "--topf", "betrieb", "--betrag", str(betrag), "--regel", "k8-BD", *weg)

    def blocken(self, *weg):
        return befehl("zielmittel-architekt", "blocken", self.ziel, "--topf", "betrieb", "--regel", "R-28", "--grund", "R-28 greift", *weg)

    def bloecke(self):
        with kern.lesen() as db:
            return db.execute("SELECT COUNT(*) FROM zielmittel_bloecke").fetchone()[0]

    def test_s455_befund_4_architekt_erhoeht_ueber_die_cli(self):
        self.erschoepft(300)
        with self.architekt_sitzung():
            text = self.erhoehen(180, *self.chat())
        self.assertTrue(text.startswith("REFUSED k8bd_aus"), text)
        self.assertEqual(self.zielmittel(), 150.0)
        self.schalter_fixture("k8-BD")
        with self.architekt_sitzung():
            text = self.erhoehen(180, *self.chat())
        self.assertTrue(text.startswith("DECIDED"), text)
        self.assertEqual(self.zielmittel(), 180.0)
        eintrag = self.letzter("budget.erhoehung_bis_d")
        self.assertEqual((eintrag["agent"], eintrag["auftrag"]["art"], eintrag["daten"]["nachher_eur"]), ("unternehmensarchitekt", "chat", 180.0))
        with self.architekt_sitzung():
            text = self.erhoehen(200.01, *self.chat())
        self.assertTrue(text.startswith("REFUSED zielmittel_ueber_d"), text)
        self.assertEqual(self.zielmittel(), 180.0)

    def test_s455_befund_4_architekt_blockt_ueber_die_cli(self):
        with self.architekt_sitzung():
            text = self.blocken(*self.chat("Blocke die nächste Erhöhung nach R-28."))
        self.assertTrue(text.startswith("REFUSED zielmittelregel_aus"), text)
        self.assertEqual(self.bloecke(), 0)
        self.schalter_fixture("G-35")
        with self.architekt_sitzung():
            text = self.blocken(*self.chat("Blocke die nächste Erhöhung nach R-28."))
        self.assertTrue(text.startswith("DECIDED"), text)
        self.assertEqual(self.bloecke(), 1)
        self.erschoepft(300)
        self.assertEqual(self.anwenden()["ergebnis"], "geblockt")
        self.assertEqual(self.zielmittel(), 150.0)

    def test_s455_befund_4_nur_der_architekt_mit_chat(self):
        """Negativtests, beide Schalter an: ohne `--als` (Session des Architekten, Agent der Firma), der Gründer im eigenen Terminal, ein Dauerauftrag:
        je verweigert, die Zielmittel und die Blöcke bleiben."""
        self.schalter_fixture("k8-BD")
        self.schalter_fixture("G-35")
        self.erschoepft(300)
        with self.architekt_sitzung():
            for text in (self.erhoehen(180), self.blocken()):
                self.assertTrue(text.startswith("REFUSED nur_mensch_im_eigenen_terminal"), text)
        with self.als("stabs-agent"):
            for text in (self.erhoehen(180), self.blocken()):
                self.assertTrue(text.startswith("REFUSED nur_mensch_im_eigenen_terminal"), text)
        with self.als(None):
            for text in (self.erhoehen(180), self.blocken()):
                self.assertTrue(text.startswith("REFUSED nur_architekt"), text)
        with self.als(None):
            import dauerauftrag
            kennung = self.ok(dauerauftrag.erteilen_mensch("gruender", ["verwerfen"]))["id"]
        with self.architekt_sitzung():
            for text in (self.erhoehen(180, "--als", "architekt", "--dauerauftrag", kennung),
                         self.blocken("--als", "architekt", "--dauerauftrag", kennung)):
                self.assertTrue(text.startswith("REFUSED ausserhalb_dauerauftrag"), text)
        self.assertEqual((self.zielmittel(), self.bloecke()), (150.0, 0))
        self.assertEqual([e for e in self.kette() if e["art"] in ("budget.erhoehung_bis_d", "controlling.zielmittel_block")], [])


if __name__ == "__main__":
    unittest.main()
