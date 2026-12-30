"""S-449 (Z-38 A-k3, Teile k3-Planungsregel und Q-Begriff-goHash): Ein Planantrag mit einem offenen go-Schritt des Stabs wird verweigert; der go-Hash ist die
sha256 über die go-Schritte einer Planung (Klassen GoPlanung, Planungsregel, GoHash).

S-711 (Z-38 A-k3, Träger SV-17, Z36-k3, k3-Widerruf, k3-nachArchitekt; Feature F-178): Fortschreibung des Go vorab (a), Go vorab Option b (b), Widerruf durch
den Architekten (c) und k3-nachArchitekt (d), hinter drei Schaltern des Gründers (`planung.GO_VORAB_SCHALTER`), ausgeliefert aus. Eingeschaltet wird nur in den
Fixtures über den Weg des Gründers (`planung.go_vorab_schalten_mensch`); der Planprüfer gilt dort wie in den Tests der Vorgänger (`test_planpruefung.Aufbau`),
den bestandenen Prüfbericht legt `planpruefung.pruefung_abgeben` an. (d) nutzt die Planfreigabe Option b aus S-487 (`test_s487_option_b.Aufbau`), (a) die
Fortschreibung der Planfreigabe aus S-691 und S-692. Alle Beträge und Sätze sind Testwerte."""
import contextlib
import importlib.util
import json
import os
from pathlib import Path
from unittest import mock

import yaml
import test_planfreigabe as pf  # als Modul: Seine Testklassen laufen so nicht ein zweites Mal
import test_s487_option_b as ob  # ebenso
from aufrufe import _handlungen
from test_aussen import AussenTest
from test_go import GoTest
from test_handlung_weg import architekt

import aussen
import backlog
import dauerauftrag
import freigabe
import kern
import planpruefer
import planpruefung
import planung

STAB = "stabs-agent"
E_PO = "einheit-a-po"
PRUEFER = pf.PRUEFER
GRUND = "Mandatsfreigabe S-711 (Z-38 A-k3)"
BEFUND = "Befund: Beleg der Seite fehlt"
SCHAERFEN = "Test grün, auch unter Last"
REPO = Path(__file__).resolve().parents[2]


class GoPlanung(AussenTest):
    """Aufbau ohne eigene Tests: eine Planung in der Vorlage mit einer Story als Bezug der go-Schritte."""

    def setUp(self):
        super().setUp()
        self.story = self.story_bereit(freigeben=False)
        self.p = self.planung_von(self.story)["id"]
        self.teams_fertig(self.p)

    def go_anlegen(self, agent, name="seite"):
        """Je `name` eigener Zweck und Inhalt: Zwei offene Schritte mit gleichem Zweck am selben Bezug oder mit gleicher Paketsumme (R-6) verweigert die Plattform (`duplikat`)."""
        quelle = self.paket(self.story, name, f"<h1>Seite {name}</h1>\n")
        return self.ok(self.anlegen(agent, self.story, zweck=f"Go für die Seite {name}", art="go", erwartet="Ja oder Nein mit Befund", paket=quelle))["id"]

    def antrag(self):
        with self.als(STAB):
            return freigabe.freigabe_anfragen("planung", f"Planung {self.p}", "Probe", "keines", "ablehnen", "Vorlage", {"planung": self.p})

    def go_hash(self):
        with kern.lesen() as db:
            return planung.go_hash(db, self.p)

    def status(self):
        return self.planung_von(self.story)["status"]


class Planungsregel(GoPlanung):
    def test_planantrag_mit_go_schritt_anleger_stab_verweigert(self):
        vom_e_po = self.go_anlegen(E_PO, "a")
        vom_stab = self.go_anlegen(STAB, "b")
        daten = self.nein(self.antrag(), "go_schritt_anleger_stab")["daten"]
        self.assertEqual(daten["aussenschritte"], [vom_stab])
        self.assertNotIn(vom_e_po, daten["aussenschritte"])
        self.assertEqual(self.status(), "vorlage")

    def test_begonnener_go_schritt_des_stabs_sperrt(self):
        vom_stab = self.go_anlegen(STAB)
        self.ok(self.mensch(aussen.beginnen_mensch, "gruender", vom_stab))
        self.assertEqual(self.zeile(vom_stab)["status"], "in_arbeit")
        self.assertEqual(self.nein(self.antrag(), "go_schritt_anleger_stab")["daten"]["aussenschritte"], [vom_stab])
        self.assertEqual(self.status(), "vorlage")

    def test_planantrag_mit_go_schritt_vom_e_po_geht(self):
        self.go_anlegen(E_PO)
        self.ok(self.antrag())
        self.assertEqual(self.status(), "beantragt")

    def test_anderer_aussenschritt_des_stabs_sperrt_nicht(self):
        self.ok(self.anlegen(STAB, self.story, art="review"))
        self.ok(self.antrag())

    def test_abgelehnter_go_schritt_des_stabs_sperrt_nicht(self):
        vom_stab = self.go_anlegen(STAB)
        self.nein(self.antrag(), "go_schritt_anleger_stab")
        self.ok(self.mensch(aussen.ablehnen_mensch, "gruender", vom_stab, "Den legt der E-PO an"))
        self.ok(self.antrag())


class GoHash(GoPlanung):
    def test_go_schritt_traegt_kennung_zweck_paketbezug_und_anleger(self):
        kennung = self.go_anlegen(E_PO)
        with kern.lesen() as db:
            (schritt,) = planung.go_schritte(db, self.p)
        zeile = self.zeile(kennung)
        self.assertEqual(schritt, {"kennung": kennung, "bezug": self.story, "zweck": zeile["zweck"],
                                   "paketbezug": {"pfad": zeile["paket"], "sha256": zeile["paket_sha256"]}, "anleger": E_PO, "status": "anfrage"})

    def planinhalt_go(self):
        with kern.lesen() as db:
            return planung.planinhalt(db, self.p)["go_schritte"], planung.plan_hash(db, self.p)["sha256"]

    def test_planinhalt_nimmt_dieselben_go_schritte_ohne_abgelehnte(self):
        bleibt = self.go_anlegen(E_PO, "a")
        teil, ohne_zweiten = self.planinhalt_go()
        self.assertEqual(teil, [{"id": bleibt, "bezug": self.story, "paket_sha256": self.zeile(bleibt)["paket_sha256"]}])
        faellt = self.go_anlegen(E_PO, "b")
        teil, mit_zweitem = self.planinhalt_go()
        self.assertEqual([s["id"] for s in teil], sorted([bleibt, faellt]))
        self.assertNotEqual(mit_zweitem, ohne_zweiten)
        self.ok(self.mensch(aussen.ablehnen_mensch, "gruender", faellt, "Wird nicht gebraucht"))
        teil, nachher = self.planinhalt_go()
        self.assertEqual([s["id"] for s in teil], [bleibt])
        self.assertEqual(nachher, ohne_zweiten)

    def test_neuer_go_schritt_aendert_den_hash(self):
        leer = self.go_hash()
        self.assertRegex(leer, r"\A[0-9a-f]{64}\Z")
        self.go_anlegen(E_PO, "a")
        einer = self.go_hash()
        self.assertNotEqual(einer, leer)
        self.go_anlegen(E_PO, "b")
        self.assertNotEqual(self.go_hash(), einer)

    def test_kennung_zweck_paketbezug_und_anleger_gehen_in_den_hash_ein(self):
        """Je Schritt der Schleife ändert sich genau ein Feld. Die Kennung kommt zuletzt, weil die Änderungen davor die Zeile über sie finden."""
        kennung = self.go_anlegen(E_PO)
        gesehen = [self.go_hash()]
        for spalte in ("zweck", "paket", "paket_sha256", "von", "id"):
            with self.subTest(feld=spalte):
                with kern.transaktion() as db:
                    db.execute(f"UPDATE aussenschritte SET {spalte} = {spalte} || 'x' WHERE id = ?", (kennung,))
                neu = self.go_hash()
                self.assertNotIn(neu, gesehen)
                gesehen.append(neu)

    def test_negativ_abgelehnter_go_schritt_zaehlt_nicht(self):
        bleibt = self.go_anlegen(E_PO, "a")
        ohne_zweiten = self.go_hash()
        faellt = self.go_anlegen(E_PO, "b")
        self.assertNotEqual(self.go_hash(), ohne_zweiten)
        self.ok(self.mensch(aussen.ablehnen_mensch, "gruender", faellt, "Wird nicht gebraucht"))
        with kern.lesen() as db:
            self.assertEqual([s["kennung"] for s in planung.go_schritte(db, self.p)], [bleibt])
        self.assertEqual(self.go_hash(), ohne_zweiten)

    def test_negativ_beginnen_laesst_den_hash(self):
        kennung = self.go_anlegen(E_PO)
        vorher = self.go_hash()
        self.ok(self.mensch(aussen.beginnen_mensch, "gruender", kennung))
        self.assertEqual(self.zeile(kennung)["status"], "in_arbeit")
        self.assertEqual(self.go_hash(), vorher)

    def test_negativ_anderer_aussenschritt_laesst_den_hash(self):
        vorher = self.go_hash()
        self.ok(self.anlegen(E_PO, self.story, art="review"))
        self.assertEqual(self.go_hash(), vorher)


# --- S-711 (Z-38 A-k3, SV-17): Fortschreibung, Go vorab Option b, Widerruf durch den Architekten, k3-nachArchitekt ----------------------------------------

class S711Hilfe:
    """Hilfen der Klassen zu S-711, ohne eigene Tests. Eingeschaltet wird nur über den Weg des Gründers."""

    def schalten(self, schluessel, stand="an"):
        with self.als(None):
            return self.ok(planung.go_vorab_schalten_mensch("gruender", schluessel, stand, GRUND))["id"]

    def go_schalter(self, schluessel):
        with kern.lesen() as db:
            return planung.go_vorab_schalter(db, schluessel)

    def bindungen(self):
        with kern.lesen() as db:
            return planung.go_vorab_bindungen(db, self.p)

    def gilt_vorab(self):
        with kern.lesen() as db:
            return planung.go_vorab_gilt(db, self.p)

    def plan_hash_jetzt(self):
        with kern.lesen() as db:
            return planung.plan_hash(db, self.p)["sha256"]

    def go_hash_jetzt(self):
        with kern.lesen() as db:
            return planung.go_hash(db, self.p)

    def entschieden(self, art):
        return [e for e in self.kette() if e["art"] == art and e["ergebnis"] == "DECIDED"]

    def stab_vermerkt(self, kennung):
        with self.als(STAB):
            return aussen.go_pruefung_vermerken(kennung, "ok", "Seiten, Belege und Personen geprüft")

    def ablage_setzen(self):
        kern.konfiguration_setzen(**{aussen.ABLAGE_SCHLUESSEL: str(self.fremder_ordner())})

    def ablegen(self, kennung):
        with self.als(None):
            return aussen.ablegen_mensch("gruender", kennung)

    @contextlib.contextmanager
    def claude_sitzung(self):
        """Die Session des Architekten: Claude Code außerhalb der Firma (wie in test_s487_option_b)."""
        werte = {k: v for k, v in os.environ.items() if k not in ("COASE_AGENT", "COASE_RUN", "COASE_INSTANZ", "COASE_SITZUNG")}
        with mock.patch.dict(os.environ, {**werte, "CLAUDECODE": "1"}, clear=True), kern.im_kontext(None):
            yield


class S711Schalter(S711Hilfe, GoTest):
    """A3: drei Schalter des Gründers, ausgeliefert aus. Freigegebene Planung des Gründers, ohne Planprüfer (wie im Bestand)."""

    def test_schalter_aus_bleibt_aus(self):
        """Ohne Eintrag sind alle drei Schalter aus. Jeder Weg des Architekten zum Schalten (Chat, Dauerauftrag, Vollmacht, auch an der CLI) verweigert
        `nur_gruender_terminal`; Agenten der Firma, die Stab-Sitzung und das Sparring schalten nicht, ein Wert in der Konfiguration auch nicht. 0 Einträge in
        go_vorab_schalter. go_vorab_bindung geht ohne eingeschalteten Planprüfer nicht an (`planpruefer_aus`)."""
        for schluessel in planung.GO_VORAB_SCHALTER:
            self.assertIsNone(self.go_schalter(schluessel), schluessel)
        for schluessel in planung.GO_VORAB_SCHALTER:
            for art in ("chat", "dauerauftrag", "vollmacht"):
                with self.subTest(schluessel=schluessel, art=art), kern.im_kontext(architekt(art)):
                    self.nein(planung.go_vorab_schalten_mensch("gruender", schluessel, "an", GRUND), "nur_gruender_terminal")
            with self.claude_sitzung():
                text = pf.befehl("planung", "go-vorab-schalten", schluessel, "an", "--grund", GRUND, "--mensch", "gruender", "--als", "architekt",
                                 "--chat-klausel", "Schalte das Go vorab ein.", "--chat-zeit", kern.jetzt_iso(), "--chat-sitzung", "s-1")
            self.assertTrue(text.startswith("REFUSED nur_gruender_terminal"), text)
            for agent in (STAB, "unternehmensarchitekt", E_PO):
                with self.subTest(schluessel=schluessel, agent=agent), self.als(agent):
                    self.nein(planung.go_vorab_schalten_mensch("gruender", schluessel, "an", GRUND), "nur_mensch_im_eigenen_terminal")
            with self.als_sitzung(STAB), mock.patch.dict(os.environ, {"COASE_SITZUNG": "s-1"}):
                self.nein(planung.go_vorab_schalten_mensch("gruender", schluessel, "an", GRUND), "nur_mensch_im_eigenen_terminal")
            with self.als(None):
                self.nein(planung.go_vorab_schalten_mensch("sparring", schluessel, "an", GRUND), "nur_gruender")
        kern.konfiguration_setzen(**{schluessel: "an" for schluessel in planung.GO_VORAB_SCHALTER})
        for schluessel in planung.GO_VORAB_SCHALTER:
            self.assertIsNone(self.go_schalter(schluessel), schluessel)
        with self.als(None):
            self.nein(planung.go_vorab_schalten_mensch("gruender", planung.GO_VORAB_BINDUNG, "an", GRUND), "planpruefer_aus")
        with kern.lesen() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM go_vorab_schalter").fetchone()[0], 0)
        self.assertEqual(self.entschieden("planung.go_vorab_schalter"), [])

    def test_schalter_aus_bestand_unveraendert(self):
        """Ohne Einschalten verhält sich go_vorab_mensch wie im Bestand: ohne Prüfung, nach der Planfreigabe des Gründers, ein Eintrag je Planung ohne Bindung.
        Eine Änderung des Planinhalts lässt es gelten, der Stab beginnt darunter, Gruender nimmt es zurück."""
        self.assertIsNone(self.go_schalter(planung.GO_VORAB_BINDUNG))
        self.assertEqual(self.planung_von(self.story)["status"], "freigegeben")
        daten = self.ok(self.go_vorab())
        self.assertEqual(set(daten), {"id", "go_vorab", "hinweis"})
        (eintrag,) = self.entschieden("planung.go_vorab")
        self.assertEqual((eintrag["agent"], set(eintrag["daten"])), ("mensch:gruender", {"planung", "grund_sha256"}))
        self.assertEqual(self.bindungen(), [])
        with kern.transaktion() as db:
            db.execute("UPDATE eintraege SET braucht = 'anders' WHERE id = ?", (self.story,))
        self.assertTrue(self.gilt_vorab())
        kennung = self.ok(self.go_anlegen())["id"]
        self.assertEqual(self.ok(self.vermerk(kennung))["status"], "in_arbeit")
        self.ok(self.mensch(planung.go_vorab_widerrufen_mensch, "gruender", self.p, "zurück"))
        self.assertFalse(self.gilt_vorab())
        self.assertEqual(self.entschieden("planung.go_vorab_erloschen") + self.entschieden("planung.go_vorab_fortgeschrieben"), [])

    def test_widerruf_architekt_bei_schalter_aus_verweigert(self):
        """Ausgeliefert widerruft der Architekt weder ein Go vorab (`go_vorab_widerruf_architekt_aus`) noch ein einzelnes Go (`go_widerruf_architekt_aus`); der
        eine Schalter schaltet den anderen nicht ein. Das Go bleibt gültig."""
        self.ok(self.go_vorab())
        kennung = self.ok(self.go_anlegen())["id"]
        self.ok(self.vermerk(kennung))
        with kern.im_kontext(architekt("chat")):
            self.nein(planung.go_vorab_widerrufen_architekt(self.p, BEFUND), "go_vorab_widerruf_architekt_aus")
            self.nein(aussen.widerrufen_architekt(kennung, BEFUND), "go_widerruf_architekt_aus")
        self.assertEqual(self.gilt(kennung), (True, ""))
        self.schalten(planung.GO_VORAB_WIDERRUF_ARCHITEKT)
        with kern.im_kontext(architekt("chat")):
            self.nein(aussen.widerrufen_architekt(kennung, BEFUND), "go_widerruf_architekt_aus")
        self.schalten(planung.GO_VORAB_WIDERRUF_ARCHITEKT, "aus")
        with kern.im_kontext(architekt("chat")):
            self.nein(planung.go_vorab_widerrufen_architekt(self.p, BEFUND), "go_vorab_widerruf_architekt_aus")
        self.assertEqual(self.gilt(kennung), (True, ""))
        self.assertTrue(self.gilt_vorab())
        self.assertEqual(self.entschieden("planung.go_vorab_widerrufen") + self.entschieden("aussen.go_widerrufen"), [])

    def test_s711_gruender_schaltet_ein_und_aus(self):
        """Nur der Gründer im eigenen Terminal schaltet, mit Grund; der Grund steht nicht in der Kette. Ein unbekannter Schlüssel, ein anderer Stand und ein
        leerer Grund verweigern; ein Stand in der Tabelle, der nicht genau `an` ist, gilt als aus. Die CLI schaltet auf demselben Weg."""
        kennung = self.schalten(planung.GO_VORAB_WIDERRUF_ARCHITEKT)
        self.assertTrue(kennung.startswith("GS-"), kennung)
        self.assertEqual(self.go_schalter(planung.GO_VORAB_WIDERRUF_ARCHITEKT), kennung)
        self.assertIsNone(self.go_schalter(planung.GO_WIDERRUF_ARCHITEKT))
        eintrag = self.letzter("planung.go_vorab_schalter")
        self.assertEqual((eintrag["agent"], eintrag["daten"]["id"], eintrag["daten"]["schluessel"], eintrag["daten"]["stand"]),
                         ("mensch:gruender", kennung, planung.GO_VORAB_WIDERRUF_ARCHITEKT, "an"))
        self.assertNotIn(GRUND, json.dumps(eintrag["daten"], ensure_ascii=False))
        self.schalten(planung.GO_VORAB_WIDERRUF_ARCHITEKT, "aus")
        self.assertIsNone(self.go_schalter(planung.GO_VORAB_WIDERRUF_ARCHITEKT))
        with self.als(None):
            self.nein(planung.go_vorab_schalten_mensch("gruender", "go_alles", "an", GRUND), "schalter_unbekannt")
            self.nein(planung.go_vorab_schalten_mensch("gruender", planung.GO_WIDERRUF_ARCHITEKT, "ein", GRUND), "stand_ungueltig")
            for grund in ("", "  ", None):
                self.nein(planung.go_vorab_schalten_mensch("gruender", planung.GO_WIDERRUF_ARCHITEKT, "an", grund), "pflichtfeld_leer:grund")
        for stand in ("AN", "an ", ""):
            with self.subTest(stand=stand):
                with kern.transaktion() as db:
                    db.execute("INSERT INTO go_vorab_schalter (id, schluessel, stand, grund, mensch, ts) VALUES (?, ?, ?, 'g', 'gruender', ?)",
                               (f"GS-9{len(stand)}{stand.strip()}", planung.GO_WIDERRUF_ARCHITEKT, stand, kern.jetzt_iso()))
                self.assertIsNone(self.go_schalter(planung.GO_WIDERRUF_ARCHITEKT))
        with self.als(None):
            text = pf.befehl("planung", "go-vorab-schalten", planung.GO_WIDERRUF_ARCHITEKT, "an", "--grund", GRUND, "--mensch", "gruender")
        self.assertTrue(text.startswith("DECIDED"), text)
        self.assertIsNotNone(self.go_schalter(planung.GO_WIDERRUF_ARCHITEKT))


class S711Widerruf(S711Hilfe, GoTest):
    """(c) k3-Widerruf: Der Architekt widerruft bei einem Befund ein Go vorab oder ein einzelnes Go, danach verweigert ablegen am betroffenen Schritt. Beide
    Schalter schaltet nur die Fixture über den Weg des Gründers ein."""

    def setUp(self):
        super().setUp()
        self.schalten(planung.GO_VORAB_WIDERRUF_ARCHITEKT)
        self.schalten(planung.GO_WIDERRUF_ARCHITEKT)

    def test_widerruf_architekt_sperrt_ablegen(self):
        """Go vorab: Der Stab hat den Schritt begonnen, der Architekt widerruft das Go vorab, ablegen verweigert `go_widerrufen`. Einzelnes Go (von Gruender): der
        Architekt widerruft es, ablegen verweigert ebenso. Je Widerruf eine Nachricht an den Gründer und ein Eintrag mit Akteur Architekt."""
        self.ok(self.go_vorab())
        kennung = self.ok(self.go_anlegen())["id"]
        self.ok(self.vermerk(kennung))
        self.ablage()
        self.assertEqual(self.gilt(kennung), (True, ""))
        with kern.im_kontext(architekt("chat")):
            daten = self.ok(planung.go_vorab_widerrufen_architekt(self.p, BEFUND))
        self.assertEqual((daten["go_vorab"], daten["aussenschritte"]), ("widerrufen", [kennung]))
        zeile = self.zeile(kennung)
        self.assertEqual(zeile["go_widerruf_von"], "unternehmensarchitekt")
        self.assertEqual(self.gilt(kennung), (False, "go_widerrufen"))
        self.assertFalse(self.gilt_vorab())
        self.nein(self.ablegen(kennung), "go_widerrufen")
        eintrag = self.letzter("planung.go_vorab_widerrufen")
        self.assertEqual((eintrag["agent"], eintrag["fuer"], eintrag["daten"]["architekt"], eintrag["daten"]["aussenschritte"]),
                         ("unternehmensarchitekt", "mensch:gruender", True, [kennung]))
        self.assertNotIn(BEFUND, json.dumps(eintrag["daten"], ensure_ascii=False))
        self.assertIn(("unternehmensarchitekt", "gruender"), [(n["von"], n["an"]) for n in self.nachrichten(self.p)])
        zwei = self.ok(self.go_anlegen(zweck="Go für die Kontaktseite", paket=self.paket(self.story, "kontakt", "<h1>Kontakt</h1>\n")))["id"]
        self.go(zwei)
        self.assertEqual(self.gilt(zwei), (True, ""))
        with kern.im_kontext(architekt("chat")):
            self.ok(aussen.widerrufen_architekt(zwei, BEFUND))
        self.assertEqual(self.gilt(zwei), (False, "go_widerrufen"))
        self.nein(self.ablegen(zwei), "go_widerrufen")
        eintrag = self.letzter("aussen.go_widerrufen")
        self.assertEqual((eintrag["agent"], eintrag["daten"]["id"], eintrag["daten"]["go_von"], eintrag["daten"]["architekt"]),
                         ("unternehmensarchitekt", zwei, "gruender", True))
        self.assertIn(("unternehmensarchitekt", "gruender"), [(n["von"], n["an"]) for n in self.nachrichten(zwei)])

    def test_s711_widerruf_nur_architekt_mit_befund(self):
        """Stab, E-PO und T-PO widerrufen nicht; Gruender im eigenen Terminal nimmt mit seinem eigenen Weg zurück (`nur_architekt` hier). Kein Dauerauftrag und keine
        Vollmacht tragen den Widerruf. Ohne Befund verweigert. Danach gilt das Go weiter, und Gruender nimmt selbst zurück."""
        self.ok(self.go_vorab())
        kennung = self.ok(self.go_anlegen())["id"]
        self.ok(self.vermerk(kennung))
        for agent in (STAB, E_PO, "a1-po"):
            with self.subTest(agent=agent), self.als(agent):
                self.nein(planung.go_vorab_widerrufen_architekt(self.p, BEFUND), "nur_mensch_im_eigenen_terminal")
                self.nein(aussen.widerrufen_architekt(kennung, BEFUND), "nur_mensch_im_eigenen_terminal")
        with self.als(None):
            self.nein(planung.go_vorab_widerrufen_architekt(self.p, BEFUND), "nur_architekt")
            self.nein(aussen.widerrufen_architekt(kennung, BEFUND), "nur_architekt")
        for art in ("dauerauftrag", "vollmacht"):
            with self.subTest(art=art), kern.im_kontext(architekt(art)):
                self.nein(planung.go_vorab_widerrufen_architekt(self.p, BEFUND), "grundlage_unzulaessig")
                self.nein(aussen.widerrufen_architekt(kennung, BEFUND), "grundlage_unzulaessig")
        for befund in ("", "   ", None):
            with self.subTest(befund=befund), kern.im_kontext(architekt("chat")):
                self.nein(planung.go_vorab_widerrufen_architekt(self.p, befund), "pflichtfeld_leer:befund")
                self.nein(aussen.widerrufen_architekt(kennung, befund), "pflichtfeld_leer:befund")
        self.assertEqual(self.gilt(kennung), (True, ""))
        self.assertTrue(self.gilt_vorab())
        self.assertEqual(self.entschieden("planung.go_vorab_widerrufen") + self.entschieden("aussen.go_widerrufen"), [])
        self.ok(self.mensch(planung.go_vorab_widerrufen_mensch, "gruender", self.p, "selbst"))
        self.assertEqual(self.gilt(kennung), (False, "go_widerrufen"))

    def test_s711_befund_5_gruender_schaltet_widerruf_architekt_aus(self):
        """Nachbesserung 2, Befund 5 (k11-33 Nr. 14): Der Gründer nimmt den Widerruf durch den Architekten zurück, indem er beide Schalter ausschaltet; danach
        verweigert der Architekt jeden Widerruf (`go_vorab_widerruf_architekt_aus`, `go_widerruf_architekt_aus`), und das Go bleibt gültig. Gegenprobe:
        wieder eingeschaltet, widerruft er das einzelne Go. Rot am alten Stand: Kein Eintrag nannte k11-33 Nr. 14."""
        self.ok(self.go_vorab())
        kennung = self.ok(self.go_anlegen())["id"]
        self.ok(self.vermerk(kennung))
        self.schalten(planung.GO_VORAB_WIDERRUF_ARCHITEKT, "aus")
        self.schalten(planung.GO_WIDERRUF_ARCHITEKT, "aus")
        with kern.im_kontext(architekt("chat")):
            self.nein(planung.go_vorab_widerrufen_architekt(self.p, BEFUND), "go_vorab_widerruf_architekt_aus")
            self.nein(aussen.widerrufen_architekt(kennung, BEFUND), "go_widerruf_architekt_aus")
        self.assertEqual(self.gilt(kennung), (True, ""))
        self.assertTrue(self.gilt_vorab())
        self.assertEqual(self.entschieden("planung.go_vorab_widerrufen") + self.entschieden("aussen.go_widerrufen"), [])
        self.schalten(planung.GO_WIDERRUF_ARCHITEKT)
        with kern.im_kontext(architekt("chat")):
            self.ok(aussen.widerrufen_architekt(kennung, BEFUND))
        self.assertEqual(self.gilt(kennung), (False, "go_widerrufen"))


class S711Bindung(S711Hilfe, pf.Aufbau, AussenTest):
    """(b) Option b, Aufbau ohne eigene Tests: Planung mit einem go-Schritt des E-PO (vor dem Antrag), Planantrag, B, Prüfer mit Identität und bestandener
    blinder Prüfung. Der Planprüfer gilt (Fixture der Vorgänger), der Schalter go_vorab_bindung ist über den Weg des Gründers an (`BINDUNG_EIN`)."""
    BINDUNG_EIN = True

    def setUp(self):
        super().setUp()
        self.go_a = self.go_schritt("a")
        self.antrag = self.ok(self.beantragen())["id"]
        self.sql("INSERT INTO planpruefer_identitaeten (agent, erteilt) VALUES (?, ?)", PRUEFER, kern.jetzt_iso())
        self.ok(self.bericht())
        if self.BINDUNG_EIN:
            self.schalten(planung.GO_VORAB_BINDUNG)

    def go_schritt(self, name):
        quelle = self.paket(self.story, name, f"<h1>Seite {name}</h1>\n")
        return self.ok(self.anlegen(E_PO, self.story, zweck=f"Go für die Seite {name}", art="go", erwartet="Ja oder Nein mit Befund", paket=quelle))["id"]

    def bericht(self, urteil="bestanden", befunde=()):
        with kern.lesen() as db:
            paket = planung.eingabepaket(db, self.p)
        with self.als(PRUEFER):
            return planpruefung.pruefung_abgeben(self.p, planpruefer.eingabe_sha256(paket),
                                                 {"planung": self.p, "plan_hash": paket["plan_hash"], "urteil": urteil, "befunde": list(befunde)})

    def go_vorab(self, grund="Vorab nach bestandener blinder Prüfung"):
        with self.als(None):
            return planung.go_vorab_mensch("gruender", self.p, grund)


class S711OptionB(S711Bindung):
    def test_s711_go_vorab_bindet_an_den_geprueften_plan_hash(self):
        """(b): Nach bestandener Prüfung und vor der Planfreigabe setzt der Gründer das Go vorab; es bindet an den sha256 des geprüften Planinhalts und den
        go-Hash. Der Stab beginnt darunter einen go-Schritt."""
        with kern.lesen() as db:
            geprueft = planpruefung.letzte_pruefung(db, self.p)["plan_hash"]
        daten = self.ok(self.go_vorab())
        (bindung,) = self.bindungen()
        self.assertEqual((bindung["stand"], bindung["plan_hash"], bindung["go_hash"], bindung["gesetzt_von"]), ("gilt", geprueft, self.go_hash_jetzt(), "gruender"))
        self.assertEqual((daten["bindungen"], daten["plan_hash"], daten["offen"]), ([bindung["id"]], geprueft, [self.go_a]))
        self.assertTrue(self.gilt_vorab())
        self.ok(self.erteilen(self.antrag))
        self.assertTrue(self.gilt_vorab())
        self.assertEqual(self.ok(self.stab_vermerkt(self.go_a))["status"], "in_arbeit")

    def test_s711_go_vorab_nur_nach_bestandener_pruefung(self):
        """(b): ohne Prüfbericht zum Plan-Hash von jetzt `pruefung_fehlt`, mit nicht bestandenem `pruefung_nicht_bestanden`; keine Bindung."""
        self.sql("DELETE FROM planpruefungen")
        self.nein(self.go_vorab(), "pruefung_fehlt")
        self.ok(self.bericht("nicht_bestanden", [pf.befund()]))
        self.nein(self.go_vorab(), "pruefung_nicht_bestanden")
        self.assertEqual((self.bindungen(), self.entschieden("planung.go_vorab")), ([], []))
        self.assertFalse(self.gilt_vorab())

    def test_erloeschen_bei_hash_ungleich(self):
        """(b): Ändert sich der Planinhalt ohne Fortschreibung, gilt das Go vorab nicht mehr; der Impuls, der die Änderung zurückgibt, setzt die Bindung auf
        erloschen, und seine Antwort nennt das Erlöschen mit dem neuen Plan-Hash. Kette `planung.go_vorab_erloschen` mit Plan-Hash alt und neu, Akteur Plattform."""
        self.ok(self.go_vorab())
        (bindung,) = self.bindungen()
        alt = bindung["plan_hash"]
        self.assertEqual(alt, self.plan_hash_jetzt())
        self.sql("UPDATE eintraege SET braucht = 'anders' WHERE id = ?", self.story)
        self.assertNotEqual(self.plan_hash_jetzt(), alt)
        self.assertFalse(self.gilt_vorab())
        with self.als(None):
            daten = self.ok(freigabe.ablehnen(self.antrag, "gruender", "Der Plan ist geändert", "schnitt"))
        neu = self.plan_hash_jetzt()
        self.assertEqual(daten["go_vorab_erloschen"], [bindung["id"]])
        self.assertIn("Das Go vorab ist erloschen", daten["hinweis"])
        self.assertIn(neu, daten["hinweis"])
        eintrag = self.letzter("planung.go_vorab_erloschen")
        self.assertEqual((eintrag["agent"], eintrag["art_akteur"]), ("planung", "plattform"))
        self.assertEqual((eintrag["daten"]["bindungen"], eintrag["daten"]["plan_hash_alt"], eintrag["daten"]["plan_hash_neu"]), ([bindung["id"]], alt, neu))
        (bindung,) = self.bindungen()
        self.assertEqual((bindung["stand"], bindung["erloschen_grund"]), ("erloschen", "plan_hash_ungleich"))
        self.assertFalse(self.gilt_vorab())

    def test_impuls_ohne_k6_erlischt(self):
        """(b): Ein Impuls (Ablehnen mit Art schnitt, Antwort der Einheit) ändert den Planinhalt ohne Fortschreibung nach k6: Das Go vorab erlischt genau einmal,
        es gibt keine Fortschreibung, und der Stab beginnt darunter keinen go-Schritt."""
        self.ok(self.go_vorab())
        (bindung,) = self.bindungen()
        with self.als(None):
            abgelehnt = self.ok(freigabe.ablehnen(self.antrag, "gruender", "Bitte schärfer schneiden", "schnitt"))
        self.sql("UPDATE eintraege SET braucht = 'anders' WHERE id = ?", self.story)
        with kern.lesen() as db:
            (impuls,) = [im["id"] for im in planung._impulse_offen(db, self.p)]
        with self.als(E_PO):
            beantwortet = self.ok(planung.impuls_beantworten(impuls, "nicht_betroffen", "Die Einheit trägt hier nichts bei"))
        erloschen = self.entschieden("planung.go_vorab_erloschen")
        self.assertEqual(len(erloschen), 1, erloschen)
        self.assertEqual(erloschen[0]["daten"]["bindungen"], [bindung["id"]])
        self.assertIn(bindung["id"], [*abgelehnt.get("go_vorab_erloschen", []), *beantwortet.get("go_vorab_erloschen", [])])
        self.assertEqual(self.bindungen()[0]["stand"], "erloschen")
        self.assertFalse(self.gilt_vorab())
        self.assertEqual(self.entschieden("planung.go_vorab_fortgeschrieben"), [])
        self.nein(self.stab_vermerkt(self.go_a), "go_vorab_fehlt")

    def test_go_schritt_ausserhalb_gebundenem_planinhalt_kein_go_vorab(self):
        """(b): Ein go-Schritt, der nach dem Go vorab dazukommt, liegt außerhalb des gebundenen Planinhalts: Unter dem Go vorab beginnt der Stab keinen Schritt
        mehr, der Weg des Architekten nie (`nur_gruender_terminal`); das Go gibt Gruender selbst im Terminal."""
        self.ok(self.go_vorab())
        self.ok(self.erteilen(self.antrag))
        self.assertTrue(self.gilt_vorab())
        neu = self.go_schritt("b")
        self.assertFalse(self.gilt_vorab())
        self.nein(self.stab_vermerkt(neu), "go_vorab_fehlt")
        self.nein(self.stab_vermerkt(self.go_a), "go_vorab_fehlt")
        with kern.im_kontext(architekt("chat")):
            self.nein(aussen.beginnen_mensch("gruender", neu), "nur_gruender_terminal")
        self.assertEqual(self.zeile(neu)["status"], "anfrage")
        self.assertEqual(self.ok(self.mensch(aussen.beginnen_mensch, "gruender", neu))["go"]["von"], "gruender")

    def test_als_architekt_nur_gruender_terminal(self):
        """Negativfall: Auf dem Weg des Architekten (Chat, Dauerauftrag, CLI mit Gruenders Wort) setzt niemand ein Go vorab: `nur_gruender_terminal`, 0 Einträge
        planung.go_vorab."""
        for art in ("chat", "dauerauftrag"):
            with self.subTest(art=art), kern.im_kontext(architekt(art)):
                self.nein(planung.go_vorab_mensch("gruender", self.p, "Vorab"), "nur_gruender_terminal")
        with self.claude_sitzung():
            text = pf.befehl("planung", "go-vorab", self.p, "--grund", "Vorab", "--mensch", "gruender", "--als", "architekt", "--chat-klausel", "Setz das Go vorab.",
                             "--chat-zeit", kern.jetzt_iso(), "--chat-sitzung", "s-1")
        self.assertTrue(text.startswith("REFUSED nur_gruender_terminal"), text)
        self.assertEqual((self.entschieden("planung.go_vorab"), self.bindungen()), ([], []))
        self.assertFalse(self.gilt_vorab())

    def test_kein_go_schritt_beginnen_ohne_gueltiges_go_vorab(self):
        """Negativfall: Ohne Go vorab, nach einer Planfreigabe des Gründers (dann ist es zu spät: `planfreigabe_schon_erteilt`) und mit einem Go vorab aus dem
        Bestand ohne Bindung beginnt der Stab keinen go-Schritt (`go_vorab_fehlt`)."""
        self.nein(self.stab_vermerkt(self.go_a), "go_vorab_fehlt")
        self.ok(self.erteilen(self.antrag))
        self.nein(self.go_vorab(), "planfreigabe_schon_erteilt")
        self.nein(self.stab_vermerkt(self.go_a), "go_vorab_fehlt")
        self.sql("UPDATE planungen SET go_vorab = 'erteilt', go_vorab_von = 'gruender' WHERE id = ?", self.p)
        self.assertFalse(self.gilt_vorab())
        self.nein(self.stab_vermerkt(self.go_a), "go_vorab_fehlt")
        self.assertEqual(self.zeile(self.go_a)["status"], "anfrage")
        self.assertEqual(self.bindungen(), [])

    def test_go_nicht_aus_organisation(self):
        """Negativfall: Auch unter einem gebundenen Go vorab kein Go für ein Paket aus dem Produkt organisation, weder vom Stab noch von Gruender."""
        self.ok(self.go_vorab())
        self.ok(self.erteilen(self.antrag))
        self.assertTrue(self.gilt_vorab())
        modell = json.loads(kern.modell_pfad().read_text(encoding="utf-8"))  # A1 nennt organisation: Die Quellprüfung allein ließe das Paket zu
        next(t for t in modell["teams"] if t["id"] == "A1")["produkte"] = ["web", "organisation"]
        kern.modell_pfad().write_text(json.dumps(modell), encoding="utf-8")
        self.sql("UPDATE aussenschritte SET paket = ? WHERE id = ?", f"werkstatt/{self.story}/organisation/seiten", self.go_a)
        self.assertEqual(self.nein(self.stab_vermerkt(self.go_a), "go_nicht_aus_organisation")["daten"]["quelle"], "paket")
        self.nein(self.mensch(aussen.beginnen_mensch, "gruender", self.go_a), "go_nicht_aus_organisation")
        self.assertEqual(self.zeile(self.go_a)["status"], "anfrage")

    def test_s711_befund_4_bestand_ohne_bindung_gilt_bei_schalter_an_nicht(self):
        """Nachbesserung 2, Befund 4 (A4, fail-closed): Eine Planung aus dem Bestand (planungen.planpruefung alt, der Planprüfer gilt für sie nicht) mit einem
        Go vorab aus der Spalte ohne Bindung: Bei Schalter go_vorab_bindung an gilt es nicht, und der Stab beginnt darunter nichts (`go_vorab_fehlt`). Ein neues
        Go vorab ohne Prüfung verweigert `pruefung_fehlt`, statt einen Eintrag ohne Wirkung zu schreiben. Gegenprobe: Schalter aus, es gilt wie im Bestand. Rot
        am alten Stand: Dort galt es ohne Bindung und ohne Plan-Hash."""
        self.sql("UPDATE planungen SET planpruefung = 'alt' WHERE id = ?", self.p)
        with kern.lesen() as db:
            self.assertFalse(planpruefung.gilt(db, self.p))
            self.assertFalse(planung.bindung_gilt(db, self.p))
            vorher = db.execute("SELECT go_vorab FROM planungen WHERE id = ?", (self.p,)).fetchone()[0]
        self.assertIsNotNone(self.go_schalter(planung.GO_VORAB_BINDUNG))
        self.sql("UPDATE planungen SET go_vorab = 'erteilt', go_vorab_von = 'gruender', go_vorab_ts = ? WHERE id = ?", kern.jetzt_iso(), self.p)
        self.assertFalse(self.gilt_vorab())
        self.nein(self.stab_vermerkt(self.go_a), "go_vorab_fehlt")
        self.assertEqual(self.zeile(self.go_a)["status"], "anfrage")
        self.sql("UPDATE planungen SET go_vorab = ? WHERE id = ?", vorher, self.p)
        self.assertEqual(self.nein(self.go_vorab(), "pruefung_fehlt")["daten"]["planpruefer"], "gilt_nicht")
        self.assertEqual((self.entschieden("planung.go_vorab"), self.bindungen()), ([], []))
        self.schalten(planung.GO_VORAB_BINDUNG, "aus")
        self.ok(self.go_vorab())
        self.assertTrue(self.gilt_vorab())
        self.assertEqual(self.bindungen(), [])


class S711SchalterAusMitPlanpruefer(S711Bindung):
    """Nachbesserung 2, Befund 2: „aus bleibt aus“ in der Lage, in der der Schalter entscheidet: Der Planprüfer gilt für die Planung (Fixture der Vorgänger),
    der Schalter go_vorab_bindung bleibt aus."""
    BINDUNG_EIN = False

    def test_s711_befund_2_schalter_aus_bei_geltendem_planpruefer_bestand(self):
        """Mit geltendem Planprüfer und Schalter aus verhält sich go_vorab_mensch wie im Bestand: nach der Planfreigabe des Gründers und ohne Prüfbericht zum
        Plan-Hash ein Eintrag je Planung ohne Bindung; eine Änderung des Planinhalts lässt es gelten, der Stab beginnt darunter. Wird rot, wenn `bindung_gilt`
        den Schalter nicht mehr abfragt (dann verweigerte das Go vorab `planfreigabe_schon_erteilt`)."""
        with kern.lesen() as db:
            self.assertTrue(planpruefung.gilt(db, self.p))
            self.assertFalse(planung.bindung_gilt(db, self.p))
        self.assertIsNone(self.go_schalter(planung.GO_VORAB_BINDUNG))
        self.ok(self.erteilen(self.antrag))
        self.sql("DELETE FROM planpruefungen")
        daten = self.ok(self.go_vorab())
        self.assertEqual((set(daten), daten["offen"]), ({"id", "go_vorab", "offen", "hinweis"}, [self.go_a]))
        (eintrag,) = self.entschieden("planung.go_vorab")
        self.assertEqual((eintrag["agent"], set(eintrag["daten"])), ("mensch:gruender", {"planung", "grund_sha256", "offen"}))
        self.assertEqual(self.bindungen(), [])
        self.sql("UPDATE eintraege SET braucht = 'anders' WHERE id = ?", self.story)
        self.assertTrue(self.gilt_vorab())
        self.assertEqual(self.ok(self.stab_vermerkt(self.go_a))["status"], "in_arbeit")
        self.assertEqual(self.entschieden("planung.go_vorab_erloschen") + self.entschieden("planung.go_vorab_fortgeschrieben"), [])


class S711Fortschreibung(S711Bindung):
    """(a): Go vorab gebunden, Planfreigabe durch den Gründer, dann Ersetzen oder Schärfen nach k6 (S-691) bzw. Zwischenfreigabe (S-692) durch den Architekten
    mit Prüfbericht. Die Schalter von S-691 und S-692 schaltet der Test über den Weg des Gründers ein."""

    def setUp(self):
        super().setUp()
        self.ok(self.go_vorab())
        self.ok(self.erteilen(self.antrag))

    def k6_ein(self):
        with self.als(None):
            return self.ok(planpruefung.k6_einschalten_mensch("gruender", GRUND))["id"]

    def zwischen_ein(self):
        with self.als(None):
            return self.ok(planpruefung.zwischen_einschalten_mensch("gruender", GRUND))["id"]

    def k6_antrag(self):
        with self.als("a1-po"):
            return self.ok(backlog.kriterium_aendern_beantragen(self.alt, "s1", SCHAERFEN, "urteil", "Die Messung fehlte"))

    def zustimmen(self, antrag):
        with self.als(E_PO):
            return backlog.kriterium_zustimmen(antrag)

    def stand(self, antrag):
        with kern.transaktion() as db:
            return planpruefung.stand_nach_aenderung(db, backlog._antrag(db, antrag))

    def k6_bericht(self, antrag):
        paket = self.stand(antrag)["paket"]
        with self.als(PRUEFER):
            return planpruefung.pruefung_kriterium_abgeben(antrag, planpruefer.eingabe_sha256(paket),
                                                           {"planung": self.p, "plan_hash": paket["plan_hash"], "urteil": "bestanden", "befunde": []})

    def architekt_erteilt(self, kennung):
        with kern.im_kontext(architekt("chat")):
            return freigabe.erteilen(kennung, "gruender")

    def k6_durch(self):
        """Antrag, Zustimmung des E-PO, Prüfbericht zum Plan-Hash nach der Änderung, Erteilung des Architekten. Liefert (Antrag, Freigabe, Plan-Hash nachher)."""
        kennung = self.k6_antrag()["id"]
        freigabe_id = self.ok(self.zustimmen(kennung))["freigabe"]
        self.ok(self.k6_bericht(kennung))
        nachher = self.stand(kennung)["nachher"]
        self.ok(self.architekt_erteilt(freigabe_id))
        return kennung, freigabe_id, nachher

    def fortschreibungen(self):
        with kern.lesen() as db:
            return [dict(z) for z in db.execute("SELECT * FROM planfreigabe_fortschreibungen ORDER BY rowid")]

    def von_hand(self, k6):
        with kern.transaktion() as db:
            return planung._go_vorab_fortschreiben(db, k6)

    def test_go_vorab_fortgeschrieben_bei_gleichem_go_hash(self):
        """(a): Schärfen eines Story-Kriteriums nach k6 schreibt die Planfreigabe fort; bei gleichem go-Hash übernimmt das Go vorab den neuen Plan-Hash. Kette
        `planung.go_vorab_fortgeschrieben` mit Plan-Hash alt und neu, go-Hash und Grundlage (Kennung der Bindung), Akteur Plattform. Der Stab beginnt danach."""
        self.k6_ein()
        (alt,) = self.bindungen()
        vorher, go = self.plan_hash_jetzt(), self.go_hash_jetzt()
        self.assertEqual(alt["plan_hash"], vorher)
        _, _, nachher = self.k6_durch()
        self.assertEqual(self.plan_hash_jetzt(), nachher)
        self.assertNotEqual(nachher, vorher)
        (pfs,) = self.fortschreibungen()
        (neu,) = self.bindungen()
        self.assertEqual((neu["id"], neu["stand"], neu["plan_hash"], neu["go_hash"], neu["fortgeschrieben_von"]), (alt["id"], "gilt", nachher, go, pfs["id"]))
        (eintrag,) = self.entschieden("planung.go_vorab_fortgeschrieben")
        self.assertEqual((eintrag["agent"], eintrag["art_akteur"]), ("planung", "plattform"))
        self.assertEqual({k: eintrag["daten"][k] for k in ("planung", "ziel", "einheit", "plan_hash_alt", "plan_hash_neu", "go_hash", "grundlage", "fortschreibung")},
                         {"planung": self.p, "ziel": alt["ziel"], "einheit": alt["einheit"], "plan_hash_alt": vorher, "plan_hash_neu": nachher, "go_hash": go,
                          "grundlage": alt["id"], "fortschreibung": pfs["id"]})
        self.assertTrue(self.gilt_vorab())
        self.assertEqual(self.ok(self.stab_vermerkt(self.go_a))["status"], "in_arbeit")
        self.assertEqual(self.entschieden("planung.go_vorab_erloschen"), [])

    def test_go_vorab_fortgeschrieben_nach_freigabe_art_kriterium(self):
        """(a): Die Zwischenfreigabe der Art kriterium durch den Architekten (S-692) schreibt die Planfreigabe fort, und das Go vorab folgt bei gleichem go-Hash."""
        self.zwischen_ein()
        self.k6_ein()
        (alt,) = self.bindungen()
        _, freigabe_id, nachher = self.k6_durch()
        erteilung = [e for e in self.entschieden("freigabe.erteilen") if e["daten"].get("id") == freigabe_id][-1]
        self.assertEqual((erteilung["agent"], erteilung["daten"]["zwischenfreigabe"]), ("unternehmensarchitekt", "architekt"))
        (pfs,) = self.fortschreibungen()
        self.assertEqual(pfs["freigabe"], freigabe_id)
        (neu,) = self.bindungen()
        self.assertEqual((neu["stand"], neu["plan_hash"], neu["fortgeschrieben_von"]), ("gilt", nachher, pfs["id"]))
        (eintrag,) = self.entschieden("planung.go_vorab_fortgeschrieben")
        self.assertEqual((eintrag["daten"]["grundlage"], eintrag["daten"]["fortschreibung"], eintrag["daten"]["plan_hash_alt"]),
                         (alt["id"], pfs["id"], alt["plan_hash"]))
        self.assertTrue(self.gilt_vorab())

    def test_go_vorab_erlischt_bei_geaendertem_go_schritt(self):
        """(a): Kommt nach dem Go vorab ein go-Schritt dazu, ändert sich der go-Hash: Die Fortschreibung nach k6 übernimmt den Plan-Hash nicht, die Bindung
        erlischt (go_hash_ungleich), und der Stab beginnt darunter nichts."""
        self.k6_ein()
        (alt,) = self.bindungen()
        self.go_schritt("b")
        self.assertNotEqual(self.go_hash_jetzt(), alt["go_hash"])
        self.assertFalse(self.gilt_vorab())
        self.k6_durch()
        (pfs,) = self.fortschreibungen()
        self.assertEqual(self.entschieden("planung.go_vorab_fortgeschrieben"), [])
        (bindung,) = self.bindungen()
        self.assertEqual((bindung["stand"], bindung["erloschen_grund"], bindung["plan_hash"]), ("erloschen", "go_hash_ungleich", alt["plan_hash"]))
        eintrag = self.letzter("planung.go_vorab_erloschen")
        self.assertEqual((eintrag["agent"], eintrag["daten"]["go_hash_alt"], eintrag["daten"]["go_hash_neu"], eintrag["daten"]["anlass"]),
                         ("planung", alt["go_hash"], self.go_hash_jetzt(), pfs["id"]))
        self.assertFalse(self.gilt_vorab())
        self.nein(self.stab_vermerkt(self.go_a), "go_vorab_fehlt")

    def test_widerruf_go_vorab_fortgeschrieben_sperrt_ablegen(self):
        """(c) nach (a): Der Architekt widerruft das fortgeschriebene Go vorab bei einem Befund; ablegen am begonnenen Schritt verweigert `go_widerrufen`."""
        self.k6_ein()
        self.schalten(planung.GO_VORAB_WIDERRUF_ARCHITEKT)
        self.k6_durch()
        self.assertEqual(len(self.entschieden("planung.go_vorab_fortgeschrieben")), 1)
        self.ok(self.stab_vermerkt(self.go_a))
        self.ablage_setzen()
        with kern.im_kontext(architekt("chat")):
            daten = self.ok(planung.go_vorab_widerrufen_architekt(self.p, BEFUND))
        self.assertEqual(daten["aussenschritte"], [self.go_a])
        self.nein(self.ablegen(self.go_a), "go_widerrufen")
        (bindung,) = self.bindungen()
        self.assertEqual((bindung["stand"], bindung["widerruf_von"]), ("widerrufen", "unternehmensarchitekt"))
        self.assertFalse(self.gilt_vorab())

    def test_fortschreibung_von_hand_verweigert(self):
        """Negativfall: Die Fortschreibung des Go vorab löst kein Agent von Hand aus, weder auf dem Weg des Architekten noch als Stab: eine erfundene Fortschreibung
        `fortschreibung_unbekannt`, eine schon übernommene `fortschreibung_verbraucht`. Es gibt dafür keinen Befehl, kein Werkzeug und keine Handlung eines
        Dauerauftrags."""
        self.k6_ein()
        self.k6_durch()
        (pfs,) = self.fortschreibungen()
        vorher = self.entschieden("planung.go_vorab_fortgeschrieben")
        self.assertEqual(len(vorher), 1)
        faelle = (({"fortschreibung": "PFS-999", "plan_hash_vorher": pfs["plan_hash_neu"]}, "fortschreibung_unbekannt"), (None, "fortschreibung_unbekannt"),
                  ({"fortschreibung": pfs["id"], "plan_hash_vorher": pfs["plan_hash_alt"]}, "fortschreibung_verbraucht"))
        for art in ("chat", "dauerauftrag"):
            for k6, grund in faelle:
                with self.subTest(art=art, grund=grund), kern.im_kontext(architekt(art)):
                    self.verweigert(grund, lambda k6=k6: self.von_hand(k6))
        for k6, grund in faelle:
            with self.subTest(agent=STAB, grund=grund), self.als(STAB):
                self.verweigert(grund, lambda k6=k6: self.von_hand(k6))
        self.assertEqual(self.entschieden("planung.go_vorab_fortgeschrieben"), vorher)
        (bindung,) = self.bindungen()
        self.assertEqual(bindung["fortgeschrieben_von"], pfs["id"])
        self.assertEqual([h for h in _handlungen() if "fortschreib" in h], [])
        self.assertFalse(hasattr(planung, "go_vorab_fortschreiben"))
        self.assertEqual([f.__name__ for f in planung.WERKZEUGE if "fortschreib" in f.__name__], [])
        self.assertEqual([h for h in dauerauftrag.HANDLUNGEN if "fortschreib" in h], [])

    def test_s711_befund_3_fortschreibung_folgt_der_zeile_nicht_dem_aufrufer(self):
        """Nachbesserung 2, Befund 3: Eine noch nicht verbrauchte Fortschreibung, deren Plan-Hash alt nicht der der Bindung ist, übernimmt keine Bindung, auch
        wenn der Aufrufer als plan_hash_vorher den Hash der Bindung nennt; eine aktuelle Bindung erlischt daran auch nicht. Rot am alten Stand: Dort entschied
        die Angabe des Aufrufers, und die Bindung wurde mit Eintrag planung.go_vorab_fortgeschrieben übernommen."""
        self.k6_ein()
        self.k6_durch()
        (pfs,) = self.fortschreibungen()
        (bindung,) = self.bindungen()
        self.assertEqual((bindung["plan_hash"], bindung["fortgeschrieben_von"]), (pfs["plan_hash_neu"], pfs["id"]))
        vorher = self.entschieden("planung.go_vorab_fortgeschrieben")
        fremd = {**pfs, "id": "PFS-900", "plan_hash_alt": "f" * 64}
        with kern.transaktion() as db:
            db.execute(f"INSERT INTO planfreigabe_fortschreibungen ({', '.join(fremd)}) VALUES ({', '.join('?' * len(fremd))})", tuple(fremd.values()))
        for angabe in (bindung["plan_hash"], "f" * 64):
            with self.subTest(angabe=angabe), self.als(STAB):
                self.assertEqual(self.von_hand({"fortschreibung": "PFS-900", "plan_hash_vorher": angabe}), [])
        self.assertEqual(self.entschieden("planung.go_vorab_fortgeschrieben"), vorher)
        self.assertEqual(self.entschieden("planung.go_vorab_erloschen"), [])
        (nachher,) = self.bindungen()
        self.assertEqual((nachher["stand"], nachher["plan_hash"], nachher["fortgeschrieben_von"]), ("gilt", pfs["plan_hash_neu"], pfs["id"]))
        self.assertTrue(self.gilt_vorab())

    def test_s711_befund_5_gruender_nimmt_fortschreibung_zurueck(self):
        """Nachbesserung 2, Befund 5 (k11-33 Nr. 7): Der Gründer nimmt das fortgeschriebene Go vorab im eigenen Terminal zurück; danach verweigert ablegen am
        Schritt, den der Stab darunter begonnen hat (`go_widerrufen`), und die Bindung ist widerrufen. Rot am alten Stand: Kein Eintrag nannte k11-33 Nr. 7."""
        self.k6_ein()
        self.k6_durch()
        self.assertEqual(len(self.entschieden("planung.go_vorab_fortgeschrieben")), 1)
        self.ok(self.stab_vermerkt(self.go_a))
        self.ablage_setzen()
        self.ok(self.mensch(planung.go_vorab_widerrufen_mensch, "gruender", self.p, "zurück"))
        self.nein(self.ablegen(self.go_a), "go_widerrufen")
        (bindung,) = self.bindungen()
        self.assertEqual((bindung["stand"], bindung["widerruf_von"]), ("widerrufen", "gruender"))
        self.assertFalse(self.gilt_vorab())


class S711Nachbesserung(S711Bindung):
    """Nachbesserung zu S-711 nach der blinden Prüfung. Befund 1: Ein erloschenes Go vorab lebt nicht wieder auf, wenn die Bindung danach nicht mehr gilt
    (Planprüfer aus, etwa weil der Probelauf nicht mehr gilt, oder Schalter aus). Befund 2: Schnitt, Nachplanung und Impuls des Gründers lassen das gebundene
    Go vorab erlöschen, und die Antwort des auslösenden Aufrufs sagt das."""

    def setUp(self):
        super().setUp()
        self.ok(self.go_vorab())
        (self.bindung,) = self.bindungen()
        self.assertEqual(self.bindung["stand"], "gilt")

    def planpruefer_aus(self):
        """Der Planprüfer gilt nicht mehr, wie wenn der Probelauf nicht mehr gilt (S-1676: `planpruefung.eingeschaltet` hängt an `probelauf_hindernis`)."""
        return mock.patch.object(planpruefung, "eingeschaltet", lambda db: False)

    def gilt_neu(self):
        with kern.lesen() as db:
            return planung.go_vorab_gilt(db, self.p, neu=True)

    def erloschen_gesagt(self, daten):
        """Die Antwort nennt das Erlöschen mit dem neuen Plan-Hash; die Bindung ist erloschen, genau ein Eintrag `planung.go_vorab_erloschen`, Akteur Plattform."""
        jetzt = self.plan_hash_jetzt()
        self.assertNotEqual(jetzt, self.bindung["plan_hash"])
        self.assertEqual(daten["go_vorab_erloschen"], [self.bindung["id"]], daten)
        self.assertIn("Das Go vorab ist erloschen", daten["hinweis"])
        self.assertIn(jetzt, daten["hinweis"])
        (bindung,) = self.bindungen()
        self.assertEqual((bindung["stand"], bindung["erloschen_grund"]), ("erloschen", "plan_hash_ungleich"))
        (eintrag,) = self.entschieden("planung.go_vorab_erloschen")
        self.assertEqual((eintrag["agent"], eintrag["art_akteur"], eintrag["daten"]["bindungen"], eintrag["daten"]["plan_hash_neu"]),
                         ("planung", "plattform", [self.bindung["id"]], jetzt))
        self.assertFalse(self.gilt_vorab())

    def test_s711_befund_1_erloschenes_go_vorab_lebt_nicht_wieder_auf(self):
        """Befund 1: Das Go vorab ist nach einem Impuls erloschen. Danach gilt der Planprüfer nicht mehr bzw. der Gründer schaltet go_vorab_bindung aus: Es
        gilt weiter nicht, und der Stab beginnt darunter keinen go-Schritt (`go_vorab_fehlt`). Am alten Stand galt es dann wieder aus der Spalte."""
        self.sql("UPDATE eintraege SET braucht = 'anders' WHERE id = ?", self.story)
        with self.als(None):
            daten = self.ok(freigabe.ablehnen(self.antrag, "gruender", "Der Plan ist geändert", "schnitt"))
        self.assertEqual(daten["go_vorab_erloschen"], [self.bindung["id"]])
        self.assertFalse(self.gilt_vorab())
        with self.planpruefer_aus():
            with kern.lesen() as db:
                self.assertFalse(planung.bindung_gilt(db, self.p))
            self.assertFalse(self.gilt_vorab())
            self.assertFalse(self.gilt_neu())
            self.nein(self.stab_vermerkt(self.go_a), "go_vorab_fehlt")
        self.schalten(planung.GO_VORAB_BINDUNG, "aus")
        self.assertFalse(self.gilt_vorab())
        self.assertFalse(self.gilt_neu())
        self.nein(self.stab_vermerkt(self.go_a), "go_vorab_fehlt")
        self.assertEqual(self.bindungen()[0]["stand"], "erloschen")
        self.assertEqual(self.zeile(self.go_a)["status"], "anfrage")

    def test_s711_befund_1_gebundenes_go_vorab_ohne_planpruefer_haengt_am_plan_hash(self):
        """Befund 1, zweiter Weg: Gilt der Planprüfer nicht mehr, während die Bindung noch gilt, schreibt kein Weg das Erlöschen. Ändert sich dann der
        Planinhalt, gilt das Go vorab trotzdem nicht: Es bleibt an den geprüften Plan-Hash gebunden. Am alten Stand galt es aus der Spalte."""
        with self.planpruefer_aus():
            self.assertTrue(self.gilt_vorab())
            self.sql("UPDATE eintraege SET braucht = 'anders' WHERE id = ?", self.story)
            self.assertNotEqual(self.plan_hash_jetzt(), self.bindung["plan_hash"])
            self.assertFalse(self.gilt_vorab())
            self.assertFalse(self.gilt_neu())
            self.nein(self.stab_vermerkt(self.go_a), "go_vorab_fehlt")
        self.assertEqual(self.zeile(self.go_a)["status"], "anfrage")

    def test_s711_befund_2_erloeschen_bei_impuls_mensch(self):
        """Befund 2, Impuls: Der Gründer gibt die Planung mit `impuls_mensch` zurück, nachdem sich der Planinhalt geändert hat. Dieser Aufruf setzt die Bindung
        auf erloschen, und seine Antwort sagt das. Ohne den Aufruf von `_go_vorab_erloeschen` in `impuls_mensch` ist der Test rot."""
        with self.als(None):
            abgelehnt = self.ok(freigabe.ablehnen(self.antrag, "gruender", "Bitte schärfer schneiden", "schnitt"))
        self.assertNotIn("go_vorab_erloschen", abgelehnt)
        self.assertEqual(self.bindungen()[0]["stand"], "gilt")
        self.sql("UPDATE eintraege SET braucht = 'anders' WHERE id = ?", self.story)
        with self.als(None):
            daten = self.ok(planung.impuls_mensch("gruender", self.p, "Noch einmal schneiden", "schnitt"))
        self.erloschen_gesagt(daten)

    def test_s711_befund_2_erloeschen_bei_nachplanung(self):
        """Befund 2, Nachplanung: Nach der Planfreigabe plant der T-PO eine neue Story ein (`story_einplanen`). Der Planinhalt ändert sich, die Bindung erlischt,
        und die Antwort von `story_einplanen` sagt das. Ohne den Aufruf von `_go_vorab_erloeschen` dort ist der Test rot."""
        self.ok(self.erteilen(self.antrag))
        self.assertTrue(self.gilt_vorab())
        with self.als("a1-autor-1"):
            neu = self.ok(backlog.eintrag_anlegen("story", "Story", "Nutzer", "Nutzen", "Lücke", "hoch", parent=self.feature))["id"]
        self.assertEqual(self.bindungen()[0]["stand"], "gilt")
        with kern.lesen() as db:
            etappe = planung._etappe(db.execute("SELECT etappe FROM eintraege WHERE id = ?", (self.feature,)).fetchone())
            sprint = next(s["id"] for s in planung._sprints(db, self.p, "A1") if s["etappe"] == etappe and not planung._sprint_abgeschlossen(db, s["id"]))
        with self.als("a1-po"):
            daten = self.ok(planung.story_einplanen(neu, sprint))
        self.assertTrue(daten["nachgeplant"])
        self.erloschen_gesagt(daten)

    def test_s711_befund_2_erloeschen_bei_schnitt(self):
        """Befund 2, Schnitt: Nach der Planfreigabe schneidet der T-PO eine Story (`story_schneiden`), nachdem sich der Planinhalt geändert hat. Dieser Aufruf
        setzt die Bindung auf erloschen, und seine Antwort sagt das. Ohne den Aufruf von `_go_vorab_erloeschen` in `story_schneiden` ist der Test rot."""
        self.ok(self.erteilen(self.antrag))
        self.sql("UPDATE eintraege SET braucht = 'anders' WHERE id = ?", self.story)
        self.assertEqual(self.bindungen()[0]["stand"], "gilt")
        with self.als("a1-po"):
            daten = self.ok(planung.story_schneiden(self.alt, [self.story], "Die Story ist zu groß"))
        self.assertEqual(daten["teile"], [self.story])
        self.erloschen_gesagt(daten)


class S711ZweiZiele(S711Hilfe, AussenTest):
    """(b) je Ziel und Einheit: eine Planung zu zwei Zielen, je ein Feature der Einheit A. Planantrag, B je Ziel, Prüfer mit Identität, bestandene Prüfung; der
    Planprüfer gilt, go_vorab_bindung ist über den Weg des Gründers an."""

    def setUp(self):
        super().setUp()
        self.za, self.zb = self.ziel_bereit(), self.ziel_bereit()
        fa, fb = self.feature_bereit(self.za), self.feature_bereit(self.zb)
        self.story = self.story_bereit(fa, freigeben=False, pruefung="unittest")
        self.story_bereit(fb, freigeben=False)
        self.p = self.planung_von(self.story)["id"]
        self.teams_fertig(self.p)
        schalter = mock.patch.object(planpruefung, "eingeschaltet", lambda db: True)
        schalter.start()
        self.addCleanup(schalter.stop)
        kern.konfiguration_setzen(satz_story_usd=1.0, satz_aussenschritt_usd=1.0, eur_je_usd=1.0)
        with kern.transaktion() as db:
            for nr, ziel in enumerate((self.za, self.zb)):
                db.execute("INSERT OR REPLACE INTO freigaben (id, art, gegenstand, was, warum, risiko, rollback, nachweis, von, status, erstellt) "
                           "VALUES (?, 'ziel', ?, 'w', 'w', 'r', 'r', 'n', 'stabs-agent', 'erteilt', ?)", (f"A-90{nr}", json.dumps({"eintrag": ziel}), kern.jetzt_iso()))
                db.execute("INSERT OR REPLACE INTO zielfreigabe_b (freigabe, b_eur, ts) VALUES (?, ?, ?)", (f"A-90{nr}", self.ZIELBUDGET_EUR, kern.jetzt_iso()))
            db.execute("INSERT INTO planpruefer_identitaeten (agent, erteilt) VALUES (?, ?)", (PRUEFER, kern.jetzt_iso()))
        with self.als(STAB):
            self.ok(freigabe.freigabe_anfragen("planung", "P", "w", "r", "rb", "n", {"planung": self.p}))
        with kern.lesen() as db:
            paket = planung.eingabepaket(db, self.p)
        with self.als(PRUEFER):
            self.ok(planpruefung.pruefung_abgeben(self.p, planpruefer.eingabe_sha256(paket),
                                                  {"planung": self.p, "plan_hash": paket["plan_hash"], "urteil": "bestanden", "befunde": []}))
        self.schalten(planung.GO_VORAB_BINDUNG)

    def go_vorab(self, grund="Vorab für beide Ziele"):
        with self.als(None):
            return planung.go_vorab_mensch("gruender", self.p, grund)

    def test_go_vorab_je_ziel_und_einheit(self):
        """(b): 1 Planung zu 2 Zielen: genau 2 Einträge planung.go_vorab mit Akteur Gründer, je Ziel und Einheit einer, je mit Bindung an Plan-Hash und
        go-Hash."""
        daten = self.ok(self.go_vorab())
        eintraege = self.entschieden("planung.go_vorab")
        self.assertEqual(len(eintraege), 2, eintraege)
        self.assertEqual(sorted((e["daten"]["ziel"], e["daten"]["einheit"]) for e in eintraege), sorted([(self.za, "A"), (self.zb, "A")]))
        jetzt, go = self.plan_hash_jetzt(), self.go_hash_jetzt()
        for e in eintraege:
            with self.subTest(ziel=e["daten"]["ziel"]):
                self.assertEqual((e["agent"], e["art_akteur"], e["daten"]["plan_hash"], e["daten"]["go_hash"]), ("mensch:gruender", "mensch", jetzt, go))
        bindungen = self.bindungen()
        self.assertEqual(sorted((b["ziel"], b["einheit"], b["stand"]) for b in bindungen), sorted([(self.za, "A", "gilt"), (self.zb, "A", "gilt")]))
        self.assertEqual(sorted(daten["bindungen"]), sorted(b["id"] for b in bindungen))
        self.assertEqual(sorted(e["daten"]["bindung"] for e in eintraege), sorted(b["id"] for b in bindungen))
        self.assertTrue(self.gilt_vorab())

    def test_stab_erweitert_nicht_auf_anderes_ziel(self):
        """Negativfall: Der Stab setzt kein Go vorab, schaltet nichts und erweitert es auf kein weiteres Ziel; ein Ziel außerhalb der Planung bekommt keine
        Bindung. Es bleibt bei den zwei Einträgen des Gründers."""
        self.ok(self.go_vorab())
        andere = self.ziel_bereit()
        with self.als(STAB):
            self.nein(planung.go_vorab_mensch("gruender", self.p, "auch für das andere Ziel"), "nur_mensch_im_eigenen_terminal")
            self.nein(planung.go_vorab_schalten_mensch("gruender", planung.GO_VORAB_BINDUNG, "aus", GRUND), "nur_mensch_im_eigenen_terminal")
        with self.als_sitzung(STAB), mock.patch.dict(os.environ, {"COASE_SITZUNG": "s-1"}):
            self.nein(planung.go_vorab_mensch("gruender", self.p, "auch für das andere Ziel"), "nur_mensch_im_eigenen_terminal")
        self.assertEqual(len(self.entschieden("planung.go_vorab")), 2)
        self.assertEqual(sorted({b["ziel"] for b in self.bindungen()}), sorted([self.za, self.zb]))
        self.assertNotIn(andere, [b["ziel"] for b in self.bindungen()])
        self.assertIsNotNone(self.go_schalter(planung.GO_VORAB_BINDUNG))


class S711NachArchitekt(S711Hilfe, ob.Aufbau):
    """(d) k3-nachArchitekt: Planfreigabe Option b durch den Architekten (Weg aus S-487, dessen Schalter der Test über den Weg des Gründers einschaltet), danach
    setzt der Gründer das Go vorab bei gleichem Plan-Hash. Der Schalter go_vorab_bindung ist über den Weg des Gründers an."""

    def setUp(self):
        super().setUp()
        self.schalten(planung.GO_VORAB_BINDUNG)

    def test_planfreigabe_vor_go_vorab(self):
        """(d): Erteilt der Architekt die Planfreigabe vor dem Go vorab, darf der Gründer es danach bei gleichem Plan-Hash setzen; bis dahin gilt kein Go vorab,
        die Gos dieser Planung gibt nur der Gründer im Terminal."""
        self.bereit()
        self.assertFalse(self.gilt_vorab())
        self.ok(self.option_b())
        self.assertEqual(self.planstatus(), "freigegeben")
        self.assertEqual(self.letzter("freigabe.erteilen")["agent"], "unternehmensarchitekt")
        self.assertFalse(self.gilt_vorab())
        jetzt = self.plan_hash_jetzt()
        with kern.lesen() as db:
            self.assertEqual(planpruefung.freigegebener_plan_hash(db, self.p), jetzt)
        with self.als(None):
            daten = self.ok(planung.go_vorab_mensch("gruender", self.p, "Nach der Planfreigabe des Architekten"))
        (bindung,) = self.bindungen()
        self.assertEqual((bindung["stand"], bindung["plan_hash"], daten["bindungen"]), ("gilt", jetzt, [bindung["id"]]))
        (eintrag,) = self.entschieden("planung.go_vorab")
        self.assertEqual((eintrag["agent"], eintrag["daten"]["nach_architekt"], eintrag["daten"]["plan_hash"]), ("mensch:gruender", self.antrag, jetzt))
        self.assertTrue(self.gilt_vorab())

    def test_s711_nach_architekt_nur_bei_gleichem_plan_hash(self):
        """(d): Ist der Plan seit der Planfreigabe des Architekten geändert, verweigert das Go vorab `plan_hash_ungleich`; keine Bindung."""
        self.bereit()
        self.ok(self.option_b())
        self.sql("UPDATE eintraege SET braucht = 'anders' WHERE id = ?", self.story)
        with self.als(None):
            self.nein(planung.go_vorab_mensch("gruender", self.p, "zu spät"), "plan_hash_ungleich")
        self.assertEqual((self.bindungen(), self.entschieden("planung.go_vorab")), ([], []))
        self.assertFalse(self.gilt_vorab())

    def test_architekt_setzt_kein_go_vorab(self):
        """Negativfall: Auch nach seiner eigenen Planfreigabe setzt der Architekt kein Go vorab, auf keinem Weg (Chat, Dauerauftrag, Option b, CLI) und schaltet
        nichts; 0 Einträge planung.go_vorab."""
        self.bereit()
        self.ok(self.option_b())
        for art in ("chat", "dauerauftrag"):
            with self.subTest(art=art), kern.im_kontext(architekt(art)):
                self.nein(planung.go_vorab_mensch("gruender", self.p, "vom Architekten"), "nur_gruender_terminal")
        for art in ("chat", "dauerauftrag", "vollmacht"):
            with self.subTest(art=art), kern.im_kontext(architekt(art)):
                self.nein(planung.go_vorab_schalten_mensch("gruender", planung.GO_VORAB_BINDUNG, "aus", GRUND), "nur_gruender_terminal")
        self.nein(self.im_weg(lambda: dauerauftrag.als_architekt_option_b("planung.go-vorab")), "option_b_nur_planfreigabe")
        with self.claude_sitzung():
            text = pf.befehl("planung", "go-vorab", self.p, "--grund", "Vorab", "--mensch", "gruender", "--als", "architekt", "--chat-klausel", "Setz das Go vorab.",
                             "--chat-zeit", kern.jetzt_iso(), "--chat-sitzung", "s-1")
        self.assertTrue(text.startswith("REFUSED nur_gruender_terminal"), text)
        self.assertEqual((self.bindungen(), self.entschieden("planung.go_vorab")), ([], []))
        self.assertFalse(self.gilt_vorab())
        self.assertIsNotNone(self.go_schalter(planung.GO_VORAB_BINDUNG))
